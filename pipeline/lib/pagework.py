"""pagework.py: page after page of a PDF worked on in several processes, the results in page order (#227: the time per book).

    for page, result in zip(pages, pagework.each(opened, (path,), pages)): …

`opened` is a context manager in a module (contextlib.contextmanager) that opens the files and yields a function of one page number.
Each helper process opens them once and works on a few pages at a time; pdfium and pdfplumber can't do that in threads. What the
function returns is sent back with pickle, so it holds plain values, and it depends on nothing but its page and the arguments.

- A helper runs only while it holds one of the computer's places for page work (lib/places.py), so all the PDFs processed at the same
  time never have more than six between them, in memory as at work. After SLICE seconds a helper ends and gives its place up when
  somebody waits for one.
- Fewer pages than `least`, or one place only: the work is done in this process, as it always was.
- When a helper fails, or needs more than LIMIT seconds for a part, its pages are worked on again in this process and the log says so.
  An error that a page itself causes is therefore raised here, by the same code as without helpers.
- PAGE_HELPERS=1 in the environment asks for no helpers, another number for that many.

A helper ends when its input ends, so none outlives the process that started it, however that one ended."""

import contextlib, importlib, os, pickle, struct, subprocess, sys, threading, time
from lib import places

LEAST = 40  # pages: helpers take about 0.3 s to start; measured, most page work gains from 25 to 30 pages on, the quickest from about 80
PART = 16  # pages in one part at most, so that a long PDF's helpers come back to the line often
AHEAD = 3  # parts per helper that are worked on ahead of the page the caller is at: what waits stays small
SLICE = 10.0  # seconds
LIMIT = 600.0  # seconds for one part: far more than any took, so a helper that needs longer never answers
PIPELINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CODE = 'import sys; sys.path[0] = {!r}; from lib import pagework; pagework._serve()'


def helpers():
    try:
        return max(1, int(os.environ['PAGE_HELPERS']))
    except (KeyError, ValueError):
        return places.count()


# ------------------------------------------------------------------ in the helper
def _serve():
    """A helper's whole life: what to open, then parts of pages until the input ends. Answers: one byte (1 done, 0 failed), the
    length, and the results, or the error in words. What the code prints goes to the log, never between the answers."""
    import signal
    from lib import pdfium_fix  # noqa: F401  PDFium's pages close in the thread that used them

    signal.signal(signal.SIGINT, signal.SIG_DFL)
    out = os.fdopen(os.dup(1), 'wb')
    os.dup2(2, 1)
    sys.stdout.reconfigure(line_buffering=True)
    asked = os.fdopen(os.dup(0), 'rb')
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)

    def answer(ok, data):
        out.write(struct.pack('<BQ', ok, len(data)) + data)
        out.flush()

    try:
        module, name, args = pickle.load(asked)
        with getattr(importlib.import_module(module), name)(*args) as one:
            while True:
                try:
                    part = pickle.load(asked)
                except EOFError:
                    os._exit(0)
                answer(1, pickle.dumps([one(p) for p in part], pickle.HIGHEST_PROTOCOL))
    except BaseException as e:
        with contextlib.suppress(OSError):
            answer(0, f'{type(e).__name__}: {e}'[:300].encode('utf-8', 'replace'))
        os._exit(1)


# ------------------------------------------------------------------ in the process that asks
class _Helper:
    def __init__(self, job):
        env = {k: v for k, v in os.environ.items() if k != 'PEAK_FILE'}  # the step's own peak memory (lib/peak.py)
        self.p = subprocess.Popen(
            [sys.executable, '-c', _CODE.format(PIPELINE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env
        )
        self.job, self.since, self.late = job, time.monotonic(), False  # since: when it got the part it works on

    def work(self, part):
        """The answer's bytes for these pages. Raises RuntimeError with the helper's own words when it failed."""
        try:
            self.p.stdin.write(self.job + pickle.dumps(part))
            self.p.stdin.flush()
            self.job = b''
        except OSError:
            pass  # it ended: its last answer says why, if it could
        ok, n = struct.unpack('<BQ', self._read(9))
        data = self._read(n)
        if not ok:
            raise RuntimeError(data.decode('utf-8', 'replace'))
        return data

    def _read(self, n):
        data = self.p.stdout.read(n)
        if len(data) < n:
            raise RuntimeError(
                f'no answer after {LIMIT:.0f} seconds' if self.late else f'it ended early (exit {self.p.wait()})'
            )
        return data

    def end_if_late(self):
        if time.monotonic() - self.since > LIMIT:
            self.late = True
            self.p.kill()

    def close(self, now=False):
        if now:
            self.p.kill()
        for f in (self.p.stdin, self.p.stdout):
            with contextlib.suppress(OSError):
                f.close()
        try:
            self.p.wait(2)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()


class _Team:
    """The parts of one call, and the threads that each run a helper."""

    def __init__(self, job, parts, n):
        self.job, self.parts, self.ahead = job, parts, AHEAD * n
        self.lock = threading.Condition()
        self.next = self.at = 0
        self.over = False
        self.done, self.running = {}, set()  # done: part -> its answer, or the error; running: helpers
        self.busy = {}  # part -> the helper that works on it now
        self.alive = n
        for _ in range(n):
            threading.Thread(target=self._drive, daemon=True).start()

    def _claim(self, wait):
        """The next part to work on; None when none is left, or when the caller is still far behind after `wait` seconds."""
        with self.lock:
            until = time.monotonic() + wait
            while not self.over and self.next < len(self.parts):
                if self.next < self.at + self.ahead:
                    self.next += 1
                    return self.next - 1
                left = until - time.monotonic()
                if left <= 0:
                    return None
                self.lock.wait(left)
            return None

    def _drive(self):
        try:
            while True:
                with self.lock:  # no place is asked for before there is something to do
                    while not self.over and self.at + self.ahead <= self.next < len(self.parts):
                        self.lock.wait()
                    if self.over or self.next >= len(self.parts):
                        return
                with places.place(lambda: self.over or self.next >= len(self.parts)):
                    if not self._turn():
                        return
        finally:
            with self.lock:
                self.alive -= 1
                self.lock.notify_all()

    def _turn(self):
        """One helper's life, inside a place. False when it failed: this thread starts no other."""
        h, t0 = None, time.monotonic()
        try:
            while (
                k := self._claim(1.0)
            ) is not None:  # a caller that works on what it got: the place goes back after a second
                try:
                    if h is None:
                        h = _Helper(self.job)
                        with self.lock:
                            self.running.add(h)
                            if self.over:
                                return False
                    with self.lock:
                        self.busy[k] = h
                        h.since = time.monotonic()
                    got = h.work(self.parts[k])
                except Exception as e:
                    got = e
                with self.lock:
                    self.busy.pop(k, None)
                    self.done[k] = got
                    self.lock.notify_all()
                if isinstance(got, Exception):
                    return False
                if time.monotonic() - t0 > SLICE and places.wanted():
                    break
            return True
        finally:
            if h is not None:
                with self.lock:
                    self.running.discard(h)
                h.close(self.over)

    def answer(self, k):
        """Part k's answer or error; None when every helper is gone before anyone took it."""
        with self.lock:
            self.at = k
            self.lock.notify_all()
            while k not in self.done and self.alive:
                self.lock.wait(min(5.0, LIMIT))
                if k in self.busy:
                    self.busy[k].end_if_late()  # its pages are then worked on in this process, as when it fails
            if k not in self.done:
                self.next = max(self.next, k + 1)
            return self.done.pop(k, None)

    def end(self):
        with self.lock:
            self.over = True
            self.lock.notify_all()
            for h in self.running:
                h.p.kill()


def each(opened, args, pages, least=LEAST):
    """opened(*args)'s result for each page, in the order of `pages`, one after another as the caller asks for them."""
    pages, n = list(pages), helpers()
    if len(pages) < least or n < 2:
        with opened(*args) as one:
            for p in pages:
                yield one(p)
        return
    size = max(1, min(PART, len(pages) // (n * 6)))
    parts = [pages[i : i + size] for i in range(0, len(pages), size)]
    module = opened.__module__
    if module == '__main__':
        module = os.path.splitext(os.path.basename(sys.modules['__main__'].__file__))[0]
    team = _Team(pickle.dumps((module, opened.__name__, tuple(args))), parts, min(n, len(parts)))
    with contextlib.ExitStack() as own:  # the files, opened here only when a helper failed
        own.callback(team.end)
        one = None
        for k, part in enumerate(parts):
            got = team.answer(k)
            if isinstance(got, bytes):
                yield from pickle.loads(got)
                continue
            if one is None:
                one = own.enter_context(opened(*args))
            for p in part:
                yield one(p)
            if got is not None:  # said only when it went well: an error of the page itself was raised above
                print(
                    f'pages {part[0]} to {part[-1]}: a helper process failed ({got}); this process worked on them again, with the same result',
                    file=sys.stderr,
                    flush=True,
                )
