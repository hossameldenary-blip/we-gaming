create extension if not exists pgcrypto;

create type app_role as enum ('owner','branch_manager','cashier','employee','viewer');
create type session_status as enum ('running','paused','ended','cancelled');
create type operation_status as enum ('pending','processing','applied','failed','cancelled');

create table organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  created_at timestamptz not null default now()
);

create table branches (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id) on delete cascade,
  name text not null,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create table profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  organization_id uuid not null references organizations(id),
  display_name text not null,
  role app_role not null default 'viewer',
  is_active boolean not null default true
);

create table branch_memberships (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references profiles(id) on delete cascade,
  branch_id uuid not null references branches(id) on delete cascade,
  role app_role not null,
  unique(user_id, branch_id)
);

create table devices (
  id uuid primary key default gen_random_uuid(),
  branch_id uuid not null references branches(id) on delete cascade,
  local_id bigint,
  name text not null,
  category text not null default '',
  hourly_rate_cents bigint not null default 0,
  maintenance boolean not null default false,
  is_active boolean not null default true,
  updated_at timestamptz not null default now(),
  unique(branch_id, local_id)
);

create table sessions (
  id uuid primary key default gen_random_uuid(),
  branch_id uuid not null references branches(id) on delete cascade,
  device_id uuid not null references devices(id),
  local_id bigint,
  customer_name text not null default '',
  status session_status not null default 'running',
  started_at timestamptz not null,
  accumulated_seconds bigint not null default 0,
  charge_cents bigint not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table products (
  id uuid primary key default gen_random_uuid(),
  branch_id uuid not null references branches(id) on delete cascade,
  local_id bigint,
  name text not null,
  quantity integer not null default 0,
  purchase_price_cents bigint not null default 0,
  selling_price_cents bigint not null default 0,
  track_stock boolean not null default true,
  is_active boolean not null default true,
  updated_at timestamptz not null default now(),
  unique(branch_id, local_id)
);

create table operations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  branch_id uuid not null references branches(id),
  operation_id text not null,
  operation_type text not null,
  payload jsonb not null,
  status operation_status not null default 'pending',
  user_id uuid references profiles(id),
  created_at timestamptz not null default now(),
  applied_at timestamptz,
  error text,
  unique(branch_id, operation_id)
);

create table audit_log (
  id bigint generated always as identity primary key,
  organization_id uuid not null references organizations(id),
  branch_id uuid references branches(id),
  user_id uuid references profiles(id),
  action text not null,
  reference_type text not null default '',
  reference_id text,
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index idx_devices_branch on devices(branch_id);
create index idx_sessions_branch_status on sessions(branch_id,status);
create index idx_operations_branch_status on operations(branch_id,status);
create index idx_operations_created on operations(created_at desc);
create index idx_audit_created on audit_log(created_at desc);

alter table organizations enable row level security;
alter table branches enable row level security;
alter table profiles enable row level security;
alter table branch_memberships enable row level security;
alter table devices enable row level security;
alter table sessions enable row level security;
alter table products enable row level security;
alter table operations enable row level security;
alter table audit_log enable row level security;

create or replace function is_branch_member(target_branch uuid)
returns boolean language sql stable security definer as $$
  select exists (
    select 1 from branch_memberships bm
    where bm.branch_id = target_branch and bm.user_id = auth.uid()
  )
$$;

create policy branches_visible on branches
  for select using (is_branch_member(id));
create policy devices_branch_read on devices
  for select using (is_branch_member(branch_id));
create policy sessions_branch_read on sessions
  for select using (is_branch_member(branch_id));
create policy products_branch_read on products
  for select using (is_branch_member(branch_id));
create policy operations_branch_read on operations
  for select using (is_branch_member(branch_id));
create policy audit_branch_read on audit_log
  for select using (branch_id is null or is_branch_member(branch_id));
