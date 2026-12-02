from fastapi import APIRouter
from pydantic import AwareDatetime

from app.core.database import DbSession
from app.core.dependencies import CurrentAdmin, CurrentStudent, CurrentUser
from app.models import ReservationStatus
from app.schemas.equipment import Page, PositiveId
from app.schemas.reservations import AvailabilityRead, ReservationCreate, ReservationRead
from app.routers.equipment import PageNumber, PageSize
from app.services import reservations as service

router = APIRouter(tags=['预约 / B'])


@router.get('/units/{id}/availability', response_model=AvailabilityRead)
def availability(id: PositiveId, start_at: AwareDatetime, end_at: AwareDatetime,
                 db: DbSession, user: CurrentUser):
    return service.get_availability(db, id, start_at, end_at)


@router.post('/reservations', response_model=ReservationRead, status_code=201)
def create(data: ReservationCreate, db: DbSession, user: CurrentStudent):
    return service.create_reservation(db, data, user.user_id)


@router.get('/reservations/me', response_model=Page[ReservationRead])
def personal(db: DbSession, user: CurrentUser, page: PageNumber = 1, page_size: PageSize = 20,
             status: ReservationStatus | None = None):
    return service.list_reservations(db, page, page_size, status, borrower_id=user.user_id)


@router.post('/reservations/{id}/cancel', response_model=ReservationRead)
def cancel(id: PositiveId, db: DbSession, user: CurrentUser):
    return service.cancel_reservation(db, id, user.user_id)


@router.get('/admin/reservations', response_model=Page[ReservationRead])
def admin_list(db: DbSession, admin: CurrentAdmin, page: PageNumber = 1, page_size: PageSize = 20,
               status: ReservationStatus | None = None,
               borrower_id: PositiveId | None = None, unit_id: PositiveId | None = None):
    return service.list_reservations(db, page, page_size, status, borrower_id, unit_id)
