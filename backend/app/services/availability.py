"""Shared predicates for A/B. Availability reads do not replace locked writes."""
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import EquipmentUnit, Loan, MaintenanceRecord, Reservation

BLOCKING_STATUSES = ('RESERVED', 'BORROWED')


def lock_equipment_unit(db: Session, unit_id: int) -> EquipmentUnit:
    if not db.in_transaction():
        raise RuntimeError('设备行锁必须放在调用方管理的事务中')
    # Lock the unit before related records.
    found = db.execute(select(EquipmentUnit.unit_id).where(
        EquipmentUnit.unit_id == unit_id).with_for_update()).scalar_one_or_none()
    if found is None:
        raise AppError(404, 'UNIT_NOT_FOUND', '设备实物不存在')
    # Re-read after the lock wait and refresh the ORM cache.
    return db.execute(select(EquipmentUnit).where(
        EquipmentUnit.unit_id == unit_id).execution_options(populate_existing=True)).scalar_one()


def reservation_overlap_exists(unit_id, start_at: datetime, end_at: datetime):
    return select(Reservation.reservation_id).where(
        Reservation.unit_id == unit_id,
        Reservation.status.in_(BLOCKING_STATUSES),
        Reservation.start_at < end_at, Reservation.end_at > start_at,
    ).correlate(EquipmentUnit).exists()


def unreturned_loan_exists(unit_id):
    return select(Loan.loan_id).join(Reservation,
        Reservation.reservation_id == Loan.reservation_id).where(
        Reservation.unit_id == unit_id, Loan.returned_at.is_(None),
    ).correlate(EquipmentUnit).exists()


def database_now(db: Session) -> datetime:
    # Use the current instant, not the transaction start time.
    return db.execute(select(func.clock_timestamp())).scalar_one()


def ensure_no_live_commitments(db: Session, unit_id: int) -> None:
    """Requires the unit lock in the same transaction."""
    if db.execute(select(unreturned_loan_exists(unit_id))).scalar_one():
        raise AppError(409, 'UNIT_HAS_UNRETURNED_LOAN', '设备仍有未归还借用，请先办理归还')
    now = database_now(db)
    reserved = select(Reservation.reservation_id).where(
        Reservation.unit_id == unit_id, Reservation.status == 'RESERVED',
        Reservation.end_at > now,
    ).exists()
    if db.execute(select(reserved)).scalar_one():
        raise AppError(409, 'UNIT_HAS_ACTIVE_RESERVATION', '设备仍有尚未结束的预约，请先处理预约')


def ensure_no_open_maintenance(db: Session, unit_id: int) -> None:
    exists = select(MaintenanceRecord.maintenance_id).where(
        MaintenanceRecord.unit_id == unit_id, MaintenanceRecord.ended_at.is_(None),
    ).exists()
    if db.execute(select(exists)).scalar_one():
        raise AppError(409, 'STATE_INCONSISTENT', '设备仍有关联的未结束维护记录')
