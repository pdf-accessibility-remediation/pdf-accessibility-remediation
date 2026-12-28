"""test_export_cjk_sheet.py: the sheets for a reader of Chinese, Japanese or Korean (tools/export_cjk_sheet.py).

Which forms go on which sheet, the sample, the places shown and their marked words, that no AI answer reaches the reader before a
choice, and the checks that stop a wrong export. The books are made up here. No browser: the page's script is only parsed.
"""
import csv
import hashlib
import json
import re
import shutil
import subprocess

import langpdf
import pikepdf
import pytest

from lib import langcands, langreq, plpages
from tools import export_cjk_sheet as X

NO_READING = 'A word of the example text'
WITH_READING = 'The reading is printed beside it'


def make_run(folder, name, texts, answers, **form_fields):
    """A finished run of a one-page book: its PDF beside it, the audit's digest and the AI's answers {form: (language, explanation)}."""
    run = folder / 'runs' / name
    audit = run / 'reviews' / '_audit'
    audit.mkdir(parents=True)
    originals = folder / 'originals'
    originals.mkdir(exist_ok=True)
    source = str(originals / f'{name}.pdf')
    langpdf.build(source, [{'font': 'F2', 'text': text} for text in texts])
    with pikepdf.open(source) as pdf:
        found = langcands.book(plpages.Pages(source), doc_lang='en', pdf=pdf)
    forms, parts = [], []
    for form in langreq.forms(found['places'], group=True):
        if form['form'] not in answers:
            continue
        language, explanation = answers[form['form']]
        for place in form['places']:
            parts.append([place['page'], place['mcid'], place['first'], place['last'], len(forms)])
        forms.append({'key': f'cjk|{form["form"]}', 'form': form['form'], 'group': 'cjk', 'class': form['class'], 'lang': language, 'confidence': 'high',
                      'why': 'language', 'evidence': explanation, 'tag': True, 'places': len(form['places']), **form_fields.get(form['form'], {})})
    assert len(forms) == len(answers)
    with open(source, 'rb') as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    (audit / 'digest.json').write_text(json.dumps({'source': {'file': f'{name}.pdf', 'sha256': digest, 'pages': 1}, 'page_map': ['1|iv']}), encoding='utf-8')
    order = {'document': {'title': f'The {name} <Book>'}, 'language_parts': {'version': 2, 'forms': forms, 'parts': parts}}
    (run / 'reviews' / 'workorder.ai.json').write_text(json.dumps(order), encoding='utf-8')
    (run / 'record.json').write_text(json.dumps({'document': {'file': f'{name}.pdf', 'sha256': digest}}), encoding='utf-8')
    return run


@pytest.fixture
def books(tmp_path):
    """Two books: 'one' has two forms for the first sheet, 'two' has one; each has others."""
    make_run(tmp_path, 'one', ['First words. The place 地獄 is <named> here. Then 極楽 follows.', 'Again 地獄 in a note, and 中文 too.'],
             {'地獄': ('ja', NO_READING), '極楽': ('ja', NO_READING), '中文': ('ja', WITH_READING)})
    make_run(tmp_path, 'two', ['The title 中文地獄 stands alone.', 'A word 文中 is read so.'], {'中文地獄': ('zh', NO_READING), '文中': ('zh', WITH_READING)})
    return tmp_path


def export(books, out='out', **options):
    runs = X.find_runs([str(books / 'runs')])
    return X.export(str(books / out), runs, str(books / 'originals'), **options)


def manifest(books, out='out'):
    return json.loads((books / out / X.MANIFEST).read_text(encoding='utf-8'))


def rows(books, name, out='out'):
    with open(books / out / name, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def test_the_forms_without_a_reading_go_on_the_first_sheet_and_the_book_with_most_comes_first(books):
    done = export(books)
    assert done['could_group'] == 5
    assert done['cohort'] == {'forms': 3, 'by_book': {'one': 2, 'two': 1}, 'places_shown': 4}
    assert done['rest']['forms'] == 2
    assert [row['Word Form'] for row in rows(books, 'cjk_reader_sheet.csv')] == ['地獄', '極楽', '中文地獄']
    assert {row['Word Form'] for row in rows(books, 'cjk_rest_sample.csv')} == {'中文', '文中'}


def test_every_word_is_marked_in_its_sentence_and_book_text_is_escaped(books):
    export(books)
    page = (books / 'out' / 'cjk_reader_sheet.html').read_text(encoding='utf-8')
    assert re.findall('<mark lang="und">(.*?)</mark>', page) == ['地獄', '地獄', '極楽', '中文地獄']
    assert 'is &lt;named&gt; here.' in page and '<named>' not in page
    assert 'The one &lt;Book&gt; (2 words)' in page
    row = rows(books, 'cjk_reader_sheet.csv')[0]
    assert row['Place 1'] == 'PDF 1 (printed iv)'
    assert 'The place ⟦地獄⟧ is <named> here.' in row['Sentence 1 (word in ⟦ ⟧)']


def test_the_page_asks_for_nothing_from_elsewhere_and_chooses_nothing_beforehand(books):
    export(books)
    for name in ('cjk_reader_sheet.html', 'cjk_rest_sample.html'):
        page = (books / 'out' / name).read_text(encoding='utf-8')
        assert not re.search(r'https?://|\ssrc=|<link|@import|url\(', page)
        assert "default-src 'none'" in page
        assert not re.search(r'<input type="radio"[^>]*\schecked', page)
        for value, label in X.CHOICES:
            assert f'value="{value}"' in page and label in page


def test_the_ai_answers_stay_apart_from_what_the_reader_sees_first(books):
    export(books)
    page = (books / 'out' / 'cjk_reader_sheet.html').read_text(encoding='utf-8')
    cards, data = page.split('<script type="application/json" id="sheet-data">')
    seen, answers = data.split('<script type="application/json" id="ai-answers">')
    assert NO_READING not in cards + seen and NO_READING in answers
    assert set(re.findall(r'\slang="(.*?)"', cards)) == {'en', 'und'}          # a language of its own would show in the characters' shapes
    assert cards.count('class="reveal" disabled') == 3
    table = (books / 'out' / 'cjk_reader_sheet.csv').read_text(encoding='utf-8-sig')
    assert NO_READING not in table and ',ja,' not in table
    told = manifest(books)
    assert NO_READING not in json.dumps(told['sheets'])
    assert {answer['language'] for answer in told['ai_answers'].values()} == {'ja', 'zh'}


def test_the_second_sheet_asks_about_the_printed_evidence(books):
    export(books)
    assert 'support this explanation?' in (books / 'out' / 'cjk_rest_sample.html').read_text(encoding='utf-8')
    assert 'support this explanation?' not in (books / 'out' / 'cjk_reader_sheet.html').read_text(encoding='utf-8')


def test_the_same_runs_give_the_same_files(books):
    export(books, 'a')
    export(books, 'b', jobs=2)
    for name in ('cjk_reader_sheet.html', 'cjk_reader_sheet.csv', 'cjk_rest_sample.html', 'cjk_rest_sample.csv'):
        assert (books / 'a' / name).read_bytes() == (books / 'b' / name).read_bytes()
    first, second = manifest(books, 'a'), manifest(books, 'b')
    assert first.pop('created') and second.pop('created')
    assert first == second and first['schema'] == 'cjk_reader_sheet/1'


def test_the_manifest_names_the_run_the_pdf_and_every_place(books):
    export(books)
    told = manifest(books)
    book = next(book for book in told['books'] if book['book'] == 'one')
    assert book['read_pdf_sha256'] == X.sha256_file(str(books / 'originals' / 'one.pdf'))
    assert book['record_sha256'] == X.sha256_file(str(books / 'runs' / 'one' / 'record.json'))
    form = told['sheets']['cohort']['forms'][0]
    assert form['form_key'] == 'cjk|地獄' and len(form['occurrences']) == 2
    assert all(len(place['context_sha256']) == 64 for place in form['occurrences'])
    ids = [place['id'] for sheet in told['sheets'].values() for form in sheet['forms'] for place in form['occurrences']]
    assert len(ids) == len(set(ids))


def test_forms_that_a_group_could_not_take_are_left_out(tmp_path):
    texts = ['Here 地獄 and 極楽 and 中文 and 文中 and 地 stand.']
    answers = {'地獄': ('ja', NO_READING), '極楽': ('ja', NO_READING), '中文': ('zh', NO_READING), '文中': ('ja', NO_READING), '地': ('ja', NO_READING)}
    make_run(tmp_path, 'one', texts, answers, 極楽={'confidence': 'medium'}, 文中={'why': 'varies'})
    export(tmp_path)
    assert [row['Word Form'] for row in rows(tmp_path, 'cjk_reader_sheet.csv')] == ['地獄']


@pytest.mark.parametrize('intake', [
    {'ocr': {'pages_with_ocr_text': [1]}},
    {'ocr': None, 'ocr_layer_test': {'layer_pages': [1]}},
    {'triage': {'pages': {'ocr-layer': [1], 'text': [2]}}},
])
def test_a_page_read_by_ocr_is_named_whoever_read_it(books, intake):
    path = books / 'runs' / 'one' / 'record.json'
    path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), 'intake': intake}), encoding='utf-8')
    export(books)
    page = (books / 'out' / 'cjk_reader_sheet.html').read_text(encoding='utf-8')
    assert page.count('Text read by OCR: characters may be wrong') == 3 and 'Some pages were read by OCR.' in page
    assert [row['Read by OCR'] for row in rows(books, 'cjk_reader_sheet.csv')] == ['yes', 'yes', 'no']


def test_the_first_folder_of_runs_that_has_a_book_is_used(tmp_path):
    for folder, name in (('new', 'one'), ('old', 'one'), ('old', 'two')):
        (tmp_path / folder / name).mkdir(parents=True)
        (tmp_path / folder / name / 'record.json').write_text('{}')
    (tmp_path / 'old' / 'no run').mkdir()
    folders = [str(tmp_path / 'new'), str(tmp_path / 'old')]
    assert X.find_runs(folders) == {'one': str(tmp_path / 'new' / 'one'), 'two': str(tmp_path / 'old' / 'two')}
    assert list(X.find_runs(folders, ['two'])) == ['two']
    with pytest.raises(X.ExportError, match='three'):
        X.find_runs(folders, ['three'])


def test_another_pdf_or_a_lost_place_stops_the_export(books):
    order_path = books / 'runs' / 'two' / 'reviews' / 'workorder.ai.json'
    order = json.loads(order_path.read_text(encoding='utf-8'))
    order['language_parts']['parts'][0][2] += 1
    order_path.write_text(json.dumps(order), encoding='utf-8')
    with pytest.raises(X.ExportError, match='1 places were not found'):
        export(books)
    shutil.copy(books / 'originals' / 'one.pdf', books / 'originals' / 'two.pdf')
    with pytest.raises(X.ExportError, match='not the PDF the run read'):
        export(books)
    assert not (books / 'out').exists()


def test_a_form_drawn_in_pieces_is_marked_whole():
    words = ['Before', '(極', '楽)', 'after']
    assert X.sentence_around(words, 1, 2, '極楽') == ('Before (', '極 楽', ') after')
    assert X.sentence_around(words, 1, 1, '極楽') == X.sentence_around(words, 2, 2, '極楽') == ('Before (', '極 楽', ') after')
    assert X.sentence_around(words, 0, 0, '中文') is None


def test_a_long_run_of_characters_keeps_the_part_beside_the_word():
    run = '地' * 50 + '獄'
    before, target, after = X.sentence_around([run, '極楽', run], 1, 1, '極楽')
    assert (before, target, after) == ('…' + run[-40:] + ' ', '極楽', ' ' + run[:40] + '…')


def place(page, n=0):
    return {'id': f'{page}-{n}', 'page': page, 'cite': X.cite(page, None)}


def test_the_places_shown_are_spread_over_the_pages():
    pages = [place(page) for page in (3, 8, 9, 40, 77)]
    assert [p['page'] for p in X.choose_places(pages, 3)] == [3, 9, 77]
    same_page = [place(3), place(3, 1), place(3, 2), place(9)]
    assert [p['id'] for p in X.choose_places(same_page, 3)] == ['3-0', '3-1', '9-0']
    assert [p['page'] for p in X.choose_places(pages, 1)] == [3]


def test_the_sample_follows_the_books_sizes_and_the_seed():
    assert X.shares({'a': 445, 'b': 505, 'c': 144, 'd': 590, 'e': 79}, 100) == {'a': 25, 'b': 29, 'c': 8, 'd': 33, 'e': 5}
    assert X.shares({'a': 2, 'b': 1}, 100) == {'a': 2, 'b': 1}
    assert X.shares({'a': 0}, 5) == {'a': 0}
    books = [{'book': name, 'forms': [{'id': f'{name}{n}', 'cohort': 'rest' if n else 'cohort'} for n in range(60)]} for name in 'ab']
    one, again, other = (X.sample_rest(books, 20, seed) for seed in (42, 42, 7))
    assert one == again and one != other
    assert len(one) == 20 and all(form['cohort'] == 'rest' for form in one)


def test_the_counts_and_forms_of_an_earlier_list_are_checked(books):
    counts, forms = books / 'counts.json', books / 'forms.csv'
    counts.write_text(json.dumps({'forms': 3, 'by_book': {'one': 2, 'two': 1}, 'b1_would_group': {'one': 3, 'two': 2},
                                  'ai_language': {'ja': 2, 'zh': 1}, 'one_place': 2}))
    forms.write_text('Book,Word Form\none,地獄\none,極楽\ntwo,中文地獄\n', encoding='utf-8-sig')
    export(books, counts=str(counts), forms_csv=str(forms))
    forms.write_text('Book,Word Form\none,極楽\none,地獄\ntwo,中文地獄\n', encoding='utf-8-sig')
    with pytest.raises(X.ExportError, match='in: one$'):
        export(books, forms_csv=str(forms))
    counts.write_text(json.dumps({'forms': 3, 'one_place': 9}))
    with pytest.raises(X.ExportError, match='one_place$'):
        export(books, counts=str(counts))


def test_a_folder_that_git_would_track_is_refused(tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    (tmp_path / '.gitignore').write_text('runs/\n')
    X.refuse_tracked(str(tmp_path / 'runs' / 'sheet'))
    with pytest.raises(X.ExportError, match='git would track'):
        X.refuse_tracked(str(tmp_path / 'sheet'))


def test_a_cell_never_starts_a_formula_and_text_never_ends_the_script():
    assert X.csv_cell('=SUM(A1)') == "'=SUM(A1)" and X.csv_cell('地獄') == '地獄'
    held = X.in_script({'a': '</script><!-- & \u2028'})
    assert '<' not in held and '\u2028' not in held and json.loads(held) == {'a': '</script><!-- & \u2028'}


def test_the_command_line_says_why_it_stopped(books, capsys):
    argv = ['--out', str(books / 'out'), '--runs', str(books / 'runs'), '--jobs', '1']
    assert X.main(argv) == 1
    assert 'name its folder with --originals' in capsys.readouterr().err
    assert X.main(argv + ['--originals', str(books / 'originals'), '--sample-rest', '0']) == 0
    assert json.loads(capsys.readouterr().out)['cohort']['forms'] == 3
    assert not (books / 'out' / 'cjk_rest_sample.html').exists()


@pytest.mark.skipif(not shutil.which('node'), reason='node is not installed')
def test_the_pages_script_parses(tmp_path):
    script = tmp_path / 'page.js'
    script.write_text(X.SCRIPT, encoding='utf-8')
    subprocess.run(['node', '--check', str(script)], check=True)
