"""Run all tests:   python -m unittest -v

LESSON: tests prove the rules (especially SECURITY rules) still hold
after you change code. Write a test for every bug you fix.
"""
import os
import unittest
from datetime import datetime
from unittest import mock

from invites import (Diet, Event, FoodPlanner, Guest, InvitationCreated,
                     N8nWebhookNotifier, RsvpReceived, RsvpStatus,
                     SeatingPlanner, Table)
from invites import security
from invites.notifiers import invitation_html


def make_event():
    event = Event("Test", datetime(2027, 1, 1, 18), "Hall")
    links = {}
    event.bus.subscribe(InvitationCreated,
                        lambda e: links.__setitem__(e.invitation.guest.email,
                                                    (e.invitation.id, e.token)))
    return event, links


class GuestTests(unittest.TestCase):
    def test_email_normalised(self):
        self.assertEqual(Guest("A", "  Ana@Example.COM ").email, "ana@example.com")

    def test_bad_input_rejected(self):
        for name, email in [("", "a@b.co"), ("A" * 101, "a@b.co"), ("A", "not-an-email")]:
            with self.assertRaises(ValueError):
                Guest(name, email)


class RsvpTests(unittest.TestCase):
    def setUp(self):
        self.event, self.links = make_event()
        self.event.invite(Guest("Ana", "ana@x.com"), max_party_size=3)

    def test_accept(self):
        inv = self.event.respond(*self.links["ana@x.com"], RsvpStatus.ACCEPTED, 3)
        self.assertEqual(inv.status, RsvpStatus.ACCEPTED)
        self.assertEqual(self.event.headcount(), 3)

    def test_wrong_token_blocked(self):
        inv_id, _ = self.links["ana@x.com"]
        with self.assertRaises(PermissionError):
            self.event.respond(inv_id, "wrong", RsvpStatus.ACCEPTED)

    def test_unknown_id_same_error(self):
        _, token = self.links["ana@x.com"]
        with self.assertRaises(PermissionError):
            self.event.respond("nope", token, RsvpStatus.ACCEPTED)

    def test_too_many_people(self):
        with self.assertRaises(ValueError):
            self.event.respond(*self.links["ana@x.com"], RsvpStatus.ACCEPTED, 4)

    def test_cannot_change_status_directly(self):
        inv = self.event.invitations[0]
        with self.assertRaises(AttributeError):
            inv.status = RsvpStatus.ACCEPTED  # read-only property

    def test_token_not_stored_in_plain(self):
        inv = self.event.invitations[0]
        _, token = self.links["ana@x.com"]
        self.assertNotIn(token, str(vars(inv)))

    def test_duplicate_invite(self):
        with self.assertRaises(ValueError):
            self.event.invite(Guest("Ana 2", "ANA@x.com"))


class PlannerTests(unittest.TestCase):
    def test_food_and_seating_follow_changes(self):
        event, links = make_event()
        food = FoodPlanner(buffer=0).attach(event.bus)
        seats = SeatingPlanner([Table("T1", 4)]).attach(event.bus)
        event.invite(Guest("A", "a@x.com"), 3)
        event.invite(Guest("B", "b@x.com"), 2)
        event.respond(*links["a@x.com"], RsvpStatus.ACCEPTED, 3, [Diet.VEGAN])
        event.respond(*links["b@x.com"], RsvpStatus.ACCEPTED, 2)
        self.assertEqual(food.counts[Diet.VEGAN], 1)
        self.assertEqual(food.counts[Diet.STANDARD], 4)
        self.assertEqual([i.guest.name for i in seats.unseated], ["B"])  # table full
        event.respond(*links["a@x.com"], RsvpStatus.DECLINED)  # changes mind
        self.assertEqual(food.counts[Diet.VEGAN], 0)
        self.assertEqual(seats.unseated, [])


class BusTests(unittest.TestCase):
    def test_broken_handler_does_not_stop_others(self):
        event, links = make_event()
        calls = []
        event.bus.subscribe(RsvpReceived, lambda e: 1 / 0)
        event.bus.subscribe(RsvpReceived, lambda e: calls.append(e))
        event.invite(Guest("A", "a@x.com"))
        with self.assertLogs("invites.bus", "ERROR"):
            event.respond(*links["a@x.com"], RsvpStatus.ACCEPTED, 1)
        self.assertEqual(len(calls), 1)


class SecurityTests(unittest.TestCase):
    def test_html_escaped(self):
        event, _ = make_event()
        seen = []
        event.bus.subscribe(InvitationCreated, seen.append)
        event.invite(Guest("<script>x</script>", "e@x.com"))
        html = invitation_html(seen[0], "https://x/rsvp")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_signature(self):
        secret = b"s" * 32
        ts, sig = security.sign(b'{"a":1}', secret)
        self.assertTrue(security.verify(b'{"a":1}', secret, ts, sig))
        self.assertFalse(security.verify(b'{"a":2}', secret, ts, sig))  # changed body
        self.assertFalse(security.verify(b'{"a":1}', secret, ts - 3600, security.sign(b'{"a":1}', secret, ts - 3600)[1]))  # too old

    def test_n8n_needs_https_and_secret(self):
        with mock.patch.dict(os.environ, {"N8N_WEBHOOK_SECRET": "x" * 40}):
            with self.assertRaises(ValueError):
                N8nWebhookNotifier("https://x/rsvp", "http://n8n.example.com/webhook/abc")
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                N8nWebhookNotifier("https://x/rsvp", "https://n8n.example.com/webhook/abc")


if __name__ == "__main__":
    unittest.main()
