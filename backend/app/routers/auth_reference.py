"""Minimal runnable JWT reference for A acceptance; B owns final auth integration."""
from fastapi import APIRouter, Request
from sqlalchemy import select

from app.core.database import DbSession
from app.core.dependencies import CurrentUser
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User
from app.schemas.equipment import LoginRequest, TokenRead, UserRead

router = APIRouter(prefix='/auth', tags=['登录参考 / 交 B 接入'])
_DUMMY_HASH = hash_password('not-a-demo-account')


@router.post('/login', response_model=TokenRead)
def login(data: LoginRequest, request: Request, db: DbSession):
    email = data.email.strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    encoded = user.password_hash if user is not None else _DUMMY_HASH
    valid = verify_password(data.password, encoded)
    if user is None or not valid:
        raise AppError(401, 'INVALID_CREDENTIALS', '邮箱或密码错误')
    settings = request.app.state.settings
    return TokenRead(access_token=create_access_token(user.user_id, settings),
                     expires_in=settings.jwt_access_token_expire_minutes * 60)


@router.get('/me', response_model=UserRead)
def me(user: CurrentUser):
    return UserRead.model_validate(user)
