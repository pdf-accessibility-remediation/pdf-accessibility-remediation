"""The suggested group of hiding rules that hid every line they name (lib/c2groups.py), from two small PDFs to one press, and the table offers that go
on over several pages: their names and their pictures."""

import copy, hashlib, json, os
from typing import Any

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name
from lib import c2groups as c2
from review import core, items as review_items, sessions
from test_c2groups import ask, refused

HEADS = {'First Part': (1, 2, 3, 4), 'Second Part': (5, 6, 7, 8), 'Third Part': (9, 10, 11, 12)}


def book(path: Any, read: dict[int, str] | None = None, lost: tuple[int, ...] = ()) -> str:
    """Twelve pages, each with its running head as decoration and a paragraph. read: a line that is read on a page, by its number. lost: the pages
    without a running head. Returns the file's hash."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(
        Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding)
    )
    for n in range(1, 13):
        page = pdf.add_blank_page(page_size=(400, 400))
        head = next(t for t, pages in HEADS.items() if n in pages)
        line = '/Artifact BMC BT /F 10 Tf 50 370 Td (%s %d) Tj ET EMC\n' % (head, n) if n not in lost else ''
        body = (read or {}).get(n, 'Words of page %d' % n)
        line += '/P <</MCID 0>> BDC BT /F 12 Tf 50 200 Td (%s) Tj ET EMC\n' % body
        page.obj.Contents = pdf.make_stream(line.encode())
        page.obj.Resources = Dictionary(Font=Dictionary(F=font))
    pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    pdf.save(path)
    pdf.close()
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def rule(head: str, **more: Any) -> dict[str, Any]:
    pages = HEADS[head]
    return {'pages': [pages[0], pages[-1]], 'regex': head + r' \d+', 'band': 'top', 'type': 'Pagination', **more}


def job(tmp_path: Any, rules: list[dict] | None = None, **pdf: Any) -> dict[str, Any]:
    """What a review gives to c2groups.kept(): the AI's order, its trial run, and the finished PDF made with it."""
    path = str(tmp_path / 'finished.pdf')
    sha = book(path, **pdf)
    rules = [rule(h) for h in HEADS] if rules is None else rules
    ai = {'source': {'sha256': sha}, 'artifacts': {'text_rules': rules}}
    digest = {'source': {'pages': 12}, 'headings': [], 'heading_candidates': []}
    hidden = [
        {'page': n, 'text': f'{h} {n}', 'card': i + 1, 'edge': 'top', 'as': 'text'}
        for i, r in enumerate(rules)
        for h, pages in HEADS.items()
        if (r.get('regex') or '').startswith(h)
        for n in pages
    ]
    return {
        'folder': str(tmp_path / 'audit'),
        'path': path,
        'items': core.build_items(ai, digest),
        'digest': digest,
        'ai': ai,
        'trial': {'hidden_lines': hidden, 'hidden_odd': []},
        'finished': {'path': path, 'sha256': sha, 'rules': rules, 'conflicts': []},
    }


def clean(got: dict) -> list[int]:
    """The numbers of the rules in the group."""
    return [int(r['id'].split(':')[1]) for g in got['groups'] if g['kind'] == c2.CLEAN for r in g['rows']]


def kept(j: dict) -> dict:
    os.makedirs(j['folder'], exist_ok=True)
    return c2.kept(**j)


def why(got: dict, i: int) -> str:
    return got['left'][f'artifacts.text_rules:{i}']


# ------------------------------------------------------------------ which rules stand in the group
def test_rules_that_hid_all_they_name_are_one_group_with_every_line(tmp_path):
    got = kept(job(tmp_path))
    (g,) = got['groups']
    assert g['kind'] == c2.CLEAN and clean(got) == [0, 1, 2] and g['ten'] is False and g['notes'] == []
    assert [(x['page'], x['text']) for r in g['rows'] for x in r['lines']] == [
        (n, f'{h} {n}') for h, pages in HEADS.items() for n in pages
    ]


@pytest.mark.parametrize(
    'pdf, said',
    [
        ({'read': {3: 'First Part 3'}}, 'still reads'),  # the same words are read further down
        ({'lost': (2,)}, 'was not found there'),
    ],
)
def test_the_finished_pdf_itself_decides(tmp_path, pdf, said):
    got = kept(job(tmp_path, **pdf))
    assert clean(got) == [1, 2] and said in why(got, 0)


def test_a_rule_on_two_pages_stays_a_card(tmp_path):
    j = job(tmp_path)
    j['trial']['hidden_lines'] = [x for x in j['trial']['hidden_lines'] if x['page'] not in (3, 4)]
    got = kept(j)
    assert clean(got) == [1, 2] and 'fewer than three pages' in why(got, 0)


@pytest.mark.parametrize('listed', ['headings', 'heading_candidates', 'lines'])
def test_a_rule_that_names_a_heading_stays_a_card(tmp_path, listed):
    j = job(tmp_path)
    heading = {'page': 6, 'text': 'Second  Part 6 '}
    if listed == 'lines':
        j['lines'] = {'lines': [heading]}
    else:
        j['digest'][listed] = [heading]
    got = kept(j)
    assert clean(got) == [0, 2] and 'may be a heading' in why(got, 1)


@pytest.mark.parametrize(
    'mark', [{'part': True}, {'kept': 'x'}, {'read': True}, {'untagged': True}, {'as': 'superscript'}]
)
def test_a_line_that_is_hidden_in_part_or_kept_keeps_its_rule_out(tmp_path, mark):
    j = job(tmp_path)
    j['trial']['hidden_lines'][0].update(mark)
    got = kept(j)
    assert clean(got) == [1, 2] and 'hidden in part' in why(got, 0)


def test_a_line_that_may_be_text_keeps_its_rule_out(tmp_path):
    j = job(tmp_path)
    j['trial']['hidden_odd'] = [{'page': 5, 'text': 'Second Part  5', 'edge': 'top'}]
    got = kept(j)
    assert clean(got) == [0, 2] and 'part of the text' in why(got, 1)


@pytest.mark.parametrize(
    'log',
    [
        {'text_rule_guard': [{'index': 2}]},
        {'text_rules_refused': [{'index': 2}]},
        {'rules_kept': [{'rule': 2}]},
        {'rules_already_hidden': [{'rule': 2}]},
        {'hidden_odd': [{'rule': 2}]},
        {'deferred': [{'rules': [2]}]},
        {'band_rules': [{'rule': 2, 'left': [{'page': 5}]}]},
    ],
)
def test_anything_the_record_says_against_a_rule_keeps_it_out(tmp_path, log):
    j = job(tmp_path)
    j['finished']['conflicts'] = c2.rule_conflicts(log)
    got = kept(j)
    assert j['finished']['conflicts'] == [2] and clean(got) == [0, 2] and 'against it' in why(got, 1)


def test_a_rule_for_a_band_without_words_or_with_no_line_of_its_own_stays_a_card(tmp_path):
    rules = [
        rule('First Part'),
        rule('Second Part'),
        rule('Third Part', orphans=True),
        rule('Third Part', regex='None'),
    ]
    got = kept(job(tmp_path, rules))
    assert clean(got) == [0, 1] and 'whole lines' in why(got, 2) and 'no line of its own' in why(got, 3)


def test_a_rule_of_another_group_or_applied_by_itself_isnt_listed_twice(tmp_path):
    j = job(tmp_path)
    got = c2.clean_rule_groups(
        j['items'], j['trial'], j['digest'], j['ai'], j['finished'], None, {'artifacts.text_rules:0'}, {}
    )
    assert [r['id'] for r in got[0]['rows']] == ['artifacts.text_rules:1', 'artifacts.text_rules:2']


def test_one_rule_alone_is_no_group(tmp_path):
    got = kept(job(tmp_path, [rule('First Part')]))
    assert clean(got) == []


@pytest.mark.parametrize('change', ['none', 'gone', 'other file', 'other rules'])
def test_without_the_result_of_these_very_rules_there_is_no_group(tmp_path, change):
    j = job(tmp_path)
    if change == 'none':
        j['finished'] = None
    elif change == 'gone':
        j['finished']['path'] += '.gone'
    elif change == 'other file':
        j['finished']['sha256'] = '0' * 64
    else:
        j['finished']['rules'] = j['finished']['rules'][:2]
    assert clean(kept(j)) == []


def test_a_new_result_makes_the_groups_again(tmp_path):
    j = job(tmp_path)
    one = kept(j)
    assert kept(j)['key'] == one['key']
    j['finished'] = {**j['finished'], 'conflicts': [1]}
    two = kept(j)
    assert two['key'] != one['key'] and clean(two) == [1, 2]


# ------------------------------------------------------------------ one press, and back
def test_one_press_part_of_a_press_and_undo(tmp_path):
    got = kept(job(tmp_path))
    ids = [r['id'] for r in got['groups'][0]['rows']]
    saved = {'decisions': {}}
    all_, e = c2.press(got, saved, ask(got, saved))
    assert {i: d['status'] for i, d in all_['decisions'].items()} == dict.fromkeys(ids, 'approved')
    back, gone, stay = c2.undo(all_, e['id'])
    assert (back['decisions'], sorted(gone), stay) == ({}, sorted(ids), 0)
    some, e = c2.press(got, saved, ask(got, saved, on=set(ids[:2])))
    assert set(some['decisions']) == set(ids[:2]) and e['left_out'] == [ids[2]]
    # "Clear choice" on one rule, then "Undo" of the rest
    del some['decisions'][ids[0]]
    back, gone, stay = c2.undo(some, e['id'])
    assert (back['decisions'], gone, stay) == ({}, [ids[1]], 1)


def test_a_press_from_an_older_list_or_on_unseen_rows_changes_nothing(tmp_path):
    got, saved = kept(job(tmp_path)), {'decisions': {}}
    req = ask(got, saved)
    assert refused(got, saved, {**req, 'token': 'old'}, 'stale') == c2.STALE
    unseen = copy.deepcopy(req)
    unseen['rows'][1]['seen'] = False
    assert refused(got, saved, unseen) == c2.NOT_SEEN
    decided = {'decisions': {req['rows'][0]['id']: {'status': 'rejected'}}}
    assert refused(got, decided, req, 'stale') == c2.STALE


def test_the_run_folder_names_its_result(tmp_path):
    reviews = tmp_path / 'reviews'
    reviews.mkdir()
    assert core.finished_result(str(reviews)) is None
    record = {
        'document': {'output': 'a.pdf', 'output_sha256': 'x'},
        'workorder': {'artifacts': {'text_rules': [{'regex': 'a'}]}},
        'apply': {'rules_kept': [{'rule': 1}]},
    }
    (tmp_path / 'record.json').write_text(json.dumps(record))
    assert core.finished_result(str(reviews)) == {
        'path': str(tmp_path / 'a.pdf'),
        'sha256': 'x',
        'rules': [{'regex': 'a'}],
        'conflicts': [1],
    }


# ------------------------------------------------------------------ tables that go on over several pages
def test_a_table_is_named_by_its_pages_and_never_by_a_number_of_the_file():
    name = review_items.scan_table_label
    assert name({'page': 30, 'pages': [30, 31, 32]}) == 'Table on PDF 30–32'
    assert name({'page': 30, 'pages': [30]}) == name({'page': 30}) == 'Table on PDF 30'
    assert name({}) == 'Table'
    targets = [
        {'kind': 'scan_table', 'offer': {'page': 4, 'pages': [4, 5]}},
        {'kind': 'scan_table', 'offer': {'page': 9}},
    ]
    review_items.label_scan_tables(targets)
    assert [t['label'] for t in targets] == ['Table on PDF 4–5', 'Table on PDF 9']


def test_a_table_card_without_a_name_says_its_page():
    label = lambda tables, obj: core.build_items(
        {'tables': [{'obj': obj, 'header_rows': 1}]}, {'source': {'pages': 9}, 'tables': tables}
    )[0]['label']
    assert label([], '77 0') == 'Table'
    assert '77 0' not in label([{'obj': '77 0', 'page': 5}], '77 0')


def test_every_picture_of_a_table_is_kept_once():
    parts = [{'page': 30, 'crop': 'a.png'}, {'page': 31, 'crop': 'b.png'}, {'page': 32}, 'odd']
    assert sessions.offer_crops({'crop': 'a.png', 'parts': parts}) == ['a.png', 'b.png']
    assert sessions.offer_crops({'crop': 'a.png'}) == ['a.png'] and sessions.offer_crops({}) == []
