from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.database import DbSession, make_session_factory
from app.core.errors import install_error_handlers
from app.routers import auth_reference, equipment
from app.routers import stats


def create_app(settings: Settings | None = None, session_factory=None,
               include_auth_reference: bool = True) -> FastAPI:
    settings = settings or get_settings()
    owns_engine = session_factory is None
    session_factory = session_factory or make_session_factory(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        if owns_engine:
            session_factory.kw['bind'].dispose()

    app = FastAPI(title='DSC5003 校园设备借用与预约系统 / A 交接模块', version='1.0.0', lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = session_factory
    install_error_handlers(app)
    app.include_router(equipment.router)
    app.include_router(stats.router)
    if include_auth_reference:
        app.include_router(auth_reference.router)

    @app.get('/health', tags=['运行检查'])
    def health(db: DbSession):
        db.execute(text('SELECT 1'))
        return {'status': 'ok'}

    return app
