"""#176 (Executor: join words broken by a line-end hyphen for screen readers): the finder's rules (lib/hyphens), and
apply.py + verify.py on tiny made-up pages (no book content), veraPDF off. Review 03's findings by name: H1 (a pair never
costs a language tag), M1 (the publisher's hyphen Span's admission), M2 (pairs in the language late pass), L2."""

import os, sys, json, subprocess
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import affixes, hyphens as H, langjoin  # noqa: E402
import hyphenpdf, test_band_rules  # noqa: E402

WHOLE = ['NL', {'text': 'The words inaugurated, anthology, Kokinshu and wakashu stand whole here.'}]
SOFT = {'ActualText': '­'}  # a publisher's hyphen Span


def run(script, *args, env=None):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, script), *map(str, args)],
        env=dict(os.environ, VERAPDF='off', APPLY_TREE_CHECK='1', **(env or {})),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-3000:]


def apply_verify(tmp_path, src, wo=None, env=None):
    p = tmp_path / 'wo.json'
    p.write_text(json.dumps(wo or {}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, p, out, env=env)
    run('verify.py', src, out)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == []
    assert not log['failed'], log['failed']
    return out, log, ver


def spans(path):
    """Every Span with spoken text other than U+00AD: (spoken, /Lang or None, its kids as MCIDs or 'el:<ActualText or S>')."""
    out = []
    with pikepdf.open(path) as pdf:
        for o in pdf.objects:
            if not (isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/Span' and '/ActualText' in o):
                continue
            if str(o.ActualText) == '­':
                continue
            ks = list(o.K) if isinstance(o.K, pikepdf.Array) else [o.K]
            kinds = [
                int(k)
                if isinstance(k, int)
                else int(k.MCID)
                if '/MCID' in k
                else 'el:' + (str(k.ActualText) if '/ActualText' in k else str(k.get('/S')))
                for k in ks
            ]
            out.append((str(o.ActualText), str(o.Lang) if '/Lang' in o else None, kinds))
    return out


def lang_wo(rows, lang='ja-Latn', form='Kokinshu'):
    f = {
        'key': f'unknown|{form}',
        'form': form,
        'group': 'unknown',
        'class': ['unknown'],
        'lang': lang,
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': len(rows),
    }
    return {'language_parts': {'version': 3, 'forms': [f], 'parts': rows}}


# ------------------------------------------------------------------ lib/hyphens: the rules
def test_decide_order():
    from collections import Counter

    whole, inner = Counter({'inaugurated': 2}), Counter({'well-known': 1})
    assert H.decide('inaugu', 'rated', whole, inner) == ('break', 'book_whole')
    assert H.decide('well', 'known', whole, inner) == ('printed', 'book_hyphen')
    assert H.decide('1960', '70', whole, inner) == ('printed', 'number')
    assert H.decide('Anglo', 'Saxon', whole, inner) == ('printed', 'capital')
    assert H.decide('xqzv', 'wplk', Counter(), Counter())[0] == 'unsure'


def test_clean_strips_notes_and_possessives():
    assert H.clean('ing.12', 'b') == 'ing'
    assert H.clean('gels’s', 'b') == 'gels'
    assert H.clean('ers—with', 'b') == 'ers'
    assert H.clean('(lit-', 'a') == 'lit'


def test_rule1_shared_with_apply():
    cs = [{'text': t, 'top': top, 'size': 11} for t, top in (('a', 0), ('n', 0), ('-', 0), ('t', 14), ('i', 14))]
    assert H.spoken_matches_print('anti', cs)
    assert not H.spoken_matches_print('ante', cs)


# ------------------------------------------------------------------ the shapes
def test_two_runs_hyphen_in_first(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The council inaugu-'}, 'NL', {'text': 'rated a hall.'}] + WHOLE
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s_[0] for s_ in spans(out)] == ['inaugurated']
    assert log['hyphens']['joined'] == 1 and ver['hyphens']['all_match'] and ver['hyphens']['joined'] == 1


def test_one_run_across_the_line_end(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [{'texts': ['The council inaugu-', 'NL', 'rated a hall.']}] + WHOLE)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s_[0] for s_ in spans(out)] == ['inaugurated'] and ver['hyphens']['all_match']


def test_publisher_hyphen_span_moves_in_whole(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'),
        [{'text': 'The famous anthol'}, {'text': '-', 'child': SOFT}, 'NL', {'text': 'ogy of poems.'}] + WHOLE,
    )
    out, log, ver = apply_verify(tmp_path, src)
    ((spoken, lang, kinds),) = spans(out)
    assert spoken == 'anthology' and lang is None and kinds[1] == 'el:­'  # the publisher's Span keeps its U+00AD, inside
    assert ver['hyphens']['all_match']


def test_inside_a_form(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The council inaugu-'}, 'NL', {'text': 'rated a hall.'}] + WHOLE, form=True
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s_[0] for s_ in spans(out)] == ['inaugurated'] and ver['hyphens']['all_match']


def test_turned_off(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The council inaugu-'}, 'NL', {'text': 'rated a hall.'}] + WHOLE
    )
    out, log, ver = apply_verify(tmp_path, src, env={'APPLY_HYPHENS': 'off'})
    assert spans(out) == [] and log['hyphens'].get('off') and ver['hyphens']['off']


# ------------------------------------------------------------------ left as printed
@pytest.mark.parametrize(
    'cited, second, joined',
    [
        (
            ['The affix ma- and the affix maka- differ.', 'Use ma-, then the verb.'],
            'in the infinitive.',
            [],
        ),  # 321r: a cited affix, and the sentence goes on
        (['Use ma-, then the verb.'], 'in the infinitive.', ['main']),  # cited once: it can be a slip
        (
            ['The affix ma- and the affix maka- differ.', 'Use ma-, then the verb.'],
            'jor verbs.',
            ['major'],
        ),  # a cited affix's letters also begin words
        (['A ma-in-law and a so-ma- form.', 'A ma-in-law.'], 'in the infinitive.', ['main']),
    ],  # inside a compound: not cited
    ids=['cited', 'once', 'a broken word', 'in a compound'],
)
def test_a_cited_affix_at_a_line_end_is_not_joined_to_the_next_word(tmp_path, cited, second, joined):
    rest = [x for t in ['The main and major verbs.', *cited] for x in ('NL', {'text': t})]
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [{'text': 'The verbs that take ma-'}, 'NL', {'text': second}] + rest)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s_[0] for s_ in spans(out)] == joined and log['hyphens']['left'].get('keep', 0) == (0 if joined else 1), (
        log['hyphens']
    )


def record(text, x0, x1, top=100):
    return {'text': text, 'x0': x0, 'x1': x1, 'top': top, 'bottom': top + 10, 'size': 10}


@pytest.mark.parametrize(
    'word, following, count',
    [
        ([record('ma-', 0, 14)], [record('and', 17, 30)], 1),  # one record for the whole word
        ([record('ma', 0, 11), record('-', 11, 14)], [record('and', 17, 30)], 1),
        ([record('ma-', 0, 14)], [record('and', 14.5, 30)], 0),
        ([record('ma-', 0, 14)], [record('and', 8, 30)], 0),  # no space, or one over the other
        ([record('ma-', 0, 14)], [record('and', 40, 60)], 0),  # the next column
        ([record('ma-', 0, 14)], [record('and', 0, 14, 112)], 0),
        ([record('ma-', 0, 14)], None, 0),  # the end of a line, or of the page
        ([record('ma-,', 0, 17)], [record('and', 0, 14, 112)], 1),  # a comma after it: it breaks no word
        ([record('ma-\u200b', 0, 14)], [record('and', 17, 30)], 0),
    ],  # the hyphen's edge isn't known
    ids=[
        'one record',
        'two records',
        'no space',
        'over it',
        'a gutter',
        'line end',
        'page end',
        'a comma',
        'more in the record',
    ],
)
def test_which_places_cite_an_affix(word, following, count):
    assert affixes.cited([word] + ([following] if following else []))['ma'] == count


@pytest.mark.parametrize(
    'pieces,parents,why',
    [
        (
            [{'text': 'See the inaugu-', 'parent': 'L'}, 'NL', {'text': 'rated hall.', 'parent': 'L'}],
            {'L': {'S': 'Link', 'in': 'P0'}},
            'link',
        ),
        ([{'text': 'The council inaugu-'}], None, 'page_break'),
        (
            [{'text': 'The music per-'}, 'NL', {'text': 'for mance is good.'}, 'NL', {'text': 'A performance.'}],
            None,
            'cut_short',
        ),
    ],
)
def test_left_as_printed(tmp_path, pieces, parents, why):
    src = (
        hyphenpdf.build(str(tmp_path / 'a.pdf'), pieces + (WHOLE if why != 'page_break' else []), parents=parents)
        if why != 'page_break'
        else hyphenpdf.build(str(tmp_path / 'a.pdf'), WHOLE[1:] + ['NL'] + pieces)
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and log['hyphens']['left'].get(why) == 1, log['hyphens']['left']


def test_too_far_below(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The council inaugu-'}, 'NL', {'text': 'rated a hall.'}] + WHOLE, step=30
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and log['hyphens']['left'].get('far') == 1


def test_spoken_text_inside_a_half_is_refused(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'),
        [{'text': 'The council inaugu-'}, 'NL', {'text': 'rated a hall.', 'at': 'rated a hall.'}] + WHOLE,
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and log['hyphens']['refused'] == {'the text has its own spoken text': 1}


# ------------------------------------------------------------------ M1: the publisher's hyphen Span's admission
@pytest.mark.parametrize(
    'kw,detail',
    [
        ({'refs': (1,)}, "something refers to the hyphen's tag"),
        ({'objr': (1,)}, "the hyphen's tag holds something other than text"),
    ],
)
def test_hyphen_span_admission(tmp_path, kw, detail):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'),
        [{'text': 'The famous anthol'}, {'text': '-', 'child': SOFT}, 'NL', {'text': 'ogy of poems.'}] + WHOLE,
        **kw,
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and log['hyphens']['left'].get('hyphen_tag') == 1
    assert any(x.get('detail') == detail for x in log['hyphens']['left_examples'])


def test_why_hyphen_keys(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [{'text': 'x'}, {'text': '-', 'child': {'ActualText': 'y'}}])
    with pikepdf.open(src) as pdf:
        rule = langjoin.ChildRule(pdf)
        e = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and '/ActualText' in o and '/S' in o)
        assert langjoin.why_hyphen(rule, e) == "the hyphen's tag has other spoken text"


# ------------------------------------------------------------------ the language cases (10 §2; review 03 M2)
def test_case_a_per_half_places(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The old Kokin-'}, 'NL', {'text': 'shu of poems.'}] + WHOLE
    )
    out, log, ver = apply_verify(tmp_path, src, lang_wo([[1, 0, 8, 12, 0], [1, 1, 0, 2, 0]]))
    ((spoken, lang, kinds),) = spans(out)
    assert spoken == 'Kokinshu' and lang == 'ja-Latn'
    assert (
        log['language_parts']['hyphen_spans'] == 1 and len(log['language_parts']['spans']) == 1
    )  # two per-half places become one (L2)
    assert ver['language']['all_match'] and ver['hyphens']['all_match']


def test_case_a_one_phrase(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The old Kokin-'}, 'NL', {'text': 'shu of poems.'}] + WHOLE
    )
    out, log, ver = apply_verify(tmp_path, src, lang_wo([[1, [[0, 8, 13], [1, 0, 2]], 0, ['inside']]]))
    ((spoken, lang, kinds),) = spans(out)
    assert spoken == 'Kokinshu' and lang == 'ja-Latn' and ver['language']['all_match'] and ver['hyphens']['all_match']


def test_case_a_halves_tagged_whole(tmp_path):
    """teika's italic shape: each half its own run, tagged whole (tag_run's Span), the publisher's hyphen Span between."""
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'),
        [
            {'text': 'The diary '},
            {'text': 'Meiget'},
            {'text': '-', 'child': SOFT},
            'NL',
            {'text': 'suki.'},
            {'text': ' is old. Meigetsuki.'},
        ]
        + WHOLE,
    )
    out, log, ver = apply_verify(tmp_path, src, lang_wo([[1, 1, 0, 5, 0], [1, 3, 0, 4, 0]], form='Meigetsuki'))
    ((spoken, lang, kinds),) = spans(out)
    assert spoken == 'Meigetsuki.' and lang == 'ja-Latn' and all(str(k).startswith('el:') for k in kinds)
    assert log['language_parts']['whole'] == 2 and ver['language']['all_match'] and ver['hyphens']['all_match']


def test_case_b_wider_phrase_holds_the_pair(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The old Kokin waka-'}, 'NL', {'text': 'shu of poems.'}] + WHOLE
    )
    out, log, ver = apply_verify(
        tmp_path, src, lang_wo([[1, [[0, 8, 18], [1, 0, 2]], 0, ['inside']]], form='Kokin wakashu')
    )
    ((spoken, lang, kinds),) = spans(out)
    assert spoken == 'wakashu' and lang is None and log['hyphens']['case_b'] == 1
    with pikepdf.open(out) as pdf:  # the language Span holds the pair Span
        ls = [
            o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/Span' and '/Lang' in o
        ]
        assert len(ls) == 1 and any(isinstance(k, pikepdf.Dictionary) and '/ActualText' in k for k in ls[0].K)
    assert ver['language']['all_match'] and ver['hyphens']['all_match']


def test_language_over_one_half_only(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The old Kokin-'}, 'NL', {'text': 'shu of poems.'}] + WHOLE
    )
    out, log, ver = apply_verify(tmp_path, src, lang_wo([[1, 0, 8, 12, 0]], form='Kokin'))
    assert spans(out) == [] and log['hyphens']['left'].get('language_part_of_word') == 1
    assert len(log['language_parts']['spans']) == 1 and ver['language']['all_match']


# ------------------------------------------------------------------ H1: a pair never costs a language tag
def test_h1_failing_pair_beside_a_language_place(tmp_path):
    """The pair's split makes the page differ (test hook); a language place on the same run is written, the pair is counted."""
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'Kokinshu was inaugu-'}, 'NL', {'text': 'rated a hall.'}] + WHOLE
    )
    out, log, ver = apply_verify(tmp_path, src, lang_wo([[1, 0, 0, 7, 0]]), env={'APPLY_TEST_PAIR_FAIL': 'inaugurated'})
    assert spans(out) == [] and len(log['language_parts']['spans']) == 1 and ver['language']['all_match']
    assert log['hyphens']['refused'] == {'the page would look different': 1}
    assert not log['language_parts']['refused']


def test_h1_case_a_pair_refused_gives_the_language_back(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The old Kokin-'}, 'NL', {'text': 'shu of poems.'}] + WHOLE
    )
    out, log, ver = apply_verify(
        tmp_path, src, lang_wo([[1, 0, 8, 12, 0], [1, 1, 0, 2, 0]]), env={'APPLY_TEST_PAIR_FAIL': 'Kokinshu'}
    )
    assert spans(out) == []
    assert (
        len(log['language_parts']['spans']) == 2 and ver['language']['all_match']
    )  # both halves tagged, as without the step
    assert log['hyphens']['refused'] == {'the page would look different': 1}


def test_h1_pair_plan_fails_page_written_without_it(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The old Kokin-'}, 'NL', {'text': 'shu of poems.'}] + WHOLE
    )
    out, log, ver = apply_verify(
        tmp_path, src, lang_wo([[1, 0, 8, 12, 0], [1, 1, 0, 2, 0]]), env={'APPLY_TEST_HYPHEN_FAIL_PAGE': '1'}
    )
    assert spans(out) == [] and len(log['language_parts']['spans']) == 2 and ver['language']['all_match']
    assert log['hyphens']['refused'] == {'the page could not be planned': 1}


def test_h1_pair_waits_for_the_second_pass(tmp_path):
    """A phrase with a word break shares a run with the pair; its group differs on the page (hook on run 0), so the phrase
    goes to #172's second pass and the pair waits with it: there the run-1 word and the pair are written."""
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'),
        [{'text': 'with Kokin'}, {'text': ' waka inaugu-'}, 'NL', {'text': 'rated here.'}] + WHOLE,
    )
    w = lang_wo([[1, [[0, 5, 9], [1, 1, 4]], 0, ['word']]], form='Kokin waka')
    out, log, ver = apply_verify(tmp_path, src, w, env={'APPLY_TEST_PIXEL_FAIL_RUN': '1:0'})
    assert (
        log['hyphens']['waited'] == 1
        and log['hyphens']['joined'] == 1
        and [s_[0] for s_ in spans(out)] == ['inaugurated']
    )
    assert sum(log['hyphens']['refused'].values()) == 0
    assert any(s_['text'] == 'waka' for s_ in log['language_parts']['spans'])


# ------------------------------------------------------------------ M2: a page with only pairs is counted in the hyphen record
def test_m2_pairs_only_page_counted_in_hyphen_record(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'), [{'text': 'The council inaugu-'}, 'NL', {'text': 'rated a hall.'}] + WHOLE
    )
    out, log, ver = apply_verify(tmp_path, src, env={'APPLY_TEST_PIXEL_FAIL_PAGE': '1'})
    assert log['hyphens']['retried_pages'] == [1] and log['hyphens']['restored_pages'] == [1]
    assert 'language_parts' not in log or not log['language_parts'].get('retried_pages')


# ------------------------------------------------------------------ L2: verify keeps one level of child tags
def test_verify_reports_a_deeper_child(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'),
        [{'text': 'The famous anthol'}, {'text': '-', 'child': SOFT}, 'NL', {'text': 'ogy of poems.'}] + WHOLE,
    )
    out, log, ver = apply_verify(tmp_path, src)
    bad = str(tmp_path / 'bad.pdf')
    with pikepdf.open(out) as pdf:  # put the publisher's Span one level deeper, inside another Span
        sp = next(
            o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/ActualText', '')) == 'anthology'
        )
        ks = list(sp.K)
        i = next(j for j, k in enumerate(ks) if isinstance(k, pikepdf.Dictionary) and '/S' in k)
        wrap = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Span, P=sp, K=pikepdf.Array([ks[i]]))
        )
        ks[i].P = wrap
        ks[i] = wrap
        sp.K = pikepdf.Array(ks)
        pdf.save(bad)
    os.rename(out + '.log.json', bad + '.log.json')
    run('verify.py', src, bad)
    v = json.load(open(bad + '.verify.json'))['hyphens']
    assert v['mismatches'] == 1 and v['mismatch_examples'][0]['why'] == 'a child tag holds another tag'


# ------------------------------------------------------------------ review 05
def test_h1_review05_late_place_on_a_book_with_no_page_edited(tmp_path):
    """A grown place whose last run's split is refused (its marks carry spoken text), with no other language work in the
    book: #172's second pass runs anyway, so "velunka" and "toramio" are tagged and "pasquet" is listed as refused (on
    main the place was dropped with no trace)."""
    import langpdf

    line = [
        {'text': 'The '},
        {'text': 'velunka '},
        {'text': 'toramio '},
        {'text': 'pasquet here.', 'at': 'pasquet here.'},
    ]
    src = langpdf.build_lines(str(tmp_path / 'src.pdf'), [line])
    f = {
        'key': 'unknown|velunka toramio pasquet',
        'form': 'velunka toramio pasquet',
        'group': 'unknown',
        'class': ['unknown'],
        'lang': 'haw',
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': 1,
    }
    wo = {
        'language_parts': {
            'version': 3,
            'forms': [f],
            'parts': [[1, [[1, 0, 7], [2, 0, 7], [3, 0, 6]], 0, ['word', 'word']]],
        }
    }
    out, log, ver = apply_verify(tmp_path, src, wo)
    lp = log['language_parts']
    assert sorted(s_['text'].strip() for s_ in lp['spans']) == ['toramio', 'velunka'] and all(
        s_['lang'] == 'haw' for s_ in lp['spans']
    )
    assert [x['text'] for x in lp['refused_places']] == ['pasquet'] and lp['fallback']
    assert ver['language']['all_match']


def test_m1_units_fine_alone_but_not_together_keep_the_language(tmp_path):
    """review 05 M1: the pair's unit and a language place on another run each draw the same alone and differ together
    (test hook): the page is tried with the pair taken out before anything is refused, so the place is written."""
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'),
        [{'text': 'The council inaugu-'}, 'NL', {'text': 'rated a hall.'}, {'text': ' Kokinshu here.'}] + WHOLE,
    )
    out, log, ver = apply_verify(tmp_path, src, lang_wo([[1, 2, 1, 8, 0]]), env={'APPLY_TEST_PAIR_WITH_LANG': '1'})
    assert [s_['text'] for s_ in log['language_parts']['spans']] == ['Kokinshu'] and not log['language_parts'][
        'refused'
    ]
    assert log['hyphens']['refused'] == {'the page would look different': 1} and spans(out) == []


def test_l1_only_the_line_end_hyphen_leaves_the_spoken_text(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'a.pdf'),
        [{'text': 'In his own self-de-'}, 'NL', {'text': 'fense he spoke.'}, 'NL', {'text': 'Self-defense is old.'}],
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s_[0] for s_ in spans(out)] == ['self-defense'] and ver['hyphens']['all_match']


def scanned_pair(tmp_path, monkeypatch, name, image=None, invisible=False, split=False):
    """One broken word on two lines, with a picture drawn first (image: its cm operands), its text invisible (OCR), or its
    first half in two runs: the hyphen part of apply's log."""
    N = pikepdf.Name
    src = test_band_rules.book(
        str(tmp_path / f'{name}.pdf'),
        [
            [
                (0, 'The government and its adminis-', 72, 600, None),
                (1, 'tration of the islands went on.', 72, 587, None),
            ]
        ],
        [('P', 1, [0, 1])],
    )
    with pikepdf.open(src, allow_overwriting_input=True) as p:
        pg = p.pages[0].obj
        b = pg.Contents.read_bytes()
        if split:
            b = b.replace(
                b'its adminis-) Tj',
                b'its ad) Tj ET EMC /Span <</MCID 2>> BDC BT /F1 10 Tf 190.95 600 Td (minis-) Tj',
            )
            st = p.Root.StructTreeRoot
            e = st.K[0].K[0]
            e.K = pikepdf.Array([0, 2, 1])
            st.ParentTree.Nums[1].append(e)
        if invisible:
            b = b.replace(b'BT ', b'BT 3 Tr ')
        if image:
            pg.Resources.XObject = pikepdf.Dictionary(
                I=p.make_stream(
                    b'\x80',
                    Type=N.XObject,
                    Subtype=N.Image,
                    Width=1,
                    Height=1,
                    ColorSpace=N.DeviceGray,
                    BitsPerComponent=8,
                )
            )
            b = f'/Artifact BMC q {image} cm /I Do Q EMC\n'.encode() + b
        pg.Contents = p.make_stream(b)
        p.save(src)
    log, _out = test_band_rules.apply(tmp_path, src, [], monkeypatch, f'{name}_out')
    return log['hyphens']


PAGE = '612 0 0 792 0 0'


@pytest.mark.parametrize(
    'name, kw, joined, left',
    [
        ('plain', {}, 1, {}),
        ('plain_split', {'split': True}, 1, {}),
        ('scan_ocr', {'image': PAGE, 'invisible': True}, 0, {'ocr_invisible': 1}),
        ('scan_ocr_split', {'image': PAGE, 'invisible': True, 'split': True}, 0, {'ocr_invisible': 1}),
        ('scan_visible', {'image': PAGE}, 0, {'over_picture': 1}),
        ('scan_visible_split', {'image': PAGE, 'split': True}, 0, {'over_picture': 1}),
        ('panel_behind', {'image': '612 0 0 100 0 540'}, 0, {'over_picture': 1}),
        ('small_between', {'image': '100 0 0 8 72 592'}, 0, {'between': 1}),
    ],
)
def test_a_picture_behind_both_halves_is_not_between_them(tmp_path, monkeypatch, name, kw, joined, left):
    """#227 (172r item 1): a page's scan lies behind both lines, so it isn't something between the halves; OCR text is named
    first, and visible text over a picture stays as printed."""
    h = scanned_pair(tmp_path, monkeypatch, name, **kw)
    assert (h['joined'], h['left']) == (joined, left)
