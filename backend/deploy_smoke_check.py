"""Post-deployment smoke check for the live Veggie Vendor Flask API.

Polls `/api/health` until ready (allowing Render cold-start/build delay), then
verifies read-only DB-backed routes (`/api/products` and `/api/vendors`).
"""
from __future__ import annotations

import argparse
import sys
import time
from typing import Callable

import httpx


def normalize_origin(base_url: str) -> str:
    """Strip whitespace, trailing slashes, and optional `/api` suffix from base_url."""
    cleaned = (base_url or "").strip().rstrip("/")
    if not cleaned:
        raise ValueError("base_url is required")
    if cleaned.endswith("/api"):
        cleaned = cleaned[:-4]
    return cleaned.rstrip("/")


def run_smoke_check(
    base_url: str,
    timeout_seconds: int = 300,
    interval_seconds: int = 10,
    client_factory: Callable[..., httpx.Client] = httpx.Client,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict:
    """Wait for `/api/health` == ok, then verify `/api/products` and `/api/vendors`."""
    origin = normalize_origin(base_url)
    deadline = time.monotonic() + max(timeout_seconds, 1)
    last_error = "no attempts completed"

    with client_factory(timeout=15.0, follow_redirects=True) as client:
        while True:
            try:
                resp = client.get(f"{origin}/api/health")
                if resp.status_code == 200:
                    payload = resp.json()
                    if isinstance(payload, dict) and payload.get("status") == "ok":
                        health_payload = payload
                        break
                    last_error = f"/api/health returned unexpected body: {payload}"
                else:
                    last_error = f"/api/health returned HTTP {resp.status_code}"
            except Exception as exc:
                last_error = f"/api/health request error: {exc}"

            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Backend at {origin} did not become healthy within {timeout_seconds}s: {last_error}"
                )
            sleep_fn(max(interval_seconds, 0))

        products_resp = client.get(f"{origin}/api/products")
        if products_resp.status_code != 200 or not isinstance(products_resp.json(), list):
            raise RuntimeError(
                f"/api/products check failed: status={products_resp.status_code}"
            )

        vendors_resp = client.get(f"{origin}/api/vendors")
        if vendors_resp.status_code != 200 or not isinstance(vendors_resp.json(), list):
            raise RuntimeError(
                f"/api/vendors check failed: status={vendors_resp.status_code}"
            )

    return {
        "origin": origin,
        "health": health_payload,
        "products_count": len(products_resp.json()),
        "vendors_count": len(vendors_resp.json()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify live Veggie Vendor backend deployment")
    parser.add_argument(
        "--base-url",
        required=True,
        help="Backend root or /api URL (e.g. https://veggie-vendor-app.onrender.com)",
    )
    parser.add_argument("--timeout", type=int, default=300, help="Max wait seconds for /api/health")
    parser.add_argument("--interval", type=int, default=10, help="Seconds between /api/health polls")
    args = parser.parse_args(argv)

    try:
        result = run_smoke_check(
            base_url=args.base_url,
            timeout_seconds=args.timeout,
            interval_seconds=args.interval,
        )
        print(
            f"Smoke check PASSED for {result['origin']}: "
            f"status={result['health'].get('status')}, "
            f"products={result['products_count']}, vendors={result['vendors_count']}"
        )
        return 0
    except Exception as exc:
        print(f"Smoke check FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
