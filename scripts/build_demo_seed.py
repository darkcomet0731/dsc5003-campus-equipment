"""Rebuild the demo seed with fresh Argon2id hashes.
"""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'backend'))
from app.core.security import hash_password

accounts = json.loads((ROOT / 'docs/demo-accounts.json').read_text(encoding='utf-8'))
assert [account['role'] for account in accounts] == ['STUDENT', 'STUDENT', 'ADMIN']
template = (ROOT / 'database/seed_demo.template.sql').read_text(encoding='utf-8')
for marker, account in zip(['__STUDENT_A_HASH__', '__STUDENT_B_HASH__', '__ADMIN_HASH__'], accounts):
    assert account['email'] in template
    assert marker in template
    template = template.replace(marker, hash_password(account['password']).replace("'", "''"))
assert '__STUDENT_' not in template and '__ADMIN_HASH__' not in template
(ROOT / 'database/seed_demo.sql').write_text(template, encoding='utf-8')
print('已生成 Argon2id 演示数据脚本。测试邮箱和密码见 docs/demo-accounts.json。')
