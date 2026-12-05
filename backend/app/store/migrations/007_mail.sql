-- 007：邮箱账户与收信记录。邮件只做密码/授权码登录；OAuth2 留接口未接。

CREATE TABLE mail_accounts (
  id            TEXT PRIMARY KEY,
  email         TEXT NOT NULL,
  provider      TEXT NOT NULL DEFAULT 'custom',
  auth_kind     TEXT NOT NULL DEFAULT 'password',
  imap_host     TEXT NOT NULL DEFAULT '',
  imap_port     INTEGER NOT NULL DEFAULT 993,
  smtp_host     TEXT NOT NULL DEFAULT '',
  smtp_port     INTEGER NOT NULL DEFAULT 465,
  username      TEXT NOT NULL DEFAULT '',
  folder        TEXT NOT NULL DEFAULT 'INBOX',
  allow_senders TEXT NOT NULL DEFAULT '',
  keywords      TEXT NOT NULL DEFAULT '',
  last_uid      TEXT NOT NULL DEFAULT '',
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);

CREATE TABLE mail_messages (
  id          TEXT PRIMARY KEY,
  account_id  TEXT NOT NULL REFERENCES mail_accounts(id) ON DELETE CASCADE,
  message_id  TEXT NOT NULL,
  uid         TEXT NOT NULL DEFAULT '',
  sender      TEXT NOT NULL DEFAULT '',
  subject     TEXT NOT NULL DEFAULT '',
  received_at TEXT,
  status      TEXT NOT NULL DEFAULT 'ignored',
  job_id      TEXT REFERENCES jobs(id) ON DELETE SET NULL,
  reason      TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL,
  UNIQUE (account_id, message_id)
);
