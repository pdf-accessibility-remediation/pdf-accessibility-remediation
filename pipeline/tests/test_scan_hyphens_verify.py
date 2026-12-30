"""test_scan_hyphens_verify.py: the marks that older runs put around the hyphens of scanned pages, as verify.py finds them again in the finished PDF
(lib/verifyhyphens.py), and what review.md says about the soft hyphens there (lib/hyphenlines.py). The soft hyphens of the hidden font are in
test_lineend_matrix.py.

    python -m pytest tests/test_scan_hyphens_verify.py -q

One made-up scanned page: hidden text in two paragraphs, three words broken at a line end and one hyphen inside a line. The text
stands in the page's own content or in a form. Each test that damages a mark names the reason that must be given for it.
"""

import json
import os
import subprocess
import sys

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import hyphenlines, verifyhyphens  # noqa: E402
from test_band_whole_lines import report  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAIN = '(-) Tj'
SOFT = '<FEFF00AD>'
TEXT = """/P <</MCID 0>> BDC BT {mode} /F1 11 Tf 72 700 Td (The keeper wrote of the remedi) Tj {first} 0 -14 Td
(ation of the old con) Tj {second} 0 -14 Td (versation with a well) Tj {inside} (known singer.) Tj ET EMC
/P <</MCID 1>> BDC BT {mode} /F1 11 Tf 72 640 Td (Another keeper came to the har) Tj {third} 0 -14 Td
(bor that day.) Tj ET EMC"""


def marked(shown=PLAIN, said=SOFT, tag='/Span', more=''):
    return f'{tag} <</ActualText {said}{more}>> BDC {shown} EMC'


def content(mode='3 Tr', **hyphens):
    return TEXT.format(mode=mode, **{'first': PLAIN, 'second': PLAIN, 'inside': PLAIN, 'third': PLAIN, **hyphens})


def build(path, text, form=False, later=False, draw='q /Fm0 Do Q', spoken=None):
    """form: the text stands in a form, which the page draws with `draw`. later: other objects come first in the file, so that the
    form gets another number. spoken: the first paragraph's tag has spoken text of its own."""
    pdf = pikepdf.new()
    font = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding)
    res = Dictionary(Font=Dictionary(F1=font))
    page = pdf.add_blank_page(page_size=(612, 792)).obj
    drawing = None
    if form:
        drawing = pdf.make_stream(text.encode('latin-1'))
        drawing.update(Dictionary(Type=Name.XObject, Subtype=Name.Form, BBox=[0, 0, 612, 792], Resources=res))
        drawing.StructParents = 0
        res = Dictionary(Font=Dictionary(F1=font), XObject=Dictionary(Fm0=drawing))
    else:
        page.StructParents = 0
    page.Resources = res
    page.Contents = pdf.make_stream(draw.encode() if form else text.encode('latin-1'))
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    doc = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, P=root, K=Array()))
    for m in (0, 1):
        kid = Dictionary(Type=Name.MCR, Stm=drawing, MCID=m) if form else m
        doc.K.append(pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P, P=doc, Pg=page, K=Array([kid]))))
    if spoken:
        doc.K[0].ActualText = pikepdf.String(spoken)
    root.K = Array([doc])
    root.ParentTree = Dictionary(Nums=Array([0, pdf.make_indirect(Array(list(doc.K)))]))
    root.ParentTreeNextKey = 1
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    if later:
        pdf.Root.AA = Dictionary({f'/X{i}': pdf.make_indirect(Dictionary(N=i)) for i in range(5)})
    pdf.save(path, deterministic_id=True)
    return str(path)


# each hyphen of TEXT: its place among the characters of its marked content, and where it stands (Helvetica's own widths)
SPOTS = {
    'first': (30, [224.85, 83.28]),
    'second': (51, [164.95, 97.28]),
    'inside': (73, [170.42, 111.28]),
    'third': (30, [226.69, 143.28]),
}


def row(stream='page', mcid=0, op_index=0, a='remedi', b='ation', page=1, hyphen='-', spot='first'):
    char, at = SPOTS[spot]
    return dict(page=page, stream=stream, mcid=mcid, op_index=op_index, char=char, at=at, a=a, b=b, hyphen=hyphen)


FIRST, SECOND = row(), row(op_index=1, a='con', b='versation', spot='second')
THIRD = row(mcid=1, a='har', b='bor', spot='third')


def log_of(*rows, **more):
    return {'found': len(rows), 'marked': len(rows), 'left': {}, 'written': list(rows), **more}


def form_number(path):
    with pikepdf.open(path) as pdf:
        return '%d %d' % pdf.pages[0].Resources.XObject.Fm0.objgen


def check(tmp_path, rows, was=None, now=None, log=None, in_tree=True, **kind):
    """scan_section() on the page before and after. kind: build()'s options for the finished PDF; `form` for both."""
    before = build(tmp_path / 'before.pdf', was or content(), form=kind.get('form', False))
    after = build(tmp_path / 'after.pdf', now or content(), **kind)
    if kind.get('form'):
        rows = [{**r, 'stream': form_number(before)} if r['stream'] == 'form' else r for r in rows]
    with pikepdf.open(after) as pdf:
        paragraphs = pdf.Root.StructTreeRoot.K[0].K
        return verifyhyphens.scan_section(
            before, after, log or log_of(*rows), 1, lambda _page, _form, m: paragraphs[m] if in_tree else None
        )


def reasons(section):
    assert not section['all_match'] and section['mismatches'] == len(section['problems'])
    return [p['why'] for p in section['problems']]


# ------------------------------------------------------------------ marks that are right
def test_a_mark_in_the_pages_content_is_found(tmp_path):
    s = check(tmp_path, [FIRST, SECOND, THIRD], now=content(first=marked(), second=marked(), third=marked()))
    assert s['all_match'] and (s['marked'], s['verified'], s['problems']) == (3, 3, [])
    assert s['soft_hyphens'] == {'original': 0, 'result': 3, 'expected': 3} and s['under_spoken_text'] == 0


def test_a_mark_in_a_form_is_found_though_saving_gave_the_form_another_number(tmp_path):
    s = check(tmp_path, [row('form')], now=content(first=marked('[0 (-)] TJ')), form=True, later=True)
    before, after = (form_number(tmp_path / f'{name}.pdf') for name in ('before', 'after'))
    assert before != after, 'the test needs a form with another number'
    assert s['all_match'] and s['verified'] == 1
    # the number in the finished PDF is not what the log holds: it could be another form's
    s = check(tmp_path, [row(after)], now=content(first=marked()), form=True, later=True)
    assert reasons(s)[0] == 'the text it belongs to was not found on the page'


def test_a_form_takes_the_drawing_mode_from_the_page(tmp_path):
    now = content(mode='', first=marked())
    s = check(tmp_path, [row('form')], now=now, form=True, draw='q 3 Tr /Fm0 Do Q')
    assert s['all_match']
    s = check(tmp_path, [row('form')], now=now, form=True)
    assert reasons(s) == ['the marked hyphen is not hidden OCR text']


def test_the_bytes_that_pikepdf_writes_are_the_ones_asked_for():
    assert bytes(pikepdf.String('\u00ad')) == verifyhyphens.SOFT_BYTES == b'\xfe\xff\x00\xad'


def test_a_soft_hyphen_that_the_original_marks_is_left_in_peace(tmp_path):
    """It stands before the new one in the same marked content, so the new one is its second."""
    was = content(first=marked())
    s = check(tmp_path, [SECOND], was=was, now=content(first=marked(), second=marked()))
    assert s['all_match'] and s['soft_hyphens'] == {'original': 1, 'result': 2, 'expected': 2}
    s = check(tmp_path, [THIRD], was=content(mode='0 Tr', first=marked()), now=content(first=marked(), third=marked()))
    assert s['all_match'], 'a publisher marks printed text too'


# ------------------------------------------------------------------ marks that are wrong
@pytest.mark.parametrize(
    ('mark', 'why'),
    [
        (marked('(i) Tj'), 'the marked character is not a hyphen'),
        (marked(said='<AD>'), 'the soft hyphen is written in a way that reading programs do not understand'),
        (marked(said='<EFBBBFC2AD>'), 'the soft hyphen is written in a way that reading programs do not understand'),
        (marked(said='()'), 'no soft hyphen is marked there'),
        (marked(said='(remediation)'), 'no soft hyphen is marked there'),
        (marked('0 Tr (-) Tj 3 Tr'), 'the marked hyphen is not hidden OCR text'),
        (marked('7 Tr (-) Tj 3 Tr'), 'the marked hyphen is not hidden OCR text'),
        (marked('(-) Tj 0 Tr'), None),
        (marked('(--) Tj'), 'the mark does not hold exactly one character'),
        (marked('(i-) Tj'), 'the mark does not hold exactly one character'),
        (marked(''), 'the mark does not hold exactly one character'),
        (marked(tag='/P'), 'the mark is not a plain Span'),
        (marked(more=' /MCID 5'), 'no soft hyphen is marked there'),
        (marked('/Span <</Lang (en)>> BDC (-) Tj EMC'), 'the mark holds more than the hyphen'),
        (marked(marked()), 'the mark holds more than the hyphen'),
        (marked(marked(), said='(x)'), 'the mark is inside other spoken text'),
        (f'/Artifact BMC {marked()} EMC', 'the hyphen is marked as decoration'),
        (PLAIN, 'no soft hyphen is marked there'),
    ],
)
def test_a_damaged_mark_is_named(tmp_path, mark, why):
    s = check(tmp_path, [FIRST], now=content(first=mark))
    if why is None:
        assert s['all_match'], 'what follows the hyphen does not count'
        return
    assert why in reasons(s) and s['verified'] == 0
    named = next(p for p in s['problems'] if p['why'] == why)
    assert (named['page'], named['word']) == (1, 'remedi-ation')


def test_a_mark_that_the_log_does_not_name_is_found(tmp_path):
    s = check(tmp_path, [FIRST], now=content(first=marked(), third=marked()))
    assert reasons(s) == ['a soft hyphen is marked that is not in the record']
    assert s['verified'] == 1 and s['soft_hyphens'] == {'original': 0, 'result': 2, 'expected': 1}


def test_a_mark_with_the_wrong_bytes_that_the_log_does_not_name_is_found(tmp_path):
    s = check(tmp_path, [FIRST], now=content(first=marked(), third=marked(said='<AD>')))
    assert reasons(s) == ['a soft hyphen is marked that is not in the record']


def test_a_log_that_names_no_mark_does_not_hide_one(tmp_path):
    log = log_of(found=1, left={'no_lang': 1})
    assert reasons(check(tmp_path, [], now=content(first=marked()), log=log)) == [
        'a soft hyphen is marked that is not in the record'
    ]
    assert check(tmp_path, [], log=log)['all_match']


def test_a_mark_moved_to_other_marked_content_is_found(tmp_path):
    s = check(tmp_path, [FIRST], now=content(third=marked()))
    assert sorted(reasons(s)) == ['a soft hyphen is marked that is not in the record', 'no soft hyphen is marked there']
    assert s['soft_hyphens']['result'] == s['soft_hyphens']['expected'], 'the count alone would not show it'


def test_a_mark_moved_to_the_next_line_of_the_same_marked_content_is_found(tmp_path):
    s = check(tmp_path, [FIRST], now=content(second=marked()))
    assert reasons(s) == ['the marked hyphen stands between other words than those recorded']
    assert s['soft_hyphens']['result'] == s['soft_hyphens']['expected']


def test_a_mark_with_another_place_in_the_order_is_found(tmp_path):
    now = content(first=marked(), second=marked())
    s = check(tmp_path, [FIRST, {**SECOND, 'op_index': 2}], now=now)
    assert 'no soft hyphen is marked there' in reasons(s) and s['verified'] == 1
    s = check(tmp_path, [FIRST, dict(FIRST)], now=now)
    assert 'the record names this mark twice' in reasons(s) and s['verified'] == 1


def test_a_hyphen_inside_a_line_is_not_a_line_end(tmp_path):
    s = check(tmp_path, [row(a='well', b='known', spot='inside')], now=content(inside=marked()))
    assert reasons(s) == ['the marked hyphen is not at the end of a line']


def test_a_soft_hyphen_of_the_original_that_is_gone_or_moved_is_found(tmp_path):
    was = content(second=marked())
    s = check(tmp_path, [THIRD], was=was, now=content(third=marked()))
    assert reasons(s) == ['a soft hyphen that the original marks is gone']
    s = check(tmp_path, [THIRD], was=was, now=content(first=marked(), third=marked()))
    assert sorted(reasons(s)) == [
        'a soft hyphen is marked that is not in the record',
        'a soft hyphen that the original marks is gone',
    ]
    assert s['soft_hyphens']['result'] == s['soft_hyphens']['expected']


def test_another_hyphen_character_or_word_than_the_recorded_one_is_found(tmp_path):
    now = content(first=marked())
    assert reasons(check(tmp_path, [row(hyphen='‐')], now=now)) == [
        'the marked hyphen is another character than the one recorded'
    ]
    for wrong in (row(b='ating'), row(a='comedi'), row(a='')):
        assert reasons(check(tmp_path, [wrong], now=now)) == [
            'the marked hyphen stands between other words than those recorded'
        ]


@pytest.mark.parametrize('form', [False, True])
def test_a_mark_moved_to_another_break_of_the_same_word_is_found(tmp_path, form):
    """The same word broken twice in one marked content: only its place tells which hyphen the record means."""

    def twice(**hyphens):
        return content(**hyphens).replace('of the old con)', 'of the remedi)').replace('(versation with', '(ation with')

    stream = 'form' if form else 'page'
    kind = dict(form=form, later=form)
    record = {**FIRST, 'stream': stream}
    assert check(tmp_path, [record], was=twice(), now=twice(first=marked()), **kind)['all_match']
    moved = check(tmp_path, [record], was=twice(), now=twice(second=marked()), **kind)
    assert reasons(moved) == ['the marked hyphen is another one than the one recorded'] and moved['verified'] == 0
    assert moved['soft_hyphens']['result'] == moved['soft_hyphens']['expected'], 'the count alone would not show it'


@pytest.mark.parametrize(
    'wrong',
    [
        {'char': 31},
        {'char': None},
        {'char': '30'},
        {'at': [224.85, 97.28]},
        {'at': [230, 83.28]},
        {'at': None},
        {'at': []},
    ],
)
def test_a_record_with_another_place_or_none_proves_nothing(tmp_path, wrong):
    s = check(tmp_path, [{**FIRST, **wrong}], now=content(first=marked()))
    assert reasons(s) == ['the marked hyphen is another one than the one recorded'] and s['verified'] == 0
    without = {k: v for k, v in FIRST.items() if k not in wrong}
    assert not check(tmp_path, [without], now=content(first=marked()))['all_match']


def test_punctuation_before_the_second_half_is_no_other_word(tmp_path):
    was, now = (text.replace('(ation', '(\\(ation') for text in (content(), content(first=marked())))
    for second in ('(ation', 'ation'):
        assert check(tmp_path, [row(b=second)], was=was, now=now)['all_match'], second


def test_a_form_drawn_twice_is_not_a_place_for_a_mark(tmp_path):
    s = check(tmp_path, [row('form')], now=content(first=marked()), form=True, draw='q /Fm0 Do Q q /Fm0 Do Q')
    assert 'its text is drawn more than once' in reasons(s) and s['verified'] == 0


def test_text_without_a_tag_or_under_other_spoken_text_is_found(tmp_path):
    now = content(first=marked())
    assert reasons(check(tmp_path, [FIRST], now=now, in_tree=False)) == ['its text is not in the tag tree']
    assert reasons(check(tmp_path, [FIRST], now=now, spoken='The keeper')) == [
        'a tag around it has spoken text or alt text of its own'
    ]


def test_a_record_that_cannot_be_right_is_found(tmp_path):
    now = content(first=marked())
    s = check(tmp_path, [FIRST, row(page=9)], now=now)
    assert 'the PDF has no such page' in reasons(s) and s['verified'] == 1
    s = check(tmp_path, [], now=now, log={**log_of(FIRST), 'marked': 4})
    assert reasons(s) == ['the record counts more or fewer marks than it lists']


def test_a_wrong_mark_of_an_older_run_is_no_changed_text(tmp_path):
    """The hyphen is still there under the mark, and the page's text is compared with it: only a record whose total is wrong is one of every page."""
    now = content(first=marked(), third=marked())
    s = check(tmp_path, [FIRST], now=now)
    assert reasons(s) and 'unproven_pages' not in s and verifyhyphens.changed_text([], s) == []
    s = check(tmp_path, [row(hyphen='x')], now=content(first=marked()))
    assert reasons(s) and verifyhyphens.changed_text([], s) == [] and verifyhyphens.changed_text([4], s) == [4]
    s = check(tmp_path, [], now=now, log={**log_of(FIRST, THIRD), 'marked': 4})
    assert reasons(s) == ['the record counts more or fewer marks than it lists']
    assert verifyhyphens.changed_text([], s) == [1]


def test_nothing_is_said_when_there_was_nothing_to_mark(tmp_path):
    pdf = build(tmp_path / 'plain.pdf', content())
    for log in ({}, {'found': 0, 'marked': 0, 'left': {}, 'written': []}):
        assert verifyhyphens.scan_section(pdf, pdf, log, 1, lambda *_: None) is None


# ------------------------------------------------------------------ verify.py itself
def verify(tmp_path, now, log, was=None, **kind):
    before = build(tmp_path / 'before.pdf', was or content(), form=kind.get('form', False))
    after = build(tmp_path / 'after.pdf', now, **kind)
    for r in (log.get('scan_hyphens') or {}).get('written') or []:
        r['stream'] = form_number(before) if r['stream'] == 'form' else r['stream']
    with open(after + '.log.json', 'w', encoding='utf-8') as f:
        json.dump(log, f)
    done = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), before, after],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    with open(after + '.verify.json', encoding='utf-8') as f:
        return json.load(f)


@pytest.mark.parametrize('form', [False, True])
def test_verify_finds_the_marks_and_no_other_change(tmp_path, form):
    stream = 'form' if form else 'page'
    log = {'scan_hyphens': log_of(row(stream), {**THIRD, 'stream': stream}, left={'no_lang': 2})}
    v = verify(tmp_path, content(first=marked(), third=marked()), log, form=form, later=True)
    s = v['scan_hyphens']
    assert s['all_match'] and s['verified'] == 2 and s['left_by_reason'] == {'no_lang': 2}
    assert v['text_pages_changed'] == [] == v['pixel_pages_differing'] and v['untagged_chars'] == 0
    assert 'spoken_text' not in v and 'hyphens' not in v


def test_verify_names_a_wrong_mark(tmp_path):
    v = verify(tmp_path, content(second=marked()), {'scan_hyphens': log_of(row())})
    assert reasons(v['scan_hyphens']) == ['the marked hyphen stands between other words than those recorded']


def test_verify_says_nothing_new_without_marks(tmp_path):
    plain = verify(tmp_path, content(), {})
    empty = verify(tmp_path, content(), {'scan_hyphens': {'found': 0, 'marked': 0, 'left': {}, 'written': []}})
    for v in (plain, empty):
        v.pop('structure_rules')  # it holds a time
        v.pop('contrast')
    assert plain == empty and 'scan_hyphens' not in plain and 'spoken_text' not in plain


def test_verify_counts_tags_under_spoken_text_without_other_spoken_text(tmp_path):
    """A language tag inside a paragraph with its own spoken text, in a run whose log holds no spoken text of the work order."""

    def tag_in_spoken_text(spoken):
        before = build(tmp_path / 'before.pdf', content(), spoken=spoken)
        after = str(tmp_path / 'after.pdf')
        with pikepdf.open(before) as pdf:
            p = pdf.Root.StructTreeRoot.K[0].K[0]
            tag = pdf.make_indirect(
                Dictionary(Type=Name.StructElem, S=Name.Span, P=p, Pg=pdf.pages[0].obj, K=Array([0]), Lang='haw')
            )
            p.K = Array([tag])
            pdf.Root.StructTreeRoot.ParentTree.Nums[1][0] = tag
            pdf.save(after)
        span = {'page': 1, 'mcid': 0, 'lang': 'haw', 'text': 'The keeper', 'parent_type': 'P'}
        log = {'language_parts': {'spans': [span]}, 'scan_hyphens': log_of(found=1, left={'no_lang': 1})}
        with open(after + '.log.json', 'w', encoding='utf-8') as f:
            json.dump(log, f)
        subprocess.run(
            [sys.executable, os.path.join(PIPE, 'verify.py'), before, after],
            env={**os.environ, 'VERAPDF': 'off'},
            capture_output=True,
            check=True,
            cwd=PIPE,
        )
        with open(after + '.verify.json', encoding='utf-8') as f:
            return json.load(f)

    v = tag_in_spoken_text('The keeper wrote')
    assert v['spoken_text']['under_spoken_text'] == 1 and not v['spoken_text']['all_match']
    assert v['scan_hyphens']['under_spoken_text'] == 1 and not v['scan_hyphens']['all_match']
    v = tag_in_spoken_text(None)
    assert 'spoken_text' not in v and v['scan_hyphens']['under_spoken_text'] == 0 and v['scan_hyphens']['all_match']


# ------------------------------------------------------------------ review.md
def found(marked_, verified=None, problems=(), **more):
    verified = marked_ if verified is None else verified
    return {
        'marked': marked_,
        'verified': verified,
        'all_match': not problems,
        'mismatches': len(problems),
        'problems': list(problems),
        'soft_hyphens': {'original': 0, 'result': marked_, 'expected': marked_},
        **more,
    }


MARKED = (
    'on scanned pages have their hyphen marked as a soft hyphen, which means that it is there only because the line ends '
    '(the OCR text itself is not changed)'
)


def test_the_line_counts_every_word_once():
    """1,300 words seen first, 1,100 of them in OCR text. 1,000 of the marks are such words, and 234 are on words that the first count
    didn't have (the spelling of a corrected page told them)."""
    words = {'line_end_words': 1300, 'joined': 150, 'left_by_reason': {'ocr_invisible': 1100, 'keep': 50}}
    (_, line) = hyphenlines.hyphen_line({}, words, found(1234, counted_as_left={'ocr_invisible': 1000}))
    assert line == (
        'Line-end hyphens (checklist 3.3): 150 of 1,534 words broken at a line end are given their whole spelling as spoken text, so a '
        f'screen reader reads them whole; 1,234 {MARKED}; 150 are left as printed (50 keep their hyphen; 100 are in OCR text).'
    )
    assert 150 + 1234 + 150 == 1534


def test_a_book_without_marks_has_the_line_it_had():
    words = {'line_end_words': 9, 'joined': 8, 'left_by_reason': {'keep': 1}}
    assert hyphenlines.hyphen_line({}, words) == hyphenlines.hyphen_line({}, words, found(0, counted_as_left={}))
    assert hyphenlines.hyphen_line({}, {}, found(0)) == [] == hyphenlines.hyphen_line({}, {})


def test_marks_on_words_that_only_the_last_step_saw():
    (_, one) = hyphenlines.hyphen_line({}, {}, found(1))
    assert ': 0 of 1 words' in one and '; 1 on scanned pages has its hyphen marked as a soft hyphen' in one
    assert 'left as printed' not in one


def test_the_line_and_the_row_count_only_marks_that_were_found():
    problem = {'page': 3, 'word': 'har-bor', 'why': 'the marked character is not a hyphen'}
    checked = found(5, 4, [problem], counted_as_left={'ocr_invisible': 4})
    words = {'line_end_words': 5, 'joined': 0, 'left_by_reason': {'ocr_invisible': 5}}
    (_, line) = hyphenlines.hyphen_line({}, words, checked)
    assert f'; 4 {MARKED}; 1 is left as printed (1 is in OCR text).' in line
    assert '**The check after the run found 1 problem with the soft hyphens marked on scanned pages.**' in line
    assert hyphenlines.scan_detail(checked, lambda ns: ', '.join(f'PDF {n}' for n in ns)) == (
        '4 of 5 marked hyphens found at the end of their line · 1 problem on PDF 3 (see "Marks for Broken Words")'
    )


@pytest.mark.parametrize('counted, first', [('ocr_invisible', {'ocr_invisible': 1}), ('mid_line', {}), (None, {})])
def test_the_first_count_of_a_mark_is_kept(tmp_path, counted, first):
    """A hyphen that op_hyphens took for one inside a line isn't among the words it counted."""
    checked = check(tmp_path, [{**FIRST, 'counted': counted}], now=content(first=marked()))
    assert checked['verified'] == 1 and checked['counted_as_left'] == first, checked


def test_a_problem_is_a_row_and_a_finding(tmp_path):
    problem = {'page': 1, 'word': 'har-bor', 'why': 'the marked character is not a hyphen'}
    log = {'scan_hyphens': log_of(FIRST, THIRD)}
    name = 'Soft hyphens on scanned pages: each one at its line end'
    for folder, checked, sign in (('good', found(2), 'OK'), ('bad', found(2, 1, [problem]), 'CHECK')):
        (tmp_path / folder).mkdir()
        md, rec = report(tmp_path / folder, [], log, checks={'scan_hyphens': checked})
        (line,) = [x for x in md.splitlines() if x.startswith(f'| {name} |')]
        assert sign in line and f'{checked["verified"]} of 2 marked hyphens found' in line, line
        rows = [x for x in rec['glance']['issues'] if x['src'] == f'check:{name}']
        assert len(rows) == (sign == 'CHECK')
    (finding,) = rows
    assert finding['pages'] == [1] and finding['where']['title'].startswith('Marks for Broken Words'), finding
    (tmp_path / 'none').mkdir()
    md, _rec = report(tmp_path / 'none', [], {})
    assert name not in md


def test_soft_hyphens_are_not_counted_as_spoken_ocr_words():
    checks = {'actual_text_spans': {'original': 0, 'result': 5}, 'scan_hyphens': found(5)}
    assert hyphenlines.other_spoken_texts(checks) == 0
    checks['actual_text_spans']['result'] = 7
    assert hyphenlines.other_spoken_texts(checks) == 2 and hyphenlines.other_spoken_texts({}) == 0


def test_only_marks_with_a_spoken_text_are_taken_off_the_spoken_texts():
    """A soft hyphen of the hidden font is no spoken text: the two that remain belong to OCR words."""
    checked = found(5, in_font={'original': 0, 'result': 5})
    checks = {'actual_text_spans': {'original': 0, 'result': 2}, 'scan_hyphens': checked}
    assert hyphenlines.other_spoken_texts(checks) == 2
    checked['soft_hyphens'], checked['in_font'] = {'original': 3, 'result': 8}, {'original': 1, 'result': 6}
    assert hyphenlines.other_spoken_texts(checks) == 2


@pytest.mark.parametrize(
    'count, said',
    [(1, 'has its hidden hyphen replaced by a soft hyphen'), (4, 'have their hidden hyphens replaced by soft hyphens')],
)
def test_the_line_says_what_became_of_a_hidden_hyphen(count, said):
    (_, line) = hyphenlines.hyphen_line({}, {}, found(count, in_font={'original': 0, 'result': count}))
    assert f'; {count} on scanned pages {said} at the same place' in line
    assert 'not changed' not in line and 'reads it' not in line and 'every other character stay as they were' in line


def test_a_long_list_of_problems_is_cut_and_says_so():
    problems = [{'page': n, 'word': 'har-bor', 'why': 'no soft hyphen is marked there'} for n in range(1, 41)]
    lines = hyphenlines.scan_check(4, {'scan_hyphens': found(40, 0, problems)}, lambda p: f'PDF {p}')
    assert lines[0] == '### 4. Marks for broken words (40)'
    assert '- PDF 30, "har-bor": no soft hyphen is marked there.' in lines and '- 10 more are in the record.' in lines
    under = {'spoken_text': {'under_spoken_text': 1, 'under_spoken_text_examples': [{'page': 2, 'text': 'kalo'}]}}
    assert '- PDF 2, "kalo"' in hyphenlines.scan_check(4, under, lambda p: f'PDF {p}')
    assert hyphenlines.scan_check(4, under, str, told=True) == [] == hyphenlines.scan_check(4, {}, str)


def test_the_report_names_the_marks_and_what_is_wrong_with_them(tmp_path):
    for name in ('good', 'bad', 'none', 'empty'):
        (tmp_path / name).mkdir()
    log = {'scan_hyphens': log_of(FIRST, THIRD)}
    md, rec = report(tmp_path / 'good', [], log, checks={'scan_hyphens': found(2)})
    assert f'; 2 {MARKED}.' in md
    assert 'Marks for Broken Words' not in md
    assert rec['apply']['scan_hyphens']['written'] == [FIRST, THIRD] and rec['verify']['scan_hyphens']['verified'] == 2

    problem = {'page': 1, 'word': 'remedi-ation', 'why': 'the marked character is not a hyphen'}
    md, rec = report(tmp_path / 'bad', [], log, checks={'scan_hyphens': found(2, 1, [problem])})
    assert 'Marks for Broken Words (1)' in md
    assert '- PDF 1, "remedi-ation": the marked character is not a hyphen.' in md
    assert '; 1 on scanned pages has its hyphen marked' in md and 'found 1 problem with the soft hyphens marked' in md
    assert rec['verify']['scan_hyphens']['problems'] == [problem]

    nothing, rec = report(tmp_path / 'none', [], {})
    assert 'scan_hyphens' not in rec['apply'] and 'soft hyphen' not in nothing
    empty, rec = report(tmp_path / 'empty', [], {'scan_hyphens': {'found': 0, 'marked': 0, 'left': {}, 'written': []}})
    assert empty == nothing and 'scan_hyphens' not in rec['apply']
