-- 0036: connections (#245). Where a client's `http_post` steps send, by the name the workflow
-- gives (`erp`): its URL and secret, set by a platform owner in the console, sealed with
-- zm_api.secrets (SECRETS_ENCRYPTION_KEY): `{url, kind: hmac | bearer, secret}`. The agent never
-- reads this table, and the workflow never holds any of it.
create table app.connections (
  key        text primary key,
  sealed     bytea not null,
  updated_at timestamptz not null default now()
);
