# Project Rules & Engineering Conventions (`veggie-vendor-app`)

These workspace rules apply to all AI coding assistants working in `e:\veggie-vendor-app`. Always follow these conventions unless explicitly overridden by the user.

## 1. Repository Architecture
- `backend/`: Flask 3 REST API (`app.py`), SQLAlchemy models (`models.py`), Turso libSQL driver (`turso_dbapi.py`), MongoDB Atlas store (`mongo_store.py`), schema migrations (`migrations.py`), unified DB CLI (`db_pipeline.py`), and `.sql` files under `backend/sql/`.
- `agent_service/`: FastAPI + Uvicorn service (`main.py`) hosting LangGraph (`backend/langgraph_agent.py`) and MCP Streamable HTTP (`/mcp`).
- `frontend/`: React 18 + Vite PWA + Capacitor Android wrapper (`frontend/android/`).
- `data_pipelines/`: PySpark ETL (`pyspark_etl.py`) with pure-Python fallback.
- `.agents/skills/`: Tracked project runbooks (`db-sql-workflow`, `workspace-verification`, `pending-checklist`, `qa`). Load the relevant `SKILL.md` before executing tasks in those domains.

## 2. Strict SQL-Only Database Data Policy
- **NO Python DB data seeders or code-based data updaters.** Never create `seed*.py` scripts, `seed_demo_data()` startup hooks, or ad-hoc Python scripts to insert/update application data.
- **Data additions/changes:** Write idempotent `.sql` scripts in `backend/sql/scripts/` and execute them via:
  ```powershell
  backend\venv\Scripts\python.exe backend\db_pipeline.py run-sql --file sql/scripts/<script>.sql --yes
  ```
  (or via `.github/workflows/db-pipeline.yml` -> `action=run-sql`).
- **Schema changes:** Add numbered `.sql` files in `backend/sql/migrations/` (or coordinate with `backend/migrations.py`) and apply via `db_pipeline.py migrate`.
- **Dual-DB awareness:** When `MONGODB_URI` is set, users, vendors, and buyers live in MongoDB Atlas alongside Turso/SQLite SQL mirrors. Keep `db_pipeline.py status` green across both stores.
- See [`.agents/skills/db-sql-workflow/SKILL.md`](./.agents/skills/db-sql-workflow/SKILL.md) for the full runbook and SQL compatibility rules.

## 3. Verification Commands (Windows PowerShell)
- Backend Python interpreter: `backend\venv\Scripts\python.exe`
- Run full backend tests:
  ```powershell
  backend\venv\Scripts\python.exe -m pytest backend\tests -v
  ```
- Run DB pipeline tests only:
  ```powershell
  backend\venv\Scripts\python.exe -m pytest backend\tests\test_db_pipeline.py -v
  ```
- Frontend tests & production build (from `frontend/`):
  ```powershell
  npm test; if ($LASTEXITCODE -eq 0) { npm run build }
  ```
- **Windows shell rule:** This workspace runs Windows PowerShell 5.1. Do not use `&&`, `||`, or `rg` (use `; if ($LASTEXITCODE -eq 0) { ... }` and `Select-String`).
- See [`.agents/skills/workspace-verification/SKILL.md`](./.agents/skills/workspace-verification/SKILL.md) and [`.agents/skills/qa/SKILL.md`](./.agents/skills/qa/SKILL.md).

## 4. `.gitignore`, Secrets & Git Workflow
- **Tracked in Git:** `.agents/`, `AGENTS.md`, `backend/sql/`, source code, and CI/workflow definitions.
- **Must remain gitignored / never committed:** `CHECKLIST.md`, `.env`, `instance/`, `*.db`, `venv/`, `.venv/`, `node_modules/`, `dist/`, `__pycache__/`, `.pytest_cache/`, and any signing keys or API tokens.
- Keep `VERSION` and `frontend/package.json` version aligned when making mobile/app release changes.
- Verify relevant tests pass before committing and pushing changes to `origin/main`.

## 5. Auto-Maintained Local Checklist (`CHECKLIST.md`)
- `CHECKLIST.md` (at the workspace root, gitignored) is the running tracker for missed executions, deferred fixes, blocked external tasks, and post-deploy/device checks.
- **Whenever you spot a missed step, an unrun verification/SQL action, a side-effect fix that wasn't included yet, or an external check needed from the user**, automatically record it as `- [ ] **[Area]** ...` in `CHECKLIST.md`.
- Whenever an item in `CHECKLIST.md` is resolved and verified, mark it `- [x]` with brief context.
- See [`.agents/skills/pending-checklist/SKILL.md`](./.agents/skills/pending-checklist/SKILL.md) for format and maintenance rules.
