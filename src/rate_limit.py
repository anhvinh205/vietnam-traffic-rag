import collections
import math
import threading
import time


class RateLimiter:
    """Per-process sliding window. Expire inactive clients in last-access order."""

    def __init__(self, per_minute, clock=time.monotonic, max_clients=10000):
        self.per_minute, self.clock, self.max_clients = per_minute, clock, max_clients
        self._hits = collections.OrderedDict()
        self._lock = threading.Lock()

    def check(self, key):
        if self.per_minute <= 0:
            return True, 0
        with self._lock:
            now = self.clock()
            while self._hits and now - next(iter(self._hits.values()))[-1] >= 60:
                self._hits.popitem(last=False)
            q = self._hits.get(key)
            if q is None:
                if len(self._hits) >= self.max_clients:
                    oldest = next(iter(self._hits.values()))[-1]
                    return False, max(1, math.ceil(oldest + 60 - now))
                q = self._hits[key] = collections.deque()
            while q and now - q[0] >= 60:
                q.popleft()
            if len(q) >= self.per_minute:
                return False, max(1, math.ceil(q[0] + 60 - now))
            q.append(now)
            self._hits.move_to_end(key)
            return True, 0
