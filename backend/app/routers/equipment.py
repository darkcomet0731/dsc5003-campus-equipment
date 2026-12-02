from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.core.database import DbSession
from app.core.dependencies import CurrentAdmin, CurrentUser
from app.models import UnitStatus
from app.schemas.equipment import CategoryRead, MaintenanceCreate, MaintenanceRead, Page, PositiveId
from app.schemas.equipment import TypeCreate, TypePatch, TypeRead, UnitCreate, UnitPatch, UnitRead
from app.services import equipment as service

router = APIRouter(tags=['设备管理 / A'])
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]


@router.get('/equipment-types', response_model=Page[TypeRead])
def list_types(db: DbSession, user: CurrentUser, page: PageNumber = 1, page_size: PageSize = 20,
               category_id: PositiveId | None = None):
    return service.list_types(db, page, page_size, category_id)


@router.get('/units', response_model=Page[UnitRead])
def list_units(db: DbSession, user: CurrentUser, page: PageNumber = 1, page_size: PageSize = 20,
               type_id: PositiveId | None = None,
               location: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
               status: UnitStatus | None = None,
               start_at: AwareDatetime | None = None, end_at: AwareDatetime | None = None):
    return service.list_units(db, page, page_size, type_id, location, status, start_at, end_at)


@router.get('/units/{id}', response_model=UnitRead)
def get_unit(id: PositiveId, db: DbSession, user: CurrentUser):
    return service.get_unit(db, id)


@router.get('/admin/equipment-categories', response_model=Page[CategoryRead])
def list_categories(db: DbSession, admin: CurrentAdmin, page: PageNumber = 1, page_size: PageSize = 20):
    return service.list_categories(db, page, page_size)


@router.post('/admin/equipment-types', response_model=TypeRead, status_code=201)
def create_type(data: TypeCreate, db: DbSession, admin: CurrentAdmin):
    return service.create_type(db, data)


@router.patch('/admin/equipment-types/{id}', response_model=TypeRead)
def edit_type(id: PositiveId, data: TypePatch, db: DbSession, admin: CurrentAdmin):
    return service.edit_type(db, id, data)


@router.post('/admin/units', response_model=UnitRead, status_code=201)
def create_unit(data: UnitCreate, db: DbSession, admin: CurrentAdmin):
    return service.create_unit(db, data)


@router.patch('/admin/units/{id}', response_model=UnitRead)
def edit_unit(id: PositiveId, data: UnitPatch, db: DbSession, admin: CurrentAdmin):
    return service.edit_unit(db, id, data)


@router.post('/admin/units/{id}/maintenance', response_model=MaintenanceRead, status_code=201)
def start_maintenance(id: PositiveId, data: MaintenanceCreate, db: DbSession, admin: CurrentAdmin):
    return service.start_maintenance(db, id, data, admin.user_id)


@router.get('/admin/units/{id}/maintenance/current', response_model=MaintenanceRead | None)
def current_maintenance(id: PositiveId, db: DbSession, admin: CurrentAdmin):
    return service.current_maintenance(db, id)


@router.post('/admin/maintenance/{id}/close', response_model=MaintenanceRead)
def close_maintenance(id: PositiveId, db: DbSession, admin: CurrentAdmin):
    return service.close_maintenance(db, id)
