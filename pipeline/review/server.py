"""review/server.py: the review page, served on this computer only (127.0.0.1). Python's standard library, no new packages.

Routes (all call review/core.py; a later front end can replace this file and page.html without touching the pipeline):
    GET  /                       the page, with review_items.json built in
    GET  /review_pages/…  /_audit/figures/…  /_audit/ocr_words/…   page images, figure crops, OCR word sheets
                                 (nothing else in the run folder is served: the files are listed when the server starts, and a
                                 request path is only looked up in that list, never joined onto a folder). A page image is
                                 rendered the first time it is asked for; large_<nnn>.png is PDF page n at 200 dpi, for a page opened larger.
    GET  /word/<id>.png          one OCR word cut from its word sheet (the image the AI read)
    GET  /result/review.html …   files the caller lists (files=): a reopened review links the run's current result
    POST /save    {reviewer, decisions, additions, session_name, session_notes, saved_at}  → saved to review_decisions.json;
                                 returns problems (core.problems: what the check would drop and additions refused, each with
                                 the card it belongs to) and gaps (no H1, figures without alt): the Finish dialog's check.
                                 Refused once Finish has started
    POST /keep    the same body → saved to review_decisions.json only: the page's auto-save, about a second after each
                                 change (the browser's copy stays as a backup); refused once Finish has started; a draft
                                 older than the one on disk (saved_at) is not written. Returns problems and the gaps still open,
                                 so each field is marked as it is saved.
                                 /save and /keep also return each section move as reviewed (the AI's, changed or not, and added ones): its preview, in the
                                 order the executor makes them and with the reviewed text rules (move_previews: {card id: preview})
                                 /save, /keep, /draft and /finish name the saved version the page started from (base) and the window
                                 (win): when another window has saved since, nothing is written, and the answer is that version
                                 ({moved: true, saved, base}), which the page joins its own changes onto and sends again. Each write is
                                 answered with its version (base). A page that names none is handled by saved_at alone. They also carry the
                                 choices that differ between two windows and that nobody has decided yet (two_windows: {open: [{key, now}]},
                                 core.two_windows_record), kept with the draft
    POST /draft   the same body as /keep → kept as /keep does, then a draft PDF built from it in the background (202):
                                 the same check as Finish, then apply.py, into this server's own temporary folder (removed
                                 when the server stops; nothing in the run folder or reviews/ is written). One at a time;
                                 refused once Finish has started
    GET  /draft                  the draft's state: {state: idle | building | ready | failed, elapsed | seconds, basis (the
                                 saved_at it was built from), result: {problems (as /keep's, for this draft), moves, rejected,
                                 failed, dropped, corrections (of the OCR text, not attached: page, why, do)}, error}
    GET  /draft.pdf              the draft, once ready, as <book>_draft.pdf (a download). Always the one fixed file
    POST /finish  {…, accept_unreviewed, gaps_ack}            → review.json and the reviewed workorder.json; the server stops.
                                 Not finished yet: 200 with needs: "invalid" (and problems) while a card's choice would be
                                 dropped (problems' unplaced never blocks), needs: "differences" while two windows hold different
                                 choices, needs: "waiting" while another window has yet to answer with its own, for JOIN_WAIT seconds
                                 after its last sign (GET /version?typing=<window>), needs: "unreviewed" (and the list) while
                                 items are unreviewed, or needs: "gaps" while a gap has no reason, unless the body accepts
                                 them (a normal step of the flow, so not an HTTP error the browser logs)
    GET  /ocr/text/<n>.json      the text of PDF page n, for the OCR Text section: only pages the section can show
                                 (review/ocr.py showable_pages), from an exact-path list made at start; with `flow`, the same text in
                                 drawing order, which a correction starts from (#210), and with `since`, the words changed since an
                                 approval that no longer covers the page (#224)
    POST /ocr-verdict {verdict, reviewer, reason, pages, reads, to, close}  → review/ocr.py record(): written at once, on its
                                 own (not with Finish), dated the day it is recorded. close (OCR-only mode, Finish OCR review):
                                 the server stops once it is written
    POST /ocr-correction {page, text, reviewer, remove}  → review/ocr.py record_correction() (#210): a page's text as the
                                 reviewer typed it from the scan (or, remove: taken back), written at once, on its own, as a
                                 verdict is; the text it was made from is read here (Text.flow; #224: the finished PDF's
                                 or, in a first review, the draft's, box_text()), never sent by the page, which says only which text it showed (flow_id)
                                 and which saved correction (mark, '' for none): refused when another window changed either since.
                                 Finish review's apply writes it into the OCR text (#215)
    GET  /no-text                the scanned pages without OCR text and the decision about each, as recorded now: {no_text}
    GET  /heading-groups         "Lines That Look Like Headings" (lib/headgroups.py): {state: ready | preparing | failed | none, groups}. A run that
                                 was finished before the audit kept its lines is read again in the background, once
    GET  /heading-lines?page=n   the lines of PDF page n that a person may start a group from, each with the reason when it can't be one
    GET  /read-parts?id=…&id=…   "Tables and Lists – Converted to Text" (#227, lib/flatgroups.py): what is read of these tables and lists, in
                                 order, and where it stands: {id: {parts, vis}}, only for those that stand in a group
    GET  /suggested-groups       "Suggested Groups" (lib/c2groups.py): {state: ready | preparing | failed | none, groups, outline, presses}
    GET  /suggested/<name>.png   a picture of one of their rows: the files that list names, from an exact-path list
    POST /suggested {base, win, action, group, token, rows, …}  → one press of a group's button (action: approve or reject), checked against the saved choices as a whole and written at
                                 once, or refused with the reason (refused, code). Either way the answer holds the saved choices (saved, base)
    POST /suggested-undo {base, win, press}  → one press taken back, but for the rows a person decided by hand since: {undone, stay, saved, base}
    POST /heading-find {obj}     "Find lines that look like this one": {card} (one of the groups, or a new one), or {none: why}. Nothing is written
    POST /no-text {pages, choice, picture, heading, reviewer, marks, sheet, one_by_one} or {pages, remove, …}  → a person's decision about scanned pages
                                 without OCR text, or taking it back (review/ocr.py record_no_text); at once, on its own, like a verdict
    POST /close                  OCR-only mode (review_ocr.py --serve): Close without a verdict, the server stops

Every request passes a gate: once the server is stopping (Ctrl+C, Stop, Finish done) a new one is refused, and serve()
returns only after every request already inside has ended (a request that stalls gives up after 30 s, the handler's
socket timeout), so a write is never cut off between its files, and no page
image is still being rendered by PDFium when the process ends (that crashed it on exit, code 139).

Modes: the work-order review (review_items.json in R; the first review serves the run folder, a reopen serves
reviews/), and the OCR-only page (data= given, no decisions). run_dir is the run folder (for the OCR verdict and text).

Requests must come from the page itself: the Host must be this server's, and a POST must be JSON from the same origin,
so another web page open in the browser cannot submit a review (a plain form or a no-cors fetch cannot send JSON). Every
response forbids framing (X-Frame-Options: DENY, CSP frame-ancestors 'none'), so another page cannot show this one in a
frame and trick a click on Finish.
"""

import os, re, json, hashlib, time, shutil, secrets, subprocess, datetime, tempfile, threading, webbrowser, mimetypes, urllib.parse, collections
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from collections.abc import Callable
from typing import Any
from . import core, acrobat as AC, ahead, boxes as BX, leftasis, restorelines, theme as TH
from lib import autoclear, c2groups, flatgroups, headgroups, morenumbers, ocrfix, runlock
from .workers import Workers
from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'page.html')
PALETTE = os.path.join(os.path.dirname(PAGE), 'palette.css')


def in_look(page):
    """An HTML page (text, or a file's bytes) in the light or dark look chosen on the app's Settings page; as it is with no
    choice, or when the app didn't start this server (theme.py). A run's review.html made before palette.css knew the
    choice gets today's colours after its own."""
    look = TH.read(os.environ.get('APP_THEME_FILE'))
    if not look:
        return page
    if isinstance(page, bytes):
        page = page.decode('utf-8', 'replace')
    if ':root[data-theme="dark"]' not in page:
        with open(PALETTE, encoding='utf-8') as f:
            page = page.replace('</head>', '<style>\n' + f.read() + '</style></head>', 1)
    return TH.dress(page, look)


SERVED = ('figures', 'ocr_words')  # folders under _audit/ whose files the page shows
FIRST_PAGE_WAIT = 20  # seconds the heavy jobs wait for the first page to be sent; a tab that never opens doesn't hold them back for good
QUIET, QUIET_WAIT = 1, 6  # then until no request came for QUIET seconds, at most QUIET_WAIT: the page images come first
CLOSE_WAIT = 5  # seconds the background work has to end when the server closes (its processes are stopped first)
FAILED_RETRY = 60  # seconds before a box build that failed is tried again (review 15 L2)
JOIN_WAIT = 30  # how long "Finish review" waits for a window that was told of another one's save and is silent since (it may have been closed)
MAX_BODY = 256 << 20  # the largest POST body read (a long book's choices are a few MB)


class Server(ThreadingHTTPServer):
    """The default listen queue is 5. While PDFium renders the first page images the accept loop stalls, a page full of
    cards overflows the queue, and the browser gets a reset connection: a broken thumbnail until something asks again."""

    request_queue_size = 128


PRELOAD = os.environ.get('PLACES_PRELOAD', '1') != '0'  # round 22: off only to measure without it


class Foreground:
    """Round 22 (Patrick, item 10): page images, Acrobat boxes and searches always come first. Every request to the server
    (page images and searches among them) and the boxes worked out in the background hold this while they work (`with
    fg:`, counted, so they may nest); the places preload calls wait_idle() before each page it reads, so it reads only
    while none is under way and never delays one by more than the page in hand."""

    def __init__(self) -> None:
        self.n, self.cv, self.last = 0, threading.Condition(), time.monotonic()

    def __enter__(self):
        with self.cv:
            self.n += 1
        return self

    def __exit__(self, *exc):
        with self.cv:
            self.n -= 1
            self.last = time.monotonic()
            self.cv.notify_all()

    def wait_quiet(self, seconds: float, limit: float, stop: Callable[[], bool]) -> None:
        """Returns once nothing has been under way for `seconds`, after `limit` seconds, or when stop() says so."""
        end = time.monotonic() + limit
        with self.cv:
            while time.monotonic() < end and not stop():
                left = seconds if self.n else self.last + seconds - time.monotonic()
                if left <= 0:
                    return
                self.cv.wait(min(left, 0.2))

    def wait_idle(self, stop=None):
        """Returns once nothing is under way, or at once when stop() says so (review 23 L2: a search closed meanwhile)."""
        with self.cv:
            while self.n and not (stop and stop()):
                self.cv.wait(0.2)


def local_request(handler, port):
    """The request names this server as its host (no DNS rebinding) and, if it says where it comes from, the page.
    Shared with the app (webapp/server.py)."""
    hosts = {f'localhost:{port}', f'127.0.0.1:{port}'}
    origin = handler.headers.get('Origin')
    return handler.headers.get('Host') in hosts and (origin is None or origin in {f'http://{h}' for h in hosts})


def when(stamp):
    """A draft's saved_at as a moment: the browser's ISO time (2026-10-31T12:51:59.343Z) or the server's (…+00:00)."""
    return datetime.datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))


def check_return_to(url):
    """--return-to: an http URL on this computer (127.0.0.1 or localhost, with a port), so the page never sends the reviewer
    elsewhere. Returns the URL; raises ValueError."""
    u = urllib.parse.urlsplit(url)
    if (
        u.scheme != 'http'
        or u.hostname not in ('127.0.0.1', 'localhost')
        or u.username
        or u.password
        or not u.port
        or u.netloc not in (f'127.0.0.1:{u.port}', f'localhost:{u.port}')
    ):
        raise ValueError(f'only http://127.0.0.1:<port>/… or http://localhost:<port>/… is accepted, not {url!r}')
    return url


DRAFT_PREFIX = 'review-draft-'


def sweep_drafts():
    """Remove the draft folders of review servers that ended without removing their own (killed): each holds the pid
    of the server that made it. A folder whose pid file can't be read is left alone."""
    top = tempfile.gettempdir()
    for n in os.listdir(top):
        d = os.path.join(top, n)
        if not n.startswith(DRAFT_PREFIX) or not os.path.isdir(d) or os.path.islink(d):
            continue
        try:
            pid = int(open(os.path.join(d, 'pid'), encoding='utf-8').read().strip())
        except (OSError, ValueError):
            continue
        try:
            os.kill(pid, 0)
            continue  # still running
        except ProcessLookupError:
            pass
        except (PermissionError, OverflowError):
            continue
        shutil.rmtree(d, ignore_errors=True)


_SHA = {}


def AC_sha(path):
    """A file's sha256, kept while its size and time stay the same (#143: the boxes are bound to the file they came from)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    k = (path, st.st_size, st.st_mtime_ns)
    if k not in _SHA:
        from lib import langboxes as LB

        _SHA[k] = LB.sha256(path)
    return _SHA[k]


def draft_name(book):
    """The draft's download name: the book's file name with _draft.pdf, and nothing a header could misread."""
    stem = os.path.splitext(os.path.basename(str(book or '')))[0]
    stem = re.sub(r'[^\w.\- ]+', '_', stem).strip(' ._') or 'book'
    return f'{stem}_draft.pdf'


SWITCH = 0.0005  # round 22 (item 10): Python's thread switch interval while the page is served (the default is 0.005 s)


def serve(*a, **k):
    """The review server (_serve). While it runs, Python hands the interpreter between threads every 0.5 ms, not every
    5 ms: a search's many short pdfium and pikepdf calls otherwise wait up to 5 ms each for the Acrobat boxes' thread
    (round 22: on cadaverous a "Places" fold opened while the boxes were worked out took 35 s, 16 s at 0.5 ms; the boxes
    took as long either way)."""
    import sys

    was = sys.getswitchinterval()
    sys.setswitchinterval(SWITCH)
    try:
        return _serve(*a, **k)
    finally:
        sys.setswitchinterval(was)


def _serve(
    R,
    date,
    port=8765,
    open_browser=True,
    files=None,
    return_to=None,
    run_dir=None,
    lock_held=False,
    data=None,
    wo=None,
    reviewer_default=None,
    start_at_once: bool = False,
):
    """files: {url: path} served as they are, beside the review's own (review_workorder.py --reopen: the current result).
    return_to: the app's run page, which the page goes to after Finish and links back to. run_dir: the run folder (default
    R). lock_held: this process holds the run's reviews/.lock (a reopen, the OCR-only page). data (with wo, the work order
    whose OCR-word readings the OCR section shows): the OCR-only page, which has no decisions. reviewer_default: the name the
    Reviewer box starts with when no name was saved (#87: the app's Settings page, through --reviewer-default).
    start_at_once: the heavy jobs (heavy()) start with the server and don't wait for the first page, for a test or a measurement."""
    from . import ocr as O, hawaiian as HW, sessions as S

    R = os.path.abspath(R)
    run_dir = os.path.abspath(run_dir or R)
    if return_to:
        check_return_to(return_to)
    ocr_only = data is not None
    if ocr_only:
        ai = None
    else:
        data = core.load(os.path.join(R, 'review_items.json'))
        ai = core.load(os.path.join(R, 'workorder.ai.json'))
        if data is None or ai is None:
            raise SystemExit(f'{R} is not waiting for a review (no review_items.json / workorder.ai.json)')
    items = data['items']
    digest = core.load(os.path.join(R, '_audit', 'digest.json'), {}) or {}
    if ocr_only and not digest:
        digest = core.load(os.path.join(S.P(run_dir)['audit'], 'digest.json'), {}) or {}  # the kept digest, if any
    if not ocr_only and core.add_suggested(
        data, ai, digest, core.pidgin_contexts(R, data.get('pdf'), ai.get('language_parts'))
    ):  # #227 (291)
        core.save(
            os.path.join(R, 'review_items.json'), data
        )  # finishing and "Review again" read the cards from the file
    core.pages_to_render(items, data.get('pages', 0))  # also for runs prepared before every card had page images
    if not ocr_only and 'addable' not in data:
        data['addable'] = core.addable(ai, digest)
        data['add_kinds'] = core.ADD_KINDS
    if not ocr_only:
        data['groups'] = {
            str(n): name for n, name in core.GROUPS.items()
        }  # #227 (326): a review prepared earlier shows today's section names
        core.unreadable_scans_again(data, ai, digest)  # #227 (234r F1): also for reviews prepared before these notes
        core.alt_quote_notes(R, items, digest)  # #227: and before a quoting alt text could be kept
        S.add_names(run_dir, data)  # who made the choices carried on, and when
    # review 25 A, E (Patrick's rule): the places a tag can't reach, exact from the current result (as box_source: run_dir
    # differs from R), else predicted; one walk of the tag tree, for the rows and the search (N2)
    untag = (
        ahead.untaggable(R, run_dir, data, ai, digest, items)
        if not ocr_only
        else {'result': False, 'exact': False, 'runs': {}, 'rows': {}, 'added': {}}
    )
    core.mark_untaggable(items, untag)
    if not ocr_only:
        core.mark_spoken(items, R, run_dir)  # #180 L5: where each spoken text went, from the result
    adds = data['addable']
    for t in adds.get(headgroups.KIND) or []:
        t.setdefault(
            'sha', headgroups.sha(t['offer']['lines'])
        )  # #227: a review prepared before a group could be left as it is
    fg = Foreground()  # round 22 (item 10): page images, Acrobat boxes and searches under way
    form_search, form_lock = (
        {},
        threading.Lock(),
    )  # "Add a word form" (#176 round 08, item 13): the PDF opens at the first search

    def word_search():
        with form_lock:
            if 's' not in form_search:
                form_search['s'] = core.word_form_search(R, run_dir, data, ai, digest, items, untag=untag)
                form_search[
                    's'
                ].pdfium_lock = render_lock  # final round: one pdfium user at a time with the page images
                form_search['s'].fg = fg  # round 22: its preload gives way to the foreground work
            return form_search['s']

    class Forms:  # what add_entries checks an added word form against: asked only when there is one
        def find(self, form):
            return word_search().find(form)

    forms = None if ocr_only else Forms()
    flat_groups = (
        [] if ocr_only else flatgroups.groups(items, digest)
    )  # #227 (319, 331): decided in their rows, without a card of their own
    flat_ids = {r[0] for g in flat_groups for r in g['rows']}
    in_group = {it['id']: it['ai']['obj'] for it in items if it['id'] in flat_ids}
    auto = (
        {} if ocr_only else core.auto_rows(R, data, ai, digest, run_dir)
    )  # wave C2: what the PDF itself proves, applied without a choice until a person takes it over
    may_take_over = {it['id'] for it in data.get('items') or []} | {
        morenumbers.PROVEN_ID
    }  # also while nothing proves them: a start without the proof loses no "Decide this yourself"
    if not ocr_only:
        data['word_forms_addable'] = bool(data.get('pdf')) and os.path.isfile(data.get('pdf') or '')
    # one review in several windows (302): each save names the version of review_decisions.json it started from. A version is
    # this review's mark and the file's; `writes`: the version each write left and the window that made it, oldest first
    # (under write_lock), so a window's own request that comes late is told from another window's save
    if (
        not ocr_only
        and (data.get('session') or {'first': True}).get('first')
        and not os.path.exists(os.path.join(R, 'review_decisions.json'))
        and (first := core.carried_start(items))
    ):  # an edited PDF whose title approval still holds starts with it
        core.save(
            os.path.join(R, 'review_decisions.json'),
            {
                'reviewer': '',
                'decisions': first,
                'additions': [],
                'saved_at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
            },
        )
    this_review = hashlib.sha256(f'{os.path.realpath(R)}|{(data.get("session") or {}).get("id")}'.encode()).hexdigest()[
        :12
    ]
    writes = []
    joining = {}  # window -> when it was told of another window's save and has not answered yet (under write_lock)

    def saved_now():
        """The saved choices and their version, both from the same bytes."""
        p = os.path.join(R, 'review_decisions.json')
        raw = open(p, 'rb').read() if os.path.exists(p) else b''
        return (json.loads(raw) if raw else None) or {}, this_review + '.' + hashlib.sha256(raw).hexdigest()[:16]

    def put(doc, before, win):
        """The one write of the draft. before: the version on disk until now. The caller holds write_lock."""
        core.save(os.path.join(R, 'review_decisions.json'), doc)
        joining.pop(win, None)
        if not writes or writes[-1][0] != before:
            writes.append((before, None))  # where the first write started, or a file changed elsewhere
        writes.append((saved_now()[1], win))

    def moved(base, win):
        """Whether another window has saved since the version a request started from. The caller holds write_lock."""
        if not base:
            return False
        now = saved_now()[1]
        if base == now:
            return False
        at = max((i for i, (v, _) in enumerate(writes) if v == base), default=None)
        after = [w for _, w in writes[at + 1 :]] if at is not None else []
        return not after or writes[-1][0] != now or any(w != win for w in after)

    done = threading.Event()
    finishing = threading.Event()
    result = {}
    lang_ctx = {}  # the language rows' sentences, read once when a fold first opens (#118)

    def italic_of(key):
        """Round 30: a word form's italics as printed (core.form_italics), read from the PDF once per form; None when the PDF's
        text can't be searched here."""
        if ocr_only or not data.get('word_forms_addable'):
            return None
        cache = lang_ctx.setdefault('italics', {})
        if key not in cache:
            try:
                cache[key] = core.form_italics(ai.get('language_parts'), key, word_search())
            except Exception:
                cache[key] = None
        return cache[key]

    def correction_rows():
        """#215 part 2: the "Found in OCR Corrections" rows (words only a person's correction of the OCR text holds), found
        again from the run's corrections: when the page opens and after each correction is saved, edited or removed. They
        join the AI's work order in memory only (Finish applies them with the person's decisions); a decision kept for a
        row found again keeps its place (the row's id is its form key). The search and its row places start afresh."""
        if ocr_only:
            return
        core.drop_correction_rows(ai)
        data['items'][:] = [
            it
            for it in data['items']
            if not (it.get('kind') == core.LANG_KIND and (it.get('context') or {}).get('found_in'))
        ]
        try:
            found = core.correction_forms(
                data.get('pdf'),
                [{'page': p, **c} for p, c in sorted(core.corrections_now(run_dir).items())],
                ai.get('language_parts'),
                (ai.get('document') or {}).get('lang'),
            )
        except Exception:
            found = []  # the rows are a help, never a reason the page can't open
        core.add_correction_rows(ai, found)
        new = core.correction_items(ai, digest) if found else []
        core.mark_correction_untaggable(new, ai, untag)
        data['items'].extend(new)
        with form_lock:
            s_ = form_search.pop('s', None)
        if s_ is not None:
            try:
                s_.close()
            except Exception:
                pass
        lang_ctx.pop('italics', None)

    correction_rows()
    render_lock = threading.Lock()  # pdfium is not thread-safe: one page image at a time
    write_lock = (
        threading.Lock()
    )  # every write of this server, one at a time (auto-save, the Finish check and Finish can race)
    gate = threading.Condition()
    inside = {'n': 0, 'closed': False}  # POSTs under way; closed: the server is stopping
    draft = {'state': 'idle'}  # Build a draft PDF: its state
    draft_lock = threading.Lock()
    jobs = Workers()  # the threads and processes that work in the background, for an orderly end (close_down())
    draft_dir = None
    if not ocr_only:
        draft_dir = tempfile.mkdtemp(prefix=DRAFT_PREFIX)
        with open(os.path.join(draft_dir, 'pid'), 'w', encoding='utf-8') as f:
            f.write(str(os.getpid()))
    draft_pdf = os.path.join(draft_dir, 'draft.pdf') if draft_dir else None
    # #143: the review copies (their own folder, one write at a time) and the boxes, worked out once per PDF in the background
    copies = AC.Copies(draft_dir) if draft_dir else None
    bx = {'cache': {}, 'busy': set(), 'failed': {}, 'rects': {}}
    bx_lock = threading.Lock()  # failed: key -> when (review 15 L2)   # rects: per input sha256 (review 13 M1)

    def lang_places(lp, every_row=False):
        """{form key: {'form', 'lang', 'rows'}} from a work order's language_parts: the forms it tags (every row's form for
        the dashed boxes, with the language the AI or the person gave it)."""
        from lib import langreq

        lp = lp if isinstance(lp, dict) else {}
        forms = lp.get('forms') or []
        keys = {(it.get('context') or {}).get('form_key') for it in items if it.get('kind') == core.LANG_KIND}
        out = {}
        for pg, segs, fi in langreq.rows(lp):
            if not (0 <= fi < len(forms)):
                continue
            f = forms[fi]
            k = f.get('key') or f'form{fi}'
            if f.get('decided') in ('untagged', 'remove') and not f.get('tag'):
                continue  # round 12: left untagged by the reviewer
            if not (f.get('tag') and f.get('lang')) and not (every_row and k in keys):
                continue
            if f.get('tag') and not langreq.picked_ok(f, pg, segs):
                continue  # round 18: a place a person left out of a varying form
            out.setdefault(
                k, {'form': f.get('form') or '', 'lang': f.get('lang') if f.get('tag') else None, 'rows': []}
            )['rows'].append((pg, [tuple(x) for x in segs]))
        return out

    def draft_now():
        """The draft's state when it is built and holds the choices on disk, else None."""
        with draft_lock:
            d = {k: v for k, v in draft.items()}
        on_disk = (core.load(os.path.join(R, 'review_decisions.json'), {}) or {}).get('saved_at')
        return (
            d
            if d.get('state') == 'ready'
            and draft_pdf
            and os.path.isfile(draft_pdf)
            and d.get('basis')
            and d.get('basis') == on_disk
            else None
        )

    box_texts = {}  # #224: {page: {its fingerprint: a draft's text a correction box was given}}

    def box_text(n):
        """#224: review/ocr.py opening(), in a first review with the draft PDF of the saved choices for the finished one."""
        d = None if ocr_only or os.path.isfile(os.path.join(run_dir, 'record.json')) else draft_now()
        if d:
            try:
                got = O.opening(run_dir, n, {'pdf': draft_pdf, 'held': d['held'], 'whole': d['whole']})
            except Exception:
                got = O.opening(run_dir, n)  # another draft is being built over it
        else:
            got = O.opening(run_dir, n)
        if d and got[0]:
            box_texts.setdefault(n, {})[ocrfix.sha(got[0])] = got[0]
        return got

    def box_source():
        """Where the boxes come from now (01 §2.2): the draft when it was built from the choices on disk, else the current
        result (Review again), else the review's input PDF (dashed, at the recorded places)."""
        if ocr_only:
            return None
        d = draft_now()
        if d:
            return {
                'kind': 'draft',
                'pdf': draft_pdf,
                'places': lang_places(d.get('lang_parts')),
                'at': d.get('built_at'),
            }
        rec = core.load(os.path.join(run_dir, 'record.json')) if run_dir != R else None
        out = ((rec or {}).get('document') or {}).get('output')
        if rec and out and os.path.isfile(os.path.join(run_dir, out)):
            return {
                'kind': 'result',
                'pdf': os.path.join(run_dir, out),
                'places': lang_places((rec.get('workorder') or {}).get('language_parts')),
            }
        # round 12 (Patrick): before a draft, the dashed boxes follow the review's choices as they stand (saved): the AI's
        # forms with "Change Language" and "Leave untagged" applied, and the added word forms; keyed by the saved choices
        sv = core.load(os.path.join(R, 'review_decisions.json'), {}) or {}
        basis = sv.get('saved_at') or ''
        with bx_lock:
            hit = bx.get('input_places') if bx.get('input_basis') == basis else None
        if hit is None:
            try:
                d = sv.get('decisions') if isinstance(sv.get('decisions'), dict) else {}
                a = (
                    [x for x in sv.get('additions') or [] if isinstance(x, dict)]
                    if isinstance(sv.get('additions'), list)
                    else []
                )
                wo = core.apply_decisions(ai, items, d)
                if any(x.get('kind') == 'language_form' for x in a):
                    core.add_entries(wo, a, adds, '', forms=forms)
                hit = lang_places(wo.get('language_parts'), every_row=True)
            except Exception:
                hit = lang_places((ai or {}).get('language_parts'), every_row=True)  # the AI's, as before
            with bx_lock:
                bx['input_places'], bx['input_basis'] = hit, basis
        return {'kind': 'input', 'pdf': data.get('pdf'), 'places': hit, 'basis': basis}

    def boxes_key(src):
        return (src['kind'], src['pdf'], AC_sha(src['pdf']), src.get('basis') or '')

    def boxes_work(src, key):
        with fg:
            _boxes_work(src, key)  # round 22: the places preload waits while the boxes are worked out

    def boxes_started(p: subprocess.Popen) -> None:
        jobs.hold('boxes', p)

    def boxes_wanted(key: tuple) -> bool:
        """Whether boxes that were just worked out are still those of the PDF and the choices as they are now: a later result of the same kind is never replaced
        by an earlier one that took longer."""
        if jobs.closing():
            return False
        src = box_source()
        return not src or src['kind'] != key[0] or not src.get('pdf') or boxes_key(src) == key

    def _boxes_work(src, key):
        try:
            t = time.time()
            rc, lk = (
                kept_rects(key[2]) if src['kind'] == 'input' else ({}, threading.Lock())
            )  # review 13 M1: the input's boxes per place, kept per sha256
            with lk:  # review 15 M1, review 17 M1: the lock guards the kept dict only
                known = {**rc, BX.FRAMES: dict(rc.get(BX.FRAMES) or {})}
            res, new = BX.apart(
                src['kind'], src['pdf'], data.get('pdf'), src['places'], known, draft_dir, boxes_started
            )
            with lk:
                rc.setdefault(BX.FRAMES, {}).update(new.pop(BX.FRAMES))
                rc.update(new)
            res['seconds'] = round(time.time() - t, 1)
            res['sha256'] = key[2]
            if not boxes_wanted(key):
                return
            with bx_lock:  # one result of each kind: an older basis's, or an older draft's, is dropped
                for k in [k for k in bx['cache'] if k[0] == key[0] and k != key]:
                    del bx['cache'][k]  # (review 15 L1)
                bx['cache'][key] = res
        except Exception:
            with bx_lock:
                bx['failed'][key] = time.time()
        finally:
            with bx_lock:
                bx['busy'].discard(key)

    def kept_rects(sha):
        """The kept boxes of the input PDF with this sha256, and the lock every use of them holds (review 15 M1: the worker
        and a page link must not fill the same dict at once)."""
        with bx_lock:
            return bx['rects'].setdefault(sha, {}), bx.setdefault('rect_locks', {}).setdefault(sha, threading.Lock())

    def boxes(start=True):
        """(source, result or None, 'ready' | 'preparing' | 'failed' | 'none')."""
        src = box_source()
        if not src or not src.get('pdf') or not os.path.isfile(src['pdf']):
            return src, None, 'none'
        key = boxes_key(src)
        with bx_lock:
            if key in bx['cache']:
                return src, bx['cache'][key], 'ready'
            if key in bx['failed'] and time.time() - bx['failed'][key] < FAILED_RETRY:
                return src, None, 'failed'
            bx['failed'].pop(key, None)  # review 15 L2: a failed basis is tried again after a minute
            one_input = src['kind'] == 'input' and any(
                k[0] == 'input' for k in bx['busy']
            )  # review 13 M1: one worker; the next
            if key not in bx['busy'] and start and not one_input:  # poll starts the newer basis
                if jobs.start(boxes_work, src, key):
                    bx['busy'].add(key)
        return src, None, 'preparing'

    # #227: "Lines That Look Like Headings". The lines come from the audit; a run finished before it kept them has them read in the background
    hg = {'state': 'none', 'lines': None}
    hg_lock = threading.Lock()
    hg_basis = {}

    def heading_ready(lines):
        with hg_lock:
            hg['lines'] = lines
            if not adds.get(headgroups.KIND):
                adds[headgroups.KIND] = headgroups.addable(lines, was=hg_basis.get('was'), **hg_basis['of'])
            kept = saved_now()[0]
            headgroups.widen(
                adds, lines, (kept.get('additions') or []) + leftasis.groups(kept.get(leftasis.KEY)), **hg_basis['of']
            )
            hg['state'] = 'ready'

    lines_settled = (
        threading.Event()
    )  # the lines are there, or there will be none: the suggested groups are made with them

    def heading_work():
        try:
            made = core.group_lines_file(
                R,
                data.get('pdf'),
                ((ai or {}).get('source') or {}).get('sha256'),
                os.path.join(draft_dir, 'lines'),
                on_start=heading_started,
            )
        except Exception:
            made = False
        try:
            if not jobs.closing():
                heading_ready(core.group_lines(R)) if made else hg.update(state='failed')
        except Exception:
            hg['state'] = 'failed'
        finally:
            lines_settled.set()

    def heading_started(p: subprocess.Popen) -> None:
        jobs.hold('lines', p)

    if not ocr_only:
        from_ = (data.get('session') or {}).get('from')
        rec_ = core.load(os.path.join(run_dir, 'record.json')) if run_dir != R else None
        hg_basis['was'] = (
            core.load(os.path.join(S.P(run_dir)['sessions'], f'{from_}.workorder.json'))
            if from_ not in ('ai', None)
            else None
        )
        hg_basis['of'] = core.group_basis(ai, digest, rec_, hg_basis['was'])
        lines_ = core.group_lines(R)
        if lines_:
            heading_ready(lines_)
        elif os.path.isfile(data.get('pdf') or ''):
            hg['state'] = 'preparing'  # started with the page (warm_up)
    if hg['state'] != 'preparing':
        lines_settled.set()

    # #227 (wave C2): "Suggested Groups", worked out in a process of its own as the page starts and kept in _audit. A PDF edited by hand has none
    sg = {
        'state': 'none'
        if ocr_only or data.get('hand_edit') or not os.path.isfile(data.get('pdf') or '')
        else 'preparing',
        'got': {},
        'files': {},
    }

    def suggested_started(p: subprocess.Popen) -> None:
        jobs.hold('suggested', p)

    def suggested_work():
        """After the lines that look like headings, whose places the groups of headings show. Without them (they could not be read) the groups come as they are."""
        try:
            kick('heading')
            while not lines_settled.wait(0.2):
                if jobs.closing():
                    return
            A = os.path.join(R, '_audit')
            at = os.path.join(draft_dir, 'suggested.json')
            core.save(at, core.suggested_job(R, data, ai, digest, auto))
            got = c2groups.apart(at, A, suggested_started)
            if jobs.closing():
                return
            sg['files'] = {f'/suggested/{n}': os.path.join(A, c2groups.FOLDER, n) for n in c2groups.names(got)}
            sg['got'] = got
            sg['state'] = 'ready'
        except Exception:
            sg['state'] = 'failed'  # the page is whole without them: every decision has its card

    def close_down() -> None:
        """The server is stopping: no new background work, what is under way is stopped and waited for, and only then is its folder removed."""
        jobs.close()
        first_page.set()  # heavy() may still wait for it
        stop_preload()
        jobs.join(CLOSE_WAIT)
        if copies is not None:
            copies.remove()  # #143: the Windows-side copies folder (under WSL); the rest is in draft_dir
        if draft_dir:
            shutil.rmtree(draft_dir, ignore_errors=True)

    def first_check(saved):
        """15 (page changes in one step): what /keep answers for the saved choices the page starts from (its problems, the gaps
        and each move's preview), so the line beside Finish and the cards' marks come with the page; None on the OCR-only
        page, or when it can't be worked out (the page's first save then brings it, as before)."""
        if ocr_only:
            return None
        try:
            d = saved.get('decisions') if isinstance(saved.get('decisions'), dict) else {}
            a = (
                [x for x in saved.get('additions') or [] if isinstance(x, dict)]
                if isinstance(saved.get('additions'), list)
                else []
            )
            rv = str(saved.get('reviewer') or '').strip()
            drs = core.dict_rule_record(saved.get('dictionary_rule'))
            was = core.still_earlier(data.get('session'), d)
            wo = core.apply_decisions(ai, items, d, rv, was)
            if drs is not None or ((ai.get('language_parts') or {}).get('dictionary_rule') is not None):
                core.apply_dictionary_rule(wo, drs, reviewer=rv)
            core.add_entries(wo, a, adds, rv, forms=forms)  # as /keep's build()
            probs, gaps = core.problems(R, ai, items, d, a, adds, rv, set_in, forms=forms, dict_state=drs, earlier=was)
            return {'problems': probs, 'gaps': gaps, 'move_previews': core.move_previews(data, d, a, wo)}
        except Exception:
            return None

    areas = {}

    def symbols():
        """core.symbols_info with each place's printed area (vis), so the page can show its line with the drawing outlined. Without the PDF: no area."""
        gs = None if ocr_only else core.symbols_info(R, run_dir)
        with render_lock:
            todo = {p['page'] for g in gs or [] for p in g['places'] if p.get('box') and p['page']} - set(areas)
            if todo:
                try:
                    from lib import plpages

                    with plpages.pdfplumber.open(data['pdf']) as doc:
                        areas.update({n: [round(v, 1) for v in plpages.visible(doc.pages[n - 1])] for n in todo})
                except Exception:
                    areas.update(dict.fromkeys(todo))
        for p in (p for g in gs or [] for p in g['places']):
            if areas.get(p['page']):
                p['vis'] = areas[p['page']]
        leftasis.mark((data.get('hand_edit') or {}).get('targets'), gs, (digest.get('source') or {}).get('sha256'))
        return gs

    def left_now(left, reviewer):
        """The draft's "leave it as it is" choices that still fit what this page shows, for the record."""
        if not left:
            return []
        gs = symbols()
        unread = () if hg['state'] == 'ready' or adds.get(headgroups.KIND) else (headgroups.KIND,)
        with hg_lock:
            now = leftasis.offers(adds, gs, (data.get('hand_edit') or {}).get('targets'))
        return leftasis.record(left, now, reviewer, unread)

    sizes = {}
    sizes_lock = threading.Lock()

    def img_sizes():
        """15: {address: [width, height]} of every image the page can show, so each image's box is set before it arrives
        and no card grows when it loads: a page image already rendered by its file, one not rendered yet by its PDF page's
        size (pdfium renders it at that size, scale 1; read without opening the page), the figure crops and word sheets by
        their files. Worked out once (warm_up(), when the server starts)."""
        with sizes_lock:
            if not sizes:
                sizes.update(_img_sizes())
            return sizes

    def _img_sizes():
        out = {}
        from PIL import Image

        def dim(f):
            try:
                with Image.open(f) as im:
                    return list(im.size)
            except Exception:
                return None

        todo = []  # review 16 L1: each page on its own, so one bad page leaves the rest
        for n in range(1, data.get('pages', 0) + 1):
            f = os.path.join(R, 'review_pages', f'page_{n:03d}.png')
            if os.path.exists(f):  # rendered already: its file's size (no PDF needed)
                if d := dim(f):
                    out[f'review_pages/page_{n:03d}.png'] = d
            else:
                todo.append(n)
        if todo and os.path.isfile(data.get('pdf') or ''):
            with render_lock:  # pdfium is not thread-safe: page images render in other threads
                doc = None
                try:
                    import pypdfium2 as pdfium

                    doc = pdfium.PdfDocument(data['pdf'])
                    for n in todo:
                        try:
                            out[f'review_pages/page_{n:03d}.png'] = [round(x) for x in doc.get_page_size(n - 1)]
                        except Exception:
                            pass  # this page gets no box size: its card grows when the image comes, as before
                except Exception:
                    pass  # the PDF can't be opened: those pages too
                finally:
                    if doc:
                        doc.close()
        for u, (f, ct) in static.items():
            if u.startswith('/_audit/') and ct.startswith('image/') and (d := dim(f)):
                out[u[1:]] = d
        return out or {'': [0, 0]}

    warmed = threading.Event()
    WARM_WAIT = 3  # 15: GET / waits for warm_up(), at most this long, then works out what is

    # missing itself; review 16 L2: not a cap, since if warm_up() still holds sizes_lock then, img_sizes() waits for it to finish
    def warm_up():
        """15: the page's first answer carries every image's size and the first OCR pages' text, worked out here, in the
        background, as the server starts (on a 212-page book about 0.2 s for the first text, which opens the PDF), so the
        person's first open of the page doesn't wait for them."""
        try:
            img_sizes()
            first_texts(ocr_section())
        except Exception:
            pass
        finally:
            warmed.set()

    first_page = threading.Event()  # set once an answer to GET / with the page in it has been sent whole
    kick_lock, kicked = (
        threading.Lock(),
        set(),
    )  # held only to take a job's name, never while the job works and never inside another lock

    def kick(name: str) -> None:
        """Start one of the background jobs, once: by heavy(), or by the first request that needs it."""
        work = {'heading': (hg, heading_work), 'suggested': (sg, suggested_work)}[name]
        with kick_lock:
            if name in kicked:
                return
            kicked.add(name)
        if work[0]['state'] == 'preparing':
            jobs.start(work[1])

    def heavy():
        """The work that isn't needed for the page to open, once the first page was sent and its images have been asked for: the lines that look like
        headings, the suggested groups, the Acrobat boxes, then the places' text. What dead servers left behind is swept here too."""
        if not start_at_once:
            first_page.wait(FIRST_PAGE_WAIT)
            fg.wait_quiet(QUIET, QUIET_WAIT, jobs.closing)
        for name in ('heading', 'suggested'):
            kick(name)
        if jobs.closing():
            return
        try:  # #143: the boxes, ready before the first click; under WSL, copies a
            if not ocr_only:  #   stopped server left on the Windows side are swept (review 03 M4)
                boxes()
                sweep_drafts()
            if AC.platform() == 'wsl':
                AC.sweep(AC.windows_temp())
        except Exception:
            pass
        if jobs.closing():
            return
        if (
            PRELOAD and not ocr_only and data.get('word_forms_addable')
        ):  # review 25 J: also with no language rows ("Add a word form" is there)
            try:
                preload['seconds'] = (
                    word_search().preload()
                )  # round 22 (Patrick, item 10): the places' text read before the
            except Exception:
                pass  #   first "Places" fold, a page at a time, after the foreground work

    preload = {}

    def stop_preload():
        with form_lock:
            s_ = form_search.get('s')
        if s_ is not None:
            s_.close()  # the preload stops before its next page

    FIRST_TEXTS = 2  # the OCR pages whose text comes with the page: the first screen's

    def first_texts(oc):
        """15: {page: text} of the first OCR pages the OCR Text section shows (oc: ocr_section()), so they never read "Loading
        the text…" when the page opens; every other page's text is asked for when it scrolls near, as before."""
        out, can = {}, set(text_urls.values())
        for n in [p.get('page') for p in (oc or {}).get('pages') or [] if p.get('page') in can][:FIRST_TEXTS]:
            try:
                out[n] = page_text(n) or '(no text on this page)'
            except Exception:
                pass
        return out

    def draft_state():
        with draft_lock:
            d = {k: v for k, v in draft.items() if k not in ('started', 'lang_parts', 'held', 'whole')}
            if draft['state'] == 'building':
                d['elapsed'] = round(time.time() - draft['started'], 1)
            return d

    def enter():
        with gate:
            if inside['closed']:
                return False
            inside['n'] += 1
            return True

    def leave():
        with gate:
            inside['n'] -= 1
            gate.notify_all()

    def close_gate():
        """No new POST from now on; returns once every POST under way has ended (its files all written, or refused)."""
        with gate:
            inside['closed'] = True
            while inside['n']:
                gate.wait(0.2)

    sid = (data.get('session') or {}).get('id') or '001'
    set_in = (data.get('session') or {}).get('set_in') or {}  # choices carried from an earlier session (a reopen)
    if not ocr_only:
        data['language_list'] = (
            core.languages()
        )  # the document-language card's list (data['languages'] is the Languages section's)
    ocr_wo = wo if ocr_only else ai

    def ocr_section():
        return O.section(run_dir, digest, ocr_wo)

    has_cjk = not ocr_only and any(
        isinstance(x, dict) and x.get('kind') == 'cjk' for x in (ai or {}).get('page_readings') or []
    )  # #227: fixed while the page is open
    intake = O.editedocr.intake_of(run_dir) or {}
    hidden_offers = (
        [] if ocr_only else restorelines.offers(intake)
    )  # the lines that intake left hidden and a person may restore
    original = (intake.get('original') or {}).get('file')
    if original:
        data['book'] = original  # the book's own file name, not intake.pdf (the copy the decisions were made on)
    page_text = O.Text(data.get('pdf')) if O.needed(intake) and os.path.isfile(data.get('pdf') or '') else None
    text_urls = {}

    def text_pages_now():
        """The pages whose OCR text the page may ask for. B1.1: a page whose text a person asks for joins them at once, and leaves when that is taken back."""
        now = (
            {f'/ocr/text/{n}.json': n for n in O.showable_pages(O.editedocr.intake_of(run_dir) or {})}
            if page_text
            else {}
        )
        text_urls.update(now)
        for u in [u for u in text_urls if u not in now]:
            text_urls.pop(u, None)

    text_pages_now()
    cells = {
        i: (sh['image'], sh['cells'][str(i)])
        for sh in [*(digest.get('ocr_word_sheets') or []), *(digest.get('ocr_place_sheets') or [])]
        if sh.get('cells')
        for i in range(sh['ids'][0], sh['ids'][1] + 1)
        if str(i) in sh['cells']
    }
    # what GET serves, keyed by URL. The file and its content type come from our own listing, never from the request
    static = {
        f'/_audit/{d}/{n}': (os.path.join(R, '_audit', d, n), mimetypes.guess_type(n)[0] or 'application/octet-stream')
        for d in SERVED
        if os.path.isdir(os.path.join(R, '_audit', d))
        for n in os.listdir(os.path.join(R, '_audit', d))
        if os.path.isfile(os.path.join(R, '_audit', d, n))
    }
    static.update(
        {
            u: (f, mimetypes.guess_type(f)[0] or 'application/octet-stream')
            for u, f in (files or {}).items()
            if os.path.isfile(f)
        }
    )
    page_urls = {f'/review_pages/page_{n:03d}.png': n for n in range(1, data.get('pages', 0) + 1)}
    word_urls = {f'/word/{i}.png': i for i in cells}

    large_urls = {f'/review_pages/large_{n:03d}.png': n for n in page_urls.values()}

    def page_image(n, large=False):
        """Path of PDF page n's image, rendered now if this is the first time it is asked for. None if it can't be made. large: 200 dpi, for a page opened larger."""
        path = os.path.join(R, 'review_pages', f'{"large" if large else "page"}_{n:03d}.png')
        if os.path.exists(path):
            return path
        if not (1 <= n <= data.get('pages', 0)) or not os.path.isfile(data.get('pdf') or ''):
            return None
        with render_lock:
            if not os.path.exists(path):
                try:
                    core.render_pages(
                        data['pdf'],
                        [n],
                        os.path.dirname(path),
                        **({'scale': 200 / 72, 'name': 'large', 'longest': 4500} if large else {}),
                    )
                except Exception:
                    return None
        return path

    def word_image(i):
        """Path of OCR word i cut from its word sheet; None for an audit that did not record where words sit."""
        path = os.path.join(R, 'review_pages', f'word_{i:04d}.png')
        if os.path.exists(path):
            return path
        if i not in cells:
            return None
        sheet, (x, y, w, h) = cells[i]
        from PIL import Image

        with render_lock:
            if not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with Image.open(os.path.join(R, '_audit', sheet)) as im:
                    im.crop((x, y, x + w, y + h)).save(path)
        return path

    def acrobat_open(body):
        """POST /acrobat {page, form} or {show_all: true} (#143). Checks: page a whole number in the PDF (never a boolean or a
        float, review 03 L3), form one of the review's word forms. The copy is written from the very file the boxes came from
        (its sha256, review 03 M6), one at a time, and its comments come from the server's own rows, never the request."""
        from lib import langboxes as LB, langtag

        quick = body.get('quick') is True  # round 16 (Patrick): the boxes drawn on the pages, no comments
        show_all = body.get('show_all') is True or quick
        page, form = body.get('page'), body.get('form')
        npages = data.get('pages') or 0
        rng = body.get('range')  # round 14: [first, last] pages, from /boxes' ranges
        if rng is not None:
            if not (
                isinstance(rng, list)
                and len(rng) == 2
                and all(type(x) is int for x in rng)
                and 1 <= rng[0] <= rng[1] <= npages
            ):
                return 400, {'error': 'Those pages are not in the PDF.'}
            show_all, form = True, None
        if not show_all and (type(page) is not int or not 1 <= page <= npages):
            return 400, {'error': 'That page is not in the PDF.'}
        rows = {(it.get('context') or {}).get('form_key'): it for it in items if it.get('kind') == core.LANG_KIND}
        if form is not None and (not isinstance(form, str) or form not in rows):
            return 400, {'error': 'That word form is not in this review.'}
        src, res, st_ = boxes()
        if (
            not show_all and st_ in ('preparing', 'failed') and src and src.get('kind') == 'input'
        ):  # review 13 M1: a page link doesn't
            from lib import (
                langboxes as LB0,
            )  # wait for the whole book (or give up with it: review 15 M1): its own pages

            rc, lk = kept_rects(AC_sha(src['pdf']))
            try:
                res = dict(
                    LB0.from_places(src['pdf'], src['places'], rects=rc, pages={page - 1, page, page + 1}, lock=lk),
                    sha256=AC_sha(src['pdf']),
                )
            except Exception:
                res = None
            st_ = 'ready' if res is not None else 'failed'
        if st_ == 'preparing':
            return 409, {'preparing': True, 'error': 'The boxes are being prepared.'}
        if res is None:
            return 500, {'error': 'The review copy could not be made.'}
        if show_all:
            if rng is not None:
                res = dict(
                    res, pages={p: bs for p, bs in (res.get('pages') or {}).items() if rng[0] <= int(p) <= rng[1]}
                )
            pp = sorted(
                int(p) for p, bs in (res.get('pages') or {}).items() if any(b.get('kind') == 'form' for b in bs)
            )
            page = pp[0] if pp else (rng[0] if rng else 1)
        else:  # Patrick (6a): a page link's copy holds the whole book (its tags intact, for
            res = dict(
                res, pages={p: bs for p, bs in (res.get('pages') or {}).items() if abs(int(p) - page) <= 1}
            )  # Acrobat's own
            # tag box) with boxes on the clicked page and the pages before and after it only: thousands of comments slow Acrobat

        def name(tag):
            return (langtag.name(tag) or tag) if tag else None

        def comment(b, pno):
            it = rows.get(b.get('form'))
            if b.get('kind') == 'form' and it is not None:
                lg = name(b.get('lang')) or 'no language yet'
                return f'Word form: {it.get("label")} · Language: {lg} · PDF {pno}' + (
                    ' · not tagged yet' if res.get('dashed') else ''
                )
            who = {'publisher': ' · tagged by the publisher', 'fixed': ' · tagged by a fixed rule'}.get(
                b.get('kind'), ''
            )  # review 05 L4
            return f'Language: {name(b.get("lang")) or b.get("lang") or "unknown"}{who} · PDF {pno}'

        with copies.lock:
            if AC_sha(src['pdf']) != res.get('sha256'):
                return 409, {'preparing': True, 'error': 'The PDF changed: the boxes are being prepared again.'}
            out = copies.new_path(AC.stem_of(data.get('book') or data.get('pdf')))
            try:
                if quick:
                    LB.write_drawn(src['pdf'], out, res, page, stem=AC.stem_of(data.get('book') or data.get('pdf')))
                else:
                    LB.write_copy(
                        src['pdf'],
                        out,
                        res,
                        page,
                        form_key=form,
                        comment=comment,
                        stem=AC.stem_of(data.get('book') or data.get('pdf')),
                    )
            except Exception:
                return 500, {'error': 'The review copy could not be made.'}
            copies.prune()
        if AC.open_copy(out, page) == 'acrobat':
            return 200, {'opened': 'acrobat', 'page': page}
        tok = secrets.token_urlsafe(16)
        copies.served[tok] = out
        return 200, {'opened': 'browser', 'page': page, 'url': f'/review-copy/{tok}.pdf#page={page}'}

    class H(BaseHTTPRequestHandler):
        timeout = 30  # a request that stalls (headers but no body) gives up, so Stop never waits forever
        sent = None  # the code of the answer that was sent whole
        answer = None  # a POST's answer until its locks are free (do_POST)
        after = None  # what comes once that answer is sent, or could not be

        def log_message(self, *a):
            pass

        def send(self, code: int, body: Any, ctype: str = 'application/json; charset=utf-8') -> None:
            if self.command == 'POST':  # said once post() has returned: a browser that reads slowly holds no lock
                self.answer = (code, body, ctype)
            else:
                self.write(code, body, ctype)

        def write(self, code: int, body: Any, ctype: str) -> None:
            if ctype.startswith('text/html'):
                body = in_look(body)
            b = (
                body
                if isinstance(body, bytes)
                else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode('utf-8')
            )
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(b)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Content-Security-Policy', "frame-ancestors 'none'")  # never inside another page's frame
            self.end_headers()
            self.wfile.write(b)
            self.sent = code

        def ours(self):
            return local_request(self, self.server.server_address[1])

        def do_GET(self):  # through the gate too: a page image PDFium is still rendering when the
            if not enter():
                return self.send(503, {'error': 'The review page is closing.'})  # process ends crashes it (exit 139)
            try:
                with fg:
                    self.get()  # round 22: every request comes before the places preload
                if self.sent == 200 and self.path.split('?', 1)[0] in ('/', '/index.html'):
                    first_page.set()  # the heavy jobs may start (heavy()): a page that was refused, or cut off on its way, is no first page
            finally:
                leave()

        def get(self):
            if not self.ours():
                return self.send(
                    403,
                    {'error': 'This page opens only at the address it was started at: use the link on the run page.'},
                )
            path = self.path.split('?', 1)[0]
            if path in ('/', '/index.html'):
                warmed.wait(WARM_WAIT)
                oc = ocr_section()
                saved, base = (
                    ({}, None) if ocr_only else saved_now()
                )  # 302: as they are now, not as when the server started
                core.hand_edit_ai(
                    R, data
                )  # an AI check made while the page was closed (#100): its answers are the cards' defaults
                added_more = (
                    core.added_totals(saved, items, word_search, untag.get('added_more'))
                    if not ocr_only and data.get('word_forms_addable')
                    else {k: dict(v) for k, v in (untag.get('added_more') or {}).items() if isinstance(v, dict)}
                )
                if 'flt_info' not in lang_ctx:
                    lang_ctx['flt_info'] = {} if ocr_only else core.language_filter_info(R, run_dir)
                if (
                    'excl_all' not in lang_ctx
                ):  # #220: read (an older run's rebuilt) with the page, as before, so the first
                    lang_ctx['excl_all'] = (
                        {} if ocr_only else core.excluded_forms_all(R, run_dir, flt_info=lang_ctx['flt_info'])
                    )  #   search's note is quick
                flt_info = lang_ctx['flt_info']
                light = {
                    **data,
                    'items': [
                        it for it in data['items'] if it.get('kind') != core.LANG_KIND
                    ],  # #118: the language rows come
                    'symbols': symbols(),  # #227
                    'auto': auto,
                    'flat_groups': flat_groups,  # #227
                    'hidden_offers': hidden_offers,
                    'languages': {
                        **core.language_summary(data['items'], core.language_older(run_dir)),
                        'added_untag': untag.get('added') or {},  # review 25 C9
                        'added_more': added_more,  # review 29 N1; UI Fix 3
                        'held_back': None if ocr_only else core.held_back_info(R, run_dir),
                        'no_reading': None if ocr_only else core.no_reading_info(R, run_dir),  # #227
                        'dictionary_rule': None
                        if ocr_only
                        else core.dictionary_rule_info(ai, R, run_dir, saved=saved),  # #162
                        'excluded': None
                        if ocr_only
                        else {
                            'total': int(((flt_info.get('excluded') or {}).get('total')) or 0)
                        },  # #162; #220: its count only (the list is in review.md and the record)
                        'ocr_misreads': None if ocr_only else core.ocr_misreads_page(R, run_dir, 0, flt_info=flt_info),
                    },
                }  # #162
                boot = (
                    json.dumps(
                        {
                            **light,
                            'saved': saved,
                            'base': base,
                            'date': date,
                            'return_to': return_to,
                            'ocr': oc,
                            'hawaiian': HW.section(run_dir),
                            'reviewer_default': reviewer_default or '',
                            'check': first_check(saved),
                            'draft': None if ocr_only else draft_state(),
                            'ocr_text': first_texts(oc),
                            'img_sizes': img_sizes(),
                            'page_labels': core._index(digest)[0],
                            'label_says': core.label_says(R, run_dir),
                        },
                        ensure_ascii=False,
                    )
                    .replace('<', '\\u003c')
                    .replace('>', '\\u003e')
                    .replace('&', '\\u0026')
                )
                # review 16 M2: <, > and & as \u escapes (as home.first_answer), not only "</": "<!--" and a later "<script" in
                # any text (a Session Note, a decision's note, book text, the first OCR pages) would otherwise make the
                # browser read the rest of the page as script, and the page, whose script is in the head, would load blank
                return self.send(
                    200,
                    open(PAGE, encoding='utf-8').read().replace('/*REVIEW_DATA*/null', boot),
                    'text/html; charset=utf-8',
                )
            if (
                path == '/languages.json' and not ocr_only
            ):  # one fold of the Languages section, LANG_PAGE rows at a time (#118)
                from urllib.parse import parse_qs

                q = parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                try:
                    start = max(0, int((q.get('start') or ['0'])[0]))
                except ValueError:
                    start = 0
                if 'older' not in lang_ctx:
                    lang_ctx['contexts'] = core.language_contexts(run_dir)
                    lang_ctx['refused'] = core.language_refused(run_dir)
                    lang_ctx['older'] = core.language_older(run_dir)
                return self.send(
                    200,
                    core.language_rows(
                        data['items'],
                        (q.get('group') or [''])[0],
                        start,
                        contexts=lang_ctx['contexts'],
                        refused=lang_ctx['refused'],
                        older=lang_ctx['older'],
                    ),
                )
            if (
                path == '/lang-italics' and not ocr_only
            ):  # round 30: the shown rows' italics, asked for after the rows (they read
                from urllib.parse import parse_qs  #   the PDF's characters: never a wait before the rows show)

                q = parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                keys = [k for k in (q.get('k') or [])[:100] if isinstance(k, str)]
                return self.send(200, {k: v for k in keys for v in [italic_of(k)] if v})
            if (
                path == '/dict-sample' and not ocr_only
            ):  # #162: fresh 30-form stratified sample for Dictionary Language Rule (fast: no PDF scan)
                from urllib.parse import parse_qs

                q = parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                try:
                    seed = int((q.get('seed') or ['0'])[0])
                except ValueError:
                    seed = 0
                if 'flt_info' not in lang_ctx:
                    lang_ctx['flt_info'] = core.language_filter_info(R, run_dir)
                if 'dict_ctx' not in lang_ctx:
                    lang_ctx['dict_ctx'] = {
                        **core.candidate_contexts(R, run_dir),
                        **core.language_contexts(run_dir or R),
                    }
                return self.send(
                    200,
                    {
                        'sample': core.dictionary_sample(
                            ai,
                            R,
                            run_dir,
                            seed=seed,
                            n=30,
                            contexts=lang_ctx['dict_ctx'],
                            flt_info=lang_ctx['flt_info'],
                        )
                    },
                )
            if path == '/dict-search' and not ocr_only:  # #162: search dictionary-rule forms for per-form overrides
                from urllib.parse import parse_qs

                q = parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                term = (q.get('q') or [''])[0][:200]
                return self.send(200, {'rows': core.dictionary_search(ai, term, limit=30)})
            if path == '/ocr-misreads.json' and not ocr_only:  # #162: paginated Suspected OCR Misreads (c5)
                from urllib.parse import parse_qs

                q = parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                try:
                    start = max(0, int((q.get('start') or ['0'])[0]))
                except ValueError:
                    start = 0
                if 'flt_info' not in lang_ctx:
                    lang_ctx['flt_info'] = core.language_filter_info(R, run_dir)
                return self.send(200, core.ocr_misreads_page(R, run_dir, start=start, flt_info=lang_ctx['flt_info']))
            if (
                path == '/lang-places' and not ocr_only
            ):  # round 18: a form's own places, for a person to choose (round 21: any
                from urllib.parse import parse_qs  #   row but one with the PDF's own tag)

                q = parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                iid = (q.get('id') or [''])[0]
                it = next(
                    (
                        x
                        for x in data['items']
                        if x.get('id') == iid
                        and x.get('kind') == core.LANG_KIND
                        and not (x.get('context') or {}).get('current')
                    ),
                    None,
                )
                if it is None:
                    return self.send(404, {'error': 'That word form is not one whose places are chosen.'})
                try:
                    return self.send(
                        200,
                        core.varies_places(
                            ai.get('language_parts'), it, word_search() if data.get('word_forms_addable') else None
                        ),
                    )
                except Exception:
                    return self.send(500, {'error': 'The places could not be listed.'})
            if path in text_urls:  # the OCR text of a page the section can show; any other number: 404
                n = text_urls[path]
                try:
                    done_ = O.finished_text(
                        run_dir, n
                    )  # #227: the page's text in the finished PDF, only when it isn't the text OCR left
                    cor = O.correction_now(
                        run_dir, n
                    )  # 302: read first, so a correction saved during the next lines is refused later, never missed
                    got = start, fixed = box_text(n)
                    flow = start or page_text.flow(n)
                    since = O.words_since(
                        run_dir, n, got, page_text.flow(n)
                    )  # flow: the editor's text, in drawing order (#210); #224: the finished PDF's or the draft's, when there is one; fixed: the correction's, as it stands there
                    return self.send(
                        200,
                        {
                            'page': n,
                            'text': page_text(n),
                            'flow': flow,
                            'flow_id': ocrfix.sha(flow),
                            'flow_finished': bool(start),
                            'correction': cor,
                            **({} if fixed is None else {'fixed': fixed}),
                            **({'since': since} if since else {}),
                            **({'finished': done_} if done_ is not None else {}),
                        },
                    )
                except Exception as e:
                    return self.send(500, {'error': f'the text of PDF {n} could not be read ({type(e).__name__})'})
            if path in page_urls or path in word_urls or path in large_urls:
                f = (
                    page_image(page_urls[path])
                    if path in page_urls
                    else page_image(large_urls[path], True)
                    if path in large_urls
                    else word_image(word_urls[path])
                )
                return (
                    self.send(200, open(f, 'rb').read(), 'image/png')
                    if f
                    else self.send(404, {'error': 'no such image'})
                )
            if path == '/boxes' and not ocr_only:  # #143: where the boxes come from, and each word form's check
                src, res, st_ = boxes()
                shown = collections.Counter(
                    b.get('form')
                    for bs in ((res or {}).get('pages') or {}).values()
                    for b in bs
                    if b.get('kind') == 'form' and b.get('form')
                )
                return self.send(
                    200,
                    {
                        'state': st_,
                        'source': (src or {}).get('kind'),
                        'built_at': (src or {}).get('at'),
                        'flags': (res or {}).get('flags') or {},
                        'not_shown': (res or {}).get('not_shown') or {},
                        'shown': dict(shown),
                        'dashed': bool((res or {}).get('dashed')),  # round 12: boxes per word form
                        'ranges': AC.ranges(
                            {
                                int(p): sum(len(b['rects']) for b in bs)
                                for p, bs in ((res or {}).get('pages') or {}).items()
                            }
                        ),
                    },
                )  # round 14
            if (
                path.startswith('/review-copy/') and copies is not None
            ):  # the browser's way in, only for copies this server wrote
                tok = path[len('/review-copy/') :].removesuffix('.pdf')
                f = copies.served.get(tok)
                if not f or not os.path.isfile(f):
                    return self.send(404, {'error': 'This review copy is no longer here: select the page link again.'})
                with open(f, 'rb') as fh:
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/pdf')
                    self.send_header('Content-Length', str(os.fstat(fh.fileno()).st_size))
                    self.send_header(
                        'Content-Disposition', 'inline; filename="review-copy.pdf"'
                    )  # review 03 L3: opened, not downloaded
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('X-Frame-Options', 'DENY')
                    self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
                    self.end_headers()
                    shutil.copyfileobj(fh, self.wfile, 1 << 20)
                return
            if (
                path == '/version' and not ocr_only
            ):  # a person comes back to a window: has another one saved meanwhile? from: its version; what is saved comes along when it is another one
                asks = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                at, win = (asks.get(k, [''])[0] for k in ('from', 'typing'))
                if win:
                    with write_lock:
                        if win in joining:
                            joining[win] = (
                                time.monotonic()
                            )  # a person still types there: "Finish review" goes on waiting for that window
                sv, v = saved_now()
                return self.send(200, {'base': v, **({'saved': sv} if at and at != v else {})})
            if path == '/look':
                return self.send(
                    200, {'theme': TH.read(os.environ.get('APP_THEME_FILE'))}
                )  # #227: a page already open asks again
            if (
                path == '/no-text'
            ):  # the decisions as the record has them now: the page asks before it decides PDF 1 and its description together
                return self.send(200, {'no_text': (ocr_section() or {}).get('no_text')})
            if path == '/heading-groups' and not ocr_only:  # #227
                kick('heading')
                return self.send(
                    200,
                    {'state': hg['state'], 'groups': adds.get(headgroups.KIND) or [] if hg['state'] == 'ready' else []},
                )
            if path == '/suggested-groups' and not ocr_only:
                kick('suggested')
                return self.send(
                    200,
                    {
                        'state': sg['state'],
                        'groups': sg['got'].get('groups') or [],
                        'outline': sg['got'].get('outline') or [],
                        'presses': saved_now()[0].get(c2groups.PRESSES) or [],
                    },
                )
            if path in sg['files'] and os.path.isfile(sg['files'][path]):
                with open(sg['files'][path], 'rb') as f:
                    return self.send(200, f.read(), 'image/png')
            if path == '/read-parts' and not ocr_only:  # #227 (319)
                ids = [
                    i
                    for i in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('id') or []
                    if i in in_group
                ]
                try:
                    got = (
                        word_search().read_parts([in_group[i] for i in ids])
                        if ids and data.get('word_forms_addable')
                        else {}
                    )
                except Exception:
                    got = {}  # no PDF to read here: the page shows the first rows that the AI was shown
                return self.send(200, {i: got.get(in_group[i]) or {'parts': [], 'vis': {}} for i in ids})
            if path == '/heading-lines' and not ocr_only and hg['state'] == 'ready':
                from urllib.parse import parse_qs

                try:
                    n = int((parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '').get('page') or ['0'])[0])
                except ValueError:
                    n = 0
                return self.send(200, {'page': n, 'lines': headgroups.on_page(adds, hg['lines'], n, **hg_basis['of'])})
            if path == '/draft' and draft_dir:
                return self.send(200, draft_state())
            if path == '/draft.pdf' and draft_dir:
                with draft_lock:
                    ready = draft['state'] == 'ready'
                if not ready or not os.path.isfile(draft_pdf):
                    return self.send(404, {'error': 'There is no draft PDF yet: select Build a draft PDF.'})
                with open(draft_pdf, 'rb') as f:  # streamed: a long book's draft can be hundreds of MB
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/pdf')
                    self.send_header('Content-Length', str(os.fstat(f.fileno()).st_size))
                    self.send_header(
                        'Content-Disposition',
                        f'attachment; filename="{draft_name(data.get("book") or data.get("pdf"))}"',
                    )
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('X-Frame-Options', 'DENY')
                    self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
                    self.end_headers()
                    shutil.copyfileobj(f, self.wfile, 1 << 20)
                return
            if path in static:
                f, ctype = static[path]
                return self.send(200, open(f, 'rb').read(), ctype)
            self.send(404, {'error': 'not found'})

        def do_POST(self):
            """Works out the answer (post(), under the locks it needs), then sends it with no lock held, then does what follows it. All of it inside the gate, so
            the server closes only once the page has its answer."""
            self.answer, self.after = None, None
            if not enter():
                return self.write(503, {'error': 'The review page is closing.'}, 'application/json; charset=utf-8')
            try:
                with fg:
                    self.post()
                if self.answer:
                    self.write(*self.answer)
            finally:
                if self.after:
                    self.after()
                leave()

        def post(self):
            if not self.ours():
                return self.send(403, {'error': 'not from the review page'})
            if (self.headers.get('Content-Type') or '').split(';')[0].strip().lower() != 'application/json':
                return self.send(415, {'error': 'the review page sends JSON'})
            try:
                n_ = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                return self.send(400, {'error': 'no readable Content-Length'})
            if n_ < 0 or n_ > MAX_BODY:
                return self.send(
                    413 if n_ > 0 else 400, {'error': 'the request body is not a size the page sends'}
                )  # review 03 L3: a negative one held the thread
            try:
                body = json.loads(self.rfile.read(n_) or b'{}')
            except ValueError:
                return self.send(400, {'error': 'not JSON'})
            except TimeoutError:
                self.close_connection = True
                return  # the body never came (timeout): nothing is written
            if not isinstance(body, dict):
                return self.send(400, {'error': 'not a JSON object'})
            decisions = body.get('decisions') if isinstance(body.get('decisions'), dict) else {}
            additions = (
                [a for a in body.get('additions') or [] if isinstance(a, dict)]
                if isinstance(body.get('additions'), list)
                else []
            )
            decisions, additions = c2groups.verified_rows(
                decisions, additions, () if ocr_only else saved_now()[0].get(c2groups.PRESSES)
            )  # a group's mark counts with this server's own record of the press only
            decisions = core.carried_verified(
                decisions, items
            )  # and the mark of an approval kept from the earlier version only where the run's record proves it
            reviewer = str(body.get('reviewer') or '').strip()
            saved_at = str(body.get('saved_at') or '') or datetime.datetime.now(datetime.timezone.utc).isoformat(
                timespec='seconds'
            )
            hba = body.get(
                'held_back_draft'
            )  # review 31 L3: the draft keeps "Accept without the word forms not sent", named
            hba = (
                {'count': hba['count'], 'sha': hba['sha'][:64]}
                if isinstance(hba, dict)
                and isinstance(hba.get('count'), int)  #   by the forms it was given for
                and not isinstance(hba.get('count'), bool)
                and isinstance(hba.get('sha'), str)
                else None
            )
            bu = core.bulk_undo_record(
                body.get('bulk_undo')
            )  # round 34: each group approval's Undo, kept with the draft
            pn_out = morenumbers.draft(
                body.get('pn_out')
            )  # #227: page numbers taken out of a group that has no choice yet
            as_is = leftasis.draft(
                body[leftasis.KEY] if leftasis.KEY in body else saved_now()[0].get(leftasis.KEY), additions
            )  # #227: a page that was open before this choice existed doesn't send it: what is saved stays
            taken = (
                body[autoclear.OUT] if autoclear.OUT in body else saved_now()[0].get(autoclear.OUT)
            )  # the same for a page from before "Decide this yourself"
            out = autoclear.draft(
                taken, auto, decisions, additions, may_take_over | set(saved_now()[0].get(autoclear.OUT) or ())
            )
            lines_now = None if ocr_only else saved_now()[0].get(restorelines.KEY)
            restored = (
                []
                if ocr_only
                else restorelines.draft(
                    body.get(restorelines.KEY, lines_now),
                    hidden_offers,
                    lines_now,
                    reviewer,
                    datetime.date.today().isoformat(),
                )
            )
            dr_draft = core.dict_rule_record(
                body.get('dictionary_rule')
            )  # #162: book-level Dictionary Language Rule state
            if self.path == '/ocr-verdict':  # on its own, at once; never during or after Finish
                if not ocr_section():
                    return self.send(400, {'error': 'This book has no OCR text to review.'})
                fields = {k: body.get(k) for k in ('verdict', 'reviewer', 'reason', 'pages', 'to')}
                fields['every_page'] = body.get('every_page') is True
                fields['reads'] = (
                    [str(x) for x in body.get('reads') or []] if isinstance(body.get('reads'), list) else []
                )
                fields.update(
                    {k: body.get(k) for k in ('cjk_drafts', 'cjk_readings')}, seen=body.get('seen')
                )  # #227: each AI reading by its exact wording, and the state the page showed
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(409, {'error': 'The page is finishing: record the verdict from the run page.'})
                    try:
                        v, _ = O.record(
                            run_dir,
                            fields,
                            via='page',
                            held=lock_held,
                            session=None if ocr_only else sid,  # today's date
                            wait=runlock.REQUEST_WAIT,
                        )
                    except S.Refused as e:  # the record lock stayed busy, or the run's review lock is another process's
                        return self.send(
                            400,
                            {
                                'error': runlock.BUSY
                                if str(e) == runlock.BUSY
                                else 'Another review of this book is open, so the verdict was not recorded. Close it, then try again.'
                            },
                        )
                    except ValueError as e:  # the page's own wording (review_ocr.py keeps the terminal's)
                        return self.send(400, {'error': getattr(e, 'page', None) or str(e)[:1].upper() + str(e)[1:]})
                    closing = (
                        ocr_only and body.get('close') is True and 'left_out' not in v
                    )  # Finish OCR review: recorded, then the page closes; stays open when no verdict was recorded
                    self.send(200, {'recorded': v, 'ocr': ocr_section(), 'closed': closing})
                    if closing:  # nothing more is recorded from now on, and the server ends once this answer is sent
                        finishing.set()
                        self.after = done.set
                return
            if (
                self.path == '/no-text'
            ):  # B1.1: scanned pages that intake left without text: a person's decision about each, or taking it back; at once
                fields = {k: body.get(k) for k in ('pages', 'choice', 'picture', 'reviewer', 'marks', 'one_by_one')}
                fields.update(remove=body.get('remove') is True, sheet=body.get('sheet') is True)
                if 'heading' in body:
                    fields['heading'] = body['heading']  # null is an answer (paragraphs), and none at all isn't
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(409, {'error': 'The page is finishing: the decision was not recorded.'})
                    try:
                        got, _ = O.record_no_text(
                            run_dir,
                            fields,
                            via='page',
                            held=lock_held,
                            session=None if ocr_only else sid,
                            wait=runlock.REQUEST_WAIT,
                        )
                    except S.Refused as e:
                        return self.send(
                            400,
                            {
                                'error': runlock.BUSY
                                if str(e) == runlock.BUSY
                                else 'Another review of this book is open, so the decision was not recorded. Close it, then try again.'
                            },
                        )
                    except ValueError as e:
                        return self.send(400, {'error': getattr(e, 'page', None) or str(e)[:1].upper() + str(e)[1:]})
                    text_pages_now()
                    return self.send(
                        200, {'recorded': {str(p): d and d.get('choice') for p, d in got.items()}, 'ocr': ocr_section()}
                    )
            if (
                self.path == '/hawaiian'
            ):  # #227: a person who reads Hawaiian checked the pages the AI read; on its own, at once
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(409, {'error': 'The page is finishing: the check was not recorded.'})
                    try:
                        HW.record(
                            run_dir,
                            {
                                'tick': body.get('tick') is True,
                                'reviewer': body.get('reviewer'),
                                'state': body.get('state'),
                            },
                            via='page',
                            held=lock_held,
                            session=None if ocr_only else sid,
                            wait=runlock.REQUEST_WAIT,
                        )
                    except S.Refused as e:
                        return self.send(
                            400,
                            {
                                'error': runlock.BUSY
                                if str(e) == runlock.BUSY
                                else 'Another review of this book is open, so the check was not recorded. Close it, then try again.'
                            },
                        )
                    except ValueError as e:
                        return self.send(400, {'error': getattr(e, 'page', None) or str(e)[:1].upper() + str(e)[1:]})
                    return self.send(200, {'hawaiian': HW.section(run_dir)})
            if self.path == '/ocr-correction':  # #210: a page's corrected text, or taking it back; on its own, at once
                if not ocr_section():
                    return self.send(400, {'error': 'This book has no OCR text to review.'})
                page = body.get('page')
                if (
                    not page_text
                    or not isinstance(page, int)
                    or isinstance(page, bool)
                    or f'/ocr/text/{page}.json' not in text_urls
                ):
                    return self.send(400, {'error': 'That page has no OCR text to correct here. Reload the page.'})
                fields = {
                    'page': page,
                    'reviewer': body.get('reviewer'),
                    'remove': body.get('remove') is True,
                    'mark': body.get('mark'),  # #227: which correction the page showed
                    'text': body.get('text') if isinstance(body.get('text'), str) else '',
                }
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(409, {'error': 'The page is finishing: the correction was not saved.'})
                    try:
                        base = page_text.flow(page)
                        start = (
                            None if fields['remove'] else box_text(page)[0]
                        )  # the text the editor starts from, read here: never the page's word for it
                        if (
                            not ocr_only and not os.path.isfile(os.path.join(run_dir, 'record.json'))
                        ):  # #224: a first review: the box's text stays what it was when a draft is built, or falls behind the choices, meanwhile
                            seen = {ocrfix.sha(base): None, **box_texts.get(page, {})}
                            start = seen.get(body.get('flow_id'), start) if not fields['remove'] else None
                        if (
                            not fields['remove'] and body.get('flow_id') != ocrfix.sha(start or base)
                        ):  # #224: what differs from it would be taken for the person's words; a page that doesn't say which text it showed is an older one
                            return self.send(
                                409,
                                {
                                    'error': f'The text of PDF {page} changed since this page was loaded, so the correction was not saved. Copy your text, reload the page, then correct it again.'
                                },
                            )
                        c, _ = O.record_correction(
                            run_dir,
                            fields,
                            base,
                            via='page',
                            held=lock_held,
                            session=None if ocr_only else sid,
                            wait=runlock.REQUEST_WAIT,
                            start=start,
                        )
                    except S.Refused as e:
                        return self.send(
                            400,
                            {
                                'error': runlock.BUSY
                                if str(e) == runlock.BUSY
                                else 'Another review of this book is open, so the correction was not saved. Close it, then try again.'
                            },
                        )
                    except ValueError as e:
                        return self.send(400, {'error': getattr(e, 'page', None) or str(e)[:1].upper() + str(e)[1:]})
                    except Exception as e:
                        return self.send(
                            500,
                            {
                                'error': f'The correction was not {"removed" if fields["remove"] else "saved"} ({type(e).__name__}).'
                            },
                        )
                    correction_rows()  # #215: the words it holds as "Languages" rows, at once
                    return self.send(
                        200,
                        {
                            'recorded': {k: c.get(k) for k in ('page', 'reviewer', 'date')},
                            'removed': fields['remove'],
                            'ocr': ocr_section(),
                            'hawaiian': HW.section(run_dir),
                            **(
                                {}
                                if ocr_only
                                else {'languages': core.language_summary(data['items'], core.language_older(run_dir))}
                            ),
                        },
                    )
            if self.path == '/close':
                if not ocr_only:
                    return self.send(404, {'error': 'not found'})
                with write_lock:
                    done.set()
                return self.send(200, {'closed': True})
            if (
                self.path == '/lang-tag' and not ocr_only
            ):  # Patrick (6g): "Custom tag": a well-formed tag of registered subtags, canonical
                from lib import langtag

                t, why = (
                    langtag.custom_why(body.get('tag'))
                    if isinstance(body.get('tag'), str) and len(body['tag']) <= 64
                    else (None, 'invalid')
                )
                if not t:
                    return self.send(
                        400, {'error': langtag.CUSTOM_MESSAGES[why], 'code': why}
                    )  # Patrick, rounds 08 and 10
                return self.send(200, {'tag': t, 'name': langtag.name(t)})
            if (
                self.path == '/lang-find' and not ocr_only
            ):  # "Add a word form": every place a typed word or phrase occurs (item 13)
                f = body.get('form')
                if not isinstance(f, str) or len(f) > 200:
                    return self.send(
                        400, {'error': 'Type the word or phrase as the PDF prints it, in 200 characters or fewer.'}
                    )
                if not data.get('word_forms_addable'):
                    return self.send(400, {'error': "The PDF's text can't be searched for this review."})
                others = (
                    [a for a in body.get('others') or [] if isinstance(a, dict) and isinstance(a.get('target'), str)][
                        :500
                    ]
                    if isinstance(body.get('others'), list)
                    else []
                )
                decs = (
                    body.get('decisions') if isinstance(body.get('decisions'), dict) else {}
                )  # review 11 L3: forms left untagged
                try:
                    v = core.word_form_view(
                        word_search().find(f), others, word_search(), core.released_keys(items, decs)
                    )
                except Exception:
                    return self.send(500, {'error': "The PDF's text could not be searched."})
                if (
                    v.get('state') == 'found'
                ):  # #220: a form the filter left out before the AI request says so (its kind)
                    if 'excl_index' not in lang_ctx:
                        if 'flt_info' not in lang_ctx:
                            lang_ctx['flt_info'] = core.language_filter_info(R, run_dir)
                        if 'excl_all' not in lang_ctx:
                            lang_ctx['excl_all'] = core.excluded_forms_all(R, run_dir, flt_info=lang_ctx['flt_info'])
                        lang_ctx['excl_index'] = core.excluded_index(lang_ctx['excl_all'])
                    from review import addform

                    k = lang_ctx['excl_index'].get(addform.key(v.get('form') or f)) or lang_ctx['excl_index'].get(
                        addform.key(f)
                    )
                    if k:
                        v['excluded'] = k
                return self.send(200, v)
            if self.path == '/heading-find' and not ocr_only:  # #227: "Find lines that look like this one"
                if hg['state'] != 'ready' or not isinstance(body.get('obj'), str):
                    return self.send(400, {'error': 'The lines are not ready yet. Try again in a moment.'})
                with hg_lock:  # gone: the groups that were removed on the page, so their lines are free
                    kept = saved_now()[0]
                    headgroups.forget(
                        adds, body.get('gone'), (kept.get('additions') or []) + leftasis.groups(kept.get(leftasis.KEY))
                    )
                    got = headgroups.find(adds, hg['lines'], body['obj'], **hg_basis['of'])
                return self.send(200, {'none': got} if isinstance(got, str) else {'card': got})
            if self.path == '/acrobat' and not ocr_only and copies is not None:  # #143: a review copy, opened at a page
                return self.send(*acrobat_open(body))
            if (
                self.path in ('/suggested', '/suggested-undo') and not ocr_only
            ):  # #227 (wave C2): a press in "Suggested Groups", all of it or nothing
                base, win = (str(body[k])[:64] if isinstance(body.get(k), str) else '' for k in ('base', 'win'))
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(409, {'error': 'Finish has started: nothing more is approved.'})
                    sv, was = saved_now()
                    more = {}
                    try:
                        if (
                            base.split('.')[0] != this_review
                            or sg['state'] != 'ready'
                            or self.path == '/suggested'
                            and moved(base, win)
                        ):
                            raise c2groups.Refused(c2groups.STALE, 'stale')
                        if self.path == '/suggested':
                            new, entry = c2groups.press(sg['got'], sv, body)
                            more = {'pressed': entry['id'], 'count': len(entry['rows']) + len(entry.get('more') or [])}
                        else:
                            c2groups.acting(body)
                            new, gone, stay = c2groups.undo(sv, body.get('press'))
                            more = {
                                'undone': len(gone),
                                'stay': stay,
                                'waiting': c2groups.waiting(new, body.get('press')),
                            }
                    except c2groups.Refused as e:
                        return self.send(200, {'refused': str(e), 'code': e.code, **e.more, 'saved': sv, 'base': was})
                    now_ = (
                        datetime.datetime.now(datetime.timezone.utc)
                        .isoformat(timespec='milliseconds')
                        .replace('+00:00', 'Z')
                    )
                    # Under a name of its own, not the window's: when this answer is lost, the window's next draft starts from before the press, and a
                    # draft of the same window would be written over it. This way the draft is joined with it, as with a choice made in another window.
                    put({**new, 'saved_at': now_}, was, f'{win}#group')
                    return self.send(200, {**more, 'saved': new | {'saved_at': now_}, 'base': writes[-1][0]})
            if ocr_only or self.path not in ('/save', '/keep', '/finish', '/draft'):
                return self.send(404, {'error': 'not found'})
            try:
                name, notes = core.session_fields(body, sid)
            except ValueError as e:
                return self.send(400, {'error': str(e)})
            base, win = (str(body[k])[:64] if isinstance(body.get(k), str) else '' for k in ('base', 'win'))
            if base and base.split('.')[0] != this_review:
                return self.send(
                    400, {'error': 'This page belongs to another review. Open the review again from the run page.'}
                )
            # what two windows decided differently: from a page that doesn't send it, or names no version, what is saved stays
            differ = core.two_windows_record(
                body['two_windows'] if base and 'two_windows' in body else saved_now()[0].get('two_windows')
            )

            def joined(**more):  # another window saved since: nothing is written; the page joins the two
                sv, v = saved_now()
                if win:
                    joining[win] = time.monotonic()  # its own choices, and what differs, come with its next request
                return self.send(200, {'moved': True, 'saved': sv, 'base': v, **more})

            def keep(last_word=False):  # the caller holds write_lock
                """The draft to review_decisions.json. An auto-save or check whose draft is older than the one on disk
                (saved_at, the browser's clock) is skipped, so a request handled late never puts an older draft back;
                Finish's own keep() is the session's last word and always writes, and so is a draft made from the version on
                disk, whatever the clocks say. Returns whether it wrote."""
                sv, before = saved_now()
                if not last_word and base != before:
                    on = (core.load(os.path.join(R, 'review_decisions.json'), {}) or {}).get('saved_at')
                    try:
                        if on and when(saved_at) < when(on):
                            return False
                    except (ValueError, TypeError):
                        pass  # a stamp that can't be read or compared: write, as before
                put(
                    {
                        'reviewer': reviewer,
                        'decisions': decisions,
                        'additions': additions,
                        **({'session_name': name} if name else {}),
                        **({'session_notes': notes} if notes else {}),
                        **({'held_back_draft': hba} if hba else {}),
                        **({'bulk_undo': bu} if bu else {}),
                        **({'pn_out': pn_out} if pn_out else {}),
                        **({leftasis.KEY: as_is} if as_is else {}),
                        **({autoclear.OUT: out} if out else {}),
                        **({restorelines.KEY: restored} if restored else {}),
                        **({'dictionary_rule': dr_draft} if dr_draft else {}),
                        **({'two_windows': differ} if differ else {}),
                        **({c2groups.PRESSES: sv[c2groups.PRESSES]} if sv.get(c2groups.PRESSES) else {}),
                        'saved_at': saved_at,
                    },
                    before,
                    win,
                )  # the presses are this server's own list
                return True

            def not_yet(**more):  # Finish waits for the other windows; under write_lock. None: it can go on
                if any(w != win and time.monotonic() - t < JOIN_WAIT for w, t in joining.items()):
                    return {
                        'finished': False,
                        'needs': 'waiting',
                        'error': 'A person is still typing in another window of this review, or its choices are still being saved. Try again when that is done.',
                        **more,
                    }
                if differ:
                    return {
                        'finished': False,
                        'needs': 'differences',
                        **more,
                        'error': 'Two windows hold different choices. Reload this page, then decide each one under "Choices That Differ Between Two Windows".',
                    }

            def version(wrote=True):
                return {'base': writes[-1][0]} if wrote and base else {}  # under write_lock, after keep()

            was = core.still_earlier(data.get('session'), decisions)
            if (
                hg['state'] == 'ready'
            ):  # #227: a group that a person started from one line, kept in the browser or in an earlier draft
                with hg_lock:
                    headgroups.widen(adds, hg['lines'], additions + leftasis.groups(as_is), **hg_basis['of'])

            def build():
                wo = core.apply_decisions(ai, items, decisions, reviewer, was)
                if dr_draft is not None or ((ai.get('language_parts') or {}).get('dictionary_rule') is not None):
                    core.apply_dictionary_rule(wo, dr_draft, reviewer=reviewer, date=date)
                refused = core.add_entries(wo, additions, adds, reviewer, forms=forms)
                morenumbers.add_proven(
                    wo, adds.get(morenumbers.KIND), alone(None)
                )  # the draft hides them as Finish does
                return wo, refused

            def checked():  # the check's verdict card by card, and the gaps left after it
                return core.problems(
                    R,
                    ai,
                    items,
                    decisions,
                    additions,
                    adds,
                    reviewer,
                    set_in,
                    forms=forms,
                    dict_state=dr_draft,
                    earlier=was,
                )

            def alone(probs):
                return autoclear.current(
                    auto, decisions, additions, out, probs, differ
                )  # the cards applied automatically, with the choices of this request

            if self.path == '/keep':
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(409, {'error': 'Finish has started: nothing more is kept.'})
                    if moved(base, win):
                        return joined()
                    wrote = keep()
                    now = {
                        **version(wrote),
                        **({'ocr_live': O.live(run_dir)} if wrote and has_cjk else {}),
                    }  # #227: the readings and the replaced words as this save left them, with their mark; a draft older than the one on disk gets none
                wo = build()[0]
                probs, gaps = checked()  # each card's problems and the gaps still open, for the line beside Finish
                return self.send(
                    200,
                    {
                        'kept': wrote,
                        **({} if wrote else {'older': True}),
                        'problems': probs,
                        'gaps': gaps,
                        **now,  # older: a newer draft is on disk
                        'move_previews': core.move_previews(data, decisions, additions, wo),
                    },
                )  # each move card's preview
            if self.path == '/draft':  # Build a draft PDF: kept as /keep does, then built in the background
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(409, {'error': 'Finish has started: no draft can be built now.'})
                    with draft_lock:
                        if draft['state'] == 'building':
                            return self.send(409, {'error': 'A draft is being built already.'})
                    if moved(base, win):
                        return joined()
                    ver = version(keep())  # before the state changes: a keep that fails leaves no build "under way"
                    with draft_lock:
                        draft.clear()
                        draft.update(state='building', started=time.time(), basis=saved_at)
                try:
                    wo = build()[0]
                    probs = checked()[0]  # what is left out, worded as on the cards (core.problems)
                except Exception as e:
                    with draft_lock:
                        draft.update(state='failed', error=f'The draft could not be started ({type(e).__name__}).')
                    return self.send(500, {**draft_state(), **ver})

                def started(p):  # a stop that came before apply.py started stops it too
                    jobs.hold('draft', p)

                def run():
                    try:
                        ij = os.path.join(
                            run_dir, '_intake', 'intake.json'
                        )  # #210: the corrections, as Finish attaches them
                        res = core.draft_pdf(
                            R,
                            data.get('pdf'),
                            ai,
                            wo,
                            draft_pdf,
                            items=items,
                            decisions=decisions,
                            additions=additions,
                            on_start=started,
                            figures=core.figure_review(data, decisions, additions, reviewer),
                            restored=restored,
                            corrections=ij if O.corrections(core.load(ij) or {}) else None,
                            checked=O.cjk_checked(run_dir, core.load(ij))
                            if core.load(os.path.join(run_dir, 'record.json'))
                            else (),
                        )  # #227: as the re-apply does; a run's first apply attaches none
                        res['corrections'] = [
                            {'page': x['page'], **dict(zip(('why', 'do'), O.left_words(x['reason'], x.get('word'))))}
                            for x in res.get('corrections') or []
                        ]  # #224: in the cards' words
                        with draft_lock:
                            draft.update(
                                state='ready',
                                seconds=res.pop('seconds'),
                                held=res.pop('held'),
                                whole=res.pop('whole'),
                                result={**res, 'problems': probs},
                                lang_parts=wo.get('language_parts'),
                                built_at=datetime.datetime.now().isoformat(timespec='seconds'),
                            )
                        boxes()  # #143: the draft's boxes, in the background
                    except Exception as e:  # ValueError: the page's own words
                        with draft_lock:
                            draft.update(
                                state='failed',
                                error=str(e)
                                if isinstance(e, ValueError)
                                else f'The draft could not be built ({type(e).__name__}).',
                            )
                    finally:
                        if jobs.closing():
                            with draft_lock:
                                draft.update(state='failed', error='The review page closed.')

                if not jobs.start(run):
                    with draft_lock:
                        draft.update(state='failed', error='The review page closed.')
                return self.send(202, {**draft_state(), **ver})
            if self.path == '/save':  # the Finish dialog's check (it saves the draft too; auto-save uses /keep)
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(409, {'error': 'Finish has started: nothing more is saved.'})
                    if moved(base, win):
                        return joined()
                    ver = version(keep())
                wo = build()[0]
                probs, gaps = checked()
                return self.send(
                    200,
                    {
                        'saved': True,
                        **ver,
                        'changes': len(core.diff(ai, wo)),
                        'problems': probs,
                        'gaps': gaps,
                        'unreviewed': len(
                            core.unreviewed(items, decisions, dict_state=dr_draft, ai_wo=ai, auto=alone(probs))
                        ),
                        'move_previews': core.move_previews(data, decisions, additions, wo),
                        'ocr_words_changed': O.ocrcover.changed_words(
                            core.load(os.path.join(run_dir, '_intake', 'intake.json')), wo, digest
                        ),
                    },
                )  # #224
            if self.path == '/finish':
                if not reviewer:
                    return self.send(400, {'error': 'Enter your name as the reviewer first.'})
                with write_lock:
                    if finishing.is_set() or done.is_set():
                        return self.send(
                            409,
                            {
                                'error': 'This review was already finished in another window. Open the run page to see the result.'
                            },
                        )
                    if moved(base, win):
                        return joined(finished=False, needs='joined')
                    ver = version(keep())
                    base = ver.get('base', base)
                    if wait := not_yet(**ver):
                        return self.send(200, wait)
                probs, open_gaps = checked()
                if (
                    probs['fields'] or probs['conflicts']
                ):  # anything that would be dropped and that a card can fix: not yet
                    return self.send(
                        200,
                        {
                            'finished': False,
                            'needs': 'invalid',
                            'error': 'Some choices cannot be applied yet.',
                            'problems': probs,
                            **ver,
                        },
                    )
                ids = alone(probs)
                left = core.unreviewed(items, decisions, dict_state=dr_draft, ai_wo=ai, auto=ids)
                if left and not body.get('accept_unreviewed'):
                    return self.send(
                        200,
                        {
                            'finished': False,
                            'needs': 'unreviewed',
                            'error': f'{len(left)} items are not reviewed yet.',
                            'unreviewed': left,
                            **ver,
                        },
                    )
                wo, refused = build()
                if refused:
                    return self.send(
                        400,
                        {
                            'error': 'Some of your additions cannot be applied: '
                            + '; '.join(f'{r["id"]}: {r["why"]}' for r in refused),
                            'refused': refused,
                        },
                    )
                ack = body.get('gaps_ack') if isinstance(body.get('gaps_ack'), dict) else {}
                gaps = [g for g in open_gaps if not str(ack.get(g['id']) or '').strip()]
                if gaps:
                    return self.send(
                        200,
                        {
                            'finished': False,
                            'needs': 'gaps',
                            'error': f'{len(gaps)} gaps are open.',
                            'gaps': gaps,
                            **ver,
                        },
                    )
                with write_lock:  # an auto-save or a check after this point is refused
                    if finishing.is_set() or done.is_set():
                        return self.send(
                            409,
                            {
                                'error': 'This review was already finished in another window. Open the run page to see the result.'
                            },
                        )
                    if moved(base, win):
                        return joined(finished=False, needs='joined')  # another window saved during the checks above
                    if wait := not_yet(**ver):
                        return self.send(200, wait)
                    finishing.set()
                    ok = False  # Ctrl+C now waits until the review is recorded (or refused)
                    try:
                        keep(last_word=True)  # the last word of the page, with the Finish dialog's name and notes
                        try:
                            v = core.finish(
                                R,
                                ai,
                                wo,
                                reviewer,
                                date,
                                'page',
                                decisions=decisions,
                                items=items,
                                additions=additions,
                                gaps_ack=ack,
                                figures=core.figure_review(data, decisions, additions, reviewer),
                                held_back=core.held_back_info(R, run_dir),
                                accept_held_back=bool(body.get('held_back_accepted')),  # #159
                                left=left_now(as_is, reviewer),
                                auto=autoclear.records(auto, ids, ai),
                                groups=c2groups.records(saved_now()[0].get(c2groups.PRESSES), decisions, additions),
                                restored=restored,
                            )
                        except ValueError as e:
                            return self.send(400, {'error': str(e)})
                        result.update(v)
                        ok = True
                        self.send(
                            200,
                            {
                                'finished': True,
                                'changes': len(v['changes']),
                                'dropped': v['dropped_on_check'],
                                'counts': v.get('counts'),
                                'gaps': v.get('gaps') or [],
                            },
                        )
                    finally:
                        if ok:  # `finishing` refuses the other requests until this answer is sent
                            self.after = done.set
                        else:
                            finishing.clear()
                return

    srv = None
    for p in range(port, port + 20):
        try:
            srv = Server(('127.0.0.1', p), H)
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit(f'no free port between {port} and {port + 19}: pass --port')
    url = f'http://localhost:{srv.server_address[1]}/'
    print(
        f'review page: {url}\n  open it in a browser (from WSL, a Windows browser works too). '
        + (
            'Finish OCR review records the verdict and closes it; Ctrl+C or Close without a verdict closes it with none.'
            if ocr_only
            else 'Ctrl+C stops without finishing; your choices are saved to review_decisions.json as you make them, and kept in the browser.'
        ),
        flush=True,
    )
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    serving, launched = threading.Event(), False

    def serve_loop():
        serving.set()
        srv.serve_forever()

    try:  # #147: the threads start inside it, so a Ctrl+C as the page starts
        jobs.start(warm_up)  # takes the same path (it once ended in a traceback, while
        jobs.start(heavy)
        launched = True  # a request the server had already taken in was cut off)
        threading.Thread(target=serve_loop, daemon=True).start()
        while not done.wait(0.5):
            pass  # a short wait, so Ctrl+C is seen
    except KeyboardInterrupt:
        close_gate()  # a Finish or a verdict under way is written whole first
        if launched and serving.wait(5):  # never when serve_forever didn't start: shutdown() would wait forever
            srv.shutdown()
            srv.server_close()
        close_down()  # a draft being built is stopped, never waited for
        if page_text:
            page_text.close()
        if not done.is_set() or ocr_only:
            print(
                '\nstopped: '
                + (
                    'the OCR review page is closed.'
                    if ocr_only
                    else 'the review is not finished. Run the same command again to carry on.'
                )
            )
            return None
        print('\nCtrl+C came while Finish was being recorded: the review is recorded')
        return result
    close_gate()  # a request that came in as the page closed: let it end
    srv.shutdown()
    srv.server_close()  # a window that asks from now on is refused at once; it would wait for an answer that never comes
    close_down()
    if page_text:
        page_text.close()
    return result
