"""Integration layer. Each enterprise system is an adapter behind a small interface.
The MVP ships realistic simulated adapters; a live adapter only needs to implement the same methods
and be registered under the same key (see ADAPTER_CLASSES / INTEGRATION_MODE)."""
from __future__ import annotations

import hashlib
import smtplib
import socket
import time
from email.message import EmailMessage
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import utcnow
from app.integrations import olostep
from app.integrations.errors import IntegrationError, IntegrationTimeout, IntegrationUnavailable  # noqa: F401 - re-exported
from app.models import Integration, Vendor


def _ref(prefix: str, *parts: Any) -> str:
    digest = hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:8].upper()
    return f"{prefix}-{digest}"


class Adapter:
    key = "base"
    base_latency = 40

    def __init__(self, db: Session | None = None):
        self.db = db

    def health(self) -> dict:
        return {"ok": True, "latency_ms": self.base_latency + (hash(self.key) % 17)}


class ERPAdapter(Adapter):
    key, base_latency = "erp", 120

    def create_purchase_order(self, po: dict, simulate_timeout: bool = False, idempotency_key: str | None = None) -> dict:
        if simulate_timeout:
            raise IntegrationTimeout("ERP did not respond within 5s while posting the purchase order")
        return {"erp_ref": f"ERP-{po['po_number']}", "status": "posted", "gl_account": "5010-IT-HARDWARE", "idempotency_key": idempotency_key}


class AccountingAdapter(Adapter):
    key, base_latency = "accounting", 90

    def check_budget(self, amount: int, cost_center: str) -> dict:
        remaining = 4_800_000
        return {"cost_center": cost_center, "available": amount <= remaining, "remaining": remaining - amount}

    def reserve_commitment(self, po_number: str, amount: int, idempotency_key: str | None = None) -> dict:
        return {"accounting_ref": _ref("ACC", po_number, amount), "status": "committed", "amount": amount, "idempotency_key": idempotency_key}

    def match_invoice(self, po_number: str, amount: int, simulate_mismatch: bool = False) -> dict:
        variance = round(amount * 0.043) if simulate_mismatch else 0
        return {"invoice_ref": _ref("INV", po_number), "matched": variance == 0, "variance": variance,
                "po_total": amount, "invoice_total": amount + variance}

    def release_payment(self, po_number: str, idempotency_key: str | None = None) -> dict:  # destructive: never granted to the agent
        return {"released": True, "idempotency_key": idempotency_key}


class HRAdapter(Adapter):
    key, base_latency = "hr", 70

    def verify_new_hire(self, requester: str, purpose: str) -> dict:
        text = (purpose or "").lower()
        verified = any(k in text for k in ("new employee", "new hire", "joining", "onboard", "new joiner"))
        start = utcnow().date()
        start += timedelta(days=(7 - start.weekday()) % 7 or 7)
        return {"verified": verified, "record": {"employee": "Pending joiner (HRIS #NH-2291)", "start_date": start.isoformat(),
                                                  "department": "Engineering", "equipment_status": "none issued"} if verified else None}


class CRMAdapter(Adapter):
    key, base_latency = "crm", 80

    def get_stakeholder(self, name: str, email: str) -> dict:
        dept = "Engineering"
        return {"name": name, "email": email, "department": dept, "cost_center": "CC-ENG-204",
                "manager": "Meera Iyer", "location": "Bengaluru"}


_RESERVED_TLDS = (".example", ".test", ".invalid", ".localhost")  # RFC 2606: never deliverable


def email_is_live() -> bool:
    return bool(settings.smtp_host)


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


class EmailAdapter(Adapter):
    """Simulated by default. With SMTP_HOST set it sends real mail over SMTP (see README, "Real email")."""
    key, base_latency = "email", 55

    @property
    def live(self) -> bool:
        return email_is_live()

    def health(self) -> dict:
        if not self.live:
            return super().health()
        started = time.perf_counter()
        try:
            smtp = _smtp_connect()
            try:
                smtp.noop()
            finally:
                smtp.close()
        except Exception:  # noqa: BLE001 - any failure means the mail server is not usable right now
            return {"ok": False, "latency_ms": round((time.perf_counter() - started) * 1000)}
        return {"ok": True, "latency_ms": round((time.perf_counter() - started) * 1000)}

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
        msg = EmailMessage()
        msg["From"] = settings.smtp_from or settings.smtp_user
        msg["To"] = recipient
        msg["Subject"] = subject if recipient == to else f"[for {to}] {subject}"
        msg["Message-ID"] = f"<{message_id}@flowforge>"  # stable per idempotency key, so a retried send is recognisable
        msg.set_content(body)
        try:
            smtp = _smtp_connect()
            try:
                smtp.send_message(msg)
            finally:
                try:
                    smtp.quit()
                except Exception:  # noqa: BLE001
                    smtp.close()
        except (TimeoutError, socket.timeout) as e:
            raise IntegrationTimeout(f"Mail server timed out: {e}") from e
        except (smtplib.SMTPException, OSError) as e:
            raise IntegrationUnavailable(f"Mail server refused or could not be reached: {e}") from e
        return {"message_id": message_id, "to": recipient, "subject": msg["Subject"], "queued": True,
                "idempotency_key": idempotency_key, "delivery": "smtp"}


class VendorDBAdapter(Adapter):
    key, base_latency = "vendor_db", 65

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

    def confirm_order(self, po_number: str, vendor_id: int, idempotency_key: str | None = None) -> dict:
        vendor = self.db.get(Vendor, vendor_id)
        days = vendor.delivery_days if vendor else 5
        return {"confirmation": _ref("VCF", po_number), "tracking": _ref("TRK", po_number), "eta_days": days, "idempotency_key": idempotency_key,
                "eta_date": (utcnow().date() + timedelta(days=days)).isoformat()}


class DocumentStorageAdapter(Adapter):
    key, base_latency = "documents", 50

    def store(self, name: str, content: str, idempotency_key: str | None = None) -> dict:
        return {"ref": f"doc://flowforge/procurement/{name}#{hashlib.sha1(content.encode()).hexdigest()[:8]}", "bytes": len(content), "idempotency_key": idempotency_key}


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
        notes = str(data.get("notes") or "")[:400]
        if not verified:
            notes = (notes + " " if notes else "") + "No cited page contained the reported price, so the figures are not used."
        keep = lambda k: claimed[k] if verified and k in supported else None  # noqa: E731
        return {"delivery": "olostep", "currency": "INR", "low": keep("low"), "typical": keep("typical"), "high": keep("high"),
                "verified": verified, "sources": result["sources"], "evidence": evidence["pages"], "notes": notes.strip(),
                "answer_id": result["id"], "idempotency_key": idempotency_key}

    @staticmethod
    def _check_sources(client, sources: list[str], claimed: dict) -> dict:
        """Scrape up to three cited pages and record which claimed figures each one actually contains."""
        supported = {k: False for k, v in claimed.items() if v}
        pages = []
        for url in sources[:3]:
            try:
                text = client.scrape_markdown(url)["markdown"]
            except IntegrationError:  # a page we cannot read is simply not evidence
                pages.append({"url": url, "readable": False, "found": []})
                continue
            found = [k for k, v in claimed.items() if v and olostep.price_in_text(text, v)]
            for k in found:
                supported[k] = True
            pages.append({"url": url, "readable": True, "found": found})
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
        return {"delivery": "olostep", "sentiment": sentiment if sentiment in {"positive", "neutral", "negative"} else "neutral",
                "summary": str(data.get("summary") or "")[:500], "risk_flags": [str(f)[:200] for f in flags if f][:5],
                "sources": result["sources"], "answer_id": result["id"], "idempotency_key": idempotency_key}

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


ADAPTER_CLASSES: dict[str, type[Adapter]] = {
    "erp": ERPAdapter, "accounting": AccountingAdapter, "hr": HRAdapter, "crm": CRMAdapter,
    "email": EmailAdapter, "vendor_db": VendorDBAdapter, "documents": DocumentStorageAdapter,
    "market_intel": MarketIntelAdapter,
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
    return ADAPTER_CLASSES[key](db)


def check_health(db: Session, row: Integration) -> Integration:
    adapter = ADAPTER_CLASSES[row.key](db)
    if row.status == "disconnected":
        row.latency_ms = None
    else:
        info = adapter.health()
        row.latency_ms = info["latency_ms"]
        row.status = "connected" if info["ok"] else "degraded"
    if row.key == "email":
        row.mode = "live" if email_is_live() else "mock"
    elif row.key == "market_intel":
        row.mode = "live" if olostep.configured() else "mock"
    row.last_checked_at = utcnow()
    return row
