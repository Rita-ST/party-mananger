"""Start the website with demo data:   python run_web.py

Then open one of the printed links in your browser.
(In GitHub Codespaces, a "port 8000" pop-up appears: click "Open in Browser",
then add the /rsvp/... part of the link to the address.)
"""
import os
from datetime import datetime

import uvicorn

from invites import (Event, EventKind, FoodPlanner, Guest, InvitationCreated,
                     RsvpReceived, SeatingPlanner, Table)
from invites.notifiers import rsvp_link
from web.app import create_app
from web.store import EventStore

BASE_URL = os.environ.get("RSVP_BASE_URL", "http://127.0.0.1:8000/rsvp")

store = EventStore()


def demo_event(title, venue, kind, theme, description, guests, tables):
    event = store.add(Event(title, datetime(2027, 1, 16, 19, 0), venue,
                            kind=kind, theme=theme, description=description))
    food = FoodPlanner().attach(event.bus)
    seats = SeatingPlanner(tables).attach(event.bus)

    # Print each link (this is where n8n would send an email instead)
    event.bus.subscribe(InvitationCreated, lambda e: print(
        f"  {e.invitation.guest.name:<8} {rsvp_link(BASE_URL, e)}"))
    # After every answer, show the host what changed
    event.bus.subscribe(RsvpReceived, lambda e: print(
        f"\n[{e.event.title}] {e.invitation.guest.name} -> {e.invitation.status.value}\n"
        f"{food.report()}\n{seats.report()}\n"))

    print(f"\n{title}  (theme: {theme})")
    for name, email, size in guests:
        event.invite(Guest(name, email), max_party_size=size)


demo_event("Ola's 30th Birthday", "Example Hall", EventKind.BIRTHDAY, "party",
           "Burgers, music and cake. Bring good vibes!",
           [("Ania", "ania@example.com", 2), ("Tomek", "tomek@example.com", 4)],
           [Table("Table 1", 6), Table("Table 2", 4)])

demo_event("Wine & Pierogi Evening", "Bistro Example", EventKind.OTHER, "restaurant",
           "A 4-course tasting menu. Tell us about special diets so the kitchen can prepare.",
           [("Kasia", "kasia@example.com", 2)],
           [Table("Window", 4), Table("Bar", 6)])

app = create_app(store)

if __name__ == "__main__":
    # access_log=False: the default log prints every URL, and our URLs
    # contain secret tokens. Logs get shared, copied, and leaked.
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=8000, access_log=False)
