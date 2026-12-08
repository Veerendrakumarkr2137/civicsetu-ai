from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database: str = "sqlite:///.data/civicsetu.db"
    evidence_dir: Path = Path(".data/evidence")
    demo: bool = False
    secure_cookie: bool = True
    supabase_url: str = ""
    supabase_key: str = ""
    storage_key: str = ""
    bucket: str = "grievance-evidence"
    ai_url: str = ""
    ai_key: str = ""
    chat_model: str = ""
    speech_model: str = ""
    embedding_model: str = ""
    webhook_secret: str = ""
    webhook_url: str = ""
    langfuse_url: str = ""
    langfuse_public: str = ""
    langfuse_secret: str = ""

    @classmethod
    def from_env(cls):
        return cls(
            database=os.getenv("CIVIC_DATABASE_URL", cls.database),
            evidence_dir=Path(os.getenv("CIVIC_EVIDENCE_DIR", cls.evidence_dir)),
            demo=os.getenv("CIVIC_DEMO") == "1",
            secure_cookie=os.getenv("CIVIC_INSECURE_COOKIE") != "1",
            supabase_url=os.getenv("CIVIC_SUPABASE_URL", "").rstrip("/"),
            supabase_key=os.getenv("CIVIC_SUPABASE_PUBLISHABLE_KEY", ""),
            storage_key=os.getenv("CIVIC_SUPABASE_STORAGE_KEY", ""),
            ai_url=os.getenv("CIVIC_AI_URL", "").rstrip("/"),
            ai_key=os.getenv("CIVIC_AI_KEY", ""),
            chat_model=os.getenv("CIVIC_CHAT_MODEL", ""),
            speech_model=os.getenv("CIVIC_SPEECH_MODEL", ""),
            embedding_model=os.getenv("CIVIC_EMBEDDING_MODEL", ""),
            webhook_secret=os.getenv("CIVIC_WEBHOOK_SECRET", ""),
            webhook_url=os.getenv("CIVIC_MOCK_WEBHOOK_URL", ""),
            langfuse_url=os.getenv("CIVIC_LANGFUSE_URL", "").rstrip("/"),
            langfuse_public=os.getenv("CIVIC_LANGFUSE_PUBLIC_KEY", ""),
            langfuse_secret=os.getenv("CIVIC_LANGFUSE_SECRET_KEY", ""),
        )

