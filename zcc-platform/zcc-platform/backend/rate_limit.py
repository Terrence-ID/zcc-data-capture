"""
Simple in-memory rate limiter.
For production use Redis-backed limits (flask-limiter + redis).
"""
import time
from collections import defaultdict, deque
from threading import Lock


class RateLimiter:
    def __init__(self):
        self._buckets = defaultdict(deque)
        self._lock = Lock()

    def check(self, key, max_per_minute):
        """
        Check if key is under the rate limit.
        Returns (allowed, retry_after_seconds).
        """
        now = time.time()
        window = 60.0
        cutoff = now - window

        with self._lock:
            bucket = self._buckets[key]
            # Drop timestamps older than window
            while bucket and bucket[0] < cutoff:
                bucket.popleft()

            if len(bucket) >= max_per_minute:
                retry_after = int(window - (now - bucket[0])) + 1
                return False, retry_after

            bucket.append(now)
            return True, 0

    def cleanup(self):
        """Remove empty buckets. Call periodically."""
        with self._lock:
            empty = [k for k, v in self._buckets.items() if not v]
            for k in empty:
                del self._buckets[k]


# Global singleton
limiter = RateLimiter()
