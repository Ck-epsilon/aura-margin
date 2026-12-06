-- 013：报价状态与有效期、收款作废、按文档计数口径。

ALTER TABLE quotes ADD COLUMN status TEXT NOT NULL DEFAULT 'draft';
ALTER TABLE quotes ADD COLUMN valid_until TEXT NOT NULL DEFAULT '';

ALTER TABLE payments ADD COLUMN voided_at TEXT NOT NULL DEFAULT '';
ALTER TABLE payments ADD COLUMN void_reason TEXT NOT NULL DEFAULT '';

ALTER TABLE documents ADD COLUMN counting_rule_id TEXT;
