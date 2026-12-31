"""test_left_out.py: an optional AI step that costs more than its own limit is named before payment, on the run page, the
batch page and in the terminal, with what to do about it. No model, no network; every estimate here is synthetic.

    python -m pytest tests/test_left_out.py -q
"""

import json, os, subprocess, sys
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs as C  # noqa: E402
from webapp import config, batches as BT, newrun as NR  # noqa: E402
from test_webapp import setup  # noqa: E402,F401
from test_spend import run_folder, page_reads_estimate, language_estimate, spend_setup  # noqa: E402
from test_batches import two, ready_batch, body, estimate_step  # noqa: E402,F401
from test_webapp_held import held_back_estimate  # noqa: E402
from test_figure_requests_run import book, decide, small_audit  # noqa: E402,F401
from test_page_costs import audit_with_pages, read, LAST as PLAST, w  # noqa: E402
import test_name_languages as TN  # noqa: E402
import test_dates  # noqa: E402

CAP = {'why': 'cap', 'words': 'over its limit'}


def folder(t, wo=2.0, spent=0.0, reads=None, reads_cap=25, lang=None, lang_cap=25, label='l1'):
    """A run folder with the work order's estimate, and page readings / language tags refused for their own limit when given."""
    R = run_folder(
        t,
        label=label,
        worst=wo,
        credit=900.0,
        passes=[{'pass': '1', 'worst_case_usd': wo}],
        book_cap_usd=50.0,
        spent_before_usd=spent,
    )
    if reads is not None:
        page_reads_estimate(R, worst=reads, cap_usd=reads_cap, refused=CAP)
    if lang is not None:
        language_estimate(R, lang, cap_usd=lang_cap, refused=CAP)
    return R


def est(R, **limits):
    return C.estimate(
        str(R), limits=C.limits_of({'limits': {'page_reads_usd': 25, 'language_usd': 25, 'per_book_usd': 50, **limits}})
    )


def words(R, **limits):
    return [x['words'] for x in est(R, **limits)['left_out']]


# ------------------------------------------------------------------ the sentence, by today's limits
def test_page_readings_over_their_own_limit(setup):
    (x,) = est(folder(setup, reads=36.0))['left_out']
    assert x['kind'] == 'page_reads' and x['why'] == 'cap' and x['limit_usd'] == 25 and x['worst_case_usd'] == 36.0
    assert x['words'] == (
        'The AI reading of scanned pages is left out of this run: it could cost up to $36.00, more than its limit of $25.00. '
        "The PDF is processed without it, and it can't be added to this run later. "
        'To include it, raise "AI Reading of Scanned Pages" to at least $36 on the Settings page, then get a new estimate.'
    )


def test_language_tags_over_their_own_limit(setup):
    assert words(folder(setup, lang=30.2)) == [
        'Language tags from the AI are left out of this run: they could cost up to $30.20, more than their limit of $25.00. '
        "The PDF is processed without them, and they can't be added to this run later. "
        'To include them, raise "Language Suggestions" to at least $31 on the Settings page, then get a new estimate.'
    ]


def test_both_limits_passed_names_both(setup):
    """The amount for "Per PDF" is the whole PDF: spent, work order, page readings and language tags."""
    (x,) = words(folder(setup, wo=2.0, spent=1.0, reads=55.0))
    assert 'it could cost up to $55.00, more than its limit of $25.00.' in x
    assert x.endswith(
        'raise "AI Reading of Scanned Pages" to at least $55 and "Per PDF" to at least $58 on the Settings page, then get a new estimate.'
    )


def test_the_per_pdf_amount_counts_the_other_step_too(setup):
    """Raised to the amount named, the limit leaves neither step out, whichever is fitted first."""
    R = folder(setup, wo=2.0, spent=1.0, reads=36.0)
    language_estimate(R, 20.5, cap_usd=25)  # fits its own limit
    x = est(R)['left_out'][-1]
    assert x['could_usd'] == 59.5 and '"Per PDF" to at least $60 on' in x['words']
    page_reads_estimate(R, worst=36.0, cap_usd=36)  # the new estimate, with both limits raised as told
    e = est(R, page_reads_usd=36, per_book_usd=60)
    assert e['left_out'] == [] and e['page_reads'] and e['language']


LANG, READS, PDF = (
    '"Language Suggestions" to at least $',
    '"AI Reading of Scanned Pages" to at least $',
    '"Per PDF" to at least $',
)


@pytest.mark.parametrize(
    'wo,reads,lang,said',
    [
        (
            2.0,
            260.0,
            30.2,
            {'page_reads': "is $250, so it can't be included.", 'language': f'raise {LANG}31 on'},
        ),  # the readings pass their highest limit
        (2.0, 480.0, 30.2, {'page_reads': "is $250, so it can't be included.", 'language': f'raise {LANG}31 on'}),
        (
            20.0,
            240.0,
            249.0,
            {'page_reads': f'raise {READS}240 and {PDF}260 on', 'language': f'raise {LANG}249 and {PDF}269 on'},
        ),  # either fits alone, not both
        (
            20.0,
            240.0,
            240.0,
            {'page_reads': f'raise {READS}240 and {PDF}500 on', 'language': f'raise {LANG}240 and {PDF}500 on'},
        ),
    ],
)  # both fit, just
def test_the_per_pdf_amount_counts_only_a_step_that_can_be_included(setup, wo, reads, lang, said):
    """240r F1: the other step's cost made the amount too high, or said a step that fits can't be included."""
    out = {x['kind']: x['words'] for x in est(folder(setup, wo=wo, reads=reads, lang=lang))['left_out']}
    assert all(v in out[k] for k, v in said.items()), out


def test_the_amount_for_the_step_alone_is_enough(setup):
    """The third row's advice followed: at $269 with the language limit raised, the language tags are in and the readings are not."""
    R = folder(setup, wo=20.0, reads=240.0)
    language_estimate(R, 249.0, cap_usd=249)
    e = est(R, language_usd=249, per_book_usd=269)
    assert e['language'] and [x['kind'] for x in e['left_out']] == ['page_reads']


def test_no_amount_that_the_page_readings_would_take(setup):
    """The page readings are fitted first: once they fit their own limit, the language step's own amount would let them in, not it."""
    R = folder(setup, wo=20.0, lang=249.0)
    page_reads_estimate(R, worst=240.0, cap_usd=250)
    x = est(R, page_reads_usd=250)['left_out'][-1]
    assert x['kind'] == 'language' and x['words'].endswith('for "Per PDF" is $500, so they can\'t be included.')
    language_estimate(R, 249.0, cap_usd=249)
    assert (
        est(R, page_reads_usd=250, language_usd=249, per_book_usd=269)['language'] is None
    )  # what the amount alone would have given
    language_estimate(R, 235.0, cap_usd=25, refused=CAP)
    page_reads_estimate(R, worst=248.0, cap_usd=250)  # too much for the readings, enough for the language step
    assert f'{PDF}255 on' in est(R, page_reads_usd=250)['left_out'][-1]['words']


def test_the_page_readings_take_the_room_of_a_limit_already_set_higher(setup):
    """240r F9: "Per PDF" is above the language step's own amount already, and the page readings fit in it first: raising "Language
    Suggestions" alone, as the line said, still left the language tags out."""
    R = folder(setup, wo=200.0, lang=70.0)
    page_reads_estimate(R, worst=240.0, cap_usd=250)
    x = est(R, page_reads_usd=250, per_book_usd=500)['left_out'][-1]
    assert x['kind'] == 'language' and x['words'].endswith('for "Per PDF" is $500, so they can\'t be included.')
    language_estimate(R, 70.0, cap_usd=70)
    assert (
        est(R, page_reads_usd=250, language_usd=70, per_book_usd=500)['language'] is None
    )  # the line's advice before, followed


def test_a_limit_raised_but_still_too_low(setup):
    assert 'more than its limit of $30.00.' in words(folder(setup, reads=36.0), page_reads_usd=30)[0]


def test_a_limit_raised_far_enough_asks_only_for_a_new_estimate(setup):
    (x,) = words(folder(setup, reads=36.0), page_reads_usd=40)
    assert 'it could cost up to $36.00, more than its limit when the estimate was made ($25.00).' in x
    assert x.endswith("it can't be added to this run later. To include it, get a new estimate.") and 'raise' not in x


def test_its_own_limit_raised_but_not_the_pdfs(setup):
    """No "get a new estimate" alone while the new estimate would leave the step out for the other limit."""
    (x,) = words(folder(setup, wo=2.0, spent=1.0, reads=55.0), page_reads_usd=60)
    assert (
        'with it, this PDF could cost up to $58.00, more than the limit of $50.00 per PDF.' in x
        and 'AI Reading of Scanned Pages' not in x
    )
    assert x.endswith('To include it, raise "Per PDF" to at least $58 on the Settings page, then get a new estimate.')


def test_more_than_the_settings_page_accepts(setup):
    top = C.LIMIT_CEILINGS['page_reads_usd']
    (x,) = words(folder(setup, reads=top + 10.0))
    assert (
        x.endswith(
            f'The most the Settings page accepts for "AI Reading of Scanned Pages" is ${top:.0f}, so it can\'t be included.'
        )
        and 'raise' not in x
    )


@pytest.mark.parametrize('worst,to', [(36.0, 36), (36.2, 37), (36.00001, 37)])
def test_the_amount_named_is_enough_and_no_more(setup, worst, to):
    """The refusal's exact worst case decides: an estimate's rounded one could name an amount a hair too low."""
    R = folder(setup)
    page_reads_estimate(R, worst=round(worst, 4), cap_usd=25, refused={**CAP, 'worst_usd': worst})
    (x,) = est(R)['left_out']
    assert f'to at least ${to} on' in x['words'] and x['terminal'].endswith(f'PAGE_READS_MAX_USD={to}') and to >= worst


# ------------------------------------------------------------------ words only: no amount, bound or request moves
def test_nothing_but_the_words_changes(setup):
    a, b = est(folder(setup, label='a')), est(folder(setup, label='b', reads=36.0, lang=30.0))
    assert [x['kind'] for x in b['left_out']] == ['page_reads', 'language'] and a['left_out'] == []
    assert {k: v for k, v in a.items() if k != 'left_out'} == {k: v for k, v in b.items() if k != 'left_out'}
    R = folder(setup, label='c')
    alone = C.batch([str(R)])
    page_reads_estimate(R, worst=36.0, cap_usd=25, refused=CAP)
    assert {k: v for k, v in C.batch([str(R)]).items() if k != 'books'} == {
        k: v for k, v in alone.items() if k != 'books'
    }


def test_the_pdfs_limit_never_takes_these_lines(book, tmp_path):
    """decide.py marks what fit_optional returns as left out for the PDF's limit, a mark a higher limit lifts: a step refused
    for its own limit keeps that refusal through decide.py's dry run."""
    A = small_audit(book, tmp_path, 3)
    R = tmp_path / 'r'
    w(R / 'page_reads_estimate.json', {'worst_case_usd': 36.0, 'to_read': 4, 'cap_usd': 25, 'refused': CAP})
    r = decide(A, R, '--dry-run')
    assert r.returncode == 0 and 'PAGE_READS_MAX_USD=36' in r.stdout
    assert C.refused(str(R), 'page_reads')['why'] == 'cap'
    assert C.fit_optional(0, 1.0, [('page_reads', C.page_estimate(str(R), book=False))], 50.0) == ({}, [])


def test_an_old_estimate_with_no_page_left_to_read_says_nothing(setup):
    """run_api.sh keeps a refused estimate in the folder when a later audit lists no page: there is nothing to leave out."""
    R = folder(setup, reads=36.0)
    w(R / '_audit' / 'page_reads.json', {'pages': [{'page': 1}]})
    assert words(R)
    w(R / '_audit' / 'page_reads.json', {'pages': []})
    assert words(R) == []


# ------------------------------------------------------------------ the way back: a new estimate under the raised limit
def test_a_new_estimate_under_the_raised_limit_includes_the_readings(setup, tmp_path, monkeypatch):
    """The advice followed to the end: the refusal, the limit raised in Settings, "Get a new estimate" (its job's own
    environment), and the readings counted."""
    s, R, _ = spend_setup(setup)
    A = audit_with_pages(tmp_path)

    def go(limit):
        s['limits'] = {'page_reads_usd': limit}
        j = NR.again_estimate(s, 'bk/l1', str(R))
        assert (
            j['env']['PAGE_READS_MAX_USD']
            == config.child_env(s, {'ESTIMATE': '1'})['PAGE_READS_MAX_USD']
            == f'{limit:.2f}'
        )
        monkeypatch.setenv('PAGE_READS_MAX_USD', j['env']['PAGE_READS_MAX_USD'])
        from webapp import jobs

        jobs.update(s['jobs'], j['id'], status='done')
        assert read(A, R, monkeypatch, '--model', TN.MODEL, '--dry-run') == []
        return C.estimate(str(R), limits=C.limits_of(s))

    e = go(0.01)
    (x,) = e['left_out']
    assert e['page_reads'] is None and x['why'] == 'cap' and 'then get a new estimate' in x['words']
    e = C.estimate(str(R), limits=C.limits_of({'limits': {'page_reads_usd': 5}}))  # raised, no new estimate yet
    assert e['page_reads'] is None and e['left_out'][0]['words'].endswith('To include it, get a new estimate.')
    e = go(5)
    assert e['page_reads']['pages'] == 2 and e['left_out'] == []


# ------------------------------------------------------------------ the pages: the line, the button's description, the way back
def js(code, tmp_path):
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout


def run_page(e, tmp_path, spend={'ok': True}, settings_box=False):
    """panel.js's own functions on one estimate: the "Start remediation" part of the run page. settings_box: with the dictionary settings."""
    src = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    cost = src[src.index('const NONE_WHY') : src.index('const NEXT = ')]
    a = src.index('  h += \'<p id="pp-cost">\'')
    tail = src[a : src.index('\n}\n', a)]
    block = src[src.index('function dictEstimateBlock(s)') : src.index('function filterNotesBlock(e)')]
    return js(
        "const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;'), usd = v => '$' + Number(v).toFixed(2);\n"
        + "const filterNotesBlock = () => '';\n"
        + (block if settings_box else "const dictEstimateBlock = () => '';\n")
        + cost
        + f'\nfunction part(s) {{ const e = s.estimate; let h = "";\n{tail}\n}}\n(typeof print === "function" ? print : console.log)(part({json.dumps({"estimate": e, "spend": spend})}));',
        tmp_path,
    )


def described(h, button):
    """The text a screen reader reads as the button's description: every id its aria-describedby names must be on the page."""
    import re

    out = []
    for i in re.search(rf'id="{button}"[^>]*aria-describedby="([^"]*)"', h).group(1).split():
        m = re.search(rf'<(p|div)(?: class="[^"]*")? id="{i}">(.*?)</\1>', h, re.S)
        assert m, i
        out.append(m.group(2))
    return ' '.join(out)


def test_the_run_page_shows_the_line_and_the_button_reads_it(setup, tmp_path):
    e = est(folder(setup, reads=36.0))
    e['held_back_words'], e['reread_note'] = (
        '7 of 40 word forms will not be sent to the AI.',
        'Made-up note on the text read again.',
    )
    h = run_page(e, tmp_path)
    assert '<p class="pp-warn-t" id="pp-left-out">The AI reading of scanned pages is left out of this run' in h
    d = described(h, 'pp-spend')
    assert (
        'Max Estimated Cost: $2.00' in d
        and 'more than its limit of $25.00' in d
        and '7 of 40 word forms' in d
        and 'Made-up note' in d
    )
    assert h.count('data-act="estimate">Get a new estimate</button>') == 1


def test_the_run_page_with_nothing_left_out(setup, tmp_path):
    h = run_page(est(folder(setup)), tmp_path)
    assert (
        'aria-describedby="pp-cost">Start remediation</button>' in h
        and 'pp-left-out' not in h
        and 'Get a new estimate' not in h
    )


def test_a_line_for_the_pdfs_limit_brings_no_new_estimate_button(setup, tmp_path):
    """That step fits again as soon as the limit is raised, with no new estimate."""
    R = folder(setup)
    page_reads_estimate(R, worst=49.0, cap_usd=60)
    h = run_page(est(R), tmp_path)
    assert 'raise the limit per PDF on the Settings page' in described(h, 'pp-spend') and 'Get a new estimate' not in h


def test_the_batch_page_names_each_pdf_and_the_button_reads_it(two, tmp_path):
    from test_spend import settings

    s = settings(two)
    ready_batch(two, s)
    names = sorted(b['name'] for b in BT.books_of(s, 'bb'))
    Rs = [two / 'runs' / 'batches' / 'bb' / n for n in names]
    before = BT.state(s, 'bb')
    assert before['totals']['left_out'] == [] and 'bt-left-out' not in body(tmp_path, before)
    page_reads_estimate(Rs[0], worst=36.0, cap_usd=25, refused=CAP)
    st = BT.state(s, 'bb')
    (x,) = st['totals']['left_out']
    title = next(b['book'] for b in st['books'] if b['name'] == names[0])
    assert (
        x['why'] == 'cap'
        and x['name'] == title != names[0]
        and 'raise "AI Reading of Scanned Pages" to at least $36' in x['words']
    )
    assert st['fingerprint'] == before['fingerprint'] and st['totals']['ceiling_usd'] == before['totals']['ceiling_usd']
    held_back_estimate(Rs[0])
    st = BT.state(s, 'bb')
    assert [y['name'] for y in st['totals']['held_back']] == [title]  # its name on the page, not its folder's
    st['totals']['reread_notes'] = [{'name': title, 'words': 'Made-up note on the text read again.'}]
    st['spend'] = {'ok': True, 'why': None, 'code': None}
    h = body(tmp_path, st)
    d = described('<p id="bt-cost">the cost under the batch\'s name</p>' + h, 'bt-spend')
    assert (
        f'<b>{title}:</b> The AI reading of scanned pages is left out of this run' in d
        and f'{title} (2,400)' in d
        and 'Made-up note' in d
        and 'the cost under' in d
    )
    assert h.count('data-act="again">Get new estimates</button>') == 1
    for code in ('limit', 'no_credit'):  # the way back stays when the batch can't be sent
        st['spend'] = {'ok': False, 'why': 'Not now.', 'code': code, 'advice': 'Raise it.'}
        assert 'data-act="again">Get new estimates</button>' in body(tmp_path, st), code


# ------------------------------------------------------------------ the terminal
def test_decide_says_it_before_the_question(book, tmp_path, monkeypatch):
    A = small_audit(book, tmp_path, 3)
    R = tmp_path / 'r'
    w(R / 'page_reads_estimate.json', {'worst_case_usd': 36.0, 'to_read': 4, 'cap_usd': 25, 'refused': CAP})
    w(
        R / 'language_estimate.json', {'worst_case_usd': 30.2, 'to_send': 3, 'refused': CAP}
    )  # an old estimate, without its limit
    out = decide(A, R, '--dry-run').stdout
    assert (
        '⚠ The AI reading of scanned pages is left out of this run: it could cost up to $36.00, more than its limit of $25.00. '
        'The PDF is processed without it. To include it, raise the limit'
    ) in out and 'PAGE_READS_MAX_USD=36' in out
    assert 'Language tags from the AI are left out of this run' in out and 'LANGUAGE_MAX_USD=31' in out
    for var, off, gone, kept in (
        ('PAGE_READS', 'off', 'PAGE_READS_MAX_USD', 'LANGUAGE_MAX_USD'),
        ('LANG_TAGS', 'off', 'LANGUAGE_MAX_USD', 'PAGE_READS_MAX_USD'),
        ('LANG_REPLY', '/a/saved.language.json', 'LANGUAGE_MAX_USD', 'PAGE_READS_MAX_USD'),
    ):  # a step that is off says nothing
        monkeypatch.setenv(var, off)
        out = decide(A, R, '--dry-run').stdout
        monkeypatch.delenv(var)
        assert gone not in out and kept in out, var


def test_the_terminals_two_lines_name_one_amount_in_the_same_words(setup):
    """240r F2: the older line, for the PDF's limit, named 51 beside the new one's 87, and said "them" for the page readings."""
    R = folder(setup, reads=36.0)
    language_estimate(R, 49.0, cap_usd=60)
    book, own = C.left_out_lines(str(R), 0, 2.0, 50.0, {})
    assert book == (
        '  ⚠ Language tags from the AI are left out of this run: with them, this PDF could cost up to $87.00, more than the limit of $50.00 per PDF. '
        'The PDF is processed without them. To include them, raise the limit for this run: BOOK_MAX_USD=87'
    )
    assert own.endswith('raise the limits for this run: PAGE_READS_MAX_USD=36 BOOK_MAX_USD=87')
    R = folder(setup, label='l2', lang=30.0)
    page_reads_estimate(R, worst=49.0, cap_usd=60)
    book, own = C.left_out_lines(str(R), 0, 2.0, 50.0, {})
    assert book == (
        '  ⚠ The AI reading of scanned pages is left out of this run: with it, this PDF could cost up to $81.00, more than the limit of $50.00 per PDF. '
        'The PDF is processed without it. To include it, raise the limit for this run: BOOK_MAX_USD=81'
    )
    assert own.endswith('LANGUAGE_MAX_USD=30 BOOK_MAX_USD=81')


def test_the_terminals_amount_leaves_out_a_step_that_is_off(setup):
    R = folder(setup, reads=36.0)
    language_estimate(R, 49.0, cap_usd=60)
    (x,) = C.left_out_lines(str(R), 0, 2.0, 50.0, {'PAGE_READS': 'off'})
    assert 'Language tags' in x and x.endswith('BOOK_MAX_USD=51')
    R = folder(setup, label='l2', reads=36.0, lang=30.0)
    (x,) = C.left_out_lines(str(R), 0, 2.0, 50.0, {'LANG_TAGS': 'off'})
    assert x.endswith('raise the limit for this run: PAGE_READS_MAX_USD=36')
    R = folder(setup, label='l3')
    page_reads_estimate(R, worst=20.0, cap_usd=25)
    language_estimate(R, 35.0, cap_usd=60)
    (x,) = C.left_out_lines(
        str(R), 0, 2.0, 50.0, {'PAGE_READS': 'off'}
    )  # an old estimate that this run's total still counts
    assert x.endswith('BOOK_MAX_USD=57')
    w(R / '_audit' / 'page_reads.json', {'pages': []})  # the same, with no page listed any more
    assert C.left_out_lines(str(R), 0, 2.0, 50.0, {'PAGE_READS': 'off'}) == [x]


def test_an_old_estimate_without_its_limit_still_names_the_amount(setup):
    R = folder(setup)
    language_estimate(R, 12.0, refused=CAP)  # under today's default limit
    (x,) = C.over_own_limit(str(R), 0, 2.0, 50.0)
    assert (
        x['terminal'].endswith('raise the limit for this run: LANGUAGE_MAX_USD=12')
        and 'more than their limit when the estimate was made.' in x['terminal']
    )


def test_the_batch_terminal_names_them_under_each_pdf(tmp_path):
    LE = {'to_send': 3, 'worst_case_usd': 30.2, 'cap_usd': 25, 'refused': CAP}
    r = estimate_step(tmp_path, {'a': (0.60, LE), 'b': (0.40, None)}, 50, LANG_TAGS='on')
    assert r.returncode == 0, r.stderr
    a = r.stdout.split('\n  b ')[0]
    assert (
        'Language tags from the AI are left out of this run: they could cost up to $30.20' in a
        and 'LANGUAGE_MAX_USD=31' in a
        and r.stdout.count('left out') == 1
    )
    assert 'Max Estimated Cost: $1.00 for 2 PDFs' in r.stdout


def test_the_batch_terminal_says_nothing_of_a_step_that_is_off(tmp_path):
    r = estimate_step(
        tmp_path, {'a': (0.60, {'to_send': 3, 'worst_case_usd': 30.2, 'cap_usd': 25, 'refused': CAP})}, 50
    )  # off in a batch unless set
    assert r.returncode == 0 and 'left out' not in r.stdout


def test_the_refusal_and_the_line_name_one_amount(tmp_path, monkeypatch):
    """read_pages.py's own refusal and decide.py's line, for one estimate: the same amount, and one that lets the step run."""
    import re

    A = audit_with_pages(tmp_path)
    R = tmp_path / 'r'
    read(A, R, monkeypatch, '--model', TN.MODEL, '--dry-run', '--max-usd', '0.0001')
    said = (
        re.search(r'PAGE_READS_MAX_USD=(\d+)', str(PLAST['exit'])).group(1)
        if 'PAGE_READS_MAX_USD' in str(PLAST['exit'])
        else None
    )
    e = json.load(open(R / 'page_reads_estimate.json'))
    assert e['refused']['why'] == 'cap' and abs(e['refused']['worst_usd'] - e['worst_case_usd']) < 1e-3
    (x,) = C.over_own_limit(str(R), 0, 1.0, 50.0)
    named = re.search(r'PAGE_READS_MAX_USD=(\d+)', x['terminal']).group(1)
    assert said == named and float(named) >= e['refused']['worst_usd'] > float(named) - 1


@pytest.mark.parametrize('f,var', [('read_pages.py', 'PAGE_READS_MAX_USD'), ('name_languages.py', 'LANGUAGE_MAX_USD')])
def test_both_steps_round_the_amount_as_the_line_does(f, var):
    """$36.00 is raised to 36, not 37 (the refusals used to add a dollar to a whole amount)."""
    src = open(os.path.join(HERE, f), encoding='utf-8').read()
    assert (
        var + '={costs.raise_to(worst)}' in src
        and "'worst_usd': worst" in src
        and C.raise_to(36.0) == 36
        and C.raise_to(36.01) == 37
    )
