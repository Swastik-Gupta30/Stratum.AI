from alembic import context
from sqlalchemy import create_engine, pool

from caace.config import get_settings

url = get_settings().database_url.replace("postgresql://", "postgresql+psycopg://", 1)

with create_engine(url, poolclass=pool.NullPool).connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
