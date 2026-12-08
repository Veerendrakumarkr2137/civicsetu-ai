"""Index imported synthetic case memory with the configured embedding provider."""
from sqlalchemy import select, text

from .config import Settings
from .db import database
from .intelligence import embedding
from .models import History


def main():
    settings = Settings.from_env()
    engine, sessions = database(settings.database)
    if engine.dialect.name != "postgresql" or not settings.ai_url or not settings.embedding_model:
        raise SystemExit("Configure a PostgreSQL database and an embedding model.")
    with sessions() as db:
        rows = db.execute(select(History.id, History.description).where(History.resolution != "").order_by(History.id)).all()
    for row in rows:
        with sessions.begin() as db:
            exists = db.scalar(text("SELECT 1 FROM historical_embeddings WHERE history = :case AND model = :model"),
                               {"case": row.id, "model": settings.embedding_model})
            if exists:
                continue
            vector, dimensions = embedding(settings, row.description)
            db.execute(text("""
                INSERT INTO historical_embeddings (history, model, dimensions, embedding)
                VALUES (:case, :model, :dimensions, CAST(:vector AS extensions.vector))
                ON CONFLICT (history, model) DO NOTHING
            """), {"case": row.id, "model": settings.embedding_model, "dimensions": dimensions, "vector": vector})
    print(f"Checked {len(rows)} resolved history entries.")


if __name__ == "__main__":
    main()
