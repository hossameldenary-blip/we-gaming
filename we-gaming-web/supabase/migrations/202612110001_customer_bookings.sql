-- =============================================================================
-- Migration: rooms (cloud mirror of local devices) + booking requests.
-- Real schema used here:
--   operations:        id bigint, op_id uuid, branch_id uuid, status text, created_at timestamptz
--   operation_changes: op_id uuid, entity text, entity_id text, action text,
--                      snapshot jsonb, position integer
--   auth helpers: public.current_tenant_id(), public.current_branch_id(),
--                 public.current_role_in_tenant()
-- Run this file once in Supabase SQL Editor.
-- =============================================================================

begin;

-- -----------------------------------------------------------------------------
-- 1. rooms: cloud mirror of the local "devices" (rooms).
--    id is the local device id (bigint), scoped by branch_id.
-- -----------------------------------------------------------------------------
create table if not exists public.rooms (
  id          bigint not null,
  tenant_id   uuid   not null,
  branch_id   uuid   not null references public.branches(id) on delete cascade,
  name        text   not null default '',
  hourly_rate numeric not null default 0,
  is_active   boolean not null default true,
  updated_at  timestamptz not null default now(),
  primary key (branch_id, id)
);

create index if not exists idx_rooms_branch
  on public.rooms (branch_id, id);

alter table public.rooms enable row level security;

drop policy if exists rooms_branch_read on public.rooms;
create policy rooms_branch_read on public.rooms
  for select to authenticated
  using (branch_id = public.current_branch_id());

-- -----------------------------------------------------------------------------
-- 2. booking_requests.
-- -----------------------------------------------------------------------------
create table if not exists public.booking_requests (
  id              uuid primary key default gen_random_uuid(),
  branch_id       uuid not null references public.branches(id) on delete cascade,
  device_id       bigint not null,
  device_local_id bigint,
  client_ref      text not null unique,
  customer_name   text not null,
  phone           text not null,
  room_name       text not null default '',
  start_at        timestamptz not null,
  minutes         integer not null default 60
                    check (minutes between 30 and 240),
  status          text not null default 'pending'
                    check (status in ('pending','approved','rejected','cancelled')),
  created_at      timestamptz not null default now(),
  decided_at      timestamptz,
  constraint booking_requests_room_fk
    foreign key (branch_id, device_id) references public.rooms(branch_id, id)
);

create index if not exists idx_booking_requests_branch_status
  on public.booking_requests (branch_id, status, start_at);
create index if not exists idx_booking_requests_created
  on public.booking_requests (created_at desc);

alter table public.booking_requests enable row level security;

drop policy if exists booking_requests_branch_read on public.booking_requests;
create policy booking_requests_branch_read on public.booking_requests
  for select to authenticated
  using (branch_id = public.current_branch_id());

drop policy if exists booking_requests_branch_update on public.booking_requests;
create policy booking_requests_branch_update on public.booking_requests
  for update to authenticated
  using (
    branch_id = public.current_branch_id()
    and public.current_role_in_tenant()::text in ('owner','branch_manager','cashier')
  )
  with check (
    branch_id = public.current_branch_id()
    and public.current_role_in_tenant()::text in ('owner','branch_manager','cashier')
  );

-- No insert policy: inserts go through submit_booking_request() (security definer).

-- -----------------------------------------------------------------------------
-- 3. Apply one operation (identified by op_id) to the rooms mirror.
--    Changes live in operation_changes, not in operations.payload.
-- -----------------------------------------------------------------------------
create or replace function public.apply_operation_to_rooms(p_op_id uuid)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_status  text;
  v_branch  uuid;
  v_tenant  uuid;
  ch        record;
  rid       bigint;
  v_name    text;
  v_rate    numeric;
  v_active  boolean;
begin
  if p_op_id is null then
    return;
  end if;

  select o.status, o.branch_id
    into v_status, v_branch
    from public.operations o
   where o.op_id = p_op_id
   order by o.created_at desc
   limit 1;

  if not found or v_status is distinct from 'applied' then
    return;
  end if;

  select b.tenant_id
    into v_tenant
    from public.branches b
   where b.id = v_branch;

  if v_tenant is null then
    return;
  end if;

  for ch in
    select c.action, c.entity_id, c.snapshot
      from public.operation_changes c
     where c.op_id = p_op_id
       and c.entity = 'devices'
     order by c.position, c.id
  loop
    -- Resolve the local device id from entity_id, fall back to snapshot.id.
    rid := null;
    begin
      if ch.entity_id is not null and btrim(ch.entity_id) <> '' then
        rid := btrim(ch.entity_id)::bigint;
      elsif ch.snapshot is not null
        and coalesce(ch.snapshot->>'id', '') <> '' then
        rid := (ch.snapshot->>'id')::bigint;
      end if;
    exception when others then
      rid := null;
    end;

    if rid is null then
      continue;
    end if;

    if ch.action = 'delete' then
      -- A real delete on the desktop removes the cloud row outright.
      delete from public.rooms
       where branch_id = v_branch
         and id = rid;
      continue;
    end if;

    if ch.snapshot is null then
      continue;
    end if;

    v_name := coalesce(ch.snapshot->>'name', '');

    begin
      v_rate := coalesce(nullif(ch.snapshot->>'hourly_rate', '')::numeric, 0);
    exception when others then
      v_rate := 0;
    end;

    v_active :=
      (lower(coalesce(ch.snapshot->>'is_active', '1')) in ('1','true','t','yes'))
      and (lower(coalesce(ch.snapshot->>'maintenance', '0')) not in ('1','true','t','yes'))
      and (lower(coalesce(ch.snapshot->>'is_archived', '0')) not in ('1','true','t','yes'));

    insert into public.rooms
      (id, tenant_id, branch_id, name, hourly_rate, is_active, updated_at)
    values
      (rid, v_tenant, v_branch, v_name, v_rate, v_active, now())
    on conflict (branch_id, id) do update set
      tenant_id   = excluded.tenant_id,
      name        = excluded.name,
      hourly_rate = excluded.hourly_rate,
      is_active   = excluded.is_active,
      updated_at  = excluded.updated_at;
  end loop;
end;
$$;

-- Trigger wrapper for operations.
create or replace function public.trg_operations_rooms_fn()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  perform public.apply_operation_to_rooms(new.op_id);
  return new;
end;
$$;

drop trigger if exists trg_operations_rooms on public.operations;
create trigger trg_operations_rooms
  after insert or update of status on public.operations
  for each row
  when (new.status = 'applied' and new.op_id is not null)
  execute function public.trg_operations_rooms_fn();

-- Trigger wrapper for changes that arrive after the operation is already applied.
create or replace function public.trg_operation_changes_rooms_fn()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  perform public.apply_operation_to_rooms(new.op_id);
  return new;
end;
$$;

drop trigger if exists trg_operation_changes_rooms on public.operation_changes;
create trigger trg_operation_changes_rooms
  after insert on public.operation_changes
  for each row
  when (new.entity = 'devices' and new.op_id is not null)
  execute function public.trg_operation_changes_rooms_fn();

-- Backfill from already-applied operations.
do $$
declare
  rec record;
begin
  for rec in
    select o.op_id
      from public.operations o
     where o.status = 'applied'
       and o.op_id is not null
     order by o.created_at
  loop
    perform public.apply_operation_to_rooms(rec.op_id);
  end loop;
end;
$$;

-- -----------------------------------------------------------------------------
-- 4. public_rooms
-- -----------------------------------------------------------------------------
create or replace function public.public_rooms()
returns table (
  branch_id   uuid,
  branch_name text,
  device_id   bigint,
  local_id    bigint,
  name        text,
  hourly_rate numeric,
  category    text
)
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select b.id,
         b.name,
         r.id,
         r.id,
         r.name,
         r.hourly_rate,
         ''::text
  from public.rooms r
  join public.branches b on b.id = r.branch_id
  where r.is_active
  order by b.name, r.name;
$$;

grant execute on function public.public_rooms() to anon, authenticated;

-- -----------------------------------------------------------------------------
-- 5. submit_booking_request
-- -----------------------------------------------------------------------------
create or replace function public.submit_booking_request(
  p_branch_id  uuid,
  p_device_id  bigint,
  p_client_ref text,
  p_name       text,
  p_phone      text,
  p_start_at   timestamptz,
  p_minutes    integer default 60
)
returns table (
  client_ref text,
  status     text,
  room_name  text,
  start_at   timestamptz,
  minutes    integer
)
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_room   public.rooms%rowtype;
  v_name   text := btrim(coalesce(p_name, ''));
  v_phone  text := regexp_replace(coalesce(p_phone, ''), '[^0-9+]', '', 'g');
begin
  if p_client_ref is null or length(p_client_ref) < 16 then
    raise exception 'client_ref غير صالح';
  end if;
  if length(v_name) < 2 or length(v_name) > 80 then
    raise exception 'الاسم غير صالح';
  end if;
  if length(v_phone) < 8 or length(v_phone) > 20 then
    raise exception 'رقم التليفون غير صالح';
  end if;
  if p_start_at is null or p_start_at <= now() then
    raise exception 'وقت الحجز لازم يكون في المستقبل';
  end if;
  if p_start_at > now() + interval '60 days' then
    raise exception 'وقت الحجز بعيد جدًا';
  end if;
  if p_minutes is null or p_minutes < 30 or p_minutes > 240 then
    raise exception 'المدة غير صالحة';
  end if;

  select * into v_room
    from public.rooms
   where branch_id = p_branch_id
     and id = p_device_id;

  if not found then
    raise exception 'الأوضة غير موجودة';
  end if;
  if not v_room.is_active then
    raise exception 'الأوضة غير متاحة';
  end if;

  update public.booking_requests br
     set customer_name = v_name,
         phone         = v_phone
   where br.client_ref = p_client_ref
     and br.status = 'pending';

  if not found then
    insert into public.booking_requests (
      branch_id, device_id, device_local_id, client_ref, customer_name, phone,
      room_name, start_at, minutes, status
    ) values (
      p_branch_id, p_device_id, p_device_id, p_client_ref, v_name, v_phone,
      v_room.name, p_start_at, p_minutes, 'pending'
    )
    on conflict do nothing;
  end if;

  return query
    select br.client_ref, br.status, br.room_name, br.start_at, br.minutes
    from public.booking_requests br
    where br.client_ref = p_client_ref;
end;
$$;

grant execute on function public.submit_booking_request(uuid, bigint, text, text, text, timestamptz, integer)
  to anon, authenticated;

-- -----------------------------------------------------------------------------
-- 6. lookup_booking_requests
-- -----------------------------------------------------------------------------
create or replace function public.lookup_booking_requests(p_client_refs text[])
returns table (
  client_ref text,
  status     text,
  room_name  text,
  start_at   timestamptz,
  minutes    integer,
  decided_at timestamptz
)
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select br.client_ref, br.status, br.room_name, br.start_at, br.minutes, br.decided_at
  from public.booking_requests br
  where br.client_ref = any(coalesce(p_client_refs, array[]::text[]));
$$;

grant execute on function public.lookup_booking_requests(text[]) to anon, authenticated;

-- -----------------------------------------------------------------------------
-- 7. cancel_booking_request
-- -----------------------------------------------------------------------------
create or replace function public.cancel_booking_request(p_client_ref text)
returns table (client_ref text, status text)
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_row public.booking_requests%rowtype;
begin
  select * into v_row
    from public.booking_requests
   where client_ref = p_client_ref
   for update;

  if not found then
    raise exception 'الطلب غير موجود';
  end if;
  if v_row.status <> 'pending' then
    raise exception 'لا يمكن إلغاء طلب تم الرد عليه';
  end if;
  if v_row.start_at <= now() then
    raise exception 'وقت الحجز بدأ؛ لا يمكن الإلغاء';
  end if;

  update public.booking_requests
     set status = 'cancelled', decided_at = now()
   where id = v_row.id;

  return query select v_row.client_ref, 'cancelled'::text;
end;
$$;

grant execute on function public.cancel_booking_request(text) to anon, authenticated;

-- -----------------------------------------------------------------------------
-- 8. branch_booking_requests
-- -----------------------------------------------------------------------------
create or replace function public.branch_booking_requests(p_branch_id uuid)
returns table (
  id                uuid,
  client_ref        text,
  customer_name     text,
  phone             text,
  room_name         text,
  device_local_id   bigint,
  start_at          timestamptz,
  minutes           integer,
  status            text,
  created_at        timestamptz,
  decided_at        timestamptz
)
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
begin
  if p_branch_id is distinct from public.current_branch_id() then
    raise exception 'غير مصرح';
  end if;

  return query
    select br.id, br.client_ref, br.customer_name, br.phone, br.room_name,
           br.device_local_id, br.start_at, br.minutes, br.status,
           br.created_at, br.decided_at
    from public.booking_requests br
    where br.branch_id = p_branch_id
      and br.status = 'pending'
      and br.start_at > now() - interval '1 day'
    order by br.created_at asc
    limit 200;
end;
$$;

grant execute on function public.branch_booking_requests(uuid) to authenticated;

-- -----------------------------------------------------------------------------
-- 9. decide_booking_request
-- -----------------------------------------------------------------------------
create or replace function public.decide_booking_request(
  p_request_id uuid,
  p_status     text
)
returns table (id uuid, client_ref text, status text, decided_at timestamptz)
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_row public.booking_requests%rowtype;
begin
  if p_status not in ('approved','rejected') then
    raise exception 'قرار غير صالح';
  end if;

  select * into v_row
    from public.booking_requests
   where id = p_request_id
   for update;

  if not found then
    raise exception 'الطلب غير موجود';
  end if;
  if v_row.branch_id is distinct from public.current_branch_id() then
    raise exception 'غير مصرح';
  end if;
  if v_row.status <> 'pending' then
    return query select v_row.id, v_row.client_ref, v_row.status, v_row.decided_at;
    return;
  end if;

  update public.booking_requests
     set status = p_status, decided_at = now()
   where id = p_request_id;

  return query select v_row.id, v_row.client_ref, p_status, now();
end;
$$;

grant execute on function public.decide_booking_request(uuid, text) to authenticated;

comment on table public.rooms is
  'نسخة سحابية من الأوض (local devices)، تُحدَّث تلقائيًا من operation_changes.';
comment on table public.booking_requests is
  'طلبات حجز من العملاء. القراءة المباشرة مقفولة؛ الدوال المحدودة فقط.';

commit;
