import httpx

import app_version


def test_parse_release_version():
    payload = {
        "name": "Veggie Vendor Android APK (Latest)",
        "body": "Latest Android `.apk`.\nBuild: #42 | Version: 1.0.42\nNotes: Fix push notifications & checkout.\nTap to install.",
        "published_at": "2026-11-29T21:00:00Z",
        "assets": [
            {
                "name": "veggie-vendor.apk",
                "browser_download_url": "https://github.com/blkishore/veggie-vendor-app/releases/download/apk-latest/veggie-vendor.apk",
            }
        ],
    }
    parsed = app_version.parse_release_version(payload, fallback_url="https://fallback.invalid/app.apk")
    assert parsed["latest_build"] == 42
    assert parsed["latest_version"] == "1.0.42"
    assert parsed["release_notes"] == "Fix push notifications & checkout."
    assert parsed["apk_url"].endswith("veggie-vendor.apk")
    assert len(app_version.get_repo_version()) >= 3


def test_app_version_endpoint_with_env_and_github_fetch(client, monkeypatch):
    # Clear module cache between assertions
    app_version._CACHE.update({"fetched_at": 0.0, "key": "", "data": None})

    monkeypatch.setenv("LATEST_APP_BUILD", "25")
    monkeypatch.setenv("LATEST_APP_VERSION", "1.0.25")
    monkeypatch.setenv("MIN_SUPPORTED_BUILD", "10")
    resp = client.get("/api/app-version")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["latest_build"] == 25
    assert data["latest_version"] == "1.0.25"
    assert data["min_supported_build"] == 10
    assert "veggie-vendor.apk" in data["apk_url"]

    monkeypatch.delenv("LATEST_APP_BUILD")
    monkeypatch.delenv("LATEST_APP_VERSION")
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "body": "Build: #88 | Version: 1.0.88",
                "assets": [
                    {"browser_download_url": "https://example.com/releases/veggie-vendor.apk"}
                ],
            },
        )
    )
    info = app_version.get_app_version_info(
        allow_github_fetch=True,
        client_factory=lambda **kw: httpx.Client(transport=transport, **kw),
    )
    assert info["latest_build"] == 88
    assert info["latest_version"] == "1.0.88"
    assert info["apk_url"] == "https://example.com/releases/veggie-vendor.apk"


def test_fcm_service_account_escaped_newlines(monkeypatch):
    import json
    import fcm_push

    monkeypatch.setenv(
        "FIREBASE_SERVICE_ACCOUNT_JSON",
        json.dumps(
            {
                "project_id": "veggie-vendor-d271e",
                "client_email": "firebase@veggie-vendor-d271e.iam.gserviceaccount.com",
                "private_key": "-----BEGIN PRIVATE KEY-----\\nABC\\n-----END PRIVATE KEY-----\\n",
            }
        ),
    )
    assert fcm_push.is_fcm_configured() is True
    loaded = fcm_push._load_service_account()
    assert loaded is not None
    assert "\nABC\n" in loaded["private_key"]
