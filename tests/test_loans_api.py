from datetime import timedelta

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.models import Loan, Reservation
from app.services.availability import database_now
from test_reservations_api import book, seed_reservation, slot


def test_pickup_return_and_history(client, auth, ids, fresh_unit, factory):
    rid = seed_reservation(factory, ids, fresh_unit)
    response = client.post(f'/admin/reservations/{rid}/checkout', headers=auth['admin'])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['status'] == 'BORROWED'
    assert body['loan']['pickup_operator_id'] == ids['admin']
    assert body['loan']['returned_at'] is None
    assert client.post(f'/admin/reservations/{rid}/checkout', headers=auth['admin']).status_code == 409
    assert client.post(f'/reservations/{rid}/cancel', headers=auth['student']).status_code == 409
    response = client.post(f'/admin/reservations/{rid}/return', headers=auth['admin'])
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'RETURNED'
    assert response.json()['loan']['return_operator_id'] == ids['admin']
    assert response.json()['loan']['returned_at'] >= response.json()['loan']['picked_up_at']
    assert client.post(f'/admin/reservations/{rid}/return', headers=auth['admin']).status_code == 409
    with factory() as db:
        assert db.get(Reservation, rid).status == 'RETURNED'
        assert db.scalar(select(func.count()).select_from(Loan).where(Loan.reservation_id == rid)) == 1
    history = client.get('/reservations/me', headers=auth['student'], params={'status': 'RETURNED'}).json()
    assert any(item['reservation_id'] == rid and item['loan']['returned_at'] for item in history['items'])


@pytest.mark.parametrize('offset', [-2, 1])
def test_checkout_outside_window(client, auth, ids, fresh_unit, factory, offset):
    with factory() as db:
        now = database_now(db)
    rid = seed_reservation(factory, ids, fresh_unit,
        start=now+timedelta(hours=offset), end=now+timedelta(hours=offset+1))
    response = client.post(f'/admin/reservations/{rid}/checkout', headers=auth['admin'])
    assert response.status_code == 409 and response.json()['code'] == 'CHECKOUT_WINDOW_CLOSED'


def test_return_requires_borrowed_and_admin(client, auth, ids, fresh_unit, factory):
    rid = seed_reservation(factory, ids, fresh_unit)
    assert client.post(f'/admin/reservations/{rid}/return', headers=auth['admin']).status_code == 409
    for action in ['checkout', 'return']:
        assert client.post(f'/admin/reservations/{rid}/{action}', headers=auth['student']).status_code == 403
        assert client.post(f'/admin/reservations/999999/{action}', headers=auth['admin']).status_code == 404
    assert client.post(f'/reservations/{rid}/cancel', headers=auth['student']).status_code == 200
    assert client.post(f'/admin/reservations/{rid}/checkout', headers=auth['admin']).status_code == 409


def test_overdue_allows_future_reservation_but_blocks_second_pickup(client, auth, ids, fresh_unit, factory):
    with factory.begin() as db:
        now = database_now(db)
        previous = Reservation(borrower_id=ids['student'], unit_id=fresh_unit, status='BORROWED',
            start_at=now-timedelta(hours=3), end_at=now-timedelta(hours=1))
        db.add(previous)
        db.flush()
        db.add(Loan(reservation_id=previous.reservation_id, picked_up_at=previous.start_at,
            pickup_operator_id=ids['admin']))
        previous_id = previous.reservation_id
    start, end = slot(factory)
    assert book(client, auth, fresh_unit, start, end).status_code == 201
    rid = seed_reservation(factory, ids, fresh_unit)
    history = client.get('/reservations/me', headers=auth['student'], params={'status': 'BORROWED'}).json()
    assert any(item['reservation_id'] == previous_id and item['is_overdue'] for item in history['items'])
    response = client.post(f'/admin/reservations/{rid}/checkout', headers=auth['admin'])
    assert response.status_code == 409 and response.json()['code'] == 'UNIT_HAS_UNRETURNED_LOAN'
    assert client.post(f'/admin/reservations/{previous_id}/return', headers=auth['admin']).status_code == 200
    assert client.post(f'/admin/reservations/{rid}/checkout', headers=auth['admin']).status_code == 200


def test_injected_pickup_failure_rolls_back_both_writes(client, auth, ids, fresh_unit, factory):
    rid = seed_reservation(factory, ids, fresh_unit)
    def fail_after_flush(session, context):
        if any(isinstance(item, Loan) and item.reservation_id == rid for item in session.new):
            raise RuntimeError('injected after loan SQL flush')
    event.listen(Session, 'after_flush', fail_after_flush)
    try:
        response = client.post(f'/admin/reservations/{rid}/checkout',
            headers={**auth['admin'], 'Origin': 'http://localhost:5173'})
    finally:
        event.remove(Session, 'after_flush', fail_after_flush)
    assert response.status_code == 500 and response.json()['code'] == 'INTERNAL_ERROR'
    assert response.headers.get('access-control-allow-origin') == 'http://localhost:5173'
    assert response.headers['x-request-id']
    with factory() as db:
        assert db.get(Reservation, rid).status == 'RESERVED'
        assert db.scalar(select(func.count()).select_from(Loan).where(Loan.reservation_id == rid)) == 0


def test_injected_return_failure_rolls_back_both_writes(client, auth, ids, fresh_unit, factory):
    rid = seed_reservation(factory, ids, fresh_unit)
    assert client.post(f'/admin/reservations/{rid}/checkout', headers=auth['admin']).status_code == 200
    def fail_after_flush(session, context):
        if any(isinstance(item, Loan) and item.reservation_id == rid and item.returned_at for item in session.dirty):
            raise RuntimeError('injected return failure')
    event.listen(Session, 'after_flush', fail_after_flush)
    try:
        response = client.post(f'/admin/reservations/{rid}/return', headers=auth['admin'])
    finally:
        event.remove(Session, 'after_flush', fail_after_flush)
    assert response.status_code == 500
    with factory() as db:
        assert db.get(Reservation, rid).status == 'BORROWED'
        loan = db.scalar(select(Loan).where(Loan.reservation_id == rid))
        assert loan.returned_at is None and loan.return_operator_id is None


def test_booking_blocks_maintenance_and_retirement(client, auth, ids, fresh_unit, factory):
    start, end = slot(factory)
    reservation = book(client, auth, fresh_unit, start, end).json()
    assert client.post(f'/admin/units/{fresh_unit}/maintenance', headers=auth['admin'],
        json={'reason': 'scheduled'}).status_code == 409
    assert client.patch(f'/admin/units/{fresh_unit}', headers=auth['admin'], json={'status': 'RETIRED'}).status_code == 409
    assert client.post(f"/reservations/{reservation['reservation_id']}/cancel", headers=auth['student']).status_code == 200
    assert client.post(f'/admin/units/{fresh_unit}/maintenance', headers=auth['admin'],
        json={'reason': 'scheduled'}).status_code == 201


def test_borrowed_without_loan_is_inconsistent(client, auth, ids, fresh_unit, factory):
    rid = seed_reservation(factory, ids, fresh_unit, status='BORROWED')
    response = client.post(f'/admin/reservations/{rid}/return', headers=auth['admin'])
    assert response.status_code == 409 and response.json()['code'] == 'STATE_INCONSISTENT'
