"""Reservation reads and writes; the caller owns the outer transaction."""
from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import EquipmentType, EquipmentUnit, Loan, Reservation, ReservationStatus, UnitStatus, User
from app.schemas.equipment import Page
from app.schemas.reservations import AvailabilityRead, LoanRead, OccupiedSlot, ReservationCreate, ReservationRead
from .availability import BLOCKING_STATUSES, database_now, ensure_no_open_maintenance
from .availability import lock_equipment_unit, reservation_overlap_exists, unreturned_loan_exists


def reservation_query():
    return select(Reservation, User, EquipmentUnit, EquipmentType, Loan).select_from(Reservation).join(
        User, User.user_id == Reservation.borrower_id).join(
        EquipmentUnit, EquipmentUnit.unit_id == Reservation.unit_id).join(
        EquipmentType, EquipmentType.type_id == EquipmentUnit.type_id).outerjoin(
        Loan, Loan.reservation_id == Reservation.reservation_id)


def reservation_read(row, now: datetime) -> ReservationRead:
    reservation, user, unit, equipment_type, loan = row
    return ReservationRead(
        reservation_id=reservation.reservation_id, borrower_id=reservation.borrower_id,
        borrower_name=user.name, borrower_email=user.email,
        unit_id=unit.unit_id, asset_code=unit.asset_code, location=unit.location,
        type_id=equipment_type.type_id, type_name=equipment_type.name, model=equipment_type.model,
        start_at=reservation.start_at, end_at=reservation.end_at,
        status=reservation.status, created_at=reservation.created_at,
        loan=LoanRead.model_validate(loan) if loan else None,
        is_overdue=(reservation.status == ReservationStatus.BORROWED and loan is not None
                    and loan.returned_at is None and reservation.end_at < now),
    )


def get_reservation(db: Session, reservation_id: int) -> ReservationRead:
    now = database_now(db)
    row = db.execute(reservation_query().where(Reservation.reservation_id == reservation_id)).one_or_none()
    if row is None:
        raise AppError(404, 'RESERVATION_NOT_FOUND', '预约不存在')
    return reservation_read(row, now)


def list_reservations(db: Session, page: int, page_size: int,
                      status: ReservationStatus | None = None,
                      borrower_id: int | None = None, unit_id: int | None = None) -> Page[ReservationRead]:
    statement = reservation_query()
    if status is not None:
        statement = statement.where(Reservation.status == status)
    if borrower_id is not None:
        statement = statement.where(Reservation.borrower_id == borrower_id)
    if unit_id is not None:
        statement = statement.where(Reservation.unit_id == unit_id)
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    now = database_now(db)
    rows = db.execute(statement.order_by(Reservation.start_at.desc(), Reservation.reservation_id.desc())
        .offset((page-1)*page_size).limit(page_size)).all()
    return Page[ReservationRead](items=[reservation_read(row, now) for row in rows],
        total=total, page=page, page_size=page_size)


def get_availability(db: Session, unit_id: int, start_at: datetime, end_at: datetime) -> AvailabilityRead:
    if start_at >= end_at:
        raise AppError(422, 'INVALID_TIME_RANGE', '开始时间必须早于结束时间')
    # Read the unit and overlapping intervals in one statement/snapshot. No borrower data.
    rows = db.execute(select(EquipmentUnit.status,
        unreturned_loan_exists(EquipmentUnit.unit_id).label('has_unreturned_loan'),
        Reservation.start_at, Reservation.end_at, Reservation.status.label('reservation_status'))
        .select_from(EquipmentUnit).outerjoin(Reservation, and_(
            Reservation.unit_id == EquipmentUnit.unit_id,
            Reservation.status.in_(BLOCKING_STATUSES),
            Reservation.start_at < end_at, Reservation.end_at > start_at))
        .where(EquipmentUnit.unit_id == unit_id).order_by(Reservation.start_at, Reservation.reservation_id)).all()
    if not rows:
        raise AppError(404, 'UNIT_NOT_FOUND', '设备实物不存在')
    occupied = [OccupiedSlot(start_at=row.start_at, end_at=row.end_at, status=row.reservation_status)
                for row in rows if row.start_at is not None]
    status = rows[0].status
    reason = 'UNIT_UNAVAILABLE' if status != UnitStatus.ACTIVE else ('SLOT_CONFLICT' if occupied else None)
    return AvailabilityRead(unit_id=unit_id, status=status, start_at=start_at, end_at=end_at,
        available=reason is None, reason_code=reason,
        has_unreturned_loan=rows[0].has_unreturned_loan, occupied=occupied)


def create_reservation(db: Session, data: ReservationCreate, borrower_id: int) -> ReservationRead:
    unit = lock_equipment_unit(db, data.unit_id)
    if unit.status != UnitStatus.ACTIVE:
        raise AppError(409, 'UNIT_UNAVAILABLE', '设备当前不可预约')
    ensure_no_open_maintenance(db, unit.unit_id)
    if data.start_at < database_now(db):
        raise AppError(422, 'START_IN_PAST', '预约开始时间不能早于当前时间')
    if db.scalar(select(reservation_overlap_exists(unit.unit_id, data.start_at, data.end_at))):
        raise AppError(409, 'SLOT_CONFLICT', '该时间段已被预约')
    item = Reservation(borrower_id=borrower_id, unit_id=unit.unit_id,
        start_at=data.start_at, end_at=data.end_at, status=ReservationStatus.RESERVED)
    db.add(item)
    db.flush()
    return get_reservation(db, item.reservation_id)


def lock_reservation(db: Session, reservation_id: int) -> tuple[EquipmentUnit, Reservation]:
    # Finding the immutable FK is a read, not a reservation lock. Always lock unit first.
    unit_id = db.scalar(select(Reservation.unit_id).where(Reservation.reservation_id == reservation_id))
    if unit_id is None:
        raise AppError(404, 'RESERVATION_NOT_FOUND', '预约不存在')
    unit = lock_equipment_unit(db, unit_id)
    reservation = db.scalar(select(Reservation).where(Reservation.reservation_id == reservation_id)
        .with_for_update().execution_options(populate_existing=True))
    if reservation is None:
        raise AppError(404, 'RESERVATION_NOT_FOUND', '预约不存在')
    if reservation.unit_id != unit.unit_id:
        raise AppError(409, 'STATE_INCONSISTENT', '预约关联设备已变更，请刷新后重试')
    return unit, reservation


def cancel_reservation(db: Session, reservation_id: int, borrower_id: int) -> ReservationRead:
    _, reservation = lock_reservation(db, reservation_id)
    if reservation.borrower_id != borrower_id:
        raise AppError(403, 'FORBIDDEN', '只能取消自己的预约')
    if reservation.status != ReservationStatus.RESERVED:
        raise AppError(409, 'INVALID_RESERVATION_STATE', '仅未领取的预约可以取消')
    if database_now(db) >= reservation.end_at:
        raise AppError(409, 'CANCELLATION_WINDOW_CLOSED', '预约已结束，不能取消')
    reservation.status = ReservationStatus.CANCELLED
    db.flush()
    return get_reservation(db, reservation_id)
