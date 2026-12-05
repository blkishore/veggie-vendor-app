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
_NOTES_RE = re.compile(r"(?:Notes|Changes):\s*(.+)", re.IGNORECASE)


def get_repo_version() -> str:
    """Return the semantic version from the repository root VERSION file."""
    repo_root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    version_path = os.path.join(repo_root, "VERSION")
    try:
        with open(version_path, "r", encoding="utf-8") as fh:
            val = fh.read().strip()
            if val:
                return val
    except OSError:
        pass
    return "1.1.0"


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
    notes_match = _NOTES_RE.search(body)

    latest_build = int(build_match.group(1)) if build_match else 0
    latest_version = (
        version_match.group(1).strip()
        if version_match
        else (f"1.0.{latest_build}" if latest_build > 0 else "1.0")
    )
    release_notes = notes_match.group(1).strip()[:280] if notes_match else None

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
        "release_notes": release_notes,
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
    repo_version = get_repo_version()
    base_parts = repo_version.split(".")
    base_mm = ".".join(base_parts[:2]) if len(base_parts) >= 2 else "1.1"
    latest_version = (
        env_version
        or (remote_info or {}).get("latest_version")
        or (f"{base_mm}.{latest_build}" if latest_build > 0 else repo_version)
    )
    apk_url = env_apk_url or (remote_info or {}).get("apk_url") or default_apk_url
    release_notes = notes or (remote_info or {}).get("release_notes") or None
    commit = (os.environ.get("RENDER_GIT_COMMIT") or "").strip()[:7] or None

    return {
        "app_version": repo_version,
        "latest_build": latest_build,
        "latest_version": latest_version,
        "min_supported_build": min_supported,
        "apk_url": apk_url,
        "release_notes": release_notes,
        "backend_commit": commit,
    }
