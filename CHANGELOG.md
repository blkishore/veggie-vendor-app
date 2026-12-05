# Changelog

All notable releases of **Veggie Vendor** are tracked here alongside Git tags (`v<major>.<minor>.<build>`).

## v1.1.0 (2026-12-05)
- Added end-to-end semantic version tracking (`VERSION`, `CHANGELOG.md`, Git release tags, `/api/app-version` `app_version` + live `release_notes`, and Profile version status card).
- Made notifications fully bidirectional across every store, catalog, stock, order, pre-order, delivery tracking, and payment update so both customers and vendors receive real-time in-app + FCM push alerts.
- Added `POST /api/notifications/test` push diagnostic endpoint and Inbox `Test Push` status UI.
- Hardened Android APK upgrades with self-unregistering cleanup `sw.js`, Capacitor CORS defaults, `/unit` chat-parser cleanup, and per-buyer cart isolation.

## v1.0.x (2026-11-29)
- Initial multi-role Veggie Vendor platform: Flask REST API, FastAPI + LangGraph + MCP Agent Service, Gemini Vision catalog/bill scanner, React PWA + Capacitor Android APK, and live delivery tracking.
