from collections.abc import Generator
from contextlib import contextmanager
import os
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .models import Base

load_dotenv()


def build_database_url(*, testing: bool = False, db_name_override: str | None = None) -> str:
    if testing:
        explicit_test_url = os.getenv("TEST_DATABASE_URL")
        if explicit_test_url:
            return explicit_test_url

    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "3306")
    user = quote_plus(os.getenv("DB_USER", ""))
    password = quote_plus(os.getenv("DB_PASSWORD", ""))

    if db_name_override:
        db_name = db_name_override
    elif testing:
        db_name = os.getenv("TEST_DB_NAME", f"{os.getenv('DB_NAME', 'portfolio_tracker')}_test")
    else:
        db_name = os.getenv("DB_NAME", "portfolio_tracker")

    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{db_name}"


def create_db_engine(*, testing: bool = False, db_name_override: str | None = None) -> Engine:
    url = build_database_url(testing=testing, db_name_override=db_name_override)
    return create_engine(url, pool_pre_ping=True, future=True)


def create_session_factory(target_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=target_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        future=True,
    )


engine: Engine = create_db_engine(testing=False)
SessionLocal: sessionmaker[Session] = create_session_factory(engine)


def init_db(target_engine: Engine = engine) -> None:
    Base.metadata.create_all(bind=target_engine)


@contextmanager
def session_scope(
    session_factory: sessionmaker[Session] = SessionLocal,
) -> Generator[Session, None, None]:
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
