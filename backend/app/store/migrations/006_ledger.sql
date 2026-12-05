-- 006：收款账本。金额整数分；报价时的汇率与收款时的汇率分开记。

ALTER TABLE jobs ADD COLUMN final_total_cents INTEGER NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN currency TEXT NOT NULL DEFAULT 'CNY';
ALTER TABLE jobs ADD COLUMN fx_rate_to_cny REAL NOT NULL DEFAULT 1.0;
ALTER TABLE jobs ADD COLUMN delivered_at TEXT;
ALTER TABLE jobs ADD COLUMN due_date TEXT;

CREATE TABLE payments (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id        TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  amount_cents  INTEGER NOT NULL,
  currency      TEXT NOT NULL DEFAULT 'CNY',
  fx_rate_to_cny REAL NOT NULL DEFAULT 1.0,
  method        TEXT NOT NULL DEFAULT '',
  received_at   TEXT NOT NULL,
  receipt_path  TEXT NOT NULL DEFAULT '',
  note          TEXT NOT NULL DEFAULT '',
  created_at    TEXT NOT NULL
);

CREATE INDEX idx_payments_job ON payments(job_id);
