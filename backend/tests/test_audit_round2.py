"""Fixes from the second code audit: duplicate execution, bcrypt limits, reset abuse, error text, zero budgets."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core import db as database
from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.integrations import adapters
from app.main import app
from app.models import Request, Workflow
from app.services import requests as rs
from tests.helpers import LAPTOP_REQUEST, client_for
from tests.test_email_adapter import FakeSMTP


def anon() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------- one workflow per request
def test_second_claim_on_the_same_request_loses_even_with_a_stale_copy(db, users):
    req = rs.create_request(db, users["requester"], text=LAPTOP_REQUEST, fields=None, source="text", demo_faults=[])
    other = database.SessionLocal()  # a second worker that read the request before the first one claimed it
    try:
        stale = other.get(Request, req.id)
        assert stale.status == "extracted"
        rs.claim_for_execution(db, req)
        with pytest.raises(rs.AlreadyExecuting):
            rs.claim_for_execution(other, stale)  # its in-memory status still says 'extracted'; the UPDATE does not match
    finally:
        other.close()


def test_execute_twice_creates_one_workflow(db, users):
    c = client_for("requester")
    rid = c.post("/api/requests", json={"text": LAPTOP_REQUEST}).json()["id"]
    first = c.post(f"/api/requests/{rid}/execute")
    second = c.post(f"/api/requests/{rid}/execute")
    assert first.status_code == 202 and second.status_code == 409
    assert db.query(Workflow).filter(Workflow.request_id == rid).count() == 1


def test_database_refuses_a_second_workflow_for_one_request(db, users):
    req = rs.create_request(db, users["requester"], text=LAPTOP_REQUEST, fields=None, source="text", demo_faults=[])
    rs.start_workflow(db, req, users["requester"], step_delay=0)
    with pytest.raises(IntegrityError):
        rs.start_workflow(db, req, users["requester"], step_delay=0)
    db.rollback()


# ---------------------------------------------------------------- passwords bcrypt can actually hash
def test_hashing_rejects_more_than_72_bytes_and_verify_never_raises():
    with pytest.raises(ValueError):
        hash_password("a" * 73)
    assert verify_password("a" * 73, hash_password("a" * 72)) is False
    assert verify_password("a" * 72, hash_password("a" * 72)) is True


@pytest.mark.parametrize("password", ["a" * 73, "é" * 40])  # 73 ASCII bytes; 40 characters but 80 bytes
def test_reset_validation_rejects_passwords_over_72_bytes(db, password):
    r = anon().post("/api/auth/reset", json={"token": "t" * 43, "password": password})
    assert r.status_code == 422 and "72" in r.text


def test_reset_validation_accepts_exactly_72_bytes(db):
    r = anon().post("/api/auth/reset", json={"token": "t" * 43, "password": "a" * 72})
    assert r.status_code == 400  # past validation; the token is simply unknown


# ---------------------------------------------------------------- password-reset abuse limits
def _email_on(monkeypatch):
    FakeSMTP.sent, FakeSMTP.fail = [], None
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(settings, "smtp_from", "flowforge@company.io")
    monkeypatch.setattr(settings, "smtp_redirect_to", "")
    monkeypatch.setattr(settings, "app_url", "https://ff.company.io")
    monkeypatch.setattr(adapters, "_smtp_connect", lambda: FakeSMTP())


def test_forgot_is_limited_per_client_address_for_known_and_unknown_emails(db, monkeypatch):
    _email_on(monkeypatch)
    monkeypatch.setattr(settings, "forgot_ip_limit", 3)
    c = TestClient(app, raise_server_exceptions=False, client=("203.0.113.9", 50000))
    codes = [c.post("/api/auth/forgot", json={"email": f"nobody{i}@company.io"}).status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    limited = c.post("/api/auth/forgot", json={"email": "admin@flowforge.demo"})
    assert limited.status_code == 429 and limited.headers["retry-after"] == "3600"
    other = TestClient(app, raise_server_exceptions=False, client=("203.0.113.10", 50000))
    assert other.post("/api/auth/forgot", json={"email": "nobody@company.io"}).status_code == 200


def test_forgot_has_a_global_cap_across_addresses(db, monkeypatch):
    _email_on(monkeypatch)
    monkeypatch.setattr(settings, "forgot_global_limit", 2)
    codes = []
    for i in range(4):
        c = TestClient(app, raise_server_exceptions=False, client=(f"198.51.100.{i + 1}", 50000))
        codes.append(c.post("/api/auth/forgot", json={"email": "nobody@company.io"}).status_code)
    assert codes == [200, 200, 429, 429]


# ---------------------------------------------------------------- budgets
def test_zero_budget_is_rejected_by_the_schema(db, users):
    c = client_for("requester")
    rid = c.post("/api/requests", json={"text": LAPTOP_REQUEST}).json()["id"]
    assert c.patch(f"/api/requests/{rid}", json={"budget": 0}).status_code == 422
    assert c.patch(f"/api/requests/{rid}", json={"budget": 90000}).status_code == 200
