"""Signing in with an email and password, and the sessions that follow.

Buyers and support staff sign in with an email and password and get a
session token. API keys (app/keys.py) stay for the test tools and admin
scripts: k6, Postman, the contract tests and the pentest suite act as
hundreds of users at once, which a password form can't do.

Passwords
  Hashed with Argon2id (the OWASP recommendation), salted per password, at a
  cost that makes each guess slow. A slow hash is right here and wrong for
  API keys: people choose guessable passwords, so a stolen hash must be
  expensive to test guesses against, while API keys are long and random.
  Rules follow NIST SP 800-63B: at least 12 characters, at most 128, not a
  commonly used password, and not the email address. No forced mix of
  character types: it makes passwords harder to remember, not to guess.

Sessions
  A session token is 32 random bytes. Only its SHA-256 is stored, so a copy
  of the database can't be used to act as anyone. A session ends at its
  expiry time, at sign-out, or when the password changes (which ends every
  other session too). The token travels in an Authorization: Bearer header,
  never a cookie, so there's no cross-site request forgery to defend against.

Not telling who has an account
  A wrong email and a wrong password get the same 401 and the same words.
  An unknown email still has a password hash checked (a fixed dummy), so
  the response takes about as long either way.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 12
MAX_LENGTH = 128  # long enough for any passphrase; stops multi-megabyte "passwords"

# Passwords seen most often in breaches, of 12 characters or more. A real
# deployment would check the full Pwned Passwords list (k-anonymity API).
COMMON = frozenset(
    {
        "123456789012",
        "1234567890123",
        "qwertyuiopas",
        "password1234",
        "password12345",
        "passwordpassword",
        "iloveyou1234",
        "qwerty123456",
        "123qweasdzxc",
        "1q2w3e4r5t6y",
        "abc123456789",
        "letmein12345",
        "welcome12345",
        "administrator",
        "changeme1234",
        "football1234",
        "baseball1234",
        "superman1234",
        "trustno11234",
        "aaaaaaaaaaaa",
        "111111111111",
        "000000000000",
        "zaq12wsxcde3",
        "1qaz2wsx3edc",
        "passw0rd1234",
    }
)

LOGIN_FAILED = "Email or password is incorrect"


@dataclass(frozen=True)
class Passwords:
    hasher: PasswordHasher
    dummy_hash: str

    @classmethod
    def make(cls, memory_kib: int, time_cost: int) -> Passwords:
        hasher = PasswordHasher(memory_cost=memory_kib, time_cost=time_cost, parallelism=1)
        return cls(hasher, hasher.hash(secrets.token_urlsafe(16)))

    def hash(self, password: str) -> str:
        return self.hasher.hash(password)

    def verify(self, stored: str | None, password: str) -> bool:
        """Check a password. With no stored hash, check a dummy anyway (same time)."""
        try:
            return self.hasher.verify(stored or self.dummy_hash, password) and stored is not None
        except (VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, stored: str) -> bool:
        """True when the hash was made with older, cheaper settings."""
        try:
            return self.hasher.check_needs_rehash(stored)
        except InvalidHashError:
            return True


def normalize_email(email: str) -> str:
    """Emails compare without case or surrounding spaces: A@B.test is a@b.test."""
    return email.strip().lower()


def password_problem(password: str, email: str) -> str | None:
    """Why this password can't be used, or None if it can."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters"
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters"
    if password.lower() in COMMON:
        return "That password is too common; choose another"
    if password.strip().lower() == normalize_email(email):
        return "Don't use your email address as your password"
    return None


def new_token() -> tuple[str, str]:
    """A session token and the hash stored for it."""
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
