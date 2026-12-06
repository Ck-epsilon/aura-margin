-- 003：客户、报价规则、报价单。
-- 金额一律整数分；报价单是带快照的版本记录，规则改了不影响已出的报价。

CREATE TABLE clients (
  id         TEXT PRIMARY KEY,
  name       TEXT NOT NULL,
  email      TEXT NOT NULL DEFAULT '',
  notes      TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX idx_clients_name ON clients(name);

ALTER TABLE jobs ADD COLUMN client_id TEXT REFERENCES clients(id) ON DELETE SET NULL;

CREATE TABLE pricing_rules (
  id                    TEXT PRIMARY KEY,
  name                  TEXT NOT NULL,
  client_id             TEXT REFERENCES clients(id) ON DELETE CASCADE,
  currency              TEXT NOT NULL DEFAULT 'CNY',
  unit_type             TEXT NOT NULL DEFAULT 'per_1k_words',
  unit_price_cents      INTEGER NOT NULL DEFAULT 0,
  min_charge_cents      INTEGER NOT NULL DEFAULT 0,
  urgent_24h_multiplier REAL NOT NULL DEFAULT 1.5,
  urgent_48h_multiplier REAL NOT NULL DEFAULT 1.3,
  format_surcharge_rate REAL NOT NULL DEFAULT 0,
  payment_days          INTEGER NOT NULL DEFAULT 30,
  counting_rule_id      TEXT,
  is_default            INTEGER NOT NULL DEFAULT 0,
  created_at            TEXT NOT NULL,
  updated_at            TEXT NOT NULL
);

CREATE TABLE quotes (
  id                    TEXT PRIMARY KEY,
  job_id                TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  version               INTEGER NOT NULL,
  rule_id               TEXT,
  rule_name             TEXT NOT NULL DEFAULT '',
  currency              TEXT NOT NULL,
  unit_type             TEXT NOT NULL,
  unit_price_cents      INTEGER NOT NULL,
  units                 TEXT NOT NULL,
  counting_rule_id      TEXT,
  counting_rule_formula TEXT NOT NULL DEFAULT '',
  counts                TEXT NOT NULL DEFAULT '{}',
  base_cents            INTEGER NOT NULL DEFAULT 0,
  total_cents           INTEGER NOT NULL,
  urgency               TEXT NOT NULL DEFAULT 'normal',
  payment_days          INTEGER NOT NULL DEFAULT 30,
  note                  TEXT NOT NULL DEFAULT '',
  created_at            TEXT NOT NULL
);

CREATE INDEX idx_quotes_job ON quotes(job_id, version);
CREATE INDEX idx_jobs_client ON jobs(client_id);
