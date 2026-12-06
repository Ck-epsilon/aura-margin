-- 011：邮件建单的默认语言对。收信建出来的任务不再写死英译中。

ALTER TABLE mail_accounts ADD COLUMN default_source_lang TEXT NOT NULL DEFAULT 'en';
ALTER TABLE mail_accounts ADD COLUMN default_target_lang TEXT NOT NULL DEFAULT 'zh';
