-- 014：翻译提示词预设、任务级覆盖、客户行业。

ALTER TABLE jobs ADD COLUMN prompt_preset TEXT NOT NULL DEFAULT '';
ALTER TABLE jobs ADD COLUMN prompt_text TEXT NOT NULL DEFAULT '';

ALTER TABLE clients ADD COLUMN industry TEXT NOT NULL DEFAULT '';
