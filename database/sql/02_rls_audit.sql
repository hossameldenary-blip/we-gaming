-- =============================================================================
-- مراجعة RLS — استعلامات للقراءة فقط. شغّلها في Supabase SQL Editor.
-- كل استعلام بيطلع نتيجة واحدة واضحة.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- (1) جداول في public بدون RLS
-- لازم تكون فاضية. أي صف هنا = الجدول مكشوف.
-- -----------------------------------------------------------------------------
select
  n.nspname as schema,
  c.relname as table_name,
  c.relrowsecurity as rls_enabled
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where c.relkind = 'r'
  and n.nspname = 'public'
  and c.relrowsecurity = false
order by c.relname;


-- -----------------------------------------------------------------------------
-- (2) كل الـ policies مع شرطها
-- -----------------------------------------------------------------------------
select
  tablename,
  policyname,
  cmd as operation,
  roles,
  qual as using_expression,
  with_check as check_expression
from pg_policies
where schemaname = 'public'
order by tablename, policyname;


-- -----------------------------------------------------------------------------
-- (3) سياسات خطرة: بتسمح لكل الناس (true)
-- -----------------------------------------------------------------------------
select
  tablename,
  policyname,
  cmd as operation,
  qual,
  with_check
from pg_policies
where schemaname = 'public'
  and (qual = 'true' or with_check = 'true')
order by tablename, policyname;


-- -----------------------------------------------------------------------------
-- (4) سياسات مش بتذكر tenant_id (يعني مش مربوطة بالمستأجر)
-- -----------------------------------------------------------------------------
select
  tablename,
  policyname,
  cmd as operation,
  qual,
  with_check
from pg_policies
where schemaname = 'public'
  and coalesce(qual, '') || coalesce(with_check, '') not ilike '%tenant%'
  and coalesce(qual, '') || coalesce(with_check, '') not ilike '%organization%'
  and coalesce(qual, '') || coalesce(with_check, '') not ilike '%branch%'
order by tablename, policyname;


-- -----------------------------------------------------------------------------
-- (5) جداول فيها tenant_id بدون أي policy
-- -----------------------------------------------------------------------------
select
  c.relname as table_name,
  count(p.policyname) as policy_count
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
join information_schema.columns col
  on col.table_schema = 'public' and col.table_name = c.relname
 and col.column_name in ('tenant_id', 'organization_id')
left join pg_policies p
  on p.schemaname = 'public' and p.tablename = c.relname
where n.nspname = 'public' and c.relkind = 'r'
group by c.relname
having count(p.policyname) = 0
order by c.relname;


-- -----------------------------------------------------------------------------
-- (6) هل anon معاه صلاحية على الجداول؟
-- أي صف هنا = المتصفح/الـ APK ممكن يقرأ بدون تسجيل دخول.
-- -----------------------------------------------------------------------------
select
  table_schema,
  table_name,
  privilege_type,
  grantee
from information_schema.role_table_grants
where table_schema = 'public'
  and grantee in ('anon', 'public')
  and privilege_type in ('SELECT', 'INSERT', 'UPDATE', 'DELETE')
order by table_name, privilege_type;
