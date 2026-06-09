from logging.config import fileConfig
import os

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context
from dotenv import load_dotenv

load_dotenv()

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Override sqlalchemy.url from environment (mirrors database/core.py logic)
_db_url = os.getenv("DATABASE_URL", "sqlite:///./introspect.db")
config.set_main_option("sqlalchemy.url", _db_url)

# Import Base and ALL entities so autogenerate can see every table.
from src.database.core import Base  # noqa: E402
from src.entities.user import User  # noqa: E402, F401
from src.entities.clinic import Clinic  # noqa: E402, F401
from src.entities.patient import Patient  # noqa: E402, F401
from src.entities.test_result import TestResult  # noqa: E402, F401
from src.entities.account import Account  # noqa: E402, F401
from src.entities.api_key import ApiKey  # noqa: E402, F401
from src.entities.verification_session import VerificationSession  # noqa: E402, F401
from src.entities.verification import Verification  # noqa: E402, F401
from src.entities.audit_log import AuditLog  # noqa: E402, F401

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        # SQLite requires batch mode for ALTER TABLE operations
        render_as_batch=url.startswith("sqlite"),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # SQLite requires batch mode for ALTER TABLE operations
            render_as_batch=connection.dialect.name == "sqlite",
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
