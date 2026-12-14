create extension if not exists pgcrypto;

alter table public.activation_codes
  add column if not exists tenant_id uuid,
  add column if not exists branch_id uuid,
  add column if not exists role text not null default 'owner',
  add column if not exists label text not null default '',
  add column if not exists expires_at timestamptz,
  add column if not exists max_devices integer not null default 1,
  add column if not exists revoked_at timestamptz,
  add column if not exists created_at timestamptz not null default now(),
  add column if not exists created_by uuid,
  add column if not exists code_hash text;

do $$
begin
  if not exists (select 1 from pg_constraint where conname='activation_codes_role_check') then
    alter table public.activation_codes
      add constraint activation_codes_role_check
      check (role in ('owner','staff','customer'));
  end if;
end $$;

do $$
begin
  begin
    alter table public.activation_codes
      add constraint activation_codes_branch_fk
      foreign key (branch_id) references public.branches(id) on delete cascade;
  exception when duplicate_object then null; when others then null; end;
end $$;

create index if not exists idx_activation_codes_branch on public.activation_codes(branch_id);
create index if not exists idx_activation_codes_tenant on public.activation_codes(tenant_id);

create table if not exists public.device_sessions (
  id uuid primary key default gen_random_uuid(),
  activation_code_id uuid references public.activation_codes(id) on delete set null,
  device_fingerprint text not null,
  role text not null check (role in ('owner','staff','customer')),
  tenant_id uuid,
  branch_id uuid,
  token_hash text not null,
  created_at timestamptz not null default now(),
  last_seen_at timestamptz not null default now(),
  revoked_at timestamptz
);
create index if not exists idx_device_sessions_fingerprint on public.device_sessions(device_fingerprint);
create index if not exists idx_device_sessions_code on public.device_sessions(activation_code_id);
create index if not exists idx_device_sessions_token on public.device_sessions(token_hash);

create table if not exists public.licensing_audit (
  id bigint generated always as identity primary key,
  tenant_id uuid,
  branch_id uuid,
  actor_type text not null,
  actor_id text,
  action text not null,
  target_type text not null default '',
  target_id text,
  details jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists idx_licensing_audit_created on public.licensing_audit(created_at desc);
create index if not exists idx_licensing_audit_tenant on public.licensing_audit(tenant_id);

create table if not exists public.activation_attempts (
  id bigint generated always as identity primary key,
  device_fingerprint text not null,
  success boolean not null default false,
  reason text,
  created_at timestamptz not null default now()
);
create index if not exists idx_activation_attempts_fp_time
  on public.activation_attempts(device_fingerprint, created_at desc);

alter table public.activation_codes enable row level security;
alter table public.device_sessions enable row level security;
alter table public.licensing_audit enable row level security;
alter table public.activation_attempts enable row level security;

do $$
declare r record;
begin
  for r in (select policyname, tablename from pg_policies
            where schemaname='public' and tablename in
            ('activation_codes','device_sessions','licensing_audit','activation_attempts')) loop
    execute format('drop policy if exists %I on public.%I', r.policyname, r.tablename);
  end loop;
end $$;

revoke all on public.activation_codes from anon, authenticated;
revoke all on public.device_sessions from anon, authenticated;
revoke all on public.licensing_audit from anon, authenticated;
revoke all on public.activation_attempts from anon, authenticated;
grant select on public.licensing_audit to authenticated;

-- ---------------------------------------------------------------------------
-- helper: verify owner session token -> returns device_sessions row
-- ---------------------------------------------------------------------------
create or replace function public._verify_owner_token(p_token text)
returns public.device_sessions
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_row public.device_sessions%rowtype;
begin
  if p_token is null or length(trim(p_token)) = 0 then
    raise exception 'token missing';
  end if;
  select * into v_row
  from public.device_sessions
  where token_hash = crypt(p_token, token_hash)
    and revoked_at is null
    and role = 'owner'
    and created_at > now() - interval '30 days'
  limit 1;
  if v_row.id is null then
    raise exception 'invalid or expired owner token';
  end if;
  update public.device_sessions set last_seen_at = now() where id = v_row.id;
  return v_row;
end;
$$;

-- ---------------------------------------------------------------------------
-- create_activation_code
-- ---------------------------------------------------------------------------
create or replace function public.create_activation_code(
  p_token text,
  p_label text,
  p_role text,
  p_expires_at timestamptz,
  p_max_devices integer default 1
)
returns text
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_session public.device_sessions%rowtype;
  v_code text;
  v_hash text;
  v_id uuid;
begin
  if p_role not in ('owner','staff','customer') then
    raise exception 'invalid role';
  end if;
  if p_max_devices is null or p_max_devices < 1 then
    p_max_devices := 1;
  end if;
  v_session := public._verify_owner_token(p_token);

  v_code := upper(encode(gen_random_bytes(12), 'hex'));
  v_code := substr(v_code,1,4)||'-'||substr(v_code,5,4)||'-'||substr(v_code,9,4)||'-'||
            substr(v_code,13,4)||'-'||substr(v_code,17,4)||'-'||substr(v_code,21,4);

  v_hash := crypt(v_code, gen_salt('bf'));

  insert into public.activation_codes
    (tenant_id, branch_id, role, label, expires_at, max_devices, code_hash, created_at, created_by)
  values
    (v_session.tenant_id, v_session.branch_id, p_role, coalesce(p_label,''), p_expires_at, p_max_devices, v_hash, now(), v_session.id::text)
  returning id into v_id;

  insert into public.licensing_audit
    (tenant_id, branch_id, actor_type, actor_id, action, target_type, target_id, details)
  values
    (v_session.tenant_id, v_session.branch_id, 'owner', v_session.id::text, 'create_code', 'activation_code', v_id::text,
     jsonb_build_object('label', coalesce(p_label,''), 'role', p_role, 'max_devices', p_max_devices,
                        'expires_at', p_expires_at, 'lifetime', p_expires_at is null));

  return v_code;
end;
$$;

-- ---------------------------------------------------------------------------
-- list_activation_codes
-- ---------------------------------------------------------------------------
create or replace function public.list_activation_codes(p_token text)
returns table(
  id uuid,
  label text,
  role text,
  expires_at timestamptz,
  max_devices integer,
  devices_used bigint,
  status text,
  created_at timestamptz
)
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_session public.device_sessions%rowtype;
begin
  v_session := public._verify_owner_token(p_token);
  return query
    select ac.id, ac.label, ac.role, ac.expires_at, ac.max_devices,
           (select count(*) from public.device_sessions ds
             where ds.activation_code_id = ac.id and ds.revoked_at is null) as devices_used,
           case
             when ac.revoked_at is not null then 'revoked'
             when ac.expires_at is not null and ac.expires_at <= now() then 'expired'
             else 'active'
           end as status,
           ac.created_at
    from public.activation_codes ac
    where ac.tenant_id is not distinct from v_session.tenant_id
      and ac.branch_id is not distinct from v_session.branch_id
    order by ac.created_at desc;
end;
$$;

-- ---------------------------------------------------------------------------
-- revoke_activation_code
-- ---------------------------------------------------------------------------
create or replace function public.revoke_activation_code(p_token text, p_id uuid)
returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_session public.device_sessions%rowtype;
  v_code public.activation_codes%rowtype;
begin
  v_session := public._verify_owner_token(p_token);
  select * into v_code from public.activation_codes where id = p_id;
  if v_code.id is null then
    raise exception 'code not found';
  end if;
  if v_code.tenant_id is distinct from v_session.tenant_id or v_code.branch_id is distinct from v_session.branch_id then
    raise exception 'not allowed';
  end if;
  update public.activation_codes set revoked_at = now() where id = p_id and revoked_at is null;
  update public.device_sessions set revoked_at = now()
    where activation_code_id = p_id and revoked_at is null;

  insert into public.licensing_audit
    (tenant_id, branch_id, actor_type, actor_id, action, target_type, target_id, details)
  values
    (v_session.tenant_id, v_session.branch_id, 'owner', v_session.id::text, 'revoke_code', 'activation_code', p_id::text,
     jsonb_build_object('label', v_code.label, 'role', v_code.role));
  return true;
end;
$$;

-- ---------------------------------------------------------------------------
-- validate_activation_code (online activation)
-- ---------------------------------------------------------------------------
create or replace function public.validate_activation_code(
  p_code text,
  p_device_fingerprint text
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_fp text := coalesce(trim(p_device_fingerprint), '');
  v_code text := upper(trim(coalesce(p_code, '')));
  v_failed int;
  v_row public.activation_codes%rowtype;
  v_reason text;
  v_session_token text;
  v_session_id uuid;
  v_used bigint;
begin
  if v_fp = '' then
    raise exception 'fingerprint required';
  end if;

  select count(*) into v_failed
  from public.activation_attempts
  where device_fingerprint = v_fp
    and success = false
    and created_at > now() - interval '1 hour';
  if v_failed >= 10 then
    insert into public.activation_attempts (device_fingerprint, success, reason)
      values (v_fp, false, 'too_many');
    return jsonb_build_object('ok', false, 'reason', 'too_many',
      'message', 'حاولت كتير استنى شوية');
  end if;

  select * into v_row
  from public.activation_codes
  where code_hash is not null
    and code_hash = crypt(v_code, code_hash)
  limit 1;

  if v_row.id is null then
    v_reason := 'wrong';
  elsif v_row.revoked_at is not null then
    v_reason := 'revoked';
  elsif v_row.expires_at is not null and v_row.expires_at <= now() then
    v_reason := 'expired';
  else
    select count(*) into v_used
    from public.device_sessions
    where activation_code_id = v_row.id and revoked_at is null;
    if v_used >= v_row.max_devices then
      v_reason := 'device_limit';
    else
      v_reason := null;
    end if;
  end if;

  if v_reason is not null then
    insert into public.activation_attempts (device_fingerprint, success, reason)
      values (v_fp, false, v_reason);
    insert into public.licensing_audit
      (tenant_id, branch_id, actor_type, actor_id, action, target_type, target_id, details)
    values
      (v_row.tenant_id, v_row.branch_id, 'device', v_fp, 'failed_attempt', 'activation_code',
       coalesce(v_row.id::text, ''), jsonb_build_object('reason', v_reason));
    return jsonb_build_object('ok', false, 'reason', v_reason,
      'message', case v_reason
        when 'wrong' then 'كود غلط'
        when 'expired' then 'الكود منتهي'
        when 'revoked' then 'الكود ملغي'
        when 'device_limit' then 'عدد الأجهزة خلص'
        else 'كود غلط'
      end);
  end if;

  v_session_token := encode(gen_random_bytes(24), 'base64');
  insert into public.device_sessions
    (activation_code_id, device_fingerprint, role, tenant_id, branch_id, token_hash, created_at, last_seen_at)
  values
    (v_row.id, v_fp, v_row.role, v_row.tenant_id, v_row.branch_id, crypt(v_session_token, gen_salt('bf')), now(), now())
  returning id into v_session_id;

  insert into public.activation_attempts (device_fingerprint, success, reason)
    values (v_fp, true, 'ok');

  insert into public.licensing_audit
    (tenant_id, branch_id, actor_type, actor_id, action, target_type, target_id, details)
  values
    (v_row.tenant_id, v_row.branch_id, 'device', v_fp, 'activate', 'activation_code', v_row.id::text,
     jsonb_build_object('role', v_row.role, 'session_id', v_session_id));

  return jsonb_build_object(
    'ok', true,
    'tenant_id', v_row.tenant_id,
    'branch_id', v_row.branch_id,
    'role', v_row.role,
    'session_token', v_session_token
  );
end;
$$;

-- grants
grant execute on function public.create_activation_code(text,text,text,timestamptz,integer) to anon, authenticated;
grant execute on function public.list_activation_codes(text) to anon, authenticated;
grant execute on function public.revoke_activation_code(text,uuid) to anon, authenticated;
grant execute on function public.validate_activation_code(text,text) to anon, authenticated;
grant execute on function public._verify_owner_token(text) to anon, authenticated;

-- ---------------------------------------------------------------------------
-- Migrate existing codes
-- ---------------------------------------------------------------------------
do $$
begin
  if exists (select 1 from information_schema.columns
             where table_schema='public' and table_name='activation_codes' and column_name='code') then
    update public.activation_codes
      set code_hash = crypt(upper(trim(code)), gen_salt('bf'))
      where code_hash is null and code is not null and trim(code) <> '';
  end if;
end $$;

update public.activation_codes
set
  role = coalesce(nullif(role,''), 'owner'),
  label = case when label = '' or label is null then 'migrated legacy code' else label end,
  expires_at = null,
  max_devices = coalesce(nullif(max_devices,0), 10),
  revoked_at = null,
  created_at = coalesce(created_at, now())
where code_hash is not null
  and (label like '%migrated%' or label = '' or label is null);

-- Best-effort branch fill from registered_devices (only if that table exists)
do $$
begin
  if to_regclass('public.registered_devices') is not null
     and exists (select 1 from information_schema.columns
             where table_schema='public' and table_name='registered_devices' and column_name='activation_code_id')
     and exists (select 1 from information_schema.columns
             where table_schema='public' and table_name='registered_devices' and column_name='branch_id') then
    update public.activation_codes ac
      set branch_id = rd.branch_id
      from (select distinct on (activation_code_id) activation_code_id, branch_id
            from public.registered_devices where branch_id is not null) rd
      where rd.activation_code_id = ac.id and ac.branch_id is null;
  end if;
end $$;

-- Best-effort tenant fill from branches (only if branches has an organization_id/tenant_id column)
do $$
begin
  if exists (select 1 from information_schema.columns
             where table_schema='public' and table_name='branches' and column_name='organization_id') then
    update public.activation_codes ac
      set tenant_id = b.organization_id
      from public.branches b
      where b.id = ac.branch_id and ac.tenant_id is null;
  elsif exists (select 1 from information_schema.columns
             where table_schema='public' and table_name='branches' and column_name='tenant_id') then
    update public.activation_codes ac
      set tenant_id = b.tenant_id
      from public.branches b
      where b.id = ac.branch_id and ac.tenant_id is null;
  end if;
end $$;

-- Set owner role explicitly for the legacy codes if plain code column still present
do $$
begin
  if exists (select 1 from information_schema.columns
             where table_schema='public' and table_name='activation_codes' and column_name='code') then
    update public.activation_codes
      set role='owner', label=coalesce(nullif(label,''),'WEMB-2026-OWNER (migrated)'), expires_at=null
      where upper(code) in ('WEMB-2026-OWNER','WEMB-MOB-2026');
    update public.activation_codes
      set role='owner', label=coalesce(nullif(label,''),'WEMB-MOB-2026 (migrated)'), expires_at=null
      where upper(code) = 'WEMB-MOB-2026';
  end if;
end $$;

-- Optional: drop plain code column after verifying hashes (UNCOMMENT when ready):
-- alter table public.activation_codes drop column if exists code;