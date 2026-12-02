from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from threading import Barrier
import time

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.models import Loan, Reservation
from app.services.availability import database_now, lock_equipment_unit
from conftest import ROOT
from test_reservations_api import book, seed_reservation, slot
from test_transactions import wait_for_database_lock


def test_twenty_clients_ten_rounds(app, auth, fresh_unit, factory):
    start, _ = slot(factory, days=30)
    rounds = []
    for round_number in range(10):
        barrier = Barrier(20)
        a = start+timedelta(hours=2*round_number)
        b = a+timedelta(hours=1)
        def request():
            with TestClient(app, raise_server_exceptions=False) as client:
                barrier.wait(timeout=15)
                response = book(client, auth, fresh_unit, a, b)
                return response.status_code, response.json()
        with ThreadPoolExecutor(max_workers=20) as executor:
            responses = list(executor.map(lambda _: request(), range(20)))
        codes = [r[0] for r in responses]
        assert codes.count(201) == 1 and codes.count(409) == 19, responses
        assert all(body['code'] == 'SLOT_CONFLICT' for code, body in responses if code == 409)
        with factory() as db:
            count = db.scalar(select(func.count()).select_from(Reservation).where(
                Reservation.unit_id == fresh_unit, Reservation.start_at == a))
        assert count == 1
        rounds.append({'round': round_number+1, 'start_at': a.isoformat(), 'end_at': b.isoformat(),
                       'responses': codes, 'success': 1, 'conflicts': 19, 'database_rows': count})
    with factory() as db:
        count = db.scalar(select(func.count()).select_from(Reservation).where(Reservation.unit_id == fresh_unit))
        version = db.scalar(select(func.version()))
        isolation = db.connection().get_isolation_level()
    assert count == 10
    (ROOT / 'results/b-concurrency.json').write_text(json.dumps({
        'measured_at': datetime.now(timezone.utc).isoformat(), 'postgresql': version,
        'isolation_level': isolation, 'clients_per_round': 20, 'rounds': rounds,
        'total_success': 10, 'total_conflicts': 190, 'final_database_rows': count,
    }, ensure_ascii=False, indent=2), encoding='utf-8')


def test_waiting_booking_rechecks_committed_conflict(client, auth, ids, fresh_unit, factory, dsn):
    start, end = slot(factory)
    with factory() as holder:
        holder.begin()
        lock_equipment_unit(holder, fresh_unit)
        holder.add(Reservation(borrower_id=ids['student'], unit_id=fresh_unit,
            start_at=start, end_at=end, status='RESERVED'))
        holder.flush()
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(book, client, auth, fresh_unit, start, end)
            try:
                assert wait_for_database_lock(dsn), 'No real PostgreSQL lock wait observed'
                assert not pending.done()
            finally:
                holder.commit()
            response = pending.result(timeout=10)
    assert response.status_code == 409 and response.json()['code'] == 'SLOT_CONFLICT'


def test_waiting_booking_rechecks_cancelled_slot(client, auth, ids, fresh_unit, factory, dsn):
    start, end = slot(factory)
    rid = seed_reservation(factory, ids, fresh_unit, start=start, end=end)
    with factory() as holder:
        holder.begin()
        lock_equipment_unit(holder, fresh_unit)
        holder.get(Reservation, rid).status = 'CANCELLED'
        holder.flush()
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(book, client, auth, fresh_unit, start, end)
            try:
                assert wait_for_database_lock(dsn)
            finally:
                holder.commit()
            response = pending.result(timeout=10)
    assert response.status_code == 201, response.text


def test_waiting_booking_uses_time_after_lock(client, auth, fresh_unit, factory, dsn):
    with factory() as holder:
        holder.begin()
        lock_equipment_unit(holder, fresh_unit)
        start = database_now(holder)+timedelta(seconds=1)
        end = start+timedelta(hours=1)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(book, client, auth, fresh_unit, start, end)
            try:
                assert wait_for_database_lock(dsn)
                while database_now(holder) <= start:
                    time.sleep(0.02)
            finally:
                holder.commit()
            response = pending.result(timeout=10)
    assert response.status_code == 422 and response.json()['code'] == 'START_IN_PAST'


def test_waiting_checkout_uses_time_after_lock(client, auth, ids, fresh_unit, factory, dsn):
    with factory() as db:
        now = database_now(db)
    end = now+timedelta(seconds=1)
    rid = seed_reservation(factory, ids, fresh_unit, start=now-timedelta(minutes=1), end=end)
    with factory() as holder:
        holder.begin()
        lock_equipment_unit(holder, fresh_unit)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(client.post, f'/admin/reservations/{rid}/checkout', headers=auth['admin'])
            try:
                assert wait_for_database_lock(dsn)
                while database_now(holder) <= end:
                    time.sleep(0.02)
            finally:
                holder.commit()
            response = pending.result(timeout=10)
    assert response.status_code == 409 and response.json()['code'] == 'CHECKOUT_WINDOW_CLOSED'


def test_parallel_pickup_and_return_exactly_once(app, auth, ids, fresh_unit, factory):
    rid = seed_reservation(factory, ids, fresh_unit)
    for action in ['checkout', 'return']:
        barrier = Barrier(2)
        def request():
            with TestClient(app, raise_server_exceptions=False) as client:
                barrier.wait(timeout=5)
                return client.post(f'/admin/reservations/{rid}/{action}', headers=auth['admin']).status_code
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: request(), range(2)))
        assert sorted(responses) == [200, 409]
    with factory() as db:
        assert db.get(Reservation, rid).status == 'RETURNED'
        assert db.scalar(select(func.count()).select_from(Loan).where(Loan.reservation_id == rid)) == 1


def test_parallel_booking_and_maintenance_share_lock(app, auth, fresh_unit, factory):
    start, end = slot(factory)
    barrier = Barrier(2)
    def request(maintenance):
        with TestClient(app, raise_server_exceptions=False) as client:
            barrier.wait(timeout=5)
            if maintenance:
                return client.post(f'/admin/units/{fresh_unit}/maintenance',
                    headers=auth['admin'], json={'reason': 'concurrent'}).status_code
            return book(client, auth, fresh_unit, start, end).status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(request, [True, False]))
    assert sorted(responses) == [201, 409]


def test_parallel_checkout_and_cancel_share_lock(app, auth, ids, fresh_unit, factory):
    rid = seed_reservation(factory, ids, fresh_unit)
    barrier = Barrier(2)
    def request(cancel):
        with TestClient(app, raise_server_exceptions=False) as client:
            barrier.wait(timeout=5)
            path = f'/reservations/{rid}/cancel' if cancel else f'/admin/reservations/{rid}/checkout'
            return client.post(path, headers=auth['student' if cancel else 'admin']).status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(request, [True, False]))
    assert sorted(responses) == [200, 409]
    with factory() as db:
        item = db.get(Reservation, rid)
        count = db.scalar(select(func.count()).select_from(Loan).where(Loan.reservation_id == rid))
        assert (item.status, count) in [('CANCELLED', 0), ('BORROWED', 1)]
