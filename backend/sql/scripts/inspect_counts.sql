-- Read-only row counts across Veggie Vendor SQL tables (safe without --yes).
SELECT 'users' AS table_name, COUNT(*) AS row_count FROM users
UNION ALL SELECT 'vendors', COUNT(*) FROM vendors
UNION ALL SELECT 'buyers', COUNT(*) FROM buyers
UNION ALL SELECT 'products', COUNT(*) FROM products
UNION ALL SELECT 'vendor_products', COUNT(*) FROM vendor_products
UNION ALL SELECT 'daily_stock', COUNT(*) FROM daily_stock
UNION ALL SELECT 'orders', COUNT(*) FROM orders
UNION ALL SELECT 'order_items', COUNT(*) FROM order_items
UNION ALL SELECT 'order_events', COUNT(*) FROM order_events
UNION ALL SELECT 'demand_requests', COUNT(*) FROM demand_requests
UNION ALL SELECT 'notifications', COUNT(*) FROM notifications
UNION ALL SELECT 'support_feedback', COUNT(*) FROM support_feedback
UNION ALL SELECT 'knowledge_chunks', COUNT(*) FROM knowledge_chunks;
