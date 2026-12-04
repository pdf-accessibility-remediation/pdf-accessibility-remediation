"""test_ocr_corrections.py: a person's corrections of a page's OCR text (#210), typed beside the page image on the review
page and attached by apply.py as spoken text (/ActualText). Synthetic PDFs (test_cjk_page_readings.cjk_layer's
OCRmyPDF-shaped layer, here with Latin words) and synthetic run folders; no model, nothing sent.

    python -m pytest tests/test_ocr_corrections.py -q

What is tested: lib/ocrfix (the editor's text in drawing order, each OCR word's share of the corrected words, a stale
base); review/ocr.py's writer (saved, reloaded and shown with the reviewer and the date; replaced and removed with the
history kept; record.json's copy for a finished run; each refusal in the page's words, nothing written); apply.py (each
OCR word the person changed gets the person's words as /ActualText; verify.py finds no change to the page image, the
text, the fonts or the untagged text; next to the same run without the correction, the content differs only by those
spans and the tag tree and the log's other steps are the same; a stale correction is left out and deferred; the AI's
page reading of a corrected page is not attached); review.md's row and section; Ready to Ship waiting for a correction
the PDF does not carry; Review Again naming the intake to apply.py; the review page's routes (/ocr/text's flow,
/ocr-correction).
"""
import os, sys, json, random, subprocess, threading
import pytest
import pikepdf
HERE = os.path.dirname(os.path.abspath(__file__)); PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE); sys.path.insert(0, HERE)
from lib import ocrfix, glance as G  # noqa: E402
from review import core, ocr as O, sessions as S  # noqa: E402
from test_cjk_page_readings import cjk_layer, page_text  # noqa: E402
from test_ocr_verdict import intake, run_folder, free_port, call, ocr_data  # noqa: E402
from test_review_sessions import up  # noqa: E402

LINES = [['The', 'qnick', 'brown'], ['fox', 'jumpd', 'over'], ['the', 'lazy', 'dog.']]     # two words misread
BASE = 'The qnick brown\nfox jumpd over\nthe lazy dog.'                                       # the editor's text (flow)
FIXED = 'The quick brown\nfox jumped over\nthe lazy dog.'                                    # the person's

# ------------------------------------------------------------------ lib/ocrfix
def ch(t, x0, top, size=10, mcid=0, tag='P'):
    return {'text': t, 'x0': x0, 'x1': x0 + 5, 'top': top, 'bottom': top + size, 'size': size, 'mcid': mcid, 'tag': tag}

def word(w, x, top, **k): return [ch(c, x + 5 * i, top, **k) for i, c in enumerate(w)]

def test_the_editor_text_follows_the_drawing_order():
    """Two columns drawn one after the other stay apart (pdfplumber's extract_text would join their lines); a gap is a
    space; artifacts and untagged characters are left out; vertical text reads down its columns."""
    cols = word('ab', 10, 100) + word('cd', 10, 120) + word('ef', 300, 100) + word('gh', 300, 120)
    assert ocrfix.flow(cols) == 'ab\ncd\nef\ngh'
    line = word('The', 10, 100) + word('fox', 40, 100) + [ch('7', 60, 100, tag='Artifact'), dict(ch('x', 70, 100), mcid=None)]
    assert ocrfix.flow(line) == 'The fox'
    down = [ch(c, 300, 100 + 10 * i) for i, c in enumerate('あいう')] + [ch(c, 280, 100 + 10 * i) for i, c in enumerate('えおか')]
    assert ocrfix.flow(down) == 'あいう\nえおか'
    assert ocrfix.flow([]) == '' and ocrfix.flow([ch('9', 1, 1, tag='Artifact')]) == ''

def test_each_corrected_word_goes_to_one_ocr_word_in_order():
    P = ocrfix.plan
    assert P('a b c d'.split(), 'a x c d e'.split()) == [['a'], ['x'], ['c'], ['d', 'e']]     # replaced; added at the end
    assert P('a b c'.split(), 'z a b c'.split()) == [['z', 'a'], ['b'], ['c']]               # added at the start
    assert P('a b c'.split(), 'a c'.split()) == [['a'], [], ['c']]                           # taken out
    assert P('to get her'.split(), ['together']) == [['together'], [], []]                   # one word read as three
    assert P(['inthe'], ['in', 'the']) == [['in', 'the']] and P([], ['a']) == []
    rnd = random.Random(210)
    for _ in range(500):                                  # every new word once, in order, whatever the two texts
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
def ij(R): return os.path.join(R, '_intake', 'intake.json')

def test_a_correction_is_saved_reloaded_and_shown_with_who_and_when(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    c, rec = O.record_correction(R, {'page': 1, 'text': FIXED.replace('\n', '  \n') + '\n\n', 'reviewer': 'Kim'}, BASE, via='page',
                                 session='002', date='2026-12-03')
    assert rec is None and c['text'] == FIXED and c['base'] == BASE and c['text_sha256'] == ocrfix.sha(FIXED)
    assert (c['reviewer'], c['date'], c['via'], c['session']) == ('Kim', '2026-12-03', 'page', '002') and c['recorded']
    it = core.load(ij(R))
    assert O.corrections(it) == [c] and it['review']['ocr_text_approved'] is None             # not a verdict
    sec = O.section(R)
    assert sec['corrections'] == [{'page': 1, 'text': FIXED, 'reviewer': 'Kim', 'date': '2026-12-03', 'session': '002',
                                   'attached': False, 'left_out': False, 'ai_reading': False}]
    assert sec['limits']['text'] == O.TEXT_MAX
    left = [n for d in (R, os.path.join(R, '_intake')) for n in os.listdir(d) if n.endswith('.tmp')]
    assert not left and not os.path.exists(os.path.join(R, 'reviews'))

def test_a_correction_replaced_then_removed_keeps_each_in_the_history(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    O.record_correction(R, {'page': 1, 'text': FIXED, 'reviewer': 'Kim'}, BASE, via='page', date='2026-12-01')
    O.record_correction(R, {'page': 1, 'text': FIXED.replace('lazy', 'sleepy'), 'reviewer': 'Lee'}, BASE, via='page', date='2026-12-02')
    it = core.load(ij(R))
    (cur,), hist = O.corrections(it), it['review']['ocr_corrections_history']
    assert cur['reviewer'] == 'Lee' and 'sleepy' in cur['text'] and [h['reviewer'] for h in hist] == ['Kim'] and hist[0]['replaced']
    gone, _ = O.record_correction(R, {'page': 1, 'remove': True, 'reviewer': 'Pat'}, None, via='page', session='003')
    it = core.load(ij(R))
    assert O.corrections(it) == [] and 'ocr_corrections' not in it['review']
    assert [h.get('removed_by') for h in it['review']['ocr_corrections_history']] == [None, 'Pat']
    assert gone['reviewer'] == 'Lee' and gone['removed_in'] == '003' and gone['removed']
    with pytest.raises(ValueError) as e: O.record_correction(R, {'page': 1, 'remove': True, 'reviewer': 'Pat'}, None, via='page')
    assert e.value.page == 'PDF 1 has no correction to remove. Reload the page.'

@pytest.mark.parametrize('fields, base, words', [
    ({'page': 2, 'text': FIXED, 'reviewer': 'Kim'}, BASE, 'That page has no OCR text to correct here.'),           # not in the section
    ({'page': True, 'text': FIXED, 'reviewer': 'Kim'}, BASE, 'That page has no OCR text to correct here.'),
    ({'page': 1, 'text': FIXED, 'reviewer': ' '}, BASE, 'Enter your name as the reviewer first.'),
    ({'page': 1, 'text': FIXED, 'reviewer': 'K | L'}, BASE, 'can\'t contain the character "|"'),
    ({'page': 1, 'text': ' \n ', 'reviewer': 'Kim'}, BASE, 'The corrected text is empty.'),
    ({'page': 1, 'text': 'x' * (O.TEXT_MAX + 1), 'reviewer': 'Kim'}, BASE, f'at most {O.TEXT_MAX:,}'),
    ({'page': 1, 'text': 'The  qnick brown fox\njumpd over the lazy dog.', 'reviewer': 'Kim'}, BASE, 'This is the text as OCR read it.'),
    ({'page': 1, 'text': FIXED, 'reviewer': 'Kim'}, '', 'has no OCR text a correction can be attached to'),
])
def test_corrections_are_refused_in_plain_words_and_nothing_is_written(tmp_path, fields, base, words):
    R = run_folder(tmp_path, pdf=False); before = open(ij(R), encoding='utf-8').read()
    with pytest.raises(ValueError) as e: O.record_correction(R, fields, base, via='page')
    assert words in e.value.page
    assert open(ij(R), encoding='utf-8').read() == before

def test_a_finished_runs_record_carries_the_corrections(tmp_path):
    R = run_folder(tmp_path, pdf=False)
    core.save(os.path.join(R, 'record.json'), {'document': {'file': 'book.pdf', 'pages': 3}, 'intake': {}})
    O.record_correction(R, {'page': 1, 'text': FIXED, 'reviewer': 'Kim'}, BASE, via='review_ocr.py', date='2026-12-03')
    O.record_correction(R, {'page': 1, 'text': FIXED + ' The end.', 'reviewer': 'Kim'}, BASE, via='review_ocr.py', date='2026-12-03')
    rec = core.load(os.path.join(R, 'record.json'))
    assert [c['text'] for c in O.corrections(rec['intake'])] == [FIXED + ' The end.']
    assert [c['text'] for c in rec['intake']['review']['ocr_corrections_history']] == [FIXED]
    assert not os.path.exists(os.path.join(R, 'reviews'))                         # no reviews/ made for nothing
    assert S.ocr_corrections_at(core.load(ij(R))) == {'ocr_corrections': [{'page': 1, 'reviewer': 'Kim', 'date': '2026-12-03',
                                                                          'text_sha256': ocrfix.sha(FIXED + ' The end.')}]}
    assert S.ocr_corrections_at(intake()) == {}

# ------------------------------------------------------------------ Ready to Ship
def test_ready_to_ship_waits_for_a_correction_the_pdf_does_not_carry():
    v = {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'checked against the scan', 'date': '2026-12-01'}
    fix = {'page': 1, 'text': FIXED, 'text_sha256': ocrfix.sha(FIXED), 'reviewer': 'Kim', 'date': '2026-12-03'}
    def ocr_line(carried):
        rec = {'intake': {'ocr': {'pages_with_ocr_text': [1]}, 'review': {'ocr_text_approved': v, 'ocr_corrections': [fix]}},
               'apply': {'ocr_corrections': {'pages': carried}}, 'verify': {}, 'sections': []}
        return next(s for s in G.glance(rec, None, {}, [], sections=[])['ship'] if 'OCR' in s['what'])
    s = ocr_line([])
    assert s['ok'] is False and 'corrections of the OCR text not in this PDF yet: ' in s['text'] and 'finish a review of this book' in s['text']
    assert ocr_line([{'page': 1, 'attached': True, 'text_sha256': fix['text_sha256']}])['ok'] is True
    assert ocr_line([{'page': 1, 'attached': True, 'text_sha256': ocrfix.sha('an older correction')}])['ok'] is False   # changed since
    s = ocr_line([{'page': 1, 'attached': False, 'text_sha256': fix['text_sha256']}])                             # left out (stale):
    assert s['ok'] is False and 'could not be attached: ' in s['text'] and 'not in this PDF yet' not in s['text']   # corrected again,
    assert 'correct it again' in s['text']                                                                       # not finished again
    base = {'base_sha256': ocrfix.sha(BASE)}                                     # the correction saved again over the changed page:
    fix['base'] = 'The qnick brown fox, read again'                              # waiting for the next apply
    assert 'not in this PDF yet' in ocr_line([{'page': 1, 'attached': False, 'text_sha256': fix['text_sha256'], **base}])['text']
    fix['base'] = BASE
    assert 'could not be attached' in ocr_line([{'page': 1, 'attached': False, 'text_sha256': fix['text_sha256'], **base}])['text']

# ------------------------------------------------------------------ apply.py: attached as spoken text, nothing else changed
def run(script, *args, **env):
    r = subprocess.run([sys.executable, os.path.join(PIPE, script), *map(str, args)], cwd=PIPE, capture_output=True, text=True,
                       env=dict(os.environ, VERAPDF='off', **env))
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return r

def corrected(tmp_path, text=FIXED, base=None, wo=None, attach=True, name='out'):
    """The synthetic page through apply.py (with APPLY_OCR_CORRECTIONS naming an intake.json that holds the correction,
    or set empty) and verify.py; base: the editor's text, by default as the review server reads it (Text.flow)."""
    src = str(tmp_path / 'src.pdf')
    if not os.path.exists(src): cjk_layer(src, lines=LINES)
    if base is None:
        t = O.Text(src); base = t.flow(1); t.close()
    j = tmp_path / 'intake.json'
    j.write_text(json.dumps({'review': {'ocr_corrections': [{'page': 1, 'text': text, 'base': base, 'reviewer': 'Kim', 'date': '2026-12-03',
                                                             'text_sha256': ocrfix.sha(text)}]}}))
    w = tmp_path / f'{name}.wo.json'; w.write_text(json.dumps(wo or {}))
    out = str(tmp_path / f'{name}.pdf')
    run('apply.py', src, w, out, APPLY_OCR_CORRECTIONS=str(j) if attach else '')
    run('verify.py', src, out)
    return src, out, json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))

def form_ops(path):
    with pikepdf.open(path) as p:
        xo = next(x for x in p.pages[0].Resources.XObject.values() if x.get('/Subtype') == '/Form')
        return [(str(i.operator), [repr(o) for o in i.operands]) for i in pikepdf.parse_content_stream(xo)], \
               [str(i.operands[1].ActualText) for i in pikepdf.parse_content_stream(xo) if str(i.operator) == 'BDC' and '/ActualText' in i.operands[1]]

def without_spans(ops):
    """The content with each /Span <</ActualText …>> BDC and its EMC taken out."""
    out, stack = [], []
    for op, args in ops:
        if op in ('BDC', 'BMC'):
            span = op == 'BDC' and '/ActualText' in args[1]; stack.append(span)
            if span: continue
        if op == 'EMC' and stack.pop(): continue
        out.append((op, args))
    return out

def tree(path):
    """The tag tree as a screen reader meets it: each element's role, its children (MCIDs and elements) and its attributes."""
    with pikepdf.open(path) as p:
        def walk(e):
            if isinstance(e, pikepdf.Array): return [walk(k) for k in e]
            if isinstance(e, pikepdf.Dictionary) and '/S' in e:
                return [str(e.S), {k: str(e[k]) for k in ('/Alt', '/ActualText', '/Lang', '/T') if k in e}, walk(e.get('/K', pikepdf.Array()))]
            if isinstance(e, pikepdf.Dictionary) and '/MCID' in e: return int(e.MCID)
            return int(e) if isinstance(e, int) else repr(e)
        return walk(p.Root.StructTreeRoot.K), str(p.Root.get('/Lang'))

def test_the_corrected_words_are_attached_as_spoken_text_and_nothing_else_changes(tmp_path):
    src, out, log, v = corrected(tmp_path)
    r, = log['ocr_corrections']['pages']
    assert r['attached'] and (r['page'], r['reviewer'], r['date'], r['text_sha256']) == (1, 'Kim', '2026-12-03', ocrfix.sha(FIXED))
    assert r['base_sha256'] == ocrfix.sha(BASE)
    assert r['changed'] == 2 and r['spans'] == r['operators'] == 2 and r['changes'] == [['qnick', 'quick'], ['jumpd', 'jumped']]
    ops, acts = form_ops(out)
    assert acts == ['quick ', 'jumped ']                                           # each word with its own space
    t = page_text(out)
    assert 'quick' in t and 'jumped' in t and 'qnick' not in t                     # what a screen reader is given
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []      # the page image and the OCR text: unchanged
    assert v['untagged_chars'] == 0 and v['actual_text_spans'] == {'original': 0, 'result': 2}
    assert not any(v['fonts'][k] for k in v['fonts'])                             # no font problems
    # next to the same apply without the correction: only the spans differ; the tag tree and the other steps are the same
    _, plain, log0, v0 = corrected(tmp_path, attach=False, name='plain')
    assert 'ocr_corrections' not in log0 and form_ops(plain)[1] == []
    assert without_spans(ops) == form_ops(plain)[0]
    assert tree(out) == tree(plain) == tree(src)
    assert log['ocr_text_rewritten'] == {}                                         # spans only: no OCR text rewritten in place
    skip = {'ocr_corrections', 'ocr_text_rewritten', 'applied', 'environment', 'paths'}
    assert {k: x for k, x in log.items() if k not in skip} == {k: x for k, x in log0.items() if k not in skip}
    assert {k: n for k, n in log['applied'].items() if 'corrected by a person' not in k} == log0['applied']
    assert log['applied']['OCR text corrected by a person: attached as spoken text'] == 2

def test_a_correction_made_from_other_ocr_text_is_left_out_and_deferred(tmp_path):
    src, out, log, v = corrected(tmp_path, base='A different page of the book altogether, read again by someone')
    r, = log['ocr_corrections']['pages']
    assert r['attached'] is False and 'not the text the correction was made from' in r['why']
    assert any('not attached' in d['what'] and d['pages'] == [1] for d in log['deferred'])
    assert form_ops(out)[1] == [] and page_text(out) == page_text(src)

def test_the_ais_page_reading_is_not_attached_on_a_page_a_person_corrected(tmp_path):
    wo = {'page_readings': [{'page': 1, 'text': 'The qnick brown fox jumpd over the lazy dog.'}]}
    _, out, log, _ = corrected(tmp_path, wo=wo)
    assert log['page_readings'] == [] and log['ocr_corrections']['page_readings_not_attached'] == [1]
    assert form_ops(out)[1] == ['quick ', 'jumped ']

def test_review_md_names_the_pages_who_corrected_them_and_what_changed(tmp_path):
    R, A = tmp_path / 'run', tmp_path / 'audit'; R.mkdir(); A.mkdir()
    src = cjk_layer(str(tmp_path / 'src.pdf'), lines=LINES)
    j = tmp_path / 'intake.json'
    j.write_text(json.dumps({'review': {'ocr_corrections': [{'page': 1, 'text': FIXED.replace('lazy', 'la|zy'), 'base': BASE, 'reviewer': 'Kim',
                                                             'date': '2026-12-03'}]}}))
    (R / 'workorder.json').write_text(json.dumps({'source': {'file': 'src.pdf'}}))   # report.py wants a work order; this one changes nothing
    run('apply.py', src, R / 'workorder.json', R / 'book.pdf', APPLY_OCR_CORRECTIONS=str(j))
    run('verify.py', src, R / 'book.pdf')
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert '| OCR text corrected by a person | OK | 1 page corrected beside the page image and attached as spoken text, 3 OCR text pieces' in md
    assert '### 1. OCR Text Corrected by a Person (1 page)' in md and '| PDF 1 | Kim on December 3, 2026 | 3 | ' in md
    assert 'qnick → quick' in md and 'lazy → la/zy' in md                         # a "|" typed in a word can't end the table cell
    assert json.load(open(R / 'record.json'))['apply']['ocr_corrections']['pages'][0]['attached'] is True

# ------------------------------------------------------------------ Review Again: the intake goes to apply.py
def test_review_again_names_the_intake_to_apply_when_it_has_corrections(tmp_path, monkeypatch):
    R = str(tmp_path / 'run'); p = S.P(R); os.makedirs(p['sessions']); os.makedirs(os.path.join(R, '_intake'))
    core.save(os.path.join(R, 'record.json'), {'document': {'output': 'b_remediated.pdf'}})
    core.save(ij(R), {'review': {'ocr_corrections': [{'page': 2, 'text': FIXED, 'reviewer': 'Kim', 'date': '2026-12-03'}]}})
    core.save(os.path.join(p['sessions'], '003.workorder.json'), {'source': {'sha256': 'abc'}}); core.save(p['ai'], {})
    monkeypatch.setattr(S, 'check_basis', lambda R, rec, pdf: ({'input': {'sha256': 'abc'}}, 'in.pdf', {}))
    monkeypatch.setattr(S, 'fulltext_for', lambda *a: None)
    seen = {}
    def fake_run(args, say, what, quiet=False, env=None):
        seen['env'] = env; raise S.Refused('stop here')
    monkeypatch.setattr(S, '_run', fake_run)
    with pytest.raises(S.Refused, match='stop here'): S.reapply(R, {'id': '003', 'review': {}}, say=lambda *a: None)
    assert seen['env'] == {'APPLY_CJK_CHECKED': '', 'APPLY_OCR_CORRECTIONS': ij(R)}

# ------------------------------------------------------------------ the review page's routes
def test_the_page_reads_the_text_in_drawing_order_and_saves_and_removes_a_correction(tmp_path):
    from review import server
    R = run_folder(tmp_path, it=intake(pages=1), pdf=False)
    cjk_layer(os.path.join(R, '_intake', 'intake.pdf'), lines=LINES)
    port = free_port(); out = {}
    img = tmp_path / 'img'; img.mkdir()
    t = threading.Thread(target=lambda: out.update(v=server.serve(str(img), '2026-12-03', port, open_browser=False, run_dir=R,
                                                                   lock_held=True, data=dict(ocr_data(R), pages=1))), daemon=True)
    t.start(); up(port)
    try:
        st, b = call(port, '/ocr/text/1.json')
        assert st == 200 and json.loads(b)['flow'] == BASE
        st, b = call(port, '/ocr-correction', {'page': 1, 'text': BASE.replace('\n', ' '), 'reviewer': 'Kim'})
        assert st == 400 and json.loads(b)['error'].startswith('This is the text as OCR read it.')
        for page in (2, '1', None, True):
            st, b = call(port, '/ocr-correction', {'page': page, 'text': FIXED, 'reviewer': 'Kim'})
            assert st == 400 and 'no OCR text to correct here' in json.loads(b)['error'], page
        st, b = call(port, '/ocr-correction', {'page': 1, 'text': FIXED, 'reviewer': ''})
        assert st == 400 and json.loads(b)['error'] == 'Enter your name as the reviewer first.'
        st, b = call(port, '/ocr-correction', {'page': 1, 'text': FIXED, 'reviewer': 'Kim', 'base': 'ignored'})
        got = json.loads(b)
        assert st == 200 and got['recorded']['page'] == 1 and got['recorded']['reviewer'] == 'Kim' and got['removed'] is False
        c, = got['ocr']['corrections']
        assert c['text'] == FIXED and c['attached'] is False and 'session' not in got['recorded']
        assert O.corrections(core.load(ij(R)))[0]['base'] == BASE                     # read by the server, never sent by the page
        st, b = call(port, '/ocr-correction', {'page': 1, 'remove': True, 'reviewer': 'Kim'})
        assert st == 200 and json.loads(b)['removed'] is True and json.loads(b)['ocr']['corrections'] == []
    finally:
        call(port, '/close', {}); t.join(5)
    assert not t.is_alive()
