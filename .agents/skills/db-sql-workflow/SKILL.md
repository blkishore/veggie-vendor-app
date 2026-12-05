---
name: db-sql-workflow
description: >-
  Strict SQL-only workflow for adding, updating, inspecting, or migrating data
  and schemas in Veggie Vendor's hybrid database (Turso libSQL / SQLite /
  PostgreSQL + MongoDB Atlas). Use whenever asked to add data, modify DB rows,
  write migrations, run SQL scripts, check DB status, or reset test accounts.
---

# Database & SQL-Only Workflow

## Core Rule: SQL Scripts Only for DB Data
- **Never** write Python code (`seed*.py`, startup `seed_demo_data()`, or inline ORM scripts) to add or mutate DB data.
- Author all data additions, sample rows, backfills, or data fixes as **idempotent `.sql` scripts** inside `backend/sql/scripts/`.
- Execute `.sql` scripts exclusively through `backend/db_pipeline.py run-sql` (or the **Database Pipeline** GitHub Action).

## Script Writing Standards
1. **Idempotent & non-destructive by default:**
   - Guard `INSERT` statements with `WHERE NOT EXISTS (...)` or unique constraints so re-running never duplicates rows or overwrites live user data unless explicitly requested.
   - Never run destructive `DELETE` scripts (`clear_user_data.sql`) against live DBs without explicit user confirmation.
2. **Cross-dialect SQL compatibility** (`SQLite`, `Turso libSQL`, `PostgreSQL`):
   - End every top-level statement cleanly with `;` (`migrations.split_sql_statements` handles `--` comments, `/* ... */` blocks, and single-quoted string literals).
   - Use standard SQL types/functions where possible (`CURRENT_TIMESTAMP`, `CURRENT_DATE`, `TRUE`/`FALSE`, `INSERT INTO ... SELECT ... WHERE NOT EXISTS (...)`).
   - Do not use SQLite-only pragma hacks inside reusable data scripts.
3. **Dual-DB (`MONGODB_URI`) note:**
   - Users, vendor profiles, and buyer profiles use both SQL (`users`, `vendors`, `buyers`) and MongoDB Atlas (`backend/mongo_store.py`).
   - Pure SQL scripts update the SQL database only; when inserting/deleting accounts that also require MongoDB visibility in dual-DB deployments, account for MongoDB synchronization (`mongo_store.sync_from_sql_records` / `db_pipeline.py delete-user`).

## CLI Commands (`backend/db_pipeline.py`)

Run from workspace root using the project virtualenv (`backend\venv\Scripts\python.exe`):

- **Check health, pending migrations, and counts (SQL + MongoDB):**
  ```powershell
  backend\venv\Scripts\python.exe backend\db_pipeline.py status
  backend\venv\Scripts\python.exe backend\db_pipeline.py status --json
  ```
- **Apply schema migrations (`backend/migrations.py` + `backend/sql/migrations/*.sql`) & MongoDB indexes:**
  ```powershell
  backend\venv\Scripts\python.exe backend\db_pipeline.py migrate
  ```
- **Run a read-only `.sql` script (`SELECT` queries work without `--yes`):**
  ```powershell
  backend\venv\Scripts\python.exe backend\db_pipeline.py run-sql --file sql/scripts/inspect_counts.sql
  backend\venv\Scripts\python.exe backend\db_pipeline.py run-sql --file sql/scripts/list_users.sql
  ```
- **Run a write/DDL `.sql` script (`--yes` is required; refused without it):**
  ```powershell
  backend\venv\Scripts\python.exe backend\db_pipeline.py run-sql --file sql/scripts/seed_chennai_vendors.sql --yes
  ```
- **Safe user removal / reset across MongoDB + SQL (only when explicitly requested):**
  ```powershell
  backend\venv\Scripts\python.exe backend\db_pipeline.py delete-user --phone 9840100001 --role all --yes
  backend\venv\Scripts\python.exe backend\db_pipeline.py reset-users --yes
  ```

## GitHub Actions Workflow (`.github/workflows/db-pipeline.yml`)
- Push/PR to `main` touching `backend/models.py`, `backend/migrations.py`, `backend/db_pipeline.py`, `backend/sql/**`, or `backend/tests/test_db_pipeline.py` automatically runs `tests/test_db_pipeline.py` against `sqlite:///:memory:`.
- Manual `workflow_dispatch` supports `action`: `status`, `migrate`, `run-sql`, `delete-user`, `reset-users` with confirmation values:
  - `run-sql` (write scripts): `confirm=RUN_SQL`, `sql_file=sql/scripts/<file>.sql`
  - `delete-user`: `confirm=DELETE`, `phone=<phone>`, `role=all|vendor|customer`
  - `reset-users`: `confirm=DELETE_ALL_USERS`

## Validation Checklist
After creating or modifying any `.sql` script or migration:
1. Add/update an idempotency test in `backend/tests/test_db_pipeline.py` verifying `--yes` gating (`yes=False` raises `ValueError`) and row counts across repeated runs.
2. Run:
   ```powershell
   backend\venv\Scripts\python.exe -m pytest backend\tests\test_db_pipeline.py -v
   ```
3. Update `backend/sql/README.md` if adding a new reusable script or convention.
