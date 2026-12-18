"""SQLAlchemy declarative base. Import models here as they are added (Phase 2+)
so Alembic autogenerate sees every table."""
from sqlalchemy.orm import DeclarativeBase
class Base(DeclarativeBase):
    pass
