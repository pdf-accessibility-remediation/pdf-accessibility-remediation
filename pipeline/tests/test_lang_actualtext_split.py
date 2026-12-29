"""test_lang_actualtext_split.py: #223 round 22 M1 (parts 1, 2, and 2b) language-split widening & per-place retry.

    python -m pytest tests/test_lang_actualtext_split.py -q

Synthetic PDFs only (tests/langpdf.py), veraPDF off. Covers:
  - Part 1: widening a language place to its nested ActualText group's edge when the characters gained are only
    spaces or punctuation ("word ", "(word) "), non-overlap guard, and no-ActualText run unchanged.
  - Part 2: when one single-run place in a run cannot be cut, splitting the run again without that place instead
    of refusing the whole run; all-failing runs still refused as before; hyphen-pair and spoken-phrase runs unchanged.
  - Part 2b: widening a language place when extra letters/digits inside the same ActualText group are joined to
    the word with no space break (e.g. "(briihmat/a), " for "briihmat"), while never widening across a space into
    another word ("wor foo", "(wor) foo").
"""

import importlib, json, os, subprocess, sys
import pikepdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
importlib.import_module('lib.plumb_fix')
from lib import plpages, mcsplit  # noqa: E402


def _read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _run(script, *args):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, script), *map(str, args)],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    return r


def _apply_verify(tmp_path, runs, parts, name='case', extra_wo=None):
    src = langpdf.build(str(tmp_path / f'{name}_src.pdf'), runs, 'en')
    wo_data = {'language_parts': {'parts': parts}}
    if extra_wo:
        wo_data.update(extra_wo)
    wo = tmp_path / f'{name}_wo.json'
    wo.write_text(json.dumps(wo_data), encoding='utf-8')
    out = str(tmp_path / f'{name}_out.pdf')
    _run('apply.py', src, wo, out)
    _run('verify.py', src, out)
    return src, out, _read_json(out + '.log.json'), _read_json(out + '.verify.json')


def _locate(src, mcid, needle, nth=0):
    chars = [c['text'] for c in plpages.Pages(src).pages[0].chars if c.get('mcid') == mcid]
    text, pos = '', []
    for i, t in enumerate(chars):
        for ch in t:
            text += ch
            pos.append(i)
    at = -1
    for _ in range(nth + 1):
        at = text.index(needle, at + 1)
    return pos[at], pos[at + len(needle) - 1]


def _part(page, mcid, first, last, lang='sa-Latn'):
    return {'page': page, 'mcid': mcid, 'first': first, 'last': last, 'lang': lang}


# ---- Part 1: trailing space, surrounding brackets, non-overlap, no-ActualText unchanged


def test_part1_widens_trailing_space_actualtext(tmp_path):
    """Part 1: a word whose ActualText span is 'word ' widens to cover the trailing space and is tagged."""
    runs = [
        {
            'lang': 'en-US',
            'body': [
                '(The term ) Tj',
                '/Span <</ActualText (dharma )>> BDC',
                '(dharma ) Tj',
                'EMC',
                '(appears here.) Tj',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f, l = _locate(src, 0, 'dharma')
    _, _, log, v = _apply_verify(tmp_path, runs, [_part(1, 0, f, l, 'sa-Latn')], name='trail_sp')
    lp = log['language_parts']
    assert lp['split'] == 1 and not lp['refused'], lp
    assert lp['spans'][0]['text'] == 'dharma '
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert v['index']['dangling'] == 0 and v['language']['all_match'], v['language']


def test_part1_widens_brackets_and_trailing_space_actualtext(tmp_path):
    """Part 1: a word whose ActualText span is '(word) ' widens to cover the brackets and space."""
    runs = [
        {
            'lang': 'en-US',
            'body': [
                '(See ) Tj',
                '/Span <</ActualText (\\(sutra\\) )>> BDC',
                '(\\(sutra\\) ) Tj',
                'EMC',
                '(for details.) Tj',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f, l = _locate(src, 0, 'sutra')
    _, _, log, v = _apply_verify(tmp_path, runs, [_part(1, 0, f, l, 'sa-Latn')], name='brackets')
    lp = log['language_parts']
    assert lp['split'] == 1 and not lp['refused'], lp
    assert lp['spans'][0]['text'] == '(sutra) '
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert v['index']['dangling'] == 0 and v['language']['all_match'], v['language']


def test_part1_no_actualtext_splits_identically(tmp_path):
    """Part 1: a run with no ActualText group splits identically to before (no widening)."""
    runs = [{'lang': 'en-US', 'text': 'See (sutra) for details.'}]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f, l = _locate(src, 0, 'sutra')
    _, _, log, v = _apply_verify(tmp_path, runs, [_part(1, 0, f, l, 'sa-Latn')], name='no_at')
    lp = log['language_parts']
    assert lp['split'] == 1 and not lp['refused'], lp
    assert lp['spans'][0]['text'] == 'sutra'
    assert v['language']['all_match'] and v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []


def test_part1_widening_never_overlaps_neighbor(tmp_path):
    """Part 1 + 2b: two places inside the same ActualText group must not overlap after widening."""
    runs = [
        {
            'lang': 'en-US',
            'body': [
                '(Read ) Tj',
                '/Span <</ActualText (\\(nibbana-patisannutta\\) )>> BDC',
                '(\\(nibbana-pa{isannutta\\) ) Tj',
                'EMC',
                '(and ) Tj',
                '(dharma here.) Tj',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f1, l1 = _locate(src, 0, 'nibbana-pa')
    f2, l2 = _locate(src, 0, 'isannutta')
    f3, l3 = _locate(src, 0, 'dharma')
    # Verify mcsplit.widen_cuts directly keeps non-overlapping cuts for f1..l1 and f2..l2
    pdf = pikepdf.open(src)
    ins = list(pikepdf.parse_content_stream(pdf.pages[0]))
    chars = [c['text'] for c in plpages.Pages(src).pages[0].chars if c.get('mcid') == 0]
    wid = mcsplit.widen_cuts(ins, pdf.pages[0].obj.Resources.Font, 0, [(f1, l1), (f2, l2), (f3, l3)], chars)
    assert wid == [(f1, l1), (f2, l2), (f3, l3)]  # neither overlapping candidate widened
    # End-to-end: the two colliding places are refused by Part 2, while 'dharma' in the same run IS tagged
    _, _, log, v = _apply_verify(
        tmp_path,
        runs,
        [_part(1, 0, f1, l1, 'pi'), _part(1, 0, f2, l2, 'pi'), _part(1, 0, f3, l3, 'sa-Latn')],
        name='ov',
    )
    lp = log['language_parts']
    assert lp['split'] == 1 and lp['spans'][0]['text'] == 'dharma'
    assert lp['refused'] == {'a boundary falls inside a spoken-text span': 2}, lp
    assert v['language']['all_match'] and v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []


# ---- Part 2b: joined letters widen; across-space another word does NOT widen


def test_part2b_widens_joined_letters_no_space_break(tmp_path):
    """Part 2b: extra letters joined to the word with no space break (e.g. '(briihmat/a), ' for 'briihmat') widen."""
    runs = [
        {
            'lang': 'en-US',
            'body': [
                '(The ) Tj',
                '/Span <</ActualText (\\(brahmana\\), )>> BDC',
                '(\\(briihmat/a\\), ) Tj',
                'EMC',
                '(was mentioned.) Tj',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f, l = _locate(src, 0, 'briihmat')
    _, _, log, v = _apply_verify(tmp_path, runs, [_part(1, 0, f, l, 'pi')], name='joined')
    lp = log['language_parts']
    assert lp['split'] == 1 and not lp['refused'], lp
    assert lp['spans'][0]['text'] == '(briihmat/a), '
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert v['index']['dangling'] == 0 and v['language']['all_match'], v['language']


def test_part2b_never_widens_across_space_into_another_word(tmp_path):
    """Part 2b (and Part 1): an ActualText span containing another word across a space is NOT widened and is refused."""
    runs = [
        {
            'lang': 'en-US',
            'body': [
                '(See ) Tj',
                '/Span <</ActualText (wor foo)>> BDC',
                '(wor foo) Tj',
                'EMC',
                '( and ) Tj',
                '/Span <</ActualText (\\(bar\\) baz)>> BDC',
                '(\\(bar\\) baz) Tj',
                'EMC',
                '( here.) Tj',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f1, l1 = _locate(src, 0, 'wor')
    f2, l2 = _locate(src, 0, 'bar')
    _, _, log, v = _apply_verify(
        tmp_path, runs, [_part(1, 0, f1, l1, 'sa-Latn'), _part(1, 0, f2, l2, 'sa-Latn')], name='cross_sp'
    )
    lp = log['language_parts']
    assert lp['split'] == 0 and lp['refused'] == {'a boundary falls inside a spoken-text span': 2}, lp
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []


# ---- Part 2: per-place retry drops only the uncuttable place(s) in a run


def test_part2_run_with_one_uncuttable_place_tags_others(tmp_path):
    """Part 2: when one place in a run cannot be cut, the remaining places in the same run are still tagged."""
    runs = [
        {
            'lang': 'en-US',
            'body': [
                '(First ) Tj',
                '/Span <</ActualText (wor foo)>> BDC',
                '(wor foo) Tj',
                'EMC',
                '( then dharma and karma end.) Tj',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f1, l1 = _locate(src, 0, 'wor')
    f2, l2 = _locate(src, 0, 'dharma')
    f3, l3 = _locate(src, 0, 'karma')
    _, _, log, v = _apply_verify(
        tmp_path,
        runs,
        [
            _part(1, 0, f1, l1, 'sa-Latn'),
            _part(1, 0, f2, l2, 'sa-Latn'),
            _part(1, 0, f3, l3, 'sa-Latn'),
        ],
        name='retry_one',
    )
    lp = log['language_parts']
    assert lp['split'] == 2
    assert sorted(s['text'] for s in lp['spans']) == ['dharma', 'karma']
    assert lp['refused'] == {'a boundary falls inside a spoken-text span': 1}, lp
    assert len(lp['refused_places']) == 1 and lp['refused_places'][0]['text'] == 'wor'
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert v['index']['dangling'] == 0 and v['language']['all_match'], v['language']


def test_part2_cross_text_object_place_drops_only_itself(tmp_path):
    """A place whose language is in question (#227) is the one kind still not cut across two text objects: it is refused
    alone, and the other place in the same run is tagged. A code is in question only when two or more of its word forms'
    explanations name another language (langtag.CONFLICT_MIN_FORMS, 50a7b43), so the code aly has a second form, with no
    place on this page."""
    runs = [
        {
            'lang': 'en-US',
            'outside': True,
            'body': [
                '(First dharma and Ka ) Tj',
                'ET',
                'BT /F1 11 Tf 300 740 Td',
                '(pono end.) Tj',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f1, l1 = _locate(src, 0, 'dharma')
    f2, l2 = _locate(src, 0, 'Ka pono')
    forms = [
        {
            'form': 'dharma',
            'key': 'k0',
            'group': 'unknown',
            'class': ['unknown'],
            'lang': 'sa-Latn',
            'confidence': 'high',
            'evidence': 'a Sanskrit word',
            'tag': True,
        },
        {
            'form': 'Ka pono',
            'key': 'k1',
            'group': 'unknown',
            'class': ['unknown'],
            'lang': 'aly',
            'confidence': 'high',
            'evidence': 'Anindilyakwa words',
            'tag': True,
        },
        {
            'form': 'ka mena',
            'key': 'k2',
            'group': 'unknown',
            'class': ['unknown'],
            'lang': 'aly',
            'confidence': 'high',
            'evidence': 'an Anindilyakwa phrase',
            'tag': True,
        },
    ]
    out = str(tmp_path / 'out.pdf')
    wo = tmp_path / 'wo.json'
    wo.write_text(
        json.dumps({'language_parts': {'version': 2, 'forms': forms, 'parts': [[1, 0, f1, l1, 0], [1, 0, f2, l2, 1]]}}),
        encoding='utf-8',
    )
    _run('apply.py', src, wo, out)
    _run('verify.py', src, out)
    lp, v = _read_json(out + '.log.json')['language_parts'], _read_json(out + '.verify.json')
    assert lp['split'] == 1 and lp['spans'][0]['text'] == 'dharma'
    assert lp['refused'] == {'the language code is in question': 1}, lp
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert v['index']['dangling'] == 0 and v['language']['all_match'], v['language']


def test_part2_all_uncuttable_places_refused_as_today(tmp_path):
    """Part 2: a run where every place fails is refused whole, with no Span written and each place refused once."""
    runs = [
        {
            'lang': 'en-US',
            'body': [
                '/Span <</ActualText (one two)>> BDC',
                '(one two) Tj',
                'EMC',
                '( and ) Tj',
                '/Span <</ActualText (three four)>> BDC',
                '(three four) Tj',
                'EMC',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    f1, l1 = _locate(src, 0, 'one')
    f2, l2 = _locate(src, 0, 'three')
    _, _, log, v = _apply_verify(
        tmp_path,
        runs,
        [
            _part(1, 0, f1, l1, 'sa-Latn'),
            _part(1, 0, f2, l2, 'sa-Latn'),
        ],
        name='all_bad',
    )
    lp = log['language_parts']
    assert lp['split'] == 0 and lp['spans'] == []
    assert lp['refused'] == {'a boundary falls inside a spoken-text span': 2}, lp
    assert len(lp['refused_places']) == 2
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []


def test_part2_phrase_in_run_with_uncuttable_single_place(tmp_path):
    """Part 2: a multi-run spoken phrase in a run that also has an uncuttable single-run place still succeeds."""
    runs = [
        {
            'lang': 'en-US',
            'body': [
                '(See ) Tj',
                '/Span <</ActualText (wor foo)>> BDC',
                '(wor foo) Tj',
                'EMC',
                '( then namu ) Tj',
            ],
        },
        {'lang': 'en-US', 'text': 'amida here.'},
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    # Make one P own both runs so the multi-run phrase is valid
    pdf = pikepdf.open(src, allow_overwriting_input=True)
    st = pdf.Root.StructTreeRoot
    doc = st.K[0]
    els = list(doc.K)
    els[0].K = pikepdf.Array([0, 1])
    doc.K = pikepdf.Array([els[0]])
    nums = st.ParentTree.Nums[1]
    nums[0] = els[0]
    nums[1] = els[0]
    pdf.save(src)
    fw, lw = _locate(src, 0, 'wor')
    fn, ln = _locate(src, 0, 'namu')
    fa, la = _locate(src, 1, 'amida')
    wo_data = {
        'language_parts': {
            'version': 3,
            'forms': [
                {'key': 'unknown|wor', 'form': 'wor', 'lang': 'sa-Latn', 'tag': True},
                {'key': 'passage|namu amida', 'form': 'namu amida', 'lang': 'ja-Latn', 'tag': True},
            ],
            'parts': [
                [1, 0, fw, lw, 0],
                [1, [[0, fn, ln], [1, fa, la]], 1],
            ],
        }
    }
    wo = tmp_path / 'ph_wo.json'
    wo.write_text(json.dumps(wo_data), encoding='utf-8')
    out = str(tmp_path / 'ph_out.pdf')
    _run('apply.py', src, wo, out)
    _run('verify.py', src, out)
    log = _read_json(out + '.log.json')
    v = _read_json(out + '.verify.json')
    lp = log['language_parts']
    assert lp.get('phrases') == 1, lp
    assert lp['refused'] == {'a boundary falls inside a spoken-text span': 1}, lp
    assert v['language']['all_match'] and v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
