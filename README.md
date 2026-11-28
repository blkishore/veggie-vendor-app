# Veggie Vendor

A vendor and customer application for local produce businesses. It includes:
- Vendor daily purchase/sale entry → auto profit/loss, "copy yesterday's items", and offline PWA sync queue
- **The demand loop**: buyers submit "tomorrow's list" (typed or voice input in English, Tamil, Hindi, or transliterations) → app aggregates pre-orders → blended with de-duplicated walk-in demand (heuristic or Ridge ML forecaster once 21+ days of history exist) → vendor's procurement list with wastage risk & purchase ranges
- Order fulfillment auto-syncing into daily stock and UPI/cash payment logs
- Bilingual UI (`EN / தமிழ் / हिन्दी`) and Unicode + Latin fuzzy product matching (`difflib`)
- Scannable vendor cart QR deep links, mobile cart GPS updates, persistent photo uploads, and a grounded Market Assistant (`/api/vendors/<id>/assistant`, with optional Ollama integration)
- Swagger/OpenAPI docs for the API, versioned DB migrations, and Dockerized Postgres + Flask + React

## Structure

```
backend/
  app.py                 routes + Swagger UI at /api/docs/
  wsgi.py                Gunicorn entrypoint (runs migrations + empty-DB seed)
  models.py              DB schema (SQLite locally, Postgres in Docker)
  migrations.py          idempotent schema migrations (SQLite & PostgreSQL)
  demand_prediction.py   de-duplicated heuristic + pure-Python Ridge ML forecast
  product_matcher.py     Unicode + transliteration fuzzy matching & qty hints
  qr_svg.py              pure-Python QR SVG generator for vendor cart deep links
  assistant.py           grounded profit/wastage/procurement Q&A (optional Ollama)
  seed.py                sample vendors, buyers, products, 30 days of history
  tests/                 pytest suite (21 tests)
  Dockerfile
frontend/                React (Vite + PWA) app
  src/context/           AuthContext + LanguageContext (EN / தமிழ் / हिन्दी)
  src/utils/             IndexedDB offline stock queue & localization helpers
  src/pages/             Vendor workspace, Customer ordering & Tomorrow's list
  tests/                 Node unit tests (`npm test`, 4 tests)
  Dockerfile
.github/workflows/ci.yml CI workflow for backend tests, wsgi check & frontend build
docker-compose.yml       wires Postgres + backend + frontend together
```

## Run locally (no Docker)

### Quick start (using existing `backend/venv`)

Start the backend in one PowerShell terminal:
```powershell
cd backend
.\venv\Scripts\Activate.ps1
python app.py
```

Start the frontend in a second PowerShell terminal:
```powershell
cd frontend
npm run dev   # or: npm start
```
Open `http://localhost:5173/`. Vite proxies `/api` requests to the local
backend at `127.0.0.1:5000`.

### First-time setup (fresh clone)

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```
```powershell
cd frontend
npm ci
npm run dev
```

### Production-style local run (Gunicorn + built preview)

Backend (Linux/macOS/Docker; on Windows use `python app.py` or Docker):
```bash
cd backend
JWT_SECRET_KEY=replace-with-a-long-random-secret gunicorn --bind 0.0.0.0:5000 wsgi:app
```

Frontend:
```powershell
cd frontend
npm run build
npm run preview -- --port 5173
```

Direct local runs generate a temporary JWT key automatically, so no additional
configuration is required to try the app. Sessions expire when the backend
restarts. To keep sessions across restarts, create a root `.env` from
`.env.example`, replace its `JWT_SECRET_KEY` placeholder with a private local
secret, and save it. The backend loads this file automatically; `.env` is
ignored by Git and should never be committed.

The backend is available at `http://127.0.0.1:5000`; API documentation is at
`http://127.0.0.1:5000/api/docs/`. On an empty database, the app runs migrations
and creates a small demo catalog automatically. For the larger sample dataset,
see the seed warning below.

The built-in demo account credentials are intended for local development
only: vendor `9840000001` / `vendorpass`; customer `9840000002` / `buyerpass`.

> **Warning:** `python seed.py` drops and recreates all database tables before
> inserting sample vendors, buyers, and sales. Run it only against a disposable
> local database. Do not run it against data you need to keep.

## Run it with Docker (Postgres instead of SQLite)

```bash
docker compose up --build
```
This starts Postgres, boots Gunicorn via `wsgi.py` (which runs migrations and
populates the initial demo catalog if empty), and serves the built frontend. To
populate the database with the larger 30-day sample dataset on a fresh setup,
run the seed command once. It is destructive if the database already contains
data.

```bash
docker compose exec backend python seed.py
```

## Run the tests

Backend (`21` tests):
```powershell
cd backend
pip install -r requirements.txt
pytest tests/ -v
```

Frontend (`4` unit tests + production build):
```powershell
cd frontend
npm test
npm run build
```

## Try the fuzzy product matcher

```bash
curl -X POST http://127.0.0.1:5000/api/match-products \
  -H "Content-Type: application/json" \
  -d '{"text":"thakkali 2kg, konjam vengayam, தக்காளி 1kg, प्याज"}'
```
`product_matcher.py` matches English names, Latin-script transliterations in
`common_spellings` (like `"thakkali"` → Tomato), and native Tamil/Hindi Unicode
names (`name_ta`, `name_hi`), while extracting numeric `quantity_hint` values.

## Optional LLM for the Market Assistant & Tier-3 Text-to-SQL

By default, `POST /api/vendors/<id>/assistant` answers questions deterministically
from live profit, 7-day wastage, anomaly detection, Hybrid RAG, and Text-to-SQL tools.
To enable live generative synthesis and LLM-backed Tier-3 Text-to-SQL:

**Option 1 — Google Gemini free tier (recommended):**
```env
GEMINI_API_KEY=your-google-ai-studio-key
GEMINI_MODEL=gemini-2.5-flash
```

**Option 2 — Local Ollama (matching `config.yaml`):**
```bash
OLLAMA_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5-coder:3b
```

## Persistent Photo Storage (Cloudflare R2 / AWS S3)

By default, uploaded produce photos are saved to `UPLOAD_DIR` (`instance/uploads/`). For ephemeral cloud hosts like Render, set these environment variables (see `.env.example`) to store photos in **Cloudflare R2**:

```env
R2_BUCKET=your-r2-bucket-name
R2_ACCOUNT_ID=your-cloudflare-account-id
R2_PUBLIC_URL=https://pub-xxxxxxxxxxxxxxxx.r2.dev
R2_ACCESS_KEY_ID=your-r2-access-key-id
R2_SECRET_ACCESS_KEY=your-r2-secret-access-key
S3_PREFIX=veggie-photos
```

If `R2_PUBLIC_URL` is omitted for a private R2 bucket, the backend serves uploaded images via `/api/uploads/cloud/<key>`.

## Android APK (Capacitor + GitHub Actions)

`.github/workflows/android-apk.yml` automatically builds `frontend/` with `VITE_API_BASE=https://veggie-vendor-app.onrender.com/api`, syncs Capacitor (`frontend/android`), compiles `veggie-vendor.apk`, and publishes it to the `apk-latest` GitHub Release.
Make sure your Render backend's `CORS_ORIGINS` includes `https://localhost,http://localhost` so the Capacitor WebView can call the API.

## What's implemented vs. future enhancements

**Working:**
- Account registration/sign-in, shared Auth context, role-scoped vendor and customer workspaces
- Bilingual UI (`EN / தமிழ் / हिन्दी`) and Unicode + transliteration fuzzy product matching
- Vendor catalog management (pricing, stock tracking, availability toggles), order lifecycle (`pending` → `accepted` → `fulfilled` / `cancelled`) with automatic stock deduction and `DailyStock` / `Transaction` sync
- Daily P&L summary, copy-previous-day stock shortcut, and offline-first `IndexedDB` stock sync queue
- Customer pickup/delivery ordering, nearby GPS vendor discovery, UPI pay deep links (`upi://pay`), WhatsApp order sharing (`wa.me`), voice-to-list input (Web Speech API), and "Tomorrow's list" pre-orders
- Scannable vendor cart QR codes (`/api/vendors/<id>/qr.svg`), persistent produce photo uploads (`/api/vendors/<id>/photos` with local disk, Cloudflare R2, or AWS S3 storage), idempotent schema migrations, optional pagination, de-duplicated procurement forecasting (heuristic + pure-Python Ridge ML), Market Assistant Q&A, Swagger docs, CI workflow, and backend/frontend test suites

**Future enhancements:**
- External WhatsApp Business webhook integration and push notifications
- Databricks / PySpark batch analytics pipeline
