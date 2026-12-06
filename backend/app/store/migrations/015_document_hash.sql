-- 015：文档内容指纹，用于上传去重。

ALTER TABLE documents ADD COLUMN content_hash TEXT NOT NULL DEFAULT '';
