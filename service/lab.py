from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from functools import lru_cache
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
MODEL = Path(
    os.environ.get(
        "METRIC_NAME_COLLISION_MODEL",
        ROOT / "model" / "name_collision.xq",
    )
)
BASEX = os.environ.get("BASEX_BIN", "basex")

DEFAULTS = {
    "families": 3,
    "variants": 3,
    "replicas": 4,
    "conflictPct": 67,
}

LIMITS = {
    "families": (2, 6),
    "variants": (2, 4),
    "replicas": (1, 8),
    "conflictPct": (0, 100),
}


def _integer(value: Any, fallback: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return fallback


def _clamp(value: int, minimum: int, maximum: int) -> int:
    return min(max(value, minimum), maximum)


def normalise_config(values: dict[str, Any] | None = None) -> dict[str, int]:
    values = values or {}
    return {
        key: _clamp(
            _integer(values.get(key), default),
            LIMITS[key][0],
            LIMITS[key][1],
        )
        for key, default in DEFAULTS.items()
    }


@lru_cache(maxsize=128)
def _run_cached(config_items: tuple[tuple[str, int], ...]) -> dict[str, Any]:
    if not MODEL.is_file():
        raise RuntimeError(f"XQuery model is missing at {MODEL}")

    command = [BASEX]
    for key, value in config_items:
        command.append(f"-b{key}={value}")
    command.extend(["-bselfTest=false", str(MODEL)])

    completed = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if not completed.stdout.strip():
        raise RuntimeError("XQuery model returned no output")
    return json.loads(completed.stdout)


def run_simulation(values: dict[str, Any] | None = None) -> dict[str, Any]:
    config = normalise_config(values)
    return _run_cached(tuple(config.items()))


def _hash(value: str, length: int) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:length]


def _attribute_value(value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        return {"intValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    return {"stringValue": str(value)}


def _attributes(values: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"key": key, "value": _attribute_value(value)}
        for key, value in values.items()
    ]


def _gauge(
    name: str,
    description: str,
    unit: str,
    value: int | float,
    strategy: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "unit": unit,
        "gauge": {
            "dataPoints": [
                {
                    "attributes": _attributes(
                        {"prometheus.escaping": strategy}
                    ),
                    "asDouble": value,
                }
            ]
        },
    }


def build_telemetry(
    simulation: dict[str, Any], now_ms: int | None = None
) -> dict[str, Any]:
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    summary = simulation["summary"]
    trace_id = _hash(f"metric-name-collision:{now_ms}", 32)
    root_span_id = _hash(f"{trace_id}:root", 16)
    base_ns = now_ms * 1_000_000

    collision_spans = []
    logs = []
    for index, group in enumerate(simulation["collisionGroups"], start=1):
        span_id = _hash(f"{trace_id}:{group['family']}", 16)
        start_ns = base_ns + index * 2_000_000
        collision_spans.append(
            {
                "traceId": trace_id,
                "spanId": span_id,
                "parentSpanId": root_span_id,
                "name": "prometheus.escape metric family",
                "kind": 1,
                "startTimeUnixNano": str(start_ns),
                "endTimeUnixNano": str(start_ns + 1_500_000),
                "status": {"code": 2 if group["metadataConflict"] else 1},
                "attributes": _attributes(
                    {
                        "metric.exported_name": group["underscoreName"],
                        "metric.original_name.count": len(
                            group["originalNames"]
                        ),
                        "metric.series.dropped": group["droppedSeries"],
                        "metric.metadata_conflict": group[
                            "metadataConflict"
                        ],
                        "prometheus.escaping": "underscores",
                    }
                ),
                "events": [
                    {
                        "timeUnixNano": str(start_ns + 500_000),
                        "name": "metric.name.collision",
                        "attributes": _attributes(
                            {
                                "metric.original_names": ",".join(
                                    group["originalNames"]
                                ),
                                "metric.instruments": ",".join(
                                    group["instruments"]
                                ),
                                "metric.units": ",".join(group["units"]),
                            }
                        ),
                    }
                ],
            }
        )
        logs.append(
            {
                "timeUnixNano": str(start_ns + 600_000),
                "severityText": (
                    "ERROR" if group["metadataConflict"] else "WARN"
                ),
                "traceId": trace_id,
                "spanId": span_id,
                "body": {
                    "stringValue": (
                        "metric metadata conflict after name escaping"
                        if group["metadataConflict"]
                        else "semantic metric identities collapsed"
                    )
                },
                "attributes": _attributes(
                    {
                        "metric.exported_name": group["underscoreName"],
                        "metric.original_names": ",".join(
                            group["originalNames"]
                        ),
                        "metric.series.dropped": group["droppedSeries"],
                    }
                ),
            }
        )

    root_span = {
        "traceId": trace_id,
        "spanId": root_span_id,
        "parentSpanId": "",
        "name": "prometheus scrape translation",
        "kind": 2,
        "startTimeUnixNano": str(base_ns),
        "endTimeUnixNano": str(
            base_ns + (len(collision_spans) * 2 + 4) * 1_000_000
        ),
        "status": {"code": 2},
        "attributes": _attributes(
            {
                "service.name": "metric-name-exporter",
                "prometheus.escaping": "underscores",
                "metric.collision_groups": summary["collisionGroups"],
                "metric.identity_loss_pct": summary["identityLossPct"],
            }
        ),
    }

    metrics = [
        _gauge(
            "telemetry.metric.original_names",
            "Distinct metric names before content-negotiated escaping.",
            "{name}",
            summary["originalMetricNames"],
            "source",
        ),
        _gauge(
            "telemetry.metric.exported_names",
            "Distinct names after underscore escaping.",
            "{name}",
            summary["underscoreMetricNames"],
            "underscores",
        ),
        _gauge(
            "telemetry.metric.series_dropped",
            "Source series lost when collided families retain one identity.",
            "{series}",
            summary["droppedSeries"],
            "underscores",
        ),
        _gauge(
            "telemetry.metric.identity_loss",
            "Percentage of source series whose metric identity is lost.",
            "%",
            summary["identityLossPct"],
            "underscores",
        ),
        _gauge(
            "telemetry.metric.utf8_preserved_series",
            "Series retained when UTF-8 metric names are negotiated.",
            "{series}",
            summary["utf8Series"],
            "allow-utf-8",
        ),
    ]

    resource = _attributes(
        {
            "service.name": "metric-name-exporter",
            "service.version": "1.0.0",
            "deployment.environment.name": "lab",
        }
    )
    scope = {"name": "telemetry-sh.metric-name-collision-lab", "version": "1.0.0"}

    return {
        "traceId": trace_id,
        "resourceMetrics": [
            {
                "resource": {"attributes": resource},
                "scopeMetrics": [{"scope": scope, "metrics": metrics}],
            }
        ],
        "resourceSpans": [
            {
                "resource": {"attributes": resource},
                "scopeSpans": [
                    {
                        "scope": scope,
                        "spans": [root_span, *collision_spans],
                    }
                ],
            }
        ],
        "resourceLogs": [
            {
                "resource": {"attributes": resource},
                "scopeLogs": [{"scope": scope, "logRecords": logs}],
            }
        ],
        "diagnosticViews": {
            "lossy": {
                "filter": 'attributes["prometheus.escaping"] = "underscores"',
                "groupBy": [
                    "metric.exported_name",
                    "metric.metadata_conflict",
                ],
            },
            "sourceIdentity": {
                "join": "traceId + spanId",
                "fields": [
                    "metric.original_names",
                    "metric.instruments",
                    "metric.units",
                    "metric.series.dropped",
                ],
            },
        },
    }


def health() -> dict[str, Any]:
    completed = subprocess.run(
        [BASEX, "-q", "1"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    return {
        "status": "ok" if completed.returncode == 0 else "degraded",
        "model": "xquery-3.1",
        "runtime": "basex",
    }
