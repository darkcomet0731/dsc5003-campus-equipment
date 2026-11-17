from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import time

import psycopg
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.errors import AppError
from app.models import EquipmentUnit, MaintenanceRecord, Reservation
from app.schemas.equipment import MaintenanceCreate
from app.services.availability import database_now, lock_equipment_unit
from app.services.equipment import start_maintenance


def wait_for_database_lock(dsn, timeout=5):
    deadline=time.monotonic()+timeout
    with psycopg.connect(dsn,autocommit=True) as raw:
        while time.monotonic()<deadline:
            waiting=raw.execute("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                "AND wait_event_type='Lock' AND query LIKE '%equipment_units%'").fetchone()[0]
            if waiting:
                return True
            time.sleep(0.025)
    return False


def test_row_lock_refreshes_orm_identity_map(factory,fresh_unit):
    with factory.begin() as stale_reader:
        cached=stale_reader.get(EquipmentUnit,fresh_unit)
        assert cached.status=='ACTIVE'
        with factory.begin() as writer:
            unit=lock_equipment_unit(writer,fresh_unit)
            unit.location='另一个事务已更新'
        fresh=lock_equipment_unit(stale_reader,fresh_unit)
        assert fresh is cached
        assert fresh.location=='另一个事务已更新'


def test_concurrent_maintenance_exactly_one_success(app,auth,fresh_unit,factory):
    from threading import Barrier
    barrier=Barrier(2)
    def request():
        with TestClient(app,raise_server_exceptions=False) as client:
            barrier.wait(timeout=5)
            response=client.post(f'/admin/units/{fresh_unit}/maintenance',headers=auth['admin'],json={'reason':'并发测试'})
            return response.status_code,response.json()
    with ThreadPoolExecutor(max_workers=2) as executor:
        first=executor.submit(request);second=executor.submit(request)
        responses=[first.result(timeout=15),second.result(timeout=15)]
    assert sorted(r[0] for r in responses)==[201,409],responses
    with factory() as db:
        assert db.get(EquipmentUnit,fresh_unit).status=='MAINTENANCE'
        assert db.execute(select(func.count()).select_from(MaintenanceRecord).where(
            MaintenanceRecord.unit_id==fresh_unit,MaintenanceRecord.ended_at.is_(None))).scalar_one()==1


def test_waiting_maintenance_rechecks_committed_state(client,auth,fresh_unit,factory,ids,dsn):
    holder=factory()
    holder.begin()
    try:
        start_maintenance(holder,fresh_unit,MaintenanceCreate(reason='持锁方先维护'),ids['admin'])
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending=executor.submit(client.post,f'/admin/units/{fresh_unit}/maintenance',
                headers=auth['admin'],json={'reason':'等待方'})
            try:
                assert wait_for_database_lock(dsn),'没有观察到独立数据库会话的真实行锁等待'
                assert not pending.done()
            finally:
                holder.commit()
            response=pending.result(timeout=10)
        assert response.status_code==409 and response.json()['code']=='ALREADY_IN_MAINTENANCE',response.text
    finally:
        holder.close()


def test_waiting_maintenance_rechecks_new_reservation(client,auth,fresh_unit,factory,ids,dsn):
    holder=factory()
    holder.begin()
    try:
        lock_equipment_unit(holder,fresh_unit)
        now=database_now(holder)
        holder.add(Reservation(borrower_id=ids['student'],unit_id=fresh_unit,
            start_at=now+timedelta(days=1),end_at=now+timedelta(days=1,hours=1),status='RESERVED'))
        holder.flush()
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending=executor.submit(client.post,f'/admin/units/{fresh_unit}/maintenance',
                headers=auth['admin'],json={'reason':'等待预约提交后重查'})
            try:
                assert wait_for_database_lock(dsn)
            finally:
                holder.commit()
            response=pending.result(timeout=10)
        assert response.status_code==409 and response.json()['code']=='UNIT_HAS_ACTIVE_RESERVATION',response.text
        with factory() as db:
            assert db.get(EquipmentUnit,fresh_unit).status=='ACTIVE'
            assert db.execute(select(func.count()).select_from(MaintenanceRecord).where(
                MaintenanceRecord.unit_id==fresh_unit)).scalar_one()==0
    finally:
        holder.close()


def test_simulated_b_writer_sees_maintenance_after_lock_wait(fresh_unit,factory,ids,dsn):
    holder=factory()
    holder.begin()
    def simulated_booking_writer():
        # Simulate B writes using the shared lock contract.
        with factory.begin() as db:
            unit=lock_equipment_unit(db,fresh_unit)
            if unit.status!='ACTIVE':
                return 'UNIT_UNAVAILABLE'
            return 'UNEXPECTEDLY_ACTIVE'
    try:
        start_maintenance(holder,fresh_unit,MaintenanceCreate(reason='A 先维护'),ids['admin'])
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending=executor.submit(simulated_booking_writer)
            try:
                assert wait_for_database_lock(dsn)
            finally:
                holder.commit()
            assert pending.result(timeout=10)=='UNIT_UNAVAILABLE'
    finally:
        holder.close()


def test_commit_error_is_reported_before_success_response(client,auth,ids,dsn,factory):
    with psycopg.connect(dsn,autocommit=True) as raw:
        raw.execute("""CREATE FUNCTION test_reject_equipment_commit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF NEW.location = 'COMMIT_FAILURE_TEST' THEN
                RAISE EXCEPTION 'test delayed failure' USING ERRCODE='23505', CONSTRAINT='uq_test_commit';
              END IF;
              RETURN NEW;
            END $$""")
        raw.execute("""CREATE CONSTRAINT TRIGGER test_commit_failure
            AFTER INSERT ON equipment_units DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION test_reject_equipment_commit()""")
    try:
        response=client.post('/admin/units',headers=auth['admin'],json={
            'type_id':ids['types'][0],'asset_code':'COMMIT-FAIL','location':'COMMIT_FAILURE_TEST'})
        assert response.status_code==409,response.text
        assert response.json()['code']=='UNIQUE_CONFLICT'
        with factory() as db:
            assert db.execute(select(EquipmentUnit).where(EquipmentUnit.asset_code=='COMMIT-FAIL')).scalar_one_or_none() is None
    finally:
        with psycopg.connect(dsn,autocommit=True) as raw:
            raw.execute('DROP TRIGGER test_commit_failure ON equipment_units')
            raw.execute('DROP FUNCTION test_reject_equipment_commit()')
