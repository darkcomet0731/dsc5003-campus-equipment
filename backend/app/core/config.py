from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / '.env', env_file_encoding='utf-8', extra='ignore'
    )

    database_url: SecretStr
    jwt_secret_key: SecretStr
    jwt_access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)
    db_lock_timeout_ms: int = Field(default=10000, ge=100, le=120000)
    db_statement_timeout_ms: int = Field(default=30000, ge=1000, le=300000)
    cors_origins: list[str] = Field(default_factory=lambda: [
        'http://localhost:5173', 'http://127.0.0.1:5173',
    ])

    @field_validator('database_url')
    @classmethod
    def require_psycopg_postgres(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith('postgresql+psycopg://'):
            raise ValueError('DATABASE_URL 必须采用 postgresql+psycopg:// 同步驱动')
        return value

    @field_validator('jwt_secret_key')
    @classmethod
    def require_random_key(cls, value: SecretStr) -> SecretStr:
        key = value.get_secret_value()
        if len(key) < 32 or key.startswith('replace_this_'):
            raise ValueError('请运行 scripts/init_env.py 生成 JWT 密钥，或设置至少 32 字符的随机密钥')
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
