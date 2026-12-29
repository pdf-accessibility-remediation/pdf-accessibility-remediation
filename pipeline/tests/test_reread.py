"""#227, lib/reread.py (checklist 3.1, 3.6): which pages are read again by OCR, the note numbers the new reading lost or changed, and the pages
where characters are still missing. Made-up sentences and counts, no OCR."""

import pytest
from lib import reread as R


# ------------------------------------------------------------------ which pages
def test_one_page_on_each_side_is_offered_and_never_a_page_with_its_own_text_or_a_kept_one():
    layer = range(3, 41)  # pages 1 and 2 are born-digital
    assert R.proposal([20], layer) == {19: R.NEXT, 20: R.NAMED, 21: R.NEXT}
    assert R.proposal([3, 40], layer) == {3: R.NAMED, 4: R.NEXT, 39: R.NEXT, 40: R.NAMED}
    assert R.proposal([20, 21], layer, kept=[19, 21]) == {20: R.NAMED}  # kept: neither offered again nor as a neighbor
    assert R.proposal([20], layer, image=[50], poor=[21, 30, 2]) == {
        19: R.NEXT,
        20: R.NAMED,
        21: R.NEXT,
        30: R.POOR,
        50: R.NO_TEXT,
    }
    assert R.proposal([], layer) == {} and R.proposal([2], layer) == {}


def test_a_text_that_is_doubtful_throughout_offers_the_whole_pdf_only():
    assert 'all scanned pages' in R.whole_only(
        {'verdict': 'doubtful', 'scored': 5}
    ) and '5 sample pages' in R.whole_only({'verdict': 'unusable', 'scored': 5})
    assert '1 sample page it' in R.whole_only({'verdict': 'doubtful', 'scored': 1})
    for t in (None, {}, {'verdict': 'usable', 'scored': 5}, {'verdict': None}):
        assert R.whole_only(t) == ''


def test_pages_are_typed_as_ranges():
    assert (
        R.parse('35-37, 41', 50) == [35, 36, 37, 41] == R.parse(' 41;35 – 37 36', 50)
        and R.spell([41, 35, 36, 37, 36]) == '35-37, 41'
        and R.spell([]) == ''
    )
    for bad, why in (
        ('', 'at least one'),
        ('  ', 'at least one'),
        ('x', "isn't a page number"),
        ('9-7', 'runs backward'),
        ('49-51', 'pages 1 to 50'),
        ('0', 'pages 1 to 50'),
        ('3.5', "isn't a page number"),
    ):
        with pytest.raises(ValueError, match=why):
            R.parse(bad, 50)


# ------------------------------------------------------------------ note numbers
@pytest.mark.parametrize(
    'old, new, want',
    [
        ('a torn sail.4 Nobody', 'a torn sail.! Nobody', (0, ['4'], [], 0)),
        ('called it “seaworthy.”47 Two', 'called it “seaworthy.”” Two', (0, ['47'], [], 0)),
        ('past Osterwick.63 Gulls', 'past Osterwick.63 Gulls', (1, [], [], 0)),
        ('past Osterwick.63 Gulls', 'past Osterwick. 63 Gulls', (1, [], [], 0)),
        ('past Osterwick.63 Gulls', 'past Osterwick.68 Gulls', (0, [], ['63 → 68'], 0)),
        ('past Osterwick. 63 Gulls', 'past Osterwick. Gulls', (0, ['63'], [], 0)),
        (
            'past Osterwick.63 Gulls',
            'past another buoy',
            (0, [], [], 1),
        ),  # the word came back differently: nothing can be said
        ('the harbor12 was shut', 'the harbor was shut', (0, ['12'], [], 0)),
    ],
)
def test_a_note_number_is_compared_after_its_own_word(old, new, want):
    r = R.notes_of(old, new)
    assert (r['kept'], r['lost'], r['changed'], r['not_compared']) == want


@pytest.mark.parametrize(
    'text',
    [
        'open Drawer 15 and shelf 6',
        'in March 12 boats came',
        'See No. 12 and p. 3',
        'the year 1893, and 4.5 fathoms',
        'about 40% of them',
        'boats, 12; nets, 9',
        'Osterwick, 63-65',
        'ratio:3.14 held',
        'Harbor 2000 was built',
    ],
)
def test_an_ordinary_number_is_no_note(text):
    assert R.note_marks(text)[1] == [] and R.notes_of(text, '') == {
        'kept': 0,
        'lost': [],
        'changed': [],
        'not_compared': 0,
    }


def test_the_same_word_twice_is_compared_at_its_own_place():
    r = R.notes_of(
        'The harbor.3 closed. Later the harbor.4 opened again', 'The harbor.? closed. Later the harbor.4 opened again'
    )
    assert (r['kept'], r['lost']) == (1, ['3'])


def test_one_lost_number_lists_its_page():
    old = {p: f'the village slept in the harbor.{p} and woke' for p in range(1, 9)}
    new = {**old, 5: 'the village slept in the harbor.* and woke'}
    pages, tot = R.notes(old, new)
    assert pages == {'5': {'lost': ['5'], 'changed': []}} and (tot['lost'], tot['kept']) == (1, 7)
    assert (
        R.notes(old, old)[0] == {}
        and R.notes({}, {}) == ({}, {'lost': 0, 'changed': 0, 'kept': 0, 'not_compared': 0})
        and R.notes({1: None}, {})[0] == {}
    )


# ------------------------------------------------------------------ pages that are still missing characters
def test_a_page_with_far_fewer_characters_than_the_check_read_is_not_repaired():
    han = '漢字表記例文山川草木花鳥風月'
    w, r = R.repaired({'cn': 46}, 'x' + han[:7])
    assert w == 'not_repaired' and (r['seen'], r['written']) == (46, 7)
    assert (
        R.repaired({'cn': 20}, han[:11])[0] == 'not_repaired'
        and R.repaired({'cn': 20}, han[:12]) is None
        and R.repaired({'cn': 14}, han) is None
        and R.repaired({'cn': 46}, '')[1]['written'] == 0
        and 'none' in R.repaired({'cn': 46}, '')[1]['why']
    )
    assert (
        R.repaired({'cn': R.SEEN - 1}, '') is None and R.repaired(None, '') is None
    )  # too little seen to say anything
    assert R.repaired({'cn': 0}, han)[0] == 'unclear' and R.repaired({'cn': 0}, han[:3]) is None


def test_a_page_the_check_reads_mostly_unclearly_is_measured_against_all_it_read():
    """Small glossary print: 10 characters read clearly, 30 with fair confidence. 12 in the new text are more than the clear ones and still far too few."""
    kind, v = R.repaired({'cn': 10, 'n60': 30}, '漢' * 12)
    assert kind == 'not_repaired' and (v['seen'], v['written']) == (30, 12) and 'about 30' in v['why']
    assert (
        R.repaired({'cn': 10, 'n60': 30}, '漢' * 18) is None and R.repaired({'cn': 10, 'n60': 8}, '漢' * 6) is None
    )  # enough; and never measured against less than the clear ones
    assert R.repaired({'cn': R.SEEN - 1, 'n60': 30}, '') is None  # too few clear ones: the page may print none


def test_a_page_of_dashes_read_as_a_few_characters_is_not_called_a_page_that_lacks_them():
    """Long dashes come back as the same two or three characters. The page prints none, so nothing is missing; the new text is only worth a look when it holds many."""
    seen = {'cn': 12, 'cd': 5, 'n60': 35}
    kind, v = R.repaired(seen, '一' * 16)
    assert (
        kind == 'unclear'
        and (v['seen'], v['different'], v['written']) == (12, 5, 16)
        and 'only 5 of them different' in v['why']
        and R.repaired(seen, '一一') is None
    )
    assert (
        R.repaired({'cn': 12, 'cd': 6, 'n60': 35}, '一一')[0] == 'not_repaired'
    )  # six different ones: a page that prints some


def _tsv(*lines):
    """Tesseract's TSV of these lines: (text, left, width, conf) for each word, 30 px high."""
    out = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
    return out + ''.join(
        f'5\t1\t1\t1\t{n}\t{k}\t{x}\t{n * 50}\t{w}\t30\t{c}\t{t}\n'
        for n, ws in enumerate(lines, 1)
        for k, (t, x, w, c) in enumerate(ws, 1)
    )


def test_a_single_kana_between_latin_letters_is_no_character_the_page_prints():
    """Romanized Japanese: "Gakuj\u014dyo" comes back as "Gakuj", "\u306e", "yo". Nine such letters, six of them read as different ones, listed the page as not repaired."""
    import intake

    page = _tsv(*[[('Gakuj', 100, 90, 95), (k, 192, 16, 85), ('yo', 210, 30, 95)] for k in 'のヵなとをたのヵの'])
    seen = intake.cjk_probe_tsv(page)
    assert (seen['cn'], seen['cd'], seen['n60']) == (9, 6, 9) and seen['apart'] == {
        'cn': 0,
        'cd': 0,
        'n60': 0,
    }  # the stop's own counts stay
    assert (
        R.repaired(seen, '') is None
        and R.repaired({k: v for k, v in seen.items() if k != 'apart'}, '')[0] == 'not_repaired'
    )
    assert R.repaired(seen, '漢' * 12)[0] == 'unclear'  # and written ones are then compared by a person


def test_real_characters_beside_latin_letters_still_count():
    import intake

    one = [
        [('Kawa', 100, 80, 95), (h, 182, 30, 95), ('river', 214, 60, 95)] for h in '川山田水木火'
    ]  # one Chinese character in an English line
    two = [
        [('Kawa', 100, 80, 95), (h, 182, 60, 95), ('river', 244, 60, 95)] for h in ('かわ', 'やま', 'みず')
    ]  # two kana together
    far = [
        [('the', 100, 60, 95), (h, 190, 30, 95), ('particle', 250, 90, 95)] for h in 'はがをにのへ'
    ]  # a kana printed apart, with its spaces
    for rows in (one, two, far):
        seen = intake.cjk_probe_tsv(_tsv(*rows))
        assert 'apart' not in seen and seen['cn'] == 6 and R.repaired(seen, '')[0] == 'not_repaired'
    mixed = intake.cjk_probe_tsv(_tsv(*one, [('Gakuj', 100, 90, 95), ('の', 192, 16, 85), ('yo', 210, 30, 95)]))
    assert (
        mixed['cn'] == 7 and mixed['apart'] == {'cn': 6, 'cd': 6, 'n60': 6} and R.repaired(mixed, '')[1]['seen'] == 6
    )  # only the stray is left out


def test_the_record_and_the_words_for_the_report():
    base = {
        'offer': 'pages',
        'proposed': {'19': R.NEXT, '20': R.NAMED, '21': R.NEXT},
        'asked': [19, 20, 30],
        'kept': [21],
    }
    old = {19: 'the harbor.7 slept', 20: 'a list', 30: 'the pier.8 stood'}
    new = {19: 'the harbor.? slept', 20: 'a list 漢字', 30: 'the pier.3 stood'}
    r = R.result(base, old, new, {20: {'cn': 40}}, range(3, 41), [50], 'chi_tra+eng')
    assert (r['scope'], r['read'], r['added_by_person'], r['left'], r['read_first_time']) == (
        'pages',
        [19, 20, 30],
        [30],
        35,
        [50],
    )
    assert r['scripts'] == {
        '20': {'han': 2, 'kana': 0, 'hangul': 0}
    }  # only the page that was compared; 19 and 30 are not known
    assert list(r['not_repaired']) == ['20'] and r['notes'] == {
        '19': {'lost': ['7'], 'changed': []},
        '30': {'lost': [], 'changed': ['8 → 3']},
    }
    assert (
        'other 35 scanned pages keep their existing OCR text' in r['unchecked']
        and 'may still lack characters' in r['unchecked']
        and 'PDF 21' in r['unchecked']
    )
    said = {w: (y, p) for w, y, p in R.say(r)}
    assert (
        said['OCR text read again: note numbers lost'][1] == [19, 30]
        and 'not a verified error' in said['OCR text read again: note numbers lost'][0]
    )
    assert (
        said['OCR text read again: not repaired'][1] == [20]
        and 'PDF 20: 2 of about 40' in said['OCR text read again: not repaired'][0]
    )
    w = R.result({'offer': 'book', 'proposed': {}, 'asked': [], 'kept': []}, {3: 'a'}, {3: 'a'}, {}, [3], [], 'jpn+eng')
    assert w['scope'] == 'book' and R.say(w) == []
    assert (
        w['compared'] == 0
        and w['unchecked'] == 'The pages read again were not compared with the page image for missing characters.'
    )


def test_the_new_texts_characters_are_counted_by_script():
    assert R.scripts('漢字かなカナ 한글 ー・ abc') == {'han': 2, 'kana': 4, 'hangul': 2} and R.scripts('') == R.scripts(
        None
    ) == {'han': 0, 'kana': 0, 'hangul': 0}
    base = {'offer': 'book', 'proposed': {}, 'asked': [], 'kept': []}
    r = R.result(base, {3: 'a', 4: 'a'}, {3: 'a', 4: '漢'}, {3: {'cn': 8}}, [3, 4], [], 'jpn+eng')
    assert (
        r['scripts'] == {'3': {'han': 0, 'kana': 0, 'hangul': 0}} and r['not_repaired']['3']['written'] == 0
    )  # compared and empty; 4: not compared


def test_a_whole_pdf_says_how_many_pages_were_compared_with_their_images():
    base = {'offer': 'pages', 'proposed': {'4': R.NAMED, '5': R.NEXT}, 'asked': [], 'kept': []}
    text = {p: 'a list' for p in range(1, 9)}
    r = R.result(base, text, text, {4: {'cn': 9}, 5: {'cn': 0}}, range(1, 9), [], 'jpn+eng')
    assert (
        r['compared'] == 2
        and r['unchecked']
        == 'Only 2 of the 8 pages read again were compared with the page image for missing characters.'
        and list(r['not_repaired']) == ['4']
    )
    assert 'unchecked' not in R.result(
        base, text, text, {p: {'cn': 0} for p in text}, range(1, 9), [], 'jpn+eng'
    )  # each was compared: nothing to say
    k = R.result({**base, 'kept': [9]}, text, text, {4: {'cn': 9}}, range(1, 10), [], 'jpn+eng')['unchecked']
    assert 'PDF 9' in k and 'Only 1 of the 8 pages read again was compared' in k
