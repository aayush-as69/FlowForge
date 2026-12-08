"""Compare a vendor's price with researched market evidence. Pure functions: the AI gathers the evidence,
this module (deterministic code) decides what it means."""
from __future__ import annotations

from typing import Any


def assess(unit_price: float | None, price: dict[str, Any] | None, signals: dict[str, Any] | None, tolerance_pct: float) -> dict:
    """Return ``{verdict, delta_pct, flag, reasons}``.

    verdict: ``in_line`` | ``above_market`` | ``below_market`` | ``unverified``.
    ``flag`` is True only for *live* (Olostep) evidence that the price is outside the tolerance (above or below market) or
    the vendor shows negative public signals; simulated evidence never raises a flag, so it cannot change an outcome."""
    reasons: list[str] = []
    live = bool(price) and price.get("delivery") == "olostep"
    typical = price.get("typical") if price else None
    verdict, delta = "unverified", None
    if unit_price and typical and price.get("verified"):
        delta = round((unit_price - typical) / typical * 100, 1)
        if delta > tolerance_pct:
            verdict = "above_market"
            reasons.append(f"Vendor unit price is {delta}% above the researched market price (tolerance {tolerance_pct:g}%)")
        elif delta < -tolerance_pct:
            verdict = "below_market"
            reasons.append(f"Vendor unit price is {abs(delta)}% below the researched market price — check for a quality or supply risk")
        else:
            verdict = "in_line"
            reasons.append(f"Vendor unit price is within {tolerance_pct:g}% of the researched market price ({delta:+g}%)")
    else:
        reasons.append("No verified market price was found")
    negative = bool(signals) and signals.get("delivery") == "olostep" and signals.get("sentiment") == "negative" and bool(signals.get("risk_flags"))
    if negative:
        reasons.append("Public web signals about the vendor are negative: " + "; ".join(signals["risk_flags"][:3]))
    flag = live and (verdict in ("above_market", "below_market") or negative)
    return {"verdict": verdict, "delta_pct": delta, "flag": flag, "negative_signals": negative, "reasons": reasons}
