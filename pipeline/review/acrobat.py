"""review/acrobat.py: where the review copies live and how one is opened (#143 (Review page: open the PDF in Acrobat at a
word form, with tag boxes on all word forms)). Standard library and lib/settings.py only. Nothing from a PDF's text reaches a command line:
only a copy's path (built here from a cleaned file stem, a number and a fixed folder) and a page number.

    store = Copies(draft_dir)          # one per review server; .folder(), .new_path(stem), .remove(), sweep()
    how = open_copy(path, page)        # 'acrobat' (Acrobat or Acrobat Reader started), or None (the page shows a browser link)

macOS (review 03 M5): `open -b com.adobe.Acrobat.Pro <copy>`, then com.adobe.Reader; the copy's /OpenAction takes it to
the page, so no AppleScript and no Automation prompt. Windows (the app runs under WSL there): Acrobat.exe or
AcroRd32.exe from App Paths (HKLM and HKCU, the 64- and 32-bit registry views) through `reg.exe`, started through WSL
interop with `/A "page=N"` and the copy's Windows path; the copies are written to the Windows user's temporary folder
(a \\\\wsl.localhost path may open slowly or in Protected View), in a review-draft-* folder of their own with the pid
file, removed when the server stops and swept on the next start (review 03 M4). Plain Linux, or no interop: None.
"""

import os, re, shutil, subprocess, tempfile, threading

from lib import settings

# round 14 (Patrick): boxes per "Show PDF a–b in Acrobat" copy; Acrobat drew 500-2,000 at once, 8,461 took 16 s and lagged
# for minutes (Patrick's measurement)
RANGE_BOXES = int(settings.get('ACROBAT_RANGE_BOXES') or 4000)


def ranges(counts, limit=None):
    """[[first page, last page, boxes]] of consecutive pages with boxes, each up to `limit` boxes (a page with more than the
    limit is a range of its own). counts: {page: boxes}. None when every box fits in one range."""
    limit = limit or RANGE_BOXES
    pages = sorted(p for p, n in counts.items() if n)
    if sum(counts[p] for p in pages) <= limit:
        return None
    out, cur, n_ = [], [], 0
    for p in pages:
        if cur and n_ + counts[p] > limit:
            out.append([cur[0], cur[-1], n_])
            cur, n_ = [], 0
        cur.append(p)
        n_ += counts[p]
    if cur:
        out.append([cur[0], cur[-1], n_])
    return out


PREFIX = 'review-draft-'  # the same prefix as the draft folder (server.py DRAFT_PREFIX): one sweep rule
KEEP = 1  # copies kept per folder: each new one removes the older ones (Patrick, 6a); one the
# system still holds open (Windows) is left for the sweep
BUNDLES = ('com.adobe.Acrobat.Pro', 'com.adobe.Reader')
APP_KEYS = [
    rf'{hive}\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}'
    for exe in ('Acrobat.exe', 'AcroRd32.exe')
    for hive in ('HKLM', 'HKCU')
]
RUN = subprocess.run  # tests replace these with stand-ins
POPEN = subprocess.Popen


def is_wsl():
    if settings.get('WSL_DISTRO_NAME'):
        return True
    try:
        with open('/proc/version', encoding='utf-8') as f:
            return 'microsoft' in f.read().lower()
    except OSError:
        return False


def platform():
    import sys

    if sys.platform == 'darwin':
        return 'mac'
    if sys.platform.startswith('linux') and is_wsl():
        return 'wsl'
    return 'other'


def _run(cmd, timeout=15, cwd=None):
    try:
        return RUN(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except (OSError, subprocess.SubprocessError):
        return None


def stem_of(book):
    """A copy's file stem: the book's file name cleaned (nothing a shell or a header could misread), at most 80 characters
    so the Windows path stays under 260 (review 03 L3)."""
    stem = os.path.splitext(os.path.basename(str(book or '')))[0]
    stem = re.sub(r'[^\w.\- ]+', '_', stem).strip(' ._') or 'book'
    return stem[:80].rstrip(' ._') or 'book'


def windows_temp():
    """The Windows user's temporary folder as a WSL path, or None (no interop, or no /mnt/c)."""
    if not os.path.isdir('/mnt/c'):
        return None
    r = _run(['cmd.exe', '/c', 'echo %TEMP%'], cwd='/mnt/c')  # from /mnt/c: cmd.exe warns about UNC paths otherwise
    if r is None or r.returncode != 0:
        return None
    win = (r.stdout or '').strip().splitlines()[-1].strip() if (r.stdout or '').strip() else ''
    if not re.match(r'^[A-Za-z]:\\', win):
        return None
    u = _run(['wslpath', '-u', win])
    p = (u.stdout or '').strip() if u is not None and u.returncode == 0 else ''
    return p if p and os.path.isdir(p) else None


def winpath(p):
    r = _run(['wslpath', '-w', p])
    return (r.stdout or '').strip() if r is not None and r.returncode == 0 else None


_ACRO = {}


def find_windows_acrobat():
    """The WSL path of Acrobat.exe or AcroRd32.exe from App Paths, or None; looked up once for the server's life (review 05
    L5: up to eight reg.exe calls through interop)."""
    if 'path' not in _ACRO:
        _ACRO['path'] = _find_windows_acrobat()
    return _ACRO['path']


def _find_windows_acrobat():
    for key in APP_KEYS:
        for view in ('/reg:64', '/reg:32'):
            r = _run(['reg.exe', 'query', key, '/ve', view], cwd='/mnt/c' if os.path.isdir('/mnt/c') else None)
            if r is None or r.returncode != 0:
                continue
            m = re.search(r'REG_(?:EXPAND_)?SZ\s+(.+\.exe)', r.stdout or '', re.I)
            if not m:
                continue
            u = _run(['wslpath', '-u', m.group(1).strip().strip('"')])
            p = (u.stdout or '').strip() if u is not None and u.returncode == 0 else ''
            if p and os.path.isfile(p):
                return p
    return None


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def sweep(base):
    """Remove review-draft-* folders under base whose server is gone (their pid file names no live process). A file
    Windows still holds open is left for the next sweep."""
    if not base or not os.path.isdir(base):
        return
    for name in os.listdir(base):
        if not name.startswith(PREFIX):
            continue
        d = os.path.join(base, name)
        try:
            with open(os.path.join(d, 'pid'), encoding='utf-8') as f:
                pid = int(f.read().strip() or 0)
        except (OSError, ValueError):
            continue  # review 05 L5: a pid that can't be read is left alone, as sweep_drafts does
        if not pid or _pid_alive(pid):
            continue
        shutil.rmtree(d, ignore_errors=True)


class Copies:
    """The review copies of one server: in its own draft folder, or under WSL in a folder of its own on the Windows side.
    Written one at a time (a lock, review 03 M6); each new copy removes the older ones but the last KEEP."""

    def __init__(self, draft_dir, plat=None):
        self.draft_dir, self.plat = draft_dir, plat or platform()
        self.lock = threading.Lock()
        self.n = 0
        self._dir = None
        self.served = {}

    def folder(self):
        if self._dir is None:
            base = windows_temp() if self.plat == 'wsl' else None
            if base:
                sweep(base)
                tmp = tempfile.mkdtemp(
                    prefix='.' + PREFIX, dir=base
                )  # review 05 L5: the pid goes in before the folder takes
                with open(os.path.join(tmp, 'pid'), 'w', encoding='utf-8') as f:
                    f.write(str(os.getpid()))  # a name the sweep reads
                self._dir = os.path.join(base, os.path.basename(tmp)[1:])
                os.rename(tmp, self._dir)
            else:
                self._dir = os.path.join(self.draft_dir, 'copies')
                os.makedirs(self._dir, exist_ok=True)
        return self._dir

    def new_path(self, stem):
        self.n += 1
        return os.path.join(self.folder(), f'{stem} (Review Copy, Not for Release) {self.n}.pdf')

    def prune(self):
        d = self.folder()
        fs = sorted((os.path.join(d, x) for x in os.listdir(d) if x.endswith('.pdf')), key=os.path.getmtime)
        for f in fs[:-KEEP]:
            try:
                os.remove(f)
            except OSError:
                pass  # Windows: still open in Acrobat; the next sweep takes it
            for t, p in list(self.served.items()):
                if p == f and not os.path.exists(f):
                    del self.served[t]

    def remove(self):
        if self._dir and self.plat == 'wsl' and not self._dir.startswith(self.draft_dir or '\0'):
            shutil.rmtree(self._dir, ignore_errors=True)


def open_copy(path, page, plat=None):
    """Start Acrobat (or Acrobat Reader) on the copy at the page. 'acrobat' when one started, None when none could be
    (the page then shows the copy's browser link)."""
    plat = plat or platform()
    page = int(page)
    if plat == 'mac':
        for b in BUNDLES:
            r = _run(['open', '-b', b, path])
            if r is not None and r.returncode == 0:
                return 'acrobat'
        return None
    if plat == 'wsl':
        exe, wp = find_windows_acrobat(), winpath(path)
        if not exe or not wp:
            return None
        try:
            POPEN([exe, '/A', f'page={page}', wp], cwd='/mnt/c', stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return None
        return 'acrobat'
    return None
