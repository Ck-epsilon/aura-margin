-- 016：邮件在应用内的已读状态。IMAP 的 \Seen 由收信逻辑负责，这里记"用户是否在界面看过"。

ALTER TABLE mail_messages ADD COLUMN read_at TEXT NOT NULL DEFAULT '';
