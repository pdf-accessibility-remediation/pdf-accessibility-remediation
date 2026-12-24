"""webapp/ahead.py: the home list's rows worked out by several processes while the app checks its setup (#227).

After an update of the pipeline every row of the home list is worked out again (webapp/home.py code()): nearly all of it is
reading each run's record.json. So app.py starts this once the port is free, beside the setup checks, and the list's first
pass (home.py index) uses the rows it gets.

    a = Ahead(s)     starts the processes, when enough rows need it (MANY)
    a.rows()         waits for them: {run: {'key', 'row'}}, as home-index.json keeps them
    a.stop()         ends them; also when the start is refused or the app stops (atexit)

    python3 -m webapp.ahead     one of the processes: {'s': the settings, 'runs': [run …]} on stdin, its rows on stdout

Only a help, never needed: the pass checks each row's key as it does for a saved one, and works out the rows that are missing
or whose files changed meanwhile. So no process, or one that fails, only makes the start slower. Nothing is written here, so
that a refused start leaves nothing behind: a row that would save its PDF's sha256 is left to the pass, and so is one that
prints a note.
"""
import atexit, contextlib, io, json, os, subprocess, sys, threading
from . import config, home as HM, names as NM

MANY = 300                                                   # rows to work out: with fewer, one process is as fast
MOST = 4                                                     # processes at once (up to about 230 MB each while they run), two cores left to the setup checks; six were 0.3 s faster
WAIT = 120                                                   # seconds: then the pass goes on without them

def missing(s):
    """The runs whose rows this version hasn't worked out, the largest records first. The saved list is asked first: with none to do, no folder is read."""
    kept = HM._load(os.path.join(s['jobs'], 'home-index.json')) or {}
    done = {run for run, x in kept.items() if x['key'][0] == HM.code()}
    if kept and len(done) == len(kept): return []
    def size(R):
        try: return os.path.getsize(os.path.join(R, 'record.json'))
        except OSError: return 0
    return [run for run, R in sorted(HM.run_folders(s['runs']), key=lambda x: -size(x[1])) if run not in done]

class Ahead:
    def __init__(self, s):
        self.s, self.got, self.procs, self.off, self.lock = s, {}, [], False, threading.Lock()
        atexit.register(self.stop)
        self.thread = threading.Thread(target=self._go, daemon=True); self.thread.start()

    def _go(self):
        try:
            n = min(MOST, (os.cpu_count() or 1) - 2); todo = missing(self.s) if n > 1 else []
            if len(todo) < MANY: return
            readers = []
            for i in range(n):
                with self.lock:
                    if self.off: return
                    p = subprocess.Popen([sys.executable, '-m', 'webapp.ahead'], cwd=config.PIPELINE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, start_new_session=True)      # its own session: Ctrl+C goes to the app, which ends it
                    self.procs.append(p)
                readers.append(threading.Thread(target=self._read, args=(p, todo[i::n]), daemon=True)); readers[-1].start()
            for t in readers: t.join()
        except Exception: self.stop()

    def _read(self, p, runs):
        try:
            rows = json.loads(p.communicate(json.dumps({'s': self.s, 'runs': runs}).encode())[0])
            with self.lock: self.got.update(rows)
        except Exception: pass                               # its rows are left to the pass

    def wait(self):
        self.thread.join(WAIT)
        if self.thread.is_alive(): self.stop()

    def rows(self):
        self.wait()
        with self.lock: return dict(self.got)

    def stop(self):
        with self.lock:
            self.off = True
            for p in self.procs:
                if p.poll() is None: p.kill()

def work(s, runs):
    nm, out = NM.snapshot(s), {}
    for run in runs:
        R, rd, said = os.path.join(s['runs'], *run.split('/')), HM.reader(), io.StringIO()
        try:
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                k = HM.key(R)
                if not rd(os.path.join(R, 'record.json')) and HM.has_source(R): continue      # its PDF's sha256 may have to be saved
                row = HM.row_of(s, run, R, rd=rd, nm=nm)
        except Exception: continue
        if not said.getvalue(): out[run] = {'key': k, 'row': row}
    return out

if __name__ == '__main__':
    d = json.load(sys.stdin); json.dump(work(d['s'], d['runs']), sys.stdout)
