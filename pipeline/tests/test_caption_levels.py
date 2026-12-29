"""#227 (row 39): several additional requests gave the caption "DRILLS" several levels, while the book has the same words as an H5 everywhere else
(lib/captionlevels.py), and none of them was shown the levels after the first answer (lib/morepasses.py). Made-up books, a stand-in for the AI's
answers: nothing leaves this process and the key is a dummy."""

import json

import pytest

from lib import captionlevels, morepasses
from test_band_whole_lines import report
from test_decide_allowance import live, load
from test_figure_requests_run import book, decide  # noqa: F401  (book is a fixture)
from test_more_requests import answers, extract, heads, is_more, saved_whole, table, table_audit

CAPTION, OTHER = '9001 0', '9002 0'


def head(i, level, text='DRILLS', **keys):
    return {'obj': f'{500 + i} 0', 'style': level, 'level': level, 'page': i + 1, 'text': text, **keys}


def owner(i, caption, text='DRILLS'):
    return {'obj': f'{100 + i} 0', 'page': 20 + i, 'cols': 2, 'rows': 2, 'caption': {'obj': caption, 'text': text}}


def digest(*headings, text='DRILLS'):
    return {
        'source': {'pages': 40, 'file': 'made-up.pdf'},
        'headings': list(headings),
        'elements': [],
        'figures': [],
        'tables': [],
        'tables_not_shown': [owner(0, CAPTION, text), owner(1, OTHER, text)],
    }


def answered(*rows, kind='tables', outcome='done'):
    return {
        'pass': '2',
        'kind': kind,
        'outcome': outcome,
        'kept': {'retype': [{'obj': obj, 'type': level} for obj, level in rows]},
    }


def aligned(headings, *results, text='DRILLS', **order):
    """(the captions' types afterwards, what was changed)."""
    rows = [dict(row) for result in results for row in result['kept']['retype']]
    wo = {**order, 'retype': [*order.get('retype', []), *rows]}
    changed = captionlevels.align(digest(*headings, text=text), wo, results)
    return {row['obj']: row['type'] for row in wo['retype'] if row['obj'] in (CAPTION, OTHER)}, changed


# ------------------------------------------------------------------ which level
@pytest.mark.parametrize(
    'levels, now',
    [
        (['H5', 'H5', 'H5'], 'H5'),
        (['H5', 'H5', 'H4'], 'H5'),
        (['H5', 'H5'], 'H5'),
        (['H5'], 'H2'),  # one other heading says nothing about the rest of the book
        (['H5', 'H4'], 'H2'),
        (['H5', 'H5', 'H4', 'H4'], 'H2'),
        (['H5', 'H5', 'H4', 'H3'], 'H2'),  # the most frequent, but not more than half
        ([], 'H2'),
    ],
)
def test_a_caption_gets_the_level_most_headings_with_its_words_have(levels, now):
    types, changed = aligned([head(i, level) for i, level in enumerate(levels)], answered((CAPTION, 'H2')))
    assert types == {CAPTION: now}
    assert [(x['was'], x['now'], x['page'], x['text']) for x in changed] == (
        [('H2', now, 20, 'DRILLS')] if now != 'H2' else []
    )


def test_a_caption_that_became_a_paragraph_stays_one():
    assert aligned([head(0, 'H5'), head(1, 'H5')], answered((CAPTION, 'P'))) == ({CAPTION: 'P'}, [])


@pytest.mark.parametrize('text', ['DRILLS 1', 'Drills', 'DRILLS.'])
def test_only_the_same_words_count(text):
    assert aligned([head(0, 'H5', text), head(1, 'H5', text)], answered((CAPTION, 'H2'))) == ({CAPTION: 'H2'}, [])


def test_spaces_in_the_words_do_not_count():
    types, _ = aligned(
        [head(0, 'H5', 'NEW  WORDS'), head(1, 'H5', 'NEW WORDS ')], answered((CAPTION, 'H2')), text='NEW WORDS'
    )
    assert types == {CAPTION: 'H5'}


def test_other_captions_say_nothing_about_a_caption():
    """Both captions have a style that the digest lists among its headings too. One other heading is left, which is too few."""
    listed = [head(0, 'H5'), {**head(1, 'H5'), 'obj': CAPTION}, {**head(2, 'H5'), 'obj': OTHER}]
    assert aligned(listed, answered((CAPTION, 'H2'), (OTHER, 'H3'))) == ({CAPTION: 'H2', OTHER: 'H3'}, [])


# ------------------------------------------------------------------ no level is skipped because of it
NOTES = [(5, 'NOTES'), (6, 'NOTES')]  # the pages of the two headings that say which level the words have


def placed(given, usual, *others, page=3, pages=None, caption=CAPTION):
    """A digest and an answer: the caption "NOTES" of a table on `page`, given one level, while two headings on PDF 5 and 6 have the level `usual`. others:
    (level, page, text) of the book's other headings."""
    rows = sorted([*others, *((usual, *place) for place in NOTES)], key=lambda row: row[1])
    listed = [head(i, level, text, page=at) for i, (level, at, text) in enumerate(rows)]
    group = {'obj': '100 0', 'page': page, 'pages': pages or [page, page], 'caption': {'obj': caption, 'text': 'NOTES'}}
    return {**digest(*listed), 'tables_not_shown': [group]}, answered((caption, given))


def level_after(book_digest, *results, **order):
    wo = {
        **order,
        'retype': [*order.get('retype', []), *(dict(row) for result in results for row in result['kept']['retype'])],
    }
    captionlevels.align(book_digest, wo, results)
    return next(row['type'] for row in wo['retype'] if row['obj'] == CAPTION)


@pytest.mark.parametrize(
    'given, usual, others, now',
    [
        ('H2', 'H4', [('H1', 1, 'Book'), ('H2', 4, 'Part'), ('H3', 4, 'Chapter')], 'H2'),  # into it: H1, H4
        ('H3', 'H2', [('H1', 1, 'Book'), ('H2', 2, 'Part'), ('H4', 4, 'Section')], 'H3'),  # out of it: H2, H4
        ('H2', 'H4', [('H1', 1, 'Book'), ('H3', 2, 'Chapter')], 'H4'),
        ('H3', 'H2', [('H1', 1, 'Book'), ('H3', 4, 'Chapter')], 'H2'),
        ('H3', 'H4', [('H1', 1, 'Book')], 'H3'),  # one level was skipped, two would be
        ('H4', 'H3', [('H1', 1, 'Book')], 'H3'),  # and the other way it gets better
    ],
    ids=['a skip before it', 'a skip after it', 'fits below', 'fits above', 'a wider skip', 'a smaller skip'],
)
def test_a_caption_keeps_its_level_when_the_usual_one_would_skip_a_level(given, usual, others, now):
    assert level_after(*placed(given, usual, *others)) == now


@pytest.mark.parametrize(
    'others, now',
    [
        (
            [('H1', 1, 'Book'), ('H1', 3, 'Part'), ('H3', 3, 'Chapter')],
            'H2',
        ),  # right after the H1 it would skip two levels, and the digest doesn't say where it stands
        (
            [('H1', 1, 'Book'), ('H3', 3, 'Chapter'), ('H4', 3, 'Section')],
            'H4',
        ),  # it fits wherever on the page it stands
    ],
)
def test_a_caption_on_a_page_with_headings_fits_at_every_place_there(others, now):
    assert level_after(*placed('H2', 'H4', *others, ('H3', 2, 'Before'))) == now


def test_the_pages_of_a_long_table_all_count():
    others = [('H1', 1, 'Book'), ('H3', 2, 'Chapter'), ('H1', 4, 'Part')]
    assert level_after(*placed('H2', 'H4', *others)) == 'H4'
    assert level_after(*placed('H2', 'H4', *others, pages=[3, 4])) == 'H2'


def test_the_caption_of_a_list_keeps_its_level_unless_its_own_page_is_known():
    """The digest gives the first page of a list only, and headings can stand inside the list: nobody can say which one is read before the caption.
    Among the digest's `elements` it has a page of its own."""
    book_digest, result = placed(
        'H2', 'H4', ('H1', 1, 'Book'), ('H3', 2, 'Chapter'), ('H3', 4, 'Next'), ('H1', 9, 'Part')
    )
    book_digest['lists'] = book_digest.pop('tables_not_shown')
    del book_digest['lists'][0]['pages']
    assert level_after(book_digest, result) == 'H2'
    book_digest['elements'] = [{'obj': CAPTION, 'style': 'Caption', 'page': 3, 'text': 'NOTES'}]
    assert level_after(book_digest, result) == 'H4'


@pytest.mark.parametrize('page, now', [(2, 'H4'), (7, 'H2')], ids=['far before it', 'right before it'])
def test_the_caption_of_a_list_counts_only_near_its_list(page, now):
    """A list's caption that became an H2. Before the chapter's H3 it says nothing about a table many pages later; right before the table, H4 would skip a level."""
    book_digest, result = placed('H2', 'H4', ('H1', 1, 'Book'), ('H3', 3, 'Chapter'), page=8)
    book_digest['lists'] = [{'obj': '101 0', 'page': page, 'caption': {'obj': OTHER, 'text': 'A list'}}]
    assert level_after(book_digest, result, flatten=[{'obj': '101 0'}], retype=[{'obj': OTHER, 'type': 'H2'}]) == now


def test_a_book_read_in_another_order_than_its_pages():
    """The part of PDF 4 is read before PDF 2, so nobody can say what is read before the caption on PDF 3."""
    book_digest, result = placed('H2', 'H4', ('H1', 1, 'Book'), ('H3', 2, 'Chapter'), ('H3', 4, 'Later'))
    assert level_after(book_digest, result) == 'H4'
    book_digest['headings'].insert(1, book_digest['headings'].pop(2))
    assert level_after(book_digest, result) == 'H2'


def test_a_line_from_another_list_of_the_digest_counts_too():
    """A candidate that became a heading stands on PDF 2 beside the H3. Which of the two is read last isn't recorded."""
    book_digest, result = placed('H2', 'H4', ('H1', 1, 'Book'), ('H3', 2, 'Chapter'))
    for key in ('heading_candidates', 'not_shown_lines'):
        line = {'obj': '700 0', 'style': 'P', 'page': 2, 'text': 'A line'}
        assert level_after({**book_digest, key: [line]}, result) == 'H4'
        assert level_after({**book_digest, key: [line]}, result, retype=[{'obj': '700 0', 'type': 'H2'}]) == 'H2'


def test_captions_next_to_each_other_are_judged_together():
    """The second caption fits as an H4 only because the first one is an H4 too; when that one can't change, neither does the second."""
    for before, now in (('H3', 'H4'), ('H1', 'H2')):
        book_digest, first = placed('H2', 'H4', ('H1', 1, 'Book'), (before, 2, 'Chapter'))
        book_digest['tables_not_shown'].append({'obj': '101 0', 'page': 4, 'caption': {'obj': OTHER, 'text': 'NOTES'}})
        results = [first, answered((OTHER, 'H2'))]
        wo = {'retype': [dict(row) for result in results for row in result['kept']['retype']]}
        changed = captionlevels.align(book_digest, wo, results)
        assert [row['type'] for row in wo['retype']] == [now, now]
        assert len(changed) == (2 if now == 'H4' else 0)


def test_the_second_call_looks_at_the_levels_of_a_later_answer():
    """decide.py aligns the captions twice. The later answer raises the heading before the caption: what fitted then would skip a level now."""
    book_digest, result = placed('H2', 'H4', ('H1', 1, 'Book'), ('H3', 2, 'Chapter'))
    wo = {'retype': [dict(row) for row in result['kept']['retype']]}
    assert len(captionlevels.align(book_digest, wo, [result])) == 1
    assert wo['retype'] == [
        {'obj': CAPTION, 'type': 'H4', 'ai_level': 'H2'}
    ]  # the AI's level stays beside it, for the check in the finished tag tree
    wo['retype'].append({'obj': '501 0', 'type': 'H2'})
    assert captionlevels.align(book_digest, wo, [result]) == []
    assert wo['retype'][0] == {'obj': CAPTION, 'type': 'H2'}


def test_the_second_call_looks_at_the_heading_after_the_caption_too():
    book_digest, result = placed('H3', 'H2', ('H1', 1, 'Book'), ('H3', 4, 'Section'))
    wo = {'retype': [dict(row) for row in result['kept']['retype']]}
    assert len(captionlevels.align(book_digest, wo, [result])) == 1
    wo['retype'].append({'obj': '501 0', 'type': 'H4'})
    assert captionlevels.align(book_digest, wo, [result]) == []
    assert wo['retype'][0] == {'obj': CAPTION, 'type': 'H3'}


@pytest.mark.parametrize(
    'order, now',
    [
        ({'rolemap': {'H5': 'H4'}}, 'H4'),
        ({'retype': [{'obj': '500 0', 'type': 'H3'}, {'obj': '501 0', 'type': 'H3'}]}, 'H3'),
        ({'join': [{'obj': '500 0', 'into': '502 0'}]}, 'H2'),  # one is left
        ({'artifacts': {'elements': [{'obj': '501 0'}]}}, 'H2'),
        (
            {'artifacts': {'text_rules': [{'regex': '^DRILLS$', 'pages': [2, 2]}]}},
            'H2',
        ),  # a running head that is hidden
    ],
)
def test_the_levels_are_those_after_the_whole_order(order, now):
    listed = [head(2, 'H1', 'A title', page=1), head(0, 'H5'), head(1, 'H5')]
    types, _ = aligned(listed, answered((CAPTION, 'H2')), **order)
    assert types == {CAPTION: now}


@pytest.mark.parametrize(
    'result', [answered((CAPTION, 'H2'), kind='headings'), answered((CAPTION, 'H2'), outcome='stale')]
)
def test_only_a_request_about_tables_or_lists_counts(result):
    assert aligned([head(0, 'H5'), head(1, 'H5')], result) == ({CAPTION: 'H2'}, [])


def test_what_the_first_answer_decided_is_left_alone():
    wo = {'retype': [{'obj': CAPTION, 'type': 'H2'}]}
    assert captionlevels.align(digest(head(0, 'H5'), head(1, 'H5')), wo, []) == []
    assert wo == {'retype': [{'obj': CAPTION, 'type': 'H2'}]}


def test_a_second_call_starts_from_the_levels_the_requests_gave():
    book_digest, result = digest(head(0, 'H5'), head(1, 'H5')), answered((CAPTION, 'H2'))
    wo = {'retype': [dict(row) for row in result['kept']['retype']]}
    first = captionlevels.align(book_digest, wo, [result])
    assert captionlevels.align(book_digest, wo, [result]) == first
    wo['retype'].append(
        {'obj': '500 0', 'type': 'H4'}
    )  # a later answer: the two headings differ now, so nothing is proven any more
    assert captionlevels.align(book_digest, wo, [result]) == []
    assert wo['retype'][0] == {'obj': CAPTION, 'type': 'H2'}


# ------------------------------------------------------------------ what a request is shown
def shown(kind, order, **caption):
    items = [{'obj': '100 0', 'page': 3, 'cols': 2, 'rows': 2, 'items': 2, **caption}]
    return morepasses.context(kind, items, digest(head(0, 'H2', 'Lesson'), head(1, 'H1', 'NOTES')), {}, order)


@pytest.mark.parametrize('kind', ['tables', 'lists'])
def test_a_request_sees_the_levels_after_the_first_answer(kind):
    order = {'retype': [{'obj': '501 0', 'type': 'H5'}]}
    data = shown(kind, order, caption={'obj': CAPTION, 'text': 'NOTES'})
    assert [(h['text'], h['level']) for h in data['headings']] == [('NOTES', 'H5')]
    assert [(x['level'], x['headings'], x['example']) for x in data['levels_given']] == [
        ('H2', 1, 'Lesson'),
        ('H5', 1, 'NOTES'),
    ]
    plain = shown(kind, order)  # nothing here can become a heading: the request is as before
    assert plain['headings'][0]['level'] == 'H1' and 'levels_given' not in plain
    told = [morepasses.messages('', kind, x)[1]['content'][1]['text'] for x in (data, plain)]
    assert [morepasses.LEVELS_TELL in text for text in told] == [True, False]


def test_without_a_first_answer_the_books_own_levels_are_shown():
    data = shown('tables', {}, caption={'obj': CAPTION, 'text': 'NOTES'})
    assert [h['level'] for h in data['headings']] == ['H1']
    assert 'levels_given' not in data


def test_a_request_about_untagged_pages_is_as_before():
    assert [h['level'] for h in shown('unowned_content', {'retype': [{'obj': '501 0', 'type': 'H5'}]})['headings']] == [
        'H1'
    ]


@pytest.mark.parametrize('kind', ['tables', 'lists'])
def test_what_comes_from_the_first_answer_keeps_to_its_room(kind):
    """The estimate holds EXTRA_ROOM characters back, so the levels take their room from the examples."""
    long, many = 'x' * 400, range(60)
    groups = [
        {
            'obj': f'{2000 + i} 0',
            'page': 1,
            'cols': 2,
            'rows': 2,
            'items': 2,
            'first_rows': [long],
            'first_items': [long],
        }
        for i in many
    ]
    book_digest = {**digest(*[head(i, 'H2', long, style=f'S{i}') for i in many]), kind: groups}
    items = [
        {
            **groups[0],
            'obj': '100 0',
            'may_continue': {'obj': '2000 0'},
            'inside': '2000 0',
            'caption': {'obj': CAPTION, 'text': 'DRILLS'},
        }
    ]
    decision = (
        {'tables': [{'obj': g['obj'], 'header_rows': 1} for g in groups]}
        if kind == 'tables'
        else {'flatten': [{'obj': g['obj'], 'why': 'a frame'} for g in groups]}
    )
    data = morepasses.context(kind, items, book_digest, {}, decision)
    added = {k: data[k] for k in ('levels_given', 'examples', 'earlier_tables', 'outer_lists') if k in data}
    assert {'levels_given', 'examples'} <= added.keys()
    assert len(json.dumps(added, ensure_ascii=False, separators=(',', ':'))) <= morepasses.EXTRA_ROOM


# ------------------------------------------------------------------ from the answers to the work order
def captioned(i):
    return table(i, **({'caption': {'obj': CAPTION, 'text': 'DRILLS'}} if i == 120 else {}))


def test_the_live_run_and_its_replay_give_the_caption_one_level(book, tmp_path, monkeypatch):
    audit, run_dir = table_audit(book, tmp_path, 150, make=captioned), tmp_path / 'r'
    data = load(audit / 'digest.json')
    data['headings'] = [head(0, 'H1', 'Book'), *[head(i, 'H2') for i in range(1, 4)]]
    (audit / 'digest.json').write_text(json.dumps(data))
    owner_ = captioned(120)['obj']
    first = {
        'retype': [{'obj': h['obj'], 'type': 'H3', 'ai_level': 'H1'} for h in data['headings'][1:3]],
        'headings_kept': ['500 0', '503 0'],
    }
    more = {
        'flatten': [{'obj': owner_, 'why': 'a frame'}],
        'retype': [{'obj': CAPTION, 'type': 'H2', 'ai_level': 'H1'}],
    }  # the mark is never the AI's to set
    calls, code = live(
        audit, run_dir, monkeypatch, reply=answers(lambda x: {**heads(x), **first}, lambda x, _k: {**heads(x), **more})
    )
    assert code is None and len(calls) == 2
    asked = next(body for body in map(json.loads, calls) if is_more(body))
    assert {(x['level'], x['headings']) for x in extract(asked)['levels_given']} == {('H1', 1), ('H2', 1), ('H3', 2)}
    order, run = load(run_dir / 'workorder.json'), load(run_dir / 'run.json')
    assert {'obj': CAPTION, 'type': 'H3', 'ai_level': 'H2'} in order['retype']
    assert json.dumps(order).count('ai_level') == 1
    assert run['more_passes']['caption_levels'] == [
        {'obj': CAPTION, 'page': 31, 'text': 'DRILLS', 'was': 'H2', 'now': 'H3', 'same': 2}
    ]
    assert CAPTION not in json.dumps(load(run_dir / 'validation.json')['dropped'])
    replayed = decide(audit, tmp_path / 'again', '--response-file', saved_whole(run_dir, tmp_path))
    assert replayed.returncode == 0, replayed.stderr
    assert load(tmp_path / 'again' / 'workorder.json')['retype'] == order['retype']
    assert (
        load(tmp_path / 'again' / 'run.json')['more_passes']['caption_levels'] == run['more_passes']['caption_levels']
    )


def test_review_md_names_the_captions_with_the_level_the_ai_gave(tmp_path):
    """The second caption has another level since: a person chose it, so nothing is said about it."""
    changed = [
        {'obj': obj, 'page': page, 'text': 'DRILLS', 'was': 'H2', 'now': 'H5', 'same': 102}
        for obj, page in ((CAPTION, 1), (OTHER, 2))
    ]
    order = {'retype': [{'obj': CAPTION, 'type': 'H5'}, {'obj': OTHER, 'type': 'H4'}]}
    text, _ = report(
        tmp_path,
        [],
        {},
        order=order,
        run={'more_passes': {'requests': 1, 'items': {'tables': 2}, 'caption_levels': changed}},
    )
    assert '- PDF 1: "DRILLS", H2 from the AI, now H5 like at least 102 other headings' in text
    assert text.count('from the AI, now') == 1
