"""Database-level rejection tests: bypass API/Pydantic on purpose."""
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import Reservation


@pytest.mark.parametrize('statement,expected', [
    ("INSERT INTO users(name,email,password_hash) VALUES ('test','student.a@example.invalid','hash')", '23505'),
    ("INSERT INTO equipment_units(type_id,asset_code,location) VALUES (-1,'BAD-FK','test')", '23503'),
    ("INSERT INTO reservations(borrower_id,unit_id,start_at,end_at) VALUES (:student,:unit,'2030-01-01 10:00Z','2030-01-01 09:00Z')", '23514'),
    ("INSERT INTO reservations(borrower_id,unit_id,start_at,end_at) VALUES (:student,:unit,'2030-01-01 10:00Z','2030-01-01 10:00Z')", '23514'),
    ("INSERT INTO reservations(borrower_id,unit_id,start_at,end_at) VALUES (:student,:unit,NULL,'2030-01-01 10:00Z')", '23502'),
    ("INSERT INTO reservations(borrower_id,unit_id,start_at,end_at,status) VALUES (:student,:unit,'2030-01-01 09:00Z','2030-01-01 10:00Z','OVERDUE')", '23514'),
    ("INSERT INTO loans(reservation_id,picked_up_at,returned_at,pickup_operator_id,return_operator_id) VALUES (:reservation,'2030-01-01 10:00Z','2030-01-01 09:00Z',:admin,:admin)", '23514'),
    ("INSERT INTO loans(reservation_id,picked_up_at,returned_at,pickup_operator_id) VALUES (:reservation,'2030-01-01 09:00Z','2030-01-01 10:00Z',:admin)", '23514'),
    ("INSERT INTO loans(reservation_id,picked_up_at,pickup_operator_id,return_operator_id) VALUES (:reservation,'2030-01-01 09:00Z',:admin,:admin)", '23514'),
    ("INSERT INTO loans(reservation_id,picked_up_at,pickup_operator_id) SELECT reservation_id,picked_up_at,pickup_operator_id FROM loans LIMIT 1", '23505'),
    ("INSERT INTO maintenance_records(unit_id,operator_id,started_at,ended_at,reason) VALUES (:unit,:admin,'2030-01-01 10:00Z','2030-01-01 09:00Z','test')", '23514'),
    ("DELETE FROM equipment_units WHERE unit_id=:unit", '23001'),
    ("INSERT INTO users(name,email,password_hash,role) VALUES ('test','bad.role@example.invalid','hash','OWNER')", '23514'),
])
def test_native_database_rejects_invalid_data(factory,ids,statement,expected):
    with factory() as db:
        reservation=db.execute(select(Reservation.reservation_id).where(Reservation.status=='RESERVED')).scalars().first()
    params={'student':ids['student'],'admin':ids['admin'],
            'unit':ids['units']['DEMO-CAM-001'],'reservation':reservation}
    with pytest.raises(IntegrityError) as caught:
        with factory.begin() as db:
            db.execute(text(statement),params)
    assert caught.value.orig.sqlstate==expected
