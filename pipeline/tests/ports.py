"""ports.py: a server's port in the tests, never one that another test uses.

A port that is found, given back and used later can go to another test (or program) in between, and the review page's server
then takes the next one without a word: the test talks to somebody else's page. So:

    t = serving(lambda port: server.serve(R, day, port, open_browser=False)); t.port     the review page in this process: the system picks the port
    port = printed_port(p)                                                              the same in a process of its own, started with port 0
    port = free_port()                                                                  app.py, whose settings take no 0: one of this process's own ports
"""
import fcntl, os, queue, re, socket, tempfile, threading

FIRST, LAST, EACH = 20000, 32000, 500        # below the ports that the system gives to programs that ask for any (Linux from 32768, macOS from 49152)
_block = {}

def serving(run, seconds=60):
    """run(0) in a thread, once its review server has a port: the thread, with .port. An error before that is raised here."""
    from review import server
    real, got = server.Server, queue.Queue()
    class Bound(real):
        def __init__(self, *a, **k): super().__init__(*a, **k); got.put(self.server_address[1])
    def go():
        try: run(0)
        except BaseException as e: got.put(e); raise
    t = threading.Thread(target=go, daemon=True); server.Server = Bound
    try: t.start(); port = got.get(timeout=seconds)
    finally: server.Server = real
    if isinstance(port, BaseException): raise port
    t.port = port; return t

def port_in(line):
    """The port in the line "review page: http://localhost:N/", or None."""
    m = re.match(r'review page: http://localhost:(\d+)/', line); return m and int(m[1])

def printed(p, find, what, seconds=60):
    """What find(line) gives for the first line of the process's output (read as text) where it gives something. A process that
    prints no such line in time is ended, so that the test fails with what it printed instead of waiting for ever."""
    said, late = [], threading.Event()
    def end(): late.set(); p.kill()
    timer = threading.Timer(seconds, end); timer.daemon = True; timer.start()
    try:
        for line in p.stdout:
            if find(line): return find(line)
            said.append(line)
        p.wait()                                                                 # its output may end before it does: the timer still runs
    finally: timer.cancel()
    raise AssertionError(f'the process ended without {what}{f" (stopped after {seconds} s)" if late.is_set() else ""}:\n' + ''.join(said))

def printed_port(p, seconds=60):
    """The port that a review page's process prints."""
    return printed(p, port_in, 'a review page', seconds)

def _mine():
    """This process's own ports: a block that no other test process on this computer has, kept by a file lock until the process ends."""
    if os.getpid() not in _block:
        d = os.path.join(tempfile.gettempdir(), 'pdfrem-test-ports'); os.makedirs(d, exist_ok=True)
        for first in range(FIRST, LAST, EACH):
            f = open(os.path.join(d, f'{first}.lock'), 'a')
            try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError: f.close(); continue
            _block[os.getpid()] = [f, first, 0]; break
        else: raise RuntimeError(f'every block of test ports is taken ({d})')
    return _block[os.getpid()]

def free_port():
    b = _mine()
    for _ in range(EACH):
        port = b[1] + b[2]; b[2] = (b[2] + 1) % EACH
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)              # as the servers do
            try: s.bind(('127.0.0.1', port)); return port
            except OSError: pass
    raise RuntimeError(f'no free port from {b[1]} to {b[1] + EACH - 1}')
