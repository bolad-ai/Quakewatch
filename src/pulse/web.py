import asyncio
import json
import logging
import webbrowser
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from .client import FetchError, fetch_feed
from .models import Quake
from .transform import parse

VALID_WINDOWS = ("hour", "day", "week")
STATIC_INDEX = Path(__file__).parent / "static" / "index.html"
log = logging.getLogger(__name__)

Fetcher = Callable[[str], Coroutine[Any, Any, tuple[list[Quake], int]]]


async def fetch_window(window: str) -> tuple[list[Quake], int]:
    async with httpx.AsyncClient(timeout=10) as client:
        feed = await fetch_feed(client, window)
    return parse(feed.features)


def build_payload(window: str, quakes: list[Quake], skipped: int) -> dict[str, Any]:
    rows = []
    for quake in quakes:
        p = quake.properties
        ts = p.time if p.time.tzinfo is not None else p.time.replace(tzinfo=UTC)
        ts_utc = ts.astimezone(UTC)
        rows.append(
            {
                "id": quake.id,
                "mag": p.mag,
                "place": p.place,
                "time": f"{ts_utc:%Y-%m-%d %H:%M}",
                "time_ms": int(ts_utc.timestamp() * 1000),
            }
        )
    return {
        "window": window,
        "valid": len(quakes),
        "skipped": skipped,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "quakes": rows,
    }


def make_handler(
    fetcher: Fetcher = fetch_window, default_window: str = "day"
) -> type[BaseHTTPRequestHandler]:
    class PulseHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_html(self, html: str) -> None:
            data = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                html = STATIC_INDEX.read_text(encoding="utf-8")
                self._send_html(html)
                return

            if parsed.path == "/api/health":
                self._send_json(HTTPStatus.OK, {"ok": True, "default_window": default_window})
                return

            if parsed.path == "/api/quakes":
                params = parse_qs(parsed.query)
                window = params.get("window", [default_window])[0]
                if window not in VALID_WINDOWS:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": f"invalid window {window!r}; expected one of {VALID_WINDOWS}"},
                    )
                    return
                try:
                    quakes, skipped = asyncio.run(fetcher(window))
                except FetchError as exc:
                    self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
                    return
                except Exception:
                    log.exception("dashboard request failed")
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal error"}
                    )
                    return
                self._send_json(HTTPStatus.OK, build_payload(window, quakes, skipped))
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

        def log_message(self, format: str, *args: Any) -> None:
            return

    return PulseHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    fetcher: Fetcher = fetch_window,
    default_window: str = "day",
) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(fetcher, default_window))


def serve(window: str = "day", port: int = 8765, open_browser: bool = True) -> None:
    server = create_server(port=port, default_window=window)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}"
    print(f"quakewatch dashboard running at {url} (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down")
    finally:
        server.server_close()
