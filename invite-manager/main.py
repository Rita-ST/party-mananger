"""Demo: run with   python main.py

Shows the whole flow: create event -> invite -> guests answer ->
food and seating update by themselves (because they listen to the bus).
"""
from datetime import datetime

from invites import (ConsoleNotifier, Diet, Event, EventKind, FoodPlanner,
                     Guest, InvitationCreated, RsvpStatus, SeatingPlanner, Table)

event = Event("Ola's 30th Birthday", datetime(2027, 1, 16, 19, 0), "Example Hall",
              kind=EventKind.BIRTHDAY)

# --- wire up subscribers (each one is independent) ---
ConsoleNotifier("https://example.com/rsvp").attach(event.bus)
food = FoodPlanner().attach(event.bus)
seats = SeatingPlanner([Table("Table 1", 6), Table("Table 2", 4)]).attach(event.bus)

# In real life the token travels inside the email link. Here we catch it
# so we can pretend to be the guest clicking that link.
links: dict[str, tuple[str, str]] = {}
event.bus.subscribe(InvitationCreated,
                    lambda e: links.__setitem__(e.invitation.guest.email,
                                                (e.invitation.id, e.token)))

print("=== Sending invitations ===")
event.invite(Guest("Ania", "ania@example.com"), max_party_size=2)
event.invite(Guest("Tomek", "tomek@example.com"), max_party_size=4)
event.invite(Guest("Kasia", "kasia@example.com"))
event.invite(Guest("<script>alert(1)</script>", "evil@example.com"))  # see: escaped!

print("\n=== Guests answer ===")
event.respond(*links["ania@example.com"], RsvpStatus.ACCEPTED, 2, [Diet.VEGAN])
event.respond(*links["tomek@example.com"], RsvpStatus.ACCEPTED, 4, [Diet.STANDARD, Diet.KIDS, Diet.KIDS])
event.respond(*links["kasia@example.com"], RsvpStatus.MAYBE, 1, [Diet.GLUTEN_FREE], "Maybe late :)")

print("\n=== Someone tries a fake link ===")
try:
    event.respond(links["ania@example.com"][0], "guessed-token", RsvpStatus.DECLINED)
except PermissionError as err:
    print("Blocked:", err)

print(f"\nConfirmed people: {event.headcount()}")
print(food.report())
print(seats.report())
