"""#227: a table read from a scan, and a page picture that is only text, approved by a person on the review page (review/approvals.py) and carried
out by apply.py. From the audit to the finished PDF, on synthetic pages with invented words; no model, veraPDF off.

    python -m pytest tests/test_approvals.py -q
"""

import copy, json, os, subprocess, sys
import pikepdf, pytest
import pypdfium2 as pdfium
import scanpages as sp
from test_tablereview import state, table_of
from lib import auditrows, tablereview, textpages, workorder_check
from review import approvals, core, sessions

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T, NAME = 'add:scan_table:t-1-1', 'Kai Example'


def picture_page(path):
    """A page whose scan is a Figure and whose words are paragraphs of their own. -> the Figure's object number, as the work order writes it"""
    from PIL import Image, ImageDraw

    im = Image.new('L', (sp.W * 2, sp.H * 2), 255)
    d = ImageDraw.Draw(im)
    lines = sp.prose(40, 30)
    sp.pdf(path, [(lines, [])])
    for line in lines:
        for x, y, t in line:
            d.rectangle([2 * x + 1, 2 * y + 3, 2 * (x + 4.2 * len(t)), 2 * y + 12], fill=0)
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        pg = p.pages[0].obj
        x = p.make_stream(im.tobytes())
        x.Type, x.Subtype, x.Width, x.Height, x.ColorSpace, x.BitsPerComponent = (
            pikepdf.Name.XObject,
            pikepdf.Name.Image,
            *im.size,
            pikepdf.Name.DeviceGray,
            8,
        )
        n = sum(map(len, lines))
        st = p.Root.StructTreeRoot
        pg.Resources.XObject = pikepdf.Dictionary(Im0=x)
        pg.Contents = p.make_stream(
            f'/Figure <</MCID {n}>> BDC q {sp.W} 0 0 {sp.H} 0 0 cm /Im0 Do Q EMC\n'.encode()
            + pg.Contents.read_bytes().replace(b'/F1 8 Tf', b'3 Tr /F1 8 Tf')
        )
        f = p.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, P=st.K[0], Pg=pg, K=pikepdf.Array([n])
            )
        )
        st.K[0].K.append(f)
        st.ParentTree.Nums[1].append(f)
        p.save(path, deterministic_id=True)


def a_run(tmp_path, make, scans=None, **order):
    """A run folder as a REVIEW=1 stop leaves it."""
    (tmp_path / '_intake').mkdir()
    path = str(tmp_path / '_intake' / 'intake.pdf')
    make(path)
    rec = sp.intake(path)
    if scans:
        rec['page_scans'] = {'kept_as_figure': scans}
        (tmp_path / '_intake' / 'intake.json').write_text(json.dumps(rec))
    R = tmp_path / 'run'
    R.mkdir()
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), path, str(R / '_audit')],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr[-900:]
    core.save(
        str(R / 'workorder.ai.json'),
        {'schema': 'workorder/0.1', 'source': {'sha256': rec['result']['sha256']}, **order},
    )
    core.prepare(str(R), path)
    return R, path


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')


@pytest.fixture
def table(tmp_path, quiet):
    return a_run(tmp_path, sp.plain)


@pytest.fixture
def page(tmp_path, quiet):
    R, path = a_run(tmp_path, picture_page, {'1': 0.05})
    obj = next(iter(approvals.load(str(R))['text_pages']))
    return R, path, obj


def data_of(R):
    return core.load(str(R / 'review_items.json')), core.load(str(R / 'workorder.ai.json'))


def target(R, kind):
    (t,) = data_of(R)[0]['addable'][kind]
    return t


def choice(t, **v):
    return {'kind': t['kind'], 'target': t['target'], 'value': {'sha': t['sha'], **v}}


def order(R, adds, reviewer=NAME, decisions=None):
    d, ai = data_of(R)
    wo = core.apply_decisions(ai, d['items'], decisions or {})
    return wo, core.add_entries(wo, adds, d['addable'], reviewer)


def finish(R, adds, decisions=None, reviewer=NAME):
    d, ai = data_of(R)
    wo, refused = order(R, adds, reviewer, decisions)
    assert not refused, refused
    return core.finish(
        str(R),
        ai,
        wo,
        reviewer,
        '2026-12-18',
        'page',
        decisions=decisions or {},
        items=d['items'],
        additions=adds,
        gap_default='a test',
    )


def execute(R, path, tmp_path, wo=None):
    f = R / 'workorder.json'
    if wo is not None:
        core.save(str(f), wo)
    out = str(tmp_path / 'out.pdf')
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), path, str(f), out],
        capture_output=True,
        text=True,
        env={**os.environ, 'APPLY_TREE_CHECK': '1'},
    )
    return r, out, json.load(open(out + '.log.json')) if os.path.exists(out + '.log.json') else None


def same_page(a, b):
    for x, y in zip(pdfium.PdfDocument(a), pdfium.PdfDocument(b)):
        assert (
            x.render(scale=2).to_pil().tobytes() == y.render(scale=2).to_pil().tobytes()
            and x.get_textpage().get_text_range() == y.get_textpage().get_text_range()
        )


def tags(path, name):
    with pikepdf.open(path) as p:
        out, todo = 0, [p.Root.StructTreeRoot.K]
        while todo:
            k = todo.pop()
            if isinstance(k, pikepdf.Array):
                todo += list(k)
            elif isinstance(k, pikepdf.Dictionary) and '/S' in k:
                out += str(k.S) == '/' + name
                todo += [k.K] if '/K' in k else []
        return out


# ---- nothing happens without a person
def test_an_offer_nobody_chose_changes_nothing(table, tmp_path):
    R, path = table
    v = finish(R, [])
    wo = core.load(str(R / 'workorder.json'))
    assert 'tables_from_scans' not in wo and v['changes'] == []
    assert v['approvals'] == {'tables': {'offered': 1, 'built': [], 'left': [1]}}
    r, out, log = execute(R, path, tmp_path)
    assert r.returncode == 0, r.stderr
    assert tags(out, 'Table') == 0 and 'tables_from_scans' not in log


def test_the_ai_can_approve_neither(table):
    R, _ = table
    digest = core.load(str(R / '_audit' / 'digest.json'))
    t = target(R, 'scan_table')
    seal = {'sha': t['sha'], 'offer': t['offer'], 'approved': {'by': 'the model', 'on': '2026-12-18'}}
    wo = {
        'source': {},
        'tables_from_scans': [{'id': 't-1-1', 'page': 1, 'header_rows': 1, 'header_cols': 1, **seal}],
        'text_pages': [{'obj': '9 0', **seal}],
    }
    dropped = workorder_check.check(wo, digest, set(), set())
    assert sorted(d['where'] for d in dropped) == ['tables_from_scans', 'text_pages'] and set(wo) == {'source'}


# ---- one approved table
def test_an_approved_table_is_built_and_the_page_stays_as_it_was(table, tmp_path):
    R, path = table
    t = target(R, 'scan_table')
    v = finish(R, [choice(t, header_rows=1, header_cols=1)])
    (b,) = v['approvals']['tables']['built']
    assert (
        (b['page'], b['header_rows'], b['header_cols'], b['by']) == (1, 1, 1, NAME)
        and b['on']
        and v['approvals']['tables']['left'] == []
    )
    assert v['changes'] == [
        {'where': 'tables_from_scans', 'change': 'added', 'person': {'page': 1, 'header_rows': 1, 'header_cols': 1}}
    ] and 'Lahaina' not in json.dumps(v)  # not the book's words
    r, out, log = execute(R, path, tmp_path)
    assert r.returncode == 0, r.stderr
    assert not log['rejected'] and not log['failed'], (log['rejected'], log['failed'])
    (done,) = log['tables_from_scans']['built']
    assert (done['rows'], done['cols'], done['by']) == (7, 4, NAME)
    same_page(path, out)
    got = table_of(out)
    assert [c[0] for c in got[0]] == ['TH'] * 4 and [(c[0], c[1]) for c in got[3]] == [
        ('TH', 'Lahaina'),
        ('TD', '240'),
        ('TD', '31'),
        ('TD', '4.0'),
    ]
    with pikepdf.open(out) as p:
        assert state(p)[1] == []


def test_the_persons_own_headers_are_built(table, tmp_path):
    R, path = table
    finish(R, [choice(target(R, 'scan_table'), header_rows=1, header_cols=0)])
    _, out, _ = execute(R, path, tmp_path)
    assert [c[0] for c in table_of(out)[3]] == ['TD'] * 4


@pytest.mark.parametrize(
    'change, why',
    [
        ({'sha': '0' * 64}, 'has changed since'),
        ({'header_rows': 0, 'header_cols': 0}, 'at least one header'),
        ({'header_rows': 9}, 'from 0 to'),
        ({'header_rows': '1'}, 'whole numbers'),
        ({'header_rows': True}, 'whole numbers'),
    ],
)
def test_a_choice_that_does_not_fit_is_refused_with_its_reason(table, change, why):
    R, _ = table
    t = target(R, 'scan_table')
    wo, refused = order(R, [choice(t, **{'header_rows': 1, 'header_cols': 1, **change})])
    assert 'tables_from_scans' not in wo and refused[0]['id'] == T and why in refused[0]['why']
    d, ai = data_of(R)
    (f,) = core.problems(
        str(R), ai, d['items'], {}, [choice(t, **{'header_rows': 1, 'header_cols': 1, **change})], d['addable'], NAME
    )[0]['fields']
    assert f['card'] == T and not f['fix'].endswith('..')


def test_who_approved_is_never_taken_from_the_page(table):
    R, _ = table
    wo, _ = order(
        R,
        [
            choice(
                target(R, 'scan_table'),
                header_rows=1,
                header_cols=1,
                by='Somebody Else',
                on='2001-01-01',
                approved={'by': 'Somebody Else'},
            )
        ],
    )
    (it,) = wo['tables_from_scans']
    assert it['approved']['by'] == NAME and 'Somebody' not in json.dumps(it)


@pytest.mark.parametrize('what', ['word', 'picture', 'file', 'gone'])
def test_evidence_that_changed_since_is_not_believed(table, what):
    R, _ = table
    adds = [choice(target(R, 'scan_table'), header_rows=1, header_cols=1)]
    wo, refused = order(R, adds)
    assert not refused
    f = R / '_audit' / tablereview.FILE
    d = json.loads(f.read_text())
    if what == 'word':
        d['offers'][0]['rows'][1][0]['text'] = 'Hilo'
        f.write_text(json.dumps(d))
    if what == 'picture':
        (R / '_audit' / d['offers'][0]['crop']).write_bytes(b'another picture')
    if what == 'file':
        d['offers'][0]['source'] = '0' * 64
        f.write_text(json.dumps(d))
    if what == 'gone':
        f.unlink()
    (gone,) = core.check(str(R), wo)
    assert gone['where'] == 'tables_from_scans' and 'offer' not in gone['item'] and 'tables_from_scans' not in wo


# ---- the executor looks again on its own
def approved(R):
    return order(R, [choice(target(R, 'scan_table'), header_rows=1, header_cols=1)])[0]


@pytest.mark.parametrize(
    'break_, why',
    [
        (lambda it: it['approved'].update(by=' '), 'no person approved it'),
        (lambda it: it.pop('approved'), 'no person approved it'),
        (lambda it: it.pop('offer'), 'what was approved'),
        (lambda it: it['offer']['rows'][1][0].update(text='Hilo'), 'has changed since'),
        (
            lambda it: (it['offer'].update(source='0' * 64), it.update(sha=tablereview.sha(it['offer']))),
            'another version',
        ),
        (lambda it: it.update(header_rows=0, header_cols=0), 'at least one header'),
    ],
)
def test_the_executor_refuses_an_approval_that_does_not_hold(table, tmp_path, break_, why):
    R, path = table
    wo = approved(R)
    break_(wo['tables_from_scans'][0])
    r, out, log = execute(R, path, tmp_path, wo)
    assert r.returncode == 0, r.stderr
    assert (
        why in log['tables_from_scans']['refused'][0]['why']
        and why in log['rejected'][0]['why']
        and tags(out, 'Table') == 0
    )
    same_page(path, out)


def test_a_table_that_could_never_be_built_is_not_offered(tmp_path, quiet):
    d = data_of(a_run(tmp_path, sp.beside_prose)[0])[0]
    assert 'scan_table' not in d['addable'] and 'reading order' in d['not_offered']['tables'][0]['why']


def test_a_table_another_decision_changed_first_is_left_as_that_decision_left_it(table, tmp_path):
    R, path = table
    wo = approved(R)
    row = wo['tables_from_scans'][0]['offer']['rows'][2]
    run = row[1]['runs'][0][1]
    with pikepdf.open(path) as p:
        e = p.Root.StructTreeRoot.ParentTree.Nums[1][run]
        line = f'{e.objgen[0]} {e.objgen[1]}'
    wo['actual_text'] = [{'obj': line, 'text': ' '.join(c['text'] for c in row).upper()}]
    alone = {k: v for k, v in wo.items() if k != 'tables_from_scans'}
    r, out, log = execute(R, path, tmp_path, alone)
    assert r.returncode == 0 and not log.get('rejected'), r.stderr
    flat = lambda p: ([x[:3] for x in state(p)[0]], state(p)[1])
    with pikepdf.open(out) as p:
        before = flat(p)
    r, out, log = execute(R, path, tmp_path, wo)
    assert r.returncode == 0, r.stderr
    assert (
        log['tables_from_scans']['built'] == []
        and 'its own spoken text' in log['tables_from_scans']['refused'][0]['why']
        and tags(out, 'Table') == 0
    )
    with pikepdf.open(out) as p:
        assert flat(p) == before and any(
            '/ActualText' in x for x in p.objects if isinstance(x, pikepdf.Dictionary)
        )  # placed on its word by a later step, not lost
    same_page(path, out)


def test_a_language_tag_lands_on_its_word_inside_the_table(table, tmp_path):
    R, path = table
    wo = approved(R)
    cell = wo['tables_from_scans'][0]['offer']['rows'][2][0]
    run = cell['runs'][0][1]
    form = {
        'form': cell['text'],
        'key': 'k0',
        'group': 'unknown',
        'class': ['unknown'],
        'lang': 'haw',
        'confidence': 'high',
        'evidence': 'a place name',
        'tag': True,
    }
    wo['language_parts'] = {'version': 2, 'forms': [form], 'parts': [[1, run, 0, len(cell['text']) - 1, 0]]}
    r, out, log = execute(R, path, tmp_path, wo)
    assert r.returncode == 0, r.stderr
    assert (
        len(log['tables_from_scans']['built']) == 1
        and not log['language_parts'].get('refused')
        and tags(out, 'Table') == 1
    )
    with pikepdf.open(out) as p:
        e = p.Root.StructTreeRoot.ParentTree.Nums[1][run]
        assert str(e.Lang) == 'haw'
        up = e
        while str(up.S) not in ('/TH', '/TD'):
            up = up.P
        assert str(up.P.S) == '/TR'
    same_page(path, out)


def test_a_heading_taken_into_the_table_is_not_retyped_afterwards(table, tmp_path):
    R, path = table
    digest = core.load(str(R / '_audit' / 'digest.json'))
    wo = approved(R)
    runs = {tuple(m) for row in wo['tables_from_scans'][0]['offer']['rows'] for c in row for m in c['runs']}
    with pikepdf.open(path) as p:
        inside = next(x[3][1].objgen for x in state(p)[0] if x[1:3] in runs)
    wo['retype'] = [{'obj': f'{inside[0]} {inside[1]}', 'type': 'H2', 'why': 'a test'}]
    _, out, log = execute(R, path, tmp_path, wo)
    assert (
        any('table a person approved' in x['why'] for x in log['rejected'])
        and log['tables_from_scans']['built']
        and tags(out, 'H2') == 0
        and digest
    )


def test_only_one_call_builds_a_table_and_the_kept_index_is_stale_around_it():
    import ast
    import pipesrc

    calls = [
        (f, n)
        for text in pipesrc.MODULES.values()
        if 'tablereview' in text
        for f in ast.walk(pipesrc.parsed(text))
        if isinstance(f, ast.FunctionDef)
        for n in ast.walk(f)
        if isinstance(n, ast.Call) and ast.unparse(n.func) in ('tablereview.build', 'tablespan.build')
    ]
    # lib/tablespan.py builds a table over several pages part by part, and is called at the same place
    calls = [(f, n) for f, n in calls if f.name != 'build']
    checks = [(f, n) for f, n in calls if any(k.arg == 'only_check' and k.value.value is True for k in n.keywords)]
    assert {f.name for f, _ in checks} == {'_refusal'}  # which changes nothing
    calls = [x for x in calls if x not in checks]
    assert [(f.name, ast.unparse(n.func)) for f, n in calls] == [
        ('op_tables_from_scans', 'tablespan.build'),
        ('op_tables_from_scans', 'tablereview.build'),
    ]
    f = calls[0][0]
    t = next(n for n in ast.walk(f) if isinstance(n, ast.Try) and calls[0][1] in ast.walk(n))
    assert calls[1][1] in ast.walk(t)
    assert [ast.unparse(x) for x in t.finalbody] == ['run.TREE_V += 1']
    assert [ast.unparse(h.type) for h in t.handlers] == [
        'Exception'
    ]  # no error is an ordinary refusal once build() may have written
    assert ast.unparse(t.handlers[0].body[0]).startswith('sys.exit(')
    (loop,) = [n for n in f.body if isinstance(n, ast.For)]
    assert ast.unparse(loop.body[loop.body.index(t) - 1]) == 'run.TREE_V += 1'


# ---- pages treated as text
def test_a_page_treated_as_text_loses_its_picture_tag_and_keeps_its_words(page, tmp_path):
    R, path, obj = page
    assert tags(path, 'Figure') == 1
    v = finish(R, [choice(target(R, 'text_page'))])
    assert (
        v['approvals']['text_pages']['as_text'][0]['by'] == NAME
        and v['approvals']['text_pages']['left'] == []
        and 'gaps' not in v
        or not [g for g in v['gaps'] if g['id'] == 'figures_without_alt']
    )
    r, out, log = execute(R, path, tmp_path)
    assert r.returncode == 0, r.stderr
    assert [x['page'] for x in log['text_pages']['as_text']] == [1] and not log['rejected'] and not log['failed'], (
        log['rejected'],
        log['failed'],
    )
    assert tags(out, 'Figure') == 0 and tags(out, 'P') == tags(path, 'P')
    same_page(path, out)
    with pikepdf.open(path) as a, pikepdf.open(out) as b:
        assert (
            len(state(a)[0]) == len(state(b)[0]) + 1 and state(b)[1] == []
        )  # every word is still read; only the picture is gone


def test_a_page_left_alone_keeps_its_picture(page, tmp_path):
    R, path, _ = page
    v = finish(R, [])
    assert v['approvals']['text_pages'] == {'offered': 1, 'as_text': [], 'left': [1]}
    _, out, _ = execute(R, path, tmp_path)
    assert tags(out, 'Figure') == 1


def test_a_page_whose_words_were_hidden_meanwhile_keeps_its_picture(page, tmp_path):
    R, path, _ = page
    wo, _ = order(R, [choice(target(R, 'text_page'))])
    (it,) = wo['text_pages']
    it['offer']['text_words'] *= 2
    it['sha'] = textpages.sha(it['offer'])  # twice as many words when it was offered
    _, out, log = execute(R, path, tmp_path, wo)
    assert (
        log['text_pages']['as_text'] == []
        and 'words on this page can still be read' in log['text_pages']['refused'][0]['why']
        and tags(out, 'Figure') == 1
    )


def test_the_ais_description_goes_with_the_picture(page):
    R, _, obj = page
    d, ai = data_of(R)
    ai.update(alt=[{'obj': obj, 'alt': 'A page'}], artifacts={'elements': [{'obj': obj, 'label': 'x'}]})
    wo = copy.deepcopy(ai)
    assert (
        core.add_entries(wo, [choice(target(R, 'text_page'))], d['addable'], NAME) == []
        and 'alt' not in wo
        and wo['artifacts']['elements'] == []
        and wo['text_pages'][0]['obj'] == obj
    )


def test_a_description_a_person_gave_is_never_dropped_in_silence(page):
    R, _, obj = page
    d, ai = data_of(R)
    t = target(R, 'text_page')
    adds = [choice(t), {'kind': 'alt', 'target': obj, 'value': 'A page of the book'}]
    wo, refused = order(R, adds)
    assert (
        [r['id'] for r in refused] == [f'add:text_page:{obj}'] and 'text_pages' not in wo and wo['alt'][0]['obj'] == obj
    )  # one the person added
    items = [
        {
            'id': f'alt:{obj}',
            'kind': 'Alt text',
            'key': 'alt',
            'loc': ['alt', 0],
            'ai': {'obj': obj, 'alt': 'A page'},
            'edit': 'text',
            'field': 'alt',
            'context': {},
        }
    ]
    ai['alt'] = [{'obj': obj, 'alt': 'A page'}]
    for status, n in (
        ('approved', 1),
        ('changed', 1),
        ('rejected', 0),
        (None, 0),
    ):  # one the person accepted on its card
        got = core.problems(
            str(R),
            ai,
            items,
            {f'alt:{obj}': {'status': status, 'value': 'A page, changed'}},
            [choice(t)],
            d['addable'],
            NAME,
        )[0]['conflicts']
        assert len(got) == n and all(x['cards'] == [f'alt:{obj}', f'add:text_page:{obj}'] for x in got), (status, got)


# ---- what is kept for a second review, and what the report still lists
def test_the_offers_and_their_pictures_are_kept_for_another_review(table, tmp_path):
    R, path = table
    sessions.keep_audit(str(R), str(R / '_audit'), core.load(str(R / 'workorder.ai.json')), path)
    kept = approvals.load(str(R / 'reviews'))
    assert list(kept['tables']) == ['t-1-1'] and not kept['stale']
    assert kept['tables'] == approvals.load(str(R))['tables']


@pytest.mark.parametrize('kind, name', [('tables', 'table'), ('text_pages', 'page')])
def test_the_offers_outlast_every_later_review(request, kind, name):
    """The pictures of the figures are drawn again for each review. The one that an approval covers is not, so it stays when a review ends."""
    R, path = request.getfixturevalue(name)[:2]
    sessions.keep_audit(str(R), str(R / '_audit'), core.load(str(R / 'workorder.ai.json')), path)
    first = approvals.load(str(R / 'reviews'))
    assert first[kind] and not first['stale']
    drawn = R / 'reviews' / '_audit' / 'figures' / 'p001_99.png'
    for _review in range(2):
        drawn.write_bytes(b'a figure of the open review')
        sessions.tidy_open(str(R))
        assert not drawn.exists() and approvals.load(str(R / 'reviews')) == first


def test_the_name_of_an_approval_is_that_of_the_press(table):
    R, _ = table
    press = {**choice(target(R, 'scan_table'), header_rows=1, header_cols=1), 'by': 'Kim'}
    wo, refused = order(R, [press], 'Lee')
    assert not refused and wo['tables_from_scans'][0]['approved']['by'] == 'Kim'
    adds = approvals.addable(approvals.load(str(R)), approvals.before(wo))
    who = (
        lambda a: (new := {}, core.add_entries(new, [a], adds, 'Noe')) and new['tables_from_scans'][0]['approved']['by']
    )
    assert who(press) == who({**press, 'by': ''}) == 'Kim' and who({**press, 'by': 'Noe'}) == 'Noe'


def test_the_name_of_a_page_treated_as_text_is_that_of_the_press(page):
    R, _, _ = page
    press = {**choice(target(R, 'text_page')), 'by': 'Kim'}
    wo, refused = order(R, [press], 'Lee')
    assert not refused and wo['text_pages'][0]['approved']['by'] == 'Kim'
    adds = approvals.addable(approvals.load(str(R)), approvals.before(wo))
    new = {}
    assert core.add_entries(new, [press], adds, 'Noe') == [] and new['text_pages'][0]['approved']['by'] == 'Kim'


def test_the_page_stores_the_name_with_each_approval():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert [
        page.split(f"kind: '{k}', target: ")[1].split('\n')[0].count('by: state.reviewer.trim()')
        for k in ('scan_table', 'text_page', 'language_form')
    ] == [1, 1, 1]


def test_an_earlier_approval_keeps_its_own_name_unless_the_choice_changes(table):
    R, _ = table
    wo, _ = order(R, [choice(target(R, 'scan_table'), header_rows=1, header_cols=1)], 'Noe First')
    wo['tables_from_scans'][0]['approved']['on'] = '2026-12-01'
    was = approvals.before(wo)
    assert list(was) == [T]
    adds = approvals.addable(approvals.load(str(R)), was)
    (t,) = adds['scan_table']
    for cols, by in ((1, {'by': 'Noe First', 'on': '2026-12-01'}), (0, None)):
        new = {}
        assert core.add_entries(new, [choice(t, header_rows=1, header_cols=cols)], adds, NAME) == []
        got = new['tables_from_scans'][0]['approved']
        assert got == by if by else got['by'] == NAME and got['on'] != '2026-12-01'


def test_the_report_no_longer_lists_what_a_person_settled(
    table,
    page_digest={
        'figures': [
            {'obj': '5 0', 'page': 2, 'looks_like_text': True},
            {'obj': '6 0', 'page': 3, 'looks_like_text': True},
        ]
    },
):
    R, _ = table
    digest = core.load(str(R / '_audit' / 'digest.json'))
    names = lambda dg, log: {f['name']: f for f in auditrows.findings(dg, {}, log, lambda ps: str(ps))}
    (e,) = digest['scan_tables']
    assert auditrows.TABLES in names(digest, {}) and auditrows.TABLES not in names(
        digest,
        {'tables_from_scans': {'built': [{'page': 1, 'caption': e.get('caption'), 'cols': e['cols']}], 'refused': []}},
    )
    assert auditrows.TABLES in names(
        digest, {'tables_from_scans': {'built': [], 'refused': [{'page': 1, 'why': 'x'}]}}
    ) and digest['scan_tables'] == [e]
    (left,) = names(page_digest, {'text_pages': {'as_text': [{'page': 2, 'obj': '5 0'}]}})[auditrows.TEXT_PAGES][
        'lines'
    ]
    assert left[1] == [3]


def test_review_md_says_what_was_done_not_only_what_was_approved():
    who = {'by': 'Ana Reyes', 'on': '2026-12-18'}
    ps = lambda xs: 'PDF ' + ', '.join(map(str, xs))
    t = lambda p: {'page': p, 'header_rows': 1, 'header_cols': 2, **who}
    rec = {
        'tables': {'offered': 4, 'built': [t(2), t(3)], 'left': [8, 9]},
        'text_pages': {'offered': 2, 'as_text': [{'page': 5, **who}, {'page': 6, **who}], 'left': []},
    }
    md = '\n'.join(
        approvals.said(
            rec,
            {
                'tables_from_scans': {'built': [t(2)], 'refused': [{'page': 3, 'why': 'a row is missing'}]},
                'text_pages': {'as_text': [{'page': 5, **who}], 'refused': []},
            },
            ps,
            str,
        )
    )
    assert (
        '4 offered, 1 built' in md
        and 'PDF 2: approved by Ana Reyes on 2026-12-18, with 1 header row and 2 header columns.' in md
    )
    assert (
        'PDF 3: approved, but not done: a row is missing.' in md
        and 'PDF 8, 9: left as ordinary text: not approved.' in md
    )
    assert (
        '2 offered, 1 treated as text' in md
        and '1 approval more was given, and the record does not say that it was carried out.' in md
        and 'PDF 6' not in md
    )
    assert not any(w in md for w in (' we ', 'None', 'unknown'))


def test_a_new_warning_ends_an_approval_given_before_it(table):
    """The same words and places with one more "(check)" is something the person hasn't seen: not added, dropped by the check, and no earlier name is kept."""
    R, _ = table
    t = target(R, 'scan_table')
    old = choice(t, header_rows=1, header_cols=1)
    wo, refused = order(R, [old])
    assert not refused
    was = copy.deepcopy(wo)
    f = R / '_audit' / tablereview.FILE
    d = json.loads(f.read_text())
    d['offers'][0]['rows'][1][1]['uncertain'] = (
        'Most numbers in this column have a decimal point, and this one has none.'
    )
    f.write_text(json.dumps(d))
    (gone,) = core.check(str(R), wo)
    assert gone['why'] == approvals.AGAIN and 'tables_from_scans' not in wo
    (now,) = approvals.addable(approvals.load(str(R)), approvals.before(was))['scan_table']
    assert now['sha'] != t['sha'] == now['earlier']['sha']
    new = {}
    assert approvals.add(new, now, old['value'], NAME) == approvals.AGAIN and new == {}
    assert (
        approvals.add(new, now, {**old['value'], 'sha': now['sha']}, 'Lei Example') is None
        and new['tables_from_scans'][0]['approved']['by'] == 'Lei Example'
    )


def test_a_page_opens_at_a_size_that_shows_small_print(page):
    """GET /review_pages/large_<nnn>.png: the page at 200 dpi, for a page opened larger. Only this PDF's pages, and only from the review page's own address.
    The page no longer opens in a tab of its own. This review was prepared when a section still had its older name: the page shows today's."""
    import http.client, io, time
    from PIL import Image
    from ports import serving
    from test_review_draft import call
    from review import server

    R, path, _ = page
    data = data_of(R)[0]
    data['groups']['4'] = 'Rules that can hide text'
    core.save(str(R / 'review_items.json'), data)
    th = serving(lambda port: server.serve(str(R), '2026-12-18', port, open_browser=False))
    port = th.port
    for _ in range(100):
        try:
            if call(port, '/draft')[0] == 200:
                break
        except OSError:
            time.sleep(0.1)
    shown = str(call(port, '/')[1])
    assert 'Screen reader exclusions' in shown and 'Rules that can hide text' not in shown
    big = Image.open(io.BytesIO(call(port, '/review_pages/large_001.png')[1]))
    small = Image.open(io.BytesIO(call(port, '/review_pages/page_001.png')[1]))
    assert abs(big.width - sp.W * 200 / 72) < 2 and big.width > 2.5 * small.width
    assert [
        call(port, p)[0]
        for p in (
            '/whole_page/1',
            '/review_pages/large_000.png',
            '/review_pages/large_001.png/../2',
            '/review_pages/large_002.png',
            '/review_pages/large_1.png',
        )
    ] == [404] * 5
    c = http.client.HTTPConnection('127.0.0.1', port)
    c.request('GET', '/review_pages/large_001.png', headers={'Host': 'example.org'})
    assert c.getresponse().status == 403
    assert (
        json.loads(
            call(
                port,
                '/finish',
                {
                    'reviewer': NAME,
                    'decisions': {},
                    'additions': [],
                    'accept_unreviewed': True,
                    'gaps_ack': {'h1': 'a test'},
                },
            )[1]
        )
        is not None
    )
    th.join(20)


def test_a_very_large_page_is_drawn_smaller(tmp_path):
    from PIL import Image

    with pikepdf.new() as p:
        p.add_blank_page(page_size=(3600, 2400))
        p.save(tmp_path / 'map.pdf')
    core.render_pages(str(tmp_path / 'map.pdf'), [1], str(tmp_path / 'r'), scale=200 / 72, name='large', longest=4500)
    assert Image.open(tmp_path / 'r' / 'large_001.png').size == (4500, 3000)


def test_pages_are_selected_one_by_one_and_each_opens_larger():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('function renderTextPages()') : page.index('function approvalsLine()')]
    assert (
        'data-tp="all"' not in page
        and "'all'" not in part
        and 'Select all' not in part
        and part.count('tpPicked.add(') == 1
        and part.count("opens(p + ', the page as scanned')") == 1
    )  # waiting, approved and finished
    assert (
        '/whole_page/' not in page
        and page.count('data-tp="none"') == 1
        and 'Clear selection' in part
        and "'Keep as a picture" in page.replace('"', "'")
    )


def test_parts_of_a_reading_that_were_not_attached_are_only_shown():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[
        page.index('function unplacedBlock()') : page.index('// #227: findings for a person, every page listed')
    ]
    assert (
        "if (!us.length) return '';" in part
        and not any(w in part for w in ('<input', '<button', 'fetch(', 'cjk-draft-ok', 'persist('))
        and part[: part.index('\n}')].count('esc(t)') == 2
        and 'esc(l.chars)' in part
        and '[not attached: ' in part
    )
    assert (
        'pdfPage(' in part and 'function pdfPage(' in page and 'const pdfPage' not in page
    )  # the OCR section is drawn before a const further down exists


def test_the_page_approves_one_table_at_a_time_and_starts_with_nothing_chosen():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    part = page[page.index('const SCANT = ') : page.index('let tpPicked')]
    assert (
        part.count('state.additions.push(') == 1
        and "kind: 'scan_table', target: t.target" in part
        and 'SCANT.forEach(t => {' in part
    )  # the one push is for the table whose button was selected
    assert 'data-st="all"' not in page and not any(
        w in page.lower() for w in ('build all', 'build these tables', 'approve all tables')
    )
    assert (
        'let tpPicked = new Set(), tpAsking = false, tpPage = 1;' in page and "if (what === 'yes') {" in page
    )  # pages: none ticked, and a second step that confirms
    assert page.count('if (!state.reviewer.trim()) return needName();') >= 2
    assert 'a value that is not the one printed' in page.lower() and 'In any doubt, select "Leave as it is"' in page
