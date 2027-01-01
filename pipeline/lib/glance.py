"""glance.py: the "Overview" numbers for one finished run, computed once and shared by review.md, review.html,
summary.html and record.json (`glance`), so no two of them can disagree.

    g = glance(record, review_md, labels=None, han_pages=None)    # a dict; stored in record.json as `glance`
    lines = glance_md(g)                                          # the "## Overview" block of review.md

It reads only what a finished run keeps: record.json and review.md (its "Automated checks" table and its numbered
"For a person to check" sections), so a dashboard can be rebuilt for any finished run. `labels` is the remediated
PDF's page-label table ({page: label}); `han_pages` the PDF pages of the Han-only runs (record.json's apply.han_only_pages).

Definitions (docs/output-files.md, docs/release.md, docs/evaluation.md):
  ready to ship      the work order approved on the review page, the OCR text approved (when intake added OCR text, or
                     found an existing OCR layer doubtful, unusable or missing diacritics, or could not check it),
                     the five safety checks OK, and the accessibility evaluation completed on this version of the PDF
                     (PAC 2026 and the screen-reader test both recorded; a Fail never blocks, it is an issue noted).
                     The evaluation line and the status come from release/ (lib/release.py), worked out on every read:
                     with_release() recomputes them on a stored glance; they are never in `issues` or `needs_person`.
                     `ready` is true exactly when the status is Ready (a shipped book is Shipped, counted apart).
  veraPDF            a WCAG rule newly failing (or failing more often), or veraPDF not run on both files, is a finding
                     near the top of `issues` (rank 1), not a safety check (2026-10-31).
  needs a person     the AI's deferrals + the executor's deferrals (counted by kind and page) + CHECK rows, leaving out
                     the row "Nothing deferred by the pipeline", which only points at that list, "Not Checked" rows
                     (needs_look), and the OCR words row when the pipeline's items count everything it failed for
                     (counted_below).
  AI decisions       every entry in the work order (deferrals and notes are not decisions), leaving out the language
                     step's word forms (`language_parts`): a person decides those under "Languages" on the review page,
                     and the Language Tags requirement counts them (review 12, M2).
  fixed automatically  the executor's own fixes, by kind, with no total (several touch the same links).
"""

import collections, re
from lib import (
    auditrows,
    autoclear,
    cjkocr,
    contrast,
    dates as D,
    intakerows,
    langreq,
    morenumbers,
    ocrfix,
    ocrpages as OP,
    plainwhy,
    samerows,
    structrows,
    topics,
    verarules,
)
from lib.titles import title_case

SCHEMA = 'glance/0.8'  # 0.7 (#223): failure wording on checks, known pages, plain executor text, reconciled counts
READY_SCHEMAS = (
    'glance/0.4',
    'glance/0.5',
    'glance/0.6',
    'glance/0.7',
    'glance/0.8',
)  # written under every current base rule; 0.3 predates three of them (review 14 H1)


def with_spread_labels(labels, intake):
    """The page-label table with intake's spread labels ("210–211": two printed pages on one PDF page) on the pages that have no
    label of their own. The one place report.py and report_html.py (a rebuilt dashboard, summary.html) take them from."""
    out = dict(labels or {})
    for p, lab in (((intake or {}).get('spreads') or {}).get('printed') or {}).items():
        if str(out.get(int(p), str(p))) == str(p):
            out[int(p)] = lab
    return out


def ocr_layer_flagged(intake):
    """Intake's test of an existing OCR layer on scanned pages found it doubtful, unusable or missing diacritics, or could
    not check it (no sample page scored: an unknown layer is not "not needed"): then its OCR text needs a person's
    approval before the book ships, as added OCR text does (decided 2026-10-25); so does a layer over page images that show
    Chinese, Japanese or Korean text the layer lacks (#121), and one whose such pages a person kept at the CJK stop
    (`cjk_kept`, review 09 M-A: the Keep is a typed name before any review, not an approval of the text). A book with no
    existing OCR layer has no `ocr_layer_test` and is not flagged."""
    ol = (intake or {}).get('ocr_layer_test') or {}
    return (
        ol.get('verdict') in ('doubtful', 'unusable', 'not enough pages scored')
        or bool(ol.get('diacritics'))
        or bool(ol.get('cjk_on_images'))
        or bool((ol.get('cjk_kept') or {}).get('pages'))
    )


def ocr_review_needed(intake):
    """The OCR-text gate's condition, in one place (review.md, review_ocr.py, the review page): intake added OCR text, flagged the book's existing OCR
    layer, or left scanned pages without text (B1.1), which a person looks at: also once each has its decision, so that it can be seen and changed."""
    return (
        bool(((intake or {}).get('ocr') or {}).get('pages_with_ocr_text'))
        or ocr_layer_flagged(intake)
        or bool(OP.dropped(intake))
    )


OCR_ROW = 'OCR text reviewed by a person'
SENT = 'sent to a language reader'  # the third verdict (2026-10-31): not approved yet, waiting for a reader


def with_ocr_text(intake):
    """The pages with OCR text that intake added, and those where a person asked for the text it had not kept (B1.1)."""
    return sorted(
        {*(((intake or {}).get('ocr') or {}).get('pages_with_ocr_text') or []), *OP.with_choice(intake, OP.TEXT)}
    )


def ocr_verdict_row(v):
    """(ok, text) of review.md's "OCR text reviewed by a person" row for a recorded verdict. The wording of the first two
    is the one review_ocr.py and report.py have always written."""
    who = f'{v.get("reviewer")} on {D.day(v.get("date"))}' + (
        f' ({OP.named(v["pages"])})'
        if v.get('pages')
        else f' (every page, checked on {OP.named(v["checked_on"])})'
        if v.get('checked_on')
        else ''
    )
    if v.get('verdict') == SENT:
        return False, f'{SENT}{" (" + v["to"] + ")" if v.get("to") else ""} by {who}' + (
            f': {v["reason"]}' if v.get('reason') else ''
        )
    r = replaced_notice(v)
    n = ocr_note_words(v)  # #227: said here too, until a new verdict
    return (
        v.get('verdict') == 'approved',
        f'{"approved" if v.get("verdict") == "approved" else "not approved"} by {who}: {v.get("reason")}'
        + (f'. This approval was {n}.' if n else '')
        + (f'{"" if n else "."} {r["text"]}' if r else ''),
    )


def replaced_notice(v):
    """#227: the notice beside an approval of the OCR text given before the AI's readings were attached, when the list of the words they
    replace wasn't shown then, or isn't what happened: {n, text, pages}. review/ocrcover.py counts them after the apply (verdict
    `replaced_since`); a new verdict takes it away. The approval itself stands."""
    r = v.get('replaced_since') if isinstance(v, dict) and v.get('verdict') == 'approved' else None
    if not isinstance(r, dict) or not r.get('n'):
        return None
    n = r['n']
    said = f"This approval was given before the AI's readings were attached. {n:,} OCR word{' was' if n == 1 else 's were'} replaced since."
    return {
        'n': n,
        'pages': r.get('pages') or [],
        'said': said,
        'text': said
        + ' Every word is listed under "OCR Words No Longer Read" in the review page\'s "OCR Text" section.',
    }


def ocr_replaced_notice(intake):
    """replaced_notice() of the current verdict, from intake.json's contents: for the run page, the review page and the report."""
    return replaced_notice(((intake or {}).get('review') or {}).get('ocr_text_approved'))


# ---- #227: the AI's whole-page readings of draft pages, each approved by its exact wording (review/ocr.py), apart from the verdict on the text
READ_OK, READ_LEFT, READ_HISTORY = 'cjk_readings_approved', 'cjk_readings_left_out', 'cjk_readings_history'
HAW_OK, HAW_HISTORY = (
    'hawaiian_checked',
    'hawaiian_history',
)  # #227: "I can read Hawaiian" on the review page (review/hawaiian.py)
HAW_ROW = 'Page readings: a person who reads Hawaiian checked each page read by the AI'


def hawaiian_pages(record):
    """The pages a person who reads Hawaiian is asked to check: read by the AI, or named by that check's row (a page the AI could not read)."""
    row = next((r for r in from_sections(record.get('sections') or [])[0] if r['name'] == HAW_ROW), None)
    return sorted(
        {
            *(_extract_pages(row['detail']) if row else ()),
            *(
                x['page']
                for x in (record.get('apply') or {}).get('page_readings') or []
                if isinstance(x, dict) and x.get('kind') != 'cjk' and isinstance(x.get('page'), int)
            ),
        }
    )


def hawaiian_checked(intake, pages):
    """The tick stands and was given for every one of these pages' text."""
    v = ((intake or {}).get('review') or {}).get(HAW_OK)
    return isinstance(v, dict) and bool(pages) and {str(p) for p in pages} <= set(v.get('pages') or {})


def confirmed_by(intake, pages):
    """What review.md adds to that check's row while the tick stands. The row stays CHECK: it says what the AI did, and who looked at it."""
    v = ((intake or {}).get('review') or {}).get(HAW_OK)
    return f' · confirmed by {v.get("reviewer")} on {D.day(v.get("date"))}' if hawaiian_checked(intake, pages) else ''


def _confirm_row(record):
    """The same for a finished run (record.json `sections`), when the tick is given, taken back or ended after the report was written."""
    for x in record['sections']:
        for it in x['items']:
            if it.get('kind') != 'row' or not it['text'].startswith(f'| {HAW_ROW} |'):
                continue
            t = re.sub(r'(?: · confirmed by [^|]*)? \|$', '', it['text'])
            it['text'] = f'{t}{confirmed_by(record.get("intake"), hawaiian_pages(record))} |'


def drafts_attached(record):
    """{page: fingerprint} of the draft readings the PDF on disk holds as approved by a person (apply.py checked_draft), by the wording
    its record shows."""
    rd = {
        x.get('page'): x.get('text')
        for x in ((record or {}).get('workorder') or {}).get('page_readings') or []
        if isinstance(x, dict) and x.get('kind') == 'cjk'
    }
    return {
        x['page']: x.get('reading_sha256') or cjkocr.reading_sha(rd.get(x['page']))
        for x in ((record or {}).get('apply') or {}).get('page_readings') or []
        if isinstance(x, dict) and x.get('checked_draft') and isinstance(x.get('page'), int)
    }


SINCE = 'ocr_text_since'  # the pages whose text changed after an approval that doesn't say what it covers: worked out for showing (review/ocrcover.py current), never stored
UNSURE = 'ocr_text_unsure'  # {pages, why}: the same where only a possible change is known (ocrcover.later), worked out the same way, never stored
UNSURE_WHY = {
    'unknown': 'a later review changed the OCR text, and the text this approval was given for is no longer kept to compare with it',
    'restart': 'a later review started again from before the version this approval was given for, which is no longer kept to compare with it',
    'records': "the records of the later reviews of this book are incomplete or don't agree, so the text could not be compared with the approved text",
    'damaged': "the record of a review session of this book can't be read, so the text could not be compared with the approved text",
    'error': 'what this approval covers could not be worked out',
}
ended_approval = OP.ended


def readings_gone(rv):
    """The pages whose AI reading an approval names, in force or ended by a later change, with no approval of a wording left: it can't be proved
    which wording was approved, or an apply carried another one or none. Not a page a person corrected, or whose reading a person left out
    since: that was their answer. A new verdict answers the rest. An approval of some pages asks about those only."""
    v = rv.get('ocr_text_approved')
    if not isinstance(v, dict):
        v = ended_approval(rv)
    if not isinstance(v, dict) or not OP.standing(v):
        return []
    named = {p for p in v.get('cjk_drafts') or [] if isinstance(p, int)} | {
        int(p) for p in (v.get('covers') or {}).get('drafts') or {} if str(p).isdigit()
    }
    on = OP.approved(v)
    named = named if on is None else named & on
    said = {c.get('page') for c in rv.get('ocr_corrections') or [] if isinstance(c, dict)} | {
        int(p) for k in (READ_OK, READ_LEFT) for p, xs in (rv.get(k) or {}).items() if xs
    }
    last = {
        x.get('page'): x.get('why') for x in rv.get(READ_HISTORY) or [] if isinstance(x, dict)
    }  # how the last approval of the page's reading ended
    return sorted(p for p in named - said if last.get(p) not in ('left out', 'correction'))


def draft_state(intake, record):
    """Where the PDF on disk and the record of approved readings differ: {unconfirmed: pages whose attached reading no one approved in this
    wording; leaving: attached, but a person chose to leave it out; waiting: approved, not in this PDF yet, and the next apply attaches it;
    stuck: {page: why}, approved, and the last apply could not attach it, so another one would not either; asked: an approval names the page's
    reading and no approval of a wording is left for it (readings_gone), so a person chooses again}. An approval from before the wording was kept
    is read by review/ocrcover.py current(), which looks at the run: without it such a page is asked about, never taken as approved."""
    rv = (intake or {}).get('review') or {}
    out = {'unconfirmed': [], 'leaving': [], 'waiting': [], 'stuck': {}, 'asked': []}
    has = lambda k, p, s: any(x.get('sha256') == s for x in (rv.get(k) or {}).get(str(p)) or [] if isinstance(x, dict))
    fixed = {
        c.get('page') for c in rv.get('ocr_corrections') or [] if isinstance(c, dict)
    }  # a person's correction takes the reading's place: corrections_waiting says so
    on = {p: s for p, s in drafts_attached(record).items() if p not in fixed}
    for p, s in sorted(on.items()):
        if has(READ_LEFT, p, s):
            out['leaving'].append(p)
        elif not has(READ_OK, p, s):
            out['unconfirmed'].append(p)
    out['asked'] = [p for p in readings_gone(rv) if p not in on]
    chosen = {
        int(p): {x.get('sha256') for x in xs if isinstance(x, dict)} for p, xs in (rv.get(READ_OK) or {}).items() if xs
    }
    for p, want in sorted(chosen.items()):
        left = want - {on.get(p)}
        if p in fixed or not left:
            continue
        e, now = reading_entry(record, p), reading_now(record, p)
        if now in left and e and not e.get('draft') and not e.get('checked_draft'):
            left.discard(now)  # its lines match the OCR's now: attached as any other page's reading
        why = {s: reading_stuck(record, p, s) for s in left}
        if any(w is None for w in why.values()):
            out['waiting'].append(p)
        elif left:
            out['stuck'][p] = next(iter(why.values()))
    return out


NO_OCR_WORDS, NOT_PLACED = 'OCR found no words on the page to attach it to', 'the last try to attach it did not work'


def reading_entry(record, p):
    """apply.py's log entry of page p's Chinese, Japanese or Korean reading, from the finished result's record; None without one."""
    return next(
        (
            x
            for x in ((record or {}).get('apply') or {}).get('page_readings') or []
            if isinstance(x, dict) and x.get('kind') == 'cjk' and x.get('page') == p
        ),
        None,
    )


def reading_now(record, p):
    """The fingerprint of the reading of page p that the finished result was made with; None without one."""
    t = next(
        (
            x.get('text')
            for x in ((record or {}).get('workorder') or {}).get('page_readings') or []
            if isinstance(x, dict) and x.get('kind') == 'cjk' and x.get('page') == p
        ),
        None,
    )
    return cjkocr.reading_sha(t) if t else None


def reading_stuck(record, p, sha):
    """#227 (38c): why this exact reading of page p can't be attached, in words that follow "because"; None when nothing says so. The finished
    result tells: a page on which apply.py found no OCR words has nothing to carry any reading, and a wording apply.py was given and left out
    would be left out again."""
    e = reading_entry(record, p)
    if not e or not e.get('draft'):
        return None
    if e.get('lines') == 0:
        return NO_OCR_WORDS
    return (
        NOT_PLACED
        if sha == reading_now(record, p)
        and f'{p}:{sha}' in (((record or {}).get('apply') or {}).get('cjk_checked') or [])
        else None
    )


def each_page(ps, labels=None):
    """Every page by name, however many (pages_text gives a span from five on): a person has to find each of them."""
    return ', '.join(pages_text([p], labels) for p in sorted(set(ps)))


def readings_missing(intake, record, labels=None):
    """#227: what OCR Text Approval waits for when a person chose an AI reading that the PDF doesn't hold: a list of sentences' parts, empty when
    nothing is missing. A reading no one chose is never one of them."""
    ds = draft_state(intake, record)
    return _asked(ds, record, labels) + _pending(ds, labels)


def _asked(ds, record, labels=None):
    """The part for readings that have to be chosen again, with how: they are never promised for the next apply, and only a page that has a reading
    to choose now asks for a choice."""
    out, again = [], collections.defaultdict(list)
    for p in ds['asked']:
        e, s = reading_entry(record, p) or {}, reading_now(record, p)
        again[
            None if not s or not (e.get('draft') or e.get('checked_draft')) else reading_stuck(record, p, s) or ''
        ].append(p)
    for why, ps in sorted(again.items(), key=lambda x: x[1]):
        one = len(ps) == 1
        out.append(
            f'{"an approved AI reading is" if one else "approved AI readings are"} not in this PDF: {each_page(ps, labels)} ('
            + (
                f'there is no reading to choose on {"this page" if one else "these pages"} now: record a new verdict)'
                if why is None
                else (
                    f'{why}: choose "Leave it out"'
                    if why
                    else f'choose "Use this reading" or "Leave it out"{"" if one else " for each"}'
                )
                + ' with a new verdict)'
            )
        )
    return out


def _pending(ds, labels=None):
    """The parts for readings a person approved whose attachment is all that remains, or couldn't be done: the approval itself is as it was given."""
    out = []
    if ds['waiting']:
        one = len(ds['waiting']) == 1
        out.append(
            f'{"an approved AI reading is" if one else "approved AI readings are"} not in this PDF yet: {each_page(ds["waiting"], labels)} (finish a review of this book to attach {"it" if one else "them"})'
        )
    for why in sorted(set(ds['stuck'].values())):
        ps = [p for p, w in ds['stuck'].items() if w == why]
        out.append(
            f'{"an approved AI reading" if len(ps) == 1 else "approved AI readings"} that could not be attached: {each_page(ps, labels)} ({why}: choose "Leave it out" with a new verdict)'
        )
    return out


def ocr_uncovered(intake, record, labels=None, on=lambda p: True):
    """#227: what this PDF holds that no approval covers, as clauses: an AI reading no one confirmed or one left out, text changed since the approval, and the OCR's
    own text where an approved reading was to be, which a person chooses again. An approval beside one of these is a past one: every place then says
    "Not Reviewed" (ocr_not_covered), and only a new verdict settles it. on(page): the pages to speak of; on(None): what is known of no page."""
    ds = draft_state(intake, record)
    rv = (intake or {}).get('review') or {}
    other = {*ds['unconfirmed'], *ds['leaving'], *ds['asked'], *ds['waiting'], *ds['stuck']}
    ds = {**ds, **{k: [p for p in ds[k] if on(p)] for k in ('unconfirmed', 'leaving', 'asked')}}
    since = [p for p in rv.get(SINCE) or [] if p not in other and on(p)]
    un = rv.get(UNSURE) if isinstance(rv.get(UNSURE), dict) else None
    maybe = [p for p in un.get('pages') or [] if p not in other and p not in since and on(p)] if un else []
    return (
        (
            [
                f'this PDF holds an AI reading that no one has confirmed: {pages_text(ds["unconfirmed"], labels)} (choose "Use this reading" or "Leave it out" with a new verdict)'
            ]
            if ds['unconfirmed']
            else []
        )
        + (
            [
                f'an AI reading left out by a person is still in this PDF: {pages_text(ds["leaving"], labels)} (finish a review of this book to take it out, then approve the text)'
            ]
            if ds['leaving']
            else []
        )
        + (
            [
                f'this PDF holds text that changed after this approval: {each_page(since, labels)} (compare {"this page" if len(since) == 1 else "these pages"} with the scan, then record a new verdict)'
            ]
            if since
            else []
        )
        + (
            [
                f'this PDF may hold text that changed after this approval: {each_page(maybe, labels) if maybe else "its OCR text"} ({UNSURE_WHY.get(un.get("why"), UNSURE_WHY["unknown"])}: '
                f'compare {"this page" if len(maybe) == 1 else "these pages" if maybe else "the text"} with the scan, then record a new verdict)'
            ]
            if un and (maybe or not un.get('pages') and on(None))
            else []
        )
        + _asked(ds, record, labels)
    )


def ocr_open(intake, record, labels=None):
    """#227: everything about the AI's readings and the approved text that keeps OCR Text Approval open, whatever the verdict says: a list of
    sentences' parts. One source for Ready to Ship?, review.md's row, the review page, the run page and review_ocr.py."""
    return (
        ocr_uncovered(intake, record, labels)
        + _pending(draft_state(intake, record), labels)
        + pages_left(intake)
        + no_text_open(intake, record, labels)
    )


def restored_pages(record):
    return {
        r['page']: r
        for r in (((record or {}).get('apply') or {}).get('restored_text') or {}).get('pages') or []
        if isinstance(r, dict) and isinstance(r.get('page'), int)
    }


def restore_waiting(intake, record):
    """B1.1: (the pages whose saved text was asked for and that a finished result doesn't hold that way yet, those it holds although no one asks for it now,
    {page: why the last apply could not put it back}). Nothing before a result is finished: its apply does it."""
    if not (record or {}).get('apply'):
        return [], [], {}
    had, want = restored_pages(record), {p: d for p, d in OP.decisions(intake).items() if d['choice'] == OP.TEXT}
    refused = {
        x['page']: x.get('why') or ''
        for x in ((record['apply'].get('restored_text') or {}).get('refused')) or []
        if isinstance(x, dict) and x.get('page') in want and x['page'] not in had
    }
    same = lambda r, d: r.get('recorded') == d.get('recorded')
    return (
        [p for p, d in want.items() if p not in refused and not (p in had and same(had[p], d))],
        [p for p in had if p not in want],
        refused,
    )


def no_text_open(intake, record, labels=None):
    """B1.1: what the pages that intake left without text keep open, whatever the verdict on the OCR text says."""
    if not OP.dropped(intake):
        return []
    put, take, refused = restore_waiting(intake, record)
    return (
        OP.no_text_words(intake)
        + (
            [
                f'text asked for on {each_page(put, labels)} is not in this PDF yet (finish a review of this book to put it back)'
            ]
            if put
            else []
        )
        + (
            [
                f'text put back on {each_page(take, labels)} is still in this PDF (finish a review of this book to take it out)'
            ]
            if take
            else []
        )
        + [f'the text of {each_page([p], labels)} could not be put back: {why}' for p, why in sorted(refused.items())]
    )


def ocr_missing(intake, record):
    """ocr_open beside the review page's lines of the current verdict (verdict_lines): the refused and the sent pages have a line there, and are not said twice."""
    v = OP.verdict_of(intake)
    rest = set(OP.left(intake)) - set(OP.answered(v))
    return (
        (ocr_uncovered(intake, record) + _pending(draft_state(intake, record)) if record else [])
        + (([OP.still(rest)] if rest else []) if v else pages_left(intake))
        + no_text_open(intake, record)
    )


def verdict_lines(intake):
    """The current verdict as the review page shows it, a line for each part in page order: [{pages, verdict: the part, None for the pages no one has looked at}]. [] for
    a verdict on every page, which is one sentence."""
    v = OP.verdict_of(intake)
    if not v or not v.get('pages'):
        return []
    xs = OP.together(
        ((x, OP.listed(x.get('pages')) or ()) for x in OP.parts(v)), 'reason', 'reads', 'cjk_drafts', 'via', 'returned'
    )
    rest = set(OP.left(intake)) - set(OP.answered(v))
    out = [
        (min(ps), OP.span(ps), {k: x[k] for k in x if k not in ('pages', 'earlier', 'ended', 'covers')}) for x, ps in xs
    ]
    return [
        {'pages': ps, 'verdict': x}
        for _, ps, x in sorted(out + ([(min(rest), OP.span(rest), None)] if rest else []), key=lambda x: x[0])
    ]


def _by(v):
    return f'by {v.get("reviewer")} on {D.day(v.get("date"))}'


def pages_left(intake):
    """#227: the pages that require approval and have none, once a verdict names pages: a list of sentences' parts ("PDF 6-10 still require approval",
    "PDF 3 not approved by Kim on …"), from lib/ocrpages.py: the pages without any answer first, then the refused and the sent ones, each with whose verdict
    it is. Empty with no verdict and with one for every page; an approval a later change ended is asked for the pages it never named, the changed ones are
    in ocr_reset_words."""
    rv = (intake or {}).get('review') or {}
    v = OP.verdict_of(intake) or (ended_approval(rv) if rv.get('ocr_text_reset') else None)
    need = OP.left(intake, v) if v else []
    rest = set(need) - set(OP.answered(v))
    return ([OP.still(rest)] if rest else []) + _answers(v, need)


def _reason(v, why):
    return f': {v["reason"]}' if why and v.get('reason') else ''


def _answers(v, need, why=False):
    """The pages among these that a verdict refuses or sends to a reader, a clause per verdict."""
    said = OP.answered(v)
    return [
        f'PDF {OP.span(ps)} '
        + (SENT + (f' ({x["to"]})' if x.get('to') else '') if x.get('verdict') == SENT else 'not approved')
        + f' {_by(x)}{_reason(x, why)}'
        for x, ps in OP.together(((said[p], {p}) for p in need if p in said), *(['reason'] if why else []))
    ]


def _approvals(v, why=False):
    """The approvals of some pages that stand, a clause per person and day."""
    return [
        f'PDF {OP.span(ps)} approved {_by(x)}{_reason(x, why)}'
        for x, ps in OP.together(
            ((x, OP.listed(x.get('pages')) or ()) for x in OP.parts(v) if x.get('verdict') == 'approved'),
            *(['reason'] if why else []),
        )
    ]


def left_name(v, left):
    """What "OCR Text Approval" reads while these pages are without an approval: the answer they all have, else "Not Completed"."""
    said = OP.answered(v)
    return (
        'Not Completed'
        if set(left) - set(said)
        else 'Not Approved'
        if any(said[p].get('verdict') != SENT for p in left)
        else 'Waiting for a Language Reader'
    )


def left_text(v, left, why=False):
    """#227: "OCR Text Approval" while these pages are without an approval, in the words every place uses, whatever the last verdict says: "Not Approved (PDF 3, by
    Lee on …). PDF 1-2, 4-5 approved by Kim on …", or "Not Completed (…; PDF 4 still requires approval)" while a page has no answer. why: with the reasons."""
    name = left_name(v, left)
    good = _approvals(v, why)
    note = [ocr_note_words(v)] if ocr_note_words(v) else []
    if name == 'Not Completed':
        return (
            f'{name} ({"; ".join(good + note + _answers(v, left, why) + [OP.still(set(left) - set(OP.answered(v)))])})'
        )
    said = OP.answered(v)
    short = [
        f'PDF {OP.span(ps)}, '
        + (f'sent {"to " + x["to"] + " " if x.get("to") else ""}' if x.get('verdict') == SENT else '')
        + _by(x)
        + _reason(x, why)
        for x, ps in OP.together(((said[p], {p}) for p in left), *(['reason'] if why else []))
    ]
    return f'{name} ({"; ".join(short)})' + (f'. {"; ".join(good + note)}' if good else '')


def left_row(intake):
    """left_text for review.md's row and intake.md: with the reasons, and its name in lower case as the verdicts beside it."""
    v, left = OP.verdict_of(intake), OP.left(intake)
    t = left_text(v, left, why=True)
    n = len(left_name(v, left))
    r = replaced_notice(v)
    return t[:n].lower() + t[n:] + (f'. {r["text"]}' if r else '')


def intake_words(intake):
    """intake.md's line about the OCR text, in the same words as review.md's row; what only the finished PDF shows is not known there."""
    v = OP.verdict_of(intake)
    if v:
        return (
            left_row(intake)
            if OP.left(intake)
            else '; '.join([ocr_verdict_row(v)[1]] + _approvals({'earlier': v.get('earlier')}))
        )
    return reset_row(intake)


def reset_row(intake):
    """review.md's row once a later change ended the approval: why, and the pages it never named. None without a reset."""
    why = ocr_reset_words(((intake or {}).get('review') or {}).get('ocr_text_reset'))
    return '; '.join([f'not reviewed: {why}'] + pages_left(intake)) if why else None


def ocr_finding(intake, past=False):
    """(title, pages) of what is listed for a person about the OCR text, in review.md, "To-Do" and intake.md: the pages without an approval, once a verdict
    named pages or a later change ended an approval; the pages intake added text to otherwise. past: the approval doesn't cover this PDF's text."""
    rv = (intake or {}).get('review') or {}
    v = OP.verdict_of(intake)
    left = OP.left(intake)
    pages = with_ocr_text(intake)
    none = sorted({*OP.undecided(intake), *OP.with_choice(intake, OP.REPAIR)})
    if (
        none
        and not past
        and (
            not (OP.required(intake) or ocr_layer_flagged(intake)) or v and v.get('verdict') == 'approved' and not left
        )
    ):
        return 'Scanned pages without OCR text need a decision', none  # B1.1: nothing else is open
    if past or not v:
        return 'OCR text not reviewed', OP.waiting(intake) if not v and rv.get('ocr_text_reset') and ended_approval(
            rv
        ) else pages
    name = left_name(v, left) if left else None
    if name == 'Not Completed':
        return 'OCR text not yet approved on every page', left
    if v.get('verdict') == 'approved' and not left:
        return 'OCR text approved, but a chosen AI reading is not in this PDF', pages
    return 'OCR text waiting for a language reader' if name == 'Waiting for a Language Reader' or not left and v.get(
        'verdict'
    ) == SENT else 'OCR text not approved', left or pages


def _on(v):
    """(the pages the approval in force is for, the others), as ocr_uncovered takes them."""
    a = OP.approved(v)
    return lambda p: a is None or p is None or p in a, lambda p: a is not None and p is not None and p not in a


def ocr_not_covered(intake, record):
    """#227: the approval in force, when this PDF holds text on its pages that it doesn't cover: the verdict itself. None for any other verdict, and for an
    approval of which only the attachment, or other pages, remain. What the pages then show in place of "Approved" is one sentence (not_covered_text)."""
    v = ((intake or {}).get('review') or {}).get('ocr_text_approved')
    return (
        v
        if isinstance(v, dict) and v.get('verdict') == 'approved' and ocr_uncovered(intake, record, on=_on(v)[0])
        else None
    )


def not_covered_text(v):
    return f'Not Reviewed. The approval by {v.get("reviewer")} on {D.day(v.get("date"))} does not cover all the text in this PDF.'


def _past(v, open_):
    return f'approved by {v.get("reviewer")} on {D.day(v.get("date"))}, but {"; ".join(open_)}'  # as ocr_reset_words says it once the approval ended


def ocr_row(intake, record):
    """(ok, text) of review.md's row for the recorded verdict, as ocr_verdict_row gives it, and not OK while ocr_open has something to say."""
    v = intake['review']['ocr_text_approved']
    good, text = ocr_verdict_row(v)
    miss = ocr_open(intake, record)
    on, off = _on(v)
    if ocr_not_covered(intake, record):
        text = f'not reviewed: {_past(v, ocr_uncovered(intake, record, on=on))}'
        good = False
        miss = (
            ocr_uncovered(intake, record, on=off)
            + _pending(draft_state(intake, record))
            + pages_left(intake)
            + no_text_open(intake, record)
        )
    elif OP.left(intake):  # the same words as in "Ready to Ship?", with the reasons
        return False, '; '.join(
            [left_row(intake)]
            + ocr_uncovered(intake, record)
            + _pending(draft_state(intake, record))
            + no_text_open(intake, record)
        )
    also = _approvals({'earlier': [x for x in OP.parts(v)[1:] if x.get('pages')]})
    return good and not miss, text + ''.join(f'; {m}' for m in also + miss)


def approval_row(intake, record):
    """(ok, words) of review.md's row "OCR text reviewed by a person" as it stands, or None when the book needs none: an approval, one that ended, or none yet.
    B1.1: while scanned pages without text wait, that is said too, and the row isn't OK."""
    if not ocr_review_needed(intake):
        return None
    if isinstance((intake.get('review') or {}).get('ocr_text_approved'), dict):
        return ocr_row(intake, record)  # recorded on the review page or with review_ocr.py
    also = ''.join(f'; {x}' for x in no_text_open(intake, record))
    if reset_row(intake):
        return False, reset_row(intake) + also  # #215: corrected after the approval
    n = len(with_ocr_text(intake))
    where = "(checklist rule 2; record a verdict on the review page's OCR Text section)"
    if n:
        return False, f'machine OCR on {n} page{"s" if n != 1 else ""}: not reviewed {where}{also}'
    if ocr_layer_flagged(intake):
        mm = marks_missing(intake)  # #71: how much of the marks the layer lacks, and where
        return False, f'the existing OCR layer is {ocr_layer_finding(intake)}: not reviewed {where}' + (
            f'. {marks_sentence(mm)}' if mm else ''
        ) + also
    if also:
        return False, also[2:] + " (on the review page's OCR Text section)"
    pics = OP.together((d, {p}) for p, d in OP.decisions(intake).items())
    return True, 'no OCR text to approve: ' + '; '.join(
        f'PDF {OP.span(ps)} marked as picture only by {d.get("reviewer")} on {D.day(d.get("date"))}' for d, ps in pics
    )


RESET_KIND = {'text changed': 'other text attached', 'left out': 'an AI reading left out'}
RESET_KINDS = {
    'an AI reading left out': 'AI readings left out',
    'a correction of the OCR text': 'corrections of the OCR text',
}  # on several pages
RESET_DONE = {'saved': 'saved', 'edited': 'changed', 'removed': 'removed'}


def ocr_reset_words(r, labels=None):
    """#215: why OCR Text Approval reads Not Reviewed again, in plain words, from intake review.ocr_text_reset (review/ocr.py):
    a person's correction of the OCR text saved, changed or removed after the approval. The corrected words are written
    into the OCR text, so the approval was of other text. #227: or a later version of the PDF holds other text on some pages
    (review/ocrcover.py). None without a reset."""
    if not isinstance(r, dict):
        return None
    a = r.get('approved') or {}
    if r.get('more') or r.get('action') == 'left out':
        return f'approved by {a.get("reviewer")} on {D.day(a.get("date"))}, but {ocr_ended_words(r, labels)}'
    if r.get('action') == 'text changed':
        return f'approved by {a.get("reviewer")} on {D.day(a.get("date"))}, but {ocr_ended_words(r, labels)}'
    return (
        f'approved by {a.get("reviewer")} on {D.day(a.get("date"))}, then a correction of {pages_text([r.get("page")], labels)} was '
        f'{RESET_DONE.get(r.get("action"), "changed")} by {r.get("reviewer")} on {D.day(r.get("date"))}: the corrected text needs a new approval'
    )


ENDED_WHY = {
    'changed': ('holds text that differs from the approved text', 'hold text that differs from the approved text'),
    'unknown': (
        'holds text that could not be compared with the approved text',
        'hold text that could not be compared with the approved text',
    ),
    'unreadable': (
        'could not be read to compare it with the approved text',
        'could not be read to compare them with the approved text',
    ),
    'edit': (
        'holds text or pictures that the edit changed',
        'hold text or pictures that the edit changed',
    ),  # #224: an edited copy (review/editedocr.py)
    'gone': (
        'is without the AI reading that was approved for it',
        'are without the AI readings that were approved for them',
    ),
}


def ocr_note_words(v):
    """#227: an approval from before its text was recorded, with no kept PDF to compare it with: said beside it, and nothing else changes."""
    if not isinstance(v, dict) or v.get('verdict') != 'approved' or not v.get('covers_note'):
        return None
    return 'given before the approved text was recorded, so the text in this PDF could not be compared with it'


def ocr_ended_words(r, labels=None):
    """#227: what ended an approval of the OCR text, for the report and the review page: the pages, and what a person does."""
    ps = r.get('pages') or []
    s = str(r.get('session') or '')
    if (
        r.get('more') or r.get('action') == 'left out'
    ):  # more than one change since the approval, or a reading a person takes out
        by = {}
        for e in [r] + list(r.get('more') or []):
            by.setdefault(RESET_KIND.get(e.get('action'), 'a correction of the OCR text'), set()).update(
                e.get('on') or ([e['page']] if e.get('page') else e.get('pages') or [])
            )
        why = (
            '; '.join(f'{k}: {pages_text(v, labels)}' for k, v in by.items())
            if len(by) > 1
            else RESET_KINDS.get(next(iter(by)), next(iter(by)))
            if len(ps) > 1
            else next(iter(by))
        )  # #224: one kind of change: the pages are named once
        return (
            f'the approval no longer covers {pages_text(ps, labels)} ({why})'
            f': {"this page requires" if len(ps) == 1 else "these pages require"} a new approval'
        )
    gone = r.get('why') == 'gone'
    return (
        f'{pages_text(ps, labels)} {"" if gone else "now "}{ENDED_WHY.get(r.get("why"), ENDED_WHY["changed"])[len(ps) != 1]}'
        + (
            f' ({"since" if gone else "attached when"} Session {int(s)} was applied)'
            if s.isdigit() and r.get('why') != 'unreadable'
            else ''
        )
        + f': {"this page requires" if len(ps) == 1 else "these pages require"} a new approval'
    )


def corrections_waiting(intake, record):
    """#210: the corrections of the OCR text (intake review.ocr_corrections, review/ocr.py) the PDF on disk does not carry,
    as (waiting, left_out): waiting, the pages not in record.json apply.ocr_corrections as attached with the same text
    (lib/ocrfix.sha), which the next apply attaches; left_out, the pages whose correction, this same text made from the
    same page text (base_sha256, when the log has it; start_sha256, #224), the last apply left out (the log says why), which a person corrects again or removes. Ready to ship waits
    for both: a person saw the text was wrong."""
    log = {
        x.get('page'): x
        for x in (((record or {}).get('apply') or {}).get('ocr_corrections') or {}).get('pages') or []
        if isinstance(x, dict)
    }
    waiting, left_out = [], []
    for c in ((intake or {}).get('review') or {}).get('ocr_corrections') or []:
        if not isinstance(c, dict) or not isinstance(c.get('page'), int):
            continue
        x = log.get(c['page']) or {}
        start = (
            ocrfix.sha(c['start']) if c.get('start') else None
        )  # #224: the same words made from another text are another correction: other words are the person's
        if (
            x.get('text_sha256') != c.get('text_sha256')
            or x.get('base_sha256', ocrfix.sha(c.get('base'))) != ocrfix.sha(c.get('base'))
            or x.get('start_sha256') != start
        ):
            waiting.append(c['page'])  # not this correction (another text, or saved again over a changed page)
        elif not x.get('attached'):
            left_out.append(c['page'])
    return sorted(waiting), sorted(left_out)


def differ_words(cer):
    """A character error rate as a person reads it (#224): "about 8 in 100 characters differ". Under 1%, of every 1,000."""
    if cer >= 0.995:
        return 'almost none of the characters match'
    if cer >= 0.0095:
        return f'about {cer * 100:.0f} in 100 characters differ'
    return f'about {cer * 1000:.0f} in 1,000 characters differ' if cer > 0.0005 else 'almost no characters differ'


def ocr_layer_finding(intake, labels=None):
    """A few words on what the OCR-layer test found, for the ready-to-ship line. Every reason ocr_layer_flagged() flags a
    layer for has its words (#223: a layer flagged only for Chinese, Japanese or Korean on its page images left the
    sentence unfinished), and a flag with none of them still reads as a whole sentence."""
    if ((intake or {}).get('taken_over') or {}).get('gone'):
        return (
            "from an earlier result that is no longer there, so its approval can't be checked"  # #224: an edited copy
        )
    ol = (intake or {}).get('ocr_layer_test') or {}
    cjk = sorted(p for p in (ol.get('cjk_on_images') or {}).get('pages') or [] if isinstance(p, int))
    kept = sorted(p for p in (ol.get('cjk_kept') or {}).get('pages') or [] if isinstance(p, int))
    words = [
        x
        for x in [
            f'{ol["verdict"]} ({differ_words(ol["median_cer"])})'
            if ol.get('verdict') in ('doubtful', 'unusable') and ol.get('median_cer') is not None
            else None,
            'not checked (no sample page could be scored)' if ol.get('verdict') == 'not enough pages scored' else None,
            'missing diacritics' if ol.get('diacritics') else None,
            (
                f'possibly missing Chinese, Japanese or Korean text, read only faintly on {pages_text(cjk, labels)}'
                if (ol.get('cjk_on_images') or {}).get('signal') == 'weak'
                # #227
                else f'missing Chinese, Japanese or Korean text that the page image{"s" if len(cjk) != 1 else ""} show{"" if len(cjk) != 1 else "s"} on {pages_text(cjk, labels)}'
            )
            if cjk
            else None,
            f'kept as it is at the Chinese, Japanese or Korean check on {pages_text(kept, labels)}' if kept else None,
        ]
        if x
    ]
    return ' and '.join(words) or 'flagged by the intake test'  # reads after "the existing OCR layer is"


def marks_missing(intake):
    """#71: how many of the accented letters a fresh OCR reading found on intake's sample pages the existing OCR layer
    lacks, when intake flagged the layer for it (ocr_layer_test.diacritics): {'per_100': missing of every 100, 'ocr':
    marked vowels read on the page images, 'layer': those in the layer, 'sample': the sample pages counted, 'of': the sample
    pages in all, 'pages': the pages that lack them}. None otherwise. An estimate: the fresh reading finds marks only roughly, on a sample."""
    ol = (intake or {}).get('ocr_layer_test') or {}
    d = ol.get('diacritics') or {}
    o, l = d.get('marked_vowels_ocr') or 0, d.get('marked_vowels_layer') or 0
    if not o:
        return None
    sample = sum(1 for r in ol.get('pages') or [] if isinstance(r, dict) and 'marked_vowels_ocr' in r)
    return {
        'per_100': round(100 * max(o - l, 0) / o),
        'ocr': o,
        'layer': l,
        'sample': sample or None,
        'of': ol.get('sample'),
        'pages': sorted(p for p in d.get('pages') or [] if isinstance(p, int)),
    }


def marks_sample(m):
    """ "9 of the 10 sample pages" (#224: the test's own line counts the ten, so nine alone read as a contradiction), or "the 10 sample pages"."""
    n, of = m['sample'], m.get('of')
    return (
        f'{n} of the {of} sample pages'
        if isinstance(of, int) and of > n
        else f'the {n} sample pages'
        if n != 1
        else 'the one sample page'
    )


def marks_sentence(m):
    """#71: review.md's sentence on the OCR approval row for marks_missing(intake)."""
    on = f' on {marks_sample(m)}' if m.get('sample') else ''
    counts = [] if m['per_100'] >= 100 else [f'{m["ocr"]} found, {m["layer"]} in the text']
    where = counts + ([f'PDF {", PDF ".join(str(p) for p in m["pages"])}'] if m['pages'] else [])
    head = (
        f'All {m["ocr"]} accented letters a fresh OCR reading found{on} are missing from the OCR text'
        if m['per_100'] >= 100
        else f'About {m["per_100"]} of every 100 accented letters a fresh OCR reading found{on} are missing from the OCR text'
    )
    return (
        f'{head}{" (" + "; ".join(where) + ")" if where else ""}: the spoken text drops their tone marks and accents there, and most likely on the other pages. '
        'Correct the text before approving it (the AI can be asked to read these pages whole; see the OCR documentation).'
    )  # review 25 I: no setting or file name


NO_PAGE = 'page: not on this tag'
VERA_SHOWN = 20  # the failed checks veraPDF listed for a rule before 2026-12-24, so the pages named are theirs only; a result says how many it lists (`shown`)
SAFETY = [
    ('Every page looks the same as the original', 'pages look the same'),
    ('Published text unchanged', 'text unchanged'),
    ('All content tagged or marked as decoration', 'all content tagged or decoration'),
    ('Tag-tree index points only into the tree', 'tag-tree index points into the tree'),
    ('Fonts: every embedded font program could be read', 'every font readable'),
]
LEFT_TITLE = (
    'Deferred by the pipeline'  # #227 (Patrick, 2026-12-24): the one place for this name, beside "Deferred by the AI"
)
LEFT_NAME = title_case(LEFT_TITLE)  # the section's heading, and as text points to it
OLD_TITLES = ('Left for a person by the pipeline', 'Deferred by the executor')  # the names in older records, still read
APPLIED_ROWS = (
    'The pipeline applied every decision',
    'Executor applied every decision',
)  # #227; the second in records before it
LEFT_KEYS = (
    'deferred-by-the-pipeline',
    'left-for-a-person-by-the-pipeline',
    'deferred-by-the-executor',
)  # the section's key under each name
LEFT_ROW = 'Nothing deferred by the pipeline'
OLD_ROWS = ('Nothing left for a person by the pipeline', 'Nothing deferred by the executor')
POINTER_ROWS = {LEFT_ROW, *OLD_ROWS}  # a CHECK row that only points at a list counted separately
OCRW_ROW = 'OCR words: every printed spelling attached'
OCRW_CAUSES = (
    (
        re.compile(r'^\d[\d,]* not found in the page text$'),
        re.compile(r'^\d+ OCR word forms with a reading were not found in the page text'),
    ),
    (
        re.compile(r'^(?:not corrected|no ʻokina added|corrected except [^:]*?) in \d[\d,]*(?: more)? places?: '),
        re.compile(r'^OCR word forms not corrected in every place'),
    ),
)
COUNTED_IN = 'listed and counted under "'
COUNTED_BELOW = (
    f'{COUNTED_IN}{LEFT_NAME}"'  # what report.py ends such a row with; never read here, under any of the names
)


def counted_below(name, detail, whats):
    """The OCR words row failed only for causes the pipeline's own items (whats: their first words) list and count too (#227): it
    stays a failing row, and is counted once, as those items. Told from the causes and the items, which a record made before the
    row said so has as well; a cause with no item of its own (forms not read by the AI, readings not used) counts here."""
    if name != OCRW_ROW:
        return False
    causes = [c for c in detail.replace('*', '').split(' · ')[1:] if not c.startswith(COUNTED_IN)]
    return bool(causes) and all(
        any(rc.match(c) and any(ri.match(str(w or '')) for w in whats) for rc, ri in OCRW_CAUSES) for c in causes
    )


def needs_look(result, name):
    """An "Automated Checks" row a person has to look at, in one place (the Overview's count and report_html.need_items):
    every result but "OK" and "Not Checked" (a check that could not measure this book), so an unknown word counts."""
    return result.replace('*', '').strip() not in ('OK', 'Not Checked') and name not in POINTER_ROWS


SAFETY_VERA = (
    'no WCAG rule newly failing (veraPDF)'  # the sixth safety check of glance/0.4 (a finding from 0.5): dropped on read
)
SHIP_LANG = 'Language tags'  # #118: the language step's tags, approved one by one (review 06, H2)
SHIP_OCR = 'OCR text approved'
SHIP_BASE = (
    'Work order approved on the review page',
    SHIP_OCR,
    'Safety checks',
    SHIP_LANG,
)  # from the run; the rest from release/
SHIP_EVAL = 'Accessibility evaluation'
# the names a person reads (the card, review.md, the page, the strip); the keys above stay as stored (decided 2026-10-31)
SHIP_NAMES = {
    'Work order approved on the review page': 'Work Order Approval',
    'OCR text approved': 'OCR Text Approval',
    SHIP_LANG: 'Language Tags',
    'Safety checks': 'Safety Checks',
    SHIP_EVAL: 'Accessibility Evaluation',
}

# Why the language step decided nothing although the audit found word forms for it (record language_status, report.py):
# the Language Tags line then reads "Not Done (…)" and blocks Ready (Patrick, 2026-11-14)
LANG_NOT_DONE = {
    'off': 'the language step was turned off',
    'left_out_book': 'the language step was left out: over the limit per PDF',
    'left_out_cap': 'the language step was left out: over its own limit',
    'failed': 'the language step did not finish',
    'forms_changed': 'the language step was held: more word forms were found after the estimate',
    'pages_changed': 'the language step was held: new page readings changed some words',
    'declined': 'the language step was not started: its estimate was not accepted',
    'not_run': 'the language step was not run',
}
LANG_HELD = ('forms_changed', 'pages_changed', 'declined')  # lib/aistatus.py's outcomes: ready to ask, nothing sent


def language_line(record):
    """The Language Tags line (_language_line), with the words the finder could not place in its details when there are
    any (#161 addition 3, review 02 M9): "Approved (Kim on November 19, 2026 · 12 words not tagged)". Never a condition of
    Ready (Patrick, 2026-11-19). A line with no details gets them; "Not Applicable" says why it still applies."""
    ok, text = _language_line(record)
    st = record.get('language_status') if isinstance(record.get('language_status'), dict) else {}
    n = ((st or {}).get('unplaced') or {}).get('count') or 0
    if not n:
        return ok, text
    words = f'{n:,} word{"" if n == 1 else "s"} not tagged'
    if text == 'Not Applicable':
        return ok, f'Not Applicable (no word forms to decide · {words})'
    if text.endswith(')'):
        return ok, text[:-1] + f' · {words})'
    return ok, f'{text} ({words})'


def _language_line(record):
    """(ok, text) of the Language Tags requirement (#118). Not Applicable only when the audit found no word forms for
    the language step (record language_status.candidates 0, the PDF's own language tags counted too; a record made
    before round 18 has no status and keeps the old reading); forms found but none decided: Not Done (why); the count
    not made (candidates None): Not Done (not checked). Both block Ready. Tags: Approved
    only when a person decided every one on the review page (record['language_review'], written by the review step's
    Languages section); otherwise Not Reviewed, with what is left. Until that section exists every such book reads Not
    Reviewed (review 06, H2: approving the work order as one item must not approve its language tags)."""
    lp = (record.get('workorder') or {}).get('language_parts') or {}
    none_tagged = (
        langreq.has_forms(lp)
        and bool(lp.get('forms'))
        and not any(
            isinstance(f, dict) and (f.get('tag') and not langreq.suggested(f) or f.get('person')) for f in lp['forms']
        )
    )
    if langreq.has_forms(lp):
        todo = [lp['forms'][i] for i in langreq.required(lp.get('forms'))]  # what a person decides
    else:
        todo = list({(p.get('form') or p.get('text')) for p in lp.get('parts') or []})
    lr = record.get('language_review') or {}
    st = record.get('language_status')
    if (
        not lp and isinstance(st, dict) and st.get('state') not in ('decided', 'held_back')
    ):  # #159: held back: the line below says so
        if st.get('candidates') is None:
            return False, 'Not Done (not checked)'  # the count couldn't be made: fail closed
        if st['candidates']:  # round 18: never Not Applicable
            why = ((record.get('ai_outcome') or {}).get('language') or {}).get(
                'why'
            )  # a record made before these states says "not run"
            state = why if st.get('state') == 'not_run' and why in LANG_HELD else st.get('state')
            return False, f'Not Done ({LANG_NOT_DONE.get(state, LANG_NOT_DONE["not_run"])})'
    hb = (st or {}).get('held_back') if isinstance(st, dict) else None  # #159: word forms the limits held back
    acc = lr.get('held_back_accepted') or {}
    hb_open = bool(hb) and not (
        acc.get('by') and acc.get('count') == hb.get('count') and acc.get('sha') == hb.get('sha')
    )  # review 29 L2
    dr = lp.get('dictionary_rule') if isinstance(lp.get('dictionary_rule'), dict) else None  # #162 (H3): fail closed
    dr_open = bool(dr and not dr.get('confirmed') and not dr.get('declined'))
    dr_rev = lr.get('dictionary_rule') if isinstance(lr.get('dictionary_rule'), dict) else None
    if dr_open and (not todo or lr.get('not_reviewed') == 0):
        extra = f'; {hb["count"]:,} not sent: {held_back_reason(hb)}' if hb_open else ''
        return False, f'Not Reviewed (Dictionary Language Rule not confirmed on the review page{extra})'
    if not todo and not lr.get('forms') and not hb and not dr:
        return True, 'Not Applicable'
    left = lr.get('not_reviewed') if lr else None
    hb_words = (f'{hb["count"]:,} not sent: ' + held_back_reason(hb)) if hb else ''
    if dr and not todo and not hb_open:
        if (dr.get('confirmed') or dr.get('declined')) and (
            lr.get('reviewer') or (dr_rev and dr_rev.get('by')) or dr.get('by')
        ):
            who = lr.get('reviewer') or (dr_rev or {}).get('by') or dr.get('by')
            when = lr.get('date') or (dr_rev or {}).get('date') or dr.get('date')
            return True, f'Approved ({who} on {D.day(when)}' + (
                f' · {hb["count"]:,} word form{"" if hb["count"] == 1 else "s"} not sent, accepted by {acc["by"]})'
                if hb
                else ')'
            )
        return False, 'Not Reviewed (Dictionary Language Rule not confirmed on the review page)'
    if hb_open and (left == 0 or not todo):
        return (
            False,
            f'Not Reviewed ({hb["count"]:,} word form{" was" if hb["count"] == 1 else "s were"} not sent: {held_back_reason(hb)})',
        )  # review 31 L4
    if lr and left == 0 and not dr_open:
        return True, f'Approved ({lr.get("reviewer")} on {D.day(lr.get("date"))}' + (
            ', for the earlier version; the edit changed no language tag'
            if isinstance(lr.get('taken_over_from'), dict)
            else ''
        ) + (
            f' · {hb["count"]:,} word form{"" if hb["count"] == 1 else "s"} not sent, accepted by {acc["by"]})'
            if hb
            else ')'
        )
    n = len(todo) if left is None else left
    dr_note = '; Dictionary Language Rule not confirmed' if dr_open else ''
    if hb_open:  # review 29 L3: both open
        return (
            False,
            f'Not Reviewed ({n:,} word form{"" if n == 1 else "s"} to decide on the review page; {hb_words}{dr_note})',
        )
    if none_tagged:  # the AI proposed no tag: a person confirms what it left untagged
        return (
            False,
            f'Not Reviewed ({n:,} word form{"" if n == 1 else "s"} the AI left untagged to confirm on the review page{dr_note})',
        )
    return False, f'Not Reviewed ({n:,} word form{"" if n == 1 else "s"} to decide on the review page{dr_note})'


def held_back_reason(hb):
    """#159: why word forms were held back, in plain words (review 29 L3: a count limit is worded as one)."""
    if hb.get('why') == 'forms':
        return 'more than the set number of word forms'
    if (hb.get('limit') or {}).get('which') == 'book':
        return "more than the room left in this PDF's limit"
    return 'more than the limit for language suggestions'


def ship_name(s):
    return SHIP_NAMES.get(s['what'], s['what'])


UNTAGGED = 'all content tagged or decoration'  # the one damage check A4 gives states (SAFETY's label)
NOT_CHECKED_UNTAGGED = (
    'this run was made before the check compared the result with its input'  # the action is the step's (review 06 R5)
)


def untagged_state(record):
    """#223 A4 (review 04 N3): the state of "All content tagged or marked as decoration", from the record's verify fields.
    (state, why): 'ok' nothing is untagged, whatever the input; 'not checked' something is untagged but the run was made
    before verify compared the result with its input (no verify.input); 'failed' the run itself left text or objects
    untagged, a language tag is outside the tree, the input's role or sha256 is not the file the pipeline worked on (the
    role must agree with the record: intake when intake made the PDF, handedit when the record has hand_edit, else
    original; the sha256 is document.pipeline_input's, else document's), or intake's own result has anything untagged;
    'input' what is untagged is the input's own (the original, or the person's edited PDF): not met, nothing damaged."""
    doc, ve = record.get('document') or {}, record.get('verify') or {}
    uo, lang = ve.get('untagged_objects') or {}, ve.get('language') or {}
    if ve.get('untagged_chars') == 0 and not uo.get('total') and not lang.get('not_in_tree'):
        return 'ok', None
    inp = ve.get('input')
    if not isinstance(inp, dict):
        return 'not checked', NOT_CHECKED_UNTAGGED
    want = (
        'intake'
        if ((record.get('intake') or {}).get('result') or {}).get('pdf')
        else 'handedit'
        if record.get('hand_edit')
        else 'original'
    )
    if inp.get('role') != want:
        return (
            'failed',
            f'the run was checked as {"a run with no input role" if not inp.get("role") else "made from " + ROLE_WORDS.get(inp["role"], inp["role"])}, but it was made from {ROLE_WORDS[want]}',
        )
    if inp.get('sha256') != ((doc.get('pipeline_input') or {}).get('sha256') or doc.get('sha256')):
        return 'failed', 'the file checked is not the file the pipeline worked on'
    add = ve.get('untagged_added')
    if not isinstance(add, dict) or add.get('chars') is None:
        return 'failed', 'what this run left untagged was not counted'
    if add.get('chars') or add.get('objects') or add.get('orphan_runs'):
        return 'failed', 'this run left text or objects untagged'
    if lang.get('not_in_tree'):
        return 'failed', 'language tags outside the tag tree'
    if ve.get('untagged_chars') is None:
        return 'failed', 'untagged characters were not counted'
    if want == 'intake':
        return 'failed', "text or objects are untagged in intake's own result"
    return 'input', None


ROLE_WORDS = {'original': 'the original PDF', 'intake': "intake's tagged PDF", 'handedit': 'a hand-edited PDF'}


def untagged_detail(record, labels=None):
    """'input' state's words for the Safety Checks line: what the input leaves untagged, where; nothing damaged."""
    ve = record.get('verify') or {}
    uo = ve.get('untagged_objects') or {}
    who = 'the edited PDF' if ((ve.get('input') or {}).get('role')) == 'handedit' else 'the original'
    n, o = ve.get('untagged_chars') or 0, uo.get('total') or 0
    what = ' and '.join(
        x
        for x in [
            f'{n:,} character{"" if n == 1 else "s"}' if n else None,
            f'{o:,} object{"" if o == 1 else "s"}' if o else None,
        ]
        if x
    )
    ps = sorted(p for p, _ in uo.get('top_pages') or [] if isinstance(p, int))
    return f'{who} leaves {what} untagged{" on " + pages_text(ps, labels) if ps else ""}; nothing was damaged'


def safety_line(five):
    """(ok, text) of the Safety Checks line from the five damage checks: ok only when all five are there and OK. A run made
    before some of them existed has fewer: "Not Checked", never Failed (nothing failed) and never OK (fail closed). The
    Safety card and summary.html follow the same rule (safety_ok). #223 A4: an entry with `state` is not a failure:
    'not checked' (made before verify compared the result with its input) gives "Not Checked", 'input' (what is untagged
    is the input's own) "Not Met"; any entry failing without a state gives "Failed", which comes first."""
    want = [label for _, label in SAFETY]
    bad = [x for x in five if not x['ok']]
    failed = [x['what'] for x in bad if not x.get('state')]
    if failed:
        return False, f'Failed ({", ".join(failed)})'
    nc = [x for x in bad if x.get('state') == 'not checked']
    if nc:
        return False, f'Not Checked ({nc[0].get("detail") or NOT_CHECKED_UNTAGGED})'
    if bad:
        return False, f'Not Met ({bad[0].get("detail") or "something the input left is untagged; nothing was damaged"})'
    if sorted(x['what'] for x in five) != sorted(want):
        return False, f'Not Checked (only {len(five)} of the {len(want)} checks were recorded for this run)'
    return True, 'Passed'


def safety_worse(child, parent):
    """#223 A4 (review 04 N3): the damage checks a hand edit's run (record `child`) does worse than its parent's run
    (`parent`): a check not OK in any state where the parent's was OK; a "not met" check is not worse than the parent's
    "not met", a failed or not-checked one is; where the parent's was "not checked", anything but "not checked" is worse
    (review 06 R8). A check that already failed plainly in the parent is not worse."""

    def entries(r):
        return {
            x['what']: untagged_entry(x, r)
            for x in (r.get('glance') or {}).get('safety') or []
            if x.get('what') != SAFETY_VERA
        }

    was = entries(parent)
    out = []
    for what, x in entries(child).items():
        p = was.get(what)
        if x.get('ok') is not False:
            continue
        if p is None or p.get('ok') is not False:
            out.append(what)  # the parent passed it, or never recorded it
        elif p.get('state') and x.get('state') != p.get('state'):
            out.append(what)  # review 06 R8: fail closed unless the
            # parent's was a plain failure or the same state
    return out


def untagged_entry(e, record, labels=None):
    """The stored "all content tagged or decoration" entry with A4's state worked out from the record, when it has none
    (a glance stored before A4, or made in glance()): 'not checked' or 'input' with its detail; a failure stays one."""
    if e.get('what') != UNTAGGED or e.get('ok') or e.get('state'):
        return e
    st, why = untagged_state(record)
    if st == 'not checked':
        return dict(e, state='not checked', detail=why)
    if st == 'input':
        return dict(e, state='input', detail=untagged_detail(record, labels))
    return e


GATE_ROWS = {'OCR text reviewed by a person', 'Work order reviewed by a person before it was applied'}
META = {'schema', 'source', 'decided_by', 'notes_for_reviewer', 'deferrals', 'reviewed_by'}
# the executor's own fixes (applied whatever the work order says): change-label prefix → what the dashboard calls it
EXECUTOR = [
    ('links: /Contents set', 'links tied and described'),
    ('links: URL-only description replaced', 'link descriptions that were only a URL'),
    ('link: given a name', 'links given a name'),
    ('notes: Note with /ID', 'note IDs'),
    ('notes: empty Note tag removed', 'empty notes removed'),
    ('tag tree index:', 'tag-tree index entries'),
    ('role map: standard tag', 'standard tags un-remapped (7.1-7)'),
    ('structure: empty', 'empty tags removed'),
    ('artifact: untagged path', 'decorative lines marked'),
    ('tab order:', 'pages given tab order'),
    ('font map:', 'character codes given Unicode (font maps)'),
    ('fonts: invisible OCR-layer font', 'OCR fonts given defined glyphs'),
    ('one-item list → paragraph', 'one-item lists turned into paragraphs'),
    ('large first letter joined', 'large first letters joined to their paragraphs'),
    ('heading: second H1', 'second top-level headings given a level'),
    ('bookmarks: built', 'bookmarks built'),
    ('table: header cells given a direction', 'table header directions'),
    ('figure: whole page wrapped', 'whole-page figures wrapped'),
    ('order: figure moved to its page', 'figures moved to their page'),
    ('document: DisplayDocTitle', 'title shown in the window'),
    ('document: marked as tagged', 'marked as tagged'),
    ('document: Document root created', 'Document root'),
    ('document: second Document root merged', 'Document root'),
    ('figure: moved into Document', 'Document root'),
]
# WCAG rules whose veraPDF description is worded for PDF/UA: the name review.html shows (review.md keeps veraPDF's wording)
WCAG_NAMES = {'7.21.8-1': 'Text drawn with a glyph the font does not define (.notdef)'}
SHORT = {
    '7.2-29': 'Text whose language is not a valid language code',
    '7.1-3': 'Content neither tagged nor marked as decoration',
    '7.3-1': 'Figures without alt text',
    '7.21.7-1': 'Characters a font cannot map to text',
    '7.1-5': 'Styles with no standard tag',
    '7.2-34': 'Text with no language',
    '7.18.5-1': 'Links not tagged as Link',
    '7.5-1': 'Table header cells without a direction',
    '7.1-10': 'Title not shown in the window',
    '6.2-1': 'Not marked as tagged',
    '7.20-2': 'Graphics or text reused in several places that claim one place in the tag tree',
    # the 28 table, list, contents and heading rules that run since 2026-12-24 (lib/verarules.py ADDED)
    '7.2-3': 'Tables holding something other than rows',
    '7.2-4': 'Table rows outside a table',
    '7.2-5': 'Table header sections outside a table',
    '7.2-6': 'Table body sections outside a table',
    '7.2-7': 'Table footer sections outside a table',
    '7.2-8': 'Table header cells outside a row',
    '7.2-9': 'Table cells outside a row',
    '7.2-10': 'Table rows holding something other than cells',
    '7.2-11': 'Tables with more than one header section',
    '7.2-12': 'Tables with more than one footer section',
    '7.2-13': 'Tables with a footer section but no body section',
    '7.2-14': 'Tables with a header section but no body section',
    '7.2-16': 'Table captions not first or last in their table',
    '7.2-17': 'List items outside a list',
    '7.2-18': 'List item text outside a list item',
    '7.2-19': 'Lists holding something other than list items',
    '7.2-20': 'List items holding something other than a label and text',
    '7.2-26': 'Contents entries outside a table of contents',
    '7.2-27': 'Tables of contents holding something other than entries',
    '7.2-28': 'Contents captions not first in their table of contents',
    '7.2-36': 'Table header sections holding something other than rows',
    '7.2-37': 'Table body sections holding something other than rows',
    '7.2-38': 'Table footer sections holding something other than rows',
    '7.2-39': 'Tables with more than one caption',
    '7.2-40': 'List captions not first in their list',
    '7.4.4-1': 'Tags holding more than one unnumbered heading',
    '7.4.4-2': 'Unnumbered headings in a book that also has numbered ones',
    '7.4.4-3': 'Numbered headings in a book that also has unnumbered ones',
    # the others that veraPDF describes in its own terms only
    '7.1-1': 'Decoration inside tagged content',
    '7.1-2': 'Tagged content inside decoration',
    '7.1-6': 'Styles that refer to each other in a circle',
    '7.1-7': 'Standard tags given another meaning',
    '7.1-11': 'No tags in the PDF',
    '7.1-12': 'Tags not tied to the tag above them',
    '7.2-2': 'Bookmarks with no language',
    '7.2-15': 'Table cells that overlap',
    '7.2-21': 'Spoken text with no language',
    '7.2-22': 'Alt text with no language',
    '7.2-23': 'Expanded abbreviations with no language',
    '7.2-24': 'Link and comment descriptions with no language',
    '7.2-25': 'Form field names with no language',
    '7.2-30': 'Spoken text with no language, inside a line',
    '7.2-31': 'Alt text with no language, inside a line',
    '7.2-32': 'Expanded abbreviations with no language, inside a line',
    '7.2-33': 'Document information with no language',
    '7.2-41': 'Table columns of unequal length',
    '7.2-42': 'Table rows of unequal length',
    '7.2-43': 'Table rows of unequal length, with cells over several columns',
    '7.5-2': 'Table cells whose header is not clear',
    '7.7-1': 'Formulas without alt text',
    '7.16-1': 'Protection that can keep screen readers out',
    '7.18.1-1': 'Comments and similar items outside the tags',
    '7.18.1-2': 'Comments and similar items with no description',
    '7.18.1-3': 'Form fields with no name',
    '7.18.3-1': 'Pages with links or comments whose tab order is not set',
    '7.18.4-1': 'Form fields not tagged as form fields',
    '7.18.4-2': 'Form tags holding more than their field',
    '7.18.6.2-2': 'Sound or video with no description',
    '7.21.7-2': 'Characters mapped to an empty or invalid character',
}


def vera_name(rid, rule=None, inside=False):
    """A veraPDF rule in words, never its bare number. inside: within a sentence. The two rules on numbered and unnumbered headings are one fault."""
    n = (
        SHORT.get('7.4.4-2' if rid == '7.4.4-3' else rid)
        or WCAG_NAMES.get(rid)
        or re.sub(r' \(.*', '', (rule or {}).get('why') or '')
        or (rule or {}).get('description')
        or 'a rule with no name'
    )
    return n[:1].lower() + n[1:] if inside and n[1:2].islower() else n


# #223 (survey 1 & 2): failure phrasing for Automated Checks rows when they fail, so "Deferred" and "To-Do"
# state what failed rather than repeating the passing assertion name ("No link...", "Every caption...", "checked").
FAIL_LABEL = {
    'Every page looks the same as the original': 'Page appearance changed',
    'Published text unchanged': 'Published text changed',
    'All content tagged or marked as decoration': 'Untagged content',
    'Untagged paths: none left': 'Untagged paths left',
    'Invisible OCR text: every glyph defined': 'Invisible OCR text has undefined glyphs',
    'OCR words: every printed spelling attached': 'Misread OCR words not all attached',
    'OCR words: none joined or split by a rewrite': 'OCR words joined or split',
    'OCR words: each corrected where the scan was read': 'OCR words whose place could not be checked',
    'Page readings: a person who reads Hawaiian checked each page read by the AI': 'Hawaiian pages: a person who reads Hawaiian has not checked them yet',
    'CJK page readings: a person who reads the language checked each page read by the AI': 'Chinese, Japanese or Korean pages: a person who reads the language has not checked them yet',
    'OCR text corrected by a person': 'OCR text corrections not all attached',
    'Figures: no AI alt text on a page scan quotes the printed page': 'AI alt text that quotes the printed page',
    'Figure requests: every figure seen by the AI': 'Figure requests did not finish for every figure',
    'Additional requests: what did not fit into the first one': 'Additional requests did not all finish',
    'Page-level figure wrap': 'Full-page figure wrap needs attention',
    'Text moved by a person is read where it was put': 'Text moved by a person is not read where it was put',
    'Empty tags removed when proven empty': 'Empty tags kept in the tag tree',
    'Tag-tree index points only into the tree': 'Tag-tree index has dangling entries',
    'No empty tables': 'Empty tables found',
    'No empty tags': 'Empty tags left in the tag tree',
    'No paragraph holding only figures': 'Paragraphs holding only figures',
    'Every caption grouped with its figure': 'Captions not grouped with their figure',
    'No link whose only text is a URL': 'Links whose only text is a web address',
    'Tag tree consistent': 'Tag tree inconsistency',
    'All marked text reachable from the tag tree': 'Marked text not reachable from the tag tree',
    'One Document root': "Elements outside the document's main container",
    'Every link tied to its text and described': 'Links missing text or description',
    'No link nested inside another': 'Nested links (a link inside another link)',
    'Headings: no skipped levels': 'Headings skip a level',
    'Headings: exactly one H1 (the title)': "The document doesn't have exactly one top-level heading",
    'Every Note has a unique ID': 'Notes missing a unique ID',
    'Bookmarks present (documents over 9 pages)': 'Bookmarks missing',
    'Work order reviewed by a person before it was applied': 'Work order not approved by a person',
    'Model reply held one work order': 'AI reply held more than one work order',
    'The pipeline applied every decision': 'Work-order decisions not applied',
    'Executor applied every decision': 'Work-order decisions not applied',
    'Language tags hold their words': 'Language tags do not match their words',
    "Language codes agree with the AI's explanations": "Language codes the AI's explanations contradict",  # #227
    'Printed tables have table tags': 'Printed tables with no table tag',  # #227: lib/auditrows.py
    'Tables: column names settled': 'Tables whose column names need a look',
    'Tables that look alike have the same headers': 'Tables that look alike with different headers',
    'Long lists shown to the AI in full': 'Not all shown to the AI',
    'Headings: none that looks like a running head': 'Headings that look like running heads',
    'Notes: no empty Note tags': 'Note tags with nothing inside',
    'Figures: one picture in each page scan': 'Several photographs under one description',
    'Figures: no page of plain text kept as a picture': 'Pictures that look like pages of plain text',
    'Symbols inside words have text': 'Symbols inside words with no text',
    auditrows.HIDDEN: auditrows.HIDDEN_ROW,
    'OCR text: every page read in the direction it is printed': 'Pages printed sideways, with OCR text missing or in no order',  # #227: lib/intakerows.py
    'OCR text: no page in single letters and digits': 'Pages whose OCR text is in pieces',
    'OCR text read again: note numbers kept': 'Note numbers that may be lost in the new OCR text',
    'OCR text read again: missing characters found': 'Characters that may still be missing from the new OCR text',
    'OCR text: Hawaiian marks checked beside the English': 'Pages with Hawaiian beside its English, not read by the AI',
    'OCR text: the checks covered every page': 'OCR checks that did not cover everything',
    'OCR text: the language chosen fits the characters on the page': 'Characters that the OCR language chosen does not cover',
    'OCR text: marks on the sample pages are in the text': 'Sample pages whose OCR text may lack marks such as ā or ō',
    'Soft hyphens on scanned pages: each one at its line end': 'Soft hyphens on scanned pages that need a look',
    'OCR words sent for a reading were read': 'OCR words with no reading, not checked for a language',  # #227
    'Fonts: every glyph defined (no .notdef)': 'Fonts with undefined glyphs',
    'Fonts: every embedded font program could be read': 'Embedded font programs that could not be read',
    'Fonts: embedded and mapped to Unicode': 'Fonts not embedded or missing character maps',
    'Text layer agrees with OCR of the page (checklist 1.2)': 'Text layer may not match the scanned page',
    'Existing OCR layer agrees with a fresh OCR reading (checklist 1.2, 3.1)': 'Existing OCR text layer may not match a fresh OCR reading',
    'CJK text not in the layer (checklist 3.7)': 'Chinese, Japanese or Korean text not in the text layer',
    'One printed page per PDF page (checklist 4.1, 6.1–6.4)': 'Pages holding two printed pages (spreads)',
    'Words separated in the text layer (checklist 3.4)': 'Words run together in the text layer',
    'OCR text added where pages had none (checklist 3.1)': 'OCR text added to scanned pages needs checking',
    'Auto-tagging kept every page as it was': 'Auto-tagging changed page appearance or text',
    'Text outside the visible page area marked as decoration': 'Text outside the visible page area still left in the tags',
    'Tab order follows the tag structure on pages with links or other annotations': 'Tab order does not follow tags on annotated pages',
    'Characters with no Unicode value (checklist 3.6)': 'Characters with no text mapping',
    'Private-use characters (checklist 3.6)': 'Private-use characters in the text layer',
    'Title and language set': 'Document title or language not set',
    'Alt text: none like a file name or repeated on many figures (1.1.1)': 'Alt text looks like a file name or repeats across figures',
    'Tables: every table has header cells (1.3.1)': 'Tables missing header cells',
    'Title is not a file name or placeholder (2.4.2)': 'Document title looks like a file name or placeholder',
    'Link text: none like "click here" (2.4.4)': 'Generic link text (such as "click here")',
    'Headings: none empty, very long or repeated in a row (2.4.6)': 'Headings empty, very long, or repeated in a row',
}

_PDF_RANGE = re.compile(r'\bPDF (\d+)(?:[–-](\d+))?')


def _extract_pages(text):
    """All PDF page numbers (including ranges like PDF 8–17) named in `text`."""
    out = []
    for m in _PDF_RANGE.finditer(str(text or '')):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if 0 < a <= b and b - a <= 2000:
            out.extend(range(a, b + 1))
        elif a > 0:
            out.append(a)
    return sorted(set(out))


def _group_low_res_det(det):
    """Group repeated "96 ppi on PDF 71; 96 ppi on PDF 71" entries inside a low-res check detail (survey 7)."""
    m = re.match(r'^(\d+ figures? below \d+ ppi, likely to look blurry): ([^·]+)(.*)$', det)
    if not m:
        return det
    head, items_s, tail = m.group(1), m.group(2).strip(), m.group(3)
    more = ''
    if '; and ' in items_s:
        items_s, _, rest = items_s.partition('; and ')
        more = '; and ' + rest
    parts = [p.strip() for p in items_s.split(';') if p.strip()]
    counts, order = {}, []
    for p in parts:
        if p not in counts:
            order.append(p)
        counts[p] = counts.get(p, 0) + 1
    grouped = [
        f'{counts[p]} figures at {p}' if counts[p] > 1 and not re.match(r'^\d+ figures? ', p) else p for p in order
    ]
    sep = ' ' if tail.startswith('·') else ''
    return f'{head}: {"; ".join(grouped)}{more}{sep}{tail}'


def _clean_caption_det(det):
    """Group repeated "(caption inside ...)" entries per page and drop raw tag names (survey 2 & 7)."""
    parts = [p.strip() for p in det.split(',') if p.strip()]
    if not parts or not any('(caption inside ' in p for p in parts):
        return det
    counts, order = {}, []
    for p in parts:
        pg_only = re.sub(r'\s*\(caption inside [^)]+\)$', '', p).strip()
        if pg_only not in counts:
            order.append(pg_only)
        counts[pg_only] = counts.get(pg_only, 0) + 1
    return '; '.join(f'{pg}: {counts[pg]} captions' if counts[pg] > 1 else pg for pg in order)


def _cap(s):
    return s[:1].upper() + s[1:]


def _plain_exec(what):
    """Plain-language wording for an executor deferral (rebuilds old and new records cleanly; survey 2 & 5)."""
    s = str(what or '')
    if s == 'CJK mixed with Latin in one run':
        return 'Chinese, Japanese or Korean text mixed with Latin letters in one passage'
    # #227: no such line there, or a line that was found and kept. "hid nothing" without a rule's number (logs before 70c) is a line drawn in a form
    m = re.match(
        r'^(?:(text rule|[Rr]unning head|[Rr]unning foot) )?"(.+?)"( \(rule \d+\))? (matched no text|was not hidden|left visible|hid nothing|could not be hidden) on (.+)$',
        s,
    )
    if m:
        return _cap(
            topics.rh_deferred_what(
                m.group(2),
                'not found'
                if m.group(4) in ('matched no text', 'was not hidden') or m.group(3) and m.group(4) == 'hid nothing'
                else 'left visible',
                m.group(5),
                foot=str(m.group(1)).lower() == 'running foot',
            )
        )
    m = re.match(r'^[Rr]unning heads (were not hidden|could not be hidden) on (.+)$', s)
    if m:
        return _cap(
            topics.rh_deferred_what('', 'not found' if m.group(1) == 'were not hidden' else 'left visible', m.group(2))
        )
    s = re.sub(r'^Lines to check on pages', 'Lines that may be running heads on pages', s)
    s = re.sub(r'^Possible running heads still read aloud: ', 'Text that may be a running head, still read aloud: ', s)
    s = re.sub(r'^(running (?:head|foot) ".*") \(rule \d+\) still read near', r'\1 still read near', s)
    if s.startswith(
        ('Running heads still read aloud on pages', 'Lines that may be running heads')
    ):  # rule 7 ("X", PDF 3–9) on PDF 11 → "X" on PDF 11 (its rule covers PDF 3–9)
        s = plainwhy.rule_words(s)
    s = re.sub(r'^link on a page with no tagged text$', 'Link on a page with no tagged text', s)
    s = re.sub(r'^elements still outside the Document$', "Tags still outside the document's main tag", s)
    s = re.sub(
        r'^(\d+) CJK pages? read by the AI',
        lambda m: f'{m.group(1)} Chinese, Japanese or Korean page{"" if m.group(1) == "1" else "s"} read by the AI',
        s,
    )
    s = re.sub(
        r'^CJK OCR: needs a person \((\d+) pages?\)$',
        r'Chinese, Japanese or Korean pages whose AI reading was not placed (\1)',
        s,
    )
    s = re.sub(r'^/Lang ("[^"]*") on document\b', r'Language tag \1 on the document', s)
    s = re.sub(r'^/Lang ("[^"]*") on \S+\s+', r'Language tag \1 ', s)
    s = s.replace(' is not a language tag', ' is not a valid language tag')
    s = s.replace('more /Lang values that are not language tags', 'more invalid language tags')
    s = s.replace(' (page readings, #119)', '').replace(' (page readings)', '')
    s = s.replace(
        'header cell(s) (TH) whose direction is unclear: give each a Scope or Headers',
        'table header cell(s) whose direction is unclear (row or column)',
    )
    return _cap(plainwhy.tidy(s))


def slug(title):
    """The anchor GitHub and VS Code give a heading: "### 18. WCAG checks" → "18-wcag-checks"."""
    return re.sub(r'\s', '-', re.sub(r'[^\w\- ]', '', title.strip().lower()))


def parse_md(md):
    """The "Automated checks" rows and the numbered "### N. Title" sections of a review.md."""
    rows, secs, in_checks = [], [], False
    for l in md.split('\n'):
        if l.startswith('## '):
            in_checks = l.strip().lower() == '## automated checks'  # Title Case from 2026-11, lower case before
        m = re.match(r'^### (\d+)\. (.+?)\s*$', l)
        if m:
            secs.append({'n': int(m.group(1)), 'title': m.group(2), 'anchor': slug(f'{m.group(1)}. {m.group(2)}')})
        if in_checks and l.startswith('| ') and not l.startswith('| Check |') and not l.startswith('|---'):
            cells = l[2:].rstrip(' |').split(' | ', 2)
            if len(cells) == 3:
                rows.append({'name': cells[0], 'ok': cells[1] == 'OK', 'result': cells[1], 'detail': cells[2]})
    return rows, secs


def pages_text(ps, labels=None):
    """PDF pages for a person: "PDF 149 (printed 140), PDF 152 (printed 143)", or for more than four the count and span."""
    labels = labels or {}
    ps = sorted({int(p) for p in ps or [] if str(p).lstrip('-').isdigit()})

    def one(n):
        lab = str(labels.get(n, labels.get(str(n), '')) or '')
        return f'PDF {n}' + (f' (printed {lab})' if lab and lab != str(n) else '')

    if not ps:
        return NO_PAGE
    if len(ps) <= 4:
        return ', '.join(one(n) for n in ps)
    return f'{len(ps)} pages, {one(ps[0])} to {one(ps[-1])}'


def across_note(ap, labels=None):
    """#227: the grey note under the row for the pages the AI read, about OCR lines that run across columns: how many to compare, on which pages, and
    where the list is. None without such lines, and for an older result. A note only: nothing is counted for it."""
    n = cjkocr.across_counts(
        [
            {'page': x['page'], **cjkocr.across(x)}
            for x in ap.get('page_readings') or []
            if isinstance(x, dict) and x.get('kind') == 'cjk' and isinstance(x.get('page'), int)
        ]
    )
    if not n:
        return None
    on = lambda ps: ', '.join(pages_text([p], labels) for p in ps[:20]) + (
        f' and {len(ps) - 20} more page{"" if len(ps) == 21 else "s"}' if len(ps) > 20 else ''
    )
    return (
        f'OCR lines that run across columns: {n["all"]} entr{"y" if n["all"] == 1 else "ies"} to compare with the page ({on(n["pages"])}). '
        + (
            f'Start with {n["first"]} where the OCR and the AI differ most ({on(n["first_pages"])}). '
            if n['first']
            else ''
        )
        + 'They are listed in the review page\'s "OCR Text" section, under "Lines That Run Across Columns".'
    )


def page_range_text(a, b, labels=None):
    """A continuous page stretch: "PDF 289–333 (printed 279–323)" (same wording as report.py's pgr)."""
    labels = labels or {}
    a, b = int(a), int(b)
    if a == b:
        return pages_text([a], labels)
    la = str(labels.get(a, labels.get(str(a), '')) or '')
    lb = str(labels.get(b, labels.get(str(b), '')) or '')
    pr = (
        (f' (printed {la} to {lb})' if '–' in la + lb else f' (printed {la}–{lb})')
        if la and lb and (la != str(a) or lb != str(b))
        else ''
    )
    return f'PDF {a}–{b}{pr}'


def n_decisions(wo):
    """The entries of a work order, without the page numbers that were hidden automatically: those are neither the AI's nor a person's."""
    n = 0
    for k, v in morenumbers.without_auto(wo or {}).items():
        if k in META or k == 'language_parts' or v in (None, False, {}, []):
            continue
        if isinstance(v, list):
            n += len(v)
        elif isinstance(v, dict):
            n += sum(len(x) if isinstance(x, (list, dict)) else 1 for x in v.values() if x not in (None, False, {}, []))
        else:
            n += 1
    return n


def n_added(rv, wo):
    """The entries of the reviewed work order that the reviewer added (review.json `changes`; the word forms are counted under "Languages"): they
    are no decisions of the AI, so "AI decisions" leaves them out and says how many there are beside it (QA #24)."""

    def n(c):
        w, v = str(c.get('where') or ''), c.get('person')
        if c.get('id'):
            return 1  # one entry of a list
        if '.' in w:
            return len(v) if isinstance(v, (list, dict)) else 1
        return (
            n_decisions({w: v}) if not isinstance(v, dict) or isinstance((wo or {}).get(w), dict) else 1
        )  # a whole part, or one entry told in short

    return sum(n(c) for c in (rv or {}).get('changes') or [] if isinstance(c, dict) and c.get('change') == 'added')


def ai_count(ad):
    return max(0, ad['count'] - (ad.get('added') or 0))


def added_text(ad):
    return f' · {ad["added"]:,} added by the reviewer' if ad.get('added') else ''


COUNT_WORDS = {
    'approved': 'approved',
    'changed': 'changed',
    'rejected': 'rejected',
    'seen': 'seen',
    'accepted_unreviewed': 'accepted without review',
    autoclear.COUNT: 'applied automatically',
    'added': 'added by the reviewer',
}


def counts_text(c, sep=', '):
    """A review's counts in words, the same wording everywhere: "12 approved (4 of them in a group), 70 accepted without review". The choices made in a
    group (`approved_in_group` and the like, review/core.py finish()) are among the count they are named after, so they stand with it."""
    c = c or {}

    def one(k):
        n = c.get(f'{k}_in_group')
        return f'{c[k]:,} {COUNT_WORDS.get(k, k.replace("_", " "))}' + (f' ({n:,} of them in a group)' if n else '')

    return sep.join(one(k) for k, v in c.items() if v and not k.endswith('_in_group'))


def n_forms(wo):
    """The word forms the "Languages" section lists: version 2's forms a person decides (`tag` or `person`, as
    review/core.py build_items and language_line), or version 1's distinct words."""
    lp = (wo or {}).get('language_parts') or {}
    if not isinstance(lp, dict):
        return 0
    if langreq.has_forms(lp):
        return len(langreq.required(lp.get('forms')))
    return len({(p.get('form') or p.get('text')) for p in lp.get('parts') or [] if isinstance(p, dict)})


def forms_text(n):
    return f'{n:,} word form{"" if n == 1 else "s"} under "Languages"'


def from_sections(secs):
    """rows and sections as parse_md gives them, read from record.json `sections` instead of review.md's text."""
    rows, out = [], []
    for s in secs:
        if s.get('n') is not None:
            out.append({'n': s['n'], 'title': s['title'].split('. ', 1)[1], 'anchor': s['anchor']})
        if s.get('key') == 'automated-checks':
            for it in s['items']:
                if it['kind'] != 'row':
                    continue
                cells = it['text'][2:].rstrip(' |').split(' | ', 2)
                if len(cells) == 3:
                    rows.append({'name': cells[0], 'ok': cells[1] == 'OK', 'result': cells[1], 'detail': cells[2]})
    return rows, out


def ocr_line(intake, record, labels=None):
    """(ok, text) of the OCR Text Approval requirement."""
    ocr_pages = with_ocr_text(intake)
    v = (intake.get('review') or {}).get('ocr_text_approved')
    still = ocr_open(
        intake, record, labels
    )  # #227: an AI reading ships only with a person's approval of its exact wording, and one a person chose is held to
    flagged = ocr_layer_flagged(intake)  # an existing OCR layer that step A flagged needs the approval too
    if not (ocr_pages or flagged):  # no OCR text added, and no flagged OCR layer (Patrick, 2026-11-01)
        none = no_text_open(
            intake, record, labels
        )  # B1.1: unless scanned pages were left without text, and one still waits
        return (False, f'Not Completed ({"; ".join(none)})') if none else (True, 'Not Applicable')
    if ocr_not_covered(intake, record):  # #227: a past approval, named as one
        on, off = _on(v)
        ok, txt = False, f'Not Reviewed ({_past(v, ocr_uncovered(intake, record, labels, on))})'
        still = (
            ocr_uncovered(intake, record, labels, off)
            + _pending(draft_state(intake, record), labels)
            + pages_left(intake)
            + no_text_open(intake, record, labels)
        )
    elif isinstance(v, dict) and OP.left(
        intake
    ):  # #227: a verdict counts for the pages it names: the others keep the requirement open
        ok, txt = (
            False,
            left_text(v, OP.left(intake)) + (f'. {replaced_notice(v)["text"]}' if replaced_notice(v) else ''),
        )
        still = (
            ocr_uncovered(intake, record, labels)
            + _pending(draft_state(intake, record), labels)
            + no_text_open(intake, record, labels)
        )
    elif isinstance(v, dict) and v.get('verdict') == SENT:
        ok, txt = (
            False,
            (
                f'Waiting for a Language Reader ({v["to"] + "; " if v.get("to") else ""}'
                f'sent by {v.get("reviewer")} on {D.day(v.get("date"))})'
            ),
        )
    elif isinstance(v, dict):
        ok = v.get('verdict') == 'approved'
        who = f'{v.get("reviewer")} on {D.day(v.get("date"))}'
        if ok and len(OP.parts(v)) > 1:
            who = '; '.join(
                f'{x.get("reviewer")} on {D.day(x.get("date"))} for PDF {OP.span(ps)}'
                for x, ps in OP.together((x, OP.listed(x.get('pages')) or ()) for x in OP.parts(v))
            )
        elif ok and v.get('checked_on'):
            who += f' for every page, checked on PDF {v["checked_on"]}'
        txt = (
            f'{"Approved" if ok else "Not Approved"} ({who}'
            + (f'; {ocr_note_words(v)}' if ocr_note_words(v) else '')
            + ')'
            + (f'. {replaced_notice(v)["text"]}' if replaced_notice(v) else '')
        )
    elif ocr_reset_words((intake.get('review') or {}).get('ocr_text_reset')):  # #215: a correction after the approval
        ok, txt = False, f'Not Reviewed ({ocr_reset_words(intake["review"]["ocr_text_reset"], labels)})'
    else:
        ok, txt = (
            False,
            (
                'Not Reviewed ('
                + '; '.join(
                    x
                    for x in [
                        f'OCR text on {pages_text(ocr_pages, labels)}' if ocr_pages else None,
                        f'the existing OCR layer is {ocr_layer_finding(intake, labels)}' if flagged else None,
                    ]
                    if x
                )
                + ')'
            ),
        )
    waiting, left_out = corrections_waiting(
        intake, record
    )  # #210: a person's corrections the PDF on disk doesn't carry
    more = (
        (
            [
                f'corrections of the OCR text not in this PDF yet: {pages_text(waiting, labels)} (finish a review of this book to attach them)'
            ]
            if waiting
            else []
        )
        + (
            [
                f'corrections of the OCR text that could not be attached: {pages_text(left_out, labels)} '
                "(each page's card on the review page says why, and what to do)"
            ]
            if left_out
            else []
        )
        + still
    )  # #224: saving it again can't help every page
    return ok and not more, '; '.join([txt] + more)


def ocr_line_now(s, record, labels=None):
    """#227: a stored OCR Text Approval line (s: {ok, text}) as it stands now. An older version can have stored "Approved" over text or a reading
    no one approved, or kept a good approval open for a reading it didn't know was approved, or not have said that an approval can't be compared. Worked
    out again only for those, and kept as stored when it says the same, with its printed page numbers. record: as review/ocrcover.py current() gives it."""
    it = record.get('intake') or {}
    rv = it.get('review') or {}
    none = bool(OP.dropped(it))  # B1.1: a line stored before these pages were asked about, or before a decision
    if not (
        isinstance(rv.get('ocr_text_approved'), dict) or rv.get('ocr_text_reset') or 'taken_over' in it or none
    ) or not ocr_review_needed(it):
        return s['ok'], s['text']
    if (
        'taken_over' not in it
        and not (none and (rv.get(OP.DECISIONS) or 'no OCR text' in s['text'] or not s['ok']))
        and not ocr_open(it, record)
        and not ocr_note_words(rv.get('ocr_text_approved'))
        and len(OP.parts(OP.verdict_of(it))) < 2
        and not any(
            x in s['text'] for x in ('AI reading', 'after this approval', 'could not be compared', 'still require')
        )
    ):
        return s['ok'], s['text']
    ok, text = ocr_line(it, record, labels)
    bare = lambda t: re.sub(r' \(printed [^)]*\)', '', t)
    return (s['ok'], s['text']) if ok == s['ok'] and bare(text) == bare(s['text']) else (ok, text)


def finding_now(g, record, labels=None):
    """#227: the parts of a stored glance that hold the "To-Do" line about the OCR text, as ocr_finding() gives it now: a run of an earlier version can have stored
    an approval of some pages as one of every page, with no such line. {} when it stands as stored, and for a verdict that names no page."""
    it = record.get('intake') or {}
    src = f'check:{OCR_ROW}'
    if (
        not isinstance(g.get('issues'), list)
        or not (OP.no_text_words(it) or (OP.waiting(it) if 'taken_over' in it else OP.left(it)))
        or not ocr_review_needed(it)
    ):
        return {}
    text, pages = ocr_finding(it, bool(ocr_not_covered(it, record)))
    old = next(
        (
            x
            for x in g['issues']
            if x.get('src') == src or x.get('kind') == 'ship' and str(x.get('text')).startswith('OCR text')
        ),
        None,
    )
    if old and old['text'] == text and old.get('pages') == pages:
        return {}
    line = {
        it_['key']: it_['id']
        for s in record.get('sections') or []
        for it_ in s['items']
        if it_.get('key') in ('intake:ocr', src) and it_.get('id')
    }
    at = line.get('intake:ocr') or line.get(src)
    x = {
        **(
            old
            or {
                'rank': 1,
                'kind': 'ship',
                'where': {'n': None, 'title': 'Automated Checks', 'anchor': 'automated-checks'},
                'count': 1,
                'find': f'| {OCR_ROW} |',
                'topic': topics.for_check(OCR_ROW),
                'src': src,
                **({'item': at} if at else {}),
            }
        ),
        'text': text,
        'pages': pages,
        'pages_text': pages_text(pages, labels) if pages else '',
    }
    if not old or old.get('note'):
        x['note'] = plainwhy.advised({**x, 'note': None}, True)
    k = (
        g['issues'].index(old)
        if old
        else next((k for k, y in enumerate(g['issues']) if (y.get('rank') or 0) > 1), len(g['issues']))
    )
    level, notes = dict(g.get('page_level') or {}), {p: list(ns) for p, ns in (g.get('page_notes') or {}).items()}
    for p in (old or {}).get('pages') or []:
        notes[str(p)] = [n for n in notes.get(str(p)) or [] if n != old['text']]
    for p in pages:
        level.setdefault(str(p), 'person')
        notes.setdefault(str(p), []).append(text)
    for p in [p for p, ns in notes.items() if not ns]:
        del notes[p]
        level.pop(p, None)
    n = g.get('needs_person') or {}
    more = (
        {}
        if old or not isinstance(n.get('total'), int)
        else {'needs_person': {**n, 'total': n['total'] + 1, 'check_rows': (n.get('check_rows') or 0) + 1}}
    )
    return {
        'issues': g['issues'][:k] + [x] + g['issues'][k + bool(old) :],
        'page_level': level,
        'page_notes': notes,
        **more,
    }


ASKS = 'asks_no_text'  # on an evaluation result: made by a version that asks about scanned pages without text (review/manual.py)
NOT_ASKED = 'no OCR text was kept'  # B1.1: the notice's words, by which a stored line that has it is known


def ready_before(record, rel, cur):
    """B1.1: this exact file shipped, or both its evaluation results are from before scanned pages without text were asked about: such a run keeps its status,
    with a notice. Told by a field that review/manual.py writes on each result since (never by a date), and only for a run whose intake saved no text."""
    from lib import release as REL

    it = record.get('intake') or {}
    if not OP.no_text_words(it) or 'no_text_kept' in (it.get('ocr') or {}):
        return False
    if REL.live_shipment(rel, cur):
        return True
    got = [REL.latest(rel, s, cur) for s in REL.SECTIONS]
    return all(got) and not any(ASKS in c for c in got)


def ocr_line_before(s, record, labels=None):
    """The OCR Text Approval line of such a run: as it is without these pages, and the notice after it."""
    it = record.get('intake') or {}
    ps = OP.undecided(it)
    text = s['text'].split(f'. On PDF {OP.span(ps)}, {NOT_ASKED}')[0]
    r = {**record, 'intake': {**it, 'ocr': {k: v for k, v in it['ocr'].items() if k != 'image_pages_without_text'}}}
    ok, text = (
        ocr_line(r['intake'], r, labels) if 'no OCR text' in text else ocr_line_now({**s, 'text': text}, r, labels)
    )
    return (
        ok,
        f'{text}. On PDF {OP.span(ps)}, {NOT_ASKED}: compare {"the page with its image" if len(ps) == 1 else "the pages with their images"}'
        if ps
        else text,
    )


def with_release(g, record, release=None, cur=None, labels=None):
    """The glance with its release/-derived parts worked out now: the "Accessibility evaluation" line, the status and
    `ready`, and the safety line from the five damage checks (a stored 0.4 glance's sixth check is dropped). The current
    version is the record's document.output_sha256 (the offline dashboards compare with it only; the app compares the file
    on disk too). Fail closed: the base requirements can be satisfied only on a glance of glance/0.4 or 0.5 that has all
    three base lines (a 0.3 glance predates the rules for a flagged OCR layer, a finished-not-applied session and the
    sent-to-a-reader verdict) and the five damage checks, each OK. cur: the current version's hash; the app passes the
    file on disk's (webapp/manualpage.py app_sha), the offline dashboards leave it to the record's output_sha256. The
    status carries `current`, the current version's own status (release.status(); review 16 J1)."""
    from lib import release as REL

    rel = release if release is not None else REL.empty()
    cur = cur or (record.get('document') or {}).get('output_sha256')
    five = [
        untagged_entry(x, record) for x in g.get('safety') or [] if x.get('what') != SAFETY_VERA
    ]  # A4: a stored entry keeps its state
    ship, before = [], ready_before(record, rel, cur)
    for s in g['ship']:
        if s['what'] not in SHIP_BASE:
            continue
        s = dict(s)
        if s['what'] == 'Safety checks':
            s['ok'], s['text'] = safety_line(five)
        if s['what'] == SHIP_LANG:
            s['ok'], s['text'] = language_line(record)  # always from the record as it is now
        if s['what'] == SHIP_OCR:
            was = dict(s)
            s['ok'], s['text'] = (ocr_line_before if before else ocr_line_now)(s, record, labels)
        ship.append(s)
    if (
        before and not REL.live_shipment(rel, cur) and not all(s['ok'] is True for s in ship)
    ):  # it wasn't Ready: these pages are asked about like any run's
        before = False
        for s in ship:
            if s['what'] == SHIP_OCR:
                s['ok'], s['text'] = ocr_line_now(was, record, labels)
    if SHIP_LANG not in [
        s['what'] for s in ship
    ]:  # a glance stored before #118: the line from the record (Not Applicable without tags)
        ok_, txt_ = language_line(record)
        ship.insert(min(3, len(ship)), {'what': SHIP_LANG, 'ok': ok_, 'text': txt_})
    ok, txt = REL.evaluation_line(rel, cur)
    ship.append({'what': SHIP_EVAL, 'ok': ok, 'text': txt})
    nb = len(SHIP_BASE)
    base_ok = (
        g.get('schema') in READY_SCHEMAS
        and [s['what'] for s in ship[:nb]] == list(SHIP_BASE)
        and all(s['ok'] is True for s in ship[:nb])
    )
    st = REL.status(rel, cur, base_ok, rel.get('newer'), (record.get('review') or {}).get('session'))
    p = REL.part(rel, 'pac', cur)
    it = ((p['check'] or {}).get('items') or {}).get('needs_person') or {} if p['state'] != 'earlier version' else {}
    looked = (
        {'result': it.get('result'), 'by': p['check'].get('by'), 'recorded': p['check'].get('recorded')}
        if it.get('result')
        else None
    )
    return dict(
        g,
        **({} if before else finding_now(g, record, labels)),
        ship=ship,
        safety=five,
        safety_ok=safety_line(five)[0],
        ready=st['name'] == REL.READY,
        status=st,
        needs_looked=looked,
    )


def as_earlier(g, rel, sha, current_label):
    """A previous result's glance (its own page): status "Earlier version (… the current version is Session N)", never
    Ready, no newer line (note (c))."""
    from lib import release as REL

    return dict(g, ready=False, status=REL.earlier_status(rel, sha, current_label))


HAN_FIND = 'in Han characters only'  # round 34 (Patrick): "Han characters", not "Chinese characters"
HAN_EXPLAINED = (
    'only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean)'  # its first mention
)


def han_open(han, wo):
    """Review 19 M1: which Han-only runs a person can still decide, and whether the language step ran (its forms are in the
    work order). Ran: the runs whose word form no person decided yet, or that no form holds ("Add a word form" reaches
    them); a run whose form a person decided (left untagged, say) is left out. Not run: None, and the line says so."""
    lp = (wo or {}).get('language_parts') if isinstance((wo or {}).get('language_parts'), dict) else {}
    if not (langreq.has_forms(lp) and lp.get('forms')):
        return None
    forms = lp['forms']
    of = {}
    for pg_, segs_, fi_ in langreq.rows(lp):
        for m_, _a, _b in segs_:
            of.setdefault((pg_, m_), []).append(forms[fi_])
    return [
        h
        for h in han
        if not any(isinstance(f, dict) and f.get('decided') for f in of.get((h.get('page'), h.get('mcid')), []))
    ]


def han_need(n, ran, md=False):
    """Review 19 M1: what the Han-only runs need, as the language step left them. ran: the step ran (the runs counted are
    those no person decided yet), so a person chooses on the review page's "Languages" section; not run: said plainly,
    with no place to go. md: review.md's line (after the bold count), else the "What Needs a Person" item."""
    if not ran:
        return (
            (
                'ha'
                + ('s' if n == 1 else 've')
                + ' no language tag: the language step, which names their language, was not run.'
            )
            if md
            else ('has' if n == 1 else 'have') + ' no language tag (the language step was not run)'
        )
    return (
        (
            ('has' if n == 1 else 'have')
            + ' no language tag: choose Japanese or Chinese for '
            + ('it' if n == 1 else 'them')
            + ' in the review page\'s "Languages" section.'
        )
        if md
        else ('needs' if n == 1 else 'need') + ' Japanese or Chinese, in the review page\'s "Languages" section'
    )


def han_words(n, explain=False):
    """The Han-only runs as a person reads them (review.md's line under "Deferred by the Pipeline" and the "What Needs a
    Person" item): text in Han characters only, which apply.py could not tag Japanese or Chinese itself. explain: the first
    mention, which says what Han characters are (round 34, Patrick): the "What Needs a Person" item and review.md's line
    (the overview may not list the item, so the line explains it too)."""
    return f'{n:,} run{"" if n == 1 else "s"} of text {HAN_EXPLAINED if explain else HAN_FIND}'


def glance(record, md, labels=None, han_pages=None, sections=None, release=None):
    labels = {int(k): v for k, v in (labels or {}).items() if str(k).isdigit()}
    rows, secs = from_sections(sections) if sections is not None else parse_md(md)
    keymap = {}
    for s_ in sections or []:
        for it in s_['items']:
            if it.get('key') and it.get('id') and it['key'] not in keymap:
                keymap[it['key']] = it['id']
    byname = {r['name']: r for r in rows}

    def sec(*words):
        for s in secs:
            if any(w.lower() in s['title'].lower() for w in words):
                return s
        return None

    def where(s):
        return (
            {'n': s['n'], 'title': s['title'], 'anchor': s['anchor']}
            if s
            else {'n': None, 'title': 'Automated Checks', 'anchor': 'automated-checks'}
        )

    wo, ap, ve = record.get('workorder') or {}, record.get('apply') or {}, record.get('verify') or {}
    intake = record.get('intake') or {}
    rv = (record.get('review') or {}).get('workorder')
    vb, va = ((record.get('verapdf') or {}).get(k) for k in ('before', 'after'))

    # ---- ready to ship
    if rv and rv.get('method') == 'page':
        unexpl = [
            x for x in rv.get('gaps') or [] if str(x.get('reason') or '').startswith('hand edit: no reason asked for')
        ]
        why = (
            (
                [f'{(rv.get("counts") or {}).get("accepted_unreviewed"):,} decisions not reviewed']
                if (rv.get('counts') or {}).get('accepted_unreviewed')
                else []
            )
            + ([f'{len(rv["dropped_on_check"])} edits dropped by the check'] if rv.get('dropped_on_check') else [])
            + ([autoclear.unproven_words(rv)] if autoclear.unproven(rv) else [])
            + ([f'{len(unexpl)} gaps left without a reason'] if unexpl else [])
        )
        wo_ok = not why
        auto_ = (
            f' · {autoclear.words(autoclear.count(rv))}' if autoclear.count(rv) else ''
        )  # wave C2: said beside the approval, never as part of it
        wo_txt = (
            f'Approved ({rv.get("reviewer")} on {D.day(rv.get("date"))}{auto_})'
            if wo_ok
            else f'Not Approved ({", ".join(why)}; reviewed by {rv.get("reviewer")} on {D.day(rv.get("date"))})'
        )
    elif rv:
        wo_ok, wo_txt = (
            False,
            f'Not Approved (reviewed by hand edit by {rv.get("reviewer")} on {D.day(rv.get("date"))}, not on the review page)',
        )
    else:
        wo_ok, wo_txt = False, 'Not Approved (applied without a review)'
    pend = (record.get('review') or {}).get('pending') or {}
    if pend.get('status') == 'finished':  # a later review is signed off but not applied: the PDF on disk is older
        wo_ok, wo_txt = False, f'Not Approved (Session {int(pend["session"])} is finished but not applied)'
    ocr_pages = (intake.get('ocr') or {}).get('pages_with_ocr_text') or []
    v = (intake.get('review') or {}).get('ocr_text_approved')
    ocr_ok, ocr_txt = ocr_line(intake, record, labels)

    def ran(x):
        return isinstance(x, dict) and 'not_run' not in x and x.get('rules') is not None

    vrules = {r['id']: r for r in (va or {}).get('rules') or []} if isinstance(va, dict) else {}
    brules = {r['id']: r for r in (vb or {}).get('rules') or []} if isinstance(vb, dict) else {}
    vsame = verarules.comparable(vb, va)  # never two results made with different sets of rules (#227)
    if vsame:  # WCAG rules newly failing or failing more often
        wv = {k: x for k, x in vrules.items() if x.get('scope') == 'wcag'}
        newly = sorted(
            [k for k in wv if k not in brules]
            + [k for k in wv if k in brules and wv[k]['failed'] > brules[k]['failed']]
        )
        vera_safe = {'what': SAFETY_VERA, 'ok': not newly}
    else:
        newly, vera_safe = (
            None,
            {'what': SAFETY_VERA, 'ok': False, 'state': 'not checked', 'detail': verarules.why_not(vb, va)},
        )
    saf = [
        untagged_entry({'what': label, 'ok': byname[name]['ok']}, record, labels)
        for name, label in SAFETY
        if name in byname
    ]  # the five damage checks only
    saf_ok = safety_line(saf)[0]  # the line, the Safety card and summary.html: one rule
    lang_ok, lang_txt = language_line(record)
    ship = [
        {'what': 'Work order approved on the review page', 'ok': wo_ok, 'text': wo_txt},
        {'what': 'OCR text approved', 'ok': ocr_ok, 'text': ocr_txt},
        {'what': 'Safety checks', 'ok': safety_line(saf)[0], 'text': safety_line(saf)[1]},
        {'what': SHIP_LANG, 'ok': lang_ok, 'text': lang_txt},
    ]

    unplaced = [it for s_ in sections or [] for it in s_['items'] if (it.get('key') or '').startswith('lang:refused:')]
    # ---- issues: everything that needs a person, ranked (0 safety, 1 ship conditions, 2 CHECK rows, 3 executor, 4 AI)
    issues = []

    def add(rank, kind, text, pages, s, count=1, find=None, key=None, topic=None, src=None, **more):
        x = {
            'rank': rank,
            'kind': kind,
            'text': text,
            'pages': sorted({int(p) for p in pages or [] if str(p).lstrip('-').isdigit()}),
            'where': where(s),
            'count': count,
            'find': find,
            'topic': topic or topics.OTHER,
        }  # find: the start of its own line (for runs made before `sections`)
        if keymap.get(key):
            x['item'] = keymap[key]  # item: the id of its own line in record.json `sections`
        elif kind in ('check', 'safety', 'ship') and keymap.get(f'check:{rowname}'):
            x['item'] = keymap[f'check:{rowname}']  # else: its checks row
        x['src'] = src or f'check:{rowname}'  # what it was made from (lib/samerows.py)
        x.update({k: v for k, v in more.items() if v is not None})
        issues.append(x)

    wc = ve.get('wcag') or {}
    stc = ve.get('structure') or {}
    rowname = None
    has_doc_root_issue = False
    NEVER_READ = re.compile(
        r'\b(?:it was|they were) not read by the AI'
    )  # no page of the row was: there is no reading to check yet

    def _fail_text_and_pages(name, det, found):
        """Plain failure wording + known pages from verify/apply/sections for a failing Automated Checks row."""
        clean = re.sub(r'[*`]', '', det)
        pgs_ = list(found)
        head = plainwhy.headline(name, clean)  # #227: where the fixed headline would say something else than the detail
        if head and plainwhy.NOT_RUN.fullmatch(clean):
            return head, pgs_
        if name.startswith('Figures: none below '):
            return _group_low_res_det(clean), sorted(
                {p for p in (record.get('low_resolution') or {}).get('pages') or [] if isinstance(p, int)}
            ) or pgs_
        if name == 'No link whose only text is a URL':
            lu = stc.get('links_url_only') or []
            if not pgs_ and lu:
                pgs_ = sorted({x['page'] for x in lu if isinstance(x.get('page'), int)})
            m = re.match(r'^(\d+):\s*(.+?)(?:; \d+ more named by .*)?$', clean)
            if m:
                n_ = int(m.group(1))
                return f'{n_} link{"" if n_ == 1 else "s"} whose only text is a web address ({m.group(2)})', pgs_
            return f'Links whose only text is a web address: {clean}', pgs_
        if name == 'Headings: none empty, very long or repeated in a row (2.4.6)':
            hd_w = wc.get('headings') or {}
            emp, lng, rep = hd_w.get('empty') or [], hd_w.get('long') or [], hd_w.get('repeated') or []
            if not pgs_:
                pgs_ = sorted(
                    {x['page'] for x in (emp + lng + rep) if isinstance(x, dict) and isinstance(x.get('page'), int)}
                )
            parts = []
            if emp:
                parts.append(f'{len(emp)} empty heading{"" if len(emp) == 1 else "s"}')
            if lng:
                parts.append(f'{len(lng)} very long heading{"" if len(lng) == 1 else "s"}')
            if rep:
                ex = ', '.join(
                    f'"{x.get("text", "")[:60]}" ({pages_text([x["page"]], labels) if isinstance(x.get("page"), int) else ""})'.replace(
                        ' ()', ''
                    )
                    for x in rep[:2]
                    if isinstance(x, dict)
                )
                parts.append(
                    f'{len(rep)} heading{"" if len(rep) == 1 else "s"} repeated in a row'
                    + (f': {ex}' if ex else '')
                    + (f' and {len(rep) - 2} more' if len(rep) > 2 else '')
                )
            if parts:
                return '; '.join(parts), pgs_
            return f'{FAIL_LABEL[name]}: {clean}', pgs_
        if name == 'Headings: no skipped levels':
            hd_v = ve.get('headings') or {}
            sk = hd_v.get('skipped_levels') or []
            skp = hd_v.get('skipped_level_pages') or []
            if sk:
                jumps = []
                for idx_, item in enumerate(sk):
                    if isinstance(item, (list, tuple)) and len(item) >= 2:
                        p_ = (
                            item[2]
                            if len(item) >= 3 and isinstance(item[2], int)
                            else (skp[idx_] if idx_ < len(skp) and isinstance(skp[idx_], int) else None)
                        )
                        jumps.append(
                            f'H{item[0]} to H{item[1]}' + (f' on {pages_text([p_], labels)}' if p_ is not None else '')
                        )
                        if p_ is not None:
                            pgs_.append(p_)
                if jumps:
                    return f'Headings skip a level: {", ".join(jumps)}', sorted(set(pgs_))
            return f'Headings skip a level: {clean}', pgs_
        if name == 'Headings: exactly one H1 (the title)' and (
            h1_ := (ve.get('headings') or {}).get('h1_pages')
        ):  # 212b L3
            at_ = sorted({p for p in h1_ if isinstance(p, int)})
            return f'{FAIL_LABEL[name]}: {len(h1_)} are at that level' + (
                f', on {each_page(at_, labels) if len(at_) <= 12 else pages_text(at_, labels)}' if at_ else ''
            ), at_
        if name == 'One Document root':
            rc_ = {k.lstrip('/'): v for k, v in ((ve.get('tree') or {}).get('root_children') or {}).items()}
            extra = {k: v for k, v in rc_.items() if k != 'Document'}
            n_out = sum(extra.values())
            if n_out:
                return (
                    f"Elements outside the document's main container: {n_out:,} element{'' if n_out == 1 else 's'} sitting at the top level",
                    pgs_,
                )
            return f"Elements outside the document's main container: {clean}", pgs_
        if name == 'Fonts: embedded and mapped to Unicode':
            fo_ = ve.get('fonts') or {}  # recorded since #227
            if not pgs_:
                pgs_ = sorted(
                    {
                        p
                        for k_ in ('no_ToUnicode_pages', 'not_embedded_pages')
                        for p in fo_.get(k_) or []
                        if isinstance(p, int)
                    }
                )
            return f'{FAIL_LABEL[name]}: {clean.replace("without ToUnicode", "without a character-to-text map")}', pgs_
        if name.startswith('Figures: no AI alt text on a page scan'):
            if not pgs_:
                pgs_ = sorted(
                    {
                        x['page']
                        for x in ap.get('alt_quotes_page_text') or []
                        if isinstance(x, dict) and isinstance(x.get('page'), int) and not x.get('decision')
                    }
                )  # #227: not one a person kept or approved
            return f'{FAIL_LABEL.get(name, name)}: {clean}', pgs_
        if name.startswith('Text layer agrees with OCR') and re.search(
            r'^only \d+ scanned sample pages? could be compared', clean
        ):  # the pages tried, beside the one in front the sentence names
            tried_ = {
                x['page']
                for x in ((record.get('intake') or {}).get('ocr_layer_test') or {}).get('pages') or []
                if isinstance(x, dict) and isinstance(x.get('page'), int)
            }
            return head or f'{FAIL_LABEL[name]}: {clean}', sorted(tried_ | set(pgs_))
        if head:
            return head, pgs_
        if name == 'Every caption grouped with its figure':
            cng = stc.get('captions_not_grouped') or []
            if not pgs_ and cng:
                pgs_ = sorted({x['page'] for x in cng if isinstance(x.get('page'), int)})
            return f'{FAIL_LABEL[name]}: {_clean_caption_det(clean)}', pgs_
        if name == 'No paragraph holding only figures':
            pf_ = stc.get('paragraphs_holding_only_figures') or []
            if not pgs_ and pf_:
                pgs_ = sorted({x['page'] for x in pf_ if isinstance(x.get('page'), int)})
            return f'{FAIL_LABEL[name]}: {re.sub(r"\b1 figures\b", "1 figure", clean)}', pgs_
        if name == 'CJK text not in the layer (checklist 3.7)':
            return (
                f'{FAIL_LABEL[name]}: {clean.replace("set with KEEP_CJK_PAGES, no name recorded", "kept from the command line, no name recorded")}',
                pgs_,
            )
        if name == 'OCR text added where pages had none (checklist 3.1)':
            clean_ocr = re.sub(r'\((?:skip|force|redo) mode,\s*Tesseract [^,)]+,\s*[^)]+\)', '(machine OCR)', clean)
            if not pgs_:
                pgs_ = list(ocr_pages)
            return f'{FAIL_LABEL[name]}: {clean_ocr}', pgs_
        if name.startswith('CJK page readings:'):
            if not pgs_:
                pgs_ = sorted(
                    {
                        x['page']
                        for x in (ap.get('page_readings') or [])
                        if isinstance(x, dict) and x.get('kind') == 'cjk' and isinstance(x.get('page'), int)
                    }
                )
            if NEVER_READ.search(clean):
                return f'OCR text to check: {clean}', pgs_
            return (
                f'{FAIL_LABEL[name]} ({plainwhy.no_unplaced(clean) if any(str(d.get("what") or "").startswith("Characters of AI readings not placed") for d in ap.get("deferred") or []) else clean})',
                pgs_,
            )
        if name.startswith('Page readings:'):
            if not pgs_:
                pgs_ = sorted(
                    {
                        x['page']
                        for x in (ap.get('page_readings') or [])
                        if isinstance(x, dict) and x.get('kind') != 'cjk' and isinstance(x.get('page'), int)
                    }
                )
            return f'OCR text to check: {clean}' if NEVER_READ.search(clean) else f'{FAIL_LABEL[name]} ({clean})', pgs_
        if name == 'Text outside the visible page area marked as decoration':
            ofp_ = ap.get('offpage') or {}
            if not pgs_:
                pgs_ = sorted(
                    {
                        x['page']
                        for k_ in ('left', 'rejected')
                        for x in (ofp_.get(k_) or [])
                        if isinstance(x, dict) and isinstance(x.get('page'), int)
                    }
                )
            return f'{FAIL_LABEL[name]}: {clean}', pgs_
        if name == 'Alt text: none like a file name or repeated on many figures (1.1.1)':
            ex_ = (wc.get('alt_text') or {}).get('examples') or []
            if not pgs_:
                pgs_ = sorted({x['page'] for x in ex_ if isinstance(x, dict) and isinstance(x.get('page'), int)})
            return f'{FAIL_LABEL[name]}: {clean}', pgs_
        if name == 'Private-use characters (checklist 3.6)':
            if not pgs_:
                pgs_ = sorted(p for p in ((ve.get('private_use_chars') or {}).get('pages') or []) if isinstance(p, int))
            return f'{FAIL_LABEL[name]}: {clean}', pgs_
        if name == 'Characters with no Unicode value (checklist 3.6)':
            if not pgs_:
                pgs_ = sorted(p for p in ((ve.get('no_unicode_chars') or {}).get('pages') or []) if isinstance(p, int))
            return f'{FAIL_LABEL[name]}: {clean}', pgs_
        if name == 'Link text: none like "click here" (2.4.4)':
            if not pgs_:
                pgs_ = sorted(
                    {
                        x['page']
                        for x in (wc.get('links_generic') or [])
                        if isinstance(x, dict) and isinstance(x.get('page'), int)
                    }
                )
            return f'{FAIL_LABEL[name]}: {clean}', pgs_
        if name == 'Tables: every table has header cells (1.3.1)':
            if not pgs_:
                pgs_ = sorted(
                    {
                        x['page']
                        for x in (wc.get('tables_without_header') or [])
                        if isinstance(x, dict) and isinstance(x.get('page'), int)
                    }
                )
            return f'{FAIL_LABEL[name]}: {clean}', pgs_
        if name in APPLIED_ROWS:
            m_only = re.match(
                r'^(?:0 rejected · 0 failed(?: · \d+ dropped by validation)? \(listed under "Decisions (?:not applied|Not Applied)"\) · )?(\d+ language tags? not placed.*)$',
                clean,
            )  # 108r L1: the name as shown, older runs as written
            if m_only and not unplaced:
                return f'Language tags not placed: {m_only.group(1)}', pgs_
            refused = [x for x in (ap.get('rejected') or []) + (ap.get('failed') or []) if isinstance(x, dict)]
            if refused:
                return f'{FAIL_LABEL[name]}: {plainwhy.refused_counts(refused)}', sorted(
                    {x['page'] for x in refused if isinstance(x.get('page'), int)} | set(pgs_)
                )
            clean = re.sub(r' · \d+ language tags? not placed.*$', '', clean) if unplaced else clean
        if name == OCRW_ROW:  # the forms not found have a row of their own under "Deferred by the Pipeline"
            left = [
                c
                for c in clean.split(' · ')[1:]
                if not c.startswith(COUNTED_IN)
                and not any(rc.match(c) and any(ri.match(str(w or '')) for w in left_whats) for rc, ri in OCRW_CAUSES)
            ]
            if left:
                return f'{FAIL_LABEL[name]}: {" · ".join(left)}', pgs_
        if name == 'Title and language set' and auditrows.KEPT in clean and not clean.endswith('language not set'):
            clean = re.sub(r' · [A-Za-z]{2,3}(?:-[A-Za-z0-9]+)*$', '', clean)
            return f'Document title to confirm: {clean}', pgs_
        lbl = FAIL_LABEL.get(name, name)
        return f'{lbl}: {clean}', pgs_

    left_whats = [d.get('what') for d in ap.get('deferred') or [] if d.get('scope') != 'pdfua']
    text_ok = (
        OP.standing(v)
        and not ocr_not_covered(intake, record)
        and (
            ocr_ok
            or bool(pages_left(intake) or no_text_open(intake, record))
            and not (_pending(draft_state(intake, record)) or any(corrections_waiting(intake, record)))
        )
    )  # #227: other pages left don't reopen the rows of the approved ones

    def ocr_work(name, named=()):  # every page such a row is about: a long row's words name only some
        kind = 'cjk' if name.startswith('CJK') else 'haw' if name.startswith('Page readings') else None
        if kind is None:
            return (
                sorted({*named, *ocr_pages})
                if name.startswith('OCR text added')
                else list(range(1, ((record.get('document') or {}).get('pages') or 0) + 1))
            )
        return sorted(
            {
                *named,
                *(
                    x['page']
                    for x in ap.get('page_readings') or []
                    if isinstance(x, dict)
                    and (x.get('kind') == 'cjk') == (kind == 'cjk')
                    and isinstance(x.get('page'), int)
                ),
            }
        )

    for r in rows:
        if r['name'] == HAW_ROW and hawaiian_checked(intake, ocr_work(r['name'], _extract_pages(r['detail']))):
            continue  # the review page's box, for the text it was given for
        if (
            text_ok
            and plainwhy.closed_by(r['name'], v)
            and plainwhy.covers(v, ocr_work(r['name'], _extract_pages(r['detail'])), r['name'])
        ):
            continue  # the approval of the OCR text is that check, for the pages it names
        if not needs_look(r['result'], r['name']) or counted_below(r['name'], r['detail'], left_whats):
            continue
        if r['name'] in APPLIED_ROWS and plainwhy.counted_elsewhere(r['detail'], record, bool(unplaced)):
            continue  # nothing but language tags and dropped decisions, which have rows of their own
        name, det = r['name'], r['detail']
        rowname = name
        found = _extract_pages(det)
        if name == 'One Document root':
            has_doc_root_issue = True
        if name in dict(SAFETY):
            st_ = next((x.get('state') for x in saf if x['what'] == dict(SAFETY)[name]), None)
            ftxt, fpgs = _fail_text_and_pages(name, det, found)
            if st_:  # A4: not met by the input, or not checked: for a person (rank 1, yellow pages), not damage
                add(1, 'check', ftxt, fpgs, None, find=f'| {name} |', key=f'check:{name}', topic=topics.for_check(name))
            else:
                add(
                    0, 'safety', ftxt, fpgs, None, find=f'| {name} |', key=f'check:{name}', topic=topics.for_check(name)
                )
        elif (
            name == 'veraPDF: no rule newly failing or failing more often'
        ):  # a safety issue only when the WCAG-only check fails
            ids_ = set(re.findall(r'\d[\d.]*-\d+', det))
            nolang_ = ids_ & verarules.NO_LANGUAGE and ('all' if ids_ <= verarules.NO_LANGUAGE else 'some')
            det = re.sub(
                r'\((\d[\d.]*-\d+(?:, \d[\d.]*-\d+)*)\)',
                lambda m: '('
                + '; '.join(dict.fromkeys(vera_name(k, vrules.get(k), True) for k in m[1].split(', ')))
                + ')',
                det,
            )  # the rules by name
            # a finding, not a safety check (2026-10-31): first among rank 1 when a WCAG rule regressed or veraPDF did not run
            # on both files; an ordinary check when only PDF/UA-only rules regressed
            if not vera_safe['ok']:
                add(1, 'check', f'veraPDF: {det}', [], sec('veraPDF'), topic=topics.for_check(name))
                issues[-1]['lead'] = 1
            else:
                add(2, 'check', f'veraPDF: {det}', [], sec('veraPDF'), topic=topics.for_check(name))
            if nolang_:
                issues[-1]['no_language'] = nolang_  # lib/plainwhy.py to_do: not the pipeline's faults
        elif name == 'OCR text reviewed by a person':
            ftxt, fpgs = ocr_finding(
                intake, bool(ocr_not_covered(intake, record))
            )  # #227: a past approval reads as none; one that only waits for an attachment is still an approval
            add(
                1,
                'ship',
                ftxt,
                fpgs,
                sec('Intake'),
                find='- OCR text added',
                key='intake:ocr',
                topic=topics.for_check(name),
            )
        elif name in GATE_ROWS:
            ftxt, fpgs = _fail_text_and_pages(name, det, found)
            add(1, 'ship', ftxt, fpgs, sec('Work order reviewed'), topic=topics.for_check(name))
        elif name == 'Tag tree consistent' and ((ve.get('tree') or {}).get('runs_named_twice') or 0) > 0:
            # #168, review 02 item 8: text two tags name, left after the repair, near the top of "What Needs a Person" (never
            # blocking): a screen reader may read it twice or under the wrong heading
            tr = ve.get('tree') or {}
            add(
                1,
                'check',
                f'Text named by two tags ({tr["runs_named_twice"]} run{"s" if tr["runs_named_twice"] != 1 else ""}): '
                'a screen reader may read it twice, or under the wrong heading; a person decides in Acrobat which tag keeps it',
                tr.get('runs_named_twice_pages') or [],
                None,
                find=f'| {name} |',
                key=f'check:{name}',
                topic=topics.for_check(name),
            )
            issues[-1]['lead'] = 2  # after veraPDF's (review 04 M2)
        elif (
            name == 'Language tags hold their words'
        ):  # #118: a tag on other words or under another language (review 06, stage D)
            vl_ = ve.get('language') or {}
            mp_ = [p for p in vl_.get('mismatch_pages') or [] if isinstance(p, int)]
            if not mp_:
                mp_ = [x['page'] for x in vl_.get('mismatch_examples') or [] if isinstance(x.get('page'), int)]
            ftxt, fpgs = _fail_text_and_pages(name, det, mp_)
            add(1, 'check', ftxt, fpgs, sec('Language Tags'), key='check:language', topic=topics.for_check(name))
        elif (
            name in auditrows.NAMES or name in intakerows.NAMES
        ):  # #227: what the audit, and what intake, marked for a person
            rows_, pre_ = (auditrows, 'audit') if name in auditrows.NAMES else (intakerows, 'intake-text')
            slug = {
                it['key'].split(':')[2]: it['key']
                for s_ in sections or []
                for it in s_['items']
                if (it.get('key') or '').startswith(f'{pre_}:{rows_.NAMES.index(name)}:')
            }
            ap_ = sorted(
                {
                    p
                    for s_ in sections or []
                    for it in s_['items']
                    if it.get('key') in slug.values()
                    for p in it.get('pages') or []
                    if isinstance(p, int)
                }
            )
            add(
                2,
                'check',
                _fail_text_and_pages(name, det, ap_)[0],
                ap_,
                sec(rows_.SECTION),
                key=next(iter(slug.values()), None),
                topic=topics.for_check(name),
                note=plainwhy.hidden_lines((intake.get('hidden_lines') or {}).get('to_check') or {}) or None
                if name == auditrows.HIDDEN
                else None,
            )
        elif name == 'OCR words sent for a reading were read':  # #227
            rp_ = sorted(
                {
                    p
                    for s_ in sections or []
                    for it in s_['items']
                    if (it.get('key') or '').startswith('lang:no-reading:')
                    for p in it.get('pages') or []
                    if isinstance(p, int)
                }
            )
            add(
                1,
                'check',
                _fail_text_and_pages(name, det, rp_)[0],
                rp_,
                sec('Language Tags'),
                find='**OCR words with no reading',
                key='check:no-reading',
                topic=topics.for_check(name),
            )
        elif name == "Language codes agree with the AI's explanations":  # #227
            cp_ = sorted(
                {
                    p
                    for s_ in sections or []
                    for it in s_['items']
                    if (it.get('key') or '').startswith('lang:code:')
                    for p in it.get('pages') or []
                    if isinstance(p, int)
                }
            )
            add(
                1,
                'check',
                _fail_text_and_pages(name, det, cp_)[0],
                cp_,
                sec('Language Tags'),
                find='**Check the language of',
                key='check:language-codes',
                topic=topics.for_check(name),
            )
        elif name.startswith('veraPDF WCAG'):
            wr = [
                x
                for x in vrules.values()
                if x.get('scope') == 'wcag' and not (x['id'] == '7.4.4-3' and '7.4.4-2' in vrules)
            ]  # numbered and unnumbered headings: one fault, on the pages of the unnumbered ones
            for x in wr or [None]:
                if x is None:
                    add(2, 'check', f'veraPDF: {det}', [], sec('veraPDF'), topic=topics.for_check(name))
                    continue
                tail = f' ({verarules.many(x)}{", " + verarules.in_original(x, brules, verarules.given(record)) if vsame else ""})'  # #224: the rule's number is in "Details" (its line in the veraPDF section)
                add(
                    2,
                    'check',
                    (SHORT.get(x['id']) or WCAG_NAMES.get(x['id']) or x.get('description') or x['id']) + tail,
                    x.get('pages') or [],
                    sec('veraPDF'),
                    find=f' {x["id"]}',
                    key=f'vera:{x["id"]}',
                    topic=topics.for_vera(x['id']),
                    src=f'vera:{x["id"]}',
                    failed=x['failed'],
                    all_shown=x['failed'] <= (n_ := x.get('shown') or VERA_SHOWN),
                    note=None
                    if x['failed'] <= n_
                    else 'veraPDF listed none of these places, so no page is named here.'
                    if x.get('shown') == 0
                    else f'The pages named hold the first {n_} of the {x["failed"]:,} places. Others can stand on other pages.',
                )
                if x['id'] not in SHORT:
                    issues[-1]['text_md'] = (x.get('description') or x['id'])[:70] + tail  # review.md's short form
        elif name.startswith('Reading order: no section'):
            fl = [x for x in (wc.get('section_order') or {}).get('flagged') or [] if x.get('new')]
            add(
                2,
                'check',
                f'Sections read away from their printed place by the pipeline ({len(fl)})',
                [x['page'] for x in fl],
                sec('WCAG checks veraPDF'),
                find='- 1.3.2 ',
                key='wcag:1.3.2-sections',
                topic=topics.for_check(name),
            )
        elif name.startswith('Reading order: no page in columns'):  # #227
            fl = (wc.get('reading_order') or {}).get('read_across') or []
            add(
                2,
                'check',
                f'Text read across the columns ({len(fl)} page{"" if len(fl) == 1 else "s"})'
                if fl
                else 'Text read across the columns: not checked',
                [x['page'] for x in fl],
                sec('WCAG checks veraPDF'),
                find='read across the columns',
                key='wcag:1.3.2-across',
                topic=topics.for_check(name),
            )
        elif name.startswith('Reading order'):
            fl = (wc.get('reading_order') or {}).get('flagged') or []
            add(
                2,
                'check',
                f'Reading order jumps back up a column ({sum(x.get("jumps_up") or 0 for x in fl)} jumps)',
                [x['page'] for x in fl],
                sec('WCAG checks veraPDF'),
                find='- 1.3.2 ',
                key='wcag:1.3.2',
                topic=topics.for_check(name),
            )
        elif name == contrast.ROW:  # #226: one item per book, with the first page ranges; the section lists the rest
            con = contrast.of(record)
            st = contrast.state(con) if con else 'not_run'
            add(
                2,
                'check',
                contrast.item_text(con),
                contrast.unclear_pages(con) if st != 'not_run' else [],
                sec(contrast.SECTION) if st != 'not_run' else None,
                find='- ' if st != 'not_run' else f'| {name} |',
                key={
                    'below_limit': 'contrast:below',
                    'cant_tell': 'contrast:unclear' if (con or {}).get('cant_tell') else 'contrast:error',
                }.get(st, f'check:{name}'),
                topic=topics.for_check(name),
            )
            if st != 'not_run':  # the strip marks only pages with something to decide, not every page below the limit
                near = contrast.pages_of(con['below_limit']) or contrast.unclear_pages(con)
                bad = set(contrast.error_pages(con))
                issues[-1]['pages_text'] = contrast.short_ranges(
                    near, lambda ps: ', '.join(page_range_text(a, b, labels) for a, b in contrast.runs_in(ps))
                )
                issues[-1]['notes'] = {
                    p: 'Text contrast could not be checked' if p in bad else 'Text contrast is unclear'
                    for p in issues[-1]['pages']
                }
        elif name.startswith('Figures: none with empty'):
            if '7.3-1' in vrules:
                continue  # deduped into veraPDF 7.3-1 above (not counted twice: survey 4)
            m = re.search(r'(\d+) placeholder', det)
            k = int(m.group(1)) if m else None
            add(
                2,
                'check',
                f'{k if k is not None else "Some"} figures without alt text, or with placeholder alt',
                (vrules.get('7.3-1') or {}).get('pages') or [],
                sec('veraPDF') if '7.3-1' in vrules else sec('Alt text'),
                topic=topics.for_check(name),
            )
        else:
            s = (
                sec('Fonts')
                if name.startswith(('Fonts', 'Characters with no Unicode', 'Private-use'))
                else sec('Headings')
                if name.startswith('Headings: no skipped') or name.startswith('Headings: exactly')
                else sec('WCAG checks veraPDF')
                if re.search(r'\((1\.1\.1|1\.3\.1|2\.4\.\d)\)$', name)
                else (sec('Decisions not applied') or sec('Language Tags'))
                if name in APPLIED_ROWS
                else sec('AI alt text that quotes')
                if name.startswith('Figures: no AI alt text')  # 102c: the To-Do links to its section
                else sec('OCR words' if name.startswith('OCR words') else 'Marks for broken words')
                if name.startswith(('OCR words', 'Soft hyphens'))
                else sec('Intake')
                if name.startswith(
                    (
                        'Text layer',
                        'Words separated',
                        'OCR text added',
                        'Auto-tagging',
                        'Existing OCR layer',
                        'One printed page',
                    )
                )
                else sec('Text outside')
                if name.startswith('Text outside')
                else sec('Empty tags')
                if 'empty tag' in name.lower()
                else sec('Structure left', 'Captions')
                if 'caption' in name.lower()
                else sec('Links')
                if 'link' in name.lower()
                else None
            )
            hint = (
                (
                    '- **No ToUnicode map**'
                    if re.search(r'[1-9]\d* without (?:ToUnicode|a character-to-text map)', det)
                    else '- **Not embedded**'
                )
                if name == 'Fonts: embedded and mapped to Unicode'
                else None
            )
            ftxt, fpgs = _fail_text_and_pages(name, det, found)
            add(
                2,
                'check',
                ftxt,
                fpgs,
                s,
                find=hint if s else f'| {name} |',
                key=(
                    {'- **No ToUnicode map**': 'fonts:no_tounicode', '- **Not embedded**': 'fonts:not_embedded'}.get(
                        hint
                    )
                    if hint
                    else f'wcag:{wsc.group(1)}'
                    if (wsc := re.search(r'\((1\.1\.1|1\.3\.1|2\.4\.\d)\)$', name))
                    else 'intake:ocr'
                    if name.startswith('OCR text added')
                    else f'check:{name}'
                ),
                topic=topics.for_check(name),
            )
            if name.startswith('CJK page readings:') and (note := across_note(ap, labels)):
                issues[-1]['note'] = note
            if (
                name.startswith('Figures: none below ')
                and not record.get('low_resolution')
                and (m := re.search(r'; and (\d+) more\b', det))
                and fpgs
            ):  # an older result names the pages of its first figures only
                issues[-1]['more_places'] = (
                    f'{m[1]} more figure{"" if m[1] == "1" else "s"} on {pages_text(fpgs[-1:], labels)} or later'
                )
    han_n = (
        ap.get('han_only_open')
        if 'han_only_open' in ap and ap['han_only_open'] is not None
        else ap.get('han_only_runs')
    ) or 0  # review 19 M1: still open
    han_ran = 'han_only_open' not in ap or ap.get('han_only_open') is not None  # a record before it: as before
    groups = {}
    for d in ap.get('deferred') or []:
        w_ = d.get('what') or 'not described'
        if w_ == 'Han-only runs (ja vs zh)' or d.get('scope') == 'pdfua':
            continue  # WCAG only: a PDF/UA-only deferral is not counted
        if w_ == 'elements still outside the Document' and has_doc_root_issue:
            continue  # survey 6: already listed under One Document root
        dps = [p for p in (d.get('pages') or []) if isinstance(p, int)]
        if isinstance(d.get('page'), int):
            dps.append(d['page'])
        if not dps:
            dps = _extract_pages(w_)
        g_ = groups.setdefault(w_, {'n': 0, 'pages': [], 'why': []})
        if d.get('why') and d['why'] not in g_['why']:
            g_['why'].append(d['why'])
        g_['n'] += 1
        g_['pages'].extend(dps)
    s_ex = sec(LEFT_TITLE, *OLD_TITLES)
    if han_n:
        hp = han_pages or []
        add(
            3,
            'executor',
            f'{han_words(han_n, explain=True)} {han_need(han_n, han_ran)}',
            hp,
            s_ex,
            han_n,
            find=HAN_FIND,
            key='exec:han',
            topic=topics.for_exec('Han-only runs (ja vs zh)'),
            src='exec:han',
        )  # round 18 (Patrick): the spreadsheet is gone; the review page is where they are decided
    for what, info in groups.items():
        read_ = re.match(r'^(?:\d+ (CJK )?pages? read by the AI|(CJK) OCR: needs a person)', what)
        if read_ and not (read_[1] or read_[2]) and hawaiian_checked(intake, sorted(set(info['pages']))):
            continue
        if (
            text_ok
            and read_
            and (read_[1] or read_[2] or plainwhy.closed_by(HAW_ROW, v))
            and plainwhy.covers(v, sorted(set(info['pages'])), '' if read_[1] or read_[2] else HAW_ROW)
        ):
            continue
        cnt_ = info['n']
        real = sorted(set(info['pages']))
        pw = _plain_exec(what)
        txt = (
            f'{cnt_} caption{"" if cnt_ == 1 else "s"} not grouped: several figures on the page'
            if what == 'caption'
            else (pw if cnt_ == 1 else f'{pw} ({cnt_})')
        )
        add(
            3,
            'executor',
            txt,
            real,
            s_ex,
            cnt_,
            find='- caption (' if what == 'caption' else f'- {what}',
            key=f'exec:{what}',
            topic=topics.for_exec(what),
            src=f'exec:{what}',
            note=plainwhy.whys(what, info['why'], len(real)) or None,
        )
    d_ai = wo.get('deferrals') or []
    s_ai = sec('Deferred by the AI')
    log_ = ap if ap.get('rows_answer') else None  # 212b L4: as its report said it
    page_said = structrows.page_notes(
        ve.get('structure_rules'), d_ai, labels, log_
    )  # #227: the sentence report.py writes after the AI's
    done, answered = (
        structrows.answered(ve.get('structure_rules'), d_ai, log_),
        [],
    )  # answered in full by the pipeline since: listed, not counted
    for i_, d in enumerate(d_ai):
        t = re.sub(r'\*\*', '', str(d.get('what') or 'not described')).strip()  # in full: the AI's sentence as written
        ps_ = [p for p in d.get('pages') or [] if isinstance(p, int) and not isinstance(p, bool)]
        pr_ = d.get('page_range')
        valid_pr = (
            isinstance(pr_, list)
            and len(pr_) == 2
            and all(isinstance(p, int) and not isinstance(p, bool) and p > 0 for p in pr_)
            and pr_[0] <= pr_[1]
        )
        all_ps = sorted(set(ps_) | (set(range(pr_[0], pr_[1] + 1)) if valid_pr and pr_[1] - pr_[0] <= 2000 else set()))
        add(
            4,
            'ai',
            t,
            all_ps,
            s_ai,
            find='- ' + t[:60],
            key=f'{"answered" if i_ in done else "ai"}:{i_}',
            topic=topics.ai_topic(d.get('topic')),
            src=f'ai:{i_}',
        )
        if i_ in page_said:
            issues[-1]['note'] = page_said[i_]
        if valid_pr:
            issues[-1]['page_range'] = [pr_[0], pr_[1]]
            extra = sorted({p for p in ps_ if not (pr_[0] <= p <= pr_[1])})
            if extra:
                issues[-1]['extra_pages'] = extra
        if i_ in done:
            answered.append(issues.pop())
    # #223 (Patrick): a word form the executor could not tag needs a person, one per place review.md lists (its own line
    # under "Not placed by the executor", keyed lang:refused:…): the count and the page's dots are the same lines. Listed
    # under "Language Tags", never in `issues`; a run whose sections carry no such keys counts none
    if unplaced:
        n_ = len(unplaced)
        all_ = next(
            (
                int(m.group(1).replace(',', ''))
                for r in rows
                if r['name'] in APPLIED_ROWS
                if (m := re.search(r'(\d[\d,]*) language tags? not placed', r['detail']))
            ),
            n_,
        )
        issues.append(
            {
                'rank': 3,
                'kind': 'executor',
                'text': f'{all_:,} language tag{"" if all_ == 1 else "s"} not placed'
                + (f' ({n_} of them {"is" if n_ == 1 else "are"} listed)' if all_ > n_ else ''),
                'n': n_,
                'pages': sorted({p for it in unplaced for p in it.get('pages') or [] if isinstance(p, int)}),
                'where': where(sec('Language Tags')),
                'count': n_,
                'find': None,
                'topic': 'Languages',
                'item': unplaced[0].get('id'),
                'src': 'lang:unplaced',
                'note': 'The words were not found where the language belongs, or stand in one piece of text with others. Set the language of these words in the PDF.',
            }
        )
    # the check "no section moved away … by this run" counts only this run's, so these too have no other row
    own_ = [x for x in (wc.get('section_order') or {}).get('flagged') or [] if isinstance(x, dict) and not x.get('new')]
    if own_:
        k_ = 'wcag:1.3.2-sections-' + (
            'original' if any(x.get('state', 'original') == 'original' for x in own_) else 'moved'
        )
        add(
            2,
            'check',
            f'Sections read away from their printed place already in the original ({len(own_)})',
            [x.get('page') for x in own_],
            sec('WCAG checks veraPDF'),
            find='- 1.3.2 ',
            key=k_,
            topic='Reading Order',
            src='wcag:1.3.2-sections-own',
            note="The pipeline did not put these out of place. Move each to its printed place in the PDF's tags, or confirm that it reads well where it is.",
        )
    late_ = [
        x
        for x in (wc.get('section_order') or {}).get('late') or []
        if isinstance(x, dict) and isinstance(x.get('page'), int)
    ]
    if late_:  # no check fails for these, so no other row names them
        nf_ = sum(1 for x in late_ if x.get('figure'))
        far_ = collections.defaultdict(list)
        for x in late_:
            far_[x.get('after')].append(x['page'])
        add(
            2,
            'check',
            f'Text or figures read far after their printed page ({len(late_)} place{"" if len(late_) == 1 else "s"}'
            + (f', {nf_} with figures' if nf_ else '')
            + ')',
            [x['page'] for x in late_],
            sec('WCAG checks veraPDF'),
            find='- 1.3.2 ',
            key='wcag:1.3.2-late',
            topic='Reading Order',
            src='wcag:1.3.2-late',
            note=plainwhy.late(far_, lambda p: pages_text([p], labels)),
        )
    ch_ = (
        ap.get('contents_heads') or {}
    )  # #227: headings that no AI decision and no check names. A decided one is no longer in these lists
    for step_, made_, left_, title_ in (
        ('missed_h1', ap.get('missed_h1') or [], [], 'Second top-level headings given a level'),
        ('contents_heads', ch_.get('made') or [], ch_.get('level') or [], 'Headings added from the contents page'),
    ):
        if not (made_ or left_):
            continue
        t_, note_ = plainwhy.rule_heads(step_, len(made_), len(left_))
        add(
            2,
            'check',
            t_,
            [x.get('page') for x in (*made_, *left_)],
            sec(title_),
            key=f'rule:{step_}',
            topic='Headings and Contents',
            src=f'rule:{step_}',
            note=note_,
        )
    drops = collections.defaultdict(list)
    for d in record.get('validation_dropped') or []:
        if isinstance(d, dict):
            drops[str(d.get('where') or '').split('[')[0]].append(d)
    built_ = {x.get('page') for x in (ap.get('contents') or {}).get('built') or [] if isinstance(x, dict)}
    for w_, ds in drops.items():
        ds = [
            d for d in ds if not (w_ == 'toc' and plainwhy.item_pages(d) and set(plainwhy.item_pages(d)) <= built_)
        ]  # the contents page was built since
        if not ds:
            continue
        one, many, act = plainwhy.dropped(w_)
        names_ = [
            topics.staff_label(d['item']['label']) or str(d['item']['label'])
            for d in ds
            if isinstance(d.get('item'), dict) and d['item'].get('label')
        ]
        rs = list(
            dict.fromkeys(
                plainwhy.refused(
                    d.get('why'),
                    set(plainwhy.item_pages(d)) & {x['page'] for x in late_} if w_ == 'move_section' else None,
                    d.get('item') if d.get('item') is not None else d.get('pages'),
                    (record.get('document') or {}).get('pages'),
                )
                for d in ds
            )
        )
        issues.append(
            {
                'rank': 3,
                'kind': 'executor',
                'text': (one if len(ds) == 1 else many.format(n=len(ds)))
                + (': ' + '; '.join(f'"{x}"' for x in dict.fromkeys(names_)) if names_ else ''),
                'pages': sorted({p for d in ds for p in plainwhy.item_pages(d)}),
                'where': where(None),
                'count': len(ds),
                'find': None,
                'topic': plainwhy.TOPIC.get(w_, topics.OTHER),
                'src': f'dropped:{w_}',
                'whys': [str(d.get('why') or '') for d in ds],
                'note': ' '.join(x for x in (plainwhy.left_out(w_, ds), f'The reason: {"; ".join(rs)}.', act) if x),
            }
        )
    for x in issues:
        if x['kind'] != 'ai':
            x['text'] = plainwhy.tidy(x['text'])
    issues, joined = samerows.join(issues, lambda ps: pages_text(ps, labels), ap)
    for x in issues:
        if n_ := plainwhy.advised(x, ocr_review_needed(intake), han_ran):
            x['note'] = n_
    issues.sort(
        key=lambda x: (x['rank'], x.pop('lead', 9))
    )  # stable: the veraPDF finding first among rank 1 (H7), text named twice second
    for x in issues + answered:
        if x.get('page_range'):
            a_, b_ = x['page_range']
            pts_ = [page_range_text(a_, b_, labels)]
            if x.get('extra_pages'):
                pts_.append(pages_text(x['extra_pages'], labels))
            x['pages_text'] = '; '.join(pts_)
        elif 'pages_text' not in x:
            x['pages_text'] = (pages_text(x['pages'], labels) if x['pages'] else '') + (
                f', and {x["more_places"]}' if x.get('more_places') else ''
            )

    # ---- the other headline numbers
    fixed = {}
    for k, c in (ap.get('applied') or {}).items():
        for pre, label in EXECUTOR:
            if k.startswith(pre):
                if pre == 'font map:':
                    m = re.match(r'font map: (\d+)', k)
                    c = int(m.group(1)) if m else c
                fixed[label] = fixed.get(label, 0) + (c if isinstance(c, int) else 1)
                break
    if (ap.get('offpage') or {}).get('artifacted'):
        fixed['characters outside the page marked as decoration'] = sum(
            a.get('chars') or 0 for a in ap['offpage']['artifacted']
        )
    vg = {'ran_before': ran(vb) and (vsame or not ran(va)), 'ran_after': ran(va)}
    if ran(vb) and ran(va) and not vsame:
        vg['not_compared'] = verarules.why_not(vb, va)  # its counts would read as a comparison
    if vg['ran_before']:
        vg.update(before_rules=vb['totals']['wcag_failed_rules'], before_checks=vb['totals']['wcag_failed_checks'])
    if ran(va):
        vg.update(
            after_rules=va['totals']['wcag_failed_rules'],
            after_checks=va['totals']['wcag_failed_checks'],
            rules_not_run=len(verarules.not_run(va)),
        )
    if vsame:
        vg['newly_failing'] = newly  # WCAG only
        who = {}
        for when, rs in (('before', brules), ('after', vrules)):
            for x in rs.values():
                if x.get('scope') != 'wcag':
                    continue
                w = {'executor': 'the pipeline', 'model': 'the AI', 'person': 'a person'}.get(
                    x.get('who'), x.get('who') or 'not classified'
                )
                who.setdefault(w, {'before': 0, 'after': 0})[when] += 1
        vg['by_who'] = who
    if not ran(va):
        vg['not_run'] = (va or {}).get('not_run') if isinstance(va, dict) else 'not recorded'
    page_level, page_notes = {}, {}
    bad_pages = set((ve.get('pixel_pages_differing') or []) + (ve.get('text_pages_changed') or []))
    for p in bad_pages:
        page_level[p] = 'safety'
        page_notes.setdefault(p, []).append('page changed by this run (safety check)')
    for x in issues:
        notes = x.pop('notes', {})  # what the strip says about a page, when the item's own words are not true of it
        for p in x['pages']:
            page_level.setdefault(p, 'safety' if x['rank'] == 0 else 'person')
            page_notes.setdefault(p, []).append(notes.get(p, x['text']))
    reviewed = None
    if rv:
        reviewed = {
            'reviewer': rv.get('reviewer'),
            'date': rv.get('date'),
            'method': rv.get('method'),
            'changed': len(rv.get('changes') or []),
            **({'session': record['review']['session']} if (record.get('review') or {}).get('session') else {}),
        }
    # #223 (survey 4): count needs_person directly from the listed findings + unplaced language forms,
    # so review.md, summary.html and review.html always agree.
    # A finding from two sources (lib/samerows.py) counts under each, and once in the total.
    froms = [({k if k in ('ai', 'executor') else 'check' for k in samerows.sources(x)}, x.get('n', 1)) for x in issues]
    n_ai_iss, n_exec_iss, n_chk_iss = (sum(n for s, n in froms if k in s) for k in ('ai', 'executor', 'check'))
    n_several = sum(n for s, n in froms if len(s) > 1)
    return with_release(
        {
            'schema': SCHEMA,
            'ready': None,
            'ship': ship,
            'safety': saf,
            'safety_ok': saf_ok,
            'needs_person': {
                'total': sum(x.get('n', 1) for x in issues),
                'ai_deferrals': n_ai_iss,
                'executor_deferrals': n_exec_iss,
                'check_rows': n_chk_iss,
                **({'language_unplaced': len(unplaced)} if unplaced else {}),
                **({'several_sources': n_several} if n_several else {}),
            },
            'ai_decisions': {
                'count': n_decisions(wo),
                'reviewed': reviewed,
                **({'word_forms': n_forms(wo)} if n_forms(wo) else {}),
                **(
                    {'added': added_}
                    if (added_ := 0 if (record.get('run') or {}).get('no_model') else n_added(rv, wo))
                    else {}
                ),  # not the AI's
                **({'no_model': True} if (record.get('run') or {}).get('no_model') else {}),
            },  # a PDF edited by hand: no AI call
            'fixed_automatically': [{'what': k, 'count': c} for k, c in fixed.items()],
            'verapdf': vg,
            'issues': issues,
            **({'answered': answered} if answered else {}),
            **(
                {
                    'joined': [
                        {'text': d['text'], 'into': k['text'], 'src': d['src'], 'into_src': k['src']} for k, d in joined
                    ]
                }
                if joined
                else {}
            ),
            'sections': secs,
            'checks': rows,
            'pages': (record.get('document') or {}).get('pages'),
            'page_level': {str(k): v for k, v in sorted(page_level.items())},
            'page_notes': {str(k): v for k, v in sorted(page_notes.items())},
        },
        record,
        release,
    )


def _n(x):
    return f'{x:,}'


def needs_looked_text(g):
    """What the evaluation said about "What Needs a Person", for the Overview and the card, or None: considered during the
    evaluation (a Pass on this version's PAC 2026 result; the card's words, Patrick, 2026-11-01; was "looked at") or marked
    Fail; nothing for Not Applicable or no result (decided 2026-10-31)."""
    lk = g.get('needs_looked') or {}
    if not g['needs_person']['total'] or lk.get('result') not in ('pass', 'fail'):
        return None
    return (
        f'{"considered during" if lk["result"] == "pass" else "marked Fail in"} the evaluation '
        f'({lk.get("by") or "name not recorded"}, {D.day(lk.get("recorded"))})'
    )


def answered_text(g):
    """ "1 more deferred by the AI and since answered by the pipeline, not counted", or None (#227)."""
    k = len(g.get('answered') or [])
    return f'{k} more deferred by the AI and since answered by the pipeline, not counted' if k else None


def glance_md(g, html_name='review.html', top=5):
    """The "## Overview" block (a list of lines) for review.md (called "At a glance" before 2026-10-21)."""
    st = g.get('status') or {}  # above "**Ready to ship?**", never between it and its "- " lines (webapp/runs.py)
    L = ['## Overview', '', f'[Open the dashboard]({html_name})', '']
    if st:
        L += [f'**Status:** {st["text"]}' + (f' · {st["newer"]}' if st.get('newer') else ''), '']
    L.append('**Ready to ship?**')  # the status line above carries the answer (2026-10-31)
    L += [f'- {"✓ " if s["ok"] is True else ""}{ship_name(s)}: {s["text"]}' for s in g['ship']] + ['']
    if g['safety']:
        # #223 A4: the input's own untagged content is "NOT MET" and a check this run could not make "NOT CHECKED", as on
        # the report page's fold; "FAILED ✘" only for a check that failed
        mark = (
            lambda x: 'OK ✔'
            if x['ok']
            else {'input': 'NOT MET', 'not checked': 'NOT CHECKED'}.get(x.get('state'), 'FAILED ✘')
        )
        L.append('**Safety checks:** ' + ' · '.join(f'{mark(x)} {x["what"]}' for x in g['safety']) + '  ')
    np_ = g['needs_person']
    L.append(
        f'**Needs a person:** {np_["total"]} ({np_["ai_deferrals"]} deferred by the AI · {np_["executor_deferrals"]} deferred by the pipeline'
        + (
            f', including {np_["language_unplaced"]} language tag{"" if np_["language_unplaced"] == 1 else "s"} not placed'
            if np_.get('language_unplaced')
            else ''
        )
        + f' · {np_["check_rows"]} CHECK row{"" if np_["check_rows"] == 1 else "s"})'
        + (f' · {t_}' if (t_ := samerows.several_text(np_.get('several_sources'))) else '')
        + (
            f' · {len(g["joined"])} more say{"s" if len(g["joined"]) == 1 else ""} the same as one counted here'
            if g.get('joined')
            else ''
        )
        + (f' · {answered_text(g)}' if answered_text(g) else '')
        + (f' · {needs_looked_text(g)}' if needs_looked_text(g) else '')
        + '  '
    )
    ad = g['ai_decisions']
    r = ad.get('reviewed')
    L.append(
        f'**{"Decisions (no AI call)" if ad.get("no_model") else "AI decisions"}:** {_n(ai_count(ad))} in the work order{added_text(ad)}'
        + (f' · {forms_text(ad["word_forms"])}' if ad.get('word_forms') else '')
        + ', '
        + (
            f'approved by {r["reviewer"]} on {D.day(r["date"])} ({r["changed"]} changed)'
            if r and g['ship'][0]['ok']
            else f'reviewed by {r["reviewer"]} on {D.day(r["date"])} ({r["changed"]} changed), not signed off (see "Ready to ship?")'
            if r
            else 'applied without review by a person'
        )
        + '  '
    )
    if g['fixed_automatically']:
        L.append(
            '**Fixed automatically (no AI):** '
            + ' · '.join(
                f'{x["what"]} {_n(x["count"])}' for x in sorted(g['fixed_automatically'], key=lambda x: -x['count'])
            )
            + '  '
        )
    vg = g['verapdf']
    if vg.get('ran_after'):

        def rc(r, c):
            return f'{r} WCAG rule{"" if r == 1 else "s"} failing'

        L.append(
            '**veraPDF (WCAG 2.2 machine checks):** '
            + (
                f'{rc(vg["before_rules"], 0)} before ({_n(vg["before_checks"])} place{"" if vg["before_checks"] == 1 else "s"}) → '
                if vg.get('ran_before')
                else 'original checked with a different set of rules → '
                if vg.get('not_compared')
                else 'not run on the original → '
            )
            + f'{vg["after_rules"]} after ({_n(vg["after_checks"])} place{"" if vg["after_checks"] == 1 else "s"})'
            + (f' · {len(vg["newly_failing"])} newly failing' if 'newly_failing' in vg else '')
            + (f' · {vg["rules_not_run"]} rules not checked' if vg.get('rules_not_run') else '')
        )
    else:
        L.append(f'**veraPDF (WCAG 2.2 machine checks):** {vg.get("not_run") or "not run"}')
    L += ['', 'Automated checks are evidence, not sign-off.', '']
    iss = g['issues']
    if iss:
        L += ['| Top issues | Pages | Where |', '|---|---|---|']
        for x in iss[:top]:
            w = x['where']
            ref = f'[§{w["n"]}](#{w["anchor"]})' if w['n'] else f'[{w["title"]}](#{w["anchor"]})'
            t = x.get('text_md') or (
                x['text'] if x['kind'] != 'ai' or len(x['text']) <= 110 else x['text'][:108].rstrip() + '…'
            )  # review.md keeps its short form
            L.append(
                f'| {t.replace("|", "/")} | {x["pages_text"] or "see " + ("§" + str(w["n"]) if w["n"] else w["title"])} | {ref} |'
            )
        if len(iss) > top:
            rest = iss[top:]
            ns = sorted({x['where']['n'] for x in rest if x['where']['n']})
            L.append(f'| … and {len(rest)} more | | ' + (', '.join(f'§{n}' for n in ns) or 'Automated Checks') + ' |')
    else:
        L.append('Nothing needs a person.')
    return L + ['']


def replace_block(md, block_lines):
    """review.md with its "## Overview" block (or an older run's "## At a glance") replaced, or inserted before the evidence
    line above "## Automated checks"."""
    lines = md.split('\n')
    old = next((h for h in ('## Overview', '## At a glance') if h in lines), None)
    if old:  # take the old block out: up to the evidence line or the next section
        i = lines.index(old)
        j = next(
            (
                k
                for k in range(i + 1, len(lines))
                if lines[k].startswith('## ')
                or lines[k].startswith('Automated checks are evidence, not legal sign-off')
            ),
            len(lines),
        )
        lines = lines[:i] + lines[j:]
    anchor = next(
        (k for k, l in enumerate(lines) if l.startswith('Automated checks are evidence, not legal sign-off')), None
    )
    if anchor is None:
        anchor = next((k for k, l in enumerate(lines) if l.lower() == '## automated checks'), len(lines))
    return '\n'.join(lines[:anchor] + block_lines + lines[anchor:])


def refresh(record, labels=None, han_pages=None, release=None):
    """For a run with record.json `sections`: recompute the glance from them and put the new "Overview" block in place
    (the lines after it, the evidence line and the blank, are kept). Returns review.md's text, drawn from the sections."""
    from lib import sections as S

    _confirm_row(record)
    secs = record['sections']
    record['glance'] = glance(record, None, labels, han_pages, sections=secs, release=release)
    new = next(x for x in S.to_sections(glance_md(record['glance'])) if x['key'] == 'overview')
    for k, x in enumerate(secs):
        if x.get('key') in ('overview', 'at-a-glance'):  # 'at-a-glance': runs made before the rename
            tail = next(
                (
                    j
                    for j, it in enumerate(x['items'])
                    if it['text'].startswith('Automated checks are evidence, not legal sign-off')
                ),
                len(x['items']),
            )
            new['items'] = new['items'] + x['items'][tail:]
            secs[k] = new
            break
    from lib import release as REL  # the evaluation section, redrawn once a result is recorded (13 §7.2)

    if release is not None and REL.any_recorded(release):
        doc = record.get('document') or {}
        ev = [
            x
            for x in S.to_sections(
                REL.section_md(release, doc.get('output_sha256'), doc.get('output') or 'the remediated PDF')
            )
            if x['level'] == 2
        ]
        k = next((k for k, x in enumerate(secs) if x.get('key') in REL.EVAL_ANCHORS), None)
        if k is None:
            secs.extend(ev)
        else:
            secs[k : k + 1] = ev
    return '\n'.join(S.render_md(secs)) + '\n'
