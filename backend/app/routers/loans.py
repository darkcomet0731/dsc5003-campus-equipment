from fastapi import APIRouter

from app.core.database import DbSession
from app.core.dependencies import CurrentAdmin
from app.schemas.equipment import PositiveId
from app.schemas.reservations import ReservationRead
from app.services import loans as service

router = APIRouter(prefix='/admin/reservations', tags=['领取与归还 / B'])


@router.post('/{id}/checkout', response_model=ReservationRead)
def checkout(id: PositiveId, db: DbSession, admin: CurrentAdmin):
    return service.checkout(db, id, admin.user_id)


@router.post('/{id}/return', response_model=ReservationRead)
def return_loan(id: PositiveId, db: DbSession, admin: CurrentAdmin):
    return service.return_loan(db, id, admin.user_id)
