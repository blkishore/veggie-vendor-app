import httpx
import pytest

import deploy_smoke_check


def test_normalize_origin():
    assert deploy_smoke_check.normalize_origin("https://example.com/") == "https://example.com"
    assert deploy_smoke_check.normalize_origin("https://example.com/api") == "https://example.com"
    assert deploy_smoke_check.normalize_origin("https://example.com/api/") == "https://example.com"
    with pytest.raises(ValueError):
        deploy_smoke_check.normalize_origin("   ")


def test_run_smoke_check_polls_and_passes():
    calls = {"health": 0, "products": 0, "vendors": 0}
    sleeps = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/health":
            calls["health"] += 1
            if calls["health"] < 2:
                return httpx.Response(503, json={"status": "starting"})
            return httpx.Response(200, json={"status": "ok", "vision_enabled": False})
        if path == "/api/products":
            calls["products"] += 1
            return httpx.Response(200, json=[{"id": 1, "name": "Tomato"}])
        if path == "/api/vendors":
            calls["vendors"] += 1
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    res = deploy_smoke_check.run_smoke_check(
        base_url="https://api.example.com/api",
        timeout_seconds=10,
        interval_seconds=1,
        client_factory=lambda **kw: httpx.Client(transport=transport, **kw),
        sleep_fn=lambda s: sleeps.append(s),
    )

    assert res["origin"] == "https://api.example.com"
    assert res["health"]["status"] == "ok"
    assert res["products_count"] == 1
    assert res["vendors_count"] == 0
    assert calls["health"] == 2
    assert sleeps == [1]


def test_run_smoke_check_timeout():
    transport = httpx.MockTransport(lambda _req: httpx.Response(503, text="booting"))
    with pytest.raises(TimeoutError, match="did not become healthy"):
        deploy_smoke_check.run_smoke_check(
            base_url="https://api.example.com",
            timeout_seconds=1,
            interval_seconds=0,
            client_factory=lambda **kw: httpx.Client(transport=transport, **kw),
            sleep_fn=lambda _s: None,
        )
