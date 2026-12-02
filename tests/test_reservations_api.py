from datetime import timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token
from app.models import Loan, Reservation
from app.services.availability import database_now


def slot(factory, days=1):
    with factory() as db:
        start = database_now(db) + timedelta(days=days)
    return start, start + timedelta(hours=1)


def book(client, auth, unit_id, start, end, role='student', **extra):
    return client.post('/reservations', headers=auth[role], json={
        'unit_id': unit_id, 'start_at': start.isoformat(), 'end_at': end.isoformat(), **extra,
    })


def seed_reservation(factory, ids, unit_id, *, start=None, end=None,
                     status='RESERVED', borrower_id=None):
    with factory.begin() as db:
        now = database_now(db)
        item = Reservation(borrower_id=borrower_id or ids['student'], unit_id=unit_id,
            start_at=start or now-timedelta(minutes=5), end_at=end or now+timedelta(hours=1),
            status=status)
        db.add(item)
        db.flush()
        return item.reservation_id


def test_create_and_personal_history(client, auth, ids, fresh_unit, factory):
    start, end = slot(factory, days=30)
    response = book(client, auth, fresh_unit, start, end)
    assert response.status_code == 201, response.text
    item = response.json()
    assert item['borrower_id'] == ids['student']
    assert item['status'] == 'RESERVED' and item['loan'] is None
    assert item['asset_code'] == 'TEST-FREE-UNIT' and not item['is_overdue']
    assert 'password_hash' not in item
    history = client.get('/reservations/me', headers=auth['student'], params={
        'status': 'RESERVED', 'page_size': 1,
    })
    assert history.status_code == 200, history.text
    assert history.json()['items'][0]['reservation_id'] == item['reservation_id']
    assert history.json()['page_size'] == 1
    assert client.get('/reservations/me', headers=auth['student'],
        params={'page': 999}).json()['items'] == []
    with factory() as db:
        assert db.get(Reservation, item['reservation_id']).borrower_id == ids['student']


def test_overlap_boundary_and_equivalent_timezones(client, auth, fresh_unit, factory):
    start, end = slot(factory)
    assert book(client, auth, fresh_unit, start, end).status_code == 201
    for a, b in [(start, end), (start-timedelta(minutes=5), end+timedelta(minutes=5)),
                 (start+timedelta(minutes=30), end+timedelta(minutes=30))]:
        response = book(client, auth, fresh_unit, a, b)
        assert response.status_code == 409 and response.json()['code'] == 'SLOT_CONFLICT'
    east = timezone(timedelta(hours=8))
    assert book(client, auth, fresh_unit, start.astimezone(east), end.astimezone(east)).status_code == 409
    assert book(client, auth, fresh_unit, end, end+timedelta(hours=1)).status_code == 201


def test_other_unit_same_time_and_cancelled_slot(client, auth, fresh_unit, ids, factory):
    start, end = slot(factory)
    reservation = book(client, auth, fresh_unit, start, end).json()
    assert book(client, auth, ids['units']['DEMO-REC-002'], start, end).status_code == 201
    response = client.post(f"/reservations/{reservation['reservation_id']}/cancel", headers=auth['student'])
    assert response.status_code == 200 and response.json()['status'] == 'CANCELLED'
    assert book(client, auth, fresh_unit, start, end).status_code == 201
    assert client.post(f"/reservations/{reservation['reservation_id']}/cancel", headers=auth['student']).status_code == 409


@pytest.mark.parametrize('case', ['past', 'equal', 'reversed', 'naive', 'borrower', 'status', 'unit', 'extra'])
def test_invalid_creation(client, auth, fresh_unit, factory, case):
    start, end = slot(factory)
    data = {'unit_id': fresh_unit, 'start_at': start.isoformat(), 'end_at': end.isoformat()}
    if case == 'past':
        data['start_at'] = (start-timedelta(days=2)).isoformat()
    elif case == 'equal':
        data['end_at'] = data['start_at']
    elif case == 'reversed':
        data['start_at'], data['end_at'] = data['end_at'], data['start_at']
    elif case == 'naive':
        data['start_at'] = start.replace(tzinfo=None).isoformat()
    elif case == 'borrower':
        data['borrower_id'] = 999
    elif case == 'status':
        data['status'] = 'RETURNED'
    elif case == 'unit':
        data['unit_id'] = 0
    else:
        data['unexpected'] = True
    response = client.post('/reservations', headers=auth['student'], json=data)
    assert response.status_code == 422, response.text
    assert 'code' in response.json() and 'message' in response.json()


def test_availability_is_private_and_consistent(client, auth, fresh_unit, factory):
    start, end = slot(factory)
    assert book(client, auth, fresh_unit, start, end).status_code == 201
    def query(a, b):
        return client.get(f'/units/{fresh_unit}/availability', headers=auth['student'],
            params={'start_at': a.isoformat(), 'end_at': b.isoformat()})
    response = query(start, end)
    assert response.status_code == 200, response.text
    body = response.json()
    assert not body['available'] and len(body['occupied']) == 1
    assert body['reason_code'] == 'SLOT_CONFLICT'
    assert set(body['occupied'][0]) == {'start_at', 'end_at', 'status'}
    assert query(end, end+timedelta(hours=1)).json()['available']
    assert query(end, start).status_code == 422
    assert client.get(f'/units/{fresh_unit}/availability', headers=auth['student']).status_code == 422


@pytest.mark.parametrize('asset', ['DEMO-REC-001', 'DEMO-CAM-004'])
def test_unavailable_equipment(client, auth, ids, factory, asset):
    start, end = slot(factory)
    response = book(client, auth, ids['units'][asset], start, end)
    assert response.status_code == 409 and response.json()['code'] == 'UNIT_UNAVAILABLE'
    response = client.get(f"/units/{ids['units'][asset]}/availability", headers=auth['student'],
        params={'start_at': start.isoformat(), 'end_at': end.isoformat()})
    assert response.status_code == 200 and not response.json()['available']


def test_ownership_admin_filters_and_missing_resources(client, auth, ids, settings, fresh_unit, factory):
    start, end = slot(factory)
    own = book(client, auth, fresh_unit, start, end).json()
    other_id = ids['users']['student.b@example.invalid']
    other = {'Authorization': 'Bearer '+create_access_token(other_id, settings)}
    assert client.post(f"/reservations/{own['reservation_id']}/cancel", headers=other).status_code == 403
    assert all(item['borrower_id'] == other_id for item in
        client.get('/reservations/me', headers=other).json()['items'])
    assert client.get('/admin/reservations', headers=auth['student']).status_code == 403
    response = client.get('/admin/reservations', headers=auth['admin'], params={
        'unit_id': fresh_unit, 'borrower_id': ids['student'], 'status': 'RESERVED'})
    assert response.status_code == 200 and response.json()['total'] == 1
    assert book(client, auth, 99999999, start, end).status_code == 404
    assert client.post('/reservations/99999999/cancel', headers=auth['student']).status_code == 404
    assert client.get('/units/99999999/availability', headers=auth['student'], params={
        'start_at': start.isoformat(), 'end_at': end.isoformat()}).status_code == 404


@pytest.mark.parametrize('params', [{'page': 0}, {'page_size': 101}, {'status': 'EXPIRED'}])
def test_invalid_history_filters(client, auth, params):
    assert client.get('/reservations/me', headers=auth['student'], params=params).status_code == 422


def test_expired_reservation_cannot_cancel(client, auth, ids, fresh_unit, factory):
    with factory() as db:
        now = database_now(db)
    rid = seed_reservation(factory, ids, fresh_unit, start=now-timedelta(hours=2), end=now-timedelta(hours=1))
    response = client.post(f'/reservations/{rid}/cancel', headers=auth['student'])
    assert response.status_code == 409 and response.json()['code'] == 'CANCELLATION_WINDOW_CLOSED'


def test_no_authentication_on_all_b_endpoints(client, factory):
    start, end = slot(factory)
    calls = [client.get('/reservations/me'), client.get('/admin/reservations'),
        client.post('/reservations', json={'unit_id': 1, 'start_at': start.isoformat(), 'end_at': end.isoformat()}),
        client.post('/reservations/1/cancel'), client.post('/admin/reservations/1/checkout'),
        client.post('/admin/reservations/1/return'), client.get('/units/1/availability',
            params={'start_at': start.isoformat(), 'end_at': end.isoformat()})]
    assert [r.status_code for r in calls] == [401]*len(calls)


def test_administrator_does_not_become_student_borrower(client, auth, fresh_unit, factory):
    start, end = slot(factory)
    response = book(client, auth, fresh_unit, start, end, role='admin')
    assert response.status_code == 403 and response.json()['code'] == 'FORBIDDEN'
