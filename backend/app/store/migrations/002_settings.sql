-- 002：键值偏好设置（导出字体等）。001 建库时漏了这张表。

CREATE TABLE settings (
  key        TEXT PRIMARY KEY,
  value      TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
