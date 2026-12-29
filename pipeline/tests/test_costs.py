"""test_costs.py: the expected cost and the money rules of #65 (costs in dollars and an expected cost): lib/costs.py's
allowance, wording and batch sums, lib/costhistory.py's fit, seed and ledger, and the committed seed itself. No model, no network.

    python -m pytest tests/test_costs.py -q
"""

import os, re, json, sys, hashlib, multiprocessing
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import costs as C, costhistory as H

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import cost_backtest as BT
from test_figure_requests_run import book  # noqa: F401  (a fixture: the audited figure book, for #155's estimate tests)

MODEL = 'anthropic/claude-sonnet-5.5'


def row(book, i=0, input_est=60000, output=9000, kind='workorder', date=None, billed=None, model=MODEL, **kw):
    return {
        'kind': kind,
        'model': model,
        'prompt': 'workorder_v10.md',
        'input_est': input_est,
        'input_billed': billed or input_est,
        'output': output,
        'images': 3,
        'forms': 0,
        'date': date or f'2026-10-{1 + i % 28:02d}T10:00:{i % 60:02d}',
        'book': book,
        **kw,
    }


def history(calls=12, books=6, spread=True):
    """calls from books, with output rising with input and a little spread."""
    out = []
    for i in range(calls):
        k = i % books
        s = 1 + 0.05 * (i % 3) if spread else 1
        out.append(row(f'b{k:02d}', i, input_est=40000 + 5000 * k + 100 * i, output=int((6000 + 800 * k) * s)))
    return out


P = dict(price_in=2e-6, price_out=10e-6)


def ask(hist, input_est=60000, max_tokens=48000, ceiling=0.61, kind='workorder', **kw):
    return H.expected(
        [{'kind': kind, 'input_est': input_est, 'max_tokens': max_tokens}],
        MODEL,
        ceiling=ceiling,
        history=hist,
        **P,
        **kw,
    )


# ------------------------------------------------------------------ the allowance, the limits
@pytest.mark.parametrize('forms,want', [(0, 48000), (711, 48000), (712, 48040), (2000, 106000)])
def test_the_work_order_allowance_is_todays_rule(forms, want):
    assert C.allowance('workorder', forms) == want


def test_a_figure_request_has_32000_and_an_unknown_kind_is_refused():
    assert C.allowance('figure') == 32000
    assert [C.allowance('language', n) for n in (1, 3, 10, 27, 150)] == [
        1000,
        1400,
        2800,
        5710,
        21700,
    ]  # round 17: raised
    with pytest.raises(ValueError):
        C.allowance('nonsense')


def test_the_default_limits_are_in_one_place():
    # #155 (costs: set the default limits from the collection's estimates); before: $2, $6, $3, $8, $10
    assert C.DEFAULT_LIMITS == {
        'per_call_usd': 2.0,
        'language_usd': 25.0,
        'page_reads_usd': 25.0,
        'per_book_usd': 50.0,
        'per_batch_usd': 250.0,
    }
    assert C.LIMIT_CEILINGS == {
        'per_call_usd': 20.0,
        'language_usd': 250.0,
        'page_reads_usd': 250.0,
        'per_book_usd': 500.0,
        'per_batch_usd': 2500.0,
    }
    assert C.DEFAULT_LANGUAGE_USD == C.DEFAULT_LIMITS['language_usd']  # the alias older readers use
    assert C.limits_of({'limits': {'language_usd': 30, 'page_reads_usd': 40, 'nonsense': 9}}) == {
        **C.DEFAULT_LIMITS,
        'language_usd': 30.0,
        'page_reads_usd': 40.0,
    }


@pytest.mark.parametrize('k', list(C.LIMIT_CEILINGS))
def test_the_settings_accept_each_limit_up_to_its_ceiling(k):
    from webapp import config as CF

    top = C.LIMIT_CEILINGS[k]
    CF.check_limits({k: top})  # at the ceiling: accepted
    CF.check_limits({k: int(top)})
    for bad in (top + 0.01, 0, -1, True, '5'):
        with pytest.raises(CF.Bad, match=f'limits.{k} must be a number of dollars above 0 and at most {top:g}'):
            CF.check_limits({k: bad})
    with pytest.raises(CF.Bad, match="unknown key 'per_page_usd'"):
        CF.check_limits({'per_page_usd': 1})


def test_an_estimate_job_gets_the_apps_language_and_page_limits():
    """#155: the dry runs of an estimate judge the optional steps by the app's limits; other jobs, and a job's own value, are left alone."""
    from webapp import config as CF

    s = {
        'tools': {'path_prepend': [], 'VERAPDF': None},
        'runs': '.',
        'jobs': '.',
        'limits': {'language_usd': 40, 'page_reads_usd': 31.5},
    }
    e = CF.child_env(s, {'ESTIMATE': '1'}, environ={})
    assert e['LANGUAGE_MAX_USD'] == '40.00' and e['PAGE_READS_MAX_USD'] == '31.50'
    assert (
        CF.child_env({**s, 'limits': {}}, {'ESTIMATE': '1'}, environ={})['LANGUAGE_MAX_USD'] == '25.00'
    )  # the default
    assert (
        CF.child_env(s, {'ESTIMATE': '1', 'LANGUAGE_MAX_USD': '0.00'}, environ={})['LANGUAGE_MAX_USD'] == '0.00'
    )  # the job's own wins
    assert 'LANGUAGE_MAX_USD' not in CF.child_env(
        s, {'AUTO': '1'}, environ={}
    ) and 'PAGE_READS_MAX_USD' not in CF.child_env(s, {}, environ={})


@pytest.mark.parametrize(
    'kind,worst,limit,spent,want',
    [
        (
            'language',
            31.2,
            25,
            0,
            'The language suggestions could cost up to $31.20, more than the limit of $25.00 for language suggestions. To include them, '
            'the limit for language suggestions must be at least $32. It can be raised on the Settings page.',
        ),
        (
            'per_book',
            60.9,
            50,
            7,
            'This PDF could cost up to $67.90, including $7.00 already spent, more than the limit of $50.00 per PDF. To run it, '
            'the limit per PDF must be at least $68. It can be raised on the Settings page.',
        ),
        (
            'per_batch',
            279.11,
            250,
            0,
            'This batch could cost up to $279.11, more than the limit of $250.00 per batch. To run the whole batch, '
            'the limit per batch must be at least $280. It can be raised on the Settings page.',
        ),
        (
            'page_reads',
            25.0,
            24.5,
            0,
            'The AI reading of scanned pages could cost up to $25.00, more than the limit of $24.50 for the AI reading of scanned pages. '
            'To include it, the limit for the AI reading of scanned pages must be at least $25. It can be raised on the Settings page.',
        ),
        (
            'per_call',
            2.001,
            2,
            0,
            'One AI request could cost up to $2.01, more than the limit of $2.00 per AI request. To send it, '
            'the limit per AI request must be at least $3. It can be raised on the Settings page.',
        ),
        (
            'per_batch',
            2600,
            2500,
            0,
            'This batch could cost up to $2600.00, more than the limit of $2500.00 per batch. To run the whole batch, '
            'the limit per batch must be at least $2600. It can be raised on the Settings page.',
        ),
    ],
)
def test_one_sentence_for_every_refusal_for_a_limit(kind, worst, limit, spent, want):
    w = C.over_limit_words(kind, worst, limit, spent)
    assert w == want and '_USD' not in w and '"' not in w


def test_the_retry_limits_are_the_persons_real_limits():
    assert C.retry_env(C.limits_of({'limits': {'per_call_usd': 3, 'per_book_usd': 7}})) == {
        'FIGURE_RETRY_MAX_USD': '3.00',
        'FIGURE_RETRY_BOOK_MAX_USD': '7.00',
    }


# ------------------------------------------------------------------ the expected figure
def test_too_little_history_gives_no_figure():
    assert ask(history(11, 6))['none'] == 'too_few'
    assert ask(history(20, 5)) == {'none': 'too_few', 'kind': 'workorder', 'calls': 20, 'books': 5}


def test_the_minimum_of_12_calls_from_6_books_gives_a_figure():
    x = ask(history(12, 6))
    assert x['usd'] > 0 and x['low'] <= x['usd'] <= x['high'] and x['basis'] == {'calls': 12, 'books': 6}


def test_a_request_larger_than_any_learned_still_gets_a_figure_and_says_so():
    h = history(30, 6)
    top = max(r['input_est'] for r in h)
    assert 'beyond' not in ask(h, input_est=top)
    x = ask(h, input_est=top + 1, ceiling=9)
    assert x['usd'] > 0 and x['beyond'] is True and 'none' not in x
    assert H.terminal_line(x).endswith('; larger than any request learned from, so it may read high')


def test_a_figure_for_a_much_larger_request_keeps_to_both_limits():
    h = history(30, 6)
    x = ask(h, input_est=5_000_000, max_tokens=48000, ceiling=11)
    assert x['usd'] <= 11 and x['high'] <= 11
    m = H.learn(sorted(h, key=lambda r: r['date']))
    assert max(H.predict(m, 5_000_000, 48000)) == 48000


def test_the_note_for_a_larger_request_is_one_wording_for_a_pdf_and_a_batch():
    x = {'usd': 1.0, 'low': 0.8, 'high': 1.2, 'basis': {'calls': 80, 'books': 30}, 'beyond': True}
    assert H.beyond_note(x) in H.terminal_line(x) and H.beyond_note({'usd': 1.0}) == ''
    sh = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'batch_api.sh'), encoding='utf-8'
    ).read()
    assert 'costhistory.beyond_note(x)' in sh


def test_an_old_reason_in_a_stored_estimate_still_reads_properly():
    assert H.terminal_line({'none': 'above_history'}) == 'Expected Cost: Not Available Yet'


def test_the_terminal_names_the_thinner_of_two_histories():
    wo, fig = history(40, 8), [dict(r, kind='figure') for r in history(19, 6)]
    q = [
        {'kind': 'workorder', 'input_est': 60000, 'max_tokens': 48000},
        {'kind': 'figure', 'input_est': 60000, 'max_tokens': 32000},
    ]
    assert H.expected(q, MODEL, ceiling=9, history=wo + fig, **P)['basis'] == {'calls': 19, 'books': 6}


def test_a_cut_off_in_the_folder_gives_no_figure():
    assert ask(history(30, 6), cut_off=True) == {'none': 'cut_off'}


def test_the_figure_never_passes_the_ceiling_or_the_allowance():
    x = ask(history(30, 6), ceiling=0.05)
    assert x['usd'] == 0.05 and x['high'] == 0.05 and x['low'] <= 0.05
    h = history(30, 6, spread=False)
    top = max(r['input_est'] for r in h)
    m = H.learn(sorted(h, key=lambda r: r['date']))
    assert max(H.predict(m, top, 100)) == 100
    assert ask(h, input_est=top, max_tokens=100, ceiling=9)['usd'] == pytest.approx(
        top * m['input_ratio'] * 2e-6 + 100 * 10e-6, abs=1e-4
    )


def test_a_multi_request_book_adds_its_requests_and_needs_both_kinds():
    wo, fig = history(30, 6), [dict(r, kind='figure') for r in history(30, 6)]
    q = [
        {'kind': 'workorder', 'input_est': 60000, 'max_tokens': 48000},
        {'kind': 'figure', 'input_est': 60000, 'max_tokens': 32000},
    ]
    both = H.expected(q, MODEL, ceiling=9, history=wo + fig, **P)
    assert both['usd'] == pytest.approx(2 * ask(wo, ceiling=9)['usd'], abs=1e-3)
    assert H.expected(q, MODEL, ceiling=9, history=wo, **P)['none'] == 'too_few'


def test_each_request_can_name_its_own_model_and_price():
    """#227: page readings of both kinds in one estimate, each sent to its own model. The larger one had the other's history and price."""
    of = lambda m, out: [row(f'b{i % 6}', i, kind='page', model=m, output=out) for i in range(12)]
    q = {'kind': 'page', 'input_est': 60000, 'max_tokens': 32000}
    x = H.expected(
        [q, {**q, 'model': 'google/other', 'prices': (1e-6, 5e-6)}],
        MODEL,
        ceiling=9,
        history=of(MODEL, 3000) + of('google/other', 9000),
        **P,
    )
    assert x['usd'] == pytest.approx(60000 * 2e-6 + 3000 * 10e-6 + 60000 * 1e-6 + 9000 * 5e-6, abs=1e-3)
    assert (
        H.expected([{**q, 'model': 'google/other'}], MODEL, ceiling=9, history=of(MODEL, 3000), **P)['none']
        == 'too_few'
    )


def test_a_new_default_learns_from_the_model_it_replaced_until_it_has_enough():
    """#227: the move to Sonnet 5.6. Its figure requests had no history, so any PDF with one lost its Expected Cost."""
    new, old = next(iter(H.EARLIER.items()))
    of = lambda m, n, out, books=6: [row(f'b{i % books}', i, kind='figure', model=m, output=out) for i in range(n)]
    go = lambda h, m=new: H.expected(
        [{'kind': 'figure', 'input_est': 60000, 'max_tokens': 32000}], m, ceiling=9, history=h, **P
    )
    usd = lambda out: pytest.approx(60000 * 2e-6 + out * 1e-5, abs=1e-3)
    assert go(of(old, 19, 9000))['usd'] == usd(9000) and go(of(old, 19, 9000))['basis'] == {'calls': 19, 'books': 6}
    assert go(of(old, 19, 9000) + of(new, 3, 9000))['basis'] == {'calls': 22, 'books': 6}  # its own few count too
    assert go(of(old, 19, 9000) + of(new, 12, 4000))['usd'] == usd(
        4000
    )  # enough of its own: the other's no longer count
    x = go(of(old, 5, 9000) + of(new, 3, 9000))
    assert (x['none'], x['calls']) == ('too_few', 3)  # both too few: its own count is named
    assert go(of(new, 19, 9000), old)['none'] == 'too_few'  # never the other way round


def test_the_default_model_has_a_figure_for_every_kind_on_a_new_computer():
    import re as _re

    m = _re.search(
        r"^DEFAULT_MODEL = '([^']+)'",
        open(os.path.join(os.path.dirname(H.SEED), '..', 'decide.py'), encoding='utf-8').read(),
        _re.M,
    ).group(1)
    for kind, est, room in (('workorder', 60000, 48000), ('figure', 40000, 32000), ('page', 4500, 8000)):
        assert 'none' not in H.expected(
            [{'kind': kind, 'input_est': est, 'max_tokens': room}], m, ceiling=9, history=H.seed_rows(), **P
        ), kind


def test_a_request_that_names_its_prompt_learns_from_that_prompt_when_it_can():
    """#227: Hawaiian and CJK page readings share the kind "page", and now the model."""
    of = lambda prompt, n, out: [
        row(f'b{i % 6}', i, kind='page', input_est=4500, output=out, prompt=prompt) for i in range(n)
    ]
    go = lambda h, **q: H.expected(
        [{'kind': 'page', 'input_est': 4500, 'max_tokens': 8000, **q}], MODEL, ceiling=9, history=h, **P
    )
    usd = lambda out: pytest.approx(4500 * 2e-6 + out * 1e-5, abs=2e-4)
    h = of('page_a.md', 20, 1200) + of('page_b.md', 20, 600)
    assert go(h, prompt='page_a.md')['usd'] == usd(1200) and go(h, prompt='page_b.md')['usd'] == usd(600)
    two = H.expected(
        [{'kind': 'page', 'input_est': 4500, 'max_tokens': 8000, 'prompt': p} for p in ('page_a.md', 'page_b.md')],
        MODEL,
        ceiling=9,
        history=h,
        **P,
    )
    assert two['usd'] == pytest.approx(2 * 4500 * 2e-6 + 1800 * 1e-5, abs=4e-4)
    assert (
        go(h, prompt='page_c.md') == go(h)
        and go(of('page_a.md', 20, 1200) + of('page_b.md', 4, 600), prompt='page_b.md')['basis']['calls'] == 24
    )  # too few of it: every page


def test_models_and_kinds_are_learned_apart():
    h = history(30, 6)
    assert (
        H.expected(
            [{'kind': 'workorder', 'input_est': 60000, 'max_tokens': 48000}],
            'anthropic/other',
            ceiling=9,
            history=h,
            **P,
        )['none']
        == 'too_few'
    )


def test_only_the_last_80_calls_are_learned_from():
    assert H.learn(sorted(history(200, 8), key=lambda r: r['date']))['calls'] == 80


def test_the_terminal_line_names_the_range_and_why_none():
    assert (
        H.terminal_line({'usd': 0.31, 'low': 0.22, 'high': 0.43, 'basis': {'calls': 80, 'books': 29}})
        == 'Expected Cost: $0.31 (usually $0.22–$0.43), from the last 80 requests (29 PDFs)'
    )
    assert (
        H.terminal_line({'none': 'too_few', 'calls': 5, 'books': 1})
        == 'Expected Cost: Not Available Yet (5 past requests of this kind, from 1 PDF; needs 12 from 6)'
    )


# ------------------------------------------------------------------ seed + ledger: each call once, each book once
def ledger(tmp_path, *rows, raw=''):
    p = tmp_path / '.cost-history.jsonl'
    p.write_text(''.join(json.dumps(r) + '\n' for r in rows) + raw, encoding='utf-8')
    return str(p)


def seed(tmp_path, *rows):
    p = tmp_path / 'seed.json'
    p.write_text(json.dumps({'format': 'cost-seed/1', 'rows': list(rows)}), encoding='utf-8')
    return str(p)


def test_a_call_in_both_seed_and_ledger_counts_once(tmp_path):
    """Rebuilding the seed after the ledger recorded a call must not double it: no book id is needed to see it is the same call."""
    a = row('b01', 1)
    got = H.rows(ledger(tmp_path, dict(a, book='ab12cd34ab12cd34', **{'pass': '1', 'attempt': 1})), seed(tmp_path, a))
    assert len(got) == 1


def test_a_book_in_both_counts_as_one_book_through_the_local_labels(tmp_path):
    a = row('b01', 1)
    new = dict(row('ab12cd34ab12cd34', 2, output=9100), **{'pass': '1', 'attempt': 1})
    L = ledger(tmp_path, new)
    S = seed(tmp_path, a)
    assert {r['book'] for r in H.rows(L, S)} == {'b01', 'ab12cd34ab12cd34'}  # no labels file (another computer): two
    (tmp_path / H.LABELS_NAME).write_text(json.dumps({'ab12cd34ab12cd34': 'b01'}))
    assert {r['book'] for r in H.rows(L, S)} == {'b01'} and len(H.rows(L, S)) == 2


def test_the_ledger_key_drops_a_duplicate_line(tmp_path):
    r = dict(row('x', 1), **{'pass': '2', 'attempt': 1})
    assert len(H.rows(ledger(tmp_path, r, r, dict(r, attempt=2, output=9001)), seed(tmp_path))) == 2
    twin = dict(
        r, input_billed=r['input_billed'] + 5, output=8000
    )  # another folder's paid call, started in the same second (#227, R10)
    assert [x['output'] for x in H.rows(ledger(tmp_path, r, twin, r, twin), seed(tmp_path))] == [9000, 8000]


def test_a_malformed_or_half_written_line_is_skipped(tmp_path):
    r = row('x', 1)
    assert len(H.rows(ledger(tmp_path, r, raw='{"kind": "workorder", "mod\nnot json\n{}\n[1]\n'), seed(tmp_path))) == 1


def test_no_ledger_is_the_seed_alone(tmp_path):
    S = seed(tmp_path, row('b01', 1))
    assert len(H.rows(str(tmp_path / 'absent.jsonl'), S)) == 1 and len(H.rows('', S)) == 1


def seed_run(R, started):
    R.mkdir(parents=True)
    (R / '_intake').mkdir()
    (R / '_intake' / 'intake.json').write_text(json.dumps({'original': {'sha256': 'a' * 64}}))
    (R / 'run.json').write_text(
        json.dumps(
            {
                'model': MODEL,
                'started': started,
                'usage': {'cost_usd': 1, 'prompt_tokens': 1234, 'completion_tokens': 567},
                'finish_reason': 'stop',
                'estimate': {'input_tokens': 2000, 'images': 1},
            }
        )
    )


def test_a_rebuilt_seed_takes_only_calls_in_the_seed_or_the_ledger(tmp_path):
    """review 08 L1: a folder with a paid-looking call and an original on record isn't proof the call was real."""
    import cost_seed

    seed_run(tmp_path / 'fake', '2026-11-09T10:00:00')
    rows, dropped, unproved = cost_seed.collect(str(tmp_path))
    assert rows == [] and unproved == 1 and dropped == 0
    H.append(
        {
            'kind': 'workorder',
            'model': MODEL,
            'prompt': 'p',
            'input_est': 2000,
            'input_billed': 1234,
            'output': 567,
            'images': 1,
            'forms': 0,
            'date': '2026-11-09T10:00:00',
            'book': 'x',
            'pass': '1',
            'attempt': 1,
        }
    )
    rows, dropped, unproved = cost_seed.collect(str(tmp_path))
    assert len(rows) == 1 and unproved == 0  # conftest's own ledger for this test


def test_a_rebuilt_seed_has_one_row_per_finished_call_like_the_ledger():
    """review 06 L3: a request's usage is the sum of its calls. A cut-off is left out; each call that finished is a row of its own."""
    import cost_seed

    U = lambda out: {'prompt_tokens': 100, 'completion_tokens': out}
    base = {'usage': {'cost_usd': 1, 'prompt_tokens': 200, 'completion_tokens': 99999}, 'finish_reason': None}
    run = {
        'model': MODEL,
        'started': '2026-11-08T10:00:00',
        'passes': [
            {
                'pass': '2',
                **base,
                'calls': [
                    {'finish_reason': 'length', 'usage': U(32000)},
                    {'finish_reason': 'stop', 'usage': U(40000), 'doubled': True},
                ],
            },
            {
                'pass': '3',
                **base,
                'calls': [{'finish_reason': 'stop', 'usage': U(500)}, {'finish_reason': 'stop', 'usage': U(600)}],
            },
            {'pass': '4', **base, 'calls': [{'finish_reason': 'length', 'usage': U(32000)}]},
            {'pass': '5', **base, 'finish_reason': 'stop', 'calls': [{'finish_reason': 'stop'}]},
        ],
        'estimate': {'passes': [{'pass': str(i), 'input_tokens': 5000, 'images': 3} for i in range(2, 6)]},
    }
    rows = cost_seed.calls_of(run, 'x')
    assert [r['output'] for r in rows] == [40000, 500, 600, 99999] and all(
        r['input_est'] == 5000 and r['kind'] == 'figure' for r in rows
    )  # the last: an older record, no per-call usage


def lang_run(R, started, n=2, cost=0.12, base=1000):
    """A run folder with a finished language step of n requests (#176 round 06, item 8): as name_languages.py keeps them."""
    R.mkdir(parents=True)
    (R / '_intake').mkdir()
    (R / 'language_requests').mkdir()
    (R / '_intake' / 'intake.json').write_text(json.dumps({'original': {'sha256': 'b' * 64}}))
    req = {
        'book': {'title': 'T', 'language': 'en'},
        'snippets': [{'s': 1, 'text': 'A made up [[1|velunka]] here.'}],
        'items': [{'id': '1', 'form': 'velunka', 'class': ['unknown'], 'italic': False, 'places': 1, 's': [1]}],
    }
    for i in range(1, n + 1):
        (R / 'language_requests' / f'{i:03d}.request.json').write_text(
            json.dumps(
                {
                    'messages': [
                        {'role': 'system', 'content': 'The prompt.'},
                        {'role': 'user', 'content': json.dumps(req)},
                    ]
                }
            )
        )
    rs = [
        {
            'n': i,
            'ids': ['1'],
            'finish': 'stop',
            'input_tokens': base + i,
            'output_tokens': 300 + i,
            'cost_usd': cost,
            'sent_at': base + 1.0 + i,
        }
        for i in range(1, n + 1)
    ]
    (R / 'language_run.json').write_text(
        json.dumps({'model': MODEL, 'prompt_file': 'language_v3.md', 'started': started, 'requests': rs})
    )


def test_a_rebuilt_seed_takes_the_language_steps_requests_once():
    """#176 round 06, item 8: each finished, priced language request is a row of kind language, its input estimate counted
    from the saved request; a copy of the run counts once; an older prompt, a cut-off and an unpriced request are left out;
    --skip leaves out the stress runs."""
    import cost_seed, tempfile, pathlib
    from lib import langreq

    with tempfile.TemporaryDirectory() as d:
        T = pathlib.Path(d)
        lang_run(T / 'book', '2026-11-20T10:00:00')
        lang_run(T / 'copy', '2026-11-20T10:00:00')
        lang_run(T / 's200', '2026-11-21T10:00:00', cost=0.2, base=5000)
        R = T / 'old'
        lang_run(R, '2026-11-19T10:00:00')
        j = json.loads((R / 'language_run.json').read_text())
        j['prompt_file'] = 'language_v1.md'
        (R / 'language_run.json').write_text(json.dumps(j))
        R = T / 'cut'
        lang_run(R, '2026-11-18T10:00:00')
        j = json.loads((R / 'language_run.json').read_text())
        j['requests'][0]['finish'] = 'length'
        j['requests'][1]['cost_usd'] = None
        j['requests'][0]['sent_at'] = j['requests'][1]['sent_at'] = 99
        (R / 'language_run.json').write_text(json.dumps(j))
        rows, dropped, unproved = cost_seed.collect(str(T), skip=r'(^|/)s[0-9]{3,5}(/|$|-)')
        assert [(r['kind'], r['input_billed'], r['output']) for r in rows] == [
            ('language', 1001, 301),
            ('language', 1002, 302),
        ] and unproved == 0
        req = json.loads(
            json.loads((T / 'book' / 'language_requests' / '001.request.json').read_text())['messages'][1]['content']
        )
        assert (
            rows[0]['input_est'] == langreq.size(req, 'The prompt.')
            and rows[0]['prompt'] == 'language_v3.md'
            and rows[0]['forms'] == 1
        )
        assert len(cost_seed.collect(str(T))[0]) == 4  # without --skip the stress run's two are in
        assert cost_seed.collect(str(T), only='workorder')[0] == []


def test_a_rebuilt_seed_counts_each_language_request_for_the_model_that_answered_it(tmp_path):
    """#227: a retry with another model keeps the finished requests, so one record can hold two models' calls."""
    import cost_seed

    lang_run(tmp_path / 'book', '2026-11-20T10:00:00')
    p = tmp_path / 'book' / 'language_run.json'
    j = json.loads(p.read_text())
    j['requests'][0]['model'] = 'other/model'
    p.write_text(json.dumps(j))  # the second: the record's own
    assert [(r['model'], r['output']) for r in cost_seed.collect(str(tmp_path))[0]] == [
        ('other/model', 301),
        (MODEL, 302),
    ]


def test_the_committed_seed_gives_the_language_step_a_figure():
    """#176 round 06, item 8: 6 books and 12 requests at least (41 and 392 when seeded), so a new computer has an expected
    cost for the language step; the backtest's forward check holds."""
    L = [r for r in H.seed_rows() if r['kind'] == 'language']
    assert len(L) >= 12 and len({r['book'] for r in L}) >= 6
    x = H.expected(
        [{'kind': 'language', 'input_est': 22000, 'max_tokens': 24000}], MODEL, ceiling=1.0, history=H.seed_rows(), **P
    )
    assert 0.05 < x['usd'] < 0.3 and x['basis']['calls'] == 80
    F = BT.forward(kind='language')
    assert len(F) >= 200 and BT.rate(F, BT.inside) >= 0.80 and BT.rate(F, BT.within(0.5)) >= 0.95


def test_the_committed_seed_gives_cjk_page_readings_a_figure():
    """#119's CJK page readings (read_pages.py, google/gemini-3.8-flash), seeded from the ledger in #211's round: 12 readings
    from 6 books, so a new computer has an expected cost for them instead of "Not Available Yet"."""
    G = [r for r in H.seed_rows() if r['kind'] == 'page' and r['model'] == 'google/gemini-3.8-flash']
    assert len(G) >= H.MIN_CALLS and len({r['book'] for r in G}) >= H.MIN_BOOKS
    x = H.expected(
        [{'kind': 'page', 'input_est': 4500, 'max_tokens': 8000}],
        'google/gemini-3.8-flash',
        0.825e-6,
        4.125e-6,
        ceiling=0.04,
        history=H.seed_rows(),
    )
    assert 'none' not in x and 0 < x['usd'] < 0.04 and x['basis'] == {'calls': 12, 'books': 6}
    # #227: the model read_pages.py uses for them now, at its price: the test's real scans cost $0.015 a page
    import re as _re

    m = _re.search(
        r"^CJK_MODEL = '([^']+)'",
        open(os.path.join(os.path.dirname(H.SEED), '..', 'read_pages.py'), encoding='utf-8').read(),
        _re.M,
    ).group(1)
    S = [
        r for r in H.seed_rows() if r['kind'] == 'page' and r['model'] == m and r['prompt'] == 'page_reading_cjk_v1.md'
    ]
    assert len(S) >= H.MIN_CALLS and len({r['book'] for r in S}) >= H.MIN_BOOKS
    x = H.expected(
        [{'kind': 'page', 'input_est': 4500, 'max_tokens': 8000}], m, ceiling=0.0912, history=H.seed_rows(), **P
    )
    assert 'none' not in x and 0.01 < x['usd'] < 0.02


def test_a_rebuilt_seed_takes_page_readings_from_the_ledger(tmp_path):
    """tools/cost_seed.py --only page: the ledger's page rows, their book id kept as it is (already sha-based, never hashed
    again, so the labels file's key matches the ledger's)."""
    import cost_seed

    r = {
        'kind': 'page',
        'model': 'google/gemini-3.8-flash',
        'prompt': 'page_reading_cjk_v1.md',
        'input_est': 4100,
        'input_billed': 1275,
        'output': 199,
        'images': 1,
        'forms': 0,
        'date': '2026-12-03T19:24:13',
        'book': 'ab12cd34ab12cd34',
        'pass': '11',
        'attempt': 1,
    }
    H.append(r)
    H.append(dict(r, kind='workorder'))
    rows, dropped, unproved = cost_seed.collect(str(tmp_path), only='page')
    assert [(x['kind'], x['_bid'], x['output']) for x in rows] == [
        ('page', 'ab12cd34ab12cd34', 199)
    ] and dropped == unproved == 0
    assert cost_seed.collect(str(tmp_path), only='language')[0] == []


def test_the_seed_gives_the_language_steps_own_model_a_figure():
    """#227: the default model changed, and history is kept per model: without the new one's calls in the seed, a new
    computer showed "Not Available Yet" for every PDF until it had made 12 requests on 6 PDFs."""
    import re as _re

    src = open(os.path.join(os.path.dirname(H.SEED), '..', 'name_languages.py'), encoding='utf-8').read()
    m = _re.search(r"^DEFAULT_MODEL = '([^']+)'", src, _re.M).group(1)
    for kind, est, room, top in (('language', 14000, 24000, 0.27), ('workorder', 60000, 48000, 0.61)):
        x = H.expected(
            [{'kind': kind, 'input_est': est, 'max_tokens': room}], m, ceiling=top, history=H.seed_rows(), **P
        )
        assert 'none' not in x and 0.04 < x['usd'] < top, (kind, x)


def test_one_models_calls_are_added_from_the_ledger_alone(tmp_path, monkeypatch):
    """tools/cost_seed.py --model: every other row stays, no run folder is read, a cut-off line and an older prompt are left out."""
    import cost_seed

    runs = tmp_path / 'runs'
    runs.mkdir()
    out = tmp_path / 'seed.json'
    NEW = 'maker/new-model'
    monkeypatch.delenv('COST_HISTORY', raising=False)
    kept = [row('b01', 1), row('b02', 2, kind='language', prompt='language_v4.md')]
    stale = row('b01', 3, model=NEW)
    out.write_text(json.dumps({'format': 'cost-seed/1', 'rows': [*kept, stale]}))
    a = row('ab12cd34ab12cd34', 5, model=NEW)
    b = row('ffffcd34ab12cd34', 6, model=NEW, kind='language', prompt='language_v4.md')
    for r in (
        a,
        dict(a),
        b,
        row('ffffcd34ab12cd34', 7, model=NEW, kind='language', prompt='language_v2.md'),
        dict(b, output=0),
        row('ab12cd34ab12cd34', 8),
    ):
        H.append(r, str(runs / H.LEDGER_NAME))
    seed_run(runs / 'book', '2026-11-09T10:00:00')
    monkeypatch.setattr(cost_seed, 'calls_of', lambda *a: pytest.fail('a run folder was read'))

    def go(*args):
        monkeypatch.setattr(sys, 'argv', ['cost_seed.py', '--runs', str(runs), '--out', str(out), *args])
        cost_seed.main()
        return H.seed_rows(str(out))

    got = go('--model', NEW)
    assert [r for r in got if r['model'] == MODEL] == kept and stale not in got
    assert [(r['kind'], r['output'], r['date']) for r in got if r['model'] == NEW] == [
        ('workorder', a['output'], a['date']),
        ('language', b['output'], b['date']),
    ]
    assert all(LABEL.match(r['book']) for r in got)
    again = go('--model', NEW, '--only', 'language')  # one kind of them: the model's other rows stay
    assert again == got
    with pytest.raises(SystemExit, match='no finished call of maker/other'):
        go('--model', 'maker/other')
    assert H.seed_rows(str(out)) == got


def test_the_committed_seed_alone_gives_a_figure():
    x = H.expected(
        [{'kind': 'workorder', 'input_est': 60000, 'max_tokens': 48000}],
        MODEL,
        ceiling=0.61,
        history=H.seed_rows(),
        **P,
    )
    assert 0.05 < x['usd'] < 0.61 and x['basis']['calls'] == 80


def test_append_makes_the_folder_and_writes_one_line(tmp_path):
    p = tmp_path / 'new' / 'x.jsonl'
    assert H.append({'a': 1}, str(p)) and H.append({'a': 2}, str(p)) and p.read_text().count('\n') == 2


def test_append_never_raises(tmp_path, capsys):
    (tmp_path / 'file').write_text('x')
    H._warned = False
    assert (
        H.append({'a': 1}, str(tmp_path / 'file' / 'y.jsonl')) is False
        and H.append({'a': 2}, str(tmp_path / 'file' / 'y.jsonl')) is False
    )
    assert capsys.readouterr().err.count('could not be written') == 1
    H._warned = False


def _writer(a):
    for i in range(200):
        H.append({'w': a[1], 'i': i, 'pad': 'x' * 200}, a[0])


@pytest.mark.serial  # it forks: not in a pytest-xdist worker, which has threads
def test_parallel_appends_do_not_mix_lines(tmp_path):
    p = str(tmp_path / 'p.jsonl')
    with multiprocessing.get_context('fork').Pool(4) as pool:
        pool.map(_writer, [(p, n) for n in range(4)])
    lines = open(p).read().splitlines()
    assert len(lines) == 800 and all(json.loads(l)['pad'] for l in lines)


def test_the_ledger_path_order():
    assert (
        H.ledger_path({'COST_HISTORY': '/a/b', 'RUNS_DIR': '/r'}) == '/a/b'
        and H.ledger_path({'RUNS_DIR': '/r'}) == '/r/.cost-history.jsonl'
        and H.ledger_path({}) is None
    )


def test_two_untagged_books_with_the_same_digest_name_get_different_ids(tmp_path):
    ids = []
    for n, sha in (('a', 'a' * 64), ('b', 'b' * 64)):
        R = tmp_path / n / '_intake'
        R.mkdir(parents=True)
        (R / 'intake.json').write_text(json.dumps({'original': {'sha256': sha}}))
        ids.append(H.book_id(str(R.parent), {'source': {'file': 'intake.pdf', 'sha256': 'c' * 64}}))
    assert ids[0] != ids[1] and H.book_id(str(tmp_path / 'none'), {'source': {'sha256': 'c' * 64}}) not in ids


# ------------------------------------------------------------------ the committed seed
def test_the_seed_keeps_every_row_it_had_and_the_20_figure_requests_added():
    """#227: a rebuild with --model dropped page readings no ledger holds. The hash is over the 777 rows from before the 20, in order."""
    S = H.seed_rows()
    assert len(S) == 797
    old = [r for r in S if r['prompt'] != 'figures_v5.md']
    new = [r for r in S if r['prompt'] == 'figures_v5.md']
    assert (
        len(old) == 777
        and hashlib.sha256('\n'.join(json.dumps([r[k] for k in H.SEED_KEYS]) for r in old).encode()).hexdigest()
        == 'f69f1940c244a5e1df1ba432aa91b82f8ae622c439ffb024a69f0adb65c34a1d'
    )
    page = lambda model, prompt: sum(1 for r in S if (r['kind'], r['model'], r['prompt']) == ('page', model, prompt))
    assert (
        page('anthropic/claude-sonnet-5.6', 'page_reading_cjk_v1.md') == 18
        and page('google/gemini-3.8-flash', 'page_reading_cjk_v1.md') == 12
    )
    assert (
        len(new) == 20
        and len({r['book'] for r in new}) == 14
        and len({(r['book'], r['input_est'], r['images']) for r in new}) == 20
        and {r['kind'] for r in new} == {'figure'}
    )
    assert '2026-12-23T11:44:39' not in {r['date'] for r in new}  # the held-out PDF's request stays out


@pytest.mark.parametrize('own', [0, 3, 12])
def test_a_figure_borrowed_from_the_earlier_model_says_so(own):
    """04d §3: said for figure requests only, kept when the page readings and language tags are added, in the terminal's line."""
    new, old = next(iter(H.EARLIER.items()))
    of = lambda kind, m, n: [row(f'b{i % 6}', i, kind=kind, model=m) for i in range(n)]
    hist = of('figure', old, 19) + of('figure', new, own) + of('workorder', old, 19)
    wo, fig = ({'kind': k, 'input_est': 60000, 'max_tokens': 32000} for k in ('workorder', 'figure'))
    go = lambda *q, m=new: H.expected(list(q), m, ceiling=9, history=hist, **P)
    x = go(wo, fig)
    assert (
        x.get('earlier_model') is (True if own < 12 else None)
        and 'earlier_model' not in go(wo)
        and 'earlier_model' not in go(wo, fig, m=old)
    )
    part = {'to_read': 1, 'to_send': 1, 'expected': {'usd': 0.1}}
    assert H.with_language(H.with_pages(x, part), part).get('earlier_model') is x.get('earlier_model') and (
        H.EARLIER_NOTE in H.terminal_line(x)
    ) is (own < 12)


def test_the_estimate_pages_say_the_same_words_about_a_borrowed_figure():
    for f in ('panel.js', 'batch.js'):
        s = open(os.path.join(os.path.dirname(H.SEED), '..', 'webapp', f), encoding='utf-8').read()
        assert f"const EARLIER_NOTE = '{H.EARLIER_NOTE}'" in s and '.earlier_model ?' in s


LABEL = re.compile(r'^b\d{2,}$')
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$')


def test_the_committed_seed_holds_only_the_listed_fields():
    d = json.load(open(H.SEED, encoding='utf-8'))
    assert set(d) == {'format', 'rows'} and len(d['rows']) > 200
    for r in d['rows']:
        assert set(r) == set(H.SEED_KEYS)
        assert r['kind'] in ('workorder', 'figure', 'language', 'page') and re.fullmatch(
            r'[a-z0-9-]+/[a-z0-9.\-]+', r['model']
        )
        assert (
            re.fullmatch(r'(workorder_v\d+|figures_v\d+|language_v\d+|page_reading(_[a-z]+)?_v\d+)\.md', r['prompt'])
            and DATE.match(r['date'])
            and LABEL.match(r['book'])
        )
        assert all(
            isinstance(r[k], int) and not isinstance(r[k], bool) and r[k] >= 0
            for k in ('input_est', 'input_billed', 'output', 'images', 'forms')
        )


# ------------------------------------------------------------------ the backtest, on the committed seed
def test_the_backtest_holds_forward_in_time():
    """By the app's own rule, each separate request once (#227): the figure for work orders was 88% of 235 while one request sent ten times counted ten times."""
    F = BT.forward()
    N = BT.newest(F)
    assert len(F) >= 90 and BT.rate(F, BT.inside) >= 0.80 and BT.rate(N, BT.inside) >= 0.80
    assert BT.rate(F, BT.within(0.25)) >= 0.75 and BT.rate(F, BT.within(0.5)) >= 0.95 and BT.by_book(F) < 0.20
    assert all(x['expected'] > 0 and not x['recorded'] for x in F)


def test_two_language_requests_of_one_run_are_two_and_a_later_runs_are_repeats():
    row = lambda date, billed, kind='language': {
        'kind': kind,
        'model': MODEL,
        'prompt': 'language_v3.md',
        'book': 'b1',
        'input_est': 100,
        'forms': 150,
        'images': 0,
        'date': date,
        'input_billed': billed,
        'output': 5,
    }
    a, b, again, again2 = (
        row('2026-11-17T21:35:44', 90),
        row('2026-11-17T21:35:44', 95),
        row('2026-11-18T09:00:00', 90),
        row('2026-11-18T09:00:00', 95),
    )
    assert (
        BT.separate([again, a, b, again2]) == [a, b]
        and len(BT.separate([row('2026-11-17T21:35:44', n, 'workorder') for n in (1, 2)])) == 1
    )


def test_nothing_is_left_out_of_the_backtest_for_its_size():
    F = BT.forward()
    big = [x for x in F if x['beyond']]
    assert big and BT.rate(big, BT.inside) >= 0.7


def test_the_seed_holds_the_figure_request_baseline():
    r = [x for x in H.seed_rows() if x['kind'] == 'figure' and x['model'] == MODEL]
    assert len(r) >= H.MIN_CALLS and len({x['book'] for x in r}) >= H.MIN_BOOKS


def test_figure_requests_hold_out_each_pdf():
    """The requests with today's prompt: 15 of 20 in the range (04d §3). The 19 with the first prompt wrote longer answers, so the two together do worse."""
    G = BT.held_out()
    assert len(G) == len([x for x in H.seed_rows() if x['kind'] == 'figure' and x['model'] == MODEL])
    v5 = [x for x in G if x['row']['prompt'] == 'figures_v5.md']
    assert len(v5) == 20 and BT.rate(v5, BT.inside) >= 0.7 and max(map(BT.ratio, v5)) < 1.35


def test_figure_requests_have_a_close_figure_on_a_new_computer():
    """#227, R5: from requests made before each one only, typically 23% off, and one bill in seven above the figure, by 8% at most."""
    F = BT.forward(kind='figure')
    assert len(F) == 14 and BT.H._median([BT.off(x) for x in F]) < 0.25
    over = [BT.ratio(x) for x in F if BT.ratio(x) > 1]
    assert len(over) == 2 and max(over) < 1.1


def test_the_backtest_judges_by_each_requests_own_model_room_and_past():
    of = lambda i, book, **kw: row(book, i, **{'input_est': 60000, 'output': 6000, 'input_billed': 60000, **kw})
    past = [of(i, f'b{i % 6}') for i in range(12)]
    dear, same, later = of(20, 'x', output=9000, max_tokens=9000), of(21, 'x', output=8000), of(22, 'y')
    F = BT.forward([*past, dear, same, later])
    mine = [x for x in F if x['row']['book'] == 'x']
    assert (
        len(mine) == 1 and mine[0]['row'] is dear and mine[0]['recorded'] and mine[0]['actual'] == pytest.approx(0.21)
    )  # sent again: the first counts
    assert mine[0]['expected'] == pytest.approx(0.18, abs=1e-3)  # its own book and later ones teach nothing
    assert (
        BT.room(dear) == (9000, True)
        and BT.room(same) == (48000, False)
        and BT.room(of(1, 'z', rows=100)) == (54000, False)
    )
    assert BT.bills_above_ceiling(
        [
            dear,
            of(1, 'z', output=70000),
            of(2, 'z', output=70000, max_tokens=96000),
            of(3, 'z', input_billed=90000, max_tokens=6000),
        ]
    ) == [of(1, 'z', output=70000), of(3, 'z', input_billed=90000, max_tokens=6000)]
    opus = of(30, 'x', model='anthropic/claude-opus-5.5')
    assert (
        BT.bill(opus) == pytest.approx(0.36) and BT.forward([*past, opus]) == []
    )  # its own price; another model's past says nothing
    assert BT.forward([*past, of(30, 'x', model='maker/unknown')]) == BT.forward(past)  # no price on record: not judged


def test_the_backtests_figures_are_worked_out_right():
    x = lambda bill, book: {
        'row': {'book': book},
        'actual': bill,
        'expected': 1.0,
        'low': 0.9,
        'high': 1.1,
        'beyond': False,
        'earlier_model': False,
        'recorded': True,
    }
    F = [x(1.0, 'a'), x(1.0, 'a'), x(1.0, 'a'), x(2.0, 'b')]
    assert (
        BT.by_book(F) == pytest.approx(0.25)
        and [t['actual'] for t in BT.dearest(F)] == [2.0]
        and BT.rate(F, BT.inside) == 0.75
    )  # b counts as much as a
    said = '\n'.join(BT.lines(F, 5, 'x'))
    assert (
        '4 of 5 had a figure, from 2 books' in said
        and '1 of 4 billed above the figure (25%), at worst 2.00 times' in said
        and 'recorded for 4, not recorded for 0' in said
    )


def test_no_past_bill_is_above_its_recomputed_ceiling():
    assert BT.bills_above_ceiling() == []


# ------------------------------------------------------------------ the estimate on a run folder
def folder(t, name='r', worst=0.62, extra=None, attempts=None):
    R = t / name
    R.mkdir(parents=True, exist_ok=True)
    (R / 'run.json').write_text(
        json.dumps(
            {
                'model': MODEL,
                'price_source': 'openrouter /models',
                'prompt_sha256': 'p' * 16,
                'estimate': {
                    'input_tokens': 20000,
                    'images': 2,
                    'worst_case_total_usd': worst,
                    'credit_available_usd': 20.0,
                    **(extra or {}),
                },
            }
        )
    )
    if attempts is not None:
        (R / 'attempts.json').write_text(json.dumps(attempts))
    return R


def test_expected_stays_out_of_the_fingerprint(tmp_path):
    a = C.estimate(str(folder(tmp_path, 'a')))
    (tmp_path / 'a' / 'run.json').write_text(
        json.dumps(
            {
                **json.load(open(tmp_path / 'a' / 'run.json')),
                'estimate': {
                    **json.load(open(tmp_path / 'a' / 'run.json'))['estimate'],
                    'expected': {'usd': 0.3, 'low': 0.2, 'high': 0.4},
                },
            }
        )
    )
    b = C.estimate(str(tmp_path / 'a'))
    assert b['fingerprint'] == a['fingerprint'] and b['expected']['usd'] == 0.3


def test_an_estimate_made_before_this_change_has_no_expected(tmp_path):
    assert C.estimate(str(folder(tmp_path)))['expected'] is None


def test_not_available_is_kept_as_it_is(tmp_path):
    assert C.estimate(str(folder(tmp_path, extra={'expected': {'none': 'too_few'}})))['expected'] == {'none': 'too_few'}


@pytest.mark.parametrize(
    'kw,code,words',
    [
        (
            {'worst': 2.4, 'extra': {}},
            'per_call',
            'One AI request could cost up to $2.40, more than the limit of $2.00 per AI request. To send it, the limit per AI request must be at least $3. It can be raised on the Settings page.',
        ),
        (
            {'worst': 5.9, 'extra': {'passes': [{'pass': '1', 'worst_case_usd': 0.9}], 'book_cap_usd': 5}},
            'per_book',
            'This PDF could cost up to $5.90, more than the limit of $5.00 per PDF. To run it, the limit per PDF must be at least $6. It can be raised on the Settings page.',
        ),
        (
            {
                'worst': 4.6,
                'extra': {'passes': [{'pass': '1', 'worst_case_usd': 0.9}], 'book_cap_usd': 5, 'spent_before_usd': 0.6},
            },
            'per_book',
            'This PDF could cost up to $5.20, including $0.60 already spent, more than the limit of $5.00 per PDF. To run it, the limit per PDF must be at least $6. It can be raised on the Settings page.',
        ),
        (
            {'worst': 0.67, 'extra': {'credit_available_usd': 0.4}},
            'credit',
            'This run could cost up to $0.67, more than the $0.40 of credit left.',
        ),
    ],
)
def test_refusals_name_what_it_could_cost_and_the_limit(tmp_path, kw, code, words, limits_of_2026_11):
    b = C.estimate(str(folder(tmp_path, **kw)))['blocked']
    assert b['code'] == code and b['words'] == words


# ------------------------------------------------------------------ after a run: one wording
@pytest.mark.parametrize(
    'a,want',
    [
        ({'usd': 0.27, 'expected_usd': 0.31, 'estimate_usd': 0.67}, '$0.27 (expected $0.31, max estimated $0.67)'),
        ({'usd': 0.27, 'estimate_usd': 0.61}, '$0.27 (max estimated $0.61)'),
        (
            {'usd': 0.6, 'earlier_usd': 0.29, 'expected_usd': 0.31, 'estimate_usd': 0.67},
            '$0.60 ($0.31 + $0.29 for previous attempts) · Max Estimated Cost: $0.67, not including previous attempts',
        ),
        (
            {'usd': 3.4, 'retry_usd': 0.5, 'estimate_usd': 3.13},
            '$3.40 ($2.90 + $0.50 to retry an answer that was cut off) · Max Estimated Cost: $3.13, not including the retry',
        ),
        (
            {'usd': 3.4, 'retry_usd': 0.5, 'expected_usd': 0.31, 'estimate_usd': 3.13},
            '$3.40 ($2.90 + $0.50 to retry an answer that was cut off) · Expected: $0.31 · Max Estimated Cost: $3.13, not including the retry',
        ),
        (
            {'usd': 3.7, 'earlier_usd': 0.3, 'retry_usd': 0.5, 'expected_usd': 0.31, 'estimate_usd': 3.13},
            '$3.70 ($2.90 + $0.30 for previous attempts + $0.50 to retry an answer that was cut off) · Max Estimated Cost: $3.13, not including previous attempts or the retry',
        ),
        (
            {'usd': 3.8, 'earlier_usd': 3.8, 'estimate_usd': 0.67},
            '$3.80 ($3.80 for previous attempts) · Max Estimated Cost: $0.67, not including previous attempts',
        ),
        ({'usd': 0.27}, '$0.27'),
    ],
)
def test_the_after_run_words(a, want):
    assert C.cost_words(a) == want


def test_so_far_comes_right_after_the_amount():
    assert (
        C.cost_words({'usd': 1.2, 'expected_usd': 4.1, 'estimate_usd': 8.8}, so_far=True)
        == '$1.20 so far (expected $4.10, max estimated $8.80)'
    )


def test_the_addition_never_loses_a_cent_to_rounding():
    s = C.cost_words({'usd': 0.605, 'earlier_usd': 0.295, 'estimate_usd': 1})
    m = re.match(r'\$([\d.]+) \(\$([\d.]+) \+ \$([\d.]+) ', s)
    assert float(m[1]) == pytest.approx(float(m[2]) + float(m[3]))


def test_actual_reports_the_retry_and_the_expected_figure_shown(tmp_path):
    R = folder(tmp_path, extra={'expected': {'usd': 0.31}})
    run = json.load(open(R / 'run.json'))
    run.update(
        usage={'cost_usd': 3.4},
        figure_passes={'cut_off_retries': [{'pass': '2', 'max_tokens': 64000, 'cost_usd': 0.5, 'outcome': 'done'}]},
    )
    (R / 'run.json').write_text(json.dumps(run))
    a = C.actual(str(R))
    assert (
        a['retry_usd'] == 0.5
        and a['expected_usd'] == 0.31
        and C.after_line(str(R)).startswith('AI Cost: $3.40 ($2.90 + $0.50 to retry')
    )


# ------------------------------------------------------------------ the batch: spent, expected
def test_batch_spent_counts_every_folder_and_the_trash(tmp_path):
    a = folder(tmp_path, 'a', attempts=[{'cost_usd': 0.2}])  # to send, with a paid previous attempt
    b = folder(tmp_path, 'b')
    (b / 'workorder.ai.json').write_text('{}')
    run = json.load(open(b / 'run.json'))
    run['usage'] = {'cost_usd': 0.3}
    (b / 'run.json').write_text(json.dumps(run))  # waiting for review
    c = tmp_path / 'c'
    c.mkdir()
    (c / 'record.json').write_text(
        json.dumps({'run': {'usage': {'cost_usd': 0.4}}, 'cost_total_usd': 0.4, 'document': {}})
    )  # finished
    (tmp_path / '.hidden').mkdir()
    (tmp_path / 'trashed.json').write_text(json.dumps([{'name': 'd', 'cost_usd': 0.1}]))
    assert C.batch_spent(str(tmp_path)) == {
        'usd': pytest.approx(1.0),
        'earlier_usd': pytest.approx(0.2),
        'retry_usd': 0,
        'trashed_usd': 0.1,
    }
    t = C.batch([str(a)], limit=1.5, folder=str(tmp_path))
    assert (
        t['spent_usd'] == pytest.approx(1.0)
        and t['ceiling_usd'] == 0.62
        and t['could_cost_usd'] == pytest.approx(1.62)
        and t['fits']['batch'] is False
    )
    assert t['bounds']['BATCH_MAX_USD'] == 1.5
    t = C.batch([str(a)], limit=9, folder=str(tmp_path))
    assert t['fits']['batch'] and t['bounds']['BATCH_MAX_USD'] == pytest.approx(1.63)


def test_the_batch_refusal_says_when_spent_money_is_part_of_it(tmp_path):
    a = folder(tmp_path, 'a', worst=9.0, attempts=[{'cost_usd': 1.2}])
    t = C.batch([str(a)], limit=10, folder=str(tmp_path))
    assert C.batch_over_words(t) == (
        'This batch could cost up to $10.20, including $1.20 already spent, more than the limit of $10.00 per batch. '
        'To run the whole batch, the limit per batch must be at least $11. It can be raised on the Settings page.'
    )
    t = C.batch([str(folder(tmp_path / 'x', 'a', worst=33.1))], limit=10)
    assert C.batch_over_words(t) == (
        'This batch could cost up to $33.10, more than the limit of $10.00 per batch. '
        'To run the whole batch, the limit per batch must be at least $34. It can be raised on the Settings page.'
    )


def test_a_batch_adds_up_its_expected_figures_and_counts_the_rest(tmp_path):
    a = folder(tmp_path, 'a', extra={'expected': {'usd': 0.3, 'low': 0.2, 'high': 0.4}})
    b = folder(tmp_path, 'b', extra={'expected': {'usd': 0.4, 'low': 0.3, 'high': 0.5}})
    c = folder(tmp_path, 'c', extra={'expected': {'none': 'too_few'}})
    assert C.batch([str(a), str(b)])['expected'] == {'usd': 0.7, 'books': 2, 'of': 2}
    assert C.batch([str(a), str(b), str(c)])['expected'] == {'usd': 0.7, 'books': 2, 'of': 3}
    assert C.batch([str(c)])['expected'] == {
        'usd': None,
        'books': 0,
        'of': 1,
        'none': 'too_few',
    }  # the reason, for the batch page
    d = folder(tmp_path, 'd', extra={'expected': {'none': 'cut_off'}})
    assert C.batch([str(c), str(d)])['expected']['none'] == 'cut_off'  # a cut-off answer comes first
    assert (
        C.batch([str(folder(tmp_path, 'old'))])['expected'] is None
    )  # no estimate has the key: no "Expected Cost" line


def test_the_pages_say_why_there_is_no_expected_cost_yet():
    """Patrick, 2026-11-14: the run page and the batch page add the reason in plain words; an unknown reason, nothing."""
    for f in ('panel.js', 'batch.js'):
        js = open(
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'webapp', f), encoding='utf-8'
        ).read()
        assert (
            "too_few: 'not enough past runs to calculate it'" in js
            and 'cut_off: "an earlier answer was cut off, so it can\'t be calculated"' in js
        )


def test_fit_n_counts_how_many_of_these_would_fit(tmp_path):
    Rs = [str(folder(tmp_path, n, worst=w)) for n, w in (('a', 4.0), ('b', 3.0), ('c', 5.0), ('d', 3.5))]
    assert C.batch(Rs, limit=10)['fit_n'] == 2


@pytest.mark.parametrize(
    'n,want',
    [
        (0, 'You can also start a batch with fewer PDFs.'),
        (
            1,
            'You can also start a batch with fewer PDFs. Only the smallest PDF in this batch would fit within the current limit.',
        ),
        (
            2,
            'You can also start a batch with fewer PDFs. Only the two smallest PDFs in this batch would fit within the current limit.',
        ),
        (
            9,
            'You can also start a batch with fewer PDFs. Only the nine smallest PDFs in this batch would fit within the current limit.',
        ),
        (
            10,
            'You can also start a batch with fewer PDFs. Only the 10 smallest PDFs in this batch would fit within the current limit.',
        ),
    ],
)
def test_the_advice_on_a_batch_over_its_limit(n, want):
    assert C.batch_advice(n) == want


@pytest.mark.parametrize(
    'a',
    [
        {'usd': 0, 'earlier_usd': 0.3},
        {'usd': 0.2, 'earlier_usd': 0.3, 'retry_usd': 0.3, 'estimate_usd': 1},
        {'usd': 0.1, 'retry_usd': 0.5},
    ],
)
def test_no_part_of_the_addition_is_ever_negative(a):
    assert '-' not in C.cost_words(a).replace(' - ', '') and '$-' not in C.cost_words(a)


def spent_money(R, usd, retry=0.0, **extra):
    R.mkdir(parents=True, exist_ok=True)
    (R / 'run.json').write_text(
        json.dumps(
            {
                'usage': {'cost_usd': usd},
                'figure_passes': {'cut_off_retries': [{'pass': '2', 'cost_usd': retry}] if retry else []},
                **extra,
            }
        )
    )


def test_a_batch_sent_again_keeps_an_earlier_retry_with_the_previous_money(tmp_path):
    """shown.retry_usd is what was retried before this send: only what this send retried is named as a retry."""
    spent_money(tmp_path / 'a', 1.0, retry=0.2)
    spent_money(tmp_path / 'b', 0.9, retry=0.25)
    shown = {'ceiling_usd': 2.0, 'spent_usd': 1.0, 'retry_usd': 0.2}
    assert (
        C.shown_words(str(tmp_path), shown)
        == '$1.90 ($0.65 + $1.00 for previous attempts + $0.25 to retry an answer that was cut off) · Max Estimated Cost: $2.00, not including previous attempts or the retry'
    )


def test_a_reply_read_again_in_its_own_folder_stays_spent_before_and_after(tmp_path):
    """review 04 H1: the money is the same on both sides of the reuse, and the total never goes negative."""
    R = tmp_path / 'a'
    spent_money(R, 0.3)
    shown = {'ceiling_usd': 0.67, 'spent_usd': C.batch_spent(str(tmp_path))['usd'], 'retry_usd': 0}
    assert shown['spent_usd'] == 0.3
    spent_money(R, 0.3, response_from=str(R / 'response.json'), own_reply=True)
    assert (
        C.batch_spent(str(tmp_path))['usd'] == 0.3
        and C.shown_words(str(tmp_path), shown)
        == '$0.30 ($0.30 for previous attempts) · Max Estimated Cost: $0.67, not including previous attempts'
    )


def test_a_finished_run_read_again_in_its_own_folder_counts_its_usage(tmp_path):
    (tmp_path / 'record.json').write_text(
        json.dumps(
            {
                'run': {
                    'usage': {'cost_usd': 0.3},
                    'response_from': 'x/response.json',
                    'own_reply': True,
                    'estimate': {'worst_case_total_usd': 0.67},
                },
                'cost_total_usd': 0.3,
                'document': {},
                'earlier_attempts': [],
            }
        )
    )
    a = C.actual(str(tmp_path))
    assert a['usd'] == 0.3 and a['reused'] is False and a['finished']


def test_a_reply_from_elsewhere_still_costs_nothing_here(tmp_path):
    (tmp_path / 'record.json').write_text(
        json.dumps(
            {
                'run': {'usage': {'cost_usd': 0.3}, 'response_from': 'x/response.json'},
                'cost_total_usd': 0,
                'document': {},
                'earlier_attempts': [],
            }
        )
    )
    a = C.actual(str(tmp_path))
    assert a['usd'] == 0 and a['reused'] is True


def test_a_pdf_dragged_back_from_the_trash_counts_once(tmp_path):
    spent_money(tmp_path / 'back', 0.3)
    (tmp_path / 'trashed.json').write_text(
        json.dumps([{'name': 'back', 'cost_usd': 0.3}, {'name': 'gone', 'cost_usd': 0.1}])
    )
    assert C.batch_spent(str(tmp_path)) == {
        'usd': pytest.approx(0.4),
        'earlier_usd': 0,
        'retry_usd': 0,
        'trashed_usd': 0.1,
    }


def test_a_run_with_no_ai_request_costs_none_and_says_why(tmp_path):
    """decide.py --no-model (a PDF edited by hand): no calls, $0, and "none (no AI request …)" rather than "$0.00"."""
    run = {
        'no_model': 'no AI call: a PDF edited by hand, brought back for review',
        'model': None,
        'usage': {'cost_usd': 0},
    }
    (tmp_path / 'run.json').write_text(json.dumps(run))
    a = C.actual(str(tmp_path))
    assert a['usd'] == 0 and a['calls'] == 0 and a['no_model']
    (tmp_path / 'record.json').write_text(json.dumps({'run': run, 'cost_total_usd': 0, 'document': {'pages': 10}}))
    a = C.actual(str(tmp_path))
    assert a['usd'] == 0 and a['calls'] == 0 and a['no_model'] and not a['reused']
    assert C.after_line(str(tmp_path)) == 'AI Cost: none (no AI request: a PDF edited by hand)'
    assert C.actual(str(tmp_path / 'other'))['no_model'] is None


def test_the_extra_alt_text_requests_are_named_apart(tmp_path):  # round 24: the figure requests after the first one
    e = C.estimate(
        str(
            folder(
                tmp_path,
                'a',
                worst=0.9847,
                extra={'passes': [{'pass': '1', 'worst_case_usd': 0.6441}, {'pass': '2', 'worst_case_usd': 0.3406}]},
            )
        )
    )
    assert e['figures'] == {'requests': 1, 'ceiling_usd': 0.3406} and e['requests'] == 2
    assert C.estimate(str(folder(tmp_path, 'b')))['figures'] is None  # one request: nothing extra


# ------------------------------------------------------------------ #155: the limits don't change the estimate (proposal 25 §3.5, review 26 §3)
# Each step's own figures don't depend on the limits; the limit enters only cap_usd (and book_cap_usd), the refusal mark,
# and, through fit_optional, which optional steps the PDF's total counts. The step files record cap_usd, so the estimate's
# fingerprint changes with a limit: "Start remediation" then asks for a new estimate, as wanted. Since #159 (the language
# step's dollar fill) the language step's own figures stay the same only while its limit doesn't bind, as here.
OLD = {
    'per_call_usd': 2.0,
    'language_usd': 6.0,
    'page_reads_usd': 3.0,
    'per_book_usd': 8.0,
    'per_batch_usd': 10.0,
}  # the defaults before #155


def _without(d, *keys):
    return {k: v for k, v in d.items() if k not in keys}


def _estimated(book, t, monkeypatch, L):
    """One fixture folder estimated under limits L, as run_api.sh's ESTIMATE=1 does it: the page readings' and the language
    step's dry runs (each with its own --max-usd), then decide.py's dry run with the work order's limits."""
    import test_name_languages as TN
    from test_page_costs import audit_with_pages, read
    from test_figure_requests_run import decide, small_audit

    Ap = audit_with_pages(t / 'p')
    Rp = t / 'p' / 'r'
    read(
        Ap,
        Rp,
        monkeypatch,
        '--model',
        TN.MODEL,
        '--dry-run',
        '--max-usd',
        str(L['page_reads_usd']),
        '--book-max-usd',
        str(L['per_book_usd']),
    )
    (t / 'l').mkdir(parents=True)
    src, Al, Rl = TN.folders(t / 'l')
    TN.run(src, Al, Rl, monkeypatch, '--dry-run', '--max-usd', L['language_usd'], '--book-max-usd', L['per_book_usd'])
    A = small_audit(book, t, 3)
    R = t / 'r'
    R.mkdir()
    for f, d in (('page_reads_estimate.json', Rp), ('language_estimate.json', Rl)):
        (R / f).write_bytes((d / f).read_bytes())
    r = decide(A, R, '--dry-run', '--max-usd', L['per_call_usd'], '--book-max-usd', L['per_book_usd'])
    assert r.returncode == 0, r.stdout + r.stderr
    return R


def test_the_limits_dont_change_the_estimate(book, tmp_path, monkeypatch):
    NEW = dict(C.DEFAULT_LIMITS)
    Ro, Rn = _estimated(book, tmp_path / 'old', monkeypatch, OLD), _estimated(book, tmp_path / 'new', monkeypatch, NEW)
    pr = [json.load(open(R / 'page_reads_estimate.json')) for R in (Ro, Rn)]
    le = [json.load(open(R / 'language_estimate.json')) for R in (Ro, Rn)]
    wo = [json.load(open(R / 'run.json'))['estimate'] for R in (Ro, Rn)]
    assert pr[0]['to_read'] and le[0]['to_send'] and not any(x.get('refused') for x in pr + le)
    assert (pr[0]['cap_usd'], pr[1]['cap_usd'], le[0]['cap_usd'], le[1]['cap_usd']) == (3.0, 25.0, 6.0, 25.0)
    for k in ('worst_case_usd', 'per_page_worst_usd', 'to_read', 'expected'):
        assert pr[0].get(k) == pr[1].get(k), k
    for k in ('worst_case_usd', 'per_call_worst_usd', 'to_send', 'sent', 'expected'):
        assert le[0].get(k) == le[1].get(k), k
    assert _without(pr[0], 'cap_usd') == _without(pr[1], 'cap_usd') and _without(le[0], 'cap_usd') == _without(
        le[1], 'cap_usd'
    )
    assert wo[0]['worst_case_total_usd'] == wo[1]['worst_case_total_usd'] and wo[0].get('expected') == wo[1].get(
        'expected'
    )
    assert _without(wo[0], 'book_cap_usd', 'cap_usd', 'expected', 'credit_available_usd') == _without(
        wo[1], 'book_cap_usd', 'cap_usd', 'expected', 'credit_available_usd'
    )
    # the PDF's maximum and expected cost: equal while nothing is left out under either; the fingerprint is not
    eo, en = C.estimate(str(Ro), limits=OLD), C.estimate(str(Rn), limits=NEW)
    assert eo['left_out'] == en['left_out'] == [] and eo['page_reads'] and eo['language']
    for k in ('ceiling_usd', 'per_call_ceiling_usd', 'requests', 'page_reads', 'language', 'expected'):
        assert eo[k] == en[k], k
    assert eo['fingerprint'] != en['fingerprint']


def test_a_refused_step_differs_only_in_its_limit_and_refusal(book, tmp_path, monkeypatch):
    import test_name_languages as TN
    from test_page_costs import audit_with_pages, read

    A = audit_with_pages(tmp_path)
    got = []
    for cap in (0.001, 25):  # over its own limit, then within it
        R = tmp_path / f'r{cap}'
        read(A, R, monkeypatch, '--model', TN.MODEL, '--dry-run', '--max-usd', str(cap))
        got.append(json.load(open(R / 'page_reads_estimate.json')))
    assert got[0]['refused']['why'] == 'cap' and 'refused' not in got[1]
    assert _without(got[0], 'cap_usd', 'refused') == _without(got[1], 'cap_usd', 'refused')
    # a step left out for the PDF's limit (the language step under a small per-PDF limit): its own file is untouched, and only
    # left_out and the PDF's total differ
    R = _estimated(book, tmp_path / 'n', monkeypatch, dict(C.DEFAULT_LIMITS))
    before = (R / 'language_estimate.json').read_bytes()
    full = C.estimate(str(R), limits=dict(C.DEFAULT_LIMITS))
    le = json.loads(before)['worst_case_usd']
    small = C.estimate(str(R), limits={**C.DEFAULT_LIMITS, 'per_book_usd': full['ceiling_usd'] - le / 2})
    assert (R / 'language_estimate.json').read_bytes() == before
    assert [x['kind'] for x in small['left_out']] == ['language'] and small['language'] is None and full['language']
    assert (
        small['ceiling_usd'] == pytest.approx(full['ceiling_usd'] - le, abs=1e-4)
        and small['page_reads'] == full['page_reads']
    )


def test_a_batch_pdfs_language_step_is_bound_to_its_own_estimate(tmp_path):
    """review 31 L4: batch_api.sh binds each PDF's language step to its own estimate shown (round_up, never above the
    batch's cap), not the largest PDF's. Review 33 F2: a missing, unreadable or empty estimate showed no language cost
    and binds 0.00; only a refused one leaves the batch's value (the real run refuses on its own)."""
    import os, subprocess

    f = tmp_path / 'e.json'
    assert C.own_language_bound(str(f), '30.00') == '0.00'  # missing
    f.write_text('{not json')
    assert C.own_language_bound(str(f), '30.00') == '0.00'  # unreadable
    f.write_text('[1, 2]')
    assert C.own_language_bound(str(f), '30.00') == '0.00'
    f.write_text(json.dumps({'to_send': 'x'}))
    assert C.own_language_bound(str(f), '30.00') == '0.00'
    f.write_text(json.dumps({'to_send': 4, 'worst_case_usd': 12.3401}))
    assert C.own_language_bound(str(f), '30.00') == '12.35'
    assert C.own_language_bound(str(f), '10.00') == '10.00' and C.own_language_bound(str(f), '') == '12.35'
    f.write_text(json.dumps({'to_send': 4, 'worst_case_usd': 40}))
    assert C.own_language_bound(str(f), '') == '25.00'
    f.write_text(json.dumps({'to_send': 4, 'worst_case_usd': 12.3, 'refused': {'why': 'cap'}}))
    assert C.own_language_bound(str(f), '30') == ''
    f.write_text(json.dumps({'to_send': 0, 'worst_case_usd': 0}))
    assert C.own_language_bound(str(f), '30') == '0.00'  # empty
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sh = open(os.path.join(here, 'batch_api.sh'), encoding='utf-8').read()
    lines = [
        l.strip()
        for l in sh.splitlines()
        if l.strip().startswith(('own=$(python3', '[[ -n $own ]]', 'export LANG_HELD_SHOWN='))
    ]
    assert len(lines) == 3 and lines[0].endswith('|| own=0.00')

    def run(est, cap):  # the three lines themselves, as batch_api.sh runs them for one PDF
        script = (
            f'B={tmp_path}; name=p; export LANGUAGE_MAX_USD={cap}\n'
            + '\n'.join(lines)
            + '\necho "$LANGUAGE_MAX_USD $LANG_HELD_SHOWN"'
        )
        if est is None:
            (tmp_path / 'p' / 'language_estimate.json').unlink(missing_ok=True)
        else:
            (tmp_path / 'p').mkdir(exist_ok=True)
            (tmp_path / 'p' / 'language_estimate.json').write_text(json.dumps(est))
        return subprocess.run(['bash', '-c', script], cwd=here, capture_output=True, text=True).stdout.strip()

    (tmp_path / 'p').mkdir(exist_ok=True)
    assert (
        run(None, '30.00') == '0.00 0' and run({'to_send': 0}, '30.00') == '0.00 0'
    )  # review 33 F1: none shown held back
    assert run({'to_send': 4, 'worst_case_usd': 12.3401, 'held_back': 5}, '30.00') == '12.35 5'
    assert run({'to_send': 4, 'worst_case_usd': 12.3, 'refused': {'why': 'book'}}, '30.00') == '30.00 0'


def test_the_estimate_counts_the_language_step(tmp_path):
    """Round 18 of #176 (Patrick's paid run of a long book): "AI Cost: $3.51 (expected $0.21, max estimated $0.62)" set the
    whole cost beside the work order's estimate alone. The run's estimate now adds the language step's, as decide.py
    showed it before sending: expected $0.213 + $3.8274, max $0.6241 + $5.5057."""
    rec = {
        'run': {
            'estimate': {
                'worst_case_total_usd': 0.6241,
                'expected': {'usd': 0.213, 'low': 0.15, 'high': 0.3, 'basis': {'calls': 80, 'books': 38}},
            },
            'usage': {'cost_usd': 0.198},
        },
        'language_run': {
            'cost_usd': 3.3088,
            'requests': [{'cost_usd': 0.16}] * 21,
            'estimate': {
                'to_send': 21,
                'worst_case_usd': 5.5057,
                'expected': {'usd': 3.8274, 'low': 2.9, 'high': 4.9, 'basis': {'calls': 80, 'books': 10}},
            },
        },
        'cost_total_usd': 3.506814,
    }
    (tmp_path / 'record.json').write_text(json.dumps(rec))
    a = C.actual(str(tmp_path))
    assert C.after_line(str(tmp_path)) == 'AI Cost: $3.51 (expected $4.04, max estimated $6.13)', a
    rec['language_run']['estimate']['to_send'] = 0  # nothing sent by the language step: the work order's alone
    (tmp_path / 'record.json').write_text(json.dumps(rec))
    assert C.cost_words(C.actual(str(tmp_path))).endswith('(expected $0.21, max estimated $0.62)')


def test_the_cost_line_compares_with_the_figures_shown_at_the_click(tmp_path):
    """Round 20 (Patrick: cost figures must be accurate): the run page showed "Expected Cost: $4.15" and "Max Estimated Cost:
    $6.15" and the person agreed to them; the language step's estimate at sending was a little lower. The figures shown at
    the click (run.json `shown`, decide.py from the app's SHOWN_*) are the ones the cost line compares with; a run without
    them keeps the figures worked out from its estimates."""
    assert C.shown_from_env({'SHOWN_CEILING_USD': '6.1501', 'SHOWN_EXPECTED_USD': '4.1504'}) == {
        'ceiling_usd': 6.1501,
        'expected_usd': 4.1504,
    }
    assert C.shown_from_env({'SHOWN_CEILING_USD': '6.1501'}) == {'ceiling_usd': 6.1501, 'expected_usd': None}
    assert C.shown_from_env({}) is None and C.shown_from_env({'SHOWN_CEILING_USD': 'x'}) is None
    rec = {
        'run': {'estimate': {'worst_case_total_usd': 0.6241, 'expected': {'usd': 0.213}}, 'usage': {'cost_usd': 0.198}},
        'language_run': {
            'cost_usd': 3.3088,
            'requests': [{'cost_usd': 0.16}] * 21,
            'estimate': {'to_send': 21, 'worst_case_usd': 5.5057, 'expected': {'usd': 3.8274}},
        },
        'cost_total_usd': 3.506814,
    }
    (tmp_path / 'record.json').write_text(json.dumps(rec))
    assert (
        C.after_line(str(tmp_path)) == 'AI Cost: $3.51 (expected $4.04, max estimated $6.13)'
    )  # an older run: as before
    rec['run']['shown'] = {'ceiling_usd': 6.1501, 'expected_usd': 4.1504}
    (tmp_path / 'record.json').write_text(json.dumps(rec))
    assert C.after_line(str(tmp_path)) == 'AI Cost: $3.51 (expected $4.15, max estimated $6.15)'
    rec['run']['shown'] = {'ceiling_usd': 6.1501, 'expected_usd': None}  # no expected figure was shown
    (tmp_path / 'record.json').write_text(json.dumps(rec))
    assert C.after_line(str(tmp_path)) == 'AI Cost: $3.51 (max estimated $6.15)'
    W = tmp_path / 'w'
    W.mkdir()  # while running: run.json, no record yet
    (W / 'run.json').write_text(
        json.dumps(
            {
                'estimate': {'worst_case_total_usd': 0.6},
                'usage': {'cost_usd': 0.2},
                'shown': {'ceiling_usd': 6.1501, 'expected_usd': 4.1504},
            }
        )
    )
    a = C.actual(str(W))
    assert (a['expected_usd'], a['estimate_usd']) == (4.1504, 6.1501)


@pytest.mark.parametrize(
    'usage,cost',
    [
        (
            {'cost': 0.0005, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 0.24}},
            0.2405,
        ),  # an own-provider key: the fee and the provider's charge
        ({'cost': 0, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 0.24}}, 0.24),
        ({'cost': None, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 0.24}}, 0.24),
        ({'cost': 0.0005, 'is_byok': True, 'cost_details': {'upstream_inference_cost': None}}, 0.0005),
        ({'cost': 0.0005, 'is_byok': True, 'cost_details': None}, 0.0005),
        ({'cost': 0.0005, 'is_byok': True}, 0.0005),
        ({'is_byok': True, 'cost_details': {}}, None),
        ({'cost': None, 'is_byok': True}, None),
        (
            {'cost': 0.24, 'is_byok': False, 'cost_details': {'upstream_inference_cost': 0.24}},
            0.24,
        ),  # any other key: never counted twice
        ({'cost': 0.24, 'cost_details': {'upstream_inference_cost': 0.24}}, 0.24),
        ({'cost': 0.24, 'is_byok': None, 'cost_details': {'upstream_inference_cost': 0.24}}, 0.24),
        ({'cost': None, 'is_byok': False, 'cost_details': {'upstream_inference_cost': 0.24}}, None),
        ({'cost': 0.24}, 0.24),
        ({'cost': 0}, 0),
        ({}, None),
        (None, None),
        ([], None),
    ],
)
def test_what_a_reply_cost(usage, cost):
    assert C.reply_cost(usage) == cost


def test_every_reader_of_a_replys_cost_uses_the_one_rule():
    """A new step that reads `cost` from a reply's usage itself would record an own-provider key's requests as almost free. Found by the text of a line:
    a variable named u, us, u2 or …usage…, the reply's `usage` read in the same line, or .usage.cost in a script. A read through a variable with
    another name, or spread over two lines, still slips through; the pipeline's own rows with a `cost` (c, r, x, row) are not meant."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    found = []
    for d in ('', 'lib', 'webapp', 'review', 'tools'):
        for f in sorted(os.listdir(os.path.join(here, d))):
            if f.endswith(('.py', '.sh', '.js', '.html')):
                found += [
                    f'{d}/{f}:{n}'
                    for n, line in enumerate(open(os.path.join(here, d, f), encoding='utf-8'), 1)
                    if READS_COST.search(line)
                ]
    assert [x.split(':')[0] for x in found] == ['lib/costs.py'] * 2, found


READS_COST = re.compile(
    r"""(?:\b(?:us?\d*|\w*usage\w*)|['"]usage['"]\s*(?:,\s*(?:\{\}|None)\s*)?[)\]])(?:\s+or\s+\{\}\s*\))?\s*(?:\.get\(\s*|\[\s*)['"]cost['"]|usage\??\.cost\b"""
)


@pytest.mark.parametrize(
    'line, reads',
    [
        ("c = u.get('cost')", 1),
        ("c = us.get('cost')", 1),
        ("c = u2['cost']", 1),
        ("c = (usage or {}).get('cost', 0)", 1),
        ('c = reply_usage["cost"]', 1),
        ("resp.get('usage', {}).get('cost')", 1),
        ("(d.get('usage') or {}).get('cost')", 1),
        ("d['usage']['cost']", 1),
        ("jq -r '.usage.cost' reply.json", 1),
        ('x = d.usage?.cost', 1),
        ("sum(r.get('cost') or 0 for r in rows)", 0),
        ("runs[c['run']] += c.get('cost') or 0", 0),
        ("row.get('cost') or 0", 0),
        ("run['usage']['cost_usd']", 0),
        ("usage.get('cost_details')", 0),
        ('d.usage.cost_usd', 0),
        ("menus['cost']", 0),
        ("status.get('cost')", 0),
    ],
)
def test_what_that_check_finds(line, reads):
    assert bool(READS_COST.search(line)) is bool(reads)
