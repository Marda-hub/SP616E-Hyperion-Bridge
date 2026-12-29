"""Thread-safe in-memory ring-buffer diagnostic logging with rate limiting."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime

MAX_LOG_MESSAGE_LEN: int = 512


@dataclass(frozen=True)
class LogEntry:
    """Single immutable diagnostic log entry."""

    timestamp: str
    level: str
    message: str

    def format_line(self) -> str:
        """Render entry in monospace diagnostic log format."""
        return f"[{self.timestamp}] {self.level:<5} {self.message}"


class RingLogStore:
    """In-memory thread-safe ring buffer holding up to `maxlen` log entries.

    Never writes diagnostic output to disk.
    """

    def __init__(self, maxlen: int = 200) -> None:
        if maxlen < 1:
            raise ValueError("maxlen must be >= 1")
        self._entries: deque[LogEntry] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._rate_limits: dict[str, float] = {}
        self._version: int = 0

    @property
    def version(self) -> int:
        """Monotonic counter incremented on every append or clear."""
        with self._lock:
            return self._version

    def log(
        self,
        level: str,
        message: str,
        rate_limit_key: str | None = None,
        min_interval_sec: float = 5.0,
    ) -> bool:
        """Append a log entry if not suppressed by rate limiting.

        Returns True if the entry was recorded, False if suppressed.
        """
        normalized_level = level.strip().upper()[:5] or "INFO"
        clean_message = " ".join(str(message).splitlines()).strip()
        if len(clean_message) > MAX_LOG_MESSAGE_LEN:
            clean_message = clean_message[: MAX_LOG_MESSAGE_LEN - 3] + "..."
        now_mono = time.monotonic()

        with self._lock:
            if rate_limit_key is not None:
                last_seen = self._rate_limits.get(rate_limit_key)
                if last_seen is not None and (now_mono - last_seen) < min_interval_sec:
                    return False
                self._rate_limits[rate_limit_key] = now_mono

            stamp = datetime.now().strftime("%H:%M:%S")
            self._entries.append(
                LogEntry(timestamp=stamp, level=normalized_level, message=clean_message)
            )
            self._version += 1
            return True

    def info(
        self,
        message: str,
        rate_limit_key: str | None = None,
        min_interval_sec: float = 5.0,
    ) -> bool:
        """Log an informational message."""
        return self.log("INFO", message, rate_limit_key, min_interval_sec)

    def warning(
        self,
        message: str,
        rate_limit_key: str | None = None,
        min_interval_sec: float = 5.0,
    ) -> bool:
        """Log a warning message."""
        return self.log("WARN", message, rate_limit_key, min_interval_sec)

    def error(
        self,
        message: str,
        rate_limit_key: str | None = None,
        min_interval_sec: float = 5.0,
    ) -> bool:
        """Log an error message."""
        return self.log("ERROR", message, rate_limit_key, min_interval_sec)

    def get_entries(self) -> list[LogEntry]:
        """Return a snapshot list of all currently retained log entries."""
        with self._lock:
            return list(self._entries)

    def format_all(self) -> str:
        """Return all retained log entries joined by newlines."""
        entries = self.get_entries()
        return "\n".join(entry.format_line() for entry in entries)

    def clear(self) -> None:
        """Clear all retained log entries and rate-limit state."""
        with self._lock:
            self._entries.clear()
            self._rate_limits.clear()
            self._version += 1
