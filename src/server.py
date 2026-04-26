import io
import json
import os
import secrets
import socket
import threading
import time
import urllib.request
from contextlib import redirect_stdout
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from src.simulation import run_simulation


SERVICE_NAME = "casino-simulation"
DEFAULT_STEPS = int(os.getenv("DEFAULT_STEPS", "20"))
DEFAULT_SEED = os.getenv("DEFAULT_SEED")
APP_ENV = os.getenv("APP_ENV", "local")
LOG_LEVEL = os.getenv("LOG_LEVEL", "info")
API_KEY = os.getenv("API_KEY")
DATABASE_URL = os.getenv("DATABASE_URL")
OTEL_EXPORTER_OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
OTEL_SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", SERVICE_NAME)

simulation_lock = threading.Lock()


def parse_optional_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


class MetricsRegistry:
    buckets = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, str], int] = {}
        self._durations: dict[tuple[str, str, str], dict[str, object]] = {}
        self._simulation_runs = 0
        self._simulation_steps = 0

    def observe_request(self, method: str, route: str, status: int, duration: float) -> None:
        key = (method, route, str(status))
        with self._lock:
            self._requests[key] = self._requests.get(key, 0) + 1
            data = self._durations.setdefault(
                key,
                {
                    "buckets": [0 for _ in self.buckets],
                    "sum": 0.0,
                    "count": 0,
                },
            )
            bucket_counts = data["buckets"]
            assert isinstance(bucket_counts, list)
            for index, bucket in enumerate(self.buckets):
                if duration <= bucket:
                    bucket_counts[index] += 1
                    break
            data["sum"] = float(data["sum"]) + duration
            data["count"] = int(data["count"]) + 1

    def record_simulation(self, steps: int) -> None:
        with self._lock:
            self._simulation_runs += 1
            self._simulation_steps += steps

    def render_prometheus(self) -> str:
        with self._lock:
            requests = dict(self._requests)
            durations = {
                key: {
                    "buckets": list(value["buckets"]),
                    "sum": value["sum"],
                    "count": value["count"],
                }
                for key, value in self._durations.items()
            }
            simulation_runs = self._simulation_runs
            simulation_steps = self._simulation_steps

        lines = [
            "# HELP http_requests_total Total HTTP requests.",
            "# TYPE http_requests_total counter",
        ]
        for (method, route, status), count in sorted(requests.items()):
            labels = self._labels(method=method, route=route, status=status)
            lines.append(f"http_requests_total{{{labels}}} {count}")

        lines.extend(
            [
                "# HELP http_request_duration_seconds HTTP request duration.",
                "# TYPE http_request_duration_seconds histogram",
            ]
        )
        for (method, route, status), data in sorted(durations.items()):
            cumulative = 0
            bucket_counts = data["buckets"]
            assert isinstance(bucket_counts, list)
            for bucket, count in zip(self.buckets, bucket_counts):
                cumulative += count
                labels = self._labels(method=method, route=route, status=status, le=str(bucket))
                lines.append(f"http_request_duration_seconds_bucket{{{labels}}} {cumulative}")
            labels = self._labels(method=method, route=route, status=status, le="+Inf")
            lines.append(f"http_request_duration_seconds_bucket{{{labels}}} {data['count']}")
            labels = self._labels(method=method, route=route, status=status)
            lines.append(f"http_request_duration_seconds_sum{{{labels}}} {data['sum']:.9f}")
            lines.append(f"http_request_duration_seconds_count{{{labels}}} {data['count']}")

        lines.extend(
            [
                "# HELP casino_simulation_runs_total Total successful simulation runs.",
                "# TYPE casino_simulation_runs_total counter",
                f"casino_simulation_runs_total {simulation_runs}",
                "# HELP casino_simulation_steps_total Total simulated casino steps.",
                "# TYPE casino_simulation_steps_total counter",
                f"casino_simulation_steps_total {simulation_steps}",
                "",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def _labels(**labels: str) -> str:
        return ",".join(f'{key}="{value.replace("\\", "\\\\").replace(chr(34), chr(92) + chr(34))}"' for key, value in labels.items())


metrics = MetricsRegistry()


def route_template(path: str) -> str:
    if path in {"/", "/health", "/metrics", "/run"}:
        return path
    return "not_found"


def export_trace(method: str, route: str, status: int, start_ns: int, end_ns: int) -> None:
    if not OTEL_EXPORTER_OTLP_ENDPOINT:
        return

    endpoint = OTEL_EXPORTER_OTLP_ENDPOINT.rstrip("/")
    if not endpoint.endswith("/v1/traces"):
        endpoint = f"{endpoint}/v1/traces"

    payload = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": OTEL_SERVICE_NAME}},
                        {"key": "deployment.environment", "value": {"stringValue": APP_ENV}},
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "casino-simulation-stdlib"},
                        "spans": [
                            {
                                "traceId": secrets.token_hex(16),
                                "spanId": secrets.token_hex(8),
                                "name": f"{method} {route}",
                                "kind": "SPAN_KIND_SERVER",
                                "startTimeUnixNano": str(start_ns),
                                "endTimeUnixNano": str(end_ns),
                                "attributes": [
                                    {"key": "http.request.method", "value": {"stringValue": method}},
                                    {"key": "http.route", "value": {"stringValue": route}},
                                    {"key": "http.response.status_code", "value": {"intValue": str(status)}},
                                ],
                                "status": {
                                    "code": "STATUS_CODE_ERROR" if status >= 500 else "STATUS_CODE_OK"
                                },
                            }
                        ],
                    }
                ],
            }
        ]
    }
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=0.5).close()
    except OSError as error:
        print(
            json.dumps(
                {
                    "service": SERVICE_NAME,
                    "message": "trace_export_failed",
                    "error": str(error),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


class CasinoRequestHandler(BaseHTTPRequestHandler):
    server_version = "CasinoSimulationHTTP/1.0"

    def do_GET(self) -> None:
        start_perf = time.perf_counter()
        start_ns = time.time_ns()
        parsed_url = urlparse(self.path)
        route = route_template(parsed_url.path)
        self.response_status = HTTPStatus.INTERNAL_SERVER_ERROR

        try:
            if parsed_url.path == "/":
                self.write_json(
                    HTTPStatus.OK,
                    {
                        "service": SERVICE_NAME,
                        "endpoints": {
                            "/health": "health check",
                            "/metrics": "Prometheus metrics",
                            "/run?steps=20&seed=42": "run deterministic simulation",
                        },
                    },
                )
                return

            if parsed_url.path == "/health":
                self.write_json(
                    HTTPStatus.OK,
                    {
                        "status": "healthy",
                        "service": SERVICE_NAME,
                        "environment": APP_ENV,
                        "log_level": LOG_LEVEL,
                        "hostname": socket.gethostname(),
                        "api_key_configured": bool(API_KEY),
                        "database_url_configured": bool(DATABASE_URL),
                        "otlp_endpoint_configured": bool(OTEL_EXPORTER_OTLP_ENDPOINT),
                    },
                )
                return

            if parsed_url.path == "/metrics":
                self.write_text(HTTPStatus.OK, metrics.render_prometheus(), "text/plain; version=0.0.4; charset=utf-8")
                return

            if parsed_url.path == "/run":
                self.handle_run(parsed_url.query)
                return

            self.write_json(
                HTTPStatus.NOT_FOUND,
                {"error": "not_found", "message": f"Unknown path: {parsed_url.path}"},
            )
        finally:
            end_ns = time.time_ns()
            status = int(self.response_status)
            metrics.observe_request("GET", route, status, time.perf_counter() - start_perf)
            export_trace("GET", route, status, start_ns, end_ns)

    def handle_run(self, query: str) -> None:
        params = parse_qs(query)

        try:
            steps = int(params.get("steps", [str(DEFAULT_STEPS)])[0])
            seed = parse_optional_int(params.get("seed", [DEFAULT_SEED])[0])
        except (TypeError, ValueError):
            self.write_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "error": "bad_request",
                    "message": "Query parameters steps and seed must be integers",
                },
            )
            return

        if steps < 1 or steps > 100:
            self.write_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "error": "bad_request",
                    "message": "steps must be between 1 and 100",
                },
            )
            return

        buffer = io.StringIO()
        with simulation_lock:
            with redirect_stdout(buffer):
                run_simulation(steps=steps, seed=seed)
        metrics.record_simulation(steps)

        self.write_json(
            HTTPStatus.OK,
            {
                "service": SERVICE_NAME,
                "steps": steps,
                "seed": seed,
                "hostname": socket.gethostname(),
                "output": buffer.getvalue().splitlines(),
            },
        )

    def write_json(self, status: HTTPStatus, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.response_status = status
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def write_text(self, status: HTTPStatus, payload: str, content_type: str) -> None:
        body = payload.encode("utf-8")
        self.response_status = status
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        print(
            json.dumps(
                {
                    "service": SERVICE_NAME,
                    "client": self.address_string(),
                    "message": fmt % args,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


def main() -> None:
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), CasinoRequestHandler)
    print(
        json.dumps(
            {
                "service": SERVICE_NAME,
                "message": "server_started",
                "port": port,
                "environment": APP_ENV,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
