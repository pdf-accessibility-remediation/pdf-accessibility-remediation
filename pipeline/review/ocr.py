"""review/ocr.py: a person's verdict on a book's OCR text (sponsor checklist rule 2), a person's corrections of it page by
page (#210), and what the review page shows of that text. No model, nothing sent. apply.py writes a correction into the
OCR text (#215; the page image never changes), so a correction saved after an approval asks for a new one.

    needed(intake)                      the gate's condition: intake added OCR text, or flagged the existing OCR layer
    check(fields, intake, pages)        a verdict as it will be recorded; raises ValueError with what is wrong
    record(R, fields, via, held=False)  writes it: the one writer for the review page and review_ocr.py
    record_correction(R, fields, base, via, held=False, start=None)   #210: a person's corrected text of one page, or taking it back
    opening(R, n)                       #224: the finished PDF's text a correction starts from, when there is one (starting), and the correction's text as it stands there
    record_no_text(R, fields, via, held=False)   B1.1: a person's decision about scanned pages that intake left without text, or taking one back
    no_text(R, intake, digest, wo)      those pages for the section: what was read on each, why it needs a look of its own, its decision
    section(R)                          the page's OCR Text section: the pages, intake's findings, the verdicts, the corrections
    Text(pdf)                           a page's text, read once with pdfplumber (the PDF the run worked on); .flow(n) in drawing order

Three verdicts: "approved" (passes the gate; for pages in a non-Latin script the reviewer must say they read the
language: `reads`), "not approved", and "sent to a language reader" (the gate stays closed; Ready to ship and What needs
a person say "waiting for a language reader"; `to` names who). One verdict per run, the latest wins; earlier ones go to
`history`. A verdict that names pages is for those pages, and keeps in `earlier` what the one before it still says about the
others (#227, lib/ocrpages.py): the gate opens when every page that requires approval has it.

What record() writes, each file whole (a temp file and os.replace): _intake/intake.json, _intake/intake.md, and for a
finished run record.json, review.md (the OCR row and the Overview) and review.html (through review/manual.py's
write_run, which also mirrors release/). Locks, in this order: for a finished run reviews/.lock, which the caller holds
already (held=True: the review page's process) or record() takes (review_ocr.py from a terminal, refused while a review
page is open or an apply runs); a flock on _intake/.verdict.lock in every mode (the page and a terminal never
interleave); and for a finished run the record lock (lib/runlock.py), from the read of record.json to the last write.
"""

import os, re, sys, json, fcntl, datetime, contextlib, secrets, threading, collections
from collections.abc import Callable
from typing import Any
from . import core, editedocr, ocrcover
from lib.glance import ocr_review_needed as needed, ocr_layer_flagged, ocr_layer_finding, ocr_verdict_row, OCR_ROW, SENT  # noqa: F401
from lib import cjkocr, glance as G, intakerows, lineendfont, ocrfix, ocrpages as OP, ocrwords, prepinput

APPROVED, NOT_APPROVED = 'approved', 'not approved'
VERDICTS = (APPROVED, NOT_APPROVED, SENT)
WHO_MAX, REASON_MAX, TO_MAX, READS_MAX = 80, 1000, 120, 80
PAGES = re.compile(r'\d+(-\d+)?(, ?\d+(-\d+)?)*')

# ------------------------------------------------------------------ languages (never guessed: OCR_LANG or the script itself)
NAMES = {
    'chi_tra': 'Chinese (Traditional)',
    'chi_sim': 'Chinese (Simplified)',
    'jpn': 'Japanese',
    'kor': 'Korean',
    'ara': 'Arabic',
    'heb': 'Hebrew',
    'rus': 'Russian',
    'ukr': 'Ukrainian',
    'ell': 'Greek',
    'hin': 'Hindi',
    'san': 'Sanskrit',
    'tha': 'Thai',
    'khm': 'Khmer',
    'lao': 'Lao',
    'mya': 'Burmese',
    'tib': 'Tibetan',
    'ben': 'Bengali',
    'tam': 'Tamil',
}
BCP = {
    'chi_tra': 'zh-Hant',
    'chi_sim': 'zh-Hans',
    'jpn': 'ja',
    'kor': 'ko',
    'eng': 'en',
    'fra': 'fr',
    'deu': 'de',
    'spa': 'es',
    'por': 'pt',
    'ita': 'it',
    'nld': 'nl',
    'haw': 'haw',
    'tgl': 'tl',
    'ilo': 'ilo',
    'vie': 'vi',
    'ind': 'id',
    'mri': 'mi',
    'smo': 'sm',
    'ton': 'to',
    'ara': 'ar',
    'heb': 'he',
    'rus': 'ru',
    'ell': 'el',
    'tha': 'th',
}
SCRIPT_NAMES = {
    'kana': 'Japanese',
    'hangul': 'Korean',
}  # kana is Japanese and Hangul Korean (team rule, PR #39); Han is not named
LATIN_NAMES = {
    'eng': 'English',
    'fra': 'French',
    'deu': 'German',
    'spa': 'Spanish',
    'por': 'Portuguese',
    'ita': 'Italian',
    'nld': 'Dutch',
    'lat': 'Latin',
    'haw': 'Hawaiian',
    'tgl': 'Tagalog',
    'fil': 'Filipino',
    'ilo': 'Ilokano',
    'vie': 'Vietnamese',
    'ind': 'Indonesian',
    'msa': 'Malay',
    'mri': 'Māori',
    'smo': 'Samoan',
    'ton': 'Tongan',
}


def ocr_codes(intake):
    """The Tesseract languages OCR_LANG named for this book (a person set them), without the _vert models."""
    s = (intake.get('settings') or {}).get('OCR_LANG') or (intake.get('language') or {}).get('ocr_lang') or ''
    return [c for c in dict.fromkeys(x.replace('_vert', '') for x in str(s).split('+') if x)]


def languages(intake, pages):
    """Whether any listed page is in a non-Latin script, and the language names a reviewer confirms reading: from OCR_LANG,
    or kana/Hangul found by the layer test. {non_latin, names, label} (label: what the page asks, never a guess)."""
    cjk = set(((intake.get('cjk_probe') or {}).get('cjk_pages')) or [])
    tested = {p.get('page'): p for p in (intake.get('ocr_layer_test') or {}).get('pages') or []}
    scripts = {
        str(tested[p].get('script')) for p in pages if p in tested and tested[p].get('script') not in (None, 'latin')
    }
    codes = [c for c in ocr_codes(intake) if c in NAMES] if set(G.with_ocr_text(intake)) & set(pages) else []
    non_latin = bool(cjk & set(pages)) or bool(scripts) or bool(codes)
    names = [NAMES[c] for c in codes] or [SCRIPT_NAMES[s] for s in sorted(scripts) if s in SCRIPT_NAMES]
    return (
        {
            'non_latin': non_latin,
            'names': names,
            'label': ' and '.join(names) if names else 'the language of these pages',
        }
        if non_latin
        else {'non_latin': False, 'names': [], 'label': None}
    )


def language_names(intake):
    """Every language OCR_LANG named, by name (as on the "I read" box), in its order; a code with no name is left out (the
    page shows no codes)."""
    return [n for n in ((NAMES | LATIN_NAMES).get(c) for c in ocr_codes(intake)) if n]


def text_lang(intake):
    """The lang attribute for the OCR text: only when OCR_LANG names one language; (tag or None, why not, in plain words)."""
    codes = ocr_codes(intake)
    if not G.with_ocr_text(intake):
        return None, "the book's existing OCR text does not record its language"
    if len(codes) == 1 and codes[0] in BCP:
        return BCP[codes[0]], None
    return None, (
        'it was read as more than one language' if len(codes) > 1 else 'no OCR language was set for this book'
    )


def and_list(xs):
    xs = [str(x) for x in xs]
    return ' and '.join(xs) if len(xs) < 3 else ', '.join(xs[:-1]) + ' and ' + xs[-1]


# ------------------------------------------------------------------ checking a verdict
# Every refusal has two wordings: the terminal's (review_ocr.py, its options named) and the page's (`page`: plain words for
# library staff, no file names or options), which the review server shows.
PAGE_NAMES = {
    "the reviewer's name": 'Your name',
    'the reason': 'The reason',
    'who it is sent to': '"Sent to"',
    'the language read': 'The language you read',
}


def refusal(terminal, page):
    e = ValueError(terminal)
    e.page = page
    return e


def one_line(name, s, limit, required=False):
    """A person's text that goes into review.md's table row: one line, within the limit, no '|' (it would end the table
    cell) and no '](' (review.html turns [text](link) into a link)."""
    s = core.clean_text(s, one_line=True)
    who = PAGE_NAMES.get(name, name[:1].upper() + name[1:])
    if required and not s:
        raise refusal(
            f'{name} is needed',
            'Enter your name as the reviewer first.' if name == "the reviewer's name" else f'{who} is needed.',
        )
    if len(s) > limit:
        raise refusal(
            f'{name} is {len(s)} characters long; at most {limit}',
            f'{who} is too long: {len(s):,} characters, at most {limit:,}.',
        )
    if '|' in s:
        raise refusal(
            f'{name} cannot contain "|" (it would break review.md\'s table): use another character',
            f'{who} can\'t contain the character "|". Use another one, such as a comma or a slash.',
        )
    if '](' in s:
        raise refusal(
            f'{name} cannot contain "](" (review.html would read it as a link)',
            f'{who} can\'t contain "](" (a closing square bracket right before an opening parenthesis). Put a space between them.',
        )
    return s


def check_pages(s, n):
    """'381-386' or '5, 9-12': the format review_ocr.py has always taken, each page within the book and each range in order."""
    s = re.sub(r'\d', lambda m: str(int(m[0])), core.clean_text(s, one_line=True)).replace(
        '–', '-'
    )  # a full-width digit or an en dash is the same page
    if not s:
        return None
    if not PAGES.fullmatch(s):
        raise refusal(
            f'pages "{s}": give PDF page numbers and ranges, for example 381-386 or 5, 9-12',
            'Pages: give PDF page numbers and ranges, ex. 381-386 or 5, 9-12.',
        )
    for part in s.split(','):
        a, _, b = part.strip().partition('-')
        a, b = int(a), int(b or a)
        if not 1 <= a <= b <= n:
            raise refusal(
                f'pages "{part.strip()}": the book has PDF pages 1 to {n}' + (' and a range goes up' if a > b else ''),
                f'Pages {part.strip()}: '
                + (
                    'a range goes from the lower page to the higher one, ex. 5-9.'
                    if a > b
                    else f'this book has PDF pages 1 to {n:,}.'
                ),
            )
    return s


def check_have_text(s, intake):
    """An approval may name only pages that have OCR text, or get the text back that a person asked for: it answers nothing about a page without any."""
    ps, asked = OP.listed(s) or set(), set(OP.with_choice(intake, OP.TEXT))
    none = [p for p in OP.dropped(intake) if p in ps and p not in asked]
    if not none:
        return
    rest, wait = sorted(ps - set(none)), [p for p in OP.undecided(intake) if p in none]
    raise refusal(
        f'pages "{s}": PDF {OP.span(none)} without OCR text',
        f'PDF {OP.span(none)} {"has" if len(none) == 1 else "have"} no OCR text to approve.'
        + (f' Enter these pages instead: {OP.span(rest)}.' if rest else '')
        + (
            f' PDF {OP.span(wait)} still {"requires" if len(wait) == 1 else "require"} a decision of {"its" if len(wait) == 1 else "their"} own.'
            if wait
            else ''
        ),
    )


def cjk_drafts(rec):
    """#119 4b: the CJK pages whose AI reading matched too few of the OCR's lines to be attached (apply.py: draft), or
    that were attached because a person approved them here (checked_draft): [{page, reading, share, attached}], from a
    finished run's record. Empty before the run finishes."""
    ap = (((rec or {}).get('apply') or {}).get('page_readings')) or []
    text = {
        x.get('page'): x.get('text')
        for x in ((rec or {}).get('workorder') or {}).get('page_readings') or []
        if isinstance(x, dict) and x.get('kind') == 'cjk'
    }
    return [
        {
            'page': x['page'],
            'reading': text.get(x['page']) or '',
            'share': x.get('share'),
            'attached': bool(x.get('checked_draft')),
        }
        for x in ap
        if isinstance(x, dict)
        and x.get('kind') == 'cjk'
        and (x.get('draft') or x.get('checked_draft'))
        and isinstance(x.get('page'), int)
        and text.get(x['page'])
    ]


def cjk_unplaced(rec):
    """#227: the CJK pages whose AI reading was attached only in part: [{page, reading, chars, of, lines: [{n, line, chars}]}], to
    look at beside the page image. Information only: these pages are no drafts (cjk_drafts), and check() lets none of them be
    approved. Empty for a record made before the characters were counted."""
    ap = (((rec or {}).get('apply') or {}).get('page_readings')) or []
    text = {
        x.get('page'): x.get('text')
        for x in ((rec or {}).get('workorder') or {}).get('page_readings') or []
        if isinstance(x, dict) and x.get('kind') == 'cjk'
    }
    return [
        {
            'page': x['page'],
            'reading': text[x['page']],
            'chars': x['unplaced'],
            'of': x.get('reading_chars'),
            'lines': x.get('unplaced_lines') or [],
        }
        for x in ap
        if isinstance(x, dict)
        and x.get('kind') == 'cjk'
        and x.get('unplaced')
        and not x.get('draft')
        and not x.get('checked_draft')
        and isinstance(x.get('page'), int)
        and text.get(x['page'])
    ]


def cjk_removed(rec):
    """#227: every OCR word an AI reading of its page replaced or took out, by page, to compare with the scan: [{page, reading, total,
    words: [{word, by, line, why, name}]}]. why: replaced, blanked, furigana or draft (under an approved whole-page reading);
    name: it may be printed (cjkocr.may_be_printed). Nothing is cut here: a record from before the whole list was kept has at most
    200 words a page, and `total` says how many there were. A page with OCR lines across columns (cjkocr.side_by_side) also has what
    cjkocr.across says, and is listed for that alone, with no words and a total of 0. Information only: it decides nothing."""
    text = {
        x.get('page'): x.get('text')
        for x in ((rec or {}).get('workorder') or {}).get('page_readings') or []
        if isinstance(x, dict) and x.get('kind') == 'cjk'
    }
    out = []
    for x in ((rec or {}).get('apply') or {}).get('page_readings') or []:
        if not isinstance(x, dict) or x.get('kind') != 'cjk' or not isinstance(x.get('page'), int):
            continue
        ch, at, lines = x.get('changes') or [], x.get('changed_at') or [], x.get('ocr_lines') or {}
        whole = text.get(x['page']) or ''
        at = (
            at
            if len(at) == len(ch)
            else [[None, 'draft' if x.get('checked_draft') else 'replaced' if b else 'blanked'] for _a, b in ch]
        )
        now = collections.defaultdict(list)  # what is read on each OCR line now
        for (_a, b), (li, _w) in zip(ch, at):
            now[li].append(b)
        words = [
            {
                'word': a,
                'by': b,
                'line': lines.get(str(li)) or '',
                'why': why,
                'name': cjkocr.may_be_printed(
                    a, b, whole if why == 'draft' else ' '.join(now[li]) if li is not None else ''
                ),
            }
            for (a, b), (li, why) in zip(ch, at)
            if a
        ]
        across = cjkocr.across(x)
        if words or across:
            out.append(
                {
                    'page': x['page'],
                    'reading': whole,
                    'total': max(len(words), x.get('changed') or 0) if words else 0,
                    'words': words,
                    **across,
                }
            )
    return sorted(out, key=lambda r: r['page'])


def cjk_checked(R, intake):
    """The draft readings a person approved, for apply.py (APPLY_CJK_CHECKED, review/sessions.py reapply): ["<page>:<fingerprint of the exact
    wording>"], from review.cjk_readings_approved (review/ocrcover.py says when one ends). #227: they don't hang on the verdict on the whole
    text, so a correction on another page leaves them attached; a verdict other than approved ends them all, or those of the pages it names."""
    rv = ocrcover.recover(R, json.loads(json.dumps((intake or {}).get('review') or {})))
    v = rv.get('ocr_text_approved')
    if isinstance(v, dict) and not OP.standing(v):
        return []
    fixed = {c['page'] for c in corrections({'review': rv})}
    left = rv.get(G.READ_LEFT) or {}
    return sorted(
        {
            f'{p}:{x["sha256"]}'
            for p, xs in (rv.get(G.READ_OK) or {}).items()
            if int(p) not in fixed
            for x in xs
            if x.get('sha256') not in {l.get('sha256') for l in left.get(p) or []}
        },
        key=lambda s: (int(s.split(':')[0]), s),
    )


def draft_cards(R, intake, rec, wo=None):
    """#227: the draft readings a person decides about, each by its exact wording: [{page, sha256, reading, share, attached, newer, corrected,
    approved, left}]. One attached to the current PDF is its own entry; a reading changed since on its card in the review (wo: the order as decided
    now) is another, not attached yet (newer). approved / left: who chose so for this wording, and when. corrected: a person's correction takes
    this page's place, so there is nothing to choose. stuck: why this wording can't be attached (lib/glance.py reading_stuck), so that it can only
    be left out, or None. again: an approval names this page's reading and no approval of a wording is left (lib/glance.py readings_gone), so that the
    next "Approved" needs a choice on the page."""
    wo = wo if wo is not None else ocrcover.current_order(R, rec)[0]
    rv = ocrcover.recover(R, json.loads(json.dumps((intake or {}).get('review') or {})))
    fixed = {c['page'] for c in corrections({'review': rv})}
    asked = set(G.draft_state({'review': rv}, rec)['asked'])
    now = {
        x['page']: x.get('text')
        for x in (wo or {}).get('page_readings') or []
        if isinstance(x, dict) and x.get('kind') == 'cjk' and isinstance(x.get('page'), int)
    }

    def said(k, p, s):
        x = next((x for x in (rv.get(k) or {}).get(str(p)) or [] if x.get('sha256') == s), None)
        return {'reviewer': x.get('reviewer'), 'date': x.get('date')} if x else None

    out = []
    for d in cjk_drafts(rec):
        p, cur = d['page'], now.get(d['page'])
        changed = bool(cur) and cur != d['reading']
        gone = (
            changed and not d['attached'] and not said(G.READ_OK, p, cjkocr.reading_sha(d['reading']))
        )  # a reading changed since that no one chose: nothing to take back
        for e in ([] if gone else [d]) + ([{**d, 'reading': cur, 'attached': False, 'newer': True}] if changed else []):
            s = cjkocr.reading_sha(e['reading'])
            out.append(
                {
                    **e,
                    'sha256': s,
                    'newer': bool(e.get('newer')),
                    'corrected': p in fixed,
                    'approved': said(G.READ_OK, p, s),
                    'left': said(G.READ_LEFT, p, s),
                    'stuck': None if e['attached'] else G.reading_stuck(rec, p, s),
                    'again': p in asked,
                }
            )
    return out


def replaced_list(R, intake, rec, wo=None):
    """#227: the OCR words the AI's readings replace (cjk_removed), and where the list comes from: {from, rows, other}.
    from 'result': the finished PDF's own list. 'preview': nothing is applied yet, and the review's trial run of the same step says what would be
    replaced; used only while everything that trial depended on is as it was (core.dryrun_key), and for a page only while its reading is the one
    the trial had and no correction takes its place. None: no such trial. other: the pages with a reading that the list says nothing about."""
    if rec is not None:
        return {'from': 'result', 'rows': cjk_removed(rec), 'other': []}
    wo = wo if wo is not None else ocrcover.current_order(R, rec)[0]
    now = ocrcover.wordings(wo)
    none = {'from': None, 'rows': [], 'other': sorted(map(int, now))}
    try:
        dr, ai = core.load(os.path.join(R, '_audit', 'dryrun.json')), core.load(os.path.join(R, 'workorder.ai.json'))
    except ValueError:
        return none
    if not isinstance(dr, dict) or not ai or not isinstance(dr.get('page_readings'), list) or not dr.get('key'):
        return none
    pdf = (core.load(os.path.join(R, 'review_items.json')) or {}).get('pdf') or ocrcover.source_of(R)
    try:
        if core.dryrun_key(pdf, core.trial_order(ai)) != dr['key']:
            return none
    except OSError:
        return none
    was = ocrcover.wordings(ai)
    fixed = {str(c['page']) for c in corrections(intake)}
    ok = {p for p, s in was.items() if now.get(p) == s and p not in fixed}
    return {
        'from': 'preview',
        'rows': [r for r in cjk_removed({'apply': dr, 'workorder': ai}) if str(r['page']) in ok],
        'other': sorted(int(p) for p in (set(was) | set(now)) - ok),
    }


def recorded_token(intake, rec):
    """What is recorded about the OCR text, in short: the finished PDF, its attached draft readings, the corrections, the verdict or what ended
    it, and every choice about an AI reading. It changes only when something is recorded, never with an open review's unfinished choices."""
    d, rv = (rec or {}).get('document') or {}, (intake or {}).get('review') or {}
    return ocrcover.state_sha(
        [
            d.get('output_sha256'),
            (rec or {}).get('written'),
            sorted(G.drafts_attached(rec).items()),
            [[c['page'], c['text']] for c in corrections(intake)],
            *(rv.get(k) for k in ('ocr_text_approved', RESET, G.READ_OK, G.READ_LEFT)),
        ]
    )[:16]


def state_token(intake, rec, gone, cards):
    """What an open page showed, in short: what is recorded (recorded_token), the list of replaced words (gone: replaced_list) with the pages it
    says nothing about, and the wordings there were to choose from (cards: draft_cards). A verdict from a page that shows something else is refused."""
    return (
        recorded_token(intake, rec)
        + '-'
        + ocrcover.state_sha(
            [
                gone['from'],
                [[r['page'], ocrcover.list_sha(r)] for r in gone['rows']],
                gone['other'],
                [[c['page'], c['sha256'], c['attached']] for c in cards],
            ]
        )[:16]
    )


def live_or_current(R, intake, rec):
    """live() for showing the section. A newer session whose record can't be read (sessions.Damaged) may be the review that waits; the cards are then
    those of the current PDF's own order, and a verdict is refused (record_verdict reads the order again)."""
    from . import sessions as S

    try:
        return live(R, intake, rec)
    except S.Damaged:
        return live(R, intake, rec, (rec or {}).get('workorder') or {})


def live(R, intake=None, rec=None, wo=None):
    """#227: the parts of the section that an open review's choices change, all read at one moment, with the mark a verdict sends back (`state`) and
    the part of it that only a recording changes (`recorded`). The page takes them after each of its own saves, so that the list it shows and its
    mark always belong together. Another tab's page never gets them: its `recorded` or its list is an older one, and its verdict is refused."""
    intake = intake or editedocr.intake_of(R) or {}
    rec = rec or core.load(os.path.join(R, 'record.json'))
    wo = wo if wo is not None else ocrcover.current_order(R, rec)[0]
    gone = replaced_list(R, intake, rec, wo)
    cards = draft_cards(R, intake, rec, wo) if rec else []
    return {
        'cjk_removed': gone['rows'],
        'cjk_across': cjkocr.across_counts(gone['rows']),
        'cjk_removed_from': gone['from'],
        'cjk_removed_other': gone['other'],
        'cjk_drafts': cards,
        'recorded': recorded_token(intake, rec),
        'state': state_token(intake, rec, gone, cards),
    }


USE, LEAVE = 'use', 'leave'
CHOICES = {USE: 'Use this reading', LEAVE: 'Leave it out'}
OLD_PAGE = 'This page is out of date. Reload it, then choose for each AI reading again.'


def check_choices(fields, verdict, reads, cards, pages=None):
    """#227: what a person chose for each AI reading, [{page, sha256, choice}], checked against the run's own readings (draft_cards): each by the exact
    wording shown, never by its page alone. An attached reading needs a choice before the text is approved, and so does a page whose approved reading has
    to be chosen again (one of its readings); any other that isn't attached needs none, and a page with no reading left asks for none. pages: the ones the
    verdict names (None: every page); only their readings are asked about, and none of another page is taken. Raises ValueError."""
    at = lambda ps: f'PDF {and_list([str(p) for p in sorted(set(ps))])}'
    if fields.get('cjk_drafts'):
        raise refusal(
            'a page number does not approve a reading: give the page and the code of its wording (PAGE:CODE, see --list-readings)',
            OLD_PAGE,
        )
    raw = fields.get('cjk_readings') or []
    out, known = {}, {c['page'] for c in cards}
    if not isinstance(raw, list):
        raise refusal('the choices for the AI readings cannot be read', OLD_PAGE)
    for x in raw:
        p, s, c = (x.get('page'), x.get('sha256'), x.get('choice')) if isinstance(x, dict) else (None, None, None)
        if not isinstance(p, int) or isinstance(p, bool) or c not in CHOICES or not isinstance(s, str):
            raise refusal('the choices for the AI readings cannot be read', OLD_PAGE)
        if p not in known:
            raise refusal(
                f'PDF {p}: not a CJK draft page of this run',
                f'PDF {p} has no AI reading to choose about. Reload the page.',
            )
        if pages and p not in pages:
            raise refusal(
                f'PDF {p}: a choice for its AI reading goes with a verdict on that page (--pages)',
                f'"Pages" leaves out PDF {p}, whose AI reading has a choice. Add the page, or clear the choice.',
            )
        hit = [
            k
            for k in cards
            if k['page'] == p
            and (k['sha256'].startswith(s) if len(s) >= 12 else not s and c == LEAVE and (k['attached'] or k['again']))
        ]
        if len(hit) != 1:
            raise refusal(
                f'PDF {p}: this is not the wording of its AI reading now (see --list-readings)',
                f'The AI reading of PDF {p} is not the one this page shows. Reload the page, then compare it again.',
            )
        if c == USE and hit[0]['stuck']:
            raise refusal(
                f"PDF {p}: this reading can't be attached, because {hit[0]['stuck']} (--leave-out {p}:{hit[0]['sha256'][:12]} takes back an earlier choice)",
                f'The AI reading of PDF {p} can\'t be attached, because {hit[0]["stuck"]}. Choose "{CHOICES[LEAVE]}".',
            )
        if hit[0]['corrected']:
            raise refusal(
                f'PDF {p} has a correction, which takes the place of the AI reading',
                f"PDF {p} has a correction, which takes the place of the AI's reading. There is nothing to choose there.",
            )
        if (
            out.setdefault(
                (p, hit[0]['sha256']),
                {'page': p, 'sha256': hit[0]['sha256'], 'choice': c, 'attached': hit[0]['attached']},
            )['choice']
            != c
        ):
            raise refusal(
                f'PDF {p}: both choices were given for one reading',
                f'Choose one of the two for the AI reading of PDF {p}.',
            )
    used = [x for x in out.values() if x['choice'] == USE]
    if out and verdict != APPROVED:
        raise refusal(
            'a choice for an AI reading goes with the verdict approved',
            'The choices for the AI\'s readings go with "Approved". Any other verdict leaves all of these readings out.',
        )
    if used and not reads:
        raise refusal(
            'approving a CJK draft reading needs the language the reviewer reads (--reads)',
            'To use an AI reading, tick "I can read …".',
        )
    if verdict == APPROVED:
        cards = [c for c in cards if not pages or c['page'] in pages]
        miss = [
            c['page'] for c in cards if c['attached'] and not c['corrected'] and (c['page'], c['sha256']) not in out
        ]
        said = {p for p, _ in out}
        again = {
            c['page'] for c in cards if c['again'] and not c['corrected']
        } - said  # #227: one choice on the page answers it
        only = {p for p in again if all(c['stuck'] for c in cards if c['page'] == p)}
        miss = sorted(set(miss) | again - only)
        if miss or only:
            raise refusal(
                '; '.join(
                    (
                        [
                            f'{at(miss)}: approving needs a choice for the AI reading, which is in the PDF or was approved earlier and is not in it: --cjk-drafts PAGE:CODE to use it, --leave-out PAGE to leave it out'
                        ]
                        if miss
                        else []
                    )
                    + (
                        [
                            f"{at(only)}: the AI reading approved earlier can't be attached: --leave-out PAGE to leave it out"
                        ]
                        if only
                        else []
                    )
                )
                + ' (see --list-readings)',
                ' '.join(
                    (
                        [f'Choose "{CHOICES[USE]}" or "{CHOICES[LEAVE]}" for the AI reading of {at(miss)}.']
                        if miss
                        else []
                    )
                    + (
                        [f'Choose "{CHOICES[LEAVE]}" for the AI reading of {at(only)}, which can\'t be attached.']
                        if only
                        else []
                    )
                ),
            )
    return sorted(out.values(), key=lambda x: (x['page'], x['sha256']))


def save_choices(rv, picks, v, now):
    """The choices, in the record of readings by exact wording (review/ocrcover.py). v: the verdict they came with (who, when, what they read)."""
    who = {k: v[k] for k in ('reviewer', 'date', 'via', 'session') if k in v}
    who['recorded'] = now
    for x in picks:
        p, s = str(x['page']), x['sha256']
        rv.setdefault(G.READ_OK, {})
        left = rv.get(G.READ_LEFT) or {}
        left[p] = [y for y in left.get(p) or [] if y.get('sha256') != s]
        if x['choice'] == USE:
            rv[G.READ_OK][p] = [y for y in rv[G.READ_OK].get(p) or [] if y.get('sha256') != s] + [
                {'sha256': s, **who, 'reads': v.get('reads') or []}
            ]
        else:
            ocrcover.close_readings(
                rv,
                [p],
                'left out',
                now,
                {y.get('sha256') for y in rv[G.READ_OK].get(p) or []} - {s},
                ended_by=v['reviewer'],
            )
            left[p].append({'sha256': s, **who})
        if not left[p]:
            del left[p]
        if left:
            rv[G.READ_LEFT] = left
        else:
            rv.pop(G.READ_LEFT, None)


def check(fields, intake, n_pages, date=None, drafts=()):
    """The verdict as it is recorded, from the page's or the command line's fields; raises ValueError (with `page`, the
    page's wording). drafts: the run's draft readings (draft_cards), the only ones a choice may be about; the choices are
    in the verdict's `cjk_choices`, which record() takes out. A verdict is for the pages it names, and what it asks for is asked of
    those; with `every_page` it is for every page, and the named ones are the pages the person checked (`checked_on`)."""
    verdict = str(fields.get('verdict') or '').strip().lower()
    if verdict not in VERDICTS:
        raise refusal(f'the verdict is one of: {", ".join(VERDICTS)}', 'Choose a verdict first.')
    date = date or datetime.date.today().isoformat()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
        raise ValueError('the date must be YYYY-MM-DD')
    v = {
        'verdict': verdict,
        'reviewer': one_line("the reviewer's name", fields.get('reviewer'), WHO_MAX, required=True),
        'date': date,
    }
    reason = one_line('the reason', fields.get('reason'), REASON_MAX, required=verdict != SENT)
    if reason:
        v['reason'] = reason
    pages = check_pages(fields.get('pages'), n_pages)
    if fields.get('every_page') and verdict != APPROVED:
        raise refusal('--every-page goes with the verdict approved', '"Approve every page" goes with "Approved" only.')
    if pages:
        v['checked_on' if fields.get('every_page') else 'pages'] = pages
    named = OP.listed(v.get('pages'))
    if verdict == APPROVED:
        check_have_text(v.get('pages'), intake)
    if verdict == SENT:
        to = one_line('who it is sent to', fields.get('to'), TO_MAX)
        if to:
            v['to'] = to
    reads = [one_line('the language read', x, READS_MAX) for x in (fields.get('reads') or []) if str(x or '').strip()]
    lang = languages(intake, language_pages(intake, named))
    if verdict == APPROVED and lang['non_latin'] and not reads:
        raise refusal(
            f'these pages are in a non-Latin script: approving needs the reviewer to say they read {lang["label"]}'
            ' (on the page: the "I read" box; review_ocr.py: --reads)',
            f'These pages are in a non-Latin script: to approve them, tick "I can read {lang["label"]}."',
        )
    if reads:
        v['reads'] = reads
    picks = check_choices(
        fields, verdict, reads, list(drafts), named
    )  # #119 4b, #227: the AI's readings of draft pages this person checked
    if picks:
        v['cjk_choices'] = picks
    used = sorted({x['page'] for x in picks if x['choice'] == USE})
    if used:
        v['cjk_drafts'] = used
    return v


def listed_pages(intake):
    """The pages the section lists: OCR text intake added (and the text a person asked for, B1.1), and the pages the OCR-layer test scored when it flagged the layer."""
    added = G.with_ocr_text(intake)
    tested = [p.get('page') for p in (intake.get('ocr_layer_test') or {}).get('pages') or [] if p.get('page')]
    kept = [
        p for p in ((intake.get('ocr_layer_test') or {}).get('cjk_kept') or {}).get('pages') or [] if isinstance(p, int)
    ]  # review 09 M-A
    return sorted(set(added) | set(kept) | (set(tested) if ocr_layer_flagged(intake) else set()))


def language_pages(intake, named=None):
    """#227: the pages whose language "I read …" is asked for: the named ones when the section lists each of them. The listed ones otherwise, because
    a page that no test looked at doesn't tell its language."""
    ps = listed_pages(intake)
    return ps if not named or named - set(ps) else sorted(named)


def math_pages(rec):
    return (
        (((rec or {}).get('verify') or {}).get('structure_rules') or {}).get('math_fonts')
    ) or ()  # #227: whose signs are no missing marks


def shown_pages(intake, skip=()):
    """#227: the pages with a card in the section: the listed ones, and every page intake marked for a person. Whether a verdict needs "I read …"
    is still worked out from the listed ones alone."""
    return sorted(set(listed_pages(intake)) | set(intakerows.page_notes(intake, skip)))


def printed(R):
    """{page: its printed number} from the run's digest, {} without one."""
    return core._index(
        core.load(os.path.join(R, '_audit', 'digest.json'))
        or core.load(os.path.join(R, 'reviews', '_audit', 'digest.json'))
        or {}
    )[0]


def to_check(R, intake=None):
    """#227: what intake marked about the OCR text (lib/intakerows.py), every page spelled out: [{title, intro, lines: [[text, [pages]]]}] or None."""
    intake = intake or core.load(os.path.join(R, '_intake', 'intake.json'))
    if not intake or intake.get('status') != 'done':
        return None
    labels = printed(R)
    return [
        {'title': f['title'], 'intro': f['intro'], 'lines': [[t, ps] for t, ps in f['lines']]}
        for f in intakerows.findings(
            intake, lambda ps: intakerows.spell(ps, labels), math_pages(core.load(os.path.join(R, 'record.json')))
        )
    ] or None


def showable_pages(intake):
    """Every page Show Another Page can ask for: the listed ones, every page that requires approval (#227), and with a flagged
    layer every page intake found an OCR layer on. The server serves the text of these pages only."""
    layer = (((intake.get('triage') or {}).get('pages') or {}).get('ocr-layer')) or []
    return sorted(set(shown_pages(intake)) | OP.required(intake) | (set(layer) if ocr_layer_flagged(intake) else set()))


# ------------------------------------------------------------------ writing it
_THREAD = threading.Lock()  # one writer per process (the review server is threaded)


def put_text(path, text):
    tmp = f'{path}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def put_json(path, obj):
    put_text(path, json.dumps(obj, indent=1, ensure_ascii=False))


@contextlib.contextmanager
def verdict_lock(R):
    """The intake flock: every verdict writer of this run, in any process, one at a time."""
    with _THREAD, open(os.path.join(R, '_intake', '.verdict.lock'), 'a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def n_pages_of(R, intake, rec=None):
    return (
        (intake.get('original') or {}).get('pages')
        or ((rec or {}).get('document') or {}).get('pages')
        or ((intake.get('checks') or {}).get('original') or {}).get('pages')
        or 0
    )


def _locked(R, held, wait, what, fn, always=False):
    """fn(intake, record.json or None) under the locks every writer of the OCR review takes (the module's note): for a
    finished run reviews/.lock (unless held: the caller's), then the verdict flock in every mode, then for a finished run
    the record lock (lib/runlock.py), from before record.json is read until every file is written; `wait`: how long to
    wait for it (a request thread passes runlock.REQUEST_WAIT). always: also for a book whose OCR text needs no approval
    (review/hawaiian.py). Raises ValueError or sessions.Refused (a lock)."""
    from .sessions import not_cleared

    not_cleared(R)
    from . import sessions as S
    from lib import runlock

    ij = os.path.join(R, '_intake', 'intake.json')
    rj = os.path.join(R, 'record.json')
    if not os.path.exists(ij):
        raise ValueError(f'no _intake/intake.json in {R}: this book had no intake (already tagged?)')
    finished = os.path.exists(rj)
    made = not os.path.isdir(S.P(R)['dir'])  # a run with no reviews/ yet (never pinned): leave none behind
    lock = S.Lock(R, what) if finished and not held else None
    try:
        with verdict_lock(R):
            intake = editedocr.take_over(R, json.load(open(ij, encoding='utf-8')))
            if not always and not needed(intake):
                raise ValueError(
                    'this book has no OCR text to review (intake added none, left no scanned page without text, and its existing OCR layer was checked and not flagged)'
                )
            with (
                runlock.record_lock(R, runlock.COMMAND_WAIT if wait is None else wait)
                if finished
                else contextlib.nullcontext()
            ):
                return fn(intake, json.load(open(rj, encoding='utf-8')) if finished else None)
    except runlock.Busy as e:
        raise S.Refused(str(e))
    finally:
        if lock:
            lock.release()
            if made:
                try:
                    os.rmdir(S.P(R)['dir'])
                except OSError:
                    pass  # something else was put there meanwhile: keep it


def record(R, fields, via, held=False, session=None, date=None, say=print, wait=None):
    """Check and record a verdict. held: the caller holds reviews/.lock (the review page's own process); otherwise a
    finished run's lock is taken here, and refused while another process holds it (_locked). Returns (verdict,
    record.json or None). Raises ValueError (the fields) or sessions.Refused (a lock).
    #227: with a reading to leave out that is in the PDF now, the text can't be approved yet: the choices are recorded, an approval
    ends, and what comes back is {left_out, used, reviewer, date} without a verdict. The next Finish takes the reading out.
    fields['seen']: the state the page showed (state_token), refused when it is another now. Only such a verdict says which list of replaced
    words the person had; one without it (a terminal) is recorded as given without the list."""
    R = os.path.abspath(R)

    def go(intake, rec):
        if not OP.required(intake) and not ocr_layer_flagged(
            intake
        ):  # B1.1: a verdict never answers for the pages without text
            raise refusal(
                'this book has no OCR text to approve: its scanned pages without text need a decision each',
                'This book has no OCR text to approve. Decide about each scanned page without text instead.',
            )
        order = ocrcover.current_order(R, rec)[0]
        gone = replaced_list(R, intake, rec, order)
        cards = draft_cards(R, intake, rec, order) if rec else []
        if 'seen' in fields and fields['seen'] != state_token(intake, rec, gone, cards):
            raise refusal(
                'the OCR text, a choice or the list of replaced words changed since it was shown',
                'The OCR text of this book, a choice about it or the list of replaced words changed since this page was loaded. Nothing was recorded. Reload the page, then record the verdict again.',
            )
        v = check(fields, intake, n_pages_of(R, intake, rec) or 10**6, date, cards)
        now = datetime.datetime.now().isoformat(timespec='seconds')
        v.update(via=via, **({'session': session} if session else {}), recorded=now)
        picks = v.pop('cjk_choices', [])
        rv = intake.setdefault('review', {})
        ocrcover.recover(R, rv)
        save_choices(rv, picks, v, now)
        out = sorted({x['page'] for x in picks if x['choice'] == LEAVE and x['attached']})
        if out:
            hit = ocrcover.note_change(
                rv,
                {
                    'date': now,
                    'action': ocrcover.LEFT_OUT,
                    'reviewer': v['reviewer'],
                    **({'session': session} if session else {}),
                },
                out,
            )
            why = G.reset_row(intake)
            _store(
                R,
                intake,
                rec,
                lambda r: None,
                say,
                (lambda rec: _md_row(R, rec, *G.approval_row(intake, rec), say))
                if why
                else (lambda rec: _md_row(R, rec, *G.ocr_row(intake, rec), say))
                if hit
                else None,
                lambda r: mirror(intake, r),
            )
            return {
                'left_out': out,
                'used': v.get('cjk_drafts') or [],
                'reviewer': v['reviewer'],
                'date': v['date'],
            }, rec
        if v['verdict'] != APPROVED:
            ocrcover.close_readings(rv, OP.listed(v.get('pages')), 'verdict', now, ended_by=v['reviewer'])
        if v['verdict'] == APPROVED or v.get('pages'):
            c = ocrcover.covers(
                R, intake, rec, shown=gone if 'seen' in fields else None
            )  # #227: the text it is given for, with the list the page showed (`seen` is its mark)
            ocrcover.carry(R, intake, rec, v, c)
            if OP.standing(v):
                v[ocrcover.COVERS] = c
        write(R, intake, rec, v, say)
        return v, rec

    return _locked(R, held, wait, 'ocr verdict', go)


def mirror(intake, r):
    """The review's state in record.json's copy of the intake (r), as intake.json has it now."""
    editedocr.share(intake, r)
    rv = r.setdefault('review', {})
    for k in (
        'ocr_text_approved',
        'history',
        RESET,
        CORRECTIONS,
        CORR_HISTORY,
        G.READ_OK,
        G.READ_LEFT,
        G.READ_HISTORY,
        G.HAW_OK,
        G.HAW_HISTORY,
        OP.DECISIONS,
        OP.DECISIONS_WERE,
    ):
        if k in intake['review']:
            rv[k] = json.loads(json.dumps(intake['review'][k]))
        else:
            rv.pop(k, None)


def _store(R, intake, rec, put, say=print, md=None, mirror=None):
    """The OCR review's one write path, every file whole: put(intake), intake.md beside it, intake.json, and for a finished
    run record.json's copy of the intake (mirror(it), else put(it)), then review/manual.py's write_run (release/
    mirrored, the glance and Ready to Ship, review.md, review.html); md(record) gives review.md's text when the caller
    changed it (a run made before `sections`), else None."""
    put(intake)
    put_intake(R, intake, say)
    if rec is not None and isinstance(rec.get('intake'), dict):
        (mirror or put)(rec['intake'])
        rec['intake']['glance'] = intake.get('glance')
    if rec is None:
        return
    from .manual import write_run  # the shared refresh: release/ mirrored, glance, review.md, review.html

    write_run(R, rec, say, text=md(rec) if md else None)


def put_intake(R, intake, say=print):
    """intake.json and intake.md, each written whole; the caller holds the verdict lock."""
    md_intake = None
    try:  # intake.md beside it shows the verdict too
        import intake as I

        intake['glance'] = I.intake_glance(intake)
        tmp = os.path.join(R, '_intake', f'intake.md.{os.getpid()}.tmp')
        I.write_md(intake, tmp)
        md_intake = tmp
    except Exception as e:
        say(f'note: intake.md not rewritten ({e})')
    put_json(os.path.join(R, '_intake', 'intake.json'), intake)
    if md_intake:
        os.replace(md_intake, os.path.join(R, '_intake', 'intake.md'))


def write(R, intake, rec, v, say=print):
    """review_ocr.py's write path (unchanged in what it writes), with every file written whole."""

    def put(r):
        rv = r.setdefault('review', {})
        old = rv.get('ocr_text_approved')
        if isinstance(old, dict):
            rv.setdefault('history', []).append(old)
        rv['ocr_text_approved'] = v
        rv.pop('approved_by', None)
        rv.pop(RESET, None)  # a new verdict answers a reset (#215)

    def copy(r):
        r.setdefault('review', {}).pop('approved_by', None)
        mirror(intake, r)

    _store(R, intake, rec, put, say, lambda rec: _md_row(R, rec, *G.ocr_row(intake, rec), say), copy)


def _md_row(R, rec, good, words, say=print):
    """review.md's text with its OCR review row given (good, words), or None when the row is drawn from record.json
    `sections` (changed there)."""
    path = os.path.join(R, 'review.md')
    if rec.get('sections_version') == 1:  # review.md is drawn from record.json `sections`: change the row there
        row = next((it for x in rec['sections'] for it in x['items'] if it.get('key') == f'check:{OCR_ROW}'), None)
        if row is not None:
            row['text'] = f'| {OCR_ROW} | {"OK" if good else "**CHECK**"} | {words} |'
            row.pop('parts', None)
        else:
            say('note: review.md has no OCR review row; record.json and intake.json were updated')
    elif os.path.exists(path):
        lines = open(path, encoding='utf-8').read().split('\n')
        hit = False
        for i, l in enumerate(lines):
            if l.startswith(f'| {OCR_ROW} |'):
                lines[i] = f'| {OCR_ROW} | {"OK" if good else "**CHECK**"} | {words} |'
                hit = True
        if not hit:
            say('note: review.md has no OCR review row; record.json and intake.json were updated')
        return '\n'.join(lines)
    return None


def row_now(R, rec, text=None, say=print):
    """#227: review.md's OCR review row for an approval from an earlier version (rec: ocrcover.current's record), written again when it says OK and the
    approval is open, or the other way round, when it names a past approval as a present one, or leaves out that it couldn't be compared, and while pages
    are left, when it says that in other words than now; a row that agrees stays as written. Changes rec's sections, or returns text (a run made before them)."""
    v = ((rec.get('intake') or {}).get('review') or {}).get('ocr_text_approved')
    if not isinstance(v, dict):
        return text
    good, words = G.ocr_row(rec['intake'], rec)
    line = f'| {OCR_ROW} | {"OK" if good else "**CHECK**"} | {words} |'
    past, note = words.startswith('not reviewed'), 'could not be compared'
    stale = lambda l: l.startswith(f'| {OCR_ROW} |') and (
        l.startswith(f'| {OCR_ROW} | OK |') is not good
        or ('| not reviewed' in l) is not past
        or not past
        and (note in l) is not (note in words)
        or bool(OP.left(rec['intake']))
        and words not in l
    )
    if rec.get('sections_version') == 1:
        if any(it.get('key') == f'check:{OCR_ROW}' and stale(it['text']) for x in rec['sections'] for it in x['items']):
            _md_row(R, rec, good, words, say)
        return None
    return '\n'.join(line if stale(l) else l for l in text.split('\n'))


# ------------------------------------------------------------------ a person's corrections of a page's OCR text (#210)
# Beside a page's image, the reviewer types the page's text as the scan prints it. One correction per page, the latest
# wins, kept in intake.json (review.ocr_corrections, in page order; a replaced or removed one goes to
# review.ocr_corrections_history) with who, when and the text it was made from (`base`: lib/ocrfix.flow), and in
# record.json's copy of the intake. The next apply (Finish review; apply.py's APPLY_OCR_CORRECTIONS names this intake.json)
# writes the corrected words into the OCR text, whichever program made it, or gives them as /ActualText spans where that text can't be
# followed (#215, #224). Before a run finishes the editor starts from the OCR text as intake left it (the run's input); after that, from the
# finished PDF's text, the AI's readings in it, kept with the correction as `start` (opening(), #224): only what the person changed there
# is theirs, and the AI's readings keep the page's other words. Written at once, like a verdict, under the same locks; a correction is not a verdict, but saving, changing or removing one after an approval moves the approval to
# the history and records why (review.ocr_text_reset): OCR Text Approval reads Not Reviewed until a new verdict, or until
# the correction is removed again before anything carried it (#224, review/ocrcover.py give_back) or an apply finds the approved
# text in the PDF again (settle). An approval beside a verdict on other pages ends, and comes back, for the corrected page alone (#227).
CORRECTIONS, CORR_HISTORY, RESET = 'ocr_corrections', 'ocr_corrections_history', 'ocr_text_reset'
TEXT_MAX = 20000  # one page's corrected text, in characters


def corrections(intake):
    """The current corrections, one per page, in page order."""
    xs = ((intake or {}).get('review') or {}).get(CORRECTIONS) or []
    return sorted(
        (
            x
            for x in xs
            if isinstance(x, dict)
            and isinstance(x.get('page'), int)
            and not isinstance(x.get('page'), bool)
            and isinstance(x.get('text'), str)
        ),
        key=lambda x: x['page'],
    )


def correction_mark(c):
    """#227: which saved correction this is, in short: its text, when and by whom it was saved, and the number every save gets (`rev`; one saved by an
    earlier version has none). The page shows a correction with its mark and sends it back to remove it, so that a window never removes one it
    didn't show: a newer text, or the same words saved once more."""
    return ocrcover.state_sha([c.get(k) for k in ('page', 'text', 'reviewer', 'recorded', 'rev')])[:16]


def correction_now(R, page):
    """302: the page's saved correction as the editor starts from it, {text, mark}, or None."""
    c = next((x for x in corrections(core.load(os.path.join(R, '_intake', 'intake.json'))) if x['page'] == page), None)
    return {'text': c['text'], 'mark': correction_mark(c)} if c else None


_FLOWS = {}  # {(finished PDF, its time and size, page): its text}: the page and its save ask for the same one


def _chars(pdf, n):
    from lib import plumb_fix  # noqa: F401  (before pdfplumber reads a page)
    import pdfplumber

    with pdfplumber.open(pdf) as doc:
        chars = doc.pages[n - 1].chars if 1 <= n <= len(doc.pages) else []
    return lineendfont.mark_printed(pdf, n, chars)


def finished_flow(pdf, n):
    """Page n's text in a finished PDF, in drawing order, spoken text included (lib/ocrfix.finished); '' for a page it hasn't."""
    os.stat(pdf)  # a PDF that isn't there is an error
    k = (*lineendfont.state_of(pdf), n)
    if k not in _FLOWS:
        _FLOWS[k] = ocrfix.finished(_chars(pdf, n))
    return _FLOWS[k]


def box_flow(R: str, pdf: str, n: int) -> str:
    """finished_flow() as the correction box starts from it (268r F4): in text down the page, without the spaces that a longer word written into a
    line left between two of its letters. The page's own OCR text, in the PDF intake made, tells them from a gap on the page; without that PDF they stay."""
    text = finished_flow(pdf, n)
    source = os.path.join(R, '_intake', 'intake.pdf')
    if not ocrfix.parted(text) or not os.path.isfile(source):
        return text
    chars = _chars(source, n)
    return ocrfix.closed(text, ocrfix.flow(chars)) if ocrfix.down(chars) else text


def without_numbers(n, later, pdf=None, text=None):
    """Page n's text in an earlier PDF of the book (or an earlier text of the page) without the page numbers that `later` hides, so that a comparison
    of the two doesn't take them for words that were taken out."""
    hid = ocrfix.hidden_numbers(_chars(later, n))
    if pdf:
        at = {ocrfix.place(c) for w in hid for c in w}
        return ocrfix.finished([c for c in _chars(pdf, n) if ocrfix.place(c) not in at])
    lines = text.split('\n')
    for w in hid:
        w = ''.join(c['text'] for c in w)
        i = next((i for i, x in enumerate(lines) if x.strip() == w), None)
        if i is not None:
            del lines[i]
    return '\n'.join(lines)


def opening(R, n, draft=None):
    """#224: (the finished PDF's text a correction of page n starts from, the correction's own text), either None. draft: in a first review, the
    draft PDF of the choices as saved, read as the finished one is ({pdf, held, whole}: review/server.py). No starting text: the OCR text as
    intake left it (Text.flow), with today's meaning that the whole page is the person's. So before there is either PDF, and on a page that has an approved whole-page AI reading (it stays apart: a correction takes its place). A page with a correction keeps the text that one
    started from, or None for one saved without; so does a page whose correction was removed while the PDF still holds it. Both texts of a
    correction follow the PDF where the person left a word alone (lib/ocrfix.moved): an AI reading rejected since is in neither."""
    intake, rec = editedocr.intake_of(R) or {}, core.load(os.path.join(R, 'record.json')) or {}
    draft = None if rec else draft
    pdf = draft['pdf'] if draft else ocrcover._result(R, rec)
    cur = next((c for c in corrections(intake) if c['page'] == n), None)
    sha = (draft['held'] if draft else attached(rec)).get(n)
    mine = cur is not None
    held = None
    if sha:
        held = next(
            (
                c
                for c in (cur or {}, *reversed((intake.get('review') or {}).get(CORR_HISTORY) or []))
                if c.get('page') == n and c.get('text_sha256') == sha
            ),
            {},
        )
    if not mine:
        cur = held
    if cur is not None:
        start, text = cur.get('start') or None, cur.get('text') if mine else None
        applied = (
            core.load(draft['pdf'] + '.log.json') if draft else (rec or {}).get('apply')
        ) or {}  # 268r (a): a draft's log says it too
        gone = (
            next(
                (
                    x.get('readings_gone')
                    for x in (applied.get('ocr_corrections') or {}).get('pages') or []
                    if x.get('page') == n
                ),
                None,
            )
            if held
            else None
        )
        if gone and cur.get('text_sha256') == sha:  # apply wrote it without the readings rejected since
            start, text, held = gone['start'], gone['text'] if mine else None, gone
        if start and pdf and (held is None or held.get('start') == start) and (now := box_flow(R, pdf, n)):
            start, text = (lambda s, t: (s, t if mine else None))(
                *ocrfix.moved(start, text or start, now, held and held['text'])
            )
        return start, text
    whole = (
        draft['whole']
        if draft
        else [
            x.get('page')
            for x in (rec.get('apply') or {}).get('page_readings') or []
            if isinstance(x, dict) and x.get('checked_draft')
        ]
    )
    if not pdf or n in whole:
        return None, None
    return box_flow(R, pdf, n) or None, None


def starting(R, n):
    return opening(R, n)[0]


def words_since(R, n, got, base):
    """#224: ocrcover.words_since of the page's text as it stands: what the finished PDF holds, with a correction saved or removed since as the next
    apply writes it. got: opening()'s answer; base: the page's OCR text (Text.flow)."""
    intake, rec = editedocr.intake_of(R) or {}, core.load(os.path.join(R, 'record.json')) or {}
    pdf = ocrcover._result(R, rec)
    cur = next((c for c in corrections(intake) if c['page'] == n), None)
    now = pdf and finished_flow(pdf, n) or base
    sha = attached(rec).get(n) if pdf else None
    if sha == (cur and cur.get('text_sha256')):
        text = now if pdf else got[0] or now
    elif got[0]:
        text = got[0] if cur is None else got[1]
    elif cur and any(
        x.get('page') == n and x.get('checked_draft')
        for x in (rec.get('apply') or {}).get('page_readings') or []
        if isinstance(x, dict)
    ):
        text = cur['text']
    else:  # saved before there was a finished PDF: a word it leaves alone keeps the AI's reading (lib/ocrfix.moved)
        held = next(
            (
                c['text']
                for c in ((intake.get('review') or {}).get(CORR_HISTORY) or [])[::-1]
                if sha and c.get('page') == n and c.get('text_sha256') == sha
            ),
            None,
        )
        text = ocrfix.moved(base, cur['text'] if cur else base, now, held)[1]
    return ocrcover.words_since(R, n, text)


def check_correction(fields, intake, base, date=None, start=None):
    """A correction as it will be recorded, from the page's fields ({page, text, reviewer}); base: the page's OCR text (Text.flow), start: the
    finished PDF's text the editor showed instead (opening()), or None; both read by the server, never sent by the page. Raises ValueError
    with `page`."""
    page = fields.get('page')
    if not isinstance(page, int) or isinstance(page, bool) or page not in set(showable_pages(intake)):
        raise refusal(
            f'PDF {page}: not a page of the OCR Text section',
            'That page has no OCR text to correct here. Reload the page.',
        )
    who = one_line("the reviewer's name", fields.get('reviewer'), WHO_MAX, required=True)
    text = '\n'.join(l.rstrip() for l in core.clean_text(fields.get('text')).split('\n')).strip()
    if not text:
        raise refusal(
            'the corrected text is empty',
            'The corrected text is empty. To take a correction back, select Remove correction.',
        )
    if len(text) > TEXT_MAX:
        raise refusal(
            f'the corrected text is {len(text)} characters long; at most {TEXT_MAX}',
            f'The corrected text is too long: {len(text):,} characters, at most {TEXT_MAX:,}.',
        )
    if not str(base or '').strip():
        raise refusal(
            f'PDF {page} has no tagged OCR text to correct',
            f'PDF {page} has no OCR text a correction can be attached to.',
        )
    if ocrfix.words(text) == ocrfix.words(start or base):
        had = any(c['page'] == page for c in corrections(intake))
        raise refusal(
            f'the corrected text is the same as the {"text the correction started from" if start else "OCR text"}',
            (
                "This is the page's text without a correction."
                if start and had
                else 'This is the text the box started with.'
                if start
                else 'This is the text as OCR read it.'
            )
            + ' Change the words that differ from the page image, then save.'
            + (' To take the correction back, select Remove correction.' if had else ''),
        )
    date = date or datetime.date.today().isoformat()
    return {
        'page': page,
        'text': text,
        'text_sha256': ocrfix.sha(text),
        'base': base,
        **({'start': start} if start else {}),
        'reviewer': who,
        'date': date,
    }


def record_correction(R, fields, base, via, held=False, session=None, date=None, say=print, wait=None, start=None):
    """Check and record a correction of one page's OCR text, or take it back (fields['remove'], with fields['mark'], the
    correction_mark of the one the person saw: the page's current correction goes to the history, with who took it
    back; refused when it is another one now). A text is refused in the same way when `mark` is given and the page's correction
    is one with other words by now ('' for none, #227): another window saved or removed one since the editor opened. Without `mark` the
    latest wins and the history keeps the other. The same locks as record(). Returns (the correction recorded
    or taken back, record.json or None). Raises ValueError (the fields) or sessions.Refused (a lock)."""
    from . import hawaiian

    R = os.path.abspath(R)
    now = datetime.datetime.now().isoformat(timespec='seconds')

    def go(intake, rec):
        if fields.get('remove'):
            page = fields.get('page')
            old = next((x for x in corrections(intake) if x['page'] == page), None)
            if old is None:
                raise refusal(
                    f'PDF {page} has no correction to remove',
                    f'PDF {page} has no correction to remove. Reload the page.',
                )
            if fields.get('mark') != correction_mark(old):
                raise refusal(
                    f'the correction of PDF {page} changed since it was shown: nothing was removed',
                    f'The correction of PDF {page} changed since this page was loaded. Nothing was removed. Reload the page to see it, then select Remove correction again if it still has to go.',
                )
            who = one_line("the reviewer's name", fields.get('reviewer'), WHO_MAX, required=True)
            cur, gone = None, {**old, 'removed': now, 'removed_by': who, **({'removed_in': session} if session else {})}
        else:
            cur = check_correction(fields, intake, base, date, start)
            cur.update(via=via, **({'session': session} if session else {}), recorded=now, rev=secrets.token_hex(8))
            old = next((x for x in corrections(intake) if x['page'] == cur['page']), None)
            same = old and all(
                old.get(k) == cur.get(k) for k in ('text', 'start')
            )  # the same words: nothing is lost, and a save whose answer never came can be pressed again
            if not same and fields.get('mark') is not None and fields['mark'] != (correction_mark(old) if old else ''):
                raise refusal(
                    f'the correction of PDF {cur["page"]} changed since the editor opened: nothing was saved',
                    f'The text of PDF {cur["page"]} changed since this page was loaded, so the correction was not saved. Copy your text, reload the page, then correct it again.',
                )
            gone = {**old, 'replaced': now} if old else None
        page = (cur or gone)['page']
        rv = intake.setdefault('review', {})
        ocrcover.recover(R, rv)
        # #215: the approval was of the text before this correction. #227: one that ended already gets this page on its list too; an
        # approved AI reading ends for this page alone, and the other pages keep theirs
        reset = ocrcover.note_change(
            rv,
            {
                'date': now,
                'page': page,
                'reviewer': cur['reviewer'] if cur else gone['removed_by'],
                'action': 'removed' if not cur else 'edited' if gone else 'saved',
            },
            [page],
        )
        ocrcover.close_readings(rv, [page], 'correction', now, ended_by=cur['reviewer'] if cur else gone['removed_by'])
        if str(page) in ((rv.get(G.HAW_OK) or {}).get('pages') or {}):
            hawaiian.end(rv, 'correction', now, ended_by=cur['reviewer'] if cur else gone['removed_by'])
        if gone:
            rv.setdefault(CORR_HISTORY, []).append(gone)
        rv[CORRECTIONS] = sorted(
            [x for x in corrections(intake) if x['page'] != page] + ([cur] if cur else []), key=lambda x: x['page']
        )
        if not rv[CORRECTIONS]:
            rv.pop(CORRECTIONS)
        back = (
            None if cur or reset else ocrcover.give_back(rv, rec, page, gone['removed_by'], now)
        )  # #224: never written into a PDF, so the approved text is what it was
        _store(
            R,
            intake,
            rec,
            lambda r: None,
            say,
            mirror=lambda r: mirror(intake, r),
            md=(lambda rec: _md_row(R, rec, *G.ocr_row(intake, rec), say))
            if back in ('approved', 'part') or reset and rv.get('ocr_text_approved')
            else (lambda rec: _md_row(R, rec, *G.approval_row(intake, rec), say))
            if reset or back
            else None,
        )
        return (cur or gone), rec

    return _locked(R, held, wait, 'ocr correction', go)


# ------------------------------------------------------------------ scanned pages that intake left without text (B1.1)
# Each needs a decision of its own (lib/ocrpages.py), which no verdict gives. Written like a verdict, under the same locks: intake.json's
# review.no_text_pages {page: {choice, picture, heading, reviewer, date, recorded, session, via, sheet, flags, rev}}, one that is changed or taken back goes to
# review.no_text_history. The text itself goes back on the page at the next apply (lib/prepinput.py), and is approved like any OCR text.
PICTURE_ONLY, TEXT_HERE, REPAIR = OP.CHOICES
OLDER = 'To correct this page, start a new run of the PDF.'


def can_restore(intake, page):
    return 'at' in prepinput.saved(intake, page) and editedocr.KEY not in intake


def no_text_flags(R, intake, digest=None, wo=None):
    from lib import notextflags

    if digest is None or wo is None:
        order, d = ocrcover.current_order(R, core.load(os.path.join(R, 'record.json')))
        digest, wo = digest or d, wo or order
    return notextflags.flags(intake, digest, wo, ocrcover.source_of(R))


def _unsaved(intake, page):
    """Why intake could not save the text it read on this page, or None."""
    return (prepinput.record(intake) or {}).get('failed') if prepinput.saved(intake, page).get('text') else None


def no_text(R, intake, digest=None, wo=None):
    """{pages: [{page, label, text, words, pieces, saved, problem, heading_ok, flags, sheet, decision, mark}], undecided, older} for the section; None without such a page.
    text: what OCR read on the page, None when it was not kept (an older run). saved: it can be put back. problem: why intake could not save it, or None.
    heading_ok: it is short enough to be read as one heading. flags: why the page has to be selected by itself.
    in_pdf: the current result has the text already. sheet: "Select all on this sheet" may select it. mark: sent back with a new decision, so that one made in another window meanwhile is never overwritten."""
    pages = OP.dropped(intake)
    if not pages:
        return None
    back = {
        x.get('page')
        for x in (
            ((core.load(os.path.join(R, 'record.json')) or {}).get('apply') or {}).get('restored_text') or {}
        ).get('pages')
        or []
        if isinstance(x, dict)
    }
    why, had, labels = no_text_flags(R, intake, digest, wo), OP.decisions(intake), printed(R)
    per = {x.get('page'): x for x in (intake.get('ocr') or {}).get('per_page') or [] if isinstance(x, dict)}
    out = []
    for p in pages:
        r, d = prepinput.saved(intake, p), had.get(p)
        n = r or per.get(p) or {}
        out.append(
            {
                'page': p,
                'label': labels.get(p),
                'text': r.get('text') if r else None,
                'words': n.get('words'),
                'pieces': n.get('tokens'),
                'saved': can_restore(intake, p),
                'problem': _unsaved(intake, p),
                'heading_ok': bool(r.get('text')) and not prepinput.too_long(r['text']),
                'in_pdf': p in back,
                'flags': why[p],
                'sheet': not why[p],
                'decision': {k: d.get(k) for k in ('choice', 'picture', 'heading', 'reviewer', 'date', 'sheet')}
                if d
                else None,
                'mark': (d or {}).get('rev') or '',
            }
        )
    return {
        'pages': out,
        'undecided': OP.undecided(intake),
        'by_hand': OP.with_choice(intake, REPAIR),
        'older': prepinput.record(intake) is None,
    }


def _page_list(v):
    ps = v if isinstance(v, list) else [v]
    if not ps or any(not isinstance(p, int) or isinstance(p, bool) for p in ps):
        raise refusal('pages: a list of PDF page numbers', 'Select a page first.')
    return sorted(set(ps))


def check_no_text(fields, intake, flags, date=None):
    """({page: decision}, the pages) as they will be recorded; raises ValueError with `page`. fields: {pages, choice, picture, heading, reviewer, sheet, one_by_one}.
    flags: no_text_flags(), worked out here on the server. A page with a reason in it is accepted only when the request names it in one_by_one: the person
    selected that page itself, with the reason shown. `sheet`: selected with "Select all on this sheet", which takes no such page at all."""
    pages = _page_list(fields.get('pages'))
    known = set(OP.dropped(intake))
    other = [p for p in pages if p not in known]
    if other:
        raise refusal(
            f'PDF {OP.span(other)}: not a page without OCR text',
            f'PDF {OP.span(other)} {"is" if len(other) == 1 else "are"} not in this list. Reload the page.',
        )
    choice = fields.get('choice')
    if choice not in OP.CHOICES:
        raise refusal(f'the choice is one of: {", ".join(OP.CHOICES)}', 'Choose what the page shows first.')
    who = one_line("the reviewer's name", fields.get('reviewer'), WHO_MAX, required=True)
    base = {'choice': choice, 'reviewer': who, 'date': date or datetime.date.today().isoformat()}
    if choice == PICTURE_ONLY:
        marked = [p for p in pages if flags.get(p, ['?'])]
        if fields.get('sheet') and marked:
            raise refusal(
                f'PDF {OP.span(marked)} cannot be selected with a sheet',
                f'PDF {OP.span(marked)} may show text. Compare {"it with its" if len(marked) == 1 else "each with its"} image and select {"it" if len(marked) == 1 else "each"} by itself. Nothing was recorded.',
            )
        alone = fields.get('one_by_one') if isinstance(fields.get('one_by_one'), list) else []
        left = [p for p in marked if p not in alone]
        if left:
            raise refusal(
                f'PDF {OP.span(left)} may show text and was not selected by itself',
                f'PDF {OP.span(left)} may show text. Compare {"it with its" if len(left) == 1 else "each with its"} image and select {"it" if len(left) == 1 else "each"} by itself. Nothing was recorded.',
            )
        return {
            p: {**base, 'sheet': bool(fields.get('sheet')), 'flags': list(flags.get(p) or [])} for p in pages
        }, pages
    if len(pages) != 1:
        raise refusal('one page at a time', 'Choose this for one page at a time.')
    p = pages[0]
    if choice == REPAIR:
        return {p: base}, pages
    if not can_restore(intake, p):
        if _unsaved(intake, p):
            raise refusal(
                f'PDF {p}: {_unsaved(intake, p)}',
                f'The text read on PDF {p} can\'t be put back: {_unsaved(intake, p)}. Choose "To add by hand".',
            )
        raise refusal(
            f'PDF {p}: no saved text to put back',
            f'No text was read on PDF {p}, so there is none to put back. Choose "To add by hand".'
            if prepinput.record(intake) and not prepinput.saved(intake, p).get('text')
            else f'The text read on PDF {p} is not in this copy. Add the text to the PDF by hand, then upload the edited copy.'
            if editedocr.KEY in intake
            else f'The text read on PDF {p} was not saved. {OLDER}',
        )
    if fields.get('picture') not in (OP.ONLY_TEXT, OP.MORE):
        raise refusal(
            'picture: only_text or more', 'Say what the page image shows: only this text, or more than this text.'
        )
    h = fields.get('heading', '')
    if h is not None and (isinstance(h, bool) or not isinstance(h, int) or not 1 <= h <= 6):
        raise refusal(
            'heading: 1 to 6, or null for paragraphs',
            'Say how this text should be read: as a heading, or as a paragraph.',
        )
    if h and prepinput.too_long(prepinput.saved(intake, p).get('text')):
        raise refusal(
            f'PDF {p}: {prepinput.LONG_HEADING}',
            f'The text on PDF {p} is too long for a heading: a heading holds at most {prepinput.PLAIN_WORDS} words. Choose paragraphs.',
        )
    return {p: {**base, 'picture': fields['picture'], 'heading': h}}, pages


def _same_choice(new: dict[str, Any] | None, had: dict[str, Any] | None) -> bool:
    """Whether a page has this very choice already, by the same person and for the same reasons shown. The day it was made stays then."""
    if not new or not had:
        return False
    return all(had.get(key) == value for key, value in new.items() if key != 'date')


NO_TEXT_FIELDS = (
    'pages',
    'choice',
    'picture',
    'reviewer',
    'marks',
    'one_by_one',
    'new_mark',
)  # what the page sends as is


def _new_mark(asked: Any, review: dict[str, Any]) -> str:
    """The mark of a new decision about a page without OCR text: the one that its window made up for this press (fields['new_mark']), so that the window
    knows its own save again when the answer was lost. Another one when it is no mark, or was used before."""
    used = {d.get('rev') for d in [*(review.get(OP.DECISIONS) or {}).values(), *(review.get(OP.DECISIONS_WERE) or [])]}
    if isinstance(asked, str) and re.fullmatch('[0-9a-f]{16}', asked) and asked not in used:
        return asked
    return secrets.token_hex(8)


def record_no_text(
    R: str,
    fields: dict[str, Any],
    via: str,
    held: bool = False,
    session: str | None = None,
    date: str | None = None,
    say: Callable[..., Any] = print,
    wait: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Record one decision for each page in fields['pages'], or take theirs back (fields['remove']). fields['marks'] {page: no_text()'s mark}: refused when a page's
    decision is another one by now. fields['new_mark']: see _new_mark(). The same locks as record(). Returns ({page: its decision, None when taken back}, record.json or None)."""
    R = os.path.abspath(R)

    def go(intake, rec):
        now = datetime.datetime.now().isoformat(timespec='seconds')
        rv = intake.setdefault('review', {})
        had = OP.decisions(intake)
        if fields.get('remove'):
            ps = _page_list(fields.get('pages'))
            who = one_line("the reviewer's name", fields.get('reviewer'), WHO_MAX, required=True)
            new = dict.fromkeys(ps)
            none = [p for p in ps if p not in had]
            if none:
                raise refusal(
                    f'PDF {OP.span(none)}: no decision to take back',
                    f'PDF {OP.span(none)} {"has" if len(none) == 1 else "have"} no decision to undo. Reload the page.',
                )
        else:
            new, ps = check_no_text(fields, intake, no_text_flags(R, intake), date)
            who = next(iter(new.values()))['reviewer']
        marks = fields.get('marks') if isinstance(fields.get('marks'), dict) else {}
        late = [p for p in ps if str(p) in marks and marks[str(p)] != ((had.get(p) or {}).get('rev') or '')]
        if late:
            raise refusal(
                f'the decision about PDF {OP.span(late)} changed since it was shown',
                f'The decision about PDF {OP.span(late)} changed since this page was loaded. Nothing was recorded. Reload the page to see it.',
            )
        fixed = [
            c['page']
            for c in corrections(intake)
            if c['page'] in new
            and (had.get(c['page']) or {}).get('choice') == TEXT_HERE
            and (new[c['page']] or {}).get('choice') != TEXT_HERE
        ]
        if fixed:
            raise refusal(
                f'PDF {OP.span(fixed)} has a correction',
                f'PDF {OP.span(fixed)} has a correction of this text. Select Remove correction first.',
            )
        new = {p: d for p, d in new.items() if not _same_choice(d, had.get(p))}
        if not new:  # sent again after an answer that was lost: the record has it
            return {p: had.get(p) for p in ps}, rec
        ocrcover.recover(R, rv)
        store = rv.setdefault(OP.DECISIONS, {})
        changed = []
        for p, d in new.items():
            old = store.pop(str(p), None)
            if old:
                rv.setdefault(OP.DECISIONS_WERE, []).append(
                    {'page': p, **old, **({'replaced': now} if d else {'removed': now, 'removed_by': who})}
                )
            if d:
                store[str(p)] = {
                    **{k: v for k, v in d.items() if v is not None},
                    'recorded': now,
                    'via': via,
                    **({'session': session} if session else {}),
                    'rev': _new_mark(fields.get('new_mark'), rv),
                }
            if (old or {}).get('choice') == TEXT_HERE or (d or {}).get('choice') == TEXT_HERE:
                changed.append(p)
        if not store:
            rv.pop(OP.DECISIONS)
        # the page has text now that no one approved, or no longer has it: an approval of every page, or one that names this page, ends for it
        if changed:
            ocrcover.note_change(
                rv,
                {
                    'date': now,
                    'action': 'text asked for'
                    if any((new[p] or {}).get('choice') == TEXT_HERE for p in changed)
                    else 'text no longer asked for',
                    'reviewer': who,
                    **({'session': session} if session else {}),
                },
                changed,
            )
        _store(
            R,
            intake,
            rec,
            lambda r: None,
            say,
            mirror=lambda r: mirror(intake, r),
            md=lambda rec: _md_row(R, rec, *(G.approval_row(intake, rec) or (True, 'no OCR text to approve')), say),
        )
        return {p: (rv.get(OP.DECISIONS) or {}).get(str(p)) for p in ps}, rec

    return _locked(R, held, wait, 'ocr page decision', go)


def attached(rec):
    """{page: the corrected text's fingerprint} of the corrections the current result carries (record.json
    apply.ocr_corrections, apply.py's log), or {} before the run finishes."""
    return {
        x['page']: x.get('text_sha256')
        for x in (((rec or {}).get('apply') or {}).get('ocr_corrections') or {}).get('pages') or []
        if isinstance(x, dict) and x.get('attached') and isinstance(x.get('page'), int)
    }


# why the last apply didn't attach a correction, for the page (apply.py CORR_WHY has the log's wording)
LEFT_WHY = {
    'no_text': 'this page has no OCR text a correction can be attached to',
    'other_text': "this page's OCR text is not the text the correction was made from",
    'not_ocr_text': 'it changes text that is not OCR text in this PDF, such as a running head or a page number that is hidden from screen readers',
    'not_certain': 'it changes a word that cannot be matched to the OCR text with certainty',
    'not_followed': "this page's OCR text is stored in a way that does not allow single words to be changed safely",
}
# and what can help, each its own (#224; apply.py CORR_DO): saving it again changes nothing on a page that is refused every time
LEFT_DO = {
    'no_text': 'Correcting it again does not help. Select <b>Remove correction</b>.',
    'not_ocr_text': 'Select <b>Edit the correction</b>, put that text back as it was and save the rest again, or select <b>Remove correction</b> to leave the page as it is.',
    'not_certain': 'Select <b>Edit the correction</b>, put that word back as it was and save the rest again, or select <b>Remove correction</b> to leave the page as it is.',
    'not_followed': 'Correcting it again does not help. Select <b>Remove correction</b>, and list the page as one to repair outside this app.',
}
LEFT_DO_ANY = 'Compare it with the page image, then select <b>Edit the correction</b> to save it again, or <b>Remove correction</b> to leave the page as it is.'


def left_why(rec, page):
    """(why, what to do) for a correction the last apply left out."""
    x = next(
        (
            x
            for x in (((rec or {}).get('apply') or {}).get('ocr_corrections') or {}).get('pages') or []
            if isinstance(x, dict) and x.get('page') == page
        ),
        {},
    )
    return left_words(x.get('reason'), x.get('word'))


def left_words(reason, word=None):
    """word: the one the correction could not be placed on (#224), as the box showed it when it opened."""
    named = (
        f' (the text the correction started from has "{word}" there)'
        if word and reason in ('not_certain', 'not_ocr_text')
        else ''
    )
    return LEFT_WHY.get(reason, "the correction did not fit this page's OCR text") + named, LEFT_DO.get(
        reason, LEFT_DO_ANY
    )


# ------------------------------------------------------------------ the page's OCR Text section
def differ(cer, other=''):
    """A character error rate in words, against `other` when given; it can pass 100% when the two texts hardly match."""
    return (
        f'{cer:.0%} of its characters differ' + (f' from {other}' if other else '')
        if cer < 1
        else 'almost none of its characters match' + (f' {other}' if other else '')
    )


def plain_reason(t):
    """Why the layer test could not score a page, in plain words (intake's own reason, with its terms replaced)."""
    r = str(t.get('reason') or 'no reason recorded')
    if r.startswith('Tesseract model'):
        return 'the OCR language needed to check it is not installed on this computer'
    if t.get('marks'):
        return "a new OCR scan missed the accent marks that the book's existing OCR text has, so the two cannot be compared fairly"
    return r.replace('in the OCR layer', 'in its OCR text').replace('Greek letters', 'Greek letters on it')


def choice_name(code):
    """An OCR language setting (e.g. jpn+eng) by name ("Japanese and English"); codes with no name are left out."""
    return and_list(
        [
            n
            for n in (
                (NAMES | LATIN_NAMES).get(c)
                for c in dict.fromkeys(x.replace('_vert', '') for x in str(code or '').split('+') if x)
            )
            if n
        ]
    )


def choice_words(intake):
    """Review 08 C5: the language a person chose at intake's CJK stop (intake.json reocr_choice), in plain words; None for
    no choice or a Keep (layer_words says that one)."""
    rc = intake.get('reocr_choice') or {}
    if not rc.get('answer') or rc['answer'] == 'keep':
        return None
    n, sp = len(rc.get('pages') or []), rc.get('stop_pages') or []
    return (
        f'{rc.get("by") or "A person"} chose {choice_name(rc["answer"]) or "a language"} at intake'
        + (f' on {_day(rc.get("when"))}' if rc.get('when') else '')
        + (
            f", after a check read Chinese, Japanese or Korean characters on PDF {and_list([str(p) for p in sp])} that the book's existing OCR text lacked"
            if sp
            else ''
        )
        + f': the {n} page{"" if n == 1 else "s"} with OCR text {"was" if n == 1 else "were"} read again in it ("Language of the Scanned Pages").'
    )


def layer_words(ol):
    """The intro's sentence on a flagged existing OCR layer (the review.md wording, ocr_layer_finding, stays as it is)."""
    scored, sample, v = ol.get('scored'), ol.get('sample'), ol.get('verdict')
    on = f' on {scored} of {sample} sample pages' if scored is not None and sample else ''
    if v in ('doubtful', 'unusable'):
        s = (
            f'The book came with existing OCR text. During intake it was compared with a new OCR scan{on}: it looks {v}'
            + (
                f' ({"about " if ol["median_cer"] < 1 else ""}{differ(ol["median_cer"])})'
                if ol.get('median_cer') is not None
                else ''
            )
            + '.'
        )
    elif v == 'not enough pages scored':
        s = 'The book came with existing OCR text, which could not be checked during intake: ' + (
            f'only {scored} of {sample} sample pages could be compared with a new OCR scan.'
            if scored is not None and sample
            else 'too few sample pages could be compared with a new OCR scan.'
        )
    else:
        s = 'The book came with existing OCR text.'
    if ol.get('diacritics'):
        s += ' It is missing accent marks on letters (ex. ā, ō) that a new OCR scan found.'
    ck = ol.get('cjk_kept') or {}
    if ck.get('pages'):  # review 09 M-A: a Keep at the CJK stop is not an approval of the text
        ps = ck['pages']
        one = len(ps) == 1
        who = (f'{ck["by"]} kept' if ck.get('by') else 'A person kept') + (
            f' it on {_day(ck.get("at"))}'
            if one and ck.get('at')
            else f' them on {_day(ck.get("at"))}'
            if ck.get('at')
            else (' it' if one else ' them')
        )
        s += (
            f' On PDF {and_list([str(p) for p in ps])}, a check read Chinese, Japanese or Korean characters on the page '
            f"{'image' if one else 'images'} that the book's existing OCR text lacks. {who} as {'it is' if one else 'they are'}, before "
            f'this review ("Keep the existing OCR text"). Compare {"this page" if one else "these pages"} with {"its image" if one else "their images"}: '
            f'if {"it holds" if one else "they hold"} such text, it is not in the OCR text, and the page reaches the AI as a picture.'
        )
    return s


def marks_words(m, linked=None):
    """#71: the OCR section's sentence on accent marks the book's OCR text lacks (glance.marks_missing), in plain words;
    the page puts a link to each of `linked` (the affected pages the section lists) after it."""
    on = f'On {G.marks_sample(m)} checked during intake' if m.get('sample') else 'On the pages checked during intake'
    if m['per_100'] >= 100:
        s = (
            f"{on}, a new OCR scan found {m['ocr']} letters with accent marks (ex. ā, ǐ), and the book's existing OCR text has none "
            'of them.'
        )
    else:
        s = (
            f'{on}, about {m["per_100"]} of every 100 letters with accent marks (ex. ā, ǐ) that a new OCR scan found are '
            f"missing from the book's existing OCR text ({m['ocr']} found, {m['layer']} in the text)."
        )
    return (
        s
        + ' A screen reader says those words without their accents, there and most likely on the other pages. Correct the '
        'text before approving it; until then, record Not Approved or Sent to a Language Reader.'
        + (' Pages with missing accent marks:' if linked else '')
    )


def marks_not_compared(ol):
    """#224: the sample pages whose accent marks intake did not compare, each with its reason, in one sentence; None when there is no
    such page. Intake counts the marks of a page only where the letters of the two texts agree (marked_vowels_ocr in its row)."""
    by = {}
    for t in (ol or {}).get('pages') or []:
        if not isinstance(t, dict) or 'marked_vowels_ocr' in t or not isinstance(t.get('page'), int):
            continue
        r = str(t.get('reason') or '')
        why = (
            'too little text'
            if r.startswith('only ')
            else 'math on the page'
            if r.startswith('math')
            else 'the OCR language needed is not installed on this computer'
            if r.startswith('Tesseract model')
            else 'text in Chinese, Japanese or Korean'
            if t.get('script') in ('kana', 'hangul', 'han')
            else 'the existing OCR text differs too much from the new OCR scan'
            if t.get('script') == 'latin' and t.get('cer') is not None
            else None
        )
        if why:
            by.setdefault(why, []).append(t['page'])  # a row that doesn't say why is left out: never a guess
    return (
        (
            'Accent marks were not compared on '
            + and_list([f'PDF {and_list(sorted(ps))} ({why})' for why, ps in by.items()])
            + '.'
        )
        if by
        else None
    )


def _day(v):
    """An ISO date and time as people read it ("November 15, 2026"); lib/dates.py."""
    from lib import dates

    return dates.day(v)


def ship_line(rec, R=None):
    """What "Ready to ship?" says now, and its OCR line, from a record's glance; None without a record. R: the run, for what a stored glance doesn't
    know (release/, and an approval read for what it was given for: rec is then ocrcover.current's)."""
    g = (rec or {}).get('glance') or {}
    if R and g.get('ship'):
        from lib import release as REL

        try:
            g = G.with_release(g, rec, REL.load(R, rec))
        except (KeyError, TypeError, ValueError, OSError):
            pass  # a record without the rest of a glance: as stored
    ocr = next((x for x in g.get('ship') or [] if x.get('what') == 'OCR text approved'), None)
    return {'ready': bool(g.get('ready')), 'ocr': (ocr or {}).get('text')} if g else None


def approval_ended(intake):
    """#227: an approval that ended because the finished PDF holds other text: {when, reviewer, pages, why (one sentence)}, or None."""
    r = ((intake or {}).get('review') or {}).get(RESET)
    if (
        not isinstance(r, dict)
        or r.get('action') not in (ocrcover.TEXT_CHANGED, ocrcover.LEFT_OUT)
        and not r.get('more')
    ):
        return None
    w = G.ocr_ended_words(r)
    return {
        'when': r.get('date'),
        'reviewer': (r.get('approved') or {}).get('reviewer'),
        'pages': r.get('pages') or [],
        'why': w[:1].upper() + w[1:] + '.',
    }


def finished_text(R, n):
    """#227: page n's text in the finished PDF as a reader gets it (lib/ocrtext: spoken text included), or None when nothing is finished or it
    is the text intake left. The section's own text is the run's input, so without this a person approves text they can't see."""
    pdf = ocrcover._result(R, core.load(os.path.join(R, 'record.json')))
    src = ocrcover.source_of(R)
    if not pdf or not os.path.isfile(src):
        return None
    from lib import ocrtext

    with ocrtext.Reader(pdf) as a, ocrtext.Reader(src) as b:
        if not 1 <= n <= min(len(a), len(b)):
            return None
        x = a.page(n)
        return None if ocrtext.same(x, b.page(n)) else x['show']


def section(R, digest=None, wo=None):
    """The OCR Text section's data for run folder R, or None when the book needs no OCR approval. digest and wo (the
    work order, for its OCR-word readings) are optional: without them the section lists no OCR words."""
    from . import sessions as S

    intake = editedocr.intake_of(R)
    if not intake or not needed(intake):
        return None
    rec = core.load(os.path.join(R, 'record.json'))
    o = intake.get('ocr') or {}
    ol = intake.get('ocr_layer_test') or {}
    cj = intake.get('cjk_probe') or {}
    added = G.with_ocr_text(intake)
    flagged = ocr_layer_flagged(intake)
    asked = OP.with_choice(intake, TEXT_HERE)
    words = {p['page']: p for p in o.get('per_page') or [] if isinstance(p, dict)}
    junk = o.get('junk') or {}
    tested = {p.get('page'): p for p in ol.get('pages') or []}
    vertical = set((cj.get('vertical_trial') or {}).get('vertical_pages') or [])
    spreads = set(((intake.get('spreads') or {}).get('pages')) or [])
    readings = {w.get('id'): w.get('reads') for w in (wo or {}).get('ocr_words') or [] if isinstance(w, dict)}
    by_page = {}
    for w in (digest or {}).get('ocr_words') or []:
        for p in w.get('pages') or []:
            by_page.setdefault(p, []).append(
                {'id': w['id'], 'text': w.get('text'), 'count': w.get('count'), 'reads': readings.get(w['id'])}
            )
    for w in (wo or {}).get('ocr_places') or []:  # one place read otherwise than its form
        if ocrwords.as_its_form(w, readings):
            continue
        by_page.setdefault(w['page'], []).append(
            {'id': w['id'], 'text': w['text'], 'count': 1, 'reads': w['reads'], 'key': 'ocr_places'}
        )

    math = math_pages(rec)
    marked = intakerows.page_notes(intake, math)  # #227

    # in plain words for library staff (no file names, codes or tool names); examples after "ex."
    def findings(p):
        f = []
        if p in added:
            w = words.get(p) or {}
            if w.get('words') is not None:
                f.append(f'{w["words"]:,} words read by OCR')
            j = junk.get(str(p)) or {}
            if j.get('junk'):
                f.append(
                    f'{j["junk"]} of {j.get("tokens")} words and symbols look like junk ({j.get("share", 0):.0%})'
                    + (', ex. ' + ' '.join(j.get('examples')[:6]) if j.get('examples') else '')
                )
            n = (cj.get('cjk_characters') or {}).get(str(p))
            if n:
                f.append(f'{n:,} Chinese, Japanese or Korean characters')
        if flagged and p in tested:
            t = tested[p]
            if t.get('verdict') == 'not scored':
                f.append(f"the book's existing OCR text could not be checked on this page: {plain_reason(t)}")
            elif t.get('verdict'):
                f.append(
                    f"the book's existing OCR text looks {t['verdict']}"
                    + (f' ({differ(t["cer"], "a new OCR scan")})' if t.get('cer') is not None else '')
                )
            if t.get('marked_vowels_ocr'):
                f.append(
                    f"{t['marked_vowels_ocr']} letters with accent marks (ex. ā, ō) in a new OCR scan, {t.get('marked_vowels_layer') or 0} in the book's existing OCR text"
                )
            if t.get('confident_words_missing'):
                f.append(
                    f"{t['confident_words_missing']:.0%} of the words confidently recognized by a new OCR scan are missing from the book's existing OCR text"
                )
        kc = ((ol.get('cjk_kept') or {}).get('counts') or {}).get(str(p))
        if p in ((ol.get('cjk_kept') or {}).get('pages') or []):
            f.append(
                'kept at the Chinese, Japanese or Korean check'
                + (
                    f": {kc['cjk_characters']} such characters read on the image, none in the book's existing OCR text"
                    if isinstance(kc, dict) and kc.get('cjk_characters') is not None
                    else ''
                )
            )
        if p in vertical:
            f.append('text set vertically')
        if p in spreads:
            f.append('two printed pages on this PDF page')
        return f + marked.get(p, [])

    pages = shown_pages(intake, math)
    lang, lang_why = text_lang(intake)
    av = (intake.get('review') or {}).get('ocr_text_approved')
    what = []
    if len(added) > len(asked):
        names = language_names(intake)
        n_ = len(added) - len(asked)
        what.append(
            f'During intake, OCR added text to {n_} page{"s" if n_ != 1 else ""}'
            + (f', read as {and_list(names)}' if names else '')
            + '.'
        )
    if flagged:
        what.append(layer_words(ol))
    if choice_words(intake):
        what.append(choice_words(intake))  # review 08 C5
    pics = o.get('image_pages_without_text') or []
    if pics:
        shown = pics[:12] + ([f'{len(pics) - 12} more'] if len(pics) > 12 else [])
        what.append(
            f'PDF {and_list(shown)} {"is a scanned page" if len(pics) == 1 else "are scanned pages"} without OCR text: a person decides about {"it" if len(pics) == 1 else "each"}.'
        )
    if asked:
        what.append(f'The OCR text read on PDF {and_list(asked)} was asked for by a person.')
    snaps = (
        [{'session': s['id'], 'verdict': s.get('ocr_verdict')} for s in S.read_all(R)[0] if 'ocr_verdict' in s]
        if rec
        else []
    )  # one that can't be read: its snapshot isn't shown
    mm = G.marks_missing(intake) if flagged else None  # #71: links only to affected pages the section lists
    linked = [p for p in mm['pages'] if p in pages] if mm else []
    marks = {'text': marks_words(mm, linked), 'pages': linked, 'not_compared': marks_not_compared(ol)} if mm else None
    done = attached(rec)  # #210: what the current result carries
    read = {x.get('page') for x in (wo or {}).get('page_readings') or [] if isinstance(x, dict)}
    waiting, left_out = map(
        set, G.corrections_waiting(intake, rec) if rec else ((), ())
    )  # left_out: the last apply left these out: corrected again
    whole = {
        x.get('page')
        for x in ((rec or {}).get('apply') or {}).get('page_readings') or []
        if isinstance(x, dict) and x.get('checked_draft')
    }

    def redo(
        c,
    ):  # #224: when a correction that took the place of the AI's readings, removed and made again, would start from them
        return (
            {}
            if c.get('start') or c['page'] in whole
            else {'redo': 'draft' if rec is None else 'finish' if c['page'] in done else 'now'}
        )

    fixes = [
        {k: c.get(k) for k in ('page', 'text', 'reviewer', 'date', 'session')}
        | {
            'attached': done.get(c['page']) == c.get('text_sha256') and c['page'] not in waiting,
            'left_out': c['page'] in left_out,
            **(dict(zip(('why', 'do'), left_why(rec, c['page']))) if c['page'] in left_out else {}),
            'ai_reading': c['page'] in read,
            'from_finished': bool(c.get('start')),
            **redo(c),
            'mark': correction_mark(c),
        }
        for c in corrections(intake)
    ]  # from_finished: only what differs from the finished PDF's text, or the draft's, is the person's (#224)
    now = ocrcover.current(R, rec, intake) if rec else None  # #227: the record as the approval in it stands now
    past = G.ocr_not_covered(now['intake'], rec) if rec else None
    note = (
        None
        if past
        else G.ocr_note_words(((now['intake'].get('review') or {}) if rec else {}).get('ocr_text_approved') or av)
    )
    return {
        'what': what,
        'pages': [
            {
                'page': p,
                'source': 'intake OCR' if p in added else 'existing OCR layer',
                'findings': findings(p),
                'words': by_page.get(p, []),
                **({'ai_reading': True} if p in read else {}),
            }
            for p in pages
        ],
        'no_text': no_text(R, intake, digest, wo),  # B1.1
        'corrections': fixes,
        'ai_read': sorted(p for p in read if isinstance(p, int)),
        'showable': showable_pages(intake),
        'flagged': flagged,
        'words_by_page': {
            str(p): ws for p, ws in by_page.items() if p in set(showable_pages(intake)) - set(pages)
        },  # for Show Another Page
        'check': to_check(R, intake),
        'languages': languages(intake, listed_pages(intake)),
        'lang': lang,
        'lang_why': lang_why,
        'current': av if isinstance(av, dict) else None,
        'reset': G.ocr_reset_words((intake.get('review') or {}).get(RESET)),
        'history': [h for h in (intake.get('review') or {}).get('history') or [] if isinstance(h, dict)],
        'since': ocrcover.since_pages(
            (now['intake'] if rec else intake).get('review') or {}
        ),  # #224: the pages whose cards list the words changed since the approval
        'approval_ended': approval_ended(intake),
        'approval_note': f'This approval was {note}.' if note else None,  # #227: review/ocrcover.py
        'not_covered': G.not_covered_text(past)
        if past
        else None,  # #227: shown in place of the verdict while this PDF holds text it doesn't cover; `current` stays the verdict on record
        **live_or_current(
            R, intake, rec
        ),  # #227: the replaced words (from the result or the trial run), the readings to choose about (#119 4b), and their mark
        'replaced_notice': G.ocr_replaced_notice(intake),
        'missing': [m[0].upper() + m[1:] + '.' for m in G.ocr_missing(now['intake'] if rec else intake, rec)],
        **pages_open(R, intake, rec),  # #227: which pages the next verdict has to name
        'cjk_unplaced': cjk_unplaced(rec),  # #227: readings attached in part, to look at: no approval
        'marks': marks,  # #71: the estimate, and links to its pages
        'snapshots': snaps,
        'finished': rec is not None,
        'ship': ship_line(now, R),
        'verdicts': list(VERDICTS),
        'limits': {'reviewer': WHO_MAX, 'reason': REASON_MAX, 'to': TO_MAX, 'text': TEXT_MAX},
    }


def pages_open(R, intake, rec):
    """#227: what the page says beside "Pages" as a person types: {requires: the pages that require approval, stands: those an approval still covers
    beside a verdict on others, listed: the pages whose language is known here (language_pages), foreign: {listed page: the names of its non-Latin languages}}, the first three as page numbers in order, open_name:
    what an approval that leaves pages open is called in place of "Approved", labels: {page: its printed number, where it differs}, and lines: the
    current verdict, a line for each part (glance.verdict_lines)."""
    need, open_ = OP.required(intake), OP.left(intake)
    try:
        stands = (
            ocrcover.kept(R, intake, rec)[1] & need
            if OP.verdict_of(intake) or G.ended_approval(intake.get('review') or {})
            else set()
        )
    except Exception:
        stands = set()  # it can't be worked out: the page then promises nothing
    said = {p: languages(intake, [p]) for p in listed_pages(intake)}
    return {
        'labels': {str(p): x for p, x in printed(R).items() if str(x) != str(p)},
        'lines': G.verdict_lines(intake),
        'requires': sorted(need),
        'listed': sorted(said),
        'stands': sorted(stands),
        'open_name': G.left_name(OP.verdict_of(intake), open_) if open_ else None,
        'foreign': {str(p): x['names'] for p, x in said.items() if x['non_latin']},
    }


class Text:
    """Page texts of the PDF the run worked on (its input: _intake/intake.pdf for intake runs; the OCR text as intake left it,
    which apply.py rewrites only by the logged corrections and readings, #215), read with pdfplumber, one open document, one page at a time, each read once: as the
    section shows it (extract_text), and in drawing order for a correction (flow: lib/ocrfix.flow, #210; its `base`)."""

    def __init__(self, pdf):
        self.pdf, self.doc, self.cache, self.flows, self.lock = pdf, None, {}, {}, threading.Lock()

    def _read(self, n):
        if self.doc is None:
            sys.path.insert(0, core.HERE)
            from lib import plumb_fix  # noqa: F401  (before pdfplumber reads a page)
            import pdfplumber

            self.doc = pdfplumber.open(self.pdf)
        p = self.doc.pages[n - 1]
        try:
            self.cache[n], self.flows[n] = p.extract_text() or '', ocrfix.flow(p.chars)
        finally:
            p.close()

    def _saved(self, n):
        """B1.1: (text, flow) of a page without text whose saved text a person asked for: what the next apply puts back. Looked up each time, as the decision can
        change while this is open; None for every other page."""
        d = os.path.dirname(os.path.abspath(self.pdf))
        p = os.path.join(d, 'intake.json')
        if os.path.basename(self.pdf) != 'intake.pdf' or not os.path.isfile(p):
            return None
        j = core.load(p)
        if n not in prepinput.chosen(j) or n not in OP.dropped(j):
            return None
        sha = (prepinput.record(j) or {}).get('sha256')
        if (n, sha) not in self.cache:
            self.cache[(n, sha)] = prepinput.page_text(self.pdf, j, n)
        return self.cache[(n, sha)]

    def __call__(self, n):
        with self.lock:
            got = self._saved(n)
            if got:
                return got[0]
            if n not in self.cache:
                self._read(n)
            return self.cache[n]

    def flow(self, n):
        with self.lock:
            got = self._saved(n)
            if got:
                return got[1]
            if n not in self.flows:
                self._read(n)
            return self.flows[n]

    def close(self):
        if self.doc is not None:
            self.doc.close()
