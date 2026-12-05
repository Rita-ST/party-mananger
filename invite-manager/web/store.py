"""Where events live while the app runs.

LESSON (abstraction): the web pages only talk to `EventStore`
(add / find_by_invitation). Right now it keeps everything in memory, so
a restart loses data. In step 2 we write `SqliteEventStore` with the SAME
methods, and the web code doesn't change at all.

LESSON (event-driven): the store doesn't scan every event to find an
invitation. It LISTENS for InvitationCreated and keeps an index
(invitation id -> event), updated automatically.
"""
from __future__ import annotations

from invites import Event, InvitationCreated


class EventStore:
    def __init__(self) -> None:
        self._events: dict[str, Event] = {}
        self._by_invitation: dict[str, Event] = {}

    def add(self, event: Event) -> Event:
        self._events[event.id] = event
        for inv in event.invitations:  # invitations made before add()
            self._by_invitation[inv.id] = event
        event.bus.subscribe(InvitationCreated, self._index)
        return event

    def _index(self, e: InvitationCreated) -> None:
        self._by_invitation[e.invitation.id] = e.event

    def find_by_invitation(self, invitation_id: str) -> Event | None:
        return self._by_invitation.get(invitation_id)

    @property
    def events(self) -> tuple[Event, ...]:
        return tuple(self._events.values())
