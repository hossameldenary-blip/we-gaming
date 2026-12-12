-- =============================================================================
-- إصلاح RLS — شغّله بعد ما تشوف نتيجة 02_rls_audit.sql.
-- آمن إنك تشغّله أكتر من مرة.
-- بيوقف كل الوصول العام (anon) وبيمنع السياسات اللي بتسمح بالكل.
-- =============================================================================

begin;

-- -----------------------------------------------------------------------------
-- (1) فعّل RLS على كل جدول في public مش مفعّل عليه
-- -----------------------------------------------------------------------------
do $$
declare
  target record;
  fixed int := 0;
begin
  for target in
    select n.nspname as schema_name, c.relname as table_name
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where c.relkind = 'r' and n.nspname = 'public' and c.relrowsecurity = false
  loop
    execute format('alter table %I.%I enable row level security',
                   target.schema_name, target.table_name);
    raise notice 'RLS enabled: %', target.table_name;
    fixed := fixed + 1;
  end loop;
  raise notice 'tables fixed: %', fixed;
end $$;

-- -----------------------------------------------------------------------------
-- (2) امنع anon من القراءة والكتابة على كل الجداول
-- تطبيق الموبايل بيسجّل دخول (anonymous sign-in) وبيستخدم دور authenticated.
-- -----------------------------------------------------------------------------
revoke all on all tables in schema public from anon;
revoke all on all sequences in schema public from anon;
alter default privileges in schema public revoke all on tables from anon;
alter default privileges in schema public revoke all on sequences from anon;

grant usage on schema public to authenticated;

-- -----------------------------------------------------------------------------
-- (3) شيل السياسات اللي بتسمح بالكل (qual = true أو with_check = true)
-- بيطبع أسماء السياسات اللي اتشالت قبل الحذف.
-- -----------------------------------------------------------------------------
do $$
declare
  target record;
  dropped int := 0;
begin
  for target in
    select schemaname, tablename, policyname
    from pg_policies
    where schemaname = 'public'
      and (qual = 'true' or with_check = 'true')
  loop
    raise notice 'dropping open policy: %.% (%)',
      target.tablename, target.policyname, target.policyname;
    execute format('drop policy %I on %I.%I',
                   target.policyname, target.schemaname, target.tablename);
    dropped := dropped + 1;
  end loop;
  raise notice 'open policies dropped: %', dropped;
end $$;

-- -----------------------------------------------------------------------------
-- (4) دالة واحدة للتحقق من المستأجر. بتتستخدم في السياسات الجديدة.
-- بتقارن المستخدم الحالي بعضويته المسجلة على السيرفر.
-- -----------------------------------------------------------------------------
create or replace function public.current_tenant_id()
returns uuid
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select tm.tenant_id
  from public.tenant_memberships tm
  where tm.user_id = auth.uid()
    and tm.is_active is not false
  limit 1
$$;

revoke all on function public.current_tenant_id() from public;
grant execute on function public.current_tenant_id() to authenticated;

commit;

-- =============================================================================
-- بعد التشغيل، شغّل 02_rls_audit.sql تاني. لازم:
--   - (1) فاضية
--   - (3) فاضية
--   - (6) فاضية
-- لو أي واحدة فيهم لسه فيها صفوف، ابعتلي النتيجة وأنا أكتب السياسة الناقصة.
-- =============================================================================
