-- =============================================================================
-- سجل تعارضات المزامنة في السحابة
-- كل تعارض بيتحل على الكمبيوتر أو الموبايل يتسجل هنا كمان.
-- =============================================================================

create table if not exists public.sync_conflicts (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null,
  branch_id uuid not null,
  device_id uuid,
  op_id text,
  entity text not null default '',
  entity_id text not null default '',
  rule text not null,
  winner text not null check (winner in ('local', 'remote', 'merged', 'rejected')),
  detail jsonb not null default '{}'::jsonb,
  local_occurred_at timestamptz,
  remote_occurred_at timestamptz,
  resolved_at timestamptz not null default now()
);

create index if not exists idx_sync_conflicts_branch
  on public.sync_conflicts (branch_id, resolved_at desc);

alter table public.sync_conflicts enable row level security;

-- الفرع يشوف تعارضاته هو بس.
drop policy if exists sync_conflicts_read on public.sync_conflicts;
create policy sync_conflicts_read on public.sync_conflicts
  for select to authenticated
  using (branch_id in (
    select bm.branch_id from public.branch_memberships bm
    where bm.user_id = auth.uid()
  ));

-- الأجهزة المسجلة على الفرع تكتب تعارضها هي بس، ومش تقدر تكتب باسم فرع تاني.
drop policy if exists sync_conflicts_write on public.sync_conflicts;
create policy sync_conflicts_write on public.sync_conflicts
  for insert to authenticated
  with check (branch_id in (
    select bm.branch_id from public.branch_memberships bm
    where bm.user_id = auth.uid()
  ));
