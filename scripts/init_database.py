"""Initialize a dedicated empty PostgreSQL database.
"""
from pathlib import Path
import argparse
import sys

import psycopg
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'backend'))
from app.core.config import get_settings

parser = argparse.ArgumentParser()
parser.add_argument('--schema-only', action='store_true')
parser.add_argument('--seed-only', action='store_true')
args = parser.parse_args()
if args.schema_only and args.seed_only:
    parser.error('schema-only 与 seed-only 不能同时使用')
url = make_url(get_settings().database_url.get_secret_value())
dsn = url.set(drivername='postgresql').render_as_string(hide_password=False)
expected = {'users', 'categories', 'equipment_types', 'equipment_units', 'reservations', 'loans', 'maintenance_records'}
with psycopg.connect(dsn, autocommit=True) as connection:
    existing = {row[0] for row in connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()}
    if not args.seed_only:
        if existing:
            raise SystemExit('目标库 public 中已有表，已停止；请使用新的专用空数据库。')
        connection.execute((ROOT / 'database/schema.sql').read_text(encoding='utf-8'))
        print('已建立七张表。')
    elif not expected <= existing:
        raise SystemExit('目标库缺少项目表，请先执行 schema.sql。')
    if not args.schema_only:
        for table in sorted(expected):
            if connection.execute(psycopg.sql.SQL('SELECT EXISTS (SELECT 1 FROM {})').format(
                    psycopg.sql.Identifier(table))).fetchone()[0]:
                raise SystemExit('项目表已有数据，未覆盖。旧演示账号可用 update_demo_passwords.py 更新密码。')
        connection.execute((ROOT / 'database/seed_demo.sql').read_text(encoding='utf-8'))
        print('已导入演示数据与 Argon2id 测试账号。')
