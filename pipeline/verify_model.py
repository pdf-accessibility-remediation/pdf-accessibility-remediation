"""verify_model.py: a trial. A second AI model answers some of a finished run's decisions again, and only the comparison is kept.

    python verify_model.py --run RUN --verify-model google/gemini-3.8-flash --out DIR --dry-run      free: what would be asked, and what it could cost
    python verify_model.py --run RUN --verify-model google/gemini-3.8-flash --out DIR --max-usd 1.20     PAID: asks

Options: --pdf FILE (the PDF the run read, when the run has no _intake/intake.pdf; its SHA-256 is checked), --categories
ocr_reading,heading,han_only,alt_text (default: all four), --catalog FILE (a saved copy of OpenRouter's model list, for a dry run only),
--campaign-ledger FILE --campaign-max-usd X (one limit for several folders), --raise-from X (allows a higher --max-usd later),
--retry-open (sends requests again whose reply never came). docs/verify-model.md explains them.

It never changes the run: no work order, no review, no report, no saved cost. Everything goes to --out, which must be a folder of its own
outside the run and outside git, because it holds text and pictures of the book. No link is followed there. No other script starts it.

    verify_plan.json            a dry run's result: the items, the requests and their cost
    manifest.json               what is frozen at the first paid start: the decisions, the questions, the pictures and the settings
    verify_shadow.json          the comparison (schema verify_shadow/1), lib/verifier.py
    verify_shadow_summary.md    the same in words
    spend_ledger.jsonl          every request's highest possible cost, written before it is sent, and its real cost after
    replies.jsonl               the replies, so that a second start sends only what is missing
    crops/                      the pictures of all requests

Money. The highest possible cost of a request is held in the ledger before it is sent, and a request is sent only when all that is held
and spent in this folder leaves room for it under --max-usd, and in the campaign's ledger under --campaign-max-usd. The hold counts every
byte of text as a token, the most tokens Google documents for a picture, and the whole room for the answer, thinking included.
`max_price` and `require_parameters` keep OpenRouter from choosing a dearer provider or one that ignores the room for the answer. The
hold is only as good as the provider's word on `max_tokens`: nothing here can cut off one reply. A charge that is not known, also a
provider's own bill (BYOK) that the reply leaves out, keeps its whole hold. Nothing is sent twice by itself, also not after a crash. The
first cap, timeout, refusal or unreadable reply ends the run, and the rest is listed under `not_asked`.

Privacy. Every request asks for providers that don't collect the data, without a fallback to others. When there is none, OpenRouter
refuses and the run ends. The API key is read from the environment or the nearest .env file of this repository, never printed or written.
"""

import argparse
import base64
import collections
import contextlib
import datetime
import fcntl
import hashlib
import io
import json
import math
import os
import re
import stat
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from typing import Any, BinaryIO

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import aisend, c2groups, costs, langreq, pagework, plpages, rankgroups, requestbudget, verifier  # noqa: E402  (plpages loads plumb_fix before pdfplumber)
from lib.verifier import ALT, HAN, HEADING, OCR, VerifierError  # noqa: E402

CATALOG_URL = 'https://openrouter.ai/api/v1/models'
DEFAULT_MAX_USD = 1.20
MAX_TOKENS = 4000  # room for one answer, thinking included; an OCR word gets PLACE_TOKENS more for each place
PLACE_TOKENS = 40
TIMEOUT = 600  # seconds to wait for a reply
MOST_BYTES = 20_000_000  # a request with its pictures
PRICE_ROOM = 1.10  # a provider may cost this much more than OpenRouter's list says; a dearer one is refused (max_price)
FEE_ROOM = 1.06  # OpenRouter's own fee when a key bills the provider's account (5%)
# A key that bills your own Google account (BYOK) can pay more than OpenRouter's list says: 3.8 Flash cost twice its listed price in the trial of
# 2026-12-27. Only the reply says which account was billed, so the hold always counts the higher price. `max_price` stays at the listed one.
OWN_ACCOUNT_RATE = {'google/gemini-3.8-flash': 2.0}
CHAT_TOKENS = 200  # the words a chat interface adds around the messages
# The most tokens a picture can take, by the start of the model's id: Google's "ultra_high" for Gemini 3 and Gemini 4, of which Helium is one
# (ai.google.dev/gemini-api/docs/media-resolution, read 2026-12-27). A model without a figure here gets no picture.
IMAGE_TOKENS_MOST = {'google/gemini-3': 2240, 'google/gemini-4': 2240, 'google/gemini-helium': 2240}
IMAGE_TOKENS_USUAL = 1120  # Google's default, and what 12 paid page readings were billed
# An expected answer, thinking at low effort included. A guess: those 12 page readings took 199 to 815 tokens each. The first paid book corrects it.
OUTPUT_USUAL = {OCR: 350, HEADING: 300, HAN: 300, ALT: 450}
OUTPUT_EACH = {OCR: 20, HEADING: 60, HAN: 25, ALT: 0}
OFFLINE_PRICE = {
    'prompt': 5e-6,
    'completion': 25e-6,
}  # above every Gemini price on 2026-12-27; only a dry run may use it
CROP_DPI, HEADING_DPI = 300, 150
FRAME_COLOUR = (29, 78, 216)
LEAST_INK = 60  # of 255: the difference between the darkest and the lightest point of a crop that shows print
NO_FRAME = 'its place on the page was not found'
SHEET_WIDTH, SHEET_HEIGHT, CELL_WIDTH = 1200, 1000, 600
PICTURE_SIDE = 1600
PAGE_TEXT = 3000  # characters of the page's text sent beside a picture
OUT_FILES = {
    'verify_plan.json',
    'verify_shadow.json',
    'verify_shadow_summary.md',
    'manifest.json',
    'spend_ledger.jsonl',
    'replies.jsonl',
    'crops',
    '.verify.lock',
}
CROP_NAME = re.compile(r'[0-9a-f]{64}\.(png|jpg)(\.tmp)?')
CAMPAIGN_START = b'{"event": "open", "campaign": '  # how a campaign ledger begins
RELEASED = {'400', '401', '403', '404', '422'}  # OpenRouter's refusals before a model is asked: nothing is charged
Transport = Callable[[dict[str, Any]], dict[str, Any]]


# ---------------------------------------------------------------- the run, read only


def load(path: str) -> Any:
    """A JSON file, or None when it isn't there."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise VerifierError(f"{os.path.basename(path)} of the run can't be read ({type(error).__name__})") from error


def sha256_file(path: str) -> str:
    """The SHA-256 of a file."""
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def order_models(record: dict[str, Any]) -> list[str]:
    """The models behind the work order: the call that made it, also when this run used a saved reply, and any later request with a model
    of its own. [] when nothing says which."""
    run = record.get('run') or {}
    if run.get('no_model'):
        return []
    names = [(record.get('ai_call') or {}).get('model'), (run.get('original_call') or {}).get('model')]
    if not run.get('response_from'):
        names.append(run.get('model'))
    later = [run.get('figure_passes'), run.get('more_passes'), *(run.get('passes') or [])]
    names += [entry.get('model') for entry in later if isinstance(entry, dict)]
    return sorted({name for name in names if name})


def form_models(run: dict[str, Any]) -> dict[str, list[str]]:
    """{form key: the models behind its language answer}. An answer kept from an earlier try has that try's model, one that a request brought
    has the request's, and any other could be from each model that the record names."""
    named = [run.get('model'), run.get('carried_model'), *(run.get('earlier_models') or [])]
    asked: dict[str, set[str | None]] = {}
    for request in run.get('requests') or []:
        if isinstance(request, dict) and not request.get('error'):
            for key in (request.get('id_keys') or {}).values():
                asked.setdefault(key, set()).add(request.get('model') or run.get('model'))
    older = {
        key: entry
        for key, entry in (run.get('older_answers') or {}).items()
        if isinstance(entry, dict) and entry.get('used')
    }
    out = {}
    for key in {*(run.get('decisions') or {}), *asked, *older}:
        models = {older[key].get('model')} if key in older else asked.get(key) or set(named) - {None}
        out[key] = sorted(str(model or 'unknown') for model in models)
    return out


def page_models(record: dict[str, Any], order: dict[str, Any]) -> dict[int, str | None]:
    """{page: the model that read the whole page}, for the pages an AI read before the work order was made. None where the record doesn't
    say it for sure, also for a reading in the work order that the record of the readings doesn't have."""
    run = record.get('page_reads') or {}
    out: dict[int, str | None] = {
        row['page']: None for row in verifier.dicts(order.get('page_readings')) if type(row.get('page')) is int
    }
    for row in verifier.dicts(run.get('pages')):
        if type(row.get('page')) is int:
            out[row['page']] = row.get('model') or reader_of(run, 'cjk' if row.get('kind') == 'cjk' else 'haw')
    return out


def reader_of(run: dict[str, Any], kind: str) -> str | None:
    """The one model that read all pages of a kind. The run's own `model` is the Hawaiian pages' when there are any, never proof for a
    Chinese, Japanese or Korean page. None when the kind has no entry, or when several models had a part."""
    models = run.get('models')
    entry = models.get(kind) if isinstance(models, dict) else run if kind == 'haw' else None
    if not isinstance(entry, dict) or entry.get('earlier_models'):
        return None
    return entry.get('model')


def refused_targets(applied: dict[str, Any]) -> set[str]:
    """The tags and pages of the decisions that apply.py refused, such as an alt text that repeats the page's words."""
    out = {str(row.get('obj')) for row in applied.get('alt_refused_copied_text') or []}
    for row in [*(applied.get('rejected') or []), *(applied.get('failed') or [])]:
        words = str(row.get('op') or '') if isinstance(row, dict) else ''
        out |= set(re.findall(r'(?<!\d)\d+ \d+(?!\d)', words)) | set(re.findall(r'page_figures PDF (\d+)', words))
    return out


def whole_pages(order: dict[str, Any], readers: dict[int, str | None]) -> set[int]:
    """The pages read or corrected as a whole: a single word's correction works differently there."""
    rows = [*verifier.dicts(order.get('page_readings')), *verifier.dicts(order.get('ocr_corrections'))]
    return {row['page'] for row in rows if type(row.get('page')) is int} | set(readers)


def prompts_of(record: dict[str, Any]) -> dict[str, Any]:
    """The prompts behind the first answers, by name and SHA-256."""
    run, language = record.get('run') or {}, record.get('language_run') or {}
    return {
        'work_order': [run.get('prompt_file'), run.get('prompt_sha256')],
        'language': [language.get('prompt_file'), language.get('prompt_sha256')],
    }


def load_run(run_dir: str, pdf: str | None = None) -> dict[str, Any]:
    """A finished run's record, audit and AI answers, and the PDF they are about. Opens files for reading only."""
    from review import sessions

    record = load(os.path.join(run_dir, 'record.json'))
    if not isinstance(record, dict):
        raise VerifierError('this is not the folder of a finished run: it has no record.json')
    audit = os.path.join(run_dir, 'reviews', '_audit')
    digest = load(os.path.join(audit, 'digest.json'))
    order = sessions.ai_order(record)
    if not isinstance(digest, dict) or not order:
        raise VerifierError("the run has no audit, or the AI's own answers were not kept")
    want = (digest.get('source') or {}).get('sha256')
    ordered = (order.get('source') or {}).get('sha256')
    if not want or (ordered and ordered != want):
        raise VerifierError("the AI's answers and the audit are about different PDFs")
    path = pdf or os.path.join(run_dir, '_intake', 'intake.pdf')
    if not os.path.isfile(path):
        raise VerifierError('the PDF that the run read is not in its folder. Name it with --pdf')
    if sha256_file(path) != want:
        raise VerifierError('the PDF is not the one that the run read (another SHA-256)')
    language, applied, readers = record.get('language_run') or {}, record.get('apply') or {}, page_models(record, order)
    return {
        'pdf': path,
        'digest': digest,
        'order': order,
        'final': record.get('workorder'),
        'prompts': prompts_of(record),
        'lines': load(os.path.join(audit, 'heading_lines.json')),
        'applied': applied.get('headings'),
        'refused': refused_targets(applied),
        'quotes': {str(row.get('obj')) for row in applied.get('alt_quotes_page_text') or []},
        'language_status': record.get('language_status'),
        'order_models': order_models(record),
        'form_models': form_models(language),
        'local_forms': set(language.get('local') or {}),
        'page_models': readers,
        'whole_pages': whole_pages(order, readers),
        'hashes': {
            'read_pdf_sha256': want,
            'original_pdf_sha256': (record.get('document') or {}).get('sha256') or want,
            'decisions_sha256': verifier.digest_of(order),
            'digest_sha256': sha256_file(os.path.join(audit, 'digest.json')),
            'record_sha256': sha256_file(os.path.join(run_dir, 'record.json')),
        },
    }


# ---------------------------------------------------------------- how the headings are printed


class PagesByPlace:
    """The pages by their place in the book, as lib/flatgroups.py asks for them."""

    def __init__(self, reader: 'PageReader') -> None:
        self.reader = reader

    def __getitem__(self, place: int) -> Any:
        return self.reader.get([place + 1])[place + 1]


class PageReader:
    """lib/plpages.py's pages of a PDF, each read once and from the PDF itself. A copy of a few pages would be quicker, but it numbers the
    content streams anew, and a tag that names a stream by its number would then find no letters."""

    def __init__(self, path: str, count: int) -> None:
        self.path, self.count, self.read = path, count, {}

    def get(self, wanted: Any) -> dict[int, Any]:
        """The pages asked for, with all that were read before."""
        missing = sorted(
            {page for page in wanted if type(page) is int and 1 <= page <= self.count and page not in self.read}
        )
        if missing:
            self.read.update(zip(missing, pagework.each(plpages.reading, (self.path,), missing), strict=True))
        return self.read


def add_looks(book: dict[str, Any]) -> None:
    """Adds `looks` (how each heading is printed), `heading_boxes` (where it stands, with the headings joined to it) and `contents` (the
    lines of the contents pages) to the book. A heading whose letters don't spell its words gets no box."""
    import pikepdf

    from lib import flatgroups, pikeloops  # noqa: F401

    rows = [row for row in verifier.applied_headings(book)['rows'] if row['now']]
    with pikepdf.open(book['pdf']) as pdf:
        reader = PageReader(book['pdf'], len(pdf.pages))
        tree = flatgroups.Tree(
            pdf, PagesByPlace(reader), {page.obj.objgen[0]: n for n, page in enumerate(pdf.pages, 1)}
        )
        runs = {}
        for obj in [obj for row in rows for obj in row['parts']]:
            with contextlib.suppress(Exception):  # a tag that isn't there any more: its print stays unknown
                runs[obj] = c2groups._runs(tree, obj)
        pages = reader.get({page for parts in runs.values() for page, *_ in parts})
        looks, boxes = {}, {}
        for row in rows:
            chars = {
                obj: [
                    (page, char)
                    for page, stream, mcid in runs.get(obj, [])
                    if page in pages
                    for char in tree._chars(page, stream, mcid)
                ]
                for obj in row['parts']
            }
            looks[row['obj']] = rankgroups.look([char for _, char in chars[row['obj']]])
            letters = [
                char
                for obj in row['parts']
                for page, char in chars[obj]
                if page == row['page'] and char['text'].strip()
            ]
            if letters and spelled(letters, row['whole']):
                boxes[row['obj']] = c2groups._on(pages[row['page']], c2groups._around(letters))
        book['contents'] = c2groups.contents(book['order'], reader.get, rankgroups.scanned(book['digest']))
    book['looks'], book['heading_boxes'] = looks, boxes


def spelled(letters: list[dict[str, Any]], words: str) -> bool:
    """The letters found are those of the heading, in any order: a frame around a part of it would point at the wrong thing."""
    found = collections.Counter(verifier.key_of(''.join(char['text'] for char in letters)))
    return found == collections.Counter(verifier.key_of(words))


# ---------------------------------------------------------------- what the second model is shown


def picture(image: Any, kind: str) -> dict[str, Any]:
    """A picture ready to send, with its SHA-256. Print is kept without loss, photographs and pages as JPEG."""
    out = io.BytesIO()
    if kind == 'png':
        image.save(out, 'PNG', optimize=True)
    else:
        image.convert('RGB').save(out, 'JPEG', quality=90)
    data = out.getvalue()
    mime = 'image/png' if kind == 'png' else 'image/jpeg'
    return {
        'sha256': hashlib.sha256(data).hexdigest(),
        'data': data,
        'type': kind,
        'url': f'data:{mime};base64,{base64.b64encode(data).decode()}',
    }


def render(document: Any, page: int, scale: float) -> Any:
    """A page drawn as printed."""
    sheet = document[page - 1]
    bitmap = sheet.render(scale=scale)
    try:
        return bitmap.to_pil().convert('RGB')
    finally:
        bitmap.close()
        sheet.close()


def contact_sheets(crops: list[Any]) -> list[dict[str, Any]]:
    """The crops of one word on numbered sheets, never made larger, and smaller only when one is wider than a sheet."""
    from PIL import Image, ImageDraw, ImageFont

    label = 60
    font = ImageFont.load_default(size=22)
    widest = max(crop.width for crop in crops) + label + 10
    columns = 1 if widest > CELL_WIDTH or len(crops) == 1 else 2
    width = SHEET_WIDTH if widest > CELL_WIDTH else columns * CELL_WIDTH
    cells = []
    for crop in crops:
        if crop.width > width - label - 10:
            crop = crop.resize((width - label - 10, max(1, crop.height * (width - label - 10) // crop.width)))
        cells.append(crop)
    sheets, at = [], 0
    while at < len(cells):
        placed, x, y, first = [], 0, 0, at
        while at < len(cells):
            height = max(cells[at].height, 30) + 16
            if y and y + height > SHEET_HEIGHT:
                if x + 2 * (width // columns) > width:
                    break
                x, y = x + width // columns, 0
            placed.append((at, x, y))
            y += height
            at += 1
        tall = max(top + max(cells[n].height, 30) + 16 for n, _, top in placed)
        sheet = Image.new('RGB', (width, tall), 'white')
        draw = ImageDraw.Draw(sheet)
        for n, left, top in placed:
            draw.text((left + 4, top + 8), str(n + 1), fill='black', font=font)
            sheet.paste(cells[n], (left + label, top + 8))
        sheets.append({**picture(sheet, 'png'), 'first': first + 1, 'last': at})
    return sheets


def show_ocr(items: list[dict[str, Any]], book: dict[str, Any], document: Any) -> list[dict[str, Any]]:
    """A 300-dpi crop of every place of each word. A word whose places can't all be told is left out: two models can't agree on what neither saw."""
    if not items:
        return []
    pages = dict(enumerate(plpages.Pages(book['pdf']).pages, 1))
    found, longer = c2groups.find_words([item['first']['ocr'] for item in items], pages, book['whole_pages'])
    left, wanted = [], {}
    for item in items:
        word, places = item['first']['ocr'], found.get(item['first']['ocr'], [])
        if word in longer:
            left.append(
                verifier.left_out(
                    OCR, item['target'], 'it also stands inside a longer word, or on a page read as a whole'
                )
            )
        elif len(places) != item['first']['count']:
            left.append(verifier.left_out(OCR, item['target'], 'not all of its places were found'))
        else:
            for n, (page, box) in enumerate(places):
                wanted.setdefault(page, []).append((item, n, box))
            item['crops'] = [None] * len(places)
            item['cut'] = [None] * len(places)
            item['pages'] = sorted({page for page, _ in places})
    scale = CROP_DPI / 72
    for page, jobs in sorted(wanted.items()):  # one page drawn at a time: a scan of 300 pages never sits in memory
        drawn = render(document, page, scale)
        for item, n, (left_edge, top, right, bottom) in jobs:
            at = [
                max(0, int((left_edge - 4) * scale)),
                max(0, int((top - 3) * scale)),
                min(drawn.width, math.ceil((right + 4) * scale)),
                min(drawn.height, math.ceil((bottom + 3) * scale)),
            ]
            if at[2] - at[0] < 4 or at[3] - at[1] < 4:
                continue
            cut = drawn.crop(tuple(at))
            low, high = cut.convert('L').getextrema()
            if high - low < LEAST_INK:  # no print to read there
                continue
            item['cut'][n] = cut
            item['crops'][n] = {
                'n': n + 1,
                'page': page,
                'box_pt': [round(v, 2) for v in (left_edge, top, right, bottom)],
                'dpi': CROP_DPI,
                'sha256': hashlib.sha256(repr(cut.size).encode() + cut.tobytes()).hexdigest(),
            }
    for item in items:
        cuts = item.pop('cut', None)
        if cuts is None:
            continue
        if None in cuts:
            left.append(verifier.left_out(OCR, item['target'], 'a place could not be drawn, or shows no print'))
            continue
        item['images'] = contact_sheets(cuts)
        for crop in item['crops']:
            crop['sheet_sha256'] = next(
                sheet['sha256'] for sheet in item['images'] if sheet['first'] <= crop['n'] <= sheet['last']
            )
        item['ask'] = {'crops': len(cuts)}
    return left


def show_headings(items: list[dict[str, Any]], book: dict[str, Any], document: Any) -> list[dict[str, Any]]:
    """The part of the page around each heading, with the line framed. A heading whose place isn't known is left out: without the frame the
    second model would have to guess which line is meant."""
    from PIL import ImageDraw

    drawn, left = {}, []
    scale = HEADING_DPI / 72
    for item in sorted(items, key=lambda entry: entry['pages'][0]):
        page, box = item['pages'][0], book['heading_boxes'].get(item['target'])
        if not box:
            left.append(verifier.left_out(HEADING, item['target'], NO_FRAME))
            continue
        if page not in drawn:
            drawn = {page: render(document, page, scale)}
        whole = drawn[page]
        top, bottom = max(0, int((box[1] - 110) * scale)), min(whole.height, math.ceil((box[3] + 110) * scale))
        cut = whole.crop((0, top, whole.width, max(bottom, top + 4)))
        frame = [(box[0] - 4) * scale, (box[1] - 3) * scale - top, (box[2] + 4) * scale, (box[3] + 3) * scale - top]
        ImageDraw.Draw(cut).rectangle(frame, outline=FRAME_COLOUR, width=3)
        cut.thumbnail((PICTURE_SIDE, PICTURE_SIDE))
        item['images'] = [picture(cut, 'jpeg')]
        item['crops'] = [
            {
                'page': page,
                'box_pt': [round(v, 2) for v in box],
                'dpi': HEADING_DPI,
                'sha256': item['images'][0]['sha256'],
            }
        ]
    return left


def marks_the_form(place: dict[str, Any], words: dict[str, list[str]], form: str) -> bool:
    """The words that place_text() puts in brackets are the form itself, give or take punctuation at their ends. That the form stands somewhere
    near is not enough: the second model would be asked about another word."""
    marked = (
        ''.join((words.get(str(place['page'])) or [])[place['w0'] : place['w1'] + 1])
        if place.get('w0') is not None
        else ''
    )
    return re.sub(r'^\W+|\W+$', '', re.sub(r'\s+', '', marked)) == re.sub(r'^\W+|\W+$', '', re.sub(r'\s+', '', form))


def show_han(items: list[dict[str, Any]], book: dict[str, Any]) -> list[dict[str, Any]]:
    """The text around every place of each word, read again from the PDF: a run saves only the first. Nothing is cut out of a word's places."""
    if not items:
        return []
    import pikepdf

    from lib import langcands

    wanted = {page for item in items for page, _ in item['places']}
    with pikepdf.open(book['pdf']) as pdf:
        language = str(pdf.Root.get('/Lang', '') or '')
        found = langcands.book(plpages.Lazy(book['pdf']), pages=wanted, doc_lang=language, pdf=pdf)
    where = {}
    for place in found['places']:
        segments = place.get('segments') or [(place['mcid'], place['first'], place['last'])]
        where[place['page'], json.dumps([list(segment) for segment in segments])] = place
    left = []
    for item in items:
        texts = []
        for page, segments in item.pop('places'):
            place = where.get((page, json.dumps(segments)))
            texts.append(
                langreq.place_text(place, found['words'])
                if place and marks_the_form(place, found['words'], item['first']['form'])
                else ''
            )
        if all(texts):
            item['ask'] = {**item['ask'], 'places': [{'n': n, 'text': text} for n, text in enumerate(texts, 1)]}
        else:
            left.append(verifier.left_out(HAN, item['target'], 'the text around one of its places was not found'))
    return left


def holds_math(page: Any, box: list[float] | None) -> bool:
    """A letter inside the picture's box is set in a math font."""
    from lib import equations

    area = box or [0, 0, page.width, page.height]
    return any(
        equations.math_font(char.get('fontname'))
        for char in page.chars
        if area[0] <= (char['x0'] + char['x1']) / 2 <= area[2]
        and area[1] <= (char['top'] + char['bottom']) / 2 <= area[3]
    )


def show_alt(items: list[dict[str, Any]], book: dict[str, Any], document: Any) -> list[dict[str, Any]]:
    """Each picture with its caption, the text of its page and the draft. Blank pictures and math are left out."""
    left, lazy = [], plpages.Lazy(book['pdf']) if items else None
    for item in items:
        page = lazy.page(item['pages'][0])
        box, caption, captions = item.pop('box'), item.pop('caption'), item.pop('captions', [])
        if captions:
            caption = verifier.nearest_caption(
                box, caption, {text: verifier.place_of(page.chars, text) for text in captions}
            )
        area = box or page.vis
        area = [
            max(area[0], page.vis[0]),
            max(area[1], page.vis[1]),
            min(area[2], page.vis[2]),
            min(area[3], page.vis[3]),
        ]
        width, height = area[2] - area[0], area[3] - area[1]
        if width < 1 or height < 1:
            left.append(verifier.left_out(ALT, item['target'], 'it lies outside the page'))
            continue
        if holds_math(page, box):
            left.append(verifier.left_out(ALT, item['target'], 'it holds math'))
            continue
        scale = min(CROP_DPI / 72, PICTURE_SIDE / max(width, height), 5000 / max(page.width, page.height))
        whole = render(document, item['pages'][0], scale)
        edges = [area[0] - page.vis[0], area[1] - page.vis[1], area[2] - page.vis[0], area[3] - page.vis[1]]
        cut = whole.crop(
            (
                int(edges[0] * scale),
                int(edges[1] * scale),
                max(int(edges[0] * scale) + 1, math.ceil(edges[2] * scale)),
                max(int(edges[1] * scale) + 1, math.ceil(edges[3] * scale)),
            )
        )
        if all(low == high for low, high in cut.getextrema()):
            left.append(verifier.left_out(ALT, item['target'], 'the picture is blank'))
            continue
        item['images'] = [picture(cut, 'jpeg')]
        item['crops'] = [
            {
                'page': item['pages'][0],
                'box_pt': [round(v, 2) for v in area],
                'dpi': round(scale * 72),
                'sha256': item['images'][0]['sha256'],
            }
        ]
        sheet = document[item['pages'][0] - 1]
        words = ' '.join(sheet.get_textpage().get_text_range().split())
        item['ask'] = {'caption': caption, 'text_of_the_page': words[:PAGE_TEXT], **item['ask']}
    if lazy:
        lazy.close()
    return left


def prepare(book: dict[str, Any], verify_model: str, categories: tuple[str, ...]) -> dict[str, Any]:
    """The list of items with all they show, and the requests. Sends nothing."""
    import pypdfium2 as pdfium

    from lib import pdfium_fix  # noqa: F401

    if HEADING in categories:
        add_looks(book)
    chosen = verifier.select(book, categories)
    items = verifier.with_origin(chosen['items'], verify_model, book['page_models'])
    asked = {kind: [item for item in items if item['kind'] == kind and not item['skipped']] for kind in verifier.KINDS}
    document = pdfium.PdfDocument(book['pdf'])
    try:
        left = show_ocr(asked[OCR], book, document) + show_han(asked[HAN], book) + show_alt(asked[ALT], book, document)
        left += show_headings(asked[HEADING], book, document)
    finally:
        document.close()
    gone = {(row['kind'], row['target']) for row in left}
    items = [item for item in items if (item['kind'], item['target']) not in gone]
    for item in items:
        item['input_sha256'] = None if item['skipped'] else verifier.input_sha256(item)
    requests = verifier.requests_of(items)
    for request in requests:
        if request['kind'] == HEADING:
            request['looks'] = verifier.look_table(book, {item['target'] for item in request['items']})
    return {
        'items': items,
        'excluded': chosen['excluded'] + left,
        'not_covered': chosen['not_covered'],
        'unavailable': chosen['unavailable'],
        'requests': requests,
    }


# ---------------------------------------------------------------- the price


def fetch_catalog() -> list[dict[str, Any]]:
    """OpenRouter's public list of models. No key is sent and nothing is charged."""
    with urllib.request.urlopen(CATALOG_URL, timeout=30) as reply:
        return json.load(reply)['data']


def number(value: Any) -> float:
    """A price as a number; a price that is no plain amount can't bound anything."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        amount = math.nan
    if not math.isfinite(amount) or amount < 0:
        raise VerifierError("OpenRouter lists no fixed price for this model, so its cost can't be limited")
    return amount


def price_of(entry: dict[str, Any], picture_tokens: int) -> dict[str, float]:
    """USD per input token, per output token, per request and per picture, each at the highest the list names. A picture's listed price can be
    meant per token or per picture; the bound covers both at once."""
    listed = [
        row
        for row in [entry.get('pricing'), *((entry.get('pricing') or {}).get('overrides') or [])]
        if isinstance(row, dict)
    ]
    most = {
        name: max([number(row[name]) for row in listed if row.get(name) is not None], default=None)
        for name in ('prompt', 'completion', 'internal_reasoning', 'image', 'request')
    }
    if not most['prompt'] or not most['completion']:
        raise VerifierError("OpenRouter lists no price for this model, so its cost can't be limited")
    image = most['image'] or 0.0
    return {
        'prompt': most['prompt'],
        'completion': max(most['completion'], most['internal_reasoning'] or 0.0),
        'request': most['request'] or 0.0,
        'picture': picture_tokens * max(most['prompt'], image) + image,
    }


def picture_tokens(model: str) -> int | None:
    """The most tokens one picture can take, or None when no source says it."""
    return next((tokens for start, tokens in IMAGE_TOKENS_MOST.items() if model.startswith(start)), None)


def model_entry(model: str, catalog: list[dict[str, Any]] | None, needs_pictures: bool) -> dict[str, Any]:
    """{'price', 'parameters', 'slugs', 'most_output', 'context', 'source'} of the model. catalog None: offline, with a price above every
    Gemini's (a dry run only)."""
    tokens = picture_tokens(model)
    if needs_pictures and tokens is None:
        raise VerifierError(
            f"how many tokens {model} counts for a picture is not known, so its cost can't be limited. "
            f'Leave out the kinds with pictures (--categories {HAN})'
        )
    if catalog is None:
        price = price_of({'pricing': OFFLINE_PRICE}, tokens or 0)
        return {
            'price': price,
            'parameters': [],
            'slugs': [model],
            'most_output': None,
            'context': None,
            'source': 'assumed (OpenRouter not reached)',
        }
    entry = next((row for row in catalog if row.get('id') == model), None)
    if entry is None:
        raise VerifierError(f'"{model}" is not on OpenRouter')
    if needs_pictures and 'image' not in ((entry.get('architecture') or {}).get('input_modalities') or []):
        raise VerifierError(f"{model} can't take pictures")
    most, parameters = (
        (entry.get('top_provider') or {}).get('max_completion_tokens'),
        entry.get('supported_parameters') or [],
    )
    if type(most) is not int or type(entry.get('context_length')) is not int or 'max_tokens' not in parameters:
        raise VerifierError(
            f"OpenRouter does not say how long an answer of {model} can be, so its cost can't be limited"
        )
    return {
        'price': price_of(entry, tokens or 0),
        'parameters': parameters,
        'slugs': sorted({model, entry.get('canonical_slug') or model}),
        'most_output': most,
        'context': entry['context_length'],
        'source': 'openrouter /models',
    }


def answer_room(request: dict[str, Any]) -> int:
    """max_tokens of a request."""
    places = (
        len(request['items'][0]['crops'])
        if request['kind'] == OCR
        else len(request['items'][0]['ask'].get('places') or [])
    )
    return MAX_TOKENS + PLACE_TOKENS * places


def settings_of(model: str, entry: dict[str, Any]) -> dict[str, Any]:
    """What every request of a model is sent with, besides its words, its room for the answer and the price limit. The provider settings are
    never relaxed: with require_parameters no provider may drop the limit on the answer without a word. No temperature is sent. These settings
    are part of each question's fingerprint, so a folder whose questions were sent with a temperature is refused (check_history)."""
    out = {
        'model': model,
        'usage': {'include': True},
        'provider': {'data_collection': 'deny', 'allow_fallbacks': False, 'require_parameters': True},
    }
    if 'reasoning' in entry['parameters']:
        out['reasoning'] = {'effort': 'low'}
    if 'response_format' in entry['parameters']:
        out['response_format'] = {'type': 'json_object'}
    return out


def request_body(request: dict[str, Any], model: str, entry: dict[str, Any]) -> dict[str, Any]:
    """The request as sent. max_price: USD per million tokens, per request and per picture; OpenRouter refuses a dearer provider."""
    price, settings = entry['price'], settings_of(model, entry)
    limit = {
        'prompt': round(price['prompt'] * PRICE_ROOM * 1e6, 6),
        'completion': round(price['completion'] * PRICE_ROOM * 1e6, 6),
        'request': round(price['request'] * PRICE_ROOM, 9),
        'image': round(price['picture'] * PRICE_ROOM, 9),
    }
    return {
        **settings,
        'provider': {**settings['provider'], 'max_price': limit},
        'messages': verifier.messages(request),
        'max_tokens': answer_room(request),
    }


def words_of(body: dict[str, Any]) -> tuple[str, int]:
    """(all text of a request, how many pictures it holds)."""
    system, user = body['messages'][0]['content'], body['messages'][1]['content']
    texts = [part['text'] for part in user if part['type'] == 'text']
    return '\n'.join([system, *texts]), sum(part['type'] == 'image_url' for part in user)


def most_input(body: dict[str, Any]) -> tuple[int, int]:
    """(the most tokens of a request's words, how many pictures it holds). A token is at least one byte, and all that is sent except the
    pictures is counted, settings too."""
    blank = [
        {
            **message,
            'content': message['content']
            if isinstance(message['content'], str)
            else [{'type': 'image_url'} if part['type'] == 'image_url' else part for part in message['content']],
        }
        for message in body['messages']
    ]
    return len(json.dumps({**body, 'messages': blank}, ensure_ascii=False).encode('utf-8')) + CHAT_TOKENS, words_of(
        body
    )[1]


def own_account_rate(model: str) -> float:
    """How many times the listed price a model can cost when the key bills your own account with the provider."""
    return max((rate for start, rate in OWN_ACCOUNT_RATE.items() if model.startswith(start)), default=1.0)


def highest_cost(body: dict[str, Any], entry: dict[str, Any]) -> float:
    """What a request can cost at the very most, if the provider keeps to max_tokens."""
    tokens, pictures = most_input(body)
    price = entry['price']
    listed = (
        tokens * price['prompt']
        + body['max_tokens'] * price['completion']
        + price['request']
        + pictures * price['picture']
    )
    return listed * own_account_rate(body['model']) * PRICE_ROOM * FEE_ROOM


def check_request(body: dict[str, Any], entry: dict[str, Any], highest_usd: float) -> None:
    """The last look before a request is sent: its answer and its size fit the model, and it is the request whose cost was worked out."""
    tokens, pictures = most_input(body)
    if entry['most_output'] is not None and body['max_tokens'] > entry['most_output']:
        raise VerifierError(
            f"{body['model']} can't write {body['max_tokens']:,} tokens, which one of the requests may need"
        )
    tokens += pictures * (picture_tokens(body['model']) or 0) + body['max_tokens']
    if entry['context'] is not None and tokens > entry['context']:
        raise VerifierError('a request is longer than the model can take')
    if len(json.dumps(body, ensure_ascii=False).encode('utf-8')) > MOST_BYTES:
        raise VerifierError('a request is larger than OpenRouter can be sent')
    if highest_cost(body, entry) > highest_usd:
        raise VerifierError('a request is not the one whose cost was worked out')


def expected_cost(request: dict[str, Any], body: dict[str, Any], entry: dict[str, Any]) -> float:
    """What a request will probably cost. An estimate, never a limit."""
    text, pictures = words_of(body)
    price, kind = entry['price'], request['kind']
    entries = len(request['items']) if kind == HEADING else (body['max_tokens'] - MAX_TOKENS) // PLACE_TOKENS
    tokens = langreq.tokens(text) + pictures * IMAGE_TOKENS_USUAL
    output = OUTPUT_USUAL[kind] + OUTPUT_EACH[kind] * entries
    return tokens * price['prompt'] + output * price['completion'] + price['request']


def plan(prepared: dict[str, Any], model: str, entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Every request with its body, its fingerprint (what is asked, not today's price) and its costs."""
    out = []
    for request in prepared['requests']:
        body = request_body(request, model, entry)
        key = verifier.digest_of([settings_of(model, entry), body['messages'], body['max_tokens']])
        check_request(body, entry, highest_cost(body, entry))
        out.append(
            {
                **request,
                'body': body,
                'sha256': key,
                'highest_usd': highest_cost(body, entry),
                'expected_usd': expected_cost(request, body, entry),
            }
        )
    return out


# ---------------------------------------------------------------- this script's own files


def open_own(path: str, create: bool = True, fresh: bool = False) -> BinaryIO:
    """A file of this script, open for reading and writing and never cut short. A link, also a second name of the same file (hard link), is
    refused once the file is open and before a byte is written: it could lead into a run. FileNotFoundError with create False."""
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_CREAT if create else 0) | (os.O_EXCL if fresh else 0)
    try:
        number_of = os.open(path, flags, 0o600)
    except FileNotFoundError:
        raise
    except OSError as error:
        raise VerifierError(
            f"{os.path.basename(path)} is a link or can't be opened. Nothing was written to it"
        ) from error
    state = os.fstat(number_of)
    if not stat.S_ISREG(state.st_mode) or state.st_nlink != 1:
        os.close(number_of)
        raise VerifierError(f'{os.path.basename(path)} is a link or no ordinary file. Nothing was written to it')
    return os.fdopen(number_of, 'r+b')


def read_own(path: str) -> bytes:
    """What such a file holds, or b'' when it isn't there."""
    try:
        with open_own(path, create=False) as f:
            return f.read()
    except FileNotFoundError:
        return b''


def write_own(path: str, data: bytes) -> None:
    """Such a file, written whole or not at all."""
    clear_stale(path + '.tmp')
    with open_own(path + '.tmp', fresh=True) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    read_own(path)  # refuses a link in the place it is about to take
    os.replace(path + '.tmp', path)


def write_json(path: str, value: Any) -> None:
    """A JSON file, in one step."""
    write_own(path, (json.dumps(value, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))


def clear_stale(path: str) -> None:
    """Removes the half-written copy that a killed start left. A link there is refused."""
    try:
        open_own(path, create=False).close()
    except FileNotFoundError:
        return
    os.unlink(path)


def rows_in(f: BinaryIO, name: str) -> list[dict[str, Any]]:
    """The lines of an open file of lines. A last line that a crash cut off is taken out: it was never acted on."""
    f.seek(0)
    data = f.read()
    whole = data[: data.rfind(b'\n') + 1]
    try:
        rows = [json.loads(line) for line in whole.decode('utf-8').split('\n') if line]
    except ValueError as error:
        raise VerifierError(f"{name} can't be read, so what was spent is not known") from error
    if not all(isinstance(row, dict) for row in rows):
        raise VerifierError(f"{name} can't be read, so what was spent is not known")
    if whole != data:
        f.truncate(len(whole))
    return rows


def add_row(f: BinaryIO, row: dict[str, Any]) -> None:
    """One line at the end of an open file, on the disk before this returns."""
    f.seek(0, os.SEEK_END)
    f.write((json.dumps(row, ensure_ascii=False) + '\n').encode('utf-8'))
    f.flush()
    os.fsync(f.fileno())


def own_rows(path: str) -> list[dict[str, Any]]:
    """The lines of a file of lines, [] when it isn't there."""
    try:
        with open_own(path, create=False) as f:
            return rows_in(f, os.path.basename(path))
    except FileNotFoundError:
        return []


def append_own(path: str, row: dict[str, Any]) -> None:
    """One line added to a file of lines."""
    with open_own(path) as f:
        add_row(f, row)


# ---------------------------------------------------------------- the money spent


class NoRoom(Exception):
    """A limit has no room for the next request. The message is the word for `stopped`."""


def amount_ok(value: Any) -> bool:
    """A real amount of money: a number, not negative and not endless."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def charge(usage: Any) -> float | None:
    """What a reply cost; None when that is not known for sure, and then the whole hold stays. Not known are: no plain amount, a charge of 0
    (none of these models is free), a reply that doesn't say whose account was billed (`is_byok` true or false), and a bill to the
    provider's own account (BYOK) without the provider's charge, or with one of 0. OpenRouter's fee alone is not the cost."""
    if not isinstance(usage, dict):
        return None
    fee = costs.reply_cost({**usage, 'is_byok': False})  # what OpenRouter itself charged, without a provider's own bill
    if not amount_ok(fee):
        return None
    details = usage.get('cost_details')
    upstream, own_account = (
        details.get('upstream_inference_cost') if isinstance(details, dict) else None,
        usage.get('is_byok'),
    )
    if not isinstance(own_account, bool):
        return None
    if own_account and not (amount_ok(upstream) and upstream > 0):
        return None
    cost = costs.reply_cost(usage)
    return float(cost) if amount_ok(cost) and cost > 0 else None


def tally(rows: list[dict[str, Any]], name: str) -> tuple[dict[Any, dict[str, Any]], dict[Any, float]]:
    """({id: the hold still open}, {id: what a settled one cost}). A history that doesn't add up is refused: a settlement without its hold, a
    second one, or a line this script didn't write."""
    holds, settled = {}, {}
    for row in rows:
        event, mark = row.get('event'), row.get('id')
        if event == 'limit':
            continue
        known = mark in holds or mark in settled
        if (
            not amount_ok(row.get('usd'))
            or type(mark) not in (int, str)
            or event not in ('hold', 'settle')
            or known is (event == 'hold')
            or (event == 'settle' and mark in settled)
        ):
            raise VerifierError(f"{name} doesn't add up, so what was spent is not known")
        if event == 'hold':
            holds[mark] = row
        else:
            settled[mark] = row['usd']
            del holds[mark]
    return holds, settled


def allowed(stored: float, asked: float | None) -> float:
    """The limit of this start: the one that was set first, or a lower one. A higher one is never taken over by itself."""
    if not amount_ok(stored):
        raise VerifierError("the limit that was set first can't be read")
    if asked is not None and asked > stored:
        raise VerifierError(f"the limit was set to ${stored:.2f} and can't be raised to ${asked:.2f} by a new start")
    return stored if asked is None else asked


class Campaign:
    """One limit for several folders, models and processes: a file of holds and costs that each of them locks, reads again and adds to for
    every request. Its limit is never raised."""

    def __init__(self, path: str, asked: float | None, known: str | None) -> None:
        self.path, self.identity = path, known
        if known is None and asked is not None:
            self.start(asked)
        with self.locked() as (_, header, _):
            self.identity = header['campaign']
            self.limit = allowed(header.get('limit_usd'), asked)

    def start(self, asked: float) -> None:
        """Makes the file with its first line, or leaves a campaign that is there as it is. The only place that ever creates it."""
        with open_own(self.path) as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            first = f.readline()
            if first and not first.startswith(CAMPAIGN_START):
                raise VerifierError(
                    '--campaign-ledger names a file that is no campaign ledger. Nothing was written to it'
                )
            if not first.endswith(b'\n'):  # new, or a crash cut its first line off
                f.truncate(0)
                add_row(f, {'event': 'open', 'campaign': uuid.uuid4().hex, 'limit_usd': asked})

    @contextlib.contextmanager
    def locked(self) -> Iterator[tuple[BinaryIO, dict[str, Any], list[dict[str, Any]]]]:
        """(the file, its first line, its other lines), for this process alone. Never creates the file: one that is gone, or that is another
        campaign's by now, is refused each time, and nothing is written to it."""
        try:
            f = open_own(self.path, create=False)
        except FileNotFoundError as error:
            raise VerifierError(
                'there is no campaign ledger at this place. A new one needs --campaign-max-usd. If it was moved, put it back: what was '
                'spent is known only from it'
            ) from error
        with f:
            fcntl.flock(f, fcntl.LOCK_EX)
            first = f.readline()
            if not first.startswith(CAMPAIGN_START) or not first.endswith(b'\n'):
                raise VerifierError('the campaign ledger has lost its first line, so what was spent is not known')
            header, *rows = rows_in(f, 'the campaign ledger')
            if not header['campaign'] or self.identity not in (None, header['campaign']):
                raise VerifierError('this is not the campaign ledger that the folder was started with')
            tally(rows, 'the campaign ledger')
            yield f, header, rows

    def committed(self) -> float:
        """All that is spent, and all that may still have been spent, by everyone."""
        with self.locked() as (_, _, rows):
            holds, settled = tally(rows, 'the campaign ledger')
        return sum(row['usd'] for row in holds.values()) + sum(settled.values())

    def reserve(self, mark: str, key: str, usd: float) -> None:
        """Holds the highest cost of the request `key`, or raises NoRoom. Nobody else can hold anything between the look and the hold."""
        with self.locked() as (f, _, rows):
            holds, settled = tally(rows, 'the campaign ledger')
            if sum(row['usd'] for row in holds.values()) + sum(settled.values()) + usd > self.limit:
                raise NoRoom('campaign cap')
            row = {'event': 'hold', 'id': mark, 'request_sha256': key, 'usd': usd}
            tally([*rows, row], 'the campaign ledger')
            add_row(f, row)

    def settle(self, mark: str, usd: float) -> None:
        """The cost takes the place of the hold."""
        with self.locked() as (f, _, rows):
            row = {'event': 'settle', 'id': mark, 'usd': usd}
            tally([*rows, row], 'the campaign ledger')
            add_row(f, row)

    def agree_with(
        self, experiment: str, holds: dict[int, dict[str, Any]], settled: dict[int, float]
    ) -> list[dict[str, Any]]:
        """Brings the campaign's lines up to one folder's after a crash between the two, and returns the holds that the folder lacks, for it to
        take over. Such a hold is never freed: its request may have been sent, when the folder is an older copy. A cost that the folder lacks
        proves that it is one, and is refused."""
        with self.locked() as (_, _, rows):
            mine, done = tally(rows, 'the campaign ledger')
        start = f'{experiment}:'
        open_here = {int(mark.removeprefix(start)): row for mark, row in mine.items() if mark.startswith(start)}
        paid_here = {int(mark.removeprefix(start)): usd for mark, usd in done.items() if mark.startswith(start)}
        if (set(holds) | set(settled)) - set(open_here) - set(paid_here):
            raise VerifierError('the campaign ledger lacks requests of this folder, so what was spent is not known')
        if any(settled.get(number_of) != usd for number_of, usd in paid_here.items()):
            raise VerifierError(
                'this folder is an older copy: the campaign ledger knows costs that it lacks. Use the newest copy of the folder'
            )
        for number_of in sorted(set(open_here) & set(settled)):
            self.settle(f'{start}{number_of}', settled[number_of])
        return [
            {**open_here[number_of], 'id': number_of}
            for number_of in sorted(set(open_here) - set(holds) - set(settled))
        ]


class Ledger:
    """The money of one folder: one book, one second model and one frozen list of questions, in a file that outlives a crash. Each hold is on
    the disk before its request is sent, here and in the campaign's ledger."""

    def __init__(
        self,
        path: str,
        asked: float | None,
        owner: dict[str, str],
        raise_from: float | None = None,
        campaign: Campaign | None = None,
    ) -> None:
        self.path, self.campaign, self.lock = path, campaign, threading.Lock()
        rows = own_rows(path)
        if not rows:
            if raise_from is not None:
                raise VerifierError('--raise-from is for a folder that was started before')
            rows = [
                {
                    'event': 'open',
                    'owner': owner,
                    'experiment': uuid.uuid4().hex,
                    'limit_usd': DEFAULT_MAX_USD if asked is None else asked,
                    'campaign': campaign.identity if campaign else None,
                }
            ]
            append_own(path, rows[0])
        first = rows[0]
        if first.get('event') != 'open' or not first.get('experiment') or first.get('owner') != owner:
            raise VerifierError(
                'this folder was started with another book, another second model or other questions. Its money and its replies belong '
                'to those'
            )
        if first.get('campaign') != (campaign.identity if campaign else None):
            raise VerifierError(
                'this folder was started with another campaign ledger, or without one. Name the same one'
            )
        self.experiment = first['experiment']
        self.holds, self.settled = tally(rows[1:], 'the ledger')
        stored = [first.get('limit_usd'), *[row.get('to_usd') for row in rows if row.get('event') == 'limit']][-1]
        self.keys = {row['id']: row.get('request_sha256') for row in rows if row.get('event') == 'hold'}
        if raise_from is not None and asked is not None and raise_from == stored and asked > stored:
            append_own(path, {'event': 'limit', 'from_usd': stored, 'to_usd': asked})
            stored = asked
        elif raise_from is not None:
            raise VerifierError(
                f'--raise-from must name the limit that was set, ${stored:.2f}, and --max-usd a higher one'
            )
        self.limit = allowed(stored, asked)
        for row in campaign.agree_with(self.experiment, self.holds, self.settled) if campaign else []:
            append_own(path, row)
            self.holds[row['id']], self.keys[row['id']] = row, row.get('request_sha256')
        self.last = max(self.keys, default=0)  # a number is never used twice

    def spent(self) -> float:
        """What the settled requests cost."""
        return sum(self.settled.values())

    def held(self) -> float:
        """What the others may have cost at the most."""
        return sum(row['usd'] for row in self.holds.values())

    def unresolved(self) -> set[str]:
        """The requests that were sent, or may have been, and whose cost is not known."""
        return {self.keys[mark] for mark in self.holds}

    def reserve(self, key: str, usd: float) -> int:
        """Holds the highest cost of a request in both ledgers, or raises NoRoom. One locked step."""
        with self.lock:
            if not amount_ok(usd) or self.spent() + self.held() + usd > self.limit:
                raise NoRoom('cap')
            mark = self.last + 1
            if self.campaign:
                self.campaign.reserve(f'{self.experiment}:{mark}', key, usd)
            row = {'event': 'hold', 'id': mark, 'request_sha256': key, 'usd': usd}
            append_own(self.path, row)
            self.holds[mark], self.keys[mark], self.last = row, key, mark
            return mark

    def settle(self, mark: int, usd: float | None) -> None:
        """The cost takes the place of the hold, once. A cost that is not known (None) leaves the hold as it is."""
        if usd is None:
            return
        with self.lock:
            if mark not in self.holds:
                raise VerifierError("a request can't be settled twice")
            append_own(self.path, {'event': 'settle', 'id': mark, 'usd': usd})
            del self.holds[mark]
            self.settled[mark] = usd
            if self.campaign:
                self.campaign.settle(f'{self.experiment}:{mark}', usd)


def saved_replies(path: str, ledger: Ledger) -> dict[str, dict[str, Any]]:
    """{request: its saved reply}. Each must belong to a hold of the ledger, and each paid request must have one: without it the request
    would be bought again. A reply saved just before a crash settles its hold now."""
    rows, seen = own_rows(path), set()
    for row in rows:
        mark = row.get('id')
        if mark in seen or ledger.keys.get(mark) is None or ledger.keys[mark] != row.get('request_sha256'):
            raise VerifierError(
                "the saved replies and the ledger don't belong together, so what was spent is not known"
            )
        seen.add(mark)
        if mark in ledger.holds and amount_ok(row.get('usd')):
            ledger.settle(mark, row['usd'])
    if any(usd > 0 and mark not in seen for mark, usd in ledger.settled.items()):
        raise VerifierError(
            'a reply that was paid for is gone from replies.jsonl. Nothing is sent, because it would be paid again'
        )
    return {row['request_sha256']: row for row in rows}


# ---------------------------------------------------------------- asking


def outcome(out: dict[str, Any], slugs: list[str]) -> dict[str, Any]:
    """What came back: {'usd': the charge, or None when it is not known, 'text', 'stop': why the run has to end or None, 'answered': whether
    a model replied}. Without a reply the items stay under `not_asked`. Only a refusal that OpenRouter makes before any model is asked
    (RELEASED) costs nothing for sure."""
    reply = out.get('resp')
    if out.get('timeout') or not isinstance(reply, dict):
        code = str(out.get('code') or '')
        message = str(out.get('message') or '').lower()
        if out.get('timeout') or code == '408':
            return {'usd': None, 'text': None, 'stop': 'timeout', 'answered': False}
        if code not in RELEASED:
            return {'usd': None, 'text': None, 'stop': f'error {code or "without a reply"}', 'answered': False}
        refused = (
            'data policy' in message
            or 'data_collection' in message
            or 'no endpoints' in message
            or 'no allowed providers' in message
        )
        return {
            'usd': 0.0,
            'text': None,
            'stop': 'no provider allowed' if refused else f'error {code}',
            'answered': False,
        }
    usd = charge(reply.get('usage'))
    choices = reply.get('choices')
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict) or aisend.failed_reply(reply):
        return {'usd': usd, 'text': None, 'stop': 'malformed reply', 'answered': True}
    text = (choices[0].get('message') or {}).get('content') if isinstance(choices[0].get('message'), dict) else None
    stop = None
    if reply.get('model') not in slugs:
        stop = 'another model answered'
    elif choices[0].get('finish_reason') != 'stop' or not isinstance(text, str):
        stop = 'malformed reply'
    return {'usd': usd, 'text': None if stop else text, 'stop': stop, 'answered': True}


def result_of(item: dict[str, Any], **more: Any) -> dict[str, Any]:
    """An item's line in the results."""
    return {
        **{
            key: item[key]
            for key in ('id', 'kind', 'pages', 'reasons', 'first', 'origin_models', 'input_sha256', 'crops')
        },
        **more,
    }


def results_for(request: dict[str, Any], text: str | None, stop: str | None) -> tuple[list[dict[str, Any]], str | None]:
    """The results of one answered request. A reply that can't be used counts as "can't tell" for all its items, never as agreement."""
    shared = {'request_sha256': request['sha256']}
    if text is not None:
        try:
            verdicts = verifier.judge(request, text)
            return [
                result_of(item, **verdict, **shared) for item, verdict in zip(request['items'], verdicts, strict=True)
            ], None
        except verifier.BadReply as error:
            stop, why = 'malformed reply', str(error)
    else:
        why = stop
    return [
        result_of(item, second=None, verdict=verifier.CANNOT_TELL, error=why, **shared) for item in request['items']
    ], stop


def ask_all(
    requests: list[dict[str, Any]],
    transport: Transport,
    ledger: Ledger,
    replies_path: str,
    entry: dict[str, Any],
    results: list[dict[str, Any]],
    again: bool,
) -> str | None:
    """Sends the requests one after another and adds their results. Returns why it stopped before the end, or None. A reply saved by an
    earlier start is used again, free of charge. A request that was sent before and has no reply is passed over: sending it again could
    pay twice, so only `again` (--retry-open) does it, and its first hold stays."""
    saved = saved_replies(replies_path, ledger)
    open_before = ledger.unresolved()
    for request in requests:
        kept = saved.get(request['sha256'])
        if kept:
            rows, _ = results_for(request, kept.get('text'), kept.get('stop'))
            results += [
                {
                    **row,
                    'request_usd': kept.get('usd'),
                    'response_id': kept.get('response_id'),
                    'from_an_earlier_start': True,
                }
                for row in rows
            ]
            continue
        if request['sha256'] in open_before and not again:
            continue
        check_request(request['body'], entry, request['highest_usd'])
        try:
            mark = ledger.reserve(request['sha256'], request['highest_usd'])
        except NoRoom as limit:
            return str(limit)
        stop = ask_one(request, transport, ledger, mark, replies_path, entry['slugs'], results)
        if stop:
            return stop
    return None


def ask_one(
    request: dict[str, Any],
    transport: Transport,
    ledger: Ledger,
    mark: int,
    replies_path: str,
    slugs: list[str],
    results: list[dict[str, Any]],
) -> str | None:
    """Sends one request, once. Its reply is on the disk before its cost is settled, so a crash between the two loses neither."""
    try:
        raw = transport(request['body'])
    except Exception as error:  # noqa: BLE001  whatever went wrong, the request may have been charged: its hold stays
        return f'error {type(error).__name__}'
    try:
        got = outcome(raw, slugs)
    except (AttributeError, TypeError, KeyError, IndexError):
        got = {'usd': None, 'text': None, 'stop': 'malformed reply', 'answered': True}
    reply = raw.get('resp') if isinstance(raw, dict) and isinstance(raw.get('resp'), dict) else {}
    if got['answered']:
        usage = reply.get('usage')
        append_own(
            replies_path,
            {
                'id': mark,
                'request_sha256': request['sha256'],
                'items': [item['id'] for item in request['items']],
                'response_id': reply.get('id'),
                'model': reply.get('model'),
                'provider': reply.get('provider'),
                'usage': usage if isinstance(usage, dict) else None,
                'usd': got['usd'],
                'text': got['text'],
                'stop': got['stop'],
            },
        )
    ledger.settle(mark, got['usd'])
    stop = got['stop']
    if got['answered']:
        rows, unusable = results_for(request, got['text'], stop)
        results += [{**row, 'request_usd': got['usd'], 'response_id': reply.get('id')} for row in rows]
        stop = stop or unusable
    if got['usd'] is not None and got['usd'] > request['highest_usd']:
        stop = 'a request cost more than its limit'
    return stop


# ---------------------------------------------------------------- the output


def outside_git(folder: str, names: list[str]) -> bool:
    """git tracks none of these files: there is no repository, or it ignores each of them."""
    parent = folder
    while not os.path.isdir(parent):
        parent = os.path.dirname(parent)
    inside = subprocess.run(['git', '-C', parent, 'rev-parse', '--is-inside-work-tree'], capture_output=True, text=True)
    if inside.returncode != 0 or inside.stdout.strip() != 'true':
        return True
    paths = [os.path.join(folder, name) for name in names]
    ignored = subprocess.run(['git', '-C', parent, 'check-ignore', *paths], capture_output=True, text=True)
    return len(ignored.stdout.splitlines()) == len(paths)


def overlap(one: str, other: str) -> bool:
    """One of two folders is the other or lies inside it."""
    return os.path.commonpath([one, other]) in (one, other)


def check_entries(folder: str) -> None:
    """Every file in the folder is one of this script's own, and none is a link. Finder's .DS_Store doesn't matter; it is never touched."""
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        state = os.lstat(path)
        if name == 'crops' and stat.S_ISDIR(state.st_mode):
            crops = [os.path.join(path, crop) for crop in os.listdir(path) if crop != '.DS_Store']
            foreign = [
                crop
                for crop in crops
                if not CROP_NAME.fullmatch(os.path.basename(crop)) or not own_file(os.lstat(crop))
            ]
        else:
            foreign = (
                []
                if name == '.DS_Store'
                else []
                if name.removesuffix('.tmp') in OUT_FILES - {'crops'} and own_file(state)
                else [name]
            )
        if foreign:
            raise VerifierError(
                f"--out holds a file that is not this script's own, or a link: {os.path.basename(foreign[0])}. Take it out, or name "
                'another folder if none of this was started here'
            )


def own_file(state: os.stat_result) -> bool:
    """An ordinary file with one name."""
    return stat.S_ISREG(state.st_mode) and state.st_nlink == 1


def check_out(out: str, run_dir: str) -> str:
    """The real path of --out. Stops at a link, a folder that belongs to a run, one that git would track, and one that holds anything else."""
    folder = os.path.realpath(out)
    if os.path.islink(out.rstrip(os.sep)) or overlap(folder, os.path.realpath(run_dir)):
        raise VerifierError('--out must be a folder of its own, outside the run, and no link')
    if os.path.lexists(folder):
        if not os.path.isdir(folder):
            raise VerifierError('--out is no folder')
        check_entries(folder)
    if not outside_git(folder, [*sorted(OUT_FILES - {'crops'}), 'crops/0.png']):
        raise VerifierError('git would track --out, which holds text of the book. Choose a folder under runs/')
    return folder


def check_campaign(path: str, folder: str, run_dir: str) -> str:
    """The real path of the campaign ledger, which stands outside the run and outside --out."""
    place = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(path))), os.path.basename(path))
    parent = os.path.dirname(place)
    if not os.path.isdir(parent) or overlap(place, os.path.realpath(run_dir)) or overlap(place, folder):
        raise VerifierError(
            '--campaign-ledger must be a file outside the run and outside --out, in a folder that exists'
        )
    if not outside_git(parent, [os.path.basename(place)]):
        raise VerifierError('git would track --campaign-ledger. Choose a place under runs/')
    saved = read_own(place)
    if saved and not saved.startswith(
        CAMPAIGN_START
    ):  # looked at before anything opens it as a ledger and tidies its last line
        raise VerifierError('--campaign-ledger names a file that is no campaign ledger. Nothing was written to it')
    return place


def clean_up(folder: str) -> None:
    """Checks the folder once more, now that no other start can use it, and removes what a killed start left half written."""
    check_entries(folder)
    for at in [folder, os.path.join(folder, 'crops')]:
        for name in os.listdir(at) if os.path.isdir(at) else []:
            if name.endswith('.tmp'):
                clear_stale(os.path.join(at, name))


def save_crops(out: str, items: list[dict[str, Any]]) -> None:
    """The pictures of all requests, named by their SHA-256, for the person who later says which answer is right. One saved before must
    still be the same."""
    folder = os.path.join(out, 'crops')
    if not os.path.lexists(folder):
        os.mkdir(folder, 0o700)
    if not stat.S_ISDIR(os.lstat(folder).st_mode):
        raise VerifierError('crops is a link or no folder. Nothing was written to it')
    for image in {image['sha256']: image for item in items for image in item['images']}.values():
        path = os.path.join(folder, f'{image["sha256"]}.{"png" if image["type"] == "png" else "jpg"}')
        saved = read_own(path)
        if saved and hashlib.sha256(saved).hexdigest() != image['sha256']:
            raise VerifierError(f'the saved picture {os.path.basename(path)} was changed')
        if not saved:
            write_own(path, image['data'])


# ---------------------------------------------------------------- what is frozen


def identity_of(
    book: dict[str, Any],
    prepared: dict[str, Any],
    requests: list[dict[str, Any]],
    model: str,
    entry: dict[str, Any],
    categories: tuple[str, ...],
) -> dict[str, Any]:
    """All that makes this experiment what it is: the decisions, who made them, each question with its pictures, and the second model's
    settings. Today's prices are not part of it: they set the holds, not the questions."""
    targets = [
        {
            **{
                key: item[key]
                for key in ('id', 'pages', 'reasons', 'skipped', 'origin_models', 'input_sha256', 'crops')
            },
            'first_sha256': verifier.digest_of(item['first']),
        }
        for item in prepared['items']
    ]
    return {
        'schema': 'verify_manifest/1',
        'sources': {key: value for key, value in book['hashes'].items() if key != 'record_sha256'},
        'first_prompts': book['prompts'],
        'first_models': book['order_models'],
        'settings': settings_of(model, entry),
        'model_ids': entry['slugs'],
        'prompts_sha256': {kind: verifier.prompt_sha256(kind) for kind in categories},
        'categories': list(categories),
        'targets': targets,
        'requests': [
            {
                'sha256': request['sha256'],
                'kind': request['kind'],
                'items': [item['id'] for item in request['items']],
                'max_tokens': request['body']['max_tokens'],
            }
            for request in requests
        ],
        'excluded': prepared['excluded'],
        'not_covered': prepared['not_covered'],
        'unavailable': prepared['unavailable'],
    }


def check_history(out: str, identity: dict[str, Any]) -> None:
    """A folder with replies or a manifest must still have its ledger, and its manifest must be today's. The message names what changed."""
    saved, ledger = read_own(os.path.join(out, 'manifest.json')), own_rows(os.path.join(out, 'spend_ledger.jsonl'))
    if not ledger and (saved or own_rows(os.path.join(out, 'replies.jsonl'))):
        raise VerifierError(
            'the ledger of this folder is gone, so what was spent is not known. Nothing more can be asked here'
        )
    if saved:
        try:
            before = json.loads(saved)['identity']
        except (ValueError, KeyError, TypeError) as error:
            raise VerifierError("manifest.json can't be read") from error
        changed = [
            key
            for key in identity
            if not isinstance(before, dict) or verifier.digest_of(before.get(key)) != verifier.digest_of(identity[key])
        ]
        if changed:
            raise VerifierError(
                f'this folder was started with other questions or settings (changed: {", ".join(changed)}). Its saved replies would not '
                "answer today's questions"
            )


def counts_of(prepared: dict[str, Any], requests: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """{kind: items, requests and costs}."""
    out = {}
    for kind in verifier.KINDS:
        items = [item for item in prepared['items'] if item['kind'] == kind]
        mine = [request for request in requests if request['kind'] == kind]
        out[kind] = {
            'items': len(items),
            'skipped': sum(bool(item['skipped']) for item in items),
            'requests': len(mine),
            'excluded': sum(row['kind'] == kind for row in prepared['excluded']),
            'unavailable': next((row['why'] for row in prepared['unavailable'] if row['kind'] == kind), None),
            'expected_usd': round(sum(request['expected_usd'] for request in mine), 4),
            'highest_usd': round(sum(request['highest_usd'] for request in mine), 4),
        }
    return out


def head(
    book: dict[str, Any], args: argparse.Namespace, entry: dict[str, Any], categories: tuple[str, ...]
) -> dict[str, Any]:
    """What both output files begin with."""
    return {
        'written': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
        **book['hashes'],
        'decider': book['order_models'],
        'language_decider': sorted({model for models in book['form_models'].values() for model in models}),
        'first_prompts': book['prompts'],
        'verifier': args.verify_model,
        'prompts_sha256': {kind: verifier.prompt_sha256(kind) for kind in categories},
        'categories': list(categories),
        'price': entry['price'],
        'price_source': entry['source'],
    }


def summary(shadow: dict[str, Any]) -> str:
    """verify_shadow_summary.md."""
    lines = [
        '# Second Model Check (Trial)',
        '',
        'This is a trial. It changed nothing in the PDF, the review or the report.',
        '',
        f'- **First model:** {", ".join(shadow["decider"]) or "not known"}',
        f'- **Second model:** {shadow["verifier"]}',
        f'- **Cost:** ${shadow["cost_usd"]:.4f} of at most ${shadow["book_cap_usd"]:.2f}'
        + (
            f', and up to ${shadow["held_usd"]:.4f} more for requests whose charge is not known'
            if shadow['held_usd']
            else ''
        ),
        f'- **Items:** {shadow["selected"]:,} selected, {shadow["asked"]:,} asked, {len(shadow["not_asked"]):,} not asked',
    ]
    if shadow['unresolved']:
        lines.append(
            f'- **Not known:** {len(shadow["unresolved"]):,} requests were sent before and no reply was saved. They are not sent again by themselves.'
        )
    if shadow['stopped']:
        lines.append(f'- **Stopped early:** {shadow["stopped"]}. The items not asked stay with a person.')
    lines += [
        '',
        '| Kind | Asked | Agree | Differ | Cannot Tell | Agreement (95% Range) |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for kind, row in shadow['totals'].items():
        share, span = row['agreement']['share'], row['agreement']['interval_95']
        words = f'{share:.1%} ({span[0]:.1%} to {span[1]:.1%})' if span else 'none asked'
        lines.append(
            f'| {verifier.NAMES[kind]} | {row["asked"]:,} | {row["agree"]:,} | {row["differ"]:,} | {row["cannot_tell"]:,} | {words} |'
        )
    flags = {name: count for row in shadow['totals'].values() for name, count in row['flags'].items()}
    lines += [''] if flags else []
    loose = (shadow['totals'].get(OCR) or {}).get('agreement_relaxed')
    if loose and loose['of']:
        lines += [
            '',
            f"- {loose['hits']:,} of {loose['of']:,} OCR readings match when the kind of apostrophe or ʻokina and punctuation at the ends don't "
            'count. The table counts only readings with exactly the same characters.',
        ]
    if verifier.ONE_LEVEL in flags:
        lines.append(
            f'- {flags[verifier.ONE_LEVEL]:,} of the headings that differ are one level apart. '
            'Many in one book can mean one choice about its whole outline.'
        )
    if verifier.GROUPING in flags:
        lines.append(
            f"- {flags[verifier.GROUPING]:,} headings have the same level, but the second model says that the words don't belong together as one."
        )
    if verifier.WARNING in flags:
        lines.append(
            f'- {flags[verifier.WARNING]:,} alt texts passed all checks with a warning. They count as a difference.'
        )
    lines += [
        '',
        'Agreement is not proof: both models can be wrong. How often they are right together is known only after people have checked the items.',
        '',
    ]
    skipped = sum(row[name] for row in shadow['totals'].values() for name in verifier.SKIPPED)
    if skipped:
        lines += [
            f"{skipped:,} items were not sent because the second model's own family had a part in the first answer, models of several "
            'families had one, or the first model is not known.',
            '',
        ]
    for row in shadow['unavailable']:
        why = 'the language step was off' if row['why'] == verifier.LANGUAGE_OFF else 'the run has no language answers'
        lines += [f'{verifier.NAMES[row["kind"]]}: nothing could be asked, because {why}.', '']
    if shadow['excluded'] or shadow['not_covered']:
        lines += ['## Left to a Person', '']
        counted = collections.Counter((row['kind'], row['why']) for row in shadow['excluded'])
        counted.update({(row['kind'], row['why']): row['count'] for row in shadow['not_covered']})
        lines += [f'- {verifier.NAMES[kind]}: {why} ({count:,})' for (kind, why), count in counted.items()]
        lines.append('')
    return '\n'.join(lines)


def print_plan(counts: dict[str, dict[str, Any]], prepared: dict[str, Any], args: argparse.Namespace) -> None:
    """The dry run's lines in the terminal."""
    expected, highest = (sum(row[name] for row in counts.values()) for name in ('expected_usd', 'highest_usd'))
    for kind, row in counts.items():
        print(
            f'{kind:<12} {row["items"]:>4} items  {row["requests"]:>4} requests  {row["skipped"]:>4} skipped  {row["excluded"]:>4} excluded  '
            f'expected ${row["expected_usd"]:.4f}  highest ${row["highest_usd"]:.4f}'
            + (f'  ({row["unavailable"]})' if row['unavailable'] else '')
        )
    print(f'headings without a frame: {sum(row["why"] == NO_FRAME for row in prepared["excluded"])}')
    print(
        f'{"all":<12} {len(prepared["items"]):>4} items  {sum(row["requests"] for row in counts.values()):>4} requests  '
        f'expected ${expected:.2f} (an estimate)  highest ${highest:.2f}'
    )
    limit = DEFAULT_MAX_USD if args.max_usd is None else args.max_usd
    print(
        f'limit ${limit:.2f}: this folder can hold and spend at most ${min(highest, limit):.2f} in one pass, if the provider keeps to max_tokens'
    )


def load_key() -> str:
    """The API key, from the environment or the nearest .env file up to the top of this repository. Never printed."""
    key, folder = os.environ.get('OPENROUTER_API_KEY'), HERE
    while not key:
        path = os.path.join(folder, '.env')
        if os.path.isfile(path):
            with open(path, encoding='utf-8') as f:
                for line in f:
                    name, _, value = line.strip().removeprefix('export ').partition('=')
                    if name.strip() == 'OPENROUTER_API_KEY':
                        key = value.strip().strip('"').strip("'")
        if key or os.path.lexists(os.path.join(folder, '.git')) or os.path.dirname(folder) == folder:
            break
        folder = os.path.dirname(folder)
    if not key:
        raise VerifierError('there is no OPENROUTER_API_KEY')
    return key


# ---------------------------------------------------------------- the command


def arguments(argv: list[str] | None) -> argparse.Namespace:
    """The command line, checked."""
    parser = argparse.ArgumentParser(
        description='A trial: a second AI model answers some decisions of a finished run again. Changes nothing in the run.'
    )
    parser.add_argument('--run', required=True, help='the folder of a finished run (read only)')
    parser.add_argument(
        '--verify-model',
        required=True,
        help='the OpenRouter id of the second model, from another company than the first',
    )
    parser.add_argument(
        '--out', required=True, help='a folder of its own for the results, outside the run and outside git'
    )
    parser.add_argument(
        '--max-usd',
        type=float,
        help=f'the most this folder may spend in all, over every start (at first {DEFAULT_MAX_USD:.2f}; later '
        'starts keep the first amount)',
    )
    parser.add_argument(
        '--raise-from',
        type=float,
        help='allows a higher --max-usd in a folder that was started before: names the limit it has now',
    )
    parser.add_argument(
        '--campaign-ledger',
        help='a file that several folders share, so that all of them together stay under --campaign-max-usd',
    )
    parser.add_argument(
        '--campaign-max-usd',
        type=float,
        help='the most all folders of the campaign may spend; set by the first and never raised',
    )
    parser.add_argument(
        '--retry-open',
        action='store_true',
        help='sends requests again that were sent before without a known reply. They can be paid twice',
    )
    parser.add_argument(
        '--dry-run', action='store_true', help='builds the requests and prints their cost; sends nothing'
    )
    parser.add_argument('--categories', default=','.join(verifier.KINDS), help='some of ' + ','.join(verifier.KINDS))
    parser.add_argument('--pdf', help='the PDF the run read, when the run has no _intake/intake.pdf')
    parser.add_argument('--catalog', help="a saved copy of OpenRouter's model list, for a dry run")
    args = parser.parse_args(argv)
    for name in ('max_usd', 'raise_from', 'campaign_max_usd'):
        value = getattr(args, name)
        if value is not None and not (math.isfinite(value) and value > 0):
            parser.error(f'--{name.replace("_", "-")} must be an amount above 0')
    if args.campaign_max_usd is not None and not args.campaign_ledger:
        parser.error('--campaign-max-usd needs --campaign-ledger')
    unknown = set(args.categories.split(',')) - set(verifier.KINDS)
    if unknown:
        parser.error(f'--categories: choose from {", ".join(verifier.KINDS)}')
    if args.catalog and not args.dry_run:
        parser.error("--catalog is for a dry run: a real run needs today's prices")
    return args


def catalog_for(args: argparse.Namespace) -> list[dict[str, Any]] | None:
    """The model list. None only in a dry run that can't reach OpenRouter: without a price no request may be sent."""
    if args.catalog:
        with open(args.catalog, encoding='utf-8') as f:
            saved = json.load(f)
        return saved['data'] if isinstance(saved, dict) else saved
    try:
        return fetch_catalog()
    except (OSError, ValueError, KeyError) as error:
        if not args.dry_run:
            raise VerifierError(
                "OpenRouter's prices can't be read, so the cost can't be limited. Nothing was sent"
            ) from error
        print('OpenRouter was not reached: the costs below use an assumed price')
        return None


@contextlib.contextmanager
def only_one(out: str) -> Iterator[None]:
    """One process at a time in a folder: two would each see the other's money too late."""
    with open_own(os.path.join(out, '.verify.lock')) as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise VerifierError('another check is running in this folder') from error
        clean_up(out)
        yield


def spend(
    args: argparse.Namespace,
    book: dict[str, Any],
    prepared: dict[str, Any],
    requests: list[dict[str, Any]],
    entry: dict[str, Any],
    start: dict[str, Any],
    transport: Transport | None,
) -> str | None:
    """The paid part: asks, and writes the results also when it is interrupted. Returns why it stopped early, or None."""
    identity = identity_of(book, prepared, requests, args.verify_model, entry, tuple(start['categories']))
    check_history(args.out, identity)
    if transport is None and requests:
        aisend.own_limits()  # it reads a finished run and keeps its own ledger
        transport = aisend.openrouter(load_key(), TIMEOUT)
    path = os.path.join(args.out, 'spend_ledger.jsonl')
    known = [row.get('campaign') for row in own_rows(path)[:1]]
    campaign = (
        Campaign(args.campaign_ledger, args.campaign_max_usd, known[0] if known else None)
        if args.campaign_ledger
        else None
    )
    owner = {
        'pdf_sha256': book['hashes']['read_pdf_sha256'],
        'verifier': args.verify_model,
        'manifest_sha256': verifier.digest_of(identity),
    }
    ledger = Ledger(path, args.max_usd, owner, args.raise_from, campaign)
    replies = os.path.join(args.out, 'replies.jsonl')
    saved_replies(replies, ledger)  # refuses what doesn't belong together before any result is written over
    write_json(
        os.path.join(args.out, 'manifest.json'), {'manifest_sha256': owner['manifest_sha256'], 'identity': identity}
    )
    save_crops(args.out, [item for request in requests for item in request['items']])
    results = [result_of(item, second=None, verdict=item['skipped']) for item in prepared['items'] if item['skipped']]
    stopped = 'interrupted'
    try:
        stopped = ask_all(requests, transport, ledger, replies, entry, results, args.retry_open)
    finally:
        done = {row['id'] for row in results}
        place = {item['id']: n for n, item in enumerate(prepared['items'])}
        results.sort(key=lambda row: place[row['id']])
        silent = [
            request
            for request in requests
            if request['sha256'] in ledger.unresolved() and not {item['id'] for item in request['items']} <= done
        ]
        unresolved = [
            {'request_sha256': request['sha256'], 'items': [item['id'] for item in request['items']]}
            for request in silent
        ]
        shadow = {
            'schema': verifier.SCHEMA,
            **start,
            'manifest_sha256': owner['manifest_sha256'],
            'book_cap_usd': ledger.limit,
            'campaign_cap_usd': campaign.limit if campaign else None,
            'cost_usd': requestbudget.rounded_up(ledger.spent()),
            'held_usd': round(ledger.held(), 6),
            'stopped': stopped,
            'unresolved': unresolved,
            'selected': len(prepared['items']),
            'asked': sum(row['verdict'] in verifier.JUDGED for row in results),
            'not_asked': [item['id'] for item in prepared['items'] if item['id'] not in done],
            'totals': verifier.totals(results),
            'items': results,
            'excluded': prepared['excluded'],
            'not_covered': prepared['not_covered'],
            'unavailable': prepared['unavailable'],
        }
        write_json(os.path.join(args.out, 'verify_shadow.json'), shadow)
        write_own(os.path.join(args.out, 'verify_shadow_summary.md'), summary(shadow).encode('utf-8'))
        print(
            f'{shadow["asked"]:,} of {shadow["selected"]:,} items asked, ${shadow["cost_usd"]:.4f} spent'
            + (f', up to ${shadow["held_usd"]:.4f} more not known' if shadow['held_usd'] else '')
            + (f'. Stopped early: {stopped}' if stopped else '')
        )
    return stopped or ('requests without a known reply' if silent else None)


def main(
    argv: list[str] | None = None, transport: Transport | None = None, catalog: list[dict[str, Any]] | None = None
) -> int:
    """Runs the command. transport and catalog: stand-ins for OpenRouter in the tests. 0: done, 1: refused, 2: stopped early."""
    args = arguments(argv)
    categories = tuple(kind for kind in verifier.KINDS if kind in args.categories.split(','))
    try:
        verifier.check_model(args.verify_model)
        args.out = check_out(args.out, args.run)
        if args.campaign_ledger:
            args.campaign_ledger = check_campaign(args.campaign_ledger, args.out, args.run)
        if not args.dry_run and (os.environ.get('FROM') or os.environ.get('REPLY')):
            raise VerifierError('FROM= and REPLY= are for free replays, which never ask a second model')
        listed = catalog if catalog is not None else catalog_for(args)
        entry = model_entry(args.verify_model, listed, set(categories) != {HAN})
        book = load_run(args.run, args.pdf)
        prepared = prepare(book, args.verify_model, categories)
        requests = plan(prepared, args.verify_model, entry)
        start = head(book, args, entry, categories)
        os.makedirs(args.out, mode=0o700, exist_ok=True)
        counts = counts_of(prepared, requests)
        with only_one(args.out):
            if args.dry_run:
                print_plan(counts, prepared, args)
                items = [
                    {key: item[key] for key in ('id', 'kind', 'pages', 'reasons', 'skipped', 'input_sha256')}
                    for item in prepared['items']
                ]
                write_json(
                    os.path.join(args.out, 'verify_plan.json'),
                    {
                        'schema': 'verify_plan/1',
                        **start,
                        'counts': counts,
                        'items': items,
                        'excluded': prepared['excluded'],
                        'not_covered': prepared['not_covered'],
                        'unavailable': prepared['unavailable'],
                        'headings_without_a_frame': sum(row['why'] == NO_FRAME for row in prepared['excluded']),
                        'manifest_sha256': verifier.digest_of(
                            identity_of(book, prepared, requests, args.verify_model, entry, categories)
                        ),
                        'requests': [
                            {
                                'sha256': r['sha256'],
                                'kind': r['kind'],
                                'items': [item['id'] for item in r['items']],
                                'max_tokens': r['body']['max_tokens'],
                                'expected_usd': round(r['expected_usd'], 6),
                                'highest_usd': round(r['highest_usd'], 6),
                            }
                            for r in requests
                        ],
                    },
                )
                print('dry run: nothing was sent')
                return 0
            return 2 if spend(args, book, prepared, requests, entry, start, transport) else 0
    except VerifierError as error:
        print(f'refusing: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
