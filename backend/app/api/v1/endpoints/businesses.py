"""Businesses/workspaces + members. Non-members always get 404 (no leak)."""
import uuid

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.v1.deps import CurrentUser, DbSession, membership_for
from app.core.exceptions import AppError
from app.core.permissions import PERMISSIONS, ROLE_DEFAULT_PERMISSIONS, Role
from app.models import Business, BusinessMembership, User
from app.schemas.business import (
    BusinessCreate, BusinessOut, BusinessUpdate, MemberAdd, MemberOut,
    MemberUpdate, MembershipOut,
)
from app.services.audit import audit

router = APIRouter(prefix="/businesses", tags=["businesses"])


def _membership_out(m: BusinessMembership) -> MembershipOut:
    return MembershipOut(membership_id=m.id, role=m.role,
                         permissions=list(m.permissions or []), status=m.status,
                         business=BusinessOut.model_validate(m.business))


def _member_out(m: BusinessMembership) -> MemberOut:
    return MemberOut(membership_id=m.id, user_id=m.user_id, email=m.user.email,
                     full_name=m.user.full_name, role=m.role,
                     permissions=list(m.permissions or []), status=m.status)


def _require_membership(db, user, business_id) -> BusinessMembership:
    m = membership_for(db, user.id, business_id)
    if m is None:
        raise AppError("NOT_FOUND", "Workspace not found", 404)
    return m


def _valid_permissions(perms: list[str] | None, role: str) -> list[str]:
    if perms is None:
        return list(ROLE_DEFAULT_PERMISSIONS[Role(role)])
    bad = [p for p in perms if p not in PERMISSIONS]
    if bad:
        raise AppError("VALIDATION_ERROR", f"Unknown permissions: {', '.join(bad)}", 400)
    return perms


@router.get("", response_model=list[MembershipOut])
def my_businesses(user: CurrentUser, db: DbSession):
    rows = db.scalars(
        select(BusinessMembership)
        .where(BusinessMembership.user_id == user.id,
               BusinessMembership.status == "active")
        .order_by(BusinessMembership.created_at)).all()
    return [_membership_out(m) for m in rows]


@router.post("", response_model=MembershipOut, status_code=201)
def create_business(body: BusinessCreate, user: CurrentUser, db: DbSession):
    business = Business(**body.model_dump())
    db.add(business)
    db.flush()
    membership = BusinessMembership(
        business_id=business.id, user_id=user.id, role="owner", status="active",
        permissions=list(ROLE_DEFAULT_PERMISSIONS[Role.OWNER]))
    db.add(membership)
    audit(db, action="business.create", entity_type="business", entity_id=business.id,
          actor_user_id=user.id, business_id=business.id, summary={"name": business.name})
    db.commit()
    db.refresh(membership)
    return _membership_out(membership)


@router.get("/{business_id}", response_model=BusinessOut)
def get_business(business_id: uuid.UUID, user: CurrentUser, db: DbSession):
    m = _require_membership(db, user, business_id)
    return BusinessOut.model_validate(m.business)


@router.patch("/{business_id}", response_model=BusinessOut)
def update_business(business_id: uuid.UUID, body: BusinessUpdate, user: CurrentUser, db: DbSession):
    m = _require_membership(db, user, business_id)
    if m.role not in ("owner", "admin"):
        raise AppError("FORBIDDEN", "Only owner or admin can update business settings", 403)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(m.business, key, value)
    audit(db, action="business.update", entity_type="business", entity_id=business_id,
          actor_user_id=user.id, business_id=business_id)
    db.commit()
    db.refresh(m.business)
    return BusinessOut.model_validate(m.business)


@router.get("/{business_id}/members", response_model=list[MemberOut])
def list_members(business_id: uuid.UUID, user: CurrentUser, db: DbSession):
    _require_membership(db, user, business_id)
    rows = db.scalars(select(BusinessMembership).where(
        BusinessMembership.business_id == business_id)
        .order_by(BusinessMembership.created_at)).all()
    return [_member_out(m) for m in rows]


@router.post("/{business_id}/members", response_model=MemberOut, status_code=201)
def add_member(business_id: uuid.UUID, body: MemberAdd, user: CurrentUser, db: DbSession):
    actor = _require_membership(db, user, business_id)
    if actor.role not in ("owner", "admin"):
        raise AppError("FORBIDDEN", "Only owner or admin can add members", 403)
    if body.role == "owner" and actor.role != "owner":
        raise AppError("FORBIDDEN", "Only an owner can add another owner", 403)
    target = db.scalar(select(User).where(User.email == body.email.lower()))
    if target is None:
        raise AppError("NOT_FOUND", "No HisabAI account exists for this email yet", 404)
    existing = db.scalar(select(BusinessMembership).where(
        BusinessMembership.business_id == business_id,
        BusinessMembership.user_id == target.id))
    if existing is not None:
        raise AppError("CONFLICT", "This user is already a member of this workspace", 409)
    membership = BusinessMembership(
        business_id=business_id, user_id=target.id, role=body.role, status="active",
        permissions=_valid_permissions(body.permissions, body.role))
    db.add(membership)
    audit(db, action="member.add", entity_type="business_membership",
          actor_user_id=user.id, business_id=business_id,
          summary={"member_email": target.email, "role": body.role})
    db.commit()
    db.refresh(membership)
    return _member_out(membership)


@router.patch("/{business_id}/members/{member_id}", response_model=MemberOut)
def update_member(business_id: uuid.UUID, member_id: uuid.UUID, body: MemberUpdate,
                  user: CurrentUser, db: DbSession):
    actor = _require_membership(db, user, business_id)
    if actor.role not in ("owner", "admin"):
        raise AppError("FORBIDDEN", "Only owner or admin can manage members", 403)
    target = db.scalar(select(BusinessMembership).where(
        BusinessMembership.id == member_id,
        BusinessMembership.business_id == business_id))
    if target is None:
        raise AppError("NOT_FOUND", "Member not found", 404)
    if body.role is not None and body.role != target.role and actor.role != "owner":
        raise AppError("FORBIDDEN", "Only an owner can change member roles", 403)
    if body.permissions is not None and actor.role != "owner":
        raise AppError("FORBIDDEN",
                       "Only an owner can change member permissions", 403)
    new_role = body.role or target.role
    new_status = body.status or target.status
    if target.role == "owner" and (new_role != "owner" or new_status != "active"):
        owners = db.scalar(select(func.count()).select_from(BusinessMembership).where(
            BusinessMembership.business_id == business_id,
            BusinessMembership.role == "owner",
            BusinessMembership.status == "active"))
        if owners <= 1:
            raise AppError("CONFLICT", "A workspace must keep at least one active owner", 409)
    if body.role is not None:
        target.role = body.role
        if body.permissions is None:
            target.permissions = list(ROLE_DEFAULT_PERMISSIONS[Role(body.role)])
    if body.status is not None:
        target.status = body.status
    if body.permissions is not None:
        target.permissions = _valid_permissions(body.permissions, target.role)
    audit(db, action="member.update", entity_type="business_membership",
          entity_id=target.id, actor_user_id=user.id, business_id=business_id,
          summary={"role": target.role, "status": target.status})
    db.commit()
    db.refresh(target)
    return _member_out(target)
