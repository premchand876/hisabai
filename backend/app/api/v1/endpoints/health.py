"""Health endpoint. Reports database connectivity honestly: if the DB is
unreachable the status is "degraded" and database is "unavailable" — never faked."""
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db.session import get_db

router = APIRouter(tags=["health"])

def _health(db: Session) -> dict:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "unavailable"
    return {"status": "ok" if database == "ok" else "degraded",
            "app": settings.app_name, "environment": settings.app_env,
            "database": database, "currency": settings.default_currency,
            "timezone": settings.default_timezone}

@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    return _health(db)
