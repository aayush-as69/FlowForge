"""Email over an HTTPS API (Resend), for hosts that block SMTP ports. Preferred over SMTP when RESEND_API_KEY is set."""
import httpx
import pytest

from app.api.admin import ser_integration
from app.core.config import settings
from app.integrations import adapters
from app.integrations.adapters import EmailAdapter, IntegrationError, IntegrationTimeout, IntegrationUnavailable, email_is_live
from app.models import Integration


class Resp:
    def __init__(self, status=200, body=None, text=""):
        self.status_code, self._body, self.text = status, body, text

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


@pytest.fixture()
def resend(monkeypatch):
    calls = []
    state = {"resp": Resp(200, {"id": "re_123"}), "raises": None}

    def fake(method, path, *, json=None, headers=None):
        calls.append({"method": method, "path": path, "json": json, "headers": headers or {}})
        if state["raises"]:
            raise state["raises"]
        return state["resp"]

    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    monkeypatch.setattr(settings, "resend_from", "FlowForge <noreply@company.io>")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_redirect_to", "")
    monkeypatch.setattr(adapters, "_resend_request", fake)
    return calls, state


def test_a_key_makes_email_live_and_a_send_goes_over_https(resend):
    calls, _ = resend
    assert email_is_live() is True
    out = EmailAdapter().send("ananya@company.io", "Order confirmed", "Your laptop is ordered.", idempotency_key="po-1")
    assert out["delivery"] == "resend" and out["provider_id"] == "re_123" and out["to"] == "ananya@company.io"
    call = calls[0]
    assert (call["method"], call["path"]) == ("POST", "/emails")
    assert call["json"]["from"] == "FlowForge <noreply@company.io>" and call["json"]["to"] == ["ananya@company.io"]
    assert call["json"]["subject"] == "Order confirmed" and call["json"]["text"] == "Your laptop is ordered."
    assert call["headers"]["Idempotency-Key"] == "po-1"  # a retried send is deduplicated by Resend


def test_without_an_idempotency_key_a_stable_one_is_derived_from_the_message(resend):
    calls, _ = resend
    EmailAdapter().send("a@company.io", "Hi", "body")
    EmailAdapter().send("a@company.io", "Hi", "body")
    assert calls[0]["headers"]["Idempotency-Key"] == calls[1]["headers"]["Idempotency-Key"]
    assert len(calls[0]["headers"]["Idempotency-Key"]) <= 256


def test_redirect_and_reserved_domains_behave_as_with_smtp(resend, monkeypatch):
    calls, _ = resend
    skipped = EmailAdapter().send("orders@bluepeak.example", "PO", "body")
    assert skipped["delivery"] == "skipped" and skipped["queued"] is False and calls == []
    monkeypatch.setattr(settings, "smtp_redirect_to", "me@company.io")
    out = EmailAdapter().send("orders@bluepeak.example", "PO 1", "body")
    assert out["delivery"] == "resend" and calls[0]["json"]["to"] == ["me@company.io"]
    assert calls[0]["json"]["subject"] == "[for orders@bluepeak.example] PO 1"


def test_a_missing_sender_is_a_clear_error_not_a_silent_failure(resend, monkeypatch):
    monkeypatch.setattr(settings, "resend_from", "")
    monkeypatch.setattr(settings, "smtp_from", "")
    monkeypatch.setattr(settings, "smtp_user", "")
    with pytest.raises(IntegrationError, match="RESEND_FROM"):
        EmailAdapter().send("a@company.io", "s", "b")


@pytest.mark.parametrize("typed,expected", [
    ('"FlowForge <noreply@company.io>"', "FlowForge <noreply@company.io>"),  # Render stores quote marks literally
    ("'noreply@company.io'", "noreply@company.io"),
    ("  noreply@company.io \n", "noreply@company.io"),
    ("RESEND_FROM=FlowForge <noreply@company.io>", "FlowForge <noreply@company.io>"),  # a pasted NAME= prefix
    ("“noreply@company.io”", "noreply@company.io"),
])
def test_a_sender_pasted_with_quotes_or_a_prefix_is_cleaned_before_sending(resend, monkeypatch, typed, expected):
    calls, _ = resend
    monkeypatch.setattr(settings, "resend_from", typed)
    EmailAdapter().send("a@company.io", "s", "b")
    assert calls[0]["json"]["from"] == expected


@pytest.mark.parametrize("bad", ["FlowForge", "FlowForge <noreply@company.io", "noreply@company", "FlowForge noreply@company.io>",
                                 "<noreply>", "two@company.io three@company.io"])
def test_a_malformed_sender_fails_clearly_without_calling_resend(resend, monkeypatch, bad):
    calls, _ = resend
    monkeypatch.setattr(settings, "resend_from", bad)
    with pytest.raises(IntegrationError, match="not a valid sender") as e:
        EmailAdapter().send("a@company.io", "s", "b")
    assert not isinstance(e.value, IntegrationUnavailable) and "RESEND_FROM" in str(e.value)
    assert [c for c in calls if c["method"] == "POST"] == []


@pytest.mark.parametrize("good", ["noreply@mail.company.io", "FlowForge <noreply@mail.company.io>", "Flow Forge Ops <ops+po@company.io>"])
def test_well_formed_senders_are_accepted(resend, monkeypatch, good):
    calls, _ = resend
    monkeypatch.setattr(settings, "resend_from", good)
    EmailAdapter().send("a@company.io", "s", "b")
    assert calls[0]["json"]["from"] == good


def test_health_is_not_connected_when_the_sender_is_malformed(resend, monkeypatch):
    monkeypatch.setattr(settings, "resend_from", "FlowForge <noreply@company.io")
    assert EmailAdapter().health()["ok"] is False  # the key is fine, but every send would be refused
    monkeypatch.setattr(settings, "resend_from", "FlowForge <noreply@company.io>")
    assert EmailAdapter().health()["ok"] is True


@pytest.mark.parametrize("status,name", [(429, "rate_limit_exceeded"), (500, "application_error"), (503, "service_unavailable"),
                                         (409, "concurrent_idempotent_requests")])
def test_transient_provider_errors_are_unavailable_so_the_step_can_retry(resend, status, name):
    _, state = resend
    state["resp"] = Resp(status, {"name": name, "message": "try later"})
    with pytest.raises(IntegrationUnavailable, match=name):
        EmailAdapter().send("a@company.io", "s", "b")


def test_a_rejected_message_surfaces_the_providers_reason(resend):
    _, state = resend
    state["resp"] = Resp(403, {"name": "validation_error", "message": "The company.io domain is not verified"})
    with pytest.raises(IntegrationError, match="not verified") as e:
        EmailAdapter().send("a@company.io", "s", "b")
    assert not isinstance(e.value, IntegrationUnavailable)


def test_a_non_json_error_body_is_still_reported(resend):
    _, state = resend
    state["resp"] = Resp(400, None, "bad gateway html")
    with pytest.raises(IntegrationError, match="bad gateway"):
        EmailAdapter().send("a@company.io", "s", "b")


def test_timeouts_and_network_errors_map_to_integration_errors(resend):
    _, state = resend
    state["raises"] = httpx.ReadTimeout("slow")
    with pytest.raises(IntegrationTimeout):
        EmailAdapter().send("a@company.io", "s", "b")
    state["raises"] = httpx.ConnectError("down")
    with pytest.raises(IntegrationUnavailable):
        EmailAdapter().send("a@company.io", "s", "b")


@pytest.mark.parametrize("resp,ok", [(Resp(200, {"data": []}), True),
                                     (Resp(401, {"name": "restricted_api_key", "message": "send only"}), True),  # a send-only key is valid
                                     (Resp(401, {"name": "validation_error", "message": "API key is invalid"}), False),
                                     (Resp(500, {"name": "application_error"}), False)])
def test_health_checks_the_key_without_sending(resend, resp, ok):
    calls, state = resend
    state["resp"] = resp
    assert EmailAdapter().health()["ok"] is ok and calls[0]["method"] == "GET"


def test_health_is_false_when_the_provider_cannot_be_reached(resend):
    _, state = resend
    state["raises"] = httpx.ConnectError("down")
    assert EmailAdapter().health()["ok"] is False


def test_resend_is_preferred_over_smtp_when_both_are_configured(resend, monkeypatch):
    calls, _ = resend
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(adapters, "_smtp_connect", lambda: pytest.fail("SMTP must not be used when Resend is configured"))
    assert EmailAdapter().send("a@company.io", "s", "b")["delivery"] == "resend" and len(calls) == 1


def test_smtp_is_still_used_when_only_smtp_is_configured(monkeypatch):
    sent = []

    class FakeSMTP:
        def send_message(self, msg):
            sent.append(msg)

        def quit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(settings, "smtp_from", "flowforge@company.io")
    monkeypatch.setattr(settings, "smtp_redirect_to", "")
    monkeypatch.setattr(adapters, "_smtp_connect", lambda: FakeSMTP())
    assert EmailAdapter().send("a@company.io", "s", "b")["delivery"] == "smtp" and len(sent) == 1


def test_without_any_provider_mail_is_simulated(monkeypatch):
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    assert email_is_live() is False
    assert EmailAdapter().send("a@company.io", "s", "b")["delivery"] == "simulated"


def test_the_integrations_page_names_the_provider(resend):
    row = Integration(key="email", name="Email", description="d", provider="old", mode="mock", status="connected", capabilities=[],
                      calls_total=0, failures_total=0)
    out = ser_integration(row)
    assert out["mode"] == "live" and out["provider"] == "Resend (HTTPS email API)"
