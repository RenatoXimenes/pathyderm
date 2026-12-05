"""Alembic environment for the complete PostgreSQL schema."""

from logging.config import fileConfig

from alembic import context
from pgvector.sqlalchemy import Vector

from pathyderm.db import models
from pathyderm.db.base import Base
from pathyderm.db.session import get_database_url, get_engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def include_object(obj, name, type_, reflected, compare_to):
    # Expression indexes for embedding models are managed explicitly by migrations.
    return not (type_ == "index" and reflected and compare_to is None and "_hnsw_" in name)


def render_item(type_, obj, autogen_context):
    if type_ == "type" and isinstance(obj, Vector):
        autogen_context.imports.add("from pgvector.sqlalchemy import Vector")
        return repr(obj).replace("VECTOR", "Vector", 1)
    return False


def run_migrations(**connection_options) -> None:
    context.configure(
        **connection_options,
        target_metadata=Base.metadata,
        compare_type=True,
        compare_server_default=True,
        include_object=include_object,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations(
        url=get_database_url(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
else:
    with get_engine().connect() as connection:
        run_migrations(connection=connection)
