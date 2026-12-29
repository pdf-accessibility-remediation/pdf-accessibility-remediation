"""#227: the characters read on a page against the OCR language a person chose: beside the choice (a run's page, a batch PDF's row), with the
estimate after the pages were read again, and in the OCR findings. A note never blocks, changes no choice and names no language as the
right one. Made-up counts, no book content.

    python -m pytest tests/test_language_fit.py -q
"""

import json, os, re, subprocess
import pytest
from lib import intakerows as I
from webapp import batches as BT, books as BK, jobs, lang as LG, newrun as NR
from test_dates import js_runner
from test_reread_app import one_run, stopped
from test_webapp import setup, settings  # noqa: F401
from test_webapp_home import pdf_bytes

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = 'eng+chi_tra+chi_sim+jpn+kor'
FIRST = {'han_only': True, 'evidence': {'text_layer': {'han': 50}}}  # languages.json, before any OCR
HAN, KANA, HANGUL, NOTHING = (
    {'han': 14, 'kana': 0, 'hangul': 0},
    {'han': 9, 'kana': 5, 'hangul': 0},
    {'han': 0, 'kana': 0, 'hangul': 14},
    {'han': 0, 'kana': 0, 'hangul': 0},
)
pages = lambda ps: ', '.join(f'PDF {p}' for p in ps)
SURE = re.compile(
    r'\b(is|are) (in )?(Chinese|Korean|Japanese)\b|choose Chinese|use Chinese|chi_|jpn|\bwe\b', re.I
)  # what no note may say


def layer(counts, named=None, packs=PACKS):
    """What intake records about the pages its check named. counts: {page: characters}, or None for a record made before they were kept."""
    named = sorted(counts) if named is None else named
    return {
        'cjk_probe': {'langs': packs} if packs else {},
        'cjk_on_images': {
            'pages': named,
            **({'script_counts': {str(p): v for p, v in counts.items()}} if counts else {}),
        },
    }


def again(new, language='jpn+eng', not_repaired=None, unclear=None, counts=None, named=None):
    """An intake record after the pages were read again."""
    return {
        'status': 'done',
        'ocr_layer_test': layer(counts if counts is not None else {p: HAN for p in new}, named=named),
        'reread': {
            'language': language,
            'read': sorted(new),
            'scope': 'pages',
            'scripts': {str(p): v for p, v in new.items() if v},
            'compared': len(new),
            'not_repaired': not_repaired or {},
            'unclear': unclear or {},
        },
    }


# ---- what the check saw, before a choice
def test_only_han_on_every_named_page():
    assert I.han_only({'ocr_layer_test': layer({5: HAN, 9: HAN})}) == [5, 9]
    assert I.han_only({'ocr_layer_test': layer({5: HAN, 9: NOTHING})}) == [
        5,
        9,
    ]  # a weak page: nothing clear was read there


@pytest.mark.parametrize(
    'it',
    [
        {'ocr_layer_test': layer({5: HAN, 9: KANA})},
        {'ocr_layer_test': layer({5: HAN, 9: HANGUL})},
        {'ocr_layer_test': layer({5: {**HAN, 'kana': 1}})},  # mixed; a single kana is enough
        {'ocr_layer_test': layer({5: NOTHING})},
        {'ocr_layer_test': layer({5: HAN}, named=[5, 9])},
        {'ocr_layer_test': layer(None, named=[5])},  # nothing read; one page not counted; an old record
        {'ocr_layer_test': layer({5: {'han': 14}})},
        {'ocr_layer_test': layer({5: HAN}, packs='eng+chi_tra')},
        {'ocr_layer_test': layer({5: HAN}, packs=None)},  # no Japanese pack: no kana could be read
        {
            'ocr_layer_test': {
                'cjk_on_images': {'pages': [5], 'cjk_script': {'5': 'han'}},
                'cjk_probe': {'langs': PACKS},
            }
        },  # "han" alone can stand beside a few kana
        {'ocr_layer_test': None},
        {},
    ],
)
def test_no_note_without_the_evidence(it):
    assert I.han_only(it) is None and 'no Japanese kana' not in json.dumps(LG.unsure(it or {'x': 1}))


def test_the_note_is_plain_and_names_no_right_language():
    n = LG.unsure({'ocr_layer_test': layer({5: HAN, 9: HAN})})
    t = n['jpn']
    assert (
        list(n) == ['jpn']
        and '5' in t
        and '9' in t
        and 'no Japanese kana' in t
        and 'A list of names may have none' in t
    )
    assert "don't show whether a text is Chinese or Japanese" in t and not SURE.search(
        t.replace('whether a text is Chinese or Japanese', '')
    ), t
    assert (
        LG.unsure(lj=FIRST)['jpn'].startswith('Han characters and no Japanese kana were read. ')
        and LG.unsure(lj={**FIRST, 'han_only': False}) is None
        and LG.unsure(lj={}) is None
    )


@pytest.mark.parametrize(
    'ev',
    [
        {'text_layer': {'han': 50, 'kana': 3}},
        {'text_layer': {'han': 50, 'hangul': 1}},
        {
            'scan_scripts': {'han': 3},
            'stray_readings': [{'page': 4, 'script': 'kana'}],
        },  # too few to count, or one page set aside: still kana
        {
            'scan_scripts': {'han': 2},
            'scan_pages': [{'page': 3, 'script': 'Han'}, {'page': 4, 'script': 'Japanese', 'orient_conf': 0.5}],
        },
        {},
        None,
    ],
)  # a weak Japanese reading counted as Han; no evidence kept
def test_the_first_look_gives_no_note_with_any_sign_of_kana(ev):
    assert 'no Japanese kana' not in json.dumps(LG.unsure(lj={'han_only': True, 'evidence': ev}))


def test_the_first_look_as_intake_records_it():
    import collections, intake

    page = lambda p, s, c=9.0: {'page': p, 'script': s, 'orient_conf': c, 'script_conf': 2.0}
    look = lambda *ps: intake.suggest_language(collections.Counter(), 0, list(ps))
    assert LG.unsure(lj=look(page(1, 'Han'), page(2, 'Latin'))) and LG.unsure(lj=look(page(1, 'HanT')))
    weak = look(page(1, 'Han'), page(2, 'Japanese', 0.1))
    assert weak['han_only'] and LG.unsure(lj=weak) is None
    stray = look(*[page(p, 'Han') for p in range(1, 9)], page(9, 'Japanese'))
    assert stray['han_only'] and LG.unsure(lj=stray) is None


def mark(R, counts):
    f = R / '_intake' / 'intake.json'
    j = json.loads(f.read_text())
    j['ocr_layer_test']['cjk_probe'] = {**(j['ocr_layer_test'].get('cjk_probe') or {}), 'langs': PACKS}
    if counts:
        j['ocr_layer_test']['cjk_on_images']['script_counts'] = {str(p): v for p, v in counts.items()}
    f.write_text(json.dumps(j))


def test_a_runs_question_carries_it_and_every_answer_is_still_taken(setup, monkeypatch):
    s, R = one_run(setup, monkeypatch)
    assert 'unsure' not in LG.question(s, str(R))  # a stop from before the counts
    mark(R, {5: HAN, 9: KANA})
    u = LG.question(s, str(R))['unsure']
    assert set(u) == {'chi_tra+eng', 'chi_sim+eng'} & set(c[0] for c in LG.question(s, str(R))['choices']) and u
    mark(R, {5: HAN, 9: HAN})
    q = LG.question(s, str(R))
    assert (
        q['unsure']
        and set(q['unsure']) == {c[0] for c in q['choices'] if 'jpn' in c[0]}
        and all('page' in x for x in q['unsure'].values())
    )
    assert q['suggested'] is None and [c[0] for c in q['choices']][0] == LG.KEEP  # nothing chosen, nothing taken away
    a = NR.answer_language(s, 'bk/First', str(R), 'jpn+eng', '', True, {'scope': 'pages', 'pages': '5, 9'})
    assert a['env_set']['OCR_LANG'] == 'jpn+eng'


def test_a_batch_row_carries_it_and_use_for_all_names_the_pdfs(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'chi_tra'])
    s = settings(setup)
    for n in 'abc':
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring'):
        jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    B = setup / 'runs' / 'batches' / 'Spring'
    stopped(B / 'a')
    mark(B / 'a', {5: HAN, 9: HAN})
    for n, han in (('b', True), ('c', False)):
        (B / n / '_intake').mkdir(parents=True, exist_ok=True)
        (B / n / '_intake/languages.json').write_text(
            json.dumps(
                {
                    'needs_ocr': True,
                    'ask': True,
                    'pages_to_ocr': 3,
                    'found': 'cjk',
                    'suggestion': None,
                    'han_only': han,
                    'evidence': FIRST['evidence'],
                }
            )
        )
    q = {b['name']: b['language'] for b in BT.state(s, 'Spring')['books']}
    assert 'unsure' in q['a'] and 'unsure' in q['b'] and 'unsure' not in q['c']
    r = BT.answer_all(s, 'Spring', 'jpn+eng')
    assert r['unsure'] == ['Book b'] and r['left'] == ['Book a'] and len(r['jobs']) == 2


def test_use_for_all_says_nothing_for_another_language(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'chi_tra'])
    s = settings(setup)
    [(setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}')) for n in 'ab']
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring'):
        jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    f = setup / 'runs/batches/Spring/b/_intake'
    f.mkdir(parents=True, exist_ok=True)
    (f / 'languages.json').write_text(json.dumps({'needs_ocr': True, 'ask': True, 'found': 'cjk', **FIRST}))
    assert 'unsure' not in BT.answer_all(s, 'Spring', 'chi_tra+eng')


# ---- after the pages were read again
def test_read_as_japanese_without_any_kana():
    it = again({5: HAN, 9: KANA})
    f = I.language(it)
    assert (
        list(f) == [5]
        and 'no Japanese kana' in f[5]
        and '14 Han characters' in f[5]
        and 'A list of names may have none' in f[5]
        and not SURE.search(f[5].replace('read as Japanese', ''))
    )
    it = again({5: HAN}, counts={5: KANA})
    assert 'where the check read 5 kana' in I.language(it)[5]
    assert (
        I.language(again({5: HAN}, language='chi_tra+eng')) == {}
        and I.language(again({5: KANA})) == {}
        and I.language(again({5: HANGUL})) == {}
    )  # what the new text holds isn't missing


def test_the_pages_named_are_known_after_only_these_pages():
    """The way chosen first on the page: intake then leaves the pages out of its check, so the record has no `cjk_on_images`, and only `reread.proposed` says which were named."""
    from lib import reread

    it = again({4: HAN, 5: HAN, 6: NOTHING, 7: HAN}, not_repaired={'6': {'seen': 46, 'written': 0}})
    it['ocr_layer_test'] = {'verdict': 'usable', 'cjk_probe': {'langs': PACKS, 'kept_pages_skipped': [4, 5, 6, 7]}}
    it['reread']['proposed'] = {'4': reread.NEXT, '5': reread.NAMED, '6': reread.NAMED}
    f = I.language(it)
    assert (
        list(f) == [5, 6] and 'no Japanese kana' in f[5] and f[6] == I.NO_FIT
    )  # not 4 (a neighbor) or 7 (added by a person)
    it['reread']['proposed'] = {'4': reread.NEXT}
    assert I.language(it) == {}


def test_every_character_missed_in_any_language():
    for lang in ('jpn+eng', 'chi_tra+eng', 'kor+eng'):
        it = again({5: NOTHING}, lang, counts={5: {**HAN, 'hangul': 2}}, not_repaired={'5': {'seen': 46, 'written': 0}})
        assert I.language(it) == {5: I.NO_FIT} and not SURE.search(I.NO_FIT)
    assert (
        I.language(again({5: KANA}, not_repaired={'5': {'seen': 46, 'written': 14}})) == {}
    )  # few, not none, and with kana: the count says it


def test_no_note_about_a_page_that_was_not_checked_or_not_counted():
    assert I.language(again({5: HAN, 6: HAN}, named=[5])).keys() == {5}  # 6 was not named by the check
    assert (
        I.language(again({5: None})) == {}
        and I.language({'status': 'done', 'reread': {'read': [5], 'language': 'jpn'}}) == {}
    )  # read again, not compared; an older record
    for x in (
        {},
        {'reread': None},
        {'reread': {'scripts': None, 'not_repaired': None}, 'ocr_layer_test': {'cjk_on_images': {'pages': [5]}}},
    ):
        assert I.language(x) == {}


def test_the_findings_the_page_cards_and_the_estimate_agree():
    it = again(
        {5: HAN, 9: NOTHING, 11: HAN}, not_repaired={'9': {'seen': 46, 'written': 0}, '11': {'seen': 40, 'written': 14}}
    )
    (f,) = [x for x in I.findings(it, pages) if x['name'] == I.MISSING]
    assert (
        f['detail']
        == '2 pages where characters still seem to be missing and 3 pages where the language chosen may not fit (PDF 5, PDF 9, PDF 11)'
    )
    said = {ps[0]: t for t, ps in f['lines']}
    assert sorted(said) == [5, 9, 11] and len(f['lines']) == 3  # one line a page
    assert (
        said[9].endswith(I.NO_FIT)
        and '0 of about 46' in said[9]
        and 'It was read as Japanese' in said[11]
        and said[5].startswith('PDF 5: it was read as Japanese')
    )
    cards = I.page_notes(it)
    assert (
        sorted(cards) == [5, 9, 11]
        and any('may not fit' in x for x in cards[9])
        and any('no Japanese kana' in x for x in cards[5])
    )


def test_the_estimate_says_it_before_anything_is_spent(tmp_path):
    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True)
    put = lambda it: (R / '_intake/intake.json').write_text(json.dumps(it))
    assert LG.reread_note(str(R)) is None
    put(again({5: KANA}))
    assert LG.reread_note(str(R)) is None
    put(again({5: HAN, 6: HAN, 9: NOTHING}, not_repaired={'9': {'seen': 46, 'written': 0}}))
    t = LG.reread_note(str(R))
    assert (
        'On PDF 9 the new OCR text holds none' in t
        and 'PDF 5-6 were read as Japanese' in t
        and 'start a new run of this PDF' in t
        and not SURE.search(t.replace('were read as Japanese', ''))
    )
    put({**again({5: HAN}), 'status': 'stopped'})
    assert LG.reread_note(str(R)) is None


def test_a_batch_says_it_beside_its_cost(setup, monkeypatch):
    s = settings(setup)
    [(setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}')) for n in 'ab']
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring'):
        jobs.update(s['jobs'], j['id'], status='done', exit=0)
    f = setup / 'runs/batches/Spring/a/_intake'
    f.mkdir(parents=True, exist_ok=True)
    (f / 'intake.json').write_text(json.dumps(again({5: HAN})))
    (n,) = BT.state(s, 'Spring')['totals']['reread_notes']
    assert n['name'] == 'Book a' and 'PDF 5 was read as Japanese' in n['words']
    (f / 'intake.json').write_text(json.dumps(again({5: KANA})))
    assert BT.state(s, 'Spring')['totals']['reread_notes'] == []


# ---- kana or Hangul, and a language that doesn't cover them
MIXED = {'han': 20, 'kana': 4, 'hangul': 3}
STRAY = {'han': 20, 'kana': 2, 'hangul': 2}
NOT_RIGHT = re.compile(
    r'\b(is|are) (in )?(Chinese|Korean|Japanese)\b|[Cc]hoose |\buse \w+ (instead|language)|chi_|jpn|kor\b|\bwe\b'
)
stop = lambda counts, **kw: {'status': 'stopped', 'ocr_layer_test': layer(counts, **kw)}
image_stop = lambda counts, **kw: {
    'status': 'stopped',
    'cjk_probe': {
        'langs': PACKS,
        'cjk_pages': sorted(counts),
        **({'script_counts': {str(p): v for p, v in counts.items()}} if counts else {}),
        **kw,
    },
}


@pytest.mark.parametrize('make', [stop, image_stop])
@pytest.mark.parametrize(
    'counts, notes',
    [
        ({5: KANA}, {'chi': ['kana', 'PDF 5']}),
        ({5: HANGUL}, {'chi': ['Hangul', 'PDF 5'], 'jpn': ['Hangul', 'PDF 5']}),
        ({5: HAN, 9: KANA}, {'chi': ['kana', 'PDF 9']}),
        ({5: KANA, 9: HANGUL}, {'chi': ['kana and Korean Hangul', 'PDF 5 and 9'], 'jpn': ['Hangul', 'PDF 9']}),
        ({5: MIXED}, {'chi': ['kana and Korean Hangul', 'PDF 5'], 'jpn': ['Hangul', 'PDF 5']}),
        ({5: STRAY, 9: STRAY}, {}),
        ({5: NOTHING}, {}),
        ({5: {'han': 14}}, {}),
        ({5: None}, {}),
        ({}, {}),
    ],
)
def test_what_speaks_against_each_language_before_ocr(make, counts, notes):
    """One or two on a page can be misread print, and two such pages are too few to count together. An old record or one without counts says nothing."""
    n = (
        LG.unsure(
            make(
                {p: v for p, v in counts.items() if v is not None},
                **({} if make is image_stop else {'named': sorted(counts) or [5]}),
            )
        )
        or {}
    )
    assert set(n) == set(notes), n
    for k, words in notes.items():
        assert all(w in n[k].replace('pages', 'PDF').replace('page', 'PDF') for w in words), n[k]
        assert not NOT_RIGHT.search(n[k]) and f'before you continue with {LG.FAMILY[k]}' in n[k], n[k]


def test_only_han_before_ocr_on_pages_without_text():
    assert (
        list(LG.unsure(image_stop({5: HAN}))) == ['jpn']
        and LG.unsure(image_stop({5: HAN}, langs='eng+chi_tra')) is None
    )  # no Japanese pack: no kana could be read


def test_the_first_look_speaks_against_both():
    import collections, intake

    page = lambda p, s, c=9.0: {'page': p, 'script': s, 'orient_conf': c, 'script_conf': 2.0}
    look = lambda *ps, **tl: intake.suggest_language(collections.Counter(tl), 0, list(ps))
    n = LG.unsure(lj=look(page(3, 'Japanese'), page(4, 'Latin')))
    assert list(n) == ['chi'] and 'kana' in n['chi'] and '3' in n['chi']
    n = LG.unsure(lj=look(page(3, 'Korean')))
    assert set(n) == {'jpn', 'chi'} and all('Hangul' in x for x in n.values())
    n = LG.unsure(lj=look(page(1, 'Latin'), hangul=40, latin=900))
    assert set(n) == {'jpn', 'chi'} and 'Hangul was read. ' in n['jpn']  # from the text of other pages: none is named
    assert (
        LG.unsure(lj=look(page(1, 'Latin'), kana=2, latin=900)) is None
        and LG.unsure(lj=look(page(2, 'Japanese', 0.5))) is None
        and LG.unsure(lj=look(page(1, 'Latin'))) is None
    )
    stray = LG.unsure(lj=look(*[page(p, 'Han') for p in range(1, 9)], page(9, 'Korean')))
    assert stray is None  # set aside by intake, and still enough to keep the other note away
    assert (
        LG.unsure(lj={'evidence': {'scan_scripts': {'kana': 1}}}) is None and LG.unsure(lj={'evidence': None}) is None
    )  # an older record


SINGLE = ('chi_tra+eng', 'chi_sim_vert+chi_sim+eng', 'jpn+eng', 'jpn_vert+jpn+eng', 'kor+eng', 'eng')
PAIRS = ('jpn+kor', 'kor+jpn_vert+eng', 'chi_tra+jpn+eng', 'jpn+chi_sim_vert', 'chi_tra+kor+eng', 'chi_tra+jpn+kor')


@pytest.mark.parametrize(
    'counts, against',
    [  # the choices that get a note, and the characters it names. Every other choice gets none
        (HAN, {'jpn+eng': 'no Japanese kana', 'jpn_vert+jpn+eng': 'no Japanese kana'}),
        (KANA, {'chi_tra+eng': 'kana', 'chi_sim_vert+chi_sim+eng': 'kana', 'chi_tra+kor+eng': 'kana'}),
        (
            HANGUL,
            {
                'chi_tra+eng': 'Hangul',
                'chi_sim_vert+chi_sim+eng': 'Hangul',
                'jpn+eng': 'Hangul',
                'jpn_vert+jpn+eng': 'Hangul',
                'chi_tra+jpn+eng': 'Hangul',
                'jpn+chi_sim_vert': 'Hangul',
            },
        ),
        (
            MIXED,
            {
                'chi_tra+eng': 'kana and Korean Hangul',
                'chi_sim_vert+chi_sim+eng': 'kana and Korean Hangul',
                'jpn+eng': 'Hangul',
                'jpn_vert+jpn+eng': 'Hangul',
                'chi_tra+jpn+eng': 'Hangul',
                'jpn+chi_sim_vert': 'Hangul',
                'chi_tra+kor+eng': 'kana',
            },
        ),
        (STRAY, {}),
        (NOTHING, {}),
    ],
)
def test_every_language_chosen_counts(counts, against):
    """The same rule before OCR, after the pages were read again, and for pages without text: a script that one of the languages chosen covers gives no note."""
    for make in (stop, image_stop):
        n = LG.unsure(make({5: counts}), choices=SINGLE + PAIRS) or {}
        assert set(n) == set(against)
        for c, words in against.items():
            assert (
                words in n[c]
                and LG.speaks_against(n, c) == n[c]
                and ('Korean' in n[c].split('compare')[0].split('OCR in')[-1]) == ('kor' in c)
                and (words != 'kana' or 'Hangul' not in n[c])
            ), n[c]
        for c in (*set(SINGLE + PAIRS) - set(against), 'keep', '', None):
            assert LG.speaks_against(n, c) == ''
    for c in SINGLE + PAIRS:
        read = {'han': 12, 'kana': 0, 'hangul': 0} if counts is not NOTHING else NOTHING
        f = I.language(again({5: read}, c, counts={5: counts})).get(5, '')
        w = {**I.language({**image_stop({5: counts}), 'status': 'done', 'settings': {'OCR_LANG': c}})}.get(5, '')
        for script, k in (('Japanese kana on', 'kana'), ('Korean Hangul on', 'hangul')):
            lost = counts[k] >= 3 and k in I.uncovered(c)
            assert (script in f.replace(' and ', ' on ')) == lost == (script in w.replace(' and ', ' on ')), (c, f, w)
        assert ('no Japanese kana' in f) == (c in ('jpn+eng', 'jpn_vert+jpn+eng') and counts is not NOTHING)


# ---- a few on each of many pages
def weak(n, k='kana', pages_=range(1, 21)):
    return {p: {'han': 9, 'kana': 0, 'hangul': 0, k: n} for p in pages_}


none = lambda ps: {p: {'han': 9, 'kana': 0, 'hangul': 0} for p in ps}


@pytest.mark.parametrize(
    'counts, pages_',
    [
        (weak(2), range(1, 21)),
        (weak(1), range(1, 21)),
        (weak(1, pages_=range(1, 7)), range(1, 7)),
        (weak(2, pages_=[2, 7, 9]), [2, 7, 9]),  # 40, 20, 6 and 6 in all
        (weak(1, pages_=range(1, 6)), []),
        (weak(2, pages_=[1, 2]), []),  # 5 and 4 in all: too few
        ({**none(range(1, 101)), **weak(1, pages_=range(1, 8))}, []),
        ({**none(range(1, 101)), **weak(2, pages_=range(1, 21))}, range(1, 21)),  # 7 strays in 100 pages; 40 in 100
        ({**none(range(1, 41)), **weak(1, pages_=range(1, 10))}, []),
        (
            {**none(range(1, 41)), **weak(1, pages_=range(1, 11))},
            range(1, 11),
        ),  # one for every 4 pages, just below and just there
        ({30: KANA, **weak(1, pages_=[1, 2])}, [30]),
        ({30: KANA, **weak(2, pages_=[1, 2, 3])}, [1, 2, 3, 30]),
    ],
)  # a clear page never pulls strays along
def test_a_few_on_each_of_many_pages(counts, pages_):
    pages_ = list(pages_)
    assert I.enough({p: v['kana'] for p, v in counts.items()}) == pages_
    for make in (stop, image_stop):
        n = LG.unsure(make(counts), choices=SINGLE + PAIRS) or {}
        t = n.get('chi_tra+eng', '')
        assert bool(t) == bool(pages_) and not any(n.get(c) for c in ('jpn+eng', 'chi_tra+jpn+eng', 'kor+eng', 'eng'))
        assert ('a few on each page' in t) == (bool(pages_) and 30 not in pages_) and not NOT_RIGHT.search(t)
    f = I.language(again({p: none([1])[1] for p in counts}, 'chi_tra+eng', counts=counts))
    assert list(f) == pages_  # after they were read again as Chinese
    f2 = I.language({**image_stop(counts), 'status': 'done', 'settings': {'OCR_LANG': 'chi_tra+eng'}})
    assert list(f2) == pages_  # pages without text
    if len(pages_) == 20 and counts[1]['kana'] == 2:
        assert (
            '2 Japanese kana on the page image (40 Japanese kana on 20 such pages)' in f[1] == f2[1]
            and 'on PDF 1-20, a few on each page' in t
        )


def test_no_character_is_counted_twice():
    c = weak(1, pages_=range(1, 5))
    both = {'status': 'stopped', **image_stop(c), **stop(c)}
    assert LG.unsure(both, choices=('chi_tra+eng',)) is None  # the same 4 pages in both checks: 4, not 8
    it = again({p: none([1])[1] for p in c}, 'chi_tra+eng', counts=c)
    it.update(cjk_probe=image_stop(c)['cjk_probe'], settings={'OCR_LANG': 'chi_tra+eng'})
    it['reread']['saw'] = {str(p): v for p, v in c.items()}
    assert I.language(it) == {}
    it = again({p: none([1])[1] for p in (1, 2, 3)}, 'chi_tra+eng', counts=weak(1, pages_=(1, 2, 3)))
    it.update(cjk_probe=image_stop(weak(1, pages_=(7, 8, 9)))['cjk_probe'], settings={'OCR_LANG': 'chi_tra+eng'})
    assert list(I.language(it)) == [1, 2, 3, 7, 8, 9]
    it['settings']['OCR_LANG'] = 'jpn+eng'
    assert I.language(it) == {}  # other pages do add up, when the language of both lacks the script


def test_what_the_new_text_holds_is_not_missing():
    kept = {**{p: {'han': 9, 'kana': 2, 'hangul': 0} for p in range(1, 18)}, **none([18, 19, 20])}
    assert I.language(again(kept, 'chi_tra+eng', counts=weak(2))) != {} and list(
        I.language(again(kept, 'chi_tra+eng', counts=weak(2)))
    ) == [18, 19, 20]
    kept[18] = kept[1]
    assert I.language(again(kept, 'chi_tra+eng', counts=weak(2))) == {}


def test_an_odd_count_gives_nothing():
    for x in (None, '2', 2.0, [], {}):
        assert I.against({p: {'kana': x} for p in range(1, 30)}, 'chi_tra') == {}
    assert (
        I.against({}, 'chi_tra') == {}
        and I.against({5: KANA}, None) == {}
        and I.chosen('chi_tra+jpn_vert+kor+eng') == 'Chinese, Japanese and Korean'
        and I.chosen('eng') == ''
    )


def test_after_ocr_what_the_language_does_not_cover():
    it = again({5: HAN, 9: HAN}, 'chi_tra+eng', counts={5: KANA, 9: HAN})
    f = I.language(it)
    assert list(f) == [5] and '5 Japanese kana' in f[5] and 'read as Chinese' in f[5] and not NOT_RIGHT.search(f[5])
    f = I.language(again({5: HAN}, 'jpn+eng', counts={5: HANGUL}))
    assert 'no Japanese kana' in f[5] and '14 Korean Hangul' in f[5]  # both, on one line
    f = I.language(again({5: KANA}, 'jpn+eng', counts={5: {**KANA, 'hangul': 7}}))
    assert '7 Korean Hangul' in f[5] and 'kana' not in f[5]
    assert (
        I.language(again({5: KANA}, 'kor+eng', counts={5: KANA})) == {}
        and I.language(again({5: HAN}, 'chi_tra+jpn+kor+eng', counts={5: MIXED})).get(5, '').count('Hangul') == 0
    )  # covered
    assert (
        I.language(again({5: {'han': 9, 'kana': 5, 'hangul': 0}}, 'chi_tra+eng', counts={5: KANA})) == {}
    )  # the new text holds them
    assert (
        I.language(again({5: HAN}, 'chi_tra+eng', counts={5: STRAY})) == {}
        and I.language(again({5: HAN}, 'chi_tra+eng', counts={5: None}, named=[5])) == {}
    )


def test_after_only_these_pages_the_image_counts_are_used():
    it = again({5: HAN}, 'chi_tra+eng')
    it['ocr_layer_test'] = {'verdict': 'usable'}
    assert I.language(it) == {}  # made before they were kept
    it['reread']['saw'] = {'5': KANA}
    assert '5 Japanese kana' in I.language(it)[5]
    from lib import reread

    r = reread.result(
        {'asked': [5, 6]},
        {5: 'x', 6: 'y'},
        {5: '\u6f22\u5b57', 6: 'y'},
        {5: {'cn': 8, 'cd': 7, 'n60': 8, 'han': 4, 'kana': 4, 'hangul': 0}, 6: {'cn': 1}},
        [5, 6, 7],
        [],
        'chi_tra+eng',
    )
    assert r['saw'] == {'5': {'han': 4, 'kana': 4, 'hangul': 0}} and r['scripts']['5'] == {
        'han': 2,
        'kana': 0,
        'hangul': 0,
    }


def test_pages_without_text_get_a_row_of_their_own(tmp_path):
    it = {**image_stop({4: KANA, 6: HAN}), 'status': 'done', 'settings': {'OCR_LANG': 'chi_sim+eng'}}
    (x,) = I.findings(it, pages)
    assert (
        x['name'] == I.FIT
        and x['lines'][0][1] == [4]
        and len(x['lines']) == 1
        and 'PDF 4: it was read as Chinese' in x['lines'][0][0]
    )
    assert list(I.page_notes(it)) == [4]
    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True)
    (R / '_intake/intake.json').write_text(json.dumps(it))
    t = LG.reread_note(str(R))
    assert 'On PDF 4 the check read Japanese kana' in t and 'does not cover' in t and not NOT_RIGHT.search(t)
    for lang in ('jpn+eng', 'kor+eng', 'eng', None):
        assert I.findings({**it, 'settings': {'OCR_LANG': lang}}, pages) == []
    both = again({5: HAN}, 'chi_tra+eng', counts={5: KANA})
    both.update(settings=it['settings'], cjk_probe=it['cjk_probe'])
    assert [x['name'] for x in I.findings(both, pages)] == [I.MISSING, I.FIT]


def test_use_for_all_names_a_pdf_with_kana_when_chinese_is_chosen(setup, monkeypatch):
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng', 'jpn', 'chi_tra', 'kor'])
    s = settings(setup)
    [(setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}')) for n in 'ab']
    for j in BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring'):
        jobs.update(s['jobs'], j['id'], status='failed', exit=4)
    for n, ev in (('a', {'text_layer': {'kana': 30}}), ('b', {'text_layer': {'han': 30}})):
        f = setup / f'runs/batches/Spring/{n}/_intake'
        f.mkdir(parents=True, exist_ok=True)
        (f / 'languages.json').write_text(
            json.dumps({'needs_ocr': True, 'ask': True, 'found': 'cjk', 'han_only': n == 'b', 'evidence': ev})
        )
    r = BT.answer_all(s, 'Spring', 'chi_tra+eng')
    assert r['unsure'] == ['Book a'] and len(r['jobs']) == 2 and r['left'] == []


# ---- the pages' own code
JS = ('webapp/panel.js', 'webapp/batch.js')
src = lambda f: open(os.path.join(HERE, f), encoding='utf-8').read()


def part(f):
    t = src(f)
    return t[t.index('function unsureAttr(') : t.index('// #227: which pages are read again')]


def test_the_two_pages_have_the_same_rule():
    assert part(JS[0]) == part(JS[1])


@pytest.mark.parametrize('f', JS)
def test_the_note_comes_and_goes_with_the_choice(f):
    run = js_runner()
    if run is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    code = (
        "var say = typeof console !== 'undefined' && console.log ? console.log.bind(console) : print; var P = {textContent: '', className: ''}; const $ = id => id === 'L-unsure' ? P : null; const esc = x => String(x).replace(/\"/g, '&quot;');\n"
        + part(f)
        + """
    var out = []; const q = {unsure: {'jpn+eng': 'N', 'jpn_vert+jpn+eng': 'N', 'chi_tra+eng': 'C'}}, sel = {id: 'L', dataset: {unsure: JSON.stringify(q.unsure)}, value: ''};
    for (const v of ['', 'keep', 'chi_tra+eng', 'jpn+eng', 'kor+eng', 'jpn_vert+jpn+eng', 'keep']) { sel.value = v; unsureShow(sel); out.push(P.textContent + '|' + P.className); }
    out.push(unsureAttr({}, 'L') + unsurePart({}, 'L')); out.push(unsureAttr(q, 'L')); out.push(unsurePart(q, 'L')); unsureShow({id: 'X', dataset: {}, value: 'jpn'}); say(JSON.stringify(out));"""
    )
    r = subprocess.run(run + [code], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    off, on = '|', 'N|pp-warn-t'
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out[:7] == [off, off, on.replace('N', 'C', 1), on, off, on, off] and out[7] == ''
    assert (
        out[8]
        == ' data-unsure="{&quot;jpn+eng&quot;:&quot;N&quot;,&quot;jpn_vert+jpn+eng&quot;:&quot;N&quot;,&quot;chi_tra+eng&quot;:&quot;C&quot;}" aria-describedby="L-unsure"'
        and out[9] == '<p id="L-unsure" role="status"></p>'
    )


# ---- the OCR Text section draws the same words, and "Ready to Ship?" asks for no more than before
def test_the_ocr_section_repeats_it_and_the_gate_is_the_same(tmp_path):
    from lib import glance
    from review import ocr as O

    R = tmp_path / 'r'
    (R / '_intake').mkdir(parents=True)
    it = again({5: HAN, 9: KANA})
    it['ocr_layer_test']['verdict'] = 'usable'
    it['triage'] = {'pages': {'ocr-layer': [5, 9]}}
    plain = again({5: KANA, 9: KANA})
    plain['ocr_layer_test']['verdict'] = 'usable'
    plain['triage'] = it['triage']
    (R / '_intake/intake.json').write_text(json.dumps(it))
    lines = [t for r in O.to_check(str(R)) for t, ps in r['lines'] if ps == [5]]
    assert len(lines) == 1 and 'no Japanese kana' in lines[0]
    assert glance.ocr_review_needed(it) == glance.ocr_review_needed(plain) and glance.ocr_layer_flagged(
        it
    ) == glance.ocr_layer_flagged(plain)
    (R / '_intake/intake.json').write_text(json.dumps(plain))
    assert O.to_check(str(R)) is None
