-- WE Gaming — read-only RLS audit.
-- Run in Supabase SQL Editor. All statements below are SELECTs: nothing is changed.

with tables as (
  select c.oid, c.relname, c.relrowsecurity as rls, c.relforcerowsecurity as force_rls
  from pg_class c
  join pg_namespace n on n.oid = c.relnamespace
  where n.nspname = 'public' and c.relkind = 'r'
),
policy_counts as (
  select polrelid, count(*) as n
  from pg_policy
  group by polrelid
),
grants as (
  select table_name,
         string_agg(distinct privilege_type, ',' order by privilege_type)
           filter (where grantee = 'anon') as anon_grants,
         string_agg(distinct privilege_type, ',' order by privilege_type)
           filter (where grantee = 'authenticated') as auth_grants,
         string_agg(distinct privilege_type, ',' order by privilege_type)
           filter (where grantee = 'PUBLIC') as public_grants
  from information_schema.role_table_grants
  where table_schema = 'public'
  group by table_name
)
select 'TABLE' as area,
       t.relname as object,
       case when t.rls then 'RLS ON' else 'RLS OFF' end as status,
       format('force=%s policies=%s anon=[%s] authenticated=[%s] public=[%s]',
              t.force_rls, coalesce(p.n, 0),
              coalesce(g.anon_grants, '-'), coalesce(g.auth_grants, '-'),
              coalesce(g.public_grants, '-')) as detail
from tables t
left join policy_counts p on p.polrelid = t.oid
left join grants g on g.table_name = t.relname

union all

select 'POLICY',
       tablename || '.' || policyname,
       cmd::text,
       format('roles=%s using=%s check=%s',
              array_to_string(roles, ','), coalesce(qual, '-'), coalesce(with_check, '-'))
from pg_policies
where schemaname = 'public'

union all

select 'GAP-RLS-ON-NO-POLICY',
       t.relname,
       'NO POLICIES',
       'RLS is enabled with no policy: every row is hidden'
from tables t
left join policy_counts p on p.polrelid = t.oid
where t.rls and coalesce(p.n, 0) = 0

union all

select 'GAP-OPEN-TABLE',
       t.relname,
       'RLS OFF',
       format('grants: authenticated=[%s] anon=[%s] public=[%s]',
              coalesce(g.auth_grants, '-'), coalesce(g.anon_grants, '-'),
              coalesce(g.public_grants, '-'))
from tables t
left join grants g on g.table_name = t.relname
where not t.rls

union all

select 'GAP-WEAK-POLICY',
       tablename || '.' || policyname,
       cmd::text,
       'policy does not reference tenant_id / branch_id / is_branch_member / auth.uid()'
from pg_policies
where schemaname = 'public'
  and coalesce(qual, '') !~* '(tenant_id|branch_id|is_branch_member|auth\.uid\(\))'
  and coalesce(with_check, '') !~* '(tenant_id|branch_id|is_branch_member|auth\.uid\(\))'

union all

select 'FUNCTION',
       p.proname,
       case when p.prosecdef then 'SECURITY DEFINER' else 'SECURITY INVOKER' end,
       format('args=%s acl=%s',
              pg_get_function_identity_arguments(p.oid), coalesce(p.proacl::text, '-'))
from pg_proc p
join pg_namespace n on n.oid = p.pronamespace
where n.nspname = 'public'

order by area, object;
