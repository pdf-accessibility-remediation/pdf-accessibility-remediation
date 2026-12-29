"""apply_ocrwords.py: each misread word form that the work order names, given its printed spelling wherever it stands in the book.

    op_ocr_words(run, spec)          the step; lib/apply_ocr.py follows the words to their operators, lib/apply_ocrwrite.py writes them

_Words is made anew on each call, _WordsOnPage for each page.
"""

import collections, re
from collections.abc import Callable
from typing import Any

from lib import ocrwords, okinaplaces, opwords, pagereads, tagfix
from lib.apply_ocr import _drawn, _page_text_ops, _persons, places_read
from lib.apply_ocrlayer import _fit, _page_words, _respelled
from lib.apply_ocrwrite import _write_fixes
from lib.apply_run import ApplyRun, ok, reject
from lib.apply_tree import TEXT_OPS, skey

COMMON = 20  # a word the OCR ran together with a form must stand alone this often in the book
# split only after one of these words, and only from a form of this many letters (161r)
GLUE, GLUED = (('the', 'of', 'and'), 5)


def _spoken_there(ins_list: list[Any], i: int, res: Any) -> str | None:
    """The ActualText of the innermost span around text operator i. None when it has none, or when the span holds other text too."""
    spans, found, alone = [], None, True
    for j, ins in enumerate(ins_list):
        op = str(ins.operator)
        if op in ('BDC', 'BMC'):
            props = tagfix.bdc_props(ins.operands, res) if op == 'BDC' else None
            text = str(props.ActualText) if props is not None and '/ActualText' in props else None
            spans.append({'text': text, 'operators': []})
        elif op == 'EMC' and spans:
            span = spans.pop()
            if span['text'] is not None and i in span['operators']:
                found, alone = span['text'], span['operators'] == [i]
                break
        elif op in TEXT_OPS:
            for span in spans:
                span['operators'].append(j)
    return found if alone else None


class _Words:
    """What one call of op_ocr_words works on, and what it counts. A form is a misread word, as the OCR has it."""

    fixes: dict[str, str]  # form -> its reading
    single: dict[int, list]  # page -> the places with a reading of their own
    by_place: list[dict]  # what became of each of those
    apart_: collections.Counter  # form -> how many places have a reading of their own
    left_: collections.Counter  # form -> how many of its places got none
    expected: dict[str, Any]  # form -> how often the audit counted it
    reads: dict[str, str]  # form -> its reading, with the note number that was left out of it
    found: collections.Counter  # form -> places respelled
    covered: collections.Counter  # form -> places met in text a page reading or a person already gave its spelling
    hidden: collections.Counter  # form -> places in text this run hid
    exact: collections.Counter  # form -> words that are the form and nothing more
    missed: dict[str, collections.Counter]  # form -> page -> places that can't be followed
    bare: dict[
        str, collections.Counter
    ]  # form -> page -> places without the reading's first ʻokina: the OCR text has no mark there, or one that opens a quotation
    without: (
        collections.Counter
    )  # (form, page, how, why) -> the same places as lib/okinaplaces.py tells them apart, but for single places
    glued: list[dict]  # forms split from the word they were run together with
    whole: list[dict]  # those left as they are
    per_page: dict[int, int]  # page -> operators changed
    no_decoder: set  # the fonts without a map
    n_rewritten: int  # operators rewritten in place
    n_split: int  # words drawn by several operators
    n_places: int  # single places respelled
    n_spans: int  # operators given spoken text
    span_why: collections.Counter
    chars_of: Callable[[int], list]  # page -> its characters
    seen: collections.Counter | None  # word -> how often the book has it, once _run_together() needs it
    ends: tuple[
        str, ...
    ]  # the forms that look misread by their letters: one known by the mark in front of it alone (Ulu) is an ordinary word's start


class _WordsOnPage:
    """One page of op_ocr_words. An operator is named by its place in cand + sp, a word by its place in `words`."""

    pno: int
    page: Any
    sp: list  # operators inside a spoken text already
    st: dict  # _page_text_ops()'s state of each operator
    cand: list  # the operators that can be changed: (container, place, text)
    conts: dict  # container -> its object and instructions
    wcs: list  # the audit's words, as characters
    words: list  # (text, the operator and place of each character, or None)
    loose: Any  # operators that can't be followed letter by letter
    done: dict  # operators a page reading rewrote
    subs: dict[int, list]  # operator -> [(from, to, the new text)]
    here: collections.Counter  # form -> places met in text that has its spelling already
    un: collections.Counter  # form -> places that can't be followed
    persons: Any  # word -> whether a person corrected it or set it back
    held: Any  # the operators of those
    owns: dict[int, dict]  # word -> its own reading
    unsure: set[str]  # forms with a place here that can't be followed
    away: set[str]  # the texts of single places not found: any other word with this text may be one
    texts: list[str]  # the operators' text
    written: list[tuple]  # (its row in the log, its operators) of the places that get their reading here
    settled: set[tuple]  # (operator, start) of a place decided here, in a text that a page reading rewrote
    unclear: set[tuple]  # (operator, form) of one that can't be told
    quoted: set[str]  # forms with a place here behind a mark that opens a quotation

    def __init__(self, pno, page):
        self.pno = pno
        self.page = page


def _form_in(job: _Words, t, quotation=False):
    """The form the word t is: (form, start, end, the reading as it is written here), or None. quotation: the mark in front of the word opens a
    quotation, which holds against a form that is known by that mark alone."""
    c = ocrwords.core(t)
    a = t.find(c) if c else 0
    # "viida).26" (a note number; OCR also turns letters into digits, so only as a second try), "viida's"
    if c not in job.fixes:
        m = re.match(r'^(\W*)(.*?)(\W+\d+\W*)$', t, re.S) or re.match(r"^(\W*)(.*?)(['’]s\W*)$", t, re.S)
        if not m or m.group(2) not in job.fixes:
            return None
        c, a = m.group(2), len(m.group(1))
    # ‘ina → ʻāina, never ‘ʻāina; and ina → āina: no ʻokina where the OCR text has no mark
    b = a + len(c)
    a, reads = ocrwords.at_its_mark(t, a, b, job.reads[c], quotation and c not in job.ends)
    return c, a, b, reads


def _without_okina(job: _Words, page: int, form: str, text: str, start: int, partial: bool, quotation: bool) -> None:
    """Counts a place of a form that gets its reading without the first ʻokina. text: the word, whose letters stand at start. partial: the rest of the reading
    is written there. quotation: as _form_in() was asked."""
    kept = quotation and form not in job.ends and start > 0 and text[start - 1] in ocrwords.OKINA_LIKE
    job.bare[form][page] += 1
    how = okinaplaces.PARTIAL if partial else okinaplaces.UNCHANGED
    job.without[form, page, how, okinaplaces.QUOTATION if kept else okinaplaces.NO_MARK] += 1


def _opens_a_quotation(t: str, following: list[str]) -> bool:
    """Whether the mark in front of the word t is a quotation mark, by the words after it on its line."""
    return ocrwords.mark_before(t) and ocrwords.has_closing_quote_ahead(t, following)


def _parts_apart(job: _Words, t, p):
    """A word that isn't a form, as the parts between its raised numbers (ocrwords.between_numbers), each compared by itself."""
    if p is None or _form_in(job, t):
        return [(t, p)]
    return [(t[a:b], p[a:b]) for a, b in ocrwords.between_numbers(t, [y - x for _k, x, y in opwords.runs(p)])]


def _run_together(run: ApplyRun, job: _Words, t):
    """A form at the start or end of a longer word whose rest is a word the book has COMMON times or more ("thejhiinas"): (form, its start,
    its end, that word, whether the two are surely two words), or None. Real words look the same ("aniitman" is anātman, not "an ātman"), so
    sure (161r) is only one of GLUE in front of a form of GLUED letters or more, when no other form fits and the book has the longer word once."""
    c = ocrwords.core(t)
    if not c.startswith(job.ends) and not c.endswith(job.ends):
        return None
    if job.seen is None:
        job.seen = collections.Counter(
            ocrwords.core(''.join(x['text'] for x in w)).lower()
            for pg in range(1, len(run.pages) + 1)
            for w in ocrwords.words(job.chars_of(pg), job.chars_of)
        )
    a = t.find(c)
    fits = [(f, a, a + len(f), c[len(f) :]) for f in job.ends if c.startswith(f)] + [
        (f, a + len(c) - len(f), a + len(c), c[: -len(f)]) for f in job.ends if c.endswith(f)
    ]
    fits = sorted(
        (x for x in fits if len(x[3]) > 1 and x[3].isalpha() and job.seen[x[3].lower()] >= COMMON),
        key=lambda x: -len(x[0]),
    )
    if not fits:
        return None
    f, x, y, w = fits[0]
    return (
        f,
        x,
        y,
        w,
        len(fits) == 1
        and x > a
        and w.lower() in GLUE
        and sum(ch.isalpha() for ch in f) >= GLUED
        and job.seen[c.lower()] == 1,
    )


def _respell_page(run: ApplyRun, job: _Words, pno, page):
    """One page: its words read, matched and respelled."""
    sheet = _WordsOnPage(pno, page)
    _read_words(run, job, sheet)
    for n_, own in sheet.owns.items():  # one place with a reading of its own: the reading of its form isn't used there
        _own_reading(job, sheet, n_, own)
    for n_, (word, theirs) in enumerate(zip(sheet.words, sheet.persons)):
        if n_ in sheet.owns:
            continue
        quotation = ocrwords.mark_before(word[0]) and _opens_a_quotation(
            word[0], ocrwords.following_on_line(sheet.wcs, n_)
        )
        for t, p in _parts_apart(job, *word):
            _form_at_word(run, job, sheet, t, p, theirs, quotation)
    _loose_operators(job, sheet)
    job.covered.update(sheet.here)
    for c, n in sheet.un.items():
        if n:
            job.missed[c][sheet.pno] = n
    _write_words(run, job, sheet)


def _read_words(run: ApplyRun, job: _Words, sheet: _WordsOnPage):
    """The page's words and the operators that draw them; which are a person's, and which have a reading of their own."""
    sheet.sp, sheet.st = [], {}
    sheet.cand, sheet.conts = _page_text_ops(run, sheet.page, job.no_decoder, sheet.sp, sheet.st)
    hid = [{**c, 'mcid': 0 if c.get('tag') == 'Artifact' else None} for c in job.chars_of(sheet.pno)]
    hidden_words = list(ocrwords.words(hid)) if any(c['mcid'] == 0 for c in hid) else []
    for w in hidden_words:
        f = _form_in(job, ''.join(c['text'] for c in w))
        if f:
            job.hidden[f[0]] += 1
    sheet.wcs = list(ocrwords.words(job.chars_of(sheet.pno), job.chars_of))
    sheet.words, sheet.loose, sheet.done = _page_words(
        run, sheet.pno, sheet.wcs, sheet.cand, sheet.conts, sheet.st, sheet.sp
    )
    sheet.subs, sheet.here, sheet.un = collections.defaultdict(list), collections.Counter(), collections.Counter()
    # a word a person corrected or set back to the OCR's spelling is theirs
    sheet.persons, sheet.held = _persons(
        run, sheet.pno, sheet.wcs, sheet.words, sheet.loose, sheet.done, sheet.cand + sheet.sp, sheet.conts, sheet.st
    )
    # unsure: forms with a place here that can't be followed
    sheet.owns, sheet.unsure = (ocrwords.single_readings(sheet.wcs, job.single.get(sheet.pno, [])), set())
    astray = [row_ for row_ in job.single.get(sheet.pno, []) if not any(row_ is o for o in sheet.owns.values())]
    gone_ids = {o['id'] for o in ocrwords.single_readings(hidden_words, astray).values()}  # in text this run hid
    job.by_place += [{**row_, 'outcome': 'hidden' if row_['id'] in gone_ids else 'not_found'} for row_ in astray]
    # any other word here with this text may be that place: none gets the reading of its form
    sheet.away = {row_['text'] for row_ in astray if row_['id'] not in gone_ids}
    sheet.texts = [t for _ck, _i, t in sheet.cand + sheet.sp]
    sheet.written = []  # [(its row in the log, its operators)] of the places that get their reading here
    # in a text that a page reading rewrote: (operator, start) of a place decided here, (operator, form)
    # of one that can't be told
    sheet.settled, sheet.unclear = (set(), set())
    sheet.quoted = set()


def _own_reading(job: _Words, sheet: _WordsOnPage, n_, own):
    """One place with a reading of its own (its row in log by_place): the reading of its form is not used there."""
    t, p = sheet.words[n_]
    c = own['text']
    a = t.find(c)
    b = a + len(c)
    job.exact[c] += 1
    a, reads = ocrwords.at_its_mark(t, a, b, own['reads'])
    rs = opwords.runs(p[a:b]) if p is not None else []
    parts = (
        opwords.share_out([sheet.cand[k][2][x:y] for k, x, y in rs], reads)
        if rs and all(k < len(sheet.cand) for k, *_ in rs)
        else None
    )
    how = (
        'person'
        if sheet.persons[n_]
        else 'no_reading'
        if own.get('unread')
        else 'not_placed'
        if parts is None
        else 'kept'
        if reads == c
        else 'placed'
    )
    # on a page read whole: what stands there now is the page's reading
    if not sheet.persons[n_] and any(k >= len(sheet.cand) or k in sheet.done for k, *_ in rs):
        how, rs, parts = _beside_page_reading(sheet, own, c, rs, parts)
    # what stands there now, for verify.py: the reading without an ʻokina that the OCR text has no mark for
    said = ''.join(parts) if how == 'placed' else c if how == 'kept' else own['reads']
    left = {}
    if said != own['reads']:
        job.bare[c][sheet.pno] += 1
        left = {
            okinaplaces.KEY: okinaplaces.PARTIAL if how == 'placed' else okinaplaces.UNCHANGED,
            okinaplaces.ASKED: own['reads'],
        }
    job.by_place.append({**own, 'reads': said, 'outcome': how, **left})
    if how == 'placed':
        sheet.written.append((job.by_place[-1], [sheet.cand[k][:2] for k, *_ in rs]))
    (job.left_ if how == 'no_reading' else job.apart_)[c] += 1
    if how in ('not_placed', 'no_reading') and parts is None:
        sheet.unsure.add(c)
    if how != 'placed':
        return
    for (k, x, y), s_ in zip(rs, parts):
        sheet.subs[k].append((x, y, s_))
    job.n_split += len(rs) > 1
    job.n_places += 1


def _beside_page_reading(sheet: _WordsOnPage, own, c, rs, parts):
    """A place on a page that was read whole: what stands there now is the page's reading, and this one is held against it."""
    now = [(k, ocrwords.word_now(sheet.done.get(k, sheet.texts[k]), sheet.texts[k], x)) for k, x, _y in rs]
    said = []  # as a reader gives it: a spoken text stands for the characters of its operator
    for (k, x, _y), (_k, m) in zip(rs, now):
        if k >= len(sheet.cand):
            ck, i, _t = sheet.sp[k - len(sheet.cand)]
            m = ocrwords.word_now(
                sheet.done.get(k, sheet.texts[k]),
                _spoken_there(sheet.conts[ck][1], i, sheet.st[(ck, i)][4]['res']) or '',
                x,
            )
        said.append(m)
    alone = len(rs) == 1 and rs[0][0] < len(sheet.cand) and rs[0][0] not in sheet.held
    how = 'in_page_reading' if own.get('unread') else ocrwords.beside_page_reading(own, said, alone)
    sheet.settled |= {(k, m.start()) for k, m in now if m}
    sheet.unclear |= {(k, c) for k, m in now if not m}
    if how == 'placed':
        k, m = now[0]
        x = m.start() + m.group(0).find(c)
        y = x + len(c)
        x, reads = ocrwords.at_its_mark(sheet.texts[k], x, y, own['reads'])
        rs, parts = [(k, x, y)], [reads]
        how = 'kept' if reads == c else how
    return how, rs, parts


def _form_at_word(run: ApplyRun, job: _Words, sheet: _WordsOnPage, t, p, theirs, quotation=False):
    """One word: when it is a form, or a form run together with a common word, it is to be respelled (subs) or counted."""
    f = _form_in(job, t, quotation)
    if f and quotation:
        sheet.quoted.add(f[0])
    glue = None
    if theirs:
        if f and p is not None:
            job.exact[f[0]] += f[0] == ocrwords.core(t)
            sheet.here[f[0]] += 1
        return
    if not f:
        glue = _run_together(run, job, t)
        if not glue:
            return
        c, a, b = glue[:3]
        f = (c, a, b, ocrwords.at_its_mark(t, a, b, job.reads[c])[1])
    c, a, b, reads = f
    job.exact[c] += c == ocrwords.core(t)
    rs = opwords.runs(p[a:b]) if p is not None else []
    if any(k >= len(sheet.cand) or k in sheet.done for k, *_ in rs):
        sheet.here[c] += not glue
        return
    if ocrwords.core(t) in sheet.away:
        sheet.un[c] += 1
        return
    if reads == t[a:b] and not glue:  # only the ʻokina in front differs, and the OCR text has no mark for it
        _without_okina(job, sheet.pno, c, t, a, partial=False, quotation=quotation)
        return
    parts = opwords.share_out([sheet.cand[k][2][x:y] for k, x, y in rs], reads) if rs else None
    if glue:
        (job.glued if glue[4] and parts else job.whole).append(
            {'page': sheet.pno, 'text': ocrwords.core(t), 'form': c, 'word': glue[3]}
        )
        if not glue[4] or parts is None:
            return
        parts[0] = ' ' + parts[0]
    if parts is None:
        sheet.un[c] += 1
        return
    for (k, x, y), s_ in zip(rs, parts):
        sheet.subs[k].append((x, y, s_))
    job.found[c] += 1
    if reads != job.reads[c]:
        _without_okina(job, sheet.pno, c, t, a, partial=True, quotation=quotation)
    job.n_split += len(rs) > 1


def _loose_operators(job: _Words, sheet: _WordsOnPage):
    """The forms in operators that _page_words() could not follow, and in those a page reading left as they were."""
    # an operator whose run can't be followed letter by letter is read on its own, as is the text a page reading left as it was
    for k, (_ck, _i, t) in enumerate(sheet.cand + sheet.sp):
        if k not in sheet.loose and (k not in sheet.done or k >= len(sheet.cand) or k in sheet.held):
            continue
        apart = list(re.finditer(r'\S+', t))
        for at, m in enumerate(apart):
            after = [x.group(0) for x in apart[at + 1 : at + 1 + ocrwords.QUOTE_NEAR]]
            quotation = _opens_a_quotation(m.group(0), after)
            f = _form_in(job, m.group(0), quotation)
            # the closing mark may stand in another operator, and which of the form's places this is can't be told
            if f and f[0] in sheet.quoted:
                quotation = True
                f = _form_in(job, m.group(0), quotation)
            if not f:
                continue
            c, a, b, reads = f
            n = sheet.un if k in sheet.loose else sheet.here
            # it may be the place with a reading of its own: a person looks at it
            if k in sheet.loose and c in sheet.unsure or (k, c) in sheet.unclear:
                continue
            if ocrwords.core(m.group(0)) in sheet.away:
                if k not in sheet.loose and sheet.here[c]:  # a page's reading left it as the OCR had it
                    sheet.here[c] -= 1
                    sheet.un[c] += 1
                continue
            if (k, m.start()) in sheet.settled:
                continue
            same = reads == m.group(0)[a:b]  # only the ʻokina in front differs, and there is no mark for it here
            if same and k in sheet.loose:  # counted with the page's words
                continue
            if n[c]:
                n[c] -= 1
            if k >= len(sheet.cand) or k in sheet.held:
                job.covered[c] += 1
                continue
            if reads != job.reads[c]:
                _without_okina(job, sheet.pno, c, m.group(0), a, partial=not same, quotation=quotation)
            if same:
                continue
            sheet.subs[k].append((m.start() + a, m.start() + b, reads))
            job.found[c] += 1


def _write_words(run: ApplyRun, job: _Words, sheet: _WordsOnPage):
    """Writes the page, and notes where each single place went."""
    wrap = _respelled(run, sheet.cand, sheet.conts, sheet.st, sheet.subs, sheet.words, sheet.loose)
    if wrap:
        rw, sp_n = _write_fixes(
            run,
            sheet.page,
            sheet.conts,
            wrap,
            sheet.st,
            olds={(ck, i): t for ck, i, t in sheet.cand},
            fit=_fit(sheet.cand, sheet.subs, _drawn(sheet.words)),
        )
        job.per_page[sheet.pno] = sum(len(w) for w in wrap.values())
        job.n_rewritten += rw
        job.n_spans += sp_n
        job.span_why.update(run._SPAN_WHY if sp_n else {})
    for row_, ops in sheet.written:  # verify.py holds the run and the word against the place
        row_['runs'] = [
            list(x)
            for x in dict.fromkeys(
                (None if ck == 'page' else skey(sheet.conts[ck][0]), sheet.st[(ck, i)][3]) for ck, i in ops
            )
        ]


def _form_row(job: _Words, t, r):
    # on running heads and other text this run hid
    gone = min(job.hidden[t], max(0, (job.expected.get(t) or 0) - job.exact[t]))
    return {
        'text': t,
        'reads': r,
        'found': job.found[t],
        'expected': job.expected.get(t),
        **({'in_page_readings': job.covered[t]} if job.covered[t] else {}),
        **({'single_places': job.apart_[t]} if job.apart_[t] else {}),
        **({'unread_places': job.left_[t]} if job.left_[t] else {}),
        **({'note': job.reads[t]} if job.reads[t] != r else {}),
        **({'hidden': gone} if gone else {}),
        **({'no_mark': sum(job.bare[t].values())} if t in job.bare else {}),
        **(
            {'not_placed': sum(job.missed[t].values()), 'not_placed_pages': sorted(job.missed[t])}
            if job.missed[t]
            else {}
        ),
    }


def _bare_places(job: _Words) -> dict[str, Any]:
    return {
        'places': sum(n for pages in job.bare.values() for n in pages.values()),
        'pages': sorted({page for pages in job.bare.values() for page in pages}),
    }


def _defer_words(run: ApplyRun, job: _Words):
    """What a person has to look at: words that no place, or only some, got a reading for."""
    lost = [x for x in job.by_place if x['outcome'] in ('not_found', 'not_placed')]
    if lost:
        run.log['deferred'].append(
            {
                'what': f'OCR words with a reading of their own that were not corrected: {len(lost)}',
                'why': "the pipeline can't follow the text there; a person checks each against the scan: "
                + ', '.join(f'"{x["text"]}", read as "{x["reads"]}" (PDF {x["page"]})' for x in lost),
                'pages': sorted({x['page'] for x in lost}),
            }
        )
    unread = [x for x in job.by_place if x['outcome'] == 'no_reading']
    if unread:
        run.log['deferred'].append(
            {
                'what': f'OCR words left with their OCR spelling in single places: {len(unread)}',
                'why': 'the scan may print these words in two ways, and the AI gave no usable reading of these places. The reading of the same word elsewhere '
                'was not used here. A person checks each against the scan: '
                + ', '.join(f'"{x["text"]}" (PDF {x["page"]})' for x in unread),
                'pages': sorted({x['page'] for x in unread}),
            }
        )
    other = [x for x in job.by_place if x['outcome'] == 'page_differs']
    if other:
        run.log['deferred'].append(
            {
                'what': f'OCR words that the AI read in two ways: {len(other)}',
                'why': "the AI read each of these words from its own crop and once more with its whole page. The page's reading stands, and it is another one "
                "or can't be compared, so a person checks the word against the scan: "
                + ', '.join(f'"{x["text"]}", from its crop "{x["reads"]}" (PDF {x["page"]})' for x in other),
                'pages': sorted({x['page'] for x in other}),
            }
        )
    rows = run.log['ocr_words']['by_form']
    short = [x for x in rows if x.get('not_placed')]
    # met only on pages read whole, or hidden: handled there
    missing = [x['text'] for x in rows if not x['found'] and not any(x.get(k) for k in ocrwords.MET)]
    if short:
        run.log['deferred'].append(
            {
                'what': f'OCR word forms not corrected in every place: {len(short)}',
                'why': "the pipeline can't follow the text there; a person checks each page against the scan: "
                + ', '.join(
                    '{} ({} of {} places)'.format(x['text'], *ocrwords.placed(x, run.log['ocr_words'])) for x in short
                ),
                'pages': sorted({p for x in short for p in x['not_placed_pages']}),
            }
        )
    if left := okinaplaces.left_out(run.log['ocr_words']):
        run.log['deferred'].append(
            {
                'what': f'OCR word forms not corrected in every place, where the ʻokina at the start was left out: {len({x["text"] for x in left})}',
                'why': 'the AI or a person read an ʻokina at the start of these words, and it was not written in these places. A person checks each place '
                f'against the scan. {okinaplaces.reasons(left)}',
                'pages': sorted({x['page'] for x in left}),
            }
        )
    if missing:
        run.log['deferred'].append(
            {
                'what': f'{len(missing)} OCR word forms with a reading were not found in the page text',
                'why': "each may be drawn in a form several pages share, or in text the pipeline can't follow; a person checks them: "
                + ', '.join(missing),
            }
        )


def op_ocr_words(run: ApplyRun, spec):
    """Each work-order item names an OCR word form ("nibbiina") and how the scan prints it ("nibbāna"). The page's words are the
    audit's (ocrwords.words), each followed to the text operators that draw it (_page_words, #224): one operator or several, a
    word that is the form is respelled in all of them (_respelled), punctuation, a note number and a possessive kept. An
    operator is wrapped in /Span <</ActualText (…)>> BDC … EMC or, in an OCR layer that allows it, rewritten (_write_fixes).
    Only operators inside marked content with an MCID, not inside an artifact and not already inside an ActualText span are
    changed: on the page, or in a form XObject drawn from that one place (_page_text_ops: OCRmyPDF 17's OCR layer). A place
    that can't be followed is counted by page (not_placed). A form run together with a common word is listed: split
    from it when that is sure (run_together), else left as it is (run_together_left)."""
    job = _Words()
    job.fixes = {
        it['text']: it['reads'] for it in spec or [] if isinstance(it, dict) and it.get('text') and it.get('reads')
    }
    # only its note number was left out: the OCR's text is right
    job.fixes = {t: r for t, r in job.fixes.items() if pagereads.with_note(t, r) != t}
    # a work order that skipped lib/workorder_check.py
    for t in [t for t, r in job.fixes.items() if ocrwords.added_marks(t, r)]:
        reject(
            run,
            f'ocr_words "{t}"',
            f'the reading "{job.fixes.pop(t)}" adds a punctuation mark the OCR text does not have: the word keeps its OCR text',
        )
    for it in run.wo.get('ocr_places') or []:
        if ocrwords.added_marks(it['text'], it['reads']):
            reject(
                run,
                f'ocr_places {it["id"]}',
                f'the reading "{it["reads"]}" adds a punctuation mark the OCR text does not have: the word keeps its OCR text',
            )
    job.single = places_read(run)
    if not job.fixes and not job.single:
        return
    # what became of each single place; how many a form has with a reading of their own, and without one
    job.by_place, job.apart_, job.left_ = ([], collections.Counter(), collections.Counter())
    job.expected = {it['text']: it.get('count') for it in spec if isinstance(it, dict) and it.get('text') in job.fixes}
    job.reads = {t: pagereads.with_note(t, r) for t, r in job.fixes.items()}
    # covered: met in text a page reading or a person already gave its spelling
    job.found, job.covered, job.hidden, job.exact = (collections.Counter() for _ in range(4))
    job.bare, job.without = collections.defaultdict(collections.Counter), collections.Counter()
    job.missed, job.glued, job.whole, job.per_page, job.no_decoder = (
        collections.defaultdict(collections.Counter),
        [],
        [],
        {},
        set(),
    )
    job.n_rewritten = job.n_split = job.n_places = job.n_spans = 0
    job.span_why = collections.Counter()
    job.chars_of = lambda pg: run.PL.pages[pg - 1].chars

    job.seen, job.ends = None, tuple(t for t in job.fixes if ocrwords.suspect(t))

    for pno, page in enumerate(run.pages, 1):
        _respell_page(run, job, pno, page)

    run.log['ocr_words'] = {
        'forms': len(job.fixes),
        'operators': sum(job.per_page.values()),
        'pages': sorted(job.per_page),
        'by_form': [_form_row(job, t, r) for t, r in job.fixes.items()],
        'rewritten': job.n_rewritten,
        # #224: why a place got spoken text
        **({'spans': job.n_spans, 'spans_why': dict(job.span_why)} if job.n_spans else {}),
        **({'by_place': sorted(job.by_place, key=lambda x: x['id'])} if job.by_place else {}),
        'fonts_without_map': sorted(job.no_decoder),
        **({'words_in_pieces': job.n_split} if job.n_split else {}),
        **({'run_together': job.glued} if job.glued else {}),
        **({'run_together_left': job.whole} if job.whole else {}),
        # every place without its first ʻokina, those with a reading of their own included, whose form may have no row in by_form
        **({'no_mark': _bare_places(job)} if job.bare else {}),
        **({okinaplaces.KEY: okinaplaces.log_rows(job.without)} if job.without else {}),
    }
    if job.per_page:
        written, whole = run.log['ocr_words'], 'written into the OCR text' if job.n_rewritten else 'given as ActualText'
        done = okinaplaces.full(written) + okinaplaces.full_single(written)
        for what, places in (
            (f'OCR words: printed spelling {whole}', done),
            (f'OCR words: spelling without its first ʻokina {whole}', sum(job.found.values()) + job.n_places - done),
        ):
            if places:
                ok(run, what, places)
    _defer_words(run, job)
