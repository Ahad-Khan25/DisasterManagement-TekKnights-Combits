"""Shared unit-test customer & stakeholder fixture loader (keeps production data/seed/* 100% free of dummy contacts)."""
import json, os, tempfile
from src.shop import db

TEST_PHONE = "+92-300-9876543"
TEST_UNKNOWN_PHONE = "+92-321-8765432"


def seed_test_contacts(conn):
    tf = tempfile.NamedTemporaryFile("w", suffix="_customers.json", delete=False, encoding="utf-8")
    json.dump([{
        "phone": TEST_PHONE,
        "name": "Regular Test Customer",
        "segment": "household",
        "credit_limit": 5000,
        "credit_balance": 1200,
        "is_known": 1,
        "past_orders": [{
            "order_id": "ORD-HIST-1",
            "status": "delivered",
            "payment_mode": "credit",
            "created_at": "2026-12-02T09:30:00Z",
            "lines": [
                {"sku": "RICE-01", "qty": 2, "unit": "kg", "generic_term": "chawal"},
                {"sku": "MILK-01", "qty": 1, "unit": "pack", "generic_term": "doodh"},
            ],
        }],
    }], tf)
    tf.close()
    try:
        db.load_seed_file(conn, tf.name)
    finally:
        os.remove(tf.name)

    db.upsert_stakeholder_directory(conn, [
        {"phone": "+92-301-9876541", "name": "Test Owner", "role": "owner", "whatsapp_status": "active"},
        {"phone": "+92-312-9876542", "name": "Test Operator", "role": "operator", "whatsapp_status": "active"},
        {"phone": "+92-345-9876544", "name": "SMS Supplier", "role": "provider", "whatsapp_status": "no_whatsapp"},
    ])
