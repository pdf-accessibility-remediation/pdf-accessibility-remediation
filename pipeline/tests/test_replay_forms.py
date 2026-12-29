"""#227: the forms a saved reply can have (lib/replies.py read): an API response, the AI's text, or a work order saved as plain JSON. Each is
known by what it says it is; an error, a damaged file and one that could be two things are refused before anything is decided. Made-up book, no model.

    python -m pytest tests/test_replay_forms.py -q
"""

import html, json
import pytest
from lib import replies as R
from test_figure_requests_run import book, decide, run_api, small_audit  # noqa: F401  (book is a fixture)

PDF = 'a' * 64
ORDER = {
    'schema': 'workorder/0.2',
    'alt': [{'obj': '6 0', 'alt': 'A small block.'}],
    'deferrals': [{'what': 'Look at page 1', 'why': 'made up', 'topic': 'Links'}],
}
PLAIN = json.dumps(ORDER, indent=1)
fenced = lambda t: f'Here it is:\n```json\n{t}\n```\n'
envelope = lambda t, **kw: json.dumps(
    {'id': 'gen-1', 'model': 'maker/model', 'choices': [{'message': {'content': t}, 'finish_reason': 'stop'}], **kw}
)
said = lambda d: d['choices'][0]['message']['content']


# ---- which form
def test_each_form_is_known_by_what_it_says():
    d, form = R.read(envelope(fenced(PLAIN)), PDF)
    assert form == 'response' and d['model'] == 'maker/model' and said(d) == fenced(PLAIN)
    d, form = R.read(fenced(PLAIN), PDF)
    assert form == 'text' and said(d) == fenced(PLAIN)
    for t in (PLAIN, json.dumps(ORDER), '\n ' + PLAIN + '\n', '\ufeff' + PLAIN):
        d, form = R.read(t, PDF)
        assert form == 'work order' and json.loads(said(d)) == ORDER
    assert (
        R.read(json.dumps({'schema': 'workorder/0.1'}), PDF)[1] == 'work order'
        and R.read(json.dumps({**ORDER, 'source': {'sha256': PDF}, 'decided_by': 'maker/model'}), PDF)[1]
        == 'work order'
    )


ERR = {'code': 429, 'message': 'Rate limit exceeded'}


@pytest.mark.parametrize(
    'raw, why',
    [
        (json.dumps({'error': ERR}), 'error from OpenRouter.*429.*Rate limit'),
        (json.dumps({'error': 'no credit'}), 'no credit'),
        (json.dumps({'error': ERR, 'schema': 'workorder/0.2', 'alt': []}), 'error from OpenRouter'),
        (envelope(PLAIN, error=ERR), 'error from OpenRouter'),
        (json.dumps({'choices': [{'message': {'content': fenced(PLAIN)}, 'error': ERR}]}), 'error from OpenRouter'),
        (json.dumps({**ORDER, 'error': None}), 'holds an error'),
        (envelope(PLAIN, schema='workorder/0.2'), 'both'),
        (json.dumps({**ORDER, 'choices': []}), 'both'),
        (json.dumps({'choices': []}), 'no message'),
        (json.dumps({'choices': None}), 'no message'),
        (json.dumps({'choices': [{}]}), 'no message'),
        (json.dumps({'choices': [{'message': None}]}), 'no message'),
        (json.dumps({'choices': {'0': 1}}), 'no message'),
        (json.dumps({'alt': []}), 'no choices.*no schema'),
        ('{}', 'no choices'),
        (json.dumps({**ORDER, 'schema': 'record/0.1'}), 'raw_reply'),
        (json.dumps({**ORDER, 'schema': 'workorder/x'}), 'not a work order'),
        (json.dumps({**ORDER, 'schema': 2}), 'not a work order'),
        (json.dumps([ORDER]), 'neither'),
        ('"workorder/0.2"', 'neither'),
        ('7', 'neither'),
        ('null', 'neither'),
        (PLAIN.replace('"alt": [', '"alt": [], "alt": [', 1), '"alt" twice'),
        (json.dumps({**ORDER, 'source': {'file': 'x.pdf', 'sha256': 'b' * 64}}), 'another PDF'),
        (json.dumps({**ORDER, 'reviewed_by': 'Kim on 2026-12-01'}), "person's review"),
        (json.dumps({**ORDER, 'alt': [{'obj': '6 0', 'alt': 'x', 'changed_by': 'Kim'}]}), "person's review"),
        (json.dumps({**ORDER, 'alt': [{'obj': '6 0', 'alt': 'x', 'why': 'added by Kim'}]}), "person's review"),
    ],
)
def test_what_is_refused_and_why(raw, why):
    with pytest.raises(ValueError, match='(?s)' + why):
        R.read(raw, PDF)


def test_a_folders_own_paid_response_is_still_read_again():
    """It was accepted when it came. Refusing it now would lead to a second paid request."""
    own = envelope(fenced(PLAIN), error=ERR)
    assert R.read(own, PDF, own=True)[1] == 'response'
    with pytest.raises(ValueError):
        R.read(json.dumps({'error': ERR}), PDF, own=True)


def test_the_call_a_work_order_names():
    c = R.named_call(
        'maker/model-2 via OpenRouter · prompt workorder_v17.md (0123456789abcdef) with note n/1 + figures_v5.md (ff) for 3 figures'
    )
    assert c == {
        'cost_usd': None,
        'model': 'maker/model-2',
        'prompt_file': 'workorder_v17.md',
        'prompt_sha256': '0123456789abcdef',
        'date': None,
    }
    for x in (None, '', 7, 'Kim', 'no AI call: a person decides', 'maker/model via OpenRouter'):
        assert not R.named_call(x)


@pytest.mark.parametrize(
    'src, named',
    [
        ({'file': 'x.pdf', 'sha256': PDF}, True),
        ({'sha256': PDF}, True),
        (None, False),
        ({}, False),
        ({'file': 'x.pdf'}, False),
        ({'file': 'x.pdf', 'sha256': None}, False),
        ('x.pdf', False),
        ([PDF], False),
        ({'file': 'x.pdf', 'sha256': PDF, 'named_by_saved_file': False}, False),
    ],
)  # the last: filled in by an earlier run, which had nothing to check
def test_whether_a_work_order_names_its_pdf(src, named):
    o = {**ORDER, 'source': src}
    assert R.read(json.dumps(o), PDF)[1] == 'work order' and R.names_pdf(o) is named


def test_a_filled_in_pdf_is_still_refused_for_another_one():
    with pytest.raises(ValueError, match='another PDF'):
        R.read(json.dumps({**ORDER, 'source': {'sha256': 'b' * 64, 'named_by_saved_file': False}}), PDF)


# ---- through decide.py: the same decisions, checks and record whatever the form
@pytest.fixture(scope='module')
def small(book, tmp_path_factory):
    t = tmp_path_factory.mktemp('small')
    return small_audit(book, t, 3), [f['obj'] for f in book[2]['figures'][:3]], book[2]['source']['sha256']


def use(A, R_, text, name='saved.json', meta=None):
    f = R_.parent / f'{R_.name}-{name}'
    f.write_text(text, encoding='utf-8')
    if meta:
        f.with_name(f.name + '.meta.json').write_text(json.dumps(meta))
    return decide(A, R_, '--response-file', f)


load = lambda p: json.loads(p.read_text(encoding='utf-8'))


def test_one_order_in_three_forms_gives_the_same_decisions(small, tmp_path):
    A, objs, _ = small
    order = {
        **ORDER,
        'alt': [{'obj': o, 'alt': 'A small block.'} for o in objs] + [{'obj': '99999 0', 'alt': 'No such figure.'}],
        'invented_key': 1,
    }
    got = {}
    meta = {
        'model': 'maker/model',
        'original_call': {
            'cost_usd': 0.5,
            'model': 'maker/model',
            'prompt_file': 'workorder_v17.md',
            'prompt_sha256': 'abcdef012345',
            'date': '2026-10-20',
        },
    }
    for name, text in (
        ('text', fenced(json.dumps(order))),
        ('response', envelope(fenced(json.dumps(order)))),
        ('order', json.dumps(order, indent=2)),
    ):
        D = tmp_path / name
        r = use(A, D, text, meta=meta)
        assert r.returncode == 0, r.stderr + r.stdout
        got[name] = (load(D / 'workorder.json'), load(D / 'validation.json'))
        run = load(D / 'run.json')
        assert ('saved_form' in run) == (name == 'order')
        assert (
            run['original_call'] == meta['original_call']
            and run['model'] == 'maker/model'
            and not (run.get('usage') or {}).get('cost_usd')
        )
    assert (
        got['order'][0]['source'].pop('named_by_saved_file') is False and got['text'] == got['response'] == got['order']
    )
    wo, val = got['order']  # the same decisions; only the plain order says that it named no PDF
    assert (
        len(wo['alt']) == 3
        and 'invented_key' not in wo
        and len(val['dropped']) == 2
        and wo['decided_by'].startswith('maker/model via OpenRouter · prompt workorder_v17.md')
    )  # checked like any reply


def test_a_run_folders_own_work_order_keeps_who_decided_it(small, tmp_path):
    A, objs, sha = small
    by = 'maker/model via OpenRouter · prompt workorder_v14.md (0123456789abcdef)'
    order = {
        **ORDER,
        'source': {'file': 'x.pdf', 'sha256': sha},
        'decided_by': by,
        'alt': [{'obj': objs[0], 'alt': 'A small block.'}],
        'page_readings': [{'page': 1, 'text': 'read by a later step'}],
        'language_parts': {'parts': []},
    }
    D = tmp_path / 'r'
    r = use(A, D, json.dumps(order))
    assert r.returncode == 0, r.stderr
    wo, val, run = load(D / 'workorder.json'), load(D / 'validation.json'), load(D / 'run.json')
    assert (
        wo['decided_by'] == by
        and run['original_call']['model'] == 'maker/model'
        and run['original_call']['cost_usd'] is None
    )
    assert (
        'page_readings' not in wo
        and 'language_parts' not in wo
        and {x['where'] for x in val['dropped']} >= {'page_readings', 'language_parts'}
    )  # said, not silent
    r = decide(A, D, '--response-file', D / 'response.json')
    assert (
        r.returncode == 0 and load(D / 'workorder.json') == wo and load(D / 'run.json')['saved_form'] == 'work order'
    )  # a later step failed: read again
    assert run['saved_source'] == load(D / 'run.json')['saved_source'] == 'this PDF' and wo['source'] == {
        'file': load(A / 'digest.json')['source']['file'],
        'sha256': sha,
    }


def test_a_source_that_was_never_named_stays_unknown(small, tmp_path):
    """Read again after a later step failed, and used as a saved file in a further run: filling the PDF in doesn't make it checked."""
    A, _, sha = small
    D = tmp_path / 'r'
    r = use(A, D, json.dumps({**ORDER, 'alt': []}))
    assert r.returncode == 0, r.stderr
    wo = load(D / 'workorder.json')
    assert (
        load(D / 'run.json')['saved_source'] == 'not named'
        and wo['source']['sha256'] == sha
        and wo['source']['named_by_saved_file'] is False
    )
    r = decide(A, D, '--response-file', D / 'response.json')
    assert (
        r.returncode == 0 and load(D / 'run.json')['saved_source'] == 'not named' and load(D / 'workorder.json') == wo
    )
    E = tmp_path / 's'
    r = use(A, E, json.dumps(wo))
    assert (
        r.returncode == 0
        and load(E / 'run.json')['saved_source'] == 'not named'
        and load(E / 'workorder.json')['source'] == wo['source']
    )
    F = tmp_path / 't'
    r = use(A, F, json.dumps({**ORDER, 'source': {'sha256': 'b' * 64}}))
    assert r.returncode == 1 and 'another PDF' in r.stderr and not (F / 'workorder.json').exists()
    G = tmp_path / 'u'
    r = use(A, G, fenced(json.dumps({**ORDER, 'alt': []})))
    assert r.returncode == 0 and 'saved_source' not in load(G / 'run.json')  # the AI's own text never names one


@pytest.mark.parametrize('by', [None, 'written by hand for a test'])
def test_an_order_without_its_call_never_gets_todays_model(small, tmp_path, by):
    A, objs, _ = small
    D = tmp_path / 'r'
    r = use(A, D, json.dumps({**ORDER, 'alt': [], **({'decided_by': by} if by else {})}))
    assert r.returncode == 0, r.stderr
    run = load(D / 'run.json')
    assert (
        load(D / 'workorder.json')['decided_by'] == (by or 'not recorded in the saved work order')
        and run['model'] is None
        and run['prompt_file'] is None
        and 'original_call' not in run
    )


@pytest.mark.parametrize(
    'text, why',
    [
        (json.dumps({'error': ERR}), 'error from OpenRouter'),
        (fenced(json.dumps({'error': ERR})), 'an error, not a work order'),
        ('HTTP 429 ' + json.dumps({'error': ERR}), 'an error, not a work order'),
        (PLAIN[:-20], 'could not parse'),
        (PLAIN + '\n' + PLAIN, 'could not parse'),
        ('', 'could not parse'),
        ('<html>502 Bad Gateway</html>', 'could not parse'),
        (json.dumps({'alt': []}), 'no schema'),
    ],
)
def test_a_refused_file_leaves_no_work_order(small, tmp_path, text, why):
    D = tmp_path / 'r'
    r = use(small[0], D, text)
    assert r.returncode == 1 and why in r.stderr, r.stderr
    assert (
        not (D / 'workorder.json').exists() and 'Traceback' not in r.stderr and load(D / 'run.json').get('parse_error')
    )


# ---- the whole run
def test_a_plain_order_runs_to_the_end_without_a_request(book, tmp_path):
    src, _, d = book
    f = tmp_path / 'order.json'
    f.write_text(json.dumps({**ORDER, 'alt': [{'obj': d['figures'][0]['obj'], 'alt': 'A small block.'}]}))
    r = run_api(src, tmp_path / 'run', REPLY=f, AUTO=1, LANG_TAGS='off', PAGE_READS='off')
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    rec = load(next(tmp_path.rglob('record.json')))
    review = next(tmp_path.rglob('review.md')).read_text(encoding='utf-8')
    assert (
        rec['run']['saved_form'] == 'work order'
        and not rec.get('cost_total_usd')
        and 'model not recorded' in review
        and 'prompt not recorded' in review
        and 'A small block.' in json.dumps(rec['workorder'])
    )
    assert (
        rec['run']['saved_source'] == 'not named'
        and rec['workorder']['source']['named_by_saved_file'] is False
        and "doesn't say which PDF it was made for" in review
        and "doesn't say which PDF it was made for"
        in html.unescape(next(tmp_path.rglob('review.html')).read_text(encoding='utf-8'))
    )
    g = tmp_path / 'again.json'
    g.write_text(rec['raw_reply'], encoding='utf-8')
    r = run_api(src, tmp_path / 'run2', REPLY=g, AUTO=1, LANG_TAGS='off', PAGE_READS='off')
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]  # a replay of that run
    assert load(next((tmp_path / 'run2').rglob('record.json')))['run']['saved_source'] == 'not named'
    f.write_text(json.dumps({**json.loads(f.read_text()), 'source': d['source']}))
    r = run_api(src, tmp_path / 'run3', REPLY=f, AUTO=1, LANG_TAGS='off', PAGE_READS='off')
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    rec = load(next((tmp_path / 'run3').rglob('record.json')))
    assert (
        rec['run']['saved_source'] == 'this PDF'
        and 'named_by_saved_file' not in rec['workorder']['source']
        and "doesn't say which PDF" not in next((tmp_path / 'run3').rglob('review.md')).read_text(encoding='utf-8')
    )
