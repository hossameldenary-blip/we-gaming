-- =============================================================================
-- Migration: real desktop presence (heartbeat).
-- The desktop writes a heartbeat every 60 seconds. Nothing else is a source of
-- truth: a heartbeat older than 3 minutes means offline.
-- Run this file once in Supabase SQL Editor.
-- =============================================================================

begin;

create table if not exists public.desktop_presence (
  branch_id    uuid primary key references public.branches(id) on delete cascade,
  last_seen_at timestamptz not null default now()
);

alter table public.desktop_presence enable row level security;
-- No policies on purpose: reading and writing happen only through the two
-- functions below (security definer), so no stored flag can be faked.

-- 1. الكتابة: الديسكتوب بينادي الدالة دي كل 60 ثانية.
create or replace function public.desktop_heartbeat(p_branch_id uuid)
returns timestamptz
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_now timestamptz := now();
begin
  if p_branch_id is null then
    raise exception 'الفرع مطلوب';
  end if;
  insert into public.desktop_presence (branch_id, last_seen_at)
  values (p_branch_id, v_now)
  on conflict (branch_id)
    do update set last_seen_at = excluded.last_seen_at;
  return v_now;
end;
$$;

grant execute on function public.desktop_heartbeat(uuid) to anon, authenticated;

-- 2. القراءة: آخر نبضة للفرع (أو لكل الفروع لو p_branch_id فاضي).
-- الحساب (3 دقايق) بيتم في التطبيق، والجدول مافيهوش أي عمود حالة.
create or replace function public.desktop_presence_read(p_branch_id uuid default null)
returns table (branch_id uuid, last_seen_at timestamptz)
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select dp.branch_id, dp.last_seen_at
    from public.desktop_presence dp
   where p_branch_id is null or dp.branch_id = p_branch_id;
$$;

grant execute on function public.desktop_presence_read(uuid) to anon, authenticated;

comment on table public.desktop_presence is
  'نبضة الديسكتوب: آخر وقت كان البرنامج شغال فيه. مفيش عمود حالة، والحساب من فرق الوقت.';

commit;
