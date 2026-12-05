"""The core objects: Guest, Invitation, Event.

LESSON (OOP) - the 4 ideas, and where to find them here:
  * Encapsulation: Invitation keeps _status private. You can READ it
    (property) but you can only CHANGE it through apply_response(), which
    checks the rules. Nobody can set party_size = 50 by accident.
  * Abstraction: Event.respond() hides tokens, validation and the bus.
    The caller just says "this guest said yes".
  * Inheritance + Polymorphism: see planners.py and notifiers.py
    (one base class, many versions, used the same way).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from . import security
from .bus import EventBus, InvitationCreated, RsvpReceived


class EventKind(Enum):
    PARTY = "party"
    WEDDING = "wedding"
    BIRTHDAY = "birthday"
    MEETING = "meeting"
    OTHER = "other"


class RsvpStatus(Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    MAYBE = "maybe"


class Diet(Enum):
    # LESSON: Enum instead of free strings. "vegan", "Vegan", "wegan"
    # would be 3 different things; Diet.VEGAN is exactly one.
    STANDARD = "standard"
    VEGETARIAN = "vegetarian"
    VEGAN = "vegan"
    GLUTEN_FREE = "gluten_free"
    HALAL = "halal"
    KOSHER = "kosher"
    KIDS = "kids"


@dataclass(frozen=True)
class Guest:
    name: str
    email: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def __post_init__(self) -> None:
        # Validate the moment the object is born -> an invalid Guest
        # can never exist anywhere in the program.
        object.__setattr__(self, "name", security.validate_name(self.name))
        object.__setattr__(self, "email", security.validate_email(self.email))


class Invitation:
    MAX_PARTY_SIZE = 20

    def __init__(self, guest: Guest, max_party_size: int, token_hash: str) -> None:
        if not 1 <= max_party_size <= self.MAX_PARTY_SIZE:
            raise ValueError(f"max_party_size must be 1-{self.MAX_PARTY_SIZE}")
        self.id = uuid.uuid4().hex
        self.guest = guest
        self.max_party_size = max_party_size
        self._token_hash = token_hash
        self._status = RsvpStatus.PENDING
        self._party_size = 0
        self._diets: tuple[Diet, ...] = ()
        self._note = ""
        self._responded_at: datetime | None = None

    @classmethod
    def create(cls, guest: Guest, max_party_size: int = 1) -> tuple["Invitation", str]:
        """Factory method: returns the invitation AND the plain token.

        __init__ can't return two things, so a classmethod does it.
        The plain token is NOT stored on the object.
        """
        token = security.new_token()
        return cls(guest, max_party_size, security.hash_token(token)), token

    # --- read-only views (properties) ---
    @property
    def status(self) -> RsvpStatus:
        return self._status

    @property
    def party_size(self) -> int:
        return self._party_size

    @property
    def diets(self) -> tuple[Diet, ...]:
        return self._diets

    @property
    def note(self) -> str:
        return self._note

    def check_token(self, token: str) -> bool:
        return isinstance(token, str) and security.token_matches(token, self._token_hash)

    def apply_response(self, status: RsvpStatus, party_size: int,
                       diets: list[Diet], note: str) -> None:
        if not isinstance(status, RsvpStatus) or status is RsvpStatus.PENDING:
            raise ValueError("Answer must be accepted, declined or maybe")
        if status is RsvpStatus.DECLINED:
            party_size, diets = 0, []
        elif not 1 <= party_size <= self.max_party_size:
            raise ValueError(f"You can bring at most {self.max_party_size} people in total")
        if len(diets) > party_size or not all(isinstance(d, Diet) for d in diets):
            raise ValueError("Invalid diet list")
        self._status = status
        self._party_size = party_size
        self._diets = tuple(diets)
        self._note = security.clean_text(note)
        self._responded_at = datetime.now(timezone.utc)

    def __repr__(self) -> str:  # never print the token hash in logs
        return f"Invitation({self.guest.name!r}, {self._status.value}, {self._party_size})"


class Event:
    """Any occasion: party, wedding, meeting, restaurant event..."""

    # LESSON (security): the page design ("theme") is picked from a FIXED
    # list. If we let users type any template name, someone could try
    # theme="../../secret.txt" (path traversal) to read files from the server.
    THEMES = ("classic", "party", "wedding", "restaurant")

    def __init__(self, title: str, starts_at: datetime, venue: str,
                 kind: EventKind = EventKind.PARTY, bus: EventBus | None = None,
                 theme: str = "classic", description: str = "") -> None:
        if theme not in self.THEMES:
            raise ValueError(f"theme must be one of {self.THEMES}")
        self.id = uuid.uuid4().hex
        self.title = security.validate_name(title, max_len=150)
        self.venue = security.validate_name(venue, max_len=200)
        self.description = security.clean_text(description, max_len=1000)
        self.starts_at = starts_at
        self.kind = kind
        self.theme = theme
        self.bus = bus or EventBus()
        self._invitations: dict[str, Invitation] = {}

    def get_invitation(self, invitation_id: str, token: str) -> Invitation:
        """Return the invitation only if the token is right."""
        invitation = self._invitations.get(invitation_id)
        # SECURITY: same error for "no such invitation" and "wrong token",
        # so an attacker can't learn which invitation IDs exist.
        if invitation is None or not invitation.check_token(token):
            raise PermissionError("Invalid or expired invitation link")
        return invitation

    @property
    def invitations(self) -> tuple[Invitation, ...]:
        return tuple(self._invitations.values())  # a copy: outside code can't add/remove

    def invite(self, guest: Guest, max_party_size: int = 1) -> Invitation:
        if any(i.guest.email == guest.email for i in self._invitations.values()):
            raise ValueError(f"{guest.email} is already invited")
        invitation, token = Invitation.create(guest, max_party_size)
        self._invitations[invitation.id] = invitation
        self.bus.publish(InvitationCreated(event=self, invitation=invitation, token=token))
        return invitation

    def respond(self, invitation_id: str, token: str, status: RsvpStatus,
                party_size: int = 1, diets: list[Diet] | None = None, note: str = "") -> Invitation:
        invitation = self.get_invitation(invitation_id, token)
        previous = invitation.status
        invitation.apply_response(status, party_size, list(diets or []), note)
        self.bus.publish(RsvpReceived(event=self, invitation=invitation, previous_status=previous))
        return invitation

    def headcount(self) -> int:
        return sum(i.party_size for i in self._invitations.values()
                   if i.status is RsvpStatus.ACCEPTED)
