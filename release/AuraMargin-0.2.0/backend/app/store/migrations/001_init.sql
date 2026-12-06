-- 001：任务、文档、分段与计数口径的最小骨架。
-- 金额与收款表在 M4 加入，此处不预留空表。

CREATE TABLE jobs (
  id            TEXT PRIMARY KEY,
  title         TEXT NOT NULL,
  client_name   TEXT NOT NULL DEFAULT '',
  status        TEXT NOT NULL DEFAULT 'NEW_INQUIRY',
  source_lang   TEXT NOT NULL DEFAULT 'en',
  target_lang   TEXT NOT NULL DEFAULT 'zh',
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);

CREATE TABLE documents (
  id          TEXT PRIMARY KEY,
  job_id      TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  role        TEXT NOT NULL DEFAULT 'source',
  filename    TEXT NOT NULL,
  rel_path    TEXT NOT NULL,
  format      TEXT NOT NULL,
  flags       TEXT NOT NULL DEFAULT '[]',
  created_at  TEXT NOT NULL
);

CREATE INDEX idx_documents_job ON documents(job_id);

CREATE TABLE segments (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id   TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  anchor        TEXT NOT NULL,
  seq_index     INTEGER NOT NULL,
  kind          TEXT NOT NULL,
  source_text   TEXT NOT NULL DEFAULT '',
  target_text   TEXT NOT NULL DEFAULT '',
  ai_draft_text TEXT NOT NULL DEFAULT '',
  note          TEXT,
  updated_at    TEXT NOT NULL,
  UNIQUE (document_id, anchor)
);

CREATE INDEX idx_segments_document ON segments(document_id, seq_index);

CREATE TABLE segment_revisions (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  segment_id  INTEGER NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
  revision_no INTEGER NOT NULL,
  text        TEXT NOT NULL,
  origin      TEXT NOT NULL,
  created_at  TEXT NOT NULL
);

CREATE INDEX idx_revisions_segment ON segment_revisions(segment_id, revision_no);

CREATE TABLE counting_rules (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  side        TEXT NOT NULL DEFAULT 'source',
  formula     TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  is_default  INTEGER NOT NULL DEFAULT 0,
  updated_at  TEXT NOT NULL
);

