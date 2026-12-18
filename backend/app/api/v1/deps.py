"""Auth dependencies. Membership/role are re-checked in the DB per request —
never trusted from an old JWT or a browser-supplied business_id."""
import uuid
from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.permissions import Role, has_permission
from app.core.security import decode_token
from app.db.session import get_db
from app.models import BusinessMembership, User

DbSession = Annotated[Session, Depends(get_db)]
_bearer = HTTPBearer(auto_error=False)

def _unauthenticated() -> AppError:
    return AppError("UNAUTHENTICATED", "Authentication required", 401)

def get_token_payload(request: Request,
                      creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None) -> dict:
    if creds is None:
        raise _unauthenticated()
    try:
        return decode_token(creds.credentials, "access")
    except jwt.PyJWTError:
        raise _unauthenticated()

def get_current_user(db: DbSession, payload: Annotated[dict, Depends(get_token_payload)]) -> User:
    try:
        user_id = uuid.UUID(payload["sub"])
    except (ValueError, KeyError):
        raise _unauthenticated()
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthenticated()
    return user

CurrentUser = Annotated[User, Depends(get_current_user)]

def get_active_membership(db: DbSession, user: CurrentUser,
                          payload: Annotated[dict, Depends(get_token_payload)]) -> BusinessMembership:
    raw = payload.get("active_business_id")
    if not raw:
        raise AppError("NO_ACTIVE_WORKSPACE", "Select a workspace first", 403)
    membership = db.scalar(select(BusinessMembership).where(
        BusinessMembership.business_id == uuid.UUID(raw),
        BusinessMembership.user_id == user.id,
        BusinessMembership.status == "active"))
    if membership is None:
        raise AppError("FORBIDDEN", "No active membership in this workspace", 403)
    return membership

ActiveMembership = Annotated[BusinessMembership, Depends(get_active_membership)]

def require_permission(permission: str):
    def _check(membership: ActiveMembership) -> BusinessMembership:
        if not has_permission(Role(membership.role), permission, list(membership.permissions or [])):
            raise AppError("FORBIDDEN", f"Missing permission: {permission}", 403)
        return membership
    return _check

def membership_for(db: Session, user_id: uuid.UUID, business_id: uuid.UUID) -> BusinessMembership | None:
    return db.scalar(select(BusinessMembership).where(
        BusinessMembership.business_id == business_id,
        BusinessMembership.user_id == user_id,
        BusinessMembership.status == "active"))
