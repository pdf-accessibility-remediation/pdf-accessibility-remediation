"""test_cut_by_cut.py (#227 part 2a): when the cuts of one unit make the page look different, the cuts that pass are kept and
the others are left out, each trial built from the page's original content. Synthetic PDFs; APPLY_TEST_CUT_FAIL names the
places that "look different" when they are all cut ('a+b|c').

    python -m pytest tests/test_cut_by_cut.py -q
"""

import itertools, json, os, sys

import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hyphenpdf  # noqa: E402
from test_language_phrases import apply_verify, marks, spans, wo_of  # noqa: E402
import test_hyphens as TH  # noqa: E402

LINE = [{'text': 'They read kalani and moana and velunka today.', 'lang': 'en-US'}]
AT = {w: LINE[0]['text'].index(w) for w in ('kalani', 'moana', 'velunka')}


def wo(*words):
    return wo_of([(w, 'haw', [[1, 0, AT[w], AT[w] + len(w) - 1]]) for w in words])


def good(out, v):
    """Every run and piece has one owner, the page and its text are unchanged, the tags match."""
    assert (
        v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
        and v['index']['dangling'] == 0
        and v['language']['all_match']
    )
    with pikepdf.open(out) as pdf:
        named = [
            k
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary) and '/S' in o and '/K' in o
            for k in (o.K if isinstance(o.K, pikepdf.Array) else [o.K])
            if isinstance(k, int)
        ]
    assert len(named) == len(set(named)) and set(named) == set(marks(out))


def words(log):
    return [s['text'].strip() for s in log['language_parts']['spans']]


def refused(log):
    return [(x['text'], x['why']) for x in log['language_parts']['refused_places']]


LOOK = 'the page would look different'


def test_the_places_that_pass_are_kept(tmp_path):
    _, out, log, v = apply_verify(tmp_path, [LINE], wo(*AT), env={'APPLY_TEST_CUT_FAIL': 'moana'})
    assert words(log) == ['kalani', 'velunka'] and refused(log) == [('moana', LOOK)]
    assert log['language_parts']['refused'] == {LOOK: 1} and log['language_parts']['kept_cuts'] == [
        {'page': 1, 'kept': 2, 'of': 3}
    ]
    assert len(spans(out)) == 2
    good(out, v)


def test_the_order_of_the_places_does_not_change_the_result(tmp_path):
    """Two places that each pass alone and differ together: the first in reading order stays, whatever order they come in."""
    seen = set()
    for n, order in enumerate(itertools.permutations(AT)):
        _, out, log, v = apply_verify(
            tmp_path, [LINE], wo(*order), env={'APPLY_TEST_CUT_FAIL': 'kalani+velunka'}, name=f's{n}.pdf'
        )
        seen.add((tuple(words(log)), tuple(refused(log)), json.dumps(spans(out))))
        good(out, v)
    assert len(seen) == 1 and next(iter(seen))[:2] == (('kalani', 'moana'), (('velunka', LOOK),))


def test_none_passing_is_refused_as_before(tmp_path):
    _, out, log, v = apply_verify(tmp_path, [LINE], wo(*AT), env={'APPLY_TEST_CUT_FAIL': 'kalani|moana|velunka'})
    assert (
        spans(out) == [] and log['language_parts']['refused'] == {LOOK: 3} and 'kept_cuts' not in log['language_parts']
    )
    assert len(marks(out)) == 1
    good(out, v)  # the page's original content


LONG = [
    {'text': 'They read kalani: velunk', 'lang': 'en-US'},
    {'text': 'a', 'lang': 'en-US'},
    {'text': ' and moana today.', 'lang': 'en-US'},
]


def linked(order=(0, 1, 2)):
    rows = [
        ('kalani', 'haw', [[1, 0, 10, 15]]),
        ('velunka', 'haw', [[1, [[0, 18, 23], [1, 0, 0]]]]),
        ('moana', 'haw', [[1, 2, 5, 9]]),
    ]
    return wo_of([rows[i] for i in order])


@pytest.mark.parametrize(
    'fails, kept',
    [('velunka', ['kalani', 'moana']), ('kalani', ['moana', 'velunka']), ('kalani+velunka', ['kalani', 'moana'])],
)
def test_a_place_across_runs_is_whole_or_absent(tmp_path, fails, kept):
    seen = []
    for n, order in enumerate(((0, 1, 2), (2, 1, 0))):
        _, out, log, v = apply_verify(
            tmp_path, [LONG], linked(order), env={'APPLY_TEST_CUT_FAIL': fails}, name=f'g{n}.pdf'
        )
        assert sorted(words(log)) == kept, log['language_parts']
        assert log['language_parts']['refused'] == {LOOK: 1}
        one = [s for s in log['language_parts']['spans'] if s['text'].strip() == 'velunka']
        assert [len(s['mcids']) for s in one] == ([2] if 'velunka' in kept else [])  # both its pieces, or neither
        seen.append(spans(out))
        good(out, v)
    assert seen[0] == seen[1]


def test_a_grown_place_still_gets_its_second_try(tmp_path):
    """A place #172 can try again word by word shares its run with one that passes: leaving it out would cut that run first, so
    the unit is refused as before and the words get their own try."""
    line = [{'text': 'See moana and kalani', 'lang': 'en-US'}, {'text': ' velunka now.', 'lang': 'en-US'}]
    w = wo_of([('moana', 'haw', [[1, 0, 4, 8]]), ('kalani velunka', 'haw', [[1, [[0, 14, 19], [1, 1, 7]]]])])
    w['language_parts']['parts'][1] = [1, [[0, 14, 19], [1, 1, 7]], 1, ['word']]
    _, out, log, v = apply_verify(tmp_path, [line], w, env={'APPLY_TEST_CUT_FAIL': 'kalani velunka'})
    lp = log['language_parts']
    assert (
        'kept_cuts' not in lp
        and lp['fallback']
        and sorted(words(log)) == ['kalani', 'velunka']
        and refused(log) == [('moana', LOOK)]
    )
    good(out, v)


def test_beside_a_word_broken_at_a_line_end(tmp_path):
    """Two places and a word whose halves are joined in spoken text, all in one run: the joined word is left as printed, as
    it is today when its unit fails, the passing place is tagged, and the spoken text that is written matches."""
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'Kokinshu and Manyoshu inaugu-'}, 'NL', {'text': 'rated a hall.'}] + TH.WHOLE
    )
    rows = wo_of([('Kokinshu', 'ja-Latn', [[1, 0, 0, 7]]), ('Manyoshu', 'ja-Latn', [[1, 0, 13, 20]])])
    out, log, ver = TH.apply_verify(tmp_path, src, rows, env={'APPLY_TEST_CUT_FAIL': 'Manyoshu'})
    assert words(log) == ['Kokinshu'] and refused(log) == [('Manyoshu', LOOK)] and ver['language']['all_match']
    assert log['hyphens']['refused'] == {LOOK: 1} and TH.spans(out) == [] and ver['index']['dangling'] == 0
