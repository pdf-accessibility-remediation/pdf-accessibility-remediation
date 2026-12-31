"""webapp/books.py: the PDFs the app offers (the uploads folder only; samples/ is searched by sha256 for originals, never
listed), their display names, and "Upload a PDF" (an upload into the uploads folder). Uploads are only ever added, never
replaced (a PDF moved to the Trash is moved, never deleted).

    listing(s)              [{key (sha256), name, file, group: added, pages, size, locked, protected, unreadable, path}]
    by_key(s, key)          one book by its sha256, or None (a request names a book by its key, never by a path)
    receive(s, rfile, n, name)   an upload: streamed to uploads/.incoming/<random>.part, hashed while written, then given its
                            final name with os.link (never replaces a file), under uploads/.lock; raises Refused
    hashes(s, paths)        {path: sha256} through runs/.app/sha256-cache.json (path → [size, mtime_ns, sha256]): the cache
                            webapp/runs.py find_original() uses too

The display name (#45, Q6): the PDF's own Title when it looks like a title (not empty, not "untitled", not a file or
program name), else the file name without ".pdf", with "_" and "-" read as spaces. Wherever a book is named, the page also
shows "Source PDF: <file name>" under it (the one file name the pages show; docs/home-workspace.md). Titles and page counts
are read once per sha256 into runs/.app/books-cache.json. Reading an untrusted PDF never fails the page: any error falls
back to the file name, and a password-locked PDF is listed as locked. A protected PDF (it opens, but
its settings restrict how it may be used) is listed as protected, and a draft PDF from the review page as a draft (#227); none of them can start a run (cant_start).
"""

import os, re, json, errno, fcntl, shutil, hashlib, secrets, unicodedata, datetime, contextlib, threading
from lib import plainerrors

PDF_HEAD = b'%PDF-'
NAME_MAX_BYTES = 200
SPARE_BYTES = 100 * 1024 * 1024  # an upload needs its own size plus this much free space
_lock = threading.Lock()  # the two cache files, within this process (across processes: replace())


class Refused(Exception):
    """An upload that is refused: (HTTP status, plain words)."""

    def __init__(self, status, words):
        super().__init__(words)
        self.status, self.words = status, words


def _load(p):
    """A cache file's object; {} when it is missing, can't be read or holds anything else: what it kept is worked out again."""
    try:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError, RecursionError):
        return {}
    return d if isinstance(d, dict) else {}


def _save(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = f'{p}.{os.getpid()}.{threading.get_ident()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=0, ensure_ascii=False)
    os.replace(tmp, p)


def sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ hashes (shared with runs.find_original)
def _hashed(entry):
    """Whether a sha256-cache.json entry is one: [size, mtime_ns, sha256]. Anything else is worked out from the file again."""
    return (
        isinstance(entry, list)
        and len(entry) == 3
        and all(type(n) is int for n in entry[:2])
        and isinstance(entry[2], str)
        and bool(re.fullmatch('[0-9a-f]{64}', entry[2]))
    )


def hashes(s, paths, stop=None):
    """{path: sha256} for the given files, through runs/.app/sha256-cache.json ({path: [size, mtime_ns, sha256]}). stop(path,
    sha) → True ends the walk early (find_original stops at its match). Files that cannot be read are left out."""
    cache_p = os.path.join(s['jobs'], 'sha256-cache.json')
    with _lock:
        cache = _load(cache_p)
    out, dirty = {}, False
    for p in paths:
        try:
            st = os.stat(p)
        except OSError:
            continue
        key = [st.st_size, st.st_mtime_ns]
        c = cache.get(p)
        if not _hashed(c) or c[:2] != key:
            try:
                c = key + [sha_file(p)]
            except OSError:
                continue
            cache[p] = c
            dirty = True
        out[p] = c[2]
        if stop and stop(p, c[2]):
            break
    if dirty:
        with _lock:
            cur = _load(cache_p)
            cur.update({p: cache[p] for p in out})
            _save(cache_p, cur)
    return out


def pdfs_in(root):
    """Every *.pdf under root, dot-folders and dot-files left out (uploads/.incoming holds only .part files anyway)."""
    found = []
    if not os.path.isdir(root):
        return found
    for d, subs, fs in os.walk(root):
        subs[:] = sorted(x for x in subs if not x.startswith('.'))
        found += [os.path.join(d, f) for f in sorted(fs) if f.lower().endswith('.pdf') and not f.startswith('.')]
    return found


# ------------------------------------------------------------------ names
NOT_TITLE = re.compile(
    r'^(untitled|title|document|microsoft word\b|adobe\b|pdf\b)|\.(indd|docx?|pdf|qxd|qxp|tiff?|txt|rtf|p65|pm\d|ps|eps|fm|book)\s*$',
    re.I,
)


def stem_name(file):
    """The file name without ".pdf", "_" and "-" read as spaces."""
    base = re.sub(r'\.pdf$', '', file, flags=re.I)
    return re.sub(r'\s+', ' ', re.sub(r'[_-]+', ' ', base)).strip() or file


def title_ok(t):
    if not isinstance(t, str):
        return False
    t = t.strip()
    return (
        3 <= len(t) <= 300
        and sum(c.isalpha() for c in t) >= 3
        and not NOT_TITLE.search(t)
        and not re.fullmatch(r'[\w.-]+\.\w{2,4}', t)
    )


def display_name(title, file):
    t = re.sub(r'\s+', ' ', str(title or '')).strip()
    return t if title_ok(t) else stem_name(file)


def shown_file(name):
    """A file name as a page shows it ("Source PDF:"): control and bidirectional characters removed. The pages
    escape it too."""
    return ''.join(c for c in unicodedata.normalize('NFC', str(name)) if unicodedata.category(c) not in ('Cc', 'Cf'))


def clean_upload_name(raw):
    """An uploaded file's name as it will be kept: NFC, no control or bidirectional characters, no path, no leading dot,
    "#" and "|" (the book list's comment and result marks) as "_", at most 200 bytes, ending in .pdf. None when nothing
    is left."""
    n = unicodedata.normalize('NFC', str(raw or ''))
    n = n.replace('\\', '/').split('/')[-1]
    n = ''.join(c for c in n if unicodedata.category(c) not in ('Cc', 'Cf', 'Zl', 'Zp'))
    n = re.sub(r'[#|]', '_', n).strip().lstrip('.').strip()
    stem = re.sub(r'\.pdf$', '', n, flags=re.I).strip()
    if not stem or not any(c.isalnum() for c in stem):
        return None
    while len((stem + '.pdf').encode('utf-8')) > NAME_MAX_BYTES:
        stem = stem[:-1]
    return stem.rstrip() + '.pdf'


# ------------------------------------------------------------------ titles and pages
def read_meta(p):
    """{title, pages, locked, protected, draft, unreadable} of a PDF; never raises (an untrusted file)."""
    try:
        import pikepdf
        from lib import pikeloops, support  # noqa: F401

        try:
            with pikepdf.open(p) as pdf:
                out = {
                    'pages': len(pdf.pages),
                    'title': None,
                    'locked': False,
                    'protected': bool(pdf.is_encrypted),
                    'draft': bool(support.draft(pdf)),
                    'unreadable': False,
                }
                try:
                    st = pdf.Root.get('/StructTreeRoot')
                    out['tagged'] = bool(st is not None and st.get('/K') is not None)
                except Exception:
                    out['tagged'] = None
                try:
                    out['title'] = str(pdf.docinfo.get('/Title') or '') or None
                except Exception:
                    pass
                if not title_ok(out['title']):
                    try:
                        m = pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False)
                        t = m.get('dc:title')
                        if t:
                            out['title'] = str(t)
                    except Exception:
                        pass
                return out
        except pikepdf.PasswordError:
            return {
                'pages': None,
                'title': None,
                'locked': True,
                'protected': False,
                'draft': False,
                'unreadable': False,
            }
    except Exception:
        return {'pages': None, 'title': None, 'locked': False, 'protected': False, 'draft': False, 'unreadable': True}


def cant_start(b):
    """Why this PDF can't start a run, as (the note on the home page, the sentence of New Run, the end of New Batch's
    sentence), or None. b: a book entry, or read_meta's answer."""
    if b.get('locked'):
        return (
            'Locked with a password: add an unlocked copy.',
            'This PDF is locked with a password. Add an unlocked copy and start a new run.',
            'is locked with a password: add an unlocked copy, or leave it out.',
        )
    if b.get('protected'):
        return (
            'Protected: its settings restrict how it may be used. Add an unprotected copy.',
            'This PDF is protected. It opens, but its settings restrict how it may be used. Add an unprotected copy from the publisher or the library.',
            'is protected (its settings restrict how it may be used): add an unprotected copy, or leave it out.',
        )
    if b.get('draft'):  # #227
        return (
            'A draft from a review. Add the original PDF.',
            'This is a draft from a review. Add the original PDF.',
            'is a draft from a review: add the original PDF, or leave it out.',
        )
    return None


def meta(s, sha, path, nm=None):
    """A PDF's cached {title, pages, …}, read once per sha256 into books-cache.json. nm: the request's names snapshot
    (webapp/names.py): the cache is read through it, and an entry written here is written into it too (review 02 M1), so
    a row drawn later in the same request sees it. An entry that isn't one (runmeta.book_details()) is read from the PDF again."""
    from . import runmeta as RM

    cp = os.path.join(s['jobs'], 'books-cache.json')
    if nm is not None:
        c = nm.cache()
    else:
        with _lock:
            c = _load(cp)
    known = RM.book_details(c.get(sha))
    if known:
        return known
    m = read_meta(path)
    with _lock:
        cur = _load(cp)
        cur[sha] = m
        _save(cp, cur)
    if nm is not None:
        nm.put(sha, m)
    return m


def cached_pages(s, sha, nm=None):
    """A book's page count as read at upload (the books cache), a whole number above 0, or None; never opens the PDF. For showing only."""
    from . import runmeta as RM

    if not sha or not isinstance(sha, str):
        return None
    if nm is not None:
        c = nm.cache()
    else:
        with _lock:
            c = _load(os.path.join(s['jobs'], 'books-cache.json'))
    return RM.pages(RM.part(c, sha).get('pages'))


# ------------------------------------------------------------------ the list
def listing(s, nm=None):
    """Every PDF added through "Upload a PDF" (the uploads folder), in folder order; a content listed twice is shown once.
    samples/ is never listed (Patrick, 2026-11-06, P3): runs.find_original still looks there by sha256, read only, so
    "Review again" and the first apply of a run made from samples/ keep working. nm: the request's names snapshot."""
    from . import names as NM

    nm = nm or NM.snapshot(s)
    out, seen = [], set()
    for group, root in (('added', s['uploads']),):
        ps = pdfs_in(root)
        hs = hashes(s, ps)
        for p in ps:
            sha = hs.get(p)
            if not sha or sha in seen:
                continue
            seen.add(sha)
            m = meta(s, sha, p, nm)
            f = os.path.basename(p)
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            out.append(
                {
                    'key': sha,
                    'name': nm.book_name(sha, f, m.get('title')),
                    'auto': NM.auto_name(m.get('title'), f),
                    'file': shown_file(f),
                    'group': group,
                    'pages': m.get('pages'),
                    'size': size,
                    'locked': bool(m.get('locked')),
                    'protected': bool(m.get('protected')),
                    'draft': bool(m.get('draft')),
                    'unreadable': bool(m.get('unreadable')),
                    'path': p,
                    'folder': os.path.relpath(os.path.dirname(p), root),
                }
            )
    return out


def by_key(s, key):
    if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{64}', key):
        return None
    return next((b for b in listing(s) if b['key'] == key), None)


def name_of_sha(s, sha, file=None, nm=None):
    """A book's name (webapp/names.py book_name: a person's name, else the cleaned Title, else the stem), or None. nm: the
    request's names snapshot."""
    if not sha and not file:
        return None
    from . import names as NM

    return (nm or NM.snapshot(s)).book_name(sha, file or '')


def size_words(n):
    return f'{n / 1e6:.1f} MB' if n >= 1e5 else f'{max(1, round(n / 1e3))} KB'


# ------------------------------------------------------------------ Add a Book
@contextlib.contextmanager
def _uploads_lock(U):
    os.makedirs(U, exist_ok=True)
    with open(os.path.join(U, '.lock'), 'a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def limit_bytes(s):
    return int(s.get('upload_max_mb') or 1024) * 1024 * 1024


def limit_words(s):
    """The upload limit as a refusal says it: "1 GB", "2 GB", else "500 MB" (#87: any size can be set on the Settings page)."""
    mb = int(s.get('upload_max_mb') or 1024)
    return f'{mb // 1024:,} GB' if mb % 1024 == 0 else f'{mb:,} MB'


def receive(s, rfile, length, raw_name):
    """Keep one uploaded PDF in the uploads folder. length: the request's checked Content-Length. Returns the new book's
    listing entry; raises Refused (the original on the person's computer is only ever read by their browser)."""
    U = s['uploads']
    name = clean_upload_name(raw_name)
    if not name:
        raise Refused(400, 'This file has no usable name. Rename it, then add it again.')
    if length > limit_bytes(s):
        raise Refused(413, f'This file is larger than the limit of {limit_words(s)}.')
    os.makedirs(os.path.join(U, '.incoming'), exist_ok=True)
    if shutil.disk_usage(U).free < length + SPARE_BYTES:
        raise Refused(507, "There isn't enough space on this computer to add this PDF.")
    tmp = os.path.join(U, '.incoming', secrets.token_hex(8) + '.part')
    h = hashlib.sha256()
    got = 0
    head = b''
    try:
        with open(tmp, 'xb') as f:
            while got < length:
                b = rfile.read(min(1 << 20, length - got))
                if not b:
                    break
                if len(head) < 1024:
                    head += b[: 1024 - len(head)]
                h.update(b)
                f.write(b)
                got += len(b)
        if got != length:
            raise Refused(400, 'The upload stopped before the whole file arrived. Try again.')
        if PDF_HEAD not in head:
            raise Refused(415, "This file isn't a PDF.")
        sha = h.hexdigest()
        with _uploads_lock(U):
            for b in listing(s):  # the same content already there: say where
                if b['key'] == sha:
                    raise Refused(409, f'This PDF is already in the list as "{b["name"]}".')
            stem, n = name[:-4], 1
            while True:
                final = os.path.join(U, name if n == 1 else f'{stem}-{n}.pdf')
                try:
                    os.link(tmp, final)
                    break  # never replaces a file
                except FileExistsError:
                    n += 1
            m = read_meta(final)
            with _lock:
                cp = os.path.join(s['jobs'], 'books-cache.json')
                cur = _load(cp)
                cur[sha] = m
                _save(cp, cur)
            side = {
                'original_name': shown_file(raw_name),
                'file': os.path.basename(final),
                'bytes': got,
                'sha256': sha,
                'added': datetime.datetime.now().isoformat(timespec='seconds'),
                'pages': m.get('pages'),
            }
            sp = final[:-4] + '.json'
            try:
                with open(sp, 'x', encoding='utf-8') as f:
                    json.dump(side, f, indent=1, ensure_ascii=False)
            except FileExistsError:
                pass  # a sidecar of that name is someone's own file: left as it is
        hashes(s, [final])
        return next(b for b in listing(s) if b['key'] == sha)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


# ------------------------------------------------------------------ a run's own PDF (R17, Patrick 2026-11-07)
def _seed(s, old, new):
    """A file renamed keeps its size and mtime: its cached sha256 moves with it (no second read of a large PDF). Never an error: the file has moved
    already, and without this it is only read again."""
    cache_p = os.path.join(s['jobs'], 'sha256-cache.json')
    with _lock, contextlib.suppress(OSError):
        cur = _load(cache_p)
        if old in cur:
            cur[new] = cur[old]
            _save(cache_p, cur)


def note_of(p):
    """The upload's note beside it (<name>.json), when there is one."""
    n = p[:-4] + '.json'
    return n if os.path.isfile(n) else None


def move_into(s, b, R):
    """An added PDF into its run's own folder: <R>/source/<file name>.pdf, with its note, by rename (the same disk). The
    upload list no longer shows it. Raises Refused in plain words and moves nothing when it can't."""
    src = b['path']
    d = os.path.join(R, 'source')
    dst = os.path.join(d, os.path.basename(src))
    try:
        os.makedirs(d, exist_ok=True)
        if os.path.exists(dst):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), dst)
        os.rename(src, dst)
    except OSError as e:
        plainerrors.note("a PDF couldn't be moved into its run's folder", e)
        raise Refused(
            409,
            f"The PDF couldn't be moved into the run's folder{plainerrors.because(e)}. Nothing was started or moved. {plainerrors.again(e)}",
        )
    _seed(s, src, dst)
    n = note_of(src)
    if n:
        try:
            os.rename(n, dst[:-4] + '.json')
        except OSError:
            pass  # the note is a convenience: the PDF itself is what counts
    return dst


def copy_into(s, src, sha, R):
    """A copy of a run's PDF for a new run ("New run of this PDF", R17: the one time a second copy is made): written to a
    temporary name, checked by sha256, then renamed into <R>/source/. Raises Refused in plain words."""
    d = os.path.join(R, 'source')
    dst = os.path.join(d, os.path.basename(src))
    try:
        size = os.path.getsize(src)
    except OSError:
        raise Refused(409, "The PDF of that run wasn't found, so the new run wasn't started.")
    os.makedirs(d, exist_ok=True)
    if shutil.disk_usage(d).free < size + SPARE_BYTES:
        raise Refused(507, "There isn't enough space on this computer for a copy of this PDF.")
    tmp = os.path.join(d, '.' + secrets.token_hex(8) + '.part')
    try:
        shutil.copyfile(src, tmp)
        if sha_file(tmp) != sha:
            raise Refused(409, "The copy of the PDF didn't match the original, so the new run wasn't started.")
        os.rename(tmp, dst)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return dst


def take_back(s, p):
    """A PDF that was never run back into the upload list (a saved batch's "Remove from batch", or its Move to Trash): its
    own name, numbered when the name is taken ("name-2.pdf", as an upload is), never replacing a file. Returns the path."""
    with _uploads_lock(s['uploads']):
        return take_back_locked(s, p)


def take_back_locked(s, p):
    """take_back() for a caller that holds the uploads lock already."""
    U = s['uploads']
    name = os.path.basename(p)
    stem = name[:-4]
    n = 1
    while True:
        final = os.path.join(U, name if n == 1 else f'{stem}-{n}.pdf')
        try:
            os.link(p, final)
            break
        except FileExistsError:
            n += 1
    os.remove(p)
    note = p[:-4] + '.json'
    if os.path.isfile(note) and not os.path.exists(final[:-4] + '.json'):
        try:
            os.rename(note, final[:-4] + '.json')
        except OSError:
            pass
    _seed(s, p, final)
    return final


# ------------------------------------------------------------------ OCR languages (New Run, New Batch)
# Each choice is shown only when every Tesseract pack it names is installed. English is the default; nothing is guessed.
OCR_CHOICES = [
    ('eng', 'English'),
    ('chi_tra+eng', 'Chinese (Traditional) and English'),
    ('chi_sim+eng', 'Chinese (Simplified) and English'),
    ('jpn+eng', 'Japanese and English'),
    ('jpn_vert+jpn+eng', 'Japanese (vertical text) and English'),
    ('kor+eng', 'Korean and English'),
    ('mri+eng', 'Hawaiian or Māori and English'),  # #121: Tesseract has no Hawaiian pack; Māori's reads the kahakō
    ('vie+eng', 'Vietnamese and English'),
    ('tgl+eng', 'Tagalog and English'),
    ('fra+eng', 'French and English'),
    ('deu+eng', 'German and English'),
    ('spa+eng', 'Spanish and English'),
]


def ocr_choices(installed):
    have = set(installed or [])
    return [(v, n) for v, n in OCR_CHOICES if all(x in have for x in v.split('+'))] or [('eng', 'English')]


def installed_langs(s):
    from . import checks, config

    rc, t = checks._run(['tesseract', '--list-langs'], config.child_env(s), timeout=30)
    return [l.strip().split('/')[-1] for l in (t or '').splitlines()[1:] if l.strip()] if rc == 0 else []
