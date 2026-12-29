"""test_ocr_corrections.py: a person's corrections of a page's OCR text (#210), typed beside the page image on the review
page and written by apply.py into the OCR text (#215, #224), or attached as spoken text (/ActualText) where the text can't
take them. Synthetic PDFs (test_cjk_page_readings.cjk_layer's OCRmyPDF-shaped layer, here with Latin words) and synthetic run
folders; no model, nothing sent.

    python -m pytest tests/test_ocr_corrections.py -q

What is tested: lib/ocrfix (the editor's text in drawing order, each OCR word's share of the corrected words, a stale
base); review/ocr.py's writer (saved, reloaded and shown with the reviewer and the date; replaced and removed with the
history kept; record.json's copy for a finished run; each refusal in the page's words, nothing written); apply.py (each
OCR word the person changed is rewritten with the person's words at the same width; verify.py finds no change to the page
image and no text change beyond the logged rewrites, the fonts readable; another program's font, and a share much longer
than its word, are written too (#224), text the page shows gets spoken text instead; a removed and an added word; a Review again correction is not stale; a
stale correction is left out and deferred; the AI's page reading of a corrected page is not attached
when the correction started from the OCR's text; test_ocr_correction_start.py has the others); review.md's row
and section; Ready to Ship waiting for a correction the PDF does not carry; Review again naming the intake to apply.py;
the review page's routes (/ocr/text's flow, /ocr-correction). The language tags, headings, bookmarks, the verdict reset
and the language step: test_ocr_correction_lang.py, _heading.py, _reset.py, _languages.py.
"""

import os, sys, json, random, subprocess
import pytest
import pikepdf

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from lib import ocrfix, glance as G  # noqa: E402
from review import core, ocr as O, sessions as S  # noqa: E402
from ports import serving  # noqa: E402
from test_cjk_page_readings import cjk_layer, page_text  # noqa: E402
from test_ocr_verdict import intake, run_folder, call, ocr_data  # noqa: E402
from test_review_sessions import up  # noqa: E402

LINES = [['The', 'qnick', 'brown'], ['fox', 'jumpd', 'over'], ['the', 'lazy', 'dog.']]  # two words misread
BASE = 'The qnick brown\nfox jumpd over\nthe lazy dog.'  # the editor's text (flow)
FIXED = 'The quick brown\nfox jumped over\nthe lazy dog.'  # the person's


# ------------------------------------------------------------------ lib/ocrfix
def ch(t, x0, top, size=10, mcid=0, tag='P'):
    return {'text': t, 'x0': x0, 'x1': x0 + 5, 'top': top, 'bottom': top + size, 'size': size, 'mcid': mcid, 'tag': tag}


def word(w, x, top, **k):
    return [ch(c, x + 5 * i, top, **k) for i, c in enumerate(w)]


def test_the_editor_text_follows_the_drawing_order():
    """Two columns drawn one after the other stay apart (pdfplumber's extract_text would join their lines); a gap is a
    space; artifacts and untagged characters are left out; vertical text reads down its columns."""
    cols = word('ab', 10, 100) + word('cd', 10, 120) + word('ef', 300, 100) + word('gh', 300, 120)
    assert ocrfix.flow(cols) == 'ab\ncd\nef\ngh'
    line = (
        word('The', 10, 100)
        + word('fox', 40, 100)
        + [ch('7', 60, 100, tag='Artifact'), dict(ch('x', 70, 100), mcid=None)]
    )
    assert ocrfix.flow(line) == 'The fox'
    down = [ch(c, 300, 100 + 10 * i) for i, c in enumerate('あいう')] + [
        ch(c, 280, 100 + 10 * i) for i, c in enumerate('えおか')
    ]
    assert ocrfix.flow(down) == 'あいう\nえおか'
    assert ocrfix.flow([]) == '' and ocrfix.flow([ch('9', 1, 1, tag='Artifact')]) == ''


def test_each_corrected_word_goes_to_one_ocr_word_in_order():
    P = ocrfix.plan
    assert P('a b c d'.split(), 'a x c d e'.split()) == [['a'], ['x'], ['c'], ['d', 'e']]  # replaced; added at the end
    assert P('a b c'.split(), 'z a b c'.split()) == [['z', 'a'], ['b'], ['c']]  # added at the start
    assert P('a b c'.split(), 'a c'.split()) == [['a'], [], ['c']]  # taken out
    assert P('to get her'.split(), ['together']) == [['together'], [], []]  # one word read as three
    assert P(['inthe'], ['in', 'the']) == [['in', 'the']] and P([], ['a']) == []
    rnd = random.Random(210)
    for _ in range(500):  # every new word once, in order, whatever the two texts
        old = [rnd.choice('abcde') for _ in range(rnd.randint(1, 12))]
        new = [rnd.choice('abcdef') for _ in range(rnd.randint(0, 12))]
        got = P(old, new)
        assert len(got) == len(old) and [w for s in got for w in s] == new, (old, new)


def test_a_correction_is_stale_when_the_page_has_other_ocr_words():
    base = BASE.split()
    assert not ocrfix.stale(base, base) and not ocrfix.stale(FIXED.split(), base) and not ocrfix.stale(base, [])
    assert ocrfix.stale('A different page of the book altogether, read again'.split(), base)
    assert ocrfix.sha('a  b\nc') == ocrfix.sha('a b c') != ocrfix.sha('a b d')


# ------------------------------------------------------------------ review/ocr.py: saving, reloading, refusing
def ij(R):
    return os.path.join(R, '_intake', 'intake.json')


def test_a_correction_is_saved_reloaded_and_shown_with_who_and_when(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    c, rec = O.record_correction(
        R,
        {'page': 1, 'text': FIXED.replace('\n', '  \n') + '\n\n', 'reviewer': 'Kim'},
        BASE,
        via='page',
        session='002',
        date='2026-12-03',
    )
    assert rec is None and c['text'] == FIXED and c['base'] == BASE and c['text_sha256'] == ocrfix.sha(FIXED)
    assert (c['reviewer'], c['date'], c['via'], c['session']) == ('Kim', '2026-12-03', 'page', '002') and c['recorded']
    it = core.load(ij(R))
    assert O.corrections(it) == [c] and it['review']['ocr_text_approved'] is None  # not a verdict
    sec = O.section(R)
    assert (
        sec['corrections']
        == [
            {
                'page': 1,
                'text': FIXED,
                'reviewer': 'Kim',
                'date': '2026-12-03',
                'session': '002',
                'attached': False,
                'left_out': False,
                'ai_reading': False,
                'from_finished': False,
                'redo': 'draft',
                'mark': O.correction_mark(c),
            }
        ]
        and len(c['rev']) == 16
    )
    assert sec['limits']['text'] == O.TEXT_MAX
    left = [n for d in (R, os.path.join(R, '_intake')) for n in os.listdir(d) if n.endswith('.tmp')]
    assert not left and not os.path.exists(os.path.join(R, 'reviews'))


def test_a_correction_replaced_then_removed_keeps_each_in_the_history(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    O.record_correction(R, {'page': 1, 'text': FIXED, 'reviewer': 'Kim'}, BASE, via='page', date='2026-12-01')
    O.record_correction(
        R, {'page': 1, 'text': FIXED.replace('lazy', 'sleepy'), 'reviewer': 'Lee'}, BASE, via='page', date='2026-12-02'
    )
    it = core.load(ij(R))
    (cur,), hist = O.corrections(it), it['review']['ocr_corrections_history']
    assert (
        cur['reviewer'] == 'Lee'
        and 'sleepy' in cur['text']
        and [h['reviewer'] for h in hist] == ['Kim']
        and hist[0]['replaced']
    )
    gone, _ = O.record_correction(
        R,
        {'page': 1, 'remove': True, 'mark': O.correction_mark(cur), 'reviewer': 'Pat'},
        None,
        via='page',
        session='003',
    )
    it = core.load(ij(R))
    assert O.corrections(it) == [] and 'ocr_corrections' not in it['review']
    assert [h.get('removed_by') for h in it['review']['ocr_corrections_history']] == [None, 'Pat']
    assert gone['reviewer'] == 'Lee' and gone['removed_in'] == '003' and gone['removed']
    with pytest.raises(ValueError) as e:
        O.record_correction(R, {'page': 1, 'remove': True, 'reviewer': 'Pat'}, None, via='page')
    assert e.value.page == 'PDF 1 has no correction to remove. Reload the page.'


@pytest.mark.parametrize(
    'fields, base, words',
    [
        (
            {'page': 2, 'text': FIXED, 'reviewer': 'Kim'},
            BASE,
            'That page has no OCR text to correct here.',
        ),  # not in the section
        ({'page': True, 'text': FIXED, 'reviewer': 'Kim'}, BASE, 'That page has no OCR text to correct here.'),
        ({'page': 1, 'text': FIXED, 'reviewer': ' '}, BASE, 'Enter your name as the reviewer first.'),
        ({'page': 1, 'text': FIXED, 'reviewer': 'K | L'}, BASE, 'can\'t contain the character "|"'),
        ({'page': 1, 'text': ' \n ', 'reviewer': 'Kim'}, BASE, 'The corrected text is empty.'),
        ({'page': 1, 'text': 'x' * (O.TEXT_MAX + 1), 'reviewer': 'Kim'}, BASE, f'at most {O.TEXT_MAX:,}'),
        (
            {'page': 1, 'text': 'The  qnick brown fox\njumpd over the lazy dog.', 'reviewer': 'Kim'},
            BASE,
            'This is the text as OCR read it.',
        ),
        ({'page': 1, 'text': FIXED, 'reviewer': 'Kim'}, '', 'has no OCR text a correction can be attached to'),
    ],
)
def test_corrections_are_refused_in_plain_words_and_nothing_is_written(tmp_path, fields, base, words):
    R = run_folder(tmp_path, pdf=False)
    before = open(ij(R), encoding='utf-8').read()
    with pytest.raises(ValueError) as e:
        O.record_correction(R, fields, base, via='page')
    assert words in e.value.page
    assert open(ij(R), encoding='utf-8').read() == before


def test_a_finished_runs_record_carries_the_corrections(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    core.save(os.path.join(R, 'record.json'), {'document': {'file': 'book.pdf', 'pages': 3}, 'intake': {}})
    O.record_correction(R, {'page': 1, 'text': FIXED, 'reviewer': 'Kim'}, BASE, via='review_ocr.py', date='2026-12-03')
    O.record_correction(
        R, {'page': 1, 'text': FIXED + ' The end.', 'reviewer': 'Kim'}, BASE, via='review_ocr.py', date='2026-12-03'
    )
    rec = core.load(os.path.join(R, 'record.json'))
    assert [c['text'] for c in O.corrections(rec['intake'])] == [FIXED + ' The end.']
    assert [c['text'] for c in rec['intake']['review']['ocr_corrections_history']] == [FIXED]
    assert not os.path.exists(os.path.join(R, 'reviews'))  # no reviews/ made for nothing
    assert S.ocr_corrections_at(core.load(ij(R))) == {
        'ocr_corrections': [
            {'page': 1, 'reviewer': 'Kim', 'date': '2026-12-03', 'text_sha256': ocrfix.sha(FIXED + ' The end.')}
        ]
    }
    assert S.ocr_corrections_at(intake()) == {}


# ------------------------------------------------------------------ Ready to Ship
def test_ready_to_ship_waits_for_a_correction_the_pdf_does_not_carry():
    v = {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'checked against the scan', 'date': '2026-12-01'}
    fix = {'page': 1, 'text': FIXED, 'text_sha256': ocrfix.sha(FIXED), 'reviewer': 'Kim', 'date': '2026-12-03'}

    def ocr_line(carried):
        rec = {
            'intake': {
                'ocr': {'pages_with_ocr_text': [1]},
                'review': {'ocr_text_approved': v, 'ocr_corrections': [fix]},
            },
            'apply': {'ocr_corrections': {'pages': carried}},
            'verify': {},
            'sections': [],
        }
        return next(s for s in G.glance(rec, None, {}, [], sections=[])['ship'] if 'OCR' in s['what'])

    s = ocr_line([])
    assert (
        s['ok'] is False
        and 'corrections of the OCR text not in this PDF yet: ' in s['text']
        and 'finish a review of this book' in s['text']
    )
    assert ocr_line([{'page': 1, 'attached': True, 'text_sha256': fix['text_sha256']}])['ok'] is True
    assert (
        ocr_line([{'page': 1, 'attached': True, 'text_sha256': ocrfix.sha('an older correction')}])['ok'] is False
    )  # changed since
    s = ocr_line([{'page': 1, 'attached': False, 'text_sha256': fix['text_sha256']}])  # left out (stale):
    assert (
        s['ok'] is False and 'could not be attached: ' in s['text'] and 'not in this PDF yet' not in s['text']
    )  # corrected again,
    assert 'card on the review page says why, and what to do' in s['text']  # not finished again
    base = {'base_sha256': ocrfix.sha(BASE)}  # the correction saved again over the changed page:
    fix['base'] = 'The qnick brown fox, read again'  # waiting for the next apply
    assert (
        'not in this PDF yet'
        in ocr_line([{'page': 1, 'attached': False, 'text_sha256': fix['text_sha256'], **base}])['text']
    )
    fix['base'] = BASE
    assert (
        'could not be attached'
        in ocr_line([{'page': 1, 'attached': False, 'text_sha256': fix['text_sha256'], **base}])['text']
    )


# ------------------------------------------------------------------ apply.py: written into the OCR text (#215), nothing else changed
def run(script, *args, **env):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, script), *map(str, args)],
        cwd=PIPE,
        capture_output=True,
        text=True,
        env=dict(os.environ, VERAPDF='off', **env),
    )
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return r


def corrected(tmp_path, text=FIXED, base=None, wo=None, attach=True, name='out', start=None):
    """The synthetic page through apply.py (with APPLY_OCR_CORRECTIONS naming an intake.json that holds the correction,
    or set empty) and verify.py; base: the page's OCR text, by default as the review server reads it (Text.flow); start: the text the box
    started from (#224), which an older correction doesn't have."""
    src = str(tmp_path / 'src.pdf')
    if not os.path.exists(src):
        cjk_layer(src, lines=LINES)
    if base is None:
        t = O.Text(src)
        base = t.flow(1)
        t.close()
    j = tmp_path / 'intake.json'
    j.write_text(
        json.dumps(
            {
                'review': {
                    'ocr_corrections': [
                        {
                            'page': 1,
                            'text': text,
                            'base': base,
                            'reviewer': 'Kim',
                            'date': '2026-12-03',
                            'text_sha256': ocrfix.sha(text),
                            **({'start': start} if start else {}),
                        }
                    ]
                }
            }
        )
    )
    w = tmp_path / f'{name}.wo.json'
    w.write_text(json.dumps(wo or {}))
    out = str(tmp_path / f'{name}.pdf')
    run('apply.py', src, w, out, APPLY_OCR_CORRECTIONS=str(j) if attach else '')
    run('verify.py', src, out)
    return src, out, json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))


def form_ops(path):
    with pikepdf.open(path) as p:
        xo = next(x for x in p.pages[0].Resources.XObject.values() if x.get('/Subtype') == '/Form')
        return [(str(i.operator), [repr(o) for o in i.operands]) for i in pikepdf.parse_content_stream(xo)], [
            str(i.operands[1].ActualText)
            for i in pikepdf.parse_content_stream(xo)
            if str(i.operator) == 'BDC' and '/ActualText' in i.operands[1]
        ]


def without_spans(ops):
    """The content with each /Span <</ActualText …>> BDC and its EMC taken out."""
    out, stack = [], []
    for op, args in ops:
        if op in ('BDC', 'BMC'):
            span = op == 'BDC' and '/ActualText' in args[1]
            stack.append(span)
            if span:
                continue
        if op == 'EMC' and stack.pop():
            continue
        out.append((op, args))
    return out


def tree(path):
    """The tag tree as a screen reader meets it: each element's role, its children (MCIDs and elements) and its attributes."""
    with pikepdf.open(path) as p:

        def walk(e):
            if isinstance(e, pikepdf.Array):
                return [walk(k) for k in e]
            if isinstance(e, pikepdf.Dictionary) and '/S' in e:
                return [
                    str(e.S),
                    {k: str(e[k]) for k in ('/Alt', '/ActualText', '/Lang', '/T') if k in e},
                    walk(e.get('/K', pikepdf.Array())),
                ]
            if isinstance(e, pikepdf.Dictionary) and '/MCID' in e:
                return int(e.MCID)
            return int(e) if isinstance(e, int) else repr(e)

        return walk(p.Root.StructTreeRoot.K), str(p.Root.get('/Lang'))


def run_texts(path):
    """{MCID: its text} of page 1, as pdfplumber reads the characters (the OCR text itself, not spoken text)."""
    from lib import plumb_fix  # noqa: F401
    import pdfplumber, collections

    out = collections.defaultdict(str)
    with pdfplumber.open(path) as p:
        for c in p.pages[0].chars:
            if c.get('mcid') is not None:
                out[c['mcid']] += c['text']
    return dict(out)


def tz_around(path):
    """The horizontal scaling set before each word of the OCR layer, in drawing order (100 unless a rewrite changed it)."""
    out, tz = [], 100.0
    for op, args in form_ops(path)[0]:
        if op == 'Tz':
            tz = float(args[0].replace("Decimal('", '').replace("')", ''))
        elif op == 'Tj':
            out.append(tz)
    return out


def test_the_corrected_words_are_written_into_the_ocr_text_and_nothing_else_changes(tmp_path):
    """#215: on an OCRmyPDF layer each word the person changed is rewritten in place (no span), at its own width (Tz),
    and listed in ocr_text_rewritten; verify allows exactly those changes."""
    src, out, log, v = corrected(tmp_path)
    (r,) = log['ocr_corrections']['pages']
    assert r['attached'] and (r['page'], r['reviewer'], r['date'], r['text_sha256']) == (
        1,
        'Kim',
        '2026-12-03',
        ocrfix.sha(FIXED),
    )
    assert r['base_sha256'] == ocrfix.sha(BASE)
    assert (r['changed'], r['rewritten'], r['spans'], r['operators']) == (2, 2, 0, 2) and r['changes'] == [
        ['qnick', 'quick'],
        ['jumpd', 'jumped'],
    ]
    ops, acts = form_ops(out)
    assert acts == []  # no spoken-text span
    assert run_texts(out) == {
        0: 'The ',
        1: 'quick ',
        2: 'brown ',
        3: 'fox ',
        4: 'jumped ',
        5: 'over ',
        6: 'the ',
        7: 'lazy ',
        8: 'dog. ',
    }
    t = page_text(out)
    assert (
        'quick' in t and 'jumped' in t and 'qnick' not in t and 'jumpd' not in t
    )  # search, selection and copying get them
    assert log['ocr_text_rewritten'] == {'1': [['qnick ', 'quick '], ['jumpd ', 'jumped ']]}
    assert (
        v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    )  # the page image unchanged; the text check
    assert v['ocr_text_rewritten'] == {'pages': [1], 'words': 2}  # allows exactly the logged rewrites
    assert v['untagged_chars'] == 0 and v['actual_text_spans'] == {'original': 0, 'result': 0}
    assert not any(v['fonts'][k] for k in v['fonts'])  # no font problems
    tz = tz_around(out)  # each word keeps its width: jumped (7
    assert (
        tz[1] == 100 and abs(tz[4] - 100 * 6 / 7) < 0.01 and all(x == 100 for k, x in enumerate(tz) if k not in (4,))
    )  # codes) in jumpd's 6
    # next to the same apply without the correction: the tag tree and the other steps are the same
    _, plain, log0, v0 = corrected(tmp_path, attach=False, name='plain')
    assert 'ocr_corrections' not in log0 and form_ops(plain)[1] == []
    assert tree(out) == tree(plain) == tree(src)
    skip = {'ocr_corrections', 'ocr_text_rewritten', 'ocr_text_rewritten_at', 'applied', 'environment', 'paths'}
    untimed = lambda x: {k: untimed(y) for k, y in x.items() if not k.endswith('seconds')} if isinstance(x, dict) else x
    assert {k: untimed(x) for k, x in log.items() if k not in skip} == {
        k: untimed(x) for k, x in log0.items() if k not in skip
    }
    assert {k: n for k, n in log['applied'].items() if 'corrected by a person' not in k} == log0['applied']
    assert log['applied']['OCR text corrected by a person: written into the OCR text'] == 2


def bfrange_layer(path, lines=LINES, spaced=False):
    """The synthetic layer with its ToUnicode written as ranges (bfrange): a font _ocr_font_map does not write in, as in another
    program's layer, so its corrected words go into the hidden font (lib/hidfont)."""
    import re as _re

    cjk_layer(path, lines=lines, spaced=spaced)
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        xo = next(x for x in p.pages[0].Resources.XObject.values() if x.get('/Subtype') == '/Form')
        f = xo.Resources.Font.F1
        tu = f.ToUnicode.read_bytes().decode('latin-1')
        pairs = _re.findall(r'<([0-9A-F]{4})> <([0-9A-F]+)>', tu.split('beginbfchar')[1])
        body = f'{len(pairs)} beginbfrange\n' + ''.join(f'<{a}> <{a}> <{b}>\n' for a, b in pairs) + 'endbfrange\n'
        f.ToUnicode.write(_re.sub(r'\d+ beginbfchar.*endbfchar\n', body, tu, flags=_re.S).encode('latin-1'))
        p.save(path)
    return path


def test_a_word_in_another_programs_font_is_written_in_the_hidden_font(tmp_path):
    """#224: whichever program made the layer, the corrected word is in the OCR text itself, and no other word changes."""
    bfrange_layer(str(tmp_path / 'src.pdf'))
    src, out, log, v = corrected(tmp_path)
    (r,) = log['ocr_corrections']['pages']
    t, was = run_texts(out), run_texts(src)
    assert (
        (r['rewritten'], r['spans']) == (2, 0)
        and form_ops(out)[1] == []
        and log['ocr_text_rewritten'] == {'1': [['qnick ', 'quick '], ['jumpd ', 'jumped ']]}
    )
    assert {k: x for k, x in t.items() if x != was[k]} == {1: 'quick ', 4: 'jumped '}
    assert (
        v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
        and v['actual_text_spans'] == {'original': 0, 'result': 0}
    )


def test_a_word_the_page_shows_gets_spoken_text(tmp_path):
    """Text the page draws is never rewritten: its correction is spoken text."""
    bfrange_layer(str(tmp_path / 'src.pdf'))
    with pikepdf.open(tmp_path / 'src.pdf', allow_overwriting_input=True) as p:
        xo = next(x for x in p.pages[0].Resources.XObject.values() if x.get('/Subtype') == '/Form')
        xo.write(xo.read_bytes().replace(b'3 Tr', b'0 Tr'))
        p.save(tmp_path / 'src.pdf')
    src, out, log, v = corrected(tmp_path)
    (r,) = log['ocr_corrections']['pages']
    assert (r['rewritten'], r['spans'], r['spans_why']) == (0, 2, {'visible': 2}) and form_ops(out)[1] == [
        'quick ',
        'jumped ',
    ]
    assert log['ocr_text_rewritten'] == {} and run_texts(out) == run_texts(src)  # the text as it was
    assert (
        v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
        and v['actual_text_spans'] == {'original': 0, 'result': 2}
    )
    assert log['applied']['OCR text corrected by a person: attached as spoken text'] == 2


def test_a_removed_word_and_an_added_word_are_both_rewritten(tmp_path):
    """ "lazy" taken out (its word becomes a space) and "big" added before "jumped" (lib/ocrfix.plan gives it, with jumped,
    to the misread "jumpd": the share "big jumped" fits that word's width)."""
    src, out, log, v = corrected(tmp_path, text=FIXED.replace('fox ', 'fox big ').replace('lazy ', ''))
    (r,) = log['ocr_corrections']['pages']
    assert (r['rewritten'], r['spans']) == (3, 0) and r['changes'] == [
        ['qnick', 'quick'],
        ['jumpd', 'big jumped'],
        ['lazy', ''],
    ]
    t = run_texts(out)
    assert (
        t[4] == 'big jumped '
        and t[7].strip() == ''
        and ' '.join(''.join(t[k] for k in sorted(t)).split()) == 'The quick brown fox big jumped over the dog.'
    )
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == [] and v['ocr_text_rewritten']['words'] == 3


@pytest.mark.parametrize('another', [False, True], ids=['OCRmyPDF', 'another program'])
def test_a_share_much_longer_than_its_word_is_written_too(tmp_path, another):
    """A line the OCR missed, typed in by the person: lib/ocrfix.plan gives it to the word before it ("dog."), however long it is
    (#224: a share over 4 times its word's letters used to be spoken text)."""
    if another:
        bfrange_layer(str(tmp_path / 'src.pdf'))
    missed = ' A line the OCR missed altogether.'
    src, out, log, v = corrected(tmp_path, text=FIXED + missed)
    (r,) = log['ocr_corrections']['pages']
    assert (
        (r['rewritten'], r['spans']) == (3, 0)
        and form_ops(out)[1] == []
        and r['off_print_words'] == [['dog.', 'dog.' + missed]]
    )
    t = run_texts(out)
    assert t[8] == 'dog.' + missed + ' ' and ''.join(t[k] for k in sorted(t)).split() == (FIXED + missed).split()
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []


# ------------------------------------------------------------------ #215 part 1: words the OCR missed, in the gap it left
GAP_LINES = [['The', 'quick', 'brown'], ['fox', 'jumped', 'over'], ['the', 'lazy', 'dog.']]
GAP_TEXT = 'The quick brown\nfox jumped over\nthe lazy dog.'


def test_parts_name_the_words_added_after_each_word():
    P = ocrfix.parts
    assert P('a c d'.split(), 'a b c d'.split()) == [(['a', 'b'], ['b']), (['c'], []), (['d'], [])]
    assert P('a b'.split(), 'z a b y'.split()) == [
        (['z', 'a'], []),
        (['b', 'y'], ['y']),
    ]  # before the first: no word before it
    assert P(['jumpd'], ['big', 'jumped']) == [(['big', 'jumped'], [])]  # a replaced run's words are its own
    assert P(['qnick', 'brown'], ['quick', 'brown', 'fox']) == [(['quick'], []), (['brown', 'fox'], ['fox'])]
    rnd = random.Random(215)
    for _ in range(500):  # plan() unchanged; the added words end their share
        old = [rnd.choice('abcde') for _ in range(rnd.randint(1, 12))]
        new = [rnd.choice('abcdef') for _ in range(rnd.randint(0, 12))]
        got = P(old, new)
        assert [s for s, _a in got] == ocrfix.plan(old, new), (old, new)
        assert all(not a or s[-len(a) :] == a for s, a in got), (old, new)


def gap_run(tmp_path, text=GAP_TEXT, missed=frozenset({(1, 1)}), spaced=True, lines=GAP_LINES, wo=None):
    """The synthetic page with words the OCR missed (not drawn, their place left empty), corrected by the person."""
    cjk_layer(str(tmp_path / 'src.pdf'), lines=lines, spaced=spaced, missed=missed)
    return corrected(tmp_path, text=text, wo=wo)


def chars_of(path, m):
    from lib import plumb_fix  # noqa: F401
    import pdfplumber

    with pdfplumber.open(path) as p:
        return [c for c in p.pages[0].chars if c.get('mcid') == m]


def test_a_word_the_ocr_missed_is_written_in_the_gap_where_it_is_printed(tmp_path):
    """ "jumped" was not read (its place on the line is empty): the person's text puts it back, as hidden text of its own in
    that gap, inside the word before's marked content, at the gap's width: search highlights it where it is printed, every
    reader reads "fox jumped over", and verify allows exactly that addition (in fox's logged pair) and nothing else."""
    src, out, log, v = gap_run(tmp_path)
    (r,) = log['ocr_corrections']['pages']
    assert (
        r['missed_in_gaps'] == 1
        and r['missed_words'] == [['fox', 'jumped']]
        and r['changes'] == [['fox', 'fox jumped']]
    )
    assert (r['rewritten'], r['spans']) == (0, 0) and 'missed_off_print' not in r
    assert log['ocr_text_rewritten'] == {'1': [['fox ', 'fox jumped ']]} and log['ocr_text_added'] == {
        '1': [['fox', 'jumped']]
    }
    assert run_texts(out)[3] == 'fox jumped ' and form_ops(out)[1] == []  # in fox's run; no spoken text
    assert 'fox jumped over' in ' '.join(page_text(out).split())
    added = chars_of(out, 3)[4:]  # where the print is: the empty place
    assert ''.join(c['text'] for c in added) == 'jumped ' and abs(added[0]['x0'] - (72 + 4 * 11)) < 0.01
    assert abs(added[-1]['x1'] - chars_of(out, 4)[0]['x0']) < 0.01  # ends where "over" starts
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == [] and v['untagged_chars'] == 0
    assert v['ocr_text_added'] == {'words': 1, 'not_in_rewrites': 0} and tree(out) == tree(src)
    assert log['applied']['OCR text corrected by a person: missed words written in the gap the OCR left'] == 1


def test_a_missed_word_after_a_corrected_word_goes_in_the_gap_and_the_word_is_rewritten(tmp_path):
    cjk_layer(
        str(tmp_path / 'src.pdf'),
        lines=[['The', 'qnick', 'brown'], ['fox', 'jumpd', 'over', 'it']],
        spaced=True,
        missed={(1, 2)},
    )
    src, out, log, v = corrected(tmp_path, text='The qnick brown\nfox jumped over it')
    (r,) = log['ocr_corrections']['pages']  # jumpd read wrong and over missed: one replaced pair to the
    assert (
        r['rewritten'] == 1 and 'missed_words' not in r
    )  # alignment (lib/ocrfix.parts), so over stays in jumpd's share
    assert r['off_print_words'] == [['jumpd', 'jumped over']] and run_texts(out)[4] == 'jumped over '
    _, out2, log2, v2 = corrected(tmp_path, text='The quick brown\nfox jumpd over it', name='right')
    (r2,) = log2['ocr_corrections']['pages']  # jumpd left as read: over is an added word, in its gap
    assert r2['missed_words'] == [['jumpd', 'over']] and log2['ocr_text_rewritten'] == {
        '1': [['qnick ', 'quick '], ['jumpd ', 'jumpd over ']]
    }
    assert run_texts(out2)[4] == 'jumpd over ' and v2['text_pages_changed'] == [] and v2['pixel_pages_differing'] == []
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []


def test_with_no_gap_a_missed_word_stays_with_the_word_before_and_its_highlight_is_noted(tmp_path):
    """The words overlap (60 points apart, 11-point letters): no room on the line, so "big" goes into fox's width (the
    measured limit) and the log notes its search highlight is fox's; a missed word at a line's end has no word after it."""
    src, out, log, v = gap_run(
        tmp_path, text='The quick brown big\nfox big jumped over\nthe lazy dog.', missed=frozenset(), spaced=False
    )
    (r,) = log['ocr_corrections']['pages']
    assert 'missed_in_gaps' not in r and r['missed_off_print'] == 2
    assert r['off_print_words'] == [['brown', 'brown big'], ['fox', 'fox big']] and r['no_gap'] == {
        'no word after it on the line': 1,
        'the gap is too narrow': 1,
    }
    t = run_texts(out)
    assert t[2] == 'brown big ' and t[3] == 'fox big ' and 'ocr_text_added' not in log
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []


def test_a_missed_word_in_another_programs_layer_goes_in_its_gap(tmp_path):
    bfrange_layer(str(tmp_path / 'src.pdf'))
    src, out, log, v = corrected(tmp_path, text=BASE.replace('fox ', 'fox big '))
    (r,) = log['ocr_corrections']['pages']
    assert r['missed_in_gaps'] == 1 and 'missed_off_print' not in r and form_ops(out)[1] == []
    assert run_texts(out) == {**run_texts(src), 3: 'fox big '} and log['ocr_text_added'] == {'1': [['fox', 'big']]}
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []


def test_verify_refuses_an_added_word_the_log_does_not_carry(tmp_path):
    """Tamper: fox's pair without the added word; verify then finds the page's text changed."""
    src, out, log, v = gap_run(tmp_path)
    log['ocr_text_rewritten'] = {'1': [['fox ', 'fox ']]}
    json.dump(log, open(out + '.log.json', 'w'))
    run('verify.py', src, out)
    v2 = json.load(open(out + '.verify.json'))
    assert v2['text_pages_changed'] == [1] and v2['ocr_text_added']['not_in_rewrites'] == 1


def test_a_multiword_operator_both_rewritten_and_gap_extended_keeps_run_subs_and_verifies(tmp_path):
    """#215 review 03 M1 & M2: a single multi-word Tj ("qnick fox ") that is both rewritten ("quick fox ") and has a
    missed word ("jumped") added in the gap after it extends its _RUN_SUBS entry (bookmark title has "quick fox jumped")
    and passes verify's ocr_text_added check (not_in_rewrites == 0)."""
    src_path = str(tmp_path / 'src.pdf')
    cjk_layer(src_path, lines=[['The', 'qnick fox', 'jumped', 'over']], spaced=True, missed=frozenset({(0, 2)}))
    with pikepdf.open(src_path, allow_overwriting_input=True) as p:
        p.Root.StructTreeRoot.K[0].K[0].S = pikepdf.Name.H1
        p.save(src_path)
    src, out, log, v = corrected(tmp_path, text='The quick fox jumped over')
    (r,) = log['ocr_corrections']['pages']
    assert r['rewritten'] == 1 and r['missed_in_gaps'] == 1 and r['missed_words'] == [['qnick fox', 'jumped']]
    assert log['ocr_text_rewritten'] == {'1': [['qnick fox ', 'quick fox jumped ']]}
    assert log['ocr_text_added'] == {'1': [['qnick fox', 'jumped']]}
    assert run_texts(out)[1] == 'quick fox jumped '
    with pikepdf.open(out) as p:
        with p.open_outline() as ol:
            titles = [it.title for it in ol.root]
    assert titles == ['The quick fox jumped over']  # M1: _RUN_SUBS extended, not duplicated
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []
    assert v['ocr_text_added'] == {'words': 1, 'not_in_rewrites': 0}  # M2: o matched against x_, w against n


def test_a_language_tag_on_the_word_before_takes_the_missed_word_with_it(tmp_path):
    """The missed word sits in the word before's run, so a tag on that word is a tag on the run, missed word included
    (count_fits counts the added characters); verify's language check agrees."""
    from test_language_forms import wo_of, spans

    src, out, log, v = gap_run(
        tmp_path,
        text='The quick brown\nthe ohana kai dog.',
        lines=[['The', 'quick', 'brown'], ['the', 'ohana', 'kai', 'dog.']],
        missed=frozenset({(1, 2)}),
        wo=wo_of([('ohana', 'haw', [[1, 4, 0, 4]])]),
    )
    assert run_texts(out)[4] == 'ohana kai ' and [(lg, ms) for lg, ms, _p, _k in spans(out)] == [('haw', [4])]
    assert (
        not (log.get('language_parts') or {}).get('refused_places')
        and v['language']['all_match']
        and v['text_pages_changed'] == []
    )


def test_a_review_again_correction_is_not_stale_after_an_earlier_rewrite(tmp_path):
    """The editor and apply.py's stale check read the run's input (the OCR text as it was), never a result that already
    carries a rewrite: a correction changed on Review again, made against the same text, is attached again."""
    src, out, log, _ = corrected(tmp_path)
    t = O.Text(src)
    assert t.flow(1) == BASE
    t.close()  # the editor reads the input
    t = O.Text(out)
    after = t.flow(1)
    t.close()
    assert after != BASE and 'quick' in after  # (the result holds the rewrite)
    _, out2, log2, v2 = corrected(tmp_path, text=FIXED.replace('lazy', 'sleepy'), name='again')
    (r,) = log2['ocr_corrections']['pages']
    assert r['attached'] and r['base_sha256'] == ocrfix.sha(BASE) and r['changes'][-1] == ['lazy', 'sleepy']
    assert v2['text_pages_changed'] == [] and run_texts(out2)[7] == 'sleepy '


def test_a_correction_made_from_other_ocr_text_is_left_out_and_deferred(tmp_path):
    src, out, log, v = corrected(tmp_path, base='A different page of the book altogether, read again by someone')
    (r,) = log['ocr_corrections']['pages']
    assert r['attached'] is False and 'not the text the correction was made from' in r['why']
    assert any('not attached' in d['what'] and d['pages'] == [1] for d in log['deferred'])
    assert form_ops(out)[1] == [] and page_text(out) == page_text(src)


def test_the_ais_page_reading_is_not_attached_on_a_page_a_person_corrected(tmp_path):
    wo = {'page_readings': [{'page': 1, 'text': 'The qnick brown fox jumpd over the lazy dog.'}]}
    _, out, log, _ = corrected(tmp_path, wo=wo)
    assert log['page_readings'] == [] and log['ocr_corrections']['page_readings_not_attached'] == [1]
    assert run_texts(out)[1] == 'quick ' and run_texts(out)[4] == 'jumped '


def test_review_md_names_the_pages_who_corrected_them_and_what_changed(tmp_path):
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    src = cjk_layer(str(tmp_path / 'src.pdf'), lines=LINES)
    j = tmp_path / 'intake.json'
    j.write_text(
        json.dumps(
            {
                'review': {
                    'ocr_corrections': [
                        {
                            'page': 1,
                            'text': FIXED.replace('lazy', 'la|zy'),
                            'base': BASE,
                            'reviewer': 'Kim',
                            'date': '2026-12-03',
                        }
                    ]
                }
            }
        )
    )
    (R / 'workorder.json').write_text(
        json.dumps({'source': {'file': 'src.pdf'}})
    )  # report.py wants a work order; this one changes nothing
    run('apply.py', src, R / 'workorder.json', R / 'book.pdf', APPLY_OCR_CORRECTIONS=str(j))
    run('verify.py', src, R / 'book.pdf')
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert (
        '| OCR text corrected by a person | OK | 1 page corrected beside the page image and written into the OCR text, 3 OCR text pieces'
        in md
    )
    assert (
        'as spoken text' not in md.split('| OCR text corrected by a person |')[1].split('\n')[0]
    )  # every piece rewritten here
    assert '### 1. OCR Text Corrected by a Person (1 page)' in md and '| PDF 1 | Kim on December 3, 2026 | 3 | ' in md
    assert 'qnick → quick' in md and 'lazy → la/zy' in md  # a "|" typed in a word can't end the table cell
    assert json.load(open(R / 'record.json'))['apply']['ocr_corrections']['pages'][0]['attached'] is True


def test_review_md_counts_the_missed_words_in_gaps_and_names_pages_with_one_off_print(tmp_path):
    """ "over" was missed with a gap left for it; "big" at a line's end has no word after it, so it goes with "brown"."""
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    src = cjk_layer(
        str(tmp_path / 'src.pdf'),
        lines=[['The', 'quick', 'brown'], ['fox', 'jumpd', 'over', 'it']],
        spaced=True,
        missed={(1, 2)},
    )
    t = O.Text(src)
    base = t.flow(1)
    t.close()
    j = tmp_path / 'intake.json'
    j.write_text(
        json.dumps(
            {
                'review': {
                    'ocr_corrections': [
                        {
                            'page': 1,
                            'text': 'The quick brown big\nfox jumpd over it',
                            'base': base,
                            'reviewer': 'Kim',
                            'date': '2026-12-03',
                        }
                    ]
                }
            }
        )
    )
    (R / 'workorder.json').write_text(json.dumps({'source': {'file': 'src.pdf'}}))
    run('apply.py', src, R / 'workorder.json', R / 'book.pdf', APPLY_OCR_CORRECTIONS=str(j))
    run('verify.py', src, R / 'book.pdf')
    (r,) = json.load(open(str(R / 'book.pdf') + '.log.json'))['ocr_corrections']['pages']
    assert r['missed_words'] == [['jumpd', 'over']] and r['off_print_words'] == [['brown', 'brown big']]
    run('report.py', R, A, '--keep')
    row = (R / 'review.md').read_text(encoding='utf-8').split('| OCR text corrected by a person |')[1].split('\n')[0]
    assert ', 1 word the OCR missed written in the gap it left, where it is printed' in row
    assert (
        ', words the OCR missed with no gap for them written with the word before (a search highlights that word): PDF 1;'
        in row
    )


# ------------------------------------------------------------------ Review again: the intake goes to apply.py
def test_review_again_names_the_intake_to_apply_when_it_has_corrections(tmp_path, monkeypatch):
    R = str(tmp_path / 'run')
    p = S.P(R)
    os.makedirs(p['sessions'])
    os.makedirs(os.path.join(R, '_intake'))
    core.save(os.path.join(R, 'record.json'), {'document': {'output': 'b_remediated.pdf'}})
    core.save(
        ij(R), {'review': {'ocr_corrections': [{'page': 2, 'text': FIXED, 'reviewer': 'Kim', 'date': '2026-12-03'}]}}
    )
    core.save(os.path.join(p['sessions'], '003.workorder.json'), {'source': {'sha256': 'abc'}})
    core.save(p['ai'], {})
    monkeypatch.setattr(S, 'check_basis', lambda R, rec, pdf: ({'input': {'sha256': 'abc'}}, 'in.pdf', {}))
    monkeypatch.setattr(S, 'fulltext_for', lambda *a: None)
    seen = {}

    def fake_run(args, say, what, quiet=False, env=None):
        seen['env'] = env
        raise S.Refused('stop here')

    monkeypatch.setattr(S, '_run', fake_run)
    with pytest.raises(S.Refused, match='stop here'):
        S.reapply(R, {'id': '003', 'review': {}}, say=lambda *a: None)
    assert seen['env'] == {'APPLY_CJK_CHECKED': '', 'APPLY_OCR_CORRECTIONS': ij(R)}


# ------------------------------------------------------------------ the review page's routes
def test_the_page_reads_the_text_in_drawing_order_and_saves_and_removes_a_correction(tmp_path):
    from review import server

    R = run_folder(tmp_path, it=intake(pages=1), pdf=False)
    cjk_layer(os.path.join(R, '_intake', 'intake.pdf'), lines=LINES)
    out = {}
    img = tmp_path / 'img'
    img.mkdir()
    t = serving(
        lambda port: out.update(
            v=server.serve(
                str(img),
                '2026-12-03',
                port,
                open_browser=False,
                run_dir=R,
                lock_held=True,
                data=dict(ocr_data(R), pages=1),
            )
        )
    )
    port = t.port
    up(port)
    try:
        st, b = call(port, '/ocr/text/1.json')
        assert st == 200 and json.loads(b)['flow'] == BASE
        st, b = call(
            port,
            '/ocr-correction',
            {'page': 1, 'text': BASE.replace('\n', ' '), 'reviewer': 'Kim', 'flow_id': ocrfix.sha(BASE)},
        )
        assert st == 400 and json.loads(b)['error'].startswith('This is the text as OCR read it.')
        for page in (2, '1', None, True):
            st, b = call(port, '/ocr-correction', {'page': page, 'text': FIXED, 'reviewer': 'Kim'})
            assert st == 400 and 'no OCR text to correct here' in json.loads(b)['error'], page
        st, b = call(port, '/ocr-correction', {'page': 1, 'text': FIXED, 'reviewer': '', 'flow_id': ocrfix.sha(BASE)})
        assert st == 400 and json.loads(b)['error'] == 'Enter your name as the reviewer first.'
        st, b = call(
            port,
            '/ocr-correction',
            {'page': 1, 'text': FIXED, 'reviewer': 'Kim', 'flow_id': ocrfix.sha(BASE), 'base': 'ignored'},
        )
        got = json.loads(b)
        assert (
            st == 200
            and got['recorded']['page'] == 1
            and got['recorded']['reviewer'] == 'Kim'
            and got['removed'] is False
        )
        (c,) = got['ocr']['corrections']
        assert c['text'] == FIXED and c['attached'] is False and 'session' not in got['recorded']
        assert O.corrections(core.load(ij(R)))[0]['base'] == BASE  # read by the server, never sent by the page
        st, b = call(port, '/ocr-correction', {'page': 1, 'remove': True, 'mark': c['mark'], 'reviewer': 'Kim'})
        assert st == 200 and json.loads(b)['removed'] is True and json.loads(b)['ocr']['corrections'] == []
    finally:
        call(port, '/close', {})
        t.join(5)
    assert not t.is_alive()


# ------------------------------------------------------------------ the branch's CJK rule and verify's in-order check (#209 merge)
def test_a_persons_latin_corrections_on_a_cjk_page_are_written(tmp_path):
    """6548a8c keeps the AI's CJK page reading out of Latin words; a person's correction is not the AI's: an ʻokina added
    and a misspelling fixed on a CJK page are written, and the page's AI reading is not attached."""
    lines = [['大韓民國의', 'ohana', '首都'], ['날', 'Tnag', '公園으로'], ['漢字는', 'Jiu', '文書에']]
    cjk_layer(str(tmp_path / 'src.pdf'), lines=lines)
    t = O.Text(str(tmp_path / 'src.pdf'))
    base = t.flow(1)
    t.close()
    fixed = base.replace('ohana', 'ʻohana').replace('Tnag', 'Tang')
    reading = '大韓民國의 "ohana" 首都\n날 博物館과 公園으로\n漢字는 *Jiu 文書에'  # the AI's reading, for the same page
    src, out, log, v = corrected(
        tmp_path, text=fixed, base=base, wo={'page_readings': [{'page': 1, 'text': reading, 'kind': 'cjk'}]}
    )
    (r,) = log['ocr_corrections']['pages']
    assert (
        r['attached']
        and r['changes'] == [['ohana', 'ʻohana'], ['Tnag', 'Tang']]
        and r['rewritten'] == 2
        and r['spans'] == 0
    )
    assert not log.get('page_readings') or all(
        not p.get('changed') for p in log['page_readings']
    )  # the reading not attached
    texts = run_texts(out)
    assert (
        texts[1] == 'ʻohana '
        and texts[4] == 'Tang '
        and texts[7] == 'Jiu '
        and '博物館과' not in ''.join(texts.values())
    )
    assert (
        v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
        and v['ocr_text_rewritten'] == {'pages': [1], 'words': 2}
    )


def _artifact_run(path, mcid):
    """The run mcid of page 1's OCR form made an artifact (a page number or running head, as op_artifacts leaves it), and
    taken out of the tag tree."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        fx = next(x for x in pdf.pages[0].Resources.XObject.values() if x.get('/Subtype') == '/Form')
        ops = list(pikepdf.parse_content_stream(fx))
        k = next(
            i for i, x in enumerate(ops) if str(x.operator) == 'BDC' and int(x.operands[1].get('/MCID', -1)) == mcid
        )
        ops[k] = pikepdf.ContentStreamInstruction([pikepdf.Name.Artifact], pikepdf.Operator('BMC'))
        fx.write(pikepdf.unparse_content_stream(ops))

        def drop(e):
            if isinstance(e, pikepdf.Dictionary) and '/K' in e:
                ks = e.K if isinstance(e.K, pikepdf.Array) else pikepdf.Array([e.K])
                e.K = pikepdf.Array(
                    [
                        x
                        for x in ks
                        if not (
                            (isinstance(x, int) and int(x) == mcid)
                            or (isinstance(x, pikepdf.Dictionary) and int(x.get('/MCID', -1)) == mcid)
                        )
                    ]
                )
                for x in e.K:
                    drop(x)

        drop(pdf.Root.StructTreeRoot)
        pdf.save(path)


@pytest.mark.parametrize('logged', [True, False], ids=['logged', 'one pair missing'])
def test_a_corrected_page_whose_page_number_was_made_an_artifact(tmp_path, logged):
    """5cb697b with #215: a corrected page whose last line (a page number or running head) is an artifact in the result
    passes the text check; with one logged rewrite taken out of the log it is flagged."""
    src, out, log, _ = corrected(tmp_path)
    _artifact_run(out, 8)
    if not logged:
        log['ocr_text_rewritten']['1'] = log['ocr_text_rewritten']['1'][:1]
        log['ocr_text_rewritten_at']['1'] = log['ocr_text_rewritten_at']['1'][:1]
        json.dump(log, open(out + '.log.json', 'w', encoding='utf-8'))
    run('verify.py', src, out)
    v = json.load(open(out + '.verify.json'))
    assert v['text_pages_changed'] == ([] if logged else [1]) and v['pixel_pages_differing'] == []


def test_plan_change_carries_only_what_the_person_changed():
    """#215, Sample T27: the editor's base holds a page number apply.py has made an artifact (no OCR word there), and one
    word the OCR read as three. Only the person's own changes reach the OCR words."""
    old = ['manuscripts', 'at', '(chilan,', '德', '首', '經', 'Tao-ytlan']
    base = ['89', 'manuscripts', 'at', '(chilan,', '德首經', 'Tao-ytlan']
    keep = [[w] for w in old]
    assert ocrfix.plan_change(old, base, base) == keep  # nothing changed: nothing moves
    new = ['89', 'manuscripts', 'at', '(chüan,', '德首經', 'Tao-yüan']
    assert ocrfix.plan_change(old, base, new) == keep[:2] + [['(chüan,']] + keep[3:6] + [['Tao-yüan']]
    assert (
        ocrfix.plan_change(old, base, ['manuscripts'] + base[2:]) == keep
    )  # the page number taken out: never an OCR word
    assert (
        ocrfix.plan_change(old, base, ['89', 'new', 'manuscripts'] + base[2:]) == [['new', 'manuscripts']] + keep[1:]
    )  # added after it
    assert ocrfix.plan_change(old, base, ['90'] + base[1:]) is None  # the page number retyped: can't be placed
    assert (
        ocrfix.plan_change(old, base, base[:4] + ['德道經', 'Tao-ytlan']) is None
    )  # a word the OCR read as three, changed
    assert ocrfix.plan_change(old, None, ['manuscripts', 'at']) == ocrfix.plan(
        old, ['manuscripts', 'at']
    )  # no base: as before


def test_plan_change_maps_base_to_old_in_order_when_words_repeat():
    """review 12 F13: repeated words beside an artifact (running head / page number) map in order as a subsequence, so a
    change after the artifact never lands on an earlier OCR word."""
    got1 = ocrfix.plan_change(['and', 'and', 'and'], ['and', 'HEAD', 'and', 'and'], ['and', 'HEAD', 'andx', 'and'])
    assert got1 is not None and got1[0] == ['and'] and [w for s in got1 for w in s] == ['and', 'andx', 'and'], got1
    got2 = ocrfix.plan_change(['德', '德', '德'], ['德', 'HEAD', '德', '德'], ['德', 'HEAD', '德x'])
    assert got2 is not None and got2[0] == ['德'] and [w for s in got2 for w in s] == ['德', '德x'], got2
    assert ocrfix.plan_change(['a', 'x'], ['a', 'b'], ['a', 'c']) is None  # old not a subsequence of base: defer
    # fixed-seed fuzz (review 12 plan_change_fuzz.py): every plan writes new minus untouched artifacts, in order
    rnd = random.Random(12)
    vocab = ['the', 'a', 'of', 'Tang', 'chüan', 'kingdom', 'Hawaiʻi', 'and', '德', '經']
    for _ in range(5000):
        old = [rnd.choice(vocab) for _ in range(rnd.randint(1, 12))]
        base = list(old)
        for _ in range(rnd.randint(0, 2)):
            base.insert(rnd.randint(0, len(base)), rnd.choice(['89', 'HEAD']))
        arts = {i for i, w in enumerate(base) if w in ('89', 'HEAD')}
        new = []
        for i, w in enumerate(base):
            r = rnd.random()
            if i in arts or r < 0.7:
                new.append(w)
            elif r < 0.8:
                new.append(w + 'x')
            elif r < 0.87:
                pass
            elif r < 0.94:
                new += [w, 'add']
            else:
                new.append(rnd.choice(['89', 'HEAD']) + 'z')
        out = ocrfix.plan_change(old, base, new)
        if out is None:
            continue
        assert len(out) == len(old) and [x for s in out for x in s] == [w for w in new if w not in ('89', 'HEAD')], (
            old,
            base,
            new,
            out,
        )


def page_number_layer(path):
    """The synthetic layer with a page number ("89") as its first line, in a P of its own (a work order can make it an
    artifact, as on Sample T27's PDF 102)."""
    cjk_layer(path, lines=[['89']] + LINES)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        doc = pdf.Root.StructTreeRoot.K[0]
        body = doc.K[0]
        pg = pdf.pages[0].obj
        num = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg, K=pikepdf.Array([body.K[0]])
            )
        )
        body.K = pikepdf.Array(list(body.K)[1:])
        doc.K = pikepdf.Array([num, body])
        nums = pdf.Root.StructTreeRoot.ParentTree.Nums
        arr = nums[1]
        arr[0] = num
        pdf.save(path)
    with pikepdf.open(path) as pdf:  # its number as saved
        num = pdf.Root.StructTreeRoot.K[0].K[0]
        return f'{num.objgen[0]} {num.objgen[1]}'


def test_a_page_number_made_an_artifact_before_the_correction_is_not_added_to_the_text(tmp_path):
    """#215 on Sample T27: apply.py makes the page number an artifact before the corrections are written, so the editor's
    base ("89 The qnick …") has a word apply.py's OCR words lack. Only the person's changes are written: the page number
    goes into no word, and verify finds only the two rewrites."""
    obj = page_number_layer(str(tmp_path / 'src.pdf'))
    t = O.Text(str(tmp_path / 'src.pdf'))
    base = t.flow(1)
    t.close()
    assert base.split('\n')[0] == '89'
    src, out, log, v = corrected(
        tmp_path,
        text=base.replace('qnick', 'quick').replace('jumpd', 'jumped'),
        base=base,
        wo={'artifacts': {'elements': [{'obj': obj}]}},
    )
    (r,) = log['ocr_corrections']['pages']
    assert not log['rejected'] and any('rtifact' in k for k in log['applied']), (
        log['rejected'],
        log['applied'],
    )  # 89 is an artifact
    assert r['attached'] and r['changes'] == [['qnick', 'quick'], ['jumpd', 'jumped']], r
    assert log['ocr_text_rewritten'] == {'1': [['qnick ', 'quick '], ['jumpd ', 'jumped ']]}
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    # the page number retyped by the person: it is no OCR word here, so the page's correction is not attached
    _, out2, log2, _ = corrected(
        tmp_path,
        text=base.replace('89', '90').replace('qnick', 'quick'),
        base=base,
        wo={'artifacts': {'elements': [{'obj': obj}]}},
        name='retyped',
    )
    (r2,) = log2['ocr_corrections']['pages']
    assert (
        not r2['attached']
        and r2['reason'] == 'not_ocr_text'
        and 'a page number' in r2['why']
        and not log2.get('ocr_text_rewritten')
    )
    assert any(
        'not attached' in d['what']
        and d['pages'] == [1]
        and 'a page number' in d['why']
        and 'no tagged' not in d['why']
        for d in log2['deferred']
    )  # its own reason only


def test_gap_added_word_keeps_ocr_text_rewritten_at_aligned(tmp_path):
    """#215 review 03 L4: a gap-added word on an un-rewritten OCR word (put_added's else branch) appends its
    [stream, MCID] to ocr_text_rewritten_at so len(at) == len(pairs) holds for verify's per-run place check."""
    src, out, log, v = gap_run(tmp_path)
    pairs = log['ocr_text_rewritten']['1']
    at = log['ocr_text_rewritten_at']['1']
    assert pairs == [['fox ', 'fox jumped ']] and len(at) == len(pairs) == 1 and at[0][1] == 3
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []
    # page with both a rewritten word and a separate gap-added word
    cjk_layer(
        str(tmp_path / 'src.pdf'),
        lines=[['The', 'qnick', 'brown'], ['fox', 'jumpd', 'over', 'it']],
        spaced=True,
        missed={(1, 2)},
    )
    _, out2, log2, v2 = corrected(tmp_path, text='The quick brown\nfox jumpd over it', name='both')
    pairs2 = log2['ocr_text_rewritten']['1']
    at2 = log2['ocr_text_rewritten_at']['1']
    assert pairs2 == [['qnick ', 'quick '], ['jumpd ', 'jumpd over ']]
    assert len(at2) == len(pairs2) == 2 and [x[1] for x in at2] == [1, 4]
    assert v2['text_pages_changed'] == [] and v2['pixel_pages_differing'] == []
