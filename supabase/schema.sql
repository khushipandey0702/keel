-- Keel schema

create table if not exists user_projects (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  project_name text not null,
  goal text,
  profile jsonb,
  cleaning_plan jsonb,
  created_at timestamptz not null default now()
);

create table if not exists messages (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references user_projects(id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null,
  created_at timestamptz not null default now()
);

create table if not exists data_contracts (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references user_projects(id) on delete cascade,
  contract jsonb not null,
  created_at timestamptz not null default now()
);

create table if not exists usage_daily (
  user_id uuid not null references auth.users(id) on delete cascade,
  day date not null,
  calls int not null default 0,
  primary key (user_id, day)
);

create index if not exists idx_projects_user on user_projects(user_id);
create index if not exists idx_messages_project on messages(project_id);
create index if not exists idx_contracts_project on data_contracts(project_id);

alter table user_projects enable row level security;
alter table messages enable row level security;
alter table data_contracts enable row level security;
alter table usage_daily enable row level security;

drop policy if exists "own projects" on user_projects;
create policy "own projects" on user_projects for all
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "own messages" on messages;
create policy "own messages" on messages for all
  using (exists (
    select 1 from user_projects p
    where p.id = messages.project_id and p.user_id = auth.uid()
  ))
  with check (exists (
    select 1 from user_projects p
    where p.id = messages.project_id and p.user_id = auth.uid()
  ));

drop policy if exists "own contracts" on data_contracts;
create policy "own contracts" on data_contracts for all
  using (exists (
    select 1 from user_projects p
    where p.id = data_contracts.project_id and p.user_id = auth.uid()
  ))
  with check (exists (
    select 1 from user_projects p
    where p.id = data_contracts.project_id and p.user_id = auth.uid()
  ));

drop policy if exists "own usage" on usage_daily;
create policy "own usage" on usage_daily for select
  using (auth.uid() = user_id);

create or replace function bump_usage(p_user uuid, p_limit int)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  new_calls int;
begin
  insert into usage_daily (user_id, day, calls)
  values (p_user, (now() at time zone 'utc')::date, 1)
  on conflict (user_id, day)
  do update set calls = usage_daily.calls + 1
  returning calls into new_calls;
  return new_calls <= p_limit;
end;
$$;

revoke all on function bump_usage(uuid, int) from public, anon, authenticated;
grant execute on function bump_usage(uuid, int) to service_role;
