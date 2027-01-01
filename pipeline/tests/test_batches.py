"""test_batches.py: batches from the home page (#45, webapp/batches.py, batch.js's markup): the book list batch_api.sh reads,
names unique per book, one free estimate job per book, the batch's state and Spend (test mode: FROM=, no paid call), the
side column, and the Home links on the review page (stage 5). No book, no model.

    python -m pytest tests/test_batches.py -q
"""

import os, re, sys, json
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import booklist, costs  # noqa: E402
from webapp import batches as BT, batchlist as BL, jobs, books as BK  # noqa: E402
from test_webapp import setup, settings  # noqa: E402,F401
from test_webapp_home import pdf_bytes  # noqa: E402
from test_spend import run_folder  # noqa: E402


def books(t, names):
    for n in names:
        (t / 'uploads' / n).write_bytes(pdf_bytes(1, None) + n.encode())


def refill(setup):
    """The three PDFs in the upload list (again: a batch moves its PDFs into its own folders, R17)."""
    for d in ('a', 'b'):
        (setup / 'uploads' / d).mkdir(exist_ok=True)
    (setup / 'uploads' / 'a' / 'Book One.pdf').write_bytes(pdf_bytes(1) + b'a')
    (setup / 'uploads' / 'b' / 'Book One.pdf').write_bytes(pdf_bytes(2) + b'b')
    (setup / 'uploads' / 'two.pdf').write_bytes(pdf_bytes(3) + b'c')


@pytest.fixture
def two(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    return setup


def test_start_writes_the_book_list_and_one_estimate_per_book(two):
    s = settings(two, test_batch_from='v8-p7a')
    keys = [b['key'] for b in BK.listing(s)]
    js = BT.start(s, [], keys, 'b1')
    lines = [l.rstrip('\n') for l in open(BT.list_path(s, 'b1'), encoding='utf-8') if not l.startswith('#')]
    names = [l.split(' ', 1)[0] for l in lines]
    assert sorted(names) == ['Book_One', 'Book_One-2', 'two'] and all(
        os.path.isabs(l.split(' ', 1)[1]) for l in lines
    )  # unique, absolute
    assert [j['kind'] for j in js] == ['batch-estimate'] * 3 and all(
        j['env_set']['ESTIMATE'] == '1' and j['env_set']['RUN_DIR'].endswith(j['run'].split('/')[-1]) for j in js
    )
    assert all(
        j['argv'][1:2] == ['run_api.sh'] and j['argv'][4] == 'b1' and 'AUTO' not in j['env'] for j in js
    )  # batch_api.sh's own estimate command
    assert json.load(open(BT.meta_path(s, 'b1')))['langs'] == {} and all(
        j['env_set'] == {'ESTIMATE': '1', 'ASK_LANG': '1', 'RUN_DIR': j['dir']} for j in js
    )
    refill(two)
    j2 = BT.start(s, [], keys, 'b1')  # a name that is taken: "_2" (never "-2")
    assert j2[0]['run'].startswith('batches/b1_2/') and j2[0]['argv'][4] == 'b1_2'
    refill(two)
    with pytest.raises(ValueError, match='two or more'):
        BT.start(s, [], keys[:1], 'b2')
    with pytest.raises(ValueError, match='Enter a name'):
        BT.start(s, [], keys, '   ')  # P10: required


def test_plain_batch_names_and_the_cap(two):
    """Patrick, 2026-11-06: staff type a plain name; the label is derived and the plain name is the app's only. Two names
    that fold to the same label get "_2". New Batch refuses more than max_books_per_batch."""
    from webapp import names as NM

    s = settings(two, test_batch_from='v8-p7a')
    keys = [b['key'] for b in BK.listing(s)]
    a = BT.start(s, [], keys, 'Café books, spring!')[0]['run'].split('/')[1]
    refill(two)
    b = BT.start(s, [], keys, 'Cafe books spring')[0]['run'].split('/')[1]
    assert a == 'Cafe-books-spring' and b == 'Cafe-books-spring_2'
    assert NM.batch_name(s, a) == 'Café books, spring!' and NM.batch_name(s, b) == 'Cafe books spring'
    assert 'Café' not in open(BT.list_path(s, a), encoding='utf-8').read()  # never in a path or a command
    refill(two)
    c = BT.start(s, [], keys, '日本語')[0]['run'].split('/')[1]
    assert c.startswith('batch-20') and NM.batch_name(s, c) == '日本語'  # nothing left: the date
    refill(two)
    s2 = settings(two, max_books_per_batch=2)
    with pytest.raises(ValueError, match='A batch can hold up to 2 PDFs. Split them into two batches.'):
        BT.start(s2, [], keys, 'x')


def test_a_path_with_list_marks_is_refused(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    (setup / 'uploads' / 'x#1.pdf').write_bytes(pdf_bytes(1) + b'1')
    (setup / 'uploads' / 'y.pdf').write_bytes(pdf_bytes(1) + b'2')
    s = settings(setup)
    with pytest.raises(ValueError, match='file name a batch'):
        BT.start(s, [], [b['key'] for b in BK.listing(s)], 'b1')


def ready_batch(t, s):
    """A batch whose two books have their estimates (synthetic run.json), as the app's estimate jobs leave them."""
    keys = [b['key'] for b in BK.listing(s)][:2]
    js = BT.start(s, [], keys, 'bb')
    for j in js:
        jobs.update(s['jobs'], j['id'], status='done', exit=0)
        name = j['run'].split('/')[-1]
        run_folder(t, name='batches', label=f'bb/{name}', worst=0.6)
    return keys


def test_state_and_test_mode_spend(two):
    s = settings(two, test_batch_from='v8-p7a')
    ready_batch(two, s)
    st = BT.state(s, 'bb')
    assert (
        st['phase'] == 'ready'
        and st['spend'] == {'ok': True, 'why': None, 'code': None}
        and st['totals']['ceiling_usd'] == 1.2
        and st['test']
    )
    assert [b['status'] for b in st['books']] == ['Estimate Ready'] * 2 and sorted(b['file'] for b in st['books']) == [
        'Book One.pdf',
        'two.pdf',
    ]
    R = two / 'runs' / 'batches' / 'bb' / st['books'][0]['name'] / 'run.json'
    run = json.loads(R.read_text())
    assert not (st['totals']['expected'] or {}).get('earlier_model')
    R.write_text(
        json.dumps(
            {
                **run,
                'estimate': {
                    **run['estimate'],
                    'expected': {'usd': 0.3, 'low': 0.2, 'high': 0.4, 'earlier_model': True},
                },
            }
        )
    )
    said = BT.state(s, 'bb')
    assert said['totals']['expected'] == {
        'usd': 0.3,
        'books': 1,
        'of': 2,
        'earlier_model': True,
    }  # one PDF's borrowed figure marks the sum (#227)
    assert (said['fingerprint'], said['totals']['ceiling_usd']) == (
        st['fingerprint'],
        st['totals']['ceiling_usd'],
    )  # and changes no limit
    with pytest.raises(ValueError, match='changed since'):
        BT.spend(s, 'bb', {'fingerprint': 'x'})
    j = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    assert j['kind'] == 'batch' and j['paid'] and j['run'] == 'batches/bb' and 'slots' not in j
    assert j['env_set'] == {'AUTO': '1', 'FROM': 'v8-p7a', 'JOBS': '10', 'REVIEW': '1'} and j['argv'] == [
        'bash',
        'batch_api.sh',
        'bb',
        '--list-sha256=' + BL.fingerprint(s, 'bb'),
        '--pdfs-sha256=' + booklist.content_fingerprint(BT.list_path(s, 'bb')),
        BT.list_path(s, 'bb'),
    ]


def test_real_spend_binds_the_total_and_each_call(two):
    s = settings(two)
    ready_batch(two, s)
    st = BT.state(s, 'bb')
    j = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    e = j['env_set']
    assert (
        e['BATCH_MAX_USD'] == '1.21'
        and e['MAX_USD'] == '0.61'
        and e['MODEL'].startswith('anthropic/')
        and 'FROM' not in e
    )


def test_over_the_batch_limit_shows_no_spend(two):
    s = settings(two, limits={'per_batch_usd': 1.0})
    ready_batch(two, s)
    st = BT.state(s, 'bb')
    assert st['spend']['ok'] is False and 'limit of $1.00 per batch' in st['spend']['why']
    with pytest.raises(ValueError):
        BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})


def test_side_column_markup(two):
    s = settings(two, test_batch_from='v8-p7a')
    ready_batch(two, s)
    n = BT.nav(s, 'bb', current='Book_One')
    assert (
        n.startswith('<nav class="bn" id="pp-bnav" aria-label="PDFs in This Batch"')
        and 'aria-expanded="true"' in BT.toggle(2)
        and 'aria-controls="bn-list"' in BT.toggle(2)
    )
    assert (
        n.count('aria-current="page"') == 1
        and 'href="/run/batches/bb/Book_One/" aria-current="page"' in n
        and 'Source PDF: Book One.pdf' in n
    )
    assert 'Estimate Ready' in n
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert (
        "matchMedia('(max-width: 48em)')" in js and "setAttribute('aria-expanded'" in js and 'Show the PDF list (' in js
    )


def test_again_estimates_only_the_unfinished(two):
    s = settings(two, test_batch_from='v8-p7a')
    ready_batch(two, s)
    (two / 'runs' / 'batches' / 'bb' / 'Book_One' / 'record.json').write_text('{}')
    js = BT.again(s, 'bb')
    assert [j['run'] for j in js] == ['batches/bb/two'] and js[0]['kind'] == 'batch-estimate'


def test_the_review_page_links_home():
    p = open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8').read()
    assert (
        "house(o + '/', 'home')" in p and 'new URL(RETURN_TO).origin' in p and p.count('homeLink(') == 3
    )  # the review page and the OCR-only page; a house (#223)
    assert (
        'a.title = name;' in p
        and """'</svg><span class="vh">' + name + '</span>';""" in p
        and "icon(href, 'Home page'," in p
        and "icon(href, 'Back to the run page'," in p
    )
    # "Home page" and right below it "Back to the run page" at the title's left, as on the evaluation page; a copy of both
    # beside "Show header" while the header is hidden; "Hide header" at the header's bottom right, out of its rows
    assert (
        "stack.append(house(o + '/', 'home'), runPage(back, 'backTop'));" in p
        and "getElementById('title').parentNode.insertAdjacentElement('beforebegin', stack)" in p
    )
    line = p[p.index('<div class="hd-line">') :]
    line = line[: line.index('</div>')]
    assert '<h1 id="title"' in line and 'id="hideHdr"' not in line and p.count('id="hideHdr"') == 1
    assert re.search(r'<button type="button" id="hideHdr"[^\n]*</button>\s*</header>', p) and re.search(
        r'\.top > \.hdr-toggle \{[^}]*position: absolute;[^}]*right: 8px; bottom: 10px;', p
    )
    assert "document.getElementById('miniLinks').append(house(o + '/'), runPage(back));" in p
    assert (
        '<div class="hdr-mini" id="hdrMini" hidden><span id="miniLinks"' in p
        and "document.getElementById('hdrMini').hidden = shown;" in p
    )
    assert (
        '<p id="back" hidden>This review stays open when you go back to the run page; continue it from there.</p>' in p
    )


def test_the_forms_send_what_the_routes_read(two):
    """New Run's form sends `book` (one key), New Batch's `books` (a list): home.js turns only a field named "books" into a
    list (a batch-only rule once broke New Run, caught in the paid test P1)."""
    from webapp import newrun as NR

    s = settings(two)
    key = BK.listing(s)[0]['key']
    assert f'name="book" value="{key}"' in NR.form_part(s, key)
    keys = [b['key'] for b in BK.listing(s)]
    assert all(f'name="books" value="{k}"' in BT.form_part(s, keys) for k in keys)
    js = open(os.path.join(HERE, 'webapp', 'shared.js'), encoding='utf-8').read()  # T4: the pop-ups' forms
    assert "if (x.name === 'books')" in js and "x.name === 'book')" not in js


def test_a_tab_or_return_in_a_path_is_refused(setup, monkeypatch):
    """05 L1: batch_api.sh's books.tsv is tab-separated."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    (setup / 'uploads' / 'x\ty.pdf').write_bytes(pdf_bytes(1) + b'1')
    (setup / 'uploads' / 'z.pdf').write_bytes(pdf_bytes(1) + b'2')
    s = settings(setup)
    with pytest.raises(ValueError, match='file name a batch'):
        BT.start(s, [], [b['key'] for b in BK.listing(s)], 'b1')


def test_batch_api_review_stops_summary_only_and_retry(tmp_path):
    """#45 round 4: batch_api.sh lists a book stopped for review as waiting (never failed), one stopped for its language
    as needing it, and the PDFs moved to the Trash with their cost; SUMMARY_ONLY=1 writes summary.md again from the
    folders with no run; RETRY=1 never runs a book waiting for review again."""
    import subprocess
    from lib import costs
    from test_webapp import stub_vera

    runs = tmp_path / 'runs'
    B = runs / 'batches' / 'bx'
    (B / 'wait').mkdir(parents=True)
    (B / 'wait' / 'workorder.ai.json').write_text('{}')
    (B / 'wait' / 'run.json').write_text(json.dumps({'usage': {'cost_usd': 0.12}, 'model': 'anthropic/x'}))
    (B / 'lang' / '_intake').mkdir(parents=True)
    (B / 'lang' / '_intake' / 'languages.json').write_text(json.dumps({'needs_ocr': True}))
    (B / 'trashed.json').write_text(json.dumps([{'name': 'gone', 'cost_usd': 0.25}]))
    (tmp_path / 'bin').mkdir()
    env = dict(
        os.environ,
        RUNS_DIR=str(runs),
        VERAPDF=stub_vera(str(tmp_path / 'bin')),
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''),
    )
    for k in ('AUTO', 'FROM', 'RETRY', 'REVIEW', 'ASK_LANG', 'OCR_LANG'):
        env.pop(k, None)
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx'],
        cwd=HERE,
        env={**env, 'SUMMARY_ONLY': '1'},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    md = (B / 'summary.md').read_text()
    assert '| wait | **waiting for review**: nothing applied yet |' in md and '| lang | **needs a language**' in md
    assert (
        '1 waiting for review' in md
        and '1 needing a language' in md
        and '1 PDF moved to the Trash (AI cost $0.250), not counted above' in md
    )
    assert 'Credit left: not checked' in md and not (B / 'books.tsv').exists() and not (B / 'todo.tsv').exists()
    (tmp_path / 'none.tsv').write_text('')
    code = (
        open(os.path.join(HERE, 'batch_api.sh'), encoding='utf-8').read().split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
    )  # the same summary with a credit read
    for credit, said in (
        ('30.35', 'Credit left: $30.35\n'),
        (f'30.35  ({costs.KEY_LIMIT_NOTE})', f'Credit left: up to $30.35 ({costs.KEY_LIMIT_NOTE})\n'),
    ):
        r = subprocess.run(
            [
                sys.executable,
                '-',
                str(tmp_path / 'none.tsv'),
                str(tmp_path / 'none.tsv'),
                str(B),
                'bx',
                '1',
                credit,
                '',
                '',
                '1',
                '',
            ],
            input=code,
            cwd=HERE,
            env={**env, 'PYTHONPATH': HERE},
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert r.returncode == 0 and said in (B / 'summary.md').read_text() + '\n', r.stdout + r.stderr
    pdf = tmp_path / 'wait.pdf'
    pdf.write_bytes(b'%PDF-1.4 x')
    lst = tmp_path / 'books.txt'
    lst.write_text(f'wait {pdf}\n')
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(lst)],
        cwd=HERE,
        env={**env, 'AUTO': '1', 'RETRY': '1', 'FROM': 'none'},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert 'wait: waiting for review, skipped' in r.stdout and 'nothing to run' in r.stdout, r.stdout + r.stderr
    r = subprocess.run(['bash', 'batch_api.sh', 'bx'], cwd=HERE, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and 'AUTO=1' in r.stdout  # with none of the new settings: as before


def test_the_cost_line_while_estimating_never_says_zero():
    """R14 (Patrick's test, 2026-11-07): while a batch is estimating, the line says how far the estimates are, or nothing
    before the first one; never "Max Estimated Cost: $0.00"."""
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert (
        "if (T.estimated) F.push(['Max Estimated Cost So Far', usd(T.ceiling_usd) + ' for ' + T.estimated + ' of '"
        in js
    )
    assert (
        '} else if (beforeSend(s)) {' in js
        and "const beforeSend = s => s.phase === 'ready' || s.phase === 'missing';" in js
    )


def facts(tmp_path, **s):
    """batch.js's facts() for one state: [label, value] of each fact under the batch's name."""
    import subprocess, test_dates

    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    code = (
        "const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;'), usd = v => '$' + Number(v).toFixed(2);\n"
        + js[js.index('const plural = ') : js.index('function body(s) {')]
        + f'\n(typeof print === "function" ? print : console.log)(facts({json.dumps(s)}));'
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return re.findall(r'<div class="hd-f"><dt>(.*?)</dt><dd>(.*?)</dd></div>', r.stdout)


@pytest.mark.parametrize(
    'phase,totals,want',
    [
        ('estimating', {'estimated': 0}, []),  # nothing yet: no cost, never "$0.00"
        (
            'estimating',
            {'estimated': 1, 'to_estimate': 2, 'ceiling_usd': 0.3},
            [('Max Estimated Cost So Far', '$0.30 for 1 of 2 PDFs'), ('Batch Limit', '$20.00')],
        ),
        (
            'ready',
            {
                'expected': {'usd': 0.2, 'books': 1, 'of': 2},
                'ceiling_usd': 0.6,
                'books_to_send': 2,
                'requests': 3,
                'spent_usd': 0.7,
                'credit_usd': None,
            },
            [
                ('Expected Cost', '$0.20 for 1 of 2 PDFs (Not Available Yet for 1 PDF)'),
                ('Max Estimated Cost', '$0.60 for 2 PDFs (3 AI requests)'),
                ('Batch Limit', '$20.00'),
                ('Already Spent in This Batch', '$0.70'),
                ('Credit', 'Not Checked'),
            ],
        ),
        (
            'ready',
            {
                'expected': {'usd': None, 'none': 'too_few'},
                'ceiling_usd': 0.6,
                'books_to_send': 1,
                'requests': 1,
                'credit_usd': 9,
            },
            [
                ('Expected Cost', 'Not Available Yet (not enough past runs to calculate it)'),
                ('Max Estimated Cost', '$0.60 for 1 PDF'),
                ('Batch Limit', '$20.00'),
                ('Credit', '$9.00'),
            ],
        ),
        (
            'ready',
            {
                'expected': {'usd': 0.2, 'books': 1, 'of': 1, 'earlier_model': True},
                'ceiling_usd': 0.6,
                'books_to_send': 1,
                'requests': 1,
                'credit_usd': 9,
            },
            [
                (
                    'Expected Cost',
                    '$0.20 for 1 PDF. Figure costs use earlier model results. The actual cost may be higher than the estimate.',
                ),
                ('Max Estimated Cost', '$0.60 for 1 PDF'),
                ('Batch Limit', '$20.00'),
                ('Credit', '$9.00'),
            ],
        ),
        (
            'ready',
            {
                'ceiling_usd': 0.6,
                'books_to_send': 1,
                'requests': 1,
                'spent_usd': 0.7,
                'not_known_usd': 0.45,
                'credit_usd': 9,
            },
            [
                ('Max Estimated Cost', '$0.60 for 1 PDF'),
                ('Batch Limit', '$20.00'),
                ('Already Spent in This Batch', '$0.70'),
                ('Charges Not Known', 'Up to $0.45'),
                ('Credit', '$9.00'),
            ],
        ),
        ('finished', {'spent_usd': 1, 'cost_words': '$1.00 <b>'}, [('Total Cost', '$1.00 &lt;b>')]),
    ],
)  # every value is escaped
def test_the_batchs_progress_and_costs_are_under_its_name(tmp_path, phase, totals, want):
    """Patrick, 2026-12-22: under the title, as labeled facts, no longer inside the card; the words he decided are unchanged."""
    got = facts(tmp_path, phase=phase, books=[{}, {}], totals={'finished': 1, 'limit_usd': 20, **totals})
    assert got == [('Finished', '1 of 2 PDFs')] + want


def body(tmp_path, st):
    """batch.js's body() for one state, as the page draws it: the "This Batch" card's HTML."""
    import subprocess, test_dates

    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    code = (
        "const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;'), usd = v => '$' + Number(v).toFixed(2);\n"
        + js[js.index('const PHASE = ') : js.index('// Review 08 C4 (the run page')]
        + f'\n(typeof print === "function" ? print : console.log)(body({json.dumps(st)}));'
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_a_reviewed_pdf_is_not_counted_as_ready_to_review(two, tmp_path):
    """Reviewer A, 2026-12-24 (229r F1): a PDF whose review is finished, waiting to be applied, isn't counted, and the state
    isn't "Ready to Review" when no other PDF is; it is still never sent to the AI again."""
    s = settings(two)
    ready_batch(two, s)
    names = [b['name'] for b in BT.books_of(s, 'bb')]
    Rs = [two / 'runs' / 'batches' / 'bb' / n for n in names]

    def reviewed(i):
        (Rs[i] / 'review.json').write_text('{}')
        return jobs.create(s['jobs'], 'apply', f'batches/bb/{names[i]}', ['true'], {}, R=str(Rs[i]))

    for R in Rs:
        (R / 'workorder.ai.json').write_text('{}')
    st = BT.state(s, 'bb')
    h = body(tmp_path, st)
    assert (
        st['to_review'] == st['reviewing'] == names
        and '>Ready to Review</h3>' in h
        and '2 PDFs are ready to review.' in h
    )
    j = [reviewed(0)]
    st = BT.state(s, 'bb')
    h = body(tmp_path, st)
    assert (
        st['phase'] == 'review' and st['to_review'] == names[1:] and st['reviewing'] == names and st['again'] is False
    )
    assert st['books'][0]['tone'] == 'queued' and '>Ready to Review</h3>' in h and '1 PDF is ready to review.' in h
    j.append(reviewed(1))
    st = BT.state(s, 'bb')
    h = body(tmp_path, st)
    assert st['to_review'] == [] and st['reviewing'] == names and st['again'] is False and st['held'] == 0
    assert '>Applying the Reviewed Decisions</h3>' in h and 'eady to' not in h and 'ready to review' not in h
    for x in j:
        jobs.update(
            s['jobs'], x['id'], status='failed', exit=1
        )  # applying them failed: nothing to review, nothing sent
    st = BT.state(s, 'bb')
    h = body(tmp_path, st)
    assert (
        st['to_review'] == []
        and st['reviewing'] == names
        and '>Stopped</h3>' in h
        and 'eady to' not in h
        and "Each PDF's page says what happened." in h
    )


def test_the_batch_pages_cost_wording(two, tmp_path):
    """The wording Patrick decided: the note under the button."""
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    assert 'esc(s.spend.advice)' in js
    s = settings(two)
    ready_batch(two, s)
    said = (
        '"Start remediation" sends every PDF to the AI service. "Expected Cost" is based on the PDFs\' content and may vary. "Max Estimated Cost" is '
        'the estimated cost ceiling; it must fit within your spending limits and available credit. The actual cost is usually much lower.'
    )
    assert f'<p class="pp-note">{said}</p>' in body(tmp_path, BT.state(s, 'bb'))
    assert 'usually $' not in js and '(usually' not in js  # no batch range on a page


def spent_batch(t, s):
    """A batch with one PDF to send, one waiting for review (paid $0.50) and one moved to the Trash ($0.20)."""
    ready_batch(t, s)
    names = [b['name'] for b in BT.books_of(s, 'bb')]
    wait = t / 'runs' / 'batches' / 'bb' / names[0]
    run = json.loads((wait / 'run.json').read_text())
    run['usage'] = {'cost_usd': 0.5}
    (wait / 'run.json').write_text(json.dumps(run))
    for f in ('workorder.ai.json', 'workorder.json', 'response.json'):
        (wait / f).write_text('{}')
    (t / 'runs' / 'batches' / 'bb' / 'trashed.json').write_text(json.dumps([{'name': 'gone', 'cost_usd': 0.2}]))
    return names


def test_the_batch_counts_every_pdf_and_the_trash_as_spent(two):
    s = settings(two)
    spent_batch(two, s)
    st = BT.state(s, 'bb')
    assert (
        st['totals']['spent_usd'] == pytest.approx(0.7)
        and st['totals']['ceiling_usd'] == 0.6
        and st['phase'] == 'ready'
        and st['spend']['ok']
    )
    j = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    e = j['env_set']
    assert (
        e['BATCH_MAX_USD'] == '1.31'
        and e['FIGURE_RETRY_MAX_USD'] == '2.00'
        and e['FIGURE_RETRY_BOOK_MAX_USD'] == '5.00'
    )  # spent + ceiling, bound
    assert j['shown'] == {
        'ceiling_usd': 0.6,
        'bounds': j['shown']['bounds'],
        'expected_usd': None,
        'spent_usd': pytest.approx(0.7),
        'retry_usd': 0,
        'max_usd': 0.61,  # what is held for it beside other jobs: its limit without what was spent before
    }


def test_a_retry_over_the_limit_counts_what_was_spent(two):
    s = settings(two, limits={'per_batch_usd': 1.0})
    spent_batch(two, s)
    st = BT.state(s, 'bb')
    assert (
        st['spend']['ok'] is False
        and st['spend']['code'] == 'limit'
        and st['spend']['advice'] == 'You can also start a batch with fewer PDFs.'
    )  # none would fit
    assert st['spend']['why'] == (
        'This batch could cost up to $1.30, including $0.70 already spent, more than the limit of $1.00 per batch. '
        'To run the whole batch, the limit per batch must be at least $2. It can be raised on the Settings page.'
    )
    with pytest.raises(ValueError):
        BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})


def test_an_app_batch_counts_charges_that_are_not_known(two):
    """The app's batch limit left them out and batch_api.sh counted them, so a batch the app had agreed to stopped before sending."""
    s = settings(two)
    names = spent_batch(two, s)
    B = two / 'runs' / 'batches' / 'bb'
    (B / names[1] / 'attempts.json').write_text(json.dumps([{'cost_usd': None, 'worst_usd': 0.4}]))
    gone = {'name': 'lost', 'cost_usd': 0, 'not_known_usd': 0.05}  # in the Trash, and it still counts
    (B / 'trashed.json').write_text(json.dumps([{'name': 'gone', 'cost_usd': 0.2}, gone]))
    s = settings(two, limits={'per_batch_usd': 1.5})
    why = BT.state(s, 'bb')['spend']['why']
    assert why.startswith(
        'This batch could cost up to $1.75, including $0.70 already spent, including up to $0.45 for earlier AI requests '
        'whose charge is not known, more than the limit of $1.50 per batch. To run the whole batch, the limit per batch must be at least $2.'
    )
    s = settings(two, limits={'per_batch_usd': 50})
    st = BT.state(s, 'bb')
    assert st['totals']['spent_usd'] == pytest.approx(0.7) and st['totals']['not_known_usd'] == 0.45
    j = BT.spend(s, 'bb', {'fingerprint': st['fingerprint']})
    assert float(j['env_set']['BATCH_MAX_USD']) >= 0.7 + 0.45 + 0.6
    assert j['shown']['spent_usd'] == pytest.approx(0.7)  # never as money spent
    t = costs.batch([str(B / n) for n in names[1:]], limit=1.0)  # without the batch's folder: of these PDFs
    assert t['not_known_usd'] == 0.4 and t['could_cost_usd'] == 1.0 and t['fits']['batch'] and t['fit_n'] == 1


def test_the_summary_counts_every_ai_step_once(tmp_path):
    """#227 (cov3's summary read $3.67 for $13.99): each PDF's AI cost and the total hold every AI step's money (lib/costs.py
    actual()), a cut-off attempt once, whether the PDF finished or not; a saved reply from elsewhere costs nothing."""
    import subprocess
    from lib import costs
    from test_webapp import stub_vera

    runs = tmp_path / 'runs'
    B = runs / 'batches' / 'bx'
    m = 'anthropic/claude-sonnet-5.5'
    lang = lambda c: {'model': m, 'cost_usd': c, 'requests': [{'cost_usd': c}]}

    def record(name, run, **kw):
        (B / name).mkdir(parents=True)
        (B / name / 'review.md').write_text('')
        (B / name / 'record.json').write_text(
            json.dumps({'run': {'model': m, **run}, 'document': {'pages': 10, 'output': 'x.pdf'}, **kw})
        )

    # finished: $0.20 cut off before, $0.30 decisions, $0.50 language tags, $0.10 page readings (cost_total_usd: report.py's sum)
    record(
        'all',
        {'usage': {'cost_usd': 0.3}},
        earlier_attempts=[{'cost_usd': 0.2, 'finish_reason': 'length'}],
        language_run=lang(0.5),
        page_reads={'cost_usd': 0.1, 'pages': [{'cost_usd': 0.1}]},
        cost_total_usd=1.1,
    )
    record(
        'free',
        {'usage': {'cost_usd': 0.3}, 'response_from': 'elsewhere'},
        language_run={**lang(0.5), 'response_from': 'elsewhere'},
        cost_total_usd=0,
    )
    R = B / 'stopped'
    R.mkdir()  # its apply failed: a cut-off attempt, then the paid reply and its tags
    (R / 'run.json').write_text(json.dumps({'model': m, 'usage': {'cost_usd': 0.3}, 'finish_reason': 'stop'}))
    (R / 'attempts.json').write_text(json.dumps([{'cost_usd': 0.2, 'finish_reason': 'length'}]))
    (R / 'language_run.json').write_text(json.dumps(lang(0.4)))
    (tmp_path / 'bin').mkdir()
    env = dict(
        os.environ,
        RUNS_DIR=str(runs),
        VERAPDF=stub_vera(str(tmp_path / 'bin')),
        SUMMARY_ONLY='1',
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''),
    )
    for k in ('AUTO', 'FROM', 'RETRY', 'REVIEW'):
        env.pop(k, None)
    r = subprocess.run(['bash', 'batch_api.sh', 'bx'], cwd=HERE, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    md = (B / 'summary.md').read_text()
    cost = {l.split('|')[1].strip(): l.split('|')[5].strip() for l in md.splitlines() if l.startswith('| ')}
    assert cost == {'Book': 'AI cost', 'all': '$1.100', 'free': '$0.000', 'stopped': '$0.900'}, md
    assert (
        ' · AI cost $2.000 (includes $0.400 for replies that were cut off)' in md
        and costs.batch_spent(str(B))['usd'] == 2.0
    )


def test_batch_api_refuses_on_the_same_money(two, tmp_path):
    """The terminal's own check: the whole batch's spent money, also what the to-do list leaves out."""
    import subprocess
    from test_figure_requests_run import env, figures_pdf

    runs = tmp_path / 'r2'
    B = runs / 'batches' / 'bx'
    (B / 'wait').mkdir(parents=True)
    (B / 'wait' / 'workorder.ai.json').write_text('{}')
    (B / 'wait' / 'run.json').write_text(json.dumps({'usage': {'cost_usd': 0.3}, 'model': 'anthropic/x'}))
    (B / 'trashed.json').write_text(json.dumps([{'name': 'gone', 'cost_usd': 0.07}]))
    pdf = figures_pdf(tmp_path / 'new.pdf', n=2)
    lst = tmp_path / 'books.txt'
    lst.write_text(f'wait {pdf}\nnew {pdf}\n')
    e = env(RUNS_DIR=runs, AUTO=1, RETRY=1, INTAKE='off')
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(lst)],
        cwd=HERE,
        env={**e, 'BATCH_MAX_USD': '0.5'},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert (
        r.returncode != 0
        and 'including $0.37 already spent, more than the limit of $0.50 per batch. Raise it (BATCH_MAX_USD='
        in r.stdout + r.stderr
    ), r.stdout + r.stderr
    assert 'wait: waiting for review, skipped' in r.stdout and 'Expected Cost' in r.stdout
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(lst)],
        cwd=HERE,
        env={**e, 'BATCH_MAX_USD': '5'},
        capture_output=True,
        text=True,
        timeout=300,
    )  # past the check; the call then can't reach OpenRouter
    assert (
        'Already Spent in This Batch: $0.37' in r.stdout
        and 'Batch Limit: $5.00' in r.stdout
        and 'stopped: this batch' not in r.stdout
    ), r.stdout + r.stderr
    assert 'MAX_TOKENS=' not in r.stdout
    tail = 'for previous attempts) · Max Estimated Cost: $'  # nothing of this send has been paid for yet (the call can't reach OpenRouter)
    assert '· AI Cost: $0.00 · Total Cost: $0.37 so far ($0.37 ' + tail in r.stdout, r.stdout
    md = (B / 'summary.md').read_text()
    assert (
        'Total Cost: $0.37 ($0.37 ' + tail in md
        and ', not including previous attempts' in md
        and ' · AI cost $' not in md.split('books done')[1]
        and '$0.00 +' not in md
    )
    assert '1 PDF moved to the Trash (AI cost $0.070), counted above' in md


def test_a_reply_read_again_stays_spent_through_batch_api(two, tmp_path):
    """review 04 H1, in the terminal's own path: a PDF paid for whose apply failed, sent again with RETRY=1. It is reused in its folder, its
    $0.30 stays spent before and after, and the next send's limit check still counts it (a limit between the ceiling and spent + ceiling)."""
    import subprocess
    from lib import costs
    from test_figure_requests_run import env, figures_pdf
    from test_decide_allowance import PAID_REPLY

    runs = tmp_path / 'r2'
    B = runs / 'batches' / 'bx'
    R = B / 'paid'
    R.mkdir(parents=True)
    (R / 'run.json').write_text(
        json.dumps(
            {
                'model': 'anthropic/claude-sonnet-5.5',
                'started': '2026-11-08T10:00:00',
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost_usd': 0.3},
                'finish_reason': 'stop',
                'estimate': {'worst_case_total_usd': 0.67, 'expected': {'usd': 0.31}, 'max_tokens': 48000},
            }
        )
    )
    (R / 'response.json').write_text(json.dumps(PAID_REPLY))
    (R / 'workorder.json').write_text('{}')
    pdf = figures_pdf(tmp_path / 'p.pdf', n=2)
    lst = tmp_path / 'books.txt'
    lst.write_text(f'paid {pdf}\nnew {pdf}\n')
    assert costs.batch_spent(str(B))['usd'] == 0.3
    e = env(RUNS_DIR=runs, AUTO=1, RETRY=1, INTAKE='off')
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(lst)],
        cwd=HERE,
        env={**e, 'BATCH_MAX_USD': '5'},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert 'Already Spent in This Batch: $0.30' in r.stdout and (R / 'record.json').exists(), r.stdout + r.stderr
    rec = json.loads((R / 'record.json').read_text())
    assert rec['run']['own_reply'] is True and rec['run']['response_from']
    assert (
        costs.batch_spent(str(B))['usd'] == 0.3
        and costs.after_line(str(R)) == 'AI Cost: $0.30 (expected $0.31, max estimated $0.67)'
    )
    assert '$-' not in r.stdout and '$-' not in (B / 'summary.md').read_text()
    words = costs.shown_words(str(B), json.loads((B / '.shown.json').read_text()))
    assert words.startswith('$0.30 ($0.30 for previous attempts) · Max Estimated Cost: $')
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx'],
        cwd=HERE,
        env={**e, 'SUMMARY_ONLY': '1'},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stderr  # review 04 L4
    assert 'Total Cost: ' + words in (B / 'summary.md').read_text()
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(lst)],
        cwd=HERE,
        env={**e, 'BATCH_MAX_USD': '0.9'},
        capture_output=True,
        text=True,
        timeout=300,
    )  # the ceiling alone (about $0.77) would fit
    assert (
        r.returncode != 0
        and 'including $0.30 already spent, more than the limit of $0.90 per batch' in r.stdout + r.stderr
    ), r.stdout + r.stderr


def test_the_shown_figures_are_new_on_a_non_claude_send_and_stay_when_nothing_is_sent(two, tmp_path):
    """A later send with another model counts toward the batch limit and has a ceiling of its own; a send that reuses every reply agreed to nothing new."""
    import subprocess
    from test_figure_requests_run import env, figures_pdf
    from test_decide_allowance import PAID_REPLY

    runs = tmp_path / 'r2'
    B = runs / 'batches' / 'bx'
    B.mkdir(parents=True)
    shown = {'ceiling_usd': 8.8, 'expected_usd': 4.1, 'spent_usd': 0, 'retry_usd': 0}
    pdf = figures_pdf(tmp_path / 'p.pdf', n=2)
    lst = tmp_path / 'books.txt'
    lst.write_text(f'done {pdf}\n')
    R = B / 'done'
    R.mkdir()
    (R / 'run.json').write_text(
        json.dumps(
            {
                'model': 'anthropic/claude-sonnet-5.5',
                'started': '2026-11-08T10:00:00',
                'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'cost_usd': 0.3},
                'finish_reason': 'stop',
                'estimate': {'worst_case_total_usd': 0.67},
            }
        )
    )
    (R / 'response.json').write_text(json.dumps(PAID_REPLY))
    (R / 'workorder.json').write_text('{}')
    (B / '.shown.json').write_text(json.dumps(shown))
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(lst)],
        cwd=HERE,
        env=env(RUNS_DIR=runs, AUTO=1, RETRY=1, INTAKE='off'),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert json.loads((B / '.shown.json').read_text()) == shown, r.stdout + r.stderr  # nothing was sent
    lst.write_text(f'new {pdf}\n')
    (B / '.shown.json').write_text(json.dumps(shown))
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(lst)],
        cwd=HERE,
        env=env(RUNS_DIR=runs, AUTO=1, RETRY=1, INTAKE='off', MODEL='openai/gpt-x'),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert 'not counted against the limit' not in r.stdout and 'Batch Limit: $' in r.stdout, r.stdout + r.stderr
    new = json.loads((B / '.shown.json').read_text())
    assert 0 < new['ceiling_usd'] < 2 and new['spent_usd'] == 0.3 and new['expected_usd'] is None
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'bx', str(lst)],
        cwd=HERE,
        env=env(RUNS_DIR=runs, AUTO=1, RETRY=1, INTAKE='off', MODEL='openai/gpt-x', BATCH_MAX_USD='0.5'),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode != 0 and 'more than the limit of $0.50 per batch' in r.stdout + r.stderr


def test_a_pdf_moved_to_the_trash_twice_is_one_entry(two):
    """review 08 L2: dragged back and moved again, its earlier entry is replaced."""
    s = settings(two)
    ready_batch(two, s)
    B = two / 'runs' / 'batches' / 'bb'
    (B / 'trashed.json').write_text(
        json.dumps([{'name': 'a', 'cost_usd': 0.1, 'moved': 'then'}, {'name': 'b', 'cost_usd': 0.2, 'moved': 'then'}])
    )
    BT.forget_books(s, 'bb', ['a'], [{'name': 'a', 'cost_usd': 0.15}])
    got = json.loads((B / 'trashed.json').read_text())
    assert sorted((x['name'], x['cost_usd']) for x in got) == [('a', 0.15), ('b', 0.2)]


def test_the_trash_line_counts_only_the_pdfs_still_there(two, tmp_path):
    """review 06 L1: one filter for the page, summary.md and the money."""
    from lib import costs

    s = settings(two)
    ready_batch(two, s)
    names = [b['name'] for b in BT.books_of(s, 'bb')]
    B = two / 'runs' / 'batches' / 'bb'
    (B / 'trashed.json').write_text(
        json.dumps([{'name': names[0], 'cost_usd': 0.2}, {'name': 'gone', 'cost_usd': 0.1}])
    )  # names[0]'s folder is back
    assert [x['name'] for x in costs.still_trashed(str(B))] == ['gone'] and BT.state(s, 'bb')['trashed'] == {
        'n': 1,
        'cost_usd': 0.1,
    }
    (B / 'trashed.json').write_text(json.dumps([{'name': names[0], 'cost_usd': 0.2}]))
    assert BT.state(s, 'bb')['trashed'] == {'n': 0, 'cost_usd': 0}
    sh = open(os.path.join(HERE, 'batch_api.sh'), encoding='utf-8').read()
    assert 'tr := costs.trash_line(B, bool(shown))' in sh and costs.trash_line(str(B), True) == ''


def test_the_credit_line_says_what_to_do_and_names_no_person():
    from lib.staffwords import ADD_CREDIT

    for name in ('batch.js', 'panel.js'):
        js = open(os.path.join(HERE, 'webapp', name), encoding='utf-8').read()
        assert ADD_CREDIT in js and 'administrator' not in js and 'looks after' not in js, name


def test_the_trash_line_has_no_clause_with_nothing_above_it(two, tmp_path):
    s = settings(two)
    ready_batch(two, s)
    st = {**BT.state(s, 'bb'), 'trashed': {'n': 1, 'cost_usd': 0}}
    assert '1 PDF moved to the Trash (AI cost $0.00)<' in body(tmp_path, st)
    st['totals']['spent_usd'] = 0.5
    assert '1 PDF moved to the Trash (AI cost $0.00, counted in the cost above)<' in body(tmp_path, st)


def test_the_terminals_batch_lines_have_the_decided_names():
    sh = open(os.path.join(HERE, 'batch_api.sh'), encoding='utf-8').read()
    assert (
        "print('  Expected Cost: '" in sh and "print(f'  Max Estimated Cost: ${total:.2f}" in sh and 'cut_at' not in sh
    )


@pytest.mark.parametrize(
    'job,active,want',
    [
        (
            {'shown': {'ceiling_usd': 8.8, 'expected_usd': 4.1, 'spent_usd': 0, 'retry_usd': 0}},
            True,
            '$1.20 so far (expected $4.10, max estimated $8.80)',
        ),
        (
            {'shown': {'ceiling_usd': 8.8, 'expected_usd': 4.1, 'spent_usd': 0, 'retry_usd': 0}},
            False,
            '$1.20 (expected $4.10, max estimated $8.80)',
        ),
        (
            {'shown': {'ceiling_usd': 0.67, 'expected_usd': 0.31, 'spent_usd': 0.29, 'retry_usd': 0}},
            False,
            '$1.20 ($0.91 + $0.29 for previous attempts) · Max Estimated Cost: $0.67, not including previous attempts',
        ),
    ],
)
def test_total_cost_uses_what_was_agreed_at_the_click(tmp_path, job, active, want):
    from lib import costs

    R = tmp_path / 'b'
    R.mkdir()
    (R / 'run.json').write_text(json.dumps({'usage': {'cost_usd': 1.2}}))
    assert costs.shown_words(str(tmp_path), job['shown'], so_far=active) == want


def test_the_state_counts_the_estimates_in(two):
    """R14: totals.estimated (PDFs with an estimate) and totals.to_estimate (PDFs it is waiting on, a language too)."""
    from test_spend import run_folder
    from webapp import jobs

    s = settings(two)
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)], 'b1')
    names = [j['run'].split('/')[-1] for j in js]
    run_folder(two, name='batches', label=f'b1/{names[0]}', worst=0.5)
    st = BT.state(s, 'b1')
    assert (
        st['phase'] == 'estimating'
        and (st['totals']['estimated'], st['totals']['to_estimate']) == (1, 3)
        and st['totals']['ceiling_usd'] == 0.5
    )
    for j in js:
        jobs.update(s['jobs'], j['id'], status='done')


def test_the_side_lists_batch_title_looks_like_its_items():
    """18-L2 (Patrick, 2026-11-07): "Batch: <name>" in the text's colour, no underline, the items' hover and focus ring;
    bigger than the items, its count smaller."""
    css = open(os.path.join(HERE, 'webapp', 'panel.css'), encoding='utf-8').read()
    assert '.bn-h a { font-size: 17px; }' in css and '.bn-h > .pp-note { font-size: 12px; }' in css
    assert (
        '.bn-h a { color: var(--ink); font-weight: 700; text-decoration: none;' in css
        and '.bn-h a:hover {' in css
        and '.bn :focus-visible {' in css
    )
    assert 'color: var(--accent); text-decoration: underline; text-underline-offset' not in css


@pytest.fixture(autouse=True)
def _limits(limits_of_2026_11):
    """These scenarios were written for $5 per PDF and $4 for the language step (conftest.py)."""


def test_a_batch_with_the_language_step_off_says_so_at_the_start(tmp_path):
    """Patrick, 2026-11-14: batch_api.sh keeps LANG_TAGS=off as its default and says so at the start of every such batch;
    with LANG_TAGS=on it doesn't."""
    import subprocess

    (tmp_path / 'src').mkdir()
    env = dict(os.environ, AUTO='1', RUNS_DIR=str(tmp_path / 'runs'), VERAPDF='off')
    env.pop('LANG_TAGS', None)
    line = "Language tags are off for this batch: books with words in other languages will read 'Language Tags: Not Done' and can't be Ready. Add LANG_TAGS=on to include them."
    off = subprocess.run(
        ['bash', 'batch_api.sh', 'lt-off', str(tmp_path / 'src')],
        cwd=HERE,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    on = subprocess.run(
        ['bash', 'batch_api.sh', 'lt-on', str(tmp_path / 'src')],
        cwd=HERE,
        env=dict(env, LANG_TAGS='on'),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert line in off.stdout and line not in on.stdout


# ------------------------------------------------------------------ #145: edited copies on the batch dashboard
def copy_of(t, R, label, state='not started'):
    """An edited copy of the batch PDF R, where handedit.py import leaves it (runs/<name>/<label>/: child_dir), logged in R's
    hand_edits.json: its _handedit/ only (not started), stopped for review (waiting) or finished."""
    C = t / 'runs' / R.name / label
    (C / '_handedit').mkdir(parents=True)
    (C / '_handedit' / 'hand_edit.json').write_text(json.dumps({'to': 'review', 'parent': {'run': str(R)}}))
    if state == 'waiting':
        (C / 'workorder.ai.json').write_text('{}')
    if state == 'finished':
        (C / 'record.json').write_text('{}')
    hp = R / 'hand_edits.json'
    d = json.loads(hp.read_text()) if hp.exists() else {'exports': [], 'children': []}
    d['children'].append({'when': '2026-11-18T10:00:00', 'run': str(C), 'by': 'Pat', 'note': 'new photo'})
    hp.write_text(json.dumps(d))
    return C


@pytest.fixture
def finished_two(setup, monkeypatch):
    """Two applied PDFs in batch "fb": "low" needs 1 person item, "high" needs 9 (a stub glance, read from record.json)."""
    import report_html

    monkeypatch.setattr(
        report_html,
        'glance_of',
        lambda R, rec: {
            'needs_person': {'total': rec['needs']},
            'ai_decisions': {'count': 0},
            'verapdf': {},
            'ship': [{'ok': True}],
        },
    )
    monkeypatch.setattr(report_html, 'safety_state', lambda g: 'ok')
    out = []
    for name, needs in (('low', 1), ('high', 9)):
        R = setup / 'runs' / 'batches' / 'fb' / name
        R.mkdir(parents=True)
        (R / 'record.json').write_text(json.dumps({'needs': needs}))
        out.append(
            {
                'name': name,
                'book': name,
                'file': f'{name}.pdf',
                'status': 'Ready',
                'href': f'/run/batches/fb/{name}/',
                'finished': True,
            }
        )
    return out


def test_the_dashboard_lists_each_edited_copy_with_its_state(setup, finished_two):
    s = settings(setup)
    R = setup / 'runs' / 'batches' / 'fb' / 'low'
    copy_of(setup, R, 'done', 'finished')
    copy_of(setup, R, 'wait', 'waiting')
    copy_of(setup, R, 'cold')
    gone = copy_of(setup, R, 'gone')
    (gone / '_handedit' / 'hand_edit.json').unlink()
    (gone / '_handedit').rmdir()
    gone.rmdir()
    rows = {r['name']: r for r in BT.dashboard(s, 'fb', finished_two, al=[])}
    assert [(c['label'], c['state'], c['words'], c['url']) for c in rows['low']['edited']] == [
        ('done', 'finished', 'finished', '/run/low/done/'),
        ('wait', 'waiting for its review', 'waiting for its review', '/run/low/wait/'),
        ('cold', 'not started', 'not started', None),
        ('gone', 'removed', 'its folder is no longer there', None),
    ]
    assert rows['high']['edited'] == []


@pytest.mark.parametrize(
    'decisions,shown',
    [
        ({'count': 30, 'added': 3}, 27),
        ({'count': 30}, 30),
        ({'count': 30, 'added': None}, 30),
        ({'count': 3, 'added': 3}, 0),
        ({'count': 0}, 0),
    ],
)
def test_the_dashboard_counts_the_ais_decisions_as_the_pdfs_report_does(
    setup, finished_two, monkeypatch, decisions, shown
):
    """What a reviewer added is no AI decision: the report leaves it out of its count, and so does the dashboard."""
    import report_html

    real = report_html.glance_of
    monkeypatch.setattr(report_html, 'glance_of', lambda R, rec: {**real(R, rec), 'ai_decisions': decisions})
    monkeypatch.setattr(BT, '_DASH', {})
    rows = BT.dashboard(settings(setup), 'fb', finished_two, al=[])
    assert [r['result']['ai'] for r in rows] == [shown] * 2 == [report_html.G.ai_count(decisions)] * 2


def test_the_app_never_reads_the_raw_count_of_decisions():
    import glob
    import re

    for path in glob.glob(os.path.join(HERE, 'webapp', '*')):
        if path.endswith(('.py', '.js')):
            text = open(path, encoding='utf-8').read()
            assert not re.search(r'ai_decisions\b.{0,25}\bcount\b', text), path


def test_the_dashboard_offers_a_new_run_only_when_its_pdf_can_be_found(setup, finished_two):
    """#203: a row's "New run of this PDF" (batch.js reads new_run): its own copy, or a sha256 whose PDF is not in the
    Trash; a row with neither is not offered it (the home page's own check, home.can_new_run)."""
    s = settings(setup)
    low = setup / 'runs' / 'batches' / 'fb' / 'low'
    (low / 'source').mkdir()
    (low / 'source' / 'low.pdf').write_bytes(b'%PDF-1.7')
    finished_two[1]['key'] = 'c' * 64
    rows = {r['name']: r for r in BT.dashboard(s, 'fb', finished_two, al=[])}
    assert rows['low']['new_run'] is True and rows['high']['new_run'] is True
    finished_two[1]['key'] = None
    assert {r['name']: r for r in BT.dashboard(s, 'fb', finished_two, al=[])}['high']['new_run'] is False


def test_a_copy_added_or_finished_later_shows_on_the_next_build(setup, finished_two):
    """The copies are read on every build: the result columns' cache (key_of) never sees hand_edits.json or the copy's folder."""
    s = settings(setup)
    R = setup / 'runs' / 'batches' / 'fb' / 'low'
    assert all(r['edited'] == [] and r['result'] for r in BT.dashboard(s, 'fb', finished_two, al=[]))
    C = copy_of(setup, R, 'he')
    assert [(c['state'], c['url']) for c in BT.dashboard(s, 'fb', finished_two, al=[])[1]['edited']] == [
        ('not started', None)
    ]
    (C / 'record.json').write_text('{}')
    assert [(c['state'], c['url']) for c in BT.dashboard(s, 'fb', finished_two, al=[])[1]['edited']] == [
        ('finished', '/run/low/he/')
    ]


def test_edited_copies_never_change_the_row_order(setup, finished_two):
    s = settings(setup)
    before = [r['name'] for r in BT.dashboard(s, 'fb', finished_two, al=[])]
    copy_of(setup, setup / 'runs' / 'batches' / 'fb' / 'low', 'a', 'finished')
    copy_of(setup, setup / 'runs' / 'batches' / 'fb' / 'low', 'b')
    assert (
        before == [r['name'] for r in BT.dashboard(s, 'fb', finished_two, al=[])] == ['high', 'low']
    )  # most work first, as before


def test_a_copy_being_prepared_is_read_from_the_jobs_already_read(setup, finished_two, monkeypatch):
    s = settings(setup)
    copy_of(setup, setup / 'runs' / 'batches' / 'fb' / 'low', 'he')
    monkeypatch.setattr(jobs, 'all_jobs', lambda *a, **k: pytest.fail('the jobs were read again'))
    al = [{'kind': 'bring_back', 'status': 'running', 'child': 'low/he'}]
    assert BT.dashboard(s, 'fb', finished_two, al=al)[1]['edited'][0]['state'] == 'being prepared'


def test_the_batch_state_carries_the_copies(two):
    s = settings(two, test_batch_from='v8-p7a')
    ready_batch(two, s)
    copy_of(two, two / 'runs' / 'batches' / 'bb' / 'two', 'he', 'waiting')
    rows = {r['name']: r['edited'] for r in BT.state(s, 'bb')['dashboard']}
    assert rows == {
        'Book_One': [],
        'two': [
            {'label': 'he', 'state': 'waiting for its review', 'words': 'waiting for its review', 'url': '/run/two/he/'}
        ],
    }


def test_batch_js_escapes_every_edited_copy_value():
    """Source check (CI has no node): in the whole `edited` helper, every c.<field> is printed through esc(), except the
    c.url test; a value added on another line, or a second helper line, is caught the same way."""
    import re

    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    helper = js[js.index('const edited = r =>') :]
    helper = helper[: helper.index(';\n') + 1]
    fields = [m for m in re.finditer(r'\bc\.(\w+)', helper)]
    assert {m.group(1) for m in fields} == {'url', 'label', 'words'}
    for m in fields:
        assert helper[: m.start()].endswith('esc(') or helper[m.end() :].startswith(' ?'), (
            f'c.{m.group(1)} is printed without esc()'
        )
    assert "+ edited(r) + '</td>'" in js


# ------------------------------------------------------------------ 114: the terminal's batch maximum counts the language step
def estimate_step(tmp_path, books, cap, est=None, **env):
    """batch_api.sh's own step-1 Python (cut from the script) on a batch folder of run.json and language_estimate.json files;
    nothing else of the script runs. books: {name: (work order worst case, language estimate or None)}; est: more of each run.json's estimate."""
    import subprocess

    src = open(os.path.join(HERE, 'batch_api.sh'), encoding='utf-8').read()
    i = src.index('STEP=estimate each')
    a = src.index("<<'PY' || exit 1\n", i) + len("<<'PY' || exit 1\n")
    block = src[a : src.index('\nPY\n', a)]
    runs = tmp_path / 'runs'
    B = runs / 'batches' / 'bx'
    B.mkdir(parents=True)
    for name, (wo, le) in books.items():
        (B / name).mkdir()
        (B / name / 'run.json').write_text(
            json.dumps(
                {
                    'model': 'anthropic/claude-sonnet-5.5',
                    'estimate': {
                        'worst_case_total_usd': wo,
                        'input_tokens': 1000,
                        'images': 1,
                        'expected': {'usd': round(wo / 2, 2)},
                        'credit_available_usd': 50.0,
                        **(est or {}),
                    },
                }
            )
        )
        if le is not None:
            (B / name / 'language_estimate.json').write_text(json.dumps(le))
    (B / 'todo.tsv').write_text(''.join(f'{n}\t{n}.pdf\t-\n' for n in books))
    e = {k: v for k, v in os.environ.items() if k not in ('LANGUAGE_MAX_USD', 'PAGE_READS', 'LANG_TAGS')}
    return subprocess.run(
        [sys.executable, '-', str(B / 'todo.tsv'), str(runs), 'bx', str(cap)],
        input=block,
        cwd=HERE,
        env={**e, 'PYTHONPATH': HERE, **env},
        capture_output=True,
        text=True,
        timeout=60,
    )


LE = {'to_send': 3, 'worst_case_usd': 1.234, 'expected': {'usd': 0.4}}


def test_the_batch_maximum_counts_each_books_language_bound(tmp_path):
    """114 (113b): cov30r showed $26.85 for a batch that could spend $63.38. With LANG_TAGS on, each book adds its language step at
    the bound step 2 holds it to (costs.own_language_bound: the worst case rounded up, never above LANGUAGE_MAX_USD or the default)."""
    from lib import costs

    books = {
        'a': (0.60, LE),
        'b': (0.40, {**LE, 'refused': {'why': 'cap'}}),
        'c': (0.50, {'to_send': 0, 'worst_case_usd': 0}),
        'd': (0.30, None),
    }
    r = estimate_step(tmp_path, books, 10, LANG_TAGS='on')
    lb = float(costs.own_language_bound(str(tmp_path / 'runs' / 'batches' / 'bx' / 'a' / 'language_estimate.json')))
    assert lb == costs.round_up(1.234) and r.returncode == 0, r.stderr
    assert f'Max Estimated Cost: ${0.60 + 0.40 + 0.50 + 0.30 + lb:.2f} for 4 PDFs' in r.stdout, (
        r.stdout
    )  # only a's language step: b refused, c sends nothing, d has none
    assert (
        f'language tags up to ${lb:.2f}' in r.stdout.split('\n  b ')[0] and r.stdout.count('language tags up to') == 1
    )
    assert 'Expected Cost: $1.30 for 4 PDFs' in r.stdout  # 0.30 + 0.20 + 0.25 + 0.15 + a's 0.40
    shown = json.loads((tmp_path / 'runs' / 'batches' / 'bx' / '.shown.json').read_text())
    assert shown['ceiling_usd'] == pytest.approx(1.80 + lb)


def test_the_batch_estimate_says_what_its_figures_are_from(tmp_path):
    """#227: figure costs borrowed from the earlier model, and a credit that is the key's limit alone, are said once under the total."""
    from lib import costs, costhistory

    plain = estimate_step(tmp_path / 'x', {'a': (0.60, None), 'b': (0.40, None)}, 10).stdout
    assert costhistory.EARLIER_NOTE not in plain and ' · Credit: $50.00' in plain
    said = estimate_step(
        tmp_path / 'y',
        {'a': (0.60, LE), 'b': (0.40, None)},
        10,
        {'expected': {'usd': 0.3, 'earlier_model': True}, 'credit_is_key_limit': True},
        LANG_TAGS='on',
    ).stdout
    assert (
        f'Expected Cost: $1.00 for 2 PDFs. {costhistory.EARLIER_NOTE}\n' in said
        and said.count(costhistory.EARLIER_NOTE) == 1
        and f' · Credit: Up to $50.00 ({costs.KEY_LIMIT_NOTE})' in said
    ), said


def test_the_batch_limit_and_the_credit_count_the_language_step(tmp_path):
    from lib import costs

    over = estimate_step(tmp_path / 'x', {'a': (0.60, {**LE, 'worst_case_usd': 3.0})}, 2, LANG_TAGS='on')
    want = f'could cost up to ${costs.up(0.60 + costs.round_up(3.0)):.2f}, more than the limit of $2.00 per batch'
    assert over.returncode != 0 and want in over.stdout + over.stderr, over.stdout + over.stderr
    capped = estimate_step(
        tmp_path / 'y', {'a': (0.60, {**LE, 'worst_case_usd': 3.0})}, 2, LANG_TAGS='on', LANGUAGE_MAX_USD='1'
    )
    assert capped.returncode == 0 and 'Max Estimated Cost: $1.60' in capped.stdout, (
        capped.stdout + capped.stderr
    )  # bound to the language limit, as step 2 is
    credit = estimate_step(
        tmp_path / 'z',
        {'a': (0.60, {**LE, 'worst_case_usd': 60.0}), 'b': (0.5, None)},
        500,
        LANG_TAGS='on',
        LANGUAGE_MAX_USD='60',
    )
    assert credit.returncode != 0 and 'more than the $50.00 of credit left' in credit.stdout + credit.stderr


@pytest.mark.parametrize(
    'cap, credit, goes', [(1.8, 50.0, False), (1.800147, 50.0, True), (9, 1.8, False), (9, 1.800147, True)]
)
def test_the_batch_adds_up_the_exact_amounts(tmp_path, cap, credit, goes):
    """Three PDFs of $0.600049 are over $1.80, and just fit into $1.800147, whatever the four places shown add up to."""
    exact = {'worst_case_exact_usd': 0.600049, 'credit_available_usd': credit}
    r = estimate_step(tmp_path, {name: (0.6001, None) for name in 'abc'}, cap, exact)
    assert (r.returncode == 0) == goes, r.stdout + r.stderr
    assert goes or 'could cost up to $1.81, more than the' in r.stderr
    if goes:
        parts = json.loads((tmp_path / 'runs' / 'batches' / 'bx' / '.limits.json').read_text())
        assert parts == {name: 0.600049 for name in 'abc'}


def test_language_tags_off_leaves_the_maximum_as_before(tmp_path):
    for env in ({}, {'LANG_TAGS': 'off'}):
        r = estimate_step(tmp_path / str(len(env)), {'a': (0.60, LE)}, 10, **env)
        assert (
            r.returncode == 0 and 'Max Estimated Cost: $0.60 for 1 PDF' in r.stdout and 'language tags' not in r.stdout
        ), r.stdout
