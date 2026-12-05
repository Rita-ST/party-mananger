"""Security helpers.

LESSON (security): keep all security logic in ONE place. If a check is
copy-pasted in five files, one copy will eventually be wrong.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time

# ---------------------------------------------------------------------------
# 1. RSVP tokens
# ---------------------------------------------------------------------------
# Each invitation gets a secret link token. Anyone with the link can answer,
# so the token must be impossible to guess.
#   BAD:  token = str(guest_number)        -> attacker tries 1, 2, 3...
#   BAD:  random.randint(...)              -> `random` is predictable
#   GOOD: secrets.token_urlsafe(32)        -> 256 bits from the OS


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """We store only the HASH of the token, like a password.

    If someone steals our database, they still cannot answer for guests.
    SHA-256 is fine here (no bcrypt needed) because the token is already
    long and random - it can't be brute-forced like a short password.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def token_matches(token: str, stored_hash: str) -> bool:
    # compare_digest takes the same time whether the first or last character
    # is wrong. A normal `==` stops early, which can leak information
    # (a "timing attack").
    return hmac.compare_digest(hash_token(token), stored_hash)


# ---------------------------------------------------------------------------
# 2. Input validation
# ---------------------------------------------------------------------------
# Rule: NEVER trust input. Names, emails and notes come from guests (or from
# n8n forms), so check them at the edge, before they enter our objects.

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def validate_name(name: str, max_len: int = 100) -> str:
    if not isinstance(name, str):
        raise ValueError("Name must be text")
    name = _CONTROL_CHARS.sub("", name).strip()
    if not 1 <= len(name) <= max_len:
        raise ValueError(f"Name must be 1-{max_len} characters")
    return name


def validate_email(email: str) -> str:
    if not isinstance(email, str):
        raise ValueError("Email must be text")
    email = email.strip().lower()
    if len(email) > 254 or not _EMAIL_RE.match(email):
        raise ValueError("Invalid email address")
    return email


def clean_text(text: str, max_len: int = 500) -> str:
    """For free text like 'notes'. Keeps newlines, removes invisible junk."""
    if not isinstance(text, str):
        raise ValueError("Text expected")
    text = _CONTROL_CHARS.sub("", text).strip()
    if len(text) > max_len:
        raise ValueError(f"Text too long (max {max_len})")
    return text


# ---------------------------------------------------------------------------
# 3. Signing messages to n8n (HMAC)
# ---------------------------------------------------------------------------
# An n8n webhook URL is public. Anyone who finds it could send fake data.
# Fix: both sides share a secret. We send   signature = HMAC(secret, data).
# n8n recomputes it; if it differs, the request is fake or was changed.
# The timestamp stops "replay": re-sending an old, valid request later.


def sign(body: bytes, secret: bytes, timestamp: int | None = None) -> tuple[int, str]:
    ts = int(time.time()) if timestamp is None else timestamp
    msg = f"{ts}.".encode() + body
    return ts, hmac.new(secret, msg, hashlib.sha256).hexdigest()


def verify(body: bytes, secret: bytes, timestamp: int, signature: str,
           max_age_seconds: int = 300) -> bool:
    if abs(time.time() - timestamp) > max_age_seconds:
        return False
    _, expected = sign(body, secret, timestamp)
    return hmac.compare_digest(expected, signature)


def get_secret(env_name: str) -> bytes:
    """Secrets come from environment variables, NEVER from code.

    If a secret is in a .py file it ends up on GitHub, and bots scan
    GitHub for secrets within minutes.
    """
    value = os.environ.get(env_name)
    if not value or len(value) < 32:
        raise RuntimeError(
            f"Set {env_name} (at least 32 chars). "
            'Generate one: python -c "import secrets; print(secrets.token_hex(32))"'
        )
    return value.encode()
