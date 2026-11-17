from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, String, Text
from sqlalchemy import TIMESTAMP, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class UserRole(StrEnum):
    STUDENT = 'STUDENT'
    ADMIN = 'ADMIN'


class UnitStatus(StrEnum):
    ACTIVE = 'ACTIVE'
    MAINTENANCE = 'MAINTENANCE'
    RETIRED = 'RETIRED'


class ReservationStatus(StrEnum):
    RESERVED = 'RESERVED'
    BORROWED = 'BORROWED'
    RETURNED = 'RETURNED'
    CANCELLED = 'CANCELLED'


class Base(DeclarativeBase):
    pass


def fk(target: str, name: str) -> ForeignKey:
    return ForeignKey(target, name=name, onupdate='RESTRICT', ondelete='RESTRICT')


class User(Base):
    __tablename__ = 'users'
    user_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20), server_default=text("'STUDENT'"))
    __table_args__ = (
        UniqueConstraint('email', name='uq_users_email'),
        CheckConstraint("btrim(name) <> ''", name='ck_users_name'),
        CheckConstraint("email <> '' AND email = lower(btrim(email))", name='ck_users_email_canonical'),
        CheckConstraint("btrim(password_hash) <> ''", name='ck_users_password_hash'),
        CheckConstraint("role IN ('STUDENT', 'ADMIN')", name='ck_users_role'),
    )


class Category(Base):
    __tablename__ = 'categories'
    category_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    __table_args__ = (
        UniqueConstraint('name', name='uq_categories_name'),
        CheckConstraint("btrim(name) <> ''", name='ck_categories_name'),
    )


class EquipmentType(Base):
    __tablename__ = 'equipment_types'
    type_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    category_id: Mapped[int] = mapped_column(BigInteger, fk('categories.category_id', 'fk_equipment_types_category'))
    name: Mapped[str] = mapped_column(String(120))
    model: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("btrim(name) <> ''", name='ck_equipment_types_name'),
        CheckConstraint("btrim(model) <> ''", name='ck_equipment_types_model'),
    )


class EquipmentUnit(Base):
    __tablename__ = 'equipment_units'
    unit_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    type_id: Mapped[int] = mapped_column(BigInteger, fk('equipment_types.type_id', 'fk_equipment_units_type'))
    asset_code: Mapped[str] = mapped_column(String(64))
    location: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'ACTIVE'"))
    __table_args__ = (
        UniqueConstraint('asset_code', name='uq_equipment_units_asset_code'),
        CheckConstraint("btrim(asset_code) <> ''", name='ck_equipment_units_asset_code'),
        CheckConstraint("btrim(location) <> ''", name='ck_equipment_units_location'),
        CheckConstraint("status IN ('ACTIVE', 'MAINTENANCE', 'RETIRED')", name='ck_equipment_units_status'),
    )


class Reservation(Base):
    __tablename__ = 'reservations'
    reservation_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    borrower_id: Mapped[int] = mapped_column(BigInteger, fk('users.user_id', 'fk_reservations_borrower'))
    unit_id: Mapped[int] = mapped_column(BigInteger, fk('equipment_units.unit_id', 'fk_reservations_unit'))
    start_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
    end_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'RESERVED'"))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=text('CURRENT_TIMESTAMP'))
    __table_args__ = (
        CheckConstraint('start_at < end_at', name='ck_reservations_time'),
        CheckConstraint("status IN ('RESERVED', 'BORROWED', 'RETURNED', 'CANCELLED')", name='ck_reservations_status'),
    )


class Loan(Base):
    __tablename__ = 'loans'
    loan_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    reservation_id: Mapped[int] = mapped_column(BigInteger, fk('reservations.reservation_id', 'fk_loans_reservation'))
    picked_up_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
    returned_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    pickup_operator_id: Mapped[int] = mapped_column(BigInteger, fk('users.user_id', 'fk_loans_pickup_operator'))
    return_operator_id: Mapped[int | None] = mapped_column(BigInteger, fk('users.user_id', 'fk_loans_return_operator'))
    __table_args__ = (
        UniqueConstraint('reservation_id', name='uq_loans_reservation'),
        CheckConstraint('returned_at IS NULL OR returned_at >= picked_up_at', name='ck_loans_return_time'),
        CheckConstraint('(returned_at IS NULL AND return_operator_id IS NULL) OR '
                        '(returned_at IS NOT NULL AND return_operator_id IS NOT NULL)', name='ck_loans_return_pair'),
    )


class MaintenanceRecord(Base):
    __tablename__ = 'maintenance_records'
    maintenance_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    unit_id: Mapped[int] = mapped_column(BigInteger, fk('equipment_units.unit_id', 'fk_maintenance_records_unit'))
    operator_id: Mapped[int] = mapped_column(BigInteger, fk('users.user_id', 'fk_maintenance_records_operator'))
    started_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=text('CURRENT_TIMESTAMP'))
    ended_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    reason: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint('ended_at IS NULL OR ended_at >= started_at', name='ck_maintenance_records_time'),
        CheckConstraint("btrim(reason) <> ''", name='ck_maintenance_records_reason'),
    )
