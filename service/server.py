from __future__ import annotations

import json
import mimetypes
import os
import subprocess
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from service.lab import build_telemetry, health, run_simulation


ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"


class Handler(BaseHTTPRequestHandler):
    server_version = "MetricNameCollisionLab/1.0"

    def _send(
        self,
        body: bytes,
        content_type: str,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(
        self,
        value: object,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        self._send(
            json.dumps(value, separators=(",", ":")).encode(),
            "application/json; charset=utf-8",
            status,
        )

    def _query(self, parsed: object) -> dict[str, str]:
        values = parse_qs(parsed.query)
        return {key: items[-1] for key, items in values.items()}

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/healthz":
                self._json(health())
                return
            if parsed.path == "/api/simulate":
                self._json(run_simulation(self._query(parsed)))
                return
            if parsed.path == "/api/telemetry":
                simulation = run_simulation(self._query(parsed))
                self._json(build_telemetry(simulation))
                return
            self._static(parsed.path)
        except (RuntimeError, subprocess.SubprocessError) as error:
            self._json(
                {"error": "model execution failed", "detail": str(error)},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )
        except Exception as error:
            self._json(
                {"error": "request failed", "detail": str(error)},
                HTTPStatus.BAD_REQUEST,
            )

    def _static(self, route: str) -> None:
        relative = "index.html" if route == "/" else route.lstrip("/")
        target = (PUBLIC / relative).resolve()
        if PUBLIC.resolve() not in target.parents or not target.is_file():
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            return
        content_type, _ = mimetypes.guess_type(target.name)
        charset = (
            "; charset=utf-8"
            if content_type and content_type.startswith(("text/", "application/javascript"))
            else ""
        )
        self._send(
            target.read_bytes(),
            f"{content_type or 'application/octet-stream'}{charset}",
        )

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.client_address[0]} {format % args}", flush=True)


def main() -> None:
    port = int(os.environ.get("PORT", "3000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(
        f"Metric name collision lab listening on http://0.0.0.0:{port}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
