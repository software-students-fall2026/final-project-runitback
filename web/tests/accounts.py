"""Synthetic account adapter for tests and the loopback preview only."""

from threading import Lock
from uuid import uuid4
from werkzeug.security import check_password_hash, generate_password_hash

_HASH_METHOD = "scrypt:32768:8:3"


class MemoryAccounts:
    """Process-local account storage for tests only."""

    def __init__(self, *, fixture_ids=None) -> None:
        self._fixture_ids = fixture_ids or {}
        self._users: dict[str, tuple[str, str]] = {}
        self._lock = Lock()
        self._sessions = {}

    @property
    def hashes(self):
        """Return a snapshot for storage assertions."""
        return {name: row[1] for name, row in self._users.items()}

    def ready(self):
        """The synthetic service has no external dependencies."""
        return True

    def register(self, username: str, password: str) -> str | None:
        """Create an account without overwriting an existing username."""
        password_hash = generate_password_hash(password, method=_HASH_METHOD)
        with self._lock:
            if username in self._users:
                return None
            user_id = self._fixture_ids.get(username) or uuid4().hex
            self._users[username] = (user_id, password_hash)
            return user_id

    def authenticate(self, username: str, password: str) -> str | None:
        """Verify a password against its stored hash."""
        with self._lock:
            record = self._users.get(username)
        if record and check_password_hash(record[1], password):
            return record[0]
        return None

    def issue_session(self, user_id):
        """Issue a unique opaque reference."""
        token = uuid4().hex
        self._sessions[token] = user_id
        return token

    def valid_session(self, user_id, token):
        """Match this browser to its synthetic account."""
        return self._sessions.get(token) == user_id

    def revoke_session(self, token):
        """Invalidate the test session."""
        self._sessions.pop(token, None)
