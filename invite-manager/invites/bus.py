"""Event-driven programming: a tiny event bus.

LESSON (event-driven): when a guest answers, many things must happen:
food totals change, seats change, the host gets a message...

Without events, `respond()` would have to call all of them:
    food.update(); seats.update(); email.send(); ...
Every new feature = editing respond() again. That's "tight coupling".

With events, respond() just announces "an RSVP came in" (publish).
Anyone interested has registered beforehand (subscribe).
New feature = new subscriber. respond() never changes.

Naming note: in this project "Event" (models.py) means a party/wedding/
meeting. The things on the bus are called "domain events" - messages
saying "something happened".
"""
from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:  # only for type hints, avoids circular import
    from .models import Event, Invitation, RsvpStatus

log = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# frozen=True -> a message can't be changed after it's sent.
# kw_only=True -> must write InvitationCreated(event=..., ...), clearer.
@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    occurred_at: datetime = field(default_factory=_now)


@dataclass(frozen=True, kw_only=True)
class InvitationCreated(DomainEvent):
    event: "Event"
    invitation: "Invitation"
    token: str  # the ONLY moment the plain token exists - so it can be put in the link


@dataclass(frozen=True, kw_only=True)
class RsvpReceived(DomainEvent):
    event: "Event"
    invitation: "Invitation"
    previous_status: "RsvpStatus"


Handler = Callable[[DomainEvent], None]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[type, list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: type, handler: Handler) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, domain_event: DomainEvent) -> None:
        for handler in list(self._handlers[type(domain_event)]):
            try:
                handler(domain_event)
            except Exception:
                # One broken subscriber (e.g. n8n is down) must not stop
                # the others (food + seating still update).
                log.exception("Handler %r failed for %s", handler,
                              type(domain_event).__name__)
