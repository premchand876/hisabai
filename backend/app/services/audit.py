import uuid
from sqlalchemy.orm import Session
from app.models import AuditLog
from app.models.base import utcnow

def audit(db: Session, *, action: str, entity_type: str, entity_id=None,
          actor_user_id=None, business_id=None, summary: dict | None = None) -> None:
    db.add(AuditLog(action=action, entity_type=entity_type,
                    entity_id=str(entity_id) if entity_id else None,
                    actor_user_id=actor_user_id, business_id=business_id,
                    summary=summary or {}, created_at=utcnow()))
