"""Integration layer. Each enterprise system is an adapter behind a small interface.
ERP, accounting, CRM, HR and document storage are FlowForge-native systems of record backed by the
database (see ``native.py``); email, market intelligence and company data are live when their provider is configured.
Another provider only needs to implement the same methods and be registered under the same key (see ADAPTER_CLASSES)."""
from __future__ import annotations

import hashlib
import re
import smtplib
import socket
import time
from email.message import EmailMessage
from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents.prompting import strip_links
from app.core.config import settings
from app.core.db import utcnow
from app.integrations import _http, crustdata, native, olostep
from app.integrations.errors import (  # noqa: F401 - re-exported
    IntegrationError, IntegrationRateLimited, IntegrationServerError, IntegrationTimeout, IntegrationUnavailable,
)
from app.models import Integration, Vendor


def _ref(prefix: str, *parts: Any) -> str:
    digest = hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:8].upper()
    return f"{prefix}-{digest}"


class Adapter:
    key = "base"
    base_latency = 40

    def __init__(self, db: Session | None = None, org_id: int | None = None):
        self.db = db
        self._org_id = org_id

    @property
    def org_id(self) -> int:
        return native.resolve_org_id(self.db, self._org_id)

    def health(self) -> dict:
        return {"ok": True, "latency_ms": self.base_latency + (hash(self.key) % 17)}


class NativeAdapter(Adapter):
    """A system of record that lives in FlowForge's database. Its health is a real round trip to that database."""

    def health(self) -> dict:
        if self.db is None:
            return super().health()
        started = time.perf_counter()
        try:
            self.db.execute(text("select 1"))
        except Exception:  # noqa: BLE001 - any failure means the store is not usable right now
            return {"ok": False, "latency_ms": round((time.perf_counter() - started) * 1000)}
        return {"ok": True, "latency_ms": max(round((time.perf_counter() - started) * 1000), 1)}


class ERPAdapter(NativeAdapter):
    key = "erp"

    def create_purchase_order(self, po: dict, simulate_timeout: bool = False, idempotency_key: str | None = None) -> dict:
        if simulate_timeout:  # demo fault injection, used to show the exception engine
            raise IntegrationTimeout("ERP did not respond within 5s while posting the purchase order")
        return native.create_purchase_order(self.db, self.org_id, po, idempotency_key)


class AccountingAdapter(NativeAdapter):
    key = "accounting"

    def check_budget(self, amount: int, cost_center: str) -> dict:
        return native.check_budget(self.db, self.org_id, amount, cost_center)

    def reserve_commitment(self, po_number: str, amount: int, cost_center: str | None = None, idempotency_key: str | None = None) -> dict:
        return native.reserve_commitment(self.db, self.org_id, po_number, amount, cost_center, idempotency_key)

    def match_invoice(self, po_number: str, ordered_quantity: int, unit_price: int) -> dict:
        return native.match_invoice(self.db, self.org_id, po_number, ordered_quantity, unit_price)

    def release_payment(self, po_number: str, idempotency_key: str | None = None) -> dict:  # destructive: never granted to the agent
        # No payment rail is connected: this records nothing and moves no money, so a repeat cannot pay twice. A real rail
        # must forward ``idempotency_key`` to the provider and look the payment up before re-sending on a timeout.
        return {"released": True, "idempotency_key": idempotency_key}


class HRAdapter(NativeAdapter):
    key = "hr"

    def verify_new_hire(self, requester: str, purpose: str) -> dict:
        return native.verify_new_hire(self.db, self.org_id, purpose)


class CRMAdapter(NativeAdapter):
    key = "crm"

    def get_stakeholder(self, name: str, email: str) -> dict:
        return native.get_stakeholder(self.db, self.org_id, name, email)


_RESERVED_TLDS = (".example", ".test", ".invalid", ".localhost")  # RFC 2606: never deliverable


def email_is_live() -> bool:
    return bool(settings.resend_api_key or settings.smtp_host)


def _smtp_connect():
    """Open an authenticated SMTP connection. A module-level seam so tests can substitute a fake server."""
    import smtplib

    smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout)
    try:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
    except Exception:
        smtp.close()
        raise
    return smtp


def _resend_request(method: str, path: str, *, json: dict | None = None, headers: dict | None = None):
    """One HTTPS call to Resend. A module-level seam so tests can substitute the transport."""
    import httpx

    return httpx.request(method, f"{settings.resend_base_url}{path}", json=json, timeout=settings.resend_timeout,
                         headers={"Authorization": f"Bearer {settings.resend_api_key}", "User-Agent": "flowforge", **(headers or {})})


_SENDER_RE = re.compile(r"^(?:[^<>]*<[^\s<>@\"']+@[^\s<>@\"']+\.[^\s<>@\"']+>|[^\s<>@\"']+@[^\s<>@\"']+\.[^\s<>@\"']+)$")
_QUOTES = "\"'“”‘’`"


def clean_sender(raw: str) -> str:
    """Tidy a From value as typed into a host's env page: drop spaces, a pasted `NAME=` prefix and wrapping quote marks
    (Render stores quotes literally, and Resend rejects them)."""
    value = (raw or "").strip()
    if re.match(r"^[A-Z][A-Z0-9_]*\s*=", value):
        value = value.split("=", 1)[1].strip()
    while len(value) >= 2 and value[0] in _QUOTES and value[-1] in _QUOTES:
        value = value[1:-1].strip()
    return value


def sender_problem(sender: str) -> str | None:
    """Why a From value would be refused, or None when it is `name@domain` or `Name <name@domain>`."""
    if not sender:
        return "RESEND_FROM is not set: Resend needs a sender on a verified domain"
    if _SENDER_RE.match(sender):
        return None
    return (f"RESEND_FROM {sender!r} is not a valid sender. Use `name@domain` or `Name <name@domain>` on a domain verified in "
            "Resend, with no quote marks and nothing else in the value")


def _resend_sender() -> str:
    return clean_sender(settings.resend_from or settings.smtp_from or settings.smtp_user)


def _resend_call(method: str, path: str, **kw):
    """``_resend_request`` with one ``integration.http`` trace event per call (status and latency only)."""
    return _http.traced("resend", method, path, lambda: _resend_request(method, path, **kw))


def _resend_error(resp) -> tuple[str, str]:
    try:
        body = resp.json()
        return _http.fit(body.get("name") or "", 60), _http.safe_detail(body.get("message") or resp.text)
    except Exception:  # noqa: BLE001
        return "", _http.safe_detail(getattr(resp, "text", ""))


class EmailAdapter(NativeAdapter):
    """Delivery is real once configured: over HTTPS through Resend (RESEND_API_KEY), else over SMTP (SMTP_HOST).
    With neither, a send is recorded as simulated. SMTP ports are blocked on some hosts (Render's free tier), which is
    why the HTTPS path exists.

    Idempotency: Resend receives the tool's idempotency key as ``Idempotency-Key`` and drops a repeat for 24 hours, so a
    send that timed out can be made again. Plain SMTP has no such key (the stable Message-ID only lets a recipient spot
    a duplicate), so ``idempotent`` is False there and a timeout after the message was handed over is raised as
    ``OutcomeUnknown``, not as a transient error: nobody should resend it before checking whether it arrived."""
    key = "email"

    @property
    def live(self) -> bool:
        return email_is_live()

    @property
    def idempotent(self) -> bool:
        """True when repeating a send with the same idempotency key cannot deliver a second copy."""
        return not self.live or self.via_resend

    @property
    def via_resend(self) -> bool:
        return bool(settings.resend_api_key)

    def health(self) -> dict:
        if not self.live:
            return Adapter.health(self)
        started = time.perf_counter()
        ok = False
        try:
            if self.via_resend:
                resp = _resend_call("GET", "/domains")
                # a send-only key is rejected by this endpoint with restricted_api_key, which still proves the key is valid
                ok = resp.status_code == 200 or (resp.status_code == 401 and _resend_error(resp)[0] == "restricted_api_key")
                # a valid key is not enough: a malformed sender makes every send fail, so the card must not read as connected
                ok = ok and sender_problem(_resend_sender()) is None
            else:
                smtp = _smtp_connect()
                try:
                    smtp.noop()
                finally:
                    smtp.close()
                ok = True
        except Exception:  # noqa: BLE001 - any failure means the mail provider is not usable right now
            ok = False
        return {"ok": ok, "latency_ms": round((time.perf_counter() - started) * 1000)}

    def send(self, to: str, subject: str, body: str, idempotency_key: str | None = None) -> dict:
        message_id = _ref("MSG", idempotency_key or to, subject)
        if not self.live:
            return {"message_id": message_id, "to": to, "subject": subject, "queued": True, "idempotency_key": idempotency_key,
                    "delivery": "simulated"}
        recipient = settings.smtp_redirect_to or to
        if not settings.smtp_redirect_to and to.lower().endswith(_RESERVED_TLDS):
            # demo vendors use reserved .example addresses; sending would only bounce, so say so instead of pretending
            return {"message_id": message_id, "to": to, "subject": subject, "queued": False, "idempotency_key": idempotency_key,
                    "delivery": "skipped", "reason": "reserved example domain; set SMTP_REDIRECT_TO to route demo mail to one inbox"}
        shown = subject if recipient == to else f"[for {to}] {subject}"
        if self.via_resend:
            return self._send_resend(recipient, shown, body, message_id, idempotency_key)
        msg = EmailMessage()
        msg["From"] = settings.smtp_from or settings.smtp_user
        msg["To"] = recipient
        msg["Subject"] = shown
        msg["Message-ID"] = f"<{message_id}@flowforge>"  # stable per idempotency key, so a retried send is recognisable
        msg.set_content(body)
        try:  # nothing has been handed over yet, so a failure here is safe to retry
            smtp = _smtp_connect()
        except (TimeoutError, socket.timeout) as e:
            raise IntegrationTimeout(f"Mail server timed out: {e}") from e
        except smtplib.SMTPAuthenticationError as e:  # will fail the same way until the credentials change
            raise IntegrationUnavailable(f"Mail server rejected the login: {e.smtp_code}") from e
        except (smtplib.SMTPException, OSError) as e:
            raise _http.IntegrationUnreachable(f"Mail server refused or could not be reached: {e}") from e
        try:
            smtp.send_message(msg)
        except (TimeoutError, socket.timeout) as e:
            raise _http.OutcomeUnknown(f"Mail server timed out while taking the message ({e}); it may have been delivered, "
                                       "so check the recipient's inbox before sending again") from e
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as e:
            raise IntegrationUnavailable(f"Mail server refused the message: {e}") from e
        except (smtplib.SMTPException, OSError) as e:
            raise IntegrationUnavailable(f"Mail server connection failed while sending ({e}); the message may have been delivered") from e
        finally:
            try:
                smtp.quit()
            except Exception:  # noqa: BLE001
                smtp.close()
        return {"message_id": message_id, "to": recipient, "subject": msg["Subject"], "queued": True,
                "idempotency_key": idempotency_key, "delivery": "smtp"}

    def _send_resend(self, recipient: str, subject: str, body: str, message_id: str, idempotency_key: str | None) -> dict:
        import httpx

        sender = _resend_sender()
        problem = sender_problem(sender)
        if problem:
            raise IntegrationError(problem)  # fail here, with a clear reason, instead of a 422 from Resend
        payload = {"from": sender, "to": [recipient], "subject": subject, "text": body, "headers": {"X-FlowForge-Message": message_id}}
        key = (idempotency_key or message_id)[:256]  # a retried send is deduplicated by Resend for 24 hours
        try:
            resp = _resend_call("POST", "/emails", json=payload, headers={"Idempotency-Key": key})
        except httpx.TimeoutException as e:  # safe to repeat: Resend drops a second send with the same key
            raise IntegrationTimeout(f"Email API timed out: {e.__class__.__name__}") from e
        except httpx.ConnectError as e:
            raise _http.IntegrationUnreachable(f"Email API could not be reached: {e.__class__.__name__}") from e
        except httpx.HTTPError as e:
            raise IntegrationUnavailable(f"Email API could not be reached: {e.__class__.__name__}") from e
        if resp.status_code in (200, 201):
            try:
                provider_id = _http.fit(resp.json().get("id"), 80) or None
            except (ValueError, AttributeError):
                provider_id = None
            return {"message_id": message_id, "provider_id": provider_id, "to": recipient, "subject": subject, "queued": True,
                    "idempotency_key": idempotency_key, "delivery": "resend"}
        name, message = _resend_error(resp)
        detail = f"({resp.status_code} {name}): {message}"
        retry_after = _http.parse_retry_after(_http.headers_of(resp).get("Retry-After"))
        if resp.status_code == 429:
            raise IntegrationRateLimited(f"Email API unavailable {detail}", retry_after)
        if name == "concurrent_idempotent_requests":  # the first send with this key is still in flight: wait, then ask again
            raise IntegrationRateLimited(f"Email API unavailable {detail}", retry_after or 1.0)
        if resp.status_code >= 500:
            raise IntegrationServerError(f"Email API unavailable {detail}")
        if name == "invalid_idempotent_request":
            raise IntegrationError(f"Email API refused a different message under an idempotency key already used {detail}")
        raise IntegrationError(f"Email API rejected the message {detail}")


class VendorDBAdapter(NativeAdapter):
    key = "vendor_db"

    def search(self, org_id: int, category: str) -> list[dict]:
        rows = self.db.query(Vendor).filter(Vendor.org_id == org_id).order_by(Vendor.id).all()
        return [
            {
                "id": v.id, "name": v.name, "approved": v.approved, "available": v.available,
                "categories": v.categories, "catalog": v.catalog, "historical_avg": v.historical_avg,
                "rating": v.rating, "warranty_years": v.warranty_years, "delivery_days": v.delivery_days,
                "reliability_score": v.reliability_score, "compliance_score": v.compliance_score,
            }
            for v in rows
            if category in (v.catalog or {})
        ]

    def confirm_availability(self, vendor_id: int, simulate_outage: bool = False) -> dict:
        vendor = self.db.get(Vendor, vendor_id)
        ok = bool(vendor and vendor.available) and not simulate_outage
        return {"vendor_id": vendor_id, "available": ok, "stock": "in stock" if ok else "stock-out / outage reported"}


class DocumentStorageAdapter(NativeAdapter):
    key = "documents"

    def store(self, name: str, content: str, idempotency_key: str | None = None) -> dict:
        return native.store_document(self.db, self.org_id, name, content, idempotency_key)

    def read(self, ref: str) -> str | None:
        return native.read_document(self.db, self.org_id, ref)


class MarketIntelAdapter(Adapter):
    """Live web research through Olostep (https://olostep.com) when ``OLOSTEP_API_KEY`` is set, otherwise a
    deterministic simulation built from the organisation's own vendor catalogue. Output is *evidence for a
    decision*: callers compare numbers deterministically and treat any free text as display-only."""
    key, base_latency = "market_intel", 8000

    @property
    def live(self) -> bool:
        return olostep.configured()

    def health(self) -> dict:
        if not self.live:
            return super().health()
        started = time.perf_counter()
        try:
            olostep.OlostepClient().health()
        except IntegrationError:
            return {"ok": False, "latency_ms": round((time.perf_counter() - started) * 1000)}
        return {"ok": True, "latency_ms": round((time.perf_counter() - started) * 1000)}

    def research_price(self, org_id: int, item: str, category: str, region: str = "India",
                       idempotency_key: str | None = None) -> dict:
        if not self.live:
            return self._simulated_price(org_id, category)
        what = f"{item} ({category})" if item and item.lower() != category.lower() else category
        task = (f"Find the current market price in Indian rupees (INR) for one unit of: {what}, as sold to businesses in {region} "
                "by reputable sellers. Report the lowest, the typical (median) and the highest unit price you can verify, "
                "as plain numbers without currency symbols.")
        client = olostep.OlostepClient()
        result = client.answer(task, {"low_price_inr": "", "typical_price_inr": "", "high_price_inr": "", "notes": ""})
        data = result["data"] if isinstance(result["data"], dict) else {}
        claimed = {k: olostep.parse_amount(data.get(f"{k}_price_inr")) for k in ("low", "typical", "high")}
        # The model's numbers are only a claim. Open the cited pages and keep a figure only if it appears in their text.
        evidence = self._check_sources(client, result["sources"], claimed)
        supported = {k for k, ok in evidence["supported"].items() if ok}
        verified = "typical" in supported
        notes = _http.fit(strip_links(_http.clean_text(data.get("notes"))), 400)
        if not verified:
            notes = (notes + " " if notes else "") + "No cited page contained the reported price, so the figures are not used."
        keep = lambda k: claimed[k] if verified and k in supported else None  # noqa: E731
        return {"delivery": "olostep", "currency": "INR", "low": keep("low"), "typical": keep("typical"), "high": keep("high"),
                "verified": verified, "sources": result["sources"], "evidence": evidence["pages"], "notes": notes.strip(),
                "answer_id": result["id"], "idempotency_key": idempotency_key, "untrusted": True}

    @staticmethod
    def _check_sources(client, sources: list[str], claimed: dict) -> dict:
        """Scrape up to three cited pages and record which claimed figures each one actually contains. A page cut to the
        scrape cap says ``truncated``: a figure only in the cut middle is then missing, so the check errs towards unverified."""
        supported = {k: False for k, v in claimed.items() if v}
        pages = []
        for url in sources[:3]:
            try:
                page = client.scrape_markdown(url)
            except IntegrationError:  # a page we cannot read is simply not evidence
                pages.append({"url": url, "readable": False, "found": []})
                continue
            text = page.get("markdown") or ""
            found = [k for k, v in claimed.items() if v and olostep.price_in_text(text, v)]
            for k in found:
                supported[k] = True
            pages.append({"url": url, "readable": True, "found": found, **({"truncated": True} if page.get("truncated") else {})})
        return {"supported": supported, "pages": pages}

    def vendor_signals(self, vendor_name: str, idempotency_key: str | None = None) -> dict:
        if not self.live:
            return {"delivery": "simulated", "sentiment": "neutral", "summary": "No live web research (Olostep not configured).",
                    "risk_flags": [], "sources": [], "idempotency_key": idempotency_key}
        task = (f"Research the company '{vendor_name}' as an IT/office supplier in India: recent reputation, customer reviews, "
                "legal or fraud complaints, insolvency or supply-chain problems. Be factual and cite sources.")
        result = olostep.OlostepClient().answer(
            task, {"sentiment": "positive, neutral or negative", "summary": "", "risk_flags": []})
        data = result["data"] if isinstance(result["data"], dict) else {}
        sentiment = str(data.get("sentiment") or "").strip().lower()
        flags = data.get("risk_flags") if isinstance(data.get("risk_flags"), list) else []
        # model-written from web pages and shown to people: links and addresses dropped, long text cut with a marker
        shown = lambda v, cap: _http.fit(strip_links(_http.clean_text(v)), cap)  # noqa: E731
        risk_flags = [f for f in (shown(f, 200) for f in flags[:10] if f) if f][:5]
        return {"delivery": "olostep", "sentiment": sentiment if sentiment in {"positive", "neutral", "negative"} else "neutral",
                "summary": shown(data.get("summary"), 500), "risk_flags": risk_flags,
                "sources": result["sources"], "answer_id": result["id"], "idempotency_key": idempotency_key, "untrusted": True}

    def _simulated_price(self, org_id: int, category: str) -> dict:
        prices = sorted(v.catalog[category] for v in self.db.query(Vendor).filter(Vendor.org_id == org_id)
                        if v.catalog and v.catalog.get(category))
        if not prices:
            return {"delivery": "simulated", "currency": "INR", "low": None, "typical": None, "high": None, "verified": False,
                    "sources": [], "notes": "No catalogue prices to simulate a market range from."}
        median = prices[len(prices) // 2] if len(prices) % 2 else round((prices[len(prices) // 2 - 1] + prices[len(prices) // 2]) / 2)
        return {"delivery": "simulated", "currency": "INR", "low": round(prices[0] * 0.97), "typical": median,
                "high": round(prices[-1] * 1.03), "verified": True, "sources": [],
                "notes": "Simulated from vendor catalogues; set OLOSTEP_API_KEY for live web research."}


class PeopleDataAdapter(Adapter):
    """Live company and people data through Crustdata (https://docs.crustdata.com) when ``CRUSTDATA_API_KEY`` is set.
    Without a key it returns an empty, clearly labelled result: it never invents companies. Every call is bounded by a
    per-call credit ceiling and an organisation-wide rolling 24-hour budget, both checked *before* anything is spent."""
    key, base_latency = "people_data", 900
    TOOL = "crustdata.find_companies"
    CONTACT_TOOL = "crustdata.enrich_contacts"
    HIRING_TOOL = "crustdata.rank_by_hiring"
    SPENDING_TOOLS = (TOOL, CONTACT_TOOL, HIRING_TOOL)  # both draw on the same daily budget

    @property
    def live(self) -> bool:
        return crustdata.configured()

    def health(self) -> dict:
        # No billable or unverified probe: when a key is set this only confirms configuration.
        return super().health()

    def credits_spent_today(self, org_id: int) -> float:
        from app.models import ToolExecution, Workflow

        since = utcnow() - timedelta(hours=24)
        rows = (self.db.query(ToolExecution.output).join(Workflow, Workflow.id == ToolExecution.workflow_id)
                .filter(Workflow.org_id == org_id, ToolExecution.tool_name.in_(self.SPENDING_TOOLS), ToolExecution.status == "completed",
                        ToolExecution.completed_at >= since).all())
        return round(sum(float((out or {}).get("credits_used") or 0) for (out,) in rows), 4)

    def credit_ceiling(self, org_id: int, requested: float | None) -> float:
        remaining = round(settings.crustdata_daily_credits - self.credits_spent_today(org_id), 4)
        if remaining <= 0:
            raise crustdata.CreditBudgetExceeded(
                f"The {settings.crustdata_daily_credits:g}-credit daily Crustdata budget for this organisation is used up; it refills as calls age past 24 hours.")
        return min(requested or settings.crustdata_max_credits_per_call, settings.crustdata_max_credits_per_call, remaining)

    def find_companies(self, org_id: int, *, city: str = "San Francisco", state_abbr: str = "CA", country: str = "USA",
                       round_type: str = "series_a", months: int = 12, want: int = 10, category_queries: list[str] | None = None,
                       max_credits: float | None = None, idempotency_key: str | None = None) -> dict:
        import re

        from app.services import crustdata_leads as leads

        if not (isinstance(city, str) and 0 < len(city) <= 80 and isinstance(round_type, str) and re.fullmatch(r"[a-z_]{1,40}", round_type)):
            raise IntegrationError("find_companies needs a city (max 80 characters) and a round type like 'series_a'")
        cats = [c for c in (category_queries or []) if isinstance(c, str) and c.strip()][:5] or None
        want, months = max(1, min(int(want), 25)), max(1, min(int(months), 36))
        base = {"query": {"city": city, "country": country, "round_type": round_type, "months": months, "want": want},
                "idempotency_key": idempotency_key}
        if not self.live:
            return {**base, "delivery": "simulated", "companies": [], "count": 0, "credits_used": 0.0, "credits_estimated": False,
                    "notes": "Crustdata is not configured (set CRUSTDATA_API_KEY), so no data was fetched."}
        ceiling = self.credit_ceiling(org_id, max_credits)
        client = crustdata.CrustdataClient()
        search_limit = max(want, 15)
        found = leads.find_leads(client, want=want, city=city, state_abbr=state_abbr, country=country, round_type=round_type,
                                 months=months, search_limit=search_limit, max_credits=ceiling, category_queries=cats)
        estimated = client.credits_used <= 0  # the API reports usage in X-Credits-Used; fall back to the worst case if it does not
        used = leads.estimate_credits(search_limit, len(found)) if estimated else round(client.credits_used, 4)
        return {**base, "delivery": "crustdata", "untrusted": True, "companies": [l.as_dict() for l in found], "count": len(found),
                "credits_used": used, "credits_estimated": estimated, "credit_ceiling": ceiling,
                "notes": "Search first, then enrich only the companies kept; founders are Crustdata's people.founders."}

    def preview_contacts(self, org_id: int, *, profile_urls: list[str], types: list[str] | None = None, verified: bool = False,
                         idempotency_key: str | None = None) -> dict:
        """Cost only. Never calls Crustdata, so it works without a key and spends nothing."""
        from app.services import crustdata_contacts as contacts

        try:
            plan = contacts.preview(profile_urls, types, verified)
        except ValueError as exc:
            raise IntegrationError(str(exc)) from exc
        spent = self.credits_spent_today(org_id)
        remaining = max(round(settings.crustdata_daily_credits - spent, 4), 0.0)
        return {**plan.as_dict(), "credits_used": 0.0, "daily_credits_remaining": remaining,
                "within_daily_budget": plan.worst_case <= remaining, "idempotency_key": idempotency_key,
                "next_step": "Approve at least worst_case credits and call crustdata.enrich_contacts with approved_credits."}

    def enrich_contacts(self, org_id: int, *, profile_urls: list[str], approved_credits: float | None = None,
                        types: list[str] | None = None, verified: bool = False, idempotency_key: str | None = None) -> dict:
        from app.services import crustdata_contacts as contacts

        try:
            plan = contacts.preview(profile_urls, types, verified)
        except ValueError as exc:
            raise IntegrationError(str(exc)) from exc
        base = {"idempotency_key": idempotency_key}
        if not self.live:
            return {**base, "delivery": "simulated", "preview": plan.as_dict(), "contacts": [], "matched": 0, "credits_used": 0.0,
                    "credits_estimated": False, "notes": "Crustdata is not configured (set CRUSTDATA_API_KEY), so no contacts were fetched."}
        remaining = round(settings.crustdata_daily_credits - self.credits_spent_today(org_id), 4)
        if plan.worst_case > remaining:  # the approval can be generous; the organisation's day budget still decides
            raise crustdata.CreditBudgetExceeded(
                f"Contact enrichment could cost up to {plan.worst_case:g} credits but only {max(remaining, 0):g} of the "
                f"{settings.crustdata_daily_credits:g}-credit daily budget is left. Nothing was spent.")
        out = contacts.enrich(crustdata.CrustdataClient(), profile_urls, approved_credits=approved_credits, types=types, verified=verified)
        return {**base, "delivery": "crustdata", "untrusted": True, **out}

    def rank_by_hiring(self, org_id: int, *, companies: list[dict], days: int = 30, category: str | None = None,
                       max_credits: float | None = None, idempotency_key: str | None = None) -> dict:
        """``companies`` is a list of ``{"company_id": int, "name": str}``. Counts only: no listing rows are fetched."""
        from app.services import crustdata_hiring as hiring

        names = {}
        for c in companies or []:
            cid = hiring.clean_ids([c.get("company_id") if isinstance(c, dict) else None])
            if cid:
                names[cid[0]] = str(c.get("name"))[:120] if c.get("name") else None
        if not names:
            raise IntegrationError("rank_by_hiring needs companies like {'company_id': 123, 'name': 'Acme'}")
        if len(names) > 500:
            raise IntegrationError("rank_by_hiring takes at most 500 companies per call")
        if category is not None and not (isinstance(category, str) and 0 < len(category) <= 80):
            raise IntegrationError("category must be a short string such as 'Engineering'")
        base = {"idempotency_key": idempotency_key}
        if not self.live:
            return {**base, "delivery": "simulated", "ranking": [], "credits_used": 0.0,
                    "notes": "Crustdata is not configured (set CRUSTDATA_API_KEY), so no hiring data was fetched."}
        ceiling = self.credit_ceiling(org_id, max_credits)
        out = hiring.rank_by_hiring(crustdata.CrustdataClient(), names, days=days, category=category, max_credits=ceiling)
        return {**base, "delivery": "crustdata", **out, "credit_ceiling": ceiling}


NATIVE_KEYS = frozenset({"erp", "vendor_db", "hr", "crm", "accounting", "documents"})

ADAPTER_CLASSES: dict[str, type[Adapter]] = {
    "erp": ERPAdapter, "accounting": AccountingAdapter, "hr": HRAdapter, "crm": CRMAdapter,
    "email": EmailAdapter, "vendor_db": VendorDBAdapter, "documents": DocumentStorageAdapter,
    "market_intel": MarketIntelAdapter, "people_data": PeopleDataAdapter,
}


def get_adapter(db: Session, key: str, org_id: int | None = None) -> Adapter:
    """Return a ready adapter, enforcing the connection state recorded for the integration (of the given organisation)."""
    query = db.query(Integration).filter(Integration.key == key)
    if org_id is not None:
        query = query.filter(Integration.org_id == org_id)
    row = query.first()
    if row is not None:
        if row.status == "disconnected":
            row.failures_total += 1
            db.flush()
            raise IntegrationUnavailable(f"{row.name} is disconnected. Reconnect it in Integrations or retry later.")
        row.calls_total += 1
    return ADAPTER_CLASSES[key](db, org_id)


def check_health(db: Session, row: Integration) -> Integration:
    adapter = ADAPTER_CLASSES[row.key](db, row.org_id)
    if row.status == "disconnected":
        row.latency_ms = None
    else:
        info = adapter.health()
        row.latency_ms = info["latency_ms"]
        row.status = "connected" if info["ok"] else "degraded"
    if row.key in NATIVE_KEYS:
        row.mode = "live"  # a real system of record in the database, not a mock
    elif row.key == "email":
        row.mode = "live" if email_is_live() else "mock"
    elif row.key == "market_intel":
        row.mode = "live" if olostep.configured() else "mock"
    elif row.key == "people_data":
        row.mode = "live" if crustdata.configured() else "mock"
    row.last_checked_at = utcnow()
    return row
