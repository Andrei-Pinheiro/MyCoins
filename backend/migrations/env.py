from alembic import context
from sqlalchemy import create_engine, pool

from app.database import Base, get_database_url
from app import models  # noqa: F401

if context.is_offline_mode():
    context.configure(url=get_database_url(), target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(get_database_url(), hide_parameters=True, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
