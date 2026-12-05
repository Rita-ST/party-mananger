# Invitation Manager

Invitations for **any** event (party, wedding, birthday, meeting). Guests
reply with a secret link, and the app works out **food** (by diet) and
**seating** (groups stay together) on its own. **n8n** does the delivery
(email, SMS, WhatsApp...).

```
pip install -r requirements.txt
python main.py            # console demo
python run_web.py         # website demo -> open a printed link
python -m unittest -v     # all tests
```
Needs Python 3.10+.

## How it fits together

```
 Event.invite() ──publish──▶ InvitationCreated ──▶ Notifier (console / n8n)
 Event.respond() ─publish──▶ RsvpReceived ──┬──▶ FoodPlanner
                                            ├──▶ SeatingPlanner
                                            └──▶ Notifier (tell the host)
```

| File | What it does | Main lesson |
|---|---|---|
| `invites/models.py` | Guest, Invitation, Event | Encapsulation, validation |
| `invites/bus.py` | EventBus + domain events | Event-driven design |
| `invites/planners.py` | Food and seating | Inheritance, polymorphism |
| `invites/notifiers.py` | Console and n8n senders | Polymorphism, XSS, HMAC |
| `invites/security.py` | Tokens, validation, signing | Security basics |
| `web/app.py` | The website (FastAPI routes) | Web requests, security headers |
| `web/store.py` | Keeps events, finds invitations | Abstraction (swap for a DB later) |
| `web/ratelimit.py` | Slows down bots | Rate limiting |
| `web/templates/*.html` | Pages (Jinja2) | Template inheritance, auto-escaping |
| `web/static/style.css` | Look + 4 themes | CSS variables |
| `web/static/rsvp.js` | Form helpers in the browser | Browser events |
| `n8n/verify_signature.js` | Code node for n8n | Checking the signature on the n8n side |

---

# Lessons

## 1. OOP

**Encapsulation.** `Invitation._status` starts with `_`, which means "private,
don't touch". Outside code can *read* `invitation.status` (a `@property`),
but the only way to *change* it is `apply_response()`, and that method checks
the rules. Try `inv.status = ...` and you get an error (there's a test for this).

**Why:** if anyone could write `inv.party_size = 50`, the seating would break and
nobody would know why. Put the rules in one place, the object itself.

**Validate in the constructor.** `Guest.__post_init__` checks the name and email.
So an invalid `Guest` *cannot exist*, and no other code has to check again.

**Factory method.** `Invitation.create()` returns `(invitation, token)`.
`__init__` can't return two values, so we use a `@classmethod`.

**Abstract class + polymorphism.** `Planner` and `Notifier` are templates
(`ABC`). Each subclass fills in `on_rsvp()` / `report()` its own way.
`main.py` swaps `ConsoleNotifier` for `N8nWebhookNotifier` by changing one line.

> **Exercise 1:** write `BudgetPlanner(Planner)` that takes a price per diet
> (`{Diet.VEGAN: 45, ...}` in PLN) and reports the total cost.
> Attach it in `main.py`. You won't need to change any existing class.
> That's the open/closed principle: open to extension, closed to modification.

## 2. Event-driven programming

`Event.respond()` doesn't know that food or seating exist. It only
**publishes** `RsvpReceived`. Anything that **subscribed** reacts.

- Adding a feature means adding a subscriber. `respond()` never changes.
- If a subscriber breaks (say n8n is down), `EventBus` logs it and still
  runs the others. There's a test for this.
- n8n works the same way: a Webhook *trigger* is an event, and the nodes
  after it are subscribers.

> **Exercise 2:** make a subscriber that prints "⚠️ Table full!" when
> `SeatingPlanner.unseated` is not empty after an RSVP.
> Hint: subscribe *after* the SeatingPlanner, since order matters.

## 3. Security (what was added and why)

| Risk | Fix in code |
|---|---|
| Someone guesses another guest's RSVP link | `secrets.token_urlsafe(32)`, never `random` or 1,2,3 |
| The database leaks, so all links leak | Store only the **SHA-256 hash** of the token |
| Timing attack on the token compare | `hmac.compare_digest` |
| Attacker learns which IDs exist | Same error for a wrong ID and a wrong token |
| Weird or huge input | `validate_name`, `validate_email`, `clean_text` (length limits, control chars removed) |
| `<script>` in a name runs in the email or page (XSS) | `html.escape()` on everything a user typed |
| Fake requests to the public n8n webhook | **HMAC signature** + timestamp (stops replays) |
| Secret pushed to GitHub | Secrets only in `.env`, and `.env` is in `.gitignore` |
| Data sent in plain text | n8n notifier refuses `http://` (except localhost) |
| App hangs forever | `timeout=10` on HTTP calls |

**Known trade-off:** the token is in the link URL, so it can show up in
server logs. That's normal for invitation links. Later we can make links
expire after the event date.

> **Exercise 3:** add an `expires_at` to `Event`. `respond()` should refuse
> answers after the event starts. Write the test **first**, watch it fail,
> then make it pass.

## 4. Connecting n8n

1. In n8n: **Webhook** node (POST), then **Code** node (paste
   `n8n/verify_signature.js`), then **Switch** on `type`:
   - `invitation`: **Send Email** (to = `{{$json.to}}`, subject, HTML = `{{$json.html}}`)
   - `rsvp`: email/Telegram to the host, or **Google Sheets** append row
2. Set `N8N_WEBHOOK_SECRET` on **both** sides (same value) and
   `NODE_FUNCTION_ALLOW_BUILTIN=crypto` on n8n.
3. In Python:
   ```python
   import os
   from invites import N8nWebhookNotifier
   N8nWebhookNotifier(os.environ["RSVP_BASE_URL"], os.environ["N8N_WEBHOOK_URL"]).attach(event.bus)
   ```

## 5. Step 1: the RSVP website

**Many languages, one app.** Python runs on the server and does the logic and
checks. HTML is the page structure, CSS is the look, and JavaScript adds small
helpers in the browser. n8n delivers emails.

**What happens when a guest clicks their link:**
1. Browser: `GET /rsvp/<id>?token=...`
2. `app.py` finds the event, checks the token, and fills `rsvp.html` with data
3. Guest answers and the browser sends `POST /rsvp/<id>`
4. Server checks everything **again**, then calls `event.respond()`, and the
   bus updates food, seating and n8n
5. Server answers with a **redirect** back to the page (Post/Redirect/Get), so F5
   doesn't send the form twice

**Themes / templates.** `Event(theme="restaurant")` picks one of
`classic, party, wedding, restaurant`. A theme is just a CSS class with
6 variables. Only names from a fixed list are allowed, to block path traversal.

**Security added in step 1:**
| Risk | Fix |
|---|---|
| XSS through guest names or notes | Jinja2 auto-escapes `{{ }}` + strict Content-Security-Policy |
| Token leaks to other sites through the Referer header | `Referrer-Policy: no-referrer` |
| Token ends up in server logs | `access_log=False` in `run_web.py` |
| Personal data saved in browser/proxy cache | `Cache-Control: no-store` |
| Our page put in an invisible iframe (clickjacking) | `X-Frame-Options: DENY` |
| Bots hammering the server | `RateLimiter`: 30 requests/min per IP, then HTTP 429 |
| Faked form (JS turned off) | Server validates everything again |
| Private pages showing up on Google | `<meta name="robots" content="noindex">` |

**Why no CSRF token?** CSRF means a bad site makes *your* browser send a
form while you're logged in. Our form already needs the secret RSVP token,
which the bad site doesn't have, so the attack doesn't work. The **host
dashboard** (step 4) uses login cookies, and *there* we will need CSRF tokens.

> **Exercise 4:** add a 5th theme, `corporate` (grey and blue, plain font).
> You only need to touch `Event.THEMES`, `style.css` and the headline in `rsvp.html`.
>
> **Exercise 5:** add a "Phone (optional)" field to the RSVP form.
> Follow the data: HTML, then `app.py`, then `Invitation.apply_response`, then a test.
> Validate it in `security.py`.

## Roadmap (next lessons)

- [x] **Step 1: RSVP website** with themes
- [ ] **Save to a database (SQLite):** right now everything is lost when the
      program stops. Security topic: SQL injection (parameterized queries).
- [ ] Reminders for guests who haven't answered (n8n Schedule trigger)
- [ ] Polish/English invitations
