-- 005：老底。批次可整体撤回；assets 按内容指纹去重；FTS 只存分词后的检索列。

CREATE TABLE asset_batches (
  id         TEXT PRIMARY KEY,
  root       TEXT NOT NULL,
  status     TEXT NOT NULL DEFAULT 'done',
  file_count INTEGER NOT NULL DEFAULT 0,
  pair_count INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE assets (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id    TEXT NOT NULL REFERENCES asset_batches(id) ON DELETE CASCADE,
  tier        TEXT NOT NULL,
  source_text TEXT NOT NULL DEFAULT '',
  target_text TEXT NOT NULL DEFAULT '',
  source_path TEXT NOT NULL DEFAULT '',
  source_hash TEXT NOT NULL,
  score       REAL,
  reviewed    INTEGER NOT NULL DEFAULT 0,
  blacklisted INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL
);

CREATE UNIQUE INDEX idx_assets_hash ON assets(source_hash);
CREATE INDEX idx_assets_batch ON assets(batch_id);

CREATE VIRTUAL TABLE assets_fts USING fts5(tokens);
