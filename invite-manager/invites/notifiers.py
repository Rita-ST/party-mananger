"""Notifiers send invitations and RSVP updates somewhere.

Same OOP pattern as planners: one abstract Notifier, many versions.
  * ConsoleNotifier  - prints, for testing on your laptop
  * N8nWebhookNotifier - sends JSON to an n8n webhook, and n8n sends the
    email / SMS / WhatsApp. Python does the logic, n8n does the delivery.
Swap one for the other with ONE line in main.py. That is polymorphism.
"""
from __future__ import annotations

import html
import json
import urllib.request
from abc import ABC, abstractmethod
from urllib.parse import urlencode, urlparse

from . import security
from .bus import EventBus, InvitationCreated, RsvpReceived


def rsvp_link(base_url: str, e: InvitationCreated) -> str:
    return f"{base_url.rstrip('/')}/{e.invitation.id}?{urlencode({'token': e.token})}"


def invitation_html(e: InvitationCreated, link: str) -> str:
    """LESSON (XSS): anything a user typed goes through html.escape().

    If a guest's name is  <script>steal()</script>  and we put it into an
    email/web page raw, the browser RUNS it. Escaped, it is just text.
    """
    esc = html.escape
    return (
        f"<h1>{esc(e.event.title)}</h1>"
        f"<p>Hi {esc(e.invitation.guest.name)}, you're invited!</p>"
        f"<p>{esc(e.event.starts_at.strftime('%d.%m.%Y %H:%M'))} - {esc(e.event.venue)}</p>"
        f"<p>You can bring up to {e.invitation.max_party_size - 1} extra people.</p>"
        f'<p><a href="{esc(link)}">Reply here</a></p>'
    )


class Notifier(ABC):
    def __init__(self, rsvp_base_url: str) -> None:
        self.rsvp_base_url = rsvp_base_url

    def attach(self, bus: EventBus) -> "Notifier":
        bus.subscribe(InvitationCreated, self.on_invitation)
        bus.subscribe(RsvpReceived, self.on_rsvp)
        return self

    @abstractmethod
    def on_invitation(self, e: InvitationCreated) -> None: ...

    def on_rsvp(self, e: RsvpReceived) -> None:
        """Optional: tell the host. Default = do nothing."""


class ConsoleNotifier(Notifier):
    def on_invitation(self, e: InvitationCreated) -> None:
        print(f"[send] invitation to {e.invitation.guest.email}")
        print(f"       {invitation_html(e, rsvp_link(self.rsvp_base_url, e))[:120]}...")

    def on_rsvp(self, e: RsvpReceived) -> None:
        inv = e.invitation
        print(f"[host] {inv.guest.name}: {e.previous_status.value} -> {inv.status.value}"
              f" ({inv.party_size} people)")


class N8nWebhookNotifier(Notifier):
    def __init__(self, rsvp_base_url: str, webhook_url: str,
                 secret_env: str = "N8N_WEBHOOK_SECRET") -> None:
        super().__init__(rsvp_base_url)
        host = urlparse(webhook_url).hostname
        # SECURITY: HTTPS only (except your own machine), otherwise tokens
        # and emails travel in plain text.
        if not webhook_url.startswith("https://") and host not in ("localhost", "127.0.0.1"):
            raise ValueError("n8n webhook must use https://")
        self.webhook_url = webhook_url
        self._secret = security.get_secret(secret_env)

    def _post(self, payload: dict) -> None:
        # Compact JSON, same as JavaScript's JSON.stringify -> n8n can
        # rebuild the exact same text and check the signature.
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
        ts, sig = security.sign(body, self._secret)
        req = urllib.request.Request(
            self.webhook_url, data=body, method="POST",
            headers={"Content-Type": "application/json",
                     "X-Timestamp": str(ts), "X-Signature": sig})
        with urllib.request.urlopen(req, timeout=10) as resp:  # never wait forever
            resp.read()

    def on_invitation(self, e: InvitationCreated) -> None:
        link = rsvp_link(self.rsvp_base_url, e)
        self._post({
            "type": "invitation",
            "to": e.invitation.guest.email,
            "subject": f"Invitation: {e.event.title}",
            "html": invitation_html(e, link),
        })

    def on_rsvp(self, e: RsvpReceived) -> None:
        inv = e.invitation
        self._post({
            "type": "rsvp",
            "event": e.event.title,
            "guest": inv.guest.name,
            "status": inv.status.value,
            "party_size": inv.party_size,
            "diets": [d.value for d in inv.diets],
            "note": inv.note,
        })
