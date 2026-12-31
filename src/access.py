"""The access code and the limits that keep the OpenAI bill small."""

import hmac
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime

MAX_TRIES = 5
MAX_QUESTION_CHARS = 500


def code_matches(given: str, expected: str) -> bool:
    """Compare in constant time. With no code set, nothing unlocks the app."""
    if not expected:
        return False
    return hmac.compare_digest(given.strip().encode(), expected.encode())


class DailyLimit:
    """Counts typed questions from everyone, starting again at midnight UTC."""

    def __init__(self, limit: int, today: Callable[[], date] = lambda: datetime.now(UTC).date()):
        self.limit = limit
        self._today = today
        self._day = today()
        self._used = 0
        self._lock = threading.Lock()

    def take(self) -> bool:
        """Use one question. False means none are left today."""
        with self._lock:
            if self._today() != self._day:
                self._day, self._used = self._today(), 0
            if self._used >= self.limit:
                return False
            self._used += 1
            return True
