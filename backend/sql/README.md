# SQL Scripts & Versioned Migrations

All database data additions and updates must be performed via `.sql` scripts in `scripts/` (never via Python seeders or code-based DB update scripts).

- **`migrations/`**: Put incremental numbered schema `.sql` files here starting from `013_` (since `001`–`012` live in `backend/migrations.py`).
  Every `.sql` file in `migrations/` runs automatically in filename order during `python backend/db_pipeline.py migrate`, GitHub Actions `migrate`, and server startup (`wsgi.py`), and is recorded in `schema_migrations` so it never runs twice.
- **`scripts/`**: Put reusable read-only queries, data-seeding `.sql` scripts (e.g., `seed_chennai_vendors.sql`), or data-update `.sql` scripts here, and run them with:
  ```powershell
  backend\venv\Scripts\python.exe backend\db_pipeline.py run-sql --file sql/scripts/inspect_counts.sql
  ```
  Scripts containing `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `ALTER`, or `DROP` require `--yes` (or `confirm: RUN_SQL` in GitHub Actions `Database Pipeline`).
  Note: In Dual-DB mode (`MONGODB_URI` set), use `db_pipeline.py delete-user` or `reset-users` so MongoDB (`users`, `vendors`, `buyers`) and Turso stay in sync.
