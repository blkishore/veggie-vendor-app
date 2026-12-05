---
name: workspace-verification
description: >-
  Standard test, build, .gitignore hygiene, Windows PowerShell command syntax,
  and pre-commit verification workflow for Veggie Vendor. Use before committing
  changes or when verifying backend, frontend, agent service, or CI readiness.
---

# Workspace Verification & Hygiene Workflow

## Windows Shell Environment (PowerShell 5.1)
- Chaining commands: never use `&&` or `||`. Use `; if ($LASTEXITCODE -eq 0) { ... }`.
- File search: `rg` may not be installed on Windows; use `Select-String` (`Get-ChildItem ... | Where-Object { $_.FullName -notmatch '\\venv\\|\\node_modules\\' } | Select-String ...`).
- Python path: always use `backend\venv\Scripts\python.exe` so dependencies match the project environment.

## `.gitignore` & Tracked vs Ignored Files
- **Tracked in Git:**
  - `AGENTS.md` and `.agents/` (so all AI tools and fresh clones share workspace skills and rules).
  - `backend/sql/migrations/` and `backend/sql/scripts/`.
  - `.github/workflows/` (`ci.yml`, `db-pipeline.yml`, `android-apk.yml`).
- **Must Stay Ignored in `.gitignore`:**
  - Local AI/developer checklist: `CHECKLIST.md` (managed per [pending-checklist](../pending-checklist/SKILL.md); never commit)
  - Secrets & env: `.env`
  - Android local SDK/JDK overrides: `frontend/android/local.properties` (never commit machine-local `org.gradle.java.home` into `frontend/android/gradle.properties` — it breaks Linux CI)
  - Local runtime state & SQLite DBs: `instance/`, `*.db` (`copilot_checkpoints.sqlite*`, `veggie_app.db`)
  - Python virtualenvs & caches: `venv/`, `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`
  - Frontend build/deps: `node_modules/`, `dist/`
- Before running `git add`, inspect `git status --short` to ensure no secrets, tokens, or local SQLite DB files are untracked-staged by mistake.

## Verification Commands (Aligned with `.github/workflows/ci.yml`)

### 1. Backend (`pytest` + WSGI sanity)
- Full backend suite (uses `sqlite:///:memory:` and deterministic LLM providers in tests):
  ```powershell
  backend\venv\Scripts\python.exe -m pytest backend\tests -v
  ```
- Targeted suites by marker (`backend/pytest.ini`: `smoke`, `regression`, `security`, `ai`):
  ```powershell
  backend\venv\Scripts\python.exe -m pytest backend\tests -m smoke -v
  ```
- WSGI import check (mirrors `ci.yml` `backend` job):
  ```powershell
  Push-Location backend; $env:DATABASE_URL="sqlite:///:memory:"; $env:JWT_SECRET_KEY="ci-secret"; .\venv\Scripts\python.exe -c "import wsgi; print(wsgi.app.name)"; Pop-Location
  ```

### 2. Frontend (`npm test` + `vite build`)
- Run unit tests (`node --test tests/*.test.mjs`) and verify production bundle:
  ```powershell
  Push-Location frontend; npm test; if ($LASTEXITCODE -eq 0) { npm run build }; Pop-Location
  ```

### 3. Pre-Commit & Push Checklist
1. Ensure database changes use `.sql` files in `backend/sql/` and pass `test_db_pipeline.py`.
2. Verify `git status --short` contains no `CHECKLIST.md`, `.env`, `*.db`, or temporary logs.
3. Log any deferred follow-ups or external checks in `CHECKLIST.md` (`[ ]`), and mark verified items done (`[x]`).
4. Run the relevant backend and/or frontend checks after final edits.
5. Commit with a clear conventional commit message and push to `origin/main` when ready.
