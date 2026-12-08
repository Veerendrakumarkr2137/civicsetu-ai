from alembic import context

from backend.config import Settings
from backend.db import Base, database
from backend import models  # Registers mappings for schema comparison.


settings = Settings.from_env()


def model_table(name, type_, parent_names):
    return type_ != "table" or name not in {"historical_embeddings"}


if context.is_offline_mode():
    context.configure(url=settings.database, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine, _ = database(settings.database)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, include_name=model_table)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
