-- =============================================================================
-- Migration: configuration sync guard (desktop -> cloud -> phone/web only).
--
-- What this file adds:
--   1. public.desktop_identities  — which login is the desktop of a branch.
--   2. public.register_desktop_identity(uuid) — the desktop calls this once per
--      run, before it pushes anything. It stores auth.uid() for its branch.
--   3. public.is_config_entity(text) — devices, users, employee_permissions,
--      app_settings, branch_settings, roles.
--   4. A trigger on operation_changes that rejects config changes unless the
--      caller is the registered desktop of that branch. The phone and web can
--      never write configuration, even through push_operations.
--   5. public.branch_config — read-only copy of the settings snapshot, so the
--      web dashboard can display place name, prices and staff. It is filled
--      only from applied desktop operations, never by a client.
--   6. Revokes: no client role may INSERT/UPDATE/DELETE rooms, branch_config
--      or devices directly.
--
-- Run once in Supabase SQL Editor. Safe to run again.
-- =============================================================================

begin;

-- -----------------------------------------------------------------------------
-- 1. One desktop identity per branch.
-- -----------------------------------------------------------------------------
create table if not exists public.desktop_identities (
  branch_id     uuid primary key references public.branches(id) on delete cascade,
  auth_uid      uuid not null,
  label         text not null default 'Desktop',
  registered_at timestamptz not null default now(),
  last_seen_at  timestamptz not null default now()
);

alter table public.desktop_identities enable row level security;

drop policy if exists desktop_identities_read on public.desktop_identities;
create policy desktop_identities_read on public.desktop_identities
  for select to authenticated
  using (branch_id = public.current_branch_id());

revoke insert, update, delete on public.desktop_identities from anon, authenticated;

-- -----------------------------------------------------------------------------
-- 0. Branch membership helper. Defined here so this migration does not depend
--    on a function that may be missing in the target database. Mirrors the
--    definition in 202612090001_initial_schema.sql.
-- -----------------------------------------------------------------------------
create or replace function public.is_branch_member(target_branch uuid)
returns boolean
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
begin
  -- Graceful fallback: if branch_memberships is missing, fall back to the
  -- current branch of the logged-in user.
  if to_regclass('public.branch_memberships') is not null then
    return exists (
      select 1 from public.branch_memberships bm
      where bm.branch_id = target_branch and bm.user_id = auth.uid()
    );
  end if;
  return target_branch is not distinct from public.current_branch_id();
exception when others then
  return target_branch is not distinct from public.current_branch_id();
end;
$$;

grant execute on function public.is_branch_member(uuid) to authenticated;

-- -----------------------------------------------------------------------------
-- 2. The desktop registers itself. Only a member of the branch may do this,
--    and the first caller of a branch wins (the desktop runs before any phone).
-- -----------------------------------------------------------------------------
create or replace function public.register_desktop_identity(
  p_branch_id uuid,
  p_label     text default 'Desktop'
)
returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
begin
  if v_uid is null then
    raise exception 'غير مصرح';
  end if;
  if p_branch_id is null then
    raise exception 'الفرع مطلوب';
  end if;
  if p_branch_id is distinct from public.current_branch_id()
     and not public.is_branch_member(p_branch_id) then
    raise exception 'غير مصرح';
  end if;

  insert into public.desktop_identities (branch_id, auth_uid, label)
  values (p_branch_id, v_uid, left(coalesce(nullif(btrim(p_label), ''), 'Desktop'), 40))
  on conflict (branch_id) do update
    set auth_uid     = case
                         when public.desktop_identities.auth_uid = excluded.auth_uid
                           then excluded.auth_uid
                         else public.desktop_identities.auth_uid
                       end,
        last_seen_at = now()
  where public.desktop_identities.auth_uid = excluded.auth_uid;

  return exists (
    select 1 from public.desktop_identities d
    where d.branch_id = p_branch_id and d.auth_uid = v_uid
  );
end;
$$;

grant execute on function public.register_desktop_identity(uuid, text) to authenticated;

-- -----------------------------------------------------------------------------
-- 3. Which entities are configuration (desktop -> cloud only)?
-- -----------------------------------------------------------------------------
create or replace function public.is_config_entity(p_entity text)
returns boolean
language sql
immutable
as $$
  select lower(coalesce(p_entity, '')) in (
    'devices', 'users', 'employee_permissions', 'app_settings',
    'branch_settings', 'roles'
  );
$$;

grant execute on function public.is_config_entity(text) to authenticated;

-- -----------------------------------------------------------------------------
-- 4. Reject config changes that do not come from the branch desktop.
--    The phone pushes through push_operations (security definer), so a table
--    policy alone cannot stop it. This trigger runs for every writer.
-- -----------------------------------------------------------------------------
create or replace function public.guard_config_changes()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_branch  uuid;
  v_uid     uuid := auth.uid();
  v_desktop uuid;
begin
  if not public.is_config_entity(new.entity) then
    return new;
  end if;

  select o.branch_id into v_branch
    from public.operations o
   where o.op_id = new.op_id
   order by o.created_at desc
   limit 1;

  if v_branch is null then
    -- The operation row may arrive after its changes. The caller must still be
    -- a registered desktop; a phone login is never registered.
    if not exists (select 1 from public.desktop_identities d where d.auth_uid = v_uid) then
      raise exception 'تعديل % مرفوض: الإعدادات بتتعدل من برنامج الكمبيوتر بس', new.entity
        using errcode = '42501';
    end if;
    return new;
  end if;

  select d.auth_uid into v_desktop
    from public.desktop_identities d
   where d.branch_id = v_branch;

  if v_desktop is null then
    raise exception 'تعديل الإعدادات مرفوض: مفيش ديسكتوب مسجل للفرع. حدّث برنامج الكمبيوتر.'
      using errcode = '42501';
  end if;
  if v_uid is distinct from v_desktop then
    raise exception 'تعديل % مرفوض: الإعدادات بتتعدل من برنامج الكمبيوتر بس', new.entity
      using errcode = '42501';
  end if;

  update public.desktop_identities
     set last_seen_at = now()
   where branch_id = v_branch;

  return new;
end;
$$;

drop trigger if exists trg_guard_config_changes on public.operation_changes;
create trigger trg_guard_config_changes
  before insert on public.operation_changes
  for each row
  execute function public.guard_config_changes();

-- -----------------------------------------------------------------------------
-- 5. Read-only settings copy for the web dashboard.
-- -----------------------------------------------------------------------------
create table if not exists public.branch_config (
  branch_id  uuid primary key references public.branches(id) on delete cascade,
  settings   jsonb not null default '{}'::jsonb,
  seq        bigint not null default 0,
  updated_at timestamptz not null default now()
);

alter table public.branch_config enable row level security;

drop policy if exists branch_config_read on public.branch_config;
create policy branch_config_read on public.branch_config
  for select to authenticated
  using (branch_id = public.current_branch_id() or public.is_branch_member(branch_id));

revoke insert, update, delete on public.branch_config from anon, authenticated;

create or replace function public.apply_operation_to_config(p_op_id uuid)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_status text;
  v_branch uuid;
  ch       record;
  v_seq    bigint;
begin
  if p_op_id is null then
    return;
  end if;

  select o.status, o.branch_id, coalesce(o.seq, 0)
    into v_status, v_branch, v_seq
    from public.operations o
   where o.op_id = p_op_id
   order by o.created_at desc
   limit 1;

  if v_branch is null or v_status is distinct from 'applied' then
    return;
  end if;

  for ch in
    select c.snapshot, c.position
      from public.operation_changes c
     where c.op_id = p_op_id
       and c.entity = 'branch_settings'
     order by c.position
  loop
    if ch.snapshot is null then
      continue;
    end if;
    insert into public.branch_config (branch_id, settings, seq, updated_at)
    values (v_branch, ch.snapshot, v_seq, now())
    on conflict (branch_id) do update
      set settings   = excluded.settings,
          seq        = excluded.seq,
          updated_at = now()
      where public.branch_config.seq <= excluded.seq;
  end loop;
end;
$$;

create or replace function public.trg_operation_changes_config_fn()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  perform public.apply_operation_to_config(new.op_id);
  return new;
end;
$$;

drop trigger if exists trg_operation_changes_config on public.operation_changes;
create trigger trg_operation_changes_config
  after insert on public.operation_changes
  for each row
  when (new.entity = 'branch_settings' and new.op_id is not null)
  execute function public.trg_operation_changes_config_fn();

-- Backfill from operations that already applied.
do $$
declare
  rec record;
begin
  for rec in
    select distinct c.op_id
      from public.operation_changes c
      join public.operations o on o.op_id = c.op_id
     where c.entity = 'branch_settings'
       and o.status = 'applied'
  loop
    perform public.apply_operation_to_config(rec.op_id);
  end loop;
end;
$$;

-- -----------------------------------------------------------------------------
-- 6. Clients read these tables. Nobody writes them directly.
-- -----------------------------------------------------------------------------
revoke insert, update, delete on public.rooms from anon, authenticated;
revoke insert, update, delete on public.devices from anon, authenticated;

comment on table public.desktop_identities is
  'هوية الديسكتوب المسجلة لكل فرع. تعديلات الإعدادات بتتقبل منها بس.';
comment on table public.branch_config is
  'نسخة قراءة فقط من إعدادات الفرع (أسعار، فاتورة، موظفين وصلاحيات). مصدرها الديسكتوب.';
comment on function public.guard_config_changes() is
  'بيمنع أي تعديل إعدادات جاي من الموبايل أو الويب، حتى لو عن طريق push_operations.';

commit;
