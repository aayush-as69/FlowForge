"""Per-user rate limiting on authenticated endpoints."""
from app.core.config import settings

from tests.test_review_regressions import client_for


def test_reads_are_limited_per_user_with_retry_after(db, users, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_min", 5)
    admin = client_for("admin")
    codes = [admin.get("/api/auth/me").status_code for _ in range(7)]
    assert codes[:5] == [200] * 5
    assert codes[5:] == [429, 429]
    blocked = admin.get("/api/auth/me")
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) >= 1


def test_one_users_budget_does_not_affect_another(db, users, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_min", 3)
    a, b = client_for("admin"), client_for("manager")
    for _ in range(3):
        a.get("/api/auth/me")
    assert a.get("/api/auth/me").status_code == 429
    assert b.get("/api/auth/me").status_code == 200


def test_writes_have_their_own_tighter_bucket(db, users, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_writes_per_min", 2)
    c = client_for("requester")
    statuses = [c.post("/api/requests", json={"text": "x"}).status_code for _ in range(3)]
    assert statuses[2] == 429 and 429 not in statuses[:2]
    assert c.get("/api/auth/me").status_code == 200  # reads unaffected


def test_zero_disables_and_health_is_exempt(db, users, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_min", 0)
    c = client_for("admin")
    assert all(c.get("/api/auth/me").status_code == 200 for _ in range(20))
    monkeypatch.setattr(settings, "rate_limit_per_min", 1)
    assert all(c.get("/api/system/health").status_code == 200 for _ in range(5))
