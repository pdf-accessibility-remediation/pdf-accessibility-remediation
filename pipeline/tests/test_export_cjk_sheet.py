"""test_export_cjk_sheet.py: the sheets for a reader of Chinese, Japanese or Korean (tools/export_cjk_sheet.py).

Which forms go on which sheet, the sample, the places shown and their marked words, that no AI answer reaches the reader before a
choice, and the checks that stop a wrong export. The books are made up here. No browser: the page's script runs in node.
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
        forms.append(
            {
                'key': f'cjk|{form["form"]}',
                'form': form['form'],
                'group': 'cjk',
                'class': form['class'],
                'lang': language,
                'confidence': 'high',
                'why': 'language',
                'evidence': explanation,
                'tag': True,
                'places': len(form['places']),
                **form_fields.get(form['form'], {}),
            }
        )
    assert len(forms) == len(answers)
    with open(source, 'rb') as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    (audit / 'digest.json').write_text(
        json.dumps({'source': {'file': f'{name}.pdf', 'sha256': digest, 'pages': 1}, 'page_map': ['1|iv']}),
        encoding='utf-8',
    )
    order = {
        'document': {'title': f'The {name} <Book>'},
        'language_parts': {'version': 2, 'forms': forms, 'parts': parts},
    }
    (run / 'reviews' / 'workorder.ai.json').write_text(json.dumps(order), encoding='utf-8')
    (run / 'record.json').write_text(
        json.dumps({'document': {'file': f'{name}.pdf', 'sha256': digest}}), encoding='utf-8'
    )
    return run


@pytest.fixture
def books(tmp_path):
    """Two books: 'one' has two forms for the first sheet, 'two' has one; each has others."""
    make_run(
        tmp_path,
        'one',
        ['First words. The place 地獄 is <named> here. Then 極楽 follows.', 'Again 地獄 in a note, and 中文 too.'],
        {'地獄': ('ja', NO_READING), '極楽': ('ja', NO_READING), '中文': ('ja', WITH_READING)},
    )
    make_run(
        tmp_path,
        'two',
        ['The title 中文地獄 stands alone.', 'A word 文中 is read so.'],
        {'中文地獄': ('zh', NO_READING), '文中': ('zh', WITH_READING)},
    )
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
    assert done['cohort'] == {'forms': 3, 'by_book': {'one': 2, 'two': 1}, 'places_shown': 4, 'places_not_shown': 0}
    assert done['rest']['forms'] == 2
    assert [row['Word Form'] for row in rows(books, 'cjk_reader_sheet.csv')] == [
        '地獄',
        '地獄',
        '極楽',
        '中文地獄',
    ]  # a row for each place
    assert {row['Word Form'] for row in rows(books, 'cjk_rest_sample.csv')} == {'中文', '文中'}


def test_every_word_is_marked_in_its_sentence_and_book_text_is_escaped(books):
    export(books)
    page = (books / 'out' / 'cjk_reader_sheet.html').read_text(encoding='utf-8')
    assert re.findall('<mark lang="und">(.*?)</mark>', page) == ['地獄', '地獄', '極楽', '中文地獄']
    assert 'is &lt;named&gt; here.' in page and '<named>' not in page
    assert 'The one &lt;Book&gt; (2 words)' in page
    row = rows(books, 'cjk_reader_sheet.csv')[0]
    assert row['Place'] == 'PDF 1 (printed iv)'
    assert 'The place ⟦地獄⟧ is <named> here.' in row['Sentence (word in ⟦ ⟧)']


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
    for name in ('cjk_reader_sheet', 'cjk_rest_sample'):
        page = (books / 'out' / f'{name}.html').read_text(encoding='utf-8')
        assert (
            NO_READING not in page
            and WITH_READING not in page
            and 'ai-answers' not in page
            and '"explanation":' not in page
        )
        assert set(re.findall(r'\slang="(.*?)"', page)) == {
            'en',
            'und',
        }  # a language of its own would show in the characters' shapes
        assert page.count('class="reveal" disabled') == page.count('<article')
        table = (books / 'out' / f'{name}.csv').read_text(encoding='utf-8-sig')
        assert NO_READING not in table and WITH_READING not in table and ',ja,' not in table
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
    assert first == second and first['schema'] == 'cjk_reader_sheet/2'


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
    answers = {
        '地獄': ('ja', NO_READING),
        '極楽': ('ja', NO_READING),
        '中文': ('zh', NO_READING),
        '文中': ('ja', NO_READING),
        '地': ('ja', NO_READING),
    }
    make_run(tmp_path, 'one', texts, answers, 極楽={'confidence': 'medium'}, 文中={'why': 'varies'})
    export(tmp_path)
    assert [row['Word Form'] for row in rows(tmp_path, 'cjk_reader_sheet.csv')] == ['地獄']


@pytest.mark.parametrize(
    'intake',
    [
        {'ocr': {'pages_with_ocr_text': [1]}},
        {'ocr': None, 'ocr_layer_test': {'layer_pages': [1]}},
        {'triage': {'pages': {'ocr-layer': [1], 'text': [2]}}},
    ],
)
def test_a_page_read_by_ocr_is_named_whoever_read_it(books, intake):
    path = books / 'runs' / 'one' / 'record.json'
    path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), 'intake': intake}), encoding='utf-8')
    export(books)
    page = (books / 'out' / 'cjk_reader_sheet.html').read_text(encoding='utf-8')
    assert page.count('Text read by OCR: characters may be wrong') == 3 and 'Some pages were read by OCR.' in page
    assert [row['Read by OCR'] for row in rows(books, 'cjk_reader_sheet.csv')] == ['yes', 'yes', 'yes', 'no']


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
    assert (
        X.sentence_around(words, 1, 1, '極楽')
        == X.sentence_around(words, 2, 2, '極楽')
        == ('Before (', '極 楽', ') after')
    )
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
    assert X.choose_places(pages, 0) == pages  # 0: all of them


def test_the_sample_follows_the_books_sizes_and_the_seed():
    assert X.shares({'a': 445, 'b': 505, 'c': 144, 'd': 590, 'e': 79}, 100) == {
        'a': 25,
        'b': 29,
        'c': 8,
        'd': 33,
        'e': 5,
    }
    assert X.shares({'a': 2, 'b': 1}, 100) == {'a': 2, 'b': 1}
    assert X.shares({'a': 0}, 5) == {'a': 0}
    books = [
        {'book': name, 'forms': [{'id': f'{name}{n}', 'cohort': 'rest' if n else 'cohort'} for n in range(60)]}
        for name in 'ab'
    ]
    one, again, other = (X.sample_rest(books, 20, seed) for seed in (42, 42, 7))
    assert one == again and one != other
    assert len(one) == 20 and all(form['cohort'] == 'rest' for form in one)


def test_the_counts_and_forms_of_an_earlier_list_are_checked(books):
    counts, forms = books / 'counts.json', books / 'forms.csv'
    counts.write_text(
        json.dumps(
            {
                'forms': 3,
                'by_book': {'one': 2, 'two': 1},
                'b1_would_group': {'one': 3, 'two': 2},
                'ai_language': {'ja': 2, 'zh': 1},
                'one_place': 2,
            }
        )
    )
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


# ---------------------------------------------------------------- the page's script, in node with stand-ins for the page

STAND_INS = """
const element = id => ({id, dataset: {}, value: '', textContent: '', hidden: false, handlers: {}, kids: {},
  classList: {add() {}, remove() {}, toggle() {}}, setAttribute() {}, focus() {}, scrollIntoView() {},
  addEventListener(name, work) { this.handlers[name] = work; }, querySelectorAll() { return []; },
  querySelector(name) { return this.kids[name] || (this.kids[name] = element(name)); }});
const given = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const parts = {'sheet-data': {textContent: JSON.stringify(given.sheet)}}, pageCards = given.sheet.forms.map(f => element(f.id));
globalThis.document = {getElementById: id => parts[id] || (parts[id] = element(id)), querySelectorAll: () => pageCards, addEventListener() {}};
const kept = given.kept || {};
globalThis.localStorage = {getItem: key => key in kept ? kept[key] : null, setItem: (key, value) => { kept[key] = value; }};
let hour = 0;
const RealDate = Date;
globalThis.Date = class extends RealDate { constructor() { super(RealDate.UTC(2026, 0, 1, ++hour)); } static parse(text) { return RealDate.parse(text); } };
const fails = work => { try { work(); return ''; } catch (e) { return e.message; } };
"""


def in_node(books, steps, name='cjk_reader_sheet.html', kept=None, **more):
    """What `steps` returns, run after the script of an exported page."""
    if not shutil.which('node'):
        pytest.skip('node is not installed')
    page = (books / 'out' / name).read_text(encoding='utf-8')
    sheet = json.loads(re.search('id="sheet-data">(.*?)</script>', page, re.S)[1])
    (books / 'given.json').write_text(
        json.dumps({'sheet': sheet, 'manifest': manifest(books), 'kept': kept or {}, **more}), encoding='utf-8'
    )
    script = books / 'page.js'
    script.write_text(
        X.SCRIPT.replace("'use strict';", "'use strict';" + STAND_INS, 1)
        + 'const answered = (() => {'
        + steps
        + '})();\nprocess.stdout.write(JSON.stringify(answered));',
        encoding='utf-8',
    )
    done = subprocess.run(
        ['node', str(script), str(books / 'given.json')], capture_output=True, text=True, encoding='utf-8'
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# The first word has two places, the others one each.
ANSWER_ALL = """
state.reader.name = 'Kim';
const [one, two] = forms[0].places.map(p => p.id), button = () => cards[0].kids['.reveal'].disabled;
"""


def test_an_ai_answer_opens_only_after_a_complete_answer_for_every_place(books):
    export(books)
    seen = in_node(
        books,
        ANSWER_ALL
        + """
      const steps = [], look = name => steps.push([name, button(), !!(state.answers[forms[0].id] || {}).revealed_at, cards[0].kids['.said'].textContent]);
      takeSuggestions(given.manifest); look('nothing answered');
      choose(cards[0], one, 'ja'); reveal(cards[0]); look('one place left');
      choose(cards[0], two, 'other'); reveal(cards[0]); look('no language written');
      state.answers[forms[0].id].places[two].detail = 'Vietnamese'; suggestions = null; draw(cards[0]); reveal(cards[0]); look('no file');
      takeSuggestions(given.manifest); look('ready'); reveal(cards[0]); look('open');
      return steps;""",
    )
    assert [row[:3] for row in seen] == [
        ['nothing answered', True, False],
        ['one place left', True, False],
        ['no language written', True, False],
        ['no file', True, False],
        ['ready', False, False],
        ['open', True, True],
    ]
    assert [row[3] for row in seen] == [''] * 5 + [f'Japanese (ja). {NO_READING}']


def test_the_first_complete_answer_stays_and_later_changes_are_signed(books):
    export(books)
    data = in_node(
        books,
        ANSWER_ALL
        + """
      choose(cards[0], one, 'ja'); choose(cards[0], two, 'zh'); choose(cards[0], two, 'ja');
      choose(cards[1], forms[1].places[0].id, 'unsure');
      takeSuggestions(given.manifest); reveal(cards[0]);
      state.reader.name = 'Lee';
      choose(cards[0], two, 'both'); state.answers[forms[0].id].places[two].detail = 'zh and ja';
      choose(cards[1], forms[1].places[0].id, 'ja'); choose(cards[2], forms[2].places[0].id, 'zh');
      return result();""",
    )
    first, second, third = data['verdicts']
    assert first['final_choice'] == 'varies' and first['resolved'] and data['answered'] == 3
    assert [p['choice'] for p in first['places']] == ['ja', 'both'] and first['places'][1]['detail'] == 'zh and ja'
    assert {p['choice'] for p in first['first_submission']['places'].values()} == {'ja'}
    assert first['first_submission']['reader'] == 'Kim' and first['first_submission']['blind'] is True
    assert [(h['choice'], h['reader']) for h in first['history']] == [
        ('ja', 'Kim'),
        ('zh', 'Kim'),
        ('ja', 'Kim'),
        ('both', 'Lee'),
    ]
    # answered before any AI answer was opened: the first answer counts as independent, though the reader changed it later
    assert second['first_submission']['blind'] is True and second['final_choice'] == 'ja'
    assert [p['choice'] for p in second['first_submission']['places'].values()] == ['unsure']
    assert third['first_submission']['blind'] is False and data['ai_opened_at'] == first['revealed_at']


def test_an_ai_answer_opened_on_the_other_sheet_counts(books):
    export(books)
    key = 'cjk-reader-opened:' + manifest(books)['export_id']
    data = in_node(
        books,
        """
      state.reader.name = 'Kim';
      for (const f of forms) for (const p of f.places) choose(cards[forms.indexOf(f)], p.id, 'ja');
      return result();""",
        name='cjk_rest_sample.html',
        kept={key: '2026-01-01T01:30:00.000Z'},
    )
    assert [v['first_submission']['blind'] for v in data['verdicts']] == [True, False]


def test_nothing_is_answered_without_a_name(books):
    export(books)
    assert in_node(
        books, 'choose(cards[0], forms[0].places[0].id, "ja"); return [state.answers, byName("message").textContent];'
    ) == [{}, 'Enter your name first.']


def test_a_saved_file_comes_back_whole_and_a_changed_one_is_refused(books):
    export(books)
    back, *refused = in_node(
        books,
        ANSWER_ALL
        + """
      choose(cards[0], one, 'ja'); choose(cards[0], two, 'zh'); choose(cards[1], forms[1].places[0].id, 'ja');
      takeSuggestions(given.manifest); reveal(cards[0]); choose(cards[0], one, 'zh');
      const data = result(), copy = () => JSON.parse(JSON.stringify(data)), out = [];
      const next = loaded(copy());
      out.push(JSON.stringify(next.answers) === JSON.stringify(state.answers) && next.opened_at === state.opened_at);
      const wrong = [
        d => { d.verdicts[0].places[0].choice = 'ko'; },
        d => { d.verdicts[0].places[0].choice = 'none'; },
        d => { d.verdicts[0].places[0].context_sha256 = 'x'; },
        d => { d.verdicts[0].places.pop(); },
        d => { d.verdicts[0].history = []; },
        d => { d.verdicts[0].history[0].reader = ''; },
        d => { d.verdicts[0].history[0].place = forms[1].places[0].id; },
        d => { d.verdicts[0].first_submission.places[one].choice = 'ko'; },
        d => { delete d.verdicts[0].first_submission.places[one]; },
        d => { d.verdicts[0].first_submission = null; },
        d => { d.ai_opened_at = null; },
        d => { d.verdicts[1].evidence_supported = 'yes'; },
        d => { d.verdicts.push(d.verdicts[0]); },
        d => { d.verdicts[0].form_id = 'other'; }];
      for (const change of wrong) { const d = copy(); change(d); out.push(fails(() => loaded(d))); }
      out.push(fails(() => loaded({...copy(), sheet_id: 'x'})), fails(() => loaded({})));
      return out;""",
    )
    assert back is True
    assert refused[:-2] == ['This file has been changed or is damaged.'] * 14
    assert refused[-2:] == ['These answers belong to another sheet.', 'This file does not hold saved answers.']


def test_only_the_manifest_of_this_sheet_gives_the_ai_answers(books):
    export(books)
    assert in_node(
        books,
        """
      const m = given.manifest, other = JSON.parse(JSON.stringify(m)), lacking = JSON.parse(JSON.stringify(m));
      other.sheets.cohort.sheet_id = 'x'; delete lacking.ai_answers[forms[0].id];
      return [fails(() => suggestionsOf(m)), fails(() => suggestionsOf(other)), fails(() => suggestionsOf(lacking)), fails(() => suggestionsOf({}))];
      """,
    ) == [
        '',
        'These AI answers belong to another sheet.',
        'This file has been changed or is damaged.',
        'This file does not hold the AI answers.',
    ]


def test_a_word_with_a_place_that_is_not_shown_stays_unresolved(books):
    done = export(books, places=1)
    assert done['cohort']['places_shown'] == 3 and done['cohort']['places_not_shown'] == 1
    page = (books / 'out' / 'cjk_reader_sheet.html').read_text(encoding='utf-8')
    assert '1 place is not shown and stays unresolved: PDF 1 (printed iv)' in page
    assert [row['Sentence (word in ⟦ ⟧)'].startswith('Not shown') for row in rows(books, 'cjk_reader_sheet.csv')] == [
        False,
        True,
        False,
        False,
    ]
    places = manifest(books)['sheets']['cohort']['forms'][0]['occurrences']
    assert [place['shown'] for place in places] == [True, False]
    data = in_node(
        books,
        """
      state.reader.name = 'Kim';
      forms.forEach((f, i) => choose(cards[i], f.places[0].id, 'ja'));
      return result();""",
    )
    assert [(v['complete'], v['resolved'], v['places_not_shown']) for v in data['verdicts']] == [
        (True, False, [places[1]['id']]),
        (True, True, []),
        (True, True, []),
    ]
