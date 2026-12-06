-- 004：模型调用缓存。同样的提示词不重复花钱。

CREATE TABLE llm_cache (
  key        TEXT PRIMARY KEY,
  response   TEXT NOT NULL,
  created_at TEXT NOT NULL
);
