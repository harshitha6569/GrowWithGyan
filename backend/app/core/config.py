import os
from dotenv import load_dotenv
from pydantic import BaseModel

# Load backend/.env or project-root .env if present
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env"))
load_dotenv()


def _parse_cors_origins() -> list[str]:
    raw = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000,https://growwithgyan.onrender.com",
    )
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173", "https://growwithgyan.onrender.com"]


class Settings(BaseModel):
    APP_NAME: str = "Grow With Gyan — KCET Engineering College Predictor"
    APP_VERSION: str = "1.0.0"
    API_PREFIX: str = "/api"
    SECRET_KEY: str = os.getenv("SECRET_KEY", "grow-with-gyan-super-secret-key-karnataka-2026")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 7)))
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./grow_with_gyan.db")
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    CORS_ORIGINS: list[str] = _parse_cors_origins()


settings = Settings()
