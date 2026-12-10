create or replace function public.pull_operations(
  p_branch_id uuid,
  p_after_seq bigint,
  p_limit integer default 100
)
returns table (
  op_id text,
  seq bigint,
  kind text,
  branch text,
  device_id bigint,
  changes jsonb,
  created_at timestamptz
)
language sql
stable
security invoker
set search_path = public, pg_temp
as $$
  select
    o.operation_id as op_id,
    case
      when coalesce(o.payload->>'seq', '') ~ '^[0-9]+$'
        then (o.payload->>'seq')::bigint
      else null
    end as seq,
    o.operation_type as kind,
    o.branch_id::text as branch,
    case
      when coalesce(o.payload->>'device_id', '') ~ '^[0-9]+$'
        then (o.payload->>'device_id')::bigint
      else null
    end as device_id,
    coalesce(o.payload->'changes', '[]'::jsonb) as changes,
    o.created_at
  from public.operations as o
  where o.branch_id = p_branch_id
    and o.status = 'applied'
    and public.is_branch_member(o.branch_id)
    and coalesce(o.payload->>'seq', '') ~ '^[0-9]+$'
    and case
      when coalesce(o.payload->>'seq', '') ~ '^[0-9]+$'
        then (o.payload->>'seq')::bigint > p_after_seq
      else false
    end
  order by case
    when coalesce(o.payload->>'seq', '') ~ '^[0-9]+$'
      then (o.payload->>'seq')::bigint
    else null
  end
  limit greatest(1, least(coalesce(p_limit, 100), 500));
$$;

comment on function public.pull_operations(uuid, bigint, integer) is
  'Returns applied operations after a branch cursor. push_operations must persist the operation seq and changes in operations.payload.';

grant execute on function public.pull_operations(uuid, bigint, integer) to authenticated;
