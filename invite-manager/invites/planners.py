"""Planners react to RSVPs: food and seating.

LESSON (inheritance + polymorphism): Planner is an abstract base class.
It says "every planner MUST have on_rsvp() and report()".
FoodPlanner and SeatingPlanner fill those in differently.
Code that uses planners doesn't care which one it has:

    for p in planners:
        print(p.report())     # works for any Planner, even future ones

LESSON (design choice): on every RSVP we RECOMPUTE from all invitations
instead of doing "+1 / -1". If a guest changes yes -> no -> yes,
incremental counting gets messy and drifts. Recomputing is always right.
For a few hundred guests it is instant.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass, field

from .bus import EventBus, RsvpReceived
from .models import Diet, Event, Invitation, RsvpStatus


class Planner(ABC):
    def attach(self, bus: EventBus) -> "Planner":
        bus.subscribe(RsvpReceived, self.on_rsvp)
        return self

    @abstractmethod
    def on_rsvp(self, e: RsvpReceived) -> None: ...

    @abstractmethod
    def report(self) -> str: ...


class FoodPlanner(Planner):
    def __init__(self, buffer: float = 0.10, count_maybe: bool = True) -> None:
        self.buffer = buffer            # cook 10% extra
        self.count_maybe = count_maybe  # plan food for "maybe" guests too
        self.counts: Counter[Diet] = Counter()

    def on_rsvp(self, e: RsvpReceived) -> None:
        self.recalculate(e.event)

    def recalculate(self, event: Event) -> None:
        wanted = {RsvpStatus.ACCEPTED} | ({RsvpStatus.MAYBE} if self.count_maybe else set())
        counts: Counter[Diet] = Counter()
        for inv in event.invitations:
            if inv.status in wanted:
                counts.update(inv.diets)
                # people in the group without a stated diet -> standard
                counts[Diet.STANDARD] += inv.party_size - len(inv.diets)
        self.counts = +counts  # unary + drops zero entries

    def portions(self) -> dict[Diet, int]:
        return {d: math.ceil(n * (1 + self.buffer)) for d, n in self.counts.items()}

    def report(self) -> str:
        if not self.counts:
            return "Food: nobody confirmed yet"
        lines = [f"  {d.value:<12} {n:>3} people -> prepare {self.portions()[d]}"
                 for d, n in self.counts.most_common()]
        return "Food plan:\n" + "\n".join(lines)


@dataclass
class Table:
    name: str
    seats: int
    guests: list[Invitation] = field(default_factory=list)

    @property
    def free(self) -> int:
        return self.seats - sum(i.party_size for i in self.guests)


class SeatingPlanner(Planner):
    """Keeps each group (guest + their plus-ones) at the same table."""

    def __init__(self, tables: list[Table]) -> None:
        if not tables:
            raise ValueError("Need at least one table")
        self.tables = tables
        self.unseated: list[Invitation] = []

    def on_rsvp(self, e: RsvpReceived) -> None:
        self.recalculate(e.event)

    def recalculate(self, event: Event) -> None:
        for t in self.tables:
            t.guests.clear()
        self.unseated = []
        groups = [i for i in event.invitations if i.status is RsvpStatus.ACCEPTED]
        # Greedy: biggest groups first, each into the emptiest table.
        # Simple and good enough; "perfect" seating is a hard (NP) problem.
        for inv in sorted(groups, key=lambda i: i.party_size, reverse=True):
            best = max(self.tables, key=lambda t: t.free)
            if best.free >= inv.party_size:
                best.guests.append(inv)
            else:
                self.unseated.append(inv)

    def report(self) -> str:
        lines = [f"  {t.name}: {t.seats - t.free}/{t.seats} - "
                 + (", ".join(f"{i.guest.name} (+{i.party_size - 1})" if i.party_size > 1
                              else i.guest.name for i in t.guests) or "empty")
                 for t in self.tables]
        if self.unseated:
            lines.append("  NO SEAT: " + ", ".join(i.guest.name for i in self.unseated))
        return "Seating:\n" + "\n".join(lines)
