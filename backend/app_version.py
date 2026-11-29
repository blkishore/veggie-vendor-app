"""App release/version metadata helper for in-app APK & PWA update notifications."""
from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Callable

import httpx

DEFAULT_GITHUB_REPO = "blkishore/veggie-vendor-app"
DEFAULT_RELEASE_TAG = "apk-latest"
_CACHE_TTL_SECONDS = 60.0
_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {"fetched_at": 0.0, "key": "", "data": None}

_BUILD_RE = re.compile(r"Build:\s*#(\d+)", re.IGNORECASE)
_VERSION_RE = re.compile(r"Version:\s*([^\s|]+)", re.IGNORECASE)


def _int_env(name: str, default: int = 0) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def parse_release_version(release_payload: dict[str, Any], fallback_url: str) -> dict[str, Any]:
    """Extract build number, version string, and APK download URL from a GitHub Release payload."""
    body = str(release_payload.get("body") or "")
    name = str(release_payload.get("name") or "")
    combined = f"{body}\n{name}"

    build_match = _BUILD_RE.search(combined)
    version_match = _VERSION_RE.search(combined)

    latest_build = int(build_match.group(1)) if build_match else 0
    latest_version = (
        version_match.group(1).strip()
        if version_match
        else (f"1.0.{latest_build}" if latest_build > 0 else "1.0")
    )

    apk_url = fallback_url
    for asset in release_payload.get("assets") or []:
        if isinstance(asset, dict):
            dl = str(asset.get("browser_download_url") or "").strip()
            if dl.lower().endswith(".apk"):
                apk_url = dl
                break

    return {
        "latest_build": latest_build,
        "latest_version": latest_version,
        "apk_url": apk_url,
        "published_at": release_payload.get("published_at"),
    }


def _fetch_github_release(
    repo: str,
    tag: str,
    fallback_url: str,
    force_refresh: bool = False,
    client_factory: Callable[..., httpx.Client] = httpx.Client,
) -> dict[str, Any] | None:
    cache_key = f"{repo}:{tag}"
    now = time.monotonic()
    with _CACHE_LOCK:
        if (
            not force_refresh
            and _CACHE["data"] is not None
            and _CACHE["key"] == cache_key
            and (now - float(_CACHE["fetched_at"])) < _CACHE_TTL_SECONDS
        ):
            return dict(_CACHE["data"])

    api_url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    try:
        with client_factory(
            timeout=3.5,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "veggie-vendor-api"},
            follow_redirects=True,
        ) as client:
            resp = client.get(api_url)
            if resp.status_code != 200:
                return None
            parsed = parse_release_version(resp.json(), fallback_url=fallback_url)
    except Exception:
        return None

    with _CACHE_LOCK:
        _CACHE.update({"fetched_at": now, "key": cache_key, "data": dict(parsed)})
    return parsed


def get_app_version_info(
    *,
    allow_github_fetch: bool = True,
    force_refresh: bool = False,
    client_factory: Callable[..., httpx.Client] = httpx.Client,
) -> dict[str, Any]:
    """Return latest build metadata for Android APK and web clients."""
    repo = (os.environ.get("GITHUB_REPO") or DEFAULT_GITHUB_REPO).strip() or DEFAULT_GITHUB_REPO
    tag = (os.environ.get("APK_RELEASE_TAG") or DEFAULT_RELEASE_TAG).strip() or DEFAULT_RELEASE_TAG
    default_apk_url = f"https://github.com/{repo}/releases/download/{tag}/veggie-vendor.apk"

    env_build = _int_env("LATEST_APP_BUILD", 0)
    env_version = (os.environ.get("LATEST_APP_VERSION") or "").strip()
    env_apk_url = (os.environ.get("APK_DOWNLOAD_URL") or "").strip()
    min_supported = _int_env("MIN_SUPPORTED_BUILD", 0)
    notes = (os.environ.get("LATEST_APP_NOTES") or "").strip()

    remote_info: dict[str, Any] | None = None
    github_flag = (os.environ.get("APP_VERSION_CHECK_GITHUB") or "true").strip().lower() != "false"
    if env_build <= 0 and allow_github_fetch and github_flag:
        remote_info = _fetch_github_release(
            repo=repo,
            tag=tag,
            fallback_url=default_apk_url,
            force_refresh=force_refresh,
            client_factory=client_factory,
        )

    latest_build = env_build if env_build > 0 else int((remote_info or {}).get("latest_build") or 0)
    latest_version = (
        env_version
        or (remote_info or {}).get("latest_version")
        or (f"1.0.{latest_build}" if latest_build > 0 else "1.0")
    )
    apk_url = env_apk_url or (remote_info or {}).get("apk_url") or default_apk_url
    commit = (os.environ.get("RENDER_GIT_COMMIT") or "").strip()[:7] or None

    return {
        "latest_build": latest_build,
        "latest_version": latest_version,
        "min_supported_build": min_supported,
        "apk_url": apk_url,
        "release_notes": notes or None,
        "backend_commit": commit,
    }
