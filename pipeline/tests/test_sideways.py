"""#227: pages printed sideways whose OCR text is letter salad are found and reported, never changed."""

import pytest
from lib import sideways as S

BODY = (
    'Population births deaths marriages divorces number percent resident island county annual report source table year total '
    * 3
)
SALAD = 'a b c 1 d e f g 2 h i jk l m n o p q r s t u v w x y z ab cd ef gh ij kl mn op qr st uv wx yz a b c d e f'
WORDS = BODY.split()[:16]
TURNS = (0, 90, 180, 270)


def tsv(words, conf=90):
    return 'h\n' + '\n'.join('\t'.join(['5', '1', '1', '1', '1', '1', '0', '0', '9', '9', str(conf), w]) for w in words)


def test_only_letter_salad_is_garbled():
    assert (
        S.garbled(SALAD)
        and not S.garbled(BODY)
        and not S.garbled('a b c')
        and not S.garbled('')
        and not S.garbled(None)
    )
    assert not S.garbled('12 34 56 78 ' * 40)  # a table of numbers holds no letter pieces


@pytest.mark.parametrize(
    'scores, want',
    [
        ({0: 0, 90: 30, 180: 1, 270: 2}, 90),
        ({0: 0, 90: 2, 180: 1, 270: 30}, 270),
        ({0: 30, 90: 2, 180: 1, 270: 2}, 0),
        ({0: 1, 90: 9, 180: 0, 270: 0}, None),
        ({0: 10, 90: 18, 180: 10, 270: 1}, None),
        ({0: 0, 90: 20, 180: 20, 270: 0}, None),
        ({}, None),
    ],
)
def test_direction_is_given_only_when_it_is_clear(scores, want):
    assert S.direction(scores) == want


def test_repeated_and_doubtful_words_do_not_count():
    v = S.vocabulary([BODY])
    assert (
        S.known_words(tsv(['Total'] * 40), v) == 1
        and S.known_words(tsv(WORDS, 10), v) == 0
        and S.known_words(tsv(['zzzz']), v) == 0
    )
    assert S.known_words('', v) == 0


def find(best, n=1):
    seen = []

    def read(p):
        seen.append(p)
        return {a: tsv(WORDS if a == best else []) for a in TURNS}

    return S.find({1: BODY, 2: BODY, **{3 + i: SALAD for i in range(n)}}, range(1, 3 + n), read), seen


def test_a_sideways_page_is_found_and_reported():
    f, seen = find(90)
    assert (
        set(f['pages']) == {'3'} and f['pages']['3']['direction'] == 90 and seen == [3]
    )  # only the garbled page is read
    ((what, why, pages),) = S.say(f)
    assert what == 'OCR layer: pages printed sideways' and pages == [3] and 'left as it is' in why


def test_short_words_that_are_the_books_own_are_left_alone():
    chant = 'e ke ka la i ka i o na a i ' * 8  # Hawaiian: short words, but the page reads well
    assert S.find(
        {
            1: BODY,
            2: BODY,
            3: chant + ' '.join(sorted(set(WORDS + BODY.split()))) + ' island county births',
            4: '가 나 다 라 마 바 ' * 20,
        },
        [1, 2, 3, 4],
        lambda p: {a: tsv([]) for a in TURNS},
    ) in (None, {'pages': {}, 'unclear': [], 'upright': [], 'not_looked_at': [], 'seconds': 0.0})


@pytest.mark.parametrize('best, want', [(0, []), (90, [3])])
def test_an_upright_page_whose_text_still_reads_is_not_reported(best, want):
    f = S.find(
        {1: BODY, 2: BODY, 3: SALAD + ' ' + ' '.join(WORDS[:12])},
        [1, 2, 3],
        lambda p: {a: tsv(WORDS if a == best else []) for a in TURNS},
    )
    assert [p for _, _, ps in S.say(f) for p in ps] == want


@pytest.mark.parametrize('upright, turned, want', [(5, 14, [3]), (8, 14, []), (14, 8, [])])
def test_a_page_that_leans_sideways_is_listed_though_its_old_text_holds_ten_words(upright, turned, want):
    words = {0: WORDS[:upright], 90: WORDS[:turned]}  # not three times the upright reading, so no clear direction
    f = S.find(
        {1: BODY, 2: BODY, 3: SALAD + ' ' + ' '.join(WORDS[:12])},
        [1, 2, 3],
        lambda p: {a: tsv(words.get(a, [])) for a in TURNS},
    )
    assert not f['pages'] and f['unclear'] == want


@pytest.mark.parametrize('best', [0, None])
def test_garbled_pages_without_a_sideways_direction_are_still_listed(best):
    f, _ = find(best)
    assert not f['pages']
    ((what, _, pages),) = S.say(f)
    assert what == 'OCR layer: text in pieces' and pages == [3]


def test_pages_past_the_limit_are_named():
    f, seen = find(90, S.PAGES_MAX + 5)
    assert len(f['not_looked_at']) == 5 and len(seen) == S.PAGES_MAX
    assert sorted(p for _, _, ps in S.say(f) for p in ps) == list(range(3, 3 + S.PAGES_MAX + 5))


def test_a_clean_book_is_recorded_as_before():
    assert S.find({1: BODY, 2: BODY}, [1, 2], lambda p: 1 / 0) is None and S.say(None) == []


# ---- pages with little or no text (#227, 185s item 5)
FULL = (
    BODY + 'chapter village school church road river field house market harbor mountain garden'
)  # 28 different words: a page that reads well


def little(texts, best, ink=lambda p: 0.05):
    """find() with an ink reading; best: {page: the angle its words are read at}."""
    seen = []

    def read(p):
        seen.append(p)
        return {a: tsv(WORDS if a == best.get(p) else []) for a in TURNS}

    book = {1: FULL, 2: FULL, **texts}
    return S.find(book, sorted({*book, *best}), read, ink), seen


@pytest.mark.parametrize('text', [None, '', 'Fig 3', 'a b c 1 2', ' '.join(WORDS[:12])])
def test_a_sideways_page_with_little_or_no_text_is_found(text):
    f, seen = little({} if text is None else {3: text}, {3: 90})
    assert seen == [3] and f['pages'] == {'3': {'direction': 90, 'known_words': 16, 'little_text': True}}
    ((what, why, pages),) = S.say(f)
    assert (
        what == 'OCR layer: sideways pages with little text'
        and pages == [3]
        and 'little or no usable text' in why
        and 'letters and digits' not in why
    )
    assert S.say(f, new=True)[0][0] == 'New OCR text: sideways pages with little text'


@pytest.mark.parametrize('best', [0, None])
def test_a_page_with_little_text_and_no_sideways_direction_adds_nothing(best):
    f, seen = little({3: ''}, {3: best})
    assert f is None and seen == [3]  # looked at, and the book is recorded as before


def test_blank_pages_and_pages_in_another_script_are_not_opened():
    assert little({3: '', 4: '国家図書館蔵書目録' * 6}, {3: 90, 4: 90}, lambda p: 0.004 if p == 3 else 0.05) == (
        None,
        [],
    )


def test_nothing_is_opened_when_the_book_has_too_few_words_to_tell_a_direction():
    assert S.find({1: 'one two', 2: 'one two', 3: ''}, [1, 2, 3], lambda p: 1 / 0, lambda p: 0.05) is None


def test_the_garbled_pages_are_recorded_the_same_beside_pages_with_little_text():
    f, seen = little({3: SALAD, 4: SALAD, 5: '', 6: 'Map'}, {3: 90, 4: None, 5: 0, 6: None})
    g = S.find(
        {1: FULL, 2: FULL, 3: SALAD, 4: SALAD},
        [1, 2, 3, 4],
        lambda p: {a: tsv(WORDS if (p, a) == (3, 90) else []) for a in TURNS},
    )
    assert (
        {**f, 'seconds': 0} == {**g, 'seconds': 0}
        and sorted(seen) == [3, 4, 5, 6]
        and set(f) == {'pages', 'unclear', 'upright', 'not_looked_at', 'seconds'}
    )


def test_each_kind_of_page_has_its_own_limit():
    n, m = S.PAGES_MAX, S.LITTLE_MAX
    bad = {3 + i: SALAD for i in range(n + 2)}
    few = {500 + i: '' for i in range(m + 3)}
    f, seen = little({**bad, **few}, {p: 90 for p in (*bad, *few)})
    assert (
        len(seen) == n + m
        and f['not_looked_at'] == [n + 3, n + 4]
        and f['little_text_not_looked_at'] == [500 + m, 501 + m, 502 + m]
    )
    said = S.say(f)
    assert [w for w, _, _ in said][-1] == 'OCR layer: direction not checked' and sorted(
        p for _, _, ps in said for p in ps
    ) == sorted({*bad, *few})


def test_ink_is_the_dark_share_of_the_page():
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument.new()
    assert S.ink_of(doc.new_page(400, 400)) == 0


def test_words_never_claim_more_than_was_seen():
    text = ' '.join(
        w + why for w, why, _ in S.say(find(90)[0]) + S.say(find(None)[0]) + S.say(little({3: ''}, {3: 90})[0])
    )
    assert ' we ' not in text.lower() and 'correct' not in text


def test_intake_reports_the_page_and_changes_nothing(tmp_path, monkeypatch):
    """Through intake's own reader: the page is turned four ways in a mode that never turns it by itself, with English letters only."""
    import intake
    from PIL import Image

    calls = []

    class Page:
        def render(self, scale):
            return type('B', (), {'to_pil': lambda s: Image.new('RGB', (40, 60), 'white')})()

    def run(cmd, **kw):
        calls.append((Image.open(cmd[1]).size, cmd))
        return type('R', (), {'returncode': 0, 'stdout': 'h', 'stderr': ''})()

    monkeypatch.setattr(intake, 'run', run)
    got = intake.four_ways([Page()], 1, str(tmp_path), 3)
    assert (
        sorted(got) == [0, 90, 180, 270]
        and sorted(c[0] for c in calls) == [(40, 60), (40, 60), (60, 40), (60, 40)]
        and not list(tmp_path.iterdir())
    )
    assert all(c[1][c[1].index('--psm') + 1] == '6' and c[1][c[1].index('-l') + 1] == 'eng' for c in calls)


def test_new_ocr_text_is_named_as_new():
    f, _ = find(90)
    ((what, why, _),) = S.say(f, new=True)
    assert what == 'New OCR text: pages printed sideways' and why.startswith('the new OCR text of these pages')
