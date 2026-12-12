-- 0034: working-day deadlines (issue 257).
-- `holidays`: days nobody works, edited by the client admin each year. `region` null is
-- company-wide; a key of `org.regions` applies only to cases in that region (`org.calendar`'s
-- region field), and only clients that set regions use it.
create table app.holidays (
  id      bigint generated always as identity primary key,
  date    date not null,
  name    text not null check (length(name) between 1 and 120),
  region  text
);
create unique index holidays_date_region on app.holidays (date, coalesce(region, ''));

-- `sla_adjusted`: each working-day SLA timer (an Operaton job) or task due date the worker set.
-- The worker only reads dormant ones from the engine, so this is the record of what it did and
-- when; a finished case's rows are small and harmless, like app.sla_notices (0022).
create table app.sla_adjusted (
  operaton_id text not null,                     -- the job id, or the task id for `due`
  kind        text not null,                     -- `due`, `esc<i>…`, `breach`
  due_at      timestamptz not null,
  at          timestamptz not null default now(),
  primary key (operaton_id, kind)
);
