# Veggie Vendor

A full-stack vendor and customer application for local produce businesses, combining a React PWA + Android (Capacitor) frontend, a Flask REST API, a FastAPI + LangGraph + MCP AI Agent Service, and a hybrid cloud database architecture (**MongoDB Atlas + Turso**).

## Key Features
- **Vendor daily operations:** Daily purchase/sale entry (`DailyStock`) with automatic cost, revenue, profit/loss, "copy yesterday's items", and an offline-first `IndexedDB` PWA sync queue.
- **Demand aggregation loop:** Buyers submit "Tomorrow's list" via typed text or voice input (English, Tamil, Hindi, or Latin transliterations like `thakkali 2kg`) → fuzzy matcher parses items & quantities → blended with de-duplicated walk-in demand (heuristic or pure-Python Ridge ML forecaster once 21+ days of history exist) → vendor procurement list with wastage risk and purchase ranges.
- **Order & payment lifecycle:** Pickup/delivery ordering (`pending` → `accepted` → `fulfilled` / `cancelled`) with automatic stock deduction, `DailyStock` + `Transaction` sync, real-time **Inbox + Push Notifications + optional WhatsApp/SMS alerts** (booking confirmation, vendor new-order alert, accepted, delivered, payment receipt, cancellation, pre-order updates, and direct order notes), UPI pay deep links (`upi://pay`), and WhatsApp order sharing (`wa.me`).
- **Multilingual & mobile-first:** `EN / தமிழ் / हिन्दी` UI, scannable vendor cart QR codes (`/api/vendors/<id>/qr.svg`), nearby GPS vendor discovery, persistent stall photo uploads, PWA installability, and Capacitor Android packaging (`frontend/android`).
- **AI Copilot & Analytics:** LangGraph `StateGraph` copilot with SSE streaming, human-in-the-loop (`interrupt()`/resume) pre-order confirmation, Hybrid RAG (dense embeddings + keyword + RRF), 3-tier guarded Text-to-SQL, statistical anomaly detection, PII masking, golden evaluation harness, and an MCP Streamable HTTP server (`/mcp`).

---

## Tools, Websites & Services Used (What Goes Where)

| Tool / Website | Category | What Details / Data Are Stored or Handled There | Key Config / Files |
| :--- | :--- | :--- | :--- |
| **[MongoDB Atlas](https://cloud.mongodb.com/)** (`mongodb+srv://...`) | Cloud NoSQL Database | **User, customer & vendor identity details:** `users` (login, phone, password hash, role), `buyers` (customer profiles & preferred vendor), `vendors` (stall name, GPS, hours, category, UPI ID, availability), and `counters`. | `MONGODB_URI`, `MONGODB_DB`, [backend/mongo_store.py](backend/mongo_store.py) |
| **[Turso](https://turso.tech/)** (`libsql://...`) | Cloud SQLite (libSQL) Database | **Buying, selling & profit/loss transactional details:** `products`, `vendor_products` (listings, prices, stock), `daily_stock` (purchase cost, sales revenue, profit/loss), `orders`, `order_items`, `demand_requests` (pre-orders), `transactions` (UPI/cash logs), `vendor_photos` metadata, and `knowledge_chunks` (plus lightweight SQL mirror rows for foreign-key joins). | `DATABASE_URL`, `TURSO_AUTH_TOKEN`, [backend/turso_dbapi.py](backend/turso_dbapi.py) |
| **[Bitwarden Secrets Manager](https://vault.bitwarden.com/)** | Cloud Secrets Vault | **Encrypted runtime/CI secrets** (`TURSO_AUTH_TOKEN`, `MONGODB_URI`, `JWT_SECRET_KEY`, `GEMINI_API_KEY`) managed outside Git (paired with `BW_ACCESS_TOKEN` / `bitwarden/sm-action@v2` for CI/CD). Non-secret settings remain in local `.env`. | `BW_ACCESS_TOKEN` |
| **[Google AI Studio (Gemini)](https://aistudio.google.com/)** | LLM & Vision AI (Free Tier) | **Intent Mode for Chat, Vision Camera Scanning (vegetable photos & handwritten mandi bills), and Tier-3 Text-to-SQL** using `gemini-2.5-flash`. Optional — chat/assistant fall back cleanly offline. | `GEMINI_API_KEY`, `GEMINI_MODEL`, [backend/llm_provider.py](backend/llm_provider.py), [backend/vision_scanner.py](backend/vision_scanner.py) |
| **[Groq Whisper](https://console.groq.com/)** | Speech-to-Text AI | **Noisy-market voice transcription (`whisper-large-v3-turbo`)** for English, Tamil, Hindi, Tanglish, and Hinglish (`MediaRecorder` -> `POST /api/voice/transcribe`, falling back to browser `SpeechRecognition` + Web Speech `speechSynthesis`). | `GROQ_API_KEY`, `GROQ_WHISPER_MODEL`, [backend/voice_transcribe.py](backend/voice_transcribe.py), [frontend/src/utils/voice.js](frontend/src/utils/voice.js) |
| **[Cloudflare R2](https://developers.cloudflare.com/r2/)** *(or AWS S3)* | Cloud Object Storage | **Vendor product images, payment QR uploads & stall photos** when `R2_BUCKET` / `S3_BUCKET` is configured (proxies private buckets at `/api/uploads/cloud/<key>` and falls back to local `UPLOAD_DIR` when unset). | `R2_BUCKET`, `R2_ACCOUNT_ID`, `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, [backend/storage.py](backend/storage.py) |
| **[Firebase Cloud Messaging (FCM)](https://firebase.google.com/)** | Mobile Push Notifications | **Real-time Android push alerts** paired with the persistent **In-App Inbox (`/api/messages`)** on every booking, order accept, delivery, payment receipt, cancellation, pre-order confirmation, and order note (`@capacitor/push-notifications` + FCM HTTP v1). | `FIREBASE_SERVICE_ACCOUNT_JSON`, `frontend/android/app/google-services.json`, [backend/fcm_push.py](backend/fcm_push.py), [backend/messaging.py](backend/messaging.py) |
| **[WhatsApp Cloud API](https://developers.facebook.com/docs/whatsapp/cloud-api) / [Twilio](https://www.twilio.com/)** *(optional)* | Automated SMS / WhatsApp | Branded alerts (`WHATSAPP_BUSINESS_NAME`), clickable live tracking links (`/track/<code>`), 1-tap customer opt-in (`WHATSAPP_BUSINESS_NUMBER`), and two-way incoming webhook (`/api/webhooks/whatsapp`) forwarding WhatsApp replies to the vendor inbox — works on Meta's free 24h service window without templates when `WHATSAPP_TEMPLATE_NAME` is blank. | `PUBLIC_APP_URL`, `WHATSAPP_BUSINESS_NAME`, `WHATSAPP_BUSINESS_NUMBER`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, [backend/messaging.py](backend/messaging.py) |
| **[GitHub & Actions](https://github.com/)** | Source Control & CI/CD | Automated backend `pytest` suite, WSGI import check, and frontend `npm test` + `npm run build` on push/PR. | [.github/workflows/ci.yml](.github/workflows/ci.yml) |
| **[Capacitor](https://capacitorjs.com/)** + Android | Mobile Packaging | Wraps the built Vite/React app (`frontend/dist`) into a native Android project (`com.veggievendor.app`) for APK/Play Store builds, alongside `vite-plugin-pwa` for browser install. | [frontend/capacitor.config.json](frontend/capacitor.config.json), `frontend/android/` |
| **PostgreSQL (`pgvector`) + Docker** *(optional)* | Local Container DB | Alternative all-in-one relational + `pgvector` database for `docker compose up --build` instead of Turso + MongoDB Atlas. | [docker-compose.yml](docker-compose.yml), [backend/alembic/](backend/alembic/) |
| **UPI (`upi://pay`) & WhatsApp (`wa.me`)** | Deep Links | Client-side customer payment launch and order summary sharing with zero payment gateway fees. | [frontend/src/pages/BuyerList.jsx](frontend/src/pages/BuyerList.jsx) |

### Tech Stack Summary
- **Backend API:** Python, Flask 3, Flask-SQLAlchemy, Flasgger (Swagger UI at `/api/docs/`), PyJWT, `httpx`, `pymongo`, `gunicorn`.
- **AI & Agent Service:** FastAPI, Uvicorn, Pydantic v2, LangGraph (`StateGraph` + HITL `interrupt()`), MCP (`mcp` Streamable HTTP), custom Hybrid RAG, Ridge ML & z-score anomaly detection.
- **Data Pipeline:** PySpark (`data_pipelines/pyspark_etl.py`) with pure-Python CSV → JSON fallback for rolling demand & wastage ETL.
- **Frontend & Mobile:** React 18, Vite 5, React Router v6, `vite-plugin-pwa` (Workbox), IndexedDB offline queue, Web Speech API, Capacitor Android.

---

## Repository Structure

```text
backend/
  app.py                  Flask REST API, auth, Swagger UI (/api/docs/), and hybrid DB orchestration
  wsgi.py                 Gunicorn entrypoint (runs migrations on startup)
  models.py               SQLAlchemy relational schema (Turso / SQLite / PostgreSQL)
  turso_dbapi.py          Pure-Python DB-API 2.0 driver over Turso Hrana v2 HTTP API (/v2/pipeline)
  mongo_store.py          MongoDB Atlas store for users, buyers (customers), and vendor profiles
  migrations.py           Idempotent schema migrations (SQLite/Turso & PostgreSQL pgvector)
  db_pipeline.py          Unified DB CLI (status, migrate, run-sql, delete-user, reset-users)
  sql/scripts/            SQL scripts for all DB data additions, updates, and inspections
  alembic/                Alembic migration environment and initial pgvector revision
  demand_prediction.py    De-duplicated heuristic + pure-Python Ridge ML demand forecaster
  anomaly_detector.py     Statistical wastage/demand z-score detector & forecast backtester
  product_matcher.py      Unicode + transliteration fuzzy matching (difflib) & quantity extraction
  knowledge_rag.py        Hybrid RAG (dense embeddings + keyword + RRF; pgvector or SQLite/Turso)
  text_to_sql.py          3-tier Text-to-SQL (alias match → semantic registry → guarded LLM SQL)
  pii_guard.py            PII redaction (phone, email, UPI, names) & read-only SQL/injection guardrails
  langgraph_agent.py      LangGraph StateGraph Market Copilot with SSE streaming & HITL resume
  llm_provider.py         Pluggable LLM router (Gemini, AWS Bedrock, Ollama, OpenAI, deterministic)
  mcp_server.py           MCP tool definitions exposed by agent_service
  eval_harness.py         Golden evaluation suite (NLP F1, RAG Hit@3/MRR, SQL safety, PII masking)
  qr_svg.py               Pure-Python ISO/IEC 18004 QR SVG generator for vendor cart deep links
  scheduler.py            Nightly analytics & knowledge-sync job (with Postgres advisory locking)
  storage.py              Photo storage adapter (local disk or AWS S3)
  tests/                  Pytest suites (test_api.py, test_product_matcher.py, test_ai_platform.py, test_db_pipeline.py)
  Dockerfile
agent_service/
  main.py                 Async FastAPI service with SSE copilot, Turso/SQL health check & /mcp mount
  Dockerfile
data_pipelines/
  pyspark_etl.py          PySpark batch ETL (windowed rolling sales/wastage) + pure-Python fallback
frontend/                 React (Vite + PWA + Capacitor Android) app
  capacitor.config.json   Capacitor config (com.veggievendor.app / Veggie Vendor)
  android/                Generated Android native project
  src/context/            AuthContext + LanguageContext (EN / தமிழ் / हिन्दी)
  src/utils/              IndexedDB offline stock queue & localization helpers
  src/pages/              Vendor workspace, Customer ordering & Tomorrow's list
  tests/                  Node unit tests (`npm test`)
  Dockerfile
.github/workflows/ci.yml  CI workflow for backend tests, wsgi check & frontend build
docker-compose.yml        Local PostgreSQL (pgvector) + backend + agent_service + frontend stack
```

---

## Configuration (`.env`)

Copy `.env.example` to `.env` for local development. `.env` is ignored by Git and should never be committed.

- **Local SQLite only (zero cloud setup):**
  ```env
  DATABASE_URL=sqlite:///veggie_app.db
  JWT_SECRET_KEY=replace-with-a-long-random-secret
  CORS_ORIGINS=http://localhost:5173
  VITE_API_BASE=/api
  ```
- **Cloud Hybrid Mode (Turso + MongoDB Atlas):**
  ```env
  DATABASE_URL=libsql://your-db-your-org.turso.io
  TURSO_AUTH_TOKEN=your-turso-database-token
  MONGODB_URI=mongodb+srv://<user>:<password>@<cluster>.mongodb.net/
  MONGODB_DB=veggie_vendor
  JWT_SECRET_KEY=replace-with-a-long-random-secret
  CORS_ORIGINS=http://localhost:5173
  VITE_API_BASE=/api
  ```

> **Note:** When `MONGODB_URI` is set (outside unit tests), `users`, `buyers`, and `vendors` are stored in MongoDB Atlas and mirrored lightly into Turso for relational joins, while all stock, profit/loss, orders, demand requests, and transactions are saved in Turso.

---

## Run Locally (No Docker)

### Quick start (using existing `backend/venv`)

Start the backend in one PowerShell terminal:
```powershell
cd backend
.\venv\Scripts\Activate.ps1
python app.py
```

*(Optional)* Start the FastAPI + MCP Agent Service in another terminal:
```powershell
cd agent_service
..\backend\venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 8000
```

Start the frontend in a separate PowerShell terminal:
```powershell
cd frontend
npm run dev   # or: npm start
```
Open `http://localhost:5173/`. Vite proxies `/api` to `127.0.0.1:5000` and `/agent` + `/mcp` to `127.0.0.1:8000`.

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

The backend runs at `http://127.0.0.1:5000` with Swagger docs at `http://127.0.0.1:5000/api/docs/`. On startup, schema migrations run automatically. All DB data additions or updates are executed strictly via `.sql` scripts in [backend/sql/scripts/](backend/sql/scripts/) using `db_pipeline.py run-sql --file ... --yes` (or the **Database Pipeline** GitHub Action):

```powershell
cd backend
.\venv\Scripts\python.exe db_pipeline.py run-sql --file sql/scripts/seed_chennai_vendors.sql --yes
```

---

## Run with Docker (PostgreSQL + pgvector)

```bash
docker compose up --build
```
This starts `pgvector/pgvector:pg16`, boots Gunicorn via `wsgi.py`, starts `agent_service` on `:8000`, and serves the built frontend on `:5173`. To apply sample data via SQL on a fresh Docker setup:

```bash
docker compose exec backend python db_pipeline.py run-sql --file sql/scripts/seed_chennai_vendors.sql --yes
```

---

## Mobile App Build (PWA & Capacitor Android)

- **PWA:** Built-in via `vite-plugin-pwa` (`manifest.webmanifest` + Workbox offline caching + IndexedDB stock queue). Once hosted over HTTPS, users can install it directly from Chrome/Safari.
- **Android (Capacitor + FCM Push Notifications):**
  1. Copy your Firebase Android config into [frontend/android/app/google-services.json](frontend/android/app/google-services.json) (e.g., from `E:\google-services (1).json`), and set `FIREBASE_SERVICE_ACCOUNT_JSON` on the backend to send push alerts.
  2. **Cloud APK build (GitHub Actions — no local Android Studio required):** Push to `main` or run the **CI** workflow manually (`workflow_dispatch`) in GitHub Actions with an optional `vite_api_base` input (e.g., `https://your-backend.onrender.com/api` or set repository variable `VITE_API_BASE`), then download the **`veggie-vendor-debug-apk`** (`app-debug.apk`) artifact.
  3. **Local APK build:**
  ```powershell
  cd frontend
  npm run build
  npx cap sync android
  npx cap open android   # Build APK/AAB in Android Studio (point VITE_API_BASE to your live HTTPS backend)
  ```

---

## Run the Tests

Backend (`26` tests total — `25` pass directly on Windows Python 3.14; see note below):
```powershell
cd backend
.\venv\Scripts\python.exe -m pytest tests/ -v
```
*(Note: on Windows with Python 3.14 + `aiosqlite 0.22.1`, `test_alembic_and_fastapi_agent_service_mcp_scheduler_and_etl` can hang on `aiosqlite.connect(":memory:")`; exclude it locally with `-k "not test_alembic_and_fastapi_agent_service_mcp_scheduler_and_etl"` if needed. In CI on Linux Python 3.12 all 26 tests run.)*

Frontend (`4` unit tests + production build):
```powershell
cd frontend
npm test
npm run build
```

---

## Try the Fuzzy Product Matcher

```bash
curl -X POST http://127.0.0.1:5000/api/match-products \
  -H "Content-Type: application/json" \
  -d '{"text":"thakkali 2kg, konjam vengayam, தக்காளி 1kg, प्याज"}'
```

## Optional LLM Providers

By default, `POST /api/vendors/<id>/assistant` answers deterministically from live profit, 7-day wastage, anomaly detection, Hybrid RAG, and Text-to-SQL tools. To enable generative synthesis and Tier-3 Text-to-SQL, set one of:
- **Google Gemini:** `GEMINI_API_KEY` + `GEMINI_MODEL=gemini-2.5-flash`
- **Local Ollama:** `OLLAMA_URL=http://127.0.0.1:11434` + `OLLAMA_MODEL=qwen2.5-coder:3b` (matching [config.yaml](config.yaml))
- **AWS Bedrock:** `BEDROCK_MODEL_ID` + AWS credentials
- **OpenAI-compatible:** `OPENAI_API_KEY` + `OPENAI_MODEL`

### Optional semantic RAG embeddings

Hybrid RAG uses the deterministic local hash embedder by default. To use Amazon Titan Text Embeddings V2, set `BEDROCK_EMBEDDING_MODEL_ID=amazon.titan-embed-text-v2:0` and configure AWS credentials plus `AWS_REGION`. The integration requests 256-dimensional normalized vectors, masks phone/email/UPI patterns before sending text to Bedrock, and reports provider errors rather than silently reverting to local vectors. Existing knowledge chunks are re-embedded when switching between the local 128-dimensional and Bedrock 256-dimensional backends. PostgreSQL deployments apply the matching `embedding_vec_256` column migration automatically; SQLite/Turso keep vectors in the JSON column.

The evaluation response includes provider and evaluation-version provenance. The PySpark and Python ETL runners validate required columns, dates, IDs, and non-negative numeric inputs; each writes a `.provenance.json` sidecar containing the input SHA-256, row count, run timestamp, and quality-check results.
