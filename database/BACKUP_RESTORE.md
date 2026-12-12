# النسخة الاحتياطية والاسترجاع

نسخة كاملة من بيانات السحابة كل يوم، محفوظة برّه Supabase لمدة 30 يوم.

## إيه اللي بيحصل

- GitHub Actions بيشتغل كل يوم الساعة 02:15 UTC.
- بياخد `pg_dump` من قاعدة Supabase كلها: كل الجداول، وكل الصفوف، وكل المخطط.
- الملف بيتضغط ويتحفظ في Artifacts لمدة 30 يوم.
- أي يوم أقدم من 30 يوم بيتحذف تلقائيًا.
- المفتاح مش في الكود: بيتقري من `SUPABASE_DB_URL` في Secrets.

## إعداد لمرة واحدة (يدوي)

1. من Supabase: **Project Settings → Database → Connection string → URI**.
   خد الرابط اللي فيه كلمة السر، وشيل `?pgbouncer=true` لو موجود.
   الشكل: `postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`
2. من GitHub: **Settings → Secrets and variables → Actions → New repository secret**.
   الاسم: `SUPABASE_DB_URL` — القيمة: الرابط اللي فوق.
3. شغّل الـ workflow مرة باليد للتجربة: **Actions → Cloud backup → Run workflow**.

> لو ظهر خطأ `timeout` أو `connection refused`، جرّب منفذ `6543` بدل `5432`
> وأضف `?sslmode=require`.

## تشوف النسخ الموجودة

**Actions → Cloud backup → أي تشغيل ناجح → Artifacts**.
اسم الملف: `supabase-YYYYMMDD-HHMMSS.dump.gz`.

## ترجّع نسخة (استرجاع)

الاسترجاع بيكتب فوق البيانات الحالية. اعمله على مشروع فاضي أو تجربة الأول.

### 1. نزّل الملف
من صفحة الـ Artifact، نزّل الـ zip وفكّه. تطلعلك `supabase-....dump.gz`.

### 2. فكّ الضغط
```bash
gunzip supabase-20261211-021500.dump.gz
```

### 3. رجّع البيانات
على مشروع Supabase جديد (مش الإنتاج):
```bash
pg_restore \
  --dbname "postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres" \
  --no-owner --no-privileges --clean --if-exists \
  supabase-20261211-021500.dump
```

للرجوع على نفس المشروع (وقّف التطبيقات الأول):
```bash
pg_restore --dbname "$SUPABASE_DB_URL" --clean --if-exists --no-owner supabase-20261211-021500.dump
```

### 4. تحقق بعد الاسترجاع
شغّل في SQL Editor:
```sql
select table_schema, table_name
from information_schema.tables
where table_schema = 'public' and table_type = 'BASE TABLE'
order by table_name;

select count(*) from public.operations;
select count(*) from public.operation_changes;
```

قارن الأرقام مع اللي في النسخة. لو ناقصة، متكملش.

### 5. RLS بعد الاسترجاع
الاسترجاع بيرجّع الجداول والصفوف. لو رجّعت على مشروع جديد، شغّل
`database/sql/03_rls_hardening.sql` بعدين `02_rls_audit.sql` للتأكد.

## استرجاع جدول واحد بس

```bash
pg_restore --dbname "$SUPABASE_DB_URL" \
  --table=operations --data-only --no-owner \
  supabase-20261211-021500.dump
```

## لو GitHub Actions مش متاح

بديل يدوي بنفس النتيجة:
```bash
pg_dump "$SUPABASE_DB_URL" --format=custom --no-owner --file=backup-$(date +%F).dump
```
احفظ الملف على جهازك أو على Drive. امسح اللي أقدم من 30 يوم.
