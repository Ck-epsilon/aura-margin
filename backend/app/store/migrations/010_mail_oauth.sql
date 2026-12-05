-- 010：邮箱 OAuth2 需要的客户端 ID。

ALTER TABLE mail_accounts ADD COLUMN client_id TEXT NOT NULL DEFAULT '';
