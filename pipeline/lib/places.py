"""places.py: the places for page work, shared by every PDF that is processed on this Mac at the same time (#227: the time per book).

    with places.place(): …              one page read by Tesseract, or one group of pages worked on in a helper process
    places.count()                      how many there are: 6 on this Mac's 8 cores, three quarters of the cores on a smaller one

A PDF that is processed alone uses all of them. Several share them, so there are never more than that many at work, whatever started
the runs (the app, a batch, the terminal). A place is a file lock: the system frees it when its process ends, however it ends.

No order of PDFs can make two wait for each other: work that holds a place never asks for a second one, so every place comes back
after a page or a group of pages. And each PDF has at most one request waiting in one common line ("turn.lock"), so one that has
none is served after at most one request of each of the others, never behind all the pages of a long book."""

import contextlib, os, sys, threading, time

MOST = 6  # more brings nothing: 8 cores, and the calling process renders the pages and compares what was read
POLL = 0.01  # the first in line looks for a free place this often (seconds)
_mine, _held = threading.Lock(), []
_first = False  # this process is first in line now
_said = threading.Lock()  # taken once and never given back: the log says once per process that the folder can't be used


def folder():
    """One folder per user, whatever TMPDIR a process has, as for the auto-tagger's slots."""
    return os.environ.get('PAGE_PLACES') or os.path.join(
        os.path.expanduser('~/Library/Caches')
        if sys.platform == 'darwin'
        else os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache'),
        'pdfrem',
        'page-places',
    )


def count(cores=None):
    return max(1, min(MOST, (cores or os.cpu_count() or 1) * 3 // 4))


def _take(over):
    global _first
    import fcntl

    d = folder()
    os.makedirs(d, exist_ok=True)
    with _mine:  # one request per process in the common line
        if _held:
            time.sleep(POLL / 4 * len(_held))  # and one that has places already lets the others get in line first
        if over():
            return None
        files = [open(os.path.join(d, f'place{k}.lock'), 'a') for k in range(count())]
        got = None
        try:
            with open(os.path.join(d, 'turn.lock'), 'a') as turn:
                fcntl.flock(turn, fcntl.LOCK_EX)
                _first = True
                while got is None and not over():
                    for f in files:
                        try:
                            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            got = f
                            break
                        except BlockingIOError:
                            pass
                    else:
                        time.sleep(POLL)
            if got is not None:
                _held.append(got)
            return got
        finally:
            _first = False
            for f in files:
                if f is not got:
                    f.close()


def wanted():
    """Whether another process is first in line for a place now: work that keeps its place for longer than a page asks this."""
    import fcntl

    if _first and len(_held) < count():
        return False  # first in line itself: those that have the other places see it and give one up
    try:
        with open(os.path.join(folder(), 'turn.lock'), 'a') as turn:
            fcntl.flock(turn, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def shared():
    """Whether another process needs places now: it is first in line, or this process is and finds them taken. Work that may turn out
    not to be needed asks this before it begins."""
    return _first and len(_held) < count() or wanted()


@contextlib.contextmanager
def place(over=lambda: False):
    """Waits for a place and holds it. Where the folder or its locks can't be used, the work goes on without one, and the log says so
    once. `over` says that the work has been done meanwhile: the wait then ends without a place."""
    try:
        f = _take(over)
    except (OSError, ImportError) as e:
        f = None
        if _said.acquire(blocking=False):
            print(
                f"the folder for the places that all PDFs on this computer share can't be used ({e}): the pages are worked on without that "
                'limit, with the same result',
                file=sys.stderr,
                flush=True,
            )
    try:
        yield
    finally:
        if f is not None:
            _held.remove(f)
            f.close()
