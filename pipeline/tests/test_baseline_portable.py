"""The saved replies in tests/baseline/ are committed, so nothing in them names a place on somebody's computer (#227; checklist 11.5), and they still say
that their answers were reused (lib/replay.py `portable`; tools/regression.py --seed). Made-up records, no book content and no model.

    python -m pytest tests/test_baseline_portable.py -q
"""

import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, 'tests'), os.path.join(HERE, 'tools')]
import regression  # noqa: E402
from lib import replay as RP  # noqa: E402
from test_replay import audit, load, no_inherited_settings, record, refuses, use  # noqa: E402,F401  (one is a fixture)

BASELINE = os.path.join(HERE, 'tests', 'baseline')
STAGED = '/tmp/baseline-saved/book/'
LANGUAGE = {
    'schema': 'language-run/1',
    'model': 'm',
    'response_from': STAGED + 'lang_reply.json',
    'own_reply': False,
    'replay': {'from': STAGED + 'lang_reply.json', 'used': 1, 'vanished': []},
    'decisions': {'latin|/tmp/x': {'lang': 'en', 'evidence': 'the text says /Users/ here'}},
    'cost_usd': 0,
}


def test_no_baseline_file_names_a_place_on_a_computer():
    assert RP.local_paths(BASELINE) == []
    for folder, _dirs, files in os.walk(BASELINE):
        for name in files:
            with open(os.path.join(folder, name), 'rb') as f:
                data = f.read()
            assert b'/tmp/' not in data and b'/Users/' not in data, os.path.join(folder, name)


def test_every_baseline_reply_still_fits_its_seal():
    for book in load(os.path.join(BASELINE, 'meta.json'))['books']:
        assert RP.bundle(os.path.join(BASELINE, book, 'reply.txt'))['baseline'] is True


def reused(tmp_path, **more):
    """The record of a run that used saved page readings and language answers again."""
    src = tmp_path / 'a.pdf'
    src.write_bytes(b'pdf a')
    A = audit(tmp_path / 'audit')
    rec = record(A, src, language_run=copy.deepcopy(LANGUAGE), **more)
    rec['ai_outcome'] = {'pages': {'why': 'saved'}, 'language': {'why': 'saved'}}
    rec['page_reads']['response_from'] = STAGED + 'pages_reply.json'
    rec['saved_steps'] = RP.seal(rec, A)
    (tmp_path / 'run').mkdir()
    (tmp_path / 'run' / 'workorder.json').write_text('{}')
    return rec, src, A


def test_a_seed_keeps_the_answers_and_leaves_the_folder_out(tmp_path, monkeypatch):
    rec, src, A = reused(tmp_path)
    rec['run']['original_call'] = {
        'cost_usd': 0.2,
        'model': 'm',
        'prompt_file': os.path.join(RP.ROOT, 'prompts', 'workorder_v21.md'),
    }
    before = copy.deepcopy(rec)
    book = tmp_path / 'baseline' / 'book'
    book.mkdir(parents=True)
    RP.export(rec, book / 'reply.txt', baseline=True)
    assert rec == before, 'the record itself is not changed'
    language, pages = load(book / 'lang_reply.json'), load(book / 'pages_reply.json')
    assert language['response_from'] == language['replay']['from'] == 'lang_reply.json'
    assert pages['response_from'] == 'pages_reply.json'
    assert load(book / 'reply.txt.meta.json')['original_call']['prompt_file'] == 'prompts/workorder_v21.md'
    same = {**language, 'response_from': STAGED + 'lang_reply.json', 'replay': rec['language_run']['replay']}
    assert same == rec['language_run'], 'every answer, and the words quoted with it, is as it was'
    assert [p['text'] for p in pages['pages']] == ['page 2 text', 'page 5 text']
    use((book / 'reply.txt', src, A, tmp_path / 'run'), monkeypatch)  # the seal fits the files as written


def test_a_changed_answer_is_still_refused(tmp_path, monkeypatch):
    rec, src, A = reused(tmp_path)
    RP.export(rec, tmp_path / 'reply.txt', baseline=True)
    language = load(tmp_path / 'lang_reply.json')
    language['response_from'] = 'another.json'
    (tmp_path / 'lang_reply.json').write_text(json.dumps(language))
    refuses((tmp_path / 'reply.txt', src, A, tmp_path / 'run'), monkeypatch, 'missing, extra or switched reply')


def test_an_export_that_is_not_committed_keeps_the_whole_path(tmp_path):
    rec, _src, _A = reused(tmp_path)
    RP.export(rec, tmp_path / 'reply.txt')
    assert load(tmp_path / 'reply.txt.language.json') == rec['language_run']


@pytest.mark.parametrize(
    'path, kept',
    [
        ('/tmp/baseline-saved/book/lang_reply.json', 'lang_reply.json'),
        ('/Users/somebody/runs/book/reply.txt', 'reply.txt'),
        ('C:\\Users\\somebody\\reply.txt', 'reply.txt'),
        ('../runs/book/reply.txt', '../runs/book/reply.txt'),
        ('', ''),
        (os.path.join(BASELINE, 'book', 'reply.txt'), 'pipeline/tests/baseline/book/reply.txt'),
    ],
)
def test_a_file_is_named_by_its_path_in_the_repository_or_by_its_name(path, kept):
    assert RP.portable_path(path) == kept
    assert bool(RP.portable_path(path)) == bool(path), 'an empty name would say that a paid request was made'


def test_local_paths_are_told_from_web_addresses(tmp_path):
    lines = [
        'see /Users/somebody/a.pdf',
        'https://example.org/files/private/a.pdf',
        'https://example.org/home/a',
        '"/private/var/a"',
        '/home/somebody',
        'C:\\\\Users\\\\somebody',
    ]
    (tmp_path / 'a.json').write_text('\n'.join(lines))
    assert [x.split(':')[1] for x in RP.local_paths(tmp_path)] == ['1', '4', '5', '6']


def seeding(tmp_path, monkeypatch, rec):
    monkeypatch.setattr(regression, 'BASE', str(tmp_path / 'baseline'))
    (tmp_path / 'record.json').write_text(json.dumps(rec), encoding='utf-8')
    regression.seed(str(tmp_path), ['book'])
    return tmp_path / 'baseline' / 'book'


def test_seeding_a_baseline_writes_portable_files(tmp_path, monkeypatch, capsys):
    rec, _src, _A = reused(tmp_path)
    rec['language_run']['decisions'] = {}
    rec['saved_steps'] = RP.seal(rec, tmp_path / 'audit')
    book = seeding(tmp_path, monkeypatch, rec)
    assert RP.local_paths(book) == [] and load(book / 'lang_reply.json')['response_from'] == 'lang_reply.json'
    assert 'reply seeded' in capsys.readouterr().out


def test_seeding_stops_when_another_field_names_a_local_place(tmp_path, monkeypatch):
    rec, _src, _A = reused(tmp_path)  # its quoted words hold such a path, and quoted words are never changed
    with pytest.raises(SystemExit, match='name a place on this computer'):
        seeding(tmp_path, monkeypatch, rec)
