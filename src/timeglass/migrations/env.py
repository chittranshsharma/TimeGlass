from alembic import context

from timeglass.database import Base, make_engine
from timeglass.settings import database_url, load_local_env

load_local_env()
engine = make_engine(context.config.attributes.get("url") or database_url())
with engine.connect() as connection:
    # Transactional DDL also keeps a half-applied SQLite migration from being left behind.
    context.configure(connection=connection, target_metadata=Base.metadata, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
