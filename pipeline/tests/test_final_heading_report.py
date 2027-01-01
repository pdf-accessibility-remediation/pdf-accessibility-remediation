"""What the report says of a heading that a label or a subtitle was joined to: its text as the finished PDF has it (lib/apply_headings.py
log_joined_headings), each heading once, and every place where two words touch. Also the older spoken text that an accepted one took away
(lib/apply_speech.py), and the decisions that validation dropped (report.py). Made-up books only.

    python -m pytest tests/test_final_heading_report.py -q
"""

import json
import os
import subprocess
import sys

import pikepdf
import pytest
from test_band_rules import apply
from test_band_whole_lines import report
from test_hiddenlines import heard
from test_label_join_pdf import HEAD, LABEL, TITLE, chapter, result, tag_names

from lib import apply_headings, apply_joinspace, glance

BIG = {'_size': 20}
CHECK = '**CHECK**: no space between '


@pytest.fixture
def left(monkeypatch):
    """No space is written into a joined heading (lib/apply_joinspace.py), as in a book that marks few of its word breaks with a space."""
    monkeypatch.setattr(apply_joinspace, 'few_spaces_in_book', lambda _run: True)


def headings(log):
    return [(row['lines'], row['text'], row['touching']) for row in log[apply_headings.JOINED_HEADINGS]]


def opening(tmp_path, monkeypatch, lines, into=0, name='out', kinds=None, **order):
    """The log and the PDF of a chapter whose opening has these printed lines, each in a tag of its own, all joined into one of them."""
    placed = [(n, text, 72, 700 - 26 * n, BIG) for n, text in enumerate(lines)]
    tags = [((kinds or {}).get(n, 'H2'), 2, [n]) for n in range(len(lines))]
    path = chapter(tmp_path, lines=placed, tags=tags)
    names = tag_names(path, *range(4, 4 + len(lines)))
    joins = [{'obj': names[n], 'into': names[into]} for n in range(len(lines)) if n != into]
    spoken = [{'obj': names[into], 'text': order.pop('spoken')}] if 'spoken' in order else []
    return result(tmp_path, monkeypatch, path, name=name, join=joins, **({'actual_text': spoken} if spoken else {}))


# ------------------------------------------------------------------ the text, as the finished PDF has it
def test_a_label_and_its_title_are_shown_as_they_touch(tmp_path, monkeypatch, left):
    log, out = opening(tmp_path, monkeypatch, ['Chapter One', 'A Documentary Biography'], into=1, kinds={0: 'P'})
    exact = 'Chapter OneA Documentary Biography'
    assert headings(log) == [(['Chapter One'], exact, [['One', 'A']])] and heard(out)[4] == ('H2', exact)
    assert log[apply_headings.JOINED_HEADINGS][0]['page'] == 2
    (tmp_path / 'r').mkdir()
    md, record = report(tmp_path / 'r', [], log)
    assert f'| Chapter One | {exact} | {CHECK}"One" and "A" |' in md and 'Chapter One A Documentary' not in md
    assert '**Check the spaces in 1 joined heading.**' in md
    assert record['apply'][apply_headings.JOINED_HEADINGS] == log[apply_headings.JOINED_HEADINGS]
    page = (tmp_path / 'r' / 'run' / 'review.html').read_text(encoding='utf-8')
    assert exact in page and 'no space between "One" and "A"' in page.replace('&quot;', '"')
    assert 'Check the spaces in 1 joined heading.' in page and 'Chapter One A Documentary' not in page


def test_a_space_of_the_pdf_is_enough(tmp_path, monkeypatch):
    log, _out = opening(tmp_path, monkeypatch, ['Chapter One ', 'A Documentary Biography'], into=1, kinds={0: 'P'})
    assert [row[1:] for row in headings(log)] == [('Chapter One A Documentary Biography', [])]
    (tmp_path / 'r').mkdir()
    md, _record = report(tmp_path / 'r', [], log)
    assert '| Chapter One A Documentary Biography | OK |' in md and 'Check the spaces' not in md


def test_several_lines_make_one_row(tmp_path, monkeypatch, left):
    """fishers PDF 132: each line that was folded in had a row of its own, with a longer title every time."""
    lines = ['Discipline, Purification,', 'and Indiscipline among', 'State Agents ', 'and Fishers']
    log, out = opening(tmp_path, monkeypatch, lines)
    assert len(log['joined']) == 3
    ((joined, text, touching),) = headings(log)
    assert [' '.join(line.split()) for line in joined] == [' '.join(line.split()) for line in lines[1:]]
    assert text == ''.join(lines) == heard(out)[4][1]
    assert touching == [['Purification,', 'and'], ['among', 'State']]
    (tmp_path / 'r').mkdir()
    md, _record = report(tmp_path / 'r', [], log)
    assert md.count('| Discipline, Purification,') == 1
    assert f'{CHECK}"Purification," and "and", "among" and "State" |' in md


def test_a_label_and_a_subtitle_stand_in_the_order_they_are_read(tmp_path, monkeypatch, left):
    log, _out = opening(tmp_path, monkeypatch, [LABEL, TITLE, 'A Short History'], into=1, kinds={0: 'P', 2: 'P'})
    assert headings(log) == [
        ([LABEL, 'A Short History'], f'{LABEL}{TITLE}A Short History', [['3', 'The'], ['Harbor', 'A']])
    ]


def test_a_title_printed_on_two_lines_is_flagged_inside_too(tmp_path, monkeypatch, left):
    lines = [(0, LABEL, 72, 700, None), (1, 'The Old', 72, 670, BIG), (2, 'Harbor', 72, 646, BIG)]
    log, _out = result(tmp_path, monkeypatch, chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1, 2])]))
    assert headings(log) == [([LABEL], f'{LABEL}The OldHarbor', [['3', 'The'], ['Old', 'Harbor']])]


def test_a_gap_on_one_line_is_not_flagged(tmp_path, monkeypatch, left):
    """ilokano: a book without space characters. Only the place where the two lines were joined is named."""
    lines = [(0, 'CHAPTER', 72, 700, None), (2, '3', 130, 700, None), (1, TITLE, 72, 670, BIG)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0, 2]), ('H2', 2, [1])])
    log, _out = result(tmp_path, monkeypatch, path)
    assert headings(log) == [([LABEL], f'CHAPTER3{TITLE}', [['CHAPTER3', 'The']])]


def into_a_form(pdf):
    """The chapter's page drawn by a form with marked content of its own."""
    page = pdf.pages[1]
    form = pdf.make_stream(page.Contents.read_bytes())
    form.Type, form.Subtype, form.StructParents = pikepdf.Name.XObject, pikepdf.Name.Form, 9
    form.BBox, form.Resources = pikepdf.Array([0, 0, 612, 792]), page.obj.Resources
    page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=form))
    page.obj.Contents = pdf.make_stream(b'q /Fm0 Do Q')
    nums = pdf.Root.StructTreeRoot.ParentTree.Nums
    nums.extend([9, nums[3]])
    nums[3] = pikepdf.Array([])
    for tag in pdf.Root.StructTreeRoot.K[0].K:
        if tag.Pg.objgen == page.obj.objgen:
            marked = [pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=page.obj, Stm=form, MCID=int(n)) for n in tag.K]
            tag.K = pikepdf.Array(marked)


def test_a_heading_that_a_form_draws_is_read(tmp_path, monkeypatch, left):
    """The text layer of a scan is a form with marked content of its own. Its object number changes when the PDF is saved."""
    lines = [(0, LABEL, 72, 700, None), (1, 'The Old', 72, 670, BIG), (2, 'Harbor', 72, 646, BIG)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1, 2])], change=into_a_form)
    label, title = tag_names(path, 4, 5)
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': label, 'into': title}])
    assert heard(out)[4] == ('H2', f'{LABEL}The OldHarbor')
    assert headings(log) == [([LABEL], f'{LABEL}The OldHarbor', [['3', 'The'], ['Old', 'Harbor']])]


# ------------------------------------------------------------------ spoken texts
def test_a_spoken_text_inside_the_title_is_read_in_place_of_its_words(tmp_path, monkeypatch):
    inner = ('el', ('Span', 2, [2], {'ActualText': "Hawai'i"}))
    lines = [HEAD[0], (1, 'The Harbors of ', 72, 670, None), (2, 'Hawaii', 150, 670, None)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1, inner])])
    log, _out = result(tmp_path, monkeypatch, path)
    assert headings(log) == [([LABEL], f"{LABEL}The Harbors of Hawai'i", [['3', 'The']])]


def test_a_title_that_begins_with_a_spoken_text_is_flagged(tmp_path, monkeypatch):
    inner = ('el', ('Span', 2, [1], {'ActualText': "Hawai'i"}))
    lines = [HEAD[0], (1, 'Hawaii', 72, 670, None), (2, ' Harbors', 110, 670, None)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [inner, 2])])
    log, _out = result(tmp_path, monkeypatch, path)
    assert headings(log) == [([LABEL], f"{LABEL}Hawai'i Harbors", [['3', "Hawai'i"]])]


def test_a_spoken_text_in_the_marks_of_the_page_is_read_once(tmp_path, monkeypatch):
    lines = [HEAD[0], (1, 'THE HARBOR', 72, 670, {'ActualText': 'The Harbor'})]
    log, _out = result(tmp_path, monkeypatch, chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1])]))
    assert headings(log) == [([LABEL], f'{LABEL}The Harbor', [['3', 'The']])]


@pytest.mark.parametrize(
    'lines, spoken, how',
    [
        (['Chapter One', 'A Documentary Biography'], 'Chapter One A Documentary Biography', 'narrowed'),
        (
            ['Chapter One', 'A DOCUMENTARY Biography of Boats'],
            'Chapter One A Documentary Biography of Boats',
            'narrowed',
        ),
        (['Chapter One ', 'The Old HarBor and Its Boats'], 'Chapter One The Old Harbor and Its Boats', 'whole'),
    ],
    ids=['the space', 'the space and a word', 'the whole tag'],
)
def test_words_that_the_ai_corrected_are_read_once_and_at_their_place(tmp_path, monkeypatch, lines, spoken, how):
    """The step for spoken words splits the marked content of the heading, so the text can't be read from the numbers it had before."""
    log, out = opening(tmp_path, monkeypatch, lines, into=1, kinds={0: 'P'}, spoken=spoken)
    assert log['spoken_text']['items'][0]['outcome'] == how
    assert [row[1:] for row in headings(log)] == [(spoken, [])]
    with pikepdf.open(out) as pdf:
        assert ('/ActualText' in pdf.Root.StructTreeRoot.K[0].K[4]) is (how == 'whole')


# ------------------------------------------------------------------ where a space belongs
@pytest.mark.parametrize(
    'before, after, wanted',
    [
        ('e', 'A', True),
        (',', 'a', True),
        (':', 'H', True),
        ('\u201d', 'H', True),
        ('1', 'T', True),
        ('\uae00', '\ubc14', True),  # Korean has spaces
        ('e', ' ', False),
        ('\u00a0', 'A', False),
        ('-', 'A', False),
        ('\u00ad', 'a', False),
        ('\u2014', 'A', False),
        ('(', 'A', False),
        ('e', ':', False),
        ('\u7ae0', '\u6e2f', False),
        ('\u306e', '\u6e2f', False),
        ('3', '\u6e2f', False),
        ('\u3000', 'A', False),
    ],
)
def test_where_a_space_belongs(before, after, wanted):
    assert apply_headings._needs_space(before, after) is wanted


# ------------------------------------------------------------------ what else can happen
def test_a_book_without_a_join_has_no_such_list(tmp_path, monkeypatch):
    path = chapter(tmp_path, lines=[(0, TITLE, 72, 700, BIG)], tags=[('H2', 2, [0])])
    log, _out = result(tmp_path, monkeypatch, path)
    assert 'joined' not in log and apply_headings.JOINED_HEADINGS not in log


def test_a_text_that_cannot_be_read_is_a_failure_and_no_made_up_text(tmp_path, monkeypatch):
    def broken(*_args):
        raise ValueError('no such tag')

    monkeypatch.setattr(apply_headings._FinishedWords, 'read', broken)
    path = chapter(tmp_path)
    log, out = apply(tmp_path, path, [], monkeypatch)
    assert log['failed'] == [{'op': 'joined_headings', 'error': 'ValueError: no such tag'}]
    assert heard(out)[4] == ('H2', f'{LABEL}{TITLE}') and apply_headings.JOINED_HEADINGS not in log
    (tmp_path / 'r').mkdir()
    md, _record = report(tmp_path / 'r', [], log)
    assert f'{LABEL} {TITLE}' not in md and 'was not recorded' in md


def test_an_older_log_gets_no_made_up_text(tmp_path):
    row = {'page': 2, 'text': LABEL, 'into': TITLE, 'reads': f'{LABEL} {TITLE}'}
    md, _record = report(tmp_path, [], {'joined': [row]})
    assert 'How each heading reads now was not recorded' in md and f'| PDF 2 | {LABEL} | {TITLE} |' in md
    assert f'{LABEL} {TITLE}' not in md


# ------------------------------------------------------------------ the text in the table, and what a person is told to do
PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COUNTED = {'space_characters': 64, 'gaps_only': 9337}  # ilokano: words are set apart by gaps alone
ORDINARY = {'space_characters': 78200, 'gaps_only': 398}
WHOLE = "Words in this book's text layer rarely have spaces between them; check how the whole heading reads aloud."


def joined(text, touching=(), lines=('Chapter 1',), page=2):
    """The log of a run with one joined heading."""
    row = {'obj': '5 0', 'page': page, 'lines': list(lines), 'text': text, 'touching': [list(two) for two in touching]}
    return {'joined': [{'page': page, 'text': lines[0], 'into': 'x'}], apply_headings.JOINED_HEADINGS: [row]}


def written(tmp_path, log, intake=None):
    """(review.md, review.html with its own marks read, record.json) of a run with this log and this intake."""
    md, record = report(tmp_path, [], log)
    run = tmp_path / 'run'
    if intake is not None:
        (run / '_intake').mkdir()
        (run / '_intake' / 'intake.json').write_text(json.dumps(intake), encoding='utf-8')
        command = [sys.executable, os.path.join(PIPE, 'report.py'), str(run), str(tmp_path / 'audit'), '--keep']
        subprocess.run(command, check=True, capture_output=True)
        md = (run / 'review.md').read_text(encoding='utf-8')
        record = json.loads((run / 'record.json').read_text(encoding='utf-8'))
    page = (run / 'review.html').read_text(encoding='utf-8')
    return md, page.replace('&quot;', '"').replace('&#x27;', "'"), record


LEFT_OUT = 'Invisible control characters are left out of 1 row here so that the text can be read. This changes only the table, not the PDF.'
EXACTLY = 'shown exactly as its text stands in the PDF:'


@pytest.mark.parametrize('code', [0x00, 0x07, 0x08, 0x0B, 0x0C, 0x0E, 0x1C, 0x1F, 0x7F, 0x80, 0x9F], ids=hex)
def test_a_control_character_is_left_out_and_the_record_keeps_it(tmp_path, code):
    """moralfoods has a BEL after each chapter number. Python takes some of the others for white space, which would show a space that isn't there."""
    raw = f'1 {chr(code)}Health and Milk'
    log = joined(f'{raw}Rice', [[f'{chr(code)}Milk', 'Rice']], lines=[raw])
    md, page, record = written(tmp_path, log)
    assert f'| PDF 2 | 1 Health and Milk | 1 Health and MilkRice | {CHECK}"Milk" and "Rice" |' in md.splitlines()
    assert '<td>1 Health and MilkRice</td>' in page and '"Milk" and "Rice"' in page
    for text in (md, page):
        assert chr(code) not in text and 'control U+' not in text
        assert LEFT_OUT in text and EXACTLY not in text and 'without invisible control characters:' in text
    assert record['apply'][apply_headings.JOINED_HEADINGS] == log[apply_headings.JOINED_HEADINGS]


def test_a_heading_is_shown_with_its_own_signs_and_whole(tmp_path):
    text = 'Tea | Rice\t|| Milk (1900) [a](b) ' + 'and more ' * 60 + 'end'
    md, page, _record = written(tmp_path, joined(text))
    shown = 'Tea | Rice || Milk (1900) [a] (b) ' + 'and more ' * 60 + 'end'
    (row,) = [x for x in md.splitlines() if x.startswith('| PDF 2 | Chapter 1 |')]
    assert row == f'| PDF 2 | Chapter 1 | {shown.replace("|", chr(92) + "|")} | OK |'
    assert f'<td>{shown}</td>' in page
    assert EXACTLY in md and 'control character' not in md and 'control character' not in page


def test_the_note_counts_the_rows_with_an_invisible_character(tmp_path):
    """A row counts once, wherever its characters are: in the text, in a line that was joined, or in a place where words touch."""
    log = joined('1 \x07Tea\x07', lines=['\x071'])
    fine = joined('Rice')[apply_headings.JOINED_HEADINGS]
    only_line = joined('Milk', lines=['\x07'])[apply_headings.JOINED_HEADINGS]
    log[apply_headings.JOINED_HEADINGS] += fine + only_line
    md, page, record = written(tmp_path, log)
    assert LEFT_OUT.replace('1 row ', '2 rows ') in md and LEFT_OUT.replace('1 row ', '2 rows ') in page
    assert '| PDF 2 | 1 | 1 Tea | OK |' in md and '| PDF 2 | (no visible text) | Milk | OK |' in md
    assert [row['text'] for row in record['apply'][apply_headings.JOINED_HEADINGS]] == ['1 \x07Tea\x07', 'Rice', 'Milk']


def test_an_older_logs_lines_are_shown_the_same_way(tmp_path):
    md, page, _record = written(tmp_path, {'joined': [{'page': 2, 'text': '1 \x07', 'into': 'Tea | Rice'}]})
    assert '| PDF 2 | 1 | Tea \\| Rice |' in md and '<td>Tea | Rice</td>' in page
    for text in (md, page):
        assert 'control U+' not in text and '\x07' not in text and LEFT_OUT in text


@pytest.mark.parametrize('count', [1, 2])
def test_a_book_almost_without_spaces_asks_for_the_whole_heading(tmp_path, count):
    log = joined('CHAPTER1LookingBack', [['CHAPTER1', 'LookingBack']])
    log[apply_headings.JOINED_HEADINGS] *= count
    md, page, _record = written(tmp_path, log, {'word_breaks': COUNTED})
    said = 'Check how 1 joined heading reads aloud.' if count == 1 else 'Check how 2 joined headings read aloud.'
    assert f'**{said}** {WHOLE} ' in md and said in page and WHOLE in page
    places = 'the whole heading. Its lines meet at "CHAPTER1" and "LookingBack"'
    assert md.count(f'| **CHECK** {places} |') == count and places in page
    for text in (md, page):
        assert 'add the missing space' not in text and 'no space between "CHAPTER1"' not in text


def test_a_space_where_the_lines_meet_says_nothing_of_the_other_words(tmp_path):
    md, _page, _record = written(tmp_path, joined('CHAPTER1 LookingBack'), {'word_breaks': COUNTED})
    assert '| CHAPTER1 LookingBack | A space where its lines meet |' in md and WHOLE not in md


@pytest.mark.parametrize(
    'intake',
    [
        None,
        {'word_breaks': ORDINARY},
        {'word_breaks': {'space_characters': 0, 'gaps_only': 0}},
        {'word_breaks': {'space_characters': 1000, 'gaps_only': 9000}},
        {'word_breaks': None},
        {'schema': 1},
        {'word_breaks': COUNTED, 'ocr': {'mode': 'redo', 'pages_with_ocr_text': [2]}},
    ],
    ids=['no intake', 'ordinary', 'no text', 'one in ten', 'empty', 'not counted', 'read by OCR since'],
)
def test_any_other_book_asks_for_the_missing_space(tmp_path, intake):
    md, _page, _record = written(tmp_path, joined('Chapter 1Looking Back', [['1Looking', 'Back']]), intake)
    assert '**Check the spaces in 1 joined heading.**' in md and 'add the missing space' in md
    assert f'{CHECK}"1Looking" and "Back" |' in md and WHOLE not in md


# ------------------------------------------------------------------ an older spoken text that went
@pytest.mark.parametrize(
    'printed, older, removed',
    [
        ('A Quiet Press', 'Illustrations', 'Illustrations'),
        ('A QuiEt Press', 'Illustrations', 'Illustrations'),
        ('A Quiet Press', 'A  Quiet Press', None),
        ('A Quiet Press', None, None),
    ],
    ids=['not needed', 'narrowed', 'it says the same', 'none'],
)
def test_an_older_spoken_text_that_went_is_listed(tmp_path, monkeypatch, printed, older, removed):
    tag = ('P', 2, [0], {'ActualText': older}) if older else ('P', 2, [0])
    path = chapter(tmp_path, lines=[(0, printed, 72, 700, None)], tags=[tag])
    (name,) = tag_names(path, 4)
    order = {'actual_text': [{'obj': name, 'text': 'A Quiet Press'}]}
    log, _out = result(tmp_path, monkeypatch, path, **order)
    (item,) = log['spoken_text']['items']
    assert item.get('removed_text') == removed and ('removed_text' in item) is (removed is not None)
    (tmp_path / 'r').mkdir()
    md, record = report(tmp_path / 'r', [], log, order=order)
    assert ('| PDF 2 | Illustrations | A Quiet Press |' in md) is (removed is not None)
    assert ('Earlier spoken text removed from these tags' in md) is (removed is not None)
    assert record['apply']['spoken_text']['items'][0].get('removed_text') == removed


def test_a_spoken_text_on_the_whole_tag_that_replaced_another_is_listed_too(tmp_path):
    items = [{'obj': '5 0', 'page': 1, 'spoken': 'Chapter 5', 'outcome': 'whole', 'removed_text': ''}]
    order = {'actual_text': [{'obj': '5 0', 'text': 'Chapter 5'}]}
    md, _record = report(tmp_path, [], {'spoken_text': {'items': items}}, order=order)
    assert '| PDF 1 | (empty) | Chapter 5 |' in md


# ------------------------------------------------------------------ the row about the decisions
ROW = '| The pipeline applied every decision | '
LISTED = ' (listed under "Decisions Not Applied")'
DROP = {'where': 'artifacts.elements', 'item': {'obj': '9 0'}, 'why': 'not a single-run figure listed in the digest'}
REFUSED = {'op': 'artifact x', 'why': 'y'}


@pytest.mark.parametrize(
    'log, dropped, row',
    [
        ({}, 0, f'OK | 0 rejected · 0 failed{LISTED} |'),
        ({}, 2, f'**CHECK** | 0 rejected · 0 failed · 2 dropped by validation{LISTED} |'),
        ({'rejected': [REFUSED]}, 0, f'**CHECK** | 1 rejected · 0 failed{LISTED} |'),
        ({'rejected': [REFUSED]}, 1, f'**CHECK** | 1 rejected · 0 failed · 1 dropped by validation{LISTED} |'),
        (
            {'language_parts': {'refused': {'x': 3}}},
            1,
            f'**CHECK** | 0 rejected · 0 failed · 1 dropped by validation{LISTED} · 3 language tags not placed (listed under "Language Tags") |',
        ),
        (
            {'language_parts': {'refused': {'x': 3}}},
            0,
            '**CHECK** | 3 language tags not placed (listed under "Language Tags") |',
        ),
    ],
    ids=['all done', 'dropped', 'refused', 'both', 'dropped, and a language tag', 'a language tag'],
)
def test_a_dropped_decision_was_not_applied(tmp_path, log, dropped, row):
    """teika: "OK, 0 rejected" stood above "Decisions Not Applied (2)"."""
    md, _record = report(tmp_path, [], log, dropped=[DROP] * dropped)
    assert ROW + row in md.splitlines()
    listed = len(log.get('rejected') or []) + dropped
    assert (f'Decisions Not Applied ({listed})' in md) is bool(listed)


TAGS = {'language_parts': {'refused': {'x': 3}}}


def counted(tmp_path, log, dropped):
    """(the Overview's total, review.md's, the Overview's texts) of a made-up run."""
    _md, record = report(tmp_path, [], log, dropped=dropped)
    secs = record['sections']
    g = glance.glance(record, None, sections=secs)
    line = next(x for x in glance.glance_md(g) if x.startswith('**Needs a person:**'))
    return g['needs_person']['total'], int(line.split('**')[2].split()[0]), [x['text'] for x in g['issues']]


ONE, TWO = 'A decision by the AI was not used', '2 decisions by the AI were not used'
RULE = {'where': 'artifacts.text_rules', 'item': {'label': 'folio'}, 'why': 'no such line'}


@pytest.mark.parametrize(
    'log, dropped, texts',
    [
        ({}, [], []),
        ({}, [DROP], [ONE]),
        ({}, [DROP, DROP], [TWO]),
        ({}, [DROP, RULE], [ONE, 'A rule for hiding running heads or page numbers was not used: "folio"']),
        ({'rejected': [REFUSED]}, [], ['Work-order decisions not applied: ']),
        ({'rejected': [REFUSED]}, [DROP, DROP], ['Work-order decisions not applied: ', TWO]),
        ({'failed': [{'op': 'artifact x', 'error': 'KeyError'}]}, [DROP], ['Work-order decisions not applied: ', ONE]),
        (TAGS, [], ['Language tags not placed: 3 language tags not placed (listed under "Language Tags")']),
        (TAGS, [DROP], ['Language tags not placed: 3 language tags not placed (listed under "Language Tags")', ONE]),
    ],
    ids=[
        'nothing',
        'one dropped',
        'two dropped',
        'two kinds dropped',
        'refused',
        'refused and dropped',
        'failed and dropped',
        'language tags',
        'language tags and dropped',
    ],
)
def test_a_dropped_decision_counts_once(tmp_path, log, dropped, texts):
    """teika: "2 decisions by the AI were not used", and the row that says the same counted again."""
    total, shown, got = counted(tmp_path, log, dropped)
    got = [x for x in got if any(x.startswith(t) for t in texts) or 'decision' in x.lower() or 'language tag' in x]
    assert len(got) == len(texts) and all(x.startswith(t) for x, t in zip(got, texts)), got
    assert total == shown
