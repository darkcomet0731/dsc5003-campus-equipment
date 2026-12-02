from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.database import DbSession, make_session_factory
from app.core.errors import install_error_handlers
from app.core.logging import RequestLogMiddleware
from app.routers import auth, equipment, loans, reservations, stats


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

    app = FastAPI(title='DSC5003 校园设备借用与预约系统', version='1.1.0', lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = session_factory
    logging.getLogger('app').setLevel(logging.INFO)
    app.add_middleware(RequestLogMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
        allow_methods=['GET', 'POST', 'PATCH', 'OPTIONS'],
        allow_headers=['Authorization', 'Content-Type'], expose_headers=['X-Request-ID'])
    install_error_handlers(app)
    app.include_router(equipment.router)
    app.include_router(reservations.router)
    app.include_router(loans.router)
    app.include_router(stats.router)
    if include_auth_reference:
        app.include_router(auth.router)

    @app.get('/health', tags=['运行检查'])
    def health(db: DbSession):
        db.execute(text('SELECT 1'))
        return {'status': 'ok'}

    frontend = Path(__file__).resolve().parents[2] / 'frontend'
    app.mount('/', StaticFiles(directory=frontend, html=True), name='frontend')
    return app
