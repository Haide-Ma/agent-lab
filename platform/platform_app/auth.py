"""Access-token authentication for shared-LAN / reverse-proxy use.

This is intentionally a small, dependency-free shared-token gate. It protects
the whole workbench from casual access on a trusted LAN. It is **not** an
account system, SSO, MFA, or an internet-facing security boundary. External
access must go through a company VPN or an HTTPS reverse proxy managed by IT.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from typing import Callable


SESSION_COOKIE = "design_platform_session"
TOKEN_MIN_LENGTH = 8
MAX_ACTIVE_SESSIONS = 128


def normalize_token(value: object) -> str:
    """Make human-entered tokens tolerant of case, spaces and hyphens."""
    return "".join(ch for ch in str(value or "").strip().upper() if ch.isalnum())


def generate_token() -> str:
    """Return a 64-bit random token in an easy-to-read four-group format."""
    raw = secrets.token_hex(8).upper()
    return "-".join(raw[index:index + 4] for index in range(0, len(raw), 4))


class AuthManager:
    """Verify the shared token and keep revocable, signed session cookies.

    Sessions live in memory only: restarting the service signs everybody out.
    Logging out revokes that session; rotating the token revokes all sessions.
    """

    def __init__(
        self,
        token: str,
        *,
        ttl_seconds: int = 8 * 60 * 60,
        max_login_failures: int = 8,
        login_window_seconds: float = 60.0,
        clock: Callable[[], float] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        normalized = normalize_token(token)
        if len(normalized) < TOKEN_MIN_LENGTH:
            raise ValueError("访问口令至少需要 8 个有效字符。")
        self._token = normalized
        self._session_secret = secrets.token_bytes(32)
        self._ttl_seconds = max(60, int(ttl_seconds))
        self._max_login_failures = max(1, int(max_login_failures))
        self._login_window_seconds = max(1.0, float(login_window_seconds))
        self._clock = clock or time.time
        self._monotonic = monotonic or time.monotonic
        self._lock = threading.RLock()
        self._sessions: dict[str, float] = {}
        self._failures: deque[float] = deque()

    @property
    def ttl_seconds(self) -> int:
        return self._ttl_seconds

    def verify_token(self, candidate: object) -> bool:
        actual = normalize_token(candidate)
        with self._lock:
            expected = self._token
        return hmac.compare_digest(actual.encode("utf-8"), expected.encode("utf-8"))

    def login_retry_after(self) -> float:
        """Seconds until another attempt is allowed; 0 means allowed now."""
        now = self._monotonic()
        with self._lock:
            self._prune_failures(now)
            if len(self._failures) < self._max_login_failures:
                return 0.0
            return max(0.0, self._login_window_seconds - (now - self._failures[0]))

    def record_login_failure(self) -> None:
        now = self._monotonic()
        with self._lock:
            self._prune_failures(now)
            self._failures.append(now)

    def record_login_success(self) -> None:
        with self._lock:
            self._failures.clear()

    def issue_session(self) -> str:
        sid = secrets.token_urlsafe(32)
        expires_at = self._clock() + self._ttl_seconds
        with self._lock:
            self._prune_sessions()
            if len(self._sessions) >= MAX_ACTIVE_SESSIONS:
                oldest = min(self._sessions, key=self._sessions.get)
                del self._sessions[oldest]
            self._sessions[sid] = expires_at
        return f"{sid}.{self._signature(sid)}"

    def verify_session(self, value: str | None) -> bool:
        sid = self._signed_sid(value)
        if sid is None:
            return False
        now = self._clock()
        with self._lock:
            expires_at = self._sessions.get(sid)
            if expires_at is None:
                return False
            if expires_at <= now:
                self._sessions.pop(sid, None)
                return False
        return True

    def revoke_session(self, value: str | None) -> None:
        sid = self._signed_sid(value)
        if sid is None:
            return
        with self._lock:
            self._sessions.pop(sid, None)

    def rotate_token(self) -> str:
        """Create a new token and sign out every existing session."""
        token = generate_token()
        with self._lock:
            self._token = normalize_token(token)
            self._sessions.clear()
            self._failures.clear()
        return token

    def _signature(self, sid: str) -> str:
        return hmac.new(
            self._session_secret, sid.encode("ascii"), hashlib.sha256
        ).hexdigest()

    def _signed_sid(self, value: str | None) -> str | None:
        if not value or len(value) > 512:
            return None
        parts = value.split(".", 1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            return None
        sid, signature = parts
        try:
            sid.encode("ascii")
            signature.encode("ascii")
        except UnicodeEncodeError:
            return None
        if not hmac.compare_digest(signature, self._signature(sid)):
            return None
        return sid

    def _prune_sessions(self) -> None:
        now = self._clock()
        expired = [sid for sid, expires_at in self._sessions.items() if expires_at <= now]
        for sid in expired:
            self._sessions.pop(sid, None)

    def _prune_failures(self, now: float) -> None:
        while self._failures and now - self._failures[0] >= self._login_window_seconds:
            self._failures.popleft()


__all__ = [
    "AuthManager",
    "SESSION_COOKIE",
    "TOKEN_MIN_LENGTH",
    "generate_token",
    "normalize_token",
]
