"""Login-page features: remember me, one-click demo, password reset by email."""
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.config import _env_enabled
from app.core.security import utcnow
from app.integrations import adapters
from app.main import app
from app.models import AuditEvent, PasswordResetToken, User
from app.services import seed

from tests.helpers import add_user
from tests.test_email_adapter import FakeSMTP

NEW_PW = "a-brand-new-password-1"


def anon() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def reset_on(db, monkeypatch):
    FakeSMTP.sent, FakeSMTP.fail = [], None
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(settings, "smtp_from", "flowforge@company.io")
    monkeypatch.setattr(settings, "smtp_redirect_to", "")
    monkeypatch.setattr(settings, "app_url", "https://ff.company.io")
    monkeypatch.setattr(adapters, "_smtp_connect", lambda: FakeSMTP())
    org = db.query(User).first().org_id
    add_user(db, org_id=org, email="rita@company.io", role="requester", password="old-password-12345")
    return FakeSMTP


def emailed_token() -> str:
    assert FakeSMTP.sent, "no email was sent"
    m = re.search(r"token=([\w-]+)", FakeSMTP.sent[-1].get_content())
    return m.group(1)


def test_config_reports_what_is_switched_on(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_role_switch", False)
    assert anon().get("/api/auth/config").json() == {
        "demo_login": False, "demo_role_switch": False, "password_reset": False,
    }
    monkeypatch.setattr(settings, "demo_public_login", True)
    assert anon().get("/api/auth/config").json()["demo_login"] is True


def test_blank_demo_role_flag_is_safe_and_off(monkeypatch):
    monkeypatch.setenv("DEMO_ROLE_SWITCH", "   ")
    assert _env_enabled("DEMO_ROLE_SWITCH") is False


def test_demo_role_routes_are_hidden_when_disabled(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_role_switch", False)
    assert anon().get("/api/auth/demo-roles").status_code == 404
    assert anon().post("/api/auth/demo-login", json={"role": "admin"}).status_code == 404


def test_demo_role_login_validates_roles_and_does_not_accept_email_input(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_role_switch", True)
    monkeypatch.setattr(settings, "app_env", "development")
    client = anon()
    assert client.post("/api/auth/demo-login", json={"role": "owner"}).status_code == 422
    assert client.post("/api/auth/demo-login", json={"role": "admin", "email": "admin@external.example"}).status_code == 422


def test_demo_role_login_uses_allowlisted_user_and_demo_session(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_role_switch", True)
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "demo_session_hours", 2.5)
    client = anon()

    roles = client.get("/api/auth/demo-roles")
    assert roles.status_code == 200 and roles.json() == {
        "enabled": True,
        "roles": [{"role": role, "label": role.title()} for role in ("admin", "manager", "approver", "requester", "auditor")],
    }
    response = client.post("/api/auth/demo-login", json={"role": "requester"})
    assert response.status_code == 200 and response.json()["user"]["email"] == "requester@flowforge.demo"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=9000" in cookie
    assert client.get("/api/auth/me").json()["demo"] is True
    event = db.query(AuditEvent).filter_by(action="auth.login").order_by(AuditEvent.id.desc()).first()
    assert event.input == {"demo": True, "role": "requester"}


def test_demo_role_login_is_disabled_in_production(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_role_switch", True)
    monkeypatch.setattr(settings, "app_env", "production")
    client = anon()
    assert client.get("/api/auth/demo-roles").status_code == 404
    assert client.post("/api/auth/demo-login", json={"role": "admin"}).status_code == 404


def test_demo_role_login_uses_existing_rate_limiter(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_role_switch", True)
    monkeypatch.setattr(settings, "app_env", "development")
    codes = [anon().post("/api/auth/demo-login", json={"role": "admin"}).status_code for _ in range(22)]
    assert codes[0] == 200 and 429 in codes


def test_remember_me_controls_cookie_lifetime(db):
    c = anon()
    body = {"email": "admin@flowforge.demo", "password": settings.demo_password}
    kept = c.post("/api/auth/login", json={**body, "remember": True})
    assert "max-age" in kept.headers["set-cookie"].lower()
    short = c.post("/api/auth/login", json={**body, "remember": False})
    assert "max-age" not in short.headers["set-cookie"].lower()
    assert c.get("/api/auth/me").status_code == 200


def test_demo_login_is_404_unless_enabled(db):
    assert anon().post("/api/auth/demo-public-login").status_code == 404


def test_demo_login_signs_in_a_manager_for_a_short_session(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_public_login", True)
    seed.ensure_public_demo_user(db)
    seed.ensure_public_demo_user(db)  # idempotent
    c = anon()
    r = c.post("/api/auth/demo-public-login")
    assert r.status_code == 200 and r.json()["user"]["role"] == "manager"
    assert "max-age" not in r.headers["set-cookie"].lower()
    assert c.get("/api/auth/me").json()["user"]["email"] == settings.demo_public_email
    # nobody can sign in to it with a password
    assert anon().post("/api/auth/login", json={"email": settings.demo_public_email, "password": "anything-at-all-1"}).status_code == 401


def test_demo_login_without_the_account_is_503_and_has_its_own_rate_limit(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_public_login", True)
    assert anon().post("/api/auth/demo-public-login").status_code == 503
    seed.ensure_public_demo_user(db)
    codes = [anon().post("/api/auth/demo-public-login").status_code for _ in range(22)]
    assert codes.count(429) >= 1 and codes[0] == 200


def test_forgot_is_404_when_email_is_not_live(db):
    assert anon().post("/api/auth/forgot", json={"email": "admin@flowforge.demo"}).status_code == 404


def test_forgot_answers_identically_for_known_and_unknown_addresses(reset_on):
    known = anon().post("/api/auth/forgot", json={"email": "rita@company.io"})
    unknown = anon().post("/api/auth/forgot", json={"email": "nobody@company.io"})
    assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json()
    assert len(reset_on.sent) == 1 and reset_on.sent[0]["To"] == "rita@company.io"


def test_reset_link_uses_the_configured_base_url_and_only_the_hash_is_stored(reset_on, db):
    anon().post("/api/auth/forgot", json={"email": "rita@company.io"}, headers={"host": "evil.example"})
    body = reset_on.sent[0].get_content()
    assert "https://ff.company.io/reset-password?token=" in body and "evil.example" not in body
    token = emailed_token()
    stored = db.query(PasswordResetToken).one()
    assert token not in stored.token_hash and len(stored.token_hash) == 64


def test_at_most_three_links_an_hour(reset_on):
    for _ in range(5):
        anon().post("/api/auth/forgot", json={"email": "rita@company.io"})
    assert len(reset_on.sent) == 3


def test_reset_changes_the_password_once(reset_on):
    anon().post("/api/auth/forgot", json={"email": "rita@company.io"})
    token = emailed_token()
    assert anon().post("/api/auth/reset", json={"token": token, "password": NEW_PW}).status_code == 200
    assert anon().post("/api/auth/login", json={"email": "rita@company.io", "password": "old-password-12345"}).status_code == 401
    assert anon().post("/api/auth/login", json={"email": "rita@company.io", "password": NEW_PW}).status_code == 200
    again = anon().post("/api/auth/reset", json={"token": token, "password": "another-new-password-2"})
    assert again.status_code == 400


def test_reset_rejects_expired_unknown_and_weak(reset_on, db):
    anon().post("/api/auth/forgot", json={"email": "rita@company.io"})
    token = emailed_token()
    assert anon().post("/api/auth/reset", json={"token": token, "password": "short"}).status_code == 422
    assert anon().post("/api/auth/reset", json={"token": "x" * 43, "password": NEW_PW}).status_code == 400
    row = db.query(PasswordResetToken).one()
    row.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert anon().post("/api/auth/reset", json={"token": token, "password": NEW_PW}).status_code == 400


def test_reset_revokes_every_session_issued_before_it(reset_on, db):
    old = anon()
    assert old.post("/api/auth/login", json={"email": "rita@company.io", "password": "old-password-12345"}).status_code == 200
    assert old.get("/api/auth/me").status_code == 200
    anon().post("/api/auth/forgot", json={"email": "rita@company.io"})
    assert anon().post("/api/auth/reset", json={"token": emailed_token(), "password": NEW_PW}).status_code == 200
    assert old.get("/api/auth/me").status_code == 401  # the stolen/forgotten session is dead
    fresh = anon()
    assert fresh.post("/api/auth/login", json={"email": "rita@company.io", "password": NEW_PW}).status_code == 200
    assert fresh.get("/api/auth/me").status_code == 200


def test_reset_token_cannot_be_claimed_twice(reset_on, db):
    anon().post("/api/auth/forgot", json={"email": "rita@company.io"})
    token = emailed_token()
    row = db.query(PasswordResetToken).one()
    assert anon().post("/api/auth/reset", json={"token": token, "password": NEW_PW}).status_code == 200
    db.expire_all()
    assert row.used_at is not None
    version = db.query(User).filter_by(email="rita@company.io").one().session_version
    assert anon().post("/api/auth/reset", json={"token": token, "password": "another-new-password-2"}).status_code == 400
    db.expire_all()
    assert db.query(User).filter_by(email="rita@company.io").one().session_version == version  # the rejected attempt changed nothing
