"""Own copies of the program that share a calculation between the processor cores.

This is the only file that may start processes. It starts nothing but the program itself, only for the time of one
calculation, and closes the copies afterwards. They get numbers from their parent and send numbers back: no files, no network, no hardware.
If the copies cannot be started (an antivirus, a restricted system), the caller computes everything by itself."""
from __future__ import annotations

import multiprocessing
import os
import queue
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

MOST = 16                    # more copies only take memory
allowed = False              # turned on by limealign_qt.py: a script without a main guard would start itself again and again
force = 0                    # for tests: this many copies whatever the processor is
threads = 0                  # inside a copy: how many threads it may use; 0: as many as there are cores
_box = {}


class Unavailable(Exception):
    """The copies could not be started or died."""


def cores() -> int:
    n = getattr(os, "process_cpu_count", os.cpu_count)()
    return max(1, n or 1)


def workers(jobs: int) -> int:
    """How many copies to start for this many independent jobs; 0: compute here. One core stays free for the window, if there are three or more."""
    if not allowed or jobs < 2 or multiprocessing.parent_process() is not None:
        return 0
    n = min(jobs, MOST, force or max(cores() - 1, 2 if cores() > 1 else 1))
    return n if n >= 2 else 0


def _with_parent():
    """A copy must not outlive the program, even if that was killed."""
    multiprocessing.parent_process().join(); os._exit(1)


def _init(q, ev, k):
    global threads
    threads = k; _box.update(q=q, ev=ev); threading.Thread(target=_with_parent, daemon=True).start()


def _call(fn, i, args):
    return fn(lambda *a: _box["q"].put((i,) + a), _box["ev"].is_set, *args)


class Pool:
    """with Pool(n) as p: p.run(fn, jobs, heard, stop). fn(send, stop, *job) is a function of a module; send(…) reaches heard(number of the job, …) here."""

    def __init__(self, n):
        self.n = n

    def __enter__(self):
        try:
            ctx = multiprocessing.get_context("spawn"); self.q, self.ev = ctx.Queue(), ctx.Event()
            self.ex = ProcessPoolExecutor(self.n, mp_context=ctx, initializer=_init, initargs=(self.q, self.ev, max(1, (cores() - 1) // self.n)))
        except (OSError, ImportError, RuntimeError) as e:
            raise Unavailable(str(e)) from e
        return self

    def __exit__(self, *_a):
        self.ev.set(); self.ex.shutdown(wait=True, cancel_futures=True); self.q.close()

    def run(self, fn, jobs, heard=None, stop=None, finished=None):
        """Results in the order of the jobs; None for those that were not started before stop. finished(number, result) is called as they come."""
        jobs = iter(enumerate(jobs)); wait = {}; out = {}; more = True; count = 0
        try:
            while more or wait:
                if stop is not None and stop():
                    self.ev.set(); more = False
                while more and len(wait) < self.n + 2:       # a few in advance, so that memory does not fill with waiting jobs
                    job = next(jobs, None)
                    if job is None:
                        more = False
                    else:
                        wait[self.ex.submit(_call, fn, *job)] = job[0]; count = job[0] + 1
                self._listen(heard, 0.03)
                for f in [f for f in wait if f.done()]:
                    i = wait.pop(f); out[i] = f.result()
                    if finished is not None:
                        finished(i, out[i])
            self._listen(heard, 0)
        except (BrokenProcessPool, OSError) as e:
            raise Unavailable(str(e)) from e
        return [out.get(i) for i in range(count)]

    def _listen(self, heard, wait):
        try:
            while True:
                m = self.q.get(timeout=wait) if wait else self.q.get_nowait(); wait = 0
                if heard is not None:
                    heard(*m)
        except queue.Empty:
            pass
