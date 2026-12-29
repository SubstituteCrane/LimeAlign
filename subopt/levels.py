"""Shared microphone level indicator: the sound card puts the level here every ~50 ms, the window draws it."""
from __future__ import annotations

import collections
import threading
import time


class Meter:
    def __init__(self, seconds=15, rate=20):
        self.buf = collections.deque(maxlen=seconds * rate)
        self.lock = threading.Lock()
        self.active_until = 0.0

    def push(self, db, t=None):
        with self.lock:
            self.buf.append((t if t is not None else time.time(), float(db)))
            self.active_until = time.time() + 1.0

    def snapshot(self):
        with self.lock:
            return list(self.buf)


METER = Meter()
