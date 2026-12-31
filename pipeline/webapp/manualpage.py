"""webapp/manualpage.py: the Accessibility Evaluation page (issue #38, stage 2; "Manual Checks" in the records and the code) and
the run page's strip after "Ready to Ship?". The app
serves the page itself; recording and drafts go through review/manual.py (the one writer, also manual_checks.py's), so
the app adds no rule of its own: lib/release.py's checklist and validate() are the one source.

    state(R, run)        the page's data (what it shows; the disk hash once, as data, for Record's shown_sha256)
    parent_results(R, rec)  a run made from a hand-edited PDF (#99): the results recorded in the run it came from, read
                         only, for Previous Results and Start from these notes; never in `rel`, so they never count here
    page(R, run, msg)    the page's HTML: escaped throughout, its data in a JSON block (<, > and & escaped), /app/manual.js.
                         In order: the header with the book's facts, the status, the scorecard (report_html.py scorecard(), once
                         anything is recorded), the switcher, then PAC 2026 and the Screen-Reader Test, one shown at a time: each
                         a grid of its checks by area (release.AREAS), what the automated checks found (lib/evidence.py) beside
                         each one, and a bar that says how far it is. Its styles are webapp/evaluation.css; the areas, the
                         evidence and the progress are worked out when the page is drawn, never stored
    strip(R, rec)        the strip's data for /api/run/<run> (webapp/runs.py state(): manual)
    disk_sha(path)       the remediated PDF's sha256 for display only, cached by (path, size, mtime_ns, ino, ctime_ns);
                         Record never uses it: review/manual.py hashes the file afresh under the record lock

Plain words for library staff: no hashes, folder or option names on the page, and no file name but the header's "Source
PDF"; a version is named by its session; a language is named, never shown as its code.
"""

import os, json, html, threading, urllib.parse
from lib import release as REL, glance as G, contrast, evidence as V, langtag, dates as D, editlinks
from lib.titles import title_case as TC
from review import sessions as S, manual as M  # imported at the app's start: manual.CODE is the running code's
from . import home as HM, runmeta as RM


def E(x):
    return html.escape('' if x is None else str(x))  # every value escaped, whatever its type


_cache, _cache_lock = {}, threading.Lock()


def disk_sha(p):
    """The file's sha256, cached by (path, size, mtime_ns, inode, ctime_ns): for display only."""
    try:
        st = os.stat(p)
    except OSError:
        return None
    key = (os.path.realpath(p), st.st_size, st.st_mtime_ns, st.st_ino, st.st_ctime_ns)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    h = REL.sha_file(p)
    with _cache_lock:
        for k in [k for k in _cache if k[0] == key[0]]:
            del _cache[k]
        _cache[key] = h
    return h


def _rec(R):
    return S.load(os.path.join(R, 'record.json')) or {}


def disk_state(R, rec):
    """{same: True | False | None, sha}: None when the record has no output_sha256 yet (every run made before 2026-11:
    the first Record takes the disk hash, after stage 1's session cross-check), never "changed" for them."""
    out = (rec.get('document') or {}).get('output')
    p = os.path.join(R, out) if out else None
    sha = disk_sha(p) if p and os.path.isfile(p) else None
    want = (rec.get('document') or {}).get('output_sha256')
    return {'same': None if not want or sha is None else sha == want, 'sha': sha, 'missing': sha is None}


def app_sha(R, rec):
    """The current version's hash as the app sees it: the record's output_sha256, else (a run made before 2026-11, F1) the
    file on disk's (cached). The record comes first because base_ok is that version's (its work order, OCR text and
    safety checks): a file on disk that differs from it is a changed file, never the version the status is about (review
    18 K1). Mark as shipped (stage 4) is gated on status['current']['name'] == 'Ready' and disk_state()['same'] is not False."""
    return (rec.get('document') or {}).get('output_sha256') or disk_state(R, rec)['sha']


CHANGED_STATUS = "Not Ready (the book's PDF has changed since this report was made)"
MISSING_STATUS = "Not Ready (the book's remediated PDF is missing)"
SHIPPED_WARNING = 'The current PDF has changed since this report was made.'
SHIPPED_MISSING = 'The current PDF is missing.'


def wrong_file(R, rec):
    """(status, warning beside "Shipped") when the book's PDF is not the file its record is about: changed on disk since, or missing (removed or
    renamed); None when nothing is wrong with it. The one rule for Home, the run page's strip and its "Ready to Ship?" card. A cleared book's
    PDF was removed on purpose, and a record that names no PDF says nothing about one."""
    d = disk_state(R, rec)
    if d['same'] is False:
        return CHANGED_STATUS, SHIPPED_WARNING
    if d['missing'] and (rec.get('document') or {}).get('output') and not REL.cleared(R):
        return MISSING_STATUS, SHIPPED_MISSING
    return None


def app_glance(R, rec, g, rel=None):
    """with_release() as the app reads it: against app_sha(); and when the file on disk is not the one the record describes
    or is missing (wrong_file), the status says so and is never Ready (K1)."""
    from review import ocrcover

    rel = rel if rel is not None else REL.load(R, rec)
    out = G.with_release(
        g, ocrcover.current(R, rec), rel, cur=app_sha(R, rec)
    )  # #227: an older approval of the OCR text, read for what it was given for
    wrong = wrong_file(R, rec)
    if wrong:
        st = dict(out.get('status') or {})
        if st.get('name') == REL.SHIPPED:  # a shipped book keeps "Shipped", with the warning beside it (Patrick, 21 §D)
            st.update(warning=wrong[1], text=REL.with_issues(REL.SHIPPED, st.get('issues') or 0) + ' · ' + wrong[1])
        else:
            st.update(name=REL.NOT_READY, text=wrong[0], newer=None)
        st['current'] = {
            'name': REL.NOT_READY,
            'issues': (st.get('current') or {}).get('issues', 0),
        }  # Ship stays refused
        out = dict(out, ready=False, status=st)
    return out


def ship_gate(R, rec, g=None, rel=None):
    """Whether "Mark as shipped" is offered (CLAUDE.md note (d)), worked out as the app reads the book: status['current']
    is Ready (app_glance), the file on disk is unchanged (disk_state same is not False), no refusal stands (being_made and
    the disk checks, in Ship's own words: N1), and no shipment that is not withdrawn has this file's hash (03 §3.3, M1).
    {ok, why (plain words or None), shipped (that live shipment, or None)}. Never read from runs.ready()."""
    rel = rel if rel is not None else REL.load(R, rec)
    g = g if g is not None else app_glance(R, rec, rec.get('glance') or {'ship': []}, rel)
    live = REL.live_shipment(rel, app_sha(R, rec))
    if live:
        return {
            'ok': False,
            'shipped': live,
            'why': f'This version was shipped on {D.day(live.get("shipped"))} (Shipment {live.get("n")}).',
        }
    why = refusal(R, rec, disk_state(R, rec))
    if why:
        return {'ok': False, 'shipped': None, 'refused': True, 'why': M.ship_words(why)}
    cur = ((g.get('status') or {}).get('current') or {}).get('name')
    if cur != REL.READY:
        need = [G.ship_name(x) for x in g.get('ship') or [] if not x.get('ok')]
        return {
            'ok': False,
            'shipped': None,
            'not_ready': True,
            'why': 'This version is not ready to ship' + (f': {", ".join(need)} still unsatisfied.' if need else '.'),
        }
    return {'ok': True, 'shipped': None, 'why': None}


CHANGED_BY_HAND = (
    "The book's PDF has changed since this report was made, so no check can be recorded for it. "
    'Whoever looks after the app can check it.'
)
MISSING = "The book's remediated PDF is missing, so no check can be recorded for it. Whoever looks after the app can check it."


def refusal(R, rec, disk):
    if disk['missing']:
        return MISSING
    why = M.being_made(R)
    if why:
        return why
    if disk['same'] is False:
        return CHANGED_BY_HAND
    if not RM.whole_intake(R):
        return RM.REFUSED
    if disk['same'] is None and not why:  # no recorded hash yet: the first Record's adopt_hash check, shown now (G6)
        sid = (rec.get('review') or {}).get('session')
        try:
            want = (((S.session(R, sid) if sid else None) or {}).get('version') or {}).get('pdf_sha256')
        except S.Damaged as e:
            return str(e)  # the PDF can't be checked against it
        if want and disk['sha'] and want != disk['sha']:
            return M.NOT_LAST_REVIEW
    return None


def strip_words(why):
    """A standing refusal in the strip's words: one line for recording results and for "Mark as shipped" (review 29 R2;
    the evaluation page keeps Record's words, a POST to Ship gets ship_words())."""
    import re

    if not why:
        return why
    m = re.match(r'Session (\d+) is finished and not yet applied', why)
    if m:
        return (
            f'Session {int(m.group(1))} is finished and not yet applied: its result will replace this version, so nothing can be '
            'recorded or marked as shipped now. Check the new version once it is applied.'
        )
    m = re.match(r'The record of Session (\d+) of this book can\'t be read, so it isn\'t known', why)
    if m:
        return (
            f"The record of Session {int(m.group(1))} of this book can't be read, so it isn't known whether a newer version is waiting: nothing "
            'can be recorded or marked as shipped. Whoever looks after the app can check it.'
        )
    return {
        CHANGED_BY_HAND: "The book's PDF has changed since this report was made, so no results can be recorded for it and it can't be "
        'marked as shipped. Whoever looks after the app can check it.',
        MISSING: "The book's remediated PDF is missing, so no results can be recorded for it and it can't be marked as shipped. "
        'Whoever looks after the app can check it.',
        M.PROMOTING: 'A new version was being put in place and did not finish, so nothing can be recorded or marked as shipped now. '
        'Whoever looks after the app can finish it.',
        M.MAKING: 'A new version of this book is being made, so nothing can be recorded or marked as shipped now. Check it once it is done.',
        M.OUT_OF_STEP: "This book's record is out of step with its review sessions, so nothing can be recorded or marked as shipped. "
        'Whoever looks after the app can check it.',
        M.NOT_LAST_REVIEW: "The PDF on disk is not the one this book's last review produced, so nothing can be recorded or marked as shipped.",
    }.get(why, why)


def version(R, rec):
    """The current version in words: ("the version from Session 6", "applied on October 30, 2026 at 2:02 PM")."""
    sid = S.current_id(rec)
    if str(sid).isdigit():
        try:
            s = S.session(R, sid) or {}
        except S.Damaged:
            s = {}  # its record can't be read: the record's own time
        when = s.get('applied') or rec.get('written') or ''
        return {'session': sid, 'label': f'the version from Session {int(sid)}', 'when': _when(when, 'applied')}
    return {
        'session': None,
        'label': 'the version applied without a review',
        'when': _when(rec.get('written') or '', 'made'),
    }


def _when(iso, verb):
    return f'{verb} on {D.when(iso)}' if str(iso or '').strip() else ''


def ver_label(c, cur):
    if REL.sha_of(c) == cur:
        return 'this version'
    s = (c.get('pdf') or {}).get('session')
    return f'a previous version (Session {int(s)})' if str(s or '').isdigit() else 'a previous version'


def book(rec):
    """The remediated PDF's own title (verify read it from that file), else the original's name without ".pdf"; and its
    language by name."""
    doc = (rec.get('verify') or {}).get('doc') or {}
    title = (doc.get('title') or doc.get('xmp_title') or '').strip()
    if not title:
        f = (rec.get('document') or {}).get('file') or ''
        title = f[:-4] if f.lower().endswith('.pdf') else f
    lang = doc.get('lang')
    return {
        'title': title or 'this book',
        'lang': langtag.norm(lang) if lang else None,
        'lang_name': langtag.name(lang) if lang else None,
    }


def facts(rec, v):
    """The header's facts after the PDF's title, as the run page's: [(label, value)]; one the record doesn't have is left out."""
    doc = rec.get('document') or {}
    n = doc.get('pages')
    return [
        (k, x)
        for k, x in (
            ('Source PDF', doc.get('file')),
            ('Pages', f'{n:,}' if isinstance(n, int) else n),
            ('Version', f'Session {int(v["session"])}' if v['session'] else 'Applied Without a Review'),
        )
        if x
    ]


def lang_words(b):
    if not b['lang']:
        return 'not set'
    return b['lang_name'] or "a language the app can't name; it is in the report"


# the hint when the pipeline found none (Patrick, 2026-11-01): what was not found, then that the check may be Not Applicable
NONE_FOUND = {
    'ocr_pages': 'No page of this book has OCR text',
    'formulas': 'No formulas were detected in this book',
    'figures': 'No figures were found in this book',
    'tables': 'No tables were found in this book',
    'links': 'No links were found in this book',
    'lists': 'No lists were found in this book',
}


def none_found(kind):
    # formulas (#227, 181c): most equations carry no formula tag and only those with a number at the right are found, so none found is no proof
    if kind == 'formulas':
        return f'{NONE_FOUND[kind]}, but some may have been missed. If the book has none, this check may be marked "Not Applicable."'
    return f'{NONE_FOUND[kind]}, so this check may be marked "Not Applicable."'


PARENT_GONE = "The run this edit came from is no longer in its folder, so its results can't be shown here."
PARENT_UNREADABLE = "The results recorded in the run this edit came from can't be read."
PARENT_NONE = 'No results were recorded in the run this edit came from.'
PARENT_CLEARED = "That run's files were cleared after it shipped; its results are kept."


def _parent_ok(prel):
    """Whether another run's checks.json has the shape every reader here relies on: each part a list of checks, each check a
    dict whose pdf, fields, items (each a dict) and notes are of the right kind. A file that doesn't is rejected whole
    (said in words), never read entry by entry, so no half of a history is shown as if it were all of it."""
    for sec in REL.SECTIONS:
        xs = prel['checks'].get(sec)
        if not isinstance(xs, list):
            return False
        for c in xs:
            if not isinstance(c, dict):
                return False
            if not all(isinstance(c.get(k) or {}, dict) for k in ('pdf', 'fields', 'items')):
                return False
            if not all(isinstance(v, dict) for v in (c.get('items') or {}).values()):
                return False
            if not isinstance(c.get('notes') or '', str):
                return False
    return True


def parent_results(R, rec):
    """A run made from a hand-edited PDF (#99): the results recorded in the run it came from, for this page only. None for
    any other run. {label, why (plain words when they can't be shown), note (a cleared run), checks: {section: [check with
    version, failed], newest first}, fails: [(section, item label, note)] from its latest results on the file that was
    edited}. They are read only and never join this run's own (release.load): they were made on another file, so they
    can't satisfy "Accessibility Evaluation" here."""
    par = editlinks.parent(R, rec)
    if not par:
        return None
    P = par['run']
    out = {
        'label': par['label'],
        'why': None,
        'note': None,  # the name the run page and review.html show
        'checks': {s: [] for s in REL.SECTIONS},
        'fails': [],
    }
    if par['state'] == 'removed':
        return dict(out, why=PARENT_GONE)
    try:
        prel = REL.load(P)
        if not _parent_ok(prel):
            return dict(out, why=PARENT_UNREADABLE)
        if not REL.any_recorded(prel):
            return dict(out, why=PARENT_NONE)
        cl = REL.cleared(P)  # only a finished clearing: a planned one or an unreadable file says nothing
        if cl and cl.get('state') == 'done' and not cl.get('unreadable'):
            out['note'] = PARENT_CLEARED
        he = editlinks.hand_edit(R, rec) or {}
        base, last = he.get('base_sha256'), (he.get('parent') or {}).get('output_sha256')

        def words(c):
            s = REL.sha_of(c)
            n = REL._session(c)  # "Session 2", as ver_label says it for a run's own results
            w = (
                'the version that was edited'
                if s and s == base
                else "that run's last version"
                if s and s == last
                else 'a previous version of that run'
            )
            return w + (f' ({n})' if n else '')

        for sec in REL.SECTIONS:
            xs = prel['checks'].get(sec) or []
            out['checks'][sec] = [dict(c, version=words(c), failed=REL.issues(c, sec)) for c in reversed(xs)]
            c = REL.latest(prel, sec, base) or REL.latest(prel, sec, last)
            for k in REL.issues(c, sec) if c else []:
                out['fails'].append((sec, REL.label(sec, k), ((c.get('items') or {}).get(k) or {}).get('note') or ''))
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return dict(out, why=PARENT_UNREADABLE, note=None, checks={s: [] for s in REL.SECTIONS}, fails=[])
    return out


def parent_line(par, done=()):
    """The line naming the Fails the run this edit came from noted, so they are checked first; None without any. A part
    this run already has its own results for (done) is left out: its Fails were checked."""
    fs = [x for x in (par or {}).get('fails') or [] if x[0] not in done]
    if not fs:
        return None
    bits = [f'{REL.SECTION_NAMES[s]}: {lab}' + (f' ({note})' if note else '') for s, lab, note in fs]
    n = len(fs)
    return f'The run this edit came from noted {n} issue{"" if n == 1 else "s"}: {"; ".join(bits)}. Check these first.'


SECTION_ID = {'pac': 'pac', 'screen_reader': 'screen-reader'}
RECORD_LABEL = {'pac': 'Record the PAC 2026 results', 'screen_reader': 'Record the screen-reader test results'}

PREV_NOTES = 2  # notes from other results shown beside a check: the newest, each text once


def prev_notes(key, current, earlier, draft_earlier, parent):
    """The notes other results have for one check, newest first: [{from, text}], `from` naming the result in words. A note
    is offered for copying; its result is only named, never copied, and "Checked By" is not here at all."""

    def one(c, where):
        it = (c.get('items') or {}).get(key) or {}
        r = REL.RESULT_NAMES.get(it.get('result'))
        return {'from': where + (f', marked "{r}"' if r else ''), 'text': (it.get('note') or '').strip()}

    xs = [one(current, 'In the current results')] if current else []
    if draft_earlier:
        xs.append(
            one(
                {'items': {key: {'note': ((draft_earlier.get('items') or {}).get(key) or {}).get('note')}}},
                'In your unfinished results for a previous version',
            )
        )
    xs += [
        one(c, 'In previous results for this version' if c['version'] == 'this version' else f'On {c["version"]}')
        for c in earlier
    ]
    xs += [one(c, f'In the run this edit came from, on {c["version"]}') for c in parent]
    out, had = [], set()
    for x in xs:
        if x['text'] and x['text'] not in had:
            had.add(x['text'])
            out.append(x)
    return out[:PREV_NOTES]


evidence_of = V.of_run  # the evidence for every check, with what only the run folder can say


def with_evidence(R, sec, data):
    """An evaluation part as it is recorded: beside each "Pass", what the automated check said, when it could not confirm the item
    (REL.UNCONFIRMED). Worked out here from the record; what the browser sent under that name is dropped. A Pass is never refused for it. When what
    the check said can't be read, nothing says it confirmed anything: every Pass is marked."""
    if not isinstance(data, dict) or not isinstance(data.get('items'), dict):
        return data
    import report_html as H

    rec = _rec(R)
    try:
        ev = evidence_of(R, rec, app_glance(R, rec, H.glance_of(R, rec)))
    except Exception:
        ev = None
    out = {}
    for k, it in data['items'].items():
        if isinstance(it, dict):
            it = {a: b for a, b in it.items() if a != 'evidence_at_save'}
            if it.get('result') == 'pass' and (ev is None or (ev.get(k) or {}).get('label') == V.PERSON):
                it['evidence_at_save'] = REL.UNCONFIRMED
        out[k] = it
    return dict(data, items=out)


def answers(sec, check):
    """The newest recorded check's answers as manual.js answers() lists its own: only to tell whether what this browser kept
    is what was recorded, never put in the form. None when they can't be read."""
    try:
        d = REL.clean_draft(sec, check)
    except REL.Invalid:
        return None
    return [
        sorted([k, v] for k, v in d['fields'].items() if v),
        sorted([k, i['result'], i['note']] for k, i in d['items'].items() if i['result'] or i['note']),
        d['notes'],
    ]


def state(R, run):
    return _state(R, run)[0]


def _state(R, run):
    """(the page's data, the scorecard's lines of HTML): the second is only the page's, never the API's."""
    R = os.path.abspath(R)
    rec = _rec(R)
    import report_html as H

    rel = REL.load(R, rec)
    disk = disk_state(R, rec)
    cur = app_sha(R, rec)  # the record's, else the disk's (F1; K1)
    labels = H.labels_of(R, rec)
    try:
        g = app_glance(R, rec, H.glance_of(R, rec, labels), rel)
    except Exception:
        g = app_glance(R, rec, rec.get('glance') or {'ship': []}, rel)
    drafts = M.load_drafts(R)
    par = parent_results(R, rec)  # read only; never joins rel (#99)
    seen = contrast.evidence(rec)  # #226: what the automated check found, shown beside the item; it selects nothing
    ev = evidence_of(R, rec, g)  # the same for every check (lib/evidence.py)
    secs = {}
    for sec in REL.SECTIONS:
        xs = rel['checks'].get(sec) or []
        current = REL.latest(rel, sec, cur)
        earlier = [
            dict(c, version=ver_label(c, cur), failed=REL.issues(c, sec)) for c in reversed(xs) if c is not current
        ]
        d = M.stored(drafts, sec)
        draft = d if d.get('data') and d.get('for_sha256') == cur else None
        draft_earlier = d if d.get('data') and d.get('for_sha256') != cur else None
        parent = (par or {}).get('checks', {}).get(sec) or []
        items = []
        for x in REL.CHECKLIST[sec]:
            e = ev[x['key']]
            items.append(
                {
                    'key': x['key'],
                    'label': x['label'],
                    'help': x['help'],
                    'pages': bool(x.get('pages')),
                    'optional': bool(x.get('optional')),
                    'results': [{'value': r, 'label': REL.RESULT_NAMES[r]} for r in x['results']],
                    'hint': f'{e["label"]}: {none_found(x["found"]) if e["none"] else e["text"]}',
                    'evidence': e['label'],
                    'none': e['none'],
                    'where': G.pages_text(e['pages'], labels) if e['pages'] else '',
                    'section': e['section'],
                    'prev': prev_notes(x['key'], current, earlier, (draft_earlier or {}).get('data'), parent),
                }
            )
        secs[sec] = {
            'key': sec,
            'id': SECTION_ID[sec],
            'name': REL.SECTION_NAMES[sec],
            'record': RECORD_LABEL[sec],
            'fields': [{'key': k, 'label': lab, 'required': req} for k, (lab, req) in REL.FIELDS[sec].items()],
            'items': items,
            'current': dict(current, state=REL.state(rel, sec, current, cur), failed=REL.issues(current, sec))
            if current
            else None,
            'earlier': earlier,
            'draft': {'data': draft['data'], 'saved_at': draft['saved_at']} if draft else None,
            'draft_earlier': {'data': draft_earlier['data'], 'from': 'a previous version'} if draft_earlier else None,
            'tombstone': d.get('cleared'),
            'stored_at': M.saved_time(d) or None,
            'base_revision': M.revision(sec, rel, d, disk['sha']),
            'recorded': answers(sec, xs[-1]) if xs and 'cleared' in d else None,
            'failed_last': REL.issues(current, sec) if current else [],
            'parent': parent,
        }
    st = g.get('status') or {}
    base = '/run/' + '/'.join(urllib.parse.quote(x, safe='') for x in run.split('/')) + '/'
    try:
        card = H.scorecard(R, rec, g, labels, base)
    except (OSError, ValueError, KeyError, TypeError):
        card = []  # as results_data(): the form still works without it
    v = version(R, rec)
    return (
        {
            'run': run,
            'base': base,
            'book': book(rec),
            'version': v,
            'facts': facts(rec, v),
            'sha': disk['sha'],
            'disk': {'same': disk['same']},
            'status': st.get('text') or ('Ready' if g.get('ready') else 'Not Ready'),
            'status_name': st.get('name'),
            'newer': st.get('newer'),
            'ready': {
                'answer': 'Yes' if g.get('ready') else 'No',
                'lines': [
                    {'what': x['what'], 'name': G.ship_name(x), 'ok': x['ok'], 'text': x['text']}
                    for x in g.get('ship') or []
                ],
            },
            'needs': (g.get('needs_person') or {}).get('total'),
            'contrast': seen,
            'refusal': refusal(R, rec, disk),
            'sections': secs,
            'downloads': downloads_data(R, rec, g, page=True),
            'parent': {k: par[k] for k in ('label', 'why', 'note')} if par else None,
            'parent_line': parent_line(par, {k for k, v in secs.items() if v['current']}),
        },
        card,
    )


# ------------------------------------------------------------------ the strip (run page), from /api/run/<run>
def strip(R, rec):
    """The strip's data: the live status (with the card's, to say when they differ), the disk check, any refusal, Mark as
    shipped and the downloads. The card right above it says each requirement, so the strip has no line per part (Patrick,
    2026-11-01). Cheap: the cached disk hash and the stored glance with release/ worked out now.
    making: the refusal is one an apply explains while it runs (a reviewed version not in place yet); the panel then says
    so in a plain note instead, and only while the apply really runs (webapp/runs.py apply_running)."""
    R = os.path.abspath(R)
    rel = REL.load(R, rec)
    disk = disk_state(R, rec)
    g0 = rec.get('glance') or {}
    try:
        lg = app_glance(R, rec, g0 if g0.get('ship') else {'ship': []}, rel)
        live = lg.get('status') or {}
    except (KeyError, TypeError, ValueError):
        lg, live = {'status': {}}, {}
    card = g0.get('status') or {}
    return {
        'status': live.get('text'),
        'newer': live.get('newer'),
        'card_status': card.get('text'),
        'card_newer': card.get('newer'),
        'disk_same': disk['same'],
        'disk_missing': disk['missing'],
        'refusal': strip_words(refusal(R, rec, disk)),
        'making': not disk['missing'] and M.being_made(R) not in (None, M.OUT_OF_STEP),
        'downloads': downloads_data(R, rec, lg),
        'ship': ship_data(R, rec, lg, rel),
        'results': results_data(R, rec),
    }


def results_data(R, rec):
    """The evaluation's results for the strip: one line per part. The full results (escaped HTML, report_html.eval_view) and
    the shipments are in the scorecard below it; the strip shows them only on a page that has no scorecard, a report made
    before it (webapp/server.py with_strip, panel.js resultsBlock). None while nothing is recorded or shipped."""
    import report_html as H  # imported here: the report code is heavy, and only this needs it

    try:
        v = H.eval_view(R, rec)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not v:
        return None
    return {
        'parts': [
            {
                'key': x['sec'],
                'name': x['name'],
                'for': x['for'],
                'words': x['words'],
                'full': x['full'],
                'done': x['state'] == 'completed',
            }
            for x in v['parts']
        ],
        'ships': [
            f'Shipment {x["n"]} by {x["by"]} on {x["day"]}'
            + (
                f', withdrawn by {x["withdrawn"]["by"]} on {x["withdrawn"]["day"]}: {x["withdrawn"]["reason"]}'
                if x['withdrawn']
                else ''
            )
            for x in v['ships']
        ],
    }


def ship_data(R, rec, g, rel):
    """The strip's "Mark as shipped": the gate (ship_gate), the hash the page shows (sent back with the POST, never shown),
    the version in words and the issues noted that ship with it. "This version is not ready to ship: …" is not repeated on
    the strip: the card above it says what is unsatisfied (Patrick, 2026-11-01); nor is a refusal that stands: the strip's
    own refusal line covers both actions (strip_words, review 29 R2). A POST still gets either as its refusal."""
    try:
        gate = ship_gate(R, rec, g, rel)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    live = REL.live_shipments(rel)
    return {
        'ok': gate['ok'],
        'shipped': {'n': live[-1].get('n'), 'day': D.day(live[-1].get('shipped'))}
        if live
        else None,  # what "Withdraw this shipment" is about
        'why': None if gate.get('not_ready') or gate.get('refused') else gate['why'],
        'sha': app_sha(R, rec),
        'version': version(R, rec)['label'],
        'issues': ((g.get('status') or {}).get('current') or {}).get('issues') or 0,
    }


def downloads_data(R, rec, g=None, page=False):
    """The versions the "Available Downloads" picker offers (webapp/downloads.py: only those whose PDF exists), each with
    its label and the line saying how its files are marked. No file name, no hash. page: the evaluation page's, where a
    version that is not the current one also says that results there are the current version's (review 29 R1)."""
    from . import downloads as DL  # imported here: downloads imports this module

    try:
        vs = DL.versions(R, rec, g)
    except (OSError, ValueError, KeyError, TypeError):
        return {'versions': []}
    return {
        'versions': [
            {
                'id': x['id'],
                'label': x['label'],
                'marked': ' '.join(
                    w
                    for w in (DL.marked_line(x['state']), DL.EARLIER_HERE if page and x['id'] != 'current' else '')
                    if w
                ),
            }
            for x in vs
        ]
    }


def downloads_form(base, dd, p='mc', hx='h2'):
    """ "Available Downloads": the heading (the select's label, inside it), the select under it, the line saying how the
    chosen version's files are marked, then the two buttons in a row. A GET form, so it works by keyboard and without the
    script. panel.js dlForm() draws the same on the run page's strip (Patrick, 2026-11-01)."""
    vs = dd.get('versions') or []
    if not vs:
        return ''
    opts = ''.join(f'<option value="{E(x["id"])}" data-marked="{E(x["marked"])}">{E(x["label"])}</option>' for x in vs)
    m = vs[0]['marked']  # empty for a shipped version: the line is hidden, the select not tied to it
    return (
        f'<form class="pp-dl" method="get" action="{E(base)}download">'
        f'<{hx} id="{p}-dl-h"><label for="{p}-dlv">Available Downloads</label></{hx}>'
        f'<select id="{p}-dlv" name="v"' + (f' aria-describedby="{p}-dl-marked"' if m else '') + f'>{opts}</select>'
        f'<p id="{p}-dl-marked" class="pp-note"' + ('' if m else ' hidden') + f'>{E(m)}</p>'
        '<div class="pp-row"><button type="submit" name="what" value="pdf">Download the remediated PDF</button>'
        '<button type="submit" name="what" value="record">Download the record (ZIP)</button></div></form>'
    )


# ------------------------------------------------------------------ the page's HTML
def _json_block(obj):
    """JSON safe inside <script type="application/json">: <, > and & escaped, so a note holding "</script>" stays text."""
    return json.dumps(obj, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


def _fid(p, field):
    return f'{p}-{field.replace(".", "-")}'


def _result_table(sec_key, c):
    rows = []
    items = c.get('items') or {}
    for x in REL.CHECKLIST[sec_key] + list(REL.RETIRED[sec_key]['items'].values()):
        retired = x['key'] in REL.RETIRED[sec_key]['items']
        if retired and x['key'] not in items:
            continue  # an older record's retired row: shown as recorded
        it = items.get(x['key']) or {}
        res = REL.RESULT_NAMES.get(it.get('result'), 'Not Answered')
        bold = it.get('result') == 'fail'
        own = f'<br><span class="mc-help">{E(REL.OWN_CHECK_SAVED)}</span>' if REL.unconfirmed(it) else ''
        rows.append(
            f'<tr><th scope="row" class="mc-item-c">{E(x["label"])}{" (no longer asked)" if retired else ""}</th>'
            f'<td class="mc-res">{"<strong>" + E(res) + "</strong>" if bold else E(res)}{own}</td><td class="mc-note">{E(it.get("note") or "")}</td></tr>'
        )
    f = c.get('fields') or {}
    fields = [f'{E(lab)}: {E(f[k])}' for k, (lab, _) in REL.FIELDS[sec_key].items() if f.get(k)] + [
        f'{E(lab)} (no longer asked): {E(f[k])}' for k, lab in REL.RETIRED[sec_key]['fields'].items() if f.get(k)
    ]
    if f.get('pages_checked'):
        fields.append(f'Pages Checked: {E(f["pages_checked"])}')
    return (
        (f'<p>{" · ".join(fields)}</p>' if fields else '')
        + '<div class="mc-tw"><table><thead><tr><th scope="col">Item</th><th scope="col">Result</th><th scope="col">Notes</th></tr></thead><tbody>'
        + ''.join(rows)
        + '</tbody></table></div>'
        + (f'<p><strong>Other Notes:</strong></p><p class="mc-pre">{E(c["notes"])}</p>' if c.get('notes') else '')
    )


def _form(st, s, p):
    """The section's form: filled from its draft (same version) when there is one; manual.js keeps it saved."""
    d = (s.get('draft') or {}).get('data') or {}
    fv = d.get('fields') or {}
    iv = d.get('items') or {}
    out = [
        f'<form id="{p}-form" class="mc-form" data-section="{s["key"]}" novalidate>',
        f'<div id="{p}-errs" class="mc-errsum" tabindex="-1" role="group" aria-labelledby="{p}-errs-h" hidden></div>',
    ]

    def field(key, label, required, value, hint=None):
        fid = _fid(p, key)
        req = '' if required else ' <span class="mc-opt">(optional)</span>'
        return (
            f'<div class="mc-field"><label for="{fid}">{E(TC(label))}{req}</label>'
            + (f'<p class="mc-help" id="{fid}-help">{E(hint)}</p>' if hint else '')
            + f'<input type="text" id="{fid}" data-field="{E(key)}" value="{E(value or "")}" autocomplete="{"name" if key == "by" else "off"}"'
            + (' aria-required="true"' if required else '')
            + f' aria-describedby="{fid}-err'
            + (f' {fid}-help' if hint else '')
            + '">'
            f'<p class="mc-err" id="{fid}-err" hidden></p></div>'
        )

    if s['fields']:
        out.append(
            '<div class="mc-sign">'
            + ''.join(field(f'fields.{f["key"]}', f['label'], f['required'], fv.get(f['key'])) for f in s['fields'])
            + '</div>'
        )
    failed_last = set(s.get('failed_last') or [])
    by = {it['key']: it for it in s['items']}
    # the checks the record shows the book has nothing for: "Not Applicable" in one step (manual.js fills it)
    none = [it['label'] for it in s['items'] if _bulk(it, failed_last)]
    if none:
        out.append(
            f'<div class="mc-bulk" id="{p}-bulk" hidden><p id="{p}-bulk-t"></p><button type="button" data-bulk aria-describedby="{p}-bulk-t"></button></div>'
        )
    out.append('<div class="mc-grid">')
    shown = [(a, name, [k for k in keys if k in by]) for a, name, keys in REL.AREAS]
    for i, (a, name, keys) in enumerate(x for x in shown if x[2]):
        done = sum(bool((iv.get(k) or {}).get('result')) for k in keys)
        out.append(
            f'<h4 id="{p}-a-{a}">{E(name)} <span class="mc-n" data-area="{E(" ".join(keys))}">{done} of {len(keys)}</span></h4>'
            f'<table class="mc-t" role="table" aria-labelledby="{p}-a-{a}"><colgroup><col class="c1"><col class="c2"><col class="c3"><col></colgroup>'
            f'<thead role="rowgroup"{"" if i == 0 else " class=" + chr(34) + "vh" + chr(34)}><tr role="row">'
            + ''.join(f'<th role="columnheader" scope="col">{h}</th>' for h in GRID)
            + '</tr></thead><tbody role="rowgroup">'
            + ''.join(_row(st, p, by[k], iv.get(k) or {}, fv, k in failed_last) for k in keys)
            + '</tbody></table>'
        )
    out.append('</div>')
    if s['key'] == 'screen_reader':
        nid = _fid(p, 'notes')
        out.append(
            f'<div class="mc-field"><label for="{nid}">Other Notes <span class="mc-opt">(optional)</span></label>'
            f'<textarea id="{nid}" data-field="notes" rows="4" aria-describedby="{nid}-err">{E(d.get("notes") or "")}</textarea><p class="mc-err" id="{nid}-err" hidden></p></div>'
        )
    dis = ' disabled aria-describedby="mc-refusal"' if st.get('refusal') else ''
    n = sum(bool((iv.get(it['key']) or {}).get('result')) for it in s['items'])
    out.append(
        '<div class="mc-sign mc-actions">'
        + field('by', 'Checked By', True, None)  # never from a draft: it carries no name (Patrick, 2026-11-01)
        + f'<div><button type="submit" class="pp-primary"{dis}>{E(s["record"])}</button></div></div>'
        '<p class="mc-help">Everything except "Checked By" is saved as a draft. The two parts are recorded separately, by the same person or by different people.</p>'
        # the bar that stays in view: how far it is. Not a live region: it never talks over the person's work
        f'<div class="mc-dock" role="group" aria-label="Progress: {E(s["name"])}"><b class="mc-count">{n} of {len(s["items"])} Checked</b>'
        f'<span class="mc-meter" aria-hidden="true"><i></i></span><span class="mc-save" id="{p}-save"></span></div></form>'
    )
    return ''.join(out)


GRID = ('Check', 'Automated Evidence', 'Result', 'Notes')
EV_CLASS = {V.PASSED: 'pass', V.PERSON: 'person', V.NOT_CHECKED: 'none'}  # a color only repeats what the label says
STATUS_CLASS = {REL.READY: 'ok', REL.SHIPPED: 'ok', REL.PENDING: 'wait'}  # any other (Not Ready): bad
MARK = {'pass': '✓', 'fail': '✕', 'na': '–'}


def _bulk(it, failed_last):
    """Whether "Mark as Not Applicable" sets this check. Never Formulas (#227): some equations are missed, so a person marks it."""
    return (
        it['key'] != 'formulas'
        and it['none']
        and it['key'] not in failed_last
        and any(r['value'] == 'na' for r in it['results'])
    )


def _row(st, p, it, v, fv, failed):
    """One check: what it asks, what the automated checks found, its result (a radio group, described by both) and its
    note. `v`: the draft's result and note; failed: it failed in the last results for this version. The table's roles are
    written out, so rows that stack on a narrow screen are still read as a table."""
    k = it['key']
    base = _fid(p, f'items.{k}')
    nid = f'{base}-note'
    lab = E(it['label'])
    b = st['book']
    opt = '<span class="mc-opt">(optional)</span>'
    lang = f' lang="{E(b["lang"])}"' if b['lang'] else ''
    cls = EV_CLASS.get(it['evidence'], 'info')
    said = it['hint'][len(it['evidence']) + 2 :]
    h = [
        f'<tr role="row" data-item="{E(k)}"><th role="rowheader" scope="row"><span class="mc-name">{lab}</span>{" " + opt if it["optional"] else ""}'
        f'<p class="mc-help" id="{base}-help">{E(it["help"])}</p></th>',
        f'<td role="cell" data-h="{GRID[1]}"><p class="mc-hint" id="{base}-hint"><span class="ev-{cls}">{E(it["evidence"])}:</span> {E(said)}</p>',
    ]
    if it['where']:
        h.append(f'<p class="mc-hint">Where: {E(it["where"])}.</p>')
    if k in ('title_language', 'title_announced'):
        h.append(
            f'<p class="mc-hint">Title: <span{lang}>{E(b["title"])}</span>'
            + (f' · Language: {E(lang_words(b))}' if k == 'title_language' else '')
            + '</p>'
        )
    if it['section']:  # the items or the pages themselves (#223 B2, #226)
        h.append(
            f'<p class="mc-hint"><a href="{E(st["base"])}#{E(it["section"])}">"{"Deferred" if it["section"] == V.DEFERRED else "Text Contrast"}" in the report</a></p>'
        )
    h.append(
        f'</td><td role="cell" data-h="{GRID[2]}"><fieldset id="{base}-result" aria-describedby="{base}-help {base}-hint{" " + base + "-last" if failed else ""} {base}-result-err">'
        f'<legend class="vh">{lab}</legend><div class="mc-choices">'
        + ''.join(
            f'<label class="r-{E(r["value"])}"><input type="radio" name="{base}-r" value="{E(r["value"])}" data-item="{E(k)}"{" checked" if v.get("result") == r["value"] else ""}>'
            f'<i aria-hidden="true">{MARK[r["value"]]}</i><span data-t="{E(r["label"])}">{E(r["label"])}</span></label>'
            for r in it['results']
        )
        + f'</div></fieldset><p class="mc-err" id="{base}-result-err" hidden></p>'
    )
    if it['evidence'] == V.PERSON:  # shown while "Pass" is chosen (manual.js); recorded with it (release.py)
        h.append(
            f'<p class="mc-hint mc-own" id="{base}-own"{"" if v.get("result") == "pass" else " hidden"}>{E(REL.OWN_CHECK)}</p>'
        )
    if failed:
        h.append(
            f'<p class="mc-hint" id="{base}-last">This item failed in the last results recorded for this version.</p>'
        )
    h.append(f'</td><td role="cell" data-h="{GRID[3]}">')
    if it['pages']:
        pid = _fid(p, 'fields.pages_checked')
        h.append(
            f'<div class="mc-field"><label for="{pid}">Pages Checked {opt}</label><p class="mc-help" id="{pid}-help">PDF page numbers and ranges, for example 5, 9-12.</p>'
            f'<input type="text" id="{pid}" data-field="fields.pages_checked" value="{E(fv.get("pages_checked") or "")}" autocomplete="off" aria-describedby="{pid}-err {pid}-help">'
            f'<p class="mc-err" id="{pid}-err" hidden></p></div>'
        )
    h.append(
        f'<button type="button" class="pp-link mc-nt" aria-expanded="true" aria-controls="{base}-nb" hidden><span>Add a note</span><span class="vh">: {lab}</span></button>'
        f'<div class="mc-field" id="{base}-nb"><label for="{nid}">Notes<span class="vh"> for {lab}</span> {opt}</label>'
        f'<textarea id="{nid}" data-note="{E(k)}" rows="2" aria-describedby="{nid}-err">{E(v.get("note") or "")}</textarea>'
        f'<p class="mc-err" id="{nid}-err" hidden></p></div>'
    )
    for i, x in enumerate(it['prev']):
        h.append(
            f'<div class="mc-prev"><p id="{base}-pv{i}">{E(x["from"])}: <span class="mc-pt">{E(x["text"])}</span></p>'
            f'<button type="button" class="pp-link" data-use="{E(k)}" aria-describedby="{base}-pv{i}">Use this note<span class="vh"> for {lab}</span></button></div>'
        )
    return ''.join(h) + '</td></tr>'


def message(st, recorded):
    """After Record: what was recorded and what it changed (the page reloads with ?recorded=<section>), with the issues noted
    in the page's own words. No "Review again" here: it stays on the run page (Patrick, 2026-11-01)."""
    s = (st['sections'] or {}).get(recorded)
    if not s or not s.get('current'):
        return None
    other = 'screen_reader' if recorded == 'pac' else 'pac'
    oc = (st['sections'].get(other) or {}).get('current')
    done = bool(oc) and oc.get('state') == 'completed'
    n = len(s['current'].get('failed') or [])
    t = (
        f'{REL.SECTION_NAMES[recorded]} results recorded for this version. '
        + (
            '"Accessibility Evaluation" is now satisfied.'
            if done and s['current'].get('state') == 'completed'
            else f'"Accessibility Evaluation" is satisfied once {"PAC 2026" if other == "pac" else "the Screen-Reader Test"} is recorded for this version too.'
        )
        + (
            f' {REL.noted(n).capitalize()}: {"it is" if n == 1 else "they are"} kept in the report for future reference and additional review.'
            if n
            else ''
        )
    )
    return t, bool(n)


def page(R, run, recorded=None):
    st, card = _state(R, run)
    p_of = {'pac': 'pac', 'screen_reader': 'sr'}
    msg = message(st, recorded) if recorded in REL.SECTIONS else None
    b = st['book']
    lang = f' lang="{E(b["lang"])}"' if b['lang'] else ''
    ready = st['ready']
    why = [x for x in ready['lines'] if not x['ok']]
    name = st.get('status_name') or ''
    name = (
        name if name and st['status'].startswith(name) else st['status']
    )  # the word that takes the colour; the rest follows it
    facts = f'<div class="hd-f"><dt>PDF Title</dt><dd{lang}>{E(b["title"])}</dd></div>' + ''.join(
        f'<div class="hd-f"><dt>{E(k)}</dt><dd>{E(x)}</dd></div>' for k, x in st['facts']
    )
    B = [
        HM.page_top(
            'Accessibility Evaluation (PAC 2026 &amp; Screen-Reader Test)', facts, extra=HM.run_btn(st['base'])
        ),  # the house, and right below it the way back to the run (Patrick, 2026-12-22)
        '<main id="main" tabindex="-1"><div class="pp mc"><section class="mc-card" aria-labelledby="mc-st"><div class="mc-bar"><h2 id="mc-st">Overall Status</h2>'
        f'<p class="mc-status"><strong class="st-{STATUS_CLASS.get(name, "bad")}">{E(name)}</strong>{E(st["status"][len(name) :])}'
        + (f' · {E(st["newer"])}' if st.get('newer') else '')
        + '</p></div>',
    ]
    if msg:
        B.append(
            f'<div id="mc-msg" class="pp-msg pp-okmsg mc-recorded" tabindex="-1"><span class="pp-msg-t">{E(msg[0])}</span>'
            '<button type="button" class="pp-x" data-dismiss aria-label="Dismiss" title="Dismiss"><span aria-hidden="true">×</span></button></div>'
        )  # green: recorded
    if st.get('status_name') == REL.NOT_READY and why:
        B.append(f'<p>Unsatisfied Requirements: {E(", ".join(x["name"] for x in why))}</p>')
    B.append(
        '<p class="mc-help">Every check requires a result; notes are optional. A "Fail" does not hold the book back; it is kept in the report '
        'for future reference and additional review.</p>'
    )
    if st.get('parent_line'):
        B.append(f'<p class="mc-hint mc-parent-fails">{E(st["parent_line"])}</p>')  # checked first (#99)
    if (st.get('parent') or {}).get('why'):
        B.append(f'<p class="mc-hint mc-parent-why">{E(st["parent"]["why"])}</p>')  # a page-wide fact: said once
    if st['refusal']:
        B.append(
            f'<p id="mc-refusal" class="mc-refusal">{E(st["refusal"])} Your answers are still saved as you type.</p>'
        )
    dl = downloads_form(
        st['base'], st['downloads'], 'mc', 'h2'
    )  # the PDF to take to PAC 2026 and the screen reader (stage 3)
    if dl:
        B.append(f'<section id="downloads" class="mc-sec" aria-labelledby="mc-dl-h">{dl}</section>')
    if card:
        B.append(
            '</section><section id="mc-card" class="mc-card" aria-labelledby="mc-h"><h2 id="mc-h">Recorded Results</h2>'
            + '\n'.join(card)
            + '</section>'
        )
    # the part shown first: the one just recorded, else the first one not completed. The other is hidden by a class that only
    # counts when the script runs, so it is never drawn and then taken away; without the script both parts are shown
    done = {k: (v['current'] or {}).get('state') == 'completed' for k, v in st['sections'].items()}
    first = recorded if msg else next((k for k in REL.SECTIONS if not done[k]), REL.SECTIONS[0])
    # one card for both parts: the switcher is its title row (Patrick, 2026-12-26). Each part keeps its own heading, which only
    # the script hides from the eye (evaluation.css), since the title row then says which part is shown
    B.append(
        ('' if card else '</section>')
        + '<div class="mc-card mc-parts"><nav class="mc-switch" aria-label="Parts of the Evaluation">'
        + '<span class="mc-vdiv" aria-hidden="true"></span>'.join(
            f'<a href="#{v["id"]}" data-part="{E(k)}"{" aria-current=" + chr(34) + "true" + chr(34) if k == first else ""}>{E(v["name"])}</a>'
            for k, v in st['sections'].items()
        )
        + '</nav>'
    )
    first_sec = len(B)  # 15: the page's data goes here, before the forms
    for key in REL.SECTIONS:
        s = st['sections'][key]
        p = p_of[key]
        B.append(
            f'<section id="{s["id"]}" class="mc-part mc-sec{"" if key == first else " mc-off"}" aria-labelledby="{p}-h"><h2 id="{p}-h" tabindex="-1">{E(s["name"])}</h2>'
        )
        c = s['current']
        if c:  # the results themselves are in the scorecard, and its "View full results"
            n = len(c['failed'] or [])
            words = {
                'completed': 'Completed for this version' + (f', with {REL.noted(n)}' if n else ''),
                'could not be read': 'Could not be read in full: record it again',
            }.get(c['state'], c['state'])
            B.append(f'<h3>Current Results: {E(c.get("by"))}, {E(D.day(c.get("recorded")))}</h3><p>{E(words)}.</p>')
        par = st.get('parent')  # a run made from a hand-edited PDF: the run it came from (#99)
        if s['earlier'] or s['parent']:  # its own h3, so the h4s below sit under it (review 12 G2)
            ne = len(s['earlier']) + len(s['parent'])
            B.append(
                f'<h3>Previous Results ({ne})</h3><details class="mc-earlier"><summary>Show the {ne} Previous Result{"" if ne == 1 else "s"}</summary>'
            )
            for i, e in enumerate(s['earlier']):
                B.append(
                    f'<h4>{E(e.get("by"))}, {E(D.day(e.get("recorded")))}: on {E(e["version"])}</h4>'
                    + _result_table(key, e)
                    + (
                        f'<p><button type="button" data-start="{E(key)}:{i}">Start from these notes</button></p>'
                        if e['version'] != 'this version'
                        else ''
                    )
                )
            if s['parent']:  # read only: made on another file, they never count here
                B.append(
                    f'<h4>{E(TC("From the Run This Edit Came From"))} ({E(par["label"])})</h4>'
                    + (f'<p>{E(par["note"])}</p>' if par.get('note') else '')
                    + '<p class="mc-help">These results were recorded on that run\'s PDF, so they don\'t count for this one.</p>'
                )
                for i, e in enumerate(s['parent']):
                    B.append(
                        f'<h5>{E(e.get("by"))}, {E(D.day(e.get("recorded")))}: on {E(e["version"])}</h5>'
                        + _result_table(key, e)
                        + f'<p><button type="button" data-start="{E(key)}:p{i}">Start from these notes</button></p>'
                    )
            B.append('</details>')
        if s['draft_earlier']:
            B.append(
                f'<p class="mc-hint">Your unfinished results were started on {E(s["draft_earlier"]["from"])}. Their answers are not used for this version. '
                f'<button type="button" data-start="{E(key)}:draft">Start from these notes</button></p>'
            )
        again = done[
            key
        ]  # completed: the form waits in a fold, opened by a draft (manual.js: the browser's own copy too)
        B.append(
            f'<h3>{"Record New Results" if c else "Record the Results"}</h3>'
            + (
                f'<details class="mc-again" id="{p}-again"{" open" if s["draft"] else ""}><summary>Record Again: {E(s["name"])}</summary>'
                if again
                else ''
            )
            + (
                '<p class="mc-help">New results for this version replace the current ones as the ones that count; the previous ones stay in the record.</p>'
                if c
                else ''
            )
            + _form(st, s, p)
            + ('</details>' if again else '')
            + '</section>'
            + HM.call('checks')
        )  # 15: this form filled right here
    B.append(
        '</div></div></main><div id="mc-live" class="pp-sr" role="status" aria-live="polite" aria-atomic="true"></div>'
        '<div id="mc-alert" class="pp-sr" role="alert"></div>'
    )
    data = dict(
        {k: st[k] for k in ('run', 'base', 'sha')},
        note_max=REL.NOTE_MAX,
        limits={'by': REL.NAME_MAX, 'notes': REL.NOTES_MAX, 'field': REL.FIELD_MAX},
    )

    def starts(xs):  # versions, pages and notes only: never a result or "Checked By"
        return [
            {
                'fields': e.get('fields') or {},
                'items': {ik: {'note': (iv or {}).get('note') or ''} for ik, iv in (e.get('items') or {}).items()},
                'notes': e.get('notes') or '',
            }
            for e in xs
        ]

    data['sections'] = {
        k: {
            'id': v['id'],
            'p': p_of[k],
            'draft_saved_at': (v['draft'] or {}).get('saved_at'),
            'tombstone': v['tombstone'],
            'stored_at': v['stored_at'],
            'base_revision': v['base_revision'],
            'recorded': v['recorded'],
            'items': [
                {'key': i['key'], 'label': i['label'], 'bulk': _bulk(i, set(v['failed_last']))} for i in v['items']
            ],
            'done': done[k],
            'starts': starts(v['earlier']),
            'parent_starts': starts(v['parent']),
            'start_draft': (v['draft_earlier'] or {}).get('data'),
            'has_draft': bool(v['draft']),
        }
        for k, v in st['sections'].items()
    }
    B.insert(first_sec, f'<script type="application/json" id="mc-data">{_json_block(data)}</script>')
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>Accessibility Evaluation: {E(b["title"])}</title>'
        + ''.join(
            f'<link rel="stylesheet" href="/app/{f}.css">' for f in ('palette', 'panel', 'scorecard', 'evaluation')
        )
        + '<script src="/app/scorecard.js"></script><script src="/app/manual.js"></script></head>'  # 15: in the head; a call after each form draws it
        '<body class="pp-page mc-page"><a class="skip" href="#main">Skip to the content</a>'
        + ''.join(B)
        + '</body></html>'
    )
