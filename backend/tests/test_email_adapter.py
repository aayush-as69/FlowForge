"""Email adapter: simulated by default, real SMTP when SMTP_HOST is set."""
import smtplib

import pytest

from app.core.config import settings
from app.integrations import adapters
from app.integrations.adapters import EmailAdapter, IntegrationTimeout, IntegrationUnavailable

from tests.helpers import client_for


class FakeSMTP:
    sent: list = []
    fail: Exception | None = None

    def send_message(self, msg):
        if FakeSMTP.fail:
            raise FakeSMTP.fail
        FakeSMTP.sent.append(msg)

    def noop(self):
        return (250, b"ok")

    def quit(self):
        pass

    def close(self):
        pass


@pytest.fixture()
def live(monkeypatch):
    FakeSMTP.sent, FakeSMTP.fail = [], None
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(settings, "smtp_from", "flowforge@company.io")
    monkeypatch.setattr(settings, "smtp_redirect_to", "")
    monkeypatch.setattr(adapters, "_smtp_connect", lambda: FakeSMTP())
    return FakeSMTP


def test_without_smtp_host_mail_is_simulated(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    out = EmailAdapter().send("a@company.io", "Hi", "body", idempotency_key="k1")
    assert out["delivery"] == "simulated" and out["queued"] is True


def test_live_send_builds_a_real_message(live):
    out = EmailAdapter().send("ananya@company.io", "Order confirmed", "Your laptop is ordered.", idempotency_key="po-1")
    assert out["delivery"] == "smtp" and out["queued"] is True
    msg = live.sent[0]
    assert msg["To"] == "ananya@company.io" and msg["From"] == "flowforge@company.io"
    assert msg["Subject"] == "Order confirmed" and "laptop" in msg.get_content()
    # the same idempotency key always yields the same Message-ID, so a retried send is recognisable
    EmailAdapter().send("ananya@company.io", "Order confirmed", "again", idempotency_key="po-1")
    assert live.sent[0]["Message-ID"] == live.sent[1]["Message-ID"]


def test_reserved_example_domains_are_skipped_not_faked(live):
    out = EmailAdapter().send("orders@bluepeak.example", "PO", "body")
    assert out["delivery"] == "skipped" and out["queued"] is False and live.sent == []


def test_redirect_inbox_receives_everything_with_the_original_recipient_in_the_subject(live, monkeypatch):
    monkeypatch.setattr(settings, "smtp_redirect_to", "demo-inbox@company.io")
    EmailAdapter().send("orders@bluepeak.example", "PO 1", "body")
    msg = live.sent[0]
    assert msg["To"] == "demo-inbox@company.io" and msg["Subject"] == "[for orders@bluepeak.example] PO 1"


def test_server_problems_become_integration_errors_the_engine_can_retry(live):
    live.fail = TimeoutError("slow")
    with pytest.raises(IntegrationTimeout):
        EmailAdapter().send("a@company.io", "s", "b")
    live.fail = smtplib.SMTPServerDisconnected("gone")
    with pytest.raises(IntegrationUnavailable):
        EmailAdapter().send("a@company.io", "s", "b")


def test_health_and_integrations_page_report_live_mode(db, users, live, monkeypatch):
    assert EmailAdapter().health()["ok"] is True

    def boom():
        raise OSError("no route")

    monkeypatch.setattr(adapters, "_smtp_connect", boom)
    assert EmailAdapter().health()["ok"] is False
    monkeypatch.setattr(adapters, "_smtp_connect", lambda: FakeSMTP())
    email = next(i for i in client_for("admin").get("/api/integrations").json() if i["key"] == "email")
    assert email["mode"] == "live" and "smtp.test.local" in email["provider"]
