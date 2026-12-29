"""apply_ocr.py: the hidden text of scanned pages: misread words given the reading that was approved for them.

    apply_ocr.setup(run)
    op_ocr_words(run, spec)          each misread form the work order names, wherever it stands in the book
    op_page_readings(run, spec)      a page's own reading, each word at its place
    op_ocr_corrections(run)          what a person typed beside the page image (APPLY_OCR_CORRECTIONS)
    _write_fixes(run, …)             the one writer: in the layer's own font where it has the letters, else in a hidden font of the
                                     pipeline's own (lib/hidfont.py), else as spoken text
    now_cut(run, …), run_text_now(run, …)    a run's text after these steps, for the steps that read it later

The image of the page is never touched, and no text is written that nobody approved. review/ocrcover.py counts this file among
the code whose change ends the approval of a text it could now place differently.
"""

import bisect, collections, difflib, itertools, json, re, unicodedata
from typing import Any

import pikepdf

from lib import hidfont, mcsplit, ocrfix, ocrgap, ocrwords, opwords, pagereads, scripts, settings, tagfix
from lib.apply_fonts import _font_name, _inherited
from lib.apply_run import ApplyRun, ok, reject
from lib.apply_tree import TEXT_OPS, S, _parsed, all_elems, is_elem, kids, mapped, own_mcids, skey


def setup(run: ApplyRun) -> None:
    run._FORM_USES = None  # form objgen -> how many times a page draws it (_form_uses), counted once
    run._FONT_MAPS = {}  # font objgen -> its ToUnicode as {code: text} and back, with codes added
    # page objgen -> the original text of each operator rewritten in place
    run._REWRITTEN = collections.defaultdict(list)
    # page objgen -> [old text, new text] per operator rewritten, in drawing order
    run._REWRITES = collections.defaultdict(list)
    # page objgen -> [stream, MCID] of each of those operators' runs (review 10 F10), and True after them where the text is part
    # of a longer word of its run (#224: a word in pieces)
    run._REWRITE_AT = collections.defaultdict(list)
    # #215: per run (page, MCID), what the OCR rewrites and spoken-text fixes changed there, for the steps that read the run later:
    # the character codes added (+) or taken out (-) by a rewrite in place, the runs rewritten in place, and
    # [(old text, new text)] per operator changed (rewritten or spoken text)
    run._RUN_DELTA = collections.Counter()
    run._RUN_REWRITTEN = set()
    run._RUN_SUBS = collections.defaultdict(list)
    # #224: which of the source's characters each code of a run stands for, so that the language step still finds its places in a
    # run with corrected words: (page, MCID) -> [(first source character, last, the character now, or None where it is the
    # source's own)], or None: not known. A word the OCR missed stands for none: '\0' before its character
    run._RUN_MAP = {}
    # #224: the hidden font (lib/hidfont.py). An OCR layer not in OCRmyPDF's shape has no room in its own font for new letters, and
    # spoken text reaches few readers there: a corrected word is written in a blank font of the pipeline's own, at the old word's
    # place. vertical? -> the font's map; layer font -> its decoder
    run._HID, run._HID_DEC = {}, {}
    run._ADDED = collections.defaultdict(list)  # #215: page objgen -> [OCR word, words written in the gap after it]
    run._RW_KEYS = set()  # (container key, instruction index) rewritten in place by the last _write_fixes
    # why the last _write_fixes wrapped an operator in spoken text: 'draft', 'visible', 'font'
    run._SPAN_WHY = collections.Counter()
    # #224: (page objgen, container key) -> {instruction index: the source's text of an operator rewritten or added}
    run._SOURCE = {}
    # #224: as _SOURCE, for the stretches kept of an operator that was split: (its [old, new] in _REWRITES, that text's parts, the
    # list this stretch is in, its place there). A later step's change of it goes into the same pair, so verify has one pair a
    # source operator
    run._PAIR = {}
    # #119 4b: draft readings a person who reads the language approved on the OCR approval ("I read …"), as <page>:<sha256 of the
    # reading's exact text>, …; review/sessions.py reapply() passes them from the run's own record (review/ocr.py cjk_checked).
    # #227: a page number alone approves nothing, since the wording on a page can change after the approval
    run.CJK_CHECKED = collections.defaultdict(set)
    for x in settings.text('APPLY_CJK_CHECKED').split(','):
        page, _, sha = x.strip().partition(':')
        if page.isdigit() and re.fullmatch('[0-9a-f]{64}', sha):
            run.CJK_CHECKED[int(page)].add(sha)
    run.OCR_CORRECTED = set()  # pages whose correction was attached
    # #224: {page: {the number of each source character in the person's words: what the box held of its word that the person
    # left}}. The other words of such a page keep the AI's readings; a corrected page not named here (a correction with no
    # `start`) is the person's whole
    run.OCR_MINE = {}
    run.CORR_RUNS = set()  # #215: (page, MCID) runs whose words a person's correction changed


_drawn = lambda words: [(w, opwords.runs(p)) for w, p in words if p]
COMMON = 20  # a word the OCR ran together with a form must stand alone this often in the book
# split only after one of these words, and only from a form of this many letters (161r)
GLUE, GLUED = (('the', 'of', 'and'), 5)


def places_read(run: ApplyRun) -> dict[int, list[dict[str, Any]]]:
    """{page: [place]}: the places of a word form that have a reading of their own (lib/ocrwords.py), a note number put back as for a form."""
    out = collections.defaultdict(list)
    for it in run.wo.get('ocr_places') or []:
        if not ocrwords.added_marks(it['text'], it['reads']):
            out[it['page']].append({**it, 'reads': pagereads.with_note(it['text'], it['reads'])})
    return out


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


def op_ocr_words(run: ApplyRun, spec):
    """Each work-order item names an OCR word form ("nibbiina") and how the scan prints it ("nibbāna"). The page's words are the
    audit's (ocrwords.words), each followed to the text operators that draw it (_page_words, #224): one operator or several, a
    word that is the form is respelled in all of them (_respelled), punctuation, a note number and a possessive kept. An
    operator is wrapped in /Span <</ActualText (…)>> BDC … EMC or, in an OCR layer that allows it, rewritten (_write_fixes).
    Only operators inside marked content with an MCID, not inside an artifact and not already inside an ActualText span are
    changed: on the page, or in a form XObject drawn from that one place (_page_text_ops: OCRmyPDF 17's OCR layer). A place
    that can't be followed is counted by page (not_placed). A form run together with a common word is listed: split
    from it when that is sure (run_together), else left as it is (run_together_left)."""
    fixes = {
        it['text']: it['reads'] for it in spec or [] if isinstance(it, dict) and it.get('text') and it.get('reads')
    }
    # only its note number was left out: the OCR's text is right
    fixes = {t: r for t, r in fixes.items() if pagereads.with_note(t, r) != t}
    # a work order that skipped lib/workorder_check.py
    for t in [t for t, r in fixes.items() if ocrwords.added_marks(t, r)]:
        reject(
            run,
            f'ocr_words "{t}"',
            f'the reading "{fixes.pop(t)}" adds a punctuation mark the OCR text does not have: the word keeps its OCR text',
        )
    for it in run.wo.get('ocr_places') or []:
        if ocrwords.added_marks(it['text'], it['reads']):
            reject(
                run,
                f'ocr_places {it["id"]}',
                f'the reading "{it["reads"]}" adds a punctuation mark the OCR text does not have: the word keeps its OCR text',
            )
    single = places_read(run)
    if not fixes and not single:
        return
    # what became of each single place; how many a form has with a reading of their own, and without one
    by_place, apart_, left_ = ([], collections.Counter(), collections.Counter())
    expected = {it['text']: it.get('count') for it in spec if isinstance(it, dict) and it.get('text') in fixes}
    reads = {t: pagereads.with_note(t, r) for t, r in fixes.items()}
    # covered: met in text a page reading or a person already gave its spelling
    found, covered, hidden, exact = (collections.Counter() for _ in range(4))
    missed, glued, whole, per_page, no_decoder = collections.defaultdict(collections.Counter), [], [], {}, set()
    n_rewritten = n_split = n_places = n_spans = 0
    span_why = collections.Counter()
    chars_of = lambda pg: run.PL.pages[pg - 1].chars

    def form(t):
        """The form the word t is: (form, start, end) of the part to respell, or None."""
        c = ocrwords.core(t)
        a = t.find(c) if c else 0
        # "viida).26" (a note number; OCR also turns letters into digits, so only as a second try), "viida's"
        if c not in fixes:
            m = re.match(r'^(\W*)(.*?)(\W+\d+\W*)$', t, re.S) or re.match(r"^(\W*)(.*?)(['’]s\W*)$", t, re.S)
            if not m or m.group(2) not in fixes:
                return None
            c, a = m.group(2), len(m.group(1))
        # ‘ina → ʻāina, never ‘ʻāina
        return (c, a - bool(reads[c].startswith(ocrwords.OKINA) and a and t[a - 1] in pagereads.OKINA_LIKE), a + len(c))

    def apart(t, p):
        """A word that isn't a form, as the parts between the raised tone or note numbers drawn on their own beside them ("3", "k'e", "4"; the
        compound "hsi", "1", "-k'e", "4"), each compared by itself. A number inside the word parts it only before a hyphen, and digits in a
        letter's own piece never do: the OCR makes them of letters."""
        if p is None or form(t):
            return [(t, p)]
        at, out, cur = 0, [], None
        for _k, x, y in opwords.runs(p):
            a, at = at, at + y - x
            s = t[a:at]
            if any(ch.isalpha() for ch in s):
                cur = (cur[0] if cur else a, at)
            elif cur and any(ch.isdigit() for ch in s) and t[at : at + 1] in ('-', '‐'):
                out.append(cur)
                cur = None
        if cur:
            out.append(cur)
        return [(t[a:b], p[a:b]) for a, b in out] or [(t, p)]

    seen, ends = None, tuple(fixes)

    def run_together(t):
        """A form at the start or end of a longer word whose rest is a word the book has COMMON times or more ("thejhiinas"): (form, its start,
        its end, that word, whether the two are surely two words), or None. Real words look the same ("aniitman" is anātman, not "an ātman"), so
        sure (161r) is only one of GLUE in front of a form of GLUED letters or more, when no other form fits and the book has the longer word once."""
        nonlocal seen
        c = ocrwords.core(t)
        if not c.startswith(ends) and not c.endswith(ends):
            return None
        if seen is None:
            seen = collections.Counter(
                ocrwords.core(''.join(x['text'] for x in w)).lower()
                for pg in range(1, len(run.pages) + 1)
                for w in ocrwords.words(chars_of(pg), chars_of)
            )
        a = t.find(c)
        fits = [(f, a, a + len(f), c[len(f) :]) for f in fixes if c.startswith(f)] + [
            (f, a + len(c) - len(f), a + len(c), c[: -len(f)]) for f in fixes if c.endswith(f)
        ]
        fits = sorted(
            (x for x in fits if len(x[3]) > 1 and x[3].isalpha() and seen[x[3].lower()] >= COMMON),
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
            and seen[c.lower()] == 1,
        )

    for pno, page in enumerate(run.pages, 1):
        sp, st = [], {}
        cand, conts = _page_text_ops(run, page, no_decoder, sp, st)
        hid = [{**c, 'mcid': 0 if c.get('tag') == 'Artifact' else None} for c in chars_of(pno)]
        hidden_words = list(ocrwords.words(hid)) if any(c['mcid'] == 0 for c in hid) else []
        for w in hidden_words:
            f = form(''.join(c['text'] for c in w))
            if f:
                hidden[f[0]] += 1
        wcs = list(ocrwords.words(chars_of(pno), chars_of))
        words, loose, done = run._page_words(pno, wcs, cand, conts, st, sp)
        subs, here, un = collections.defaultdict(list), collections.Counter(), collections.Counter()
        # a word a person corrected or set back to the OCR's spelling is theirs
        persons, held = _persons(run, pno, wcs, words, loose, done, cand + sp, conts, st)
        # unsure: forms with a place here that can't be followed
        owns, unsure = (ocrwords.single_readings(wcs, single.get(pno, [])), set())
        astray = [row_ for row_ in single.get(pno, []) if not any(row_ is o for o in owns.values())]
        gone_ids = {o['id'] for o in ocrwords.single_readings(hidden_words, astray).values()}  # in text this run hid
        by_place += [{**row_, 'outcome': 'hidden' if row_['id'] in gone_ids else 'not_found'} for row_ in astray]
        # any other word here with this text may be that place: none gets the reading of its form
        away = {row_['text'] for row_ in astray if row_['id'] not in gone_ids}
        texts = [t for _ck, _i, t in cand + sp]
        written = []  # [(its row in the log, its operators)] of the places that get their reading here
        # in a text that a page reading rewrote: (operator, start) of a place decided here, (operator, form)
        # of one that can't be told
        settled, unclear = (set(), set())
        for n_, own in owns.items():  # one place with a reading of its own: the reading of its form isn't used there
            t, p = words[n_]
            c = own['text']
            a = t.find(c)
            b = a + len(c)
            exact[c] += 1
            a -= bool(own['reads'].startswith(ocrwords.OKINA) and a and t[a - 1] in pagereads.OKINA_LIKE)
            rs = opwords.runs(p[a:b]) if p is not None else []
            parts = (
                opwords.share_out([cand[k][2][x:y] for k, x, y in rs], own['reads'])
                if rs and all(k < len(cand) for k, *_ in rs)
                else None
            )
            how = (
                'person'
                if persons[n_]
                else 'no_reading'
                if own.get('unread')
                else 'not_placed'
                if parts is None
                else 'kept'
                if own['reads'] == c
                else 'placed'
            )
            # on a page read whole: what stands there now is the page's reading
            if not persons[n_] and any(k >= len(cand) or k in done for k, *_ in rs):
                now = [(k, ocrwords.word_now(done.get(k, texts[k]), texts[k], x)) for k, x, _y in rs]
                said = []  # as a reader gives it: a spoken text stands for the characters of its operator
                for (k, x, _y), (_k, m) in zip(rs, now):
                    if k >= len(cand):
                        ck, i, _t = sp[k - len(cand)]
                        m = ocrwords.word_now(
                            done.get(k, texts[k]), _spoken_there(conts[ck][1], i, st[(ck, i)][4]['res']) or '', x
                        )
                    said.append(m)
                alone = len(rs) == 1 and rs[0][0] < len(cand) and rs[0][0] not in held
                how = 'in_page_reading' if own.get('unread') else ocrwords.beside_page_reading(own, said, alone)
                settled |= {(k, m.start()) for k, m in now if m}
                unclear |= {(k, c) for k, m in now if not m}
                if how == 'placed':
                    k, m = now[0]
                    x = m.start() + m.group(0).find(c)
                    before = own['reads'].startswith(ocrwords.OKINA) and texts[k][max(0, x - 1) : x] in tuple(
                        pagereads.OKINA_LIKE
                    )
                    rs, parts = [(k, x - before, x + len(c))], [own['reads']]
            by_place.append({**own, 'outcome': how})
            if how == 'placed':
                written.append((by_place[-1], [cand[k][:2] for k, *_ in rs]))
            (left_ if how == 'no_reading' else apart_)[c] += 1
            if how in ('not_placed', 'no_reading') and parts is None:
                unsure.add(c)
            if how != 'placed':
                continue
            for (k, x, y), s_ in zip(rs, parts):
                subs[k].append((x, y, s_))
            n_split += len(rs) > 1
            n_places += 1
        for t, p, theirs in (
            (*x, f_) for n_, (w, f_) in enumerate(zip(words, persons)) if n_ not in owns for x in apart(*w)
        ):
            f = form(t)
            glue = None
            if theirs:
                if f and p is not None:
                    exact[f[0]] += f[0] == ocrwords.core(t)
                    here[f[0]] += 1
                continue
            if not f:
                glue = run_together(t)
                if not glue:
                    continue
                f = glue[:3]
            c, a, b = f
            exact[c] += c == ocrwords.core(t)
            rs = opwords.runs(p[a:b]) if p is not None else []
            if any(k >= len(cand) or k in done for k, *_ in rs):
                here[c] += not glue
                continue
            if ocrwords.core(t) in away:
                un[c] += 1
                continue
            parts = opwords.share_out([cand[k][2][x:y] for k, x, y in rs], reads[c]) if rs else None
            if glue:
                (glued if glue[4] and parts else whole).append(
                    {'page': pno, 'text': ocrwords.core(t), 'form': c, 'word': glue[3]}
                )
                if not glue[4] or parts is None:
                    continue
                parts[0] = ' ' + parts[0]
            if parts is None:
                un[c] += 1
                continue
            for (k, x, y), s_ in zip(rs, parts):
                subs[k].append((x, y, s_))
            found[c] += 1
            n_split += len(rs) > 1
        # an operator whose run can't be followed letter by letter is read on its own, as is the text a page reading left as it was
        for k, (_ck, _i, t) in enumerate(cand + sp):
            if k not in loose and (k not in done or k >= len(cand) or k in held):
                continue
            for m in re.finditer(r'\S+', t):
                f = form(m.group(0))
                if not f:
                    continue
                c, a, b = f
                n = un if k in loose else here
                # it may be the place with a reading of its own: a person looks at it
                if k in loose and c in unsure or (k, c) in unclear:
                    continue
                if ocrwords.core(m.group(0)) in away:
                    if k not in loose and here[c]:  # a page's reading left it as the OCR had it
                        here[c] -= 1
                        un[c] += 1
                    continue
                if (k, m.start()) in settled:
                    continue
                if n[c]:
                    n[c] -= 1
                if k >= len(cand) or k in held:
                    covered[c] += 1
                    continue
                subs[k].append((m.start() + a, m.start() + b, reads[c]))
                found[c] += 1
        covered.update(here)
        for c, n in un.items():
            if n:
                missed[c][pno] = n
        wrap = run._respelled(cand, conts, st, subs, words, loose)
        if wrap:
            rw, sp_n = _write_fixes(
                run,
                page,
                conts,
                wrap,
                st,
                olds={(ck, i): t for ck, i, t in cand},
                fit=run._fit(cand, subs, _drawn(words)),
            )
            per_page[pno] = sum(len(w) for w in wrap.values())
            n_rewritten += rw
            n_spans += sp_n
            span_why.update(run._SPAN_WHY if sp_n else {})
        for row_, ops in written:  # verify.py holds the run and the word against the place
            row_['runs'] = [
                list(x)
                for x in dict.fromkeys((None if ck == 'page' else skey(conts[ck][0]), st[(ck, i)][3]) for ck, i in ops)
            ]

    def row(t, r):
        gone = min(hidden[t], max(0, (expected.get(t) or 0) - exact[t]))  # on running heads and other text this run hid
        return {
            'text': t,
            'reads': r,
            'found': found[t],
            'expected': expected.get(t),
            **({'in_page_readings': covered[t]} if covered[t] else {}),
            **({'single_places': apart_[t]} if apart_[t] else {}),
            **({'unread_places': left_[t]} if left_[t] else {}),
            **({'note': reads[t]} if reads[t] != r else {}),
            **({'hidden': gone} if gone else {}),
            **({'not_placed': sum(missed[t].values()), 'not_placed_pages': sorted(missed[t])} if missed[t] else {}),
        }

    run.log['ocr_words'] = {
        'forms': len(fixes),
        'operators': sum(per_page.values()),
        'pages': sorted(per_page),
        'by_form': [row(t, r) for t, r in fixes.items()],
        'rewritten': n_rewritten,
        **({'spans': n_spans, 'spans_why': dict(span_why)} if n_spans else {}),  # #224: why a place got spoken text
        **({'by_place': sorted(by_place, key=lambda x: x['id'])} if by_place else {}),
        'fonts_without_map': sorted(no_decoder),
        **({'words_in_pieces': n_split} if n_split else {}),
        **({'run_together': glued} if glued else {}),
        **({'run_together_left': whole} if whole else {}),
    }
    if per_page:
        ok(
            run,
            'OCR words: printed spelling written into the OCR text'
            if n_rewritten
            else 'OCR words: printed spelling given as ActualText',
            sum(found.values()) + n_places,
        )
    lost = [x for x in by_place if x['outcome'] in ('not_found', 'not_placed')]
    if lost:
        run.log['deferred'].append(
            {
                'what': f'OCR words with a reading of their own that were not corrected: {len(lost)}',
                'why': "the pipeline can't follow the text there; a person checks each against the scan: "
                + ', '.join(f'"{x["text"]}", read as "{x["reads"]}" (PDF {x["page"]})' for x in lost),
                'pages': sorted({x['page'] for x in lost}),
            }
        )
    unread = [x for x in by_place if x['outcome'] == 'no_reading']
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
    other = [x for x in by_place if x['outcome'] == 'page_differs']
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
                + ', '.join('{} ({} of {} places)'.format(x['text'], *ocrwords.placed(x)) for x in short),
                'pages': sorted({p for x in short for p in x['not_placed_pages']}),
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


# ================================================================== page readings: each OCR word on a Hawaiian page given its printed spelling at its own place


def _form_uses(run: ApplyRun):
    """How many times each form XObject is drawn from a page (by object), counted once per run."""
    if run._FORM_USES is None:
        run._FORM_USES = collections.Counter()
        for pg in run.pages:
            for ins in _parsed(run, pg):
                if str(ins.operator) == 'Do':
                    x = ((pg.obj.get('/Resources') or {}).get('/XObject') or {}).get(ins.operands[0])
                    if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form':
                        run._FORM_USES[x.objgen] += 1
    return run._FORM_USES


def _page_text_ops(run: ApplyRun, page, no_decoder=None, spanned=None, state=None, other=None):
    """The page's OCR text in drawing order: [(container, instruction index, text)] for each text-showing operator in
    tagged content (an MCID, not an artifact, not already in an ActualText span), and {container key: (container,
    instructions)}. A form XObject drawn from only this one place is followed (OCRmyPDF 17 draws each page's OCR layer
    in its own form, with its own MCIDs); a shared form is not, since a change there would show wherever it is drawn.
    spanned: a list that gets the operators already inside an ActualText span, in the same shape (to count, not change).
    state: a dict that gets {(container key, instruction index): (font, text render mode, horizontal scaling, MCID of its run,
    {fs, tc, tw: the font size, letter and word spacing; name: the font's resource name; res: the resources it is in})} per candidate.
    other: a list that gets the page's remaining text operators (decoration, untagged, already in a span), in the same shape."""
    conts, cand, decs = {}, [], {}

    def walk(c, ckey, res, depth, tr=0, tz=100.0, more=(0.0, 0.0, 0.0, None)):
        fs, tc, tw, fname = more
        fonts = (res.get('/Font') or {}) if res is not None else {}
        xobjs = (res.get('/XObject') or {}) if res is not None else {}
        ins_list = _parsed(run, c)
        conts[ckey] = (c, ins_list)
        stack, gs, cur, mcs = [], [], None, []
        for i, ins in enumerate(ins_list):
            op, ops = str(ins.operator), ins.operands
            if op == 'Tr' and ops:
                tr = int(ops[0])
            elif op == 'Tz' and ops:
                tz = float(ops[0])
            elif op == 'Tc' and ops:
                tc = float(ops[0])
            elif op == 'Tw' and ops:
                tw = float(ops[0])
            elif op == '"' and len(ops) > 2:
                tw, tc = float(ops[0]), float(ops[1])
            if op in ('BDC', 'BMC'):
                props = tagfix.bdc_props(ops, res) if op == 'BDC' else None  # a named property list too (review 04 H1)
                stack.append(
                    'art'
                    if str(ops[0]) == '/Artifact'
                    else 'at'
                    if props is not None and '/ActualText' in props
                    else 'mc'
                    if props is not None and '/MCID' in props
                    else 'x'
                )
                mcs.append(
                    int(props.MCID) if props is not None and '/MCID' in props and isinstance(props.MCID, int) else None
                )
            elif op == 'EMC':
                if stack:
                    stack.pop()
                if mcs:
                    mcs.pop()
            elif op == 'q':
                gs.append((cur, tr, tz, fs, tc, tw, fname))
            elif op == 'Q':
                if gs:
                    cur, tr, tz, fs, tc, tw, fname = gs.pop()
            elif op == 'Tf':
                cur = fonts.get(ops[0])
                fs, fname = float(ops[1]), str(ops[0])
            elif op == 'Do' and depth < 3 and 'art' not in stack and 'at' not in stack:
                x = xobjs.get(ops[0])
                if (
                    isinstance(x, pikepdf.Stream)
                    and str(x.get('/Subtype')) == '/Form'
                    and _form_uses(run)[x.objgen] == 1
                    and x.objgen not in conts
                ):
                    walk(x, x.objgen, x.get('/Resources') or res, depth + 1, tr, tz, (fs, tc, tw, fname))
            elif (
                op in TEXT_OPS
                and cur is not None
                and 'mc' in stack
                and 'art' not in stack
                and ('at' not in stack or spanned is not None)
            ):
                key = cur.objgen if cur.objgen != (0, 0) else id(cur)
                if key not in decs:
                    decs[key] = run._decoder(cur)
                if decs[key] is None:
                    if no_decoder is not None:
                        no_decoder.add(_font_name(cur))
                    continue
                strs = [ops[-1]] if op != 'TJ' else [y for y in ops[0] if isinstance(y, pikepdf.String)]
                (spanned if 'at' in stack else cand).append((ckey, i, ''.join(decs[key](bytes(s)) for s in strs)))
                if state is not None:
                    state[(ckey, i)] = (
                        cur,
                        tr,
                        tz,
                        next((m for m in reversed(mcs) if m is not None), None),
                        {'fs': fs, 'tc': tc, 'tw': tw, 'name': fname, 'res': res},
                    )
            elif other is not None and op in TEXT_OPS and cur is not None:
                key = cur.objgen if cur.objgen != (0, 0) else id(cur)
                if key not in decs:
                    decs[key] = run._decoder(cur)
                strs = [ops[-1]] if op != 'TJ' else [y for y in ops[0] if isinstance(y, pikepdf.String)]
                if decs[key] is not None:
                    other.append((ckey, i, ''.join(decs[key](bytes(s)) for s in strs)))

    walk(page, 'page', page.obj.get('/Resources'), 0)
    return cand, conts


def _ocr_font_map(run: ApplyRun, f):
    """The text map of an OCR layer font whose text can be rewritten in place, or None. Only the shape OCRmyPDF writes:
    Type0, Identity-H, a ToUnicode CMap of single codes only (bfchar) and a CIDToGIDMap stream (new codes get a real glyph,
    never .notdef: PDF/UA 7.21.8). Widths come from /W and /DW, so a rewritten word keeps its width by its Tz."""
    if f is None or f.objgen == (0, 0):
        return None
    if f.objgen in run._FONT_MAPS:
        return run._FONT_MAPS[f.objgen]
    m = None
    try:
        d = (
            f.DescendantFonts[0]
            if str(f.get('/Subtype')) == '/Type0' and str(f.get('/Encoding')) == '/Identity-H'
            else None
        )
        tu = f.get('/ToUnicode')
        if d is not None and isinstance(tu, pikepdf.Stream) and isinstance(d.get('/CIDToGIDMap'), pikepdf.Stream):
            src = tu.read_bytes().decode('latin-1')
            if 'bfrange' not in src and 'beginbfchar' in src:
                cmap = {}
                for blk in re.findall(r'beginbfchar(.*?)endbfchar', src, re.S):
                    for a, b in re.findall(r'<([0-9A-Fa-f]{4})>\s*<([0-9A-Fa-f]+)>', blk):
                        cmap[int(a, 16)] = bytes.fromhex(b).decode('utf-16-be')
                widths, W = {}, list(d.get('/W') or [])
                k = 0
                while k < len(W):
                    a = int(W[k])
                    if isinstance(W[k + 1], pikepdf.Array):
                        for j, w in enumerate(W[k + 1]):
                            widths[a + j] = float(w)
                        k += 2
                    else:
                        for c in range(a, int(W[k + 1]) + 1):
                            widths[c] = float(W[k + 2])
                        k += 3
                if cmap:
                    m = {
                        'font': f,
                        'cmap': cmap,
                        'rev': {v: k for k, v in sorted(cmap.items(), reverse=True)},
                        'added': {},
                        'widths': widths,
                        'dw': float(d.get('/DW', 1000)),
                    }
    except Exception:
        m = None
    run._FONT_MAPS[f.objgen] = m
    return m


def _encode(m, text):
    """text as 2-byte codes of the font m, adding a code (and its ToUnicode entry) for each character it lacks."""
    out = bytearray()
    for ch in text:
        if ch not in m['rev']:
            code = max(m['cmap']) + 1
            if code > 0xFFFF:
                return None
            m['cmap'][code] = ch
            m['rev'][ch] = code
            m['added'][code] = ch
            # the width of the letter without its mark (ō as o), else the default
            base = unicodedata.normalize('NFD', ch)[0]
            m['widths'][code] = (
                float(hidfont.width(ch))
                if m.get('hidden')
                else m['widths'].get(m['rev'][base], m['dw'])
                if base in m['rev'] and base != ch
                else m['dw']
            )
        out += m['rev'][ch].to_bytes(2, 'big')
    return bytes(out)


def _width(m, codes):
    return sum(m['widths'].get(c, m['dw']) for c in codes)


def _glyph_at(table: bytearray, code: int) -> int:
    """The glyph a font's CIDToGIDMap gives a code, 0 past its end."""
    return int.from_bytes(table[2 * code : 2 * code + 2], 'big') if 2 * code + 2 <= len(table) else 0


def _finish_font_maps(run: ApplyRun):
    """Writes each changed OCR font's ToUnicode (bfchar blocks of 100) and gives its new codes a real glyph: the glyph of
    the letter without its mark (ō → o), else the font's first non-empty glyph. The text is invisible: only the code's
    meaning matters, and PDF/UA forbids .notdef."""
    for m in run._FONT_MAPS.values():
        if not m or not m['added']:
            continue
        f = m['font']
        d = f.DescendantFonts[0]
        g = bytearray(d.CIDToGIDMap.read_bytes())
        first = next((_glyph_at(g, c) for c in sorted(m['cmap']) if c not in m['added'] and _glyph_at(g, c)), 1)
        for code, ch in sorted(m['added'].items()):
            base = unicodedata.normalize('NFD', ch)[0]
            want = (
                hidfont.glyph(ch)
                if m.get('hidden')
                else _glyph_at(g, m['rev'][base])
                if base in m['rev'] and m['rev'][base] not in m['added']
                else 0
            )
            if len(g) < 2 * code + 2:
                g += b'\x00' * (2 * code + 2 - len(g))
            g[2 * code : 2 * code + 2] = (want or first).to_bytes(2, 'big')
        d.CIDToGIDMap.write(bytes(g))
        if '/W' in d or any(m['widths'][c] != m['dw'] for c in m['added']):
            W = d.get('/W') or pikepdf.Array()
            for code in sorted(m['added']):
                W.append(code)
                W.append(pikepdf.Array([m['widths'][code]]))
            d.W = W
        items = sorted(m['cmap'].items())
        blocks = []
        for k in range(0, len(items), 100):
            part = items[k : k + 100]
            blocks.append(
                f'{len(part)} beginbfchar\n'
                + ''.join(f'<{c:04X}> <{t.encode("utf-16-be").hex().upper()}>\n' for c, t in part)
                + 'endbfchar\n'
            )
        f.ToUnicode.write(
            (
                '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo\n<</Registry (Adobe)\n/Ordering (UCS)\n'
                '/Supplement 0\n>> def\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\n'
                'endcodespacerange\n'
                + ''.join(blocks)
                + 'endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
            ).encode('latin-1')
        )
        m['added'] = {}


def _map_stretch(was, codes, new):
    """The codes of a changed stretch: word by word when both hold as many words, else the whole stretch. was: their entries before;
    codes: their text; new: the text now."""
    old = ''.join(codes)
    at = [k for k, c in enumerate(codes) for _ in c]
    a, b = [x.span() for x in re.finditer(r'\S+', old)], [x.span() for x in re.finditer(r'\S+', new)]
    lo, hi = was[0][0], was[-1][1]
    if len(a) != len(b) or not a:
        return [(lo, hi, ch) for ch in new]
    out = []
    for j, ch in enumerate(new):
        k = next((k for k, (x, y) in enumerate(b) if x <= j < y), None)
        if k is not None:
            g = was[at[a[k][0]] : at[a[k][1] - 1] + 1]
        else:
            n = sum(1 for x, y in b if y <= j)
            g = was[at[a[n - 1][1] - 1] + 1 if n else 0 : at[a[n][0]] if n < len(a) else len(was)] or [
                was[-1] if n else was[0]
            ]
        out.append((g[0][0], g[-1][1], ch))
    return out


def now_cut(run: ApplyRun, pno, m, f, l):
    """(first, last) of the run's codes now for the source's characters f to l, a word cut in the middle taken whole, or None."""
    mp, rc = run._RUN_MAP[(pno, m)], run.run_chars(pno, m)
    f0, l0 = f, l
    while True:
        cut = [
            (lo, hi)
            for lo, hi, ch in mp
            if hi < len(rc) and (lo < f <= hi or lo <= l < hi) and not (ch or '').startswith('\0')
        ]
        if not cut:
            break
        f, l = min(f, *(x for x, _ in cut)), max(l, *(y for _, y in cut))
    for g in (''.join(c['text'] for c in rc[f:f0]).lstrip(), ''.join(c['text'] for c in rc[l0 + 1 : l + 1]).rstrip()):
        if any(ch.isalnum() for ch in g) and any(ch.isspace() for ch in g):
            return None
    us = [k for k, (lo, hi, _ch) in enumerate(mp) if lo >= f and hi <= l]
    return (us[0], us[-1]) if us and us[-1] - us[0] + 1 == len(us) else None


def now_chars(run: ApplyRun, pno, m):
    rc = run.run_chars(pno, m)
    return [rc[lo]['text'] if c is None else c.lstrip('\0') for lo, _hi, c in run._RUN_MAP[(pno, m)]]


def text_now(run: ApplyRun, pno, m, a, b):
    """The source's characters a to b of a run as the output has them."""
    g = now_cut(run, pno, m, a, b) if run._RUN_MAP.get((pno, m)) else None
    return (
        ''.join(now_chars(run, pno, m)[g[0] : g[1] + 1])
        if g
        else ''.join(c['text'] for c in run.run_chars(pno, m)[a : b + 1])
    )


def run_text_now(run: ApplyRun, pno, m, text):
    """The run's text as a reader now gets it: text (its characters as read from the source) with each operator's change
    made (#215: bookmarks follow a person's correction and the AI's page reading)."""
    at = 0  # #224: in drawing order, so a short piece ("a") is found at its own place
    for sub in run._RUN_SUBS.get((pno, m), []):
        if sub is None:
            at = 0
            continue
        old, new = sub
        o, n = old.strip(), new.strip()
        if o and o in text:
            j = text.find(o, at)
            j = text.find(o) if j < 0 else j
            if new[-1:] == ' ' and not text[j + len(o) : j + len(o) + 1].isspace():
                n += ' '  # the space written after a word on its side (_write_fixes)
            text = text[:j] + n + text[j + len(o) :]
            at = j + len(n)
        elif not o or len(run._RUN_SUBS[(pno, m)]) == 1:
            text = new
            at = 0
    return text


STRETCH = 1.25  # a short word is stretched no further over the old word's room, the rest stays empty: Preview takes the gap after wide letters for no space


def _hidden_map(run: ApplyRun, vertical):
    if vertical not in run._HID:
        f = hidfont.blank_font(run.pdf, vertical)
        w = 1000.0 if vertical else float(hidfont.CELL)
        run._HID[vertical] = run._FONT_MAPS[f.objgen] = {
            'font': f,
            'cmap': {1: ' '},
            'rev': {' ': 1},
            'added': {1: ' '},
            'widths': {1: w if vertical else float(hidfont.width(' '))},
            'dw': w,
            'hidden': not vertical,
        }
    return run._HID[vertical]


def _hidden(run: ApplyRun, ins, st):
    """(the operator's codes, does its text run down the page) when its words can be written in the hidden font, or None: visible text, a
    font whose letters or widths can't be followed, text that runs backwards."""
    if not st or len(st) < 5 or st[0] is None or st[1] != 3 or st[2] <= 0 or st[4]['fs'] <= 0:
        return None
    f = st[0]
    key = f.objgen if f.objgen != (0, 0) else id(f)
    if key not in run._HID_DEC:
        run._HID_DEC[key] = (run._decoder(f), hidfont.widths(f), f)
    dec, wd, _f = run._HID_DEC[key]
    g = hidfont.glyphs(ins, dec, wd, st[4]) if dec else None
    if not g or not g[0]:
        return None
    way = -1 if g[1] else 1
    if any(x[2] * way < -0.5 * st[4]['fs'] for x in g[0]) or sum(x[2] for x in g[0]) * way <= 0.001 * st[4]['fs']:
        return None
    return g


def _hidden_name(fonts, m):
    """The name m's font has in these resources: never one the page already uses for another font (a remediated PDF used as a source has /HC0)."""
    nm = 'HCV' if str(m['font'].Encoding) == '/Identity-V' else 'HC'
    k = next(k for k in itertools.count() if f'/{nm}{k}' not in fonts or fonts[f'/{nm}{k}'].objgen == m['font'].objgen)
    fonts[f'/{nm}{k}'] = m['font']
    return f'/{nm}{k}'


_ins = lambda ops, op: pikepdf.ContentStreamInstruction(ops, pikepdf.Operator(op))


def _hidden_text(run: ApplyRun, text, adv, tail, vertical, st, whole=False, spaced=1.0):
    """The instructions that draw text in the hidden font over a stretch adv wide (before Tz; tail of it is the spacing after its last letter),
    the layer's font and spacing put back, the pen at the stretch's end. whole: the text goes on at once after it, so it fills the stretch.
    spaced: how far apart the old letters stood, as a share of their own widths."""
    tz, x = st[2], st[4]
    m = _hidden_map(run, vertical)
    nm = _hidden_name(x['res']['/Font'], m)
    c = _encode(m, text)
    n = len(c) // 2
    rest = 0
    # down the page Tz does nothing: smaller letters where more must fit
    fs = min(x['fs'], round(-adv / n, 4)) if vertical else x['fs']
    out = [_ins([pikepdf.Name(nm), fs], 'Tf')]
    if vertical:
        out.append(_ins([round((adv + n * fs) / n, 5)], 'Tc'))
    else:
        w = hidfont.units(text) / 1000 * x['fs']
        inner = adv - tail
        z = inner / w if whole else min(inner / w, STRETCH * (spaced if spaced > 1.5 else 1))
        rest = adv - z * w
        out += [_ins([0], 'Tc'), _ins([round(z * tz, 4)], 'Tz')]
    if x['tw']:
        out.append(_ins([0], 'Tw'))
    out += [_ins([pikepdf.String(c)], 'Tj'), _ins([pikepdf.Name(x['name']), x['fs']], 'Tf'), _ins([x['tc']], 'Tc')]
    if not vertical:
        out.append(_ins([tz], 'Tz'))
    if x['tw']:
        out.append(_ins([x['tw']], 'Tw'))
    if abs(rest) > 0.001 * x['fs']:
        out.append(_ins([pikepdf.Array([round(-rest / x['fs'] * 1000, 4)])], 'TJ'))
    return out, n


def _hidden_sideways(run: ApplyRun, text, adv, st, tlm, at, whole, size):
    """The instructions that draw Latin words turned a quarter to the right, down a column, over a stretch adv long that begins at down the
    line from its matrix tlm; the layer's font, the line's matrix and the pen are put back. whole: as _hidden_text (Chrome's engine reads a space in the room left).
    size: the matrix's first two numbers, or those of the piece the word goes on in."""
    tz, x = st[2], st[4]
    fs = x['fs']
    m = _hidden_map(run, False)
    nm = _hidden_name(x['res']['/Font'], m)
    c = _encode(m, text)
    a, b_, c_, d, e, f = tlm
    dx = -0.35 * fs  # the column's middle runs through the words'
    turn = [-c_, -d, *size, e + dx * size[0] + at * c_, f + dx * size[1] + at * d]
    w = hidfont.units(text) / 1000 * fs
    out = [
        _ins([pikepdf.Name(nm), fs], 'Tf'),
        _ins([0], 'Tc'),
        _ins([round((-adv / w if whole else min(-adv / w, STRETCH)) * 100, 4)], 'Tz'),
    ] + ([_ins([0], 'Tw')] if x['tw'] else [])
    out += [
        _ins([round(v, 5) for v in turn], 'Tm'),
        _ins([pikepdf.String(c)], 'Tj'),
        _ins([pikepdf.Name(x['name']), fs], 'Tf'),
        _ins([x['tc']], 'Tc'),
        _ins([tz], 'Tz'),
    ]
    if x['tw']:
        out.append(_ins([x['tw']], 'Tw'))
    return out + [
        _ins([round(v, 5) for v in tlm], 'Tm'),
        _ins([pikepdf.Array([pikepdf.String(b''), round(-(at + adv) / fs * 1000, 4)])], 'TJ'),
    ], len(c) // 2


def _hidden_kept(run: ApplyRun, g, st):
    """The instructions that draw the letters g of a line printed down the page as they are, each at its own place, in the hidden font: PDFium
    (Chrome) reads no text down the page in most layers' own fonts, and a corrected word alone, without its line, says little."""
    x = st[4]
    fs = x['fs']
    m = _hidden_map(run, True)
    nm = _hidden_name(x['res']['/Font'], m)
    arr = []
    for y in g:
        arr += [pikepdf.String(_encode(m, y[1])), round(-(y[2] + fs) / fs * 1000, 4)]
    return (
        [_ins([pikepdf.Name(nm), fs], 'Tf'), _ins([0], 'Tc')]
        + ([_ins([0], 'Tw')] if x['tw'] else [])
        + [_ins([pikepdf.Array(arr)], 'TJ'), _ins([pikepdf.Name(x['name']), fs], 'Tf'), _ins([x['tc']], 'Tc')]
        + ([_ins([x['tw']], 'Tw')] if x['tw'] else [])
    )


def _hidden_ops(run: ApplyRun, gl, vertical, st, segs, goes_on=False, tlm=None, side={}):
    """The instructions that draw segs (hidfont.segments): [(instruction, its source text or None, codes added, the stretch's number)]. Kept
    stretches stay in the layer's font, changed ones go into the hidden font. goes_on: the operator's last word goes on in the next operator.
    side: {a stretch that lies on its side, from the line's matrix tlm: its size, as _hidden_sideways takes it}."""
    out = []
    fs = st[4]['fs']
    for j, (a, b, t) in enumerate(segs):
        g = gl[a:b]
        was = ''.join(y[1] for y in g)
        adv, tail = hidfont.room(g)
        if t is None and vertical and all(len(y[1]) == 1 for y in g):
            out += [(x, was if str(x.operator) == 'TJ' else None, 0, j) for x in _hidden_kept(run, g, st)]
        elif t is None:
            arr, buf = [], b''
            for y in g:
                buf += y[0]
                if y[3]:
                    arr += ([pikepdf.String(buf)] if buf else []) + [round(y[3], 4)]
                    buf = b''
            if buf:
                arr.append(pikepdf.String(buf))
            out.append(
                (
                    _ins([pikepdf.Array(arr)], 'TJ') if any(y[3] for y in g) else _ins([pikepdf.String(buf)], 'Tj'),
                    was,
                    0,
                    j,
                )
            )
        elif not t:
            # taken out: only its room
            out.append(
                (
                    _ins([pikepdf.Array([pikepdf.String(b'')] * vertical + [round(-adv / fs * 1000, 4)])], 'TJ'),
                    was,
                    -sum(1 for y in g if y[0]),
                    j,
                )
            )
        else:
            after = next(
                (x for x in (u if u is not None else ''.join(y[1] for y in gl[c:d]) for c, d, u in segs[j + 1 :]) if x),
                None,
            )
            on = goes_on if after is None else not after[0].isspace() and tail <= fs / 6
            if vertical:
                tail = 0
            if j in side:
                ops, n = _hidden_sideways(run, t, adv, st, tlm, sum(y[2] for y in gl[:a]), on, side[j])
            else:
                ops, n = _hidden_text(
                    run,
                    t,
                    adv,
                    min(tail, 0) if on else tail,
                    vertical,
                    st,
                    whole=on or bool(scripts.CJK.match(t.rstrip()[-1:] or ' ')),
                    spaced=(adv - tail) / (sum(abs(y[4]) for y in g) or adv),
                )
            for x in ops:
                out.append(
                    (
                        x,
                        was if str(x.operator) == 'Tj' else None,
                        n - sum(1 for y in g if y[0]) if str(x.operator) == 'Tj' else 0,
                        j,
                    )
                )
    return out


def _forget_content(run: ApplyRun, pno, c, ckey):
    """A container's text was written: the counts and reads kept for the language step are read again from it (#215)."""
    run._REWRITTEN_PAGES.clear()
    if ckey == 'page':
        for d in (run._CONTENT, run._PCOUNT):
            d.pop(pno, None)
        run._SPOKEN.pop((pno, None), None)
    else:
        for d in (run._FINS, run._FBYTES, run._FCOUNT, run._FPROPS):
            d.pop(c.objgen, None)
        run._SPOKEN.pop((pno, c.objgen), None)


_flat = lambda p: p if isinstance(p, str) else ''.join(map(_flat, p))


def _log_rewrites(run: ApplyRun):
    """log['ocr_text_rewritten']: {page: [[old, new], …]}, what verify.py allows to differ in the page text. A word the OCR
    missed, written in the gap after an OCR word (#215), is in that word's pair (its marked content reads both), and listed
    again in log['ocr_text_added']: {page: [[OCR word, added words], …]}."""
    num = {p.obj.objgen: n for n, p in enumerate(run.pages, 1)}
    run.log['ocr_text_rewritten'] = {
        str(num[k]): v for k, v in sorted(run._REWRITES.items(), key=lambda kv: num[kv[0]]) if v
    }
    run.log['ocr_text_rewritten_at'] = {
        str(num[k]): run._REWRITE_AT[k] for k, v in sorted(run._REWRITES.items(), key=lambda kv: num[kv[0]]) if v
    }
    if run._ADDED:
        run.log['ocr_text_added'] = {
            str(num[k]): v for k, v in sorted(run._ADDED.items(), key=lambda kv: num[kv[0]]) if v
        }


def _text_units(m, text):
    """text's glyph widths (1/1000 em) in the OCR font m, as _encode would write it, without adding any code."""
    out = 0.0
    for ch in text:
        if ch in m['rev']:
            out += m['widths'].get(m['rev'][ch], m['dw'])
            continue
        base = unicodedata.normalize('NFD', ch)[0]
        out += m['widths'].get(m['rev'][base], m['dw']) if base in m['rev'] and base != ch else m['dw']
    return out


def _gap_after(run: ApplyRun, page, conts, cand, ci, st, text, lays):
    """#215: the gap the OCR left after candidate ci's word on its line, wide enough for text (lib/ocrgap), or (None, why).
    The word must be invisible text apply.py can write: in its own OCR font (_ocr_font_map) or in the hidden font (_hidden, #224: across
    the page only); lays caches each container's layout."""
    ckey, i, _t = cand[ci]
    f, tr, _tz = (tuple(st.get((ckey, i)) or (None, 0, 100.0)))[:3]
    m = _ocr_font_map(run, f) if tr == 3 and str(conts[ckey][1][i].operator) == 'Tj' else None
    hid = _hidden(run, conts[ckey][1][i], st.get((ckey, i))) if m is None else None
    if m is None and (hid is None or hid[1]):
        return None, "its font can't be written"
    j = next((cand[k][1] for k in range(ci + 1, len(cand)) if cand[k][0] == ckey and cand[k][2].strip()), None)
    if j is None:
        return None, 'no word after it on the line'
    lay = _ocr_layout(run, page, conts, ckey, lays)
    g, why = ocrgap.gap(lay, i, j, _text_units(m, text) if m else hidfont.units(text))
    if g:
        g.update(a=lay[i]['tlm'][0], fs=lay[i]['fs'], tc=lay[i]['tc'])
    return g, why


def _ocr_layout(run: ApplyRun, page, conts, ckey, lays):
    """Where each text operator of a container stands (lib/ocrgap.layout); lays caches it."""
    if ckey not in lays:
        c = conts[ckey][0]
        res = (
            (_inherited(page, '/Resources') or {})
            if ckey == 'page'
            else (c.get('/Resources') or _inherited(page, '/Resources') or {})
        )

        def width(font, b):
            fm = _ocr_font_map(run, font)
            if fm is None:  # #224: another program's layer, by its font's own widths
                wd = hidfont.widths(font) if font is not None else None
                if wd is None or wd[2] or len(b) % wd[0]:
                    return None
                cs = [int.from_bytes(b[k : k + wd[0]], 'big') for k in range(0, len(b), wd[0])]
                return sum(map(wd[1], cs)), len(cs), cs.count(32) if wd[0] == 1 else 0
            if len(b) % 2:
                return None
            cs = [int.from_bytes(b[k : k + 2], 'big') for k in range(0, len(b), 2)]
            return _width(fm, cs), len(cs)

        lays[ckey] = ocrgap.layout(conts[ckey][1], {str(k): v for k, v in (res.get('/Font') or {}).items()}, width)
    return lays[ckey]


def _ocr_places(run: ApplyRun, L, cand, page, conts, lays):
    """#227: one OCR line's words with their places, as cjkocr.stretches takes them: [(text, x0, x1, type size)], None where the layout
    doesn't know the place or the text matrix turns the line. An upright line OCRmyPDF turned with cm has its places down the column."""
    out = []
    for ci in L:
        ckey, i, t = cand[ci]
        g = _ocr_layout(run, page, conts, ckey, lays).get(i)
        out.append(
            (t.strip(), g['x0'], g['x1'], g['fs'] * g['tlm'][0])
            if g and not g['skew']
            else (t.strip(), None, None, None)
        )
    return out


def _run_map(run: ApplyRun, pno, m, ins_list, res, at):
    """Read the run m for _RUN_MAP as its codes stand now; at gets {instruction index: [m, its first code's number in the run, codes]}."""
    try:
        a, z = mcsplit.find_run(ins_list, m, res)
        s = mcsplit._scan_state(ins_list, 0, a, [0, None, []], res.get('/Font'))
        us = mcsplit._run_segs_units(ins_list, res.get('/Font'), a, z, s, s[0] > 0)[1]
    except (mcsplit.Refuse, TypeError):
        run._RUN_MAP[(pno, m)] = None
        return
    mp = run._RUN_MAP.setdefault((pno, m), [(k, k, None) for k in range(len(us))])
    if mp is not None and len(mp) != len(us):
        run._RUN_MAP[(pno, m)] = None
    for k, u in enumerate(us):
        at.setdefault(u['i'], [m, k, 0])[2] += 1


def _mcid_of(state: dict[Any, Any], ckey: Any, i: int) -> int | None:
    """The marked run that operator i of a container stands in (state: what _page_text_ops noted of each operator)."""
    return (tuple(state.get((ckey, i)) or ()) + (None,) * 4)[3]


def _where_written(
    conts: dict[Any, Any],
    state: dict[Any, Any],
    olds: dict[Any, str],
    texts_at: list[int],
    ckey: Any,
    i: int,
    mc: int | None,
    was: str,
    left: str = '',
    right: str = '',
) -> list[Any]:
    """verify.py's note of where a text was written: its run, and True when letters touch it there (left, right: its neighbours in
    its own operator). olds: the operators' texts; texts_at: which operators of this container have one, in order."""
    k = bisect.bisect_left(texts_at, i)
    before = texts_at[k - 1 : k]
    after = [j for j in texts_at[k : k + 2] if j != i][:1]
    left = left or ''.join(olds[(ckey, j)][-1] for j in before if _mcid_of(state, ckey, j) == mc)
    right = right or ''.join(olds[(ckey, j)][0] for j in after if _mcid_of(state, ckey, j) == mc)
    inside = bool(
        left and was[:1].isalpha() and left[-1].isalpha() or right and was[-1:].isalpha() and right[0].isalpha()
    )
    return [None if ckey == 'page' else skey(conts[ckey][0]), mc, *([True] if inside else [])]


def _write_fixes(run: ApplyRun, page, conts, wrap, state, spans=False, olds=None, adds=None, fit=None):
    """wrap: {container key: {instruction index: printed spelling}}. An operator of an invisible OCR layer (render mode 3)
    in a font _ocr_font_map can rewrite gets the printed spelling as its own text, at the same width (Tz around it):
    every reader then has it (Acrobat's Read Out Loud and selection skip a word whose ActualText span sits inside its
    marked content in this layer, issue #49). In another program's OCR layer the words that change go into the hidden font
    (_hidden_ops, #224), the rest of the operator stays as it was. Any other operator is wrapped in /Span <</ActualText (…)>> BDC … EMC,
    and _SPAN_WHY counts why: 'draft', 'visible' text, a 'font' whose letters can't be followed.
    spans: every operator is wrapped, none rewritten (#119 4b: a person's approved draft is spoken text only).
    olds: {(container key, instruction index): the operator's text}, for the
    run's text as read later (bookmarks). fit: _fit's places, for the hidden font. Each changed operator's run is noted (_RUN_SUBS; a rewrite also in _RUN_DELTA and
    _RUN_REWRITTEN; one in the hidden font in _RUN_MAP), and what the language step read from the container is read again.
    adds: {(container key, instruction index): {text, tx, width, a, fs, tc}} (#215): words the OCR missed, written after
    that operator (inside its marked content) as a Tj of their own in its OCR font, moved by tx to the gap's start and
    scaled (Tz) to fill its width (lib/ocrgap), the line matrix and Tz then put back; in the hidden font, from where the pen stands and
    back. The operator's run notes them as part of its text (_RUN_SUBS, _RUN_DELTA, _REWRITES' pair for it) and _ADDED lists them.
    -> (operators rewritten, operators wrapped)."""
    n_rw = n_sp = 0
    pno = run.pidx.get(page.obj.objgen)
    adds = adds or {}
    run._RW_KEYS.clear()
    run._SPAN_WHY.clear()

    def put_added(out, ckey, i, st_, mc, rewritten):
        ad = adds.get((ckey, i))
        n_out = len(out) - 1
        if not ad:
            return
        m = _ocr_font_map(run, st_[0])
        tz = st_[2]
        before = (olds or {}).get((ckey, i), '')
        text = ad['text']
        if m is None:
            # a space on both sides, whatever the layer has there: the next word may stand in the same run
            text = ('' if wrap.get(ckey, {}).get(i, before)[-1:].isspace() else ' ') + text.strip() + ' '
            W = ad['width'] / ad['a'] / (tz / 100.0)
            ops, n = _hidden_text(run, text, W, 0, False, st_, whole=True)
            k = next(k for k, x in enumerate(ops) if str(x.operator) == 'Tj')
            src[len(out) + k] = ''
            out += ops + [_ins([pikepdf.Array([round(W / st_[4]['fs'] * 1000, 4)])], 'TJ')]
        else:
            codes_ = _encode(m, text)
            if not codes_:
                return
            cs = [int.from_bytes(codes_[k : k + 2], 'big') for k in range(0, len(codes_), 2)]
            n = len(cs)
            adv = (_width(m, cs) / 1000.0 * ad['fs'] + ad['tc'] * n) * ad['a']
            if adv <= 0:
                return
            out += [
                _ins([round(ad['tx'], 4), 0], 'Td'),
                _ins([round(100.0 * ad['width'] / adv, 4)], 'Tz'),
                _ins([pikepdf.String(codes_)], 'Tj'),
                _ins([tz], 'Tz'),
                _ins([round(-ad['tx'], 4), 0], 'Td'),
            ]
            src[len(out) - 3] = ''  # words the source doesn't have
        mp = run._RUN_MAP.get((pno, mc))
        if mp and i in at_:
            if m:
                run._RUN_MAP[(pno, mc)] = None
            else:
                k = at_[i][1] + at_[i][2]
                h = mp[k - 1][1]
                edits_[mc].append((k, k, [(h, h + 1, '\0' + ch) for ch in text]))
        if rewritten and i in noted:
            pair, all_, in_, j = noted[i]
            in_[j] = [in_[j], text]
            pair[1] = _flat(all_)
        elif rewritten:
            run._REWRITES[page.obj.objgen][-1][1] += text
        elif i in noted:
            pair, all_, in_, j = noted[i]
            in_[j] = [in_[j], text]
            pair[1] = _flat(all_)
            keeps[n_out] = (pair, all_, in_[j], 0)
        else:
            pair = [before, before + text]
            run._REWRITES[page.obj.objgen].append(pair)
            all_ = [before, text]
            keeps[n_out] = (pair, all_, all_, 0)
            # #215 review 03 L4: keep len(at) == len(pairs)
            run._REWRITE_AT[page.obj.objgen].append([None if ckey == 'page' else skey(conts[ckey][0]), mc])
        run._ADDED[page.obj.objgen].append([before.strip(), text.strip()])
        if mc is not None and pno:
            if i in wrap.get(ckey, {}):
                run._RUN_SUBS[(pno, mc)][-1] = (run._RUN_SUBS[(pno, mc)][-1][0], run._RUN_SUBS[(pno, mc)][-1][1] + text)
            else:
                run._RUN_SUBS[(pno, mc)].append((before, before + text))
            run._RUN_DELTA[(pno, mc)] += n
            run._RUN_REWRITTEN.add((pno, mc))

    for ckey in list(wrap) + [k for k in dict.fromkeys(ck for ck, _ in adds) if k not in wrap]:
        w = wrap.get(ckey, {})
        c, ins_list = conts[ckey]
        out = []
        src, prev = {}, run._SOURCE.get((page.obj.objgen, ckey), {})
        keeps, noted = {}, dict(run._PAIR.get((page.obj.objgen, ckey), {}))
        # the runs changed here
        hit = {_mcid_of(state, ckey, i) for i in [*w, *(k for ck, k in adds if ck == ckey)]} - {None} if pno else set()
        at_, edits_ = {}, collections.defaultdict(list)
        seq_ = sorted(i for ck, i in olds or {} if ck == ckey and olds[(ck, i)])
        res_ = (
            (_inherited(page, '/Resources') or {})
            if ckey == 'page'
            else (c.get('/Resources') or _inherited(page, '/Resources') or {})
        )
        for m_ in hit:
            _run_map(run, pno, m_, ins_list, res_, at_)
            if run._RUN_SUBS.get((pno, m_)):
                # changed before: run_text_now starts from the run's beginning again
                run._RUN_SUBS[(pno, m_)].append(None)
        for i, ins in enumerate(ins_list):
            if i not in w:
                out.append(ins)
                if i in prev:
                    src[len(out) - 1] = prev[i]
                if i in noted:
                    keeps[len(out) - 1] = noted[i]
                in_run = _mcid_of(state, ckey, i)
                if in_run in hit and (ckey, i) not in adds and (olds or {}).get((ckey, i), '').strip():
                    # unchanged: run_text_now steps past it
                    run._RUN_SUBS[(pno, in_run)].append((olds[(ckey, i)],) * 2)
                if (ckey, i) in adds:
                    st_ = tuple(state.get((ckey, i)) or (None, 0, 100.0))
                    put_added(out, ckey, i, st_, st_[3] if len(st_) > 3 else None, False)
                continue
            st_ = tuple(state.get((ckey, i)) or (None, 0, 100.0))
            f, tr, tz = st_[:3]
            mc = st_[3] if len(st_) > 3 else None
            m = _ocr_font_map(run, f) if tr == 3 and str(ins.operator) == 'Tj' and not spans else None
            # #224: several words in one operator (OCRmyPDF writes one in each): only the changed ones are written, so a later step can follow the others
            if (
                m
                and (ckey, i) in (fit or {})
                and len((olds or {}).get((ckey, i), '').split()) > 1
                and _hidden(run, ins, st_) is not None
            ):
                m = None
            old = bytes(ins.operands[0]) if m else b''
            new = _encode(m, w[i]) if m and len(old) % 2 == 0 and old else None
            hid = _hidden(run, ins, st_) if m is None and not spans else None
            if mc is not None and pno:
                run._RUN_SUBS[(pno, mc)].append(((olds or {}).get((ckey, i), ''), w[i]))
            if new:
                was = ''.join(m['cmap'].get(int.from_bytes(old[k : k + 2], 'big'), '') for k in range(0, len(old), 2))
                run._REWRITTEN[page.obj.objgen].append(was)
                if i in noted:
                    pair, all_, in_, j = noted[i]
                    in_[j] = w[i]
                    pair[1] = _flat(all_)
                else:
                    pair = [was, w[i]]
                    all_ = [w[i]]
                    noted[i] = (pair, all_, all_, 0)
                    run._REWRITES[page.obj.objgen].append(pair)
                    # verify finds the pair at its own run
                    run._REWRITE_AT[page.obj.objgen].append(_where_written(conts, state, olds, seq_, ckey, i, mc, was))
                if mc is not None and pno:
                    run._RUN_MAP[(pno, mc)] = None
                    run._RUN_DELTA[(pno, mc)] += len(new) // 2 - len(old) // 2
                    run._RUN_REWRITTEN.add((pno, mc))
                    if not (olds or {}).get((ckey, i)):
                        run._RUN_SUBS[(pno, mc)][-1] = (was, w[i])
                codes = lambda b: [int.from_bytes(b[k : k + 2], 'big') for k in range(0, len(b), 2)]
                scale = tz * _width(m, codes(old)) / (_width(m, codes(new)) or 1)
                out += [
                    pikepdf.ContentStreamInstruction([round(scale, 4)], pikepdf.Operator('Tz')),
                    pikepdf.ContentStreamInstruction([pikepdf.String(new)], pikepdf.Operator('Tj')),
                    pikepdf.ContentStreamInstruction([tz], pikepdf.Operator('Tz')),
                ]
                src[len(out) - 2] = prev.get(i, was)
                n_rw += 1
                run._RW_KEYS.add((ckey, i))
                put_added(out, ckey, i, st_, mc, True)
            elif hid:
                gl, vert = hid
                op = str(ins.operator)
                was = ''.join(g[1] for g in gl)
                fx = (fit or {}).get((ckey, i)) or {}
                nx = fx.get('next')
                if op == '"':
                    out += [_ins([ins.operands[0]], 'Tw'), _ins([ins.operands[1]], 'Tc')]
                if op in ("'", '"'):
                    out.append(_ins([], 'T*'))
                segs = hidfont.segments(gl, w[i], fx.get('subs'), fx.get('edges', ()))
                goes_on = (
                    bool(nx) and not (wrap.get(nx[0], {}).get(nx[1], (olds or {}).get(nx, '')) or ' ')[0].isspace()
                )
                lay = _ocr_layout(run, page, conts, ckey, {}) if vert else {}
                tlm = lay[i]['tlm'] if i in lay and lay[i]['moved'] else None  # the pen's place is known only there
                side = {k: tlm[:2] for k, (_a, _b, t) in enumerate(segs) if tlm and t and hidfont.sideways(t)}
                # one letter whose word goes on in the piece b lies as it does, in its size
                for k, b, before in ((0, fx.get('prev'), True), (len(segs) - 1, nx, False)):
                    t = segs[k][2]
                    o = wrap.get(b[0], {}).get(b[1], '') if b else ''
                    if tlm and t and len(t) == 1 and hidfont.joined(*((o, t) if before else (t, o))):
                        g = lay.get(b[1]) if b[0] == ckey else None
                        side[k] = [v * g['fs'] / st_[4]['fs'] for v in g['tlm'][:2]] if g and g['moved'] else tlm[:2]
                if len(segs) - 1 in side and not goes_on:
                    # Preview joins a word on its side to the next line's without it
                    segs[-1] = (*segs[-1][:2], segs[-1][2].rstrip() + ' ')
                texts = [''.join(g[1] for g in gl[a:b]) if t is None else t for a, b, t in segs]
                now = ''.join(texts)
                run._REWRITTEN[page.obj.objgen].append(was)
                # a soft hyphen keeps its own code, which pdfplumber reads as a space: only the stretches that change are listed
                split_ = '\xad' in was and i not in noted
                if i in noted:
                    pair, all_, in_, j = noted[i]
                    in_[j] = texts
                    pair[1] = _flat(all_)
                for a, b, t in (
                    () if i in noted else [(0, len(gl), now)] if not split_ else [x for x in segs if x[2] is not None]
                ):
                    x = ''.join(g[1] for g in gl[a:b])
                    pair = [x, t]
                    run._REWRITES[page.obj.objgen].append(pair)
                    if not split_:
                        all_ = [texts]
                        noted[i] = (pair, all_, all_, 0)
                    left, right = ''.join(g[1] for g in gl[:a])[-1:], ''.join(g[1] for g in gl[b:])[:1]
                    run._REWRITE_AT[page.obj.objgen].append(
                        _where_written(conts, state, olds, seq_, ckey, i, mc, x, left, right)
                    )
                if mc is not None and pno:
                    run._RUN_SUBS[(pno, mc)][-1] = (run._RUN_SUBS[(pno, mc)][-1][0] or was, now)
                mp = run._RUN_MAP.get((pno, mc))
                if mp and i in at_:
                    for a, b, t in segs:
                        # the stretch among the run's own codes
                        n_a, n_b = (at_[i][1] + sum(1 for g in gl[:k] if g[0]) for k in (a, b))
                        if t is not None and n_b > n_a:
                            stretch = _map_stretch(mp[n_a:n_b], [g[1] or ' ' for g in gl[a:b] if g[0]], t)
                            edits_[mc].append((n_a, n_b, stretch))
                for x, s_, d_, j in _hidden_ops(run, gl, vert, st_, segs, goes_on, tlm, side):
                    out.append(x)
                    if segs[j][2] is None and not split_:
                        keeps[len(out) - 1] = (pair, all_, texts, j)
                    if s_ is not None:
                        src[len(out) - 1] = prev.get(i, s_) if len(segs) == 1 else s_
                    if mc is not None and pno:
                        run._RUN_DELTA[(pno, mc)] += d_
                if mc is not None and pno:
                    run._RUN_REWRITTEN.add((pno, mc))
                n_rw += 1
                run._RW_KEYS.add((ckey, i))
                put_added(out, ckey, i, st_, mc, True)
            else:
                out += [
                    pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/Span'), pikepdf.Dictionary(ActualText=pikepdf.String(w[i]))],
                        pikepdf.Operator('BDC'),
                    ),
                    ins,
                    pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')),
                ]
                if i in prev:
                    src[len(out) - 2] = prev[i]
                n_sp += 1
                run._SPAN_WHY['draft' if spans else 'visible' if tr != 3 else 'font'] += 1
                put_added(out, ckey, i, st_, mc, False)
        for m_, es in edits_.items():
            if run._RUN_MAP.get((pno, m_)):
                for a, b, xs in sorted(es, key=lambda e: e[:2], reverse=True):
                    run._RUN_MAP[(pno, m_)][a:b] = xs
        run._SOURCE[(page.obj.objgen, ckey)] = src
        run._PAIR[(page.obj.objgen, ckey)] = keeps
        data = pikepdf.unparse_content_stream(out)
        if ckey == 'page':
            c.obj.Contents = run.pdf.make_stream(data)
        else:
            c.write(data)
        _forget_content(run, pno, c, ckey)
    _finish_font_maps(run)
    _log_rewrites(run)
    return n_rw, n_sp


HAW_SHARE, HAW_MIN = 0.6, 3  # a line or element is Hawaiian when 60% of its words, and at least 3, have Hawaiian shape
HAW_BLOCKS = {
    'P',
    'H',
    'H1',
    'H2',
    'H3',
    'H4',
    'H5',
    'H6',
    'LI',
    'LBody',
    'Lbl',
    'TD',
    'TH',
    'Caption',
    'BlockQuote',
    'Quote',
    'Note',
    'Span',
}


def haw_elements(run: ApplyRun, pnos, readings=None):
    """L6 of 03 (#118): on scanned pages read whole by the AI (page readings, Hawaiian pages), the local rule tags a whole
    element haw when most of its words (60%, at least 3) have Hawaiian shape (lib/ocrwords.hawaiian_shape) and one of
    them is not in the English list (SCOWL lists ka, hale, wahine), as langcands's run rule: one /Lang on the element (a P,
    a list item, a cell), never a Span per word. Elements with a /Lang already, or in a Hawaiian document, are left alone.
    The letter guard (review 08, H2): an element with any word outside the English list that uses a letter Hawaiian lacks
    (te, fiefia, whare: Māori, Tongan, Samoan …) is not tagged. Reads the OCR text, with each word the page reading
    changed read as the reading has it (readings: {page: {OCR word: reading}}), so an OCR misreading such as rnaikai does
    not trip the guard. Each element tagged is listed (log['haw_elements']['elements']) for the Hawaiian reader."""
    from lib import ocrwords, langcands

    out = {'pages': sorted(pnos), 'tagged': 0, 'ruled_out': 0, 'elements': []}
    run.log['haw_elements'] = out
    if not pnos or str(run.pdf.Root.get('/Lang') or '').lower().startswith('haw'):
        return
    readings = readings or {}
    for n, _par in all_elems(run):
        if mapped(run, S(n)) not in HAW_BLOCKS or '/Lang' in n or any(is_elem(run, k) for k in kids(run, n)):
            continue
        pg = run.eff_pg.get(n.objgen)
        own = own_mcids(run, n, pg)
        if not own or any(p not in pnos for p, _ in own):
            continue
        fix = readings.get(pg) or {}
        words = [
            fix.get(c, c)
            for c in (re.sub(r"^[^\w‘’ʻ']+|[^\w‘’ʻ']+$", '', w) for w in run.elem_gaptext(n).split())
            if len(c) >= 2 and any(ch.isalpha() for ch in c)
        ]
        haw = [w for w in words if ocrwords.hawaiian_shape(w)]
        if len(haw) >= HAW_MIN and len(haw) >= HAW_SHARE * len(words) and any(not langcands.in_english(w) for w in haw):
            bad = [w for w in words if ocrwords.not_hawaiian_letters(w)]
            if bad:
                out['ruled_out'] += 1
                continue
            n.Lang = pikepdf.String('haw')
            out['tagged'] += 1
            # verify.py finds the element again by its marked content
            out['elements'].append(
                {
                    'page': pg,
                    'type': mapped(run, S(n)),
                    'words': len(words),
                    'hawaiian': len(haw),
                    'text': ' '.join(words[:12]),
                    'keys': [[p, m] for p, m in own],
                }
            )
    if out['tagged']:
        ok(run, 'Hawaiian lines on page-read pages tagged haw (whole element)', out['tagged'])


def _ocr_lines(cand, conts):
    """The page's OCR text operators grouped into lines: OCRmyPDF writes each line as its own text object (BT … ET), so a
    line is the candidates between one BT and the next, in drawing order. -> [[candidate index, …], …]."""
    bts = {ck: [i for i, x in enumerate(ins) if str(x.operator) == 'BT'] for ck, (_, ins) in conts.items()}
    lines = collections.OrderedDict()
    for ci, (ckey, idx, _t) in enumerate(cand):
        lines.setdefault((ckey, bisect.bisect_right(bts.get(ckey) or [], idx) - 1), []).append(ci)
    return list(lines.values())


def _line_sizes(lines, cand, conts):
    """The font size each OCR line is drawn at (OCRmyPDF sets it from Tesseract's line height): the last Tf before the
    line's first word, within its text object. None where none is found."""
    out = []
    for L in lines:
        ckey, idx, _t = cand[L[0]]
        ins = conts[ckey][1]
        size = None
        for i in range(idx, -1, -1):
            op = str(ins[i].operator)
            if op == 'Tf' and len(ins[i].operands) > 1:
                try:
                    size = float(ins[i].operands[1])
                except (TypeError, ValueError):
                    size = None
                break
            if op == 'BT':
                break
        out.append(size)
    return out


def cjk_checked_draft(run: ApplyRun, it, page, cand, conts, lines, st):
    """#119 4b: a draft page (too few lines matched) whose reading a person who reads the language approved on the OCR
    approval (CJK_CHECKED: exactly this wording). Attached as spoken text, never as a replacement for the OCR text: the reading's lines are
    spread over the OCR's lines in order, as evenly as their counts allow; each OCR line's first word is wrapped in an
    ActualText span carrying its share, and the line's other words in spans of a single space, so a screen reader reads
    the approved text in order near where it is printed. The OCR text, its fonts and the page image stay as they were."""
    rl = [x.strip() for x in it['text'].split('\n') if x.strip()]
    share_of = collections.defaultdict(list)
    for i, x in enumerate(rl):
        share_of[min(len(lines) - 1, i * len(lines) // len(rl))].append(x)
    wrap = collections.defaultdict(dict)
    changes, at = [], []
    for li, L in enumerate(lines):
        new = ' '.join(share_of.get(li) or [])
        for k, ci in enumerate(L):
            ckey, idx, t = cand[ci]
            nw = new if k == 0 else ''
            if nw == t.strip():
                continue
            wrap[ckey][idx] = (nw + ' ') if nw else ' '
            changes.append([t.strip(), nw])
            at.append([li, 'draft'])
    n_rw, n_sp = _write_fixes(run, page, conts, wrap, st, spans=True) if wrap else (0, 0)
    if changes:
        ok(run, 'CJK page readings: a reading approved by a person attached as spoken text', len(changes))
    return {
        'checked_draft': True,
        'changed': len(changes),
        'operators': n_rw + n_sp,
        'rewritten': n_rw,
        'spans': n_sp,
        **_word_list(changes, at, cand, lines),
    }


def _word_list(changes, at, cand, lines, also=()):
    """#227: every OCR word a CJK reading replaced or took out, none left off: changes [[OCR word, what is read instead], …], changed_at
    [[OCR line number, why], …] in the same order (replaced, blanked, furigana, draft), and those lines' OCR text, with that of the lines in
    also. For the list a person compares with the page (review/ocr.py cjk_removed). Only recorded: nothing in the PDF depends on it."""
    named = sorted({a for a, _ in at} | set(also))
    return {
        'changes': changes,
        **({'changed_at': at} if changes else {}),
        **({'ocr_lines': {str(li): ''.join(cand[ci][2] for ci in lines[li]).strip() for li in named}} if named else {}),
    }


def cjk_page_reading(run: ApplyRun, it, page):
    """#119: a CJK page's AI reading (read_pages.py, kind cjk) matched to the page's OCR lines (lib/cjkocr.align_page:
    order kept, each pair similar enough); each matched line's reading is split over the line's OCR words by character
    alignment (cjkocr.split_line) and written into each word's hidden text (_write_fixes: rewritten in place, else an
    ActualText span). A word the reading has no characters for keeps a single space. A page where too few lines match
    (cjkocr.MATCH_MIN: a map, a newspaper, lines the OCR never found) is left as it was: its reading is a draft for a
    person who reads the language. The page image never changes.
    #227: each result says how many of the reading's Chinese, Japanese and Korean characters the finished page doesn't hold
    (cjkocr.unplaced: reading_chars, unplaced, unplaced_lines): a reading line with no OCR line, characters a word kept out.
    Counting only: nothing is written for it, it makes no page a draft and it asks for no approval.
    An OCR line across two columns takes more than one line of the reading (cjkocr.side_by_side): parts lists [OCR line, the reading line's
    number, words] for each stretch, parts_text [the OCR's text of those words, what they read now] in the same order, kept_elsewhere_list
    [OCR line, word] for each word that stays, its characters written nowhere else. A person compares them with the page (review/ocr.py)."""
    from lib import cjkocr

    st, other = {}, []
    cand, conts = _page_text_ops(run, page, state=st, other=other)
    # #224: the operators with a person's words, left as they are; given: what the reading has for them
    held, given = (set(), {})
    if it['page'] in run.OCR_MINE:
        st_, sp_ = {}, []
        cand_, conts_ = _page_text_ops(run, page, state=st_, spanned=sp_)
        wcs = ocrfix.flow_words(run.PL.pages[it['page'] - 1].chars)
        words_, loose_, done_ = run._page_words(it['page'], wcs, cand_, conts_, st_, sp_)
        held = _persons(run, it['page'], wcs, words_, loose_, done_, cand_ + sp_, conts_, st_)[1]
    # the reading is paired with the OCR's own words, a person's or not: paired with the person's, their neighbour's characters could go to theirs
    own = {ci: cand[ci][2] for ci in held if ci < len(cand)}
    cand = [(ck, i, done_.get(ci, t) if ci in own else t) for ci, (ck, i, t) in enumerate(cand)]
    added = {ci for ci in own if not cand[ci][2]}  # words the OCR missed
    lines = [L for L in ([ci for ci in L if ci not in added] for L in _ocr_lines(cand, conts)) if L]
    beside = [''.join(other[k][2] for k in L) for L in _ocr_lines(other, conts)] + [own[ci] for ci in sorted(added)]
    texts = [''.join(cand[ci][2] for ci in L) for L in lines]
    where = {}
    read, unused, share = cjkocr.align_page(texts, it['text'], where=where)
    r = {
        'page': it['page'],
        'kind': 'cjk',
        'lines': len(lines),
        'matched': len(read),
        'share': round(share, 3),
        'unused_lines': len(unused),
    }

    def missing(pieces, now):  # pieces: page_words'; now(ci): a word's finished text
        paired = collections.defaultdict(str)
        for li, ix, n, _new in pieces:
            # added to: a part's line can also be paired with an OCR line whose words can't take it
            paired[n] += ''.join(now(lines[li][k]) for k in ix)
        n, gone, rows = cjkocr.unplaced(
            it['text'], paired, [''.join(map(now, L)) for li, L in enumerate(lines) if li not in read] + beside
        )
        return {'reading_chars': n, 'unplaced': gone, **({'unplaced_lines': rows} if rows else {})}

    draft, sha = not lines or share < cjkocr.MATCH_MIN, cjkocr.reading_sha(it['text'])
    if draft and it['page'] in run.OCR_MINE:
        return None  # nothing of it is attached: the page has the person's text
    if lines and draft and sha in run.CJK_CHECKED.get(it['page'], ()):
        # the whole reading is attached
        return {
            **r,
            'reading_sha256': sha,
            **cjk_checked_draft(run, it, page, cand, conts, lines, st),
            'reading_chars': len(cjkocr.letters(it['text'])),
            'unplaced': 0,
        }
    if draft:  # other_wording: a reading of this page is approved, but not this one; not_attached: this one is, and the page has nothing to carry it
        ok_ = run.CJK_CHECKED.get(it['page']) or ()
        as_paired = [(li, range(len(lines[li])), where[li], None) for li in read]
        return {
            **r,
            'draft': True,
            **(
                {'reading_sha256': sha, 'not_attached': 'no OCR words'}
                if sha in ok_
                else {'other_wording': True}
                if ok_
                else {}
            ),
            'changed': 0,
            'operators': 0,
            'rewritten': 0,
            'spans': 0,
            'changes': [],
            **missing(as_paired, lambda ci: cand[ci][2]),
        }
    wrap = collections.defaultdict(dict)
    changes, at, n_chars, n_ais, skipped_latin, kept_mixed = [], [], 0, 0, 0, []
    lays = {}
    places = [_ocr_places(run, L, cand, page, conts, lays) for L in lines]
    pieces, parts, kept = cjkocr.page_words(places, read, where, it['text'])
    kept_words = [[li, places[li][k][0]] for li in read for k in sorted(kept.get(li, ()))]
    source = it['text'].split('\n')
    for li, ix, n, new in pieces:
        L = [lines[li][k] for k in ix]
        words = [cand[ci][2] for ci in L]
        reading = source[n].strip()
        cores = [w.strip() for w in words]
        # each word keeps its own trailing space: dropping it where the reading has none (two OCR boxes of one printed word)
        # made pdfium drop characters whose box overlaps the next word's (measured on a real OCRmyPDF layer, 2026-11-22)
        for ci, w, core, nw in zip(L, words, cores, new):
            if nw == core:
                continue
            # a person's; what the AI changed in it and the person left is still the AI's, and listed as such
            if ci in held:
                given[ci] = nw
                ais = _left_of(core, nw, own[ci].strip()) if ci in own else []
                changes += ais
                at += [[li, 'replaced'] for _ in ais]
                n_chars += sum(cjkocr.lev(a, b) for a, b in ais)
                n_ais += bool(ais)
                continue
            # only CJK words: the reading's other words (quotes straightened, Markdown asterisks, a quote read as a note number:
            # Sample T38) keep the OCR text, never AI-written Latin
            if not (cjkocr.CJK.search(core) or cjkocr.CJK.search(nw)):
                skipped_latin += 1
                continue
            # review 10 F4, 12 F15: inside a CJK word, only its CJK characters change ("“Tang唐”", "首都3" keep their quotes and
            # digits)
            if not cjkocr.keeps_print(core, nw, line=reading):
                kept_mixed.append([core, nw])
                continue
            ckey, idx, _t = cand[ci]
            wrap[ckey][idx] = (nw + (' ' if w.endswith(' ') else '')) or ' '
            changes.append([core, nw])
            at.append([li, 'replaced' if nw else 'blanked'])
            n_chars += cjkocr.lev(core, nw)
    # furigana the OCR read as its own line (much smaller type, mostly kana) and the reading left out: blanked, so a screen
    # reader doesn't read the word twice (今日きょう). Only on a page whose reading was attached; logged like every rewrite.
    sizes = _line_sizes(lines, cand, conts)
    known = sorted(x for x in sizes if x)
    med = known[len(known) // 2] if known else None
    ruby = 0
    for li, L in enumerate(lines):
        if li in read or not med or not sizes[li]:
            continue
        if cjkocr.is_ruby(texts[li], sizes[li], med):
            ruby += 1
            for ci in L:
                ckey, idx, t = cand[ci]
                if t.strip() and ci not in held:
                    wrap[ckey][idx] = ' '
                    changes.append([t.strip(), ''])
                    at.append([li, 'furigana'])
    now = lambda ci: own[ci] if ci in own else (wrap.get(cand[ci][0]) or {}).get(cand[ci][1], cand[ci][2])
    # a person settled those words: the reading isn't short of them
    lost = missing(pieces, lambda ci: given.get(ci, cand[ci][2]) if ci in own else now(ci))
    recovered = [[li, n, ix] for li, xs in sorted(parts.items()) for ix, n in xs]
    whole = lambda li, ix, read_as: ' '.join(''.join(read_as(lines[li][k]) for k in ix).split())
    n_rw, n_sp = _write_fixes(run, page, conts, wrap, st, olds={(ck, i): t for ck, i, t in cand}) if wrap else (0, 0)
    if changes:
        ok(run, 'CJK page readings: printed text written into the OCR text', len(changes))
    return {
        **r,
        'changed': len(changes),
        'chars_changed': n_chars,
        'furigana_lines': ruby,
        'operators': n_rw + n_sp,
        'rewritten': n_rw,
        'spans': n_sp,
        'latin_kept': skipped_latin,
        **({'corrected_by_person': len(given) - n_ais} if len(given) > n_ais else {}),
        **({'cjk_words_kept': len(kept_mixed), 'cjk_words_kept_list': kept_mixed} if kept_mixed else {}),
        **(
            {
                'parts': [[li, n, len(ix)] for li, n, ix in recovered],
                'parts_text': [[whole(li, ix, lambda ci: cand[ci][2]), whole(li, ix, now)] for li, _n, ix in recovered],
            }
            if recovered
            else {}
        ),
        **({'kept_elsewhere': len(kept_words), 'kept_elsewhere_list': kept_words} if kept_words else {}),
        **lost,
        **_word_list(changes, at, cand, lines, also=[x[0] for x in recovered + kept_words]),
    }


# ================================================================== #210: a person's corrections of a page's OCR text
# Typed beside the page image on the review page (review/ocr.py record_correction) and named by APPLY_OCR_CORRECTIONS:
# the run's _intake/intake.json (its review.ocr_corrections), or a list of {page, text, base}. Not part of the work order.
# the marked run an operator stands in, as a character names it (mcs, mcid)
_run_of = lambda op, conts, st: (None if op[0] == 'page' else skey(conts[op[0]][0]), st[op[:2]][3])


def _persons(run: ApplyRun, pno, wcs, words, loose, done, ops, conts, st):
    """#224: what a person's correction settled on a page: ([(the words of it the person left as the box had them,) for each word of wcs that is the person's, else False], the operators that hold one).
    wcs: the page's words as lists of its characters; words, loose, done: what _page_words made of them; ops: cand, then sp."""
    if pno not in run.OCR_CORRECTED:
        return [False] * len(wcs), set()
    if pno not in run.OCR_MINE:
        return [False] * len(wcs), set(done)
    cs = run.PL.pages[pno - 1].chars
    mine = {id(cs[i]): (left,) for i, left in run.OCR_MINE[pno].items()}
    runs_ = {(cs[i].get('mcs'), cs[i]['mcid']) for i in run.OCR_MINE[pno]}
    is_ = [next((mine[id(c)] for c in w if id(c) in mine), False) for w in wcs]
    return is_, (
        {k for f, (_w, p) in zip(is_, words) if f and p for _ch, k, _x in p}
        | {k for k, s in done.items() if not s}  # words added: no source text
        | {k for k in loose if _run_of(ops[k], conts, st) in runs_}
    )


def _left_of(ocr, read, now):
    """What an AI reading changed in an OCR word that a person then changed as well, where the AI's letters still stand in it: [[the OCR's letters, the AI's]]."""
    edits = lambda b: {
        (i1, i2): b[j1:j2]
        for t, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ocr, b, autojunk=False).get_opcodes()
        if t != 'equal'
    }
    if now == read:
        return [[ocr, read]] if ocr != read else []
    x = edits(now)
    return [[ocr[i1:i2], t] for (i1, i2), t in edits(read).items() if t and i2 > i1 and x.get((i1, i2)) == t]


def _bare_span(word: str) -> tuple[int, int]:
    """Where a word begins and ends without its outer punctuation."""
    return re.match(r'^\W*(.*?)\W*$', word, re.S).span(1)


def _left_words(run: ApplyRun, pno, cand, conts, st, sp):
    """#224: a page's words, for the AI's reading of it, on a page a person corrected in part or whose text isn't its operators' in order: ([(the word without its outer punctuation, [(operator,
    start, end), …], what _persons says of it)], loose, _drawn's words with their punctuation). A word the reading can't change has no operators; it stays in its place among the others."""
    chars_ = lambda pg: run.PL.pages[pg - 1].chars
    ops = cand + list(sp)
    wcs = list(ocrwords.words(chars_(pno), chars_))
    words, loose, done = run._page_words(pno, wcs, cand, conts, st, sp)
    is_, held = _persons(run, pno, wcs, words, loose, done, ops, conts, st)
    out = []

    def put(w, f, rs, key_):
        out.append((key_, (w, [] if f or any(k >= len(cand) or k in done for k, *_ in rs) else rs, f)))

    for n, (f, (w, p)) in enumerate(zip(is_, words)):
        if p:
            a, b = _bare_span(w)
            if b > a:
                key_ = (str(ops[p[0][1]][0]), ops[p[0][1]][1], p[0][2]) if loose else n
                put(w[a:b], f, opwords.runs(p[a:b]), key_)
    for k in loose:  # a run that can't be followed letter by letter: its operators' own words, in their place
        for m in re.finditer(r'\S+', ops[k][2]):
            a, b = _bare_span(m.group(0))
            if b > a:
                key_ = (str(ops[k][0]), ops[k][1], m.start())
                put(m.group(0)[a:b], k in held, [(k, m.start() + a, m.start() + b)], key_)
    return [x for _k, x in sorted(out, key=lambda x: x[0])], loose, _drawn(words)


def _ocr_corrections(run: ApplyRun):
    p = settings.text('APPLY_OCR_CORRECTIONS')
    if not p:
        return []
    d = json.load(open(p, encoding='utf-8'))
    xs = (
        d
        if isinstance(d, list)
        else ((d.get('review') or {}).get('ocr_corrections') or [])
        if isinstance(d, dict)
        else []
    )
    return sorted(
        (
            x
            for x in xs
            if isinstance(x, dict)
            and isinstance(x.get('page'), int)
            and not isinstance(x.get('page'), bool)
            and 1 <= x['page'] <= len(run.pages)
            and isinstance(x.get('text'), str)
            and x['text'].strip()
        ),
        key=lambda x: x['page'],
    )


CORR_WHY = {  # why a page's correction was not attached (log `reason`): each page is told its own
    'no_text': 'the page has no tagged OCR text',
    'other_text': "the page's OCR text is not the text the correction was made from",
    'not_ocr_text': 'a change falls on text that is no OCR word here, such as a running head or a page number that is hidden from screen readers',
    'not_certain': "a changed word can't be matched to one word of the page's OCR text with certainty, so nothing is written on the page",
    'not_followed': "the letters of the page's OCR text can't be followed to the text operators that draw them",
}
CORR_DO = {  # and what can help (#224: "corrects it again" can't, when the page is refused each time)
    'no_text': 'the correction is removed on the review page: the page has nothing it can be attached to',
    'other_text': 'a person checks the page against the scan and corrects it again from the text it has now',
    'not_ocr_text': 'a person corrects the page again and leaves the text that is hidden as it was',
    'not_certain': 'a person opens the correction again, puts back the word the review page names and saves the rest',
    'not_followed': 'correcting it again does not help: the correction is removed on the review page, and the page listed as one to repair outside the pipeline',
}


def _chars_beside(cs: list[dict[str, Any]], op: Any, conts: dict[Any, Any], st: dict[Any, Any]) -> list[dict[str, Any]]:
    """The page's characters (cs) that stand in the same marked run as a text operator."""
    return [c for c in cs if (c.get('mcs'), c.get('mcid')) == _run_of(op, conts, st)]


def _without_gone(run: ApplyRun, item: dict, at: list, cand: list, conts: dict) -> tuple[str, str, list[str]]:
    """A saved correction without the AI readings that are gone: ocrfix.withdrawn's (start, text, unsure). at: op_ocr_corrections' OCR words."""
    readings = [
        x
        for x in run.wo.get('page_readings') or []
        if isinstance(x, dict) and x.get('page') == item['page'] and isinstance(x.get('text'), str)
    ]
    lines, places, layouts = [], [], {}
    if any(x.get('kind') == 'cjk' for x in readings):
        lines = _ocr_lines(cand, conts)
        places = [_ocr_places(run, line, cand, run.pages[item['page'] - 1], conts, layouts) for line in lines]
    old = [word for _runs, word, _chars in at]
    single = ocrwords.single_readings([chars for _runs, _word, chars in at], places_read(run).get(item['page'], []))
    now = ocrfix.readings_now(
        old,
        [runs for runs, _word, _chars in at],
        readings,
        ocrfix.forms_now(run.wo.get('ocr_words')),
        [text for _key, _index, text in cand],
        lines,
        places,
        {n: (p['text'], p['reads']) for n, p in single.items()},
    )
    return ocrfix.withdrawn(old, item['start'], item['text'], now)


def op_ocr_corrections(run: ApplyRun, _spec=None):
    """Each correction is a page's text as a person typed it from the scan. The page's OCR words (its characters' words as
    the review page's editor has them, each followed to the operators that draw it, one or several: _page_words, #224) are
    aligned with the corrected words (lib/ocrfix.plan): a word both have is left alone, and each text operator whose words
    changed gets its share of the corrected words (a word taken out: a single space, so it is not read). #215: written into the
    OCR text itself (_write_fixes: an OCRmyPDF layer's word at the same width; #224: any other layer's in the hidden font, in the
    old word's place), however long it is, as the AI's page readings are (#49), so search, selection, copying and every reader
    give the person's words too. Only visible text, and a font whose letters can't be followed, is wrapped in
    /Span <</ActualText (…)>> BDC … EMC instead (log spans_why). The page image and the tag tree stay as they were. Runs before the
    headings' spoken text (op_actual_text corrects it from these words), the page readings and OCR words. #224: the box starts from
    the finished PDF's text, the AI's readings in it, saved as `start`; only what differs from it is the person's (ocrfix.from_start,
    OCR_MINE; kept_ocr: the words set back to the OCR's own spelling), and the AI's steps have the page's other words. With no
    `start` (an older correction, a page with an approved draft) the whole page is the person's and its reading isn't attached. A
    page whose OCR words are not the text the correction was made from (lib/ocrfix.stale) is left as it was, and deferred.
    Words the OCR missed (lib/ocrfix.parts: added after an OCR word, Patrick's answer 2 to 01-builder-proposal): where the
    OCR left a gap for them on the line (lib/ocrgap), they are written in it as hidden text of their own, inside the word
    before's marked content, so search highlights them where they are printed (log missed_in_gaps); with no such gap they
    stay in the word before's share, written into its width (log missed_off_print: their highlight is that word's)."""
    items = _ocr_corrections(run)
    if not items:
        return
    res = []
    for it in items:
        page = run.pages[it['page'] - 1]
        r = {
            'page': it['page'],
            'reviewer': it.get('reviewer'),
            'date': it.get('date'),
            'text_sha256': ocrfix.sha(it['text']),
            'base_sha256': ocrfix.sha(it.get('base')),
            **({'start_sha256': ocrfix.sha(it['start'])} if it.get('start') else {}),
        }
        st, sp = {}, []
        cand, conts = _page_text_ops(run, page, spanned=sp, state=st)
        cs = run.PL.pages[it['page'] - 1].chars
        wcs = ocrfix.flow_words(cs)
        words, loose, _done = run._page_words(it['page'], wcs, cand, conts, st, sp)
        whose = [(w, p, x) for (w, p), x in zip(words, wcs) if p and all(k < len(cand) for _ch, k, _x in p)]
        words = [x[:2] for x in whose]
        # #224: the page's words as the person saw them, each with its piece in every operator that draws it and its characters; an operator
        # that can't be followed letter by letter gives its own words, in its place among them, with the characters of its whole run
        at = sorted(
            [(opwords.runs(p), w, x) for w, p, x in whose]
            + [
                ([(k, m.start(), m.end())], m.group(0), _chars_beside(cs, cand[k], conts, st))
                for k in sorted(loose)
                if k < len(cand)
                for m in re.finditer(r'\S+', cand[k][2])
            ],
            key=lambda x: x[0][0][:2],
        )
        old = [w for _, w, _x in at]
        if not old:
            res.append({**r, 'attached': False, 'reason': 'no_text', 'why': CORR_WHY['no_text']})
            continue
        if ocrfix.stale(old, ocrfix.words(it.get('base'))):
            c = 'not_followed' if any(k < len(cand) for k in loose) else 'other_text'
            res.append({**r, 'attached': False, 'reason': c, 'why': CORR_WHY[c]})
            continue
        if it.get('start'):  # #224: an AI reading rejected since is in neither text
            # and one changed since stands there as it is now
            started, corrected, unsure = _without_gone(run, it, at, cand, conts)
            if unsure:  # it can't be told whether the word beside the person's is still the AI's
                res.append(
                    {**r, 'attached': False, 'reason': 'not_certain', 'why': CORR_WHY['not_certain'], 'word': unsure[0]}
                )
                continue
            if (started, corrected) != (it['start'], it['text']):
                r['readings_gone'] = {'start': started, 'text': corrected}
                it = {**it, 'start': started, 'text': corrected}
        start = ocrfix.words(it.get('start'))
        mine = ()
        no = []
        if start:
            # #224: only what differs from the text the box started with is the person's
            planned, mine = ocrfix.from_start(old, start, ocrfix.words(it['text']), no) or (None, ())
        else:
            planned = ocrfix.parts_change(old, ocrfix.words(it.get('base')), ocrfix.words(it['text']))
        # a change on words apply meets as no OCR word, or on one whose OCR word isn't certain (#224: word, as
        # the box showed it)
        if planned is None:
            c, word = no or ('not_ocr_text', '')
            res.append({**r, 'attached': False, 'reason': c, 'why': CORR_WHY[c], **({'word': word} if word else {})})
            continue
        # words the person set back to the OCR's own spelling: the AI's readings leave them alone
        kept_ocr = [at[n][1] for n in sorted(mine) if planned[n][0] == [at[n][1]]]
        whole = collections.Counter()
        for rs, w, _x in at:
            whole[rs[0][0]] += len(w) if len(rs) == 1 else 0
        # operators holding more than whole words
        in_pieces = {k for rs, _w, _x in at for k, *_ in rs if whole[k] != len(''.join(cand[k][2].split()))}
        per, own, added, last = collections.defaultdict(list), collections.defaultdict(list), {}, {}
        missed = collections.Counter()
        of = collections.defaultdict(list)
        for n, ((rs, w, _x), (share, add)) in enumerate(zip(at, planned)):
            # an operator of whole words takes its words' shares together; one that holds a piece, word by word
            u = rs[0][0] if rs[0][0] not in in_pieces else (n,)
            per[u].extend(share)
            own[u].append(w)
            last[u] = n
            missed[u] += len(add)
            of[u].append([*rs[0][1:], w, share])
            if add:
                added[u] = (n, add)
        # subs: each operator's new text; fine: the same word by word, so the hidden font takes only the words that change (_fit)
        subs, fine, changes, adds, lays = collections.defaultdict(list), collections.defaultdict(list), [], {}, {}
        in_gap, off_print, no_gap = [], [], collections.Counter()
        for u in sorted(per, key=lambda u: last[u]):
            rs = at[u[0]][0] if isinstance(u, tuple) else [(u, 0, len(cand[u][2]))]
            ci, _x, end = rs[-1]
            ckey, i, t = cand[ci]
            share = per[u]
            full = ' '.join(share)
            was = ' '.join(own[u])
            typed = share  # all of it: the part before a gap is taken from share below
            ad = added.get(u)
            # #215: words the OCR missed after this word: in the gap it left, if any
            if ad and ad[0] == last[u] and not t[end:].strip():
                sep = ' ' if t[-1:].isspace() else ''
                g, why = _gap_after(run, page, conts, cand, ci, st, ' '.join(ad[1]) + sep, lays)
                if g:
                    adds[(ckey, i)] = {**g, 'text': ' '.join(ad[1]) + sep}
                    share = share[: len(share) - len(ad[1])]
                    in_gap.append([was, ' '.join(ad[1])])
                    missed[u] -= len(ad[1])
                    of[u][-1][3] = of[u][-1][3][: len(of[u][-1][3]) - len(ad[1])]
                else:
                    no_gap[why] += 1
            new = ' '.join(share)
            if full == was:
                continue
            # 268r F2: a word the OCR set letter by letter, with no space in its own text ("T h e"), typed the same way, is one word: verify.py took it for words run together
            spaced = not isinstance(u, tuple) and ocrfix.letter_by_letter(own[u], typed, cand[u][2])
            changes.append([was, ''.join(typed) if spaced else full])
            run.CORR_RUNS.update(
                (it['page'], m) for m in ((st.get(cand[k][:2]) or (None,) * 4)[3] for k, *_ in rs) if m is not None
            )
            if new == was:
                continue  # only words added after it, in the gap
            if isinstance(u, tuple):
                was_ = [cand[k][2][a:b] for k, a, b in rs]
                parts = (opwords.share_out(was_, new) if new else None) or [new] + [''] * (len(rs) - 1)
                # #224: letters shared over pieces of very different size read with a space inside: the whole word in its first piece, a Chinese or Japanese line letter by letter
                if any(not 1 / 1.5 <= len(s_) / (b - a) <= 1.5 for (k, a, b), s_ in zip(rs, parts)):
                    parts = (opwords.share_line(was_, new) if new and scripts.CJK.search(new) else None) or [new] + [
                        ''
                    ] * (len(rs) - 1)
                for (k, a, b), s_ in zip(rs, parts):
                    subs[k].append((a, b, s_))
                    fine[k].append((a, b, s_))
            else:
                # " Period": its own space before the word stays (161r)
                subs[u].append(
                    (len(t) - len(t.lstrip()), end, new + (' ' if t[-1:].isspace() else '')) if new else (0, end, ' ')
                )
                fine[u] = (
                    [(a, b if s_ else b + (t[b : b + 1].isspace()), ' '.join(s_)) for a, b, w, s_ in of[u] if s_ != [w]]
                    if new
                    else [(0, end, ' ')]
                )
            # more words than it read: words the OCR missed, or a run of them it read as fewer. One word it ran together, split again, is neither (#224)
            if (
                missed[u]
                or len(share) > len(own[u])
                and difflib.SequenceMatcher(None, ''.join(own[u]), ''.join(share), autojunk=False).ratio() < 0.75
            ):
                off_print.append(((ckey, i), [was, new]))
        wrap = run._respelled(cand, conts, st, subs, words, loose)
        olds = {(ckey, i): t for ckey, i, t in cand}
        n_rw, n_sp = (
            _write_fixes(run, page, conts, wrap, st, olds=olds, adds=adds, fit=run._fit(cand, fine, _drawn(words)))
            if (wrap or adds)
            else (0, 0)
        )
        # rewritten into the word's width: its highlight is the word's
        off_print = [x for k, x in off_print if k in run._RW_KEYS]
        run.OCR_CORRECTED.add(it['page'])
        if start:
            ids = {id(c): [w for w in planned[n][0] if w in start] for n in mine for c in at[n][2]}
            run.OCR_MINE[it['page']] = {i: ids[id(c)] for i, c in enumerate(cs) if id(c) in ids}
        res.append(
            {
                **r,
                'attached': True,
                'changed': len(changes),
                'operators': n_rw + n_sp,
                'rewritten': n_rw,
                'spans': n_sp,
                **({'ai_kept': True} if start else {}),
                **({'kept_ocr': kept_ocr} if kept_ocr else {}),
                **({'spans_why': dict(run._SPAN_WHY)} if n_sp else {}),
                **({'missed_in_gaps': len(in_gap), 'missed_words': in_gap} if in_gap else {}),
                **(
                    {'missed_off_print': len(off_print), 'off_print_words': off_print, 'no_gap': dict(no_gap)}
                    if off_print
                    else {}
                ),
                'changes': changes,
            }
        )
        if n_rw:
            ok(run, 'OCR text corrected by a person: written into the OCR text', n_rw)
        if n_sp:
            ok(run, 'OCR text corrected by a person: attached as spoken text', n_sp)
        if in_gap:
            ok(
                run,
                'OCR text corrected by a person: missed words written in the gap the OCR left',
                sum(len(x[1].split()) for x in in_gap),
            )
    run.log['ocr_corrections'] = {'pages': res}
    left = [x['page'] for x in res if not x['attached']]
    if left:
        why = [
            (f'{w} (PDF {{}}): {CORR_DO[c]}', [x['page'] for x in res if not x['attached'] and x['reason'] == c])
            for c, w in CORR_WHY.items()
        ]
        run.log['deferred'].append(
            {
                'what': f'{len(left)} correction{"" if len(left) == 1 else "s"} of the OCR text by a person not attached',
                'why': '; '.join(w.format(', '.join(map(str, ps))) for w, ps in why if ps),
                'pages': left,
            }
        )


def op_page_readings(run: ApplyRun, spec):
    """Each item is a whole-page AI reading of a scanned page (read_pages.py, issue #49): {page, text}. The page's OCR
    words (_page_text_ops) are paired with the reading's words in order (lib/pagereads.py); an OCR word whose reading
    differs only by its marks, or by a misreading ocr_words would also accept, gets that reading. Each changed operator
    is rewritten in the OCR text or, where it can't be, wrapped in /Span <</ActualText (…)>> BDC … EMC with its own text
    respelled (_write_fixes). Per place, not per form: na and nā are both right, each where the page prints it. Runs before
    ocr_words, which leaves operators already in a span alone. On a page a person corrected (#210), the words that are the
    person's stay as they left them and the reading has the others (#224: OCR_MINE, counted as corrected_by_person). A correction
    made before the box started from the finished text is the person's whole page: its reading is not attached, nor is a draft
    of any corrected page (log ocr_corrections.page_readings_not_attached)."""
    items = [
        it
        for it in spec or []
        if isinstance(it, dict) and isinstance(it.get('page'), int) and 1 <= it['page'] <= len(run.pages)
    ]
    not_attached = {it['page'] for it in items if it['page'] in run.OCR_CORRECTED and it['page'] not in run.OCR_MINE}
    items = [it for it in items if it['page'] not in not_attached]
    res, read_as = [], {}
    for it in items:
        page = run.pages[it['page'] - 1]
        mine = it['page'] in run.OCR_MINE
        persons, loose, whole = {}, (), []
        if it.get('kind') == 'cjk':
            r = cjk_page_reading(run, it, page)
            if r is None:
                not_attached.add(it['page'])
            else:
                res.append(r)
            continue
        st, sp = {}, []
        cand, conts = _page_text_ops(run, page, state=st, spanned=sp)
        # every word of the page's OCR text: (core, [(candidate index, start, end)]). Words as the audit has them, so one that
        # several operators write is one word (#227); where the two don't hold the same characters, letter by letter (#224), as on
        # a page a person corrected: the reading then reaches the same words with a correction and without
        chars_ = lambda pg: run.PL.pages[pg - 1].chars
        words = (
            None
            if mine
            else pagereads.op_words(
                [t for _, _, t in cand],
                (''.join(c['text'] for c in w) for w in pagereads.ocrwords.words(chars_(it['page']), chars_)),
                whole,
            )
        )
        if words is None:  # #224: the words a person corrected or set back are theirs; the reading has the others
            words, loose, whole = _left_words(run, it['page'], cand, conts, st, sp)
            persons = {n: w[2] for n, w in enumerate(words) if w[2]}
            words = [w[:2] for w in words]
        # #227: on a page read for a passage, that passage's words only
        changes, n, slip = pagereads.word_changes([w[0] for w in words], it)
        by_cand = collections.defaultdict(list)
        before = {y[:2]: x for _w, rs in whole for x, y in zip(rs, rs[1:])}  # the run of its word before each run
        for wi, reading in list(changes.items()):
            if not words[wi][1]:
                if isinstance(persons.get(wi), tuple) and reading in map(pagereads.ocrwords.core, persons[wi][0]):
                    continue  # a word was added beside it: the reading is there, and the AI's
                k_ = 'corrected_by_person' if wi in persons else 'split_left'
                del changes[wi]
                n['changed'] -= 1
                n[k_] = n.get(k_, 0) + 1
                continue
            parts = pagereads.split_reading([cand[ci][2][a:b] for ci, a, b in words[wi][1]], reading)
            if parts is None:
                del changes[wi]
                n['changed'] -= 1
                n['split_left'] = n.get('split_left', 0) + 1
                continue  # its letters don't fit the operators
            for (ci, a, b), part in zip(words[wi][1], parts):
                if part.startswith(pagereads.ocrwords.OKINA) and cand[ci][2][max(0, a - 1) : a] in tuple(
                    pagereads.OKINA_LIKE
                ):
                    a -= 1  # the OCR's quote mark was the ʻokina the reading now has: ‘o → ʻo, never ‘ʻo
                # #224: the mark drawn by the operator before the word's
                elif part.startswith(pagereads.ocrwords.OKINA) and (ci, a) in before:
                    k, _x, y = before[ci, a]
                    if k < len(cand) and cand[k][2][y - 1 : y] in tuple(pagereads.OKINA_LIKE):
                        by_cand[k].append((y - 1, y, ''))
                by_cand[ci].append((a, b, part))
        drawn = [(w, [(None, ci, a) for ci, a, _b in ps]) for w, ps in words if ps]
        # container key -> {instruction index: ActualText}
        wrap = run._respelled(cand, conts, st, by_cand, drawn, loose)
        # its words here are without their punctuation; where a word begins and ends in the text is the whole word's (#224: a layer that parts
        # its words by moving the pen has no space there, and they ran together)
        n_rw, n_sp = _write_fixes(
            run, page, conts, wrap, st, olds={(ck, i): t for ck, i, t in cand}, fit=run._fit(cand, by_cand, whole)
        )
        examples = [[words[wi][0], r] for wi, r in sorted(changes.items())]
        res.append(
            {
                'page': it['page'],
                **n,
                'operators': n_rw + n_sp,
                'rewritten': n_rw,
                'spans': n_sp,
                **({'spans_why': dict(run._SPAN_WHY)} if n_sp else {}),
                'changes': examples,
                **({'okina_slip': slip} if slip else {}),
            }
        )
        read_as[it['page']] = {words[wi][0]: r for wi, r in changes.items()}
        if n['changed']:
            ok(run, 'page readings: printed spelling written into the OCR text', n['changed'])
    run.log['page_readings'] = res
    if not_attached:
        run.log.setdefault('ocr_corrections', {'pages': []})['page_readings_not_attached'] = sorted(not_attached)
    haw_elements(run, {r['page'] for r in res if r.get('kind') != 'cjk'}, read_as)
    haw_ = [r for r in res if r.get('kind') != 'cjk']
    cjk_ = [r for r in res if r.get('kind') == 'cjk' and not r.get('draft')]
    drafts = [r for r in res if r.get('kind') == 'cjk' and r.get('draft')]
    if haw_:
        run.log['deferred'].append(
            {
                'what': f'{len(haw_)} pages read by the AI',
                'why': 'AI text is a draft: a person who reads Hawaiian checks each page against the scan before the book ships',
                'pages': [r['page'] for r in haw_],
            }
        )
    if cjk_:
        run.log['deferred'].append(
            {
                'what': f'{len(cjk_)} CJK pages read by the AI',
                'why': 'AI text is a draft: a person who reads the language checks each page against the scan before the book ships',
                'pages': [r['page'] for r in cjk_],
            }
        )
    part = [r for r in cjk_ if r.get('unplaced')]
    if part:
        run.log['deferred'].append(
            {
                'what': f'Characters of AI readings not placed ({len(part)} page{"" if len(part) == 1 else "s"})',
                'why': "part of the AI's reading could not be placed in these pages' OCR text, so a screen reader doesn't read it: "
                + '; '.join(
                    f'PDF {r["page"]}, {r["unplaced"]} of {r["reading_chars"]} Chinese, Japanese or Korean characters'
                    for r in part
                ),
                'pages': [r['page'] for r in part],
            }
        )
    if drafts:
        run.log['deferred'].append(
            {
                'what': f'CJK OCR: needs a person ({len(drafts)} pages)',
                'why': "the AI's reading of these pages did not match the OCR's lines (a map, a newspaper, lines the OCR missed): "
                'it is kept as a draft, not attached; a person who reads the language checks the page against the scan',
                'pages': [r['page'] for r in drafts],
            }
        )
        other = [r['page'] for r in drafts if r.get('other_wording')]
        if other:  # #227: the approval was of other wording
            run.log['deferred'].append(
                {
                    'what': f'Changed AI readings waiting for approval ({len(other)} page{"" if len(other) == 1 else "s"})',
                    'why': 'the wording of this reading changed after a person approved it, so it is not attached: a person who reads '
                    'the language approves the new wording in the review page\'s "OCR Text" section',
                    'pages': other,
                }
            )
        bare = [r['page'] for r in drafts if r.get('not_attached')]
        if bare:  # #227 (38c): the approved wording itself, with no OCR word on the page to carry it
            run.log['deferred'].append(
                {
                    'what': f'Approved AI readings that could not be attached ({len(bare)} page{"" if len(bare) == 1 else "s"})',
                    'why': 'OCR found no words on this page, so there is nothing to attach the approved reading to, and another try gives the same '
                    'result: choose "Leave it out" in the review page\'s "OCR Text" section. A screen reader doesn\'t read this page\'s '
                    'text until a person adds it to the PDF',
                    'pages': bare,
                }
            )
    if run.CJK_CHECKED:
        # #227: the approved wordings this apply was given
        run.log['cjk_checked'] = sorted(
            (f'{p}:{s}' for p, ss in run.CJK_CHECKED.items() for s in ss), key=lambda x: (int(x.split(':')[0]), x)
        )
