from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import MaintenanceRecord


@pytest.mark.parametrize('method,path,payload', [
    ('POST','/admin/equipment-types',{'category_id':1,'name':'Unauthorized','model':'TEST'}),
    ('PATCH','/admin/equipment-types/{type_id}',{'name':'Unauthorized'}),
    ('POST','/admin/units',{'type_id':1,'asset_code':'UNAUTHORIZED','location':'test'}),
    ('PATCH','/admin/units/{unit_id}',{'location':'Unauthorized'}),
    ('POST','/admin/units/{unit_id}/maintenance',{'reason':'Unauthorized'}),
    ('POST','/admin/maintenance/{maintenance_id}/close',None),
])
def test_all_admin_routes_reject_student(client,auth,ids,factory,method,path,payload):
    with factory() as db:
        maintenance_id=db.execute(select(MaintenanceRecord.maintenance_id)).scalars().first()
    path=path.format(type_id=ids['types'][0],unit_id=ids['units']['DEMO-REC-001'],maintenance_id=maintenance_id)
    response=client.request(method,path,headers=auth['student'],json=payload)
    assert response.status_code==403,response.text
    assert response.json()['code']=='FORBIDDEN'


def test_concurrent_maintenance_close_exactly_one_success(app,client,auth,fresh_unit,factory):
    opened=client.post(f'/admin/units/{fresh_unit}/maintenance',headers=auth['admin'],json={'reason':'关闭并发检查'})
    assert opened.status_code==201
    record_id=opened.json()['maintenance_id']
    barrier=Barrier(2)
    def request():
        with TestClient(app,raise_server_exceptions=False) as local:
            barrier.wait(timeout=5)
            response=local.post(f'/admin/maintenance/{record_id}/close',headers=auth['admin'])
            return response.status_code,response.json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(request) for _ in range(2)]
        responses=[future.result(timeout=15) for future in futures]
    assert sorted(code for code,body in responses)==[200,409],responses
    with factory() as db:
        assert db.get(MaintenanceRecord,record_id).ended_at is not None
