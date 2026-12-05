"""Tests for the website. They act like a browser, no server needed.

Run:  python -m unittest -v
"""
import re
import unittest
from datetime import datetime

from fastapi.testclient import TestClient

from invites import Diet, Event, Guest, InvitationCreated, RsvpStatus
from web.app import create_app
from web.ratelimit import RateLimiter
from web.store import EventStore


def setup(limit=1000):
    store = EventStore()
    event = store.add(Event("Party", datetime(2027, 1, 1, 18), "Hall", theme="party"))
    links = {}
    event.bus.subscribe(InvitationCreated, lambda e: links.__setitem__(
        e.invitation.guest.email, (e.invitation.id, e.token)))
    event.invite(Guest("<b>Ana</b>", "ana@x.com"), max_party_size=3)
    client = TestClient(create_app(store, RateLimiter(limit, 60)))
    return client, event, links["ana@x.com"]


class RsvpPageTests(unittest.TestCase):
    def test_valid_link_shows_page_with_theme(self):
        client, _, (inv_id, token) = setup()
        r = client.get(f"/rsvp/{inv_id}", params={"token": token})
        self.assertEqual(r.status_code, 200)
        self.assertIn("theme-party", r.text)

    def test_wrong_token_and_wrong_id_look_the_same(self):
        client, _, (inv_id, token) = setup()
        a = client.get(f"/rsvp/{inv_id}", params={"token": "nope"})
        b = client.get("/rsvp/doesnotexist", params={"token": token})
        self.assertEqual(a.status_code, 404)
        self.assertEqual(b.status_code, 404)
        self.assertEqual(a.text, b.text)

    def test_name_is_escaped(self):
        client, _, (inv_id, token) = setup()
        r = client.get(f"/rsvp/{inv_id}", params={"token": token})
        self.assertNotIn("<b>Ana</b>", r.text)
        self.assertIn("&lt;b&gt;Ana&lt;/b&gt;", r.text)

    def test_security_headers(self):
        client, _, (inv_id, token) = setup()
        r = client.get(f"/rsvp/{inv_id}", params={"token": token})
        self.assertEqual(r.headers["referrer-policy"], "no-referrer")
        self.assertIn("default-src 'self'", r.headers["content-security-policy"])
        self.assertEqual(r.headers["cache-control"], "no-store")


class RsvpSubmitTests(unittest.TestCase):
    def test_accept_with_diets_then_redirect(self):
        client, event, (inv_id, token) = setup()
        r = client.post(f"/rsvp/{inv_id}", data={
            "token": token, "status": "accepted", "party_size": "3",
            "diet_vegan": "1", "diet_kids": "1", "note": "See you!"},
            follow_redirects=False)
        self.assertEqual(r.status_code, 303)              # Post/Redirect/Get
        inv = event.invitations[0]
        self.assertEqual(inv.status, RsvpStatus.ACCEPTED)
        self.assertEqual(sorted(d.value for d in inv.diets), ["kids", "vegan"])
        page = client.get(r.headers["location"])
        self.assertIn("answer was saved", page.text)

    def test_server_rejects_what_js_would_block(self):
        client, event, (inv_id, token) = setup()
        r = client.post(f"/rsvp/{inv_id}", data={
            "token": token, "status": "accepted", "party_size": "1", "diet_vegan": "3"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(event.invitations[0].status, RsvpStatus.PENDING)

    def test_too_many_people_rejected(self):
        client, _, (inv_id, token) = setup()
        r = client.post(f"/rsvp/{inv_id}", data={
            "token": token, "status": "accepted", "party_size": "9"})
        self.assertEqual(r.status_code, 400)

    def test_post_without_token_blocked(self):
        client, event, (inv_id, _) = setup()
        r = client.post(f"/rsvp/{inv_id}", data={"status": "declined"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(event.invitations[0].status, RsvpStatus.PENDING)

    def test_rate_limit(self):
        client, _, (inv_id, token) = setup(limit=3)
        codes = [client.get(f"/rsvp/{inv_id}", params={"token": token}).status_code
                 for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])


class ThemeTests(unittest.TestCase):
    def test_unknown_theme_refused(self):
        with self.assertRaises(ValueError):
            Event("X", datetime(2027, 1, 1), "Y", theme="../../etc/passwd")


if __name__ == "__main__":
    unittest.main()
