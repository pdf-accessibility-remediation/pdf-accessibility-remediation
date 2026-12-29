"""#220: the excluded word forms of an older run, one that saved only a sample of each list, as "Add a word form"'s note
reads them (the review page's own list of them is gone, #220). The rows are
found again with today's filter; they keep every row the rebuild finds and every saved sample, and the counts stay
the run's (review/core.py excluded_forms_all, _rebuilt_for_run, excluded_index). Synthetic forms only."""

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from lib import langfilter
from review import core


def rows(names, page=1):
    return [{'form': n, 'pages': [page + i]} for i, n in enumerate(names)]


def forms_of(lst):
    return [x['form'] for x in lst]


def test_a_rebuild_that_agrees_with_the_run_is_listed_as_it_is():
    rebuilt = {'fragments': rows(['qa1', 'qb2', 'qc3'])}
    excl = {'total': 3, 'by_kind': {'fragments': 3}, 'samples': {'fragments': rows(['qb2'], 2)}}
    assert core._rebuilt_for_run(rebuilt, excl) is rebuilt


def test_a_saved_sample_the_rebuild_misses_is_added_in_page_order():
    rebuilt = {'fragments': rows(['qa1', 'qc3'], 1)}  # pages 1, 2
    excl = {
        'total': 4,
        'by_kind': {'fragments': 4},
        'samples': {'fragments': [{'form': 'qz9', 'pages': [1]}, {'form': 'qa1', 'pages': [1]}]},
    }
    out = core._rebuilt_for_run(rebuilt, excl)
    assert forms_of(out['fragments']) == ['qa1', 'qz9', 'qc3']
    assert len(out['fragments']) < excl['by_kind']['fragments']  # fewer rows than counted: the page says so


def test_rows_past_the_run_count_are_all_kept():
    rebuilt = {'scientific': rows([f'Genus{i} sp' for i in range(7)])}
    excl = {'total': 5, 'by_kind': {'scientific': 5}, 'samples': {'scientific': rows(['Genus0 sp'])}}
    out = core._rebuilt_for_run(rebuilt, excl)
    assert len(out['scientific']) == 7  # none dropped; the page gives both numbers


def test_web_addresses_go_under_fragments_on_a_run_without_that_kind():
    rebuilt = {'fragments': rows(['qa1'], 3), 'web': rows(['example.org'], 1)}
    excl = {'total': 2, 'by_kind': {'fragments': 2}, 'samples': {'fragments': rows(['qa1'], 3)}}
    out = core._rebuilt_for_run(rebuilt, excl)
    assert set(out) == {'fragments'}
    assert forms_of(out['fragments']) == ['example.org', 'qa1']


def test_a_kind_the_run_did_not_save_is_not_listed():
    rebuilt = {'fragments': rows(['qa1']), 'respellings': rows(['KAH-lee'])}
    excl = {'total': 1, 'by_kind': {'fragments': 1}, 'samples': {'fragments': rows(['qa1'])}}
    out = core._rebuilt_for_run(rebuilt, excl)
    assert set(out) == {'fragments'} and forms_of(out['fragments']) == ['qa1']


def test_a_run_that_saved_its_full_lists_is_unchanged(tmp_path):
    R = tmp_path / 'run'
    (R / '_audit').mkdir(parents=True)
    frags = rows([f'q{i}x9' for i in range(30)])
    excl = {
        'total': 30,
        'by_kind': {'fragments': 30},
        'samples': {'fragments': frags[:20]},
        'forms': {'fragments': frags},
    }
    (R / '_audit' / 'language_filter.json').write_text(json.dumps({'excluded': excl}), encoding='utf-8')
    allf = core.excluded_forms_all(str(R), str(R))
    assert allf == {'fragments': frags}
    idx = core.excluded_index(allf)
    assert len(idx) == 30 and set(idx.values()) == {'fragments'} and idx['q7x9'] == 'fragments'


def test_an_older_run_lists_the_rebuild_and_its_missing_samples(tmp_path, monkeypatch):
    """End to end through excluded_forms_all and excluded_index, with the filter's rebuild stubbed."""
    R = tmp_path / 'run'
    (R / '_audit').mkdir(parents=True)
    excl = {
        'total': 5,
        'by_kind': {'fragments': 5},
        'samples': {'fragments': [{'form': 'qz9', 'pages': [4]}, {'form': 'qa1', 'pages': [1]}]},
    }
    (R / '_audit' / 'language_filter.json').write_text(json.dumps({'excluded': excl}), encoding='utf-8')
    (R / '_audit' / 'lang_candidates.json').write_text(json.dumps({'places': [], 'words': {}}), encoding='utf-8')
    (R / '_audit' / 'digest.json').write_text(json.dumps({'source': {'pages': 4}, 'elements': []}), encoding='utf-8')
    rebuilt = {'fragments': rows(['qa1', 'qb2'], 1), 'web': rows(['example.org'], 3)}
    monkeypatch.setattr(langfilter, 'filter_forms', lambda *a, **k: {'excluded': {'forms': rebuilt}})
    allf = core.excluded_forms_all(str(R), str(R))
    assert forms_of(allf['fragments']) == ['qa1', 'qb2', 'example.org', 'qz9']
    idx = core.excluded_index(allf)  # "Add a word form"'s note: every row, the saved sample included
    assert idx == {'qa1': 'fragments', 'qb2': 'fragments', 'example.org': 'fragments', 'qz9': 'fragments'}
    assert core.excluded_index({'web': rows(['Example.ORG']), 'fragments': rows(['example.org'])}) == {
        'example.org': 'fragments'
    }  # review.md's order
