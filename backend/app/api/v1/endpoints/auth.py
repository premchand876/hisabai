"""Auth + workspace selection.

Access JWT: returned in body, kept in frontend memory only.
Refresh token: opaque, hash-only in DB, sent ONLY as HttpOnly cookie,
rotated on every refresh; reuse of a revoked token revokes all sessions.
"""
import uuid
from datetime import timedelta

from fastapi import APIRouter, Request, Response
from sqlalchemy import select, update

from app.api.v1.deps import CurrentUser, DbSession, membership_for
from app.core.config import settings
from app.core.exceptions import AppError
from app.core.security import (
    create_access_token, generate_opaque_token, hash_password, hash_token, verify_password,
)
from app.integrations.mail import send_token_email
from app.models import (
    EmailVerificationToken, PasswordResetToken, RefreshSession, User,
)
from app.models.base import utcnow
from app.schemas.auth import (
    AuthResponse, ChangePasswordRequest, ForgotPasswordRequest, LoginRequest,
    MeResponse, MessageResponse, ProfileUpdate, RegisterRequest,
    ResetPasswordRequest, SelectBusinessRequest, UserOut, VerifyEmailRequest,
)
from app.services.audit import audit

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE_PATH = "/api/v1/auth"


def _aware(dt):
    """SQLite returns naive datetimes; stored values are UTC."""
    from datetime import timezone
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _set_refresh_cookie(response: Response, raw: str) -> None:
    response.set_cookie(
        settings.refresh_cookie_name, raw, max_age=settings.refresh_token_expire_days * 86400,
        path=COOKIE_PATH, httponly=True, samesite="lax",
        secure=settings.effective_cookie_secure)


def _issue_session(db, response: Response, user: User, active_business_id=None) -> str:
    raw = generate_opaque_token()
    db.add(RefreshSession(
        user_id=user.id, token_hash=hash_token(raw), active_business_id=active_business_id,
        expires_at=utcnow() + timedelta(days=settings.refresh_token_expire_days)))
    _set_refresh_cookie(response, raw)
    return create_access_token(str(user.id), {
        "active_business_id": str(active_business_id) if active_business_id else None})


def _auth_response(user: User, access: str, active_business_id=None, dev_token=None) -> AuthResponse:
    return AuthResponse(access_token=access, active_business_id=active_business_id,
                        user=UserOut.model_validate(user), dev_verification_token=dev_token)


@router.post("/register", response_model=AuthResponse, status_code=201)
def register(body: RegisterRequest, response: Response, db: DbSession):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise AppError("CONFLICT", "An account with this email already exists", 409)
    user = User(email=email, full_name=body.full_name.strip(),
                password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    raw = generate_opaque_token()
    db.add(EmailVerificationToken(
        user_id=user.id, token_hash=hash_token(raw),
        expires_at=utcnow() + timedelta(hours=settings.email_token_expire_hours)))
    audit(db, action="auth.register", entity_type="user", entity_id=user.id, actor_user_id=user.id)
    access = _issue_session(db, response, user)
    db.commit()
    db.refresh(user)
    dev = send_token_email(to=email, purpose="verify-email", token=raw)
    return _auth_response(user, access, dev_token=dev)


@router.post("/login", response_model=AuthResponse)
def login(body: LoginRequest, response: Response, db: DbSession):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise AppError("UNAUTHENTICATED", "Invalid email or password", 401)
    user.last_login_at = utcnow()
    audit(db, action="auth.login", entity_type="user", entity_id=user.id, actor_user_id=user.id)
    access = _issue_session(db, response, user)
    db.commit()
    db.refresh(user)
    return _auth_response(user, access)


@router.post("/refresh", response_model=AuthResponse)
def refresh(request: Request, response: Response, db: DbSession):
    raw = request.cookies.get(settings.refresh_cookie_name)
    if not raw:
        raise AppError("UNAUTHENTICATED", "Session expired, log in again", 401)
    session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == hash_token(raw)))
    if session is None:
        raise AppError("UNAUTHENTICATED", "Session expired, log in again", 401)
    if session.revoked_at is not None:
        # Reuse of a rotated/revoked token: treat as theft, kill every session.
        db.execute(update(RefreshSession).where(
            RefreshSession.user_id == session.user_id, RefreshSession.revoked_at.is_(None)
        ).values(revoked_at=utcnow()))
        db.commit()
        raise AppError("UNAUTHENTICATED", "Session expired, log in again", 401)
    if _aware(session.expires_at) < utcnow():
        raise AppError("UNAUTHENTICATED", "Session expired, log in again", 401)
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise AppError("UNAUTHENTICATED", "Session expired, log in again", 401)
    active = session.active_business_id
    if active is not None and membership_for(db, user.id, active) is None:
        active = None  # membership gone/suspended: drop workspace context
    new_raw = generate_opaque_token()
    new_session = RefreshSession(
        user_id=user.id, token_hash=hash_token(new_raw), active_business_id=active,
        expires_at=utcnow() + timedelta(days=settings.refresh_token_expire_days))
    db.add(new_session)
    db.flush()
    session.revoked_at = utcnow()
    session.replaced_by_id = new_session.id
    _set_refresh_cookie(response, new_raw)
    access = create_access_token(str(user.id), {
        "active_business_id": str(active) if active else None})
    db.commit()
    return _auth_response(user, access, active_business_id=active)


@router.post("/logout", response_model=MessageResponse)
def logout(request: Request, response: Response, db: DbSession):
    raw = request.cookies.get(settings.refresh_cookie_name)
    if raw:
        session = db.scalar(select(RefreshSession).where(
            RefreshSession.token_hash == hash_token(raw)))
        if session is not None and session.revoked_at is None:
            session.revoked_at = utcnow()
            audit(db, action="auth.logout", entity_type="user",
                  entity_id=session.user_id, actor_user_id=session.user_id)
            db.commit()
    response.delete_cookie(settings.refresh_cookie_name, path=COOKIE_PATH,
                           httponly=True, samesite="lax",
                           secure=settings.effective_cookie_secure)
    return MessageResponse(message="Logged out")


@router.get("/me", response_model=MeResponse)
def me(request: Request, user: CurrentUser):
    from app.core.security import decode_token
    active = None
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        try:
            raw = decode_token(header[7:], "access").get("active_business_id")
            active = uuid.UUID(raw) if raw else None
        except Exception:
            active = None
    return MeResponse(user=UserOut.model_validate(user), active_business_id=active)


@router.patch("/me", response_model=MeResponse)
def update_me(body: ProfileUpdate, request: Request, user: CurrentUser, db: DbSession):
    """Profile/preferences (Phase 8). Email is the login identity and is not
    changed here."""
    data = body.model_dump(exclude_unset=True)
    if "full_name" in data and data["full_name"] is not None:
        user.full_name = data["full_name"].strip()
    if "preferred_language" in data and data["preferred_language"] is not None:
        user.preferred_language = data["preferred_language"]
    audit(db, action="auth.profile_update", entity_type="user", entity_id=user.id,
          actor_user_id=user.id,
          summary={"fields": sorted(data.keys())})
    db.commit()
    db.refresh(user)
    return me(request, user)


@router.post("/change-password", response_model=MessageResponse)
def change_password(body: ChangePasswordRequest, request: Request,
                    user: CurrentUser, db: DbSession):
    """Requires the current password; revokes every OTHER refresh session so
    other devices must log in again. The current session stays signed in.
    Already-issued access tokens are short-lived and expire on their own."""
    if not verify_password(body.current_password, user.password_hash):
        raise AppError("UNAUTHENTICATED", "Current password is incorrect", 401)
    if body.new_password == body.current_password:
        raise AppError("VALIDATION_ERROR",
                       "New password must differ from the current password", 400)
    user.password_hash = hash_password(body.new_password)
    raw = request.cookies.get(settings.refresh_cookie_name)
    current_hash = hash_token(raw) if raw else None
    q = update(RefreshSession).where(
        RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
    if current_hash:
        q = q.where(RefreshSession.token_hash != current_hash)
    db.execute(q.values(revoked_at=utcnow()))
    audit(db, action="auth.change_password", entity_type="user", entity_id=user.id,
          actor_user_id=user.id)
    db.commit()
    return MessageResponse(
        message="Password changed. Other sessions have been signed out.")


@router.post("/verify-email", response_model=MessageResponse)
def verify_email(body: VerifyEmailRequest, db: DbSession):
    row = db.scalar(select(EmailVerificationToken).where(
        EmailVerificationToken.token_hash == hash_token(body.token)))
    if row is None or row.used_at is not None or _aware(row.expires_at) < utcnow():
        raise AppError("VALIDATION_ERROR", "Verification link is invalid or expired", 400)
    user = db.get(User, row.user_id)
    row.used_at = utcnow()
    if user is not None and user.email_verified_at is None:
        user.email_verified_at = utcnow()
    audit(db, action="auth.verify_email", entity_type="user",
          entity_id=row.user_id, actor_user_id=row.user_id)
    db.commit()
    return MessageResponse(message="Email verified")


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(body: ForgotPasswordRequest, db: DbSession):
    # Identical response whether or not the account exists (no enumeration).
    dev = None
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is not None and user.is_active:
        raw = generate_opaque_token()
        db.add(PasswordResetToken(
            user_id=user.id, token_hash=hash_token(raw),
            expires_at=utcnow() + timedelta(hours=settings.password_reset_expire_hours)))
        audit(db, action="auth.forgot_password", entity_type="user",
              entity_id=user.id, actor_user_id=user.id)
        db.commit()
        dev = send_token_email(to=user.email, purpose="reset-password", token=raw)
    return MessageResponse(
        message="If an account exists for this email, a password reset link has been sent",
        dev_token=dev)


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(body: ResetPasswordRequest, db: DbSession):
    row = db.scalar(select(PasswordResetToken).where(
        PasswordResetToken.token_hash == hash_token(body.token)))
    if row is None or row.used_at is not None or _aware(row.expires_at) < utcnow():
        raise AppError("VALIDATION_ERROR", "Reset link is invalid or expired", 400)
    user = db.get(User, row.user_id)
    if user is None:
        raise AppError("VALIDATION_ERROR", "Reset link is invalid or expired", 400)
    row.used_at = utcnow()
    user.password_hash = hash_password(body.new_password)
    db.execute(update(RefreshSession).where(
        RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None)
    ).values(revoked_at=utcnow()))
    audit(db, action="auth.reset_password", entity_type="user",
          entity_id=user.id, actor_user_id=user.id)
    db.commit()
    return MessageResponse(message="Password updated, log in again")


@router.post("/select-business", response_model=AuthResponse)
def select_business(body: SelectBusinessRequest, request: Request, user: CurrentUser, db: DbSession):
    # Backend verifies ACTIVE membership; a browser-supplied id is never trusted.
    membership = membership_for(db, user.id, body.business_id)
    if membership is None:
        raise AppError("NOT_FOUND", "Workspace not found", 404)
    raw = request.cookies.get(settings.refresh_cookie_name)
    if raw:
        session = db.scalar(select(RefreshSession).where(
            RefreshSession.token_hash == hash_token(raw),
            RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None)))
        if session is not None:
            session.active_business_id = body.business_id
    audit(db, action="workspace.select", entity_type="business",
          entity_id=body.business_id, actor_user_id=user.id, business_id=body.business_id,
          summary={"role": membership.role})
    access = create_access_token(str(user.id), {"active_business_id": str(body.business_id)})
    db.commit()
    return _auth_response(user, access, active_business_id=body.business_id)
