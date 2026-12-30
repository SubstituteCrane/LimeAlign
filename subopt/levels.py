"""Shared microphone level indicator: the sound card puts the level here every ~50 ms, the window draws it."""
from __future__ import annotations

import collections
import threading
import time

import numpy as np

SPAN = 15.0          # seconds that are kept


class Meter:
    def __init__(self, seconds=SPAN, rate=25):
        self.buf = collections.deque(maxlen=int(seconds * rate))
        self.lock = threading.Lock()
        self.count = 0

    def push(self, db, at=None, peak=-200.0):
        """Level and peak of one short piece, dBFS."""
        with self.lock:
            self.buf.append((at if at is not None else time.time(), float(db), float(peak))); self.count += 1

    def block(self, x, at=None):
        x = np.asarray(x, np.float64); self.push(10 * np.log10(np.mean(x ** 2) + 1e-14), at, 20 * np.log10(np.abs(x).max() + 1e-9))

    def cut(self, at):
        """Forget what came after this moment: the simulator writes its recordings into the past."""
        with self.lock:
            while self.buf and self.buf[-1][0] >= at:
                self.buf.pop()

    def fresh(self, sec):
        with self.lock:
            return bool(self.buf) and time.time() - self.buf[-1][0] < sec

    def snapshot(self):
        with self.lock:
            return list(self.buf)


METER = Meter()
