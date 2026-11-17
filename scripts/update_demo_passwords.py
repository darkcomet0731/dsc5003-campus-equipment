"""Upgrade only the three fictional demo account hashes.
"""
from pathlib import Path
import json
import sys

from sqlalchemy import select

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'backend'))
from app.core.config import get_settings
from app.core.database import make_session_factory
from app.core.security import hash_password
from app.models import User

accounts = json.loads((ROOT / 'docs/demo-accounts.json').read_text(encoding='utf-8'))
factory = make_session_factory(get_settings())
try:
    with factory.begin() as db:
        for account in accounts:
            user = db.execute(select(User).where(User.email == account['email'])).scalar_one_or_none()
            if user is None or user.role != account['role']:
                raise SystemExit('演示账号缺失或角色不符，整笔更新已回滚；请先核对现有数据。')
            user.password_hash = hash_password(account['password'])
    print('三个演示账号已更新为 Argon2id，其他用户和业务记录未改动。')
finally:
    factory.kw['bind'].dispose()
