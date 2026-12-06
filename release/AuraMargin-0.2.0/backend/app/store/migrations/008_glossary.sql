-- 008：术语表。同一个原文词只保留一条译法。

CREATE TABLE glossary (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  source_term TEXT NOT NULL,
  target_term TEXT NOT NULL,
  note        TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL
);

CREATE UNIQUE INDEX idx_glossary_source ON glossary(source_term);
