from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Category, EquipmentType, EquipmentUnit, MaintenanceRecord, UnitStatus
from app.schemas.equipment import CategoryRead, MaintenanceCreate, MaintenanceRead, Page, TypeCreate, TypePatch, TypeRead
from app.schemas.equipment import UnitCreate, UnitPatch, UnitRead
from .availability import database_now, ensure_no_live_commitments, ensure_no_open_maintenance
from .availability import lock_equipment_unit, reservation_overlap_exists, unreturned_loan_exists


def type_query():
    return select(EquipmentType.type_id, EquipmentType.category_id, Category.name.label('category_name'),
                  EquipmentType.name, EquipmentType.model, EquipmentType.description).join(
                  Category, Category.category_id == EquipmentType.category_id)


def unit_query():
    return select(EquipmentUnit.unit_id, EquipmentUnit.type_id,
        EquipmentType.name.label('type_name'), EquipmentType.model,
        EquipmentType.category_id, Category.name.label('category_name'),
        EquipmentUnit.asset_code, EquipmentUnit.location, EquipmentUnit.status,
        unreturned_loan_exists(EquipmentUnit.unit_id).label('has_unreturned_loan'),
    ).select_from(EquipmentUnit).join(EquipmentType, EquipmentType.type_id == EquipmentUnit.type_id).join(
        Category, Category.category_id == EquipmentType.category_id)


def paginate(db: Session, statement, dto, page: int, page_size: int):
    total = db.execute(statement.with_only_columns(func.count(), maintain_column_froms=True)).scalar_one()
    items = db.execute(statement.order_by(statement.selected_columns[0]).offset((page-1)*page_size).limit(page_size)).mappings()
    return Page(items=[dto.model_validate(item) for item in items], total=total, page=page, page_size=page_size)


def list_categories(db: Session, page: int, page_size: int):
    return paginate(db, select(Category.category_id, Category.name), CategoryRead, page, page_size)


def list_types(db: Session, page: int, page_size: int, category_id: int | None):
    statement = type_query()
    if category_id is not None:
        statement = statement.where(EquipmentType.category_id == category_id)
    return paginate(db, statement, TypeRead, page, page_size)


def get_type(db: Session, type_id: int) -> TypeRead:
    row = db.execute(type_query().where(EquipmentType.type_id == type_id)).mappings().one_or_none()
    if row is None:
        raise AppError(404, 'TYPE_NOT_FOUND', '设备类型不存在')
    return TypeRead.model_validate(row)


def require_category(db: Session, category_id: int) -> None:
    if db.get(Category, category_id) is None:
        raise AppError(404, 'CATEGORY_NOT_FOUND', '设备分类不存在')


def create_type(db: Session, data: TypeCreate) -> TypeRead:
    require_category(db, data.category_id)
    item = EquipmentType(**data.model_dump())
    db.add(item)
    db.flush()
    return get_type(db, item.type_id)


def edit_type(db: Session, type_id: int, data: TypePatch) -> TypeRead:
    item = db.get(EquipmentType, type_id)
    if item is None:
        raise AppError(404, 'TYPE_NOT_FOUND', '设备类型不存在')
    if data.category_id is not None:
        require_category(db, data.category_id)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    db.flush()
    return get_type(db, type_id)


def list_units(db: Session, page: int, page_size: int, type_id: int | None,
               location: str | None, status: UnitStatus | None,
               start_at: datetime | None, end_at: datetime | None):
    if (start_at is None) != (end_at is None):
        raise AppError(422, 'INVALID_TIME_RANGE', 'start_at 与 end_at 必须一起提供')
    if start_at is not None and start_at >= end_at:
        raise AppError(422, 'INVALID_TIME_RANGE', '开始时间必须早于结束时间')
    statement = unit_query()
    if type_id is not None:
        statement = statement.where(EquipmentUnit.type_id == type_id)
    if location is not None:
        statement = statement.where(EquipmentUnit.location.icontains(location, autoescape=True))
    if status is not None:
        statement = statement.where(EquipmentUnit.status == status)
    if start_at is not None:
        statement = statement.where(EquipmentUnit.status == UnitStatus.ACTIVE,
            ~reservation_overlap_exists(EquipmentUnit.unit_id, start_at, end_at))
    return paginate(db, statement, UnitRead, page, page_size)


def get_unit(db: Session, unit_id: int) -> UnitRead:
    row = db.execute(unit_query().where(EquipmentUnit.unit_id == unit_id)).mappings().one_or_none()
    if row is None:
        raise AppError(404, 'UNIT_NOT_FOUND', '设备实物不存在')
    return UnitRead.model_validate(row)


def create_unit(db: Session, data: UnitCreate) -> UnitRead:
    get_type(db, data.type_id)
    item = EquipmentUnit(**data.model_dump())
    db.add(item)
    db.flush()
    return get_unit(db, item.unit_id)


def edit_unit(db: Session, unit_id: int, data: UnitPatch) -> UnitRead:
    item = lock_equipment_unit(db, unit_id)
    if data.type_id is not None:
        get_type(db, data.type_id)
    if data.status == UnitStatus.RETIRED:
        if item.status == UnitStatus.MAINTENANCE:
            raise AppError(409, 'UNIT_IN_MAINTENANCE', '请先结束维护，再停用设备')
        ensure_no_live_commitments(db, unit_id)
        ensure_no_open_maintenance(db, unit_id)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    db.flush()
    return get_unit(db, unit_id)


def start_maintenance(db: Session, unit_id: int, data: MaintenanceCreate, operator_id: int) -> MaintenanceRead:
    unit = lock_equipment_unit(db, unit_id)
    if unit.status == UnitStatus.RETIRED:
        raise AppError(409, 'UNIT_RETIRED', '停用设备不能直接开始维护')
    if unit.status == UnitStatus.MAINTENANCE:
        raise AppError(409, 'ALREADY_IN_MAINTENANCE', '设备已经处于维护中')
    ensure_no_live_commitments(db, unit_id)
    ensure_no_open_maintenance(db, unit_id)
    record = MaintenanceRecord(unit_id=unit_id, operator_id=operator_id,
                               started_at=database_now(db), reason=data.reason)
    db.add(record)
    unit.status = UnitStatus.MAINTENANCE
    db.flush()
    return MaintenanceRead.model_validate(record)


def current_maintenance(db: Session, unit_id: int) -> MaintenanceRead | None:
    record = db.execute(select(MaintenanceRecord).where(
        MaintenanceRecord.unit_id == unit_id, MaintenanceRecord.ended_at.is_(None)
    )).scalar_one_or_none()
    if record is not None:
        return MaintenanceRead.model_validate(record)
    if db.get(EquipmentUnit, unit_id) is None:
        raise AppError(404, 'UNIT_NOT_FOUND', '设备实物不存在')
    return None


def close_maintenance(db: Session, maintenance_id: int) -> MaintenanceRead:
    # Lock order: unit, then maintenance record.
    unit_id = db.execute(select(MaintenanceRecord.unit_id).where(
        MaintenanceRecord.maintenance_id == maintenance_id)).scalar_one_or_none()
    if unit_id is None:
        raise AppError(404, 'MAINTENANCE_NOT_FOUND', '维护记录不存在')
    unit = lock_equipment_unit(db, unit_id)
    record = db.execute(select(MaintenanceRecord).where(
        MaintenanceRecord.maintenance_id == maintenance_id).with_for_update().execution_options(
        populate_existing=True)).scalar_one_or_none()
    if record is None:
        raise AppError(404, 'MAINTENANCE_NOT_FOUND', '维护记录不存在')
    if record.ended_at is not None:
        raise AppError(409, 'MAINTENANCE_ALREADY_CLOSED', '维护记录已经结束')
    if unit.status != UnitStatus.MAINTENANCE:
        raise AppError(409, 'STATE_INCONSISTENT', '设备状态与维护记录不一致')
    now = database_now(db)
    if now < record.started_at:
        raise AppError(409, 'STATE_INCONSISTENT', '维护开始时间晚于数据库当前时间')
    record.ended_at = now
    unit.status = UnitStatus.ACTIVE
    db.flush()
    return MaintenanceRead.model_validate(record)
