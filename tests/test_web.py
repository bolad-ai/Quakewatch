import http.client
import json
import threading
from contextlib import contextmanager

import pytest

from pulse.client import FetchError
from pulse.transform import parse
from pulse.web import create_server


@contextmanager
def running_server(fetcher, default_window="day"):
    server = create_server(port=0, fetcher=fetcher, default_window=default_window)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        return resp.status, resp.getheader("Content-Type", ""), body
    finally:
        conn.close()


def _sample_records(count):
    records = [
        {
            "id": f"q{i}",
            "properties": {
                "mag": round(1.0 + i * 0.3, 1),
                "place": f"Loc {i}",
                "time": 1700000000000 + i * 60000,
            },
        }
        for i in range(count)
    ]
    records.append(
        {"id": "bad", "properties": {"mag": None, "place": "invalid", "time": 1700000000000}}
    )
    return records


def test_serves_dashboard_html():
    async def fake_fetch(window):
        return [], 0

    with running_server(fake_fetch) as port:
        status, ctype, body = get(port, "/")

    assert status == 200
    assert "text/html" in ctype
    assert "Time (local)" in body
    assert 'id="search-input"' in body
    assert 'id="min-mag"' in body
    assert 'id="page-size"' in body


def test_health_endpoint():
    async def fake_fetch(window):
        return [], 0

    with running_server(fake_fetch, default_window="week") as port:
        status, ctype, body = get(port, "/api/health")

    assert status == 200
    assert "application/json" in ctype
    assert json.loads(body) == {"ok": True, "default_window": "week"}


def test_api_quakes_returns_all_valid_records_not_only_top_ten():
    records = _sample_records(15)

    async def fake_fetch(window):
        assert window == "day"
        return parse(records)

    with running_server(fake_fetch) as port:
        status, _, body = get(port, "/api/quakes?window=day")

    assert status == 200
    payload = json.loads(body)
    assert payload["window"] == "day"
    assert payload["valid"] == 15
    assert payload["skipped"] == 1
    assert len(payload["quakes"]) == 15
    assert payload["quakes"][0]["mag"] >= payload["quakes"][-1]["mag"]
    assert {"id", "mag", "place", "time", "time_ms"} <= set(payload["quakes"][0])


def test_api_quakes_rejects_invalid_window():
    async def fake_fetch(window):
        pytest.fail("fetcher should not be called for invalid window")

    with running_server(fake_fetch) as port:
        status, _, body = get(port, "/api/quakes?window=century")

    assert status == 400
    assert "invalid window" in json.loads(body)["error"]


def test_api_quakes_surfaces_fetch_error_as_502():
    async def failing_fetch(window):
        raise FetchError("upstream down")

    with running_server(failing_fetch) as port:
        status, _, body = get(port, "/api/quakes?window=hour")

    assert status == 502
    assert json.loads(body)["error"] == "upstream down"


def test_api_quakes_surfaces_unexpected_error_as_500():
    async def crashing_fetch(window):
        raise RuntimeError("boom")

    with running_server(crashing_fetch) as port:
        status, _, body = get(port, "/api/quakes?window=day")

    assert status == 500
    assert json.loads(body)["error"] == "internal error"


def test_unknown_route_returns_404():
    async def fake_fetch(window):
        return [], 0

    with running_server(fake_fetch) as port:
        status, _, body = get(port, "/nope")

    assert status == 404
    assert json.loads(body)["error"] == "not found"
