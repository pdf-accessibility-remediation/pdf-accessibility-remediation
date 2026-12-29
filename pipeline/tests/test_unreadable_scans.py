"""#227 (231b): the page scan of a page whose text intake found unusable (printed sideways or upside down, or in pieces) is all there is of the page, so
the executor doesn't hide it on the AI's decision alone, the review page says so and lets a person confirm it, the report lists it, and intake keeps it
as a figure from the start. Synthetic PDFs and made-up text only; no model call."""

import collections, copy, hashlib, json, os, subprocess, sys, urllib.request, zlib
import pikepdf, pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
import intake  # noqa: E402
from lib import keptscans, sideways, textpages  # noqa: E402
from review import core, server  # noqa: E402
from tests.ports import serving  # noqa: E402
from tests.test_glyph_in_text import _run_apply  # noqa: E402
from tests.test_review_sessions import up  # noqa: E402

N = pikepdf.Name
PIECES = ' '.join('b q r x z k'.split() * 8)  # single letters in no order
NUMBERS = ' '.join(['NA', '12.5', '3', '(4.1)', '67%'] * 30)  # a table: its only letters are "NA"
TEXT = 'The boats came home late in the day and the market stayed open'
PAGES = [
    'Kl m',
    'Kl m',
    PIECES,
    NUMBERS,
    TEXT,
]  # 1 sideways, 2 upside down, 3 in pieces, 4 a table of numbers, 5 plain text
FOUND = {
    'pages': {'1': {'direction': 90, 'known_words': 30}, '2': {'direction': 180, 'known_words': 30}},
    'unclear': [3],
    'upright': [4],
    'not_looked_at': [],
}
WHY = keptscans.UNREADABLE_WHY


def scans_pdf(d, found=FOUND, part='ocr_layer_test', sha=None, pages=PAGES, gray=200):
    """d/intake.pdf: one full-page picture tagged Figure per page over a line of text, page 1 with a small picture too, and its intake.json.
    Returns (path, [page scan refs], small figure's ref)."""
    os.makedirs(d, exist_ok=True)
    path = os.path.join(str(d), 'intake.pdf')
    pdf = pikepdf.new()
    new = lambda **k: pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, **k))
    im = pikepdf.Stream(
        pdf,
        zlib.compress(bytes([gray] * 64)),
        Type=N.XObject,
        Subtype=N.Image,
        Width=8,
        Height=8,
        ColorSpace=N.DeviceGray,
        BitsPerComponent=8,
        Filter=N.FlateDecode,
    )
    st = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructTreeRoot))
    doc = new(S=N.Document, P=st, K=pikepdf.Array())
    nums, refs, small = [], [], None
    for i, t in enumerate(pages):
        p = pdf.add_blank_page(page_size=(612, 792)).obj
        words = t.split()
        lines = ''.join(
            f'1 0 0 1 72 {700 - 14 * k} Tm ({" ".join(words[j : j + 12])}) Tj '.replace('((', '(\\(')
            for k, j in enumerate(range(0, len(words), 12))
        )
        lines = lines.replace('(4.1)', '\\(4.1\\)').replace('(\\\\(', '(\\(')
        body = f'/Figure <</MCID 0>> BDC q 612 0 0 792 0 0 cm /Im0 Do Q EMC\n/P <</MCID 1>> BDC BT /F1 11 Tf 3 Tr {lines}ET EMC\n'
        els = [new(S=N.Figure, P=doc, Pg=p, K=pikepdf.Array([0])), new(S=N.P, P=doc, Pg=p, K=pikepdf.Array([1]))]
        if i == 0:
            body += '/Figure <</MCID 2>> BDC q 90 0 0 90 72 200 cm /Im0 Do Q EMC\n'
            small = new(S=N.Figure, P=doc, Pg=p, K=pikepdf.Array([2]))
            els.append(small)
        p.Resources = pikepdf.Dictionary(
            Font=pikepdf.Dictionary(
                F1=pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
            ),
            XObject=pikepdf.Dictionary(Im0=im),
        )
        p.Contents = pdf.make_stream(body.encode('latin-1'))
        p.StructParents = i
        doc.K.extend(els)
        nums += [i, pdf.make_indirect(pikepdf.Array(els))]
        refs.append(els[0])
    st.K = pikepdf.Array([doc])
    st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array(nums))
    st.ParentTreeNextKey = len(pages)
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.docinfo['/Title'] = 'Boats'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    with pikepdf.open(path) as q:
        figs = [k for k in q.Root.StructTreeRoot.K[0].K if str(k.S) == '/Figure']
        got = [f'{k.objgen[0]} {k.objgen[1]}' for k in figs]
    json.dump(
        {
            part: {'sideways_checked': True, 'sideways': found},
            'result': {'sha256': sha or hashlib.sha256(open(path, 'rb').read()).hexdigest()},
        },
        open(os.path.join(str(d), 'intake.json'), 'w', encoding='utf-8'),
    )
    return path, [got[0], *got[2:]], got[1]


def hide(*refs, **more):
    return {
        'schema': 'workorder/0.2',
        'artifacts': {'elements': [{'obj': r, 'type': 'Layout', 'label': 'page scan', **more} for r in refs]},
    }


def test_unreadable_reads_one_record_and_leaves_out_tables_of_numbers():
    texts = dict(enumerate(PAGES, 1))
    rec = {'ocr_layer_test': {'sideways': FOUND}}
    assert sideways.unreadable(rec, texts.get) == {
        1: 'sideways',
        2: 'upside_down',
        3: 'pieces',
    }  # not 4, a table of numbers, and not 5
    more = {'pages': {}, 'unclear': [], 'upright': [], 'not_looked_at': [3], 'little_text_not_looked_at': [5]}
    assert sideways.unreadable({'ocr': {'sideways': more}}, texts.get) == {
        3: 'pieces'
    }  # nobody knows whether page 5 can be read
    assert sideways.unreadable({}, texts.get) == sideways.unreadable(None, texts.get) == {}
    asked = []
    sideways.unreadable({'ocr': {'sideways': {'pages': FOUND['pages']}}}, asked.append)
    assert asked == []  # a turned page's text isn't read
    again = {**rec, 'ocr': {'pages_with_ocr_text': [1, 3], 'sideways_checked': True}}
    assert sideways.unreadable(again, texts.get) == {2: 'upside_down'}  # read again and nothing found
    assert 1 in sideways.unreadable(
        {**rec, 'ocr': {'pages_with_ocr_text': [1]}}, texts.get
    )  # read again, but the new text was not checked


@pytest.mark.parametrize('share, table', [(0.62, False), (0.69, False), (0.75, True), (0.93, True)])
def test_a_table_of_numbers_by_its_share_of_numbers(share, table):
    """The pages in pieces found in real books: four tables at 75 to 93%, the others at 62% and less."""
    n = round(200 * share)
    assert (
        sideways.number_table(
            ' '.join(
                ['4.5'] * (n - 10) + ['NA', 'A', 'D', '-', '(3)', '12%', '$5', '1,200', '7', '8'] + ['kg'] * (200 - n)
            )
        )
        is table
    )
    assert not sideways.number_table('') and not sideways.number_table(None)


def test_a_chart_with_numbers_along_its_axes_is_no_table():
    """234r F2: a page of charts holds few pieces of text, 70 on the one found, and four fifths of them can be numbers."""
    chart = lambda n: ' '.join(['0', '20', '40', '60', 'kg'] * (n // 5))
    assert (
        not sideways.number_table(chart(70))
        and not sideways.number_table(chart(145))
        and sideways.number_table(chart(150))
    )
    assert sideways.unreadable(
        {'ocr': {'sideways': {'pages': {}, 'unclear': [1, 2], 'upright': [], 'not_looked_at': []}}},
        {1: chart(70), 2: chart(235)}.get,
    ) == {1: 'pieces'}


def test_only_the_record_of_this_very_file_counts(tmp_path):
    p, _, _ = scans_pdf(tmp_path / 'a')
    assert keptscans.unreadable(p) == {1: 'sideways', 2: 'upside_down', 3: 'pieces'}
    p, _, _ = scans_pdf(tmp_path / 'b', sha='0' * 64)
    assert keptscans.unreadable(p) == {}
    p, _, _ = scans_pdf(tmp_path / 'c')
    q = str(tmp_path / 'c' / 'other.pdf')
    os.rename(p, q)
    assert keptscans.unreadable(q) == {}
    p, _, _ = scans_pdf(tmp_path / 'd')
    os.remove(tmp_path / 'd' / 'intake.json')
    assert keptscans.unreadable(p) == {}
    p, _, _ = scans_pdf(tmp_path / 'e', found=None)
    assert keptscans.unreadable(p) == {}


@pytest.mark.parametrize('part', ['ocr_layer_test', 'ocr'])
def test_the_ai_cannot_hide_an_unreadable_page_scan(tmp_path, monkeypatch, part):
    p, refs, small = scans_pdf(tmp_path, part=part)
    log = _run_apply(p, hide(*refs, small), tmp_path / 'out.pdf', monkeypatch)
    assert [(x['page'], x['obj'], x['why']) for x in log['artifact_refused_unreadable_page']] == [
        (1, refs[0], WHY['sideways']),
        (2, refs[1], WHY['upside_down']),
        (3, refs[2], WHY['pieces']),
    ]
    assert {x['op'] for x in log['rejected']} == {f'artifact {r}' for r in refs[:3]} and all(
        'left for a person' in x['why'] for x in log['rejected']
    )
    with pikepdf.open(tmp_path / 'out.pdf') as q:
        left = [k for k in q.Root.StructTreeRoot.K[0].K if str(k.get('/S')) == '/Figure']
    assert len(left) == 3  # pages 1 to 3; the table of numbers, the text page and the small picture are hidden as asked
    assert "can't be read" not in json.dumps(log)  # 233r G3: only what is known


def test_a_plain_approval_is_not_enough_and_a_persons_own_decision_is(tmp_path, monkeypatch):
    p, refs, _ = scans_pdf(tmp_path)
    r = refs[0]
    log = _run_apply(p, {**hide(r), 'reviewed_by': 'Pat'}, tmp_path / 'o1.pdf', monkeypatch)
    assert log['artifact_refused_unreadable_page']  # approved as it was
    log = _run_apply(
        p, {**hide(r, why='added by Pat in review'), 'reviewed_by': 'Pat'}, tmp_path / 'o2.pdf', monkeypatch
    )
    assert (
        not log.get('artifact_refused_unreadable_page')
        and not log.get('rejected')
        and log['applied']['artifact: "page scan"'] == 1
    )
    log = _run_apply(p, hide(r, why='added by Pat in review', approved=True), tmp_path / 'o3.pdf', monkeypatch)
    assert log['artifact_refused_unreadable_page']  # nothing the AI writes


def test_without_a_record_the_page_scan_is_hidden_as_before(tmp_path, monkeypatch):
    p, refs, small = scans_pdf(tmp_path)
    os.remove(tmp_path / 'intake.json')
    log = _run_apply(p, hide(*refs, small), tmp_path / 'out.pdf', monkeypatch)
    assert not log.get('rejected') and not log.get('artifact_refused_unreadable_page')


def digest_of(refs, small):
    return {
        'source': {'pages': len(PAGES), 'file': 'boats.pdf'},
        'document': {'title': 'Boats'},
        'styles': [],
        'headings': [],
        'heading_candidates': [],
        'elements': [],
        'lists': [],
        'tables': [],
        'figures': [{'obj': small, 'page': 1, 'single_run': True, 'area_pct': 1.7}]
        + [{'obj': r, 'page': i, 'single_run': True, 'area_pct': 100.0} for i, r in enumerate(refs, 1)],
    }


def test_the_review_page_warns_and_lets_a_person_confirm(tmp_path, monkeypatch):
    """233r G1: the card says why, "Finish review" is held with what to do, and "Add a decision" offers the hide that the executor then accepts."""
    p, refs, small = scans_pdf(tmp_path / '_intake')
    R = str(tmp_path / 'run')
    os.makedirs(os.path.join(R, '_audit'))
    dg, ai = digest_of(refs, small), hide(*refs, small)
    core.save(os.path.join(R, '_audit', 'digest.json'), dg)
    core.save(os.path.join(R, 'workorder.ai.json'), ai)
    scans = core.unreadable_scans(p, dg)
    assert scans == {refs[0]: 'sideways', refs[1]: 'upside_down', refs[2]: 'pieces'}
    monkeypatch.setattr(core, 'render_pages', lambda *a, **k: None)
    monkeypatch.setattr(core, 'dry_run', lambda *a, **k: {})
    data = core.prepare(R, p)
    items, adds = data['items'], data['addable']
    card = {it['id']: it for it in items}
    cid = lambda r: f'artifacts.elements:{r}'
    assert (
        'printed sideways' in card[cid(refs[0])]['context']['notes'][0]
        and 'may be in pieces' in card[cid(refs[2])]['context']['notes'][0]
    )
    assert not card[cid(refs[4])]['context'].get('notes') and not card[cid(small)]['context'].get('notes')
    offered = {t['target']: t for t in adds['decoration']}
    assert set(offered) == set(refs[:3])
    assert (
        offered[refs[0]]['default'] == 'page scan'
        and offered[refs[0]]['context']['decoration'] == cid(refs[0])
        and offered[refs[0]]['context']['unreadable'] == 'sideways'
    )
    probs, _ = core.problems(R, ai, items, {}, [], adds, reviewer='Pat')
    mine = {x['card']: x for x in probs['fields'] if 'not hidden on the AI' in x['why']}
    assert set(mine) == {cid(r) for r in refs[:3]}
    assert (
        mine[cid(refs[0])]['fix']
        == 'Reject this card, then describe the figure or mark it as decoration under "Add a decision".'
    )
    probs, _ = core.problems(R, ai, items, {cid(r): {'status': 'approved'} for r in refs[:3]}, [], adds, reviewer='Pat')
    assert len([x for x in probs['fields'] if 'not hidden on the AI' in x['why']]) == 3
    decisions, add = (
        {cid(r): {'status': 'rejected'} for r in refs[:3]},
        [{'kind': 'decoration', 'target': refs[0], 'value': 'page scan'}],
    )
    assert 'reject that decision first' in core.add_entries(copy.deepcopy(ai), add, adds, reviewer='Pat')[0]['why']
    probs, _ = core.problems(R, ai, items, decisions, add, adds, reviewer='Pat')
    assert not [x for x in probs['fields'] if 'not hidden on the AI' in x['why']]
    wo = core.apply_decisions(ai, items, decisions)
    assert core.add_entries(wo, add, adds, reviewer='Pat') == []
    wo['reviewed_by'] = 'Pat'
    log = _run_apply(p, wo, tmp_path / 'out.pdf', monkeypatch)
    assert not log.get('rejected') and not log.get('artifact_refused_unreadable_page')
    assert (
        log['applied']['artifact: "page scan"'] == 4
    )  # the person's, the AI's two on pages that read well, and its small picture


def older(data):
    """review_items.json as it was written before the notes: no note, no mark, and no such decoration offered."""
    data = copy.deepcopy(data)
    data['addable'].pop('decoration')
    data['add_kinds'] = {k: v for k, v in data['add_kinds'].items() if k != 'decoration'}
    for it in data['items']:
        it['context'].pop('unreadable', None)
        it['context'].pop('notes', None)
    return data


def test_a_review_prepared_before_the_notes_gets_them_when_it_opens(tmp_path, monkeypatch):
    """234r F1: the page of an older review_items.json shows the notes and offers the hide, "Finish review" is held, and the saved answers stay."""
    p, refs, small = scans_pdf(tmp_path / '_intake')
    R = str(tmp_path / 'run')
    os.makedirs(os.path.join(R, '_audit'))
    at = lambda n: os.path.join(R, n)
    dg, ai = (
        digest_of(refs, small),
        {**hide(*refs[:2], small), 'alt': [{'obj': refs[2], 'alt': 'A table of catches by year.'}]},
    )
    core.save(at('_audit/digest.json'), dg)
    core.save(at('workorder.ai.json'), ai)
    monkeypatch.setattr(core, 'render_pages', lambda *a, **k: None)
    monkeypatch.setattr(core, 'dry_run', lambda *a, **k: {})
    new = json.loads(json.dumps(core.prepare(R, p)))
    was = older(new)
    core.save(at('review_items.json'), was)
    cid = lambda r: f'artifacts.elements:{r}'
    said = {cid(r): {'status': 'approved'} for r in (*refs[:2], small)} | {f'alt:{refs[2]}': {'status': 'approved'}}
    core.save(at('review_decisions.json'), {'reviewer': 'Pat', 'decisions': said, 'additions': []})
    data = copy.deepcopy(was)
    core.unreadable_scans_again(data, ai, dg)
    assert data == new
    core.unreadable_scans_again(data, ai, dg)
    assert data == new  # once each, also for a review prepared today
    key = lambda d: [[it['id'], it['ai']] for it in d['items']]
    assert key(data) == key(was)  # what a saved answer is matched by
    port = serving(lambda port: server.serve(R, '2026-12-24', port, open_browser=False)).port
    up(port)

    def call(path, body=None):
        q = urllib.request.Request(
            f'http://127.0.0.1:{port}{path}',
            data=body and json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
        )
        with urllib.request.urlopen(q) as r:
            return r.read().decode()

    page = call('/')
    assert (
        page.count('the only usable copy of the page') >= 5 and f'add:decoration:{refs[0]}' in page
    )  # two cards, three offered
    body = {'reviewer': 'Pat', 'decisions': said, 'additions': [], 'accept_unreviewed': True}
    r = json.loads(call('/finish', body))
    assert not r['finished'] and r['needs'] == 'invalid'
    assert {x['card'] for x in r['problems']['fields']} == {cid(r) for r in refs[:2]}
    assert core.load(at('review_decisions.json'))['decisions'] == said
    body.update(
        decisions={**said, **{cid(r): {'status': 'rejected'} for r in refs[:2]}},
        additions=[{'kind': 'decoration', 'target': r, 'value': 'page scan'} for r in refs[:2]],
    )
    r = json.loads(call('/finish', body))
    assert r.get('finished') or r['needs'] == 'gaps', r


def test_an_older_review_opens_when_its_pdf_or_record_is_gone(tmp_path):
    p, refs, small = scans_pdf(tmp_path)
    dg, ai = digest_of(refs, small), hide(*refs)
    items = core.build_items(ai, dg)
    for gone in ('intake.pdf', 'intake.json'):
        os.remove(tmp_path / gone)
        data = {'pdf': p, 'items': copy.deepcopy(items), 'addable': {}}
        core.unreadable_scans_again(data, ai, dg)
        assert data == {'pdf': p, 'items': items, 'addable': {}}


def test_the_ais_alt_text_on_such_a_page_is_marked_to_look_at(tmp_path):
    """The copy check compares with the page's own text, which is of no use here."""
    p, refs, small = scans_pdf(tmp_path)
    dg = digest_of(refs, small)
    ai = {'alt': [{'obj': r, 'alt': 'A table of catches by year.'} for r in (refs[0], refs[4])]}
    items = core.build_items(ai, dg)
    core.unreadable_scan_notes(items, core.unreadable_scans(p, dg))
    a, b = items
    assert (
        a['context']['notes'][0].endswith('Check that it describes the picture and does not copy lines of the page.')
        and not a['context'].get('unreadable')
        and not b['context'].get('notes')
    )
    assert not (core.addable({}, dg).get('decoration') or [])  # without the intake record nothing new is offered


def test_the_page_picture_group_still_leaves_these_pages_out(tmp_path):
    """233r G2: one reader of the record (sideways.kinds) for the executor, the table drafts and the pages a person may treat as text."""
    (tmp_path / 'p.png').write_bytes(b'invented')
    rec = {'ocr_layer_test': {'sideways_checked': True, 'sideways': FOUND}}
    figs = [
        {'obj': f'{p}0 0', 'page': p, 'image': 'p.png', 'single_run': True, 'looks_like_text': True}
        for p in range(1, 6)
    ]
    got = textpages.offers(figs, {p: (200, 200) for p in range(1, 6)}, rec, str(tmp_path), 's' * 64)
    why = {x['page']: x['why'] for x in got['not_offered']}
    unreadable = sideways.unreadable(rec, dict(enumerate(PAGES, 1)).get)
    assert set(unreadable) == {1, 2, 3} <= set(why) and not set(unreadable) & {o['page'] for o in got['offers']}
    assert (
        [o['page'] for o in got['offers']] == [5]
        and why[1] == 'printed sideways'
        and why[3] == 'the direction of its print is not clear'
    )


def test_the_report_lists_them(tmp_path):
    from tests.test_keptscans import report_md

    x = [{'obj': '9 0', 'page': 2, 'why': WHY['pieces'], 'label': 'page scan'}]
    md = report_md(
        tmp_path, {'artifact_refused_unreadable_page': x, 'rejected': [{'op': 'artifact 9 0', 'why': 'refused'}]}
    )
    assert (
        "Page Scans Not Hidden, Because the Page's Text May Not Be Usable (1)" in md
        and f'- **Not hidden**, PDF 2, Figure 9 0: {WHY["pieces"]}' in md
    )
    assert json.load(open(tmp_path / 'r' / 'record.json'))['apply']['artifact_refused_unreadable_page'] == x
    assert 'Page Scans Not Hidden' not in report_md(tmp_path / 'none', {'rejected': []})


# ------------------------------------------------------------------ intake keeps such a page scan as a figure (231b, 233r I1 to I3)
KINDS = {1: 'sideways', 2: 'upside_down', 3: 'pieces'}
KEPT, OLD = 'Page scans kept, text may not be usable', 'Page scans kept as figures'


def step(p, layer=(1, 2, 3, 4, 5), ocr_done=(), keep=(), found=FOUND, part='ocr_layer_test'):
    """intake.page_scans_step on the synthetic book. Returns (what it did, the record, {note: pages})."""
    rec = {'ocr_layer_test': {}, 'ocr': {}}
    rec[part] = {'sideways_checked': True, 'sideways': found}
    said = {}

    def flag(what, why, pages, check=True):
        assert not check
        said[what] = pages

    return intake.page_scans_step(p, rec, list(layer), list(ocr_done), list(keep), flag), rec, said


def left(p):
    """{page: how many figures it still has}"""
    with pikepdf.open(p) as q:
        pg = {x.obj.objgen: i for i, x in enumerate(q.pages, 1)}
        return dict(collections.Counter(pg[k.Pg.objgen] for k in q.Root.StructTreeRoot.K[0].K if str(k.S) == '/Figure'))


def test_intake_keeps_the_scan_of_a_page_whose_text_is_not_usable(tmp_path):
    """I1: not the table of numbers. I2: recorded and said apart, not as a page that holds more than text."""
    p, _, _ = scans_pdf(tmp_path)
    art, rec, said = step(p)
    ps = rec['page_scans']
    assert (
        art['pages'] == [4, 5] and art['kept_unreadable'] == KINDS and left(p) == {1: 2, 2: 1, 3: 1}
    )  # page 1 with its small picture
    assert (
        set(ps['kept_as_figure']) == {'1', '2', '3'}
        and ps['kept_text_unusable'] == {str(k): v for k, v in KINDS.items()}
        and said == {KEPT: [1, 2, 3]}
    )
    assert 'kept_by_person' not in ps and set(ps['ink_outside_text']) == set('12345') and rec['ocr'] == {}


def test_intake_without_such_a_page_records_what_it_always_did(tmp_path):
    p, _, _ = scans_pdf(tmp_path)
    art, rec, said = step(p, found=None)
    ps = rec['page_scans']
    assert (
        art['pages'] == [1, 2, 3, 4, 5]
        and not said
        and list(ps) == ['layer_pages', 'marked_decoration', 'kept_as_figure', 'ink_outside_text', 'rule', 'misfits']
        and ps['kept_as_figure'] == {}
    )


def test_intake_keeps_it_on_a_page_it_read_itself(tmp_path):
    p, _, _ = scans_pdf(tmp_path)
    art, rec, said = step(p, layer=(), ocr_done=(1, 2, 3, 4, 5), part='ocr')
    assert (
        'page_scans' not in rec
        and rec['ocr']['scan_images_marked_decoration'] == [4, 5]
        and set(rec['ocr']['scan_images_kept_as_figure']) == {'1', '2', '3'}
    )
    assert rec['ocr']['scan_images_kept_text_unusable'] == {str(k): v for k, v in KINDS.items()} == {
        str(k): v for k, v in keptscans.kept_for_text(rec).items()
    } and said == {KEPT: [1, 2, 3]}
    p, _, _ = scans_pdf(tmp_path / 'both')
    _, rec, _ = step(p, layer=(1, 4), ocr_done=(2, 3, 5))  # each page in the record of its own kind
    assert rec['page_scans']['kept_text_unusable'] == {'1': 'sideways'} and rec['ocr'][
        'scan_images_kept_text_unusable'
    ] == {'2': 'upside_down', '3': 'pieces'}


def test_a_page_a_person_kept_or_with_a_picture_keeps_its_own_reason(tmp_path):
    p, _, _ = scans_pdf(tmp_path / 'a')
    art, rec, said = step(p, keep=(1,))
    assert art['kept_by_person'] == [1] and set(art['kept_unreadable']) == {2, 3} and said == {OLD: [1], KEPT: [2, 3]}
    p, _, _ = scans_pdf(tmp_path / 'b', gray=0)
    art, rec, said = step(p)  # a dark picture on every page: more than text
    assert (
        art['pages'] == []
        and art['kept_unreadable'] == {}
        and 'kept_text_unusable' not in rec['page_scans']
        and said == {OLD: [1, 2, 3, 4, 5]}
    )


def finished(tmp_path, **k):
    """intake's result and record of the synthetic book, as intake.py leaves them in _intake/."""
    p, refs, small = scans_pdf(tmp_path / '_intake')
    _, rec, _ = step(p, **k)
    rec['result'] = {'sha256': hashlib.sha256(open(p, 'rb').read()).hexdigest()}
    json.dump(rec, open(tmp_path / '_intake' / 'intake.json', 'w', encoding='utf-8'))
    return p, refs, small


def test_the_audit_tells_the_ai_why_the_page_scan_is_there(tmp_path):
    from lib import figpasses

    def audit(p, out):
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, 'audit.py'), p, str(out)],
            env={**os.environ, 'VERAPDF': 'off'},
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr[-900:]
        return json.load(open(out / 'digest.json', encoding='utf-8'))

    p, _, small = finished(tmp_path)
    assert keptscans.from_intake(p) == {
        n: {'ink_outside_text': 0.0, 'text_unusable': k} for n, k in KINDS.items()
    }  # no `reason`: that one is a person's
    dg = audit(p, tmp_path / 'a')
    marks = {f['page']: f.get('kept_by_picture_test') for f in dg['figures'] if f['obj'] != small}
    assert (
        marks == {n: {'ink_outside_text': 0.0, 'text_unusable': k} for n, k in KINDS.items()}
        and 'Do not mark it as decoration' in dg['kept_page_scans_format']
    )
    mine = [f for f in dg['figures'] if f['obj'] != small]
    assert figpasses.context(dg, None, mine, {}, [])['kept_page_scans_format'] == dg[
        'kept_page_scans_format'
    ] and 'kept_page_scans_format' not in figpasses.context(
        dg, None, [f for f in dg['figures'] if f['obj'] == small], {}, []
    )
    rec = json.load(open(tmp_path / '_intake' / 'intake.json'))
    del rec['page_scans']['kept_text_unusable']
    json.dump(rec, open(tmp_path / '_intake' / 'intake.json', 'w'))
    dg = audit(p, tmp_path / 'b')
    assert dg['kept_page_scans_format'].endswith(
        "never copy the page's printed text into the alt text"
    )  # kept for its picture: the words as before
    assert 'kept_page_scans_format' not in figpasses.context(dg, None, dg['figures'], {}, [])


def test_the_pages_a_person_may_treat_as_text_name_the_page_not_a_person(tmp_path):
    """233r I2: with `reason` set, the group would say that a person kept the picture."""
    (tmp_path / 'p.png').write_bytes(b'invented')
    p, _, _ = finished(tmp_path)
    marks = keptscans.from_intake(p)
    rec = json.load(open(tmp_path / '_intake' / 'intake.json'))
    figs = [
        {
            'obj': f'{n}0 0',
            'page': n,
            'image': 'p.png',
            'single_run': True,
            'looks_like_text': True,
            'kept_by_picture_test': m,
        }
        for n, m in marks.items()
    ]
    why = {
        x['page']: x['why']
        for x in textpages.offers(figs, {n: (200, 200) for n in marks}, rec, str(tmp_path), 's' * 64)['not_offered']
    }
    assert why == {1: 'printed sideways', 2: 'printed sideways', 3: 'the direction of its print is not clear'}


def test_the_ais_hide_is_still_refused_after_intake_kept_it(tmp_path, monkeypatch):
    """I3: keeping the figure in intake is worth nothing unless the executor also keeps it."""
    p, refs, small = finished(tmp_path)
    log = _run_apply(p, hide(*refs[:3], small), tmp_path / 'out.pdf', monkeypatch)
    assert [x['page'] for x in log['artifact_refused_unreadable_page']] == [1, 2, 3] and left(tmp_path / 'out.pdf') == {
        1: 1,
        2: 1,
        3: 1,
    }


def test_the_report_does_not_say_that_such_a_page_holds_more_than_text(tmp_path):
    from tests.test_keptscans import report_md

    report_md(tmp_path, {'rejected': []})
    r = tmp_path / 'r'
    (r / '_intake').mkdir()

    def md(rec):
        json.dump(
            {'status': 'done', 'original': {'file': 'boats.pdf', 'pages': 5}, 'settings': {}, 'tools': {}, **rec},
            open(r / '_intake' / 'intake.json', 'w', encoding='utf-8'),
        )
        subprocess.run(
            [sys.executable, os.path.join(PIPE, 'report.py'), str(r), str(tmp_path / 'a'), '--keep'],
            check=True,
            capture_output=True,
            text=True,
        )
        return (r / 'review.md').read_text(encoding='utf-8')

    ps = {'marked_decoration': [5], 'kept_as_figure': {'1': 0.0, '2': 0.3}}
    o = {'scan_images_kept_as_figure': {'3': 0.0, '4': 0.3}}
    got = md(
        {
            'page_scans': {**ps, 'kept_text_unusable': {'1': 'sideways'}},
            'ocr': {**o, 'scan_images_kept_text_unusable': {'3': 'pieces'}},
            'flags': [{'what': KEPT, 'why': 'the note intake wrote', 'pages': [1, 3], 'check': False}],
        }
    )
    assert (
        '1 such pages kept their figure: their image holds more than text.' in got
        and 'The whole-page scan image on PDF 4 kept its figure' in got
        and f'**{KEPT}**: the note intake wrote' in got
    )
    got = md({'page_scans': ps, 'ocr': o})
    assert '2 such pages kept their figure' in got and 'scan image on PDF 3, PDF 4 kept its figure' in got
    got = md(
        {
            'page_scans': {**ps, 'kept_as_figure': {'1': 0.0}, 'kept_text_unusable': {'1': 'sideways'}},
            'ocr': {'scan_images_kept_as_figure': {'3': 0.0}, 'scan_images_kept_text_unusable': {'3': 'pieces'}},
        }
    )
    assert 'kept their figure' not in got and 'kept its figure' not in got
