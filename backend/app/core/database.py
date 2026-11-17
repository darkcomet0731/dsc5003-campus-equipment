from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings
from .errors import database_error


def make_session_factory(settings: Settings) -> sessionmaker[Session]:
    engine = create_engine(
        settings.database_url.get_secret_value(),
        isolation_level='READ COMMITTED', pool_pre_ping=True,
        connect_args={'options': (
            f'-c timezone=UTC -c lock_timeout={settings.db_lock_timeout_ms} '
            f'-c statement_timeout={settings.db_statement_timeout_ms}'
        )},
    )
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    """One request-scoped transaction; commit before the response.
    """
    factory = request.app.state.session_factory
    try:
        with factory() as session:
            with session.begin():
                yield session
    except DBAPIError as error:
        raise database_error(error) from error


DbSession = Annotated[Session, Depends(get_db, scope='function')]
