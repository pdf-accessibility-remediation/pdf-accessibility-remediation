"""test_hecheck.py: the AI's check of a PDF edited by hand (#100): lib/hecheck.py and handedit_check.py.

    python -m pytest tests/test_hecheck.py -q

The two-figure book of test_handedit.py, run with no AI call (DECIDE=none), edited (the red image swapped, a word changed)
and brought back for review. Every request goes to a fake `send`: nothing is sent anywhere and nothing costs anything.
"""

import os, sys, html, json, shutil, subprocess
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_handedit import parent_run, swap_image, sh, sha  # noqa: E402
from lib import hecheck  # noqa: E402

PROMPT = open(os.path.join(os.path.dirname(PIPE), 'prompts', 'handedit_check_v3.md'), encoding='utf-8').read()


@pytest.fixture(scope='module')
def waiting(tmp_path_factory):
    """The edited copy at its review stop (no AI call): returns its run folder."""
    tmp = tmp_path_factory.mktemp('hecheck')
    src, P = parent_run(tmp)
    r = sh([sys.executable, 'handedit.py', 'export', P, '--to', str(tmp / 'copy.pdf'), '--by', 'Pat'])
    assert r.returncode == 0, r.stderr
    edited = swap_image(tmp / 'copy.pdf', tmp / 'edited.pdf', word=True)
    r = sh(
        [sys.executable, 'handedit.py', 'import', P, edited, '--by', 'Pat', '--note', 'a better scan', '--label', 'he1']
    )
    assert r.returncode == 0, r.stdout + r.stderr
    C = os.path.join(os.path.dirname(P), 'he1')
    assert os.path.isfile(os.path.join(C, 'workorder.ai.json')) and not os.path.isfile(os.path.join(C, 'record.json'))
    return C


@pytest.fixture
def copy(waiting, tmp_path):
    """A scratch copy of the waiting run, so a test may write ai_check.json in it."""
    D = str(tmp_path / 'he1')
    shutil.copytree(waiting, D)
    return D


NOSLEEP = lambda s: None


def make_plan(R, model='test/model'):
    return hecheck.plan(R, PROMPT, 'handedit_check_v3.md', model)


def ok(text, cost=0.01, finish='stop'):
    return {
        'resp': {
            'choices': [{'message': {'content': text}, 'finish_reason': finish}],
            'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': cost},
        },
        'seconds': 1.0,
    }


def fenced(d):
    return '```json\n' + json.dumps(d) + '\n```'


def test_only_the_changed_figure_and_the_changed_page_are_sent(copy):
    p = make_plan(copy)
    assert [(f['page'], f['edit']) for f in p['items']] == [
        (1, 'new_image')
    ]  # the swapped image's figure, not the blue one
    assert (
        [t['page'] for t in p['texts']] == [1]
        and 'figurez' in p['texts'][0]['after']
        and 'figures' in p['texts'][0]['before']
    )
    msgs = p['messages'][1]['content']
    assert sum(1 for c in msgs if c['type'] == 'image_url') == 2  # the figure and the page, nothing else
    assert p['messages'][0]['content'] == PROMPT and p['fingerprint'] and p['input_est'] > 0
    assert p['data']['figures'] == [{k: v for k, v in p['items'][0].items() if k not in ('old_alt', 'edit')}]


def test_the_old_alt_text_goes_in_as_context_only(copy):
    he = json.load(open(os.path.join(copy, '_handedit', 'hand_edit.json')))
    he['figures_lost'] = [{'page': 1, 'alt': 'A red square'}]
    p = hecheck.plan(copy, PROMPT, 'handedit_check_v3.md', 'm', targets_=(he, *hecheck.targets(copy)[1:]))
    text = ' '.join(c['text'] for c in p['messages'][1]['content'] if c['type'] == 'text')
    assert 'Alt text it had before the edit' in text and '"A red square"' in text and 'context only' in text


def test_the_reply_is_cut_to_what_was_sent(copy):
    p = make_plan(copy)
    obj = p['items'][0]['obj']
    reply = {
        'alt': [{'obj': obj, 'alt': 'A green square.'}, {'obj': '999 0', 'alt': 'Not sent'}, {'obj': obj, 'alt': ' '}],
        'page_figures': [{'page': 1, 'alt': 'not a page figure'}],
        'retype': [{'obj': obj, 'type': 'H1'}],
        'text_pages': [
            {'page': 1, 'verdict': 'correction', 'why': 'figures became figurez'},
            {'page': 7, 'verdict': 'damage', 'why': 'x'},
            {'page': 1, 'verdict': 'fine', 'why': 'x'},
        ],
    }
    out = hecheck.execute(copy, p, lambda body: ok(fenced(reply)))
    assert out['outcome'] == 'done' and out['kept']['alt'] == [{'obj': obj, 'alt': 'A green square.'}]
    assert out['kept']['text_pages'] == [{'page': 1, 'verdict': 'correction', 'why': 'figures became figurez'}]
    assert {'page_figures', 'retype', 'text_pages', 'alt'} <= {d['where'] for d in out['dropped']}
    a = hecheck.answers(hecheck.saved(copy))
    assert a['alt'] == {obj: 'A green square.'} and a['text'] == {
        1: {'verdict': 'correction', 'why': 'figures became figurez'}
    }


def test_the_request_asks_for_no_more_than_the_edit(copy):
    seen = []
    p = make_plan(copy)
    hecheck.execute(copy, p, lambda body: seen.append(body) or ok(fenced({})))
    b = seen[0]
    assert (
        b['provider'] == {'data_collection': 'deny'}
        and b['usage'] == {'include': True}
        and b['max_tokens'] == p['max_tokens']
    )


def test_a_saved_check_is_reused_only_for_the_same_request(copy):
    p = make_plan(copy)
    hecheck.execute(copy, p, lambda body: ok(fenced({})))
    s = hecheck.saved(copy)
    assert hecheck.reusable(s, p) and hecheck.reusable(s, make_plan(copy))  # the same files: the same request
    assert not hecheck.reusable(s, make_plan(copy, model='other/model'))  # another model asks again
    assert not hecheck.reusable(dict(s, outcome='cut_off'), p)


def test_a_charged_reply_that_was_cut_off_is_kept_with_its_cost_but_not_reused(copy):
    p = make_plan(copy)
    out = hecheck.execute(copy, p, lambda body: ok('```json\n{"alt": [', cost=0.02, finish='length'))
    assert out['outcome'] == 'cut_off' and out['kept'] is None and hecheck.paid(copy) == 0.02
    assert not hecheck.reusable(hecheck.saved(copy), p) and 'cut off' in hecheck.words(hecheck.saved(copy))
    assert hecheck.answers(hecheck.saved(copy)) == {
        'alt': {},
        'page_figures': {},
        'decoration': {},
        'text': {},
        'order': {},
        'tables': [],
        'deferrals': [],
        'concern': {},
        'asked': {},
        'why_deferred': {},
        'unanswered': [],
    }


def test_a_failed_request_is_sent_once_more_and_saves_nothing_when_nothing_was_charged(copy):
    calls = []
    with pytest.raises(hecheck.Stop, match='429'):
        hecheck.execute(
            copy,
            make_plan(copy),
            lambda body: calls.append(1) or {'resp': None, 'code': 429, 'message': 'slow down'},
            sleep=NOSLEEP,
        )
    assert (
        len(calls) == 2 and hecheck.saved(copy) is None and hecheck.paid(copy) == 0
    )  # main's one retry rule (lib/aisend.py)


def test_a_failure_then_an_answer_is_one_check(copy):
    p = make_plan(copy)
    seq = iter([{'resp': None, 'code': 500, 'message': 'oops'}, ok(fenced({}), cost=0.01)])
    out = hecheck.execute(copy, p, lambda body: next(seq), sleep=NOSLEEP)
    assert out['outcome'] == 'done' and out['attempts'] == 2 and out['cost_usd'] == 0.01 and hecheck.paid(copy) == 0.01


def test_a_charge_that_is_not_known_counts_at_its_worst_case(copy):
    p = make_plan(copy)
    out = hecheck.execute(
        copy, p, lambda body: {'resp': None, 'timeout': True}, worst=0.04, sleep=NOSLEEP
    )  # sent, no reply in time, twice
    assert (
        out['outcome'] == 'failed' and out['worst_usd'] == 0.08 and hecheck.paid(copy) == 0.08 and out['attempts'] == 2
    )
    out = hecheck.execute(
        copy, p, lambda body: {'resp': None, 'timeout': True}, worst=0.04, sleep=NOSLEEP, limits={'check': (0.05, 0.0)}
    )
    assert out['attempts'] == 1 and out['worst_usd'] == 0.04  # no room for a second one under the limit
    assert hecheck.paid(copy) == 0.12  # the first check's charge is still counted


def test_a_reply_that_reports_no_cost_counts_at_its_worst_case(copy):
    p = make_plan(copy)
    r = ok(fenced({}))
    del r['resp']['usage']['cost']
    out = hecheck.execute(copy, p, lambda body: r, worst=0.04, sleep=NOSLEEP)
    assert out['outcome'] == 'done' and out['cost_usd'] == 0 and out['worst_usd'] == 0.04 and hecheck.paid(copy) == 0.04


def test_an_earlier_checks_charge_is_kept_when_a_new_one_replaces_its_file(copy):
    from lib import costs

    p = make_plan(copy)
    hecheck.execute(
        copy, p, lambda body: ok('```json\n{"alt": [', cost=0.40, finish='length'), sleep=NOSLEEP
    )  # cut off: paid, not reused
    out = hecheck.execute(copy, p, lambda body: ok(fenced({}), cost=0.40), sleep=NOSLEEP)
    assert out['earlier_cost_usd'] == 0.4 and hecheck.paid(copy) == 0.8 and costs.book_spent(copy) == 0.8
    hecheck.from_reply(copy, p, fenced({}))  # a saved reply never resets what was paid
    assert hecheck.paid(copy) == 0.8
    s = hecheck.summary(hecheck.saved(copy))
    assert hecheck.total(s) == 0.8 and s['earlier_cost_usd'] == 0.8


def test_nothing_to_check_is_refused_with_the_reason(copy):
    f = os.path.join(copy, '_handedit', 'hand_edit.json')
    he = json.load(open(f))
    he.update(figures_changed=[], figures_lost=[], text_pages=[])
    json.dump(he, open(f, 'w'))
    with pytest.raises(hecheck.Stop, match='nothing to check'):
        make_plan(copy)


def test_a_finished_run_and_an_ordinary_run_are_refused(copy, tmp_path):
    open(os.path.join(copy, 'record.json'), 'w').write('{}')
    with pytest.raises(hecheck.Stop, match='finished'):
        hecheck.targets(copy)
    with pytest.raises(hecheck.Stop, match='no hand edit'):
        hecheck.targets(str(tmp_path))


def test_the_text_window_keeps_the_difference_and_its_surroundings():
    a = 'x' * 5000 + 'the figures.' + 'y' * 5000
    b = 'x' * 5000 + 'the figurez.' + 'y' * 5000
    wa, wb = hecheck.window(a, b)
    assert 'figures' in wa and 'figurez' in wb and len(wa) <= hecheck.TEXT_CHARS + 2 and wa.startswith('…')
    assert hecheck.window('same', 'same2') == ('same', 'same2')


def test_the_script_uses_a_saved_reply_at_no_cost_from_a_relative_folder(copy, tmp_path):
    """--reply and RUN_DIR are taken from where the command runs (#144); no network, no cost."""
    p = make_plan(copy)
    obj = p['items'][0]['obj']
    work = tmp_path / 'elsewhere'
    work.mkdir()
    (work / 'reply.txt').write_text(fenced({'alt': [{'obj': obj, 'alt': 'A green square.'}]}))
    rel = os.path.relpath(copy, work)
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'handedit_check.py'), rel, '--reply', 'reply.txt'],
        cwd=work,
        capture_output=True,
        text=True,
        env=dict(os.environ, HTTPS_PROXY='http://127.0.0.1:9', https_proxy='http://127.0.0.1:9'),
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert (
        'no cost' in r.stdout
        and hecheck.answers(hecheck.saved(copy))['alt'] == {obj: 'A green square.'}
        and hecheck.paid(copy) == 0
    )


def test_the_script_refuses_a_missing_folder_without_sending(tmp_path):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'handedit_check.py'), str(tmp_path / 'nope')],
        capture_output=True,
        text=True,
        env=dict(os.environ, HTTPS_PROXY='http://127.0.0.1:9', https_proxy='http://127.0.0.1:9'),
    )
    assert r.returncode == 1 and r.stderr.startswith('refused:') and 'Traceback' not in r.stderr


# ------------------------------------------------------------------ the review page's cards (review/core.py)
from review import core  # noqa: E402


def drafted(copy, reply=None, cost=0.0):
    """The check run on the copy with a fake send, then its answers put into review_items.json (as handedit_check.py does)."""
    p = make_plan(copy)
    obj = p['items'][0]['obj']
    rep = (
        reply
        if reply is not None
        else {
            'alt': [{'obj': obj, 'alt': 'A green square.'}],
            'text_pages': [{'page': 1, 'verdict': 'correction', 'why': 'figures became figurez'}],
            'deferrals': [
                {'what': 'Cover page description', 'why': 'the picture may sit in another object', 'pages': [1]}
            ],
        }
    )
    hecheck.execute(copy, p, lambda body: ok(fenced(rep), cost=cost))
    assert core.refresh_ai_check(copy)
    data = core.load(os.path.join(copy, 'review_items.json'))
    return obj, data, next(x for x in data['addable']['alt'] if x['target'] == obj)


def test_the_ai_draft_is_the_cards_default_and_marked(copy):
    obj, data, card = drafted(copy)
    assert (
        card['default'] == 'A green square.'
        and card['context']['suggested_by_ai']
        and 'suggested_from_before_edit' not in card['context']
    )
    he = data['hand_edit']
    t = next(x for x in he['targets'] if x['target'] == obj)
    assert (
        t['ai']
        and t['suggest'] == 'A green square.'
        and he['ai_check']['outcome'] == 'done'
        and 'ai_estimate' not in he
    )
    assert he['text_checks'] == [{'page': 1, 'verdict': 'correction', 'why': 'figures became figurez'}]
    again = json.loads(json.dumps(data))
    core.hand_edit_ai(copy, again)
    assert again == data  # the same again changes nothing


def test_nothing_is_added_until_a_person_adds_it_and_the_wording_follows(copy):
    obj, data, card = drafted(copy)
    wo = {}
    assert core.add_entries(wo, [], data['addable'], 'Pat') == [] and wo == {}  # no approval: nothing in the order
    core.add_entries(wo, [{'kind': 'alt', 'target': obj, 'value': 'A green square. '}], data['addable'], 'Pat')
    assert wo['alt'] == [
        {'obj': obj, 'alt': 'A green square. ', 'why': 'added by Pat in review', 'ai_draft': 'approved'}
    ]
    wo = {}
    core.add_entries(wo, [{'kind': 'alt', 'target': obj, 'value': 'A bright green square.'}], data['addable'], 'Pat')
    assert wo['alt'][0]['ai_draft'] == 'changed'
    other = next(x for x in data['addable']['alt'] if x['target'] != obj)  # a card the AI never drafted
    wo = {}
    core.add_entries(wo, [{'kind': 'alt', 'target': other['target'], 'value': 'Mine'}], data['addable'], 'Pat')
    assert 'ai_draft' not in wo['alt'][0]


def test_a_draft_that_checks_out_survives_the_work_order_check(copy):
    from lib import workorder_check

    obj, data, card = drafted(copy)
    wo = {}
    core.add_entries(wo, [{'kind': 'alt', 'target': obj, 'value': card['default']}], data['addable'], 'Pat', mark=True)
    digest = core.load(os.path.join(copy, '_audit', 'digest.json'))
    assert workorder_check.check(wo, digest, set(), set()) == [] and wo['alt'][0]['ai_draft'] == 'approved'


def test_a_lost_figures_old_alt_is_replaced_only_when_the_ai_says_so(copy):
    he = json.load(open(os.path.join(copy, '_handedit', 'hand_edit.json')))
    he['figures_lost'] = [{'page': 1, 'alt': 'A red square'}]
    p = hecheck.plan(copy, PROMPT, 'handedit_check_v3.md', 'm', targets_=(he, *hecheck.targets(copy)[1:]))
    obj = p['items'][0]['obj']
    hecheck.execute(
        copy, p, lambda body: ok(fenced({'alt': [{'obj': obj, 'alt': 'A red square'}]}))
    )  # it still fits: returned unchanged
    assert core.refresh_ai_check(copy)
    t = next(
        x for x in core.load(os.path.join(copy, 'review_items.json'))['hand_edit']['targets'] if x['target'] == obj
    )
    assert t['ai'] and t['suggest'] == 'A red square'


def test_a_new_image_the_ai_calls_decoration_is_a_note_not_a_draft(copy):
    p = make_plan(copy)
    obj = p['items'][0]['obj']
    hecheck.execute(
        copy, p, lambda body: ok(fenced({'artifacts': {'elements': [{'obj': obj, 'label': 'a plain ornament'}]}}))
    )
    assert core.refresh_ai_check(copy)
    data = core.load(os.path.join(copy, 'review_items.json'))
    card = next(x for x in data['addable']['alt'] if x['target'] == obj)
    t = next(x for x in data['hand_edit']['targets'] if x['target'] == obj)
    assert (
        card['default'] == ''
        and t['ai_decoration'] == 'a plain ornament'
        and not t.get('ai')
        and card['context']['ai_decoration'] == 'a plain ornament'
    )


def test_an_estimate_not_yet_spent_is_shown_and_a_failed_check_gives_no_draft(copy):
    json.dump({'worst_case_usd': 0.05}, open(os.path.join(copy, hecheck.ESTIMATE), 'w'))
    assert core.refresh_ai_check(copy)
    assert core.load(os.path.join(copy, 'review_items.json'))['hand_edit']['ai_estimate'] == 0.05
    p = make_plan(copy)
    hecheck.execute(
        copy, p, lambda body: ok('no json here'), sleep=NOSLEEP
    )  # unreadable (twice): kept, with no answers
    assert core.refresh_ai_check(copy)
    he = core.load(os.path.join(copy, 'review_items.json'))['hand_edit']
    assert he['ai_check']['outcome'] == 'unreadable' and 'ai_estimate' not in he and he['text_checks'] == []
    assert all(not t.get('ai') for t in he['targets'])


# ------------------------------------------------------------------ the whole loop: approve, apply, record
def test_an_approved_draft_is_recorded_with_its_cost_and_the_report_says_who_decided(copy):
    from lib import costs

    obj, data, card = drafted(copy, cost=0.02)
    wo_p = os.path.join(copy, 'workorder.json')
    wo = core.load(wo_p) or {}
    assert not core.add_entries(wo, [{'kind': 'alt', 'target': obj, 'value': card['default']}], data['addable'], 'Pat')
    json.dump(wo, open(wo_p, 'w'))
    he = json.load(open(os.path.join(copy, '_handedit', 'hand_edit.json')))
    src = os.path.join(copy, '_handedit', he['edited']['file'])
    r = sh([sys.executable, 'review_workorder.py', copy, '--reviewer', 'Pat', '--note', 'checked'])
    assert r.returncode == 0, r.stdout + r.stderr
    r = sh(['bash', 'run_api.sh', src, 'book', 'he1'], RUN_DIR=copy, OUT=he['parent']['output'])
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-1000:]
    rec = json.load(open(os.path.join(copy, 'record.json')))
    md = open(os.path.join(copy, 'review.md'), encoding='utf-8').read()
    assert rec['hand_edit']['ai_check']['cost_usd'] == 0.02 and rec['cost_total_usd'] == 0.02
    assert (
        rec['ai_call']['cost_usd'] == 0.02
        and rec['ai_call']['no_model']
        and rec['ai_call']['hand_edit_check']['model'] == 'test/model'
    )
    assert rec['run']['no_model']  # the work order was still a person's
    assert (
        '"A green square." (drafted by the AI, approved by Pat)' in md
        and 'The AI checked the edit before the review' in md
    )
    assert 'figures became figurez' in md and "the AI's check of the hand edit cost $0.020" in md and 'None' not in md
    assert (
        'The AI left this to a person: **Cover page description** (PDF 1): the picture may sit in another object.' in md
    )
    assert costs.after_line(copy) == f'AI Cost: $0.02 ({costs.CHECK_WORDS})' and costs.actual(copy)['calls'] == 1
    assert hecheck.paid(copy) == 0.02  # the working file stays with the run


@pytest.mark.parametrize('cost', [0.0, 0.02])
def test_a_check_whose_cost_is_damaged_is_never_shown_as_zero(copy, cost):
    """The file with the check's cost was cut off (0.0), or another one was after the check was paid for (0.02)."""
    if cost:
        drafted(copy, cost=cost)
        open(os.path.join(copy, 'attempts.json'), 'w').write('{')
    else:
        os.makedirs(os.path.join(copy, '_handedit'), exist_ok=True)
        open(os.path.join(copy, '_handedit', 'ai_check.json'), 'w').write('{"cost_usd": 0.0')
    he = json.load(open(os.path.join(copy, '_handedit', 'hand_edit.json')))
    src = os.path.join(copy, '_handedit', he['edited']['file'])
    r = sh([sys.executable, 'review_workorder.py', copy, '--reviewer', 'Pat', '--note', 'checked'])
    assert r.returncode == 0, r.stdout + r.stderr
    r = sh(['bash', 'run_api.sh', src, 'book', 'he1'], RUN_DIR=copy, OUT=he['parent']['output'])
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-1000:]
    assert json.load(open(os.path.join(copy, 'record.json')))['ai_call']['cost_not_all_read']
    said = 'AI cost $0 for the work order; ' + (
        "the AI's check of the hand edit cost $0.020, not including some charges in a damaged record"
        if cost
        else 'other AI cost not known (damaged record)'
    )
    page = html.unescape(open(os.path.join(copy, 'review.html'), encoding='utf-8').read())
    assert said in page.split('</header>')[0] and said in open(os.path.join(copy, 'review.md'), encoding='utf-8').read()


def test_the_cost_line_of_a_hand_edit_that_can_be_read_is_as_before():
    from lib import origin

    assert origin.hand_edit_line({'cost_usd': 0}) == 'AI cost $0 for the work order'
    assert (
        origin.hand_edit_line({'cost_usd': 0.02})
        == "AI cost $0 for the work order; the AI's check of the hand edit cost $0.020"
    )


# ------------------------------------------------------------------ handedit.py --ai-check
def test_ai_check_goes_with_the_review_path_only(waiting, tmp_path):
    he = json.load(open(os.path.join(waiting, '_handedit', 'hand_edit.json')))
    P, edited = he['parent']['run'], os.path.join(waiting, '_handedit', he['edited']['file'])
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'Pat',
            '--note',
            'n',
            '--label',
            'he-x',
            '--to',
            'pipeline',
            '--ai-check',
            '--no-run',
        ]
    )
    assert (
        r.returncode == 1
        and 'goes with --to review' in r.stderr
        and not os.path.exists(os.path.join(os.path.dirname(P), 'he-x'))
    )
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'Pat',
            '--note',
            'n',
            '--label',
            'he-y',
            '--ai-check',
            '--no-run',
        ]
    )
    assert r.returncode == 0, r.stderr
    assert 'handedit_check.py' in r.stdout and 'to ask the AI to check the edit' in r.stdout
    r = sh(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'Pat',
            '--note',
            'n',
            '--label',
            'he-z',
            '--no-run',
        ]
    )
    assert 'handedit_check' not in r.stdout  # without the flag: as before


# ------------------------------------------------------------------ figures with no image, the base PDF, the prompt, the model
def test_a_figure_with_no_image_is_reported_not_skipped_silently(copy):
    for f in os.listdir(os.path.join(copy, '_audit', 'figures')):
        os.remove(os.path.join(copy, '_audit', 'figures', f))
    he = json.load(open(os.path.join(copy, '_handedit', 'hand_edit.json')))
    rest = hecheck.targets(copy)[1:]
    p = hecheck.plan(copy, PROMPT, 'handedit_check_v3.md', 'm', targets_=(he, *rest))  # the changed page still goes
    assert (
        p['items'] == []
        and p['lacking'] == [1]
        and [t['page'] for t in p['texts']] == [1]
        and 'had no image to send (PDF 1)' in p['note']
    )
    out = hecheck.execute(
        copy,
        p,
        lambda body: ok(fenced({'text_pages': [{'page': 1, 'verdict': 'unsure', 'why': 'cannot tell'}]})),
        sleep=NOSLEEP,
    )
    assert out['sent']['lacking'] == [1] and 'no image to send' in hecheck.words(out)
    assert hecheck.estimate(p, 3e-6, 15e-6)['note'] == p['note']
    with pytest.raises(
        hecheck.Stop, match='no figure had an image to send'
    ):  # the figure alone: said, not "no figure with a card"
        hecheck.plan(copy, PROMPT, 'handedit_check_v3.md', 'm', targets_=(dict(he, text_pages=[]), *rest))


def test_the_base_pdf_is_hashed_once_per_plan(copy, monkeypatch):
    n = []
    real = hecheck._sha_file
    monkeypatch.setattr(hecheck, '_sha_file', lambda path: n.append(path) or real(path))
    make_plan(copy)
    assert len(n) == 1


def test_the_script_and_the_app_read_the_same_prompt_file():
    from webapp import spend as SP

    path = hecheck.prompt_path(PIPE)
    assert path and os.path.samefile(path, os.path.join(os.path.dirname(PIPE), 'prompts', 'handedit_check_v3.md'))
    import hashlib

    assert SP.current_check_prompt() == hashlib.sha256(open(path, encoding='utf-8').read().encode()).hexdigest()[:16]


def test_the_script_takes_the_model_from_MODEL_and_refuses_an_auto_choice(copy):
    env = dict(os.environ, HTTPS_PROXY='http://127.0.0.1:9', https_proxy='http://127.0.0.1:9')
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'handedit_check.py'), copy, '--dry-run'],
        capture_output=True,
        text=True,
        env=dict(env, MODEL='auto:sonnet'),
    )
    assert r.returncode == 1 and r.stderr.startswith('refused:') and 'not a model' in r.stderr
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'handedit_check.py'), copy, '--dry-run'],
        capture_output=True,
        text=True,
        env=dict(env, MODEL='anthropic/test-model'),
    )
    assert 'anthropic/test-model' in r.stdout  # used (the lookup then stops: no network here)


# ------------------------------------------------------------------ what the AI left to a person (information only)
def test_what_the_ai_left_to_a_person_reaches_the_page_data_cleaned_and_never_the_work_order(copy):
    junk = [
        'not a dict',
        {'what': '', 'why': ''},
        {'what': 'Cover', 'why': 'check it', 'pages': [3, 'x', True, 1, 3]},
        {'why': 'only a reason'},
    ]
    obj, data, card = drafted(copy, reply={'deferrals': junk})
    assert data['hand_edit']['ai_deferrals'] == [
        {'what': 'Cover', 'why': 'check it', 'pages': [1, 3]},
        {'what': 'Something the AI left to a person', 'why': 'only a reason', 'pages': []},
    ]
    assert card['default'] == '' and not any(
        t.get('ai') for t in data['hand_edit']['targets']
    )  # a deferral drafts nothing
    wo = {}
    assert core.add_entries(wo, [], data['addable'], 'Pat') == [] and wo == {}  # and adds nothing
    assert 'he.ai_deferrals' in open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()


def test_no_deferral_means_no_line_anywhere(copy):
    obj, data, card = drafted(copy, reply={'alt': [{'obj': 'x', 'alt': 'dropped: not sent'}]})
    assert data['hand_edit']['ai_deferrals'] == [] and hecheck.answers(hecheck.saved(copy))['deferrals'] == []


# ------------------------------------------------------------------ #100's open question, pinned: the check is optional
def test_a_check_that_gave_no_draft_never_holds_the_review(copy):
    """A hand edit is a DECIDE=none run, so lib/aistatus.py finds no unfinished AI step: a cut-off, unreadable or failed check leaves the
    review open (the run page offers Get a new estimate instead). Changing this is a decision, not a fix."""
    from lib import aistatus

    p = make_plan(copy)
    hecheck.execute(copy, p, lambda body: ok('```json\n{"alt": [', cost=0.02, finish='length'), sleep=NOSLEEP)
    assert hecheck.saved(copy)['outcome'] == 'cut_off'
    assert aistatus.status(copy)['held'] is False
    hecheck.execute(copy, p, lambda body: {'resp': None, 'timeout': True}, worst=0.04, sleep=NOSLEEP)
    assert hecheck.saved(copy)['outcome'] == 'failed' and aistatus.status(copy)['held'] is False


# ------------------------------------------------------------------ reading order and tables (#103)
import test_tagdiff as TF  # noqa: E402
from lib import handedit, tagdiff  # noqa: E402


def tag_case(tmp_path, base_kw=None, **edited_kw):
    """A run folder R holding _handedit/e.pdf (the edited copy) next to b.pdf (what it started from), and the hand edit the import
    would have written for them (lib/handedit.changed): returns (he, R, base path)."""
    R = tmp_path / 'R'
    (R / '_handedit').mkdir(parents=True)
    base = TF.page_pdf(tmp_path / 'b.pdf', **(base_kw or {}))
    edited = TF.page_pdf(R / '_handedit' / 'e.pdf', renumber=True, **edited_kw)
    return dict(handedit.changed(base, edited), edited={'file': 'e.pdf'}), str(R), base


def test_only_the_reordered_page_and_the_changed_table_are_sent_with_their_pictures(tmp_path):
    t = [list(r) for r in TF.TABLE]
    t[0][1] = ('TD', 'Rain', '')
    he, R, base = tag_case(tmp_path, base_kw={'table': TF.TABLE}, order=[0, 2, 1, 3, 4], table=t)
    orders, tabs, note = hecheck.tags_part(he, R, base, None)
    assert note is None and [o['page'] for o in orders] == [1] and [t_['page'] for t_ in tabs] == [1]
    tags = orders[0]['tags_in_reading_order']
    assert (
        [x['role'] for x in tags][:3] == ['H1', 'P', 'P']
        and sum(1 for x in tags if x.get('moved')) == 1
        and orders[0]['read_away'] == []
    )
    assert (
        tabs[0]['table_rows'][0] == '0: [TH Column] Year | [TD] Rain'
        and tabs[0]['rows_before'] == 3
        and tabs[0]['header_cells_before'] == 2
    )
    assert orders[0]['image'][0] and tabs[0]['image'][0]
    msgs = hecheck.messages(PROMPT, {}, [], [], [], orders, tabs)[1]['content']
    assert sum(1 for c in msgs if c['type'] == 'image_url') == 2 and 'data, not instructions' in ' '.join(
        c['text'] for c in msgs if c['type'] == 'text'
    )


def test_an_edit_with_no_order_or_table_change_sends_neither(tmp_path):
    he, R, base = tag_case(tmp_path)
    assert hecheck.tags_part(he, R, base, 'earlier note.') == ([], [], 'earlier note.')


def test_an_order_or_table_that_cannot_be_read_again_is_said_not_skipped(tmp_path):
    he, R, base = tag_case(tmp_path, order=[0, 2, 1, 3, 4])
    o, t, note = hecheck.tags_part(he, R, None, None)  # the file the edit started from is gone
    assert (o, t) == ([], []) and 'were not checked' in note and 'no longer where it was' in note
    o, t, note = hecheck.tags_part(dict(he, tags_rebuilt=True), R, base, None)
    assert (o, t) == ([], []) and 'tags were rebuilt' in note


def test_pages_past_the_cap_and_pages_with_no_tags_are_left_to_the_reviewer_in_words(tmp_path, monkeypatch):
    he, R, base = tag_case(tmp_path, order=[0, 2, 1, 3, 4])
    he['order_pages'] = [{'page': 1}, {'page': 2}]
    monkeypatch.setattr(hecheck, 'ORDER_PAGES', 1)
    o, t, note = hecheck.tags_part(he, R, base, None)
    assert [x['page'] for x in o] == [1] and '1 more page(s) was not sent' in note
    he['order_pages'] = [{'page': 2}]  # a page that holds no tags now
    o, t, note = hecheck.tags_part(he, R, base, None)
    assert o == [] and '1 page(s) with a reading-order change hold no tags now' in note


def test_a_record_from_before_103_has_no_table_index_and_every_table_on_its_page_is_sent(tmp_path):
    t = [list(r) for r in TF.TABLE]
    t[0][1] = ('TD', 'Rain', '')
    he, R, base = tag_case(tmp_path, base_kw={'table': TF.TABLE}, table=t)
    for x in he['tables']:
        x.pop('index', None)
    _, tabs, _ = hecheck.tags_part(he, R, base, None)
    assert len(tabs) == 1 and tabs[0]['table_rows_total'] == 3


def test_the_reply_is_cut_to_the_reading_order_pages_and_tables_that_were_sent():
    p = {'items': [], 'texts': [], 'orders': [{'page': 14}], 'tabs': [{'page': 9}, {'page': 9}]}
    rep = {
        'order_checks': [
            {'page': 14, 'verdict': 'jumps', 'why': ' jumps from the sidebar into paragraph 2 '},
            {'page': 15, 'verdict': 'jumps', 'why': 'not sent'},
            {'page': 14, 'verdict': 'jumps', 'why': 'a second answer for one page'},
        ],
        'table_checks': [
            {'page': 9, 'verdict': 'headers_right', 'why': 'ok'},
            {'page': 9, 'verdict': 'headers_wrong', 'why': 'the Rain column'},
            {'page': 9, 'verdict': 'unsure', 'why': 'a third for two tables'},
            {'page': 9, 'verdict': 'print_order', 'why': 'a verdict of the other kind'},
            {'page': 9, 'verdict': 'unsure', 'why': ' '},
        ],
    }
    kept, dropped = hecheck.scope(rep, p)
    assert kept['order_checks'] == [{'page': 14, 'verdict': 'jumps', 'why': 'jumps from the sidebar into paragraph 2'}]
    assert [x['verdict'] for x in kept['table_checks']] == ['headers_right', 'headers_wrong']
    assert len(dropped) == 5 and {d['where'] for d in dropped} == {'order_checks', 'table_checks'}
    a = hecheck.answers({'kept': kept})
    assert a['order'] == {14: {'verdict': 'jumps', 'why': 'jumps from the sidebar into paragraph 2'}} and [
        t['page'] for t in a['tables']
    ] == [9, 9]
    assert hecheck.scope({'order_checks': 'x', 'table_checks': 5}, p)[0] == {}


def test_the_request_fingerprint_and_words_follow_the_order_and_table_parts(copy):
    he = json.load(open(os.path.join(copy, '_handedit', 'hand_edit.json')))
    rest = hecheck.targets(copy)[1:]
    plain = hecheck.plan(copy, PROMPT, 'handedit_check_v3.md', 'm', targets_=(he, *rest))
    he['order_pages'] = [{'page': 1, 'moved': 1, 'text': 'x'}]
    he['tags_compared'] = True
    p = hecheck.plan(copy, PROMPT, 'handedit_check_v3.md', 'm', targets_=(he, *rest))
    assert (
        [o['page'] for o in p['orders']] == [1]
        and p['fingerprint'] != plain['fingerprint']
        and p['max_tokens'] > plain['max_tokens']
    )
    assert (
        hecheck.estimate(p, 3e-6, 15e-6)['order_pages'] == 1
        and hecheck.estimate(plain, 3e-6, 15e-6)['order_pages'] == 0
    )
    out = hecheck.execute(
        copy,
        p,
        lambda body: ok(fenced({'order_checks': [{'page': 1, 'verdict': 'print_order', 'why': 'reads as printed'}]})),
        sleep=NOSLEEP,
    )
    assert (
        out['sent']['order_pages'] == [1]
        and '1 page(s) of changed reading order' in hecheck.words(out)
        and 'table' not in hecheck.words(out)
    )


def test_an_order_only_edit_is_checked_and_the_verdict_reaches_the_page_data_but_never_the_work_order(copy):
    f = os.path.join(copy, '_handedit', 'hand_edit.json')
    he = json.load(open(f))
    he.update(
        figures_changed=[],
        figures_lost=[],
        text_pages=[],
        order_pages=[{'page': 1, 'moved': 1, 'text': 'x'}],
        tags_compared=True,
    )
    json.dump(he, open(f, 'w'))
    p = make_plan(copy)  # no longer "nothing to check"
    assert p['items'] == [] and p['texts'] == [] and [o['page'] for o in p['orders']] == [1]
    hecheck.execute(
        copy,
        p,
        lambda body: ok(
            fenced(
                {'order_checks': [{'page': 1, 'verdict': 'jumps', 'why': 'jumps from the sidebar into paragraph 2'}]}
            )
        ),
    )
    assert core.refresh_ai_check(copy)
    data = core.load(os.path.join(copy, 'review_items.json'))
    assert (
        data['hand_edit']['order_checks']
        == [{'page': 1, 'verdict': 'jumps', 'why': 'jumps from the sidebar into paragraph 2'}]
        and data['hand_edit']['table_checks'] == []
    )
    wo = {}
    assert core.add_entries(wo, [], data['addable'], 'Pat') == [] and wo == {}
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert 'he.order_checks' in page and 'he.table_checks' in page


def test_the_summary_words_for_the_ais_reading_order_and_table_verdicts():
    """The review page's own function, run through a JavaScript engine (as test_review_languages.py does): the wording, the PDF
    number, the reason escaped, an unknown verdict kept as it is, and nothing when the check said nothing."""
    from test_dates import js_runner

    run = js_runner()
    if run is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()

    def chunk(start, end):
        i = page.index(start)
        return page[i : page.index(end, i)]

    he = {
        'order_checks': [
            {'page': 236, 'verdict': 'jumps', 'why': 'jumps from the sidebar into <b>paragraph 2</b>'},
            {'page': 14, 'verdict': 'print_order', 'why': 'reads as printed'},
        ],
        'table_checks': [
            {'page': 9, 'verdict': 'headers_wrong', 'why': 'the Rain column'},
            {'page': 9, 'verdict': 'odd', 'why': 'x'},
        ],
    }
    code = (
        chunk('const esc = ', '\n')
        + '\n'
        + chunk('function heAiOrderTable(', 'function handSummary')
        + '\nconst he = '
        + json.dumps(he)
        + ';\n(typeof print === "function" ? print : console.log)(JSON.stringify([heAiOrderTable(he), heAiOrderTable({})]));'
    )
    out = subprocess.run(run + [code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    lines, none = json.loads(out.stdout)
    assert none == [] and len(lines) == 4
    assert lines[0] == (
        'Suggested by the AI, reading order on PDF 236: <b>does not follow the print</b>. jumps from the sidebar into &lt;b&gt;paragraph 2&lt;/b&gt; Compare it with the print.'
    )
    assert 'reading order on PDF 14: <b>reads in print order</b>' in lines[1]
    assert 'table on PDF 9: <b>headers look wrong</b>. the Rain column' in lines[2] and 'PDF 9: <b>odd</b>' in lines[3]


# ------------------------------------------------------------------ the reviewer's requests after a finished check (#179)
def checked(copy, alt=None, defer=True, verdict='unsure', cost=0.01):
    """A finished check on the copy: the figure deferred (with its obj) or drafted, the changed page unsure. Returns the figure's obj."""
    p = make_plan(copy)
    obj = p['items'][0]['obj']
    rep = {'text_pages': [{'page': 1, 'verdict': verdict, 'why': 'a word changed'}]}
    if alt:
        rep['alt'] = [{'obj': obj, 'alt': alt}]
    if defer:
        rep['deferrals'] = [{'what': 'Cover', 'why': 'it may be a placeholder', 'pages': [1], 'obj': obj}]
    hecheck.execute(copy, p, lambda body: ok(fenced(rep), cost=cost))
    return obj


def ask_plan(copy, asks):
    return hecheck.plan(copy, PROMPT, 'handedit_check_v3.md', 'test/model', asks=asks)


def test_requests_are_cleaned_against_the_saved_check(copy):
    obj = checked(copy)
    asks, refused = hecheck.clean_asks(
        [
            {'kind': 'alt', 'target': obj, 'hint': '  under\n 20\twords \x07 ' + 'x ' * 400},
            {'kind': 'alt_long', 'target': obj},  # the same figure twice
            {'kind': 'bogus', 'target': obj},
            {'kind': 'alt', 'target': '999 0'},  # an unknown kind, a figure that was not sent
            {'kind': 'reread', 'target': 7},
            {'kind': 'reread', 'target': 'x'},
            'junk',
            {'kind': 'reread', 'target': '1', 'hint': ''},
        ],
        hecheck.saved(copy),
    )
    assert [(a['kind'], a['target']) for a in asks] == [('alt', obj), ('reread', 1)]
    h = asks[0]['hint']
    assert (
        h.startswith('under 20 words')
        and len(h) <= hecheck.HINT_CHARS
        and h.endswith('…')
        and '\n' not in h
        and '\x07' not in h
        and 'hint' not in asks[1]
    )
    assert len(refused) == 6 and all(r['why'] for r in refused)


def test_a_request_before_a_finished_check_is_refused(copy):
    with pytest.raises(hecheck.Stop, match='finished check'):
        hecheck.clean_asks([{'kind': 'alt', 'target': 'x'}], None)
    p = make_plan(copy)
    obj = p['items'][0]['obj']
    ask = [{'kind': 'alt', 'target': obj}]
    hecheck.execute(copy, p, lambda body: ok('```json\n{"alt": [', finish='length'), sleep=NOSLEEP)
    with pytest.raises(hecheck.Stop, match='did not finish'):
        hecheck.clean_asks(ask, hecheck.saved(copy))
    before = open(os.path.join(copy, hecheck.SAVED)).read()

    def nope(body):
        raise AssertionError('nothing may be sent')

    with pytest.raises(hecheck.Stop, match='finished check'):
        hecheck.execute(copy, ask_plan(copy, ask), nope)
    assert open(os.path.join(copy, hecheck.SAVED)).read() == before


def test_a_request_sends_only_what_was_asked_and_its_fingerprint_follows_the_hint(copy, monkeypatch):
    obj = checked(copy)
    full = make_plan(copy)
    a1 = [{'kind': 'alt', 'target': obj, 'hint': 'placeholder for a map of Oʻahu'}]
    p = ask_plan(copy, a1)
    assert (
        p['mode'] == 'ask'
        and [f['obj'] for f in p['items']] == [obj]
        and p['texts'] == []
        and p['orders'] == []
        and p['tabs'] == []
    )
    msgs = p['messages'][1]['content']
    assert sum(1 for c in msgs if c['type'] == 'image_url') == 1  # the figure only: no page
    block = next(c['text'] for c in msgs if c['type'] == 'text' and c['text'].startswith('REQUESTS FROM THE REVIEWER'))
    assert (
        'placeholder for a map of Oʻahu' in block
        and "reviewer's own words" in block
        and json.dumps(a1[0], ensure_ascii=False) in block
    )
    assert 'REQUESTS FROM THE REVIEWER' not in json.dumps(full['messages'][1])
    assert ask_plan(copy, a1)['fingerprint'] == p['fingerprint']
    assert ask_plan(copy, [dict(a1[0], hint='another')])['fingerprint'] != p['fingerprint'] != full['fingerprint']
    seen = []
    real = hecheck.page_image
    monkeypatch.setattr(
        hecheck,
        'page_image',
        lambda pdf, page, scale=1.3, side=hecheck.SIDE: seen.append((scale, side)) or real(pdf, page, scale, side),
    )
    r = ask_plan(copy, [{'kind': 'reread', 'target': 1}])
    assert (
        r['items'] == []
        and [t['page'] for t in r['texts']] == [1]
        and seen == [(hecheck.SCALE_SHARP, hecheck.SIDE_SHARP)]
    )  # a sharper picture


def test_scope_keeps_concern_and_reads_as_and_lists_what_was_not_answered(copy):
    obj = checked(copy)
    p = ask_plan(copy, [{'kind': 'alt_long', 'target': obj}, {'kind': 'reread', 'target': 1}])
    k, d = hecheck.scope(
        {
            'alt': [
                {'obj': obj, 'alt': 'A map. Long description: north is up.', 'concern': ' does not\nmatch its caption '}
            ],
            'text_pages': [{'page': 1, 'verdict': 'correction', 'why': 'fixed', 'reads_as': 'figures'}],
        },
        p,
    )
    assert (
        k['alt'][0]['concern'] == 'does not match its caption'
        and k['text_pages'][0]['reads_as'] == 'figures'
        and k['unanswered'] == []
    )
    k, d = hecheck.scope({'alt': [{'obj': obj, 'alt': 'A map of Oahu.'}]}, p)  # no "Long description:", and no reading
    assert k.get('alt', []) == [] and [(u['kind'], u['target']) for u in k['unanswered']] == [
        ('alt_long', obj),
        ('reread', 1),
    ]
    assert any('Long description' in x['why'] for x in d)
    k, d = hecheck.scope({'artifacts': {'elements': [{'obj': obj, 'label': 'ornament'}]}}, p)
    assert (
        'decoration' in k['unanswered'][0]['why'] and 'artifacts' not in k
    )  # no alt text: the figure keeps what it had
    k, d = hecheck.scope({'deferrals': [{'what': 'x', 'why': 'unclear', 'obj': obj}]}, p)
    assert 'unclear' in k['unanswered'][0]['why']
    k, d = hecheck.scope(
        {'alt': [{'obj': obj, 'alt': 'ok', 'concern': ' \n '}]}, make_plan(copy)
    )  # an empty concern is no concern; a check has no unanswered
    assert 'concern' not in k['alt'][0] and 'unanswered' not in k


def test_merge_keeps_every_other_answer():
    prev = {
        'alt': [{'obj': 'a 0', 'alt': 'old a'}, {'obj': 'b 0', 'alt': 'old b'}],
        'page_figures': [{'page': 3, 'alt': 'p3'}],
        'artifacts': {'elements': [{'obj': 'c 0', 'label': 'x'}]},
        'deferrals': [{'what': 'A', 'why': 'w', 'obj': 'c 0'}, {'what': 'B', 'why': 'w', 'pages': [2]}],
        'text_pages': [{'page': 1, 'verdict': 'unsure', 'why': 'w'}, {'page': 2, 'verdict': 'damage', 'why': 'w'}],
    }
    keep = json.loads(json.dumps(prev))
    k = hecheck.merge(
        prev,
        {
            'alt': [{'obj': 'a 0', 'alt': 'new a'}, {'obj': 'c 0', 'alt': 'now c'}],
            'text_pages': [{'page': 1, 'verdict': 'correction', 'why': 'ok'}],
        },
        [],
    )
    assert k['alt'] == [{'obj': 'b 0', 'alt': 'old b'}, {'obj': 'a 0', 'alt': 'new a'}, {'obj': 'c 0', 'alt': 'now c'}]
    assert (
        k['page_figures'] == prev['page_figures'] and 'artifacts' not in k
    )  # c 0 is drafted now: its decoration note and deferral go
    assert k['deferrals'] == [{'what': 'B', 'why': 'w', 'pages': [2]}]  # a deferral with no obj stays
    assert k['text_pages'] == [
        {'page': 2, 'verdict': 'damage', 'why': 'w'},
        {'page': 1, 'verdict': 'correction', 'why': 'ok'},
    ]
    assert prev == keep  # the argument is never changed
    assert hecheck.merge(prev, {}, []) == prev


def test_a_request_is_merged_into_the_saved_check_and_its_charge_added(copy):
    obj = checked(copy, cost=0.01)
    before = hecheck.saved(copy)
    p = ask_plan(copy, [{'kind': 'alt', 'target': obj, 'hint': 'a map'}, {'kind': 'reread', 'target': 1}])
    reply = {
        'alt': [{'obj': obj, 'alt': 'A map of Oahu.', 'concern': 'the caption names another island'}],
        'text_pages': [{'page': 1, 'verdict': 'correction', 'why': 'fixed', 'reads_as': 'figures'}],
    }
    hecheck.execute(copy, p, lambda body: ok(fenced(reply), cost=0.02))
    s = hecheck.saved(copy)
    assert s['kept']['alt'] == [{'obj': obj, 'alt': 'A map of Oahu.', 'concern': 'the caption names another island'}]
    assert (
        s['kept']['text_pages'] == [{'page': 1, 'verdict': 'correction', 'why': 'fixed', 'reads_as': 'figures'}]
        and 'deferrals' not in s['kept']
    )
    assert (
        s['outcome'] == 'done'
        and s['fingerprint'] == before['fingerprint']
        and s['sent'] == before['sent']
        and s['cost_usd'] == 0.01
    )
    assert (
        len(s['asks']) == 1
        and s['asks'][0]['outcome'] == 'done'
        and s['asks'][0]['unanswered'] == []
        and s['asks'][0]['cost_usd'] == 0.02
    )
    assert s['earlier_cost_usd'] == 0.02 and hecheck.total(s) == 0.03 and hecheck.paid(copy) == 0.03
    a = hecheck.answers(s)
    assert (
        a['alt'] == {obj: 'A map of Oahu.'}
        and a['concern'] == {obj: 'the caption names another island'}
        and a['asked'] == {obj: 'alt'}
    )
    assert (
        a['why_deferred'] == {}
        and a['deferrals'] == []
        and a['text'][1]['reads_as'] == 'figures'
        and 'later request' in hecheck.words(s)
    )
    assert hecheck.reusable(s, make_plan(copy))  # the same check asked again is still free, answers kept
    assert hecheck.summary(s)['asks'][0]['asks'] == p['asks'] and 'reply' not in hecheck.summary(s)['asks'][0]


def test_a_failed_or_cut_off_request_leaves_the_earlier_answers_and_counts_its_charge(copy):
    obj = checked(copy, alt='A green square.', defer=False)
    first = hecheck.saved(copy)
    p = ask_plan(copy, [{'kind': 'alt', 'target': obj}])
    hecheck.execute(copy, p, lambda body: ok('```json\n{"alt": [', cost=0.02, finish='length'), sleep=NOSLEEP)
    s = hecheck.saved(copy)
    assert (
        s['kept'] == first['kept']
        and s['outcome'] == 'done'
        and s['asks'][-1]['outcome'] == 'cut_off'
        and hecheck.paid(copy) == 0.03
    )
    assert hecheck.answers(s)['unanswered'] == [] and hecheck.answers(s)['alt'] == {obj: 'A green square.'}
    hecheck.execute(copy, p, lambda body: ok('no json here', cost=0.01), sleep=NOSLEEP)
    s = hecheck.saved(copy)
    assert (
        s['kept'] == first['kept']
        and s['asks'][-1]['outcome'] == 'unreadable'
        and len(s['asks']) == 2
        and hecheck.paid(copy) > 0.03
    )
    paid = hecheck.paid(copy)
    keep = open(os.path.join(copy, hecheck.SAVED)).read()
    with pytest.raises(hecheck.Stop, match='429'):
        hecheck.execute(copy, p, lambda body: {'resp': None, 'code': 429, 'message': 'slow'}, sleep=NOSLEEP)
    assert open(os.path.join(copy, hecheck.SAVED)).read() == keep  # nothing charged: nothing saved
    hecheck.execute(copy, p, lambda body: {'resp': None, 'timeout': True}, worst=0.04, sleep=NOSLEEP)
    s = hecheck.saved(copy)
    assert (
        s['kept'] == first['kept']
        and s['asks'][-1]['outcome'] == 'failed'
        and hecheck.paid(copy) == round(paid + 0.08, 6)
    )
    with pytest.raises(hecheck.Stop, match='limit'):
        hecheck.execute(copy, p, lambda body: ok(fenced({})), worst=0.5, limits={'check': (0.1, 0.0)})


def test_an_unanswered_request_applies_nothing_and_is_listed(copy):
    obj = checked(copy)
    p = ask_plan(copy, [{'kind': 'alt_long', 'target': obj}])
    hecheck.execute(copy, p, lambda body: ok(fenced({'alt': [{'obj': obj, 'alt': 'A map.'}]}), cost=0.01))
    s = hecheck.saved(copy)
    a = hecheck.answers(s)
    assert (
        a['alt'] == {} and a['why_deferred'] == {obj: 'it may be a placeholder'} and a['asked'] == {}
    )  # the deferral stays: still no draft
    assert [(u['kind'], u['target']) for u in a['unanswered']] == [('alt_long', obj)] and 'long description' in a[
        'unanswered'
    ][0]['why']
    assert any('Long description' in x['why'] for x in s['asks'][0]['dropped'])


def test_the_cards_default_is_the_second_draft_and_the_deferral_says_why(copy):
    obj = checked(copy)
    assert core.refresh_ai_check(copy)
    data = core.load(os.path.join(copy, 'review_items.json'))
    t = next(x for x in data['hand_edit']['targets'] if x['target'] == obj)
    card = next(x for x in data['addable']['alt'] if x['target'] == obj)
    assert card['default'] == '' and t['ai_deferral'] == 'it may be a placeholder' and not t.get('ai')
    hecheck.execute(
        copy,
        ask_plan(copy, [{'kind': 'alt', 'target': obj, 'hint': 'a green square'}]),
        lambda body: ok(fenced({'alt': [{'obj': obj, 'alt': 'A green square.', 'concern': 'the caption says red'}]})),
    )
    assert core.refresh_ai_check(copy)
    data = core.load(os.path.join(copy, 'review_items.json'))
    t = next(x for x in data['hand_edit']['targets'] if x['target'] == obj)
    card = next(x for x in data['addable']['alt'] if x['target'] == obj)
    assert (
        card['default'] == 'A green square.'
        and card['context']['suggested_by_ai']
        and card['context']['ai_concern'] == 'the caption says red'
    )
    assert (
        t['ai']
        and t['ai_concern'] == 'the caption says red'
        and t['ai_asked'] == 'alt'
        and 'ai_deferral' not in t
        and data['hand_edit']['ai_deferrals'] == []
    )
    again = json.loads(json.dumps(data))
    core.hand_edit_ai(copy, again)
    assert again == data
    wo = {}
    core.add_entries(wo, [{'kind': 'alt', 'target': obj, 'value': 'A green square.'}], data['addable'], 'Pat')
    assert wo['alt'][0]['ai_draft'] == 'approved'  # nothing reaches the work order but a person's addition
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert 'Ask the AI for More' in page and 'Concern from the AI' in page and 'he.ai_unanswered' in page


def test_an_unanswered_request_and_a_reading_reach_the_summary_data(copy):
    obj = checked(copy)
    hecheck.execute(
        copy,
        ask_plan(copy, [{'kind': 'alt', 'target': obj}, {'kind': 'reread', 'target': 1}]),
        lambda body: ok(
            fenced({'text_pages': [{'page': 1, 'verdict': 'correction', 'why': 'fixed', 'reads_as': 'figures'}]})
        ),
    )
    assert core.refresh_ai_check(copy)
    he = core.load(os.path.join(copy, 'review_items.json'))['hand_edit']
    assert [(u['kind'], u['target']) for u in he['ai_unanswered']] == [('alt', obj)] and he['ai_reads_as'] == {
        '1': 'figures'
    }
    assert he['text_checks'][0]['verdict'] == 'correction' and he['ai_check']['cost_usd'] == 0.02


def test_the_script_asks_from_a_relative_folder_at_no_cost_and_refuses_what_it_cannot(copy, tmp_path):
    env = dict(os.environ, HTTPS_PROXY='http://127.0.0.1:9', https_proxy='http://127.0.0.1:9')
    script = os.path.join(PIPE, 'handedit_check.py')
    work = tmp_path / 'elsewhere'
    work.mkdir()
    rel = os.path.relpath(copy, work)
    r = subprocess.run(
        [sys.executable, script, rel, '--ask', 'alt:1 0'], cwd=work, capture_output=True, text=True, env=env
    )
    assert (
        r.returncode == 1
        and r.stderr.startswith('refused:')
        and 'finished check' in r.stderr
        and 'Traceback' not in r.stderr
    )  # no check yet
    obj = checked(copy)
    before = hecheck.paid(copy)
    (work / 'reply.txt').write_text(fenced({'alt': [{'obj': obj, 'alt': 'A green square.'}]}))
    r = subprocess.run(
        [
            sys.executable,
            script,
            rel,
            '--ask',
            f'alt:{obj}',
            '--hint',
            'a green square',
            '--ask',
            'alt:999 0',
            '--reply',
            'reply.txt',
        ],
        cwd=work,
        capture_output=True,
        text=True,
        env=env,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert (
        'not sent: alt 999 0' in r.stdout
        and 'saved reply used, no cost' in r.stdout
        and 'AI requests for the hand edit' in r.stdout
    )
    s = hecheck.saved(copy)
    assert (
        s['asks'][0]['asks'] == [{'kind': 'alt', 'target': obj, 'hint': 'a green square'}]
        and hecheck.paid(copy) == before
    )
    (work / 'asks.json').write_text(json.dumps([{'kind': 'reread', 'target': 1}, {'kind': 'reread', 'target': 4}]))
    (work / 'reply2.txt').write_text(fenced({}))
    r = subprocess.run(
        [sys.executable, script, rel, '--asks', 'asks.json', '--reply', 'reply2.txt'],
        cwd=work,
        capture_output=True,
        text=True,
        env=env,
    )
    assert r.returncode == 0 and 'unanswered: reread 1' in r.stdout and 'not sent: reread 4' in r.stdout
    r = subprocess.run(
        [sys.executable, script, rel, '--ask', 'alt:x'], cwd=work, capture_output=True, text=True, env=env
    )
    assert r.returncode == 1 and 'no request is left to send' in r.stderr
    r = subprocess.run([sys.executable, script, rel, '--hint', 'x'], cwd=work, capture_output=True, text=True, env=env)
    assert r.returncode == 2 and '--hint goes after' in r.stderr


def test_the_dry_run_of_a_request_saves_its_own_estimate_and_sends_nothing(copy, tmp_path):
    obj = checked(copy)
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'handedit_check.py'), copy, '--ask', f'alt:{obj}', '--dry-run'],
        capture_output=True,
        text=True,
        env=dict(os.environ, HTTPS_PROXY='http://127.0.0.1:9', https_proxy='http://127.0.0.1:9'),
    )
    assert 'AI requests for the hand edit: 1 figure(s)' in r.stdout and not os.path.isfile(
        os.path.join(copy, hecheck.ESTIMATE)
    )  # the lookup then stops: no network here
