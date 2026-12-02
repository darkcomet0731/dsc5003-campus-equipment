from datetime import datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator

from app.models import ReservationStatus, UnitStatus
from app.schemas.equipment import InputModel, PositiveId


class ReservationCreate(InputModel):
    unit_id: PositiveId
    start_at: AwareDatetime
    end_at: AwareDatetime

    @model_validator(mode='after')
    def validate_interval(self):
        if self.start_at >= self.end_at:
            raise ValueError('开始时间必须早于结束时间')
        return self


class LoanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    loan_id: int
    reservation_id: int
    picked_up_at: datetime
    returned_at: datetime | None
    pickup_operator_id: int
    return_operator_id: int | None


class ReservationRead(BaseModel):
    reservation_id: int
    borrower_id: int
    borrower_name: str
    borrower_email: str
    unit_id: int
    asset_code: str
    location: str
    type_id: int
    type_name: str
    model: str
    start_at: datetime
    end_at: datetime
    status: ReservationStatus
    created_at: datetime
    loan: LoanRead | None
    is_overdue: bool


class OccupiedSlot(BaseModel):
    start_at: datetime
    end_at: datetime
    status: ReservationStatus


class AvailabilityRead(BaseModel):
    unit_id: int
    status: UnitStatus
    start_at: datetime
    end_at: datetime
    available: bool
    reason_code: str | None
    has_unreturned_loan: bool
    occupied: list[OccupiedSlot]
