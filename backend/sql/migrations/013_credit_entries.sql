-- Migration 013: Add customer credit ledger ("udhaar") table for vendor stalls
CREATE TABLE IF NOT EXISTS credit_entries (
    id INTEGER PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id),
    customer_name VARCHAR(120) NOT NULL,
    customer_phone VARCHAR(30),
    amount FLOAT NOT NULL,
    note VARCHAR(240),
    status VARCHAR(20) NOT NULL DEFAULT 'unpaid',
    paid_mode VARCHAR(20),
    paid_at TIMESTAMP,
    created_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_credit_entries_vendor_id ON credit_entries (vendor_id);
