"""webapp/lang.py: "Language of the Scanned Pages" (#45 D4, part 1 of #37, intake: suggest the OCR language; Patrick,
2026-11-06). New Run and New Batch no longer ask for an OCR language: "Get the estimate" runs run_api.sh with ASK_LANG=1,
which stops (exit 4) before any OCR when pages need it, leaving intake.py --languages's _intake/languages.json. The run
page (or the PDF's row on the batch page) then asks, with intake's suggestion preselected and its evidence in plain words:

    kana → Japanese, Hangul → Korean, Vietnamese letters → Vietnamese, Latin only → English;
    Han characters with no kana, or more than one CJK script: nothing preselected (Japanese and Chinese are never
    guessed: a person picks Chinese (Traditional), Chinese (Simplified) or Japanese).

The full intake still checks every page to be OCR'd for Chinese, Japanese or Korean text: when it finds some and the
chosen language has no CJK pack, the PDF stops as before (intake.json, "OCR language needed"), and the same question comes
back with that evidence, offering only the CJK languages.

An answer of English leaves OCR_LANG unset (English is intake's own default), so the run is exactly what it was before
this question existed; any other answer sets OCR_LANG. The catalogue language (part 2 of #37) is not read here.
"""

import os, re, json, threading
from lib import intakerows, reread
from . import books as BK

_PREVIEW_LOCK = threading.Lock()  # pypdfium2 is not thread-safe across parallel preview requests

CJK = ('chi_tra', 'chi_sim', 'jpn', 'kor')
KEEP = 'keep'  # #121: "Keep the existing OCR text", the default answer to a re-OCR question
KEEP_FILE = 'reocr_choice.json'  # _intake/<this>: the person kept the existing OCR text (the question goes)
CJK_KEEP_FILE = 'cjk_keep.json'  # review 06 H1: _intake/<this>: pages kept at intake's CJK stop, by whom, when
SCRIPT_WORDS = {
    'kana': 'Japanese',
    'hangul': 'Korean',
    'han': 'Han characters',
    'Latin': 'Latin script',
    'Japanese': 'Japanese',
    'Hiragana': 'Japanese',
    'Katakana': 'Japanese',
    'Korean': 'Korean',
    'Hangul': 'Korean',
    'Han': 'Han characters',
    'HanS': 'Han characters',
    'HanT': 'Han characters',
    'Cyrillic': 'Cyrillic script',
    'Greek': 'Greek script',
    'Arabic': 'Arabic script',
    'Hebrew': 'Hebrew script',
    'Devanagari': 'Devanagari script',
    'Thai': 'Thai script',
}

HAN_RE = re.compile(r'Han characters?')
HAN_SAYS = ' (used in Chinese, and as kanji in Japanese and hanja in Korean)'


def _load(p):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _n(k, one, many=None):
    return f'{k:,} {one if k == 1 else (many or one + "s")}'


def evidence(lj):
    """intake.py --languages's counts, in plain words."""
    e = lj.get('evidence') or {}
    out = []
    tl = e.get('text_layer') or {}
    if tl.get('kana'):
        out.append(f"The PDF's text holds {_n(tl['kana'], 'Japanese kana character')}.")
    if tl.get('hangul'):
        out.append(f"The PDF's text holds {_n(tl['hangul'], 'Korean (Hangul) letter')}.")
    if tl.get('han'):
        out.append(f"The PDF's text holds {_n(tl['han'], 'Han character')}.")
    if (e.get('vietnamese_letters') or 0) >= 50:
        out.append(f"The PDF's text holds {_n(e['vietnamese_letters'], 'Vietnamese letter')}.")
    if tl.get('latin') and not any(tl.get(k) for k in ('kana', 'hangul', 'han')) and lj.get('found') != 'other':
        out.append("The PDF's text is in Latin letters.")
    ss, n = e.get('scan_scripts') or {}, e.get('sampled_scans') or 0
    if n:
        seen = {}
        for k, v in ss.items():
            seen[SCRIPT_WORDS.get(k, k)] = seen.get(SCRIPT_WORDS.get(k, k), 0) + v
        none = e.get('scans_with_no_text') or 0
        told = sum(seen.values())
        parts = [f'{v} look{"s" if v == 1 else ""} like {k}' for k, v in sorted(seen.items(), key=lambda x: -x[1])]
        if n - none - told > 0:
            parts.append(
                f"{n - none - told} {'has' if n - none - told == 1 else 'have'} text whose script couldn't be told"
            )
        if none:
            parts.append(f'{none} {"has" if none == 1 else "have"} no text to read (a picture or a cover)')
        out.append(f'Of the {_n(n, "scanned page")} checked, ' + '; '.join(parts) + '.')
    to = e.get('text_other_scripts') or {}
    if sum(to.values()) >= 50:
        out.append(
            "The PDF's text holds "
            + ', '.join(f'{_n(v, k.title() + " letter")}' for k, v in sorted(to.items(), key=lambda x: -x[1])[:3])
            + '.'
        )
    if lj.get('found') == 'other':
        out.append('A script other than Latin was found, so the language is asked rather than taken as English.')
    if lj.get('han_only'):
        out.append(
            "Han characters with no Japanese kana can be Chinese or Japanese, so the language isn't chosen for you."
        )
    for i, t in enumerate(out):  # round 34 (Patrick): the first mention says what Han characters are
        if HAN_RE.search(t):
            out[i] = HAN_RE.sub(lambda m: m.group(0) + HAN_SAYS, t, count=1)
            break
    return out


def stopped_to_ask(j):
    """An estimate job that stopped to ask the language (run_api.sh ASK_LANG=1, exit 4)."""
    return (
        bool(j)
        and j.get('kind') in ('estimate', 'batch-estimate')
        and j.get('status') == 'failed'
        and j.get('exit') == 4
    )


def asks(R, rd=None):
    """'cjk' (intake's CJK stop), 'first' (languages.json: pages need OCR, before intake), or None, from the folder alone
    (the home page's cached rows). A 'first' is a question only while the run's latest estimate stopped to ask
    (stopped_to_ask): the home page checks that against the jobs, question() too, so a later failure is never hidden.
    rd: the row's JSON reader (home.py reader)."""
    rd = rd or _load
    ij = rd(os.path.join(R, '_intake', 'intake.json'))
    if ij:
        return (
            'cjk'
            if ij.get('status') == 'stopped'
            and any(f.get('what') == 'OCR language needed' for f in ij.get('flags') or [])
            else 'reocr'
            if reocr_stopped(R, ij) or reocr_pending(R, ij)
            else None
        )
    if os.path.isfile(os.path.join(R, 'record.json')):
        return None
    lj = rd(os.path.join(R, '_intake', 'languages.json')) or {}
    return 'first' if lj.get('needs_ocr') and lj.get('ask', True) else None  # ask: the language matters (intake.py)


def question(s, R, js=None, nm=None):
    """The question for a run folder, or None: {kind: first | cjk | reocr, pages, choices: [[value, name]], suggested, evidence}
    (a reocr question from intake's stop also carries stopped: True, and offers only the CJK languages).
    js: the run's jobs (oldest first); a 'first' question needs its latest estimate to have stopped to ask (exit 4).
    nm: the request's names snapshot, which asks Tesseract for its languages once per request (#93, review 04 M-A); the
    languages are asked only for a question there is (most runs have none), never before the checks that return None."""

    def choices_():
        return [list(c) for c in BK.ocr_choices(nm.langs() if nm else BK.installed_langs(s))]

    if js is None:
        from . import jobs

        Ra = os.path.abspath(R)
        js = [j for j in jobs.all_jobs(s['jobs']) if j.get('dir') == Ra]
    ij = _load(os.path.join(R, '_intake', 'intake.json'))
    if ij:
        if reocr_stopped(R, ij):  # review 04 H2: CJK under an OCR layer that lacks it stops the run
            choices = choices_()
            n = ((ij.get('triage') or {}).get('counts') or {}).get('ocr-layer')
            fd = cjk_found(R, ij)
            prev = preview_entries(s, R, 'reocr', ij=ij, found=fd, js=js)
            cj = [c for c in choices if any(x in c[0] for x in CJK)]
            q = {
                'kind': 'reocr',
                'stopped': True,
                'pages': n,
                'choices': [[KEEP, 'Keep the existing OCR text']]
                + cj,  # review 06 H1; review 10 F7: CJK languages only
                'suggested': None,
                'found': fd,
                'evidence': stop_evidence(ij, fd) + ([] if cj else [NO_CJK]),
            }
            if only_weak(fd):
                q['weak'] = True  # #227: the pages "may show" such text
            o = reread_offer(ij)
            if o and cj:
                q['reread'] = o
            notes = unsure(ij, choices=offered(q['choices']))
            if notes:
                q['unsure'] = notes
            if prev:
                q['preview'] = prev
            return q
        f = next((f for f in ij.get('flags') or [] if f.get('what') == 'OCR language needed'), None)
        if ij.get('status') != 'stopped' or not f:
            if not reocr_pending(R, ij):
                return None
            rs = ij['reocr_suggested']
            n = ((ij.get('triage') or {}).get('counts') or {}).get('ocr-layer')
            ev = (
                ['The page images show accents or other marks that the existing OCR text lacks.']
                if 'diacritics' in rs.get('why', [])
                else []
            ) + (
                ['The page images show Chinese, Japanese or Korean text that the existing OCR text lacks.']
                if 'cjk' in rs.get('why', [])
                else []
            )
            return {
                'kind': 'reocr',
                'pages': n,
                'choices': [[KEEP, 'Keep the existing OCR text']] + choices_(),
                'suggested': KEEP,
                'evidence': ev,
            }
        choices = choices_()
        cj = [c for c in choices if any(x in c[0] for x in CJK)]
        pages = f.get('pages') or []
        prev = preview_entries(s, R, 'cjk', ij=ij, js=js)
        notes = unsure(ij, choices=offered(cj or choices))
        q = {
            'kind': 'cjk',
            'pages': len((ij.get('plan') or {}).get('ocr_pages') or []) or None,
            'choices': cj or choices,
            'suggested': None,
            **({'unsure': notes} if notes else {}),
            'evidence': [
                f'Chinese, Japanese or Korean text was found on {"page" if len(pages) == 1 else "pages"} {", ".join(map(str, pages[:12]))}'
                + (' and others' if len(pages) > 12 else '')
                + ' of the pages to be read by OCR, so a language with those characters is needed.',
                'Chinese and Japanese are never guessed: choose the one the PDF is in.',
            ],
        }
        if prev:
            q['preview'] = prev
        return q
    lj = _load(os.path.join(R, '_intake', 'languages.json'))
    if not lj or not lj.get('needs_ocr') or not lj.get('ask', True):
        return None
    est = [j for j in js if j.get('kind') in ('estimate', 'batch-estimate')]
    if not est or not stopped_to_ask(est[-1]):
        return None  # answered since, and that estimate failed otherwise
    sug = lj.get('suggestion')
    choices = choices_()
    sug_ok = sug if sug in [c[0] for c in choices] else None
    q = {
        'kind': 'first',
        'pages': lj.get('pages_to_ocr'),
        'choices': choices,
        'suggested': sug_ok,
        'evidence': evidence(lj),
    }
    notes = unsure(lj=lj, choices=offered(choices))
    if notes:
        q['unsure'] = notes
    if sug_ok is None:
        prev = preview_entries(s, R, 'first', js=js)
        if prev:
            q['preview'] = prev
    return q


def env_for(lang, reocr=False, pages=None):
    """The estimate's environment for an answer: English leaves OCR_LANG unset (intake's own default: the run is as before).
    reocr (#121): the existing OCR text is read again (REOCR=1), in that language; pages (#227): only on these pages."""
    return {
        'ESTIMATE': '1',
        **({} if lang == 'eng' and not pages else {'OCR_LANG': lang}),
        **({'REOCR_PAGES': spelled(pages)} if pages else {'REOCR': '1'} if reocr else {}),
    }


# ------------------------------------------------------------------ a language the characters speak against (#227, lib/intakerows.py)
# Shown beside the list while Japanese or Chinese is chosen. It blocks nothing, changes no choice, and names no language as the right one.
UNSURE = (
    "Han characters and no Japanese kana were read{}. Japanese text usually has kana. A list of names may have none. Han characters alone don't show whether a text is "
    'Chinese or Japanese: compare the pages before you continue with Japanese.'
)

OTHER = '{} read{}. OCR in {} may lose or misread such characters. They can also be a quotation, or misread print: compare the pages before you continue with {}.'
FAMILY = {'jpn': 'Japanese', 'chi': 'Chinese'}
SCRIPT_OF = {'Japanese': 'kana', 'Hiragana': 'kana', 'Katakana': 'kana', 'Korean': 'hangul', 'Hangul': 'hangul'}
CLEAR = 4.0  # Tesseract's names and intake's confidence (intake.py OSD_SCRIPTS, OSD_TEXT_CONF)
KANA_HANGUL = ('kana', 'hangul', *SCRIPT_OF)


def unsure(ij=None, lj=None, choices=None):
    """The notes for a question, {choice: words}, or None: from intake's stop (the pages it named), or from the first look at the scans. choices: the OCR languages offered; each
    is looked at whole, so a script that one of its languages covers gives no note. A record without the counts gives none."""
    if ij:
        ps = intakerows.han_only(ij)
        seen, han = intakerows.stopped_counts(ij), UNSURE.format(' on ' + _pages_words(ps)) if ps else None
    else:
        seen, han = _first_counts(lj), _first_han(lj)
    return {c: t for c in choices or FAMILY for t in [_note(seen, han, c)] if t} or None


def _note(seen, han, lang):
    got = intakerows.against(seen, lang)
    name = intakerows.chosen(lang)
    if han and intakerows.needs_kana(lang):
        return han  # no kana and no Hangul anywhere: nothing else speaks against it
    if not got:
        return ''
    ps = sorted({p for x in got.values() for p in x if p})
    few = ps and all(seen[p].get(s, 0) < intakerows.SOME for s, x in got.items() for p in x if p)
    return OTHER.format(
        intakerows._and(intakerows.SCRIPTS[s][1] for s in got) + (' was' if list(got) == ['hangul'] else ' were'),
        (f' on {_pages_words(ps)}' if len(ps) < 8 else f' on PDF {reread.spell(ps)}') * bool(ps)
        + ', a few on each page' * bool(few),
        name,
        name,
    )


def offered(choices):
    return [c[0] for c in choices if c[0] != KEEP]


def speaks_against(notes, lang):
    """The note for the language chosen, or ''. The notes are made for each choice (unsure), so nothing is decided here or on the page."""
    return (notes or {}).get(lang or '') or ''


def _first_counts(lj):
    """The first look's kana and Hangul as counts: the text of the PDF's other pages (page 0: no page is named), and scanned pages that read as one of the two. A lone page set
    aside as stray doesn't count, and neither does a weak reading."""
    e = (lj or {}).get('evidence') or {}
    tl, out = e.get('text_layer') or {}, {}
    if any(tl.get(k) for k in intakerows.SCRIPTS):
        out[0] = {k: tl.get(k) or 0 for k in intakerows.SCRIPTS}
    stray = {(p.get('page'), p.get('script')) for p in e.get('stray_readings') or []}
    ss = e.get('scan_scripts') or {}
    for p in e.get('scan_pages') or []:
        k = SCRIPT_OF.get(p.get('script'))
        if k and ss.get(k) and p.get('page') and (p['page'], k) not in stray and (p.get('orient_conf') or 0) >= CLEAR:
            out[p['page']] = {k: intakerows.SOME}
    return out


def _first_han(lj):
    e = (lj or {}).get('evidence') or {}
    tl, ss = (
        e.get('text_layer') or {},
        e.get('scan_scripts') or {},
    )  # its han_only also covers a weak Japanese reading that was set aside: then no note
    other = (
        tl.get('kana')
        or tl.get('hangul')
        or any(p.get('script') in KANA_HANGUL for p in [*(e.get('scan_pages') or []), *(e.get('stray_readings') or [])])
        or any(k in KANA_HANGUL for k in ss)
    )
    return UNSURE.format('') if (lj or {}).get('han_only') and (tl.get('han') or ss.get('han')) and not other else None


def reread_note(R, ij=None):
    """After pages were read again, before anything is spent: what on them speaks against the language chosen, in one paragraph, or None."""
    ij = ij or _load(os.path.join(R, '_intake', 'intake.json'))
    fit = intakerows.language(ij) if isinstance(ij, dict) and ij.get('status') == 'done' else {}
    again = intakerows._again(ij) if fit else {}
    none = [p for p, w in again.items() if w == intakerows.NO_FIT]
    kana = [p for p in again if p not in none]
    other = sorted(intakerows._covered(ij)) if fit else []
    on = lambda ps: 'PDF ' + reread.spell(ps)
    if not fit:
        return None
    return ' '.join(
        (
            [
                f'On {on(none)} the new OCR text holds none of the characters the check read. The language chosen may not fit, or the print may be hard to read.'
            ]
            if none
            else []
        )
        + (
            [
                f'{on(kana)} {"was" if len(kana) == 1 else "were"} read as Japanese, and the new OCR text holds Han characters (used in Chinese and Japanese) and no Japanese kana. '
                'Japanese text usually has kana. A list of names may have none.'
            ]
            if kana
            else []
        )
        + (
            [
                f'On {on(other)} the check read {_kinds(ij, other)}, which the OCR language chosen does not cover. The new OCR text may lack or misread them.'
            ]
            if other
            else []
        )
        + [
            f'Compare {"this page" if len(fit) == 1 else "these pages"} with the PDF first. To read {"it" if len(fit) == 1 else "them"} in another language, start a new run of this PDF.'
        ]
    )


def _kinds(ij, ps):
    got = intakerows._covered(ij)
    return intakerows._and(n for k, (_, n) in intakerows.SCRIPTS.items() if any(k in got.get(p, {}) for p in ps))


def spelled(pages):
    return reread.spell(pages).replace(' ', '')


# ------------------------------------------------------------------ which pages are read again (#227, lib/reread.py)
def _ints(x):
    return sorted({int(p) for p in x or [] if str(p).isdigit()})


def kept_before(ij):
    """Pages a person kept with their existing text at an earlier stop of this run: no way of reading touches them. From the stop's own record, never from the last
    job's settings: an answer to this same stop whose estimate was stopped or failed is replaced by the new answer."""
    return _ints((ij.get('settings') or {}).get('KEEP_CJK_PAGES'))


def reread_offer(ij):
    """What the stopped question offers besides the language: {'offer': 'pages' | 'book', 'why' (only the whole PDF is offered), 'pages': '34-38', 'whole': scanned pages
    in all, 'kept', 'lines': why each page is on the list, 'note', 'last': the PDF's last page}. None when the record doesn't say which pages are scans. An older record (stopped before #227) has no `reread`: it is worked out here by the same rule."""
    tp = (ij.get('triage') or {}).get('pages') or {}
    layer = _ints(tp.get('ocr-layer'))
    last = (ij.get('original') or {}).get('pages')
    if not layer or not last:
        return None
    rr = ij.get('reread') or {}
    kept = kept_before(ij)
    olt = ij.get('ocr_layer_test') or {}
    image = _ints(tp.get('image-only')) if (ij.get('settings') or {}).get('OCR') != 'off' else []
    prop = (
        {int(k): v for k, v in rr['proposed'].items()}
        if rr.get('proposed')
        else reread.proposal(
            (olt.get('cjk_on_images') or {}).get('pages') or [],
            layer,
            image,
            kept,
            [r['page'] for r in olt.get('pages') or [] if r.get('verdict') == 'unusable'],
        )
    )
    by = lambda why: reread.spell(p for p, w in prop.items() if w == why)
    why = reread.whole_only(olt)
    pages = sorted({p for p, w in prop.items() if w != reread.NO_TEXT} | set(_ints(rr.get('asked'))) - set(image))
    lines = [
        x
        for x in (
            by(reread.NAMED) and f'PDF {by(reread.NAMED)}: found by the check.',
            by(reread.NEXT) and f'PDF {by(reread.NEXT)}: next to a page found, since a list often runs on.',
            by(reread.POOR) and f'PDF {by(reread.POOR)}: the existing OCR text is hard to read.',
            image and f'{_n(len(image), "page")} with no text at all {"is" if len(image) == 1 else "are"} read too.',
            kept
            and f'PDF {reread.spell(kept)} {"keeps its" if len(kept) == 1 else "keep their"} existing OCR text, as chosen earlier.',
        )
        if x
    ]
    return {
        'offer': 'book' if why else 'pages',
        'why': why,
        'pages': reread.spell(pages),
        'whole': len(set(layer) - set(kept)),
        'kept': reread.spell(kept),
        'lines': lines,
        'note': 'Add any other page that you know holds such text, for example "35-37, 41". A page that isn\'t read again keeps its existing OCR text and may still lack characters. '
        'Reading a page again can lose its small note numbers, so the whole PDF is worth it only when such text runs through it.',
        'last': last,
    }


def answer(s, R, q, lang, name, body=None, by='', env_set=None):
    """A person's answer at intake's CJK stop (q['stopped']), on a run's page or a batch PDF's row: {'env': the settings of the next estimate, 'words': what it does}.
    Choices made at an earlier stop of the run stay: from the stop's record; env_set (the last estimate's settings) only for a record without them. Writes the answer beside intake's record. ValueError, in plain
    words, for an answer that can't be followed: nothing is written then. The whole PDF is read again only when the request says so (scope 'book')."""
    ij = _load(os.path.join(R, '_intake', 'intake.json')) or {}
    body = body or {}
    st = ij.get('settings') or {}
    o = q.get('reread')
    kept = kept_before(ij)
    found = [f['page'] for f in q.get('found') or []]
    ocr = st['OCR_LANG'] if 'OCR_LANG' in st else (env_set or {}).get('OCR_LANG')
    on = lambda ps: 'PDF ' + reread.spell(ps)
    words = lambda ps: f'page{"" if len(ps) == 1 else "s"} {reread.spell(ps)}'
    if lang == KEEP:
        pages = keep_cjk(R, by)
        again = _ints(st.get('REOCR_PAGES'))
        return {
            'env': {
                'KEEP_CJK_PAGES': ','.join(map(str, pages)),
                **({'OCR_LANG': ocr} if ocr else {}),
                **({'REOCR_PAGES': spelled(again)} if again and ocr else {}),
            },
            'words': f'existing OCR text kept on {words(pages)}',
        }
    scope = body.get('scope') if o else 'book' if body.get('scope') in (None, 'book') else None
    if scope not in ('pages', 'book'):
        raise ValueError(NO_SCOPE)
    if scope == 'book':
        record_stop_answer(R, lang, name, by, scope='book')
        return {
            'env': {'OCR_LANG': lang, 'REOCR': '1', **({'KEEP_CJK_PAGES': ','.join(map(str, kept))} if kept else {})},
            'words': f'OCR text read again: {name}, the whole PDF' + (f' except {words(kept)}' if kept else ''),
        }
    if o['offer'] == 'book':
        raise ValueError(o['why'])
    tp = (ij.get('triage') or {}).get('pages') or {}
    layer, image = set(_ints(tp.get('ocr-layer'))), set(_ints(tp.get('image-only')))
    pages = reread.parse(body.get('pages'), o['last'])
    own = [p for p in pages if p not in layer | image]
    both = [p for p in pages if p in kept]
    if own:
        raise ValueError(
            f"{on(own)} {'isn' if len(own) == 1 else 'aren'}'t scanned, so OCR can't read {'it' if len(own) == 1 else 'them'} again. Remove {'it' if len(own) == 1 else 'them'} from the list."
        )
    if both:
        raise ValueError(
            f'{on(both)} {"keeps its" if len(both) == 1 else "keep their"} existing OCR text, as chosen earlier in this run. Remove {"it" if len(both) == 1 else "them"} from the list. '
            f'To read {"it" if len(both) == 1 else "them"} again, start a new run of this PDF.'
        )
    if not set(pages) & layer:
        raise ValueError(
            'These pages have no OCR text yet and are read anyway. Add a page whose text is to be replaced, or choose "Keep the existing OCR text".'
        )
    out = [
        p for p in found if p not in pages
    ]  # named by the check, and taken out of the list: kept, and said so in the dialog
    keep = keep_cjk(R, by, pages=out) if out else kept
    record_stop_answer(R, lang, name, by, scope='pages', pages=pages, kept=out)
    return {
        'env': {
            **{k: v for k, v in env_for(lang, pages=pages).items() if k != 'ESTIMATE'},
            **({'KEEP_CJK_PAGES': ','.join(map(str, keep))} if keep else {}),
        },
        'words': f'OCR text read again on {words(pages)}: {name}'
        + (f'; existing OCR text kept on {words(keep)}' if keep else ''),
    }


def reocr_pending(R, ij):
    """#121: intake suggested reading the existing OCR text again, and nobody has answered: a run started from the home page
    (not a batch's PDF: the batch page doesn't ask this yet), its intake done without REOCR, nothing decided by the AI yet,
    and "Keep the existing OCR text" not chosen."""
    if not ij.get('reocr_suggested') or ij.get('status') != 'done' or (ij.get('settings') or {}).get('REOCR'):
        return False
    if '/batches/' in os.path.abspath(R).replace(os.sep, '/') + '/':
        return False
    if any(os.path.isfile(os.path.join(R, f)) for f in ('record.json', 'workorder.ai.json')):
        return False
    return not os.path.isfile(os.path.join(R, '_intake', KEEP_FILE))


def reocr_stopped(R, ij):
    """Review 04 H2 (interim, until #119): intake stopped because the page images show CJK text the existing OCR layer lacks
    ("OCR layer: CJK missing"), not read again yet: on a run's page, or a batch PDF's row on the batch page (review 08 C6). The answer is a CJK language, read again with REOCR=1, or "Keep the existing OCR text"
    with a person's name (review 06 H1: keep_cjk, then the estimate again with KEEP_CJK_PAGES)."""
    if ij.get('status') != 'stopped' or (ij.get('settings') or {}).get('REOCR'):
        return False
    return any(
        f.get('what') == 'OCR layer: CJK missing' for f in ij.get('flags') or []
    )  # review 08 C6: a batch's PDF too, on its row


FOUND_WHERE = {
    'picture-like page': 'on a page that looks like a picture',
    'glossary page': 'in or next to a glossary or a list of names',
    'next to a page found': 'next to another page found',
    'page with unread marks': 'on a page whose existing text leaves out many printed marks',
}  # intake's found_by, in plain words (#227)


def cjk_found(R, ij):
    """The pages intake's CJK check stopped on, for the stopped question: [{page, characters, different, where, script, image}]
    (where: how intake came to read the page, in plain words, or None for a sample page; image: the page image intake wrote, served at cjk-page-<page>.png on the run page)."""
    c = (ij.get('ocr_layer_test') or {}).get('cjk_on_images') or {}
    weak = set(
        c.get('weak_pages') or ((ij.get('ocr_layer_test') or {}).get('cjk_probe') or {}).get('possible_together') or []
    )  # #227: a record of round 2 has only the second
    return [
        {
            'page': p,
            **({'weak': True} if p in weak else {}),
            'characters': (c.get('cjk_characters') or {}).get(str(p)),
            'different': (c.get('cjk_distinct') or {}).get(str(p)),
            'where': FOUND_WHERE.get((c.get('found_by') or {}).get(str(p))),
            'script': (c.get('cjk_script') or {}).get(
                str(p)
            ),  # review 08 C2: kana, hangul or han (intake.py cjk_script); older records: None
            'image': os.path.isfile(cjk_image(R, p)),
        }
        for p in c.get('pages') or []
        if isinstance(p, int)
    ]


SCRIPT_READ = {
    'kana': 'Japanese kana were read on {}.',
    'hangul': 'Korean Hangul letters were read on {}.',
    'han': 'Only Han characters{} were read on {}, which can be Chinese or Japanese.',
}

SCRIPT_WEAK = {'kana': 'Japanese kana', 'hangul': 'Korean Hangul letters', 'han': 'Han characters'}


def only_weak(fd):
    return bool(fd) and all(f.get('weak') for f in fd)


def stop_evidence(ij, fd):
    """What the stopped question says it found (#227): strong readings "show" such text; weak ones "may", with why several weak pages stopped the run."""
    weak = [f['page'] for f in fd if f.get('weak')]
    olt = ij.get('ocr_layer_test') or {}
    n = len((olt.get('cjk_probe') or {}).get('possible_together') or [])
    sent = 'would be sent to the AI as pictures of text, so the run stopped before any AI request.'
    if only_weak(fd):
        return [
            'The page images below may show Chinese, Japanese or Korean characters that the existing OCR text lacks. The signal is weak on each page, and the check can misread a map, a chart or handwriting.',
            f"One weak page doesn't stop a run, but this PDF has {n or len(weak)}, and 4 or more do."
            + (' The pages next to them were checked too.' if n and len(weak) > n else ''),
            f'If the pages do hold such text, they {sent}',
        ] + script_words(fd)
    return (
        [
            'The check reads Chinese, Japanese or Korean characters on the page images below that the existing OCR text lacks. It can misread a map or a chart.'
        ]
        + (
            [
                f'On {_pages_words(weak)} the signal is weak: {"this page" if len(weak) == 1 else "these pages"} may show such text.'
            ]
            if weak
            else []
        )
        + [f'Without that text, those pages {sent}']
        + script_words(fd)
    )


def script_words(fd):
    """Review 08 C2: what intake's check read on the stop pages, by script, in plain words (none for older records); a weak reading (#227) only looks like it."""
    by, weak = {}, {}
    for f in fd:
        if f.get('script') in SCRIPT_READ:
            (weak if f.get('weak') else by).setdefault(f['script'], []).append(f['page'])
    out = []
    for k in ('kana', 'hangul', 'han'):
        if k in by:
            out.append(
                SCRIPT_READ[k].format(HAN_SAYS, _pages_words(by[k]))
                if k == 'han'
                else SCRIPT_READ[k].format(_pages_words(by[k]))
            )
        if k in weak:
            out.append(
                f'The weak signal on {_pages_words(weak[k])} looks like {SCRIPT_WEAK[k]}'
                + (HAN_SAYS if k == 'han' and k not in by else '')
                + '.'
            )
    return out


def script_conflict(lang, fd):
    """Patrick, 2026-12-04, in the advisor session, replacing review 08 C3's "never preselect on Han-only pages" (relayed
    in round 11's builder prompt; handoff 11 §Q1): the AI's answer is preselected unless the script intake read on the stop pages
    contradicts it: kana read → only a Japanese answer; Hangul read → only Korean; Han only → any Chinese or Japanese answer
    (not Korean). Returns the plain-words reason for a contradiction, or None (also when nothing was recorded)."""
    by = {}
    for f in fd or []:
        if f.get('script') in SCRIPT_READ:
            by.setdefault(f['script'], []).append(f['page'])
    lang = lang or ''
    if 'kana' in by and 'jpn' not in lang:
        return f'the check at intake read Japanese kana on {_pages_words(by["kana"])}'
    if 'hangul' in by and 'kor' not in lang:
        return f'the check at intake read Korean Hangul letters on {_pages_words(by["hangul"])}'
    if by and set(by) == {'han'} and not ('chi' in lang or 'jpn' in lang):
        return f'the check at intake read only Han characters on {_pages_words(by["han"])}'
    return None


STOP_ANSWER_FILE = (
    'reocr_stop_answer.json'  # review 08 C5: _intake/<this>: the language chosen at the stop, by whom, when
)


def record_stop_answer(R, lang, name, by='', scope=None, pages=None, kept=None):
    """Review 08 C5: a language chosen at intake's CJK stop, with optional name and the date, beside intake's record;
    intake.py copies it into intake.json's reocr_choice when it reads the pages again in that language. It belongs to one stop of one PDF (its sha256) and,
    with scope 'pages' (#227), to the pages chosen; kept: pages the check named that the person took out. Where single pages are offered an answer without
    a scope is refused here too, whatever calls this: the whole PDF is never read again by silence."""
    import datetime

    ij = _load(os.path.join(R, '_intake', 'intake.json')) or {}
    if scope is None and reread_offer(ij):
        raise ValueError(NO_SCOPE)
    by = ' '.join(str(by or '').split())[:80]
    p = os.path.join(R, '_intake', STOP_ANSWER_FILE)
    tmp = p + '.tmp'
    json.dump(
        {
            'answer': lang,
            'name': name,
            'stop_pages': [f['page'] for f in cjk_found(R, ij)],
            'by': by,
            'sha256': (ij.get('original') or {}).get('sha256'),
            **({'scope': scope} if scope else {}),
            **({'pages': pages} if pages else {}),
            **({'kept': kept} if kept else {}),
            'when': datetime.datetime.now().isoformat(timespec='seconds'),
        },
        open(tmp, 'w', encoding='utf-8'),
        indent=1,
        ensure_ascii=False,
    )
    os.replace(tmp, p)


def cjk_image(R, page):
    """The file of a stop page's image (intake.py CJK_STOP_IMAGES): built from an integer page, never from a request's text."""
    return os.path.join(R, '_intake', f'cjk_page_{int(page)}.png')


def ai_page_image(R, page):
    """The file of an AI-sampled page image (lib/ocrlang.py PAGES_DIR): built from an integer page, never from a request's text."""
    return os.path.join(R, '_intake', 'ai_lang_pages', f'p{int(page)}.jpg')


def preview_image(R, page):
    """On-demand cached JPEG preview of a sampled CJK-stop page (150 DPI): built from an integer page only."""
    return os.path.join(R, '_intake', 'preview_pages', f'p{int(page)}.jpg')


def render_preview_page(pdf, page, out_path):
    """Render one PDF page to JPEG (150 DPI, long side <= 1500 px) atomically for the CJK-stop click-to-zoom preview.
    Callers serving concurrent HTTP requests must use ensure_preview_image() (guarded by _PREVIEW_LOCK)."""
    if not (pdf and os.path.isfile(pdf)):
        return False
    import pypdfium2 as pdfium
    from PIL import Image
    from lib import ocrlang, pdfium_fix  # noqa: F401

    doc = pdfium.PdfDocument(pdf)
    tmp = None
    try:
        idx = int(page) - 1
        if idx < 0 or idx >= len(doc):
            return False
        bm = doc[idx].render(scale=ocrlang.DPI / 72)
        im = bm.to_pil().convert('RGB')
        bm.close()
        w, h = im.size
        if max(w, h) > ocrlang.LONG_SIDE:
            sc = ocrlang.LONG_SIDE / max(w, h)
            im = im.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.LANCZOS)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        tmp = f'{out_path}.{os.getpid()}.{threading.get_ident()}.tmp'
        im.save(tmp, format='JPEG', quality=ocrlang.JPEG_QUALITY)
        os.replace(tmp, out_path)
        tmp = None
        return True
    except Exception:
        return False
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        doc.close()


def ensure_preview_image(R, src, page):
    """Thread-safe, atomic cached preview render for page (guards pypdfium2 with _PREVIEW_LOCK)."""
    out_path = preview_image(R, page)
    if os.path.isfile(out_path):
        return out_path
    with _PREVIEW_LOCK:
        if os.path.isfile(out_path):
            return out_path
        if render_preview_page(src, page, out_path):
            return out_path
    return None


def _page_labels(ij, src, pages):
    """Map {page_int: printed_label} for pages whose printed page label differs from str(page)."""
    want = {int(p) for p in pages or [] if isinstance(p, int) and p > 0}
    if not want:
        return {}
    out = {}
    cited = (ij or {}).get('cited_labels') or {}
    for p in list(want):
        lab = cited.get(str(p))
        if isinstance(lab, str) and lab.strip() and lab.strip() != str(p):
            out[p] = lab.strip()
    missing = want - set(out)
    if missing and src and os.path.isfile(src):
        try:
            import pikepdf
            from lib import pikeloops  # noqa: F401

            with pikepdf.open(src) as pdf:
                if '/PageLabels' in pdf.Root:
                    n_pg = len(pdf.pages)
                    for p in missing:
                        if 1 <= p <= n_pg:
                            lab = str(pdf.pages[p - 1].label).strip()
                            if lab and lab != str(p):
                                out[p] = lab
        except Exception:
            pass
    return out


def _pick_neighbor_pages(fl, sc, skip=(), n=4):
    """Pick up to n preview pages matching suggest_ocr_lang.py's CJK page search order: flagged pages first,
    then neighboring pages around flagged pages (via ocrlang.search_order: +/-1, +/-2, tail, spread)."""
    from lib import ocrlang

    fl = sorted({int(p) for p in fl or [] if isinstance(p, int) and p > 0})
    if len(fl) >= n:
        return ocrlang.even(fl, n)
    if not fl:
        return ocrlang.pick_pages(fl, sc, skip, n=n)
    order = ocrlang.search_order(fl, sc, skip)
    extra = order[: n - len(fl)]
    if len(fl) + len(extra) < n:
        return ocrlang.pick_pages(fl + extra, sc, skip, n=n)
    return sorted(fl + extra)


def _pick_preview_nums(R, kind, ij=None, found=None):
    """Up to 4 sampled page numbers shown immediately at the CJK stop (matching AI language check selection)."""
    from lib import ocrlang

    for fn in (ocrlang.SAVED, ocrlang.ESTIMATE):
        d = _load(os.path.join(R, '_intake', fn)) or {}
        ps = [p for p in (d.get('pages') or []) if isinstance(p, int) and p > 0]
        if ps:
            return ps[:4]
    cs = _load(os.path.join(R, '_intake', ocrlang.SEARCH)) or {}
    cs_found = [p for p in (cs.get('found') or []) if isinstance(p, int) and p > 0] if cs.get('kind') == kind else []
    if kind == 'reocr':
        fl = [f['page'] for f in (found or []) if isinstance(f.get('page'), int)] + cs_found
        sc = ((ij or {}).get('triage') or {}).get('pages', {}).get('ocr-layer') or []
        return _pick_neighbor_pages(fl, sc, n=4) if sc else sorted(set(fl))[:4]
    if kind == 'cjk':
        f = next((x for x in (ij or {}).get('flags') or [] if x.get('what') == 'OCR language needed'), {}) or {}
        fl = [p for p in (f.get('pages') or []) if isinstance(p, int)] + cs_found
        sc = ((ij or {}).get('plan') or {}).get('ocr_pages') or []
        return _pick_neighbor_pages(fl, sc, n=4) if (fl or sc) else []
    if kind == 'first':
        lj = _load(os.path.join(R, '_intake', 'languages.json')) or {}
        sp = [
            d
            for d in (lj.get('evidence') or {}).get('scan_pages') or []
            if isinstance(d, dict) and isinstance(d.get('page'), int)
        ]
        fl = [d['page'] for d in sp if d.get('script') in ocrlang.CJK_SCRIPTS] + cs_found
        sc = [d['page'] for d in sp if d.get('script')]
        return _pick_neighbor_pages(fl, sc, n=4) if (fl or sc) else []
    return []


def preview_entries(s, R, kind, ij=None, found=None, js=None, pages_override=None):
    """Up to 4 preview page entries [{page, image, src, label?}] shown right away at the CJK stop (#211)."""
    nums = (
        [int(p) for p in (pages_override or []) if isinstance(p, int) and p > 0][:4]
        if pages_override
        else _pick_preview_nums(R, kind, ij=ij, found=found)
    )
    if not nums:
        return []
    src, _ = source(s, R, js)
    has_src = bool(src and os.path.isfile(src))
    all_pgs = set(nums) | {f['page'] for f in (found or []) if isinstance(f.get('page'), int)}
    labs = _page_labels(ij, src, all_pgs)
    if found:
        for f in found:
            if f.get('page') in labs:
                f['label'] = labs[f['page']]
    out = []
    for p in nums[:4]:
        if os.path.isfile(ai_page_image(R, p)):
            img_src = f'ai-lang-page-{p}.jpg'
        elif os.path.isfile(preview_image(R, p)) or has_src:
            img_src = f'preview-page-{p}.jpg'
        elif os.path.isfile(cjk_image(R, p)):
            img_src = f'cjk-page-{p}.png'
        else:
            img_src = ''
        if not img_src:
            continue
        row = {'page': p, 'image': True, 'src': img_src}
        if p in labs:
            row['label'] = labs[p]
        out.append(row)
    return out


def allowed_preview_pages(s, R, js=None):
    """Strict allowlist of page integers that /preview-page-<N>.jpg may render and serve for run folder R."""
    from lib import ocrlang

    allowed = set()
    ij = _load(os.path.join(R, '_intake', 'intake.json')) or {}
    for p in ((ij.get('ocr_layer_test') or {}).get('cjk_on_images') or {}).get('pages') or []:
        if isinstance(p, int):
            allowed.add(p)
    for fn in (ocrlang.ESTIMATE, ocrlang.SAVED):
        d = _load(os.path.join(R, '_intake', fn)) or {}
        for p in d.get('pages') or []:
            if isinstance(p, int):
                allowed.add(p)
    fd = cjk_found(R, ij) if ij else []
    for k in ('reocr', 'cjk', 'first'):
        for p in _pick_preview_nums(R, k, ij=ij, found=fd):
            if isinstance(p, int):
                allowed.add(p)
    return allowed


def ai_sampled_pages(R, pages, labs=None):
    """Up to 4 sampled page thumbnails from _intake/ai_lang_pages/p<N>.jpg for the CJK-stop preview (#211)."""
    out, seen = [], set()
    for p in pages or []:
        if not isinstance(p, int) or p in seen:
            continue
        seen.add(p)
        row = {'page': p, 'image': os.path.isfile(ai_page_image(R, p))}
        if labs and p in labs:
            row['label'] = labs[p]
        out.append(row)
        if len(out) >= 4:
            break
    return out


def keep_cjk(R, by='', pages=None):
    """Review 06 H1: "Keep the existing OCR text" at intake's CJK stop: the stopped pages (with any kept before) are recorded
    with the date and the check's counts (and optional name) in _intake/cjk_keep.json; the estimate runs again with
    KEEP_CJK_PAGES naming them, so the CJK check skips those pages. pages (#227): only these of the stopped pages, when others are read again. Returns the pages."""
    import datetime

    ij = _load(os.path.join(R, '_intake', 'intake.json')) or {}
    by = ' '.join(str(by or '').split())[:80]
    old = _load(os.path.join(R, '_intake', CJK_KEEP_FILE)) or {}
    pages = sorted(set(kept_before(ij)) | (set(pages) if pages is not None else {f['page'] for f in cjk_found(R, ij)}))
    counts = {
        **(old.get('counts') or {}),
        **{
            str(f['page']): {'cjk_characters': f['characters'], 'cjk_distinct': f['different']}
            for f in cjk_found(R, ij)
        },
    }
    p = os.path.join(R, '_intake', CJK_KEEP_FILE)
    tmp = p + '.tmp'
    json.dump(
        {
            'answer': KEEP,
            'pages': pages,
            'by': by,
            'at': datetime.datetime.now().isoformat(timespec='seconds'),
            'counts': {k: v for k, v in counts.items() if int(k) in pages},
        },
        open(tmp, 'w', encoding='utf-8'),
        indent=1,
        ensure_ascii=False,
    )
    os.replace(tmp, p)
    return pages


def keep_layer(R):
    """#121: "Keep the existing OCR text": recorded beside intake's record, so the question is not asked again."""
    import datetime

    p = os.path.join(R, '_intake', KEEP_FILE)
    tmp = p + '.tmp'
    json.dump(
        {'choice': KEEP, 'written': datetime.datetime.now().isoformat(timespec='seconds')},
        open(tmp, 'w', encoding='utf-8'),
    )
    os.replace(tmp, p)


def check(s, R, lang):
    """The answer, checked against the question this run asks now; raises ValueError in plain words."""
    q = question(s, R)
    if not q:
        raise ValueError("This PDF isn't waiting for a language.")
    names = dict((c[0], c[1]) for c in q['choices'])
    if lang not in names:
        raise ValueError('Choose a language from the list.')
    return names[lang]


NOT_CONFIRMED = 'Confirm your choice in the dialog to continue.'
NO_SCOPE = 'Choose which pages are read again: "Only these pages" or "The whole PDF".'
NO_CJK = (
    'These pages can be read again only in Chinese, Japanese or Korean, and none of these languages is installed on this '
    'computer. Install one to continue, or keep the existing OCR text.'
)


def check_stop(q, lang, confirmed):
    """Intake's CJK stop (review 10 F6, F7): nothing starts unless the request says the person confirmed in the dialog
    (the page's confirm alone was not enough: a POST could skip it), and a language other than Chinese, Japanese or Korean
    is refused (offered only when no CJK language is installed: English would leave OCR_LANG unset and record nothing)."""
    if not q.get('stopped'):
        return
    if confirmed is not True:
        raise ValueError(NOT_CONFIRMED)
    if lang != KEEP and not any(x in lang for x in CJK):
        raise ValueError(NO_CJK)


# ------------------------------------------------------------------ "Suggest language with AI" (#211)
# #211 (Intake: suggest OCR language with a small vision-AI check when local detection cannot tell Chinese from Japanese):
# on a single run's page (never a batch's row), whenever "Language of the Scanned Pages" shows with nothing preselected,
# one small paid AI request can look at up to 4 scanned pages (suggest_ocr_lang.py). A free estimate first, its ceiling
# shown before any spend, then its own Spend (webapp/spend.py authorize_ocr_lang). A non-null answer is preselected with
# the AI's reason; a null leaves the list unselected and says why. "Continue" is always a person's.
NEVER_GUESSED = re.compile(r'^Chinese and Japanese are never guessed: choose the one the PDF is in\.$')
HAN_NOT_CHOSEN = re.compile(
    r'^Han characters?(?: \(used in Chinese, and as kanji in Japanese and hanja in Korean\))? with no Japanese kana can be Chinese or Japanese, so the language isn\'t chosen for you\.$'
)
HAN_POINT = (
    "Han characters with no Japanese kana can be Chinese or Japanese, so local detection didn't choose a language. "
    'Choose the language below, or select "Suggest language with AI" to check sample pages.'
)
NEVER_POINT = (
    'Chinese and Japanese are never guessed from the characters alone: choose the one the PDF is in, '
    'or select "Suggest language with AI" to check sample pages.'
)


def has_key(s):
    """Whether an AI key is set for the app (the environment or the nearest .env; never read out). s['ai_key_set'] decides
    instead when given (the tests, so a key on this computer can't change what they see)."""
    if 'ai_key_set' in s:
        return bool(s['ai_key_set'])
    from . import credit

    return bool(credit._key())


def source(s, R, js=None):
    """(the original PDF's path, its sha256) from the run's last estimate job (a 'first' question has no intake record yet),
    the sha256 from intake's record when there is one; (None, None) for a run not started from the app."""
    if js is None:
        from . import jobs

        Ra = os.path.abspath(R)
        js = [j for j in jobs.all_jobs(s['jobs']) if j.get('dir') == Ra]
    ej = [j for j in js if j.get('kind') == 'estimate']
    src = ej[-1]['argv'][2] if ej and len(ej[-1].get('argv') or []) > 2 else None
    sha = ((_load(os.path.join(R, '_intake', 'intake.json')) or {}).get('original') or {}).get('sha256') or (
        ej[-1].get('book_sha') if ej else None
    )
    return src, sha


def ai_choices(q, R=None):
    """The languages the AI may answer with: the question's own, without "Keep the existing OCR text", and for a question about
    Chinese, Japanese or Korean text only the CJK packs (lib/ocrlang.py scope; R the run folder). The person's list is unchanged."""
    cs = [c for c in (q or {}).get('choices') or [] if c[0] != KEEP]
    if R is None or not q:
        return cs
    from lib import ocrlang

    keep = set(ocrlang.offered(ocrlang.scope(R, q.get('kind')), [c[0] for c in cs]))
    return [c for c in cs if c[0] in keep]


NO_ANSWER = {  # the AI language check gave no answer (lib/ocrlang.no_answer)
    'declined': 'The AI declined to answer for {pages}. This can happen when a page looks like copyrighted text. Nothing is '
    'selected. Choose the main language below.',
    'empty': 'The AI check returned no answer for {pages}. Nothing is selected. Choose the main language below.',
    'unreadable': "The AI check's answer for {pages} couldn't be read. Nothing is selected. Choose the main language below.",
}


def _pages_words(ps):
    ps = [str(p) for p in ps or []]
    return ('page ' if len(ps) == 1 else 'pages ') + (
        ', '.join(ps[:-1]) + ' and ' + ps[-1] if len(ps) > 1 else ''.join(ps)
    )


def ai_view(s, R, q, js=None):
    """The question with the AI's part, for a single run's page: q['ai'] = {state: offer | no_key | suggested | none, …},
    and, after an answer for this PDF (its sha256), the language preselected with the AI's reason, or the list left unselected
    with why. Before an answer the "didn't choose a language" sentences point to the button; without a key they stay as they
    are. Returns q (changed in place); a question with a suggestion of intake's own, or none, is left alone."""
    if not q or q.get('suggested') is not None or not ai_choices(q, R):
        return q
    from lib import ocrlang, costs

    src, sha = source(s, R, js)
    ac = ai_choices(q, R)
    codes = [c[0] for c in ac]
    names = dict(ac)
    got = ocrlang.current(R, sha)

    def drop():
        q['evidence'] = [t for t in q.get('evidence') or [] if not (NEVER_GUESSED.match(t) or HAN_NOT_CHOSEN.match(t))]

    if got:
        drop()
        pw = _pages_words(got.get('pages'))
        ij = _load(os.path.join(R, '_intake', 'intake.json')) or {}
        labs = _page_labels(ij, src, got.get('pages'))
        prev = preview_entries(s, R, q['kind'], ij=ij, found=q.get('found'), js=js, pages_override=got.get('pages'))
        if prev:
            q['preview'] = prev
        why_not = (
            script_conflict(got.get('lang'), q.get('found')) if q.get('stopped') and got.get('lang') in codes else None
        )
        if why_not:  # review 08 C3: the AI's line shown, nothing selected
            q['ai'] = {
                'state': 'contradicted',
                'lang': got['lang'],
                'name': names[got['lang']],
                'reason': got.get('reason') or '',
                'pages': got.get('pages'),
                'sampled': ai_sampled_pages(R, got.get('pages'), labs),
                'cost_usd': ocrlang.total(got),
                'words': f'The AI suggested {names[got["lang"]]} from {pw}'
                + (f' ({got["reason"].rstrip(".")})' if got.get('reason') else '')
                + f", but {why_not}, which doesn't fit that answer, so nothing is selected. Choose the language below.",
            }
        elif got.get('lang') in codes:
            q['suggested'] = got['lang']
            q['ai'] = {
                'state': 'suggested',
                'lang': got['lang'],
                'name': names[got['lang']],
                'reason': got.get('reason') or '',
                'pages': got.get('pages'),
                'sampled': ai_sampled_pages(R, got.get('pages'), labs),
                'words': f'Suggested by AI from {pw}' + (f': {got["reason"]}' if got.get('reason') else '.'),
                'cost_usd': ocrlang.total(got),
            }
        else:
            if got.get('lang'):
                why = 'its answer is not one of the languages offered for this question'  # e.g. asked again at intake's CJK stop
            elif got.get('named') or (got.get('note') or '').startswith(
                'the AI named a language'
            ):  # review 06 M1: never a code
                nm = dict(BK.OCR_CHOICES).get(got.get('named') or '')
                why = (
                    f'it named {nm}, which is not one of the languages offered for this question'
                    if nm
                    else 'it named a language that is not one of those offered for this question'
                )
            else:
                why = got.get('note') or got.get('reason')
            why = (why or 'no reason was given').rstrip('.')
            na = ocrlang.no_answer(got)  # Patrick, 2026-12-05: which kind of no answer, in its own words
            q['ai'] = {
                'state': 'none',
                'pages': got.get('pages'),
                'sampled': ai_sampled_pages(R, got.get('pages'), labs),
                'cost_usd': ocrlang.total(got),
                'words': NO_ANSWER[na].format(pages=pw)
                if na
                else f"The AI check couldn't pick one language from {pw}: {why}. Choose the main language below.",
            }
        return q
    if not has_key(s):
        q['ai'] = {
            'state': 'no_key',
            'words': '"Suggest language with AI" isn\'t available: no AI key is set for the app.',
        }
        return q
    q['evidence'] = [
        HAN_POINT if HAN_NOT_CHOSEN.match(t) else NEVER_POINT if NEVER_GUESSED.match(t) else t
        for t in q.get('evidence') or []
    ]
    for i, t in enumerate(q['evidence']):  # round 34: the first mention says what Han characters are
        if HAN_RE.search(t):
            if HAN_SAYS not in t:
                q['evidence'][i] = HAN_RE.sub(lambda m: m.group(0) + HAN_SAYS, t, count=1)
            break
    est = None
    try:
        from . import spend as SP

        e = costs.estimate(R, 'ocr_lang', costs.limits_of(s), credit_read=SP.credit_read(s))
    except Exception:
        e = None
    if (
        e
        and e.get('pdf_sha256') == sha
        and e.get('kind_of_question') == q['kind']
        and e.get('choices') == codes
        and (e['model'], e.get('prompt_sha256')) == SP.current_ocr_lang(R, q['kind'])
    ):  # this question's own, never a stale one (#227: another model's either)
        est = {
            'pages': e['pages'],
            'ceiling_usd': costs.up(e['ceiling_usd']),
            'fingerprint': e['fingerprint'],
            'blocked': (e['blocked'] or {}).get('words'),
        }
    sv = ocrlang.saved(R)
    q['ai'] = {
        'state': 'offer',
        'estimate': est,
        'sampled': ai_sampled_pages(R, est['pages'] if est else None),
        'failed': bool(sv and sv.get('pdf_sha256') == sha and sv.get('outcome') != 'done'),
    }  # it may be asked again
    return q


def start_ai(s, run, R, step, body=None):
    """ "Suggest language with AI": step 'estimate' (suggest_ocr_lang.py --dry-run, free) or 'spend' (the one paid job, only
    through webapp/spend.py with the estimate shown). Refused, in plain words, when the run isn't waiting on a question the
    AI may answer."""
    import sys
    from . import jobs, config, spend as SP

    Ra = os.path.abspath(R)
    js = [j for j in jobs.all_jobs(s['jobs']) if j.get('dir') == Ra]
    if '/batches/' in Ra.replace(os.sep, '/') + '/':
        raise ValueError("The AI language check is offered on a single run's page.")
    q = question(s, R, js)
    if not q or q.get('suggested') is not None or not ai_choices(q, R):
        raise ValueError("This PDF isn't waiting for a language the AI can check.")
    from lib import ocrlang

    src, sha = source(s, R, js)
    if not src:
        raise ValueError(
            "This run wasn't started from the home page, so its PDF isn't known here. Start a new run from the home page."
        )
    if not os.path.isfile(src):
        raise ValueError("This PDF's file is gone since the estimate. Go back to the home page and start a new run.")
    if ocrlang.current(R, sha):
        raise ValueError("The AI has already checked this PDF's language: its answer is shown on this page.")
    if not has_key(s) and not s.get('test_reply_dir'):
        raise ValueError("No AI key is set for the app, so the AI can't check the language.")
    codes = [c[0] for c in ai_choices(q, R)]
    argv = [sys.executable, 'suggest_ocr_lang.py', R, '--pdf', src, '--kind', q['kind'], '--choices', ','.join(codes)]
    if step == 'estimate':
        return jobs.create(
            s['jobs'],
            'ocr-lang-estimate',
            run,
            argv + ['--dry-run'],
            config.child_env(s),
            R=R,
            what='Get an estimate for the AI language check',
        )
    try:
        a = SP.authorize_ocr_lang(s, run, R, str((body or {}).get('fingerprint') or ''), argv, q['kind'], codes, sha)
    except SP.Refused as e:
        raise ValueError(str(e))
    extra = dict(a['extra'])
    what = extra.pop('what')
    return jobs.create(
        s['jobs'],
        'ocr-lang',
        run,
        a['argv'],
        config.child_env(s, a['env_set']),
        env_set=a['env_set'],
        R=R,
        paid=True,
        what=what,
        **extra,
    )
