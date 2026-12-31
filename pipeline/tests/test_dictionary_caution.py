"""test_dictionary_caution.py: the warning before the AI is paid when a PDF looks like a dictionary or a catalog, on the run page and
the batch page (lib/costs.py caution_of, webapp/panel.js, webapp/batches.py, webapp/batch.js). Words only: no amount, limit,
fingerprint or gate moves. No model, no network; every estimate here is synthetic.

    python -m pytest tests/test_dictionary_caution.py -q
"""

import itertools
import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import costs as C, langfilter  # noqa: E402
from webapp import batches as BT  # noqa: E402
from test_batches import body, ready_batch, two  # noqa: E402,F401
from test_left_out import described, est, folder, run_page  # noqa: E402
from test_name_languages import folders, load, run  # noqa: E402
from test_spend import language_estimate, settings  # noqa: E402
from test_webapp import setup  # noqa: E402,F401

TESTING = (
    'Support for dictionaries and catalogs is still in testing and usually leaves substantial manual review work. '
)
SINGLE = TESTING + 'Consider testing a single file first rather than running several in a batch.'
HINT = {'lang': 'haw', 'suggested_lang': 'haw'}
CATALOG = {'total': 0, 'by_kind': {}, 'catalog_mode': True}


# ------------------------------------------------------------------ what counts
HINTS = [None, {}, [], 'haw', True, HINT]
EXCLUDED = [None, {}, [], 'x', {'catalog_mode': False}, {'catalog_mode': 1}, {'catalog_mode': 'true'}, CATALOG]


@pytest.mark.parametrize('hint,excluded', list(itertools.product(HINTS, EXCLUDED)))
def test_only_what_the_free_step_found_counts(hint, excluded):
    want = 'dictionary' if hint is HINT else 'catalog' if excluded is CATALOG else None
    assert C.caution_of(hint, excluded) == want


def signed(**signals):
    """A hint as detect_dictionary writes it, whose signals are those of ordinary prose with a dictionary's layout but for `signals`."""
    layout_alone = {'title': False, 'pos_pages_pct': 1.4, 'verb_pages_pct': 0.0, 'layout': True}
    return {'detected': True, 'kind': 'dictionary', 'forms': 3000, 'signals': {**layout_alone, **signals}}


LAYOUT_ALONE = signed()
LAID_OUT, DICTIONARY = 'Some pages are laid out like a dictionary.', 'This PDF looks like a dictionary or wordbook.'


@pytest.mark.parametrize(
    'signals',
    [
        {},
        {'pos_pages_pct': 0.0},
        {'pos_pages_pct': 0},
        {'pos_pages_pct': 14.9, 'verb_pages_pct': 14.9},  # each under the detector's own 15%
    ],
)
def test_a_layout_like_a_dictionarys_is_not_enough(signals):
    assert C.caution_of(signed(**signals), None) is None
    assert C.caution_of(signed(**signals), {**CATALOG, 'catalog_mode': False}) is None
    assert C.caution_of(signed(**signals), CATALOG) == 'catalog'  # the other kind is still looked for


@pytest.mark.parametrize(
    'signals',
    [
        {'title': True},
        {'title': True, 'layout': False, 'pos_pages_pct': 0.0},  # the title alone
        {'pos_pages_pct': 15.0},
        {'pos_pages_pct': 89.7},
        {'verb_pages_pct': 15},
        {'verb_pages_pct': 40.0, 'layout': False},
    ],
)
def test_a_title_or_word_sign_warns(signals):
    assert C.caution_of(signed(**signals), None) == 'dictionary'
    assert C.caution_of(signed(**signals), CATALOG) == 'dictionary'


@pytest.mark.parametrize('signals', [None, [], 'layout', True, {}, {'layout': True}, {'title': False, 'layout': True}])
def test_a_hint_without_readable_signals_still_warns(signals):
    """An older estimate, or a damaged one: why it was hinted isn't known. The warning blocks nothing, so it stays."""
    assert C.caution_of({'detected': True, 'signals': signals}, None) == 'dictionary'
    assert C.caution_of({'detected': True}, None) == 'dictionary'


@pytest.mark.parametrize('name', ['title', 'layout', 'pos_pages_pct', 'verb_pages_pct'])
@pytest.mark.parametrize('value', [None, '1.4', '', True, [], {}, float('nan')])
def test_one_unreadable_signal_still_warns(name, value):
    if (name, value) == ('layout', True):
        value = 1  # True is what a layout says
    assert C.caution_of(signed(**{name: value}), None) == 'dictionary'


def detected(tmp_path, monkeypatch, *, layout=False, title='A Book', marked=0, mark='n.'):
    """The hint the real detector gives a book of 100 pages and 3,000 word forms, `marked` pages of which hold the word `mark`."""
    from lib import dictlayout

    pdf = tmp_path / 'b.pdf'
    pdf.write_bytes(b'%PDF-1.7')
    found = {'sampled': 16, 'two_col': 0, 'entry_lines': 0, 'hanging': 16 if layout else 0}
    monkeypatch.setattr(dictlayout, 'sample_layout', lambda path, n: found)
    forms = [{'id': i, 'form': f'w{i}', 'group': 'hawaiian', 'class': [], 'places': [{'page': 1}]} for i in range(3000)]
    words = {str(p): ['word'] * 20 + ([mark] * 4 if p <= marked else []) for p in range(1, 101)}
    return langfilter.detect_dictionary(forms, words, digest={'document': {'title': title}}, pdf_path=str(pdf))


@pytest.mark.parametrize(
    'book,want',
    [
        ({'layout': True}, None),
        ({'layout': True, 'marked': 14}, None),
        ({'layout': True, 'marked': 15}, 'dictionary'),
        ({'layout': True, 'marked': 15, 'mark': 'Indicative'}, 'dictionary'),
        ({'layout': True, 'title': 'A Pocket Dictionary'}, 'dictionary'),
        ({'title': 'A Pocket Dictionary'}, 'dictionary'),
        ({'marked': 15}, 'dictionary'),
    ],
)
def test_the_detectors_own_hint_is_read(tmp_path, monkeypatch, book, want):
    """Its real keys and its real limits: a renamed signal or a moved limit fails here, never on a book. It still gives every hint."""
    hint = detected(tmp_path, monkeypatch, **book)
    assert hint and hint['detected'] and C.caution_of(hint, None) == want


def test_the_detector_gives_an_ordinary_book_no_hint(tmp_path, monkeypatch):
    assert detected(tmp_path, monkeypatch) is None and detected(tmp_path, monkeypatch, marked=14) is None


@pytest.mark.parametrize(
    'more,want',
    [
        ({}, None),
        ({'dictionary_hint': LAYOUT_ALONE}, None),
        ({'dictionary_hint': LAYOUT_ALONE, 'excluded': CATALOG}, 'catalog'),
        ({'dictionary_hint': signed(title=True)}, 'dictionary'),
        ({'dictionary_hint': HINT}, 'dictionary'),
        ({'excluded': CATALOG}, 'catalog'),  # nothing excluded: the mode was lost before
        ({'excluded': {**CATALOG, 'total': 30}}, 'catalog'),
        ({'dictionary_hint': HINT, 'excluded': CATALOG}, 'dictionary'),
        ({'dictionary_settings': {'scope': 'entries', 'lang': 'haw'}}, None),  # settings alone say nothing
        ({'ocr_misreads': {'count': 900}}, None),
    ],
)
def test_the_estimate_says_it_and_nothing_else_moves(setup, monkeypatch, more, want):
    """The same files with and without the warning: the same amounts, limits, permission and fingerprint."""
    R = folder(setup)
    language_estimate(R, 0.4, **more)
    e = est(R)
    assert e.get('caution') == want and ('caution' in e) == bool(want)
    monkeypatch.setattr(C, 'caution_of', lambda *a: None)
    assert est(R) == {k: v for k, v in e.items() if k != 'caution'}


@pytest.mark.parametrize('sent', [True, False], ids=['some sent', 'nothing to send'])
@pytest.mark.parametrize('catalog', [True, False])
def test_the_free_step_writes_that_it_found_a_catalog(tmp_path, monkeypatch, catalog, sent):
    """name_languages.py's own estimate says it also when no word form was left out of the request, with the same amounts."""
    real = langfilter.filter_forms

    def filtered(*args, **options):
        found = real(*args, **options)
        assert found['excluded']['total'] == 0
        found['excluded'] = {**found['excluded'], 'catalog_mode': catalog}
        if not sent:
            found['kept'] = []
        return found

    src, A, R = folders(tmp_path)
    assert run(src, A, R, monkeypatch, '--dry-run') == []
    plain = load(R / 'language_estimate.json')
    monkeypatch.setattr(langfilter, 'filter_forms', filtered)
    assert run(src, A, R, monkeypatch, '--dry-run') == []
    written = load(R / 'language_estimate.json')
    assert 'excluded' not in plain and ('excluded' in written) == catalog
    assert C.caution_of(written.get('dictionary_hint'), written.get('excluded')) == ('catalog' if catalog else None)
    if sent:
        assert {k: v for k, v in written.items() if k != 'excluded'} == plain


# ------------------------------------------------------------------ the run page
@pytest.mark.parametrize(
    'kind,like', [('dictionary', 'a dictionary or wordbook'), ('catalog', 'a catalog or reference list')]
)
def test_the_run_page_warns_above_the_button(setup, tmp_path, kind, like):
    R = folder(setup)
    more = {'dictionary_hint': HINT, 'dictionary_settings': {'scope': 'off'}} if kind == 'dictionary' else {}
    language_estimate(R, 0.4, excluded=CATALOG, **more)
    h = run_page(est(R), tmp_path)
    p = f'<p class="pp-warn-t" id="pp-caution">Caution: This PDF looks like {like}. {SINGLE}</p>'
    assert p + '<div class="pp-row"><button type="button" class="pp-primary" id="pp-spend"' in h
    assert h.count('pp-caution') == 2 and f'looks like {like}' in described(h, 'pp-spend')
    assert 'Max Estimated Cost' in described(h, 'pp-spend')


@pytest.mark.parametrize('caution', [None, '', 'toString', '__proto__', 'book', 1, True, {}, ['dictionary', 'x']])
def test_the_run_page_names_no_line_that_is_not_there(setup, tmp_path, caution):
    e = est(folder(setup))
    if caution is not None:
        e['caution'] = caution
    h = run_page(e, tmp_path)
    assert 'pp-caution' not in h and 'aria-describedby="pp-cost">Start remediation</button>' in h


@pytest.mark.parametrize(
    'hint, excluded, says, warns',
    [
        (LAYOUT_ALONE, None, LAID_OUT, False),
        (LAYOUT_ALONE, CATALOG, LAID_OUT, True),  # the warning is about a catalog
        (HINT, None, DICTIONARY, True),
        (HINT, CATALOG, DICTIONARY, True),
    ],
)
def test_the_settings_call_it_a_dictionary_only_where_the_warning_does(setup, tmp_path, hint, excluded, says, warns):
    R = folder(setup)
    language_estimate(R, 0.4, dictionary_hint=hint, **({'excluded': excluded} if excluded else {}))
    h = run_page(est(R), tmp_path, settings_box=True)
    assert f'<p class="pp-note">{says} Applying one target language to its entries avoids' in h
    assert [text in h for text in (LAID_OUT, DICTIONARY)] == [says == LAID_OUT, says == DICTIONARY]
    assert ('id="pp-caution"' in h) == warns


def test_the_warning_is_outside_the_dictionary_settings():
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    block = js[js.index('function dictEstimateBlock(s)') : js.index('function filterNotesBlock(e)')]
    assert 'cautionLine' not in block and 'Caution' not in block and 'pp-warn' not in block
    assert js.count('return h + cautionLine(e) +\n    \'<div class="pp-row"><button') == 1


# ------------------------------------------------------------------ the batch page: whose estimate it is
def batch_with(t, flags):
    """(settings, run folders) of a ready batch, each PDF with a language estimate, those in `flags` ({index: fields}) flagged."""
    s = settings(t)
    ready_batch(t, s)
    Rs = [t / 'runs' / 'batches' / 'bb' / b['name'] for b in BT.books_of(s, 'bb')]
    for i, R in enumerate(Rs):
        language_estimate(R, 0.2, **flags.get(i, {}))
    return s, Rs


def titles(st):
    return {b['name']: b['book'] for b in st['books']}


def test_each_flag_is_the_pdfs_own_and_nothing_else_moves(two, monkeypatch):
    s, Rs = batch_with(two, {1: {'excluded': CATALOG}})
    st = BT.state(s, 'bb')
    assert st['totals'].pop('caution') == [{'name': titles(st)[Rs[1].name], 'kind': 'catalog'}]
    assert str(two) not in json.dumps(st['totals'])
    monkeypatch.setattr(C, 'caution_of', lambda *a: None)
    without = BT.state(s, 'bb')
    assert without['totals'].pop('caution') == []
    assert st == without  # the same fingerprint, totals, limits and permission to start


FINISHED = {'document': {'file': 'x.pdf'}}


@pytest.mark.parametrize(
    'files,why',
    [
        ({'record.json': FINISHED}, 'finished'),
        ({'workorder.ai.json': {}}, 'waiting for its review'),
        ({'workorder.json': {}, 'response.json': {}}, 'its reply is saved'),
        ({'run.json': None}, 'no estimate'),
        ({os.path.join('_intake', 'intake.json'): {'status': 'stopped', 'flags': []}}, 'stopped'),
    ],
)
@pytest.mark.parametrize('first', [0, 1])
def test_a_pdf_that_is_not_sent_neither_warns_nor_shifts_the_names(two, files, why, first):
    s, Rs = batch_with(two, {0: {'dictionary_hint': HINT}, 1: {'dictionary_hint': HINT}})
    R, other = Rs[first], Rs[1 - first]
    for name, data in files.items():
        p = R / name
        p.parent.mkdir(exist_ok=True)
        p.unlink(missing_ok=True) if data is None else p.write_text(json.dumps(data))
    st = BT.state(s, 'bb')
    assert st['totals']['caution'] == [{'name': titles(st)[other.name], 'kind': 'dictionary'}], why


def test_a_layout_alone_names_no_pdf_on_the_batch_page_and_keeps_its_settings(two):
    s, Rs = batch_with(two, {0: {'dictionary_hint': LAYOUT_ALONE}, 1: {'dictionary_hint': signed(title=True)}})
    st = BT.state(s, 'bb')
    assert st['totals']['caution'] == [{'name': titles(st)[Rs[1].name], 'kind': 'dictionary'}]
    assert est(Rs[0])['dictionary_hint'] == LAYOUT_ALONE  # the run page still offers the dictionary settings


def test_a_new_estimate_takes_the_warning_away(two):
    s, Rs = batch_with(two, {0: {'dictionary_hint': HINT}, 1: {'excluded': CATALOG}})
    assert [x['kind'] for x in BT.state(s, 'bb')['totals']['caution']] == ['dictionary', 'catalog']
    language_estimate(Rs[0], 0.2)
    os.remove(Rs[1] / 'language_estimate.json')
    assert BT.state(s, 'bb')['totals']['caution'] == []


# ------------------------------------------------------------------ the batch page: the words
def drawn(tmp_path, names, **more):
    st = {
        'phase': 'ready',
        'books': [],
        'flagged': [],
        'to_review': [],
        'spend': {'ok': True},
        'totals': {'caution': [{'name': n, 'kind': 'dictionary'} for n in names]},
        **more,
    }
    return body(tmp_path, st)


def test_one_pdf(tmp_path):
    h = drawn(tmp_path, ['Word List'])
    p = (
        '<p class="pp-warn-t" id="bt-caution">Caution: 1 PDF (<bdi>Word List</bdi>) looks like a dictionary or catalog. '
        + TESTING
        + 'Consider moving it out of the batch (using "Move selected to Trash") and testing it on its own first.</p>'
    )
    assert p + '<div class="pp-row"><button type="button" class="pp-primary" id="bt-spend"' in h
    assert 'aria-describedby="bt-cost bt-caution"' in h and '<details' not in h
    assert '1 PDF' in described('<p id="bt-cost">x</p>' + h, 'bt-spend')


def test_several_pdfs_also_of_one_name(tmp_path):
    h = drawn(tmp_path, ['A', 'A', 'B'])
    assert (
        'Caution: 3 PDFs (<bdi>A</bdi>, <bdi>A</bdi>, <bdi>B</bdi>) look like a dictionary or catalog. '
        + TESTING
        + 'Consider moving them out of the batch (using "Move selected to Trash") and testing one on its own first.</p>'
    ) in h


@pytest.mark.parametrize('n', [8, 9, 50])
def test_every_pdf_of_a_long_list_can_be_found(tmp_path, n):
    names = [f'Book {i:02d}' for i in range(n)]
    h = drawn(tmp_path, names)
    said = re.search(r'<p class="pp-warn-t" id="bt-caution">(.*?)</p>', h).group(1)
    assert re.findall(r'<bdi>(.*?)</bdi>', said) == names[:8] and f'{n} PDFs' in said
    assert (f', and {n - 8} more)' in said) == (n > 8)
    full = re.search(r'</p><details id="bt-caution-all"><summary id="bt-caution-sum">(.*?)</summary>(.*?)</details>', h)
    assert bool(full) == (n > 8)
    if full:
        assert full.group(1) == f'Show all {n} PDFs' and re.findall(r'<bdi>(.*?)</bdi>', full.group(2)) == names


def test_a_hostile_name_stays_text_and_is_escaped_once(tmp_path):
    h = drawn(tmp_path, ['<img src=x onerror=alert(1)> & Co', '\u202egnp.fdp', 'ʻŌlelo 詞典'])
    assert '<bdi>&lt;img src=x onerror=alert(1)> &amp; Co</bdi>' in h and '<img' not in h and '&amp;amp;' not in h
    assert '<bdi>\u202egnp.fdp</bdi>' in h and '<bdi>ʻŌlelo 詞典</bdi>' in h


@pytest.mark.parametrize('caution', [None, []])
def test_no_warning_and_no_id_without_one(tmp_path, caution):
    h = body(
        tmp_path,
        {
            'phase': 'ready',
            'books': [],
            'flagged': [],
            'to_review': [],
            'spend': {'ok': True},
            'totals': {} if caution is None else {'caution': caution},
        },
    )
    assert 'bt-caution' not in h and 'aria-describedby="bt-cost"' in h


@pytest.mark.parametrize('phase', ['running', 'finished', 'estimating', 'language', 'needs-spend', 'stopped', 'review'])
def test_the_warning_is_only_shown_before_the_batch_is_sent(tmp_path, phase):
    assert 'bt-caution' not in drawn(tmp_path, ['A'], phase=phase)


def test_the_open_list_stays_open_when_the_page_is_redrawn():
    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    i = js.index("const all = $('bt-caution-all'), open = !!all && all.open;")
    assert i < js.index('bb.innerHTML = h; bb.dataset.h = h;', i) < js.index("$('bt-caution-all').open = true;", i)
