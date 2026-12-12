-- =============================================================================
-- WEMB-MOB-2026 — فحص الكود، عرض الأجهزة، زيادة max_devices
-- شغّل الخطوات بالترتيب: (0) ثم (1) ثم (2) ثم (3).
-- كل الاستعلامات للقراءة فقط إلا الخطوة (3).
-- =============================================================================

-- -----------------------------------------------------------------------------
-- (0) أين يوجد عمود max_devices؟ شغّل ده الأول.
-- لو ظهر جدول باسم مختلف عن activation_codes، استبدل الاسم في الخطوات اللي بعدها.
-- -----------------------------------------------------------------------------
select table_schema, table_name, column_name, data_type
from information_schema.columns
where column_name in ('max_devices', 'devices_limit', 'max_seats', 'device_limit')
  and table_schema not in ('pg_catalog', 'information_schema')
order by table_schema, table_name;


-- -----------------------------------------------------------------------------
-- (1) اعرض الكود نفسه: الحد الحالي وعدد الأجهزة المستخدمة
-- -----------------------------------------------------------------------------
select
  c.id,
  c.code,
  c.max_devices,
  c.is_active,
  c.expires_at,
  c.tenant_id,
  (select count(*) from public.registered_devices d
     where d.activation_code_id = c.id) as devices_used
from public.activation_codes c
where upper(c.code) = 'WEMB-MOB-2026';


-- -----------------------------------------------------------------------------
-- (2) اعرض الأجهزة المسجّلة على الكود (عشان تختار القديم وتمسحه)
-- -----------------------------------------------------------------------------
select
  d.id,
  d.label,
  d.app_version,
  d.created_at as first_seen_at,
  d.last_seen_at,
  d.revoked_at,
  left(d.fingerprint, 12) as fingerprint_short
from public.registered_devices d
join public.activation_codes c on c.id = d.activation_code_id
where upper(c.code) = 'WEMB-MOB-2026'
order by d.last_seen_at desc nulls last;


-- -----------------------------------------------------------------------------
-- (3) زوّد الحد. غيّر 10 للرقم اللي عايزه.
-- -----------------------------------------------------------------------------
update public.activation_codes
set max_devices = 10
where upper(code) = 'WEMB-MOB-2026'
returning id, code, max_devices;


-- -----------------------------------------------------------------------------
-- (4) امسح جهاز قديم (شغّل ده بعد ما تاخد id من الخطوة 2).
-- امسح سطر واحد بس في كل مرة، وتأكد إنه الجهاز القديم فعلًا.
-- -----------------------------------------------------------------------------
-- delete from public.registered_devices
-- where id = 'ضع-id-الجهاز-هنا'
-- returning id, label, last_seen_at;


-- -----------------------------------------------------------------------------
-- (5) بديل آمن للمسح: علّم الجهاز كملغي بدل ما تمسحه (يحتفظ بالسجل).
-- استخدم (4) أو (5) — مش الاتنين.
-- -----------------------------------------------------------------------------
-- update public.registered_devices
-- set revoked_at = now()
-- where id = 'ضع-id-الجهاز-هنا'
-- returning id, label, revoked_at;


-- -----------------------------------------------------------------------------
-- (6) تحقق أخير بعد التعديل: الحد الجديد وعدد الأجهزة
-- -----------------------------------------------------------------------------
select
  c.code,
  c.max_devices,
  count(d.id) as devices_registered,
  count(d.id) filter (where d.revoked_at is null) as devices_active
from public.activation_codes c
left join public.registered_devices d on d.activation_code_id = c.id
where upper(c.code) = 'WEMB-MOB-2026'
group by c.code, c.max_devices;


-- =============================================================================
-- لو الخطوة (0) رجّعت اسم جدول أو عمود مختلف:
--   - بدّل public.activation_codes باسم الجدول اللي ظهر.
--   - بدّل max_devices باسم العمود اللي ظهر.
--   - لو عمود الربط في الأجهزة مش activation_code_id، شغّل ده تعرفه:
--       select conname, conrelid::regclass, confrelid::regclass, pg_get_constraintdef(oid)
--       from pg_constraint where contype = 'f' and confrelid::regclass::text like '%activation%';
-- =============================================================================
