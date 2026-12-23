"""
Optional password protection for the API and web UI (docs/specs/api-authentication.md).

One shared password, no accounts. A signed-in browser holds a signed, expiring session token;
nothing about sessions is stored on the server.
"""

import hashlib
import hmac
import os
import secrets
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60

#: Sign-in attempts are limited for everyone together rather than per address: behind a reverse
#: proxy every client can share one address, and a forwarded address can be forged.
MAX_FAILED_SIGN_INS = 10
FAILED_SIGN_IN_WINDOW_SECONDS = 60

SESSION_KEY_FILE = "session.key"


class TooManyAttemptsError(Exception):
    def __init__(self, retry_after_seconds: int):
        super().__init__("Too many failed sign-in attempts")
        self.retry_after_seconds = retry_after_seconds


class AuthService:
    """
    `password` empty means authentication is off and every request is allowed.
    """

    def __init__(
        self,
        password: str,
        state_dir: Path,
        *,
        clock: Callable[[], float] = time.time,
    ):
        self.required = bool(password)
        self._clock = clock
        self._failures: deque[float] = deque()

        if self.required:
            self._password_digest = _digest(password)
            # Mixing in the password signs everyone out when it changes.
            self._signing_key = hmac.digest(
                _load_or_create_key(state_dir / SESSION_KEY_FILE),
                self._password_digest,
                "sha256",
            )

    def sign_in(self, password: str) -> str | None:
        """
        Return a new session token, or None if the password is wrong.

        Raises :class:`TooManyAttemptsError` without checking the password while attempts are
        limited, so guessing stays slow even if one of the guesses is right.
        """
        now = self._clock()

        while self._failures and self._failures[0] <= (
            now - FAILED_SIGN_IN_WINDOW_SECONDS
        ):
            self._failures.popleft()

        if len(self._failures) >= MAX_FAILED_SIGN_INS:
            wait = self._failures[0] + FAILED_SIGN_IN_WINDOW_SECONDS - now
            raise TooManyAttemptsError(max(1, round(wait)))

        if not hmac.compare_digest(_digest(password), self._password_digest):
            self._failures.append(now)
            return None

        expires = str(int(now) + SESSION_LIFETIME_SECONDS)
        return f"{expires}.{self._sign(expires)}"

    def is_valid_session(self, token: str | None) -> bool:
        if not self.required:
            return True

        expires, _, signature = (token or "").partition(".")

        # Checking the signature first means `expires` is known to be ours, and so an integer.
        return (
            hmac.compare_digest(signature.encode(), self._sign(expires).encode())
            and int(expires) > self._clock()
        )

    def _sign(self, expires: str) -> str:
        return hmac.new(self._signing_key, expires.encode(), hashlib.sha256).hexdigest()


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def _load_or_create_key(path: Path) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)

    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = path.read_bytes()
        if len(key) < 32:
            raise ValueError(
                f"{path} is damaged. Delete it to create a new one, which signs everyone out."
            ) from None
        return key

    key = secrets.token_bytes(32)
    with os.fdopen(descriptor, "wb") as file:
        file.write(key)
    return key
