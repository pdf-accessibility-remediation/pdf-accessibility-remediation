"""#180 (Executor: spoken text on a whole heading hides the language of words inside it): the work order's spoken text on
the words that differ from the print, not the whole element (lib/spokenwords, apply.py op_actual_text, op_spoken_words,
spoken_finish), and verify.py's check of it. Tiny made-up pages (tests/hyphenpdf.py), no book content, veraPDF off.
Review 02's findings by name: H1 (every refusal falls back to the whole element), H2 (the fallback takes back what was
placed under it; verify's count of Spans under spoken text must be 0), M2 (a picture or alt text inside: whole), M3 (the
reading invariant, gap-aware for an element with no space character), M4 (a line-end hyphen the finder leaves), L2
(where a missing space goes), L4 (bookmark titles)."""

import os, sys, json
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import spokenwords as SW  # noqa: E402
import hyphenpdf  # noqa: E402
from test_hyphens import run  # noqa: E402

H2 = {'H': {'S': 'H2', 'in': None}}


def heading_obj(path, s='/H2'):
    with pikepdf.open(path) as pdf:
        h = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == s)
        return f'{h.objgen[0]} {h.objgen[1]}'


def lang_rows(rows, form, lang='ja-Latn'):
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
    return {'version': 3, 'forms': [f], 'parts': rows}


def go(tmp_path, src, spoken, lp=None, env=None, s='/H2', extra=None):
    wo = {
        'actual_text': [{'obj': heading_obj(src, s), 'text': spoken}],
        **({'language_parts': lp} if lp else {}),
        **(extra or {}),
    }
    p = tmp_path / 'wo.json'
    p.write_text(json.dumps(wo))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, p, out, env=env)
    run('verify.py', src, out)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == []
    assert not log['failed'], log['failed']
    assert ver['spoken_text']['under_spoken_text'] == 0, ver['spoken_text']['under_spoken_text_examples']  # H2
    assert ver['spoken_text']['reads_otherwise'] == 0, ver['spoken_text']['reads_otherwise_examples']  # M3
    assert ver['spoken_text']['span_mismatches'] == 0, ver['spoken_text']['span_mismatch_examples']
    return out, log, ver


def tree(path, s='/H2'):
    """The heading's kids: ('mc', MCID) or (S, ActualText, Lang, its kids)."""
    with pikepdf.open(path) as pdf:
        h = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == s)

        def kd(e):
            ks = list(e.K) if isinstance(e.K, pikepdf.Array) else [e.K]
            out = []
            for k in ks:
                if isinstance(k, int):
                    out.append(('mc', int(k)))
                elif '/S' in k:
                    out.append(
                        (
                            str(k.S),
                            str(k.ActualText) if '/ActualText' in k else None,
                            str(k.Lang) if '/Lang' in k else None,
                            kd(k),
                        )
                    )
            return out

        return str(h.ActualText) if '/ActualText' in h else None, kd(h)


CHAPTER = [
    {'text': 'ChaPter 6', 'parent': 'H'},
    'NL',
    {'text': 'Demons, Kokinshu, and Worms', 'parent': 'H'},
    'NL',
    {'text': 'Body text here.'},
]


# ------------------------------------------------------------------ lib/spokenwords
def test_analyse_finds_case_joins_and_missing_spaces():
    def ch(t, x, top=0):
        return {'text': t, 'x0': x, 'x1': x + 5, 'top': top, 'bottom': top + 10, 'size': 10}

    cs = [ch(c, i * 5) for i, c in enumerate('ChaPter 6')] + [ch(c, i * 5, 20) for i, c in enumerate('Japa nese')]
    an = SW.analyse(cs, 'Chapter 6 Japanese')
    words = [''.join(an['chars'][i]['text'] for i in w) for w in an['words']]
    assert words == ['ChaPter', '6', 'Japa', 'nese']
    assert an['differ'] == {0: {'letter case'}, 2: {'joined'}, 3: {'joined'}}
    assert [(an['chars'][p]['text'], an['chars'][i]['text']) for p, i in an['missing']] == [('6', 'J')]
    assert SW.analyse(cs, 'Chapter 7 Japanese') is None


# ------------------------------------------------------------------ apply.py + verify.py
def test_label_run_narrowed_and_title_word_tagged(tmp_path):
    """The issue's target: a Span over "ChaPter 6" with its spoken text (and the boundary space, policy S), no spoken text on
    the heading, and the language word in the title tagged."""
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), CHAPTER, parents=H2)
    out, log, ver = go(
        tmp_path, src, 'Chapter 6 Demons, Kokinshu, and Worms', lang_rows([[1, 1, 8, 15, 0]], 'Kokinshu')
    )
    at, kd = tree(out)
    assert at is None
    assert kd[0] == ('/Span', 'Chapter 6 ', None, [('mc', 0)])
    assert ('/Span', None, 'ja-Latn', [('mc', 3)]) in kd
    sp = log['spoken_text']
    assert (
        sp['narrowed'] == 1
        and sp['items'][0]['outcome'] == 'narrowed'
        and sp['items'][0]['groups'] == [{'printed': 'ChaPter 6', 'spoken': 'Chapter 6 '}]
    )
    assert [x['text'] for x in log['language_parts']['spans']] == ['Kokinshu'] and not log['language_parts'].get(
        'refused'
    )
    assert ver['spoken_text']['narrowed'] == 1 and ver['spoken_text']['all_match']
    assert log['actual_text_checked']['accepted_different'][0]['outcome'] == 'narrowed'


def test_bookmark_title_is_the_spoken_text(tmp_path):
    """L4: bookmarks built from heading tags take the accepted spoken text, not the raw characters."""
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), CHAPTER, parents=H2)
    out, log, ver = go(tmp_path, src, 'Chapter 6 Demons, Kokinshu, and Worms')
    with pikepdf.open(out) as pdf:
        assert str(pdf.Root.Outlines.First.Title) == 'Chapter 6 Demons, Kokinshu, and Worms'


def test_spaces_only_carried_on_the_label_run(tmp_path):
    """Policy S: a spoken text that only adds the label | title space keeps it, on the label run (no content edit)."""
    src = hyphenpdf.build(
        str(tmp_path / 'c.pdf'),
        [{'text': 'Part II', 'parent': 'H'}, 'NL', {'text': 'Corpse Disease', 'parent': 'H'}],
        parents=H2,
    )
    out, log, ver = go(tmp_path, src, 'Part II Corpse Disease')
    assert tree(out) == (None, [('/Span', 'Part II ', None, [('mc', 0)]), ('mc', 1)])
    assert log['spoken_text']['narrowed'] == 1
    assert SW.placed_words(log['spoken_text']['items'][0]) == 'A space is added after “Part II”'


def test_white_space_at_a_runs_edge_is_spoken(tmp_path):
    """moralfoods PDF 102: a title run that starts with space characters, carried whole: its spoken text keeps one space
    there, so the label and the title don't run together."""
    src = hyphenpdf.build(
        str(tmp_path / 'c2.pdf'),
        [
            {'text': '4', 'parent': 'H'},
            {'text': '  Eating Well', 'parent': 'H'},
            'NL',
            {'text': 'Chinese Nutrition', 'parent': 'H'},
        ],
        parents=H2,
    )
    out, log, ver = go(tmp_path, src, '4 Eating Well Chinese Nutrition')
    assert log['spoken_text']['items'][0]['outcome'] == 'narrowed'


def test_not_needed_when_the_print_already_reads_so(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'd.pdf'),
        [{'text': 'Part II ', 'parent': 'H'}, 'NL', {'text': 'Corpse  Disease', 'parent': 'H'}],
        parents=H2,
    )
    out, log, ver = go(tmp_path, src, 'Part II Corpse Disease')
    assert tree(out) == (None, [('mc', 0), ('mc', 1)])
    assert log['spoken_text']['not_needed'] == 1 and ver['spoken_text']['not_needed'] == 1


@pytest.mark.parametrize(
    'printed, old, outcome, left',
    [
        ('Corpse Disease', 'Illustrations', 'not_needed', None),
        ('CorPse Disease', 'Illustrations', 'narrowed', None),
        ('Corpse Disease', 'Corpse  Disease', 'not_needed', 'Corpse  Disease'),  # it says the same
    ],
)
def test_an_older_spoken_text_of_the_tag_goes(tmp_path, printed, old, outcome, left):
    """fishers PDF 4: the publisher's line was tagged as a figure that says "Illustrations". The AI gave it the printed words, which need no
    spoken text, so the old one stayed and was still read."""
    src = hyphenpdf.build(str(tmp_path / 'old.pdf'), [{'text': printed, 'parent': 'H'}], parents=H2)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        heading = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/H2')
        heading.ActualText = pikepdf.String(old)
        pdf.save(src)
    out, log, ver = go(tmp_path, src, 'Corpse Disease')
    assert log['spoken_text']['items'][0]['outcome'] == outcome
    assert tree(out)[0] == left
    assert ver['spoken_text']['reads_otherwise'] == 0 and ver['spoken_text']['all_match']


def _link_kids(path, s='/H2'):
    """The heading's Link kids: [(its kids as 'mc'/'objr'/(S, ActualText, Lang))]."""
    with pikepdf.open(path) as pdf:
        out = []
        for o in pdf.objects:
            if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/Link':
                ks = list(o.K) if isinstance(o.K, pikepdf.Array) else [o.K]
                out.append(
                    [
                        (
                            'objr'
                            if str(k.get('/Type')) == '/OBJR'
                            else (str(k.S), str(k.get('/ActualText', '')) or None, str(k.get('/Lang', '')) or None)
                        )
                        if isinstance(k, pikepdf.Dictionary)
                        else ('mc', int(k))
                        for k in ks
                    ]
                )
        return out


def test_link_holding_the_label_is_narrowed_inside_the_link(tmp_path):
    """Step 6 (review 04 §5.2 B): a source Link that holds the heading's label: the label's Span goes inside the Link, the
    Link keeps its annotation, the heading has no spoken text of its own, and the title's foreign word is tagged."""
    src = hyphenpdf.build(
        str(tmp_path / 'e.pdf'),
        [
            {'text': 'ChaPter 6', 'parent': 'H', 'child': {'S': 'Link'}},
            'NL',
            {'text': 'Demons, Kokinshu, and Worms', 'parent': 'H'},
        ],
        parents=H2,
        objr=(0,),
    )
    _as_link(src)
    out, log, ver = go(
        tmp_path, src, 'Chapter 6 Demons, Kokinshu, and Worms', lang_rows([[1, 1, 8, 15, 0]], 'Kokinshu')
    )
    assert tree(out)[0] is None and log['spoken_text']['items'][0]['outcome'] == 'narrowed'
    assert _link_kids(out) == [[('/Span', 'Chapter 6 ', None), 'objr']]
    assert [x['text'] for x in log['language_parts']['spans']] == ['Kokinshu']
    assert ver['tree']['stale_OBJRs'] == 0 and ver['tree']['annotations_unresolved'] == 0


def _as_link(path):
    """hyphenpdf's annotation (a note) made a real link annotation, as a publisher's Link element holds."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for a in pdf.pages[0].obj.get('/Annots') or []:
            a.Subtype = pikepdf.Name.Link
            a.A = pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String('https://example.org/'))
            if '/Contents' in a:
                del a['/Contents']
        pdf.save(path)
    return path


def _add_link_annotation(path, rect):
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        a = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Annot,
                Subtype=pikepdf.Name.Link,
                Rect=rect,
                Border=[0, 0, 0],
                A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String('https://example.org/')),
            )
        )
        pdf.pages[0].obj.Annots = pikepdf.Array([a])
        pdf.save(path)


def test_link_the_executor_builds_over_the_label_is_narrowed_too(tmp_path):
    """Step 6 (§5.2 C): a link annotation over the label that op_links ties to its text after the work order's other steps:
    the heading's groups are planned after it, so the label's Span goes inside that Link."""
    src = hyphenpdf.build(str(tmp_path / 'e2.pdf'), CHAPTER, parents=H2)
    _add_link_annotation(src, [70, 736, 130, 752])
    out, log, ver = go(tmp_path, src, 'Chapter 6 Demons, Kokinshu, and Worms')
    assert tree(out)[0] is None and log['spoken_text']['items'][0]['outcome'] == 'narrowed'
    assert _link_kids(out) == [[('/Span', 'Chapter 6 ', None), 'objr']]
    assert ver['tree']['stale_OBJRs'] == 0


def test_a_group_across_a_link_boundary_gives_one_span_per_owner(tmp_path):
    """Step 6 (§5.2 B): "CHAPTER" outside the Link and "ONE" inside it, both corrected: one Span in the heading, one in the
    Link, cut at the word boundary."""
    src = hyphenpdf.build(
        str(tmp_path / 'e3.pdf'),
        [
            {'text': 'CHAPTER ', 'parent': 'H'},
            {'text': 'ONE', 'parent': 'H', 'child': {'S': 'Link'}},
            'NL',
            {'text': 'Demons and Worms', 'parent': 'H'},
        ],
        parents=H2,
        objr=(1,),
    )
    _as_link(src)
    out, log, ver = go(tmp_path, src, 'Chapter One Demons and Worms')
    at, kd = tree(out)
    assert at is None and kd[0] == ('/Span', 'Chapter ', None, [('mc', 0)])
    assert _link_kids(out) == [[('/Span', 'One ', None), 'objr']]


def _empty_link(path, alt):
    """The heading also holds a Link with only its annotation reference (no words), with or without /Alt."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        h = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/H2')
        a = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Annot,
                Subtype=pikepdf.Name.Link,
                Rect=[300, 736, 310, 746],
                Border=[0, 0, 0],
                StructParent=2,
                A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String('https://example.org/')),
            )
        )
        ln = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name.Link,
                P=h,
                Pg=pdf.pages[0].obj,
                K=pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=a, Pg=pdf.pages[0].obj)]),
                **({'Alt': pikepdf.String(alt)} if alt else {}),
            )
        )
        h.K = pikepdf.Array(list(h.K) + [ln])
        pdf.pages[0].obj.Annots = pikepdf.Array([a])
        nums = pdf.Root.StructTreeRoot.ParentTree.Nums
        nums.append(2)
        nums.append(ln)
        pdf.Root.StructTreeRoot.ParentTreeNextKey = 3
        pdf.save(path)


def test_an_empty_link_keeps_the_whole_spoken_text(tmp_path):
    """Step 6 (§5.2 A; Patrick, 2026-12-01): a heading that holds a Link with no words (evangelist's "link object", teika PDF
    56) keeps its whole spoken text: narrowing would let a reader announce the link it hides today."""
    for alt in ('link object', None):
        d = tmp_path / ('alt' if alt else 'plain')
        d.mkdir()
        src = hyphenpdf.build(str(d / 'e4.pdf'), CHAPTER, parents=H2)
        _empty_link(src, alt)
        out, log, ver = go(d, src, 'Chapter 6 Demons, Kokinshu, and Worms', lang_rows([[1, 1, 8, 15, 0]], 'Kokinshu'))
        it = log['spoken_text']['items'][0]
        assert it['outcome'] == 'whole' and it['why'] == 'the words sit inside a link', alt
        assert tree(out)[0] == 'Chapter 6 Demons, Kokinshu, and Worms'
        assert log['language_parts']['refused'] == {'under an element with its own spoken or alt text': 1}


def test_late_fallback_inside_a_link_takes_everything_back(tmp_path):
    """Step 6 with H1/H2: the label's group in a Link refused at the late pass: the heading falls back, the title's tag is
    taken back, and the Link keeps its words and its annotation."""
    src = hyphenpdf.build(
        str(tmp_path / 'e5.pdf'),
        [
            {'text': 'ChaPter 6 and ', 'parent': 'H', 'child': {'S': 'Link'}},
            'NL',
            {'text': 'Kokinshu Worms', 'parent': 'H'},
        ],
        parents=H2,
        objr=(0,),
    )
    _as_link(src)
    out, log, ver = go(
        tmp_path,
        src,
        'Chapter 6 and Kokinshu Worms',
        lang_rows([[1, 1, 0, 7, 0]], 'Kokinshu'),
        env={'APPLY_TEST_PIXEL_FAIL_RUN': '1:0'},
    )
    assert tree(out)[0] == 'Chapter 6 and Kokinshu Worms' and log['spoken_text']['items'][0]['outcome'] == 'whole'
    assert _link_kids(out) == [[('mc', 0), 'objr']]
    assert not log['language_parts'].get('spans') and ver['tree']['stale_OBJRs'] == 0


def test_alt_text_inside_keeps_the_whole_spoken_text(tmp_path):
    """M2: an element with its own alt text inside (a link object, a picture) keeps the whole spoken text."""
    src = hyphenpdf.build(
        str(tmp_path / 'f.pdf'),
        [
            {'text': 'ChaPter 6', 'parent': 'H'},
            'NL',
            {'text': 'Demons and Worms', 'parent': 'H', 'child': {'S': 'Span', 'Alt': 'link object'}},
        ],
        parents=H2,
    )
    out, log, ver = go(tmp_path, src, 'Chapter 6 Demons and Worms')
    assert log['spoken_text']['items'][0]['why'] == 'it holds a picture or a link description'
    assert tree(out)[0] == 'Chapter 6 Demons and Worms'


def test_a_line_break_span_inside_does_not_keep_the_whole(tmp_path):
    """A publisher's Span whose spoken text is only a line break (cadaverous PDF 141) hides nothing: the heading is narrowed."""
    src = hyphenpdf.build(
        str(tmp_path / 'f2.pdf'),
        [
            {'text': 'ChaPter 6', 'parent': 'H'},
            {'text': ' ', 'parent': 'H', 'child': {'S': 'Span', 'ActualText': '\n'}},
            'NL',
            {'text': 'Demons and Worms', 'parent': 'H'},
        ],
        parents=H2,
    )
    out, log, ver = go(tmp_path, src, 'Chapter 6 Demons and Worms')
    assert log['spoken_text']['items'][0]['outcome'] == 'narrowed'


def test_corrected_word_that_is_a_language_place_is_case_a(tmp_path):
    """A corrected word that is itself the language place: one Span with the spoken text and the language (a whole run the
    language step tagged moves in as its child, keeping its tag, as #176's case A does)."""
    src = hyphenpdf.build(
        str(tmp_path / 'g.pdf'),
        [
            {'text': 'Revisiting ', 'parent': 'H'},
            {'text': 'MAIGETSUSHO', 'parent': 'H'},
            {'text': ' today', 'parent': 'H'},
        ],
        parents=H2,
    )
    out, log, ver = go(tmp_path, src, 'Revisiting Maigetsusho today', lang_rows([[1, 1, 0, 10, 0]], 'MAIGETSUSHO'))
    at, kd = tree(out)
    assert at is None and kd == [
        ('mc', 0),
        ('/Span', 'Maigetsusho', 'ja-Latn', [('/Span', None, 'ja-Latn', [('mc', 1)])]),
        ('mc', 2),
    ]
    assert ver['language']['all_match']


def test_language_place_over_part_of_a_corrected_word_is_refused(tmp_path):
    """Q4 (Patrick): the correction wins; the place is refused with its own reason."""
    src = hyphenpdf.build(
        str(tmp_path / 'h.pdf'), [{'text': 'Revisiting MAIGETSUSHO today', 'parent': 'H'}], parents=H2
    )
    out, log, ver = go(tmp_path, src, 'Revisiting Maigetsusho today', lang_rows([[1, 0, 11, 14, 0]], 'MAIG'))
    assert log['spoken_text']['narrowed'] == 1
    assert log['language_parts']['refused'] == {'inside a word given its spoken text': 1}


def test_marked_split_word_cut_once_per_text_object(tmp_path):
    """A heading word the publisher split with a marked space, each piece in a text object of its own: one Span over the
    pieces, the joined word as its spoken text (#177's shape, review 02's 16 heading words)."""
    word = {
        'objects': [
            (0, ['(Japa) Tj']),
            (23.85, ['/Span <</ActualText (\xad)>> BDC', '( ) Tj', 'EMC']),
            (23.85, ['(nese Poets) Tj']),
        ],
        'parent': 'H',
    }
    src = hyphenpdf.build(str(tmp_path / 'i.pdf'), [word, 'NL', {'text': 'Body text here.'}], parents=H2)
    out, log, ver = go(tmp_path, src, 'Japanese Poets')
    at, kd = tree(out)
    assert at is None and kd[0][1] == 'Japanese' and len(kd[0][3]) == 3
    assert log['spoken_text']['narrowed'] == 1


def test_line_end_hyphen_the_finder_leaves_is_dropped_by_the_group(tmp_path):
    """M4: with the line-end step off (the finder leaves the pair), the group drops the hyphen itself."""
    src = hyphenpdf.build(
        str(tmp_path / 'j.pdf'),
        [{'text': 'Settlement and Entrench-', 'parent': 'H'}, 'NL', {'text': 'ment', 'parent': 'H'}],
        parents=H2,
    )
    out, log, ver = go(tmp_path, src, 'Settlement and Entrenchment', env={'APPLY_HYPHENS': 'off'})
    at, kd = tree(out)
    assert at is None and kd[-1][1] == 'Entrenchment'


def test_element_with_no_space_characters_reads_from_its_gaps(tmp_path):
    """M3: an element whose characters hold no space at all (an OCR layer) counts gaps as spaces: no space is missing, and
    verify reads it gap-aware."""
    src = hyphenpdf.build(
        str(tmp_path / 'k.pdf'),
        [{'raw': ['[(SETTLEMENT,) -600 (Investment,) -600 (Entrenchment)] TJ'], 'parent': 'H'}],
        parents=H2,
    )
    out, log, ver = go(tmp_path, src, 'Settlement, Investment, Entrenchment')
    at, kd = tree(out)
    assert at is None and kd[0][1] == 'Settlement,'
    assert ver['spoken_text']['all_match']


def test_refused_group_falls_back_and_takes_back_the_title_tag(tmp_path):
    """H1, H2: a heading group refused at the late pass (its split "looks different") falls back to the whole element's
    spoken text, and the language Span already written under the heading is taken back and listed as refused."""
    src = hyphenpdf.build(
        str(tmp_path / 'l.pdf'),
        [{'text': 'ChaPter 6 and ', 'parent': 'H'}, 'NL', {'text': 'Kokinshu Worms', 'parent': 'H'}],
        parents=H2,
    )  # a cut in run 0
    out, log, ver = go(
        tmp_path,
        src,
        'Chapter 6 and Kokinshu Worms',
        lang_rows([[1, 1, 0, 7, 0]], 'Kokinshu'),
        env={'APPLY_TEST_PIXEL_FAIL_RUN': '1:0'},
    )
    at, kd = tree(out)
    assert at == 'Chapter 6 and Kokinshu Worms'
    assert not any(isinstance(k, tuple) and k[0] == '/Span' and k[2] for k in kd)
    it = log['spoken_text']['items'][0]
    assert it['outcome'] == 'whole' and it['why'] == 'the page would look different'
    assert not log['language_parts'].get('spans')
    assert log['language_parts']['refused'].get('under an element with its own spoken or alt text') == 1


# ------------------------------------------------------------------ the review page's helper line and review.md (L5, L6)
def test_placed_words():
    assert (
        SW.placed_words({'outcome': 'narrowed', 'groups': [{'printed': 'ChaPter 6'}]}) == 'Applied to “ChaPter 6” only'
    )
    assert SW.placed_words({'outcome': 'not_needed'}) == 'Not needed: the printed words already read this way'
    assert (
        SW.placed_words({'outcome': 'whole', 'role': 'contents entry', 'why': 'the words sit inside a link'})
        == 'Applied to the whole contents entry: the words sit inside a link'
    )
    assert SW.placed_words({'obj': '9 0', 'page': 3}) == 'Applied to all of its text'  # L6: a record from before #180
    assert (
        SW.placed_words({'outcome': 'narrowed', 'groups': [{'printed': 'and Solidarity', 'space': 'after'}]})
        == 'A space is added after “and Solidarity”'
    )  # review 04 L4
    assert (
        SW.placed_words(
            {
                'outcome': 'narrowed',
                'groups': [{'printed': 'ChaPter 6'}, {'printed': 'Kūkai’s Irrigation', 'space': 'before'}],
            }
        )
        == 'Applied to “ChaPter 6” only; a space is added before “Kūkai’s Irrigation”'
    )


def test_mark_spoken_reads_the_result(tmp_path):
    from review import core

    run = tmp_path / 'done'
    run.mkdir()
    (run / 'record.json').write_text(
        json.dumps(
            {
                'apply': {
                    'actual_text_checked': {
                        'accepted_different': [
                            {
                                'obj': '9 0',
                                'outcome': 'narrowed',
                                'groups': [{'printed': 'ChaPter 6', 'spoken': 'Chapter 6 '}],
                                'role': 'heading',
                            }
                        ]
                    }
                }
            }
        )
    )
    items = [{'key': 'actual_text', 'context': {'obj': '9 0'}}, {'key': 'actual_text', 'context': {'obj': '10 0'}}]
    core.mark_spoken(items, str(tmp_path / 'review'), str(run))
    assert items[0]['context']['placed'] == 'Applied to “ChaPter 6” only' and 'placed' not in items[1]['context']
    core.mark_spoken(items, str(run), str(run))  # no result yet: nothing shown
    assert 'placed' not in items[0]['context']


# ------------------------------------------------------------------ review 04: the take-back (M1, M2, M3)
def _form_result(lp, log):
    from lib import langresult

    r = langresult.read(lp, log.get('language_parts'))
    return next(iter(r['forms'].values())) if r['forms'] else {}


def test_late_fallback_refuses_a_case_a_place_by_its_own_id(tmp_path):
    """M1: a corrected word that is also the language place (case A), in a heading that falls back after the late pass:
    the place is refused under its own place id, so it isn't counted as tagged."""
    src = hyphenpdf.build(
        str(tmp_path / 'm1.pdf'),
        [{'text': 'ChaPter 6 and ', 'parent': 'H'}, 'NL', {'text': 'KOKINSHU Worms', 'parent': 'H'}],
        parents=H2,
    )
    lp = lang_rows([[1, 1, 0, 7, 0]], 'KOKINSHU')
    out, log, ver = go(tmp_path, src, 'Chapter 6 and Kokinshu Worms', lp, env={'APPLY_TEST_PIXEL_FAIL_RUN': '1:0'})
    assert log['spoken_text']['items'][0]['outcome'] == 'whole'
    e = _form_result(lp, log)
    assert e['tagged'] == [] and list(e['refused']) == ['1:1.0-7']
    assert 'spoken text: placed on the corrected words' not in log['applied']  # L2: the unwrapped Span isn't counted


def test_fallback_before_the_late_pass_sweeps_a_place_a_case_a_pair_withdrew(tmp_path):
    """M2: a line-end pair that is also the language place (case A) inside a heading whose group can't be planned (its
    word sits under two tags), so the heading falls back before the late pass: the place the pair withdrew is refused,
    not written under the whole spoken text."""
    src = hyphenpdf.build(
        str(tmp_path / 'm2.pdf'),
        [
            {'text': 'ChaP', 'parent': 'H'},
            {'text': 'ter 6 ', 'parent': 'H', 'child': {'S': 'Span'}},
            {'text': 'old Kokin-', 'parent': 'H'},
            'NL',
            {'text': 'shu Worms', 'parent': 'H'},
            'NL',
            {'text': 'The words Kokinshu and wakashu stand whole here.'},
        ],
        parents=H2,
    )
    lp = lang_rows([[1, [[2, 4, 9], [3, 0, 2]], 0, ['inside']]], 'Kokinshu')
    out, log, ver = go(tmp_path, src, 'Chapter 6 old Kokinshu Worms', lp)
    assert (
        log['spoken_text']['items'][0]['outcome'] == 'whole'
        and log['hyphens']['planned'] == 1
        and log['hyphens']['joined'] == 0
    )
    assert not (log.get('language_parts') or {}).get('spans')
    assert _form_result(lp, log)['tagged'] == []


def test_late_fallback_takes_back_the_fixed_rules_places(tmp_path):
    """M3: a kana run under a heading, tagged whole by the fixed rule with a word form's place inside it: when the heading
    falls back after the late pass, the rule's tag is taken back and the place moves to refused (as take_back does)."""
    import langpdf
    from test_lang_result import elem_of

    src = langpdf.build(str(tmp_path / 'm3.pdf'), [{'text': 'ChaPter 6 ', 'tag': 'H2'}, {'text': 'と', 'font': 'F2'}])
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        h, p = elem_of(pdf, 0), elem_of(pdf, 1)
        doc = h.P
        doc.K = pikepdf.Array([x for x in doc.K if x.objgen != p.objgen])
        h.K = pikepdf.Array([0, p])
        p.P = h
        pdf.save(src)
    lp = {
        'version': 3,
        'forms': [
            {
                'key': 'x|to',
                'form': 'と',
                'group': 'x',
                'class': ['x'],
                'lang': 'ja',
                'confidence': 'high',
                'why': 'language',
                'tag': True,
                'places': 1,
            }
        ],
        'parts': [[1, 1, 0, 0, 0]],
    }
    out, log, ver = go(tmp_path, src, 'Chapter 6 と', lp, env={'APPLY_TEST_PIXEL_FAIL_RUN': '1:0'})
    la = log.get('language_parts') or {}
    assert log['spoken_text']['items'][0]['outcome'] == 'whole' and not la.get('local_rule_places')
    assert any(x.get('pid') == '1:1.0-0' for x in la.get('refused_places') or [])


# ------------------------------------------------------------------ review 04 M6: verify's checks fail on a tampered file
def _tampered(tmp_path, src, out, name, fn):
    import shutil

    t = str(tmp_path / f'{name}.pdf')
    shutil.copy(out, t)
    shutil.copy(out + '.log.json', t + '.log.json')
    with pikepdf.open(t, allow_overwriting_input=True) as pdf:
        fn(pdf)
        pdf.save(t)
    run('verify.py', src, t)
    return json.load(open(t + '.verify.json'))


def _objs(pdf, pred):
    return [o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and '/S' in o and pred(o)]


def test_verify_catches_a_tampered_heading(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 't.pdf'), CHAPTER, parents=H2)
    out, log, ver = go(
        tmp_path, src, 'Chapter 6 Demons, Kokinshu, and Worms', lang_rows([[1, 1, 8, 15, 0]], 'Kokinshu')
    )
    group = lambda o: str(o.get('/ActualText', '')) == 'Chapter 6 '

    def says_other(pdf):
        for o in _objs(pdf, group):
            o.ActualText = pikepdf.String('Chapter 9 ')

    def removed(pdf):
        for o in _objs(pdf, group):
            del o['/ActualText']

    def whole(pdf):
        for o in _objs(pdf, lambda o: str(o.S) == '/H2'):
            o.ActualText = pikepdf.String('Chapter 6 Demons, Kokinshu, and Worms')

    for name, fn, key in (
        ('other', says_other, 'span_mismatches'),
        ('removed', removed, 'span_mismatches'),
        ('whole', whole, 'under_spoken_text'),
    ):
        v = _tampered(tmp_path, src, out, name, fn)['spoken_text']
        assert v[key] >= 1 and not v['all_match'], (name, v)
    assert _tampered(tmp_path, src, out, 'other2', says_other)['spoken_text']['reads_otherwise'] == 1


def test_whole_run_trailing_space_is_kept_in_spoken_text(tmp_path):
    """When a corrected word fills its run except for a trailing space (performing 'CHAPTER ' + '5', teika PDF 8
    'Acknowl edgments ' + 'ix'), plan_spoken_span wraps the whole run: the Span's spoken text keeps that space."""
    src = hyphenpdf.build(
        str(tmp_path / 'tr.pdf'),
        [
            {'text': 'CHAPTER ', 'parent': 'H'},
            {'text': '5', 'parent': 'H', 'child': {'S': 'Link'}},
            'NL',
            {'text': 'Ethnic Awakenings', 'parent': 'H'},
        ],
        parents=H2,
        objr=(1,),
    )
    _as_link(src)
    out, log, ver = go(tmp_path, src, 'Chapter 5 Ethnic Awakenings')
    at, kd = tree(out)
    assert at is None and kd[0] == ('/Span', 'Chapter ', None, [('mc', 0)])
    assert _link_kids(out) == [[('/Span', '5 ', None), 'objr']]
    assert ver['spoken_text']['all_match'] and ver['spoken_text']['reads_otherwise'] == 0


def test_verify_reads_narrowed_heading_without_own_pg(tmp_path):
    """A narrowed heading whose /Pg sits only on its child Links (pearl, performing) still has its runs loaded in verify's
    reading check, via each key's page number."""
    src = hyphenpdf.build(
        str(tmp_path / 'nopg.pdf'),
        [
            {'text': 'CHAPTER ONE', 'parent': 'H', 'child': {'S': 'Link'}},
            'NL',
            {'text': 'Border Crossing', 'parent': 'H', 'child': {'S': 'Link'}},
        ],
        parents=H2,
        objr=(0, 1),
    )
    _as_link(src)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        h = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/H2')
        if '/Pg' in h:
            del h['/Pg']
        pdf.save(src)
    out, log, ver = go(tmp_path, src, 'Chapter One Border Crossing')
    assert log['spoken_text']['items'][0]['page'] is None
    assert log['spoken_text']['items'][0]['outcome'] == 'narrowed'
    assert ver['spoken_text']['all_match'] and ver['spoken_text']['reads_otherwise'] == 0


def test_kept_hyphen_with_space_after_it_is_joined(tmp_path):
    """A compound broken after its hyphen with a space ('Border- Crossing' -> 'Border-Crossing', pearl PDF 22): the hyphen is
    kept, so removing the space after it still marks both words as joined."""
    src = hyphenpdf.build(
        str(tmp_path / 'kh.pdf'),
        [
            {'text': 'CHAPTER ONE', 'parent': 'H', 'child': {'S': 'Link'}},
            'NL',
            {'text': 'Border- Crossing on the Frontier', 'parent': 'H', 'child': {'S': 'Link'}},
        ],
        parents=H2,
        objr=(0, 1),
    )
    _as_link(src)
    out, log, ver = go(tmp_path, src, 'Chapter One Border-Crossing on the Frontier')
    assert log['spoken_text']['items'][0]['outcome'] == 'narrowed'
    assert ver['spoken_text']['all_match'] and ver['spoken_text']['reads_otherwise'] == 0
