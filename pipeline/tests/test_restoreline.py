"""test_restoreline.py: lines that intake left hidden, read aloud again at the end of apply.py (#227): lib/restoreline.py and its hooks in apply.py
and report.py. Made-up tagged PDFs (tests/test_hiddenlines.py's); no book content.

    python -m pytest tests/test_restoreline.py -q
"""
import hashlib
import json
import os
import shutil
import sys

import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import hiddenlines, restoreline, workorder_check
from test_hiddenlines import BODY, T, book, heard
from test_hyphens import run

TITLE = 'A Winter Harbor'
EDGE = 'near the edge, but not like a running head or page number'


def record(*lines, **more):
    return {'restored': [], 'left': [{'page': p, 'text': t, 'why': w} for p, t, w in lines], 'crowded': {}, **more}


def choice(page, text, role='P', action='restore', **more):
    return {'id': restoreline.row_id(page, text), 'page': page, 'text': text, 'action': action, 'role': role, **more}


def applied(tmp_path, pages, rec, choices=None, role='intake', change=None, form=True, **order):
    """(the log, the result, the input) of apply.py and verify.py on a made-up book with intake's record beside it."""
    folder = tmp_path / '_intake'
    folder.mkdir()
    src = book(str(folder / 'intake.pdf'), pages, form=form)
    if change:
        with pikepdf.open(src, allow_overwriting_input=True) as pdf:
            change(pdf)
            pdf.save(src)
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    (folder / 'intake.json').write_text(json.dumps({'status': 'done', 'result': {'pdf': 'intake.pdf', 'sha256': sha}, 'hidden_lines': rec}))
    wo, out = tmp_path / 'wo.json', str(tmp_path / 'out.pdf')
    wo.write_text(json.dumps({**order, **({restoreline.KEY: choices} if choices is not None else {})}))
    run('apply.py', src, wo, out, f'--role={role}')
    run('verify.py', src, out)
    log, ver = (json.load(open(f'{out}.{name}.json')) for name in ('log', 'verify'))
    assert not log['failed'], log['failed']
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and ver['index']['dangling'] == 0
    return log, out, src


def numbers_of_tags(path):
    """{(type, its text): object number} of every tag under the Document."""
    with pikepdf.open(path) as pdf:
        return [e.objgen for e in pdf.Root.StructTreeRoot.K[0].K]


# ------------------------------------------------------------------ the frozen names
def test_the_id_is_the_page_and_the_sha1_of_the_stored_text():
    assert restoreline.row_id(12, 'Kāneʻohe') == 'hl:12:' + hashlib.sha1('Kāneʻohe'.encode()).hexdigest()[:8]
    assert restoreline.row_id(12, 'a') != restoreline.row_id(12, 'a ') and restoreline.row_id(1, 'a') != restoreline.row_id(2, 'a')


@pytest.mark.parametrize('why', sorted(hiddenlines.WHY))
def test_only_two_reasons_are_a_persons_to_decide(why):
    assert restoreline.offerable({'page': 1, 'text': 'x', 'why': why}) == (why in ('edge', 'words'))


def test_the_reasons_in_words_are_the_same_reasons():
    assert restoreline.offerable({'why': EDGE}) and restoreline.offerable({'why': 'the same words are hidden on other pages too'})
    assert not any(restoreline.offerable(x) for x in ({}, {'why': None}, {'why': 'x'}, None))


@pytest.mark.parametrize('before, level, after, skipped', [
    (None, 2, None, False), (None, 3, None, True), (1, 3, 3, True), (2, 3, 3, False), (2, 2, 3, False), (3, 2, 4, True), (3, 2, 3, False),
    (1, 2, 4, False),        # H1 then H4 skipped before too
])
def test_a_level_that_skips_none(before, level, after, skipped):
    assert restoreline.skips(before, level, after) == skipped


# ------------------------------------------------------------------ what is wanted
def test_what_is_wanted_and_why_not():
    rec = record((2, 'By rule', 'reused'), (3, 'Ruled', 'reused'), (4, 'Kept', 'reused'), (5, 'Edge', 'edge'), (6, 'Twice', 'words'), (6, 'Twice', 'words'),
                 (7, 'Number', 'number'), (8, 'Not asked', 'edge'))
    asked = [choice(4, 'Kept', action='keep_hidden'), choice(5, 'Edge', 'H3', reviewer='Kim'), choice(6, 'Twice'), choice(7, 'Number'), choice(9, 'Unknown'),
             {**choice(5, 'Edge'), 'id': 'hl:5:00000000'}]
    rows = restoreline.wanted(rec, asked[:5], lambda page, text: page == 3)
    assert [(r['page'], r['by'], r['role'], r['why']) for r in rows] == [
        (2, 'rule', 'P', ''), (3, 'rule', 'P', 'rule'), (4, 'rule', 'P', 'kept'), (5, 'person', 'H3', ''), (6, 'person', 'P', 'twice'),
        (7, 'person', 'P', 'not offered'), (9, 'person', 'P', 'not offered')]
    assert rows[3]['reviewer'] == 'Kim'
    assert restoreline.wanted(rec, asked[5:], lambda *a: True)[-1]['why'] == 'not offered'          # an id of another line
    assert restoreline.wanted(None, [choice(5, 'Edge')], lambda *a: False)[0]['why'] == 'no record'
    assert restoreline.wanted(rec, [choice(5, 'Edge', 'H1')], lambda *a: False)[-1]['why'] == 'role'
    assert restoreline.wanted(None, None, lambda *a: False) == [] == restoreline.wanted(record(), 'damaged', lambda *a: False)


def test_the_ai_cannot_give_the_choices():
    assert restoreline.KEY in workorder_check.PERSON


# ------------------------------------------------------------------ the whole step
PAGES = [BODY, [T(TITLE, 60, tag=None, size=14), *BODY], BODY]


def test_a_line_from_an_earlier_intake_comes_back_without_a_person(tmp_path):
    log, out, src = applied(tmp_path, PAGES, record((2, TITLE, 'reused')))
    row, = log[restoreline.LOG]
    assert row['done'] and row['by'] == 'rule' and row['role'] == 'P'
    assert heard(out)[1] == ('P', TITLE) and [x for x in heard(out) if x[1] != TITLE] == heard(src)
    was, now = numbers_of_tags(src), numbers_of_tags(out)
    assert [x for x in now if x in was] == was and len(now) == len(was) + 1          # a work order's targets keep their numbers


@pytest.mark.parametrize('why', ['edge', 'words'])
def test_a_person_has_a_line_read_as_a_heading(tmp_path, why):
    log, out, _ = applied(tmp_path, PAGES, record((2, TITLE, why)), [choice(2, TITLE, 'H2')])
    assert log[restoreline.LOG][0]['done'] and heard(out)[1] == ('H2', TITLE)
    with pikepdf.open(out) as pdf:
        assert str(pdf.Root.Outlines.First.Title) == TITLE                            # the bookmarks are made after it


def test_nothing_happens_without_a_choice_or_when_a_person_keeps_it_hidden(tmp_path):
    for name, asked in (('none', None), ('kept', [choice(2, TITLE, action='keep_hidden')])):
        folder = tmp_path / name
        folder.mkdir()
        log, out, src = applied(folder, PAGES, record((2, TITLE, 'edge')), asked)
        assert restoreline.LOG not in log and heard(out) == heard(src)


def test_a_heading_that_would_skip_a_level_is_read_as_a_paragraph(tmp_path):
    log, out, _ = applied(tmp_path, PAGES, record((2, TITLE, 'edge')), [choice(2, TITLE, 'H4')])
    row, = log[restoreline.LOG]
    assert row['done'] and row['role'] == 'P' and row['note'] == restoreline.SKIPS and heard(out)[1] == ('P', TITLE)


def test_a_line_that_goes_on_in_the_paragraph_above_is_no_heading(tmp_path):
    credit = '(Photo by the harbor office)'
    pages = [[*BODY, T('A ship at the old pier in winter', 480), T('with two boats beside it.', 491, new=False), T(credit, 502, tag=None)]]
    log, out, src = applied(tmp_path, pages, record((1, credit, 'edge')), [choice(1, credit, 'H2')])
    row, = log[restoreline.LOG]
    assert row['done'] and row['joined'] and row['role'] == 'P' and row['note'] == restoreline.PART
    assert len(heard(out)) == len(heard(src)) and heard(out)[-1][0] == 'P' and credit in heard(out)[-1][1]


def test_a_choice_for_a_line_that_is_not_there_is_refused_and_said(tmp_path):
    log, out, src = applied(tmp_path, PAGES, record((3, 'Gone Line', 'edge'), (2, TITLE, 'number')), [choice(3, 'Gone Line'), choice(2, TITLE)])
    assert [r['why'] for r in log[restoreline.LOG]] == ['not offered', 'gone'] and heard(out) == heard(src)
    assert len(log['rejected']) == 2 and restoreline.WHY['gone'] in str(log['rejected'])


def test_a_line_that_a_hiding_rule_names_stays_hidden(tmp_path):
    rule = {'label': 'running head', 'regex': TITLE, 'band': 'top', 'type': 'Pagination', 'subtype': 'Header', 'pages': [1, 3]}
    log, out, src = applied(tmp_path, PAGES, record((2, TITLE, 'reused')), artifacts={'text_rules': [rule]})
    assert log[restoreline.LOG][0]['why'] == 'rule' and TITLE not in str(heard(out))


def test_a_record_of_another_file_is_not_used(tmp_path):
    folder = tmp_path / '_intake'
    folder.mkdir()
    src = book(str(folder / 'intake.pdf'), PAGES)
    (folder / 'intake.json').write_text(json.dumps({'status': 'done', 'result': {'pdf': 'intake.pdf', 'sha256': '0' * 64}, 'hidden_lines': record((2, TITLE, 'reused'))}))
    (tmp_path / 'wo.json').write_text(json.dumps({restoreline.KEY: [choice(2, TITLE)]}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, tmp_path / 'wo.json', out, '--role=intake')
    log = json.load(open(out + '.log.json'))
    assert [r['why'] for r in log[restoreline.LOG]] == ['no record'] and heard(out) == heard(src)


def test_one_bad_line_does_not_keep_the_others_hidden(tmp_path, monkeypatch):
    """The batch fails its check: each line is then tried on its own."""
    src = book(str(tmp_path / 'b.pdf'), [[T(f'{TITLE} {n}', 60, tag=None, size=14), *BODY] for n in ('One', 'Two', 'Three')])
    rows = restoreline.wanted(record(*[(i + 1, f'{TITLE} {n}', 'reused') for i, n in enumerate(('One', 'Two', 'Three'))]), None, lambda *a: False)
    real = hiddenlines.right
    monkeypatch.setattr(hiddenlines, 'right', lambda a, b, done: 'wrong' if any(d['page'] == 2 for d in done) else real(a, b, done))

    def set_key(tag, key, value):
        tag[key] = value
    with pikepdf.open(src) as pdf:
        restoreline.apply_restores(pdf, rows, set_key)
        pdf.save(str(tmp_path / 'out.pdf'))
    assert [r['done'] for r in rows] == [True, False, True] and rows[1]['why'] == 'check'
    assert [t for _, t in heard(str(tmp_path / 'out.pdf')) if t.startswith(TITLE)] == [f'{TITLE} One', f'{TITLE} Three']


# ------------------------------------------------------------------ a page without any tag
def without_entry(pdf):
    """Page 2 as the auto-tagger leaves a page on which it hid everything: no entry in the tag-tree index."""
    pdf.Root.StructTreeRoot.ParentTreeNextKey = 3
    del pdf.pages[1].obj.StructParents
    del pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)[1]


def tagged_page(path):
    """(whether page 2 has an entry in the tag-tree index, the types of the tags it names)."""
    with pikepdf.open(path) as pdf:
        key = pdf.pages[1].obj.get('/StructParents')
        entry = None if key is None else pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree).get(int(key))
        return key is not None, [str(tag.S) for tag in entry or []]


HIDDEN_PAGE = [BODY, [T(TITLE, 60, tag=None, size=14)], BODY]


def test_a_line_on_a_page_without_any_tag_gets_the_first_one_when_a_person_chose_it(tmp_path):
    log, out, src = applied(tmp_path, HIDDEN_PAGE, record((2, TITLE, 'edge')), [choice(2, TITLE, 'H2')], change=without_entry, form=False)
    row, = log[restoreline.LOG]
    assert row['done'] and row['by'] == 'person' and tagged_page(src) == (False, [])
    assert tagged_page(out) == (True, ['/H2'] * len(TITLE.split())) and heard(out)[1] == ('H2', TITLE)      # between the text of the pages around it
    with pikepdf.open(out) as pdf:
        root = pdf.Root.StructTreeRoot
        keys = [int(k) for k in pikepdf.NumberTree(root.ParentTree)]
        assert len(keys) == len(set(keys)) and int(root.ParentTreeNextKey) > max(keys)


def test_by_the_rule_alone_no_page_gets_its_first_tag(tmp_path):
    log, out, src = applied(tmp_path, HIDDEN_PAGE, record((2, TITLE, 'reused')), change=without_entry, form=False)
    assert [r['why'] for r in log[restoreline.LOG]] == ['no entry'] and tagged_page(out) == (False, []) and heard(out) == heard(src)


def test_a_refused_line_leaves_the_page_as_it_was(tmp_path, monkeypatch):
    src = book(str(tmp_path / 'b.pdf'), HIDDEN_PAGE, form=False)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        without_entry(pdf)
        pdf.save(src)
    monkeypatch.setattr(hiddenlines, 'right', lambda *a: 'wrong')
    rows = restoreline.wanted(record((2, TITLE, 'edge')), [choice(2, TITLE)], lambda *a: False)
    out = str(tmp_path / 'out.pdf')
    with pikepdf.open(src) as pdf:
        assert restoreline.apply_restores(pdf, rows, None) == []
        pdf.save(out)
    assert rows[0]['why'] == 'check' and not rows[0]['done'] and tagged_page(out) == (False, [])


SECOND = 'Drawn by the pilot'


def mixed(tmp_path, monkeypatch, pages, rec, refused):
    """apply_restores() where the line with these words fails its check: (its rows, the result). Page 2 has no entry in the index."""
    src, out = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf')
    book(src, pages, form=False)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        without_entry(pdf)
        pdf.save(src)
    real = hiddenlines.right
    monkeypatch.setattr(hiddenlines, 'right', lambda a, b, done: 'wrong' if refused in str(heard(b)) else real(a, b, done))

    def set_key(tag, key, value):
        tag[key] = value
    rows = restoreline.wanted(rec, [choice(2, TITLE)], lambda *a: False)
    with pikepdf.open(src) as pdf:
        restoreline.apply_restores(pdf, rows, set_key)
        pdf.save(out)
    for row in rows:
        assert row['done'] == (row['text'] in str(heard(out))) == (row['text'] != refused), row
    return rows, out


def test_a_refused_choice_and_a_line_of_the_rule_on_the_same_untagged_page(tmp_path, monkeypatch):
    pages = [BODY, [T(TITLE, 60, tag=None, size=14), T(SECOND, 300, tag=None)], BODY]
    _, out = mixed(tmp_path, monkeypatch, pages, record((2, TITLE, 'edge'), (2, SECOND, 'reused')), TITLE)
    assert tagged_page(out) == (True, ['/P'] * len(SECOND.split()))


def test_a_refused_choice_does_not_change_its_page_when_another_page_gets_its_line(tmp_path, monkeypatch):
    pages = [BODY, [T(TITLE, 60, tag=None, size=14)], [T(SECOND, 60, tag=None, size=14), *BODY]]
    _, out = mixed(tmp_path, monkeypatch, pages, record((2, TITLE, 'edge'), (3, SECOND, 'reused')), TITLE)
    assert tagged_page(out) == (False, [])


# ------------------------------------------------------------------ what the report says
def test_the_report_leaves_out_what_is_read_aloud_now():
    rec = record((2, 'A', 'reused'), (3, 'B', 'edge'), to_check={'lines': [{'page': 2, 'text': 'A'}, {'page': 3, 'text': 'B'}], 'many': {}})
    log = {restoreline.LOG: [{'page': 2, 'text': 'A', 'done': True}, {'page': 3, 'text': 'B', 'done': False}]}
    now = restoreline.still_listed(rec, log)
    assert [x['text'] for x in now['left']] == ['B'] == [x['text'] for x in now['to_check']['lines']] and len(rec['left']) == 2
    assert restoreline.still_listed(rec, {}) is rec and restoreline.still_listed(rec, None) is rec


def test_intakes_note_ends_when_every_line_is_read_aloud():
    rec = record((2, 'A Line', 'reused'), to_check={'lines': [{'page': 2, 'text': 'A Line'}], 'many': {}})
    notes = [{'what': w, 'why': y, 'pages': p, 'check': c} for w, y, p, c in hiddenlines.flags(rec)]
    assert notes and hiddenlines.notes(notes, restoreline.still_listed(rec, {restoreline.LOG: [{'page': 2, 'text': 'A Line', 'done': True}]})) == []


def test_a_line_given_back_is_not_called_a_running_head_to_hide():
    def found():
        return {'heads': [{'page': 2, 'text': 'APPENDIX  1'}, {'page': 3, 'text': 'APPENDIX 2'}], 'close': [], 'maybe': [{'page': 2, 'text': 'APPENDIX 1'}], 'labels': [2]}
    log = {restoreline.LOG: [{'page': 2, 'text': 'APPENDIX 1', 'done': True}, {'page': 3, 'text': 'APPENDIX 2', 'done': False}]}
    assert restoreline.without_given_back(found(), log) == {'heads': [{'page': 3, 'text': 'APPENDIX 2'}], 'close': [], 'maybe': [], 'labels': [2]}
    assert restoreline.without_given_back(found(), {}) == found() == restoreline.without_given_back(found(), None)


def test_the_words_for_each_line():
    rows = [{'by': 'rule', 'done': True, 'role': 'P', 'why': ''}, {'by': 'person', 'done': True, 'role': 'H3', 'why': ''},
            {'by': 'person', 'done': True, 'joined': True, 'role': 'P', 'why': ''}, {'by': 'person', 'done': False, 'role': 'P', 'why': 'twice'}, {'by': 'rule', 'role': 'P', 'why': ''}]
    assert [len(xs) for _, xs in restoreline.groups(rows)] == [1, 2, 2] and restoreline.groups(None) == []
    assert [restoreline.outcome(r) for r in rows] == [', as a paragraph', ', as a level 3 heading', ', as part of the paragraph above it',
                                                      f', not read aloud: {restoreline.WHY["twice"]}', ', not read aloud: the step stopped with an error']


def test_the_report_lists_them_by_page(tmp_path):
    R = tmp_path / 'run'
    R.mkdir()
    log, out, src = applied(R, PAGES, record((2, TITLE, 'reused'), (3, 'Gone Line', 'edge')), [choice(3, 'Gone Line', reviewer='Kim')])
    folder = R / '_intake'
    kept = json.loads((folder / 'intake.json').read_text())
    original = R / 'book.pdf'
    shutil.copyfile(src, original)
    kept.update(original={'file': 'book.pdf', 'sha256': kept['result']['sha256']}, original_pages=3, tools={}, summary='tagged')
    (folder / 'intake.json').write_text(json.dumps(kept))
    run('audit.py', src, R / '_audit', '--role=intake')
    shutil.copyfile(R / 'wo.json', R / 'workorder.json')
    run('report.py', R, R / '_audit', '--pdf=out.pdf', f'--input={src}')
    md, rec = (R / 'review.md').read_text(encoding='utf-8'), json.loads((R / 'record.json').read_text())
    part = md[md.index('Hidden Lines Read Aloud Again (1 of 2)'):]
    assert f'- PDF 2 "{TITLE}", as a paragraph.' in part and '- PDF 3 "Gone Line", not read aloud: ' in part and '(chosen by Kim)' in part
    assert [r['done'] for r in rec['apply'][restoreline.LOG]] == [True, False]
    assert [x['text'] for x in rec['intake']['hidden_lines']['to_check']['lines']] == ['Gone Line'] and len(rec['intake']['hidden_lines']['left']) == 2


