"""test_halves_runs.py: a word broken at a line's end whose halves are drawn in several runs each ("ex" "-revolu-" | "tionaries"; an accented letter
or a ligature in a run of its own) gets one Span with the joined word, and any word with something else in or between its runs stays as printed.
Made-up pages, no model.

    python -m pytest tests/test_halves_runs.py -q
"""

import json
import types

import pikepdf
import pytest

import hyphenpdf
from lib import apply_spoken
from test_hyphens import SOFT, WHOLE, apply_verify, lang_wo, run, spans

NL = 'NL'
ACCENT = WHOLE + [NL, {'text': 'Dict\xe9e and counterrevolution stand whole, olutionary too.'}]


def t(text, **more):
    return {'text': text, **more}


def first_page_index(pdf):
    """The page's or the form's entries of the tag-tree index, by key."""
    nums = list(pdf.Root.StructTreeRoot.ParentTree.Nums)
    return dict(zip(map(int, nums[::2]), nums[1::2]))


def check_index(path):
    """Every run in the tag tree is named by its own tag in the index."""
    with pikepdf.open(path) as pdf:
        index = first_page_index(pdf)
        entries = next(v for v in index.values() if isinstance(v, pikepdf.Array))
        for tag in pdf.objects:
            if isinstance(tag, pikepdf.Dictionary) and '/K' in tag and '/S' in tag and '/P' in tag:
                for kid in list(tag.K) if isinstance(tag.K, pikepdf.Array) else [tag.K]:
                    mcid = kid if isinstance(kid, int) else kid.get('/MCID') if '/MCID' in kid else None
                    if mcid is not None:
                        assert entries[int(mcid)].objgen == tag.objgen, (int(mcid), str(tag.S))


SHAPES = {
    '2+1': ([t('The council in'), t('augu-'), NL, t('rated a hall.')], 'inaugurated', 3),
    '1+2': ([t('The council inaugu-'), NL, t('ra'), t('ted a hall.')], 'inaugurated', 3),
    '2+2': ([t('The council in'), t('augu-'), NL, t('ra'), t('ted a hall.')], 'inaugurated', 4),
    '3+2': ([t('The council i'), t('n'), t('augu-'), NL, t('ra'), t('ted a hall.')], 'inaugurated', 5),
    'six': ([t('The council i'), t('n'), t('augu-'), NL, t('r'), t('a'), t('ted a hall.')], 'inaugurated', 6),
    'hyphen in a run of its own': ([t('The council in'), t('augu'), t('-'), NL, t('rated a hall.')], 'inaugurated', 4),
    'hyphen after one run': ([t('The council inaugu'), t('-'), NL, t('rated a hall.')], 'inaugurated', 3),
    'hyphen in the second run': ([t('The council inaugu'), {'texts': ['-', NL, 'rated a hall.']}], 'inaugurated', 2),
    'accented letter': (
        [t('We read Dic'), t('-', child=SOFT), NL, t('t'), t('\xe9'), t('e. Then on.')],
        'Dict\xe9e',
        5,
    ),
    'hyphen tag after two': (
        [t('The council in'), t('augu'), t('-', child=SOFT), NL, t('rated it.')],
        'inaugurated',
        4,
    ),
    'hyphen tag, 2+2': (
        [t('The council in'), t('augu'), t('-', child=SOFT), NL, t('ra'), t('ted it.')],
        'inaugurated',
        5,
    ),
    'blank run between': ([t('The council in'), t('augu-'), t(' '), NL, t('rated a hall.')], 'inaugurated', 4),
    'space at the end': ([t('The council in'), t('augu-'), NL, t('rated '), t('a hall.')], 'inaugurated ', 3),
}


@pytest.mark.parametrize('name', SHAPES)
def test_a_word_in_several_runs_is_joined(tmp_path, name):
    pieces, spoken, kids = SHAPES[name]
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), pieces + ACCENT)
    out, log, ver = apply_verify(tmp_path, src)
    ((said, lang, held),) = spans(out)
    assert (said, lang, len(held)) == (spoken, None, kids)
    assert log['hyphens']['joined'] == 1 and not log['hyphens']['left'] and not log['hyphens']['refused']
    assert ver['hyphens']['all_match'] and ver['hyphens']['joined'] == 1
    check_index(out)


@pytest.mark.parametrize('name', ['3+2', 'space at the end'])
def test_inside_a_form(tmp_path, name):
    pieces, spoken, kids = SHAPES[name]
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), pieces + ACCENT, form=True)
    out, _log, ver = apply_verify(tmp_path, src)
    ((said, _lang, held),) = spans(out)
    assert (said, len(held)) == (spoken, kids) and ver['hyphens']['all_match']


LINK = {'L': {'S': 'Link', 'in': 'P0'}}
SECOND = {'P1': {'S': 'P', 'in': None}}
REFUSED = {
    'seven runs': ([t('A i'), t('n'), t('au'), t('gu-'), NL, t('r'), t('a'), t('ted it.')], {}, 'halves_runs'),
    'spoken text on a run inside': ([t('It in'), t('augu-', at='augu'), NL, t('rated it.')], {}, 'spoken_owner'),
    'spoken text in a run inside': (
        [t('It in'), {'raw': ['(au) Tj /Span <</ActualText (gu)>> BDC (gu) Tj EMC (-) Tj']}, NL, t('rated it.')],
        {},
        'spoken_owner',
    ),
    'spoken text on the last run': (
        [t('It in'), t('augu-'), NL, t('rated', at='rated'), t(' it.')],
        {},
        'spoken_owner',
    ),
    'marks in another language': ([t('It in'), t('augu-', lang='fr'), NL, t('rated it.')], {}, 'language_part_of_word'),
    'a letter in a tag of its own': (
        [t('It in'), t('a', child={}), t('ugu-'), NL, t('rated it.')],
        {},
        'different_elements',
    ),
    'second half in a link': (
        [t('It in'), t('augu-'), NL, t('rated', parent='L'), t(' it.')],
        LINK,
        'different_elements',
    ),
    'the word in a link': ([t('in', parent='L'), t('augu-', parent='L'), NL, t('rated', parent='L')], LINK, 'link'),
    'two paragraphs': ([t('It in'), t('augu-'), NL, t('rated it.', parent='P1')], SECOND, 'different_elements'),
    'hidden OCR text': (
        [t('It in'), {'raw': ['3 Tr (augu-) Tj 0 Tr']}, NL, t('rated it.')],
        {},
        'ocr_invisible',
    ),
    'a raised note letter': (
        [t('It in'), t('augu-'), NL, t('rated'), {'raw': ['/F1 9 Tf 3.5 Ts (c) Tj 0 Ts /F1 11 Tf']}]
        + [NL, t('inauguratedc')],
        {},
        'text_between',
    ),
}


@pytest.mark.parametrize('name', REFUSED)
def test_a_word_with_something_else_in_its_runs_stays_as_printed(tmp_path, name):
    pieces, parents, why = REFUSED[name]
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), pieces + WHOLE, parents=parents)
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and dict(log['hyphens']['left']) == {why: 1}, log['hyphens']
    assert ver['hyphens']['all_match']


@pytest.mark.parametrize(
    'piece',
    [t('augu-', untagged=True), {'raw': ['(au) Tj /Artifact BMC (gu) Tj EMC (-) Tj']}],
    ids=['untagged', 'an artifact inside'],
)
def test_text_without_a_tag_is_not_spoken_for(tmp_path, piece):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [t('It in'), piece, NL, t('rated it.')] + WHOLE)
    out, log, _ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and log['hyphens']['joined'] == 0


@pytest.mark.parametrize(
    'order',
    [[0, 1, 3, 2], [0, 3, 1, 2], [1, 0, 2, 3], [2, 1, 0, 3]],
    ids=['before the last', 'inside', 'swapped', 'back'],
)
def test_text_that_the_tags_read_between_the_runs_is_never_swallowed(tmp_path, order):
    """The runs stand next to each other on the page, but the tag reads run 3 between them, or reads them in another order."""
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [t('It in'), t('augu-'), NL, t('rated'), t(' it in May.')] + WHOLE)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        tag = pdf.Root.StructTreeRoot.K[0].K[0]
        tag.K = pikepdf.Array(order + [int(k) for k in list(tag.K)[4:]])
        pdf.save(src)
    out, log, _ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and dict(log['hyphens']['left']) == {'not_next': 1}


def test_a_tag_between_the_runs_is_never_swallowed(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [t('It in'), t('augu-'), NL, t('rated it.')] + WHOLE)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        tag = pdf.Root.StructTreeRoot.K[0].K[0]
        note = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name.Figure,
                P=tag,
                K=pikepdf.Array(),
                Alt=pikepdf.String('A hall'),
            )
        )
        tag.K = pikepdf.Array([0, 1, note, *[int(k) for k in list(tag.K)[2:]]])
        pdf.save(src)
    out, log, _ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and dict(log['hyphens']['left']) == {'not_next': 1}


def char(mcid, text, **more):
    return {'mcid': mcid, 'mcs': None, 'text': text, **more}


def test_a_run_inside_the_word_must_hold_nothing_else(monkeypatch):
    runs = {0: [char(0, 'i'), char(0, 'n')], 1: [char(1, '-'), char(1, ' '), char(1, 'x')], 2: [char(2, 'r')]}
    monkeypatch.setattr(apply_spoken, 'run_chars', lambda _run, _pno, m: runs[m])
    monkeypatch.setattr(apply_spoken, 'elem_of', lambda *_a: None)
    keys = [(0, None), (1, None), (2, None)]
    partly = [*runs[0], runs[1][0], *runs[2]]
    assert apply_spoken._word_runs(None, 1, keys, runs[1][0], partly)[0] == 'text_between'
    runs[1].pop()  # only a space is left beside the hyphen
    assert apply_spoken._word_runs(None, 1, keys, runs[1][0], partly)[0] is None
    # the outer runs may hold other text; a run that comes back may not
    runs[0].insert(0, char(0, 'q'))
    assert apply_spoken._word_runs(None, 1, keys, runs[1][0], partly)[0] is None
    assert apply_spoken._word_runs(None, 1, [*keys, keys[0]], runs[1][0], partly)[0] == 'halves_runs'


# ------------------------------------------------------------------ languages
def test_a_language_over_a_run_inside_the_word(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [t('It in'), t('augu-'), NL, t('rated it.')] + WHOLE)
    out, log, ver = apply_verify(tmp_path, src, lang_wo([[1, 1, 0, 3, 0]], form='augu'))
    assert spans(out) == [] and sum(log['hyphens']['left'].values()) == 1
    assert len(log['language_parts']['spans']) == 1 and ver['language']['all_match']


def test_a_language_over_the_whole_word_moves_to_its_span(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [t('The Ko'), t('kin-'), NL, t('sh'), t('u of old.')] + WHOLE)
    rows = [[1, [[0, 4, 5], [1, 0, 3], [2, 0, 1], [3, 0, 0]], 0, ['inside', 'inside', 'inside']]]
    out, log, ver = apply_verify(tmp_path, src, lang_wo(rows))
    ((said, lang, held),) = spans(out)
    assert (said, lang, len(held)) == ('Kokinshu', 'ja-Latn', 4) and log['hyphens']['case_a'] == 1
    assert ver['language']['all_match'] and ver['hyphens']['all_match']


def test_a_wider_language_place_holds_the_word(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [t('The Kokin wa'), t('ka-'), NL, t('sh'), t('u of old.')] + WHOLE)
    rows = [[1, [[0, 4, 11], [1, 0, 2], [2, 0, 1], [3, 0, 0]], 0, ['inside', 'inside', 'inside']]]
    out, log, ver = apply_verify(tmp_path, src, lang_wo(rows, form='Kokin wakashu'))
    ((said, lang, held),) = spans(out)
    assert (said, lang, len(held)) == ('wakashu', None, 4) and log['hyphens']['case_b'] == 1
    assert ver['language']['all_match'] and ver['hyphens']['all_match']


# ------------------------------------------------------------------ the page, and words beside each other
def tree(path):
    """The tag tree as nested lists: types, spoken texts and MCIDs."""

    def of(tag):
        if isinstance(tag, int):
            return tag
        kids = list(tag.get('/K', [])) if isinstance(tag.get('/K'), pikepdf.Array) else [tag.K]
        return [str(tag.S), str(tag.get('/ActualText', '')), [of(k) for k in kids]]

    with pikepdf.open(path) as pdf:
        return of(pdf.Root.StructTreeRoot.K[0]), b''.join(pdf.pages[0].Contents.read_bytes().split())


@pytest.mark.parametrize('env', [{'APPLY_TEST_PAIR_FAIL': 'inaugurated'}, {'APPLY_TEST_HYPHEN_FAIL_PAGE': '1'}])
def test_a_word_that_fails_a_check_leaves_the_page_as_it_was(tmp_path, env):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), SHAPES['hyphen tag, 2+2'][0] + WHOLE)
    out, log, ver = apply_verify(tmp_path, src, env=env)
    assert spans(out) == [] and log['hyphens']['joined'] == 0 and sum(log['hyphens']['refused'].values()) == 1
    assert not log['hyphens']['written'] and ver['hyphens']['written'] == 0
    assert tree(out)[0] == tree(src)[0]
    check_index(out)


def test_a_word_over_three_lines_is_not_spoken_twice(tmp_path):
    """Its middle part is the second half of one pair and the first half of the next. The other word on the page is joined as well."""
    pieces = [t('A counter'), t('rev-'), NL, t('olution-'), NL, t('ary; it in'), t('augu-'), NL, t('rated it.')]
    out, log, ver = apply_verify(tmp_path, hyphenpdf.build(str(tmp_path / 'a.pdf'), pieces + ACCENT))
    assert [x[0] for x in spans(out)] == ['counterrevolution', 'inaugurated']
    assert dict(log['hyphens']['left']) == {'halves_runs': 1} and ver['hyphens']['all_match']


def test_verify_sees_a_run_that_is_missing_from_the_word(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), SHAPES['2+2'][0] + WHOLE)
    out, _log, _ver = apply_verify(tmp_path, src)
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        span = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and '/ActualText' in o)
        parent, moved = span.P, span.K[2]
        del span.K[2]
        parent.K.append(moved)
        for entries in first_page_index(pdf).values():
            if isinstance(entries, pikepdf.Array):
                entries[int(moved)] = parent
        pdf.save(out)
    run('verify.py', src, out)
    with open(out + '.verify.json', encoding='utf-8') as f:
        checked = json.load(f)['hyphens']
    assert not checked['all_match'] and checked['mismatches'] == 1


def test_only_words_of_three_or_more_runs_are_asked_for_letters_in_use(monkeypatch):
    letters = [char(0, x) for x in 'ab']
    monkeypatch.setattr(apply_spoken, 'run_chars', lambda *_a: letters)
    held = {'page': 1, 'hyphen': 7, 'segs': [(0, 0, 1, True)]}
    now = types.SimpleNamespace(_HY_PHRASES=[held], HY_ON={7: True})
    pair = {'first': letters[:1], 'second': letters[1:]}
    assert not apply_spoken._planned_already(now, 1, pair, 2) and apply_spoken._planned_already(now, 1, pair, 3)
    assert not apply_spoken._planned_already(now, 2, pair, 3)
