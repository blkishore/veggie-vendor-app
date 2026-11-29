-- Clears user accounts, profiles, and user-owned operational rows in FK-safe order.
-- Preserves catalog (`products`), RAG (`knowledge_chunks`), and `schema_migrations`.
-- Requires `--yes` locally or `confirm: RUN_SQL` in GitHub Actions.
-- Note: If MongoDB Atlas is enabled, prefer `db_pipeline.py reset-users --yes` so MongoDB clears too.

DELETE FROM order_events;
DELETE FROM order_items;
DELETE FROM orders;
DELETE FROM demand_requests;
DELETE FROM daily_stock;
DELETE FROM vendor_products;
DELETE FROM vendor_photos;
DELETE FROM transactions;
DELETE FROM notifications;
DELETE FROM device_tokens;
DELETE FROM password_reset_codes;
DELETE FROM support_feedback;
DELETE FROM buyers;
DELETE FROM vendors;
DELETE FROM users;
