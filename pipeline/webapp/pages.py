"""webapp/pages.py: a run's report page as the app shows it (Patrick, #223 07): built from that run's own record.json and
review.md with the current code, instead of the review.html stored in the run, so an old run gets the new page too.

    page(R, J, log)  ->  the page's HTML, or None: serve the stored review.html, as before

Nothing is written into the run folder: the built page is kept in the app's own folder (J, runs/.app/pages/), one file
per run folder, and built again only when its key changes. The key: the sha256 of record.json, review.md and the stored
review.html (every change that rebuilds the run's own page today, a recorded evaluation for one, rewrites that file),
the names, sizes and times of the files under release/ and reviews/sessions/, the report code's version (report_html.py,
lib/, review/'s .py, .css and .js files, read once when the app starts), and for an edited copy the earlier run's record.json
and intake.json (review/editedocr.py works an older copy's OCR text approval out from them).

Lock: the run's record lock (lib/runlock.py), as for today's rebuilds, when <run>/.record.lock already exists. Taking it
when it doesn't would create that file in the run, so then the files are read without it; either way, the record's and
review.md's sha256 are read again after the build, and a page built while either changed is dropped (the stored page is
served; the next request builds it). Busy: the stored page, with a note in the app's log. A run the current code can't
draw (a record without `sections`, or with an older `sections_version`, or any error while building) keeps its stored
review.html, with a note in the app's log, never an error on the page."""

import os, json, hashlib, threading, tempfile
from lib import editlinks, runlock
from lib import release as REL

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
_VERSION = None
_mutex = threading.Lock()  # one build per run folder at a time in this app


def code_version():
    """The report code's version: sha256 over report_html.py and lib/'s, review/'s .py, .css and .js files."""
    global _VERSION
    if _VERSION is None:
        h = hashlib.sha256()
        files = [os.path.join(_HERE, 'report_html.py')] + sorted(
            os.path.join(d, f)
            for sub in ('lib', 'review')
            for d, _, fs in os.walk(os.path.join(_HERE, sub))
            for f in fs
            if f.endswith(('.py', '.css', '.js')) and '__pycache__' not in d
        )
        for f in files:
            with open(f, 'rb') as fh:
                h.update(os.path.relpath(f, _HERE).encode() + b'\0' + fh.read() + b'\0')
        _VERSION = h.hexdigest()[:16]
    return _VERSION


def _sha(p):
    try:
        with open(p, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _listing(R, sub):
    out = []
    for d, _, fs in os.walk(os.path.join(R, sub)):
        for f in sorted(fs):
            try:
                st = os.stat(os.path.join(d, f))
            except OSError:
                continue
            out.append(f'{os.path.relpath(os.path.join(d, f), R)}:{st.st_size}:{st.st_mtime_ns}')
    return sorted(out)


def _earlier(R):
    P = (editlinks.parent(REL.run_dir_of(R)) or {}).get('run')
    return [_sha(os.path.join(P, *f)) or '-' for f in (('record.json',), ('_intake', 'intake.json'))] if P else []


def key(R):
    """The page's key, or None when record.json or review.md can't be read."""
    rec, md = _sha(os.path.join(R, 'record.json')), _sha(os.path.join(R, 'review.md'))
    if not rec or not md:
        return None
    parts = (
        [rec, md, _sha(os.path.join(R, 'review.html')) or '-', code_version()]
        + _listing(R, 'release')
        + _listing(R, os.path.join('reviews', 'sessions'))
        + _earlier(R)
    )
    return hashlib.sha256('\n'.join(parts).encode()).hexdigest()


def cache_paths(R, J):
    d = os.path.join(J, 'pages')
    n = hashlib.sha256(os.path.realpath(R).encode()).hexdigest()[:24]
    return d, os.path.join(d, n + '.html'), os.path.join(d, n + '.key')


def _build(R, J, k, log):
    """Draw the page into the app's folder; True when it was drawn from the files the key names."""
    import report_html as H
    from lib import sections as SEC

    with open(os.path.join(R, 'record.json'), encoding='utf-8') as f:
        rec = json.load(f)
    if not rec.get('sections') or rec.get('sections_version') != SEC.VERSION:
        log(
            f'{R}: report page not built with the current code (its record has no `sections` of version {SEC.VERSION}); the stored page is shown'
        )
        return False
    d, html_p, key_p = cache_paths(R, J)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix='.html')
    os.close(fd)
    try:
        H.review_html(R, rec, None, None, out=tmp)
        if key(R) != k:  # a file changed while it was drawn: drop it
            log(f'{R}: report page not kept (the run changed while it was built)')
            return False
        os.replace(tmp, html_p)
        tmp = None
        with open(key_p + '.tmp', 'w', encoding='utf-8') as f:
            f.write(k)
        os.replace(key_p + '.tmp', key_p)
        return True
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def page(R, J, log=lambda m: None):
    """The report page of run folder R (or a previous result's folder) as the current code draws it, or None."""
    try:
        k = key(R)
        if k is None:
            return None
        _, html_p, key_p = cache_paths(R, J)
        with _mutex:
            try:
                with open(key_p, encoding='utf-8') as f:
                    hit = f.read() == k
            except OSError:
                hit = False
            if not hit:
                if os.path.exists(os.path.join(R, runlock.NAME)):
                    try:
                        with runlock.record_lock(R, runlock.REQUEST_WAIT):
                            ok = _build(R, J, k, log)
                    except runlock.Busy:
                        log(f'{R}: report page not built (the run is busy); the stored page is shown')
                        return None
                else:
                    ok = _build(R, J, k, log)
                if not ok:
                    return None
            with open(html_p, encoding='utf-8') as f:
                return f.read()
    except Exception as e:  # never an error on the page: the stored file, and a note
        log(f'{R}: report page not built with the current code ({type(e).__name__}: {e}); the stored page is shown')
        return None


def overview(R, text, log=lambda m: None):
    """review.md's text as the app shows it: an older run's "Overview" counted as its report page counts today (#227), so the
    two agree, and so is an edited copy's from before it took the OCR text approval over (#224). The file is not changed; a run whose stored numbers are current, or that the current code can't draw, is shown as it is."""
    import report_html as H
    from lib import glance as G, sections as SEC
    from review import ocrcover as C

    try:
        with open(os.path.join(R, 'record.json'), encoding='utf-8') as f:
            rec = json.load(f)
        if (
            (rec.get('glance') or {}).get('schema') == G.SCHEMA
            and C.current(R, rec) is rec
            or rec.get('sections_version') != SEC.VERSION
        ):
            return text
        return G.replace_block(text, G.glance_md(H.glance_of(R, rec)))
    except Exception as e:
        log(f'{R}: review.md shown as stored ({type(e).__name__}: {e})')
        return text
