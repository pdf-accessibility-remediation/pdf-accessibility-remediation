"""test_digestfit.py (#227): no fixed number stops likely headings, headings, lists, OCR word forms, pages with text outside the tags or bookmarks.
What doesn't fit into the request (its cost, or what the model can write) is left out by one function, named in the digest and in the report, and comes
back as what is left over. Synthetic; no network.

    python -m pytest tests/test_digestfit.py -q
"""

import copy, json, os, shutil, subprocess, sys
import pikepdf, pytest
from test_decide_allowance import CUT, attempts, live, load, stop  # noqa: F401
from test_figure_requests_run import HERE, book, decide, env, small_audit  # noqa: F401  (book is a fixture)

sys.path.insert(0, HERE)
from lib import auditrows, costs, digestfit as D  # noqa: E402
from review import sessions  # noqa: E402

said = lambda ps: ', '.join(f'PDF {p}' for p in sorted(set(ps)))


def rows(lines=0, lists=0, inner=0, heads=0, pages=0, marks=0, per_page=10):
    """The parts of a digest that can be long. Every tenth line is larger; the first `inner` lists each hold one more list."""
    outer = [
        {'obj': f'{i} 1', 'page': 1 + i // per_page, 'label': 'L', 'items': 2, 'first_items': [f'thing {i}']}
        for i in range(lists)
    ]
    ls = []
    for i, l in enumerate(outer):
        ls += [l] + ([{**l, 'obj': f'{i} 2', 'inside': l['obj']}] if i < inner else [])
    return {
        'heading_candidates': [
            {
                'obj': f'{i} 0',
                'page': 1 + i // per_page,
                'text': f'The harbor in year {i}',
                'size': 14 if i % 10 else 18,
                'bold': 0.0,
            }
            for i in range(lines)
        ],
        'headings': [
            {'obj': f'{i} 3', 'page': 1 + i // per_page, 'label': 'H2', 'level': 2, 'text': f'Part {i}'}
            for i in range(heads)
        ],
        'lists_format': 'the lists' + (D.INSIDE if inner else ''),
        'lists': ls,
        'bookmarks_format': 'x',
        'bookmarks': [[1 + (i % 10 > 0), f'Mark {i}', 1 + i] for i in range(marks)],
        'unowned_content': [
            {'page': p, 'orphan_runs': 1, 'runs': [{'text': 'loose', 'kind': 'orphan'}]} for p in range(1, pages + 1)
        ],
    }


def objs(d, k):
    return [x['obj'] for x in d[k]]


# ------------------------------------------------------------------ the one function that chooses
def test_a_digest_that_fits_is_not_touched():
    d = rows(lines=716, lists=300, inner=50, heads=500)
    assert D.fit(d, lambda x: True) == (d, {}, 0) and D.split(d, 0) == (d, {})
    d = rows(lines=200, lists=200, heads=400, pages=300, marks=120)
    assert D.most(d) == 0 and D.split(d, 50)[0]['heading_candidates'] == d['heading_candidates']


def test_what_is_left_out_goes_in_order_and_never_below_the_floors():
    d = rows(lines=230, lists=220, inner=15, heads=410, pages=305, marks=140)
    before = copy.deepcopy(d)
    assert D.most(d) == 30 + 20 + 15 + 10 + 5 + 20
    order = ['unowned_content', 'heading_candidates', 'lists', 'headings']
    last = {}
    for n in range(0, D.most(d) + 5):
        cut, left = D.split(d, n)
        for k in order:  # what is sent and what is left over are the whole, each once
            key = (lambda x: x['obj']) if k in D.DECIDED else json.dumps
            assert sorted(map(key, cut[k] + left.get(k, []))) == sorted(map(key, d[k])), (n, k)
        assert all(len(left.get(k, [])) >= len(last.get(k, [])) for k in order)
        last = left
        ls = objs(cut, 'lists')
        assert all(
            x['inside'] in ls for x in cut['lists'] if x.get('inside')
        )  # an inner list never without its outer one
        assert (
            len([x for x in cut['lists'] if not x.get('inside')]) >= 200
            and len(cut['headings']) >= 400
            and len(cut['heading_candidates']) >= 200
        )
    assert {k: len(v) for k, v in last.items()} == {
        'unowned_content': 5,
        'heading_candidates': 30,
        'lists': 35,
        'headings': 10,
    }
    assert (
        0 < len(cut['bookmarks']) <= 120
        and f'{len(cut["bookmarks"])} of {len(d["bookmarks"])}. ' in cut['bookmarks_format']
        and cut['bookmarks_format'].endswith(D.NO_ROOM)
        and d == before
    )
    first = lambda n: set(
        D.split(d, n)[1]
    )  # bookmarks go first and only inform: never among what a later request asks about
    assert (
        len(D.split(d, 15)[0]['bookmarks']) < len(d['bookmarks'])
        and first(15) == set()
        and first(25) == {'unowned_content'}
        and [x['obj'][-1] for x in D.split(d, 40)[1]['lists']] == ['2'] * 15
    )
    assert first(45) == {'unowned_content', 'lists', 'heading_candidates'}


def test_the_largest_lines_stay_and_the_rest_is_spread_over_the_book():
    d = rows(lines=5000)
    cut, left = D.split(d, 4000)
    kept = cut['heading_candidates']
    assert len(kept) == 1000 and len(left['heading_candidates']) == 4000 and sum(x['size'] == 18 for x in kept) == 500
    assert kept == sorted(kept, key=lambda x: x['page']) and all(
        any(a < x['page'] <= a + 100 for x in kept) for a in range(0, 500, 100)
    )


def test_as_few_as_possible_are_left_out_and_the_same_number_gives_the_same_digest(tmp_path):
    d = rows(lines=700, lists=250, inner=30)
    ok = lambda x: len(x['heading_candidates']) + len(x['lists']) <= 640
    cut, left, n = D.fit(d, ok)
    assert n == 700 + 280 - 640 and ok(cut) and not ok(D.split(d, n - 1)[0]) and D.split(d, n) == (cut, left)
    assert D.fit(d, lambda x: False)[2] == D.most(d)  # nothing helps: as many as can go
    A = tmp_path / 'a'
    A.mkdir()
    (A / 'digest.json').write_text(json.dumps(d))
    D.save(str(A), cut)
    assert D.load(str(A), restore=False) == cut
    B = tmp_path / 'b'
    B.mkdir()
    (B / 'digest.json').write_text(json.dumps(d))
    sessions.cut_like(str(B), sessions.cut_of({'audit': str(A)}))
    assert (B / 'digest.json').read_text() == (A / 'digest.json').read_text()
    assert (
        D.load(str(A), restore=True) == d and load(A / 'digest.json') == d and not (A / D.WHOLE).exists()
    )  # the next attempt starts from the whole one
    D.save(str(A), cut)
    (A / 'digest.json').write_text(json.dumps(rows(lines=3)))
    assert len(D.load(str(A), restore=True)['heading_candidates']) == 3  # a new audit


def test_room_for_the_answer_grows_with_what_is_shown():
    room = lambda d: costs.allowance('workorder', rows=D.rows_over(d))
    assert (
        room(rows(lines=200, lists=200, heads=400)) == 48000
        and room(rows(lines=716)) == 48000 + 60 * 516
        and room(rows(marks=900, pages=900)) == 48000
    )


# ------------------------------------------------------------------ what the AI and the reader are told
def test_everything_left_out_is_named_with_its_pages():
    d = rows(lines=230, lists=220, inner=15, heads=410, pages=305)
    cut, left = D.split(d, D.most(d))
    note = cut['left_out']
    assert {k: (v['total'], v['shown']) for k, v in note.items()} == {
        'heading_candidates': (230, 200),
        'lists': (220, 200),
        'headings': (410, 400),
        'unowned_content': (305, 300),
    }
    assert (
        'at most' not in cut['left_out_format']
        and D.INSIDE not in cut['lists_format']
        and '15 lists inside another list are not shown' in cut['lists_format']
    )
    (f,) = auditrows.findings(cut, {}, {}, said)
    by = dict(zip(note, f['lines']))
    for k, name in (
        ('heading_candidates', 'lines that look like headings'),
        ('headings', 'headings'),
        ('unowned_content', 'pages with text outside the tag tree'),
        ('lists', 'lists'),
    ):
        gone = [x for x in left[k] if not x.get('inside')]
        text, at = by[k]
        assert text.startswith(
            f'{note[k]["total"]} {name}, {note[k]["shown"]} shown to the AI. The AI was not shown the other {len(gone)}'
        ) and at == sorted({x['page'] for x in gone}), k
    out = {x['obj'] for x in left['lists']}
    shown = [x for x in left['lists'] if x.get('inside') and x['inside'] not in out]
    text, at = f['lines'][-1]
    assert (
        0 < len(shown) <= 15
        and text.startswith(f'{len(shown)} lists inside other lists. The AI was shown the outer list')
        and at == sorted({x['page'] for x in shown})
    )


def test_every_page_with_a_left_out_list_is_named():
    """Inner lists go before outer ones: most stand in a list that was shown, some in one that was left out too, or two levels down."""
    d = rows(lists=300, inner=300, per_page=1)
    d['lists'].insert(2, {**d['lists'][1], 'obj': '0 9', 'inside': d['lists'][1]['obj'], 'page': 999})
    cut, left = D.split(d, 340)
    (f,) = auditrows.findings(cut, {}, {}, said)
    assert {p for _, at in f['lines'] for p in at} == {x['page'] for x in left['lists']} and len(left['lists']) == 340
    (outer, _), (inner, at) = f['lines']
    assert (
        'the other 39, and 39 lists inside them, on ' in outer
        and inner.startswith('262 lists inside other lists. ')
        and 999 in at
    )


def test_inner_lists_left_out_alone_are_named_too():
    d = rows(lists=30, inner=12)
    cut, left = D.split(d, 5)
    assert len(left['lists']) == 5 and 'left_out' not in cut and cut['lists_format'].count(D.INSIDE) == 1
    (f,) = auditrows.findings(cut, {}, {}, said)
    ((text, at),) = f['lines']
    assert (
        text == f'5 lists inside other lists. The AI was shown the outer list, not these, on {said(at)}'
        and at == sorted({x['page'] for x in left['lists']})
    )
    older = {k: v for k, v in cut.items() if k != 'lists_not_shown'}
    assert auditrows.findings(older, {}, {}, said, {'lists_not_shown': left['lists']}) == []


# ------------------------------------------------------------------ the request: decide.py
def long_audit(book, tmp_path, figures=3, name='_long', **kw):
    A = small_audit(book, tmp_path, figures)
    B = A.rename(tmp_path / name)
    d = load(B / 'digest.json')
    d.update({k: v for k, v in rows(**kw).items() if v})
    (B / 'digest.json').write_text(json.dumps(d, ensure_ascii=False))
    return B


def test_716_lines_are_all_sent_with_room_for_their_answers(book, tmp_path, monkeypatch):
    A = long_audit(book, tmp_path, lines=716)
    before = (A / 'digest.json').read_bytes()
    R = tmp_path / 'r'
    calls, code = live(A, R, monkeypatch)
    body = json.loads(calls[0])
    assert (
        code is None
        and body['max_tokens'] == 48000 + 60 * 516
        and 'The harbor in year 715' in body['messages'][1]['content'][0]['text']
    )
    assert (
        (A / 'digest.json').read_bytes() == before
        and not {'rows_left_out', 'left_over'} & set(load(R / 'run.json'))
        and not (A / D.WHOLE).exists()
    )


def test_5000_lines_never_stop_a_book(book, tmp_path, monkeypatch, capsys):
    """As many lines as fit are in the first request, the rest is in additional ones; the estimate and the paid request leave out the same ones."""
    A = long_audit(book, tmp_path, lines=5000)
    R = tmp_path / 'r'
    _, code = live(A, R, monkeypatch, '--dry-run')
    out = capsys.readouterr().out
    assert not code, out
    run = load(R / 'run.json')
    dg = load(A / 'digest.json')
    n = len(dg['heading_candidates'])
    e = run['estimate']
    assert (
        700 < n < 5000
        and all(p['worst_case_usd'] <= 2 for p in e['passes'])
        and run['rows_left_out'] == dg['cut_to_fit'] == 5000 - n
        and 'left_over' not in run
        and e['requests'] > 1
    )
    assert f'{5000 - n:,} lines that look like headings' in out and len(load(A / D.WHOLE)['heading_candidates']) == 5000
    P = tmp_path / 'paid'
    calls, code = live(A, P, monkeypatch)
    text = json.loads(calls[0])['messages'][1]['content'][0]['text']
    paid = load(P / 'run.json')
    assert code is None and (paid['digest_sha256'], paid['rows_left_out'], paid['user_sha256']) == (
        run['digest_sha256'],
        run['rows_left_out'],
        run['user_sha256'],
    )
    sent = {x['obj'] for x in dg['heading_candidates']}
    assert all((f'"{x["obj"]}"' in text) == (x['obj'] in sent) for x in load(A / D.WHOLE)['heading_candidates'][::97])
    assert not any(k in text for k in ('not_shown_lines', 'cut_to_fit', 'headings_not_shown', 'lists_not_shown'))


def test_the_money_limit_leaves_out_what_it_must(book, tmp_path):
    """The prices assumed without a network are higher, so here the dollars decide, not what the model can write."""
    A = long_audit(book, tmp_path, lines=5000)
    R = tmp_path / 'r'
    r = decide(A, R, '--dry-run')
    assert r.returncode == 0, r.stderr
    e = load(R / 'run.json')['estimate']
    assert (
        1.99 < e['passes'][0]['worst_case_usd'] <= 2
        and e['max_tokens'] < 128000
        and 200 < len(load(A / 'digest.json')['heading_candidates']) < 5000
    )


def test_what_the_model_can_write_is_a_limit_too(book, tmp_path, monkeypatch):
    A = long_audit(book, tmp_path, lines=5000)
    R = tmp_path / 'r'
    calls, code = live(A, R, monkeypatch, '--max-usd', '50', '--book-max-usd', '50', max_out=60000)
    assert (
        code is None
        and json.loads(calls[0])['max_tokens'] == 60000
        and len(load(A / 'digest.json')['heading_candidates']) == 400
    )


def test_after_a_cut_off_there_is_twice_the_room_and_fewer_lines_when_needed(book, tmp_path, monkeypatch):
    A = long_audit(book, tmp_path, lines=716)
    R = tmp_path / 'r'
    attempts(R, dict(CUT, max_tokens=78960))
    live(A, R, monkeypatch, '--dry-run', '--max-usd', '9', max_out=200000)
    assert (
        load(R / 'run.json')['estimate']['max_tokens'] == 2 * 78960
        and len(load(A / 'digest.json')['heading_candidates']) == 716
    )
    live(A, R, monkeypatch, '--dry-run', '--max-usd', '9', max_out=128000)
    n = len(load(A / 'digest.json')['heading_candidates'])
    e = load(R / 'run.json')['estimate']
    assert (
        n == 200 and e['max_tokens'] == 2 * 48000 and e['requests'] == 3
    )  # the model can't write twice as much: as few lines as one request held before, and the rest in additional ones


def test_no_list_is_cut_because_of_the_limit_for_the_pdf(book, tmp_path):
    """Every request is counted and the person is told before anything is sent; the first request doesn't get smaller."""
    A = long_audit(book, tmp_path, lines=5000)
    B = tmp_path / '_b'
    shutil.copytree(A, B)
    out = {}
    for at, limit in ((A, '50'), (B, '5')):
        R = tmp_path / limit
        attempts(R, {'cost_usd': 4.0, 'finish_reason': 'stop'})
        r = decide(at, R, '--dry-run', '--book-max-usd', limit)
        assert r.returncode == 0
        out[limit] = load(R / 'run.json'), r.stdout
    assert (
        out['50'][0]['rows_left_out'] == out['5'][0]['rows_left_out']
        and 'more than the limit of $5.00 per PDF' in out['5'][1]
        and 'more than the limit of $' not in out['50'][1]
    )


def test_a_saved_answer_brings_what_its_request_left_out(book, tmp_path):
    A = long_audit(book, tmp_path, lines=5000)
    R = tmp_path / 'r'
    assert decide(A, R, '--dry-run').returncode == 0
    run = load(R / 'run.json')
    B = tmp_path / '_again'
    shutil.copytree(A, B)
    os.replace(B / D.WHOLE, B / 'digest.json')
    reply = tmp_path / 'reply.txt'
    reply.write_text('```json\n{"retype": [{"obj": "4999 0", "type": "H2", "why": "a title"}]}\n```')
    (tmp_path / 'reply.txt.meta.json').write_text(json.dumps({'model': 'm', **D.carried(run)}))
    r = decide(B, tmp_path / 'again', '--response-file', reply)
    assert r.returncode == 0, r.stderr
    assert (B / 'digest.json').read_bytes() == (A / 'digest.json').read_bytes() and D.carried(
        load(tmp_path / 'again' / 'run.json')
    ) == D.carried(run) == {'rows_left_out': run['rows_left_out']}


# ------------------------------------------------------------------ OCR word forms: their sheets are images
def word_audit(book, tmp_path, forms, figures=3, per=31):
    from PIL import Image

    A = small_audit(book, tmp_path, figures)
    d = load(A / 'digest.json')
    im = Image.new('L', (1200, 900), 255)
    im.paste(Image.effect_noise((250, 250), 40))
    im.save(A / 'sheet.png')  # about 60 KB, like a real one
    d['ocr_words'] = [{'id': i, 'text': f'kii{i}', 'count': 1, 'pages': [1]} for i in range(1, forms + 1)]
    d['ocr_word_sheets'] = [
        {'ids': [a, min(a + per - 1, forms)], 'image': 'sheet.png'} for a in range(1, forms + 1, per)
    ]
    (A / 'digest.json').write_text(json.dumps(d))
    return A


def test_more_than_700_word_forms_are_sent_when_they_fit(book, tmp_path):
    A = word_audit(book, tmp_path, 1000)
    R = tmp_path / 'r'
    r = decide(A, R, '--dry-run', '--max-usd', '9')
    assert r.returncode == 0, r.stderr
    w = load(R / 'run.json')['ocr_words']
    assert (w['forms'], w['sent'], w['not_sent']) == (1000, 1000, 0)


@pytest.mark.parametrize('figures', [0, 3, 130])
def test_word_forms_without_room_never_stop_a_book(book, tmp_path, monkeypatch, figures):
    A = word_audit(book, tmp_path, 9000, figures)
    R = tmp_path / 'r'
    calls, code = live(A, R, monkeypatch)
    assert code is None and calls
    run = load(R / 'run.json')
    w = run['ocr_words']
    assert (
        700 <= w['sent'] < 9000
        and w['sent'] + w['in_additional_requests'] == 9000
        and w['not_sent'] == 0
        and all(p['worst_case_usd'] <= 2 for p in run['estimate']['passes'])
    )
    n = sum(c.get('type') == 'image_url' for c in json.loads(calls[0])['messages'][1]['content'])
    assert w['sheets'] <= n <= 100
    assert not any('were not read' in x['what'] for x in load(R / 'workorder.json')['deferrals'])


def test_a_saved_answer_keeps_its_readings_when_the_last_sheets_were_not_sent(book, tmp_path, monkeypatch):
    A = word_audit(book, tmp_path, 2500)
    R = tmp_path / 'r'
    answer = '```json\n{"ocr_words": {"1": "kiʻi"}}\n```'
    live(A, R, monkeypatch, reply=lambda b, n: stop(b, text=answer))
    run = load(R / 'run.json')
    n = run['ocr_words']['sent']
    assert 700 <= n < 2500 and run['ocr_words']['in_additional_requests'] == 2500 - n
    from lib import (
        ocrwords,
    )  # saved without its additional answers: an older one, whose last forms were never asked about

    reply = tmp_path / 'reply.txt'
    reply.write_text(answer)
    (tmp_path / 'reply.txt.meta.json').write_text(json.dumps({'model': 'm', **ocrwords.carried(run)}))
    r = decide(A, tmp_path / 'again', '--response-file', reply)
    assert r.returncode == 0, r.stderr
    w = load(tmp_path / 'again' / 'run.json')['ocr_words']
    wo = load(tmp_path / 'again' / 'workorder.json')
    assert (
        (w['reply_check'], w['sent'], w['not_sent']) == ('same list', n, 2500 - n)
        and wo['ocr_words'][0]['reads'] == 'kiʻi'
        and any('were not read' in x['what'] for x in wo['deferrals'])
    )


# ------------------------------------------------------------------ the audit
def test_the_audit_shows_all_of_a_long_book(tmp_path):
    """A made-up scan of 320 pages: untagged text on 319 of them, 330 nested bookmarks, 900 word forms OCR may have misread."""
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    a = 'abcdefghjk'
    words = [f'k{a[i // 100]}ii{a[i // 10 % 10]}{a[i % 10]}n' for i in range(900)]
    for p in range(320):
        tagged = f'/P <</MCID 0>> BDC BT /F1 11 Tf 72 500 Td (Page text and {" ".join(words[3 * p : 3 * p + 3])} here.) Tj ET EMC\n'
        pdf.pages.append(
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Page,
                    MediaBox=[0, 0, 432, 576],
                    Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                    Contents=pikepdf.Stream(
                        pdf, (tagged + ('BT /F1 11 Tf 72 400 Td (Loose text.) Tj ET\n' if p else '')).encode()
                    ),
                )
            )
        )
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
    kids, nums = [], []
    for p in range(320):
        pg = pdf.pages[p].obj
        pg.StructParents = p
        el = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg, K=0))
        kids.append(el)
        nums += [p, pikepdf.Array([el])]
    doc.K = pikepdf.Array(kids)
    root.K = doc
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array(nums)))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    with pdf.open_outline() as o:
        for c in range(30):
            top = pikepdf.OutlineItem(f'Chapter {c}', c * 10)
            o.root.append(top)
            top.children.extend(pikepdf.OutlineItem(f'Section {c}.{s}', c * 10 + s) for s in range(10))
    pdf.docinfo['/Producer'] = 'Made-up OCR'
    pdf.save(tmp_path / 'long.pdf')
    subprocess.run(
        [sys.executable, 'audit.py', str(tmp_path / 'long.pdf'), str(tmp_path / 'a')],
        cwd=HERE,
        env=env(),
        check=True,
        capture_output=True,
    )
    d = load(tmp_path / 'a' / 'digest.json')
    assert (
        len(d['unowned_content']) == 319
        and len(d['bookmarks']) == 330
        and ', 330 of 330. ' in d['bookmarks_format']
        and 'left_out' not in d
    )
    assert len(d['ocr_words']) == 900 and d['ocr_word_sheets'][-1]['ids'][1] == 900 and d['ocr_words_not_sent'] == 0
