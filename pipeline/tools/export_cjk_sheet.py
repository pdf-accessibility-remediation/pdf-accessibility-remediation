"""export_cjk_sheet.py: sheets for a reader of Chinese, Japanese or Korean, made from finished runs. Free, sends nothing.

    python3 tools/export_cjk_sheet.py --out DIR --runs RUNS [--runs OLDER_RUNS ...] --originals DIR
        [--book NAME ...] [--sample-rest 100] [--seed 42] [--places 3] [--jobs 5]
        [--check-counts COUNTS.json] [--check-forms FORMS.csv]

The forms are words in Chinese characters only that the AI named with high confidence and that a group approval could take
(two or more characters, the book's main East Asian language, no publisher tag, no conflict, no printed reading against it).

- cjk_reader_sheet: every such form whose AI explanation names no printed reading.
- cjk_rest_sample: a random sample of the others, by book. The same seed gives the same sample.

Each sheet is an HTML page that works offline and a CSV. cjk_reader_manifest.json holds the hashes, the ids and, under a key of
their own, the AI's answers. The page shows an AI answer only after the reader has chosen, and the CSV never holds one.

The output holds text of the books: it stays on this computer. A folder that git would track is refused.
--runs: folders of finished runs, one folder per book. The first one that has a book is used.
--originals: where the PDFs are that a run read without changing them first. Every PDF is checked by its SHA-256.
"""
import argparse
import collections
import csv
import datetime
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import langcands, langreq, plpages  # noqa: E402  (plpages loads plumb_fix before pdfplumber)
from review import core, sessions  # noqa: E402

SCHEMA = 'cjk_reader_sheet/1'
VERDICTS_SCHEMA = 'cjk_reader_verdicts/1'
MANIFEST = 'cjk_reader_manifest.json'
SHEETS = {'cohort': 'cjk_reader_sheet', 'rest': 'cjk_rest_sample'}
# An AI explanation with one of these words says that a reading is printed beside the form.
READING_WORDS = ('pinyin', 'hepburn', 'reading', 'beside', 'kana', 'romaji', 'jyutping', 'wade')
CONTEXT = {'mode': 'sentence', 'cap': 30}  # the sentence, one before and one after, at most 30 words on each side
LONG_RUN = 40  # characters kept of a run of Chinese characters without a space
MOST_PAGES = 30  # other pages named under a form
CHOICES = [
    ('zh', 'Chinese (zh)'),
    ('ja', 'Japanese (ja)'),
    ('ko', 'Korean (ko)'),
    ('varies', 'Both / varies by place'),
    ('other', 'Other'),
    ('untagged', 'Leave untagged'),
    ('unsure', 'Unsure'),
]
# The same for one place, asked when the answer varies and more than one place is shown.
PLACE_CHOICES = [('both', 'More than one of these') if value == 'varies' else (value, label) for value, label in CHOICES]
LANGUAGE_NAMES = {'zh': 'Chinese', 'ja': 'Japanese', 'ko': 'Korean'}


class ExportError(Exception):
    """The sheets can't be made as asked. The message says why, without any text of a book."""


# ---------------------------------------------------------------- the forms of a run

def sha256_file(path: str) -> str:
    """The SHA-256 of a file."""
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def digest_of(*parts: Any) -> str:
    """The SHA-256 of some values, written the same way each time."""
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode('utf-8')).hexdigest()


def find_runs(folders: list[str], books: list[str] | None = None) -> dict[str, str]:
    """{book: its run folder}. The first of the folders that has a book is used. Only the folders' own entries are looked at."""
    found: dict[str, str] = {}
    for folder in folders:
        if not os.path.isdir(folder):
            raise ExportError(f'no such folder of runs: {folder}')
        for name in sorted(os.listdir(folder)):
            run = os.path.join(folder, name)
            if name not in found and os.path.isfile(os.path.join(run, 'record.json')):
                found[name] = run
    if books:
        missing = sorted(set(books) - set(found))
        if missing:
            raise ExportError(f'no finished run for: {", ".join(missing)}')
        found = {name: found[name] for name in found if name in books}
    if not found:
        raise ExportError('no finished run in these folders')
    return found


def names_reading(explanation: str) -> bool:
    """Does the AI's explanation speak of a reading printed beside the form?"""
    lower = explanation.lower()
    return any(word in lower for word in READING_WORDS)


def page_labels(digest: dict[str, Any], says: dict[int, str] | None = None) -> dict[int, str]:
    """{page: its printed number}: the PDF's labels, or what the page itself prints where that is known to differ."""
    labels = {}
    for row in digest.get('page_map') or []:
        page, label = (str(row).split('|') + ['', ''])[:2]
        if page.isdigit():
            labels[int(page)] = label
    labels.update(says or {})
    return labels


def cite(page: int, printed: str | None) -> str:
    """'PDF 20 (printed 4)', with the printed number only where it differs."""
    if printed and str(printed) != str(page):
        return f'PDF {page} (printed {printed})'
    return f'PDF {page}'


def candidate_items(items: list[dict[str, Any]], forms: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    """The review items of the Han-only forms that a group approval could take, and the book's main East Asian language."""
    han = []
    for item in items:
        if item['kind'] == core.LANG_KIND and item['ai'] and 'cjk:han_only' in (forms[item['loc'][2]].get('class') or []):
            han.append(item)
    if not han:
        return [], None
    main = collections.Counter(item['ai'].split('-')[0] for item in han).most_common(1)[0][0]
    summary = core.language_summary(items)
    settled = set()
    for group in summary['groups']:
        settled.update(group['reading_ids'])
        settled.update(group['rule_ids'])
    for conflict in summary['code_conflicts']:
        settled.update(row['id'] for row in conflict['rows'])
    return [item for item in han if item['id'] not in settled and could_group(item, forms[item['loc'][2]], main)], main


def could_group(item: dict[str, Any], form: dict[str, Any], main: str) -> bool:
    """High confidence, two or more characters, the main language, and nothing that speaks against it."""
    context = item['context']
    if form.get('confidence') != 'high' or len(item['label']) < 2:
        return False
    if context.get('group') == 'existing' or context.get('current') or context.get('why') == 'varies':
        return False
    language = item['ai'].split('-')[0]
    if language != main:
        return False
    against = (context.get('reading') or {}).get('langs')
    return not against or list(against) == [language]


def pages_read_by_ocr(intake: dict[str, Any]) -> set[int]:
    """The pages whose text is OCR: added by the pipeline, or a layer that another program put behind a scan."""
    lists = [
        (intake.get('ocr') or {}).get('pages_with_ocr_text'),
        (intake.get('ocr_layer_test') or {}).get('layer_pages'),
        ((intake.get('triage') or {}).get('pages') or {}).get('ocr-layer'),
    ]
    return {page for pages in lists for page in pages or [] if isinstance(page, int)}


def load_book(job: tuple[str, str]) -> dict[str, Any]:
    """One run's candidate forms, with every place and no text of the pages yet."""
    name, run = job
    record = core.load(os.path.join(run, 'record.json')) or {}
    reviews = os.path.join(run, 'reviews')
    digest_path = os.path.join(reviews, '_audit', 'digest.json')
    order_path = os.path.join(reviews, 'workorder.ai.json')
    digest = core.load(digest_path)
    order = core.load(order_path) or sessions.ai_order(record)
    if not digest or not order:
        raise ExportError(f'{name}: the run has no audit or no AI answer')
    parts = order.get('language_parts') or {}
    forms = parts.get('forms') or []
    items, main = candidate_items(core.build_items(order, digest), forms) if langreq.has_forms(parts) else ([], None)
    document = record.get('document') or {}
    original = document.get('sha256') or digest['source']['sha256']
    book = {
        'book': name, 'run': run, 'main_language': main, 'forms': [],
        'title': str((order.get('document') or {}).get('title') or name),
        'file': (document.get('pipeline_input') or {}).get('file') or document.get('file') or digest['source']['file'],
        'hashes': {
            'original_pdf_sha256': original,
            'read_pdf_sha256': digest['source']['sha256'],
            'record_sha256': sha256_file(os.path.join(run, 'record.json')),
            'digest_sha256': sha256_file(digest_path),
            'answers_sha256': digest_of(parts),
        },
    }
    if not items:
        return book
    labels = page_labels(digest, core.label_says(reviews, run))
    ocr_pages = pages_read_by_ocr(record.get('intake') or {})
    places = collections.defaultdict(list)
    for page, segments, index in langreq.rows(parts):
        places[index].append((page, tuple(tuple(segment) for segment in segments)))
    for item in items:
        form = forms[item['loc'][2]]
        explanation = str(item['context'].get('evidence') or '')
        rows = sorted(set(places[item['loc'][2]]))
        if not rows:
            raise ExportError(f'{name}: a form has no place')
        book['forms'].append({
            'id': 'f' + digest_of(original, form['key'])[:16],
            'book': name, 'form': item['label'], 'form_key': form['key'], 'cohort': 'rest' if names_reading(explanation) else 'cohort',
            'occurrences': [{
                'id': 'p' + digest_of(book['hashes']['read_pdf_sha256'], form['key'], page, segments)[:16],
                'page': page, 'cite': cite(page, labels.get(page)), 'segments': segments, 'ocr': page in ocr_pages,
            } for page, segments in rows],
            'ai': {'language': item['ai'], 'confidence': form.get('confidence'), 'explanation': explanation},
        })
    return book


# ---------------------------------------------------------------- the sample, and the places shown

def shares(sizes: dict[str, int], total: int) -> dict[str, int]:
    """How many of a sample of `total` each book gives, in proportion to its forms (largest remainder)."""
    everything = sum(sizes.values())
    total = min(total, everything)
    if not total:
        return {name: 0 for name in sizes}
    exact = {name: size * total / everything for name, size in sizes.items()}
    out = {name: int(share) for name, share in exact.items()}
    by_remainder = sorted(sizes, key=lambda name: (out[name] - exact[name], name))
    for name in by_remainder[:total - sum(out.values())]:
        out[name] += 1
    return out


def sample_rest(books: list[dict[str, Any]], total: int, seed: int) -> list[dict[str, Any]]:
    """The sample of the forms outside the cohort: random within each book, and the same for the same seed on any Python."""
    pools = {book['book']: [form for form in book['forms'] if form['cohort'] == 'rest'] for book in books}
    counts = shares({name: len(pool) for name, pool in pools.items()}, total)
    chosen = []
    for name, pool in pools.items():
        ranked = sorted(pool, key=lambda form: digest_of(seed, form['id']))
        ids = {form['id'] for form in ranked[:counts[name]]}
        chosen += [form for form in pool if form['id'] in ids]
    return chosen


def spread(count: int, wanted: int) -> list[int]:
    """`wanted` indexes of a list of `count`, from its first to its last, evenly apart."""
    if count <= wanted:
        return list(range(count))
    if wanted == 1:
        return [0]
    return [round(i * (count - 1) / (wanted - 1)) for i in range(wanted)]


def choose_places(occurrences: list[dict[str, Any]], wanted: int) -> list[dict[str, Any]]:
    """Up to `wanted` places: on different pages where there are enough, from the first page to the last."""
    first_on_page = {}
    for place in occurrences:
        first_on_page.setdefault(place['page'], place)
    pages = list(first_on_page.values())
    chosen = [pages[i] for i in spread(len(pages), wanted)]
    for place in occurrences:
        if len(chosen) >= wanted:
            break
        if place not in chosen:
            chosen.append(place)
    ids = {place['id'] for place in chosen}
    return [place for place in occurrences if place['id'] in ids]


# ---------------------------------------------------------------- the sentences

def squeeze(text: str) -> str:
    """The text without white space."""
    return re.sub(r'\s+', '', text)


def cut_run(word: str, keep_end: bool) -> str:
    """A long run of Chinese characters without a space, cut to the characters nearest the form."""
    if len(word) <= LONG_RUN or not langcands.scripts.CJK.search(word):
        return word
    return '…' + word[-LONG_RUN:] if keep_end else word[:LONG_RUN] + '…'


def find_form(text: str, form: str) -> tuple[int, int] | None:
    """Where the form stands in the text, white space between its characters ignored."""
    pattern = r'\s*'.join(re.escape(char) for char in squeeze(form))
    match = re.search(pattern, text)
    return match.span() if match else None


def sentence_around(words: list[str], first: int, last: int, form: str) -> tuple[str, str, str] | None:
    """(before, the form as printed, after) for the words first..last of a page, or None when the form isn't there.
    A form drawn one character at a time has a place per character: the words beside it are then taken in."""
    window = None
    for extra in range(len(squeeze(form))):
        for start in range(max(0, first - extra), first + 1):
            end = min(len(words) - 1, last + extra - (first - start))
            text = ' '.join(words[start:end + 1])
            at = find_form(text, form)
            if at:
                window = (start, end, text, at)
                break
        if window:
            break
    if not window:
        return None
    start, end, text, (a, b) = window
    left, right = langreq.span(words, start, end, CONTEXT)
    before = ' '.join([cut_run(word, True) for word in words[left:start]] + [text[:a]])
    after = ' '.join([text[b:]] + [cut_run(word, False) for word in words[end + 1:right + 1]])
    return before, text[a:b], after


def source_pdf(book: dict[str, Any], originals: str | None) -> str:
    """The PDF the run read, checked by its SHA-256."""
    tried = [os.path.join(book['run'], book['file'])]
    if originals:
        tried.append(os.path.join(originals, os.path.basename(book['file'])))
    for path in tried:
        if os.path.isfile(path):
            if sha256_file(path) != book['hashes']['read_pdf_sha256']:
                raise ExportError(f'{book["book"]}: {path} is not the PDF the run read')
            return path
    raise ExportError(f'{book["book"]}: the PDF the run read was not found (name its folder with --originals)')


def read_sentences(job: tuple[dict[str, Any], list[dict[str, Any]], str | None]) -> dict[str, dict[str, str]]:
    """{place id: its sentence} for the places shown. Stops when a place or its word can't be found on its page."""
    import pikepdf
    book, forms, originals = job
    path = source_pdf(book, originals)
    pages = {place['page'] for form in forms for place in form['shown']}
    with pikepdf.open(path) as pdf:
        language = str(pdf.Root.get('/Lang', '') or '')
        found = langcands.book(plpages.Lazy(path), pages=pages, doc_lang=language, pdf=pdf)
    where = {}
    for place in found['places']:
        segments = place.get('segments') or [(place['mcid'], place['first'], place['last'])]
        where[place['page'], tuple(tuple(segment) for segment in segments)] = place
    out, lost = {}, 0
    for form in forms:
        for shown in form['shown']:
            place = where.get((shown['page'], shown['segments']))
            text = None
            if place and place.get('w0') is not None:
                text = sentence_around(found['words'][str(shown['page'])], place['w0'], place['w1'], form['form'])
            if text is None:
                lost += 1
                continue
            before, target, after = text
            out[shown['id']] = {'before': before, 'target': target, 'after': after, 'context_sha256': digest_of(before, target, after)}
    if lost:
        raise ExportError(f'{book["book"]}: {lost} places were not found in the PDF, so their word can\'t be marked')
    return out


# ---------------------------------------------------------------- the output

def other_pages(form: dict[str, Any]) -> str:
    """The pages that hold the form and are not shown."""
    shown = {place['page'] for place in form['shown']}
    rest = list(dict.fromkeys(place['cite'] for place in form['occurrences'] if place['page'] not in shown))
    text = ', '.join(rest[:MOST_PAGES])
    if len(rest) > MOST_PAGES:
        text += f' and {len(rest) - MOST_PAGES} more pages'
    return text


def csv_cell(value: Any) -> str:
    """A cell that a spreadsheet shows as text: a leading sign that would start a formula gets an apostrophe before it."""
    text = str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


def write_csv(path: str, forms: list[dict[str, Any]], wanted: int) -> None:
    """The sheet as a spreadsheet, without the AI's answers: a spreadsheet can't hide them until the reader has chosen."""
    head = ['No.', 'Form ID', 'Book', 'Word Form', 'Places in the Book']
    for n in range(1, wanted + 1):
        head += [f'Place {n}', f'Sentence {n} (word in ⟦ ⟧)']
    head += ['Other Pages', 'Read by OCR', 'Reader: Language (zh, ja, ko, varies, other, untagged, unsure)',
             'Reader: Language at Each Place, If It Varies', 'Reader: Comment']
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(head)
        for number, form in enumerate(forms, 1):
            row = [number, form['id'], form['book'], form['form'], len(form['occurrences'])]
            for place in form['shown']:
                row += [place['cite'], f'{place["before"]}⟦{place["target"]}⟧{place["after"]}']
            row += [''] * (2 * (wanted - len(form['shown'])))
            row += [other_pages(form), 'yes' if any(place['ocr'] for place in form['shown']) else 'no', '', '', '']
            writer.writerow([csv_cell(value) for value in row])


def in_script(value: Any) -> str:
    """JSON that can stand inside a <script> element whatever text it holds."""
    text = json.dumps(value, ensure_ascii=False)
    for char, escaped in (('<', '\\u003c'), ('>', '\\u003e'), ('&', '\\u0026'), ('\u2028', '\\u2028'), ('\u2029', '\\u2029')):
        text = text.replace(char, escaped)
    return text


def place_html(place: dict[str, Any]) -> str:
    """One place: where it is, and its sentence with the word marked."""
    note = '<span class="ocr">Text read by OCR: characters may be wrong</span>' if place['ocr'] else ''
    return (f'<li><span class="cite">{html.escape(place["cite"])}</span>{note}'
            f'<p class="sentence">{html.escape(place["before"])}<mark lang="und">{html.escape(place["target"])}</mark>'
            f'{html.escape(place["after"])}</p></li>')


def card_html(number: int, form: dict[str, Any], kind: str) -> str:
    """One form: the word, its places, the choices (none chosen), and the closed AI answer."""
    key = form['id']
    total = len(form['occurrences'])
    count = f'{total} {"place" if total == 1 else "places"} in the book'
    if total > len(form['shown']):
        count += f', {len(form["shown"])} shown'
    rest = other_pages(form)
    radios = ''.join(
        f'<label><input type="radio" name="{key}" value="{value}"> <kbd aria-hidden="true">{n}</kbd> {html.escape(label)}</label>'
        for n, (value, label) in enumerate(CHOICES, 1))
    options = '<option value="">Choose a language</option>' + ''.join(
        f'<option value="{value}">{html.escape(label)}</option>' for value, label in PLACE_CHOICES)
    by_place = ''.join(
        f'<label>{html.escape(place["cite"])}{f" (place {n})" if len(form["shown"]) > 1 else ""} '
        f'<select data-place="{place["id"]}">{options}</select></label>' for n, place in enumerate(form['shown'], 1))
    evidence = ''
    if kind == 'rest':
        evidence = ('<fieldset class="evidence"><legend>Does the text printed around the word support this explanation?</legend>'
                    + ''.join(f'<label><input type="radio" name="{key}-evidence" value="{value}"> {label}</label>'
                              for value, label in (('yes', 'Yes'), ('no', 'No'), ('unsure', 'Unsure'))) + '</fieldset>')
    return (
        f'<article class="card" id="{key}" tabindex="-1" aria-labelledby="{key}-name">'
        f'<h3 id="{key}-name"><span class="number">{number}.</span> <span class="form" lang="und">{html.escape(form["form"])}</span></h3>'
        f'<p class="count">{count}</p><ol class="places">{"".join(place_html(place) for place in form["shown"])}</ol>'
        + (f'<p class="more">Also on {html.escape(rest)}</p>' if rest else '')
        + f'<fieldset class="choices"><legend>Which language is this word in?</legend>{radios}</fieldset>'
        f'<div class="by-place" hidden><p>Choose the language at each place shown.</p>{by_place}</div>'
        f'<label class="other" hidden>Which language? <input type="text" maxlength="80" data-field="other"></label>'
        f'<label class="comment">Comment (optional) <input type="text" maxlength="500" data-field="comment"></label>'
        f'<p class="needs" hidden></p>'
        f'<div class="ai"><button type="button" class="reveal" disabled aria-expanded="false" aria-controls="{key}-ai">'
        f'Show the AI answer</button> <span class="locked">Available after you choose</span>'
        f'<div id="{key}-ai" class="answer" tabindex="-1" hidden><p class="said"></p>{evidence}</div></div></article>')


STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; color: #1b1b1b; background: #f4f4f2; font: 1.0625rem/1.6 system-ui, sans-serif; }
main, header .inner { max-width: 60rem; margin: 0 auto; padding: 0 1rem; }
header { position: sticky; top: 0; z-index: 1; background: #fff; border-bottom: 1px solid #767676; padding: .5rem 0; }
header .row { display: flex; flex-wrap: wrap; gap: .5rem 1rem; align-items: center; }
progress { width: 7rem; height: 1rem; }
button, select, input[type=text], .file { font: inherit; min-height: 2.25rem; padding: .25rem .75rem; border: 1px solid #595959;
  border-radius: .3rem; background: #fff; color: #1b1b1b; }
button:disabled { color: #595959; background: #ececec; border-style: dashed; }
input[type=radio], input[type=checkbox] { width: 1.15rem; height: 1.15rem; vertical-align: -.2rem; }
:focus-visible { outline: 3px solid #0b57d0; outline-offset: 2px; }
.card { background: #fff; border: 1px solid #767676; border-radius: .5rem; padding: 1rem 1.25rem; margin: 1rem 0; scroll-margin-top: 9rem; }
.card.current { border: 2px solid #0b57d0; padding: calc(1rem - 1px) calc(1.25rem - 1px); }
.card.done h3::after { content: " Answered"; font-size: 1rem; color: #0b6b2e; }
h3 { margin: 0; } .number { color: #595959; }
.form { font-size: 2.75rem; line-height: 1.3; font-weight: 400; }
.count, .more { margin: .25rem 0; color: #474747; }
.places { padding-left: 1.5rem; } .cite { font-weight: 600; } .ocr { margin-left: .75rem; color: #8a3b00; }
.sentence { margin: .15rem 0 .85rem; font-size: 1.2rem; line-height: 1.8; overflow-wrap: anywhere; }
mark { display: inline-block; max-width: 100%; line-height: 1.4; background: #ffe08a; color: #000;
  font-size: 1.5rem; padding: 0 .15em; border-bottom: 3px solid #7a4d00; }
fieldset { border: 1px solid #a0a0a0; border-radius: .3rem; margin: .75rem 0; padding: .25rem .75rem .75rem; }
legend { font-weight: 600; padding: 0 .35rem; }
fieldset label { display: inline-block; margin: .35rem 1.25rem 0 0; } kbd { font: inherit; color: #595959; }
.by-place label, .comment, .other { display: block; margin: .5rem 0; } .comment input, .other input { width: min(30rem, 100%); }
[hidden] { display: none !important; }
.needs { color: #a01818; font-weight: 600; margin: .5rem 0; } .locked { color: #595959; }
.answer { border-left: 4px solid #767676; padding-left: .75rem; margin-top: .75rem; }
.skip { position: absolute; left: -99rem; } .skip:focus { position: static; }
#message { min-height: 1.6rem; margin: .25rem 0 0; }
@media (max-height: 40rem), (max-width: 40rem) { header { position: static; } .card { scroll-margin-top: 1rem; } }
@media print { header, .ai, .comment, .skip { display: none; } .card { break-inside: avoid; } }
"""

SCRIPT = r"""
'use strict';
const read = id => JSON.parse(document.getElementById(id).textContent);
const sheet = read('sheet-data'), suggestions = read('ai-answers');
const forms = sheet.forms, byId = new Map(forms.map(f => [f.id, f]));
const cards = [...document.querySelectorAll('.card')];
const storeKey = 'cjk-reader:' + sheet.sheet_id;
const byName = id => document.getElementById(id);
let state = {reader: {name: '', languages: ''}, answers: {}};
let current = 0;

const now = () => new Date().toISOString();
const say = text => { byName('message').textContent = text; };
const answerOf = id => state.answers[id] || (state.answers[id] = {
  choice: null, other: '', places: {}, comment: '', first: null, revealed_at: null, evidence: null, history: []});

const byPlace = (form, answer) => !!answer && answer.choice === 'varies' && form.places.length > 1;
function missing(form, answer) {
  if (!answer || !answer.choice) return 'choice';
  if (answer.choice === 'other' && !answer.other.trim()) return 'Name the language.';
  if (byPlace(form, answer) && form.places.some(p => !answer.places[p.id])) return 'Choose a language for each place shown.';
  return '';
}
function seenInBook(book) {
  return forms.some(f => f.book === book && state.answers[f.id] && state.answers[f.id].revealed_at);
}
function save() {
  try { localStorage.setItem(storeKey, JSON.stringify(state)); }
  catch (e) { say('This browser can\u2019t keep your answers. Save them to a file before you close the page.'); }
}
function draw(card) {
  const id = card.id, answer = state.answers[id], choice = answer ? answer.choice : null;
  for (const r of card.querySelectorAll('.choices input')) r.checked = r.value === choice;
  for (const r of card.querySelectorAll('.evidence input')) r.checked = !!answer && r.value === answer.evidence;
  for (const s of card.querySelectorAll('select')) s.value = (answer && answer.places[s.dataset.place]) || '';
  for (const t of card.querySelectorAll('[data-field]')) {
    const text = (answer && answer[t.dataset.field]) || '';
    if (t.value !== text) t.value = text;
  }
  card.querySelector('.by-place').hidden = !byPlace(byId.get(id), answer);
  card.querySelector('.other').hidden = choice !== 'other';
  const lack = missing(byId.get(id), answer), needs = card.querySelector('.needs');
  needs.hidden = !lack || lack === 'choice';
  needs.textContent = needs.hidden ? '' : lack;
  card.classList.toggle('done', !lack);
  const button = card.querySelector('.reveal'), open = !!(answer && answer.revealed_at);
  button.disabled = !choice || open;
  button.setAttribute('aria-expanded', String(open));
  card.querySelector('.locked').hidden = !!choice;
  card.querySelector('.answer').hidden = !open;
  card.querySelector('.said').textContent = open ? suggestions[id].name + '. ' + suggestions[id].explanation : '';
}
function progress() {
  const done = forms.filter(f => !missing(f, state.answers[f.id])).length;
  byName('bar').value = done;
  const judged = forms.filter(f => state.answers[f.id] && state.answers[f.id].evidence).length;
  byName('done').textContent = done + ' of ' + forms.length + ' answered' +
    (sheet.kind === 'rest' ? ', ' + judged + (judged === 1 ? ' explanation' : ' explanations') + ' checked' : '');
}
function changed(card) { draw(card); progress(); save(); }
function drawAll() {
  byName('reader-name').value = state.reader.name;
  byName('reader-languages').value = state.reader.languages;
  cards.forEach(draw); progress();
}
function choose(card, value) {
  const answer = answerOf(card.id);
  if (answer.choice === value) return;
  if (!answer.first) answer.first = {choice: value, at: now(), blind: !seenInBook(byId.get(card.id).book)};
  answer.choice = value;
  answer.history.push({choice: value, at: now()});
  changed(card);
}
function mark(index) {
  cards[current].classList.remove('current');
  current = Math.max(0, Math.min(cards.length - 1, index));
  cards[current].classList.add('current');
}
function go(index) {
  if (index < 0 || index >= cards.length) { say(index < 0 ? 'This is the first word.' : 'This is the last word.'); return; }
  mark(index); say(''); cards[current].focus(); cards[current].scrollIntoView({block: 'start'});
}
function nextOpen() {
  for (let step = 1; step <= cards.length; step++) {
    const index = (current + step) % cards.length;
    if (missing(forms[index], state.answers[forms[index].id])) { go(index); return; }
  }
  say('Every word is answered.');
}
function result() {
  const verdicts = forms.filter(f => state.answers[f.id] && (state.answers[f.id].choice || state.answers[f.id].comment)).map(f => {
    const a = state.answers[f.id];
    return {form_id: f.id, final_choice: a.choice, other_language: a.choice === 'other' ? a.other : '',
      places: f.places.map(p => ({occurrence_id: p.id, context_sha256: p.context_sha256,
        choice: byPlace(f, a) ? a.places[p.id] || null : null})),
      complete: !missing(f, a), comment: a.comment, first_choice: a.first, revealed_at: a.revealed_at,
      evidence_supported: a.evidence, history: a.history};
  });
  return {schema: sheet.verdicts_schema, sheet_id: sheet.sheet_id, sheet: sheet.kind, reader: state.reader, saved_at: now(),
    forms: forms.length, answered: verdicts.filter(v => v.complete).length, verdicts};
}
function saveFile() {
  if (!state.reader.name.trim()) { say('Enter your name first.'); byName('reader-name').focus(); return; }
  const data = result(), link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], {type: 'application/json'}));
  link.download = sheet.file + '_answers_' + new Date().toLocaleDateString('en-CA') + '.json';
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  say('Saved ' + data.answered + ' of ' + data.forms + ' answers to a file.');
}
const text = value => typeof value === 'string' ? value : '';
function loaded(data) {
  if (!data || data.schema !== sheet.verdicts_schema || !Array.isArray(data.verdicts)) throw new Error('This file does not hold saved answers.');
  if (data.sheet_id !== sheet.sheet_id) throw new Error('These answers belong to another sheet.');
  const answers = {}, choices = new Set(sheet.choices), placeChoices = new Set(sheet.place_choices);
  for (const v of data.verdicts) {
    const form = byId.get(v.form_id), places = {};
    const same = form && Array.isArray(v.places) && v.places.length === form.places.length &&
      form.places.every((p, i) => v.places[i].occurrence_id === p.id && v.places[i].context_sha256 === p.context_sha256);
    if (!same || answers[v.form_id] || (v.final_choice !== null && !choices.has(v.final_choice))) throw new Error('This file has been changed or is damaged.');
    for (const p of v.places) if (placeChoices.has(p.choice)) places[p.occurrence_id] = p.choice;
    answers[v.form_id] = {choice: v.final_choice, other: text(v.other_language), places, comment: text(v.comment), first: v.first_choice || null,
      revealed_at: v.revealed_at || null, evidence: ['yes', 'no', 'unsure'].includes(v.evidence_supported) ? v.evidence_supported : null,
      history: Array.isArray(v.history) ? v.history : []};
  }
  const reader = data.reader || {};
  return {reader: {name: text(reader.name), languages: text(reader.languages)}, answers};
}
async function loadFile(input) {
  const file = input.files[0];
  input.value = '';
  if (!file) return;
  let next;
  try { next = loaded(JSON.parse(await file.text())); }
  catch (e) { say(e instanceof SyntaxError ? 'This file does not hold saved answers.' : e.message); return; }
  const have = forms.filter(f => state.answers[f.id] && state.answers[f.id].choice).length;
  if (have && !confirm('Replace the ' + have + ' answers on this page with the ones in the file?')) return;
  state = next; drawAll(); save();
  say('Loaded ' + forms.filter(f => state.answers[f.id] && state.answers[f.id].choice).length + ' answers.');
}

cards.forEach((card, index) => {
  card.addEventListener('focusin', () => mark(index));
  card.addEventListener('change', event => {
    const el = event.target;
    if (el.closest('.choices')) choose(card, el.value);
    else if (el.closest('.evidence')) { answerOf(card.id).evidence = el.value; changed(card); }
    else if (el.dataset.place) { answerOf(card.id).places[el.dataset.place] = el.value; changed(card); }
  });
  card.addEventListener('input', event => {
    const field = event.target.dataset.field;
    if (field) { answerOf(card.id)[field] = event.target.value; changed(card); }
  });
  card.querySelector('.reveal').addEventListener('click', () => {
    answerOf(card.id).revealed_at = now(); changed(card); card.querySelector('.answer').focus({preventScroll: true});
  });
});
byName('reader-name').addEventListener('input', e => { state.reader.name = e.target.value; save(); });
byName('reader-languages').addEventListener('input', e => { state.reader.languages = e.target.value; save(); });
byName('previous').addEventListener('click', () => go(current - 1));
byName('next').addEventListener('click', () => go(current + 1));
byName('open').addEventListener('click', nextOpen);
byName('save').addEventListener('click', saveFile);
byName('load').addEventListener('change', e => loadFile(e.target));
document.addEventListener('keydown', event => {
  const el = event.target;
  if (!byName('keys').checked || event.ctrlKey || event.metaKey || event.altKey) return;
  if (el.matches('select, textarea, input[type=text]')) return;
  const key = event.key.toLowerCase(), n = Number(key);
  if (n >= 1 && n <= sheet.choices.length) choose(cards[current], sheet.choices[n - 1]);
  else if (key === 'n') go(current + 1);
  else if (key === 'p') go(current - 1);
  else if (key === 'u') nextOpen();
  else return;
  event.preventDefault();
});
try {
  const kept = JSON.parse(localStorage.getItem(storeKey) || 'null');
  if (kept && kept.answers && kept.reader) state = kept;
} catch (e) { say('This browser can\u2019t keep your answers. Save them to a file before you close the page.'); }
mark(0); drawAll();
"""

INTRO = {
    'cohort': '<p>For each word, read the sentences and choose the language it is in at that place in the book.</p>',
    'rest': ('<p>For each word, read the sentences and choose the language it is in at that place in the book. When every word has a choice, '
             'open the AI answers and say whether the text printed around each word supports the explanation.</p>'),
}
TITLES = {'cohort': 'Words in Chinese Characters: Reader’s Sheet', 'rest': 'Words in Chinese Characters: Second Sample'}


def sheet_id(kind: str, forms: list[dict[str, Any]]) -> str:
    """The same forms, places and sentences give the same id."""
    return digest_of(SCHEMA, kind, [[form['id'], [[p['id'], p['context_sha256']] for p in form['shown']]] for form in forms])[:24]


def sheet_html(kind: str, forms: list[dict[str, Any]], titles: dict[str, str]) -> str:
    """The whole page: no file beside it, and no request to anywhere."""
    data = {
        'sheet_id': sheet_id(kind, forms), 'kind': kind, 'file': SHEETS[kind], 'verdicts_schema': VERDICTS_SCHEMA,
        'choices': [value for value, _ in CHOICES], 'place_choices': [value for value, _ in PLACE_CHOICES],
        'forms': [{'id': form['id'], 'book': form['book'],
                   'places': [{'id': p['id'], 'context_sha256': p['context_sha256']} for p in form['shown']]} for form in forms],
    }
    answers = {}
    for form in forms:
        code = form['ai']['language']
        answers[form['id']] = {'name': f'{LANGUAGE_NAMES.get(code.split("-")[0], code)} ({code})', 'explanation': form['ai']['explanation']}
    ocr_hint = ''
    if any(place['ocr'] for form in forms for place in form['shown']):
        ocr_hint = '<li>Some pages were read by OCR. Where the characters make no sense, choose “Unsure” and say so in the comment.</li>'
    body, book = [], None
    counts = collections.Counter(form['book'] for form in forms)
    for number, form in enumerate(forms, 1):
        if form['book'] != book:
            book = form['book']
            body.append(f'<h2>{html.escape(titles.get(book, book))} ({counts[book]} {"word" if counts[book] == 1 else "words"})</h2>')
        body.append(card_html(number, form, kind))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>{html.escape(TITLES[kind])}</title><style>{STYLE}</style></head><body>
<a class="skip" href="#words">Skip to the words</a>
<header><div class="inner"><div class="row"><label for="bar">Progress</label><progress id="bar" max="{len(forms)}" value="0"></progress>
<span id="done">0 of {len(forms)} answered</span>
<button type="button" id="previous">Previous</button><button type="button" id="next">Next</button>
<button type="button" id="open">Next unanswered</button><button type="button" id="save">Save answers to a file</button></div>
<p id="message" role="status"></p></div></header>
<main><h1>{html.escape(TITLES[kind])}</h1>{INTRO[kind]}
<ul><li>The AI answer to a word opens only after you choose. For an independent check,
 finish every word, on both sheets if you have two, before you open any of them.</li>
<li>The shapes of the characters come from the fonts on your computer, not from the book, so they don’t show the language.</li>
<li>Choose “Leave untagged” when the word needs no language of its own, and “Unsure” when the sentences are not enough to tell.</li>
{ocr_hint}<li>Your answers stay in this browser. Save them to a file to send them, or to go on later on another computer.</li></ul>
<p><label>Your name <input type="text" id="reader-name" maxlength="80" autocomplete="name"></label>
<label>Languages you read <input type="text" id="reader-languages" maxlength="120"></label></p>
<p><label>Load answers from a file <input type="file" class="file" id="load" accept=".json,application/json"></label></p>
<p><label><input type="checkbox" id="keys" checked> Use the keyboard shortcuts:</label> 1 to {len(CHOICES)} choose, N next, P previous, U next unanswered</p>
<noscript><p>This page needs JavaScript to keep your answers. Without it, use the spreadsheet that came with it.</p></noscript>
<div id="words" tabindex="-1">{"".join(body)}</div></main>
<script type="application/json" id="sheet-data">{in_script(data)}</script>
<script type="application/json" id="ai-answers">{in_script(answers)}</script>
<script>{SCRIPT}</script></body></html>
"""


def manifest_of(books: list[dict[str, Any]], sheets: dict[str, list[dict[str, Any]]], options: dict[str, Any]) -> dict[str, Any]:
    """What the sheets were made from. The AI's answers stand apart from the forms, by form id."""
    described = {}
    for kind, forms in sheets.items():
        described[kind] = {
            'sheet_id': sheet_id(kind, forms), 'html': SHEETS[kind] + '.html', 'csv': SHEETS[kind] + '.csv', 'count': len(forms),
            'by_book': dict(collections.Counter(form['book'] for form in forms)),
            'forms': [{
                'id': form['id'], 'book': form['book'], 'form': form['form'], 'form_key': form['form_key'],
                'occurrences': [{
                    'id': place['id'], 'page': place['page'], 'cite': place['cite'], 'segments': place['segments'], 'ocr': place['ocr'],
                    'context_sha256': place.get('context_sha256'),
                } for place in form['occurrences']],
            } for form in forms],
        }
    return {
        'schema': SCHEMA, 'verdicts_schema': VERDICTS_SCHEMA, 'created': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
        'options': options, 'choices': [value for value, _ in CHOICES], 'reading_words': list(READING_WORDS),
        'books': [{'book': book['book'], 'title': book['title'], 'run': book['run'], **book['hashes'], **totals(book)} for book in books],
        'sheets': described,
        'ai_answers': {form['id']: form['ai'] for forms in sheets.values() for form in forms},
    }


def totals(book: dict[str, Any]) -> dict[str, int]:
    """How many forms of the book a group approval could take, and how many of them are in the cohort."""
    return {'could_group': len(book['forms']), 'cohort': sum(form['cohort'] == 'cohort' for form in book['forms'])}


# ---------------------------------------------------------------- checks

def check_counts(books: list[dict[str, Any]], path: str) -> None:
    """Stops when the counts differ from a saved count: forms, by_book, b1_would_group, ai_language, one_place."""
    with open(path, encoding='utf-8') as f:
        wanted = json.load(f)
    cohort = [form for book in books for form in book['forms'] if form['cohort'] == 'cohort']
    have = {
        'forms': len(cohort),
        'by_book': dict(collections.Counter(form['book'] for form in cohort)),
        'b1_would_group': {book['book']: len(book['forms']) for book in books if book['forms']},
        'ai_language': dict(collections.Counter(form['ai']['language'] for form in cohort)),
        'one_place': sum(len(form['occurrences']) == 1 for form in cohort),
    }
    wrong = [key for key in have if key in wanted and wanted[key] != have[key]]
    if wrong or 'forms' not in wanted:
        raise ExportError(f'the counts differ from {path}: {", ".join(wrong) or "it has no count of forms"}')


def check_forms(books: list[dict[str, Any]], path: str) -> None:
    """Stops when a book's cohort is not, form for form and in the same order, the list in a CSV (columns Book, Word Form)."""
    wanted, have = collections.defaultdict(list), collections.defaultdict(list)
    with open(path, newline='', encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            wanted[row['Book']].append(row['Word Form'])
    for book in books:
        for form in book['forms']:
            if form['cohort'] == 'cohort':
                have[book['book']].append(form['form'])
    wrong = sorted(name for name in {*wanted, *have} if wanted[name] != have[name])
    if wrong:
        raise ExportError(f'the forms differ from {path} in: {", ".join(wrong)}')


def refuse_tracked(out: str) -> None:
    """Stops when git would track the folder: the output holds text of the books."""
    folder = os.path.abspath(out)
    parent = folder
    while not os.path.isdir(parent):
        parent = os.path.dirname(parent)
    try:
        inside = subprocess.run(['git', '-C', parent, 'rev-parse', '--is-inside-work-tree'], capture_output=True, text=True)
        ignored = subprocess.run(['git', '-C', parent, 'check-ignore', '-q', os.path.join(folder, MANIFEST)], capture_output=True)
    except FileNotFoundError:
        return
    if inside.stdout.strip() == 'true' and ignored.returncode != 0:
        raise ExportError(f'git would track {out}: choose a folder under runs/')


# ---------------------------------------------------------------- the run

def each(jobs: int, work: Any, tasks: list[Any]) -> list[Any]:
    """The results in order, with several processes when asked."""
    if jobs <= 1 or len(tasks) <= 1:
        return [work(task) for task in tasks]
    with ProcessPoolExecutor(min(jobs, len(tasks))) as pool:
        return list(pool.map(work, tasks))


def export(out: str, runs: dict[str, str], originals: str | None = None, rest: int = 100, seed: int = 42, places: int = 3,
           jobs: int = 1, counts: str | None = None, forms_csv: str | None = None) -> dict[str, Any]:
    """Writes the sheets and the manifest into `out`, and returns the counts."""
    refuse_tracked(out)
    books = each(jobs, load_book, list(runs.items()))
    if counts:
        check_counts(books, counts)
    if forms_csv:
        check_forms(books, forms_csv)
    books = [book for book in books if book['forms']]
    books.sort(key=lambda book: (-totals(book)['cohort'], book['book']))
    sheets = {'cohort': [form for book in books for form in book['forms'] if form['cohort'] == 'cohort']}
    if rest:
        sheets['rest'] = sample_rest(books, rest, seed)
    tasks = []
    for book in books:
        mine = [form for forms in sheets.values() for form in forms if form['book'] == book['book']]
        for form in mine:
            form['shown'] = choose_places(form['occurrences'], places)
        if mine:
            tasks.append((book, mine, originals))
    tasks.sort(key=lambda task: -len({place['page'] for form in task[1] for place in form['shown']}))
    sentences: dict[str, dict[str, str]] = {}
    for found in each(jobs, read_sentences, tasks):
        sentences.update(found)
    for forms in sheets.values():
        for form in forms:
            for place in form['shown']:
                place.update(sentences[place['id']])
    os.makedirs(out, exist_ok=True)
    titles = {book['book']: book['title'] for book in books}
    for kind, forms in sheets.items():
        with open(os.path.join(out, SHEETS[kind] + '.html'), 'w', encoding='utf-8') as f:
            f.write(sheet_html(kind, forms, titles))
        write_csv(os.path.join(out, SHEETS[kind] + '.csv'), forms, places)
    manifest = manifest_of(books, sheets, {'sample_rest': rest, 'seed': seed, 'places': places})
    with open(os.path.join(out, MANIFEST), 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    return {
        'could_group': sum(len(book['forms']) for book in books),
        **{kind: {'forms': len(forms), 'by_book': manifest['sheets'][kind]['by_book'],
                  'places_shown': sum(len(form['shown']) for form in forms)} for kind, forms in sheets.items()},
    }


def main(argv: list[str] | None = None) -> int:
    """The command line."""
    parser = argparse.ArgumentParser(description='Sheets for a reader of Chinese, Japanese or Korean, from finished runs.')
    parser.add_argument('--out', required=True, help='the folder for the sheets (local: they hold text of the books)')
    parser.add_argument('--runs', required=True, action='append', help='a folder of finished runs; the first that has a book is used')
    parser.add_argument('--originals', help='the folder of the PDFs that the runs read without changing them first')
    parser.add_argument('--book', action='append', help='only this book (may be repeated)')
    parser.add_argument('--sample-rest', type=int, default=100, help='forms in the second sheet (0: no second sheet)')
    parser.add_argument('--seed', type=int, default=42, help='the seed of the second sheet')
    parser.add_argument('--places', type=int, default=3, help='places shown for each form, at most')
    parser.add_argument('--jobs', type=int, default=5, help='books read at a time')
    parser.add_argument('--check-counts', help='stop unless the counts are the ones in this JSON file')
    parser.add_argument('--check-forms', help='stop unless the forms are the ones in this CSV file')
    args = parser.parse_args(argv)
    if args.places < 1 or args.sample_rest < 0:
        parser.error('--places must be 1 or more, and --sample-rest 0 or more')
    try:
        done = export(args.out, find_runs(args.runs, args.book), args.originals, args.sample_rest, args.seed, args.places,
                      args.jobs, args.check_counts, args.check_forms)
    except ExportError as error:
        print(f'export_cjk_sheet.py: {error}', file=sys.stderr)
        return 1
    print(json.dumps(done, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
