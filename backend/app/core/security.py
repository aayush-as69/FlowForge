"""Authentication, session handling and role-based access control (all deterministic code)."""
import threading
import time
from collections import deque
from datetime import timedelta
import uuid
from sqlalchemy.orm import Session

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request

from app.core.config import settings
from app.core.db import SessionLocal, get_db, utcnow
from app.models import LoginThrottle, RevokedToken

COOKIE_NAME = "ff_session"

ROLE_RANK = {"requester": 0, "auditor": 0, "approver": 1, "manager": 2, "admin": 3}

_READ = {"dashboard:read", "workflows:read", "policies:read", "vendors:read", "integrations:read"}
PERMISSIONS = {
    "requester": _READ | {"requests:create"},
    "auditor": _READ | {"approvals:read", "exceptions:read", "audit:read"},
    "approver": _READ | {"requests:create", "approvals:read", "approvals:decide", "exceptions:read", "audit:read"},
    "manager": _READ
    | {"requests:create", "approvals:read", "approvals:decide", "exceptions:read", "audit:read", "workflows:operate", "vendors:write", "demo:run"},
    "admin": {"*"},
}


ALL_PERMISSIONS = set().union(*[v for v in PERMISSIONS.values() if "*" not in v]) | {"policies:write", "integrations:manage", "demo:run"}


def has_permission(role: str, permission: str) -> bool:
    if permission == "demo:run" and not settings.demo_mode:
        return False
    perms = PERMISSIONS.get(role, set())
    return "*" in perms or permission in perms


def role_at_least(role: str, required: str) -> bool:
    return ROLE_RANK.get(role, -1) >= ROLE_RANK.get(required, 99)


BCRYPT_MAX_BYTES = 72  # bcrypt ignores or rejects anything longer, so refuse it up front rather than fail in the hasher


def password_too_long(password: str) -> bool:
    return len(password.encode()) > BCRYPT_MAX_BYTES


def hash_password(password: str) -> str:
    if password_too_long(password):
        raise ValueError(f"Password is longer than {BCRYPT_MAX_BYTES} bytes")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=settings.bcrypt_rounds)).decode()


def verify_password(password: str, hashed: str) -> bool:
    if password_too_long(password):
        return False
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_token(user_id: int, role: str, hours: float | None = None, session_version: int = 0, demo: bool = False) -> str:
    exp = utcnow() + timedelta(hours=settings.session_hours if hours is None else hours)
    return jwt.encode({"sub": str(user_id), "role": role, "exp": exp, "jti": uuid.uuid4().hex, "sv": session_version, "demo": demo},
                      settings.secret_key, algorithm="HS256")


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(COOKIE_NAME)


def get_current_user(request: Request, db: Session = Depends(get_db)):
    from app.models import User

    token = extract_token(request)
    payload = decode_token(token) if token else None
    if not payload or not payload.get("jti"):
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in again.")
    if db.query(RevokedToken).filter(RevokedToken.jti == payload["jti"]).first():
        raise HTTPException(status_code=401, detail="This session has been revoked. Please sign in again.")
    try:
        user = db.get(User, int(payload["sub"]))
    except (KeyError, TypeError, ValueError):
        user = None
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="This account is unavailable.")
    if int(payload.get("sv", 0)) != (user.session_version or 0):
        raise HTTPException(status_code=401, detail="This session has ended because the account's credentials changed. Please sign in again.")
    return user


def require(permission: str):
    def dependency(user=Depends(get_current_user)):
        if not has_permission(user.role, permission):
            raise HTTPException(
                status_code=403,
                detail=f"Your role ({user.role}) is not permitted to perform this action ({permission}).",
            )
        return user

    return dependency


# --- login throttling --------------------------------------------------------------
# Throttle buckets are persisted in Postgres/SQLite so limits apply consistently across
# workers and restarts. Each bucket is keyed by normalized account or source IP.
IP_FAILURE_LIMIT = 40
THROTTLE_MESSAGE = "Too many sign-in attempts. Try again in a few minutes."


def normalise_email(email: str) -> str:
    return email.strip().lower()


def _bucket(db: Session, key: str) -> LoginThrottle:
    row = db.query(LoginThrottle).filter(LoginThrottle.bucket_key == key).with_for_update().first()
    if row is None:
        row = LoginThrottle(bucket_key=key, attempts=0, window_started_at=utcnow())
        db.add(row)
        db.flush()
    return row


def _in_window(row: LoginThrottle, window: int) -> bool:
    started = row.window_started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=utcnow().tzinfo)
    return (utcnow() - started).total_seconds() < window


def throttle_login(db: Session, key: str, limit: int = 8, window: int = 300) -> None:
    row = _bucket(db, f"account:{key}")
    if not _in_window(row, window):
        row.attempts = 0
        row.window_started_at = utcnow()
    if row.attempts >= limit:
        db.rollback()
        raise HTTPException(status_code=429, detail=THROTTLE_MESSAGE)
    row.attempts += 1
    db.commit()


def clear_throttle(db: Session, key: str) -> None:
    db.query(LoginThrottle).filter(LoginThrottle.bucket_key == f"account:{key}").delete(synchronize_session=False)
    db.commit()


def client_ip(request: Request) -> str:
    """The caller's address. Behind the Next.js proxy every request arrives from 127.0.0.1, so when a trusted load balancer sits in
    front (TRUSTED_PROXY_HOPS >= 1) read X-Forwarded-For, counting that many entries from the right (the ones our own
    infrastructure appended; anything further left can be forged by the client). Next.js itself adds nothing."""
    hops = settings.trusted_proxy_hops
    forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if hops and len(forwarded) >= hops:
        return forwarded[-hops][:64]
    return request.client.host if request.client else "unknown"


def check_ip_throttle(db: Session, ip: str, limit: int = IP_FAILURE_LIMIT, window: int = 300) -> None:
    row = db.query(LoginThrottle).filter(LoginThrottle.bucket_key == f"ip:{ip}").first()
    if row is not None and _in_window(row, window) and row.attempts >= limit:
        raise HTTPException(status_code=429, detail=THROTTLE_MESSAGE)


def record_ip_failure(db: Session, ip: str, window: int = 300) -> None:
    row = _bucket(db, f"ip:{ip}")
    if not _in_window(row, window):
        row.attempts = 0
        row.window_started_at = utcnow()
    row.attempts += 1
    db.commit()


def count_hit(db: Session, key: str, limit: int, window: int) -> None:
    """Count one call in a database-backed fixed window and refuse with 429 once ``limit`` is passed.

    Used for anonymous endpoints that cost something per call (sending mail). It lives in the database so every worker
    shares one count; an edge/proxy limit in front of the app is still advisable."""
    row = _bucket(db, key)
    if not _in_window(row, window):
        row.attempts = 0
        row.window_started_at = utcnow()
    row.attempts += 1
    db.commit()
    if row.attempts > limit:
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.",
                            headers={"Retry-After": str(window)})


_rate_lock = threading.Lock()
_rate_hits: dict[tuple, deque] = {}
_RATE_WINDOW = 60.0
_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def rate_limit_check(sub, method: str, limit_override: int | None = None) -> int:
    """Per-user sliding-window limit for authenticated traffic. Returns 0 if allowed, else seconds to wait.

    Counters live in this process only (like any in-memory limiter, each worker counts separately), which is enough to
    stop one account from hammering the API. Reads and writes are counted in separate buckets.
    """
    is_write = method.upper() in _WRITE_METHODS
    limit = limit_override if limit_override is not None else (settings.rate_limit_writes_per_min if is_write else settings.rate_limit_per_min)
    if limit <= 0 or sub is None:
        return 0
    now = time.monotonic()
    key = (str(sub), is_write)
    with _rate_lock:
        hits = _rate_hits.setdefault(key, deque())
        while hits and now - hits[0] > _RATE_WINDOW:
            hits.popleft()
        if len(hits) >= limit:
            return max(1, int(_RATE_WINDOW - (now - hits[0])) + 1)
        hits.append(now)
        if len(_rate_hits) > 10000:  # drop idle buckets so the table cannot grow without bound
            for k in [k for k, v in _rate_hits.items() if not v or now - v[-1] > _RATE_WINDOW]:
                _rate_hits.pop(k, None)
    return 0


def reset_throttles() -> None:
    """Clear persisted throttle state (used by the test-suite)."""
    with _rate_lock:
        _rate_hits.clear()
    db = SessionLocal()
    try:
        db.query(LoginThrottle).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()
