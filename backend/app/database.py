import os
from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def get_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL não configurada")
    return url


_session_factory = None


def get_session() -> Iterator[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=make_engine(get_database_url()), expire_on_commit=False)
    with _session_factory() as session:
        yield session


def scope(db, **values):
    if db.get_bind().dialect.name != "postgresql":
        return
    db.info.setdefault("scope", {}).update(values)
    if db.in_transaction():
        apply_scope(db, None, db.connection())


@event.listens_for(Session, "after_begin")
def apply_scope(session, transaction, connection):
    # SET LOCAL expires on commit/rollback. Restore only this request's context.
    for name, value in session.info.get("scope", {}).items():
        connection.execute(text("SELECT set_config(:key, :value, true)"),
                           {"key": "mycoins." + name, "value": value})
