import glob, os

patterns = ['معلومات الجلسة', 'معلومات الجهاز', 'الإجراءات', 'طلبات الغرفة', 'إنهاء ودفع', 'وضع جباية']
for root, dirs, files in os.walk('.'):
    if any(x in root for x in ['node_modules', '.git', '.freebuff', 'backup']):
        continue
    for file in files:
        if file.endswith('.py'):
            p = os.path.join(root, file)
            try:
                with open(p, 'r', encoding='utf-8', errors='ignore') as fp:
                    for i, line in enumerate(fp, 1):
                        for pat in patterns:
                            if pat in line:
                                print(f'{p}:{i}:{pat}: {line.strip()[:80]}')
            except Exception:
                pass
