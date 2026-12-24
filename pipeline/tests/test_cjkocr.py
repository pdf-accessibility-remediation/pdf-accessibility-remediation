"""test_cjkocr.py: lib/cjkocr.py (#119): the CJK score, a page reading matched back to the OCR's lines, a line's reading
split over its OCR words, furigana lines and refusals. Strings only (no Tesseract, no network).

    python -m pytest tests/test_cjkocr.py -q
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import cjkocr as C  # noqa: E402

def test_the_score_counts_cjk_characters_only():
    s = C.score('今日は朝から風が強く (2026)', '今日は朝から強く 2026 xyz')
    assert s == {'ref': 10, 'ocr': 8, 'matched': 8, 'edits': 2}               # 風 and が dropped; Latin and digits ignored
    s = C.score('大韓民國', '大韓民国')
    assert s['matched'] == 3 and s['edits'] == 1 and s['ocr'] == 4             # 國 read as 国: one substitution, one invented

def test_lines_are_paired_in_order_and_junk_stays_unpaired():
    lines = ['今日は朝から風が強く', '山の上には', 'xyz', '祖母は縁側に座って']
    read, unused, share = C.align_page(lines, '今日は朝から風が強く\n山の上には白い雲\n祖母は縁側に座って、庭\n全く別の行')
    assert read == {0: '今日は朝から風が強く', 1: '山の上には白い雲', 3: '祖母は縁側に座って、庭'}
    assert unused == ['全く別の行'] and share == 0.75                        # 3 of 4 text lines paired: 'xyz' keeps the OCR's text
    read, _, share = C.align_page(['abc def', '今日'], 'zzz\n今日')
    assert read == {0: 'zzz', 1: '今日'} and share == 1.0                     # one unpaired line on each side before a pair: the same line

def test_a_junk_line_between_two_pairs_takes_the_reading_between_them():
    """The real case (Korean with Hanja, 2026-11-22 end-to-end run): Tesseract read a whole line as Latin noise, too
    unlike its reading to pair on its own; it sits between two paired lines, as does exactly one AI line."""
    lines = ['大韓民國의 首都 서울에는', '날 MEE 소뻐으로 &08 되며 , HART RE Re)', '譜를 硏究 하는 學者들을']
    read, unused, share = C.align_page(lines, '大韓民國의首都서울에는\n날博物館과公園으로使用되며\n譜를硏究하는學者들을')
    assert read[1] == '날博物館과公園으로使用되며' and unused == [] and share == 1.0

def test_unequal_gaps_and_unanchored_pages_stay_unpaired():
    read, unused, _ = C.align_page(['第一行', 'junk', 'more junk', '第四行'], '第一行\n第二行\n第四行')
    assert sorted(read) == [0, 3] and unused == ['第二行']                     # two OCR lines, one AI line: not guessed
    read, _, share = C.align_page(['abc', 'def'], 'xyz\nuvw')
    assert read == {} and share == 0.0                                       # nothing paired: no anchor, no filling

def test_a_line_the_ocr_read_as_junk_still_gets_its_reading():
    """Korean with Hanja: Tesseract read the Hanja as junk Hangul, but the Hangul around them still pairs the lines
    (ACCEPT 0.2: measured 99.7% read on the Hanja pages, against 92.5% at 0.5)."""
    read, _, _ = C.align_page(['+뿌보뻐의꼽체서울에는오래된줌뻐과', '날 #406과수떼으로뻐되며'],
                              '大韓民國의首都서울에는오래된宮闕과\n날博物館과公園으로使用되며')
    assert read == {0: '大韓民國의首都서울에는오래된宮闕과', 1: '날博物館과公園으로使用되며'}

def test_order_is_kept_so_a_reading_never_jumps_lines():
    read, _, _ = C.align_page(['第一行', '第二行', '第三行'], '第三行\n第一行\n第二行')
    assert list(sorted(read.items())) == [(0, '第一行'), (1, '第二行')]       # the out-of-order line is left, not swapped in

def test_a_page_that_does_not_match_goes_to_a_person():
    _, unused, share = C.align_page(['新北市 桃園市', '宜蘭縣', '新竹縣', '連江縣'], '連江縣 金門縣\n新北市\n全く違う\nまた違う')
    assert share < C.MATCH_MIN and unused                                    # a map's labels: a draft for a person

def test_a_line_reading_is_split_over_its_words():
    assert C.split_line(['大韓民國의', '首都', '서울에는'], '大韓民國의首都서울에는') == ['大韓民國의', '首都', '서울에는']
    assert C.split_line(['+뿌보뻐의꼽체', '서울에는'], '大韓民國의首都서울에는') == ['大韓民國의首都', '서울에는']
    assert C.split_line(['今日は朝から', 'が強く'], '今日は朝から風が強く') == ['今日は朝から風', 'が強く']   # 風, dropped: to the word before
    assert C.split_line(['host', '(主人:', '女主人)'], 'host（主人：女主人）') == ['host', '（主人：', '女主人）']
    assert C.split_line(['朝から'], '今朝から') == ['今朝から'] and C.split_line([], 'x') == []

def test_a_word_that_stays_as_printed_is_not_read_in_the_word_beside_it():
    """#227: as many words on both sides by chance, so split_line maps them one to one; a Latin word can't take the place of 市, which stays."""
    def read(words, line): return C.once(words, C.split_line(words, line), line)
    assert read(['花園', '市', 'GARDENCITY'], '花園市 GARDEN CITY') == ['花園', 'GARDEN', 'CITY']            # the word before gives 市 up
    assert read(['GARDEN', '市', '花園'], 'GARDEN CITY 市花園') == ['GARDEN', 'CITY', '花園']                # the word after
    assert read(['(園', ')', 'GARDENCITY'], '(園 園) GARDEN') == ['(園', '園)', 'GARDEN']                    # no word stays: nothing to give up

def test_a_word_beside_never_falls_below_what_the_ocr_has():
    words, line = ['花園市', '市', 'GARDENCITY'], '花園市 GARDEN CITY'                                       # 市 twice in the OCR: printed twice, or a slip of the AI's
    assert C.once(words, C.split_line(words, line), line) == ['花園市', 'GARDEN', 'CITY']

def test_a_mark_beside_a_word_that_stays_is_a_mark_again():
    words, line = ['花', '園', ')', 'GARDENCITY'], '花 GARDEN 園) CITY'
    assert C.split_line(words, line)[2] == '園)' and C.once(words, C.split_line(words, line), line) == ['花', 'GARDEN', ')', 'CITY']

def test_a_word_that_takes_its_reading_changes_nothing_beside_it():
    words, line = ['花園', '市', '市場'], '花園市 市 市場'                                                   # 市 takes its own reading: 花園市 stays whole
    assert C.once(words, C.split_line(words, line), line) == ['花園市', '市', '市場']

def test_a_character_printed_twice_is_not_given_up():
    """The OCR missed the first 館 and misread the number: 館02 stays, and the 館 before it is another one."""
    words, line = ['臺', '館02'], '臺館 館22'
    assert C.once(words, C.split_line(words, line), line) == ['臺館', '館22']

def test_a_word_read_twice_goes_in_a_line_that_lacks_other_characters():
    """One character too many beside one missing is one slip, and one missing alone is one too: as close as before, and nothing is read twice."""
    words, line = ['国', '术', 'LIBRARY'], '国术 GUOSHU 论'
    assert C.split_line(words, line) == ['国术', 'GUOSHU', '论'] and C.once(words, C.split_line(words, line), line)[0] == '国'
    words, line = ['国术', '救国', 'LIBRARY'], '国术救国 GUOSHU 论'                                          # nearer than before
    assert C.once(words, C.split_line(words, line), line)[0] == '国术'

def test_a_word_that_stays_takes_its_characters_from_one_side_only():
    assert C.once(['花園', '市', '市場'], ['花園市', 'GARDEN', '市市場'], '花園市 GARDEN 論 市場') == ['花園', 'GARDEN', '市市場']
    assert C.once(['City', '市', '花園'], ['Town市', 'GARDEN', '市花園'], 'Town GARDEN 市花園')[2] == '花園'          # "City" doesn't take its reading: it has nothing to give up
    assert C.once(['MEE', '市'], ['市', 'GARDEN'], '市 GARDEN') == ['MEE', 'GARDEN']                          # nothing left for a word: it stays as printed

# ------------------------------------------------------------------ #227: two columns the OCR read as one line (invented text)
def ocr_line(text, size=10):
    """An OCR line as stretches takes it: every word a space after the one before, '|' a column gap (five characters wide)."""
    out, x = [], 0
    for w in text.split(' '):
        if w == '|': x += 5 * size; continue
        out.append((w, x, x + len(w) * size, size)); x += (len(w) + 1) * size
    return out

def side_by_side(lines, reading):
    where = {}; read, _, _ = C.align_page([x.replace('| ', '') for x in lines], reading, where=where)
    return C.side_by_side([ocr_line(x) for x in lines], read, where, reading)

OPENS, LENT = 'The library opens', 'Books are lent'                              # three words each: the word after them is number 3

def test_a_line_is_cut_at_a_column_gap_only():
    assert C.stretches(ocr_line('圖書館 開放 | 山門 石橋')) == [[0, 1], [2, 3]] and C.stretches([]) == []
    assert C.stretches([('山門', 0, 20, 10), ('石橋', 34, 54, 10)]) == [[0, 1]]                              # 1.4 times the type size
    assert C.stretches([('山門', 0, 20, 10), ('石橋', 36, 56, 10)]) == [[0], [1]]                            # 1.6 times
    for unknown in ([('山門', 0, None, 10), ('石橋', 90, 99, 10)], [('山門', 0, 20, 10), ('石橋', None, None, None)], [('山門', 0, 20, 0), ('石橋', 90, 99, 0)]):
        assert C.stretches(unknown) == [[0, 1]]

def test_each_column_takes_its_own_line_of_the_reading():
    assert side_by_side([f'{OPENS} | 圖書館 開放', f'{LENT} | 書籍 借閱'], f'{OPENS}\n{LENT}\n圖書館開放\n書籍借閱') == ({0: [([3, 4], 2)], 1: [([3, 4], 3)]}, {})

def test_a_page_whose_reading_is_all_matched_has_no_parts():
    assert side_by_side([f'{OPENS} | 圖書館 開放', LENT], f'{OPENS} 圖書館開放\n{LENT}') == ({}, {})

def test_cells_beside_each_other_take_one_line_together():
    assert side_by_side([f'{OPENS} | 山門 | 石橋', LENT], f'{OPENS}\n{LENT}\n山門 石橋') == ({0: [([3, 4], 2)]}, {})

def test_a_line_of_the_reading_is_given_out_once_to_the_best():
    parts, _ = side_by_side([f'{OPENS} | 服務 櫃臺', f'{LENT} | 服務 櫃檯'], f'{OPENS}\n{LENT}\n服務櫃檯')
    assert parts == {1: [([3, 4], 2)]}

def test_a_stretch_that_is_more_like_a_placed_line_takes_no_other():
    parts, _ = side_by_side([f'{OPENS} | 服務 櫃檯', '服務 櫃檯'], f'{OPENS}\n服務櫃檯\n請至服務櫃檯')
    assert parts == {}

def test_a_stretch_stays_with_its_own_line_when_that_is_as_like():
    parts, _ = side_by_side([f'圖書館 開放 | 服務 櫃檯', LENT], f'圖書館開放 服務櫃檯\n{LENT}\n服務櫃檯')
    assert parts == {}                                                          # its share of its own line is the same four characters

def test_an_ocr_line_with_no_pair_holds_the_reading_line_it_is():
    lines = ['請至 服務 櫃檯 開放', f'{OPENS} | 服務 櫃檯', LENT]                      # the first line stands out of the reading's order: no pair, its OCR text stays
    assert side_by_side(lines, f'{OPENS}\n{LENT}\n請至服務櫃檯開放') == ({}, {})
    assert side_by_side(lines[1:], f'{OPENS}\n{LENT}\n請至服務櫃檯開放') == ({0: [([3, 4], 2)]}, {})

def test_one_character_is_no_line_of_the_reading():
    assert side_by_side([f'{OPENS} | 檯', LENT], f'{OPENS}\n{LENT}\n檯') == ({}, {})                          # a stray mark the OCR took for a character

def test_a_stretch_takes_one_line_only():
    assert side_by_side([f'{OPENS} | 服務 櫃檯', LENT], f'{OPENS}\n{LENT}\n服務櫃臺\n服務櫃檯') == ({0: [([3, 4], 3)]}, {})

def test_a_stretch_is_compared_with_its_whole_line_too():
    """As many words by chance: the stretch's share of its own line is "開放 處", but the line holds all of it, as well as the copy further down."""
    lines, reading = [ocr_line('One | 圖書館 開放')], '圖書館 開放 處\n圖書館 開放 處'
    assert C.side_by_side(lines, {0: '圖書館 開放 處'}, {0: 0}, reading)[0] == {}
    assert C.side_by_side(lines, {0: 'One'}, {0: 0}, 'One\n圖書館')[0] == {0: [([1, 2], 1)]}

LONG = '請歸還書籍至服務櫃檯'                                                       # too long to be a stretch's own line
def test_a_word_is_placed_or_stays_never_both():
    assert side_by_side([f'{OPENS} | 服務 櫃檯', LENT], f'{OPENS}\n{LENT}\n服務櫃檯\n{LONG}') == ({0: [([3, 4], 2)]}, {})

def test_an_ocr_line_that_is_unlike_the_readings_line_holds_nothing_back():
    assert side_by_side(['1716', f'{OPENS} | 櫃檯', LENT], f'{OPENS}\n{LENT}\n{LONG}') == ({}, {1: {3}})

def test_a_line_that_is_placed_keeps_no_word_elsewhere():
    """Line 1 is paired with a line whose 圖書館 falls on "Library", which can't take it. The column in line 0 takes that line: read once."""
    lines, reading = [ocr_line('Reading room | 圖書館'), ocr_line('Library N 圖書館')], 'Reading room\n圖書館 N -'
    assert C.side_by_side(lines, dict(enumerate(reading.split('\n'))), {0: 0, 1: 1}, reading) == ({0: [([2], 1)]}, {})

def test_a_word_that_keeps_half_of_its_characters_takes_its_reading():
    reading = f'{OPENS} 櫃檯\n{LENT}\n請歸還書籍至服務櫃臺'
    assert side_by_side([f'{OPENS} | 櫃臺', LENT], reading) == ({}, {})
    assert side_by_side([f'{OPENS} | 櫃檯', LENT], f'{OPENS} 櫃檯\n{LENT}\n{LONG}') == ({}, {})

def test_the_longest_row_is_found_first():
    reading = f'{OPENS}\n{LENT}\n請歸還書籍至服務櫃\n請歸還書籍至櫃檯處辦理手續'
    assert side_by_side([f'{OPENS} | 務 櫃檯處', LENT], reading) == ({}, {0: {4}})

def test_what_falls_on_a_word_that_cannot_take_it_is_written_nowhere():
    assert C._nowhere(['One', '山門', 'two'], ['櫃', '山門', '檯'], '櫃 山門 檯') == '櫃\n檯'                     # 山門 parts them: no 櫃檯 in a row
    assert C._nowhere(['市3'], ['市'], '市') == '\n'                                # stays as printed, and holds it already
    assert C._nowhere(['MEE'], ['博物館'], '博物館') == '\n'                          # noise for characters the OCR missed takes them

def test_a_word_stays_when_its_line_wrote_only_a_part_of_the_reading():
    """The line takes 書籍, but its 圖書館 falls on "Library"; the OCR's own copy at the end would go, for nothing in the reading."""
    lines, reading = [ocr_line('Library 書籍 | 圖書館')], f'圖書館 書籍 -\n{LONG}'
    assert C.side_by_side(lines, {0: '圖書館 書籍 -'}, {0: 0}, reading) == ({}, {0: {2}})

def test_a_word_stays_when_the_reading_holds_it_in_a_row_where_nothing_is_written():
    def kept(line, last): parts, kept = side_by_side([line, LENT], f'{OPENS}\n{LENT}\n{last}'); assert not parts; return kept
    assert kept(f'{OPENS} | 櫃檯', LONG) == {0: {3}}                              # beside a column gap: two characters
    assert kept(f'{OPENS} | 檯', LONG) == {} and kept(f'{OPENS} | 檯 櫃', LONG) == {}      # one character, or two that aren't in that order
    assert kept(f'{OPENS} 櫃檯', LONG) == {}                                      # no gap: four, or the whole of a short line
    assert kept(f'{OPENS} 服務 櫃檯', LONG) == {0: {3, 4}} and kept(f'{OPENS} 櫃檯', '櫃檯') == {0: {3}}
    assert kept(f'{OPENS} | 山門 櫃檯', LONG) == {0: {4}}                          # only the words the row covers

def test_a_place_in_the_reading_keeps_one_word_only():
    _, kept = side_by_side([f'{OPENS} | 櫃檯', f'{LENT} | 櫃檯'], f'{OPENS}\n{LENT}\n{LONG}')
    assert sum(map(len, kept.values())) == 1
    assert side_by_side([f'{OPENS} | 櫃檯 櫃檯', LENT], f'{OPENS}\n{LENT}\n{LONG}') == ({}, {0: {3}})

def test_a_word_goes_when_the_reading_has_it_in_a_matched_line_or_not_at_all():
    assert side_by_side([f'{OPENS} | 服務 櫃檯', '請至 服務 櫃檯'], f'{OPENS}\n請至服務櫃檯') == ({}, {})
    assert side_by_side([f'{OPENS} | 口日', LENT], f'{OPENS}\n{LENT}\n{LONG}') == ({}, {})

def test_words_stay_together_only_side_by_side_in_one_column():
    """A row of the reading across two columns, or across a word that keeps its own reading, is chance."""
    assert side_by_side([f'{OPENS} | 務 | 櫃', LENT], f'{OPENS}\n{LENT}\n{LONG}') == ({}, {})
    assert side_by_side([f'{OPENS} | 務 山門 櫃', LENT], f'{OPENS} 山門\n{LENT}\n{LONG}') == ({}, {})
    assert side_by_side([f'{OPENS} | 務 - 櫃', LENT], f'{OPENS}\n{LENT}\n{LONG}') == ({}, {0: {3, 5}})     # a mark between them doesn't part them

def test_a_word_stays_when_its_own_line_puts_its_characters_on_a_latin_word():
    """The reading's CJK falls on an English word, which can't take it (keeps_print): the OCR's own copy is the only one."""
    parts, kept = side_by_side(['1716 one | 圖書 館 | Reading', 'Tosho library N Reading'], 'Reading\nTosho 圖書館 N Reading')
    assert parts == {} and kept == {0: {2, 3}}

# page_words: what apply.py writes, without a PDF
def page_words(lines, reading):
    where = {}; read, _, _ = C.align_page([x.replace('| ', '') for x in lines], reading, where=where)
    pieces, parts, kept = C.page_words([ocr_line(x) for x in lines], read, where, reading)
    return sorted(pieces, key=lambda piece: piece[0]), parts, kept               # align_page's order is its own

def test_a_lines_own_words_come_first_then_its_parts():
    pieces, parts, kept = page_words([f'{OPENS} | 圖書館 開放', LENT], f'{OPENS}\n{LENT}\n圖書館開放')
    assert pieces == [(0, [0, 1, 2], 0, ['The', 'library', 'opens']), (0, [3, 4], 2, ['圖書館', '開放']), (1, [0, 1, 2], 1, ['Books', 'are', 'lent'])]
    assert parts == {0: [([3, 4], 2)]} and kept == {}

def test_a_line_whose_words_are_all_in_parts_is_still_named():
    """apply.py counts what the reading's line lacks from it."""
    pieces, parts, _ = page_words(['山門 石橋 | 圖書館 開放', LENT], f'山水石像\n{LENT}\n山門石橋\n圖書館開放')
    assert [p[:3] for p in pieces if p[0] == 0] == [(0, [], 0), (0, [0, 1], 2), (0, [2, 3], 3)]

def test_a_word_that_stays_keeps_its_text():
    pieces, _, kept = page_words([f'{OPENS} | 櫃檯', LENT], f'{OPENS}\n{LENT}\n{LONG}')
    assert kept == {0: {3}} and pieces[0] == (0, [0, 1, 2, 3], 0, ['The', 'library', 'opens', '櫃檯'])

def test_a_stray_character_goes_from_a_part_only():
    assert C.without_strays(['口', '圖書館'], ['①', '圖書館'], '① 圖書館') == ['', '圖書館']
    assert C.without_strays(['口', '圖書館'], ['①', '圖書館'], '① 圖書館口') == ['①', '圖書館']                    # the line holds it: left to keeps_print
    assert C.without_strays(['3', '圖書館'], ['①', '圖書館'], '① 圖書館') == ['①', '圖書館']                       # no CJK: not this rule's
    assert C.without_strays(['日', '圖書館'], ['目', '圖書館'], '目 圖書館') == ['目', '圖書館']                       # a misread character is put right
    pieces, _, _ = page_words([f'{OPENS} | 口 圖書館 開放', LENT], f'{OPENS}\n{LENT}\n① 圖書館 開放')
    assert pieces[1] == (0, [3, 4, 5], 2, ['', '圖書館', '開放'])
    pieces, _, _ = page_words(['口 圖書館 開放', LENT], f'① 圖書館 開放\n{LENT}')
    assert pieces[0][3][0] == '①'                                                # a line of its own: as before

def test_a_word_read_twice_goes_from_a_part_too():
    pieces, _, _ = page_words([f'{OPENS} | 花園 市 GARDENCITY', LENT], f'{OPENS}\n{LENT}\n花園市 GARDEN CITY')
    assert pieces[1][3][0] == '花園'

def test_furigana_lines_are_short_and_kana():
    assert C.is_ruby('きょう かぜ', 30, 85) and C.is_ruby('ぅあきかぜつよ 。くも', 51, 85)
    assert not C.is_ruby('今日は朝から', 80, 85) and not C.is_ruby('きょう', 80, 85) and not C.is_ruby('漢字', 30, 85)

def test_a_refusal_is_never_a_reading():
    ocr = '한미동맹은 지역안보와 국제협력에 기여' * 5
    assert C.refused("I can't transcribe this page. It is a long run of published text, and reproducing it would mean copying copyrighted material.", ocr)
    assert C.refused('', ocr) and C.refused('   ', ocr)
    assert not C.refused('한미동맹은 지역안보와 국제협력에 기여', ocr)
    assert not C.refused('The Copyright Act of 1976 著作権法', '著作権法')        # the word copyright on the page itself
    assert not C.refused('This is the copyright page.', ocr)                     # review 10 F9: bare "copyright" is not a refusal
    assert C.refused('This page contains copyrighted material.', ocr)

def test_split_line_says_where_the_reading_has_a_space():
    assert C.split_line(['날', '博物', '館과'], '날 博物館과', spaces=True) == [('날', True), ('博物', False), ('館과', False)]
    assert C.split_line(['a', 'b'], 'x y', spaces=True) == [('x', True), ('y', False)]                    # one to one
