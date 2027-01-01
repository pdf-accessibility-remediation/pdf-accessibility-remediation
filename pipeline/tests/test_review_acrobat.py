"""#143 (Review page: open the PDF in Acrobat at a word form, with tag boxes on all word forms): lib/langboxes.py (the boxes,
the check, the copy), review/acrobat.py (where copies live, how one opens) and the review server's /boxes, /acrobat and
/review-copy/. Made-up pages, no book content; Acrobat is never started (stand-ins replace every command).

    python -m pytest tests/test_review_acrobat.py -q
"""

import os, sys, json, time, hashlib, threading, subprocess, urllib.request
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402
from ports import serving  # noqa: E402
from lib import langboxes as LB  # noqa: E402
from review import acrobat as AC, core, server  # noqa: E402

K = 'marks|Kokinshu'


def book(tmp_path, name='in.pdf', runs=None, doc_lang='en-US'):
    return langpdf.build(
        str(tmp_path / name),
        runs or [{'text': 'Hello there'}, {'text': 'Kokinshu'}, {'text': 'Other'}],
        doc_lang=doc_lang,
    )


def edit(src, out, fn):
    with pikepdf.open(src) as pdf:
        fn(pdf)
        pdf.save(out)
    return out


def elem_of(pdf, m):
    arr = pdf.Root.StructTreeRoot.ParentTree.Nums[1]
    return arr[m]


def tag(pdf, m, lang, S='Span'):
    e = elem_of(pdf, m)
    e.S = pikepdf.Name('/' + S)
    e.Lang = pikepdf.String(lang)


def places(m=1, last=7, lang='ja-Latn'):
    return {K: {'form': 'Kokinshu', 'lang': lang, 'rows': [(1, [(m, 0, last)])]}}


def rects(res, page=1):
    return [r for b in res['pages'].get(page, []) for r in b['rects']]


# ------------------------------------------------------------------ the boxes
def test_box_is_the_same_in_user_space_at_every_rotation_and_cropbox(tmp_path):
    src = book(tmp_path)
    base = None
    for rot, crop in ((0, None), (90, None), (180, None), (270, None), (0, [20, 30, 590, 780])):

        def f(pdf, rot=rot, crop=crop):
            tag(pdf, 1, 'ja-Latn')
            if rot:
                pdf.pages[0].obj.Rotate = rot
            if crop:
                pdf.pages[0].obj.CropBox = crop

        t = edit(src, str(tmp_path / f't{rot}{crop is not None}.pdf'), f)
        rs = rects(LB.from_tags(t, src, places()))
        assert len(rs) == 1, (rot, rs)
        if base is None:
            base = rs[0]
            assert base[0] < 100 < base[2] or base[0] >= 72 - 2
        assert all(abs(a - b) < 0.5 for a, b in zip(rs[0], base)), (rot, crop, rs[0], base)
    assert 72 - LB.PAD - 0.1 <= base[0] <= 72 and 690 < base[1] < base[3] < 760  # around the second run, x 72, y 700


def test_offset_mediabox_gets_no_boxes(tmp_path):
    src = book(tmp_path)
    t = edit(
        src,
        str(tmp_path / 't.pdf'),
        lambda p: (tag(p, 1, 'ja-Latn'), p.pages[0].obj.__setitem__('/MediaBox', [10, 10, 622, 802])),
    )
    res = LB.from_tags(t, src, places())
    assert res['pages'] == {} and res['skipped_pages'] == [1]


def test_a_tag_on_the_wrong_word_is_boxed_there_and_flagged(tmp_path):
    src = book(tmp_path)
    t = edit(src, str(tmp_path / 't.pdf'), lambda p: tag(p, 2, 'ja-Latn'))
    res = LB.from_tags(t, src, places())
    ((b,),) = res['pages'].values()
    assert b['form'] is None and b['rects'][0][1] < 680  # the box sits on "Other" (the third line)
    assert res['flags'][K] == {'lang': 'ja-Latn', 'pages': [1], 'count': 1}
    ok = LB.from_tags(edit(src, str(tmp_path / 'ok.pdf'), lambda p: tag(p, 1, 'ja-Latn')), src, places())
    assert ok['flags'] == {} and ok['pages'][1][0]['form'] == K


def test_the_full_tag_and_the_innermost_language_decide(tmp_path):
    src = book(tmp_path)
    t = edit(src, str(tmp_path / 't.pdf'), lambda p: tag(p, 1, 'zh-Hant'))
    assert K in LB.from_tags(t, src, places(lang='zh-Hans'))['flags']  # a script change is flagged (M3)
    assert LB.from_tags(t, src, places(lang='ZH-hant'))['flags'] == {}  # case is not

    def nest(pdf):  # an English Span inside the Japanese one
        tag(pdf, 1, 'ja-Latn')
        e = elem_of(pdf, 1)
        inner = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name.Span,
                P=e,
                Pg=pdf.pages[0].obj,
                K=pikepdf.Array([1]),
                Lang=pikepdf.String('en'),
            )
        )
        e.K = pikepdf.Array([inner])
        pdf.Root.StructTreeRoot.ParentTree.Nums[1][1] = inner

    assert K in LB.from_tags(edit(src, str(tmp_path / 'n.pdf'), nest), src, places())['flags']
    marked = book(
        tmp_path, 'm.pdf', [{'text': 'Hello there'}, {'text': 'Kokinshu', 'lang': 'en-US'}, {'text': 'Other'}]
    )
    t2 = edit(marked, str(tmp_path / 't2.pdf'), lambda p: tag(p, 1, 'ja-Latn'))
    assert K in LB.from_tags(t2, marked, places())['flags']  # a /Lang in the run's marks overrides the tag


def test_a_regional_variant_of_the_book_language_gets_no_box(tmp_path):
    src = book(tmp_path)
    t = edit(src, str(tmp_path / 't.pdf'), lambda p: (tag(p, 0, 'en-GB'), tag(p, 1, 'ja-Latn')))
    res = LB.from_tags(t, src, {})
    assert [b['lang'] for b in res['pages'][1]] == ['ja-Latn']


def test_a_word_across_two_lines_gets_two_boxes(tmp_path):
    src = book(tmp_path)

    def two(pdf):
        tag(pdf, 1, 'ja-Latn')
        e1, e2 = elem_of(pdf, 1), elem_of(pdf, 2)
        e1.K = pikepdf.Array([1, 2])
        pdf.Root.StructTreeRoot.ParentTree.Nums[1][2] = e1
        pdf.Root.StructTreeRoot.K[0].K = pikepdf.Array(
            [k for k in pdf.Root.StructTreeRoot.K[0].K if k.objgen != e2.objgen]
        )

    res = LB.from_tags(edit(src, str(tmp_path / 't.pdf'), two), src, {})
    assert len(rects(res)) == 2


def test_text_drawn_inside_a_form(tmp_path):
    src = langpdf.build_in_form(
        str(tmp_path / 'f.pdf'),
        [[{'text': 'Hello ', 'lang': None}, {'text': 'Kokinshu', 'parent': 'P1', 'lang': None}]],
    )

    def f(pdf):
        e = next(
            o
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary)
            and str(o.get('/S')) == '/P'
            and any(isinstance(k, pikepdf.Dictionary) and k.get('/MCID') == 1 for k in o.K)
        )
        e.Lang = pikepdf.String('ja-Latn')

    t = edit(src, str(tmp_path / 't.pdf'), f)
    res = LB.from_tags(t, src, {K: {'form': 'Kokinshu', 'lang': 'ja-Latn', 'rows': [(1, [(1, 0, 7)])]}})
    assert len(rects(res)) == 1 and res['flags'] == {}


def test_publisher_and_fixed_rule_labels(tmp_path):
    """review 05 L4: "tagged by a fixed rule" only for kana and hangul; any other tag the input lacks gets no "tagged by"."""
    src = book(
        tmp_path, runs=[{'text': '한국어', 'font': 'F2'}, {'text': 'Kokinshu'}, {'text': 'Other'}, {'text': 'Aloha'}]
    )
    src = edit(src, str(tmp_path / 'pub.pdf'), lambda p: tag(p, 2, 'fr'))  # the publisher's own tag on "Other"
    t = edit(src, str(tmp_path / 't.pdf'), lambda p: (tag(p, 0, 'ko'), tag(p, 3, 'haw')))  # tags the input doesn't have
    kinds = sorted((b['lang'], b['kind']) for b in LB.from_tags(t, src, {})['pages'][1])
    assert kinds == [('fr', 'publisher'), ('haw', 'other'), ('ko', 'fixed')]


def test_dashed_boxes_from_the_places(tmp_path):
    src = book(tmp_path)
    res = LB.from_places(src, places())
    assert res['dashed'] and len(rects(res)) == 1 and res['pages'][1][0]['form'] == K


# ------------------------------------------------------------------ the copy
def test_the_copy_and_the_book_untouched(tmp_path):
    src = book(tmp_path)
    t = edit(src, str(tmp_path / 't.pdf'), lambda p: (tag(p, 1, 'ja-Latn'), tag(p, 2, 'fr')))
    before = LB.sha256(t)
    res = LB.from_tags(t, src, places())
    out = LB.write_copy(
        t, str(tmp_path / 'copy.pdf'), res, 1, form_key=K, comment=lambda b, p: f'Word form: x · PDF {p}'
    )
    assert LB.sha256(t) == before
    with pikepdf.open(out) as pdf:
        a = [x for x in pdf.pages[0].obj.Annots]
        assert len(a) == 2 and all(
            str(x.Subtype) == '/Square' and int(x.F) == 128 | 512 and '/AP' in x for x in a
        )  # no Print flag, locked
        amber = [x for x in a if [round(float(v), 3) for v in x.C] == [round(v, 3) for v in LB.AMBER]]
        assert len(amber) == 1 and float(amber[0].BS.W) == 2.5 and str(amber[0].Contents) == 'Word form: x · PDF 1'
        assert str(pdf.docinfo['/Title']).endswith('(Review Copy, Not for Release)') and '/ReviewCopy' in pdf.docinfo
        assert pdf.Root.OpenAction[0].objgen == pdf.pages[0].obj.objgen
    dashed = LB.write_copy(src, str(tmp_path / 'd.pdf'), LB.from_places(src, places()), 1)
    with pikepdf.open(dashed) as pdf:
        assert str(pdf.pages[0].obj.Annots[0].BS.S) == '/D'


# ------------------------------------------------------------------ review/acrobat.py, with stand-ins
class Fake:
    """subprocess.run's stand-in: answers by the command's first word; records every call."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, cmd, **kw):
        self.calls.append(list(cmd))
        out = self.answers.get(cmd[0])
        out = out(cmd) if callable(out) else out
        if out is None:
            return subprocess.CompletedProcess(cmd, 1, '', '')
        return subprocess.CompletedProcess(cmd, 0, out, '')


def test_mac_opens_acrobat_then_reader_by_bundle(monkeypatch):
    f = Fake({'open': lambda c: '' if c[2] == 'com.adobe.Reader' else None})
    monkeypatch.setattr(AC, 'RUN', f)
    assert AC.open_copy('/tmp/x (Review Copy, Not for Release) 1.pdf', 3, plat='mac') == 'acrobat'
    assert [c[:3] for c in f.calls] == [['open', '-b', 'com.adobe.Acrobat.Pro'], ['open', '-b', 'com.adobe.Reader']]
    monkeypatch.setattr(AC, 'RUN', Fake({}))
    assert AC.open_copy('/tmp/x.pdf', 3, plat='mac') is None


def test_wsl_finds_reader_in_the_32_bit_view_and_passes_the_page(monkeypatch, tmp_path):
    exe = tmp_path / 'AcroRd32.exe'
    exe.write_text('')

    def reg(c):
        return (
            '    (Default)    REG_SZ    C:\\Program Files (x86)\\Adobe\\AcroRd32.exe\n'
            if 'AcroRd32.exe' in c[2] and c[2].startswith('HKCU') and c[-1] == '/reg:32'
            else None
        )

    def wslpath(c):
        return str(exe) if c[1] == '-u' else 'C:\\Users\\k\\AppData\\Local\\Temp\\copy.pdf'

    f = Fake({'reg.exe': reg, 'wslpath': wslpath})
    started = []
    monkeypatch.setattr(AC, 'RUN', f)
    monkeypatch.setattr(AC, 'POPEN', lambda cmd, **kw: started.append(cmd))
    monkeypatch.setattr(AC.os.path, 'isdir', lambda p: True)
    assert AC.open_copy(str(tmp_path / 'copy.pdf'), 58, plat='wsl') == 'acrobat'
    assert started == [[str(exe), '/A', 'page=58', 'C:\\Users\\k\\AppData\\Local\\Temp\\copy.pdf']]
    assert any(c[-1] == '/reg:64' for c in f.calls) and any(c[2].startswith('HKLM') for c in f.calls)


def test_wsl_copies_go_to_a_windows_side_folder_and_go_away(monkeypatch, tmp_path):
    wtemp = tmp_path / 'wintemp'
    wtemp.mkdir()
    monkeypatch.setattr(AC, 'windows_temp', lambda: str(wtemp))
    dead = wtemp / (AC.PREFIX + 'old')
    dead.mkdir()
    p = subprocess.Popen([sys.executable, '-c', 'pass'])
    p.wait()
    (dead / 'pid').write_text(str(p.pid))
    c = AC.Copies(str(tmp_path / 'draft'), plat='wsl')
    d = c.folder()
    assert os.path.dirname(d) == str(wtemp) and os.path.isfile(os.path.join(d, 'pid')) and not dead.exists()  # swept
    for i in range(5):
        with open(c.new_path('book'), 'w') as f:
            f.write('x')
        time.sleep(0.01)
        c.prune()
    assert len([x for x in os.listdir(d) if x.endswith('.pdf')]) == AC.KEEP
    c.remove()
    assert not os.path.exists(d)


def test_stem_is_cleaned_and_short():
    assert AC.stem_of('a"b\r\n.pdf') == 'a_b' and len(AC.stem_of('x' * 300 + '.pdf')) == 80 and AC.stem_of('') == 'book'


# ------------------------------------------------------------------ the review server
@pytest.fixture
def R(tmp_path, monkeypatch):
    """A first review's run folder with one language word form ("Kokinshu", PDF 1)."""
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    src = book(tmp_path, 'book.pdf')
    R = tmp_path / 'run'
    R.mkdir()
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(R / '_audit')],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    f = {
        'key': K,
        'form': 'Kokinshu',
        'group': 'marks',
        'class': ['marks'],
        'lang': 'ja-Latn',
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': 1,
    }
    ai = {
        'schema': 'workorder/0.1',
        'source': {'sha256': sha},
        'language_parts': {'version': 3, 'forms': [f], 'parts': [[1, 1, 0, 7, 0]]},
    }
    core.save(str(R / 'workorder.ai.json'), ai)
    core.prepare(str(R), str(src))
    return R


def call(port, path, body=None, headers=None):
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    req = urllib.request.Request(
        f'http://127.0.0.1:{port}{path}', data=data, headers={'Content-Type': 'application/json', **(headers or {})}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def start(R, monkeypatch, plat):
    calls = Fake({'open': ''})
    monkeypatch.setattr(AC, 'RUN', calls)
    monkeypatch.setattr(AC, 'platform', lambda: plat)
    monkeypatch.setattr(AC, 'POPEN', lambda *a, **k: None)
    out = {}
    t = serving(lambda port: out.update(v=server.serve(str(R), '2026-11-24', port, open_browser=False)))
    port = t.port
    for _ in range(200):
        try:
            st, b, _ = call(port, '/boxes')
            if st == 200 and json.loads(b)['state'] == 'ready':
                break
        except OSError:
            pass
        time.sleep(0.1)
    return port, t, calls


def stop(port, t):
    call(
        port,
        '/finish',
        {
            'reviewer': 'Kim',
            'decisions': {},
            'additions': [],
            'accept_unreviewed': True,
            'gaps_ack': {'h1': 'later', 'figures_without_alt': 'later', 'no_title': 'later', 'title_kept': 'later'},
        },
    )
    t.join(15)


def test_the_server_checks_and_opens_a_copy(R, monkeypatch):
    port, t, calls = start(R, monkeypatch, 'mac')
    try:
        b = json.loads(call(port, '/boxes')[1])
        assert b['state'] == 'ready' and b['source'] == 'input'
        for bad in (
            {'page': True},
            {'page': 1.0},
            {'page': 0},
            {'page': 99},
            {'page': 1, 'form': 'nope'},
            {'page': 1, 'form': 3},
        ):
            assert call(port, '/acrobat', bad)[0] == 400, bad
        assert call(port, '/acrobat', {'page': 1, 'form': K}, headers={'Origin': 'http://evil.example'})[0] == 403
        st, body, _ = call(port, '/acrobat', {'page': 1, 'form': K})
        assert st == 200 and json.loads(body)['opened'] == 'acrobat'
        (cmd,) = [c for c in calls.calls if c[0] == 'open']
        assert cmd[:3] == ['open', '-b', 'com.adobe.Acrobat.Pro'] and cmd[3].endswith(
            '(Review Copy, Not for Release) 1.pdf'
        )
        assert 'Kokinshu' not in ' '.join(cmd)  # nothing from the PDF's text on a command line
        with pikepdf.open(cmd[3]) as pdf:
            assert 'Word form: Kokinshu · Language: Japanese' in str(pdf.pages[0].obj.Annots[0].Contents)
        assert call(port, '/acrobat', {'show_all': True})[0] == 200
        assert call(port, '/acrobat', b'{"page": 1}', headers={'Content-Length': '-1'})[0] == 400  # review 03 L3
        assert not any('copies' in x for x in os.listdir(R))  # nothing in the run folder
        copies_dir = os.path.dirname(cmd[3])
    finally:
        stop(port, t)
    assert not os.path.exists(copies_dir)  # removed with the server's draft folder


def test_without_acrobat_the_browser_gets_the_copy_inline(R, monkeypatch):
    port, t, _ = start(R, monkeypatch, 'other')
    try:
        st, body, _ = call(port, '/acrobat', {'page': 1, 'form': K})
        b = json.loads(body)
        assert st == 200 and b['opened'] == 'browser' and b['url'].endswith('#page=1')
        st, pdf, hd = call(port, b['url'].split('#')[0])
        assert st == 200 and pdf.startswith(b'%PDF') and hd['Content-Disposition'].startswith('inline')
        assert call(port, '/review-copy/not-a-token.pdf')[0] == 404
    finally:
        stop(port, t)


def test_a_click_while_the_boxes_are_prepared_is_answered_preparing(R, monkeypatch):
    """review 03 M6: "Show all" says "Preparing the boxes…" and asks again while the whole book's boxes are worked out;
    nothing is written meanwhile. Round 14 (review 13 M1): a page link doesn't wait: it boxes its own pages at once."""
    go, real = threading.Event(), server.BX.apart
    monkeypatch.setattr(server.BX, 'apart', lambda *a: (go.wait(20), real(*a))[1])  # the whole book waits
    monkeypatch.setattr(AC, 'RUN', Fake({'open': ''}))
    monkeypatch.setattr(AC, 'platform', lambda: 'mac')
    t = serving(lambda port: server.serve(str(R), '2026-11-24', port, open_browser=False))
    port = t.port
    try:
        for _ in range(100):
            try:
                if call(port, '/boxes')[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)
        assert json.loads(call(port, '/boxes')[1])['state'] == 'preparing'
        st, b, _ = call(port, '/acrobat', {'show_all': True})
        assert st == 409 and json.loads(b)['preparing']
        assert call(port, '/acrobat', {'page': 1, 'form': K})[0] == 200  # a page link: its own pages, at once
        go.set()
        for _ in range(100):
            if json.loads(call(port, '/boxes')[1])['state'] == 'ready':
                break
            time.sleep(0.1)
        assert call(port, '/acrobat', {'page': 1, 'form': K})[0] == 200
    finally:
        go.set()
        stop(port, t)


def test_a_copy_is_made_only_from_the_file_its_boxes_came_from(R, monkeypatch):
    """review 03 M6: the PDF changed after its boxes were worked out (a draft rebuilt in place): no copy from the old boxes.
    "Show all" is told the boxes are being prepared again, and a later click gets a copy of the new file; a page link
    (round 14) boxes its pages from the new file at once."""
    port, t, calls = start(R, monkeypatch, 'mac')
    try:
        pdf = core.load(str(R / 'review_items.json'))['pdf']
        with open(pdf, 'ab') as f:
            f.write(b'\n%changed\n')  # a new file at the same path
        st, b, _ = call(port, '/acrobat', {'show_all': True})
        assert st == 409 and json.loads(b)['preparing'] and not [c for c in calls.calls if c[0] == 'open']
        assert (
            call(port, '/acrobat', {'page': 1, 'form': K})[0] == 200
        )  # boxes from the new file (its sha256 keys them)
        for _ in range(100):
            if json.loads(call(port, '/boxes')[1])['state'] == 'ready':
                break
            time.sleep(0.1)
        assert call(port, '/acrobat', {'show_all': True})[0] == 200
    finally:
        stop(port, t)


def test_review_again_takes_the_boxes_from_the_current_result(R, tmp_path, monkeypatch):
    """ "Review again": the server runs on reviews/ with the run folder beside it; the boxes come from the run's current
    result (record.json's document.output), flagged against the record's own language parts, and the copy is made
    from that result, whose sha256 doesn't change."""
    run_dir = tmp_path / 'runfolder'
    run_dir.mkdir()
    src = core.load(str(R / 'review_items.json'))['pdf']
    result = edit(
        src, str(run_dir / 'book_remediated.pdf'), lambda p: tag(p, 2, 'ja-Latn')
    )  # the tag on the wrong word
    ai = core.load(str(R / 'workorder.ai.json'))
    core.save(str(run_dir / 'record.json'), {'document': {'output': 'book_remediated.pdf'}, 'workorder': ai})
    sha = LB.sha256(result)
    calls = Fake({'open': ''})
    monkeypatch.setattr(AC, 'RUN', calls)
    monkeypatch.setattr(AC, 'platform', lambda: 'mac')
    t = serving(lambda port: server.serve(str(R), '2026-11-24', port, open_browser=False, run_dir=str(run_dir)))
    port = t.port
    try:
        for _ in range(200):
            try:
                b = json.loads(call(port, '/boxes')[1])
                if b['state'] == 'ready':
                    break
            except OSError:
                pass
            time.sleep(0.1)
        assert b['source'] == 'result' and b['flags'] == {K: {'lang': 'ja-Latn', 'pages': [1], 'count': 1}}
        assert call(port, '/acrobat', {'page': 1, 'form': K})[0] == 200
        (cmd,) = [c for c in calls.calls if c[0] == 'open']
        with pikepdf.open(cmd[3]) as pdf:
            assert len(pdf.pages[0].obj.Annots) == 1 and '/ReviewCopy' in pdf.docinfo
        assert LB.sha256(result) == sha and sorted(os.listdir(run_dir)) == ['book_remediated.pdf', 'record.json']
    finally:
        stop(port, t)


def test_l5_empty_title_and_the_sweep_edges(tmp_path, monkeypatch):
    src = edit(book(tmp_path), str(tmp_path / 'notitle.pdf'), lambda p: p.docinfo.__setitem__('/Title', ''))
    out = LB.write_copy(src, str(tmp_path / 'c.pdf'), LB.from_places(src, places()), 1, stem='My Book')
    with pikepdf.open(out) as pdf:
        assert str(pdf.docinfo['/Title']) == 'My Book (Review Copy, Not for Release)'
    base = tmp_path / 'wt'
    base.mkdir()
    odd = base / (AC.PREFIX + 'odd')
    odd.mkdir()
    (odd / 'pid').write_text('not a number')
    AC.sweep(str(base))
    assert odd.exists()  # a pid that can't be read is left alone
    monkeypatch.setattr(AC, 'windows_temp', lambda: str(base))
    c = AC.Copies(str(tmp_path / 'd'), plat='wsl')
    d = c.folder()
    assert os.path.basename(d).startswith(AC.PREFIX) and open(os.path.join(d, 'pid')).read() == str(os.getpid())
    assert not [x for x in os.listdir(base) if x.startswith('.')]  # the pid went in before the folder took its name
    calls = Fake({})
    monkeypatch.setattr(AC, 'RUN', calls)
    AC._ACRO.clear()
    AC.find_windows_acrobat()
    n = len(calls.calls)
    AC.find_windows_acrobat()
    assert len(calls.calls) == n  # looked up once for the server's life
    AC._ACRO.clear()
    c.remove()


# ------------------------------------------------------------------ round 06: Patrick's notes
def test_6a_a_page_links_copy_holds_three_pages_of_boxes(R, monkeypatch, tmp_path):
    """A page link's copy: boxes on the clicked page and the pages before and after it only (the whole book, its tags
    intact); "Show all word forms in Acrobat" keeps every box. Only the newest copy is kept."""
    res = {
        'pages': {
            p: [{'form': K if p == 5 else None, 'lang': 'ja-Latn', 'kind': 'form', 'rects': [[72, 700, 120, 712]]}]
            for p in range(1, 9)
        },
        'flags': {},
        'not_shown': {},
        'skipped_pages': [],
        'dashed': True,
        'sha256': None,
    }
    light = {p: bs for p, bs in res['pages'].items() if abs(p - 5) <= 1}
    assert sorted(light) == [4, 5, 6]  # the server's rule (review/server.py acrobat_open)
    port, t, calls = start(R, monkeypatch, 'mac')
    try:
        assert call(port, '/acrobat', {'page': 1, 'form': K})[0] == 200
        assert call(port, '/acrobat', {'page': 1, 'form': K})[0] == 200
        paths = [c[3] for c in calls.calls if c[0] == 'open']
        assert (
            len(paths) == 2 and not os.path.exists(paths[0]) and os.path.exists(paths[1])
        )  # the older copy is removed
    finally:
        stop(port, t)


def test_6g_custom_tag_is_checked_canonical_and_applied(R, monkeypatch, tmp_path):
    from lib import langtag, workorder_check

    assert langtag.custom('CHO') == 'cho' and langtag.custom('en-latn-us') == 'en-US' and langtag.custom('iw') == 'he'
    assert langtag.custom('zz') is None and langtag.custom('en-x-private') is None and langtag.custom('klingon') is None
    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        st, b, _ = call(port, '/lang-tag', {'tag': 'Tlh'})
        assert st == 200 and json.loads(b) == {'tag': 'tlh', 'name': None}
        st, b, _ = call(port, '/lang-tag', {'tag': 'not a tag'})
        assert st == 400 and json.loads(b)['error'] == (
            'This is not a valid language tag. A tag is a language code, sometimes '
            'followed by a script or region, such as ja-Latn or haw.'
        )  # Patrick, round 08
        st, b, _ = call(port, '/lang-tag', {'tag': 'fr-hepburn'})  # review 07 M3: a variant out of place
        assert st == 400 and json.loads(b) == {'error': langtag.CUSTOM_REFUSED, 'code': 'invalid'}
        st, b, _ = call(port, '/lang-tag', {'tag': 'bih'})  # round 10: a collection of languages
        assert st == 400 and json.loads(b) == {
            'error': 'This tag names a group of languages, not one language. Choose the language itself.',
            'code': 'collection',
        }
        st, b, _ = call(port, '/lang-tag', {'tag': 'sa-Latn-vaidika'})  # round 10: deprecated, no replacement
        assert st == 400 and json.loads(b) == {'error': 'This tag is no longer in use.', 'code': 'deprecated'}
    finally:
        stop(port, t)
    data = core.load(str(R / 'review_items.json'))
    ai = core.load(str(R / 'workorder.ai.json'))
    lid = next(it['id'] for it in data['items'] if it.get('kind') == core.LANG_KIND)
    wo = core.apply_decisions(
        ai, data['items'], {lid: {'status': 'changed', 'value': 'TLH'}}
    )  # canonicalized in core (M3)
    f = wo['language_parts']['forms'][0]
    assert (f['lang'], f['tag'], f.get('custom')) == ('tlh', True, True)
    wo2 = json.loads(json.dumps(wo))
    dropped = core.check(str(R), wo2)  # the check Finish and the draft use
    assert (
        not [d for d in dropped if 'language' in str(d.get('where', ''))]
        and wo2['language_parts']['forms'][0]['lang'] == 'tlh'
    )
    out = tmp_path / 'o.pdf'
    p = tmp_path / 'wo.json'
    p.write_text(json.dumps(wo))
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), data['pdf'], str(p), str(out)],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    with pikepdf.open(str(out)) as pdf:
        assert [
            str(o.Lang) for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and '/S' in o and '/Lang' in o
        ] == ['tlh']


def test_6f_a_refused_answer_is_named_on_its_row(tmp_path):
    R = tmp_path
    core.save(
        str(R / 'language_run.json'),
        {
            'dropped': [
                {
                    'id': '3',
                    'code': 'tag',
                    'why': "tag not allowed: 'xx-Latn'",
                    'lang': 'xx-Latn',
                    'key': 'unknown|pharmakon',
                }
            ]
        },
    )
    assert core.language_refused(str(R)) == {'unknown|pharmakon': 'xx-Latn'}
    items = [
        {
            'id': 'language:unknown|pharmakon',
            'kind': core.LANG_KIND,
            'label': 'pharmakon',
            'ai': None,
            'context': {'form_key': 'unknown|pharmakon', 'no_answer': 'tag', 'group': 'unknown'},
        }
    ]
    (row,) = core.language_rows(items, core.lang_group(items[0]), refused=core.language_refused(str(R)))['rows']
    assert row['refused_lang'] == 'xx-Latn' and row['refused_name'] is None
    from lib import langtag

    assert langtag.name('el-Latn') == 'Greek (Romanized)' and langtag.valid_part('el-Latn')


def test_6l_gaps_link_their_cards():
    figs = {'16 0': {'page': 1}}
    gaps = core._gaps_59(
        {'alt': [{'obj': '16 0', 'alt': 'image'}], 'document': {'title': 'T'}},
        {'document': {'title': 'T'}},
        {},
        {},
        figs,
    )
    g = next(x for x in gaps if x['id'] == 'weak_alt')
    assert g['links'] and g['links'][0]['card'] == 'alt:16 0' and g['links'][0]['text'] in g['what']


def test_6h_the_cost_card_says_nothing_about_readings():
    js = open(os.path.join(PIPE, 'webapp', 'panel.js'), encoding='utf-8').read()
    assert 'tagged by the reading printed beside' not in js


def test_round08_custom_tag_refusal_text_in_the_page_fallback():
    """The page's own fallback (a 400 with no error text) says what the server says (Patrick, round 08)."""
    from lib import langtag

    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert "var CUSTOM_REFUSED = '" + langtag.CUSTOM_REFUSED + "';" in page
    assert (
        'err.textContent = b.error || CUSTOM_MSGS[b.code] || CUSTOM_REFUSED;' in page
        and "'This is not a valid language tag.'" not in page
    )
    assert (
        page.count('err.textContent = b.error || CUSTOM_MSGS[b.code] || CUSTOM_REFUSED;') == 1
        and page.count('langTagRefused(f, err, b, stay()); return; }') == 4
    )  # one function for "Change Language", "Add a word form", an added row (round 14), and Dictionary Language Rule (#162)
    for code, msg in langtag.CUSTOM_MESSAGES.items():  # round 10: the page's own words, by the server's code
        if code != 'invalid':
            assert f"{code}: '{msg}'" in page, code


def test_round08_gap_links_never_nest(tmp_path):
    """Review 07 L1: gapHtml (withLinks) searches past the last link it inserted, so a link text given twice links its second
    appearance, never text inside the first link's markup."""
    import test_dates

    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    a = page.index('function withLinks(')
    b = page.index('\nfunction checkHtml(', a)
    g = page.index('  const gapHtml = g => ')
    code = (
        'const byId = {}, addById = {}, esc =s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");\n'
        'const link = (c, t) => \'<a href="#\' + esc(c) + \'">\' + esc(t) + "</a>";\n'
        + page[a:b]
        + '\n'
        + page[g : page.index('\n', g)]
        + '\n'
        'const g = {what:\'H2 "Part" then H4 "Deep"; H4 "Deep" then H6 "End".\', links: [{text: \'H2 "Part"\', card: "b"}, '
        '{text: \'H4 "Deep"\', card: "c"}, {text: \'H4 "Deep"\', card: "c"}, {text: \'H6 "End"\', card: "e"}]};\n'
        '(typeof print === "function" ? print : console.log)(gapHtml(g));'
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    h = out.stdout.strip()
    assert (
        h.count('<a ') == 4
        and '<a href="#c">H4 &quot;Deep&quot;</a> then' in h
        and '&quot;Deep&quot;</a>; <a href="#c">' in h
    )
    assert '<a href="#c"><a' not in h and h.count('</a>') == 4


def test_a_place_inside_spoken_text_says_so(tmp_path):
    """Round 18 (Patrick's paid run: "Māras" in two chapter headings whose spelling was corrected as spoken text): a place
    whose words sit under an element with its own spoken text is flagged with those pages, and the row says why."""
    src = book(tmp_path)
    t = edit(
        src, str(tmp_path / 't.pdf'), lambda p: elem_of(p, 1).__setitem__('/ActualText', pikepdf.String('Kokinshu'))
    )
    assert LB.from_tags(t, src, places())['flags'][K] == {
        'lang': 'ja-Latn',
        'pages': [1],
        'count': 1,
        'spoken_pages': [1],
    }
    t2 = edit(
        src, str(tmp_path / 't2.pdf'), lambda p: tag(p, 2, 'ja-Latn')
    )  # untagged for another reason: no reason given
    assert 'spoken_pages' not in LB.from_tags(t2, src, places())['flags'][K]
    page = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'review', 'page.html'),
        encoding='utf-8',
    ).read()
    assert (
        'inside text that has its own spoken text (often a heading whose spelling was corrected for screen readers)'
        in page
    )
