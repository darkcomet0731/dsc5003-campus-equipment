from pathlib import Path
import json
import os
import secrets
import sys

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'backend'))
from app.core.config import Settings
from app.core.security import create_access_token
from app.main import create_app
from app.models import EquipmentType, EquipmentUnit, User


@pytest.fixture(scope='session')
def database_url():
    value = os.environ.get('DSC5003_TEST_DATABASE_URL')
    if not value:
        pytest.exit('需要 DSC5003_TEST_DATABASE_URL，指向专用测试 PostgreSQL；数据库名必须以 dsc5003_a_test 开头。', returncode=2)
    parsed = make_url(value)
    if parsed.drivername != 'postgresql+psycopg' or not (parsed.database or '').startswith('dsc5003_a_test'):
        pytest.exit('拒绝操作非专用测试数据库。名称必须以 dsc5003_a_test 开头，使用同步 psycopg 驱动。', returncode=2)
    return value


@pytest.fixture(scope='session')
def dsn(database_url):
    return make_url(database_url).set(drivername='postgresql').render_as_string(hide_password=False)


@pytest.fixture(scope='session')
def engine(database_url, dsn):
    # Reset only the dedicated test database.
    with psycopg.connect(dsn, autocommit=True) as raw:
        raw.execute('DROP SCHEMA public CASCADE')
        raw.execute('CREATE SCHEMA public')
        raw.execute((ROOT / 'database/schema.sql').read_text(encoding='utf-8'))
    result = create_engine(database_url, isolation_level='READ COMMITTED', pool_pre_ping=True,
        connect_args={'options': '-c timezone=UTC -c lock_timeout=8000 -c statement_timeout=15000'})
    yield result
    result.dispose()


@pytest.fixture(autouse=True)
def reset_data(engine, dsn):
    with psycopg.connect(dsn, autocommit=True) as raw:
        raw.execute('TRUNCATE TABLE maintenance_records, loans, reservations, equipment_units, '
                    'equipment_types, categories, users RESTART IDENTITY CASCADE')
        raw.execute((ROOT / 'database/seed_demo.sql').read_text(encoding='utf-8'))


@pytest.fixture
def factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def settings(database_url):
    return Settings(database_url=database_url, jwt_secret_key=secrets.token_urlsafe(48))


@pytest.fixture
def app(settings, factory):
    return create_app(settings=settings, session_factory=factory)


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def ids(factory):
    with factory() as db:
        users = dict(db.execute(select(User.email, User.user_id)).all())
        units = dict(db.execute(select(EquipmentUnit.asset_code, EquipmentUnit.unit_id)).all())
        types = list(db.execute(select(EquipmentType.type_id).order_by(EquipmentType.type_id)).scalars())
        return {'users': users, 'units': units, 'types': types,
                'admin': users['admin@example.invalid'], 'student': users['student.a@example.invalid']}


@pytest.fixture
def auth(settings, ids):
    return {role: {'Authorization': 'Bearer ' + create_access_token(ids[role], settings)}
            for role in ['admin', 'student']}


@pytest.fixture
def fresh_unit(client, auth, ids):
    response = client.post('/admin/units', headers=auth['admin'], json={
        'type_id': ids['types'][0], 'asset_code': 'TEST-FREE-UNIT', 'location': '测试设备室'
    })
    assert response.status_code == 201, response.text
    return response.json()['unit_id']
