"""#227: the check "OCR words: every printed spelling attached" and the pipeline's own item about the same word forms count once
under "Needs a person". The row stays a failing row. The Overview, review.md and the report page give the same total, also for a
record made before the row said where it is counted. Synthetic."""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import glance as G, sections as S
import report_html as H

MISSING = '2 OCR word forms with a reading were not found in the page text'
SHORT = 'OCR word forms not corrected in every place: 1'
GIVEN = '40 misread forms given their printed spelling in 90 places'
NOT_FOUND, NOT_PUT, UNREAD = (
    ' · 2 not found in the page text',
    ' · not corrected in 3 more places: PDF 4, PDF 6 (printed vi)',
    ' · 5 suspect forms not read by the AI',
)
STALE = "the saved reply's readings were not used: the OCR text changed; 12 suspect forms not read by the AI"


def record(detail, *left):
    """A finished run's record: one failing row, and the pipeline's items (what, pages)."""
    rows = [(name, 'OK', 'fine') for name, _ in G.SAFETY] + [(G.OCRW_ROW, '**CHECK**', detail)]
    secs = [
        {
            'key': 'automated-checks',
            'level': 2,
            'n': None,
            'title': 'Automated Checks',
            'anchor': 'automated-checks',
            'items': [
                {'kind': 'row', 'text': f'| {n} | {r} | {d} |', 'id': f'automated-checks-{i + 1}', 'key': f'check:{n}'}
                for i, (n, r, d) in enumerate(rows)
            ],
        }
    ]
    if left:
        secs.append(
            {
                'key': G.LEFT_KEYS[0],
                'level': 3,
                'n': 9,
                'title': f'9. {G.LEFT_TITLE}',
                'anchor': f'9-{G.LEFT_KEYS[0]}',
                'items': [
                    {'kind': 'li', 'text': f'- {w}: why', 'id': f'left-{i + 1}', 'key': f'exec:{w}', 'pages': ps}
                    for i, (w, ps) in enumerate(left)
                ],
            }
        )
    return {
        'document': {'pages': 9},
        'sections_version': S.VERSION,
        'sections': secs,
        'apply': {'deferred': [{'what': w, 'why': 'why', **({'pages': ps} if ps else {})} for w, ps in left]},
    }


def totals(rec, stored=None):
    """(the Overview's total, review.md's, the report page's dots) of one record."""
    g = stored or G.glance(rec, None, sections=rec['sections'])
    md = next(l for l in G.glance_md(g) if l.startswith('**Needs a person:**'))
    return (
        g['needs_person']['total'],
        int(md.split('**')[2].split()[0]),
        sum(len(v) for v in H.need_items(rec['sections'], g['issues']).values()),
    )


def test_a_form_not_found_counts_once():
    assert totals(record(GIVEN + NOT_FOUND, (MISSING, []))) == (1, 1, 1)


def test_a_form_not_corrected_everywhere_counts_once():
    assert G.counted_below(G.OCRW_ROW, GIVEN + NOT_PUT, [SHORT])
    a, b, c = totals(record(GIVEN + NOT_PUT, (SHORT, [])))
    assert a == b == c == 1


def test_both_causes_count_as_the_two_items():
    assert totals(record(GIVEN + NOT_PUT + NOT_FOUND, (SHORT, []), (MISSING, []))) == (2, 2, 2)


def test_places_without_a_mark_for_the_okina_count_once():
    bare, item = ' · no ʻokina added in 2 places: PDF 4, PDF 6 (printed vi)', f'{SHORT}, where the OCR text has no mark'
    assert totals(record(GIVEN + bare, (item, [4, 6]))) == (1, 1, 1)
    assert totals(record(GIVEN + bare)) == (1, 1, 1), 'without the item, the row counts'
    assert totals(record(GIVEN + bare + UNREAD, (item, [4, 6]))) == (2, 2, 2)


def test_forms_the_ai_never_read_keep_the_row_counted():
    """No item of the pipeline lists them, so the row counts beside the item."""
    assert totals(record(GIVEN + NOT_FOUND + UNREAD, (MISSING, []))) == (2, 2, 2)


def test_readings_not_used_keep_the_row_counted():
    assert totals(record(STALE, (MISSING, []))) == (2, 2, 2)


def test_the_row_counts_when_the_item_is_missing():
    assert totals(record(GIVEN + NOT_FOUND)) == (1, 1, 1)
    assert totals(record(GIVEN + NOT_PUT + NOT_FOUND, (MISSING, []))) == (2, 2, 2)  # one cause of the two has no item


def test_the_new_ending_changes_nothing():
    """A record made before the row said where it is counted, and one made since, count alike."""
    old, new = (
        record(GIVEN + NOT_FOUND, (MISSING, [])),
        record(f'{GIVEN}{NOT_FOUND} · {G.COUNTED_BELOW}', (MISSING, [])),
    )
    assert totals(old) == totals(new) == (1, 1, 1)
    assert not G.counted_below(G.OCRW_ROW, f'{GIVEN} · {G.COUNTED_BELOW}', [MISSING])  # the ending alone proves nothing
    assert totals(record(f'{GIVEN}{NOT_FOUND} · {G.COUNTED_BELOW}')) == (1, 1, 1)


def test_an_old_run_not_refreshed_yet_agrees_with_its_own_review_md():
    """Its stored Overview still counts the row, as its review.md does, and so do the page's dots; a refresh changes all three."""
    rec = record(GIVEN + NOT_FOUND, (MISSING, []))
    g = G.glance(rec, None, sections=rec['sections'])
    row = {
        'rank': 2,
        'kind': 'check',
        'text': f'{G.FAIL_LABEL[G.OCRW_ROW]}: {GIVEN}{NOT_FOUND}',
        'pages': [],
        'pages_text': '',
        'where': {'n': None, 'title': 'Automated Checks', 'anchor': 'automated-checks'},
        'count': 1,
        'find': None,
        'topic': 'OCR and Text',
    }
    old = dict(g, issues=[row] + g['issues'], needs_person=dict(g['needs_person'], total=2, check_rows=1))
    assert totals(rec, old) == (2, 2, 2) and totals(rec) == (1, 1, 1)


def test_no_other_row_is_left_out():
    assert not G.counted_below('Fonts: embedded and mapped to Unicode', GIVEN + NOT_FOUND, [MISSING])
