-- 0035: imports from a sheet (S3-59). A client brings its work in progress: sites placed at their
-- real stage, people invited, list rows loaded. The sheet's parsed rows are kept on the import until
-- it runs, in batches, so a long sheet never runs in one request.
create table app.imports (
  id          uuid primary key default gen_random_uuid(),
  kind        text not null check (kind in ('cases', 'people', 'list')),
  target      text,                              -- the flow's key (cases) or the list's (list)
  file_name   text not null,
  headers     jsonb not null default '[]' check (jsonb_typeof(headers) = 'array'),
  sheet_rows  jsonb not null default '[]' check (jsonb_typeof(sheet_rows) = 'array'),
  mapping     jsonb,                             -- set by the last dry run
  status      text not null default 'ready'
              check (status in ('ready', 'running', 'done', 'undone')),
  total       int not null default 0,
  position    int not null default 0,            -- the next row to run
  imported    int not null default 0,
  skipped     int not null default 0,
  failed      int not null default 0,
  errors      jsonb not null default '[]' check (jsonb_typeof(errors) = 'array'),
  created_by  uuid not null,
  created_at  timestamptz not null default now(),
  finished_at timestamptz
);
create index imports_recent on app.imports (created_at desc);

-- a mapping kept for the next sheet of the same kind and target
create table app.import_mappings (
  kind       text not null,
  target     text not null default '',
  mapping    jsonb not null,
  updated_by uuid,
  updated_at timestamptz not null default now(),
  primary key (kind, target)
);

-- a case's row in the sheet: its ID there, unique per flow, so the same sheet run again skips it
alter table app.cases add column imported_ref text;
alter table app.cases add column import_id uuid references app.imports (id) on delete set null;
create unique index cases_imported_ref on app.cases (flow_key, imported_ref)
  where imported_ref is not null;
create index cases_import on app.cases (import_id) where import_id is not null;

alter table app.case_values add column import_id uuid references app.imports (id) on delete set null;
alter table app.list_rows add column import_id uuid references app.imports (id) on delete set null;

-- the stages a site finished before it came in, with the sheet's dates when it had them: the case
-- page, "reached" (zm_api.cases) and the warehouse's stage runs read them next to the engine's
create table app.case_stage_imports (
  case_id    uuid not null references app.cases (id) on delete cascade,
  stage      text not null,
  started_at timestamptz,
  ended_at   timestamptz,
  primary key (case_id, stage)
);

-- 0028's stage runs, with an imported stage as a completed run that ended on its sheet date, so a
-- site launched before it came in counts in its real month. A stage without an end date has no
-- run here: no month to count it in.
create or replace function app.wh_v2_stages(since timestamptz)
returns table (
  case_id         uuid,
  flow_key        text,
  release_version int,
  stage           text,
  run             int,
  started_at      timestamptz,
  ended_at        timestamptz,
  end_state       text,
  changed_at      timestamptz
)
language plpgsql stable set search_path = '' as $$
#variable_conflict use_column
begin
  return query
  select * from (
    select
      r.case_id,
      r.flow_key,
      r.release_version,
      r.stage,
      (row_number() over (partition by r.case_id, r.stage order by r.started_at, r.id))::int,
      r.started_at,
      r.ended_at,
      r.end_state,
      greatest(r.started_at, r.ended_at) as changed
    from (
      select
        c.id as case_id,
        c.flow_key,
        c.release_version,
        a.id_ as id,
        substr(a.act_id_, 6)::text as stage,  -- after `call_` or `skip_`
        a.start_time_ at time zone 'UTC' as started_at,
        case
          when a.act_type_ = 'exclusiveGateway' then a.start_time_ at time zone 'UTC'
          else a.end_time_ at time zone 'UTC'
        end as ended_at,
        case
          when a.act_type_ = 'exclusiveGateway' then 'skipped'
          when a.end_time_ is null then null
          when a.act_inst_state_ = 2 then coalesce(
            (
              select case x.action when 'skip' then 'skipped' when 'move' then 'moved'
                else 'closed' end
              from app.case_repairs x, jsonb_array_elements(x.cancelled) e
              where x.case_id = c.id and e ->> 'activity_instance_id' = a.id_
              limit 1
            ),
            'closed'
          )
          when exists (
            select 1 from operaton.act_hi_varinst v
            where v.proc_inst_id_ = a.call_proc_inst_id_
              and v.name_ = substr(a.act_id_, 6) || '_result' and v.text_ = 'rejected'
          ) then 'rejected'
          else 'completed'
        end as end_state
      from app.cases c
      cross join lateral (
        select c.process_instance_id as instance_id
        union
        select i.instance_id from app.case_instances i where i.case_id = c.id
      ) inst
      join operaton.act_hi_actinst a on a.root_proc_inst_id_ = inst.instance_id
      where (a.act_type_ = 'callActivity' and a.act_id_ like 'call\_%')
         or (
           a.act_type_ = 'exclusiveGateway' and a.act_id_ like 'skip\_%'
           and not exists (
             select 1 from operaton.act_hi_actinst u
             where u.root_proc_inst_id_ = a.root_proc_inst_id_
               and u.call_proc_inst_id_ = a.proc_inst_id_
               and a.proc_def_key_ = u.proc_def_key_ || '__' || substr(u.act_id_, 6)
           )
         )
      union all
      select
        c.id, c.flow_key, c.release_version, 'import:' || s.stage,
        s.stage, coalesce(s.started_at, s.ended_at), s.ended_at, 'completed'
      from app.case_stage_imports s join app.cases c on c.id = s.case_id
      where s.ended_at is not null
    ) r
  ) f
  where f.changed > since;
end $$;

revoke all on function app.wh_v2_stages(timestamptz) from public;
grant execute on function app.wh_v2_stages(timestamptz) to zm_api;
