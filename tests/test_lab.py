from __future__ import annotations

import unittest

from service.lab import build_telemetry, normalise_config, run_simulation


class ConfigurationTests(unittest.TestCase):
    def test_defaults_and_clamps(self) -> None:
        self.assertEqual(
            normalise_config(),
            {
                "families": 3,
                "variants": 3,
                "replicas": 4,
                "conflictPct": 67,
            },
        )
        self.assertEqual(
            normalise_config(
                {
                    "families": 99,
                    "variants": -4,
                    "replicas": "2.8",
                    "conflictPct": "nope",
                }
            ),
            {
                "families": 6,
                "variants": 2,
                "replicas": 2,
                "conflictPct": 67,
            },
        )


class ModelTests(unittest.TestCase):
    def test_default_collision_paradox(self) -> None:
        simulation = run_simulation()
        summary = simulation["summary"]
        self.assertEqual(summary["originalMetricNames"], 9)
        self.assertEqual(summary["underscoreMetricNames"], 3)
        self.assertEqual(summary["sourceSeries"], 36)
        self.assertEqual(summary["droppedSeries"], 24)
        self.assertEqual(summary["identityLossPct"], 66.7)
        self.assertEqual(len(simulation["collisionGroups"]), 3)

    def test_utf8_preserves_every_original_name(self) -> None:
        simulation = run_simulation(
            {
                "families": 6,
                "variants": 4,
                "replicas": 8,
                "conflictPct": 50,
            }
        )
        summary = simulation["summary"]
        self.assertEqual(summary["originalMetricNames"], 24)
        self.assertEqual(summary["utf8MetricNames"], 24)
        self.assertEqual(summary["utf8Series"], 192)
        self.assertEqual(summary["underscoreMetricNames"], 6)
        self.assertEqual(summary["droppedSeries"], 144)
        self.assertEqual(summary["conflictingFamilies"], 3)

    def test_telemetry_correlates_all_three_signals(self) -> None:
        simulation = run_simulation()
        telemetry = build_telemetry(simulation, now_ms=1_700_000_000_000)
        spans = telemetry["resourceSpans"][0]["scopeSpans"][0]["spans"]
        metrics = telemetry["resourceMetrics"][0]["scopeMetrics"][0]["metrics"]
        logs = telemetry["resourceLogs"][0]["scopeLogs"][0]["logRecords"]

        self.assertEqual(len(spans), 4)
        self.assertEqual(len(logs), 3)
        self.assertEqual(
            spans[1]["events"][0]["name"],
            "metric.name.collision",
        )
        self.assertIn(
            "telemetry.metric.identity_loss",
            [metric["name"] for metric in metrics],
        )
        self.assertEqual(logs[0]["traceId"], telemetry["traceId"])


if __name__ == "__main__":
    unittest.main()
