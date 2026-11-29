-- Read-only summary of registered accounts in SQL (safe without --yes).
SELECT id, name, phone, role, created_at
FROM users
ORDER BY id ASC;
