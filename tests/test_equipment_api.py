from datetime import datetime, timedelta, timezone
import json

import jwt
import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.core.security import JWT_ALGORITHM, verify_password
from app.models import Base, EquipmentUnit, MaintenanceRecord, User
from conftest import ROOT


def test_native_postgres_and_read_committed(engine):
    with engine.connect() as connection:
        assert 'PostgreSQL' in connection.execute(text('SELECT version()')).scalar_one()
        assert connection.get_isolation_level() == 'READ COMMITTED'


def test_models_match_schema(engine):
    from sqlalchemy import inspect
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == set(Base.metadata.tables)
    assert sum(len(table.columns) for table in Base.metadata.tables.values()) == 36
    assert sum(len(table.foreign_keys) for table in Base.metadata.tables.values()) == 9
    for name, model in Base.metadata.tables.items():
        actual = inspector.get_columns(name)
        assert [c['name'] for c in actual] == list(model.columns.keys())
        for column in actual:
            declared = model.columns[column['name']]
            assert column['nullable'] == declared.nullable
            assert column['type'].compile(dialect=engine.dialect) == declared.type.compile(dialect=engine.dialect)
        checks = {item['name'] for item in inspector.get_check_constraints(name)}
        assert checks == {c.name for c in model.constraints if c.__class__.__name__ == 'CheckConstraint'}
        unique = {item['name'] for item in inspector.get_unique_constraints(name)}
        assert unique == {c.name for c in model.constraints if c.__class__.__name__ == 'UniqueConstraint'}
        fks = inspector.get_foreign_keys(name)
        assert {item['name'] for item in fks} == {c.name for c in model.foreign_key_constraints}
        assert all(item['options']['ondelete'] == 'RESTRICT' and item['options']['onupdate'] == 'RESTRICT' for item in fks)


def test_seed_hashes_match_separate_demo_credentials(factory):
    accounts = json.loads((ROOT / 'docs/demo-accounts.json').read_text(encoding='utf-8'))
    sql = (ROOT / 'database/seed_demo.sql').read_text(encoding='utf-8')
    with factory() as db:
        for account in accounts:
            user = db.execute(select(User).where(User.email == account['email'])).scalar_one()
            assert user.role == account['role']
            assert user.password_hash.startswith('$argon2id$')
            assert verify_password(account['password'], user.password_hash)
            assert account['password'] not in sql


@pytest.mark.parametrize('index', [0, 1, 2])
def test_real_demo_login_and_me(client, index):
    data = json.loads((ROOT / 'docs/demo-accounts.json').read_text(encoding='utf-8'))[index]
    response = client.post('/auth/login', json={'email': data['email'].upper(), 'password': data['password']})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['token_type'] == 'bearer'
    me = client.get('/auth/me', headers={'Authorization': 'Bearer ' + body['access_token']})
    assert me.status_code == 200
    assert me.json()['role'] == data['role']
    assert 'password_hash' not in me.json()


def test_wrong_password_and_missing_auth(client):
    response = client.post('/auth/login', json={'email':'admin@example.invalid','password':'wrong'})
    assert response.status_code == 401
    assert response.headers['www-authenticate'] == 'Bearer'
    assert client.get('/units').status_code == 401


def test_expired_and_forged_tokens(client, settings, ids):
    now = datetime.now(timezone.utc)
    claims = {'sub':str(ids['admin']),'iat':now-timedelta(hours=2),'exp':now-timedelta(hours=1)}
    expired = jwt.encode(claims, settings.jwt_secret_key.get_secret_value(), algorithm=JWT_ALGORITHM)
    assert client.get('/units', headers={'Authorization':'Bearer '+expired}).status_code == 401
    claims['exp'] = now+timedelta(hours=1)
    forged = jwt.encode(claims, 'wrong-secret-that-is-long-enough-for-tests', algorithm=JWT_ALGORITHM)
    assert client.get('/units', headers={'Authorization':'Bearer '+forged}).status_code == 401


@pytest.mark.parametrize('subject', ['0','-1','not-a-number','9'*5000,'9223372036854775808'])
def test_malformed_signed_subject_is_unauthorized(client,settings,subject):
    now=datetime.now(timezone.utc)
    token=jwt.encode({'sub':subject,'iat':now,'exp':now+timedelta(minutes=10)},
                     settings.jwt_secret_key.get_secret_value(),algorithm=JWT_ALGORITHM)
    response=client.get('/units',headers={'Authorization':'Bearer '+token})
    assert response.status_code==401,response.text


def test_role_is_read_from_db_not_claim(client, settings, ids):
    now = datetime.now(timezone.utc)
    token = jwt.encode({'sub':str(ids['student']),'iat':now,'exp':now+timedelta(minutes=10),'role':'ADMIN'},
                       settings.jwt_secret_key.get_secret_value(), algorithm=JWT_ALGORITHM)
    response = client.post('/admin/units', headers={'Authorization':'Bearer '+token}, json={
        'type_id':ids['types'][0],'asset_code':'FORGED','location':'test'})
    assert response.status_code == 403


def test_list_pagination_and_type_filter(client, auth, ids):
    response = client.get('/units', headers=auth['student'], params={'type_id':ids['types'][0],'page_size':2})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['total'] == 4 and len(data['items']) == 2
    assert data['page'] == 1 and data['page_size'] == 2
    assert all(item['type_id'] == ids['types'][0] for item in data['items'])
    assert client.get('/units', headers=auth['student'], params={'page':99}).json()['items'] == []


@pytest.mark.parametrize('params', [{'page':0},{'page_size':101},{'status':'AVAILABLE'},{'type_id':-1},
    {'start_at':'2030-01-01T09:00:00','end_at':'2030-01-01T10:00:00'},
    {'start_at':'2030-01-01T09:00:00+08:00'},
    {'start_at':'2030-01-01T10:00:00Z','end_at':'2030-01-01T09:00:00Z'}])
def test_invalid_filters(client, auth, params):
    response = client.get('/units', headers=auth['student'], params=params)
    assert response.status_code == 422, response.text
    assert 'code' in response.json() and 'message' in response.json()


def test_location_is_literal_and_parameterized(client, auth, fresh_unit):
    assert client.patch(f'/admin/units/{fresh_unit}',headers=auth['admin'],json={'location':'A%_Room'}).status_code == 200
    response = client.get('/units',headers=auth['student'],params={'location':'%'})
    assert response.status_code == 200 and response.json()['total'] == 1
    response = client.get('/units',headers=auth['student'],params={'location':"' OR 1=1 --"})
    assert response.status_code == 200 and response.json()['total'] == 0


def test_availability_overlap_boundary_and_equivalent_timezone(client, auth, ids, factory):
    from app.models import Reservation
    unit_id = ids['units']['DEMO-CAM-001']
    with factory() as db:
        slot = db.execute(select(Reservation).where(Reservation.unit_id==unit_id,
            Reservation.status=='RESERVED').order_by(Reservation.start_at)).scalars().first()
        latest = db.execute(select(func.max(Reservation.end_at)).where(Reservation.unit_id==unit_id,
            Reservation.status=='RESERVED')).scalar_one()
        start, end = slot.start_at, slot.end_at
    def available(start, end):
        response=client.get('/units',headers=auth['student'],params={'start_at':start.isoformat(),'end_at':end.isoformat()})
        assert response.status_code==200,response.text
        return {item['unit_id'] for item in response.json()['items']}
    assert unit_id not in available(start+timedelta(minutes=30),end+timedelta(minutes=30))
    assert unit_id in available(latest,latest+timedelta(hours=1))
    assert available(start,end)==available(start.astimezone(timezone(timedelta(hours=8))),end.astimezone(timezone(timedelta(hours=8))))


def test_unit_detail_exposes_unreturned_flag_not_user_details(client, auth, ids):
    response=client.get(f"/units/{ids['units']['DEMO-CAM-003']}",headers=auth['student'])
    assert response.status_code==200 and response.json()['has_unreturned_loan'] is True
    assert 'borrower_id' not in response.json()
    assert client.get('/units/999999',headers=auth['student']).status_code==404


def test_type_create_patch_and_nullable_description(client, auth):
    category_id=client.get('/equipment-types',headers=auth['student']).json()['items'][0]['category_id']
    response=client.post('/admin/equipment-types',headers=auth['admin'],json={
        'category_id':category_id,'name':'新类型','model':'MODEL-NEW','description':'说明'})
    assert response.status_code==201,response.text
    type_id=response.json()['type_id']
    response=client.patch(f'/admin/equipment-types/{type_id}',headers=auth['admin'],json={'description':None,'name':'更新类型'})
    assert response.status_code==200 and response.json()['description'] is None
    assert client.patch(f'/admin/equipment-types/{type_id}',headers=auth['admin'],json={'model':None}).status_code==422
    assert client.patch(f'/admin/equipment-types/{type_id}',headers=auth['admin'],json={}).status_code==422


def test_categories_for_equipment_type_form(client, auth):
    path = '/admin/equipment-categories'
    assert client.get(path).status_code == 401
    assert client.get(path, headers=auth['student']).status_code == 403
    response = client.get(path, headers=auth['admin'], params={'page_size': 1})
    assert response.status_code == 200, response.text
    page = response.json()
    assert page['total'] >= 1 and len(page['items']) == 1
    assert page['items'][0]['category_id'] > 0
    assert page['items'][0]['name']


def test_current_maintenance_can_be_reloaded_and_closed(client, auth, fresh_unit):
    path = f'/admin/units/{fresh_unit}/maintenance'
    current = path + '/current'
    assert client.get(current, headers=auth['student']).status_code == 403
    assert client.get(current, headers=auth['admin']).json() is None
    assert client.get('/admin/units/999999/maintenance/current', headers=auth['admin']).status_code == 404

    started = client.post(path, headers=auth['admin'], json={'reason': 'Clean sensor'})
    assert started.status_code == 201, started.text
    reopened = client.get(current, headers=auth['admin'])
    assert reopened.status_code == 200 and reopened.json() == started.json()
    maintenance_id = reopened.json()['maintenance_id']
    closed = client.post(f'/admin/maintenance/{maintenance_id}/close', headers=auth['admin'])
    assert closed.status_code == 200, closed.text
    assert client.get(current, headers=auth['admin']).json() is None


def test_student_cannot_write_and_unknown_fk_rejected(client,auth,ids):
    data={'type_id':ids['types'][0],'asset_code':'NEW','location':'test'}
    assert client.post('/admin/units',headers=auth['student'],json=data).status_code==403
    data['type_id']=999999
    assert client.post('/admin/units',headers=auth['admin'],json=data).status_code==404


def test_duplicate_asset_rolls_back_other_patch_fields(client,auth,ids,fresh_unit):
    response=client.patch(f'/admin/units/{fresh_unit}',headers=auth['admin'],json={'location':'不应保存','asset_code':'DEMO-CAM-001'})
    assert response.status_code==409 and response.json()['code']=='UNIQUE_CONFLICT'
    current=client.get(f'/units/{fresh_unit}',headers=auth['student']).json()
    assert current['location']=='测试设备室' and current['asset_code']=='TEST-FREE-UNIT'


def test_maintenance_start_close_and_repeat(client,auth,fresh_unit,factory):
    response=client.post(f'/admin/units/{fresh_unit}/maintenance',headers=auth['admin'],json={'reason':'例行检查'})
    assert response.status_code==201,response.text
    record=response.json()
    assert record['ended_at'] is None
    assert client.get(f'/units/{fresh_unit}',headers=auth['student']).json()['status']=='MAINTENANCE'
    again=client.post(f'/admin/units/{fresh_unit}/maintenance',headers=auth['admin'],json={'reason':'重复'})
    assert again.status_code==409
    closed=client.post(f"/admin/maintenance/{record['maintenance_id']}/close",headers=auth['admin'])
    assert closed.status_code==200 and closed.json()['ended_at'] is not None
    assert client.get(f'/units/{fresh_unit}',headers=auth['student']).json()['status']=='ACTIVE'
    assert client.post(f"/admin/maintenance/{record['maintenance_id']}/close",headers=auth['admin']).status_code==409
    with factory() as db:
        assert db.execute(select(func.count()).select_from(MaintenanceRecord).where(MaintenanceRecord.unit_id==fresh_unit)).scalar_one()==1


@pytest.mark.parametrize('asset,code', [('DEMO-CAM-001','UNIT_HAS_ACTIVE_RESERVATION'),
    ('DEMO-CAM-002','UNIT_HAS_UNRETURNED_LOAN'),('DEMO-CAM-003','UNIT_HAS_UNRETURNED_LOAN'),
    ('DEMO-CAM-004','UNIT_RETIRED'),('DEMO-REC-001','ALREADY_IN_MAINTENANCE')])
def test_blocked_maintenance(client,auth,ids,asset,code):
    response=client.post(f"/admin/units/{ids['units'][asset]}/maintenance",headers=auth['admin'],json={'reason':'测试'})
    assert response.status_code==409 and response.json()['code']==code,response.text


def test_retirement_has_guards_and_cannot_bypass_maintenance(client,auth,ids,fresh_unit):
    assert client.patch(f'/admin/units/{fresh_unit}',headers=auth['admin'],json={'status':'MAINTENANCE'}).status_code==422
    assert client.patch(f'/admin/units/{fresh_unit}',headers=auth['admin'],json={'status':'ACTIVE'}).status_code==422
    blocked=client.patch(f"/admin/units/{ids['units']['DEMO-CAM-001']}",headers=auth['admin'],json={'status':'RETIRED'})
    assert blocked.status_code==409
    response=client.patch(f'/admin/units/{fresh_unit}',headers=auth['admin'],json={'status':'RETIRED'})
    assert response.status_code==200 and response.json()['status']=='RETIRED'


def test_injected_failure_rolls_back_unit_and_maintenance(client,auth,fresh_unit,factory):
    def fail_after_sql(session, context):
        if any(isinstance(item,MaintenanceRecord) and item.reason=='ROLLBACK_TEST' for item in session.new):
            raise RuntimeError('injected after SQL flush')
    event.listen(Session,'after_flush',fail_after_sql)
    try:
        response=client.post(f'/admin/units/{fresh_unit}/maintenance',headers=auth['admin'],json={'reason':'ROLLBACK_TEST'})
    finally:
        event.remove(Session,'after_flush',fail_after_sql)
    assert response.status_code==500 and response.json()['code']=='INTERNAL_ERROR'
    with factory() as db:
        assert db.get(EquipmentUnit,fresh_unit).status=='ACTIVE'
        assert db.execute(select(func.count()).select_from(MaintenanceRecord).where(MaintenanceRecord.unit_id==fresh_unit)).scalar_one()==0
