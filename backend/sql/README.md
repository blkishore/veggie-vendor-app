# SQL Scripts & Versioned Migrations

- **`migrations/`**: Put incremental numbered schema `.sql` files here starting from `012_` (since `001`–`011` live in `backend/migrations.py`).
  Every `.sql` file in `migrations/` runs automatically in filename order during `python backend/db_pipeline.py migrate`, GitHub Actions `migrate`, and server startup (`wsgi.py`), and is recorded in `schema_migrations` so it never runs twice.
- **`scripts/`**: Put reusable read-only queries or admin SQL scripts here, and run them with:
  ```powershell
  backend\venv\Scripts\python.exe backend\db_pipeline.py run-sql --file backend\sql\scripts\inspect_counts.sql
  ```
  Scripts containing `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `ALTER`, or `DROP` require `--yes` (or `confirm: RUN_SQL` in GitHub Actions).
  Note: In Dual-DB mode (`MONGODB_URI` set), use `db_pipeline.py delete-user` or `reset-users` so MongoDB (`users`, `vendors`, `buyers`) and Turso stay in sync.
