"""Alembic environment: connects migrations to the app's database and models."""

from logging.config import fileConfig

from alembic import context

# Reuse the app's engine, so migrations hit the same DATABASE_URL as the API.
from database import engine
import models

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

# The migrations inspect the live database, so SQL-only (--sql) mode can't work.
if context.is_offline_mode():
    raise RuntimeError("Offline mode is not supported; run migrations against a database.")

with engine.connect() as connection:
    # target_metadata lets `alembic revision --autogenerate` compare models.py
    # with the database and draft the next migration.
    context.configure(connection=connection, target_metadata=models.Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
