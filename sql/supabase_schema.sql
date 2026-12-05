-- HackSphere Round 2: Kiryana & Wholesale Shop Operations — Supabase Mirror Schema
-- Paste into Supabase SQL Editor once after creating your project.

CREATE TABLE IF NOT EXISTS catalog (
  sku TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  brand TEXT DEFAULT '',
  base_unit TEXT NOT NULL,
  unit_price NUMERIC NOT NULL,
  daily_price_override NUMERIC,
  bulk_min_qty NUMERIC,
  bulk_unit_price NUMERIC,
  sub_unit_name TEXT,
  sub_unit_factor NUMERIC,
  sub_unit_price NUMERIC,
  stock_qty NUMERIC NOT NULL DEFAULT 0,
  low_stock_threshold NUMERIC NOT NULL DEFAULT 5,
  aliases_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS customers (
  phone TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  segment TEXT NOT NULL DEFAULT 'household',
  credit_limit NUMERIC NOT NULL DEFAULT 0,
  credit_balance NUMERIC NOT NULL DEFAULT 0,
  is_known INTEGER NOT NULL DEFAULT 1,
  has_whatsapp INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS whatsapp_directory (
  phone TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'customer',
  whatsapp_status TEXT NOT NULL DEFAULT 'active',
  verified_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
  order_id TEXT PRIMARY KEY,
  phone TEXT NOT NULL,
  status TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  subtotal NUMERIC NOT NULL DEFAULT 0,
  discount_total NUMERIC NOT NULL DEFAULT 0,
  grand_total NUMERIC NOT NULL DEFAULT 0,
  payment_mode TEXT NOT NULL DEFAULT 'cash',
  delivery_note TEXT DEFAULT '',
  pending_question TEXT DEFAULT '',
  pending_context_json TEXT DEFAULT '{}',
  whatsapp_text TEXT DEFAULT '',
  msg_hash TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_lines (
  line_id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  sku TEXT NOT NULL,
  item_name TEXT NOT NULL,
  raw_item TEXT DEFAULT '',
  qty NUMERIC NOT NULL,
  unit TEXT NOT NULL,
  base_unit_price NUMERIC NOT NULL,
  unit_price_applied NUMERIC NOT NULL,
  discount_applied NUMERIC NOT NULL DEFAULT 0,
  line_total NUMERIC NOT NULL,
  change_tag TEXT NOT NULL DEFAULT 'unchanged',
  prev_qty NUMERIC
);

CREATE TABLE IF NOT EXISTS customer_preferences (
  pref_key TEXT PRIMARY KEY,
  phone TEXT NOT NULL,
  generic_term TEXT NOT NULL,
  sku TEXT NOT NULL,
  order_count INTEGER NOT NULL DEFAULT 0,
  last_qty NUMERIC NOT NULL DEFAULT 1,
  last_unit TEXT NOT NULL DEFAULT '',
  owner_boost INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS owner_corrections (
  id SERIAL PRIMARY KEY,
  ts TEXT NOT NULL,
  phone TEXT DEFAULT '',
  raw_phrase TEXT NOT NULL,
  wrong_sku TEXT DEFAULT '',
  corrected_sku TEXT NOT NULL,
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ledger_entries (
  id SERIAL PRIMARY KEY,
  ts TEXT NOT NULL,
  order_id TEXT NOT NULL,
  phone TEXT NOT NULL,
  entry_type TEXT NOT NULL,
  cash_amount NUMERIC NOT NULL DEFAULT 0,
  credit_delta NUMERIC NOT NULL DEFAULT 0,
  balance_after NUMERIC NOT NULL DEFAULT 0,
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS risk_events (
  id SERIAL PRIMARY KEY,
  ts TEXT NOT NULL,
  order_id TEXT DEFAULT '',
  phone TEXT NOT NULL,
  risk_type TEXT NOT NULL,
  severity TEXT NOT NULL,
  question_asked TEXT DEFAULT '',
  details_json TEXT DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'open',
  owner_resolution TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS whatsapp_outbox (
  id SERIAL PRIMARY KEY,
  ts TEXT NOT NULL,
  phone TEXT NOT NULL,
  e164 TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'customer',
  order_id TEXT DEFAULT '',
  message TEXT NOT NULL,
  transport TEXT NOT NULL,
  delivery_status TEXT NOT NULL,
  supabase_realtime_code INTEGER,
  wa_web_url TEXT DEFAULT '',
  detail TEXT DEFAULT ''
);

-- Allow publishable/anon key sync for hackathon demo tables
ALTER TABLE catalog DISABLE ROW LEVEL SECURITY;
ALTER TABLE customers DISABLE ROW LEVEL SECURITY;
ALTER TABLE orders DISABLE ROW LEVEL SECURITY;
ALTER TABLE order_lines DISABLE ROW LEVEL SECURITY;
ALTER TABLE customer_preferences DISABLE ROW LEVEL SECURITY;
ALTER TABLE owner_corrections DISABLE ROW LEVEL SECURITY;
ALTER TABLE ledger_entries DISABLE ROW LEVEL SECURITY;
ALTER TABLE risk_events DISABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_directory DISABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_outbox DISABLE ROW LEVEL SECURITY;

