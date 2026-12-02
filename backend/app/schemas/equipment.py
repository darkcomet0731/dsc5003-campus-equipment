from datetime import datetime
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models import UnitStatus, UserRole

PositiveId = Annotated[int, Field(gt=0, le=9223372036854775807)]
Name120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
AssetCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class TypeCreate(InputModel):
    category_id: PositiveId
    name: Name120
    model: Name120
    description: Annotated[str, Field(max_length=10000)] | None = None


class TypePatch(InputModel):
    category_id: PositiveId | None = None
    name: Name120 | None = None
    model: Name120 | None = None
    description: Annotated[str, Field(max_length=10000)] | None = None

    @model_validator(mode='after')
    def validate_patch(self):
        if not self.model_fields_set:
            raise ValueError('至少提供一个编辑字段')
        for field in self.model_fields_set - {'description'}:
            if getattr(self, field) is None:
                raise ValueError(f'{field} 不能为 null')
        return self


class UnitCreate(InputModel):
    type_id: PositiveId
    asset_code: AssetCode
    location: Name120
    status: Literal['ACTIVE'] = 'ACTIVE'


class UnitPatch(InputModel):
    type_id: PositiveId | None = None
    asset_code: AssetCode | None = None
    location: Name120 | None = None
    # Use maintenance endpoints for ACTIVE/MAINTENANCE transitions.
    status: Literal['RETIRED'] | None = None

    @model_validator(mode='after')
    def validate_patch(self):
        if not self.model_fields_set:
            raise ValueError('至少提供一个编辑字段')
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError('实物编辑字段不能为 null')
        return self


class MaintenanceCreate(InputModel):
    reason: Reason


class CategoryRead(BaseModel):
    category_id: int
    name: str


class TypeRead(BaseModel):
    type_id: int
    category_id: int
    category_name: str
    name: str
    model: str
    description: str | None


class UnitRead(BaseModel):
    unit_id: int
    type_id: int
    type_name: str
    model: str
    category_id: int
    category_name: str
    asset_code: str
    location: str
    status: UnitStatus
    has_unreturned_loan: bool


class MaintenanceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    maintenance_id: int
    unit_id: int
    operator_id: int
    started_at: datetime
    ended_at: datetime | None
    reason: str


Item = TypeVar('Item')


class Page(BaseModel, Generic[Item]):
    items: list[Item]
    total: int
    page: int
    page_size: int


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: int
    name: str
    email: str
    role: UserRole


class LoginRequest(InputModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)]
    password: Annotated[str, Field(min_length=1, max_length=1024)]


class TokenRead(BaseModel):
    access_token: str
    token_type: Literal['bearer'] = 'bearer'
    expires_in: int
