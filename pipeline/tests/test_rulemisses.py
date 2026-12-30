"""#227: the hiding rules that hid nothing are one entry for each label, with every page and every rule's number (lib/rulemisses.py). Made-up pages only."""

import pytest

from lib import glance, plainwhy, rulemisses, topics
from test_band_rules import apply
from test_band_whole_lines import report
from test_rule_lists import made


def in_words(pages):
    return ', '.join(f'PDF {p}' for p in pages)


def added(*rules):
    """rules: (label, number, pages)."""
    deferred = []
    for label, number, pages in rules:
        rulemisses.add(deferred, label, number, pages, in_words(pages), in_words)
    return deferred


def test_one_rule_keeps_the_entry_it_had():
    assert added(('marks', 3, [2, 4])) == [
        {
            'what': 'running head "marks" was not hidden on PDF 2, PDF 4',
            'why': rulemisses.ONE,
            'pages': [2, 4],
            'rule': 3,
        }
    ]


def test_rules_with_one_label_are_one_entry_and_lose_nothing():
    entry, other = added(
        ('page number', 5, [9]), ('book title', 6, [2, 3]), ('page number', 7, [4]), ('page number', 8, [9, 10])
    )
    assert entry['what'] == 'running head "page number" was not hidden on PDF 4, PDF 9, PDF 10'
    assert (
        entry['why']
        == 'nothing was hidden by these 3 rules on 3 pages, rules 5, 7–8; check their patterns against the pages (spacing, split runs)'
    )
    assert (entry['pages'], entry['rules']) == ([4, 9, 10], [5, 7, 8])
    assert 'rule' not in entry
    assert (other['rule'], other['pages']) == (6, [2, 3])


@pytest.mark.parametrize(
    'label, words',
    [('', 'running heads were not hidden on '), ('Notes running head', '"Notes running head" was not hidden on ')],
)
def test_each_wording_is_grouped(label, words):
    (entry,) = added((label, 1, [2]), (label, 2, [3]))
    assert entry['what'] == words + 'PDF 2, PDF 3'
    assert topics.for_exec(entry['what'], strict=True) == 'Page Furniture'


def test_a_label_that_opens_like_another_one_is_apart():
    assert len(added(('page', 1, [2]), ('page number', 2, [3]))) == 2


def test_which_rules_hid_nothing():
    deferred = added(('page number', 5, [9]), ('page number', 7, [4]), ('marks', 8, [4]))
    deferred += [
        {
            'what': 'running head "A" (rule 2) hid nothing on PDF 1',
            'why': 'other text stands visible in its band',
            'rule': 2,
        },
        {
            'what': 'running head "B" (rule 3) left visible on PDF 1',
            'why': 'its tag holds other text too (1 line)',
            'rule': 3,
        },
        {'what': 'caption', 'why': 'nothing was hidden by this rule'},
    ]
    assert rulemisses.missed(deferred) == {2, 5, 7, 8}
    assert rulemisses.missed(None) == set()


def test_the_words_for_staff():
    (entry,) = added(('page number', 5, [9]), ('page number', 7, [4]))
    assert plainwhy.why(entry['what'], entry['why']).startswith(
        'The 2 rules found no such line on 2 pages. Compare their wording'
    )
    assert glance._plain_exec(entry['what']) == 'Running head "page number" not found on PDF 4, PDF 9'


def test_apply_writes_one_entry_for_one_label(tmp_path, monkeypatch):
    src = made(tmp_path, ['Other words'] * 8)
    rules = [
        {'label': label, 'regex': 'Zebra', 'band': 'any', 'pages': pages, 'type': 'Pagination', 'subtype': 'Footer'}
        for label, pages in (
            ('page number', [2, 2]),
            ('marks', [1, 8]),
            ('page number', [3, 3]),
            ('page number', [6, 6]),
        )
    ]
    log, _ = apply(tmp_path, src, rules, monkeypatch)
    numbers, marks = [d for d in log['deferred'] if 'was not hidden' in d['what']]
    assert numbers['what'] == 'running head "page number" was not hidden on PDF 2–3, PDF 6'
    assert (numbers['pages'], numbers['rules']) == ([2, 3, 6], [1, 3, 4])
    assert (marks['what'], marks['rule']) == ('running head "marks" was not hidden on PDF 1–8', 2)


def test_a_line_that_a_grouped_rule_names_is_counted_once(tmp_path):
    """The report counts such a line under the rules' own entry, not as a running head that is still read as well."""
    rules = [
        {'label': 'running head', 'regex': words, 'pages': [page, page], 'band': 'any'}
        for page, words in ((1, 'Harbor Days'), (2, 'Island Days'))
    ]
    deferred = added(('', 1, [1]), ('', 2, [2]))
    heads = [{'page': 1, 'text': 'Harbor Days', 'zone': 'top'}, {'page': 2, 'text': 'Island Days', 'zone': 'top'}]
    text, record = report(tmp_path, rules, {'deferred': deferred}, {'structure_rules': {'heads': heads}})
    assert [d['what'] for d in record['apply']['deferred']] == [
        'running heads were not hidden on PDF 1, PDF 2, where the line is likely still read'
    ]
    assert 'rules 1–2' in text


# ------------------------------------------------------------------ the pages where the line is likely still read come first
def looked(deferred, read, names=lambda line, n: line['rule'] == n):
    rulemisses.look_first(deferred, [{'page': page, 'rule': rule} for page, rule in read], names, in_words)
    return deferred


def test_likely_pages_come_first_and_every_page_stays():
    (entry,) = looked(added(('running head: title', 3, range(12, 19))), [(17, 3), (14, 3), (14, 3), (40, 3), (12, 8)])
    assert entry['what'] == (
        'running head "title" was not hidden on PDF 14, PDF 17, where the line is likely still read (check these 2 pages first); '
        'the rule covers PDF 12, PDF 13, PDF 14, PDF 15, PDF 16, PDF 17, PDF 18, and the other 5 pages are uncertain'
    )
    assert entry['likely_read'] == [14, 17] and entry['pages'] == list(range(12, 19))
    assert entry['why'] == rulemisses.ONE and rulemisses.missed([entry]) == {3}


def test_several_rules_of_one_label_and_a_rule_without_a_label():
    (several,) = looked(
        added(('page number', 5, [4]), ('page number', 7, [9])),
        [(9, 7), (4, 7)],
        lambda x, n: x == {'page': 9, 'rule': n},
    )
    assert several['what'].endswith(
        '(check this page first); the rules cover PDF 4, PDF 9, and the other page is uncertain'
    )
    assert rulemisses.missed([several]) == {5, 7}
    (plain,) = looked(added(('', 1, [2, 3])), [(3, 1)])
    assert plain['what'].startswith('running heads were not hidden on PDF 3, where the line')


def test_all_pages_likely_none_likely_and_a_second_call():
    (entry,) = looked(added(('marks', 2, [2, 4])), [(2, 2), (4, 2)])
    assert entry['what'] == 'running head "marks" was not hidden on PDF 2, PDF 4, where the line is likely still read'
    assert looked([dict(entry)], [(2, 2)]) == [entry]
    before = added(('marks', 2, [2, 4]))
    assert looked(added(('marks', 2, [2, 4])), []) == before and looked(added(('marks', 2, [2, 4])), [(9, 2)]) == before


def test_other_entries_are_left_alone():
    others = [
        {
            'what': 'running head "x" could not be hidden on PDF 2',
            'why': 'matched text drawn inside a form',
            'pages': [2],
            'rule': 1,
        },
        {'what': 'running head "x" (rule 1) hid nothing on PDF 2', 'why': 'other text', 'pages': [2], 'rule': 1},
        {'what': 'caption'},
        {'why': rulemisses.ONE, 'rule': 1},
    ]
    assert looked([dict(x) for x in others], [(2, 1)]) == others
    rulemisses.look_first(None, [], lambda *_: True, in_words)


def test_the_page_reads_the_new_words_as_the_same_kind_of_entry():
    (entry,) = looked(added(('title', 3, [1, 2, 3])), [(2, 3)])
    assert topics.for_exec(entry['what'], strict=True) == 'Page Furniture'
    assert glance._plain_exec(entry['what']).startswith(
        'Running head "title" not found on PDF 2, where the line is likely still read'
    )
    assert topics.short_item('text_rule_none', entry['what']).startswith('"title" on PDF 2, where')
    assert plainwhy.whys(entry['what'], [entry['why']], 3) == plainwhy.MISS
