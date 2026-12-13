-- =============================================================================
-- Migration: room booking durations are exactly 1h / 1.5h / 2h / open.
-- "open" is stored as minutes = 0: no end time. The session is closed from the
-- desktop, never automatically.
-- Run this file once in Supabase SQL Editor.
-- =============================================================================

begin;

-- 1. Allow 0 (open) in addition to the old 30..240 range.
alter table public.booking_requests
  drop constraint if exists booking_requests_minutes_check;

alter table public.booking_requests
  add constraint booking_requests_minutes_check
  check (minutes = 0 or minutes between 30 and 240);

-- 2. Same rule in the public RPC. Only 60, 90, 120 and 0 are accepted.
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
  -- 0 = مفتوح (من غير وقت نهاية). غير كده لازم تكون واحدة من 60 / 90 / 120.
  if p_minutes is null or p_minutes not in (0, 60, 90, 120) then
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

comment on column public.booking_requests.minutes is
  'مدة الحجز بالدقائق: 60 أو 90 أو 120، و0 يعني مفتوح بدون وقت نهاية.';

commit;
