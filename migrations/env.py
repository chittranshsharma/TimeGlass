import os

from alembic import context
from sqlalchemy import create_engine

from timeglass.database import Base
from timeglass.settings import load_local_env

load_local_env()
url = os.environ["TIMEGLASS_DATABASE_URL"]
if not url.startswith("postgresql+psycopg://"):
    raise ValueError("PostgreSQL URL required")
engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
