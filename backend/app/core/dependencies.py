from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.models import User, UserRole
from .database import DbSession
from .errors import AppError
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request, db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None or credentials.scheme.lower() != 'bearer':
        raise AppError(401, 'UNAUTHORIZED', '请先登录')
    try:
        user_id = decode_access_token(credentials.credentials, request.app.state.settings)
    except jwt.InvalidTokenError:
        raise AppError(401, 'INVALID_TOKEN', '登录凭据无效或已过期') from None
    user = db.get(User, user_id)
    if user is None:
        raise AppError(401, 'INVALID_TOKEN', '登录用户不存在')
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_current_admin(user: CurrentUser) -> User:
    if user.role != UserRole.ADMIN:
        raise AppError(403, 'FORBIDDEN', '仅管理员可以执行此操作')
    return user


CurrentAdmin = Annotated[User, Depends(get_current_admin)]


def get_current_student(user: CurrentUser) -> User:
    if user.role != UserRole.STUDENT:
        raise AppError(403, 'FORBIDDEN', '仅学生可以创建预约')
    return user


CurrentStudent = Annotated[User, Depends(get_current_student)]
