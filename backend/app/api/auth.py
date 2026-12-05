import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.serializers import ser_user
from app.core.config import settings
from app.core.db import get_db
from app.core.security import (ALL_PERMISSIONS, COOKIE_NAME, PERMISSIONS, check_ip_throttle, client_ip, clear_throttle, count_hit, create_token,
                               decode_token, get_current_user, has_permission, hash_password, normalise_email, rate_limit_check, record_ip_failure, throttle_login, verify_password, extract_token)
from app.core.db import utcnow
from app.integrations.adapters import EmailAdapter, IntegrationError, email_is_live
from app.integrations.email_templates import compose
from app.models import Organization, PasswordResetToken, RevokedToken, User
from app.schemas.api import DemoRoleLoginIn, ForgotIn, LoginIn, ResetIn
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])
_DUMMY_HASH = hash_password("not-a-real-password")  # computed with the configured cost factor


def _permissions(role: str) -> list[str]:
    perms = PERMISSIONS.get(role, set())
    if "*" in perms:
        perms = ALL_PERMISSIONS
    return sorted(p for p in perms if has_permission(role, p))


SHORT_SESSION_HOURS = 8  # lifetime of a login that was not "remembered"


def _start_session(response: Response, user: User, remember: bool = True, hours: float | None = None, demo: bool = False) -> None:
    """Set the session cookie. Not remembered -> a browser-session cookie (gone when the browser closes) and a shorter token."""
    lifetime = hours if hours is not None else (settings.session_hours if remember else min(settings.session_hours, SHORT_SESSION_HOURS))
    persistent = remember
    response.set_cookie(COOKIE_NAME, create_token(user.id, user.role, hours=lifetime, session_version=user.session_version or 0, demo=demo), httponly=True, samesite="lax",
                        secure=settings.cookie_secure, max_age=int(lifetime * 3600) if persistent else None, path="/")


def password_reset_available() -> bool:
    """Reset links need a working mail server and a trusted base URL; without both the feature is off."""
    return bool(email_is_live() and settings.app_url)


@router.get("/config")
def auth_config():
    """What the login page may offer. Public: it reveals only which optional features are switched on."""
    return {"demo_login": settings.demo_public_login, "demo_role_switch": _demo_role_switch_enabled(),
            "password_reset": password_reset_available()}


DEMO_ROLE_EMAILS = {
    "admin": "admin@flowforge.demo",
    "manager": "manager@flowforge.demo",
    "approver": "approver@flowforge.demo",
    "requester": "requester@flowforge.demo",
    "auditor": "auditor@flowforge.demo",
}
DEMO_ROLES = [{"role": role, "label": role.title()} for role in DEMO_ROLE_EMAILS]


def _demo_role_switch_enabled() -> bool:
    return settings.demo_role_switch and settings.app_env not in {"production", "prod"}


def _require_demo_role_switch() -> None:
    if not _demo_role_switch_enabled():
        raise HTTPException(status_code=404, detail="Not found.")


@router.get("/demo-roles")
def demo_roles():
    _require_demo_role_switch()
    return {"enabled": True, "roles": DEMO_ROLES}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    email = normalise_email(body.email)  # the throttle key and the account lookup must use the very same spelling
    check_ip_throttle(db, ip)
    key = f"{ip}:{email}"
    throttle_login(db, key)
    user = db.query(User).filter(User.email == email).first()
    # Always run one bcrypt comparison so unknown accounts take as long as real ones (no user-enumeration timing signal).
    password_ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not user.is_active or not password_ok:
        record_ip_failure(db, ip)
        # Unknown emails belong to no tenant, so they are not written to any organisation's hash-chained audit trail
        # (otherwise anyone could fill tenant 1's log with arbitrary strings). The throttle tables still record them.
        if user:
            audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=email[:200],
                         action="auth.login_failed", result="denied", status="denied", reason="Invalid credentials")
        db.commit()
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    clear_throttle(db, key)
    _start_session(response, user, remember=body.remember)
    audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=user.name, action="auth.login", status="ok")
    db.commit()
    return {"user": ser_user(user), "permissions": _permissions(user.role)}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = extract_token(request)
    payload = decode_token(token) if token else None
    if payload and payload.get("jti"):
        expires = payload.get("exp")
        if expires:
            db.merge(RevokedToken(jti=payload["jti"], expires_at=datetime.fromtimestamp(expires, tz=timezone.utc)))
            db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    token = extract_token(request)
    payload = decode_token(token) if token else None
    org = db.get(Organization, user.org_id)
    return {"user": ser_user(user), "permissions": _permissions(user.role), "org_name": org.name if org else None,
            "api_docs": settings.app_env not in {"production", "prod"},
            "demo": bool(payload and payload.get("demo") is True)}


@router.post("/demo-login")
def demo_role_login(request: Request, response: Response, db: Session = Depends(get_db), body: Any = Body(default=None)):
    """Issue a role-specific session for one of the five seeded demo identities."""
    # Check the gate before validating payloads, so every request stays undiscoverable while disabled.
    _require_demo_role_switch()
    try:
        role_body = DemoRoleLoginIn.model_validate(body)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc
    ip = client_ip(request)
    retry_after = rate_limit_check(f"demo-role:{ip}", "POST", limit_override=20)
    if retry_after:
        raise HTTPException(status_code=429, detail="Too many demo role switches. Try again in a minute.",
                            headers={"Retry-After": str(retry_after)})
    email = DEMO_ROLE_EMAILS[role_body.role]
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if (user is None or user.email != email or not user.email.endswith("@flowforge.demo")
            or user.role != role_body.role):
        raise HTTPException(status_code=404, detail="Demo account is not available.")
    _start_session(response, user, remember=True, hours=settings.demo_session_hours, demo=True)
    audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=user.name,
                 action="auth.login", input={"demo": True, "role": user.role}, status="ok")
    db.commit()
    return {"user": ser_user(user), "permissions": _permissions(user.role), "demo": True}


@router.post("/demo-public-login")
def demo_public_login(request: Request, response: Response, db: Session = Depends(get_db)):
    """Legacy one-click manager demo session controlled by DEMO_PUBLIC_LOGIN."""
    if not settings.demo_public_login:
        raise HTTPException(status_code=404, detail="Not found.")
    ip = client_ip(request)
    if rate_limit_check(f"demo:{ip}", "POST", limit_override=20):  # its own budget: never eats into real sign-ins behind a shared address
        raise HTTPException(status_code=429, detail="Too many demo sign-ins. Try again in a minute.")
    user = db.query(User).filter(User.email == settings.demo_public_email, User.is_active.is_(True)).first()
    if user is None:
        raise HTTPException(status_code=503, detail="The demo account is not available.")
    _start_session(response, user, remember=False, hours=settings.demo_session_hours, demo=True)
    audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=user.name, action="auth.demo_login", status="ok")
    db.commit()
    return {"user": ser_user(user), "permissions": _permissions(user.role)}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _send_reset_email(email: str, name: str, token: str) -> None:
    link = f"{settings.app_url}/reset-password?token={token}"
    body = compose(greeting=f"Hello {name},",
                   intro="We received a request to reset the password for this FlowForge account.",
                   action=f"Choose a new password within {settings.password_reset_minutes} minutes:", action_url=link,
                   closing="If you did not ask for this, ignore this email. Your password has not changed.")
    try:
        EmailAdapter().send(email, "Reset your FlowForge password (link valid for "
                            f"{settings.password_reset_minutes} minutes)", body)
    except IntegrationError:
        pass  # the caller already answered; there is nobody to tell, and the user can simply ask again


@router.post("/forgot")
def forgot_password(body: ForgotIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Always answers the same way, so it cannot be used to find out which addresses have accounts."""
    reply = {"ok": True, "message": "If that address has an account, a reset link is on its way."}
    if not password_reset_available():
        raise HTTPException(status_code=404, detail="Password reset by email is not set up. Ask your administrator.")
    # Counted before the account lookup so known and unknown addresses are limited identically.
    count_hit(db, f"forgot:ip:{client_ip(request)}", settings.forgot_ip_limit, 3600)
    count_hit(db, "forgot:all", settings.forgot_global_limit, 3600)
    email = normalise_email(body.email)
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if user is None:
        return reply
    recent = db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user.id,
                                                 PasswordResetToken.created_at > utcnow() - timedelta(hours=1)).count()
    if recent >= 3:
        return reply  # at most three links an hour per account
    token = secrets.token_urlsafe(32)
    db.add(PasswordResetToken(user_id=user.id, token_hash=_hash_token(token),
                              expires_at=utcnow() + timedelta(minutes=settings.password_reset_minutes)))
    audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=email[:200], action="auth.password_reset_requested",
                 status="ok")
    db.commit()
    background.add_task(_send_reset_email, user.email, user.name, token)  # off the request path: same response time either way
    return reply


@router.post("/reset")
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    check_ip_throttle(db, ip)
    row = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == _hash_token(body.token)).first()
    now = utcnow()
    expires = row.expires_at if row is not None else None
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if row is None or row.used_at is not None or expires < now:
        record_ip_failure(db, ip)
        raise HTTPException(status_code=400, detail="This reset link is invalid or has expired. Request a new one.")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="This reset link is invalid or has expired. Request a new one.")
    # Claim the link with a conditional UPDATE: of two simultaneous requests carrying the same token exactly one gets rowcount 1.
    claimed = db.query(PasswordResetToken).filter(PasswordResetToken.id == row.id, PasswordResetToken.used_at.is_(None)) \
        .update({"used_at": now}, synchronize_session=False)
    if claimed != 1:
        db.rollback()
        record_ip_failure(db, ip)
        raise HTTPException(status_code=400, detail="This reset link is invalid or has expired. Request a new one.")
    user.password_hash = hash_password(body.password)
    user.session_version = (user.session_version or 0) + 1  # every session issued before this moment is now rejected
    for t in db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)):
        t.used_at = now  # any other outstanding links are spent too
    clear_throttle(db, f"{ip}:{user.email}")
    audit.record(db, org_id=user.org_id, workflow_id=None, actor_type="user", actor=user.name, action="auth.password_reset", status="ok")
    db.commit()
    return {"ok": True}
