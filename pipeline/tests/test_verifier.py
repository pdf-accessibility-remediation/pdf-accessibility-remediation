"""test_verifier.py: lib/verifier.py and verify_model.py, the trial that asks a second AI model about some of a finished run's decisions.

Which decisions are picked and which stay with a person, what the second model is shown (never the first answer), how a reply is judged, that no
request is sent that could pass a limit, that a crash at any point loses no money and pays nothing twice, that no link is followed, and that a run's
folder is left byte for byte as it was.
The small PDF, the run and all replies are made up. No test opens a connection: urlopen raises.
"""

import ast
import concurrent.futures
import copy
import hashlib
import json
import multiprocessing
import os
import re
import sys
import urllib.request
from collections.abc import Callable
from typing import Any

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import langpdf  # noqa: E402

import verify_model  # noqa: E402
from lib import verifier  # noqa: E402
from lib.verifier import AGREE, ALT, CANNOT_TELL, DIFFER, HAN, HEADING, OCR, BadReply, VerifierError  # noqa: E402

PIPELINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIRST, SECOND = 'anthropic/claude-sonnet-5.6', 'google/gemini-3.8-flash'
CATALOG = [
    {
        'id': name,
        'canonical_slug': f'{name}-20261001',
        'architecture': {'input_modalities': ['text', 'image']},
        'pricing': {'prompt': '0.000001', 'completion': '0.000004', 'image': '0.000001'},
        'top_provider': {'max_completion_tokens': 65536},
        'context_length': 1048576,
        'supported_parameters': ['reasoning', 'response_format', 'temperature', 'max_tokens'],
    }
    for name in (SECOND, 'anthropic/claude-opus-5.6', 'example/model-1')
]
SECRET_KEY = 'sk-or-made-up-key'


Answer = Callable[[dict[str, Any], int], dict[str, Any]]


def refuse_connection(*args: Any, **kwargs: Any) -> None:
    """Stands in for urlopen."""
    raise AssertionError('a test tried to open a connection')


@pytest.fixture(autouse=True)
def no_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test that would reach OpenRouter fails instead."""
    monkeypatch.setattr(urllib.request, 'urlopen', refuse_connection)
    monkeypatch.setenv('OPENROUTER_API_KEY', SECRET_KEY)
    monkeypatch.delenv('FROM', raising=False)
    monkeypatch.delenv('REPLY', raising=False)


# ---------------------------------------------------------------- a made-up run

RUNS = [
    {'text': 'Kalo Fields', 'tag': 'H1'},
    {'text': 'The word pafina stands here.'},
    {'text': 'First Rains', 'tag': 'H2'},
    {'text': 'A note on wells.'},
    {'text': 'Old Wells', 'tag': 'P'},
    {'font': 'F2', 'text': 'The ink says 中文 in one note.'},
]


def sha256_of(path: str) -> str:
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def tags_of(path: str) -> list[str]:
    """The object of each tag, as the audit writes it."""
    import pikepdf

    with pikepdf.open(path) as pdf:
        return [f'{tag.objgen[0]} {tag.objgen[1]}' for tag in pdf.Root.StructTreeRoot.K[0].K]


def language_parts(path: str) -> dict[str, Any]:
    """The one Chinese word of the PDF as a sure answer of the first model."""
    import pikepdf

    from lib import langcands, plpages

    with pikepdf.open(path) as pdf:
        found = langcands.book(plpages.Lazy(path), pages={1}, doc_lang='en', pdf=pdf)
    place = next(place for place in found['places'] if '中文' in str(place))
    segments = place.get('segments') or [(place['mcid'], place['first'], place['last'])]
    form = {
        'key': 'cjk|中文',
        'form': '中文',
        'group': 'cjk',
        'class': ['cjk:han_only'],
        'lang': 'zh',
        'confidence': 'high',
        'why': 'language',
        'evidence': 'a made-up reason',
        'tag': True,
        'places': 1,
    }
    return {
        'version': 3,
        'forms': [form],
        'parts': [[1, *segments[0], 0] if len(segments) == 1 else [1, [list(s) for s in segments], 0]],
    }


@pytest.fixture(scope='session')
def made_run(tmp_path_factory: pytest.TempPathFactory) -> str:
    """The folder of a finished run, made once."""
    run = tmp_path_factory.mktemp('run')
    (run / '_intake').mkdir()
    (run / 'reviews' / '_audit').mkdir(parents=True)
    path = langpdf.build(str(run / '_intake' / 'intake.pdf'), RUNS)
    tags, sha = tags_of(path), sha256_of(path)
    lines = [
        {
            'obj': tags[n],
            'style': RUNS[n]['tag'],
            'page': 1,
            'text': RUNS[n]['text'],
            'level': RUNS[n]['tag'] if n != 4 else None,
        }
        for n in (0, 2, 4)
    ]
    digest = {
        'source': {'file': 'made-up.pdf', 'sha256': sha, 'pages': 1},
        'document': {'title': 'Kalo Fields', 'lang': 'en'},
        'headings': [],
        'figures': [],
        'page_figures': [{'page': 1, 'image': None}],
        'bookmarks': [],
        'styles': [],
        'ocr_words': [
            {'id': 1, 'text': 'pafina', 'count': 1, 'pages': [1]},
            {'id': 2, 'text': 'wells', 'count': 1, 'pages': [1]},
        ],
    }
    order = {
        'source': {'sha256': sha},
        'document': {'title': 'Kalo Fields', 'lang': 'en'},
        'retype': [{'obj': tags[4], 'type': 'H2'}],
        'ocr_words': [{'id': 1, 'text': 'pafina', 'reads': 'pāfina'}, {'id': 2, 'text': 'wells', 'reads': 'wells'}],
        'page_figures': [{'page': 1, 'alt': 'A made-up drawing of a field.'}],
        'language_parts': language_parts(path),
    }
    record = {
        'document': {'sha256': sha},
        'workorder': order,
        'run': {'model': FIRST, 'prompt_file': 'workorder_v1.md', 'prompt_sha256': 'aa'},
        'apply': {
            'headings': [
                {'obj': tags[n], 'level': level, 'text': RUNS[n]['text']} for n, level in ((0, 1), (2, 2), (4, 2))
            ]
        },
        'ai_call': {'model': FIRST},
        'language_run': {'model': FIRST, 'decisions': {'cjk|中文': {}}},
    }
    (run / 'reviews' / '_audit' / 'digest.json').write_text(json.dumps(digest), encoding='utf-8')
    (run / 'reviews' / '_audit' / 'heading_lines.json').write_text(json.dumps({'lines': lines}), encoding='utf-8')
    (run / 'record.json').write_text(json.dumps(record), encoding='utf-8')
    (run / 'cost_seed.json').write_text('{}', encoding='utf-8')
    (run / 'report.html').write_text('<p>made up</p>', encoding='utf-8')
    return str(run)


def fingerprint(folder: str) -> dict[str, str]:
    """{file: SHA-256} of all that a folder holds."""
    return {
        os.path.relpath(os.path.join(at, name), folder): sha256_of(os.path.join(at, name))
        for at, _, names in os.walk(folder)
        for name in names
    }


ANSWERS = {
    OCR: {'places': [{'n': 1, 'text': 'pāfina', 'sure': True}]},
    HEADING: {'lines': [{'n': 1, 'role': 'heading', 'level': 2, 'whole': True, 'sure': True}]},
    HAN: {'places': [{'n': 1, 'language': 'zh', 'confidence': 'high'}]},
    ALT: {'checks': dict.fromkeys(verifier.ALT_CHECKS, 'pass'), 'correction': None, 'note': None},
}


def kind_of(body: dict[str, Any]) -> str:
    """The kind of a request, from its instructions."""
    return next(kind for kind in verifier.KINDS if body['messages'][0]['content'] == verifier.system_text(kind))


def reply(body: dict[str, Any], usage: Any = None, **choice: Any) -> dict[str, Any]:
    """A made-up reply of the second model that agrees."""
    first = {'finish_reason': 'stop', 'message': {'content': json.dumps(ANSWERS[kind_of(body)])}, **choice}
    return {
        'resp': {
            'id': 'gen-1',
            'model': f'{SECOND}-20261001',
            'provider': 'Google',
            'choices': [first],
            'usage': {'cost': 0.001, 'is_byok': False} if usage is None else usage,
        }
    }


def agreeing(body: dict[str, Any], n: int) -> dict[str, Any]:
    """Every reply agrees."""
    return reply(body)


def silent(body: dict[str, Any], n: int) -> dict[str, Any]:
    """No reply in time."""
    return {'resp': None, 'timeout': True}


def broken(body: dict[str, Any], n: int) -> dict[str, Any]:
    """A reply cut off in the middle of its JSON."""
    return reply(body, message={'content': '{"places": ['})


def crashing(body: dict[str, Any], n: int) -> dict[str, Any]:
    """The connection's own code fails."""
    raise ZeroDivisionError


def interrupted(body: dict[str, Any], n: int) -> dict[str, Any]:
    """Ctrl-C while the first request is out."""
    raise KeyboardInterrupt


def two_then_silence(body: dict[str, Any], n: int) -> dict[str, Any]:
    """The third request gets no answer from OpenRouter."""
    return reply(body) if n <= 2 else {'resp': None, 'code': 500, 'message': ''}


def one_level_deeper(body: dict[str, Any], n: int) -> dict[str, Any]:
    """The second model puts the heading one level lower."""
    if kind_of(body) != HEADING:
        return reply(body)
    return reply(
        body,
        message={
            'content': json.dumps({'lines': [{'n': 1, 'role': 'heading', 'level': 3, 'whole': True, 'sure': True}]})
        },
    )


class Always:
    """The same answer to every request."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer

    def __call__(self, body: dict[str, Any], n: int) -> Any:
        return self.answer


class Billed:
    """Agreeing replies with this `usage`."""

    def __init__(self, usage: dict[str, Any]) -> None:
        self.usage = usage

    def __call__(self, body: dict[str, Any], n: int) -> dict[str, Any]:
        return reply(body, usage=self.usage)


class Named:
    """Agreeing replies that name this model."""

    def __init__(self, model: str) -> None:
        self.model = model

    def __call__(self, body: dict[str, Any], n: int) -> dict[str, Any]:
        out = reply(body)
        out['resp']['model'] = self.model
        return out


class Watching:
    """Agreeing replies; notes what the ledger holds while each request is out."""

    def __init__(self, out: Any) -> None:
        self.out, self.seen = out, []

    def __call__(self, body: dict[str, Any], n: int) -> dict[str, Any]:
        self.seen.append([row['event'] for row in ledger_rows(self.out)])
        return reply(body)


class Fake:
    """Stands in for OpenRouter and keeps what it was sent. answer(body, n): the n-th reply."""

    def __init__(self, answer: Answer | None = None) -> None:
        self.sent, self.answer = [], answer or agreeing

    def __call__(self, body: dict[str, Any]) -> dict[str, Any]:
        self.sent.append(copy.deepcopy(body))
        return self.answer(body, len(self.sent))


def check(run: str, out: Any, *more: str, answer: Answer | None = None, catalog: Any = None) -> tuple[int, Fake, Any]:
    """Runs the command: (its exit code, the fake, the result)."""
    fake = Fake(answer)
    code = verify_model.main(
        ['--run', run, '--verify-model', SECOND, '--out', str(out), *more], transport=fake, catalog=catalog or CATALOG
    )
    path = os.path.join(str(out), 'verify_shadow.json')
    return code, fake, json.load(open(path, encoding='utf-8')) if os.path.exists(path) else None


def ledger_rows(out: Any) -> list[dict[str, Any]]:
    """The lines of a folder's ledger."""
    return [json.loads(line) for line in open(os.path.join(str(out), 'spend_ledger.jsonl'), encoding='utf-8')]


# ---------------------------------------------------------------- a whole run with a stand-in


def test_a_full_check_asks_all_four_kinds_and_agrees(made_run, tmp_path):
    code, fake, shadow = check(made_run, tmp_path / 'out')
    assert (
        code == 0 and shadow['schema'] == 'verify_shadow/1' and shadow['stopped'] is None and shadow['not_asked'] == []
    )
    assert [row['kind'] for row in shadow['items']] == [OCR, HEADING, HAN, ALT] and {
        row['verdict'] for row in shadow['items']
    } == {AGREE}
    assert shadow['decider'] == [FIRST] and shadow['verifier'] == SECOND and len(fake.sent) == 4
    assert shadow['cost_usd'] == pytest.approx(0.004) and shadow['held_usd'] == 0
    for name in ('read_pdf_sha256', 'decisions_sha256', 'digest_sha256', 'record_sha256'):
        assert re.fullmatch(r'[0-9a-f]{64}', shadow[name])
    assert all(re.fullmatch(r'[0-9a-f]{64}', row['input_sha256']) for row in shadow['items'])
    assert all(row['crops'] for row in shadow['items'] if row['kind'] != HAN)
    words = (tmp_path / 'out' / 'verify_shadow_summary.md').read_text(encoding='utf-8')
    assert 'Agreement is not proof' in words and 'precision' not in words.lower()


def test_no_request_holds_the_first_answer(made_run, tmp_path):
    _, fake, _ = check(made_run, tmp_path / 'out')
    text = {
        kind_of(body): '\n'.join(part['text'] for part in body['messages'][1]['content'] if part['type'] == 'text')
        for body in fake.sent
    }
    assert 'pāfina' not in text[OCR] and 'pafina' not in text[OCR]
    assert 'H2' not in text[HEADING] and 'level' not in text[HEADING] and 'was_body_text' not in text[HEADING]
    assert 'zh' not in text[HAN] and 'made-up reason' not in text[HAN] and '[中文]' in text[HAN]
    assert 'A made-up drawing of a field.' in text[ALT]
    pictures = {
        kind_of(body): sum(part['type'] == 'image_url' for part in body['messages'][1]['content']) for body in fake.sent
    }
    assert pictures == {OCR: 1, HEADING: 1, HAN: 0, ALT: 1}


def test_every_request_asks_for_private_providers_and_a_price_limit(made_run, tmp_path):
    _, fake, _ = check(made_run, tmp_path / 'out')
    for body in fake.sent:
        provider = body['provider']
        assert (
            provider['data_collection'] == 'deny'
            and provider['allow_fallbacks'] is False
            and provider['require_parameters'] is True
        )
        assert provider['max_price'] == {
            'prompt': 1.1,
            'completion': 4.4,
            'request': 0.0,
            'image': pytest.approx(2241 * 1.1e-6),
        }
        assert (
            body['max_tokens'] >= verify_model.MAX_TOKENS
            and body['reasoning'] == {'effort': 'low'}
            and 'temperature' not in body
        )


def test_a_dry_run_sends_nothing(made_run, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv('OPENROUTER_API_KEY')
    monkeypatch.setattr(verify_model, 'load_key', lambda: pytest.fail('a dry run read the key'))
    before = fingerprint(made_run)
    code, fake, shadow = check(made_run, tmp_path / 'out', '--dry-run')
    plan = json.loads((tmp_path / 'out' / 'verify_plan.json').read_text(encoding='utf-8'))
    assert code == 0 and fake.sent == [] and shadow is None and fingerprint(made_run) == before
    assert {kind: row['items'] for kind, row in plan['counts'].items()} == dict.fromkeys(verifier.KINDS, 1)
    assert all(0 < row['expected_usd'] < row['highest_usd'] for row in plan['requests'])
    assert not (tmp_path / 'out' / 'spend_ledger.jsonl').exists() and 'nothing was sent' in capsys.readouterr().out


def test_two_dry_runs_plan_the_same_requests(made_run, tmp_path):
    plans = []
    for name in ('a', 'b'):
        check(made_run, tmp_path / name, '--dry-run')
        plan = json.loads((tmp_path / name / 'verify_plan.json').read_text(encoding='utf-8'))
        plans.append({key: value for key, value in plan.items() if key != 'written'})
    assert plans[0] == plans[1]


# ---------------------------------------------------------------- the run's folder stays as it was

FAILURES = {
    'success': (agreeing, (), None),
    'timeout': (silent, (), 'timeout'),
    'malformed': (broken, (), 'malformed reply'),
    'cap': (agreeing, ('--max-usd', '0.000001'), 'cap'),
    'crash': (crashing, (), 'error ZeroDivisionError'),
}


@pytest.mark.parametrize('case', FAILURES)
def test_the_run_is_left_byte_for_byte_as_it_was(made_run, tmp_path, case):
    answer, more, stopped = FAILURES[case]
    before = fingerprint(made_run)
    code, _, shadow = check(made_run, tmp_path / 'out', *more, answer=answer)
    assert fingerprint(made_run) == before
    assert shadow['stopped'] == stopped and code == (2 if stopped else 0)


@pytest.mark.parametrize('case', ['timeout', 'crash'])
def test_a_request_without_a_reply_keeps_its_whole_hold(made_run, tmp_path, case):
    _, fake, shadow = check(made_run, tmp_path / 'out', answer=FAILURES[case][0])
    assert len(fake.sent) == 1 and len(shadow['not_asked']) == 4 and shadow['items'] == []
    assert shadow['cost_usd'] == 0 and shadow['held_usd'] == pytest.approx(
        ledger_rows(tmp_path / 'out')[1]['usd'], abs=1e-6
    )


def test_a_malformed_reply_counts_as_cannot_tell_and_ends_the_run(made_run, tmp_path):
    _, fake, shadow = check(made_run, tmp_path / 'out', answer=FAILURES['malformed'][0])
    assert (
        len(fake.sent) == 1
        and len(shadow['not_asked']) == 3
        and [row['verdict'] for row in shadow['items']] == [CANNOT_TELL]
    )
    assert shadow['cost_usd'] == pytest.approx(0.001)


@pytest.mark.parametrize(
    'answer, stopped, held',
    [
        (
            {'resp': None, 'code': 404, 'message': 'No endpoints found matching your data policy'},
            'no provider allowed',
            False,
        ),
        ({'resp': None, 'code': 400, 'message': 'bad'}, 'error 400', False),
        ({'resp': None, 'code': 402, 'message': 'Insufficient credits'}, 'error 402', True),
        ({'resp': None, 'code': 429, 'message': 'slow down'}, 'error 429', True),
        ({'resp': None, 'code': 499, 'message': 'closed'}, 'error 499', True),
        ({'resp': None, 'code': 502, 'message': 'bad gateway'}, 'error 502', True),
        ({'resp': None, 'code': 'network', 'message': 'reset'}, 'error network', True),
        ({'resp': {'error': {'message': 'broke'}}}, 'malformed reply', True),
        ({'resp': {'choices': 'x', 'usage': 3}}, 'malformed reply', True),
        ({'resp': ['x']}, 'error without a reply', True),
    ],
)
def test_an_error_ends_the_run_and_nothing_is_sent_again(made_run, tmp_path, answer, stopped, held):
    _, fake, shadow = check(made_run, tmp_path / 'out', answer=Always(answer))
    assert len(fake.sent) == 1 and shadow['stopped'] == stopped and (shadow['held_usd'] > 0) is held
    assert fake.sent[0]['provider']['data_collection'] == 'deny'


@pytest.mark.parametrize(
    'model, taken',
    [
        (SECOND, True),
        (f'{SECOND}-20261001', True),
        (f'{SECOND}-lite', False),
        (f'{SECOND}-20261002', False),
        ('example/another', False),
        (None, False),
    ],
)
def test_only_the_exact_model_is_taken(made_run, tmp_path, model, taken):
    _, fake, shadow = check(made_run, tmp_path / 'out', answer=Named(model))
    assert (shadow['stopped'], shadow['items'][0]['verdict']) == (
        (None, AGREE) if taken else ('another model answered', CANNOT_TELL)
    )


cut_off = {
    'resp': {
        'model': SECOND,
        'choices': [{'finish_reason': 'length', 'message': {'content': '{}'}}],
        'usage': {'cost': 0.001},
    }
}


def test_a_cut_off_reply_is_not_used(made_run, tmp_path):
    _, _, shadow = check(made_run, tmp_path / 'out', answer=Always(cut_off))
    assert shadow['stopped'] == 'malformed reply' and shadow['items'][0]['verdict'] == CANNOT_TELL


def test_the_key_is_nowhere_in_the_output(made_run, tmp_path, capsys):
    check(made_run, tmp_path / 'out')
    said = capsys.readouterr()
    files = [os.path.join(at, name) for at, _, names in os.walk(tmp_path / 'out') for name in names]
    assert (
        files
        and not any(SECRET_KEY.encode() in open(path, 'rb').read() for path in files)
        and SECRET_KEY not in said.out + said.err
    )


# ---------------------------------------------------------------- the money


def test_the_limit_holds_before_each_request(made_run, tmp_path):
    check(made_run, tmp_path / 'plan', '--dry-run')
    plan = json.loads((tmp_path / 'plan' / 'verify_plan.json').read_text(encoding='utf-8'))
    limit = max(row['highest_usd'] for row in plan['requests']) + 0.0015
    _, fake, shadow = check(
        made_run, tmp_path / 'out', '--max-usd', str(limit), answer=Billed({'cost': limit / 2, 'is_byok': False})
    )
    assert shadow['stopped'] == 'cap' and 1 <= len(fake.sent) < 4 and len(shadow['not_asked']) == 4 - len(fake.sent)
    assert shadow['cost_usd'] + shadow['held_usd'] <= limit


def test_the_hold_is_written_before_the_request_is_sent(made_run, tmp_path):
    watching = Watching(tmp_path / 'out')
    check(made_run, tmp_path / 'out', answer=watching)
    assert watching.seen[0] == ['open', 'hold'] and watching.seen[1] == ['open', 'hold', 'settle', 'hold']


@pytest.mark.parametrize(
    'usage, cost',
    [
        ({'cost': 0.02, 'is_byok': False}, 0.02),
        ({'cost': 0.02}, None),
        ({'cost': 0.001}, None),
        ({'cost': 0.001, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 0}}, None),
        ({'cost': 0.02, 'is_byok': False, 'cost_details': {'upstream_inference_cost': 5}}, 0.02),
        ({'cost': 0.001, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 0.03}}, 0.031),
        ({'cost': 0.001, 'is_byok': True}, None),
        ({'cost': 0.001, 'is_byok': True, 'cost_details': {'upstream_inference_cost': None}}, None),
        ({'is_byok': True, 'cost_details': {'upstream_inference_cost': 0.03}}, None),
        ({}, None),
        (None, None),
        ({'cost': None}, None),
        ({'cost': '0.02'}, None),
        ({'cost': -1}, None),
        ({'cost': float('nan')}, None),
        ({'cost': True}, None),
        ({'cost': 0}, None),
        ({'cost': 0, 'is_byok': False}, None),
        ({'cost': 0.02, 'is_byok': 'true'}, None),
        ({'cost': 0.02, 'is_byok': None}, None),
        ({'cost': 0.001, 'cost_details': {'upstream_inference_cost': 0.02}}, None),
        ({'cost': 0, 'is_byok': True, 'cost_details': {'upstream_inference_cost': 0.03}}, 0.03),
    ],
)
def test_only_a_known_charge_replaces_the_hold(usage, cost):
    assert verify_model.charge(usage) == (cost if cost is None else pytest.approx(cost))


def test_an_unknown_provider_charge_keeps_the_hold(made_run, tmp_path):
    _, _, shadow = check(made_run, tmp_path / 'out', answer=Billed({'cost': 0.0001, 'is_byok': True}))
    holds = [row['usd'] for row in ledger_rows(tmp_path / 'out') if row['event'] == 'hold']
    assert len(holds) == 4 and shadow['held_usd'] == pytest.approx(sum(holds), abs=1e-5) and shadow['cost_usd'] == 0


def test_a_second_start_sends_only_what_is_missing_and_nothing_twice(made_run, tmp_path):
    _, _, first = check(made_run, tmp_path / 'out', answer=two_then_silence)
    code, fake, second = check(made_run, tmp_path / 'out')
    assert len(first['items']) == 2 and len(fake.sent) == 1 and len(second['items']) == 3 and second['stopped'] is None
    assert code == 2 and len(second['unresolved']) == 1 and second['unresolved'][0]['items'] == second['not_asked']
    assert second['held_usd'] == first['held_usd'] > 0 and second['cost_usd'] == pytest.approx(0.003)
    code, fake, third = check(made_run, tmp_path / 'out', '--retry-open')
    assert code == 0 and len(fake.sent) == 1 and len(third['items']) == 4 and third['held_usd'] == first['held_usd']


def stop_here(*args: Any, **kwargs: Any) -> None:
    """Stands in for a step of the program at which the process dies."""
    raise KeyboardInterrupt


@pytest.mark.parametrize(
    'dies_in, saved',
    [
        ('transport', 0),  # out, no reply seen: held, and not sent again
        ('reply', 0),  # the reply came and could not be saved: the same
        ('settle', 1),  # saved, not settled: used and settled at the next start
    ],
)
def test_a_crash_at_any_point_pays_nothing_twice(made_run, tmp_path, monkeypatch, dies_in, saved):
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        if dies_in == 'reply':
            patch.setattr(verify_model, 'outcome', stop_here)
        if dies_in == 'settle':
            patch.setattr(verify_model.Ledger, 'settle', stop_here)
        check(made_run, tmp_path / 'out', answer=interrupted if dies_in == 'transport' else agreeing)
    held = ledger_rows(tmp_path / 'out')[1]['usd']
    first = json.loads((tmp_path / 'out' / 'verify_shadow.json').read_text(encoding='utf-8'))
    assert first['stopped'] == 'interrupted' and first['held_usd'] == pytest.approx(held, abs=1e-6)
    _, fake, shadow = check(made_run, tmp_path / 'out')
    assert len(fake.sent) == 3 and len(shadow['items']) == 3 + saved and len(shadow['unresolved']) == 1 - saved
    assert shadow['held_usd'] == pytest.approx(0 if saved else held, abs=1e-6) and shadow['cost_usd'] == pytest.approx(
        0.003 + 0.001 * saved
    )


def test_a_torn_last_line_of_the_ledger_is_dropped_and_the_holds_stay(tmp_path):
    path = str(tmp_path / 'ledger')
    ledger = verify_model.Ledger(path, 1.0, OWNER)
    first = ledger.reserve('x', 0.6)
    ledger.settle(ledger.reserve('y', 0.3), 0.1)
    with open(path, 'a', encoding='utf-8') as f:
        f.write('{"event": "sett')
    again = verify_model.Ledger(path, None, OWNER)
    assert again.spent() + again.held() == pytest.approx(0.7) and again.unresolved() == {'x'}
    with pytest.raises(verify_model.NoRoom):
        again.reserve('z', 0.31)
    again.settle(first, 0.2)
    assert again.spent() == pytest.approx(0.3) and again.reserve('z', 0.31) == 3
    with pytest.raises(VerifierError):
        again.settle(first, 0.2)
    with pytest.raises(VerifierError):
        verify_model.Ledger(path, 1.0, {**OWNER, 'verifier': 'c'})


OWNER = {'pdf_sha256': 'a', 'verifier': 'b', 'manifest_sha256': 'c'}


def test_a_limit_is_kept_over_starts_and_raised_only_by_name(tmp_path):
    path = str(tmp_path / 'ledger')
    assert verify_model.Ledger(path, 0.9, OWNER).limit == 0.9
    assert verify_model.Ledger(path, None, OWNER).limit == 0.9 and verify_model.Ledger(path, 0.5, OWNER).limit == 0.5
    for asked, raise_from in ((1.2, None), (1.2, 0.5), (0.8, 0.9), (None, 0.9)):
        with pytest.raises(VerifierError):
            verify_model.Ledger(path, asked, OWNER, raise_from)
    assert (
        verify_model.Ledger(path, 1.2, OWNER, 0.9).limit == 1.2 and verify_model.Ledger(path, None, OWNER).limit == 1.2
    )
    assert verify_model.Ledger(str(tmp_path / 'new'), None, OWNER).limit == verify_model.DEFAULT_MAX_USD


@pytest.mark.parametrize(
    'line',
    [
        '{"event": "settle", "id": 1, "usd": 0.1}',
        '{"event": "settle", "id": 9, "usd": 0.1}',
        '{"event": "hold", "id": 1, "usd": 0.1}',
        '{"event": "hold", "id": 2, "usd": -1}',
        '{"event": "gift", "id": 2, "usd": 1}',
        '[1]',
        'x',
    ],
)
def test_a_ledger_that_does_not_add_up_is_refused(tmp_path, line):
    path = str(tmp_path / 'ledger')
    ledger = verify_model.Ledger(path, 1.0, OWNER)
    ledger.settle(ledger.reserve('x', 0.6), 0.1)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(line + '\n')
    with pytest.raises(VerifierError):
        verify_model.Ledger(path, None, OWNER)


@pytest.mark.parametrize('lost', ['spend_ledger.jsonl', 'settled lines'])
def test_replies_without_their_ledger_are_refused(made_run, tmp_path, lost):
    check(made_run, tmp_path / 'out')
    path = tmp_path / 'out' / 'spend_ledger.jsonl'
    if lost == 'spend_ledger.jsonl':
        path.unlink()
    else:
        path.write_text(path.read_text(encoding='utf-8').split('\n')[0] + '\n', encoding='utf-8')
    code, fake, _ = check(made_run, tmp_path / 'out')
    assert code == 1 and fake.sent == []


@pytest.mark.parametrize('kept', [0, 3])
def test_a_paid_reply_that_is_gone_is_not_bought_again(made_run, tmp_path, kept):
    check(made_run, tmp_path / 'out')
    path = tmp_path / 'out' / 'replies.jsonl'
    lines = path.read_text(encoding='utf-8').splitlines(keepends=True)
    if kept:
        path.write_text(''.join(lines[:kept]), encoding='utf-8')
    else:
        path.unlink()
    code, fake, _ = check(made_run, tmp_path / 'out')
    assert len(lines) == 4 and code == 1 and fake.sent == []


# ---------------------------------------------------------------- one limit for several folders


def try_holds(path: str, name: str, count: int) -> int:
    """How many of `count` holds of 10 cents one process gets."""
    campaign, got = verify_model.Campaign(path, None, None), 0
    for n in range(count):
        try:
            campaign.reserve(f'{name}:{n}', 'x', 0.1)
            got += 1
        except verify_model.NoRoom:
            pass  # the limit is reached: this hold is not counted
    return got


def test_processes_side_by_side_never_pass_the_campaign_limit(tmp_path):
    path = str(tmp_path / 'campaign')
    verify_model.Campaign(path, 1.05, None)
    with concurrent.futures.ProcessPoolExecutor(4, mp_context=multiprocessing.get_context('spawn')) as pool:
        got = list(pool.map(try_holds, [path] * 4, 'abcd', [6] * 4))
    assert sum(got) == 10 and verify_model.Campaign(path, None, None).committed() == pytest.approx(1.0)


def test_a_hold_waits_until_no_other_process_uses_the_campaign_ledger(tmp_path):
    path = str(tmp_path / 'campaign')
    campaign = verify_model.Campaign(path, 1.0, None)
    with concurrent.futures.ProcessPoolExecutor(1, mp_context=multiprocessing.get_context('spawn')) as pool:
        assert pool.submit(try_holds, path, 'a', 1).result() == 1  # the process is up
        with campaign.locked():
            waiting = pool.submit(try_holds, path, 'b', 1)
            assert not concurrent.futures.wait([waiting], timeout=0.5).done
        assert waiting.result() == 1


def test_folders_share_the_campaign_limit(made_run, tmp_path):
    check(made_run, tmp_path / 'free', '--dry-run')
    dearest = max(
        row['highest_usd']
        for row in json.loads((tmp_path / 'free' / 'verify_plan.json').read_text(encoding='utf-8'))['requests']
    )
    campaign, limit = tmp_path / 'campaign.jsonl', round(dearest + 0.01, 6)
    more = ('--campaign-ledger', str(campaign), '--campaign-max-usd', str(limit))
    _, _, first = check(made_run, tmp_path / 'a', *more)
    assert first['stopped'] is None and first['campaign_cap_usd'] == limit
    _, fake, second = check(made_run, tmp_path / 'b', *more, answer=Billed({'cost': 0.004, 'is_byok': False}))
    assert second['stopped'] == 'campaign cap' and 0 < len(fake.sent) < 4
    assert verify_model.Campaign(str(campaign), None, None).committed() == pytest.approx(
        first['cost_usd'] + second['cost_usd']
    )


def test_a_campaign_is_never_left_or_raised(made_run, tmp_path):
    more = ('--campaign-ledger', str(tmp_path / 'campaign'), '--campaign-max-usd', '1')
    assert check(made_run, tmp_path / 'out', *more)[0] == 0
    other = ('--campaign-ledger', str(tmp_path / 'other'), '--campaign-max-usd', '1')
    for wrong in ((), other, (*more[:3], '2')):
        code, fake, _ = check(made_run, tmp_path / 'out', *wrong)
        assert code == 1 and fake.sent == [], wrong
    assert check(made_run, tmp_path / 'out', *more[:2])[0] == 0
    (tmp_path / 'campaign').unlink()
    assert check(made_run, tmp_path / 'out', *more)[0] == 1 and not (tmp_path / 'campaign').exists()


@pytest.mark.parametrize('limit', [(), ('--campaign-max-usd', '1')])
@pytest.mark.parametrize('content', ['{"kept": true}', '{"kept": true}\n', '{"event": "open", "owner": {}}\n', 'notes'])
def test_a_file_that_is_no_campaign_ledger_stays_as_it_is(made_run, tmp_path, content, limit):
    other = tmp_path / 'record.json'
    other.write_text(content, encoding='utf-8')
    code, fake, _ = check(made_run, tmp_path / 'out', '--campaign-ledger', str(other), *limit)
    assert code == 1 and fake.sent == [] and other.read_text(encoding='utf-8') == content


@pytest.mark.parametrize('dies_in', ['hold', 'settle'])
def test_a_crash_between_the_two_ledgers_is_put_right(tmp_path, monkeypatch, dies_in):
    path, shared = str(tmp_path / 'ledger'), str(tmp_path / 'campaign')
    ledger = verify_model.Ledger(path, 1.0, OWNER, None, verify_model.Campaign(shared, 1.0, None))
    mark = None if dies_in == 'hold' else ledger.reserve('x', 0.5)
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        if dies_in == 'hold':
            patch.setattr(verify_model, 'append_own', stop_here)
            ledger.reserve('x', 0.5)
        patch.setattr(verify_model.Campaign, 'settle', stop_here)
        ledger.settle(mark, 0.2)
    campaign = verify_model.Campaign(shared, None, ledger.campaign.identity)
    assert campaign.committed() == pytest.approx(0.5)
    again = verify_model.Ledger(path, None, OWNER, None, campaign)
    assert (
        campaign.committed()
        == pytest.approx(again.spent() + again.held())
        == pytest.approx(0.5 if dies_in == 'hold' else 0.2)
    )
    assert again.unresolved() == ({'x'} if dies_in == 'hold' else set())  # nobody can prove that it was not sent
    again.settle(again.reserve('y', 0.5), 0.1)
    assert campaign.committed() == pytest.approx(again.spent() + again.held())


def campaign_of_two(folder: Any) -> tuple[Any, list[Any]]:
    """A campaign of $1 and two folders that are open in it."""
    shared = folder / 'campaign'
    verify_model.Campaign(str(shared), 1.0, None)
    return shared, [
        verify_model.Ledger(str(folder / name), 1.0, OWNER, None, verify_model.Campaign(str(shared), None, None))
        for name in 'ab'
    ]


@pytest.mark.parametrize(
    'instead', [None, 'another campaign', b'', b'{"kept": true}', b'{"event": "open", "campaign": "x"']
)
def test_a_campaign_ledger_that_is_moved_while_folders_are_open_stops_them(tmp_path, instead):
    shared, (one, two) = campaign_of_two(tmp_path)
    one.reserve('x', 0.8)
    shared.rename(tmp_path / 'moved')
    if instead == 'another campaign':
        verify_model.Campaign(str(shared), 1.0, None)
    elif instead is not None:
        shared.write_bytes(instead)
    before = shared.read_bytes() if shared.exists() else None
    with pytest.raises(VerifierError):
        two.reserve('y', 0.8)
    with pytest.raises(VerifierError):
        one.settle(1, 0.1)
    assert (shared.read_bytes() if shared.exists() else None) == before and two.held() == 0
    (tmp_path / 'moved').replace(shared)
    with pytest.raises(verify_model.NoRoom):
        two.reserve('y', 0.8)


def test_an_older_copy_of_a_folder_frees_no_hold_and_sends_nothing_again(tmp_path):
    shared, (one, two) = campaign_of_two(tmp_path)
    older = (tmp_path / 'a').read_bytes()
    one.reserve('x', 0.8)
    (tmp_path / 'a').write_bytes(older)
    campaign = verify_model.Campaign(str(shared), None, one.campaign.identity)
    again = verify_model.Ledger(str(tmp_path / 'a'), None, OWNER, None, campaign)
    assert campaign.committed() == again.held() == 0.8 and again.unresolved() == {'x'}
    with pytest.raises(verify_model.NoRoom):
        two.reserve('y', 0.8)
    again.settle(1, 0.3)
    (tmp_path / 'a').write_bytes(older)
    with pytest.raises(VerifierError):
        verify_model.Ledger(str(tmp_path / 'a'), None, OWNER, None, campaign)
    assert campaign.committed() == 0.3


def test_only_a_first_start_with_a_limit_makes_a_campaign_ledger(tmp_path):
    path = tmp_path / 'campaign'
    for asked, known in ((None, None), (None, 'x'), (1.0, 'x')):
        with pytest.raises(VerifierError):
            verify_model.Campaign(str(path), asked, known)
        assert not path.exists()
    first = verify_model.Campaign(str(path), 1.0, None)
    assert verify_model.Campaign(str(path), 1.0, None).identity == first.identity


# ---------------------------------------------------------------- what is frozen


def test_a_change_in_the_questions_or_settings_is_refused(made_run, tmp_path, monkeypatch, capsys):
    assert check(made_run, tmp_path / 'out')[0] == 0
    code, fake, _ = check(made_run, tmp_path / 'out', '--categories', 'alt_text')
    assert code == 1 and fake.sent == [] and 'categories' in capsys.readouterr().err
    monkeypatch.setattr(verify_model, 'MAX_TOKENS', 5000)
    code, fake, _ = check(made_run, tmp_path / 'out')
    assert code == 1 and fake.sent == [] and 'requests' in capsys.readouterr().err


def test_a_folder_whose_questions_were_sent_with_a_temperature_is_refused(made_run, tmp_path, monkeypatch, capsys):
    """Its answers are to other requests: it stays as it is, and nothing is sent."""
    usual = verify_model.settings_of
    with monkeypatch.context() as patch:
        patch.setattr(verify_model, 'settings_of', lambda model, entry: {**usual(model, entry), 'temperature': 0})
        code, fake, _ = check(made_run, tmp_path / 'out')
    assert code == 0 and len(fake.sent) == 4 and all(body['temperature'] == 0 for body in fake.sent)
    before = fingerprint(str(tmp_path / 'out'))
    capsys.readouterr()
    code, fake, _ = check(made_run, tmp_path / 'out')
    assert code == 1 and fake.sent == [] and '(changed: settings, requests)' in capsys.readouterr().err
    assert fingerprint(str(tmp_path / 'out')) == before


def test_a_new_price_is_no_change(made_run, tmp_path):
    check(made_run, tmp_path / 'out')
    dearer = [{**CATALOG[0], 'pricing': {'prompt': '0.000002', 'completion': '0.000008'}}]
    code, fake, _ = check(made_run, tmp_path / 'out', catalog=dearer)
    assert code == 0 and fake.sent == []


def test_a_changed_picture_is_refused(made_run, tmp_path):
    check(made_run, tmp_path / 'out')
    crop = next((tmp_path / 'out' / 'crops').iterdir())
    crop.write_bytes(crop.read_bytes() + b'x')
    assert check(made_run, tmp_path / 'out')[0] == 1


def test_the_manifest_names_the_sources_and_every_question(made_run, tmp_path):
    check(made_run, tmp_path / 'out', '--max-usd', '0.000001')
    frozen = json.loads((tmp_path / 'out' / 'manifest.json').read_text(encoding='utf-8'))['identity']
    assert (
        len(frozen['targets']) == 4
        and len(frozen['requests']) == 4
        and frozen['first_prompts']['work_order'] == ['workorder_v1.md', 'aa']
    )
    assert frozen['settings']['provider'] == {
        'data_collection': 'deny',
        'allow_fallbacks': False,
        'require_parameters': True,
    }
    ocr = next(target for target in frozen['targets'] if target['id'].startswith(OCR))
    assert {'n', 'page', 'box_pt', 'sha256', 'sheet_sha256'} <= set(ocr['crops'][0])


# ---------------------------------------------------------------- the ceiling


def test_the_highest_cost_counts_every_byte_and_the_whole_answer():
    entry = verify_model.model_entry(SECOND, CATALOG, True)
    body = {
        'model': SECOND,
        'max_tokens': 1000,
        'messages': [
            {'role': 'system', 'content': 'ā' * 50},
            {
                'role': 'user',
                'content': [{'type': 'text', 'text': 'x' * 99}, {'type': 'image_url', 'image_url': {'url': 'data:'}}],
            },
        ],
    }
    tokens, pictures = verify_model.most_input(body)
    assert tokens > 100 + 99 + verify_model.CHAT_TOKENS and pictures == 1
    listed = (tokens * 1e-6 + 2241e-6 + 1000 * 4e-6) * 1.1 * 1.06
    assert verify_model.highest_cost(body, entry) == pytest.approx(2 * listed)
    assert verify_model.highest_cost({**body, 'model': 'google/gemini-4-hydrogen'}, entry) == pytest.approx(
        listed, rel=0.01
    )  # its longer name is counted too


def test_the_hold_covers_flash_at_twice_the_listed_price(made_run, tmp_path, monkeypatch):
    assert verify_model.own_account_rate(SECOND) == 2 and verify_model.own_account_rate('google/gemini-4-neon') == 1
    _, fake, _ = check(made_run, tmp_path / 'out')
    held = [row['usd'] for row in ledger_rows(tmp_path / 'out') if row['event'] == 'hold']
    entry = verify_model.model_entry(SECOND, CATALOG, True)
    monkeypatch.setattr(verify_model, 'OWN_ACCOUNT_RATE', {})
    assert held == [pytest.approx(2 * verify_model.highest_cost(body, entry)) for body in fake.sent] and len(held) == 4
    assert {body['provider']['max_price']['prompt'] for body in fake.sent} == {
        1.1
    }  # what OpenRouter is told to refuse stays at the listed price


def test_the_answer_with_its_places_must_fit_the_model(made_run, tmp_path):
    tight = [{**CATALOG[0], 'top_provider': {'max_completion_tokens': verify_model.MAX_TOKENS + 10}}]
    code, fake, _ = check(made_run, tmp_path / 'out', catalog=tight)
    assert code == 1 and fake.sent == []


def test_a_request_is_looked_at_once_more_before_it_is_sent():
    entry = verify_model.model_entry(SECOND, CATALOG, True)
    body = {
        'model': SECOND,
        'max_tokens': 1000,
        'messages': [{'role': 'system', 'content': 'x'}, {'role': 'user', 'content': []}],
    }
    usd = verify_model.highest_cost(body, entry)
    verify_model.check_request(body, entry, usd)
    for changed in (
        {'max_tokens': 1001},
        {'max_tokens': 70000},
        {'messages': [{'role': 'system', 'content': 'x' * 2_000_000}, body['messages'][1]]},
    ):
        with pytest.raises(VerifierError):
            verify_model.check_request({**body, **changed}, entry, usd)


def test_a_model_without_a_known_picture_size_gets_no_picture():
    with pytest.raises(VerifierError):
        verify_model.model_entry('example/model-1', CATALOG, True)
    assert verify_model.model_entry('example/model-1', CATALOG, False)['price']['picture'] < 1e-5


@pytest.mark.parametrize(
    'change',
    [
        {'pricing': {'prompt': '-1', 'completion': '-1'}},
        {'pricing': {}},
        {'pricing': {'prompt': '0', 'completion': '0'}},
        {'architecture': {'input_modalities': ['text']}},
        {'top_provider': {}},
        {'context_length': None},
        {'supported_parameters': ['temperature']},
    ],
)
def test_a_model_without_a_price_or_pictures_or_a_known_length_is_refused(change):
    with pytest.raises(VerifierError):
        verify_model.model_entry(SECOND, [{**CATALOG[0], **change}], True)


def unreachable() -> None:
    """Stands in for a catalog that can't be read."""
    raise OSError('offline')


def test_without_prices_only_a_dry_run_goes_on(made_run, tmp_path, monkeypatch):
    monkeypatch.setattr(verify_model, 'fetch_catalog', unreachable)
    args = ['--run', made_run, '--verify-model', SECOND, '--out', str(tmp_path / 'out')]
    fake = Fake()
    assert verify_model.main(args, transport=fake) == 1 and fake.sent == []
    assert verify_model.main([*args, '--dry-run'], transport=fake) == 0
    assert 'assumed' in json.loads((tmp_path / 'out' / 'verify_plan.json').read_text(encoding='utf-8'))['price_source']


# ---------------------------------------------------------------- what is refused


@pytest.mark.parametrize(
    'model',
    [
        'google/gemini-latest',
        '~google/gemini-3.8-flash',
        'google/gemini-3.8-flash:free',
        'openrouter/auto',
        'gemini',
        '',
    ],
)
def test_an_id_that_names_no_fixed_model_is_refused(model):
    with pytest.raises(VerifierError):
        verifier.check_model(model)


def test_an_unsafe_output_folder_is_refused(made_run, tmp_path):
    inside, foreign, link = os.path.join(made_run, 'shadow'), tmp_path / 'foreign', tmp_path / 'link'
    foreign.mkdir()
    (foreign / 'notes.txt').write_text('mine', encoding='utf-8')
    link.symlink_to(made_run)
    before = fingerprint(made_run)
    for out in (
        inside,
        made_run,
        os.path.dirname(made_run),
        str(foreign),
        str(link / 'shadow'),
        os.path.join(PIPELINE, 'shadow'),
    ):
        code, fake, _ = check(made_run, out)
        assert code == 1 and fake.sent == [], out
    assert fingerprint(made_run) == before and not os.path.exists(os.path.join(PIPELINE, 'shadow'))


# ---------------------------------------------------------------- files that lead somewhere else

OWN_FILES = [
    '.verify.lock',
    'spend_ledger.jsonl',
    'replies.jsonl',
    'manifest.json',
    'verify_shadow.json',
    'verify_shadow_summary.md',
    'manifest.json.tmp',
    'verify_shadow.json.tmp',
]


def linked(kind: str, place: Any, folder: Any) -> Any:
    """A file outside, and a link of this kind to it at `place`."""
    target = folder / 'record.json'
    target.write_text('{"kept": true}', encoding='utf-8')
    place.parent.mkdir(parents=True, exist_ok=True)
    if kind == 'symlink':
        place.symlink_to(target)
    else:
        os.link(target, place)
    return target


@pytest.mark.parametrize('kind', ['symlink', 'hardlink'])
def test_a_linked_lock_is_refused_without_cutting_its_target_short(tmp_path, kind):
    target = linked(kind, tmp_path / 'out' / '.verify.lock', tmp_path)
    with pytest.raises(VerifierError), verify_model.only_one(str(tmp_path / 'out')):
        pytest.fail('the folder was locked through a link')
    assert target.read_text(encoding='utf-8') == '{"kept": true}'


@pytest.mark.parametrize('seen_early', [True, False])
@pytest.mark.parametrize('kind', ['symlink', 'hardlink'])
@pytest.mark.parametrize('name', OWN_FILES)
def test_no_link_is_followed(made_run, tmp_path, monkeypatch, name, kind, seen_early):
    target = linked(kind, tmp_path / 'out' / name, tmp_path)
    if not seen_early:  # as if the link was put there after the folder was looked at
        monkeypatch.setattr(verify_model, 'check_entries', len)
    code, fake, _ = check(made_run, tmp_path / 'out', *(('--dry-run',) if name == '.verify.lock' else ()))
    assert code == 1 and target.read_text(encoding='utf-8') == '{"kept": true}'
    assert fake.sent == [] or not seen_early


@pytest.mark.parametrize('kind', ['symlink', 'hardlink'])
def test_a_linked_picture_or_campaign_ledger_is_refused(made_run, tmp_path, kind):
    target = linked(kind, tmp_path / 'out' / 'crops' / f'{"a" * 64}.png', tmp_path)
    assert check(made_run, tmp_path / 'out')[0] == 1
    linked(kind, tmp_path / 'shared' / 'campaign', tmp_path)
    code, fake, _ = check(
        made_run,
        tmp_path / 'other',
        '--campaign-ledger',
        str(tmp_path / 'shared' / 'campaign'),
        '--campaign-max-usd',
        '1',
    )
    assert code == 1 and fake.sent == [] and target.read_text(encoding='utf-8') == '{"kept": true}'


def test_a_linked_crops_folder_is_refused(made_run, tmp_path):
    (tmp_path / 'out').mkdir()
    (tmp_path / 'elsewhere').mkdir()
    (tmp_path / 'out' / 'crops').symlink_to(tmp_path / 'elsewhere')
    code, fake, _ = check(made_run, tmp_path / 'out')
    assert code == 1 and fake.sent == [] and os.listdir(tmp_path / 'elsewhere') == []


def test_finders_file_is_left_alone_and_half_written_copies_go(made_run, tmp_path):
    crops = tmp_path / 'out' / 'crops'
    crops.mkdir(parents=True)
    stale = [tmp_path / 'out' / 'manifest.json.tmp', crops / f'{"a" * 64}.png.tmp']
    for path in (*stale, tmp_path / 'out' / '.DS_Store', crops / '.DS_Store'):
        path.write_bytes(b'half')
    assert check(made_run, tmp_path / 'out')[0] == 0 and not any(path.exists() for path in stale)
    assert (tmp_path / 'out' / '.DS_Store').read_bytes() == (crops / '.DS_Store').read_bytes() == b'half'


def test_two_checks_never_share_a_folder(made_run, tmp_path):
    (tmp_path / 'out').mkdir()
    with verify_model.only_one(str(tmp_path / 'out')):
        code, fake, _ = check(made_run, tmp_path / 'out')
    assert code == 1 and fake.sent == []


# ---------------------------------------------------------------- other refusals


@pytest.mark.parametrize('name', ['FROM', 'REPLY'])
def test_a_free_replay_never_asks(made_run, tmp_path, monkeypatch, name):
    monkeypatch.setenv(name, 'x')
    code, fake, _ = check(made_run, tmp_path / 'out')
    assert code == 1 and fake.sent == []


@pytest.mark.parametrize(
    'more',
    [
        ('--max-usd', 'nan'),
        ('--max-usd', 'inf'),
        ('--max-usd', '0'),
        ('--raise-from', '-1'),
        ('--campaign-max-usd', '1'),
        ('--categories', 'links'),
        ('--catalog', 'x'),
    ],
)
def test_a_wrong_option_is_refused(made_run, tmp_path, more):
    with pytest.raises(SystemExit):
        check(made_run, tmp_path / 'out', *more)


def test_another_pdf_is_refused(made_run, tmp_path):
    other = tmp_path / 'other.pdf'
    other.write_bytes(b'%PDF-1.7 another')
    code, fake, _ = check(made_run, tmp_path / 'out', '--pdf', str(other))
    assert code == 1 and fake.sent == []


def imported(source: str) -> set[str]:
    """Every part of every module and name that a script imports: {'lib', 'verifier', 'check'} for `from lib.verifier import check`."""
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names += [alias.name for alias in node.names]
        if isinstance(node, ast.ImportFrom):
            names.append(node.module or '')
    return {part for name in names for part in name.split('.')}


def test_no_ordinary_step_starts_the_check():
    names = [
        'run_api.sh',
        'batch_api.sh',
        'decide.py',
        'apply.py',
        'audit.py',
        'verify.py',
        'report.py',
        'intake.py',
        'app.py',
        'tools/regression.py',
    ]
    paths = [os.path.join(PIPELINE, name) for name in names]
    for folder in ('webapp', 'review', 'lib'):
        paths += [
            os.path.join(at, name)
            for at, _, files in os.walk(os.path.join(PIPELINE, folder))
            for name in files
            if name.endswith('.py')
        ]
    paths.remove(os.path.join(PIPELINE, 'lib', 'verifier.py'))
    for path in paths:
        with open(path, encoding='utf-8') as f:
            source = f.read()
        assert not re.search(r'verify_model|lib[./]verifier|import .*\bverifier\b', source), path
        assert not path.endswith('.py') or 'verifier' not in imported(source), path


# ---------------------------------------------------------------- the two models


@pytest.mark.parametrize(
    'model, maker',
    [
        ('anthropic/claude-sonnet-5.5', 'anthropic'),
        ('~anthropic/claude-opus-latest', 'anthropic'),
        ('claude-opus-5-6', 'anthropic'),
        ('amazon/claude-sonnet-5', 'anthropic'),
        ('google/gemini-helium', 'google'),
        ('google/gemma-4', 'google'),
        ('example/model-1', 'example'),
        ('unnamed', None),
        ('', None),
        (None, None),
    ],
)
def test_family(model, maker):
    assert verifier.family(model) == maker


def skipped_for(*origins: str, pages: dict[int, str | None] | None = None) -> str | None:
    """Why an item with these origins isn't sent to a Google model."""
    item = verifier.new_item(OCR, '1', [1], [], {}, {}, list(origins))
    return verifier.with_origin([item], 'google/gemini-4-neon', pages)[0]['skipped']


def test_a_model_never_checks_its_own_family_or_an_unknown_one():
    assert (
        skipped_for('anthropic/claude-sonnet-5.6') is None and skipped_for(FIRST, 'anthropic/claude-opus-5.6') is None
    )
    assert (
        skipped_for('google/gemini-3.8-flash') == skipped_for(FIRST, 'google/gemini-3.8-flash') == verifier.SAME_FAMILY
    )
    assert skipped_for() == skipped_for('unnamed') == skipped_for(FIRST, 'unknown') == verifier.UNKNOWN_ORIGIN
    assert skipped_for(FIRST, 'openai/gpt-6') == verifier.MIXED_ORIGIN


def test_the_model_that_read_a_page_is_a_source_too():
    assert skipped_for(FIRST, pages={1: 'google/gemini-3.8-flash'}) == verifier.SAME_FAMILY
    assert (
        skipped_for(FIRST, pages={1: None}) == verifier.UNKNOWN_ORIGIN and skipped_for(FIRST, pages={2: None}) is None
    )
    record = {'page_reads': {'model': 'a/b', 'pages': [{'page': 3}, {'page': 4, 'model': 'c/d'}]}}
    assert verify_model.page_models(record, {'page_readings': [{'page': 3}, {'page': 9}]}) == {
        3: 'a/b',
        4: 'c/d',
        9: None,
    }
    assert verify_model.whole_pages({'ocr_corrections': [{'page': 7}], 'page_readings': [{'page': 8}]}, {3: 'a/b'}) == {
        3,
        7,
        8,
    }


def test_a_known_page_reader_is_no_proof_of_who_decided():
    item = verifier.new_item(HEADING, '1 0', [1], [], {}, {}, [])
    assert verifier.with_origin([item], SECOND, {1: FIRST})[0]['skipped'] == verifier.UNKNOWN_ORIGIN
    assert verifier.with_origin([item], SECOND, {1: SECOND})[0]['skipped'] == verifier.SAME_FAMILY


@pytest.mark.parametrize(
    'models, reader, skipped',
    [
        ({'haw': {'model': FIRST}, 'cjk': {'model': SECOND}}, SECOND, verifier.SAME_FAMILY),
        ({'haw': {'model': FIRST}, 'cjk': {'model': FIRST, 'earlier_models': [SECOND]}}, None, verifier.UNKNOWN_ORIGIN),
        ({'haw': {'model': FIRST}, 'cjk': {}}, None, verifier.UNKNOWN_ORIGIN),
        ({'haw': {'model': FIRST}}, None, verifier.UNKNOWN_ORIGIN),
        (None, None, verifier.UNKNOWN_ORIGIN),
        ({'haw': {'model': SECOND}, 'cjk': {'model': FIRST}}, FIRST, None),
    ],
)
def test_a_page_without_a_model_gets_only_its_own_kinds(models, reader, skipped):
    record = {'page_reads': {'model': FIRST, 'models': models, 'pages': [{'page': 1, 'kind': 'cjk'}]}}
    readers = verify_model.page_models(record, {})
    assert readers == {1: reader} and skipped_for(FIRST, pages=readers) == skipped


def test_each_language_answer_has_the_model_of_its_own_request():
    run = {
        'model': FIRST,
        'earlier_models': ['example/model-1'],
        'decisions': {'a': {}, 'b': {}, 'c': {}, 'd': {}},
        'requests': [
            {'model': SECOND, 'id_keys': {'1': 'a', '2': 'c'}},
            {'id_keys': {'3': 'b'}},
            {'error': 'cut off', 'model': 'x/y', 'id_keys': {'4': 'b'}},
        ],
        'older_answers': {'c': {'used': True, 'model': 'openai/gpt-6'}, 'a': {'model': 'x/y'}},
    }
    assert verify_model.form_models(run) == {
        'a': [SECOND],
        'b': [FIRST],
        'c': ['openai/gpt-6'],
        'd': sorted([FIRST, 'example/model-1']),
    }
    assert verify_model.form_models({}) == {} and verify_model.form_models({'model': None, 'decisions': {'a': {}}}) == {
        'a': []
    }


def test_what_the_pipeline_refused():
    applied = {
        'rejected': [{'op': 'alt 982 0', 'why': 'x 11 0'}, {'op': '/S 370 0'}, {'op': 'page_figures PDF 12'}],
        'alt_refused_copied_text': [{'obj': '5 0'}],
    }
    assert (
        verify_model.refused_targets(applied) == {'982 0', '370 0', '12', '5 0'}
        and verify_model.refused_targets({}) == set()
    )


def test_items_of_the_same_family_are_listed_and_not_sent(made_run, tmp_path):
    fake = Fake()
    same = [
        '--run',
        made_run,
        '--verify-model',
        'anthropic/claude-opus-5.6',
        '--categories',
        HAN,
        '--out',
        str(tmp_path / 'out'),
    ]
    code = verify_model.main(same, transport=fake, catalog=CATALOG)
    shadow = json.loads((tmp_path / 'out' / 'verify_shadow.json').read_text(encoding='utf-8'))
    assert (
        code == 0
        and fake.sent == []
        and {row['verdict'] for row in shadow['items']} == {verifier.SAME_FAMILY}
        and shadow['asked'] == 0
    )


def test_the_model_behind_a_saved_reply_is_the_one_that_counts():
    record = {'run': {'model': 'replayed/other', 'response_from': 'saved.json', 'original_call': {'model': FIRST}}}
    assert verify_model.order_models(record) == [FIRST]
    assert (
        verify_model.order_models({'run': {'model': FIRST, 'no_model': True}}) == []
        and verify_model.order_models({}) == []
    )


@pytest.mark.parametrize('model', ['google/gemini-3.8-flash', 'google/gemini-2.5-pro', 'openai/gpt-4.1'])
def test_no_temperature_goes_to_a_model_that_takes_one(model):
    entry = {'parameters': CATALOG[0]['supported_parameters']}
    assert 'temperature' in entry['parameters']
    assert set(verify_model.settings_of(model, entry)) == {
        'model',
        'usage',
        'provider',
        'reasoning',
        'response_format',
    }


# ---------------------------------------------------------------- which decisions are picked


@pytest.mark.parametrize(
    'ocr, reads, count, reasons',
    [
        ('pafina', 'pāfina', 1, ['adds_mark']),
        ('samsara', 'saṃsara', 1, ['adds_mark']),
        ('samsara', 'sam\u0323sara', 1, ['adds_mark']),
        ('kalo', 'kaʻlo', 1, ['adds_okina']),
        ('1896', '1890', 1, ['changes_digits']),
        ('l896', '1896', 1, ['changes_digits']),
        ('wclls', 'wells', 9, []),
        ('wclls', 'wells', 10, ['many_places']),
        ('pāfina', 'pafina', 1, []),
        ('wells', 'wells.', 1, []),
    ],
)
def test_ocr_reasons(ocr, reads, count, reasons):
    assert verifier.ocr_reasons(ocr, reads, count) == reasons


def a_book(**more: Any) -> dict[str, Any]:
    """A run's data as the selector gets it."""
    order = {'ocr_words': [], **more.pop('order', {})}
    return {
        'order': order,
        'final': None,
        'digest': {'source': {'pages': 5}, **more.pop('digest', {})},
        'lines': None,
        'looks': {},
        'contents': {},
        'order_models': [FIRST],
        'form_models': {'cjk|中文': [FIRST]},
        'local_forms': set(),
        **more,
    }


def test_ocr_readings_that_stay_with_a_person():
    words = [{'id': n, 'text': 'pafina', 'count': 2, 'pages': [n]} for n in range(1, 6)]
    said = [
        {'id': 1, 'reads': 'pāfina'},
        {'id': 2, 'reads': 'pā fina'},
        {'id': 3, 'reads': 'pafine'},
        {'id': 4, 'reads': 'pafina'},
        {'id': 5, 'reads': 'pāfina'},
        {'id': 9, 'reads': 'pāfina'},
    ]
    book = a_book(order={'ocr_words': said}, digest={'ocr_words': words})
    book['final'] = {'ocr_words': [row if row['id'] != 5 else {'id': 5, 'reads': 'pafina'} for row in said]}
    before = copy.deepcopy(book)
    out = verifier.select(book, (OCR,))
    assert [item['target'] for item in out['items']] == ['1'] and out['items'][0]['ask'] == {}
    assert [(row['target'], row['why'][:8]) for row in out['excluded']] == [
        ('2', 'the read'),
        ('5', 'a person'),
        ('9', 'the word'),
    ]
    assert [row['count'] for row in out['not_covered']] == [1] and book == before


def place_book(second: dict[str, Any], **order: Any) -> dict[str, Any]:
    """A form with two places that the first model read one by one. The first is read as the form is; second: what the other place has instead."""
    place = {'of': 1, 'text': 'pafina', 'reads': 'pāfina', 'page': 1, 'nth': 1, 'at': [10, 20]}
    readings = {
        'ocr_words': [{'id': 1, 'text': 'pafina', 'reads': 'pāfina', 'count': 2}],
        'ocr_places': [{**place, 'id': 7}, {**place, 'id': 8, 'page': 2, **second}],
        **order,
    }
    return a_book(order=readings, digest={'ocr_words': [{'id': 1, 'text': 'pafina', 'count': 2, 'pages': [1, 2]}]})


@pytest.mark.parametrize(
    'second, alone',
    [
        ({'reads': 'pafina'}, 0),
        ({'reads': 'pafinā'}, 1),
        ({'reads': 'pafina', 'unread': 'its word sheet was not sent'}, 0),
        ({'of': 2, 'text': "pafina's", 'reads': "pafinā's"}, 1),
    ],
)
def test_a_form_with_a_place_read_otherwise_stays_with_a_person(second, alone):
    out = verifier.select(place_book(second), (OCR,))
    assert out['items'] == [] and [row['why'] for row in out['excluded']] == [
        'one of its places has a reading of its own, or kept its OCR text'
    ]
    assert [row['count'] for row in out['not_covered']] == [alone] * bool(alone)


def test_a_form_whose_places_all_read_alike_is_asked_about():
    out = verifier.select(place_book({}), (OCR,))
    assert [item['target'] for item in out['items']] == ['1'] and out['excluded'] == [] and out['not_covered'] == []


def test_readings_of_places_without_one_for_their_form_are_counted():
    out = verifier.select(place_book({}, ocr_words=[]), (OCR,))
    assert out['items'] == [] and [(row['why'], row['count']) for row in out['not_covered']] == [
        ('changed readings of single places', 2)
    ]


def test_a_place_that_a_person_changed_leaves_its_form_out():
    book = place_book({})
    book['final'] = {
        **book['order'],
        'ocr_places': [book['order']['ocr_places'][0], {**book['order']['ocr_places'][1], 'reads': 'pafina'}],
    }
    out = verifier.select(book, (OCR,))
    assert out['items'] == [] and [row['why'] for row in out['excluded']] == ['a person changed or rejected it']


BIG, SMALL = ('Serif-Bold', True, False, False, 16.0), ('Serif', False, False, False, 11.0)


def heading_book(
    levels: list[Any], looks: list[Any], texts: dict[int, str] | None = None, **more: Any
) -> dict[str, Any]:
    """Headings on one page each; levels as the first model left them."""
    lines = [
        {'obj': f'{n} 0', 'style': 'x', 'page': n, 'text': (texts or {}).get(n, f'Old Well Number {n}'), 'level': level}
        for n, level in enumerate(levels, 1)
    ]
    return a_book(lines={'lines': lines}, looks={f'{n} 0': look for n, look in enumerate(looks, 1)}, **more)


def joined_book() -> dict[str, Any]:
    """A chapter whose number and title the result has as one heading, and a section after it."""
    texts = {2: 'Chapter 1', 3: 'Deep Wells', 4: 'Short Ones'}
    applied = [
        {'obj': '1 0', 'level': 1, 'text': 'Old Well Number 1'},
        {'obj': '2 0', 'level': 2, 'text': 'Chapter 1 Deep Wells'},
        {'obj': '4 0', 'level': 3, 'text': 'Short …'},
    ]
    order = {'merges': [{'objs': ['2 0', '3 0']}], 'retype': [{'obj': '2 0', 'type': 'H2'}]}
    book = heading_book(['H1', None, 'H2', 'H3'], [None] * 4, texts, order=order, applied=applied)
    for row in book['lines']['lines'][1:3]:
        row['page'] = 2
    return book


def test_joined_headings_are_asked_about_once_and_whole():
    out = verifier.applied_headings(joined_book())
    assert [(row['obj'], row['whole'], row['parts']) for row in out['rows']] == [
        ('1 0', 'Old Well Number 1', ['1 0']),
        ('2 0', 'Chapter 1 Deep Wells', ['2 0', '3 0']),
        ('4 0', 'Short Ones', ['4 0']),
    ]
    assert [(row['target'], row['why'][:36]) for row in out['left']] == [
        ('3 0', 'it is part of the heading beside it,')
    ]
    items = verifier.select(joined_book(), (HEADING,))['items']
    assert [(item['target'], item['ask']['text'], item['first']['parts']) for item in items] == [
        ('2 0', 'Chapter 1 Deep Wells', ['2 0', '3 0'])
    ]


def test_a_result_that_differs_from_the_order_is_left_to_a_person():
    book = joined_book()
    book['applied'][1]['text'] = 'Something else'
    book['applied'][2]['level'] = 2
    assert {row['target']: row['why'] for row in verifier.applied_headings(book)['left']} == {
        '2 0': "the headings joined to it can't be told",
        '3 0': 'it is no heading in the result',
        '4 0': 'the result has another level',
    }
    book['applied'] = None
    assert verifier.applied_headings(book)['rows'] == [] and len(verifier.applied_headings(book)['left']) == 4


def join_book(label: Any = 'H2', result: str = 'Chapter 1 Deep Wells', **more: Any) -> dict[str, Any]:
    """A chapter whose label (`label`: its level, or None for a paragraph) the order joins to the title with `join`, as workorder_v20 asks for.
    The label's tag comes after the title's. result: the words of the chapter's heading in the finished PDF."""
    texts = {2: 'Deep Wells', 3: 'Chapter 1', 4: 'Short Ones'}
    applied = [
        {'obj': '1 0', 'level': 1, 'text': 'Old Well Number 1'},
        {'obj': '2 0', 'level': 2, 'text': result},
        {'obj': '4 0', 'level': 3, 'text': 'Short Ones'},
    ]
    order = {'join': [{'obj': '3 0', 'into': '2 0'}], 'retype': [{'obj': '2 0', 'type': 'H2'}]}
    book = heading_book(['H1', None, label, 'H3'], [None] * 4, texts, order=order, **{'applied': applied, **more})
    book['lines']['lines'][2]['page'] = 2
    return book


def left_of(book: dict[str, Any]) -> dict[str, str]:
    """{heading: why it stays with a person}."""
    return {row['target']: row['why'] for row in verifier.select(book, (HEADING,))['excluded']}


PART_OF = 'it is part of the heading beside it, which is looked at whole'
CANT_TELL_PARTS = "the headings joined to it can't be told"


@pytest.mark.parametrize('label', ['H2', None])
def test_a_label_folded_in_by_join_is_asked_about_with_its_title(label):
    book = join_book(label)
    items = verifier.select(book, (HEADING,))['items']
    assert [(item['target'], item['ask']['text'], item['first']['parts']) for item in items] == [
        ('2 0', 'Chapter 1 Deep Wells', ['3 0', '2 0'])
    ]
    assert left_of(book) == {'3 0': PART_OF}


def test_a_long_joined_heading_is_asked_about_with_all_its_words():
    book = join_book(result='Chapter 1 Deep …')
    assert [item['ask']['text'] for item in verifier.select(book, (HEADING,))['items']] == ['Chapter 1 Deep Wells']


@pytest.mark.parametrize('stays', [True, False])
def test_a_heading_whose_join_was_refused_stays_with_a_person(stays):
    book = join_book(result='Deep Wells')
    if stays:
        book['applied'].insert(2, {'obj': '3 0', 'level': 2, 'text': 'Chapter 1'})
    why = (
        'it stayed a heading of its own, although the first model joined it to another one'
        if stays
        else 'it is no heading in the result'
    )
    left = left_of(book)
    assert verifier.select(book, (HEADING,))['items'] == [] and (left['2 0'], left['3 0']) == (CANT_TELL_PARTS, why)


def test_a_record_without_the_final_headings_sends_nothing_when_a_line_was_joined():
    out = verifier.applied_headings(join_book(applied=None))
    assert out['rows'] == [] and [row['target'] for row in out['left']] == ['1 0', '2 0', '4 0', '3 0']
    assert {row['why'] for row in out['left']} == {'the record does not say which headings were joined'}


def test_a_join_that_a_person_changed_is_left_out():
    book = join_book()
    book['final'] = {**book['order'], 'join': [{'obj': '3 0', 'into': '2 0'}, {'obj': '4 0', 'into': '2 0'}]}
    assert left_of(book)['2 0'] == 'a person changed or rejected it'


def test_a_heading_with_too_many_joined_lines_stays_with_a_person():
    book = join_book()
    book['order']['join'] += [{'obj': f'{n} 0', 'into': '2 0'} for n in range(5, 5 + verifier.MOST_JOINED)]
    assert left_of(book)['2 0'] == CANT_TELL_PARTS


def test_no_line_in_question_is_shown_as_a_heading():
    book = heading_book(
        ['H1', 'H2', None, None, 'H2', 'H2'],
        [None, BIG, SMALL, SMALL, BIG, BIG],
        order={'retype': [{'obj': '3 0', 'type': 'H2'}, {'obj': '4 0', 'type': 'H2'}]},
    )
    items = {item['target']: item for item in verifier.select(book, (HEADING,))['items']}
    assert set(items) == {'3 0', '4 0'}
    near = [line['text'] for key in ('lines_before', 'lines_after') for line in items['3 0']['ask'][key]]
    assert 'Old Well Number 4' not in near and 'Old Well Number 5' in near
    for asked in ({'3 0', '4 0'}, {'3 0'}, set()):
        table = json.dumps(verifier.look_table(book, asked))
        assert 'Number 3' not in table and 'Number 4' not in table and 'Number 5' in table
    assert 'Number 5' not in json.dumps(verifier.look_table(book, {'5 0'}))


def reasons_of(book: dict[str, Any]) -> dict[str, list[str]]:
    """{heading: why it is asked about}."""
    return {item['target']: item['reasons'] for item in verifier.select(book, (HEADING,))['items']}


def test_the_less_common_print_of_a_shared_level_is_asked_about():
    book = heading_book(['H1', 'H2', 'H2', 'H2', 'H2'], [None, BIG, BIG, BIG, SMALL])
    out = verifier.select(book, (HEADING,))
    assert reasons_of(book) == {'5 0': ['shared_level']}
    assert {row['why'][:35]: row['count'] for row in out['not_covered']} == {
        'headings in the most common print o': 3,
        'headings whose print could not be c': 1,
    }


def test_one_print_at_two_levels_is_asked_about():
    book = heading_book(['H1', 'H2', 'H2', 'H3'], [None, BIG, BIG, BIG])
    assert reasons_of(book) == {'4 0': ['look_at_two_levels']}


def test_a_sentence_and_a_promoted_line_are_asked_about_and_a_skip_is_not():
    texts = {2: 'The old wells were dug by hand and they have never been dry in all these years.'}
    book = heading_book(['H1', 'H2', None, 'H4'], [None] * 4, texts, order={'retype': [{'obj': '3 0', 'type': 'H2'}]})
    out = verifier.select(book, (HEADING,))
    assert reasons_of(book) == {'2 0': ['reads_like_a_sentence'], '3 0': ['was_body_text']}
    assert [(row['target'], row['why']) for row in out['excluded']] == [('4 0', 'it skips a level')]


def book_in_a_form(folder: Any, *merged: str) -> dict[str, Any]:
    """Two headings drawn inside a form XObject, whose stream has a number of its own. merged: the result's text when they are joined."""
    path = langpdf.build_in_form(
        str(folder / 'form.pdf'), [[{'text': 'Chapter 1', 'parent': 'P0'}], [{'text': 'Deep Wells', 'parent': 'P1'}]]
    )
    tags = tags_of(path)
    lines = [
        {'obj': tags[n], 'style': 'H2', 'page': 1, 'text': text, 'level': 'H2'}
        for n, text in enumerate(('Chapter 1', 'Deep Wells'))
    ]
    applied = (
        [{'obj': tags[0], 'level': 2, 'text': merged[0]}]
        if merged
        else [{'obj': line['obj'], 'level': 2, 'text': line['text']} for line in lines]
    )
    book = a_book(
        lines={'lines': lines},
        digest={'source': {'pages': 1}},
        applied=applied,
        order={'merges': [{'objs': tags[:2]}]} if merged else {},
    )
    return {**book, 'pdf': path, 'tags': tags}


def test_a_heading_inside_a_form_is_framed_and_a_joined_one_whole(tmp_path):
    book, joined = book_in_a_form(tmp_path), book_in_a_form(tmp_path, 'Chapter 1 Deep Wells')
    verify_model.add_looks(book)
    verify_model.add_looks(joined)
    first, second = (book['heading_boxes'][tag] for tag in book['tags'][:2])
    assert first[3] <= second[1] and list(joined['heading_boxes']) == joined['tags'][:1]
    assert joined['heading_boxes'][joined['tags'][0]] == pytest.approx(
        [min(first[0], second[0]), first[1], max(first[2], second[2]), second[3]]
    )
    folded = book_in_a_form(tmp_path, 'Chapter 1 Deep Wells')
    folded['order'] = {'join': [{'obj': folded['tags'][1], 'into': folded['tags'][0]}]}
    verify_model.add_looks(folded)
    assert folded['heading_boxes'] == joined['heading_boxes']


def test_a_heading_whose_letters_are_other_words_gets_no_frame_and_is_not_sent(tmp_path):
    book = book_in_a_form(tmp_path)
    book['applied'][1]['text'] = book['lines']['lines'][1]['text'] = 'Deep Halls'
    verify_model.add_looks(book)
    assert list(book['heading_boxes']) == book['tags'][:1]
    item = verifier.new_item(HEADING, book['tags'][1], [1], [], {}, {}, [])
    assert (
        verify_model.show_headings([item], book, None)
        == [verifier.left_out(HEADING, book['tags'][1], verify_model.NO_FRAME)]
        and item['images'] == []
    )


def test_a_heading_a_person_changed_is_left_out():
    book = heading_book(['H1', None], [None] * 2, order={'retype': [{'obj': '2 0', 'type': 'H2'}]})
    book['final'] = {'retype': [{'obj': '2 0', 'type': 'H3'}]}
    out = verifier.select(book, (HEADING,))
    assert out['items'] == [] and out['excluded'][0]['why'] == 'a person changed or rejected it'


def han_book(**change: Any) -> dict[str, Any]:
    """A run with one word in Chinese characters."""
    form = {
        'key': 'cjk|中文',
        'form': '中文',
        'group': 'cjk',
        'class': ['cjk:han_only'],
        'lang': 'zh',
        'confidence': 'high',
        'why': 'language',
        'evidence': 'a made-up reason',
        'tag': True,
        'places': 1,
        **change,
    }
    digest = {'source': {'pages': 5}, 'document': {}}
    return a_book(order={'language_parts': {'version': 3, 'forms': [form], 'parts': [[1, 5, 0, 1, 0]]}}, digest=digest)


def test_words_in_chinese_characters_only():
    out = verifier.select(han_book(), (HAN,))
    assert [item['first']['language'] for item in out['items']] == ['zh'] and 'zh' not in json.dumps(
        out['items'][0]['ask']
    )
    named = verifier.select(han_book(evidence='pinyin beside it'), (HAN,))
    assert named['items'] == [] and named['not_covered'][0]['count'] == 1
    assert verifier.select(han_book(confidence='medium'), (HAN,))['items'] == []
    assert (
        verifier.select({**han_book(), 'local_forms': {'cjk|中文'}}, (HAN,))['excluded'][0]['why']
        == 'a local rule decided it, not the AI'
    )


@pytest.mark.parametrize(
    'status, why', [({'state': 'off', 'candidates': 7}, verifier.LANGUAGE_OFF), (None, verifier.NO_LANGUAGE)]
)
def test_no_language_step_is_not_the_same_as_nothing_to_ask(status, why):
    out = verifier.select(a_book(language_status=status), (HAN,))
    assert out['items'] == [] and out['unavailable'] == [
        {'kind': HAN, 'why': why, 'candidates': (status or {}).get('candidates')}
    ]
    assert verifier.select(han_book(), (HAN,))['unavailable'] == []


def test_a_word_whose_places_are_not_all_known_is_left_out():
    assert verifier.select(han_book(places=2), (HAN,))['excluded'][0]['why'] == 'not all of its places are known'


def test_the_brackets_must_stand_around_the_word_itself():
    words = {'1': ['the', 'word', '(中', '文),', '中文字']}
    marks = [
        verify_model.marks_the_form({'page': 1, 'w0': first, 'w1': last}, words, '中文')
        for first, last in ((2, 3), (4, 4), (1, 3), (0, 0))
    ]
    assert marks == [True, False, False, False] and not verify_model.marks_the_form(
        {'page': 1, 'w0': None}, words, '中文'
    )


def test_alt_texts_that_are_left_out():
    figures = [{'obj': f'{n} 0', 'page': n, 'bbox_pt': [0, 0, 9, 9]} for n in range(1, 6)]
    figures += [{'obj': '7 0', 'page': 7}, {'obj': '8 0', 'page': 8, 'bbox_pt': [0, 0, 9, 9]}]
    figures[1]['glyph_in_text'], figures[2]['parent_style'] = True, 'Equation'
    order = {
        'alt': [{'obj': f'{n} 0', 'alt': 'A well.'} for n in range(1, 9)],
        'artifacts': {'elements': [{'obj': '4 0'}]},
        'deferrals': [{'objs': ['5 0']}],
    }
    out = verifier.select(a_book(order=order, digest={'figures': figures}, refused={'8 0'}, quotes={'1 0'}), (ALT,))
    assert [(item['target'], item['reasons'][1:]) for item in out['items']] == [('1 0', ['repeats_page_text'])]
    assert [row['target'] for row in out['excluded']] == ['2 0', '3 0', '4 0', '5 0', '6 0', '7 0', '8 0']


# A page with two figures of two photographs each: the caption stands above the right photograph and beside the left one.
PAIRS = {
    '1 0': [43, 60, 269, 330],
    '2 0': [278, 177, 447, 331],
    '3 0': [43, 380, 267, 646],
    '4 0': [277, 494, 447, 647],
}
UPPER, LOWER = 'Figure 4.4 A drum slab.', 'Figure 4.5 Another drum slab.'
CAPTIONS = {UPPER: [279, 121, 442, 174], LOWER: [278, 403, 443, 490]}


def test_each_picture_gets_the_caption_printed_beside_it():
    named = {'1 0': UPPER, '2 0': LOWER, '3 0': '', '4 0': ''}
    found = {target: verifier.nearest_caption(box, named[target], CAPTIONS) for target, box in PAIRS.items()}
    assert found == {'1 0': UPPER, '2 0': UPPER, '3 0': LOWER, '4 0': LOWER}


@pytest.mark.parametrize(
    'caption, places, expected',
    [
        (
            LOWER,
            {UPPER: [40, 80, 400, 98], LOWER: [40, 306, 400, 320]},
            LOWER,
        ),  # one picture above the other: the upper caption is as near
        ('', {UPPER: [40, 80, 400, 98], LOWER: [40, 306, 400, 320]}, ''),  # nothing says which of the two
        (LOWER, {UPPER: [40, 80, 400, 98], LOWER: None}, LOWER),  # its place isn't known
        ('', {UPPER: [40, 80, 400, 98], LOWER: None}, ''),
        ('', {UPPER: [40, 10, 400, 24], LOWER: [40, 500, 400, 520]}, ''),  # both too far away
        (LOWER, {UPPER: [40, 10, 400, 24], LOWER: [40, 500, 400, 520]}, LOWER),
    ],
)
def test_a_caption_changes_only_when_the_page_is_clear(caption, places, expected):
    assert verifier.nearest_caption([40, 100, 400, 300], caption, places) == expected


def test_only_a_page_with_several_captions_is_looked_at_again():
    follows = [
        {'style': 'Caption', 'text': UPPER},
        {'style': 'Caption', 'text': LOWER},
        {'style': 'Figure', 'text': ''},
    ]
    figures = [
        {'obj': f'{n} 0', 'page': 1, 'bbox_pt': [0, 0, 9, 9], 'next': after} for n, after in enumerate(follows, 1)
    ]
    figures += [
        {'obj': f'{n} 0', 'page': 2, 'bbox_pt': [0, 0, 9, 9], 'next': after} for n, after in enumerate(follows[1:], 4)
    ]
    order = {'alt': [{'obj': f'{n} 0', 'alt': 'A slab.'} for n in range(1, 6)]}
    items = verifier.select(a_book(order=order, digest={'figures': figures}), (ALT,))['items']
    assert [(item['caption'], item.get('captions')) for item in items] == [
        (UPPER, [UPPER, LOWER]),
        (LOWER, [UPPER, LOWER]),
        ('', [UPPER, LOWER]),
        (LOWER, None),
        ('', None),
    ]


def test_a_caption_is_found_on_its_page_over_several_lines():
    lines = [('Text.', 10), ('Figure 4.4 A', 30), ('drum slab.', 42)]
    chars = [
        {'text': letter, 'x0': 50 + 5 * n, 'x1': 55 + 5 * n, 'top': top, 'bottom': top + 9}
        for line, top in lines
        for n, letter in enumerate(line)
    ]
    assert verifier.place_of(chars, UPPER) == [50, 30, 110, 51]
    assert (
        verifier.place_of(chars, LOWER) is None
        and verifier.place_of(chars * 2, UPPER) is None
        and verifier.place_of(chars, ' ') is None
    )


def test_the_kinds_take_turns():
    items = [
        {**verifier.new_item(kind, str(n), [1], [], {}, {}, []), 'skipped': None}
        for kind, count in ((OCR, 6), (HEADING, 16), (ALT, 2))
        for n in range(count)
    ]
    kinds = [request['kind'] for request in verifier.requests_of(items)]
    assert sorted(kinds) == sorted([OCR] * 6 + [HEADING] * 2 + [ALT] * 2) and set(kinds[:5]) == {OCR, HEADING, ALT}


# ---------------------------------------------------------------- how a reply is judged


def judged(kind: str, first: dict[str, Any], answer: Any, ask: dict[str, Any] | None = None) -> dict[str, Any]:
    """The verdict on one item."""
    item = verifier.new_item(kind, '1', [1], [], first, ask or {}, [])
    return verifier.judge(
        {'kind': kind, 'items': [item], 'looks': []}, answer if isinstance(answer, str) else json.dumps(answer)
    )[0]


def places(*texts: Any, sure: bool = True) -> dict[str, Any]:
    """A reply about an OCR word."""
    return {'places': [{'n': n, 'text': text, 'sure': sure} for n, text in enumerate(texts, 1)]}


def test_an_ocr_reading_needs_every_place():
    first = {'ocr': 'pafina', 'reads': 'pāfina', 'count': 2}
    assert judged(OCR, first, places('pāfina', 'pa\u0304fina'))['verdict'] == AGREE
    assert judged(OCR, first, places('pāfina', 'pafina'))['verdict'] == DIFFER
    assert judged(OCR, first, places('pāfina', None))['verdict'] == CANNOT_TELL
    assert judged(OCR, first, places('pāfina', 'pāfina', sure=False))['verdict'] == CANNOT_TELL


@pytest.mark.parametrize(
    'second, verdict, relaxed',
    [
        ('pā‘u', AGREE, True),
        ('pāʻu', DIFFER, True),
        ("pā'u", DIFFER, True),
        ('pā‘u.', DIFFER, True),
        (' pā‘u', DIFFER, True),
        ('pa‘u', DIFFER, False),
        (None, CANNOT_TELL, False),
    ],
)
def test_an_ocr_reading_agrees_only_with_the_same_characters(second, verdict, relaxed):
    out = judged(OCR, {'ocr': "pa'u", 'reads': 'pā‘u', 'count': 1}, places(second))
    assert (out['verdict'], out['agree_relaxed']) == (verdict, relaxed)


def test_the_looser_comparison_is_counted_apart():
    rows = [
        {'kind': OCR, 'verdict': DIFFER, 'agree_relaxed': True},
        {'kind': OCR, 'verdict': AGREE, 'agree_relaxed': True},
    ]
    out = verifier.totals(rows)[OCR]
    assert out['agreement']['hits'] == 1 and out['agreement_relaxed']['hits'] == 2


@pytest.mark.parametrize(
    'change, verdict, flag',
    [
        ({}, AGREE, None),
        ({'level': 3}, DIFFER, verifier.ONE_LEVEL),
        ({'level': 4}, DIFFER, None),
        ({'role': 'body', 'level': None}, DIFFER, None),
        ({'sure': False}, CANNOT_TELL, None),
        ({'whole': False}, DIFFER, verifier.GROUPING),
    ],
)
def test_a_heading_needs_the_same_level_and_the_same_words(change, verdict, flag):
    row = {'n': 1, 'role': 'heading', 'level': 2, 'whole': True, 'sure': True, **change}
    out = judged(HEADING, {'role': 'heading', 'level': 2}, {'lines': [row]})
    assert (out['verdict'], out.get('flag')) == (verdict, flag)


def test_a_level_one_apart_is_flagged_and_reaches_the_summary(made_run, tmp_path):
    _, _, shadow = check(made_run, tmp_path / 'out', answer=one_level_deeper)
    totals = shadow['totals']
    assert (
        totals[HEADING]['differ'] == 1
        and totals[HEADING]['flags'] == {'one_level_apart': 1}
        and totals[OCR]['flags'] == {}
    )
    assert '1 of the headings that differ are one level apart' in (
        tmp_path / 'out' / 'verify_shadow_summary.md'
    ).read_text(encoding='utf-8')


def test_the_heading_levels_follow_the_work_orders_own_rule():
    prompts = os.path.join(os.path.dirname(PIPELINE), 'prompts')
    newest = max(
        (name for name in os.listdir(prompts) if name.startswith('workorder_v')),
        key=lambda name: int(re.search(r'\d+', name).group()),
    )
    with open(os.path.join(prompts, newest), encoding='utf-8') as f:
        assert 'part, chapter and front/back-matter titles H2; sections H3' in f.read()
    assert 'Level 2: parts, chapters, and front and back matter' in verifier.PROMPTS[HEADING]


def han_verdict(*answers: tuple[str, str]) -> str:
    """The verdict when each place gets one of these (language, confidence)."""
    rows = [
        {'n': n, 'language': language, 'confidence': confidence} for n, (language, confidence) in enumerate(answers, 1)
    ]
    return judged(HAN, {'language': 'zh'}, {'places': rows}, {'places': [{}] * len(rows)})['verdict']


def test_a_word_needs_the_same_language_everywhere():
    assert han_verdict(('zh', 'high'), ('zh', 'high')) == AGREE and han_verdict(('zh', 'high'), ('ja', 'low')) == DIFFER
    assert (
        han_verdict(('zh', 'high'), ('zh', 'medium'))
        == han_verdict(('zh', 'high'), ('cannot_tell', 'low'))
        == CANNOT_TELL
    )


def alt_reply(correction: Any = None, note: Any = None, **checks: str) -> dict[str, Any]:
    """A reply about an alt text; every check passes unless named."""
    return {'checks': {**dict.fromkeys(verifier.ALT_CHECKS, 'pass'), **checks}, 'correction': correction, 'note': note}


@pytest.mark.parametrize(
    'answer, verdict, flag',
    [
        (alt_reply(), AGREE, None),
        (alt_reply(exact='fail'), DIFFER, None),
        (alt_reply(purpose='cannot_tell'), CANNOT_TELL, None),
        (alt_reply('say "two wells"'), DIFFER, None),
        (alt_reply(''), DIFFER, None),
        (alt_reply(note='Wrong place name.'), DIFFER, verifier.WARNING),
    ],
)
def test_an_alt_text_needs_four_passes_no_correction_and_no_warning(answer, verdict, flag):
    out = judged(ALT, {}, answer)
    assert (out['verdict'], out.get('flag')) == (verdict, flag)


HEADING_ROW = {'n': 1, 'role': 'heading', 'level': 2, 'whole': True, 'sure': True}


@pytest.mark.parametrize(
    'kind, answer',
    [
        (OCR, 'not JSON'),
        (OCR, '[1]'),
        (OCR, '{"places": [{"n": 1, "text": NaN, "sure": true}]}'),
        (OCR, {'places': []}),
        (OCR, places('a', 'b')),
        (OCR, {'places': [{'n': 1, 'text': 'a'}]}),
        (OCR, {'places': [{'n': 1, 'text': 3, 'sure': True}]}),
        (OCR, {'places': [{'n': 1, 'text': 'a', 'sure': 1}]}),
        (OCR, {'places': [{'n': True, 'text': 'a', 'sure': True}]}),
        (OCR, {**places('a'), 'warning': 'the ink is gone'}),
        (OCR, '{"places": [{"n": 1, "text": "b", "text": "a", "sure": true}]}'),
        (OCR, '{"places": [], "places": [{"n": 1, "text": "a", "sure": true}]}'),
        (HEADING, {'lines': [{**HEADING_ROW, 'level': 9}]}),
        (HEADING, {'lines': [{**HEADING_ROW, 'level': None}]}),
        (HEADING, {'lines': [{**HEADING_ROW, 'role': 'title'}]}),
        (HEADING, {'lines': [{**HEADING_ROW, 'role': 'body'}]}),
        (HEADING, {'lines': [{**HEADING_ROW, 'note': 'part of a table'}]}),
        (HEADING, {'lines': [{key: value for key, value in HEADING_ROW.items() if key != 'whole'}]}),
        (HAN, {'places': [{'n': 1, 'language': 'Chinese', 'confidence': 'high'}]}),
        (ALT, {'checks': {'exact': 'pass'}}),
        (ALT, {}),
        (ALT, {**alt_reply(), 'wrong_name': True}),
        (ALT, alt_reply(names='fail')),
        (ALT, alt_reply(['x'])),
        (ALT, {'checks': alt_reply()['checks'], 'note': None}),
        (ALT, json.dumps(alt_reply()).replace('"exact": "pass"', '"exact": "fail", "exact": "pass"')),
    ],
)
def test_a_reply_of_another_form_is_not_used(kind, answer):
    with pytest.raises(BadReply):
        judged(kind, {'reads': 'a', 'count': 1, 'level': 2, 'language': 'zh'}, answer, {'places': [{}]})


# ---------------------------------------------------------------- the numbers


def test_wilson():
    assert (
        verifier.wilson(0, 0) is None
        and verifier.wilson(10, 10) == [0.7225, 1.0]
        and verifier.wilson(5, 10) == [0.2366, 0.7634]
    )


def shadow_of(**verdicts: str) -> dict[str, Any]:
    """Results with these verdicts."""
    return {'items': [{'id': name, 'kind': OCR, 'verdict': verdict} for name, verdict in verdicts.items()]}


def test_score_shadow():
    shadow = shadow_of(a=AGREE, b=AGREE, c=AGREE, d=AGREE, e=DIFFER, f=CANNOT_TELL, g=verifier.SAME_FAMILY)
    score = verifier.score_shadow(shadow, {'a': 'right', 'b': 'wrong', 'c': 'unclear', 'e': 'wrong', 'f': 'right'})[OCR]
    assert (score['precision']['hits'], score['precision']['of']) == (1, 2) and (
        score['catch_rate']['hits'],
        score['catch_rate']['of'],
    ) == (1, 2)
    assert (score['human_queue']['hits'], score['human_queue']['of']) == (2, 6)
    assert score['catch_rate_weighted'] == pytest.approx(
        1 / 3, abs=1e-4
    )  # one of two checked agreements was wrong: two of the four


@pytest.mark.parametrize('truth', [{'z': 'right'}, {'g': 'right'}, {'a': 'yes'}])
def test_score_shadow_refuses_foreign_verdicts(truth):
    with pytest.raises(ValueError):
        verifier.score_shadow(shadow_of(a=AGREE, g=verifier.SAME_FAMILY), truth)
