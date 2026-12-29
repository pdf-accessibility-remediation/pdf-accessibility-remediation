"""test_ocr_correction_start.py: a correction whose box started from the finished PDF's text, the AI's readings in it (#224). Only what the
person changed there is the person's; the AI's reading keeps the page's other words. Made-up words, synthetic pages, no model.

    python -m pytest tests/test_ocr_correction_start.py -q
"""

import hashlib, json, os, random, re, shutil, subprocess, sys, time
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from lib import ocrfix, glance as G  # noqa: E402
from ports import serving  # noqa: E402
from review import core, ocr as O  # noqa: E402
from test_ocr_verdict import intake, run_folder, call, ocr_data  # noqa: E402
from test_review_sessions import up  # noqa: E402
from test_cjk_page_readings import cjk_layer  # noqa: E402
from test_ocr_corrections import corrected, run_texts  # noqa: E402
from test_synthetic import run  # noqa: E402
from test_dates import js_file_cmd, js_runner  # noqa: E402
from test_ocr_hidden_font import page  # noqa: E402
from test_ocr_word_pieces import read_by, unharmed  # noqa: E402

W = str.split


def shares(old, start, new):
    """({OCR word: its share} for the words that are the person's, {OCR word: words added after it})"""
    got, mine = ocrfix.from_start(W(old), W(start), W(new))
    o = W(old)
    assert all(
        got[n][0] == [o[n]] for n in range(len(o)) if n not in mine
    )  # every other word keeps itself: the AI's step has it
    return {o[n]: ' '.join(got[n][0]) for n in sorted(mine)}, {
        o[n]: ' '.join(got[n][1]) for n in sorted(mine) if got[n][1]
    }


# ------------------------------------------------------------------ lib/ocrfix.from_start
@pytest.mark.parametrize(
    'old, start, new, theirs, added',
    [
        ('na mea kahiko', 'nā mea kahiko', 'nā mea kahiki', {'kahiko': 'kahiki'}, {}),  # the AI's nā stays the AI's
        (
            'na mea kahiko',
            'nā mea kahiko',
            'na mea kahiko',
            {'na': 'na'},
            {},
        ),  # the OCR's word put back: the person's, though the OCR has it
        ('na mea kahiko', 'nā mea kahiko', 'nā mea kahiko', {}, {}),
        ('na mea kahiko', 'nā mea kahiko', 'nā mea hou kahiko', {'mea': 'mea hou'}, {'mea': 'hou'}),  # a word added
        ('na mea kahiko', 'nā mea kahiko', 'nā kahiko', {'mea': ''}, {}),  # taken out
        ('na mea kahiko', 'nā mea kahiko', 'ua hiki mea kahiko', {'na': 'ua hiki'}, {}),  # the AI's word split in two
        (
            'na mea ka hiko',
            'nā mea kahiko',
            'nā mea kahiki',
            {'ka': 'kahiki'},
            {},
        ),  # the AI joined two: the word is on the first, the second is empty already
        (
            'na mea kahiko',
            '12 na mea kahiko',
            'na mea kahiki',
            {'kahiko': 'kahiki'},
            {},
        ),  # a page number the OCR words lack, taken out
    ],
)
def test_only_what_differs_from_the_starting_text_is_the_persons(old, start, new, theirs, added):
    got = shares(old, start, new)
    if old == 'na mea ka hiko':
        assert {k: v for k, v in got[0].items() if v} == theirs
    else:
        assert got == (theirs, added)


def test_a_word_changed_where_the_page_has_no_ocr_word_is_refused():
    assert ocrfix.from_start(W('na mea kahiko'), W('CHAPTER na mea kahiko'), W('CHAPTERS na mea kahiko')) is None


@pytest.mark.parametrize(
    'old, start, new, theirs',
    [
        (
            '12 oaka mea kahiko',
            'ʻōaha mea kahiko',
            'zuvu mea kahiko',
            {'oaka': 'zuvu'},
        ),  # by position, 12 and oaka were both the first word's
        ('12 oaka mea kahiko', 'ʻōaha mea kahiko', 'ʻōaha hou mea kahiko', {'oaka': 'ʻōaha hou'}),
        ('na mea kahiko 214', 'na mea kaihko', 'na mea zuvu', {'kahiko': 'zuvu'}),
        ('ka 87 hale o ka aina nui', 'ka hāle o ka ʻāina nui', 'ka zuvu o ka ʻāina nui', {'hale': 'zuvu'}),
    ],
)
def test_a_number_hidden_beside_an_ai_read_word_never_takes_the_persons_word(old, start, new, theirs):
    """E048's shape: apply.py meets the page number as an OCR word, the finished PDF's text is without it."""
    assert shares(old, start, new)[0] == theirs


@pytest.mark.parametrize(
    'old, start, new', [('xqzj wvkp mea', 'ʻōaha mea', 'zuvu mea'), ('mea xqzj wvkp', 'mea ʻōaha', 'mea ʻōaha hou')]
)
def test_a_word_that_could_be_either_of_two_ocr_words_is_not_guessed(old, start, new):
    why = []
    assert ocrfix.from_start(W(old), W(start), W(new), why) is None and why == ['not_certain', 'ʻōaha']
    n = W(new)
    n[W(start).index('ʻōaha')] = 'ʻōaha'
    n = [w for w in n if w != 'hou']
    n[n.index('mea')] = 'mau'  # that word put back, another changed: placed
    assert shares(old, start, ' '.join(n))[0] == {'mea': 'mau'}


def test_every_starting_word_is_given_its_ocr_words_once_and_in_order():
    rnd = random.Random(268)
    word = lambda: ''.join(rnd.choice('aeiouhklmnp') for _ in range(rnd.randint(2, 7)))
    for _ in range(100):
        old = [word() for _ in range(40)]
        start, true = [], []  # each word kept, respelled, or hidden (a page number)
        for n, w in enumerate(old):
            r = rnd.random()
            if r < 0.05:
                continue
            start.append(w + 'ʻ' if r < 0.4 else w)
            true.append(n)
        got = ocrfix.align(old, start)
        assert [j for js, _, _ in got for j in js] == list(range(len(start)))
        os_ = [o for _, xs, _ in got for o in xs]
        assert os_ == sorted(set(os_))
        assert all(xs == [true[js[0]]] for js, xs, sure in got if sure and len(js) == 1), (old, start)


def test_one_change_among_the_ais_readings_is_one_word_whatever_the_ai_changed():
    """The reviewer's trial (243r section 9), with made-up words: the AI changed a third of the words, the person one more."""
    rnd = random.Random(224)
    for _ in range(300):
        old = [''.join(rnd.choice('aeiouhklmnp') for _ in range(rnd.randint(2, 7))) for _ in range(30)]
        start = [w + 'ʻ' if rnd.random() < 0.34 else w for w in old]
        k = rnd.randrange(30)
        new = [*start]
        new[k] = 'zuvu'
        got, mine = ocrfix.from_start(old, start, new)
        assert len(mine) == 1 and got[next(iter(mine))][0] == ['zuvu'] and old[next(iter(mine))] == old[k]


# ------------------------------------------------------------------ apply.py: the person's words, and the AI's on the rest of the page
LINES = [['na', 'mea', 'kahiko'], ['ka', 'aina', 'nui'], ['o', 'Hawaii', 'nei']]
BASE = 'na mea kahiko\nka aina nui\no Hawaii nei'
READ = 'nā mea kahiko\nka ʻāina nui\no Hawaiʻi nei'  # the AI's reading, in the finished PDF when the box opened
WO = {'page_readings': [{'page': 1, 'text': READ}]}


def layer(tmp_path, kind):
    """The same page as OCRmyPDF writes it, one word an operator; as another program does; and with a whole line in one operator."""
    src = str(tmp_path / 'src.pdf')
    if kind == 'ocrmypdf':
        cjk_layer(src, lines=LINES, spaced=True)
    elif kind == 'ocrmypdf, a line in one':
        cjk_layer(src, lines=[[' '.join(x)] for x in LINES])
    else:
        page(
            src,
            ' '.join(
                f'BT /F1 12 Tf 3 Tr 1 0 0 1 72 {700 - 30 * n} Tm {{{n}}}({" ".join(x)}) Tj~ET'
                for n, x in enumerate(LINES)
            ),
        )


KINDS = pytest.mark.parametrize('kind', ['ocrmypdf', 'ocrmypdf, a line in one', 'another program'])


def heard(out):
    return [' '.join(ws) for ws in read_by(out)]  # Chrome's engine, pdfplumber


def go(tmp_path, kind, text, wo=WO, start=READ, name='out'):
    layer(tmp_path, kind)
    src, out, log, v = corrected(tmp_path, text=text, wo=wo, start=start, name=name)
    unharmed(v)
    assert not log.get('rejected') and log['ocr_corrections']['pages'][0]['attached'], log.get('rejected')
    return ' '.join(' '.join(run_texts(out).values()).split()), out, log


@KINDS
def test_a_persons_word_and_the_ais_readings_are_both_in_the_text(tmp_path, kind):
    got, out, log = go(tmp_path, kind, READ.replace('nui', 'iki'))
    want = ' '.join(READ.replace('nui', 'iki').split())
    assert sorted(got.split()) == sorted(want.split())
    (r,) = log['ocr_corrections']['pages']
    assert r['ai_kept'] and 'kept_ocr' not in r and 'page_readings_not_attached' not in log['ocr_corrections']
    assert log['page_readings'][0]['changed'] == 3
    for t in heard(out):
        assert t == want


NUMBERED = {'page_readings': [{'page': 1, 'text': READ.replace('nā mea', 'ʻōaha mea')}]}


def numbered(tmp_path, monkeypatch, kind, first, text, start):
    """The page with a number above its text and `first` as its first word, corrected."""
    monkeypatch.setitem(globals(), 'LINES', [['12'], [first, 'mea', 'kahiko'], *LINES[1:]])
    layer(tmp_path, kind)
    src, out, log, v = corrected(tmp_path, text=text, wo=NUMBERED, start=start)
    unharmed(v)
    return out, log


@KINDS
def test_a_page_number_the_finished_pdf_hides_keeps_its_number(tmp_path, monkeypatch, kind):
    start = squeeze(READ.replace('nā', 'ʻōaha'))
    out, log = numbered(tmp_path, monkeypatch, kind, 'oaka', start.replace('ʻōaha', 'zuvu'), start)
    assert log['ocr_corrections']['pages'][0]['attached'], log['ocr_corrections']
    for t in heard(out):
        assert t == '12 ' + start.replace('ʻōaha', 'zuvu')


def test_a_word_that_cannot_be_placed_leaves_the_page_and_the_report_names_it(tmp_path, monkeypatch):
    start = squeeze(READ.replace('nā', 'ʻōaha'))
    out, log = numbered(tmp_path, monkeypatch, 'ocrmypdf', 'xq', start.replace('ʻōaha', 'zuvu'), start)
    (r,) = log['ocr_corrections']['pages']
    assert not r['attached'] and (r['reason'], r['word']) == ('not_certain', 'ʻōaha')
    assert all('zuvu' not in t for t in heard(out))
    why, do = O.left_why({'apply': log}, 1)
    assert (
        why
        == 'it changes a word that cannot be matched to the OCR text with certainty (the text the correction started from has "ʻōaha" there)'
        and 'put that word back as it was' in do
    )


@KINDS
def test_the_ocrs_own_word_put_back_wins_over_the_ais_reading(tmp_path, kind):
    got, out, log = go(tmp_path, kind, READ.replace('ʻāina', 'aina'))
    want = 'nā mea kahiko ka aina nui o Hawaiʻi nei'
    assert (
        log['ocr_corrections']['pages'][0]['kept_ocr'] == ['aina']
        and log['page_readings'][0]['corrected_by_person'] == 1
    )
    for t in heard(out):
        assert t == want


@KINDS
def test_the_ocrs_own_word_put_back_wins_over_a_word_reading_too(tmp_path, kind):
    """ocr_words: one reading for a word form everywhere in the book."""
    wo = {
        'schema': 'workorder/0.2',
        'ocr_words': [
            {'id': 1, 'text': 'Hawaii', 'reads': 'Hawaiʻi', 'count': 1},
            {'id': 2, 'text': 'aina', 'reads': 'ʻāina', 'count': 1},
        ],
    }
    start = BASE.replace('Hawaii', 'Hawaiʻi').replace('aina', 'ʻāina')
    got, out, log = go(tmp_path, kind, start.replace('ʻāina', 'aina').replace('nui', 'iki'), wo=wo, start=start)
    for t in heard(out):
        assert t == 'na mea kahiko ka aina iki o Hawaiʻi nei', t


@KINDS
def test_an_ai_reading_rejected_later_goes_and_the_persons_word_stays(tmp_path, kind):
    """Review again: the same correction, and the AI's reading taken out of the work order. Its words are the OCR's again."""
    got, out, log = go(tmp_path, kind, READ.replace('nui', 'iki'), wo={})
    for t in heard(out):
        assert t == ' '.join(BASE.replace('nui', 'iki').split())


@KINDS
def test_a_correction_with_no_starting_text_is_the_persons_whole_page_as_before(tmp_path, kind):
    got, out, log = go(tmp_path, kind, BASE.replace('nui', 'iki'), start=None)
    assert log['ocr_corrections']['page_readings_not_attached'] == [1] and log['page_readings'] == []
    for t in heard(out):
        assert t == ' '.join(BASE.replace('nui', 'iki').split())


@KINDS
def test_a_word_typed_beside_the_ais_leaves_the_reading_the_ais(tmp_path, kind):
    got, out, log = go(tmp_path, kind, READ.replace('ʻāina', 'ʻāina hou'))
    (r,) = log['page_readings']
    assert (
        r['changes'] == [['na', 'nā'], ['aina', 'ʻāina'], ['Hawaii', 'Hawaiʻi']]
        and r['changed'] == 3
        and not r.get('corrected_by_person')
    )
    for t in heard(out):
        assert t == ' '.join(READ.replace('ʻāina', 'ʻāina hou').split())


@KINDS
@pytest.mark.parametrize(
    'was, now',
    [('nui', 'nui loa'), ('nei', ''), ('ʻāina', 'ʻāina hou'), ('mea', 'mau mea'), ('kahiko', ''), ('nui', 'iki loa')],
)
def test_a_word_added_and_one_taken_out_leave_the_readings_alone(tmp_path, kind, was, now):
    """Often in the same operator as an AI-read word: verify.py must know both changes as one (unharmed)."""
    got, out, log = go(tmp_path, kind, READ.replace(was, now))
    for t in heard(out):
        assert t == ' '.join(READ.replace(was, now).split())


@pytest.mark.parametrize('soft', ['', '\xad'])
def test_the_reading_reaches_the_same_words_with_a_correction_and_without(tmp_path, soft):
    """A soft hyphen isn't in the page's words. Such a page was read operator by operator, a word of two operators was missed, and a correction
    anywhere on the page then changed that word too."""
    page(
        str(tmp_path / 'src.pdf'),
        f'BT /F1 12 Tf 3 Tr 1 0 0 1 72 700 Tm {{0}}(ka ain) Tj (a nui lo{soft}) Tj~ET BT /F1 12 Tf 3 Tr 1 0 0 1 72 670 Tm {{1}}(i na mea) Tj~ET',
    )
    wo = {'page_readings': [{'page': 1, 'text': 'ka ʻāina nui loi nā mea'}]}
    start = 'ka ʻāina nui lo i nā mea'
    for text, name in ((start, 'none'), (start.replace('mea', 'zuvu'), 'out')):
        src, out, log, v = corrected(tmp_path, text=text, wo=wo, start=start, attach=name == 'out', name=name)
        unharmed(v)
        assert log['page_readings'][0]['changed'] == 2
        for t in heard(out):
            assert re.sub('[\xad￾]', '', t).replace('lo i ', 'loi ') == text.replace('lo i ', 'loi '), (
                name,
                t,
            )  # ￾: the soft hyphen in Chrome's engine


# ------------------------------------------------------------------ Chinese, Japanese and Korean readings
CJK = [['圖書館', '每日', '開放'], ['時間', '早上', '九黠'], ['請勿', '喧嘩', '飮食']]
CJK_READ = '圖書館 毎日 開放\n時間 早上 九點\n請勿 喧嘩 飲食'  # 每 read as 毎, 黠 as 點, 飮 as 飲


def cjk(tmp_path, text, **k):
    cjk_layer(str(tmp_path / 'src.pdf'), lines=CJK, spaced=True)
    src, out, log, v = corrected(
        tmp_path, text=text, wo={'page_readings': [{'page': 1, 'kind': 'cjk', 'text': CJK_READ}]}, **k
    )
    unharmed(v)
    return ''.join(''.join(run_texts(out).values()).split()), log


def test_a_chinese_reading_leaves_the_persons_words_and_has_the_others(tmp_path):
    got, log = cjk(tmp_path, CJK_READ.replace('早上', '晚上'), start=CJK_READ)
    assert got == ''.join(CJK_READ.replace('早上', '晚上').split()), log


def test_a_chinese_word_put_back_wins_over_the_reading(tmp_path):
    got, log = cjk(tmp_path, CJK_READ.replace('毎日', '每日'), start=CJK_READ)
    assert (
        got == ''.join(CJK_READ.replace('毎日', '每日').split()) and log['page_readings'][0]['corrected_by_person'] == 1
    )
    assert not log['page_readings'][0].get('unplaced')  # a word a person settled isn't one the reading is short of


LINE, LINE_READ = [['圖書館每日開放'], ['時間早上九黠']], '圖書館毎日開放\n時間早上九點'


@pytest.mark.parametrize(
    'was, now, ais',
    [('放', '始', [['每', '毎']]), ('開放', '開放 今', [['每', '毎']]), ('毎', '每', []), ('毎日', '晚日', [])],
)
def test_the_readings_letters_in_a_line_a_person_changed_are_listed_as_the_ais(tmp_path, was, now, ais):
    """One word is a whole line here. All of it was credited to the person, and the list of OCR words no longer read lacked what the AI had changed in it."""
    cjk_layer(str(tmp_path / 'src.pdf'), lines=LINE, spaced=True)
    src, out, log, v = corrected(
        tmp_path,
        text=LINE_READ.replace(was, now),
        start=LINE_READ,
        wo={'page_readings': [{'page': 1, 'kind': 'cjk', 'text': LINE_READ}]},
    )
    unharmed(v)
    assert ''.join(''.join(run_texts(out).values()).split()) == ''.join(LINE_READ.replace(was, now).split())
    (r,) = log['page_readings']
    assert r['changes'] == [['時間早上九黠', '時間早上九點'], *ais] and r['changed'] == len(r['changed_at']) == 1 + len(
        ais
    )
    assert r.get('corrected_by_person') == (None if ais else 1) and not r.get('unplaced')


@pytest.mark.parametrize(
    'was, now',
    [
        ('구름처럼흐르는강물', 'Zuvu'),
        ('구름처럼흐르는강물', ''),
        ('구름처럼흐르는강물', '강'),
        ('구름처럼흐르는강물', '구름처럼흐르는강물 Zuvu'),
        ('바다', '바다 Zuvu'),
    ],
)
def test_a_persons_word_doesnt_take_the_reading_of_the_word_beside_it(tmp_path, was, now):
    """The reading is paired with the OCR's own words. Paired with "Zuvu", most of what it reads for 빼 went to the person's word, and was lost."""
    cjk_layer(
        str(tmp_path / 'src.pdf'), lines=[['바다', '빼', '구름처럼흐르는강물'], ['나무', '아래', '앉았다']], spaced=True
    )
    start = '바다 山川을넘어 구름처럼흐르는강물\n나무 아래 앉았다'
    wo = {
        'page_readings': [{'page': 1, 'kind': 'cjk', 'text': '바다 山川을 넘어 구름처럼 흐르는 강물\n나무 아래 앉았다'}]
    }
    for text, name in ((start, 'none'), (start.replace(was, now), 'out')):  # without a correction, and with one
        src, out, log, v = corrected(tmp_path, text=text, wo=wo, start=start, attach=name == 'out', name=name)
        unharmed(v)
        assert ''.join(''.join(run_texts(out).values()).split()) == ''.join(text.split()), log
        assert not log['page_readings'][0].get('unplaced')


# ------------------------------------------------------------------ the box: the finished PDF's text, saved beside the OCR's
def finished_run(tmp_path, kind, out, log, **record):
    """A run folder as a finished book leaves it: the OCR's PDF, the finished one and its record. No correction saved yet."""
    R = run_folder(tmp_path, it=intake(pages=1), pdf=False)
    shutil.copy(str(tmp_path / 'src.pdf'), os.path.join(R, '_intake', 'intake.pdf'))
    shutil.copy(out, os.path.join(R, 'b_remediated.pdf'))
    core.save(
        os.path.join(R, 'record.json'),
        {
            'document': {'output': 'b_remediated.pdf'},
            'apply': {k: log[k] for k in ('page_readings', 'ocr_corrections') if log.get(k)},
            **record,
        },
    )
    return R


def readings_only(tmp_path, kind, wo=WO):
    layer(tmp_path, kind)
    src, out, log, v = corrected(tmp_path, attach=False, wo=wo)
    unharmed(v)
    return out, log


squeeze = lambda t: ' '.join(t.split())


@KINDS
def test_the_box_starts_from_the_finished_pdfs_text(tmp_path, kind):
    out, log = readings_only(tmp_path, kind)
    R = finished_run(tmp_path, kind, out, log)
    assert squeeze(O.starting(R, 1)) == squeeze(READ)


def test_spoken_text_is_in_the_box_and_a_word_emptied_is_not(tmp_path):
    """Visible text, or a font that can't be followed, keeps its letters under spoken text: the box has what is spoken."""
    ch = lambda t, x, sp=None: {
        'text': t,
        'x0': x,
        'x1': x + 5,
        'top': 0,
        'bottom': 10,
        'size': 10,
        'mcid': 0,
        'tag': 'P',
        **({'spoken': sp} if sp else {}),
    }
    line = [ch('n', 0, (1, 'nā')), ch('a', 5, (1, 'nā')), ch('m', 20), ch('a', 25), ch('x', 40, (2, ''))]
    assert ocrfix.finished(line) == 'nā ma'
    assert (
        ocrfix.finished([ch('a', 0), ch('-', 5, (3, '\xad'))]) == 'a-'
    )  # a line-end hyphen stays as the page prints it
    assert (
        ocrfix.finished([ch('a', 0, (4, 'x')), ch('b', 20, (5, 'x'))]) == 'x x'
    )  # two stretches with the same words are two


def test_before_a_book_is_finished_the_box_has_the_ocrs_text(tmp_path):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    os.remove(os.path.join(R, 'b_remediated.pdf'))
    assert O.starting(R, 1) is None
    os.remove(os.path.join(R, 'record.json'))
    assert O.starting(R, 1) is None


def test_a_page_with_an_approved_chinese_reading_keeps_the_ocrs_text_in_the_box(tmp_path):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    log['page_readings'][0]['checked_draft'] = True
    assert O.starting(finished_run(tmp_path, 'ocrmypdf', out, log), 1) is None


def save(R, text, start='ask'):
    return O.record_correction(
        R,
        {'page': 1, 'text': text, 'reviewer': 'Kim'},
        BASE,
        via='page',
        start=O.starting(R, 1) if start == 'ask' else start,
    )


def held(R):
    return next(iter(O.corrections(core.load(os.path.join(R, '_intake', 'intake.json')))), None)


def test_a_correction_keeps_the_text_it_started_from_however_often_it_is_edited(tmp_path):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    first = O.starting(R, 1)
    save(R, READ.replace('nui', 'iki'))
    assert held(R)['start'] == first and held(R)['base'] == BASE
    save(R, READ.replace('nui', 'loa'))
    assert held(R)['start'] == first
    # taken back while the finished PDF holds it: the text the PDF had before it, never its own words as another's
    core.save(
        os.path.join(R, 'record.json'),
        {
            **core.load(os.path.join(R, 'record.json')),
            'apply': {
                'ocr_corrections': {'pages': [{'page': 1, 'attached': True, 'text_sha256': held(R)['text_sha256']}]}
            },
        },
    )
    O.record_correction(
        R, {'page': 1, 'remove': True, 'mark': O.correction_mark(held(R)), 'reviewer': 'Kim'}, None, via='page'
    )
    assert held(R) is None and O.starting(R, 1) == first


def test_an_older_correction_with_no_starting_text_keeps_its_meaning_when_edited(tmp_path):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    save(R, BASE.replace('nui', 'iki'), start=None)
    assert 'start' not in held(R) and O.starting(R, 1) is None


def test_the_same_text_as_the_box_had_is_refused_in_its_own_words(tmp_path):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    start = O.starting(R, 1)
    with pytest.raises(ValueError) as e:
        save(R, READ)
    assert e.value.page.startswith('This is the text the box started with.') and 'Remove correction' not in e.value.page
    save(R, BASE)
    assert squeeze(held(R)['text']) == squeeze(BASE)  # the OCR's own words put back: a correction
    with pytest.raises(ValueError) as e:
        save(R, start)
    assert (
        e.value.page.startswith("This is the page's text without a correction.")
        and 'select Remove correction.' in e.value.page
    )


def test_a_correction_from_another_starting_text_waits_for_the_next_finish(tmp_path):
    """The same words typed over another text: other words are the person's, so the PDF is out of date."""
    fix = {'page': 1, 'text': READ, 'text_sha256': ocrfix.sha(READ), 'base': BASE}
    row = {'page': 1, 'attached': True, 'text_sha256': fix['text_sha256'], 'base_sha256': ocrfix.sha(BASE)}
    ask = lambda c, r: G.corrections_waiting(
        {'review': {'ocr_corrections': [c]}}, {'apply': {'ocr_corrections': {'pages': [r]}}}
    )
    assert ask(fix, row) == ([], []) and ask({**fix, 'start': 'a'}, {**row, 'start_sha256': ocrfix.sha('a')}) == (
        [],
        [],
    )
    assert (
        ask({**fix, 'start': 'a'}, row)
        == ask({**fix, 'start': 'a'}, {**row, 'start_sha256': ocrfix.sha('b')})
        == ask(fix, {**row, 'start_sha256': ocrfix.sha('a')})
        == ([1], [])
    )


def test_the_executors_row_says_which_text_a_correction_started_from(tmp_path):
    assert go(tmp_path, 'ocrmypdf', READ.replace('nui', 'iki'))[2]['ocr_corrections']['pages'][0][
        'start_sha256'
    ] == ocrfix.sha(READ)


def test_the_page_shows_the_finished_text_and_a_text_that_changed_meanwhile_is_not_guessed_at(tmp_path):
    from review import server

    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    (tmp_path / 'img').mkdir()
    t = serving(
        lambda port: server.serve(
            str(tmp_path / 'img'),
            '2026-12-24',
            port,
            open_browser=False,
            run_dir=R,
            lock_held=True,
            data=dict(ocr_data(R), pages=1),
        )
    )
    port = t.port
    up(port)
    ask = lambda path, *a: (lambda s, b: (s, json.loads(b)))(*call(port, path, *a))
    try:
        s, b = ask('/ocr/text/1.json')
        assert (
            s == 200
            and squeeze(b['flow']) == squeeze(READ)
            and b['flow_finished'] is True
            and b['flow_id'] == ocrfix.sha(b['flow'])
        )
        mine = {'page': 1, 'text': b['flow'].replace('nui', 'iki'), 'reviewer': 'Kim'}
        s, x = ask('/ocr-correction', {**mine, 'flow_id': ocrfix.sha('another text')})
        assert s == 409 and 'Copy your text, reload the page' in x['error'] and held(R) is None
        s, x = ask('/ocr-correction', {**mine, 'flow_id': b['flow_id']})
        (c,) = x['ocr']['corrections']
        assert s == 200 and c['from_finished'] is True and held(R)['start'] == b['flow']
        s, y = ask('/ocr/text/1.json')
        assert (
            y['fixed'] == held(R)['text'] and y['flow_id'] == b['flow_id'] and 'fixed' not in b
        )  # edited: the box has the correction's own text
        edit = {**mine, 'text': y['fixed'].replace('iki', 'loa')}
        s, x = ask('/ocr-correction', edit)
        assert s == 409 and held(R)['text'] == y['fixed']  # a page that doesn't say which text it showed
        s, x = ask('/ocr-correction', {**edit, 'flow_id': y['flow_id']})
        assert s == 200 and held(R)['start'] == b['flow']
    finally:
        call(port, '/close', {})
        t.join(5)


# ------------------------------------------------------------------ the box after an AI reading was rejected or changed
START = 'nā mea kahiko\nka ʻāina nui'


@pytest.mark.parametrize(
    'text, now, held, want',
    [
        (
            'nā mea kahiko\nka ʻāina iki',
            'na mea kahiko ka ʻāina nui',
            None,
            ('na mea kahiko\nka ʻāina nui', 'na mea kahiko\nka ʻāina iki'),
        ),  # rejected: in neither text, and the lines stay
        (
            'nā mea hou kahiko\nka ʻāina iki',
            'na mea kahikō ka ʻāina nui',
            None,
            ('na mea kahikō\nka ʻāina nui', 'na mea hou kahikō\nka ʻāina iki'),
        ),
        (
            'nū mea kahiko\nka ʻāina nui',
            'na mea kahiko ka ʻāina nui',
            None,
            (START, 'nū mea kahiko\nka ʻāina nui'),
        ),  # the person's own word stays, and the text it was typed over
        (
            'nā mea kahiko\nka ʻāina iki',
            'nā mea zuvu ka ʻāina nui',
            'nā mea zuvu\nka ʻāina nui',
            (START, 'nā mea kahiko\nka ʻāina iki'),
        ),  # the PDF holds an earlier text of this correction: zuvu was the person's
        (
            'nā mea kahiko\nka ʻāina iki',
            'nā meakahiko ka ʻāina nui',
            None,
            ('nā meakahiko\nka ʻāina nui', 'nā meakahiko\nka ʻāina iki'),
        ),  # joined
        (
            'nā mea kahiko\nka ʻāina iki',
            'nā mea kahi ko ka ʻāina nui',
            None,
            ('nā mea kahi ko\nka ʻāina nui', 'nā mea kahi ko\nka ʻāina iki'),
        ),  # split
        ('nā mea kahiko\nka ʻāina iki', 'nā mea kahiko\nka ʻāina nui', None, (START, 'nā mea kahiko\nka ʻāina iki')),
        ('nā mea kahiko\nka ʻāina iki', 'xq zuvu wb', None, (START, 'nā mea kahiko\nka ʻāina iki')),
    ],
)  # nothing certain: nothing moved
def test_a_saved_correction_follows_the_ai_words_and_keeps_the_persons(text, now, held, want):
    assert ocrfix.moved(START, text, now, held) == want


def finish(R, tmp_path, name):
    """What Finish review does with the saved correction and other choices about the AI's readings."""
    got = READ.replace('nā', 'na') if name == 'rejected' else READ
    c = held(R)
    src, out, log, v = corrected(
        tmp_path,
        text=c['text'] if c else BASE,
        attach=bool(c),
        name=name,
        wo={'page_readings': [{'page': 1, 'text': got}]},
        **({'start': c['start']} if c else {}),
    )
    unharmed(v)
    shutil.copy(out, os.path.join(R, 'b_remediated.pdf'))
    core.save(
        os.path.join(R, 'record.json'),
        {
            'document': {'output': 'b_remediated.pdf'},
            'apply': {k: log[k] for k in ('page_readings', 'ocr_corrections') if log.get(k)},
        },
    )
    return out


def test_a_rejected_reading_is_not_in_the_box_of_a_corrected_page(tmp_path):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    save(R, O.starting(R, 1).replace('nui', 'iki'))
    finish(R, tmp_path, 'rejected')
    start, text = O.opening(R, 1)
    assert 'nā' in held(R)['text']
    assert squeeze(start) == squeeze(READ.replace('nā', 'na')) and squeeze(text) == squeeze(
        READ.replace('nā', 'na').replace('nui', 'iki')
    )
    save(R, text.replace('kahiko', 'hou'))
    out = finish(R, tmp_path, 'rejected')  # and saved from there, only the person's words are the person's
    assert ' '.join(' '.join(run_texts(out).values()).split()) == squeeze(text.replace('kahiko', 'hou'))
    O.record_correction(
        R, {'page': 1, 'remove': True, 'mark': O.correction_mark(held(R)), 'reviewer': 'Kim'}, None, via='page'
    )
    assert O.opening(R, 1) == (
        start,
        None,
    )  # taken back: the text without the person's words, and without the rejected one


# ------------------------------------------------------------------ a first review: the draft PDF of the saved choices
def first_review(tmp_path, monkeypatch, serve=True):
    """A run stopped for its first review, with an AI reading of its one OCR page, and its review page."""
    from review import server

    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    layer(tmp_path, 'ocrmypdf')
    R = run_folder(tmp_path, it=intake(pages=1), pdf=False)
    src = os.path.join(R, '_intake', 'intake.pdf')
    shutil.copy(str(tmp_path / 'src.pdf'), src)
    run('audit.py', src, os.path.join(R, '_audit'))
    with open(src, 'rb') as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    core.save(os.path.join(R, 'workorder.ai.json'), {'schema': 'workorder/0.1', 'source': {'sha256': sha}, **WO})
    core.prepare(R, src)
    t = serving(lambda port: server.serve(R, '2026-12-24', port, open_browser=False))
    port = t.port
    up(port)
    ask = lambda path, *a: (lambda s, b: (s, json.loads(b)))(*call(port, path, *a))

    def build(saved_at):
        assert ask('/draft', {'reviewer': 'Kim', 'decisions': {}, 'additions': [], 'saved_at': saved_at})[0] == 202
        while (d := ask('/draft')[1])['state'] == 'building':
            time.sleep(0.1)
        assert d['state'] == 'ready' and not {'held', 'whole'} & {*d, *d['result']}, d
        return d

    return R, ask, build


def test_in_a_first_review_the_box_starts_from_the_draft_of_the_saved_choices(tmp_path, monkeypatch):
    R, ask, build = first_review(tmp_path, monkeypatch)
    text = lambda: ask('/ocr/text/1.json')[1]
    old = text()
    assert squeeze(old['flow']) == squeeze(BASE) and old['flow_finished'] is False  # no draft yet: as before
    build('2026-12-24T10:00:00Z')
    b = text()
    assert squeeze(b['flow']) == squeeze(READ) and b['flow_finished'] is True
    assert (
        ask('/keep', {'reviewer': 'Kim', 'decisions': {}, 'additions': [], 'saved_at': '2026-12-24T10:05:00Z'})[1][
            'kept'
        ]
        and text()['flow_finished'] is False
    )  # a choice saved since: not this draft's text
    mine = {'page': 1, 'text': b['flow'].replace('nui', 'iki'), 'reviewer': 'Kim', 'flow_id': b['flow_id']}
    s, x = ask('/ocr-correction', {**mine, 'flow_id': ocrfix.sha('another text')})
    assert s == 409 and held(R) is None
    s, x = ask('/ocr-correction', mine)
    assert (
        s == 200 and x['ocr']['corrections'][0]['from_finished'] is True and squeeze(held(R)['start']) == squeeze(READ)
    )  # the open box's draft fell behind: still what it started from
    build('2026-12-24T10:10:00Z')
    y = text()
    assert (
        y['fixed'] == held(R)['text'] and y['flow_id'] == b['flow_id']
    )  # a draft that holds the correction: its words are the person's, not the box's start
    s, x = ask(
        '/ocr-correction', {'page': 1, 'remove': True, 'mark': x['ocr']['corrections'][0]['mark'], 'reviewer': 'Kim'}
    )
    assert s == 200 and text()['flow'] == b['flow']
    s, x = ask('/ocr-correction', {**mine, 'text': old['flow'].replace('nui', 'iki'), 'flow_id': old['flow_id']})
    assert s == 200 and 'start' not in held(R)  # a box opened before any draft: the whole page is the person's
    assert x['ocr']['corrections'][0]['redo'] == 'draft'


def test_what_the_draft_holds_reaches_the_server_and_only_it(tmp_path, monkeypatch):
    R, ask, build = first_review(tmp_path, monkeypatch)
    build('2026-12-24T10:00:00Z')
    f = ask('/ocr/text/1.json')[1]
    ask(
        '/ocr-correction',
        {'page': 1, 'text': f['flow'].replace('nui', 'iki'), 'reviewer': 'Kim', 'flow_id': f['flow_id']},
    )
    ai, data = (core.load(os.path.join(R, n)) for n in ('workorder.ai.json', 'review_items.json'))
    d = core.draft_pdf(
        R,
        data['pdf'],
        ai,
        ai,
        str(tmp_path / 'draft.pdf'),
        items=data['items'],
        corrections=os.path.join(R, '_intake', 'intake.json'),
    )
    assert (
        d['held'] == {1: held(R)['text_sha256']}
        and d['whole'] == []
        and squeeze(' '.join(run_texts(str(tmp_path / 'draft.pdf')).values())) == squeeze(READ.replace('nui', 'iki'))
    )


def test_the_draft_of_a_finished_book_is_not_what_the_box_starts_from(tmp_path):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log)
    d = {'pdf': str(tmp_path / 'src.pdf'), 'held': {}, 'whole': []}
    assert O.opening(R, 1, d) == O.opening(R, 1)
    os.remove(os.path.join(R, 'record.json'))
    assert squeeze(O.opening(R, 1, d)[0]) == squeeze(BASE) and O.opening(R, 1, {**d, 'whole': [1]}) == (None, None)


# ------------------------------------------------------------------ what the page says about the AI's readings
CANCEL = "To keep the AI's other readings, select <b>Cancel</b>, then <b>Build a draft PDF</b>, and correct this page once the draft is ready."


def said(tmp_path, code, ocr_only=False, finished=False, fix=None, started=False, page='{page: 7}', ai="'x'"):
    with open(os.path.join(os.path.dirname(O.__file__), 'page.html'), encoding='utf-8') as f:
        t = f.read()
    a = t.index('function fixFrom(p) {')
    b = t.index("// #224: Patrick's note", a)
    stubs = (
        f'const OCR_ONLY = {json.dumps(ocr_only)}, OCR = {{finished: {json.dumps(finished)}}}, OCR_FROM = {{7: {{finished: {json.dumps(started)}}}}}, byId = {{"ocr_words:1": {{now: {ai}}}}};\n'
        f'const current = it => it.now, fixOf = n => ({json.dumps(fix)}), P = {page};\n'
    )
    return subprocess.run(
        js_file_cmd(stubs + t[a:b] + f'\n(typeof print === "function" ? print : console.log)({code});', tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout.strip()


js = pytest.mark.skipif(js_runner() is None, reason='no JavaScript engine (node or jsc) runs here')
WHOLE, WORDS = '{page: 7, ai_reading: true}', '{page: 7, words: [{id: 1, reads: "x"}]}'


@js
def test_the_box_says_what_it_starts_from(tmp_path):
    says = lambda **k: said(tmp_path, 'fixFrom(P)', **k)
    assert says(started=True, page=WORDS).startswith(
        'The box starts with the text of your draft PDF, including'
    ) and says(started=True, finished=True).startswith(
        'The box starts with the text the finished PDF has now, including'
    )
    assert (
        says(page=WHOLE) == 'The AI also read this page: your correction takes the place of its reading here. ' + CANCEL
    )
    assert (
        says(page=WORDS)
        == 'The AI also read words on this page: your correction takes the place of its readings here. ' + CANCEL
    )
    assert says() == says(page=WORDS, ai='null') == ''  # nothing read, or the reading rejected: nothing to say
    for k in ({'ocr_only': True}, {'finished': True}, {'fix': {'from_finished': False}}):
        assert says(page=WORDS, **k).endswith('its readings here.')  # no draft there, or not the time for it


@js
def test_an_older_corrections_card_says_how_to_have_the_ais_readings_back(tmp_path):
    says = lambda redo, **k: said(
        tmp_path, 'fixRedo(P, fixOf(7))', fix={'redo': redo} if redo else {}, **{'page': WORDS, **k}
    )
    assert says('now') == "Remove this correction and make it again to keep the AI's other readings."
    assert 'select <b>Build a draft PDF</b>, and make it again once the draft is ready.' in says(
        'draft'
    ) and 'select <b>Finish review</b>, and make it again when the review is next opened.' in says('finish')
    assert says('finish', ocr_only=True).endswith('make it again once a review of this book is finished.')
    assert (
        says(None) == says('now', page='{page: 7}') == says('now', ai='null') == ''
    )  # started from the AI's text, or the AI read nothing here


def test_when_a_correction_made_again_would_have_the_ais_readings(tmp_path):
    out, log = readings_only(tmp_path, 'ocrmypdf')
    R = finished_run(tmp_path, 'ocrmypdf', out, log, workorder=WO)
    rec = core.load(os.path.join(R, 'record.json'))

    def redo():
        return next(iter(O.section(R, core.load(os.path.join(R, '_intake', 'intake.json')), WO)['corrections'])).get(
            'redo'
        )

    save(R, READ.replace('nui', 'iki'))
    assert redo() is None
    save(R, BASE.replace('nui', 'iki'), start=None)
    assert redo() == 'now'
    rec['apply']['ocr_corrections'] = {'pages': [{'page': 1, 'attached': True, 'text_sha256': held(R)['text_sha256']}]}
    core.save(os.path.join(R, 'record.json'), rec)
    assert redo() == 'finish'
    rec['apply']['page_readings'][0]['checked_draft'] = True
    core.save(os.path.join(R, 'record.json'), rec)
    assert redo() is None  # an approved whole-page reading: the box starts from the OCR's text either way
    os.remove(os.path.join(R, 'record.json'))
    assert redo() == 'draft'


# ------------------------------------------------------------------ 268r F4: text down the page
@pytest.mark.parametrize(
    'text, source, want',
    [
        ('時每圖 書館館開放', '時每圖書開放', '時每圖書館館開放'),  # the space a longer word left
        (
            '時每圖 書館開 放日',
            '時每 圖書開 放日',
            '時每圖書館開 放日',
        ),  # a gap of the page stays, also beside one that goes
        ('時每\n圖 書館', '時每\n圖書', '時每\n圖書館'),
        ('時每圖 Zuvu 開放', '時每圖書開放', '時每圖 Zuvu 開放'),  # lines stay; beside a Latin word nothing is guessed
        ('바다 나무', '바다나무', '바다 나무'),
    ],
)  # Korean parts its words with spaces
def test_only_a_space_the_page_does_not_have_is_left_out(text, source, want):
    assert ocrfix.closed(text, source) == want


@pytest.mark.parametrize('vertical', [True, False], ids=['down', 'across'])
def test_the_box_has_no_stray_space_in_a_line_down_the_page(tmp_path, vertical):
    from test_ocr_hidden_font import LINE as ZH_LINE, ZH, hexes, line

    page(
        str(tmp_path / 'src.pdf'),
        line(' '.join(hexes(x) + ' Tj' for x in (ZH_LINE[:2], ZH_LINE[2:4], ZH_LINE[4:])), font='/ZH'),
        zh=ZH,
        vertical=vertical,
    )
    text = ZH_LINE.replace('圖書', '圖書館館')
    src, out, log, v = corrected(tmp_path, text=text)
    R = finished_run(tmp_path, 'zh', out, {})
    assert (' ' in O.finished_flow(out, 1)) == vertical and O.starting(
        R, 1
    ) == text  # the PDF is as it was: only the box leaves it out


@pytest.mark.parametrize('vertical', [True, False], ids=['down', 'across'])
def test_corrections_saved_from_the_box_without_that_space_are_written(tmp_path, vertical):
    """The AI's longer word leaves the space, the box is without it, and each of two corrections saved from the box is found on the page."""
    from test_ocr_hidden_font import LINE as ZH_LINE, ZH, hexes, line

    shown = ' '.join(hexes(piece) + ' Tj' for piece in (ZH_LINE[:2], ZH_LINE[2:4], ZH_LINE[4:]))
    page(str(tmp_path / 'src.pdf'), line(shown, font='/ZH'), zh=ZH, vertical=vertical)
    read = ZH_LINE.replace('圖書', '圖書館館')
    wo = {'page_readings': [{'page': 1, 'kind': 'cjk', 'text': read}]}
    _src, out, log, v = corrected(tmp_path, attach=False, wo=wo)
    assert (
        v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    )  # verify.py names the space itself, as before
    R = finished_run(tmp_path, 'zh', out, log)
    assert (' ' in O.finished_flow(out, 1)) == vertical and O.opening(R, 1) == (read, None)
    want = read
    for n, (was, now) in enumerate([('日', '時'), ('每', '時')]):
        want = want.replace(was, now)
        O.record_correction(
            R, {'page': 1, 'text': want, 'reviewer': 'Kim'}, ZH_LINE, via='page', start=O.starting(R, 1)
        )
        saved = held(R)
        assert saved['start'] == read
        _src, out, log, v = corrected(
            tmp_path, text=saved['text'], start=saved['start'], base=saved['base'], wo=wo, name=f'saved{n}'
        )
        assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
        (row,) = log['ocr_corrections']['pages']
        assert row['attached'] and 'readings_gone' not in row, row
        assert [''.join(t.split()) for t in heard(out)] == [want, want]
        shutil.copy(out, os.path.join(R, 'b_remediated.pdf'))
        core.save(
            os.path.join(R, 'record.json'),
            {'document': {'output': 'b_remediated.pdf'}, 'apply': {'ocr_corrections': log['ocr_corrections']}},
        )
        assert O.opening(R, 1) == (read, want)
