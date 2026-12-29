"""#223 (Report page: make the page cleaner and easier to read), Part B: the data behind the page.

Synthetic records only (no book content): what needs a person, the counts that must match the page's dots, and the
sentences that must read whole."""

import json, os
from lib import glance as G, sections as S
import report_html as H


def checks(*rows):
    head = [{'kind': 'head', 'text': '| Check | Result | Detail |'}, {'kind': 'sep', 'text': '|---|---|---|'}]
    return {
        'key': 'automated-checks',
        'level': 2,
        'title': 'Automated Checks',
        'anchor': 'automated-checks',
        'items': head
        + [
            {'kind': 'row', 'text': f'| {n} | {r} | {d} |', 'id': f'automated-checks-{i + 1}'}
            for i, (n, r, d) in enumerate(rows)
        ],
    }


FIVE = [(name, 'OK', 'fine') for name, _ in G.SAFETY]
REFUSED = {
    'kind': 'p',
    'text': '  - "engi emaki" (Japanese (Romanized)) · PDF 3',
    'id': '16-language-tags-2',
    'key': 'lang:refused:3:7:0',
    'pages': [3],
}
FINDER = {
    'kind': 'p',
    'text': '- "Pyŏngyang" · PDF 4',
    'id': '16-language-tags-3',
    'key': 'lang:unplaced:Pyŏngyang',
    'pages': [4],
}


def lang_section(*items):
    return {
        'key': 'language-tags',
        'level': 3,
        'n': 16,
        'title': '16. Language Tags',
        'anchor': '16-language-tags',
        'items': [{'kind': 'p', 'text': 'Language tags written into the PDF.', 'id': '16-language-tags-1'}]
        + list(items),
    }


def record(*items):
    return {'document': {'pages': 5}, 'sections_version': S.VERSION, 'sections': [checks(*FIVE), lang_section(*items)]}


def test_a_word_form_the_executor_could_not_tag_needs_a_person():
    """Each place listed under "Not placed by the pipeline" counts once and gets a dot; the finder's own "words not
    tagged" (language_status.unplaced) are another list and stay out."""
    rec = record(REFUSED, FINDER)
    g = G.glance(rec, None, sections=rec['sections'])
    assert g['needs_person'] == {
        'total': 1,
        'ai_deferrals': 0,
        'executor_deferrals': 1,
        'check_rows': 0,
        'language_unplaced': 1,
    }
    assert H.need_items(rec['sections']) == {'16-language-tags': ['16-language-tags-2']}  # the dots: the same line
    assert g['page_level'] == {'3': 'person'} and g['page_notes']['3'] == ['1 language tag not placed']
    assert [(x['text'], x['pages'], x['topic'], x['src']) for x in g['issues']] == [
        ('1 language tag not placed', [3], 'Languages', 'lang:unplaced')
    ]  # #227: open work has a row in the list
    line = next(l for l in G.glance_md(g) if l.startswith('**Needs a person:**'))
    assert line.startswith(
        '**Needs a person:** 1 (0 deferred by the AI · 1 deferred by the pipeline, including 1 language tag not placed · 0 CHECK rows)'
    )


def test_a_run_with_no_refusals_reads_as_before():
    rec = record(FINDER)
    g = G.glance(rec, None, sections=rec['sections'])
    assert g['needs_person'] == {'total': 0, 'ai_deferrals': 0, 'executor_deferrals': 0, 'check_rows': 0}  # no new key
    assert 'language tag' not in next(l for l in G.glance_md(g) if l.startswith('**Needs a person:**'))
    assert H.need_items(rec['sections']) == {}


def test_an_old_glance_is_counted_again_when_its_page_would_show_more_dots(tmp_path):
    """Review 02 M7: a glance stored before the change leaves the unplaced forms out of its total; it is worked out
    again from the sections when the page is built, so the total and the dots agree. Any other stored glance is read
    as it is."""
    rec = record(REFUSED)
    g = G.glance(rec, None, sections=rec['sections'])
    old = dict(
        g,
        needs_person={'total': 0, 'ai_deferrals': 0, 'executor_deferrals': 0, 'check_rows': 0},
        page_level={},
        page_notes={},
    )
    rec['glance'] = old
    assert H.stale_glance(rec)
    (tmp_path / 'record.json').write_text(json.dumps(rec))
    assert H.glance_of(str(tmp_path), rec, labels={})['needs_person']['total'] == 1
    rec2 = record(FINDER)
    rec2['glance'] = dict(G.glance(rec2, None, sections=rec2['sections']), marker=1)
    assert not H.stale_glance(rec2)
    os.makedirs(tmp_path / 'b')
    (tmp_path / 'b' / 'record.json').write_text(json.dumps(rec2))
    assert H.glance_of(str(tmp_path / 'b'), rec2, labels={}).get('marker') == 1  # read as stored


def test_every_flagged_ocr_layer_reads_as_a_whole_sentence():
    """The OCR Text Approval line's "the existing OCR layer is …" has words for each reason a layer is flagged for."""

    def flagged(ol):
        intake = {'ocr_layer_test': ol}
        assert G.ocr_layer_flagged(intake)
        return G.ocr_layer_finding(intake, {181: '170'})

    assert (
        flagged({'verdict': 'usable', 'cjk_on_images': {'pages': [181]}})
        == 'missing Chinese, Japanese or Korean text that the page image shows on PDF 181 (printed 170)'
    )
    assert flagged({'verdict': 'usable', 'cjk_on_images': {'pages': [3, 5]}}).startswith(
        'missing Chinese, Japanese or Korean text that the page images show on '
    )
    assert (
        flagged({'verdict': 'usable', 'cjk_kept': {'pages': [181]}})
        == 'kept as it is at the Chinese, Japanese or Korean check on PDF 181 (printed 170)'
    )
    assert (
        flagged({'verdict': 'doubtful', 'median_cer': 0.08, 'diacritics': {'pages': [2]}})
        == 'doubtful (about 8 in 100 characters differ) and missing diacritics'
    )
    assert flagged({'verdict': 'doubtful'}) == 'flagged by the intake test'  # no figure recorded: still whole
    rec = {
        'intake': {'ocr_layer_test': {'verdict': 'usable', 'cjk_on_images': {'pages': [181]}}},
        'sections_version': S.VERSION,
        'sections': [checks(*FIVE)],
    }
    ocr = G.glance(rec, None, sections=rec['sections'])['ship'][1]['text']
    assert ocr.startswith('Not Reviewed (the existing OCR layer is missing Chinese') and not ocr.endswith('is )')


def test_a_stored_unfinished_ocr_sentence_is_worked_out_again():
    rec = record(FINDER)
    g = G.glance(rec, None, sections=rec['sections'])
    g['ship'][1] = {
        'what': 'OCR text approved',
        'ok': False,
        'text': 'Not Reviewed (OCR text on PDF 2; ' + H.UNFINISHED_OCR,
    }
    rec['glance'] = g
    assert H.stale_glance(rec)
