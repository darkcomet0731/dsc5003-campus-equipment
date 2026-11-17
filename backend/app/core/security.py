from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from .config import Settings

PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, type=Type.ID)
JWT_ALGORITHM = 'HS256'


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(encoded, password)
    except (InvalidHashError, VerificationError):
        return False


def create_access_token(user_id: int, settings: Settings) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({
        'sub': str(user_id), 'iat': now,
        'exp': now + timedelta(minutes=settings.jwt_access_token_expire_minutes),
    }, settings.jwt_secret_key.get_secret_value(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> int:
    payload = jwt.decode(token, settings.jwt_secret_key.get_secret_value(),
                         algorithms=[JWT_ALGORITHM], options={'require': ['sub', 'exp', 'iat']})
    subject = payload['sub']
    if not isinstance(subject, str) or len(subject) > 19 or not subject.isascii() or not subject.isdecimal():
        raise jwt.InvalidTokenError('Invalid subject')
    user_id = int(subject)
    if not 0 < user_id <= 9223372036854775807:
        raise jwt.InvalidTokenError('Invalid user id')
    return user_id
