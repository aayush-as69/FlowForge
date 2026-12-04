"""Streamed request-body cap and retention of login-throttle rows."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core import db as database
from app.core.security import utcnow
from app.main import MAX_BODY_BYTES, _purge_old_rows, app
from app.models import LoginThrottle


def _chunks(total: int, size: int = 4096):
    sent = 0
    while sent < total:
        n = min(size, total - sent)
        sent += n
        yield b"x" * n


def test_chunked_body_over_the_cap_is_refused_without_a_content_length(db):
    client = TestClient(app, raise_server_exceptions=False)
    r = client.post("/api/auth/login", content=_chunks(MAX_BODY_BYTES + 10_000), headers={"content-type": "application/json"})
    assert r.status_code == 413 and "too large" in r.json()["detail"].lower()


def test_small_chunked_body_still_reaches_the_endpoint(db):
    client = TestClient(app, raise_server_exceptions=False)
    r = client.post("/api/auth/login", content=iter([b'{"email": "nobody@x.io",', b' "password": "wrong-password"}']),
                    headers={"content-type": "application/json"})
    assert r.status_code == 401  # parsed and rejected on credentials, not on size


def test_purge_removes_only_stale_throttle_buckets(db):
    now = utcnow()
    db.add_all([LoginThrottle(bucket_key="ip:old", attempts=3, window_started_at=now - timedelta(days=3), updated_at=now - timedelta(days=3)),
                LoginThrottle(bucket_key="ip:fresh", attempts=1, window_started_at=now, updated_at=now)])
    db.commit()
    _purge_old_rows(db)
    db.commit()
    assert {r.bucket_key for r in db.query(LoginThrottle)} == {"ip:fresh"}
