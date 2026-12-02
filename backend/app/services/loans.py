"""Pickup and return under the same equipment-first lock contract as A."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Loan, ReservationStatus, UnitStatus
from app.schemas.reservations import ReservationRead
from .availability import database_now, ensure_no_open_maintenance, unreturned_loan_exists
from .reservations import get_reservation, lock_reservation


def checkout(db: Session, reservation_id: int, operator_id: int) -> ReservationRead:
    unit, reservation = lock_reservation(db, reservation_id)
    if reservation.status != ReservationStatus.RESERVED:
        raise AppError(409, 'INVALID_RESERVATION_STATE', '仅 RESERVED 预约可以领取，不能重复领取')
    if unit.status != UnitStatus.ACTIVE:
        raise AppError(409, 'UNIT_UNAVAILABLE', '设备当前不可领取')
    ensure_no_open_maintenance(db, unit.unit_id)
    now = database_now(db)
    if not reservation.start_at <= now < reservation.end_at:
        raise AppError(409, 'CHECKOUT_WINDOW_CLOSED', '只能在预约时间段内办理领取')
    if db.scalar(select(unreturned_loan_exists(unit.unit_id))):
        raise AppError(409, 'UNIT_HAS_UNRETURNED_LOAN', '上一笔借用尚未归还，请先办理归还')
    if db.scalar(select(Loan.loan_id).where(Loan.reservation_id == reservation_id)) is not None:
        raise AppError(409, 'STATE_INCONSISTENT', '该预约已有关联借用记录')
    db.add(Loan(reservation_id=reservation_id, picked_up_at=now, pickup_operator_id=operator_id))
    reservation.status = ReservationStatus.BORROWED
    db.flush()
    return get_reservation(db, reservation_id)


def return_loan(db: Session, reservation_id: int, operator_id: int) -> ReservationRead:
    _, reservation = lock_reservation(db, reservation_id)
    if reservation.status != ReservationStatus.BORROWED:
        raise AppError(409, 'INVALID_RESERVATION_STATE', '仅 BORROWED 预约可以归还，不能重复归还')
    loan = db.scalar(select(Loan).where(Loan.reservation_id == reservation_id)
        .with_for_update().execution_options(populate_existing=True))
    if loan is None or loan.returned_at is not None:
        raise AppError(409, 'STATE_INCONSISTENT', '预约与未归还借用记录不一致')
    now = database_now(db)
    if now < loan.picked_up_at:
        raise AppError(409, 'STATE_INCONSISTENT', '领取时间晚于数据库当前时间')
    loan.returned_at = now
    loan.return_operator_id = operator_id
    reservation.status = ReservationStatus.RETURNED
    db.flush()
    return get_reservation(db, reservation_id)
