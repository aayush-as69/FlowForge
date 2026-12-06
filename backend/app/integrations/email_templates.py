"""Professional plain-text layout shared by every email FlowForge sends.

Shape: greeting, one or two short sentences, the request details, one clear action, then a footer with the
organisation name and a do-not-reply line.
"""
from __future__ import annotations

from typing import Iterable


def compose(*, intro: str, details: Iterable[tuple[str, object]] = (), action: str | None = None,
            action_url: str | None = None, greeting: str | None = None, org_name: str | None = None,
            closing: str | None = None) -> str:
    rows = [(label, str(value)) for label, value in details if value not in (None, "")]
    parts: list[str] = []
    if greeting:
        parts.append(greeting)
    parts.append(intro.strip())
    if rows:
        width = max(len(label) for label, _ in rows)
        parts.append("\n".join(f"{label + ':':<{width + 1}} {value}" for label, value in rows))
    if action:
        parts.append(f"{action}\n{action_url}" if action_url else action)
    if closing:
        parts.append(closing)
    parts.append(footer(org_name))
    return "\n\n".join(parts) + "\n"


def footer(org_name: str | None = None) -> str:
    sender = f"{org_name} via FlowForge" if org_name else "FlowForge"
    return f"--\n{sender}\nThis is an automated message, please do not reply. For help, contact your FlowForge administrator."
