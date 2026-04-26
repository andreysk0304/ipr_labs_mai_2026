import io
import json
import os
import socket
import threading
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

simulation_lock = threading.Lock()


def parse_optional_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


class CasinoRequestHandler(BaseHTTPRequestHandler):
    server_version = "CasinoSimulationHTTP/1.0"

    def do_GET(self) -> None:
        parsed_url = urlparse(self.path)

        if parsed_url.path == "/":
            self.write_json(
                HTTPStatus.OK,
                {
                    "service": SERVICE_NAME,
                    "endpoints": {
                        "/health": "health check",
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
                },
            )
            return

        if parsed_url.path == "/run":
            self.handle_run(parsed_url.query)
            return

        self.write_json(
            HTTPStatus.NOT_FOUND,
            {"error": "not_found", "message": f"Unknown path: {parsed_url.path}"},
        )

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
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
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
