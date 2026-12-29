"""intake.py: get an untagged PDF ready for the pipeline (local tools only: no model, no cost).

    python3 intake.py <original.pdf> <out_dir> [--plan-only | --languages]

Sponsor checklist steps: 1.2 (is the text layer usable?), 2.1 and 3.1 (OCR at 300 dpi or more), 3.6 (characters the
OCR font lacks), 3.7 (language), 10.3/10.4 (page image + invisible Unicode text), 10.5 (structure tree and tags).

What it does, in order, and only where needed:
  1. triage   every page: visible text, image only (no text, an image covering >= 25%: a scan or a picture page),
              an existing invisible OCR layer, or blank. Text operators that draw no character (an empty text object
              over a scan) do not count as text. Every text page: private-use characters (3.6), text outside the
              visible page area, and word breaks that are only gaps with no space character (3.4: a note; narrow
              gaps, under 19% of the type size, are a CHECK when they average 10 or more per text page) are counted
  2. 1.2 test OCR up to 20 scorable pages that have text and compare with their text layer (books with 40+ text
              pages: not from the first 5% of them, at least 6, which is front matter in small type; suspicious
              pages may come from anywhere). Page score = the lower of the in-order and any-order character
              error; book score = median of the page scores:
              <= 5% usable · > 15% unusable · in between: a person decides (the book goes on, with a CHECK).
              Only text inside the visible page area (CropBox) is compared. Pages whose images cover >= 25%, under 300 characters, or CJK text without a CJK OCR pack are not
              scored (replaced by the next scorable page further on); fewer than 5 scored: "not enough pages scored" (CHECK).
              Math pages (a math font and 10+ math symbols) are not scored either, nor a page where OCR read the letters
              but not the diacritics the text layer has (listed: a note on born-digital text, a CHECK on an OCR layer). Underscores (fill-in rules) are ignored.
              An "unusable" text layer from a born-digital producer or with math stops for a person, without
              suggesting FORCE_OCR
  3. OCR      OCRmyPDF + Tesseract, only on pages with no text (--mode skip: pages with text are copied untouched).
              An image-only page whose OCR text is not text-like (a cover, a Part-opener picture) gets no OCR text: it is left for
              the figure step. What was read there is saved beside intake.pdf (lib/prepinput.py: no_text_kept.pdf, no_text_kept.json), and a
              person decides page by page on the review page whether it goes back (lib/ocrpages.py)
              If the 1.2 test says the text layer is unusable, the book STOPS (flagged) unless FORCE_OCR=1 is set;
              then every page is OCR'd with --mode force (page images + new invisible text; the old text is replaced).
  4. tag      OpenDataLoader adds a tag tree to a still-untagged file (--format tagged-pdf); the ActualText spans it drops are put
              back (lib/tagfix.py). A whole-page scan image
              on an OCR'd page is then marked as decoration (it is the page, not a figure: checklist 5.1), and scanned pages
              printed in columns are put in column order (lib/colorder.py: checklist 6.2, 6.4). A line of the text that the
              tagger took for a running head gets its tag back, or is listed (lib/hiddenlines.py: checklist 4.2, 4.3, 5.5)
  5. checks   after each step: page appearance and text unchanged where nothing should change; a tag tree exists
              and covers the text; bookmarks, links and page labels kept. A failed check stops the book.

Never: writing to the original; --mode force without FORCE_OCR=1; a general AI model reading or "cleaning up" text.
A tagged PDF is left alone (status "skipped"). A placeholder tag tree (no text-bearing element: only Document, Part
and the like, or only Figure tags) is not a tag tree: it is recorded in intake.json (with any publisher alt text), removed
from intake's working copy (never the original), and the book is handled as untagged. Output in <out_dir>: intake.json always; intake.pdf when anything
changed (it is then the file the rest of the pipeline works on, and it is kept so FROM= reruns stay identical).

Environment: FORCE_OCR=1 · OCR=off (no OCR: image-only pages are only listed) · OCR_LANG=eng+jpn (Tesseract
languages for OCR; by default eng. CJK text on pages to be OCR'd stops the book unless OCR_LANG names a CJK pack, for
Chinese, Japanese and Korean alike; a trial on up to 3 of those pages suggests a _vert pack when the text looks
vertical. The scripts found (kana jpn, hangul kor, Vietnamese vie) choose extra packs only for the 1.2 sample pages).
With OCR_LANG, on scanned pages that already have an OCR layer: REOCR=1 (reads all of them again) · REOCR_PAGES=35-37,41 (only
these, #227). KEEP_CJK_PAGES=35,41 keeps the existing text on pages the CJK stop named.
Needs, only when used: Tesseract and OCRmyPDF 17 (brew install ocrmypdf tesseract-lang) for untagged books; Java 11+
and the opendataloader-pdf package for auto-tagging. Exit codes: 0 done or nothing to do · 3 flagged (stopped, see
intake.json) · 1 error.
"""

import sys, os, re, json, time, shlex, shutil, hashlib, subprocess, tempfile, unicodedata, difflib, collections, datetime, statistics, math, contextlib, threading
from collections.abc import Callable, Iterable
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import support
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)
from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them
from lib import (
    tagfix,
    strays,
    ocrlang,
    cjkpages,
    reread,
    sideways,
    pagereads,
    colorder,
    hiddenlines,
    plpages,
    ocrpages,
    formcopies,
    places,
    pagework,
    prepinput,
)
from lib.glance import differ_words, intake_words, ocr_finding, ocr_layer_flagged
import pikepdf, pypdfium2 as pdfium, pypdfium2.raw as pdfium_raw

SCHEMA = 'intake/0.2'
CER_OK, CER_BAD = 0.05, 0.15  # checklist 1.2 thresholds on the book score (starting point; tune on real scores)
SAMPLE, EXTRA = 20, 4  # pages for the 1.2 test: up to 20 scored, spread evenly, plus suspicious pages
MIN_SCORED = 5  # fewer scored pages than this: "not enough pages scored" (CHECK)
SCORE_MIN_CHARS = 300  # a sample page with fewer text-layer characters (after normalising) is not scored
SCORE_IMAGE_COVER = 0.25  # a sample page whose images together cover this share of the page is not scored
CJK_CHARS, CJK_SHARE = 20, 0.10  # a sample page with this many CJK characters or this share of its letters is
#   not scored when the OCR language has no CJK pack
IMAGE_ONLY_COVER = 0.25  # triage: no text and images covering this share of the page together = image-only
SCAN_MIN_COVER = 0.05  # images smaller than this share of the page are ignored for the scan resolution
OCR_LAYER_COVER = 0.5  # triage: invisible text over an image covering this share = existing OCR layer
OCR_DPI = 300  # checklist 2.1: rasterise at 300–400 dpi
TEXTLIKE_WORDS, TEXTLIKE_SHARE = 15, 0.6  # OCR text on an image-only page is kept only above both
SPACING_LOW = 0.85  # text-layer words / OCR words below this: words run together (3.4)
PUA_CHECK = 100  # more private-use characters than this in the text layer: CHECK (3.6)
OUTSIDE_MIN_CHARS = 3  # a page with at least this many characters outside the visible area (CropBox)
GAP_SHARE, GAP_MIN_BREAKS = 0.5, 20  # word breaks (3.4): a page with at least 20 breaks, more than half of them only
#   gaps between letters (no space character), relies on gaps (a note, not a CHECK)
NARROW_GAP = 0.19  # a gap-only word break narrower than 0.19 of the type size (font size x text matrix),
#   measured between advance widths (what a text extractor sees), is narrow. Calibrated:
#   Acrobat ran words together at 0.149-0.183 on bringing PDF 86 and spaced 0.198 on
#   9798880703272 PDF 9 correctly
NARROW_BOOK_RATE = 10  # narrow breaks per text page, averaged over the book: at or above, a CHECK; below, a note
CJK_PROBE_LANGS = (
    'chi_tra+chi_sim+jpn+kor'  # before OCR (and on existing OCR layers), each probed page is rendered at OCR_DPI (300)
)
CJK_PROBE_MIN, CJK_PROBE_CONF = (
    10,
    80,
)  #   and read once with these Tesseract packs (--psm 3 tsv): clean CJK letters at 80%+
CJK_PROBE_WEAK_CONF = 60  #   confidence (pure-CJK token, h >= 14 px, aspect 0.35-2.5, excluding ・/ー/iteration marks);
CJK_PROBE_MIN_H, CJK_PROBE_ASP = (
    14,
    (0.35, 2.5),
)  #   all CJK chars at 60%+ give median confidence (CJK_PROBE_MED_CONF) and Tier-2 CHECK.
CJK_PROBE_DISTINCT = 20  #   Strong CJK page (cjk_page_strong): >= 10 clean CJK letters with >= 20 different, or >= 10
CJK_PROBE_SHORT, CJK_PROBE_SHARE = (
    10,
    0.50,
)  #   different at >= 50% share (short pages & repetitive drills: zh-bridges p38 13/25=0.52),
CJK_PROBE_REP_MIN, CJK_PROBE_REP_DISTINCT, CJK_PROBE_REP_LINE, CJK_PROBE_REP_CONF = (
    40,
    12,
    30,
    85.0,
)  #   or repetitive high-conf page (40+ clean, 12+ diff, 30+ on lines, med>=85)
CJK_PROBE_MED_CONF, CJK_PROBE_LINE_CHARS = (
    75.0,
    6,
)  #   AND median conf >= 75.0 (handwriting/maps/woven photos: 71.6-74.6) AND >= 6 clean chars
CJK_PROBE_WEAK_DISTINCT, CJK_PROBE_WEAK_N60 = (
    3,
    5,
)  #   on lines with >= 2 clean chars (scattered map/chart specks: 0-4). Weak trigger for _vert: cd >= 3 or n60 >= 5 (horizontal Tesseract can read vertical CJK mostly at conf 60-79; _vert stays gated by cjk_page_strong + med60 >= 85).
#   Calibrated (#121, #154, #120; runs/154-intake-checks/tsv_154.json, tsv_120.json):
#   - #121 M3 (6 false, 22 real) + M2 (2 false picture-like Cost 22 p35, Cost 40 p41; 8 real): 0/10 false, 22/22 M3 real
#     and 7/8 M2 real stop (Cost 23 p81 calligraphy plate 8/8 -> Tier-2 CHECK; Cost 23 stops on p366 30/28);
#   - #154 77 survey stops (17 false, 60 real): 0/17 false stop (all go on with Tier-2 CHECK), 58/60 real stop + 2/60 CHECK (0 missed);
#   - #120 6 Latin scans + ko-prof p36 (13 false pages): 0/13 stop; 10/10 CJK/mixed books stop (vertical JA gets _vert hint).
CJK_NOISE = frozenset(
    '・ーヽヾゝゞゟヿ゠'
)  # katakana middle dot, prolonged sound mark, iteration marks: Tesseract reads dashes/lines as these
PROBE_ALL_MAX, PROBE_SAMPLE = (
    12,
    8,
)  #   18-60 s a page on a newspaper scan: with more than 12 pages to OCR, the probe stops at
#   the first CJK page when OCR_LANG has no CJK pack (the book stops either way) and reads
#   8 spread pages when it has one (a full run then lists the CJK pages from the OCR text);
#   with no CJK found, every page is still read (a CJK glossary must not be missed)
#   Calibrated: sojourners' glossary 47-229, every cover and Part opener 0-1
JUNK_SHARE, JUNK_MIN_TOKENS = (
    0.05,
    30,
)  # after OCR: a page with 30+ tokens, 5% or more of them junk (symbols such as # @ (R),
#   or capital clusters without vowels like "MBH"), is flagged. Calibrated: clean
#   OCR 0%; sojourners' glossary 3.8-10.9% with chi_tra+eng, 5.7-20.5% with eng only
JUNK_SYMBOLS = set('#@®©&§¶|\\^~{}<>¤¢£¥€°±×÷=+*_™')
TILE_DPI, TILE_PX, TILE_MAX = (
    300,
    75,
    50,
)  # auto-tag appearance check, second look for a page over NEAR at 72 dpi: rendered at
#   300 dpi in quarter-inch tiles; it passes when no tile has more than 50 changed pixels
FRONT_SKIP_FROM = 40  # books with at least this many text pages: the evenly spread 1.2 sample
FRONT_SKIP_SHARE, FRONT_SKIP_MIN = (
    0.05,
    6,
)  #   skips the first 5% of text pages (at least 6): front matter in small type
PUA_NAMED = [
    (0xF730, 0xF739, 'old-style digits 0–9 (Adobe)'),  # known private-use ranges in legacy fonts
    (0xF761, 0xF77A, 'small capitals a–z (Adobe)'),
]
TXT_OPS = {'Tj', 'TJ', "'", '"'}
TEXT_BEARING = {
    '/P',
    '/H',
    '/H1',
    '/H2',
    '/H3',
    '/H4',
    '/H5',
    '/H6',
    '/L',
    '/LI',
    '/LBody',
    '/Lbl',
    '/Table',
    '/TR',
    '/TH',
    '/TD',
    '/THead',
    '/TBody',
    '/TFoot',
    '/Span',
    '/Quote',
    '/BlockQuote',
    '/Note',
    '/Reference',
    '/BibEntry',
    '/Code',
    '/Caption',
    '/TOC',
    '/TOCI',
    '/Index',
    '/Title',
    '/Formula',
    '/Link',
    '/Em',
    '/Strong',
}
# a tag tree with none of these (after RoleMap) is a placeholder: only grouping
#   (Document, Part, Sect, Div, Art …) or Figure tags. Counted on the sponsors' 148:
#   25 of 59 tagged books (Document + one Part per page; Prince's Figure-only trees)
PUBLISHER_PLACEHOLDER_ALT = re.compile(
    r'(?i)\s*(decorative element|image( \d+)?|figure( \d+)?|graphic|picture|photo|untitled)\s*'
)
# alt text on an existing Figure that says nothing (Prince writes "Decorative element")
OSD_SCRIPTS = {
    'Japanese': 'kana',
    'Hiragana': 'kana',
    'Katakana': 'kana',
    'Korean': 'hangul',
    'Hangul': 'hangul',
    'Han': 'han',
    'HanS': 'han',
    'HanT': 'han',
}  # Tesseract OSD's script names (5.5.3 says "Korean", not "Hangul")
VERT_PROBE_LANGS = 'jpn_vert+chi_tra_vert+chi_sim_vert+kor_vert'  # vertical-text trial on a few CJK pages to be OCR'd:
VERT_SAMPLE, VERT_GAIN, VERT_PROBE_MED_CONF = (
    3,
    1.5,
    85.0,
)  #   when the _vert packs read a strong CJK page at med60 >= 85
#   (English _vert noise: 60.4-80.6; vertical JA: 93.1-95.6) and 1.5x
#   the horizontal clean CJK chars on most of up to 3 pages -> vertical
QUIET_READ, QUIET_INK, QUIET_SAMPLE = (
    20,
    0.01,
    3,
)  #   a page where the horizontal packs read 20 letters or fewer of any script though at least 1% of it is
#   ink (12 short columns: 2%): up to 3 of these are tried too (vertical text in some typefaces reads as nothing)
VIET_LETTERS = set(chr(o) for o in range(0x1EA0, 0x1EFA)) | set('ĂăĐđƠơƯư')
VIET_MIN = 50  # this many Vietnamese letters in the sampled text layer: vie reads the 1.2 sample pages
MATH_FONT = re.compile(r'(?i)CMMI|CMSY|CMEX|CMBSY|MSAM|MSBM|EUFM|EUSM|RSFS|STIX|Symbol|MT ?Extra|Math|esint|wasy')
MATH_SYMBOLS, MATH_SYMBOLS_NO_FONT = (
    10,
    20,
)  # 1.2 test: a sample page with a math font and 10+ math symbols or Greek letters in
#   its text layer (20+ without a math font) is not scored: OCR cannot read math
MARKS_MISSED, MARKS_MIN = 1.5, 20  # 1.2 test: the text layer has 20+ letters with diacritics and 1.5x as many as OCR
#   read, and the score without diacritics is usable: OCR missed the marks, the
#   page is not scored (a layer missing marks that OCR read still scores badly).
#   A note on born-digital text; a CHECK on an existing OCR layer
OCRL_SAMPLE = 10  # existing OCR layer on scanned pages: up to 10 sample pages, read again by Tesseract's
SCRIPT_MODELS = {
    'latin': 'script/Latin',
    'kana': 'script/Japanese_vert+script/Japanese',  #   script model for the
    'hangul': 'script/Hangul_vert+script/Hangul',  #   layer's script (a different
    'han': 'script/HanS_vert+script/HanS+script/HanT_vert+script/HanT',
}  #   model from the book packs)
MARKED_IN_WORDS = (
    3  # #227: a sample page is named alone when 3+ of its marked vowels stand in ordinary words (word_vowels)
)
MARKED_VOWELS, MARKS_LAYER_SHARE = (
    5,
    0.10,
)  # OCR layer: the script model reads 5+ marked vowels a page on average and the layer
#   has under 10% as many, counted on pages whose letters agree (error without the
#   marks 15% or less): the page images show diacritics the layer lacks (CHECK); such a
#   page is then judged on its letters.
#   Calibrated on henrycukim (about 20 a page, layer 0) and gelfand/liouville
#   (1-2 stray marks a page, mostly on consonants)
SPREAD_ASPECT, SPREAD_BAND = 1.15, (0.40, 0.60)  # two printed pages per PDF page: as displayed, width >= 1.15 x height,
GUTTER_INK, GUTTER_MIN, SPREAD_SIDE = (
    0.10,
    0.006,
    0.25,
)  # a gutter in the middle 40-60% (columns under 10% of the median
#   ink, 0.6%+ of the width) and 25%+ of the ink on each side; a landscape page of
#   the same size next to one counts too (a chapter end leaves a half blank).
#   Calibrated: mohr 16+1 of 17, reynolds-magazines 10 of 10, 0 in the 148 and the 30
SPREAD_ROT_TOL = (
    0.08  # #130: landscape page whose (W, H) matches portrait (H_p, W_p) within 8% is a rotated single page
)
SPREAD_SPAN_MARGIN, SPREAD_SPAN_GAP = (
    0.03,
    0.04,
)  # #130: a text line reaching 3% past both sides of the gutter with max gap < 4% of width spans it
SPREAD_SPAN_BOOK_SHARE, SPREAD_SPAN_BOOK_MIN, SPREAD_CONSIST_MIN = (
    0.15,
    3,
    0.60,
)  # #130: when no two-up page numbers are confirmed, >=15% (and >=3)
#   spanning-line landscape pages or <60% gutter consistency over landscape text pages marks a single-page landscape book
TAGGER_SLOTS, TAGGER_RAM_PCT = (
    2,
    40,
)  # #129: at most 2 auto-taggers at once on this machine (a lock shared by every job), each
#   with a heap of up to 40% of memory; a book over TAGGER_LONG pages runs alone (it takes
TAGGER_LONG, TAGGER_LONG_PCT = (
    1000,
    50,
)  #   every slot) with up to 50%. Measured on 16 GB: a 1,467-page book ran out of the default
#   heap (25%); two long books at 40% each finished but grew swap by 7.3 GB; one alone at
#   40% or 50% passed (03-builder-report.md)
TAGGER_LOCKS = os.environ.get(
    'INTAKE_TAGGER_LOCKS'
) or os.path.join(  # review 09 L-A: one folder per user, whatever TMPDIR a process
    os.path.expanduser('~/Library/Caches')
    if sys.platform == 'darwin'
    else os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache'),
    'pdfrem',
    'tagger-slots',
)  #   has (a launchd job, env -i), so every intake shares the slots
TAGGER_OOM = (
    'the auto-tagger ran out of memory on this book (it holds the whole book in memory). Run it again when no other '
    'long book is being processed; if it stops again, give the tagger more memory with JAVA_TOOL_OPTIONS=-Xmx10g '
    '(or another size) before the command'
)
PAGE_FIGURE_COVER = 0.85  # #122: a Figure drawing an image over 85% of the visible page is page-sized; a tree with
PAGE_FIGURE_TREE, PAGE_FIGURE_TEXT = (
    0.5,
    0.1,
)  # such Figures on half its pages or more and text elements on 10% or less is a
#   placeholder. Set on the sponsors' 18 such trees (figures on 99.2-99.9% of pages, text on
#   0-0.8%) against every tagged sample (figures on 0-4.2%, text on 89-99%; 03-builder-report.md)
TESSERACT_JOBS = (
    places.count()
)  # #220, #227: Tesseract reads up to this many pages at once, as many as there are places (lib/places.py:
#   6 with 8 cores), which the PDFs processed at the same time share. Each on one thread
#   (OMP_THREAD_LIMIT=1): the same words, byte for byte. TESSERACT_JOBS in the environment sets another number
LAYER_CJK_SAMPLE = 3  # #121: existing Latin OCR layer: up to 3 sample page images probed for CJK
LAYER_FIGURE_CJK_SAMPLE = 8  # #121 with #128 (review 04 H2): and up to 8 spread pages whose scan looks like a picture
#   (more than SCAN_TEXT_INK ink outside the layer's text); both samples read in full (review 08 M2)
CJK_NEAR_MAX = 60  # #227: pages read around the pages found, outward, per book; past it the next pages are named
CJK_NEAR_DISTINCT, CJK_NEAR_SHARE = (
    7,
    0.60,
)  #   next to a page found, a weaker page continues the run: 7+ different characters that are 60%+ of those
#   read, or 10+ clear ones (CJK_PROBE_MIN) that are. On 22 books: 125 pages named, 5 of them wrong. Without
#   the share, handwritten English carried one run over 33 pages
CJK_POSSIBLE_STOP = (
    4  # #227: this many 'possible' pages in one book stop it as a strong one does. A book that prints handwritten
)
#   characters through its chapters had 7 and no strong one; none of 84 other books had more than 2
CJK_STOP_IMAGES = 8  # review 06 H1: page images written for the run page's question (60 dpi, _intake/cjk_page_N.png)
SCAN_TEXT_INK = 0.01  # #128: a whole-page scan under OCR text becomes decoration only when ink outside the
SCAN_INK_DPI, SCAN_INK_GRAY, SCAN_INK_PAD = (
    100,
    200,
    3,
)  # text boxes is 1% of the page or less (100 dpi, gray < 200, boxes
#   padded 3 px); above, the Figure stays. Interim: on 96 labelled existing-layer pages
#   from 21 books text runs 0-4.95%, pictures 2.69%+, mixed pages (text with a drawing or
#   a map) 0.58%+, so no line separates them (runs/127-intake-cover-figures/labels/,
#   05-builder-report.md); 1% keeps most text-with-boxes pages as figures (the safe error)
BORN_DIGITAL = re.compile(r'(?i)pdftex|xetex|luatex|prince|microsoft|adobe pdf library|indesign')
# producers that write text, not scan it: an "unusable" verdict on them is no
#   reason to suggest FORCE_OCR


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


# ------------------------------------------------------------------ OCRmyPDF, with its check of the new PDF beside the next steps (#227)
# OCRmyPDF ends by checking the PDF it wrote, on one core; the longer the scan, the longer nothing else happens. Writing to '-' it
#   leaves that check out, and the same check (its own check_pdf, in its own Python) is started here while intake goes on.
OCR_CHECK_BAD = 4  # OCRmyPDF's own exit code for a PDF that fails its check
OCR_CHECK = f"""import os, sys, threading
from pathlib import Path
from ocrmypdf.helpers import check_pdf
def gone():                                # intake holds the other end and never writes: it ended, so this ends too
    os.read(0, 1); os._exit(3)
threading.Thread(target=gone, daemon=True).start()
sys.exit(0 if check_pdf(Path(sys.argv[1])) else {OCR_CHECK_BAD})
"""


def ocrmypdf_python():
    """The Python that runs the installed ocrmypdf, read from the first line of its script; None when that isn't a Python, or its
    check_pdf can't be used there (then OCRmyPDF checks its PDF itself, as ever). Asked in '/', so that no module of ours is taken for one of its own."""
    try:
        with open(shutil.which('ocrmypdf') or '', 'rb') as f:
            first = f.readline(1024)
        if not first.startswith(b'#!'):
            return None
        words = shlex.split(first[2:].decode())
        if os.path.basename(words[0]) == 'env':
            words = [shutil.which(next(w for w in words[1:] if w[0] != '-' and '=' not in w)) or '']
        r = run([words[0], '-c', "from ocrmypdf.helpers import check_pdf; print('check_pdf')"], cwd='/', timeout=60)
        return words[0] if r.returncode == 0 and r.stdout.strip() == 'check_pdf' else None
    except (OSError, ValueError, IndexError, StopIteration, subprocess.SubprocessError):
        return None


def clone(src, dst):
    """A copy that takes no time and no space where the disk can do that (APFS), an ordinary one elsewhere."""
    try:
        ok = run(['cp', '-c', src, dst]).returncode == 0 and os.path.exists(dst)
    except OSError:
        ok = False
    if not ok:
        shutil.copy2(src, dst)


NOT_TAGGER = (
    set()
)  # pids of intake's children that aren't the auto-tagger: its watcher passes over them (_tagger_children)


class OcrCheck:
    """OCRmyPDF's check of a copy of its PDF (the steps after OCR write in the PDF itself), in a process of its own."""

    def __init__(self, python, pdf, tmp):
        copy = os.path.abspath(os.path.join(tmp, 'ocr_check.pdf'))
        self.log = os.path.join(tmp, 'ocr_check.txt')
        try:
            clone(pdf, copy)
            with open(self.log, 'wb') as f:
                self.p = subprocess.Popen(
                    [python, '-c', OCR_CHECK, copy], cwd='/', stdin=subprocess.PIPE, stdout=f, stderr=f
                )
        except OSError:
            with contextlib.suppress(OSError):
                os.remove(copy)  # a part of a copy can fill the disk
            raise
        NOT_TAGGER.add(self.p.pid)

    def failed(self, wait=True):
        """The exit code of a check that failed, 0 when it passed; None while it is at work (wait=False)."""
        return self.p.wait() if wait else self.p.poll()

    def said(self):
        with open(self.log, encoding='utf-8', errors='replace') as f:
            return f.read()

    def end(self):
        """No check outlives intake, or still reads in the temporary folder when that is removed."""
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                self.p.kill()
        self.p.wait()
        self.p.stdin.close()
        NOT_TAGGER.discard(self.p.pid)


def ocr_to(cmd, tmp):
    """Run OCRmyPDF (cmd ends with its output file). Returns (the finished process, its OcrCheck at work, or None: OCRmyPDF failed or checked the PDF itself)."""
    python = ocrmypdf_python()
    if python is None:
        return run(cmd), None
    with open(cmd[-1], 'wb') as f:
        r = subprocess.run(cmd[:-1] + ['-'], stdout=f, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        return r, None
    try:
        return r, OcrCheck(python, cmd[-1], tmp)
    except OSError as e:  # no room for the copy, or no new process: OCRmyPDF once more, with its own check
        print(
            f"intake: the check of OCRmyPDF's PDF could not be started ({type(e).__name__}: {e}); OCRmyPDF runs once more and checks it itself",
            file=sys.stderr,
            flush=True,
        )
        return run(cmd), None


# ------------------------------------------------------------------ tools (checked only when the plan needs them)
def tool_versions():
    v = {}
    try:
        v['tesseract'] = run(['tesseract', '--version']).stdout.split('\n')[0].split()[-1]
    except Exception:
        v['tesseract'] = None
    try:
        out = run(['tesseract', '--list-langs']).stdout.split('\n')[1:]
        v['tesseract_langs'] = sorted(x.strip() for x in out if x.strip())
    except Exception:
        v['tesseract_langs'] = []
    try:
        v['ocrmypdf'] = run(['ocrmypdf', '--version']).stdout.strip() or None
    except Exception:
        v['ocrmypdf'] = None
    try:
        j = run(['java', '-version'])
        m = re.search(r'version "(\d+)(?:\.(\d+))?', j.stderr + j.stdout)
        v['java'] = (int(m.group(2)) if m and m.group(1) == '1' else int(m.group(1))) if m else None
    except Exception:
        v['java'] = None
    try:
        from importlib.metadata import version

        v['opendataloader_pdf'] = version('opendataloader-pdf')
    except Exception:
        v['opendataloader_pdf'] = None
    return v


INSTALL = {
    'tesseract': 'Tesseract is not installed: brew install tesseract tesseract-lang',
    'ocrmypdf': 'OCRmyPDF 17 is not installed: brew install ocrmypdf',
    'java': 'Java 11 or later is needed for auto-tagging (for example brew install --cask temurin)',
    'opendataloader_pdf': 'opendataloader-pdf is not installed: from pipeline/, python3 -m pip install -r requirements.txt',
}


# ------------------------------------------------------------------ 1. triage
def _mul(a, b):
    return [
        a[0] * b[0] + a[1] * b[2],
        a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2],
        a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4],
        a[4] * b[1] + a[5] * b[3] + b[5],
    ]


def visible_rect(page):
    """The visible page area (CropBox within the MediaBox), in PDF user space: x0, y0, x1, y1."""
    mb = [float(x) for x in page.mediabox]
    cb = [float(x) for x in page.cropbox]
    return max(mb[0], cb[0]), max(mb[1], cb[1]), min(mb[2], cb[2]), min(mb[3], cb[3])


def visible_cover(ctm, vr):
    """Share of the visible area covered by the unit square drawn with this matrix (an image), clipped to that area."""
    pts = [
        (ctm[0] * u + ctm[2] * v + ctm[4], ctm[1] * u + ctm[3] * v + ctm[5])
        for u, v in ((0, 0), (1, 0), (0, 1), (1, 1))
    ]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    area = max(vr[2] - vr[0], 0) * max(vr[3] - vr[1], 0)
    inside = max(min(x1, vr[2]) - max(x0, vr[0]), 0) * max(min(y1, vr[3]) - max(y0, vr[1]), 0)
    return min(inside / max(area, 1), 1.0)


def page_inventory(page, text_drawn=True):
    """Visible and invisible text operators, and the images drawn (share of the visible page area covered, effective dpi).
    text_drawn=False: the page's text operators draw no character (empty_text_pages), so the page is judged by its
    images alone."""
    vr = visible_rect(page)
    out = {'visible': 0, 'invisible': 0, 'images': [], 'fonts': set()}

    def walk(owner, res, ctm, depth):
        try:
            ops = pikepdf.parse_content_stream(owner)
        except Exception:
            return
        try:
            out['fonts'].update(str(f.get('/BaseFont') or '') for f in ((res or {}).get('/Font') or {}).values())
        except Exception:
            pass
        stack, tr = [], 0
        for a, o in ops:
            o = str(o)
            if o == 'q':
                stack.append((ctm, tr))
            elif o == 'Q' and stack:
                ctm, tr = stack.pop()
            elif o == 'cm':
                ctm = _mul([float(x) for x in a], ctm)
            elif o == 'Tr':
                tr = int(a[0])
            elif o in TXT_OPS:
                out['invisible' if tr == 3 else 'visible'] += 1
            elif o == 'Do' and res is not None:
                x = (res.get('/XObject') or {}).get(a[0])
                if x is None:
                    continue
                st = x.get('/Subtype')
                if st == '/Image':
                    w, h = abs(ctm[0]) + abs(ctm[2]), abs(ctm[1]) + abs(ctm[3])
                    cover = visible_cover(ctm, vr)
                    dpi = int(x.get('/Width', 0)) / max(w / 72, 1e-6) if w else 0
                    out['images'].append(
                        {'cover': round(cover, 3), 'dpi': round(dpi), 'bits': int(x.get('/BitsPerComponent', 8) or 8)}
                    )
                elif st == '/Form' and depth < 4:
                    m = [float(v) for v in x.get('/Matrix', [1, 0, 0, 1, 0, 0])]
                    walk(x, x.get('/Resources', res), _mul(m, ctm), depth + 1)

    walk(page, page.obj.get('/Resources'), [1, 0, 0, 1, 0, 0], 0)
    big = [i for i in out['images'] if i['cover'] >= OCR_LAYER_COVER]
    total = min(sum(i['cover'] for i in out['images']), 1.0)
    vis, inv = (out['visible'], out['invisible']) if text_drawn else (0, 0)
    if vis:
        kind = 'text'
    elif inv and big:
        kind = 'ocr-layer'
    elif inv:
        kind = 'text'
    elif total >= IMAGE_ONLY_COVER:
        kind = 'image-only'
    else:
        kind = 'blank'
    scan = [i for i in out['images'] if i['cover'] >= SCAN_MIN_COVER] if kind == 'image-only' else big
    return {
        'kind': kind,
        'visible_ops': out['visible'],
        'invisible_ops': out['invisible'],
        'scan_dpi': min(i['dpi'] for i in scan) if scan else None,
        'max_cover': max((i['cover'] for i in out['images']), default=0),
        'image_cover': round(total, 3),
        'math_fonts': any(MATH_FONT.search(f) for f in out['fonts']),
    }


def empty_text_pages(path, inv):
    """Pages triaged as text (or an OCR layer) whose text operators draw no character: PDFium finds nothing but white
    space and invisible marks on them (e.g. an empty text object over a scan), and neither does pdfplumber (PDFium misses
    most of Acrobat's hidden vertical OCR text, Identity-V: such a page is not empty). Checklist 1.2, 2.1."""
    doc = pdfium.PdfDocument(path)
    try:
        cand = [
            i
            for i, x in enumerate(inv, 1)
            if x['kind'] in ('text', 'ocr-layer') and not INVISIBLE.sub('', doc[i - 1].get_textpage().get_text_range())
        ]
    finally:
        doc.close()
    if not cand:
        return []
    from lib import plumb_fix  # noqa: F401  (patches pdfplumber; import before it)
    import pdfplumber

    with pdfplumber.open(path) as pl:
        return [i for i in cand if not any(c['text'].strip() for c in pl.pages[i - 1].chars)]


def strip_empty_text(path, pages):
    """On intake's own working copy only: remove the text objects (BT … ET) from pages whose text draws no character, so
    OCRmyPDF's --mode skip, which passes over any page with a text object, OCRs them. Returns the pages changed and the
    pages that still have text operators (inside form XObjects: left as they are). The caller checks nothing visible moved."""
    done, left = [], []
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        for n in pages:
            pg = p.pages[n - 1]
            ops = list(pikepdf.parse_content_stream(pg))
            keep, inside = [], False
            for a, o in ops:
                if str(o) == 'BT':
                    inside = True
                    continue
                if str(o) == 'ET':
                    inside = False
                    continue
                if not inside:
                    keep.append((a, o))
            if len(keep) != len(ops):
                pg.obj.Contents = p.make_stream(pikepdf.unparse_content_stream(keep))
                done.append(n)
            if page_inventory(pg)['visible_ops'] or page_inventory(pg)['invisible_ops']:
                left.append(n)
        p.save(path)
    return done, left


# ------------------------------------------------------------------ two printed pages per PDF page (4.1, 4.2, 6.1-6.4)
def _gutter(img):
    """The gutter of a two-page spread in a rendered page image (as displayed), as a share of the width, or None."""
    w, h = img.size
    px = img.load()
    ink = [sum(1 for y in range(0, h, 2) if px[x, y] < 128) for x in range(w)]
    inked = sorted(v for v in ink if v > 0)
    if not inked:
        return None
    med = inked[len(inked) // 2]
    best, run_, start = None, 0, None
    for x in range(int(SPREAD_BAND[0] * w), int(SPREAD_BAND[1] * w)):
        if ink[x] < GUTTER_INK * med:
            run_ += 1
            start = x if run_ == 1 else start
            if not best or run_ > best[1]:
                best = (start, run_)
        else:
            run_ = 0
    if not best or best[1] < GUTTER_MIN * w:
        return None
    mid = best[0] + best[1] // 2
    tot = sum(ink) or 1
    if sum(ink[:mid]) / tot < SPREAD_SIDE or sum(ink[mid:]) / tot < SPREAD_SIDE:
        return None
    return round(mid / w, 3)


def _has_spanning_line(pg, gutter_share=0.5):
    """True when an unrotated landscape page has a text line crossing gutter_share * W with no wide word gap (#130)."""
    W = float(pg.width)
    if W <= 0:
        return False
    chars = [c for c in pg.chars if (c.get('text') or '').strip()]
    if len(chars) < 10:
        return False
    gx = gutter_share * W
    lo, hi, max_gap = gx - SPREAD_SPAN_MARGIN * W, gx + SPREAD_SPAN_MARGIN * W, SPREAD_SPAN_GAP * W
    chars.sort(key=lambda c: (float(c['top']), float(c['x0'])))
    lines, cur, y0 = [], [], None
    for c in chars:
        t = float(c['top'])
        if y0 is None or abs(t - y0) <= 4.0:
            cur.append(c)
            y0 = t if y0 is None else y0
        else:
            lines.append(cur)
            cur, y0 = [c], t
    if cur:
        lines.append(cur)
    for ln in lines:
        ln.sort(key=lambda c: float(c['x0']))
        if float(ln[0]['x0']) < lo and float(ln[-1]['x1']) > hi:
            # Check that characters bridge across the gutter zone without a wide column gap
            in_zone = [c for c in ln if float(c['x1']) >= lo and float(c['x0']) <= hi]
            if not in_zone:
                continue
            xs = sorted(ln, key=lambda c: float(c['x0']))
            ok = True
            for a, b in zip(xs, xs[1:]):
                if float(a['x1']) <= hi and float(b['x0']) >= lo and (float(b['x0']) - float(a['x1'])) > max_gap:
                    ok = False
                    break
            if ok:
                return True
    return False


def detect_spreads(path):
    """Pages that hold two printed pages side by side: {'pages', 'gutter': {page: share}, 'vertical_fonts', 'printed'}.
    Never splits a page. 'printed' holds the two printed page numbers when the halves' top/bottom bands show a pair that
    differ by one, and a neighbouring spread's pair is 2 higher or lower (not guessed otherwise).
    #130 filters: rotated single portrait pages (W~H_p, H~W_p), pages with text lines spanning the gutter, single-page
    +1 numbering across consecutive landscape pages, and (when no two-up page numbers are confirmed) books where >=15% (and >=3) of
    landscape text pages span the middle or <60% of landscape text pages show a gutter."""
    doc = pdfium.PdfDocument(path)
    size, gut = {}, {}
    try:
        for i in range(len(doc)):
            W, H = doc[i].get_size()
            size[i + 1] = (round(W), round(H))
        port = [(w, h) for w, h in size.values() if h > w]
        med_p = (
            (sorted(w for w, _ in port)[len(port) // 2], sorted(h for _, h in port)[len(port) // 2])
            if len(port) >= 4 and len(port) >= 0.5 * len(size)
            else None
        )

        def rotated_single(w, h):
            return (
                med_p is not None
                and abs(w - med_p[1]) <= SPREAD_ROT_TOL * med_p[1]
                and abs(h - med_p[0]) <= SPREAD_ROT_TOL * med_p[0]
            )

        land_pages = [p for p, (w, h) in size.items() if w >= SPREAD_ASPECT * h and not rotated_single(w, h)]
        for p in land_pages:
            g = _gutter(doc[p - 1].render(scale=50 / 72, grayscale=True).to_pil())
            if g:
                gut[p] = g
    finally:
        doc.close()
    if not gut:
        return None
    gut_raw = dict(gut)
    with pikepdf.open(path) as pdf:
        rot_all = {p: int(pdf.pages[p - 1].obj.get('/Rotate', 0)) % 360 for p in land_pages}
        vert_all = set()
        for p in land_pages:
            fonts = ((pdf.pages[p - 1].obj.get('/Resources') or {}).get('/Font') or {}).values()
            if any(str(f.get('/Encoding')) == '/Identity-V' or 'Vert' in str(f.get('/BaseFont') or '') for f in fonts):
                vert_all.add(p)
    from lib import plumb_fix  # noqa: F401
    import pdfplumber

    printed, cand = {}, {}
    span_pages, text_land, single_nums = set(), set(), {}
    with pdfplumber.open(path) as pl:
        for p in land_pages:
            if rot_all[p]:
                continue  # rotated page: bands and char coordinates are not as displayed
            pg = pl.pages[p - 1]
            W, H = float(pg.width), float(pg.height)
            n_ch = sum(1 for c in pg.chars if (c.get('text') or '').strip())
            if n_ch >= 20:
                text_land.add(p)
                if p not in vert_all and _has_spanning_line(pg, gut.get(p, 0.5)):
                    span_pages.add(p)
            x = gut.get(p, 0.5) * W
            nums = {'L': set(), 'R': set()}
            for top, bottom in ((0, 0.08 * H), (0.92 * H, H)):
                for side, (x0, x1) in (('L', (0, x)), ('R', (x, W))):
                    for w in pg.crop((x0, top, x1, bottom)).extract_words():
                        if re.fullmatch(r'\d{1,4}', w['text']):
                            nums[side].add(int(w['text']))
            rf = p in vert_all  # (first, second) in reading order, the second one higher
            cand[p] = [
                (r, l) if rf else (l, r) for r in nums['R'] for l in nums['L'] if (l == r + 1 if rf else r == l + 1)
            ]
            single_nums[p] = nums
    # Per-page spanning-line guard: a page with text running continuously across the middle is a single page
    for p in list(gut):
        if p in span_pages:
            del gut[p]
    if not gut:
        return None
    # Same-size landscape neighbour propagation (only non-rotated-single, non-spanning pages)
    land_set = set(land_pages)
    for p in list(gut):
        for q in (p - 1, p + 1):
            if (
                q in land_set
                and q not in gut
                and q not in span_pages
                and abs(size[q][0] - size[p][0]) <= 0.03 * size[p][0]
                and abs(size[q][1] - size[p][1]) <= 0.03 * size[p][1]
            ):
                gut[q] = 0.5
    for p, pairs in cand.items():  # a pair counts only when a neighbouring spread's pair is 2 higher or
        if p not in gut:
            continue
        ok_ = [
            (a, b)
            for a, b in pairs
            if any((a + 2 * (q - p), b + 2 * (q - p)) in cand.get(q, []) for q in (p - 1, p + 1) if q in gut)
        ]
        if len(ok_) == 1:
            printed[p] = f'{ok_[0][0]}–{ok_[0][1]}'  # lower (years in running heads do not rise by 2)
    # Book-level single-page landscape guards when no two-up page numbers are confirmed (#130)
    if not printed:
        # 1. Single-page +1 numbering on the same half (or single band number per page) across >=2 consecutive landscape pairs
        plus1 = 0
        for p in sorted(single_nums):
            if (p + 1) not in single_nums:
                continue
            a, b = single_nums[p], single_nums[p + 1]
            same_half = any((n + 1) in b[s] for s in ('L', 'R') for n in a[s])
            solo_step = (
                len(a['L'] | a['R']) == 1
                and len(b['L'] | b['R']) == 1
                and next(iter(a['L'] | a['R'])) + 1 == next(iter(b['L'] | b['R']))
            )
            if same_half or solo_step:
                plus1 += 1
        if plus1 >= 2:
            return None
        # 2. Spanning-line share and gutter consistency across landscape text pages (multi-page landscape books)
        if len(text_land) >= 3:
            if len(span_pages) >= SPREAD_SPAN_BOOK_MIN and len(span_pages) / len(text_land) >= SPREAD_SPAN_BOOK_SHARE:
                return None
            gut_text = sum(1 for p in text_land if p in gut_raw and p not in span_pages)
            if gut_text / len(text_land) < SPREAD_CONSIST_MIN:
                return None
    pages = sorted(gut)
    return {
        'pages': pages,
        'gutter': gut,
        'rotation': {p: rot_all[p] for p in pages if rot_all[p]},
        'vertical_fonts': sorted(p for p in pages if p in vert_all),
        'printed': printed,
    }


def reorder_spreads(path, spreads, right_first):
    """After auto-tag, on spread pages only: reorder the tagger's elements of each page by half (the right half first for
    vertical CJK, else the left). Within a half, vertical CJK runs right to left by position; otherwise the tagger's order stays. Only the tree order changes, never page content.
    Returns (per page: the switches between halves before and after, the elements that span the gutter;
    the pages left in the tagger's order, with the reason)."""
    from lib import plumb_fix  # noqa: F401
    import pdfplumber

    out = {}
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        st = pdf.Root.get('/StructTreeRoot')
        if st is None:
            return out, {p: 'no tag tree' for p in spreads['pages']}
        doc_el = st.K[0] if isinstance(st.K, pikepdf.Array) and len(st.K) == 1 else st.K
        if not isinstance(doc_el, pikepdf.Dictionary) or not isinstance(doc_el.get('/K'), pikepdf.Array):
            return out, {p: 'the tag tree is not one flat list under Document' for p in spreads['pages']}
        kids = list(doc_el.K)
        idx = _page_index(pdf)
        changed = False
        left = {}
        with pdfplumber.open(path) as pl:
            for p in spreads['pages']:
                pobj = pdf.pages[p - 1].obj
                slots = [
                    k
                    for k, c in enumerate(kids)
                    if isinstance(c, pikepdf.Dictionary) and '/Pg' in c and idx.get(c.Pg.objgen) == p
                ]
                if len(slots) < 2:
                    left[p] = 'fewer than 2 tagged elements on the page'
                    continue
                pg = pl.pages[p - 1]
                W, H = float(pg.width), float(pg.height)
                rot = spreads.get('rotation', {}).get(p, 0)

                def share(x, top):  # position across the page as displayed (after /Rotate)
                    return {0: x / W, 90: 1 - top / H, 180: 1 - x / W, 270: top / H}.get(rot, x / W)

                xs = collections.defaultdict(list)
                for c in pg.chars:
                    if c.get('mcid') is not None and c['text'].strip():
                        xs[c['mcid']].append(share((c['x0'] + c['x1']) / 2, (c['top'] + c['bottom']) / 2))
                boxes = None
                g = spreads['gutter'][p]
                side, span, ctr = {}, [], {}
                for k in slots:
                    mc, todo = [], [kids[k]]
                    while todo:  # the element's MCIDs on this page
                        e = todo.pop()
                        if isinstance(e, int):
                            mc.append(int(e))
                            continue
                        if isinstance(e, pikepdf.Array):
                            todo.extend(list(e))
                            continue
                        if not isinstance(e, pikepdf.Dictionary):
                            continue
                        if e.get('/Type') == '/MCR' and '/MCID' in e:
                            mc.append(int(e.MCID))
                            continue
                        if '/K' in e:
                            todo.append(e.K)
                    v = [x for m in mc for x in xs.get(m, [])]
                    if not v and mc:  # a figure: its image box
                        boxes = boxes if boxes is not None else _mcid_image_boxes(pdf.pages[p - 1], None)
                        v = [share((b[0] + b[2]) / 2, H - (b[1] + b[3]) / 2) for m in mc for b in [boxes.get(m)] if b]
                    if not v:
                        side[k] = None
                        continue
                    ctr[k] = sum(v) / len(v)
                    first = [s > g if right_first else s < g for s in v]
                    side[k] = sum(first) * 2 >= len(first)
                    if min(sum(first), len(first) - sum(first)) >= 0.2 * len(first):
                        span.append(k)
                known = [side[k] for k in slots if side[k] is not None]
                if not known:
                    left[p] = 'no element with text or an image on the page'
                    continue
                last = known[0]
                for k in slots:  # an element with no content of its own goes with the one before it
                    if side[k] is None:
                        side[k] = last
                    last = side[k]
                seq = lambda order: ''.join('A' if side[k] else 'B' for k in order)
                before = seq(slots)
                for k in slots:
                    ctr.setdefault(k, None)
                lastc = next((ctr[k] for k in slots if ctr[k] is not None), 0.5)
                for k in slots:  # likewise for position
                    if ctr[k] is None:
                        ctr[k] = lastc
                    lastc = ctr[k]
                # vertical CJK: columns run right to left within a half too (the tagger's xycut reads them left to right)
                new = sorted(slots, key=lambda k: (0 if side[k] else 1, -ctr[k] if right_first else 0, slots.index(k)))
                after = seq(new)
                span_names = [str(kids[k].get('/S')) for k in span][:10]
                reordered = [kids[k] for k in new]
                for slot, el in zip(slots, reordered):
                    kids[slot] = el
                sw = lambda s: sum(1 for a, b in zip(s, s[1:]) if a != b)
                out[p] = {
                    'switches_before': sw(before),
                    'switches_after': sw(after),
                    'elements': len(slots),
                    'reordered': new != slots,
                    'spanning': span_names,
                }
                changed = changed or new != slots  # saved when any page's order changed (also only within a half)
        if changed:
            doc_el.K = pikepdf.Array(kids)
            pdf.save(path)
    return out, left


def spread_why(sp, done):
    """The CHECK text for spread pages: what is planned (done=None, plan-only or before auto-tagging) or what the reorder did."""
    rf = sp.get('order', '').startswith('right')
    how = f'half by half, {sp.get("order")}' + (
        '; within a half the body columns run right to left by position, and running heads, '
        'page numbers, ruby and stray OCR fragments go where their position falls'
        if rf
        else "; within a half the tagger's order is kept"
    )
    if done is None:
        what = f'Planned: after auto-tagging, the tag tree is put in reading order {how}'
    else:
        moved = [p for p, v in (done.get('pages') or {}).items() if v.get('reordered')]
        left = done.get('left_as_tagged') or {}
        what = (
            f'The tag tree was reordered on {len(moved)} of the {len(sp["pages"])} pages: {how}'
            + (f"; {len(left)} left in the tagger's order ({'; '.join(sorted(set(left.values())))})" if left else '')
            + (
                f"; on {len(sp['pages']) - len(moved) - len(left)} the tagger's order was already right"
                if len(sp['pages']) - len(moved) - len(left)
                else ''
            )
        )
    pr = sp.get('printed') or {}
    return (
        'these pages each hold two printed pages side by side (a spread; pages are never split). '
        + what
        + (
            f'. Both printed page numbers were read on {len(pr)} of them and are cited as "PDF N (printed a–b)"'
            if pr
            else ''
        )
        + ': a person checks the reading order and the page numbers'
    )


# ------------------------------------------------------------------ the existing tag tree (checklist 10.5)
def _page_index(pdf):
    return {pg.obj.objgen: n for n, pg in enumerate(pdf.pages, 1)}


def _mcid_image_boxes(page, mcids):
    """The box (PDF user space) of the images drawn inside marked content with these MCIDs on one page: {mcid: [x0, y0, x1, y1]}."""
    out = {}
    try:
        ops = pikepdf.parse_content_stream(page)
    except Exception:
        return out
    ctm, stk, open_mc, xo = [1, 0, 0, 1, 0, 0], [], [], (page.obj.get('/Resources') or {}).get('/XObject') or {}
    for a, o in ops:
        o = str(o)
        if o == 'q':
            stk.append(ctm)
        elif o == 'Q' and stk:
            ctm = stk.pop()
        elif o == 'cm':
            ctm = _mul([float(x) for x in a], ctm)
        elif o == 'BDC':
            open_mc.append(int(a[1].MCID) if isinstance(a[1], pikepdf.Dictionary) and '/MCID' in a[1] else None)
        elif o == 'BMC':
            open_mc.append(None)
        elif o == 'EMC' and open_mc:
            open_mc.pop()
        elif o == 'Do' and open_mc and (mcids is None or open_mc[-1] in mcids):  # None: every MCID
            x = xo.get(a[0])
            if x is None or x.get('/Subtype') != '/Image':
                continue
            pts = [
                (ctm[0] * u + ctm[2] * v + ctm[4], ctm[1] * u + ctm[3] * v + ctm[5])
                for u, v in ((0, 0), (1, 0), (0, 1), (1, 1))
            ]
            box = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
            old = out.get(open_mc[-1])
            out[open_mc[-1]] = [
                round(v, 1)
                for v in (
                    box
                    if old is None
                    else [min(old[0], box[0]), min(old[1], box[1]), max(old[2], box[2]), max(old[3], box[3])]
                )
            ]
    return out


def tag_status(pdf, figures=False, page_figure_trees=True):
    """('untagged' | 'placeholder' | 'tagged', details). A tree with no text-bearing element (TEXT_BEARING, after RoleMap) is a
    placeholder: it says nothing about the text's structure, so intake treats the book as untagged. MarkInfo is recorded
    but does not decide it (12 of the sponsors' 148 have full trees with MarkInfo missing or Marked false).
    figures=True also lists every Figure's /Alt or /ActualText with its page, MCIDs and image box."""
    st = pdf.Root.get('/StructTreeRoot')
    mi = pdf.Root.get('/MarkInfo')
    info = {'markinfo': None if mi is None else bool(mi.get('/Marked', False))}
    if st is None or st.get('/K') is None or isinstance(st.K, pikepdf.Array) and len(st.K) == 0:
        return 'untagged', info
    rolemap = {str(k): str(v) for k, v in (st.get('/RoleMap') or {}).items()}
    counts, figs, seen, todo = collections.Counter(), [], set(), [st.K]
    pages = _page_index(pdf) if figures else {}
    while todo:
        k = todo.pop()
        if isinstance(k, pikepdf.Array):
            todo.extend(list(k))
            continue
        if not isinstance(k, pikepdf.Dictionary) or k.get('/Type') in ('/MCR', '/OBJR'):
            continue
        if k.is_indirect:
            if k.objgen in seen:
                continue
            seen.add(k.objgen)
        s = k.get('/S')
        if s is None:
            continue
        role = rolemap.get(str(s), str(s))
        counts[role] += 1
        if figures and role == '/Figure':
            kids = k.get('/K')
            kids = list(kids) if isinstance(kids, pikepdf.Array) else [kids]
            mcids = [int(x) for x in kids if isinstance(x, int)] + [
                int(x.MCID)
                for x in kids
                if isinstance(x, pikepdf.Dictionary) and x.get('/Type') == '/MCR' and '/MCID' in x
            ]
            pg = k.get('/Pg') or next(
                (x.get('/Pg') for x in kids if isinstance(x, pikepdf.Dictionary) and '/Pg' in x), None
            )
            alt = str(k.Alt).rstrip('\x00') if '/Alt' in k else None
            figs.append(
                {
                    'page': pages.get(pg.objgen) if pg is not None else None,
                    'mcids': mcids,
                    'alt': alt,
                    'actual_text': str(k.ActualText).rstrip('\x00') if '/ActualText' in k else None,
                    'kind': None
                    if alt is None
                    else ('placeholder' if PUBLISHER_PLACEHOLDER_ALT.fullmatch(alt) else 'publisher'),
                }
            )
        if '/K' in k:
            todo.append(k.K)
    info.update(
        {
            'elements': dict(counts.most_common()),
            'text_elements': sum(v for r, v in counts.items() if r in TEXT_BEARING),
        }
    )
    pft = None
    if (
        page_figure_trees and info['text_elements'] and counts.get('/Figure', 0) >= PAGE_FIGURE_TREE * len(pdf.pages)
    ):  # #122: cheap test first
        cov = page_figure_coverage(pdf)
        if cov['figure_page_share'] >= PAGE_FIGURE_TREE and cov['text_page_share'] <= PAGE_FIGURE_TEXT:
            pft = info['page_figure_tree'] = cov
    if figures:
        figs.sort(key=lambda f: (f['page'] or 0, f['mcids']))
        for f in figs:
            if f['page'] and f['mcids']:
                boxes = _mcid_image_boxes(pdf.pages[f['page'] - 1], set(f['mcids']))
                if boxes:
                    b = list(boxes.values())
                    f['image_box'] = [
                        min(x[0] for x in b),
                        min(x[1] for x in b),
                        max(x[2] for x in b),
                        max(x[3] for x in b),
                    ]
        info['figures'] = figs
    return ('tagged' if info['text_elements'] and not pft else 'placeholder'), info


def page_figure_coverage(pdf):
    """#122: how much of a tag tree is page-sized Figures. {'figure_pages': pages with a Figure whose marked content draws an
    image covering PAGE_FIGURE_COVER+ of the visible page (through forms, by the ParentTree), 'text_pages': pages reached
    by a text-bearing element (TEXT_BEARING after RoleMap, by /Pg of the element or its content), and both as shares}."""
    st = pdf.Root.get('/StructTreeRoot')
    n_pages = len(pdf.pages)
    rolemap = {str(k): str(v) for k, v in (st.get('/RoleMap') or {}).items()}
    role = lambda e: rolemap.get(str(e.get('/S')), str(e.get('/S')))
    pidx = _page_index(pdf)
    pt = {}

    def nums(nd, d=0):
        if '/Nums' in nd:
            a = nd.Nums
            for k in range(0, len(a) - 1, 2):
                pt[int(a[k])] = a[k + 1]
        for kid in nd.get('/Kids', []) if d < 20 else []:
            nums(kid, d + 1)

    if '/ParentTree' in st:
        nums(st.ParentTree)
    text_pages, seen, todo = set(), set(), [(st.get('/K'), None)]
    while todo:  # pages reached by text-bearing elements
        k, pg = todo.pop()
        if isinstance(k, pikepdf.Array):
            todo.extend((x, pg) for x in k)
            continue
        if not isinstance(k, pikepdf.Dictionary):
            continue
        if '/S' not in k:
            continue  # a marked-content or object reference: read with its element
        if k.is_indirect:
            if k.objgen in seen:
                continue
            seen.add(k.objgen)
        p = pidx.get(k.Pg.objgen) if '/Pg' in k else pg
        if role(k) in TEXT_BEARING:
            ks = k.get('/K')
            ks = list(ks) if isinstance(ks, pikepdf.Array) else [ks]
            for x in ks:  # MCIDs, as numbers or references ({/MCID n /Stm …}: /Type and /Pg optional)
                if isinstance(x, int):
                    text_pages.add(p)
                elif isinstance(x, pikepdf.Dictionary) and '/MCID' in x:
                    text_pages.add(pidx.get(x.Pg.objgen) if '/Pg' in x else p)
        if '/K' in k:
            todo.append((k.K, p))
    text_pages.discard(None)
    fig_pages = set()
    for n, pg in enumerate(pdf.pages, 1):  # pages whose Figure draws a page-sized image
        vr = visible_rect(pg)
        found = []

        def walk(owner, res, ctm, arr, depth, outer=None):  # outer: (MCID, ParentTree array) open around this form
            try:
                ops = pikepdf.parse_content_stream(owner)
            except Exception:
                return
            xo = (res or {}).get('/XObject') or {}
            stk, mc = [], []
            for ins in ops:
                o, a = str(ins.operator), ins.operands
                if o == 'q':
                    stk.append(ctm)
                elif o == 'Q' and stk:
                    ctm = stk.pop()
                elif o == 'cm':
                    ctm = _mul([float(x) for x in a], ctm)
                elif o == 'BDC':
                    mc.append(int(a[1].MCID) if isinstance(a[1], pikepdf.Dictionary) and '/MCID' in a[1] else None)
                elif o == 'BMC':
                    mc.append(None)
                elif o == 'EMC' and mc:
                    mc.pop()
                elif o == 'Do':
                    x = xo.get(a[0])
                    if x is None:
                        continue
                    if x.get('/Subtype') == '/Image':
                        m = next((v for v in reversed(mc) if v is not None), None)
                        a_ = arr
                        if m is None and outer:
                            m, a_ = outer
                        el = a_[m] if isinstance(a_, pikepdf.Array) and m is not None and m < len(a_) else None
                        if (
                            isinstance(el, pikepdf.Dictionary)
                            and role(el) == '/Figure'
                            and visible_cover(ctm, vr) >= PAGE_FIGURE_COVER
                        ):
                            found.append(True)
                            return
                    elif x.get('/Subtype') == '/Form' and depth < 3:
                        farr = pt.get(int(x.StructParents)) if '/StructParents' in x else arr
                        m = next((v for v in reversed(mc) if v is not None), None)
                        walk(
                            x,
                            x.get('/Resources', res),
                            _mul([float(v) for v in x.get('/Matrix', [1, 0, 0, 1, 0, 0])], ctm),
                            farr,
                            depth + 1,
                            (m, arr) if m is not None else outer,
                        )
                        if found:
                            return

        walk(
            pg,
            pg.obj.get('/Resources'),
            [1, 0, 0, 1, 0, 0],
            pt.get(int(pg.obj.StructParents)) if '/StructParents' in pg.obj else None,
            0,
        )
        if found:
            fig_pages.add(n)
    return {
        'figure_pages': len(fig_pages),
        'text_pages': len(text_pages),
        'figure_page_share': round(len(fig_pages) / max(n_pages, 1), 3),
        'text_page_share': round(len(text_pages) / max(n_pages, 1), 3),
    }


def tagged(pdf, page_figure_trees=True):
    """A real tag tree (text-bearing elements), not a placeholder: intake leaves such a book alone. page_figure_trees=False
    (the check after auto-tagging): a tree of page-sized figures counts too, since the tagger's own tree of a picture book
    is one figure per page."""
    return tag_status(pdf, page_figure_trees=page_figure_trees)[0] == 'tagged'


def remove_tag_tree(path):
    """On intake's own working copy only: drop the placeholder tree (StructTreeRoot, MarkInfo, StructParents/StructParent
    on pages, annotations and forms) so the book is auto-tagged as untagged. Marked-content operators stay in the pages;
    page appearance and text do not change (checked by the caller)."""
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        for k in ('/StructTreeRoot', '/MarkInfo'):
            if k in p.Root:
                del p.Root[k]
        for pg in p.pages:
            if '/StructParents' in pg.obj:
                del pg.obj['/StructParents']
            for a in pg.obj.get('/Annots') or []:
                if isinstance(a, pikepdf.Dictionary) and '/StructParent' in a:
                    del a['/StructParent']
            for x in ((pg.obj.get('/Resources') or {}).get('/XObject') or {}).values():
                if isinstance(x, pikepdf.Stream) and '/StructParents' in x:
                    del x['/StructParents']
        p.save(path)


def scripts(text):
    c = collections.Counter()
    for ch in text:
        o = ord(ch)
        if 0x3040 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF:
            c['kana'] += 1
        elif 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF:
            c['hangul'] += 1
        elif 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF:
            c['han'] += 1
        elif ch.isalpha() and o < 0x250 or 0x1E00 <= o <= 0x1EFF:
            c['latin'] += 1
        elif 0xE000 <= o <= 0xF8FF:
            c['private_use'] += 1
        elif ch.isalpha():
            c['other'] += 1
    return c


def private_use_ranges(counter):
    """Private-use code points grouped into the known ranges (PUA_NAMED) and runs of consecutive other codes."""
    out, other = [], sorted(o for o in counter if not any(a <= o <= b for a, b, _ in PUA_NAMED))
    for a, b, what in PUA_NAMED:
        n = sum(v for o, v in counter.items() if a <= o <= b)
        if n:
            out.append({'range': f'U+{a:04X}–U+{b:04X}', 'what': what, 'count': n})
    run = []
    for o in other + [None]:
        if run and (o is None or o != run[-1] + 1):
            out.append(
                {
                    'range': f'U+{run[0]:04X}' + (f'–U+{run[-1]:04X}' if len(run) > 1 else ''),
                    'what': 'other private-use codes',
                    'count': sum(counter[x] for x in run),
                }
            )
            run = []
        if o is not None:
            run.append(o)
    return sorted(out, key=lambda r: -r['count'])


def word_breaks(tp):
    """(space characters, gap-only breaks, narrow gap-only breaks) on one PDFium text page. A gap-only break is a space
    PDFium made up from a gap between letters. The gap is measured between advance widths (PDFium's loose character box
    runs from a glyph's origin to origin + advance, which is what a text extractor uses), relative to the type size
    (font size x text matrix scale); under NARROW_GAP it is narrow."""
    R = pdfium_raw
    n = R.FPDFText_CountChars(tp.raw)
    real = gen = narrow = 0
    a, b, m = R.FS_RECTF(), R.FS_RECTF(), R.FS_MATRIX()

    def size(i):
        R.FPDFText_GetMatrix(tp.raw, i, m)
        return R.FPDFText_GetFontSize(tp.raw, i) * math.hypot(m.a, m.b)

    for c in range(n):
        if R.FPDFText_GetUnicode(tp.raw, c) != 32:
            continue
        if R.FPDFText_IsGenerated(tp.raw, c) != 1:
            real += 1
            continue
        gen += 1
        if (
            not 0 < c < n - 1
            or R.FPDFText_GetUnicode(tp.raw, c - 1) in (9, 10, 13, 32)
            or R.FPDFText_GetUnicode(tp.raw, c + 1) in (9, 10, 13, 32)
        ):
            continue
        R.FPDFText_GetLooseCharBox(tp.raw, c - 1, a)
        R.FPDFText_GetLooseCharBox(tp.raw, c + 1, b)
        sz = max(size(c - 1), size(c + 1))
        if sz <= 0 or abs(a.bottom - b.bottom) > 0.3 * sz:
            continue  # not on one horizontal line
        if (b.left - a.right) / sz < NARROW_GAP:
            narrow += 1
    return real, gen, narrow


INVISIBLE = re.compile('\\s|[\x00-\x1f\x7f-\x9f\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff\ufffe\uffff]')
# white space and the invisible marks PDFium adds to page text (U+FFFE at a line-end
#   hyphen, U+200B): only these are left out when text outside the page is counted
FRONT_DIGITAL = 2  # digital text only on the first pages: a cover added in front of a scanned book


def text_scope(text_pages, ocrl, ol):
    """Which of the two text tests speaks for the book (#227): {'digital_pages', 'scanned_pages', 'front': the digital pages when they
    are only a cover or title page before a scanned book, 'body': 'scanned' | 'digital', 'body_scored': sample pages compared}. body is
    'scanned' only when every digital page is one of the first FRONT_DIGITAL pages: one digital chapter keeps the digital test's word."""
    sc = set(ocrl)
    dig = [p for p in text_pages if p not in sc]
    scanned = bool(sc) and all(p <= FRONT_DIGITAL for p in dig)
    return {
        'digital_pages': len(dig),
        'scanned_pages': len(sc),
        'front': dig if scanned else [],
        'body': 'scanned' if scanned else 'digital',
        **({'body_scored': (ol or {}).get('scored') or 0} if scanned else {}),
    }


def text_layer_note(tt, ol):
    """(words, check) about a digital-text test that scored too few pages, or None. Over a scanned book that test only sees the
    cover (all 405 surveyed books), so the scanned pages' own test decides: agreement is a note that claims no more than it
    showed; too few pages compared is a CHECK; a doubtful, unusable or unscored layer already has its own CHECK (OCR layer …)."""
    if tt.get('verdict') != 'not enough pages scored':
        return None
    s = tt.get('scope') or {}
    n = tt.get('scored') or 0
    m = s.get('body_scored') or 0
    few = lambda k: f'only {k} sample page{"s" if k != 1 else ""} could be scored (fewer than {MIN_SCORED})'
    if s.get('body') != 'scanned':
        return (
            f'{few(n)}: the {"digital text" if s.get("scanned_pages") else "text layer"} was not tested enough; a person should compare a few pages by eye',
            True,
        )
    if (ol or {}).get('verdict') != 'usable':
        return None
    if m < MIN_SCORED:
        return (
            f'{few(m)} on the scanned pages: their existing OCR text was not tested enough; a person should compare a few pages by eye',
            True,
        )
    front = s.get('front') or []
    return (
        f'the existing OCR text of the scanned pages closely matches a second machine reading on {m} sample pages. Two machines can make the '
        'same mistake, and no person has read it'
        + (
            f'. The digital page{"s" if len(front) > 1 else ""} in front (PDF {", ".join(map(str, front))}) '
            f'{"were" if len(front) > 1 else "was"} not tested'
            if front and not n
            else ''
        ),
        False,
    )


def layer_scan(doc, text_pages):
    """Every text page: its text, the part inside the visible page area (CropBox), private-use characters (3.6),
    characters outside the visible area, and word breaks (3.4). Local, no OCR."""
    out = {
        'text': {},
        'visible': {},
        'pua': collections.Counter(),
        'pua_pages': [],
        'outside': {},
        'gaps': [],
        'narrow': {},
        'real': 0,
        'gen': 0,
        'narrow_total': 0,
    }
    for i in text_pages:
        page = doc[i - 1]
        tp = page.get_textpage()
        t = out['text'][i] = tp.get_text_range()
        out['visible'][i] = tp.get_text_bounded(*page.get_cropbox())
        k = [ord(ch) for ch in t if 0xE000 <= ord(ch) <= 0xF8FF]
        if k:
            out['pua'].update(k)
            out['pua_pages'].append(i)
        n_out = len(INVISIBLE.sub('', t)) - len(INVISIBLE.sub('', out['visible'][i]))
        if n_out >= OUTSIDE_MIN_CHARS:
            out['outside'][i] = n_out
        r_, g_, nw = word_breaks(tp)
        out['real'] += r_
        out['gen'] += g_
        out['narrow_total'] += nw
        if r_ + g_ >= GAP_MIN_BREAKS and g_ / (r_ + g_) > GAP_SHARE:
            out['gaps'].append(i)
        if nw:
            out['narrow'][i] = nw
    return out


# ------------------------------------------------------------------ OCR helpers (Tesseract directly for the 1.2 test)
def render(doc, i, dpi, path):
    doc[i].render(scale=dpi / 72, grayscale=True).to_pil().save(path)


def tesseract(args, env=None):
    """Runs Tesseract. env: its environment when several pages are read at once (read_each); None keeps intake's own."""
    return run(['tesseract', *args], **({'env': env} if env is not None else {}))


def tesseract_text(img, lang, env=None):
    r = tesseract([img, 'stdout', '-l', lang, '--psm', '3'], env)
    if r.returncode:
        raise RuntimeError(f'tesseract failed: {r.stderr.strip()[:200]}')
    return r.stdout


def osd_detail(img, env=None):
    """Tesseract's script detection on a page image: {script, orient_conf, script_conf} (None where it printed none)."""
    r = tesseract([img, 'stdout', '--psm', '0'], env)
    num = lambda k: (lambda m: float(m.group(1)) if m else None)(re.search(k + r':\s*([-\d.]+)', r.stdout))
    m = re.search(r'Script:\s*(\S+)', r.stdout)
    return {
        'script': m.group(1) if m else None,
        'orient_conf': num('Orientation confidence'),
        'script_conf': num('Script confidence'),
    }


QUOTES = str.maketrans(
    {
        '‘': "'",
        '’': "'",
        '‚': "'",
        '‛': "'",
        '“': '"',
        '”': '"',
        '„': '"',
        '–': '-',
        '—': '-',
        '−': '-',
        '‐': '-',
        '‑': '-',
        ' ': ' ',
        '­': '',
    }
)


def is_cjk(ch):
    o = ord(ch)
    return (
        0x3040 <= o <= 0x30FF
        or 0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0xAC00 <= o <= 0xD7AF
        or 0xFF00 <= o <= 0xFFEF
    )


def norm(t):
    t = unicodedata.normalize('NFKC', t).translate(QUOTES)
    t = re.sub(r'-\s*\n\s*', '', t)  # a word hyphenated at a line end counts once
    return ''.join(
        ch for ch in t.lower() if not ch.isspace() and not is_cjk(ch) and ch != '_'
    )  # OCR never reads fill-in rules


def marked_letters(t):
    """Letters carrying a diacritic (tone marks, accents, breves: anything that decomposes with a combining mark)."""
    return sum(
        1 for ch in t if ch.isalpha() and any(unicodedata.combining(c) for c in unicodedata.normalize('NFD', ch))
    )


def strip_marks(t):
    return ''.join(c for c in unicodedata.normalize('NFD', t) if not unicodedata.combining(c))


def marked_vowels(t):
    """Vowels carrying a mark (ö ŏ ù ā …): what romanized and accented text has, and stray OCR marks rarely are."""
    return sum(
        1
        for ch in t
        if ch.isalpha()
        and unicodedata.normalize('NFD', ch)[0].lower() in 'aeiouy'
        and any(unicodedata.combining(c) for c in unicodedata.normalize('NFD', ch))
    )


def word_vowels(t):
    """The marked vowels that stand in ordinary words: 3 letters or more, in small letters, capitals or one capital first (#227). Math read as
    letters ("mè", "iôK") has few of them."""
    n = 0
    for w in re.findall(r'[^\W\d_]{3,}', unicodedata.normalize('NFC', t)):
        b = ''.join(
            ch for ch in w if unicodedata.category(ch) != 'Lm'
        )  # the ʻokina has no case: ʻŌhiʻa is one capital first
        if b.isupper() or b[1:].islower():
            n += marked_vowels(w)
    return n


def norm_cjk(t):
    """norm() with CJK characters kept: for comparing CJK OCR layers."""
    t = unicodedata.normalize('NFKC', t).translate(QUOTES)
    t = re.sub(r'-\s*\n\s*', '', t)
    return ''.join(ch for ch in t.lower() if not ch.isspace() and ch != '_')


def tesseract_words(img, lang, env=None):
    """Tesseract's words with their confidence, and the text they make (one line per Tesseract line)."""
    import csv, io

    r = tesseract([img, 'stdout', '-l', lang, '--psm', '3', 'tsv'], env)
    if r.returncode:
        raise RuntimeError(f'tesseract failed: {r.stderr.strip()[:200]}')
    words, lines = [], collections.OrderedDict()
    for w in csv.DictReader(io.StringIO(r.stdout), delimiter='\t', quoting=csv.QUOTE_NONE):
        t = (w.get('text') or '').strip()
        if not t:
            continue
        words.append((t, float(w.get('conf') or -1)))
        lines.setdefault((w.get('block_num'), w.get('par_num'), w.get('line_num')), []).append(t)
    return words, '\n'.join(' '.join(v) for v in lines.values())


def math_symbols(t):
    """Math symbols (Unicode Sm, apart from + = < > | ~ ¬ and arrows, which glosses use: dakine's →), Greek letters and
    math alphanumerics in a text."""
    return sum(
        1
        for ch in t
        if unicodedata.category(ch) == 'Sm'
        and ch not in '+=<>|~¬'
        and not 0x2190 <= ord(ch) <= 0x21FF
        or 0x370 <= ord(ch) <= 0x3FF
        or 0x1D400 <= ord(ch) <= 0x1D7FF
    )


def cer(ocr, layer):
    """Edits needed to turn the OCR text into the text layer, per OCR character (difflib alignment)."""
    sm = difflib.SequenceMatcher(None, ocr, layer, autojunk=False)
    edits = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != 'equal')
    return edits / max(len(ocr), 1)


def bag_diff(ocr, layer):
    """Same characters in any order (the any-order error rate): tells a reading-order difference from wrong characters."""
    a, b = collections.Counter(ocr), collections.Counter(layer)
    return sum(((a - b) + (b - a)).values()) / max(len(ocr), 1)


WORDLIKE = re.compile(r'^[^\W\d_]{2,}$')


def textlike(text):
    toks = [t.strip('.,;:!?()[]"\'') for t in text.split()]
    toks = [t for t in toks if t]
    good = [t for t in toks if WORDLIKE.match(t) and re.search(r'[aeiouyAEIOUY]', t) or any(is_cjk(c) for c in t)]
    return len(good) >= TEXTLIKE_WORDS and len(good) / max(len(toks), 1) >= TEXTLIKE_SHARE, len(good), len(toks)


def cjk_char(ch):
    o = ord(ch)
    return (
        0x3040 <= o <= 0x30FF
        or 0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0xAC00 <= o <= 0xD7AF
        or 0xF900 <= o <= 0xFAFF
    )


def cjk_letter(ch):
    """A CJK character excluding katakana punctuation/prolongation/iteration marks (・ーヽヾゝゞゟヿ゠) that Tesseract misreads from rules/dashes."""
    return cjk_char(ch) and ch not in CJK_NOISE


def cjk_probe_tsv(stdout):
    """Parse Tesseract `--psm 3 tsv` output from a page image rendered at OCR_DPI (300 dpi: h >= CJK_PROBE_MIN_H px assumes
    300 dpi, ~3.4 pt). Returns {'n60', 'd60', 'med60', 'cn', 'cd', 'ln2', 'read'}:
      read: the letters and digits of any script at conf >= CJK_PROBE_WEAK_CONF (60);
      n60, d60, med60: all CJK characters at conf >= CJK_PROBE_WEAK_CONF (60) and their median confidence;
      cn, cd: clean CJK letters at conf >= CJK_PROBE_CONF (80) in pure-CJK tokens (no ASCII letters) with glyph height
              >= 14 px and per-character width/height in [0.35, 2.5];
      ln2: clean CJK letters sitting on TSV lines with at least 2 clean CJK letters.
    With 'apart': {'cn', 'cd', 'n60'}, the same counts without a single kana between Latin letters (reread.lone_kana), when the page
    has one. Only the comparison after a new reading uses it: the triage and the CJK stop keep the full counts."""
    import csv, io

    c60, confs60, clean = [], [], []
    apart60, apart = [], []
    read = 0
    by_line = collections.defaultdict(list)
    lo_asp, hi_asp = CJK_PROBE_ASP
    rows = list(csv.DictReader(io.StringIO(stdout or ''), delimiter='\t', quoting=csv.QUOTE_NONE))
    lone = reread.lone_kana(rows)
    for i, w in enumerate(rows):
        txt = (w.get('text') or '').strip()
        if not txt:
            continue
        try:
            conf = float(w.get('conf') or -1)
        except ValueError:
            continue
        if conf < CJK_PROBE_WEAK_CONF:
            continue
        cj60 = [ch for ch in txt if cjk_char(ch)]
        read += sum(ch.isalnum() for ch in txt)
        if cj60:
            c60.extend(cj60)
            confs60.extend([conf] * len(cj60))
            if i not in lone:
                apart60.extend(cj60)
        if conf < CJK_PROBE_CONF:
            continue
        cj = [ch for ch in txt if cjk_letter(ch)]
        if not cj or any(ch.isascii() and ch.isalpha() for ch in txt):
            continue
        try:
            bw, bh = int(w.get('width') or 0), int(w.get('height') or 0)
            blk, par, ln = int(w.get('block_num') or 0), int(w.get('par_num') or 0), int(w.get('line_num') or 0)
        except ValueError:
            continue
        if bh >= CJK_PROBE_MIN_H and lo_asp <= (bw / max(len(txt), 1)) / bh <= hi_asp:
            clean.extend(cj)
            by_line[(blk, par, ln)].extend(cj)
            if i not in lone:
                apart.extend(cj)
    sc = scripts(''.join(clean))  # review 08 §3 C: which CJK script the clean letters are in (cjk_script below)
    return {
        'n60': len(c60),
        'd60': len(set(c60)),
        'med60': round(statistics.median(confs60), 1) if confs60 else 0.0,
        'cn': len(clean),
        'cd': len(set(clean)),
        'ln2': sum(len(v) for v in by_line.values() if len(v) >= 2),
        'read': read,
        'kana': sc.get('kana', 0),
        'hangul': sc.get('hangul', 0),
        'han': sc.get('han', 0),
        **({'apart': {'cn': len(apart), 'cd': len(set(apart)), 'n60': len(apart60)}} if lone else {}),
    }


SCRIPT_SHARE, SCRIPT_MIN = 0.2, 10  # review 08 §3 C: kana (or Hangul) read as at least this share of a page's clean CJK


#   letters, and at least this many, name the script; a few kana in Chinese text
#   are Tesseract's misreadings (ロ for 口), never Japanese
def cjk_script(p):
    """The CJK script a probe read on a page: 'kana' (Japanese), 'hangul' (Korean), 'han' (Han characters only: Chinese
    or Japanese), or None (no clean CJK letters, or a probe made before the counts were kept)."""
    if not isinstance(p, dict) or 'kana' not in p:
        return None
    cn = max(p.get('cn') or 0, 1)
    for k in ('kana', 'hangul'):
        if p[k] >= SCRIPT_MIN and p[k] >= SCRIPT_SHARE * cn:
            return k
    return 'han' if p.get('han') else None


def cjk_probe(img, langs, distinct=False, detail=False, env=None):
    """CJK characters Tesseract reads on a page image rendered at OCR_DPI (300 dpi: h >= 14 px assumes 300 dpi), with the
    CJK packs only. detail=True returns the full cjk_probe_tsv() dict; distinct=True returns (n60, d60); default returns cn.
    env: as in tesseract()."""
    r = tesseract([img, 'stdout', '-l', langs, '--psm', '3', 'tsv'], env)
    p = cjk_probe_tsv(r.stdout)
    if detail:
        return p
    return (p['n60'], p['d60']) if distinct else p['cn']


def four_ways(doc, n, tmp, jobs):
    """{angle: Tesseract's words (TSV)} of a page turned by 0, 90, 180 and 270 degrees, counterclockwise (#227, lib/sideways.py). Layout mode 6
    never turns the page by itself. English letters only: the words are compared with the book's own, so no language is guessed."""
    from concurrent.futures import ThreadPoolExecutor

    im = doc[n - 1].render(scale=sideways.DPI / 72).to_pil().convert('L')
    env = dict(os.environ, OMP_THREAD_LIMIT='1')

    def one(a):
        png = os.path.join(tmp, f'side{n}_{a}.png')
        im.rotate(-a, expand=True).save(png)
        try:
            with places.place():
                r = tesseract([png, 'stdout', '-l', 'eng', '--dpi', str(sideways.DPI), '--psm', '6', 'tsv'], env)
        finally:
            os.remove(png)
        if r.returncode:
            raise RuntimeError(f'tesseract failed: {r.stderr.strip()[:200]}')
        return r.stdout

    with ThreadPoolExecutor(max_workers=min(4, jobs)) as po:
        return dict(zip((0, 90, 180, 270), po.map(one, (0, 90, 180, 270))))


def tesseract_jobs(environ=None):
    """TESSERACT_JOBS as a whole number of at least 1 (as many as there are places when it is not set or not a number): how many
    pages Tesseract reads at once here (#220). Never more than the places that are free, whatever the number."""
    v = (os.environ if environ is None else environ).get('TESSERACT_JOBS')
    try:
        n = int(str(v).strip()) if v not in (None, '') else TESSERACT_JOBS
    except ValueError:
        n = TESSERACT_JOBS
    return max(1, n)


READ_AHEAD = 3  # read_each: pages sent and not yet handed over, as a multiple of those read at once


def read_each(pages, img_of, read, n):
    """(page, read(page, its image, env=…)) for each page, in page order. img_of(page) renders the page and returns
    its image's path; it always runs in the calling thread (pdfium is not thread-safe), and the image is removed once read.
    n == 1: one page after another, as before #220 (no thread, intake's own environment). n > 1: up to n Tesseract processes
    at once, each with OMP_THREAD_LIMIT=1 (one thread each, so n processes use n cores); the results still come back in page
    order, and so does an error, whether a page couldn't be rendered or read: the pages before it are handed over first. While a slow
    page is read, the ones after it go on (#227): up to three times n pages ahead of the caller, or n when another PDF needs places,
    since a caller that stops early has no use for them. A caller that
    stops early (break) never sees a later page's result: the pages being read finish, their images are removed, and nothing else is
    rendered or read. pages may work out the next page while the ones before it are read (it runs in the calling thread too)."""
    if n <= 1:
        for p in pages:
            img = img_of(p)
            try:
                with places.place():
                    r = read(p, img)
            finally:
                os.remove(img)
            yield p, r
        return
    from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

    env = dict(os.environ, OMP_THREAD_LIMIT='1')
    over = threading.Event()

    def one(p, img):
        try:
            with places.place():
                return None if over.is_set() else read(p, img, env=env)
        finally:
            os.remove(img)

    pool = ThreadPoolExecutor(max_workers=n, thread_name_prefix='tesseract')
    it, pend, done = iter(pages), collections.deque(), False

    def send():
        nonlocal done
        if done:
            return False
        p = None
        try:
            p = next(it, it)
            if p is it:
                done = True
                return False
            f = pool.submit(one, p, img_of(p))
        except Exception as e:
            f = Future()
            f.set_exception(e)
            done = True  # its turn comes after the pages before it
        pend.append((p, f))
        return True

    def busy():
        return {f for _, f in pend if not f.done()}

    def room():
        return len(busy()) < n and len(pend) < (n if places.shared() else n * READ_AHEAD)

    try:
        while len(pend) < n and send():
            pass
        while pend:
            while not pend[0][1].done():
                if not (room() and send()):
                    wait(busy() | {pend[0][1]}, return_when=FIRST_COMPLETED)
            p, f = pend.popleft()
            r = f.result()
            if room():
                send()
            yield p, r
    finally:
        over.set()
        pool.shutdown(wait=True)


def probe_each(pages, img_of, langs, n):
    """(page, cjk_probe(img, langs, detail=True)) for each page, in page order (read_each)."""
    return read_each(pages, img_of, lambda p, img, **kw: cjk_probe(img, langs, detail=True, **kw), n)


def spread_sample(pages: list[int], most: int) -> list[int]:
    """Up to `most` of the pages, evenly spaced, always with the first and the last one."""
    if len(pages) <= most:
        return list(pages)
    step = (len(pages) - 1) / (most - 1)
    return [pages[round(i * step)] for i in range(most)]


def page_words(pages: list[int]) -> str:
    return f'page{"" if len(pages) == 1 else "s"} {reread.spell(pages)}'


def reads_vertically(probe: dict[str, Any]) -> bool:
    """The vertical packs read CJK text on this page: many clean characters, at a confidence that English print never gave them."""
    return cjk_page_strong(probe) and probe['med60'] >= VERT_PROBE_MED_CONF


def weak_cjk_pages(probes: dict[int, dict[str, Any]], strong: set[int]) -> list[int]:
    """The pages where the horizontal packs read a few CJK characters, too few to say so."""
    return [
        page
        for page, probe in sorted(probes.items())
        if page not in strong and (probe['cd'] >= CJK_PROBE_WEAK_DISTINCT or probe['n60'] >= CJK_PROBE_WEAK_N60)
    ]


def quiet_pages(probes: dict[int, dict[str, Any]], weak: list[int], ink_of: Callable[[int], float]) -> list[int]:
    """The pages where the horizontal packs read next to nothing though there is ink. A picture reads so too."""
    return [
        page
        for page, probe in sorted(probes.items())
        if page not in weak and probe.get('read', QUIET_READ + 1) <= QUIET_READ and ink_of(page) >= QUIET_INK
    ]


def vertical_trial(
    probes: dict[int, dict[str, Any]],
    strong: set[int],
    read: Callable[[list[int]], Iterable[tuple[int, dict[str, Any]]]],
    ink_of: Callable[[int], float],
) -> dict[int, dict[str, Any]]:
    """{page: what the vertical packs read on it} for a few pages where the horizontal packs didn't read enough: up to VERT_SAMPLE weak ones and, when
    neither packs find CJK text on any page, up to QUIET_SAMPLE quiet ones. Each page speaks for itself only: reads_vertically()."""
    weak = weak_cjk_pages(probes, strong)
    tried = dict(read(spread_sample(weak, VERT_SAMPLE)))
    if not strong and not any(reads_vertically(probe) for probe in tried.values()):
        tried.update(read(spread_sample(quiet_pages(probes, weak, ink_of), QUIET_SAMPLE)))
    return tried


def vertical_verdict(
    probes: dict[int, dict[str, Any]], tried: dict[int, dict[str, Any]], strong: set[int]
) -> dict[str, Any]:
    """Whether the CJK text is likely vertical: on most of the pages tried, the vertical packs read VERT_GAIN times what the horizontal ones do.
    Every page tried counts, also one where they read nothing, unless only pages that the horizontal packs read well show CJK at all: then those
    count. `better`: the pages that read better vertically; `vertical_pages`: the same, or none when they are not most of them."""
    found_so = any(reads_vertically(probe) for page, probe in tried.items() if page not in strong)
    pages = sorted(page for page in tried if found_so or page in strong)
    better = [
        page for page in pages if reads_vertically(tried[page]) and tried[page]['cn'] >= VERT_GAIN * probes[page]['cn']
    ]
    return {
        'pages': pages,
        'cjk_characters_vertical': {str(page): probe['cn'] for page, probe in tried.items()},
        'better': better,
        'vertical_pages': better if 2 * len(better) > len(pages) else [],
    }


def spread_order(rec: dict[str, Any], ocr_lang: str) -> str:
    """Which half of a two-page spread is read first."""
    trial = (rec.get('cjk_probe') or {}).get('vertical_trial') or {}
    vertical = rec['spreads']['vertical_fonts'] or trial.get('vertical_pages') or '_vert' in ocr_lang
    return 'right half first (vertical CJK)' if vertical else 'left half first'


def cjk_page_strong(p):
    """Strong CJK page signal (#154, #120), used to stop both existing-OCR-layer and image-only scans."""
    cn, cd, med, ln2 = p['cn'], p['cd'], p['med60'], p['ln2']
    if cn < CJK_PROBE_MIN or med < CJK_PROBE_MED_CONF or ln2 < CJK_PROBE_LINE_CHARS:
        return False
    return (
        cd >= CJK_PROBE_DISTINCT
        or (cd >= CJK_PROBE_SHORT and cd / cn >= CJK_PROBE_SHARE)
        or (
            cd >= CJK_PROBE_REP_DISTINCT
            and cn >= CJK_PROBE_REP_MIN
            and med >= CJK_PROBE_REP_CONF
            and ln2 >= CJK_PROBE_REP_LINE
        )
    )


def layer_cjk_hits(pick, pictures, keep, probe, probe_many=None, glossary=None, marks=None, layer=()):
    """#121, #154: pages of an existing OCR layer whose image holds CJK text the layer lacks.
    Up to LAYER_CJK_SAMPLE spread pages of pick (the layer test's sample) and, when pictures (a callable: the layer's pages
    whose scan looks like a picture; None with REOCR) is given, up to LAYER_FIGURE_CJK_SAMPLE spread pages of those: every
    one probed, so all hits are shown at once and one "Keep" covers what the check reads (review 08 M2; with REOCR, the
    sample stops at its first hit, which is all the redo needs). Pages in keep (KEEP_CJK_PAGES: kept by a person) are skipped.
    probe(page) -> cjk_probe_tsv dict (two-tier: strong -> hit [STOP], weak cjk_page(n60, d60) -> rec['possible'] [CHECK]),
    or legacy (n, nd) tuple (evaluated with cjk_page(n, nd) for existing unit tests).
    probe_many(pages) -> (page, value) for each page in order (probe_each, #220); default: probe(page) one after another.
    #227 (characters the layer dropped from pages that look like plain text), never with REOCR (pictures is None):
    glossary() -> pages headed as a glossary or a list of characters, with their neighbors (lib/cjkpages.py), read like the
    picture-like pages; marks() -> pages of text with many unread marks: only a strong reading counts there, a weak one is
    recorded (marks_weak) and never reported (on the test books the weak ones were sideways tables, maps and English notes).
    layer: every page with an OCR layer. When a page is found, the pages up to two before and after it are read too, and so on from
    each new one found (up to CJK_NEAR_MAX): a glossary runs on past its heading, and a person asked to keep or read again should
    be shown all of it. Next to a page found, a weaker reading is enough (goes_on): a handwritten glossary had two such pages, and
    eight more behind them. A book with nothing found reads no page more, so this can't cause a stop.
    CJK_POSSIBLE_STOP or more 'possible' pages and no strong one: all of them are hits too (possible_together names them).
    Each loop's pages are listed before it starts: keep, and the earlier loops' hits, don't change while a loop runs.
    Returns ({page: (n, nd)}, {page: 'sample page' | 'picture-like page' | 'glossary page' | 'page with unread marks'}, record)."""
    scr = {}  # page -> the script read (review 08 §3 C), for the stop's pages

    def classify_probe(val, i=None):
        if isinstance(val, dict):
            if cjk_script(val) and i is not None:
                scr[i] = cjk_script(val)
            if cjk_page_strong(val):
                return 'strong', (val['cn'], val['cd'])
            if cjk_page(val['n60'], val['d60']):
                return 'possible', (val['n60'], val['d60'])
            return None, None
        n, nd = val
        return ('strong', (n, nd)) if cjk_page(n, nd) else (None, None)

    many_ = probe_many or (lambda pages: ((i, probe(i)) for i in pages))
    read = set()  # read: every page read so far
    vals = {}  # and what each of them showed
    ahead = {}  # read in one queue, before the searches below ask for them

    def many(pages):
        read.update(pages)
        for i, val in ((i, ahead[i]) for i in pages) if all(i in ahead for i in pages) else many_(pages):
            vals[i] = val
            yield i, val

    def goes_on(val):  # enough to continue a run from this page (#227): the book stops already
        if classify_probe(val)[0] == 'strong':
            return True
        least = CJK_NEAR_SHARE * val['n60'] if isinstance(val, dict) else 0
        return isinstance(val, dict) and (
            val['d60'] >= max(CJK_NEAR_DISTINCT, least) or val['cn'] >= max(CJK_PROBE_MIN, least)
        )

    def spread(pages, most):
        return pages[:: max(1, len(pages) // most)][:most]

    t2 = time.time()
    hit, by_, poss, poss_by = {}, {}, {}, {}
    checked = 0
    sample = [i for i in spread(pick, LAYER_CJK_SAMPLE) if i not in keep]
    if (
        pictures is not None
    ):  # #227: every page of the four searches is read whatever the others find, so all go into one queue, each page once
        pics = pictures()
        gl = glossary() if glossary is not None else []
        mk = marks() if marks is not None else []  # in this order: marks() uses what pictures() found
        ahead.update(
            many_(
                [i for i in dict.fromkeys([*sample, *spread(pics, LAYER_FIGURE_CJK_SAMPLE), *gl, *mk]) if i not in keep]
            )
        )
    with contextlib.closing(many(sample)) as each:
        for i, val in each:
            tier, pair = classify_probe(val, i)
            checked += 1
            if tier == 'strong':
                hit[i] = pair
                by_[i] = 'sample page'
                if pictures is None:
                    break
            elif tier == 'possible':
                poss[i] = pair
                poss_by[i] = 'sample page'
    rec_ = {'pages_checked': checked, 'seconds': round(time.time() - t2, 1)}
    if pictures is not None:  # a page whose scan looks like a picture may be CJK text the layer lacks (its
        t3 = time.time()
        checked = 0  #   glyphs lie outside the layer's boxes)
        for i, val in many([i for i in spread(pics, LAYER_FIGURE_CJK_SAMPLE) if i not in keep and i not in hit]):
            tier, pair = classify_probe(val, i)
            checked += 1
            if tier == 'strong':
                hit[i] = pair
                by_[i] = 'picture-like page'
                poss.pop(i, None)
                poss_by.pop(i, None)
            elif tier == 'possible' and i not in poss:
                poss[i] = pair
                poss_by[i] = 'picture-like page'
        rec_.update(
            {
                'picture_like_pages': len(pics),
                'picture_like_checked': checked,
                'picture_like_seconds': round(time.time() - t3, 1),
            }
        )
    if pictures is not None and glossary is not None:
        t4 = time.time()
        checked = 0
        for i, val in many([i for i in gl if i not in keep and i not in hit and i not in poss]):
            tier, pair = classify_probe(val, i)
            checked += 1
            if tier == 'strong':
                hit[i] = pair
                by_[i] = 'glossary page'
            elif tier == 'possible':
                poss[i] = pair
                poss_by[i] = 'glossary page'
        rec_.update(
            {'glossary_pages': len(gl), 'glossary_checked': checked, 'glossary_seconds': round(time.time() - t4, 1)}
        )
    if pictures is not None and marks is not None:
        t5 = time.time()
        checked = 0
        weak_ = []
        for i, val in many([i for i in mk if i not in keep and i not in hit and i not in poss]):
            tier, pair = classify_probe(val, i)
            checked += 1
            if tier == 'strong':
                hit[i] = pair
                by_[i] = 'page with unread marks'
            elif tier == 'possible':
                weak_.append(i)
        rec_.update(
            {
                'marks_pages': len(mk),
                'marks_checked': checked,
                'marks_seconds': round(time.time() - t5, 1),
                **({'marks_weak': weak_} if weak_ else {}),
            }
        )
    if (
        pictures is not None and not hit and len(poss) >= CJK_POSSIBLE_STOP
    ):  # #227: weak on each page, but on too many to be chance
        rec_['possible_together'] = sorted(poss)
        hit.update(poss)
        by_.update(poss_by)
        poss.clear()
        poss_by.clear()
    if pictures is not None and hit:
        t6 = time.time()
        checked = 0
        go = {
            i for i in hit if goes_on(vals[i])
        }  # the pages a run goes on from; a 'possible' page beside it is named, and the run ends there

        def near():  # the pages next to the run still to read, after taking in those already read that belong to it
            while True:
                by_run = sorted(
                    {p + d for p in hit if p in go for d in (-2, -1, 1, 2)} & set(layer) - set(keep) - set(hit)
                )
                add = [i for i in by_run if i in vals and (goes_on(vals[i]) or classify_probe(vals[i])[0])]
                go.update(i for i in add if goes_on(vals[i]))
                if not add:
                    return [i for i in by_run if i not in read]
                for i in add:
                    val = vals[i]
                    hit[i] = classify_probe(val, i)[1] or (val['cn'], val['cd'])
                    by_[i] = 'next to a page found'
                    poss.pop(i, None)
                    poss_by.pop(i, None)

        todo = near()
        while todo and checked < CJK_NEAR_MAX:
            for _ in many(todo[: CJK_NEAR_MAX - checked]):
                checked += 1
            todo = near()
        rec_.update(
            {
                'near_checked': checked,
                'near_seconds': round(time.time() - t6, 1),
                **({'near_not_checked': todo} if todo else {}),
            }
        )
    weak_hits = sorted(
        i for i in hit if classify_probe(vals[i])[0] != 'strong'
    )  # #227: what a person is told: "may show", not "show"
    if weak_hits:
        rec_['weak_pages'] = weak_hits
    if poss:
        rec_['possible'] = {
            'pages': sorted(poss),
            'cjk_characters': {str(k): v[0] for k, v in sorted(poss.items())},
            'cjk_distinct': {str(k): v[1] for k, v in sorted(poss.items())},
            'found_by': {str(k): poss_by[k] for k in sorted(poss)},
        }
    if keep:
        rec_['kept_pages_skipped'] = sorted(keep)
    if any(k in scr for k in hit):
        rec_['scripts'] = {str(k): scr[k] for k in sorted(hit) if k in scr}
    counts = {
        str(k): {s: vals[k].get(s) or 0 for s in ('han', 'kana', 'hangul')}
        for k in sorted(hit)
        if isinstance(vals.get(k), dict) and 'kana' in vals[k]
    }
    if counts:
        rec_['script_counts'] = counts  # #227: the clear characters themselves: "han" above can stand beside a few kana
    return hit, by_, rec_


def cjk_page(n, nd):
    """Legacy / Tier-2 CJK page floor (#121, #154): 10+ CJK characters at 60%+ with 20+ different, or 10+ different that are
    60%+ of those read. Used as Tier-2 non-blocking CHECK when cjk_page_strong() does not fire."""
    return n >= CJK_PROBE_MIN and (nd >= CJK_PROBE_DISTINCT or nd >= CJK_PROBE_SHORT and nd / n >= 0.6)


def junk_stats(text):
    """Share of OCR tokens that look like junk: a symbol from JUNK_SYMBOLS, capitals with no vowel ("MBH"), or letters and
    digits mixed ("f7") other than ordinals; CJK tokens and plain numbers are fine."""
    toks = [t.strip('.,;:!?()[]"\'’‘“”-–—') for t in text.split()]
    toks = [t for t in toks if t]
    bad = []
    for t in toks:
        if any(cjk_char(c) for c in t):
            continue
        letters = re.sub(r'[^A-Za-z]', '', t)
        if (
            any(c in JUNK_SYMBOLS for c in t)
            or (t.isupper() and len(letters) >= 2 and not re.search(r'[AEIOUY]', letters))
            or (letters and re.search(r'\d', t) and not re.fullmatch(r'\d+(st|nd|rd|th|s)|\d+[a-z]', t))
        ):
            bad.append(t)
    return {'share': round(len(bad) / max(len(toks), 1), 3), 'junk': len(bad), 'tokens': len(toks), 'examples': bad[:8]}


# ------------------------------------------------------------------ comparisons used by the checks
def page_pixels(doc, i, dpi=40):
    return doc[i].render(scale=dpi / 72, grayscale=True).to_pil()


def _blurred_diff(a, b, i):
    """Share of a 72-dpi page that changes by more than a faint step once both renderings are softened slightly:
    sub-pixel glyph shifts vanish, a missing word does not."""
    from PIL import ImageChops, ImageFilter

    ia = page_pixels(a, i, 72).filter(ImageFilter.GaussianBlur(1))
    ib = page_pixels(b, i, 72).filter(ImageFilter.GaussianBlur(1))
    if ia.size != ib.size:
        return 1.0
    h = ImageChops.difference(ia, ib).histogram()
    return sum(h[49:]) / (ia.width * ia.height)


NEAR, REDRAWN = 0.0005, 0.003


def compare(a_path, b_path, redrawn=(), near=False, only=None):
    """Pages whose appearance or text (ignoring white space) differs.
    exact (default): the 40-dpi renderings must be identical (OCR --mode skip adds only invisible text).
    near=True: auto-tagging may split a text run to tag a list label or a link separately, which can move glyph
      edges by a fraction of a pixel; at most 0.05% of the softened page may differ.
    redrawn pages (force OCR re-draws the page as an image: 400 dpi, 1-bit in our test): at most 0.3% may differ, and their text is not
      compared (it was replaced on purpose).
    only: compare just these pages (a step that changed only them); the others are left out."""
    # near=True also: a page over NEAR gets a second look at TILE_DPI in quarter-inch tiles (sub-pixel shifts vanish,
    #   a missing mark does not), and a page whose text holds exactly the same characters in a different order passes
    #   as "reordered" (the tagger re-sequenced text runs), with the moved fragments listed.
    # near=True, #127: a page whose PDFium text still differs passes as "read differently" only when (a) it draws exactly
    #   the same (lib/tagfix.same_drawing: operators to four decimals, fonts by fingerprint, marked content aside),
    #   (b) its /ActualText values are the same, in order, and (c) pdfplumber's text (no merging rules) is identical,
    #   ignoring white space. The pixel check above still applies to it. What PDFium reads differently is listed.
    with contextlib.closing(pdfium.PdfDocument(a_path)) as a, contextlib.closing(pdfium.PdfDocument(b_path)) as b:
        na, nb = len(a), len(b)
    if na != nb:
        return {'page_count': [na, nb], 'pixels': [], 'text': []}
    out = {'page_count': None, 'pixels': [], 'text': [], 'tile_passed': [], 'reordered': [], 'read_differently': []}
    pages = [n for n in range(1, na + 1) if only is None or n in only]
    for got in pagework.each(_comparing, (a_path, b_path, set(redrawn), near), pages):
        for k, v in got.items():
            out[k].append(v)
    return out


@contextlib.contextmanager
def _comparing(a_path, b_path, redrawn, near):
    """For lib/pagework.py: compare()'s check of one page, {what it is listed under: the entry}."""
    a, b = pdfium.PdfDocument(a_path), pdfium.PdfDocument(b_path)
    second = {}  # opened on the first page that needs them

    def one(n):
        i, got = n - 1, {}
        if n in redrawn:
            if _blurred_diff(a, b, i) > REDRAWN:
                got['pixels'] = n
            return got
        if near:
            if _blurred_diff(a, b, i) > NEAR:
                worst = _worst_tile(a, b, i)
                if worst > TILE_MAX:
                    got['pixels'] = n
                else:
                    got['tile_passed'] = {'page': n, 'worst_tile': worst}
        elif page_pixels(a, i).tobytes() != page_pixels(b, i).tobytes():
            got['pixels'] = n
        ta = re.sub(r'\s+', '', a[i].get_textpage().get_text_range())
        tb = re.sub(r'\s+', '', b[i].get_textpage().get_text_range())
        if ta != tb:
            if near:  # PDFium marks a hyphen it sees at a line end as U+FFFE or U+0002: the same glyph
                ha, hb = ta.translate(HYPHEN_MARKS), tb.translate(HYPHEN_MARKS)
                if ha == hb:
                    return got
                if collections.Counter(ha) == collections.Counter(hb):
                    got['reordered'] = {'page': n, 'moved': moved_fragments(ha, hb)}
                    return got
                rd = read_differently(a_path, b_path, n, ha, hb, second)
                if rd:
                    got['read_differently'] = rd
                    return got
            got['text'] = n
        return got

    yield one
    a.close()
    b.close()
    for k in ('pk_a', 'pk_b', 'pl_a', 'pl_b'):
        if k in second:
            second[k].close()


def read_differently(a_path, b_path, n, ta, tb, opened):
    """#127: page n's PDFium text differs, but the page draws exactly the same: the record of what PDFium reads
    differently, or None when any of (a), (b), (c) fails (see compare())."""
    from lib import tagfix

    if 'pk_a' not in opened:
        from lib import plumb_fix  # noqa: F401
        import pdfplumber

        opened.update(
            pk_a=pikepdf.open(a_path),
            pk_b=pikepdf.open(b_path),
            pl_a=pdfplumber.open(a_path),
            pl_b=pdfplumber.open(b_path),
        )
    same, props, why = tagfix.same_drawing(opened['pk_a'], opened['pk_b'], n)
    if not same or not props:
        return None
    pt = lambda pl: re.sub(r'\s+', '', ''.join(c['text'] for c in pl.pages[n - 1].chars))
    if pt(opened['pl_a']) != pt(opened['pl_b']):
        return None
    changed = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        if op != 'equal':
            changed.append({'before': ta[i1:i2][:40], 'after': tb[j1:j2][:40]})
    chars = ''.join(c['before'] + c['after'] for c in changed)
    ld = sum(1 for ch in chars if unicodedata.category(ch)[0] in 'LN')
    return {
        'page': n,
        'characters': len(chars),
        'letters_digits': ld,
        'symbols': len(chars) - ld,
        'letters_digits_read_differently': ''.join(ch for ch in chars if unicodedata.category(ch)[0] in 'LN')[:60],
        'changes': changed[:20],
    }


HYPHEN_MARKS = str.maketrans({'\ufffe': '-', '\x02': '-'})


def _worst_tile(a, b, i):
    """Changed pixels in the worst quarter-inch tile at TILE_DPI, after the same softening and step as the 72-dpi check."""
    from PIL import ImageChops, ImageFilter

    ia = a[i].render(scale=TILE_DPI / 72, grayscale=True).to_pil().filter(ImageFilter.GaussianBlur(1))
    ib = b[i].render(scale=TILE_DPI / 72, grayscale=True).to_pil().filter(ImageFilter.GaussianBlur(1))
    if ia.size != ib.size:
        return 10**9
    d = ImageChops.difference(ia, ib).point(lambda v: 255 if v > 48 else 0)
    if d.getbbox() is None:
        return 0
    worst = 0
    for y in range(0, d.height, TILE_PX):
        for x in range(0, d.width, TILE_PX):
            worst = max(worst, d.crop((x, y, min(x + TILE_PX, d.width), min(y + TILE_PX, d.height))).histogram()[255])
    return worst


def moved_fragments(a, b, n=5):
    """Up to n stretches of text that sit elsewhere in b than in a (white space removed), each at most 60 characters."""
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ('delete', 'replace') and a[i1:i2] not in out:
            out.append(a[i1:i2])
    return [f[:60] for f in out[:n]]


def _proc_command(pid):
    """The command name of a running process, or None when there is none (a pid recorded in a slot file may be reused)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    r = subprocess.run(['ps', '-p', str(pid), '-o', 'comm='], capture_output=True, text=True)
    return r.stdout.strip() or None


BUSY = {}  # review 06 L8: why each slot file was last found busy, for the waiting message


def _take_slot(path, wait=False):
    """The slot's lock file, locked, or None when another process holds it or a tagger recorded in it still runs. The lock
    is released by the OS when its process dies, but the Java tagger is a child process that can outlive it (a direct kill
    of intake; review 04 M2): the tagger's pid and command are written in the slot file while it runs (tagger_record), and
    a slot whose recorded tagger is still alive counts as busy."""
    import fcntl

    f = open(path, 'a+')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except OSError:
        f.close()
        BUSY[path] = 'held by another intake'
        return None
    f.seek(0)
    for line in f.read().splitlines():
        pid, _, comm = line.partition(' ')
        if pid.isdigit() and comm and _proc_command(int(pid)) == comm:
            fcntl.flock(f, fcntl.LOCK_UN)
            f.close()
            BUSY[path] = f'a tagger left running by an intake that ended: process {pid} ({comm})'
            return None
    BUSY.pop(path, None)
    f.seek(0)
    f.truncate()
    return f


def tagger_record(slot, pids):
    """Write the running tagger's processes (pid and command) into every slot file held (see _take_slot)."""
    lines = ''.join(f'{p} {c}\n' for p in pids for c in [_proc_command(p)] if c)
    for f in slot.get('files') or []:
        try:
            f.seek(0)
            f.truncate()
            f.write(lines)
            f.flush()
        except (OSError, ValueError):
            pass


WATCH_FAST, WATCH_SLOW = 0.1, 1.0  # review 06 M1: the tagger's process is recorded within 0.1 s of its start, then


def _tagger_children(
    stop, slot, say=None
):  #   checked once a second (a fast loop for an hour would start 36,000 pgreps)
    """Thread: while the tagger runs, record intake's child processes in the slot files (pgrep -P): every WATCH_FAST seconds
    until the first is recorded, then every WATCH_SLOW. A pass that fails (pgrep missing, a file error) is logged once by
    its kind and the loop goes on, so one failure never leaves the slot unprotected for the rest of the run (review 06 M1)."""
    seen, told = set(), set()
    say = say or (lambda m: print(m, file=sys.stderr, flush=True))
    while not stop.wait(WATCH_SLOW if seen else WATCH_FAST):
        try:
            r = subprocess.run(['pgrep', '-P', str(os.getpid())], capture_output=True, text=True)
            kids = {int(x) for x in r.stdout.split() if x.isdigit()} - NOT_TAGGER
            if kids and kids != seen:
                tagger_record(slot, sorted(kids))
                seen = kids
        except Exception as e:  # noqa: BLE001  # the watcher must outlive any one pass
            if type(e).__name__ not in told:
                told.add(type(e).__name__)
                say(
                    f'intake: the auto-tagger watcher could not check its processes ({type(e).__name__}: {e}); it goes on'
                )


@contextlib.contextmanager
def tagger_slot(pages=0):
    """#129: hold one of TAGGER_SLOTS machine-wide slots (file locks, released by the OS if the process dies; a tagger child
    still running keeps its slot busy: _take_slot) while the auto-tagger runs, so long books at once cannot overcommit
    memory. A book over TAGGER_LONG pages holds every slot (it runs alone; slots are taken in order, so two long books
    cannot block each other; it can wait behind a stream of short books, since waiters are not served in order).
    Waits; yields {slot, waited, files}."""
    import fcntl

    os.makedirs(TAGGER_LOCKS, exist_ok=True)
    t0 = time.time()
    told = False
    if pages > TAGGER_LONG:
        fs = []
        try:
            for k in range(TAGGER_SLOTS):
                p_ = os.path.join(TAGGER_LOCKS, f'slot{k}.lock')
                f = _take_slot(p_)
                while f is None:
                    if told != BUSY.get(p_):
                        told = BUSY.get(p_)
                        print(
                            f'intake: waiting for the auto-tagger to be free (a book over {TAGGER_LONG} pages runs alone; slot {k + 1}: {told or "busy"})',
                            flush=True,
                        )
                    time.sleep(2)
                    f = _take_slot(p_)
                fs.append(f)
            yield {'slot': 'all', 'waited': round(time.time() - t0, 1), 'files': fs}
        finally:
            for f in fs:
                try:
                    f.seek(0)
                    f.truncate()
                    fcntl.flock(f, fcntl.LOCK_UN)
                except (OSError, ValueError):
                    pass
                f.close()
        return
    while True:
        for k in range(TAGGER_SLOTS):
            f = _take_slot(os.path.join(TAGGER_LOCKS, f'slot{k}.lock'))
            if f is None:
                continue
            try:
                yield {'slot': k, 'waited': round(time.time() - t0, 1), 'files': [f]}
            finally:
                try:
                    f.seek(0)
                    f.truncate()
                    fcntl.flock(f, fcntl.LOCK_UN)
                except (OSError, ValueError):
                    pass
                f.close()
            return
        why = '; '.join(
            sorted({v for k_, v in BUSY.items() if k_.startswith(TAGGER_LOCKS)} - {'held by another intake'})
        )
        if told is False or told != why:
            print(
                f'intake: waiting for a free auto-tagger slot ({TAGGER_SLOTS} in use'
                + (f'; {why}' if why else '')
                + ')',
                flush=True,
            )
            told = why
        time.sleep(2)


def tagger_error(e):
    """(the error's last 600 characters, ran out of memory?) for an exception from opendataloader_pdf.convert. The JVM's own
    words are in the CalledProcessError's stderr (quiet mode), not in str(e); the whole text is searched (#129)."""
    full = '\n'.join(str(x) for x in (e, getattr(e, 'stderr', None), getattr(e, 'output', None)) if x)
    return full[-600:], 'OutOfMemoryError' in full


def tagger_java_options(pages=0):
    """JAVA_TOOL_OPTIONS for the tagger: any options already set, then the heap cap (an -Xmx set by a person wins):
    TAGGER_RAM_PCT, or TAGGER_LONG_PCT for a book over TAGGER_LONG pages (which runs alone)."""
    old = (os.environ.get('JAVA_TOOL_OPTIONS') or '').strip()
    return (
        old + ' ' if old else ''
    ) + f'-XX:MaxRAMPercentage={TAGGER_LONG_PCT if pages > TAGGER_LONG else TAGGER_RAM_PCT}'


def run_tagger(src, out_dir, hidden, pages, tv):
    """OpenDataLoader on src (pages: the book's length), in a tagger slot. hidden: keep invisible OCR text. Returns (the tagged file's
    path, the step's record for intake.json, ran out of memory?); an error is in the record, never raised."""
    import opendataloader_pdf

    os.makedirs(out_dir, exist_ok=True)
    kw = dict(input_path=[src], output_dir=out_dir, format='tagged-pdf', quiet=True)
    if hidden:
        kw['content_safety_off'] = 'hidden-text'
    err = oom = None
    with tagger_slot(pages) as slot:  # #129: at most TAGGER_SLOTS taggers at once on this machine
        java_opts = tagger_java_options(pages)
        old_opts = os.environ.get('JAVA_TOOL_OPTIONS')
        os.environ['JAVA_TOOL_OPTIONS'] = java_opts
        t1 = time.time()
        stop_w = threading.Event()  # the tagger's pid goes in the slot file (review 04 M2)
        watch = threading.Thread(target=_tagger_children, args=(stop_w, slot), daemon=True)
        watch.start()
        try:
            opendataloader_pdf.convert(**kw)
        except Exception as e:
            err, oom = tagger_error(e)
        finally:
            stop_w.set()
            watch.join(5)
            if old_opts is None:
                os.environ.pop('JAVA_TOOL_OPTIONS', None)
            else:
                os.environ['JAVA_TOOL_OPTIONS'] = old_opts
    return (
        os.path.join(out_dir, os.path.splitext(os.path.basename(src))[0] + '_tagged.pdf'),
        {
            'step': 'autotag',
            'tool': f'OpenDataLoader {tv["opendataloader_pdf"]} (Java {tv["java"]})',
            'options': {k: v for k, v in kw.items() if k not in ('input_path', 'output_dir')},
            'java_options': java_opts,
            'slot': slot['slot'],
            'waited_for_slot_seconds': slot['waited'],
            'seconds': round(time.time() - t1, 1),
            'error': err,
        },
        bool(oom),
    )


def spoken_values(values):
    """Restored ActualText values in a few words: invisible characters by name, others quoted."""
    out = []
    for v, n in values.most_common(6):
        if len(v) == 1 and not unicodedata.category(v).startswith(('L', 'N', 'P', 'S')):
            out.append(f'{n} × {unicodedata.name(v, "character").lower()} (U+{ord(v):04X})')
        else:
            out.append(f'{n} × "{v[:20]}"')
    more = sum(values.values()) - sum(n for _, n in values.most_common(6))
    return ', '.join(out) + (f', {more} more' if more else '')


def chosen_pages(v):
    """REOCR_PAGES as a list ([] when not set). None for a value that isn't a list of pages: it equals no saved setting, and main stops on it."""
    if not (v or '').strip():
        return []
    try:
        return reread.parse(v, 99999)
    except ValueError:
        return None


def cjk_stop_words(hit, probe, can_choose):
    """(the flag's reason, the stop's one-line summary) when the check reads characters that the existing OCR text lacks. Weak readings alone (#227:
    CJK_POSSIBLE_STOP pages or more) say "may show", and why so many weak pages count. can_choose: some pages can be read again without the others."""
    hit = sorted(hit)
    weak = probe.get('weak_pages') or []
    n = len(probe.get('possible_together') or [])
    only_weak = len(weak) == len(hit)
    ps = ', '.join(map(str, hit))
    why = (
        "The page images may show Chinese, Japanese or Korean text that the existing OCR text lacks. The signal is weak on each page, and one weak page doesn't stop a PDF, "
        f'but this PDF has {n} of them ({CJK_POSSIBLE_STOP} or more stop it). If the pages do hold such text, they would reach the AI as pictures of text'
        if only_weak
        else 'The page images show Chinese, Japanese or Korean text that the existing OCR text lacks, so these pages would reach the AI as pictures of text'
        + (
            f' (the signal is weak on PDF {reread.spell(weak)}: {"this page" if len(weak) == 1 else "these pages"} may show such text)'
            if weak
            else ''
        )
    )
    near = probe.get('near_not_checked') or []
    return (
        why
        + ': the run stopped. Run it again with '
        + ('REOCR_PAGES naming the pages to read again (or REOCR=1 for the whole PDF)' if can_choose else 'REOCR=1')
        + ' and OCR_LANG naming the language (e.g. chi_tra+eng, jpn+eng, kor+eng), or, where a page holds no such text (a map, a chart), with KEEP_CJK_PAGES naming the pages; '
        'in the app, choose under "Language of the Scanned Pages"'
        + (f'. The pages around PDF {near[0]} were not checked: look at them too' if near else ''),
        f'{"CJK text the existing OCR text may lack" if only_weak else "CJK text the existing OCR text lacks"} (page {ps}{"; a weak signal" if only_weak else ""})',
    )


def reocr_pages(kinds, scan_pages, ocr_setting, only=None, keep=()):
    """#121: the pages read again, from triage only: the pages with an existing OCR layer ('ocr-layer'; REOCR=1: all of them, REOCR_PAGES:
    only those named, #227), and the image-only pages that OCR would read anyway. A page with visible text (born-digital, such as the
    generated cover) is never on the list: redo would add OCR text over it. Nor is a page whose text a person kept (keep), either way."""
    return {
        'reocr': [
            p for p in sorted(kinds.get('ocr-layer') or []) if p not in set(keep) and (only is None or p in set(only))
        ],
        'image': sorted(scan_pages) if ocr_setting != 'off' else [],
    }


def keep_old_layer(path, pages, outd, rec, lang):
    """#121 (M9): the existing OCR layer that REOCR replaces, kept on record: each page's text (PDFium) in
    <out_dir>/old_ocr_layer.json.gz and its sha256 in intake.json, with the producer and the layer test's scores."""
    import gzip

    d = pdfium.PdfDocument(path)
    old = {}
    try:
        for n in pages:
            old[str(n)] = d[n - 1].get_textpage().get_text_range()
    finally:
        d.close()
    with gzip.open(os.path.join(outd, 'old_ocr_layer.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump(old, f, ensure_ascii=False)
    ol = rec.get('ocr_layer_test') or {}
    return {
        'pages': pages,
        'language': lang,
        'producer': rec['original'].get('producer'),
        'layer_test': {k: ol.get(k) for k in ('verdict', 'median_cer', 'scored', 'diacritics', 'cjk_on_images')},
        'old_text_file': 'old_ocr_layer.json.gz',
        'old_text_sha256': {k: hashlib.sha256(v.encode('utf-8')).hexdigest()[:16] for k, v in old.items()},
    }


def stop_answer(outd, ocr_lang, stop_pages=None, pages=None, sha=None):
    """Review 08 C5 + review 10 nit: the language a person chose at the CJK stop (webapp/lang.py record_stop_answer,
    _intake/reocr_stop_answer.json), when it is the language these pages are read in now and (when stop_pages is given)
    its stop_pages match the current stop; else None. #227: an answer for some pages, for the whole book or for another PDF
    counts only for exactly that (pages: REOCR_PAGES now, [] = the whole book; an older answer says neither and meant the book)."""
    try:
        d = json.load(open(os.path.join(outd, 'reocr_stop_answer.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not (isinstance(d, dict) and (d.get('when') or d.get('by')) and ocr_lang and d.get('answer') == ocr_lang):
        return None
    if stop_pages:
        try:
            if sorted(int(x) for x in (d.get('stop_pages') or [])) != sorted(int(x) for x in stop_pages):
                return None
        except (TypeError, ValueError):
            return None
    if sha and d.get('sha256') and d['sha256'] != sha:
        return None
    if pages is not None and sorted(pages) != sorted(d.get('pages') or []):
        return None
    return d


def keepers(path):
    """What must survive every step: bookmarks, link annotations, page labels, page count."""
    with pikepdf.open(path) as p:
        n_out = 0
        try:
            with p.open_outline() as ol:
                stack = list(ol.root)
                while stack:
                    it = stack.pop()
                    n_out += 1
                    stack.extend(it.children)
        except Exception:
            n_out = None
        links = sum(1 for pg in p.pages for a in (pg.obj.get('/Annots') or []) if a.get('/Subtype') == '/Link')
        labels = [str(pg.label) for pg in p.pages] if '/PageLabels' in p.Root else None
        return {'pages': len(p.pages), 'bookmarks': n_out, 'links': links, 'page_labels': labels}


def coverage(path):
    """Text operators inside marked content that the tag tree reaches, inside an Artifact, or neither (untagged)."""
    p = pikepdf.open(path)
    st = p.Root.get('/StructTreeRoot')
    pt = {}
    if st is not None and '/ParentTree' in st:

        def nums(n, d=0):
            if '/Nums' in n:
                a = n.Nums
                for k in range(0, len(a) - 1, 2):
                    pt[int(a[k])] = a[k + 1]
            for kid in n.get('/Kids', []) if d < 20 else []:
                nums(kid, d + 1)

        nums(st.ParentTree)
    tot = collections.Counter()
    untagged_pages = []
    for i, pg in enumerate(p.pages, 1):
        arr = pt.get(int(pg.obj.StructParents)) if '/StructParents' in pg.obj else None
        c = collections.Counter()

        def walk(owner, res, depth, stack, arr):
            try:
                ops = pikepdf.parse_content_stream(owner)
            except Exception:
                return
            for a, o in ops:
                o = str(o)
                if o in ('BDC', 'BMC'):
                    tag = str(a[0])
                    mc = None
                    if o == 'BDC' and len(a) > 1 and isinstance(a[1], pikepdf.Dictionary) and '/MCID' in a[1]:
                        mc = int(a[1].MCID)
                    stack.append(
                        'art'
                        if tag == '/Artifact'
                        else (
                            'tree'
                            if mc is not None
                            and isinstance(arr, pikepdf.Array)
                            and mc < len(arr)
                            and isinstance(arr[mc], pikepdf.Dictionary)
                            else ('stale' if mc is not None else 'other')
                        )
                    )
                elif o == 'EMC':
                    if stack:
                        stack.pop()
                elif o in TXT_OPS:
                    c['artifact' if 'art' in stack else ('tagged' if 'tree' in stack else 'untagged')] += 1
                elif o == 'Do' and depth < 3 and res is not None:
                    x = (res.get('/XObject') or {}).get(a[0])
                    if x is not None and x.get('/Subtype') == '/Form':  # a form numbers its own marked content
                        farr = pt.get(int(x.StructParents)) if '/StructParents' in x else arr
                        walk(x, x.get('/Resources', res), depth + 1, list(stack), farr)

        walk(pg, pg.obj.get('/Resources'), 0, [], arr)
        tot += c
        if c['untagged']:
            untagged_pages.append(i)
    p.close()
    return {
        'tagged': tot['tagged'],
        'artifact': tot['artifact'],
        'untagged': tot['untagged'],
        'untagged_pages': untagged_pages[:50],
    }


# ------------------------------------------------------------------ post-steps on our own intermediate files
PLACEHOLDER_ALT = {
    '/Figure': re.compile(r'image \d+'),
    '/Link': re.compile(r'Annotation'),
}  # OpenDataLoader 2.5.12's own words


def drop_placeholder_alt(path):
    """Remove the alt text OpenDataLoader writes on every Figure ("image 12") and Link ("Annotation"): a screen reader
    would say it instead of describing the figure or reading the link's text. Exact matches only; any other alt is kept.
    Changes no page content (checklist 8.2, 2.4.4)."""
    n = {'figures': 0, 'links': 0}
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        st = pdf.Root.get('/StructTreeRoot')
        todo = [st] if st is not None else []
        seen = set()
        while todo:
            e = todo.pop()
            if not isinstance(e, pikepdf.Dictionary):
                continue
            if e.is_indirect:
                if e.objgen in seen:
                    continue
                seen.add(e.objgen)
            pat = PLACEHOLDER_ALT.get(str(e.get('/S')))
            if pat and '/Alt' in e and pat.fullmatch(str(e.Alt)):
                del e['/Alt']
                n['figures' if str(e.S) == '/Figure' else 'links'] += 1
            K = e.get('/K')
            todo.extend(
                k
                for k in (list(K) if isinstance(K, pikepdf.Array) else [K])
                if isinstance(k, pikepdf.Dictionary) and '/S' in k
            )
        if n['figures'] or n['links']:
            pdf.save(path)
    return n


def strip_ocr_layer(path, pages):
    """Remove OCRmyPDF's invisible text (its /OCR-… form, drawn as q /OCR-… Do Q) from the given pages."""
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        for n in pages:
            pg = p.pages[n - 1]
            xo = pg.Resources.get('/XObject') or {}
            names = [k for k in xo.keys() if str(k).startswith('/OCR-')]
            if not names:
                continue
            ops = list(pikepdf.parse_content_stream(pg))
            keep = []
            i = 0
            while i < len(ops):
                a, o = ops[i]
                if (
                    str(o) == 'q'
                    and i + 2 < len(ops)
                    and str(ops[i + 1][1]) == 'Do'
                    and str(ops[i + 1][0][0]) in map(str, names)
                    and str(ops[i + 2][1]) == 'Q'
                ):
                    i += 3
                    continue
                keep.append((a, o))
                i += 1
            pg.obj.Contents = p.make_stream(pikepdf.unparse_content_stream(keep))
            for k in names:
                del xo[k]
        p.save(path)


def scan_page_is_text(doc, n):
    """(page of text?, ink outside the text boxes as a share of the page) for page n of an open PDFium document: the page is
    rendered at SCAN_INK_DPI, ink is gray < SCAN_INK_GRAY (thin lines of a drawing count), and the OCR layer's text boxes
    (PDFium text rects, padded SCAN_INK_PAD px) are masked out. A page of text leaves almost no ink outside its text; a
    photo, a plate (with or without a caption) or a page with a photo leaves a lot, but text in boxes or rules, and text
    the layer lacks (CJK under a Latin layer), leaves some too: see SCAN_TEXT_INK for the labelled pages and the line."""
    from PIL import Image, ImageDraw, ImageChops

    page = doc[n - 1]
    s = SCAN_INK_DPI / 72
    img = page.render(scale=s, grayscale=True).to_pil()
    area, turn = page.get_bbox(), page.get_rotation()
    mask = Image.new('L', img.size, 0)
    dr = ImageDraw.Draw(mask)
    tp = page.get_textpage()
    for i in range(tp.count_rects()):
        x0, top, x1, bot = plpages.as_seen(tp.get_rect(i), area, turn)
        dr.rectangle(
            [x0 * s - SCAN_INK_PAD, top * s - SCAN_INK_PAD, x1 * s + SCAN_INK_PAD, bot * s + SCAN_INK_PAD], fill=255
        )
    ink = img.point(lambda v: 255 if v < SCAN_INK_GRAY else 0)
    share = ImageChops.subtract(ink, mask).histogram()[255] / max(img.width * img.height, 1)
    return share <= SCAN_TEXT_INK, round(share, 4)


@contextlib.contextmanager
def _measuring(path, what):
    """For lib/pagework.py: one of the measures of a page image. 'ink': scan_page_is_text(), None when it fails; 'marks': cjkpages.unread_marks()."""
    with contextlib.closing(pdfium.PdfDocument(path)) as doc:

        def ink(n):
            try:
                return scan_page_is_text(doc, n)
            except Exception:
                return None  # whoever needs this page asks again and gets the error

        yield {'ink': ink, 'marks': lambda n: cjkpages.unread_marks(doc[n - 1])}[what]


def _shows_image(page):
    """Whether the page's resources reach an image, through its forms too."""
    todo, seen = [page.obj.get('/Resources')], set()
    while todo:
        for x in ((todo.pop() or {}).get('/XObject') or {}).values():
            if not isinstance(x, pikepdf.Stream):
                continue
            if x.get('/Subtype') == '/Image':
                return True
            if x.get('/Subtype') == '/Form' and x.objgen not in seen:
                seen.add(x.objgen)
                todo.append(x.get('/Resources'))
    return False


def _form_pages(pdf):
    """{form objgen: pages whose resources reach it}: a form reached from more than one page is shared."""
    use = collections.defaultdict(set)
    for n, pg in enumerate(pdf.pages, 1):
        todo, seen = [pg.obj.get('/Resources')], set()
        while todo:
            res = todo.pop()
            for x in ((res or {}).get('/XObject') or {}).values():
                if isinstance(x, pikepdf.Stream) and x.get('/Subtype') == '/Form' and x.objgen not in seen:
                    seen.add(x.objgen)
                    use[x.objgen].add(n)
                    todo.append(x.get('/Resources'))
    return use


def artifact_page_scans(path, pages, picture_test=(), keep=(), unreadable=None):
    """A Figure that is only the whole-page scan image becomes decoration (checklist 5.1: an image covering the whole page
    is the scan itself, not a figure), on the given pages. The image may be drawn in the page or inside a form (the
    sponsors' scans wrap each page in one form; the tagger then numbers the form's own marked content through its
    /StructParents). picture_test: pages with an existing OCR layer, where the scan becomes decoration only on a page of
    text (scan_page_is_text); any other page keeps its Figure (pictures, plates, pages with photos, and unclear pages).
    keep (review 08, decision 5): pages a person kept at the CJK stop (KEEP_CJK_PAGES): their scan always keeps its Figure,
    whatever its ink, so the page reaches the AI as a picture, as the Keep note says. unreadable (#227): {page: kind} of the
    pages whose text can't stand in for their picture (sideways.unreadable): a page of text by its ink keeps its Figure too.
    A form shared with another page, or one nested deeper than FORM_DEPTH, is a misfit (left as tagged).
    Returns {'pages': changed pages, 'kept': {page: ink share}, 'kept_by_person': [pages], 'kept_unreadable': {page: kind} (kept
    for that reason alone), 'measured': {page: ink share}, 'misfits': [[page, why]]}."""
    out = {'pages': [], 'kept': {}, 'kept_by_person': [], 'kept_unreadable': {}, 'measured': {}, 'misfits': []}
    keep, unreadable = set(keep), unreadable or {}
    picture_test = set(picture_test)
    doc = pdfium.PdfDocument(path) if picture_test else None
    try:
        with pikepdf.open(path, allow_overwriting_input=True) as p:
            st = p.Root.get('/StructTreeRoot')
            if st is None:
                return out
            pt = {}

            def nums(nd, d=0):
                if '/Nums' in nd:
                    a = nd.Nums
                    for k in range(0, len(a) - 1, 2):
                        pt[int(a[k])] = a[k + 1]
                for kid in nd.get('/Kids', []) if d < 20 else []:
                    nums(kid, d + 1)

            nums(st.ParentTree)
            shared = _form_pages(p)
            changed_any = False
            gone = {}  # tag -> its Figures that go. Its list is written once, at the end: a book's tags are one long list

            def rest(k, els):
                return [x for x in k if not (isinstance(x, pikepdf.Dictionary) and x.objgen in els)]

            def leave(par, els):
                pk = par.get('/K')
                if isinstance(pk, pikepdf.Array):
                    par.K = pikepdf.Array(rest(pk, els))
                elif isinstance(pk, pikepdf.Dictionary) and pk.objgen in els:
                    del par['/K']

            ask = [n for n in pages if n in picture_test and _shows_image(p.pages[n - 1])]
            inks = pagework.each(_measuring, (path, 'ink'), ask)
            ask = set(ask)  # measured ahead, while the pages before are read here
            for n in pages:
                ink = next(inks) if n in ask else None
                pg = p.pages[n - 1]
                vr = visible_rect(pg)
                parr = pt.get(int(pg.obj.StructParents)) if '/StructParents' in pg.obj else None
                hits, streams, bad = [], {}, None  # hits: (stream key, op index, mcid, ParentTree array)

                def walk(owner, res, ctm, arr, key, depth):
                    nonlocal bad
                    ops = list(pikepdf.parse_content_stream(owner))
                    streams[key] = (owner, ops)
                    xo = (res or {}).get('/XObject') or {}
                    stk, open_mc = [], []
                    for idx, ins in enumerate(ops):
                        o, a = str(ins.operator), ins.operands
                        if o == 'q':
                            stk.append(ctm)
                        elif o == 'Q' and stk:
                            ctm = stk.pop()
                        elif o == 'cm':
                            ctm = _mul([float(x) for x in a], ctm)
                        elif o == 'BDC':
                            mc = int(a[1].MCID) if isinstance(a[1], pikepdf.Dictionary) and '/MCID' in a[1] else None
                            open_mc.append([idx, str(a[0]), mc, 0, 0])
                        elif o == 'BMC':
                            open_mc.append([idx, str(a[0]), None, 0, 0])
                        elif o == 'EMC' and open_mc:
                            bi, tag, mc, imgs, other = open_mc.pop()
                            if tag == '/Figure' and mc is not None and imgs == 1 and other == 0:
                                hits.append((key, bi, mc, arr))
                            if open_mc:
                                open_mc[-1][3] += imgs
                                open_mc[-1][4] += other
                        elif o in TXT_OPS and open_mc:
                            open_mc[-1][4] += 1
                        elif o == 'Do':
                            x = xo.get(a[0])
                            if x is None:
                                continue
                            if x.get('/Subtype') == '/Image':
                                if open_mc:
                                    open_mc[-1][3 if visible_cover(ctm, vr) >= 0.85 else 4] += (
                                        1  # the whole visible page: the scan
                                    )
                            elif x.get('/Subtype') == '/Form':
                                if open_mc:
                                    open_mc[-1][4] += 1
                                if depth >= tagfix.FORM_DEPTH:
                                    bad = f'a form is nested deeper than {tagfix.FORM_DEPTH}'
                                    return
                                m = [float(v) for v in x.get('/Matrix', [1, 0, 0, 1, 0, 0])]
                                farr = pt.get(int(x.StructParents)) if '/StructParents' in x else arr
                                walk(x, x.get('/Resources', res), _mul(m, ctm), farr, key + (x.objgen,), depth + 1)

                try:
                    walk(pg, pg.obj.get('/Resources'), [1, 0, 0, 1, 0, 0], parr, ('page',), 0)
                except Exception as e:
                    bad = f'content could not be read ({str(e)[:80]})'
                if bad:
                    out['misfits'].append([n, bad])
                    continue
                hits = [h for h in hits if isinstance(h[3], pikepdf.Array)]
                if not hits:
                    continue
                if n in picture_test:
                    is_text, share = ink or scan_page_is_text(doc, n)
                    out['measured'][n] = share
                    if not is_text or n in keep or n in unreadable:
                        out['kept'][n] = share
                        if is_text and n in keep:
                            out['kept_by_person'].append(n)
                        elif is_text:
                            out['kept_unreadable'][n] = unreadable[n]
                        continue
                elif n in keep:
                    out['kept'][n] = None
                    out['kept_by_person'].append(n)
                    continue
                if any(len(shared.get(k[-1], ())) > 1 for k, _, _, _ in hits if k != ('page',)):
                    out['misfits'].append([n, 'the scan sits in a form another page uses too'])
                    continue
                changed = set()
                for key, bi, mc, arr in hits:
                    el = arr[mc] if mc < len(arr) else None
                    if not isinstance(el, pikepdf.Dictionary) or str(el.get('/S')) != '/Figure':
                        continue
                    k = el.get('/K')
                    kids = rest(k, gone.get(el.objgen, ())) if isinstance(k, pikepdf.Array) else [k]
                    if len(kids) != 1:
                        continue  # the Figure holds more than this image: leave it
                    streams[key][1][bi] = pikepdf.ContentStreamInstruction(
                        [pikepdf.Name('/Artifact'), pikepdf.Dictionary(Type=pikepdf.Name('/Layout'))],
                        pikepdf.Operator('BDC'),
                    )
                    arr[mc] = None
                    par = el.get('/P')
                    if par is not None and par.is_indirect and el.is_indirect:
                        gone.setdefault(par.objgen, set()).add(el.objgen)
                    elif par is not None:
                        leave(par, {el.objgen})  # a tag without a number of its own can't be found again: written now
                    changed.add(key)
                for key in changed:
                    owner, ops = streams[key]
                    data = pikepdf.unparse_content_stream(ops)
                    if key == ('page',):
                        pg.obj.Contents = p.make_stream(data)
                    else:
                        owner.write(data)
                if changed:
                    out['pages'].append(n)
                    changed_any = True
            for og, els in gone.items():
                leave(p.get_object(og), els)
            inks.close()  # no helper has the file open when it is written
            if changed_any:
                p.save(path)
    finally:
        if doc is not None:
            doc.close()
    return out


def page_scans_step(path, rec, layer_pages, ocr_done, keep, flag):
    """artifact_page_scans on the pages with an existing OCR layer and those intake OCR'd, with its record in rec and its notes. A page printed sideways or
    upside down, or whose text may be in pieces (rec's two sideways checks), keeps its scan as a Figure, recorded and said apart (#227, checklist 8.1)."""
    both = sorted(set(ocr_done) | set(layer_pages))
    with contextlib.closing(pdfium.PdfDocument(path)) as doc:
        bad_text = sideways.unreadable(rec, lambda p: doc[p - 1].get_textpage().get_text_range())
    art = artifact_page_scans(path, both, picture_test=both, keep=keep, unreadable=bad_text)
    no_text = art['kept_unreadable']
    of = lambda d, ps: {str(k): v for k, v in sorted(d.items()) if k in ps}
    if ocr_done:
        rec['ocr']['scan_images_marked_decoration'] = [p for p in art['pages'] if p in ocr_done]
        rec['ocr']['scan_images_kept_as_figure'] = of(art['kept'], ocr_done)
        if of(no_text, ocr_done):
            rec['ocr']['scan_images_kept_text_unusable'] = of(no_text, ocr_done)
    if layer_pages:
        rec['page_scans'] = {
            'layer_pages': len(layer_pages),
            'marked_decoration': [p for p in art['pages'] if p in layer_pages],
            'kept_as_figure': of(art['kept'], layer_pages),
            **(
                {'kept_by_person': [p for p in art['kept_by_person'] if p in layer_pages]}
                if art['kept_by_person']
                else {}
            ),
            **({'kept_text_unusable': of(no_text, layer_pages)} if of(no_text, layer_pages) else {}),
            'ink_outside_text': of(art['measured'], layer_pages),
            'rule': f'ink outside the OCR text boxes at most {SCAN_TEXT_INK:.0%} of the page',
            'misfits': art['misfits'][:30],
        }
    if no_text:
        flag(
            'Page scans kept, text may not be usable',
            'these pages are printed sideways or upside down, or their text may be in pieces, so the '
            'picture of the page may be its only usable copy: it stays a figure for the AI or a person to describe',
            sorted(no_text),
            check=False,
        )
    if more := sorted(set(art['kept']) - set(no_text)):
        flag(
            'Page scans kept as figures',
            f'on these pages with OCR text, the page image holds more than text (a picture, '
            f'a plate, a map or a drawing: over {SCAN_TEXT_INK:.0%} of the page is ink outside the OCR text), so the whole-page '
            'image stays a figure for the AI or a person to describe; a page of text in boxes or ruled tables can land here too. '
            'A photo inside a page of text gets no figure of its own',
            more[:20],
            check=False,
        )
    if art['misfits']:
        flag(
            'Page scans not checked',
            'on these pages the whole-page scan could not be marked as decoration safely ('
            f'{art["misfits"][0][1]}): it stays a figure',
            [m[0] for m in art['misfits']][:20],
            check=False,
        )
    return art


def form_copies(path, tmp, flag):
    """lib/formcopies.py on the tagged file, in place. Used only when every changed page draws the same pixels and holds the
    same text as before; otherwise the shared drawing stays, with its text tagged on each page ('used': False)."""
    new = os.path.join(tmp, 'form_copies.pdf')
    with pikepdf.open(path) as p:
        r = formcopies.split(p)
        if r['pages']:
            p.save(new)
    if not r['pages']:
        return r
    cmp = compare(path, new, only=set(r['pages']))
    r['used'] = not (cmp['pixels'] or cmp['text'] or cmp.get('page_count'))
    if not r['used']:
        r['differs'] = {'pixels': cmp['pixels'], 'text': cmp['text']}
        return r
    shutil.copyfile(new, path)
    flag(
        'Shared drawing copied',
        'the PDF keeps a drawing with text once and shows it on several pages, and the auto-tagger tagged its text on '
        'each of them. Each of these pages now has its own copy, so the text has one tag on each page. The pages look the same and hold '
        'the same text',
        r['pages'],
        check=False,
    )
    return r


# ------------------------------------------------------------------ column pages of scanned books (#227, checklist 6.2 and 6.4)
def without_page_scans(src, dst, pages):
    """Write dst: a copy of src with the images that cover the visible page left out on these pages (the scan itself: the share
    artifact_page_scans uses), drawn in the page or inside its forms. Every other image and all text stay. A form shared with
    another page, or nested deeper than FORM_DEPTH, is left as it is. Returns the pages an image was left out on."""
    out = []
    with pikepdf.open(src) as p:
        shared = _form_pages(p)
        for n in pages:
            pg = p.pages[n - 1]
            vr = visible_rect(pg)
            cut = {}

            def walk(owner, res, ctm, key, depth):
                ops = list(pikepdf.parse_content_stream(owner))
                xo = (res or {}).get('/XObject') or {}
                stk, keep = [], []
                for ins in ops:
                    o, a = str(ins.operator), ins.operands
                    if o == 'q':
                        stk.append(ctm)
                    elif o == 'Q' and stk:
                        ctm = stk.pop()
                    elif o == 'cm':
                        ctm = _mul([float(x) for x in a], ctm)
                    x = xo.get(a[0]) if o == 'Do' else None
                    if (o == 'INLINE IMAGE' or x is not None and x.get('/Subtype') == '/Image') and visible_cover(
                        ctm, vr
                    ) >= PAGE_FIGURE_COVER:
                        continue
                    if (
                        x is not None
                        and x.get('/Subtype') == '/Form'
                        and depth < tagfix.FORM_DEPTH
                        and len(shared.get(x.objgen, ())) <= 1
                    ):
                        walk(
                            x,
                            x.get('/Resources', res),
                            _mul([float(v) for v in x.get('/Matrix', [1, 0, 0, 1, 0, 0])], ctm),
                            x.objgen,
                            depth + 1,
                        )
                    keep.append(ins)
                if len(keep) < len(ops):
                    cut[key] = (owner, keep)

            walk(pg, pg.obj.get('/Resources'), [1, 0, 0, 1, 0, 0], None, 0)
            for key, (owner, keep) in cut.items():
                data = pikepdf.unparse_content_stream(keep)
                if key is None:
                    pg.obj.Contents = p.make_stream(data)
                else:
                    owner.write(data)
            if cut:
                out.append(n)
        p.save(dst)
    return out


def column_order(path, src, pages, tmp, autotag):
    """After auto-tag, on the scanned pages of a book: put the tags of each page printed in columns in column order. path: the
    tagged file, changed in place (tree order only); src: the PDF it was tagged from; autotag: tags a file (main's own call, in
    the same tagger slot and with the same limits), returns (tagged file, its step record). The tagger finds columns by the empty strip between them, which the page image
    covers, so a temporary copy without the page images is tagged and its order taken over (lib/colorder.py). A book whose
    scanned pages show no columns read across costs one look at its tags. Nothing here stops the book: when a step fails, the
    tagger's first order stays and the pages are listed. Returns the record for intake.json (`column_order`)."""
    t0 = time.time()
    out = {'pages_looked_at': len(pages), 'candidates': [], 'moved': [], 'left': {}}
    why, first, go = 'failed', {}, []
    try:
        first = colorder.look(path, pages)
        go, left = colorder.candidates(first)
        out['candidates'] = go
        out['left'].update(left)
        out['seconds_first_look'] = round(time.time() - t0, 1)
        if go:
            d = os.path.join(tmp, 'columns')
            os.makedirs(d, exist_ok=True)
            copy = os.path.join(d, 'columns.pdf')
            cut = set(without_page_scans(src, copy, pages))
            out['page_images_left_out'] = len(cut)
            out['left'].update({n: 'no scan' for n in go if n not in cut and colorder.late(first[n])})
            go = [n for n in go if n in cut]
        if go:
            again, step = autotag(copy, d)
            out['autotag'] = {k: step.get(k) for k in ('seconds', 'slot', 'waited_for_slot_seconds', 'error')}
            if step['error'] or not os.path.exists(again):
                raise RuntimeError(step['error'] or 'no output file')
            colorder.unwrap(again)
            with pikepdf.open(again, allow_overwriting_input=True) as tp:
                if sum(strays.repair(tp, empties='remove')['removed'].values()):
                    tp.save(again)
            new = os.path.join(d, 'ordered.pdf')
            got = colorder.transfer(path, new, first, colorder.look(again, go), go)
            why = 'check'
            if got['moved']:  # tree order only: pages, text, tags and their index are compared before it is used
                cmp = compare(path, new)
                out['check'] = {
                    'pixels_differ': cmp['pixels'],
                    'text_differs': cmp['text'],
                    'page_count': cmp['page_count'],
                    'same_tags': got['ok'],
                }
                if cmp['page_count'] or cmp['pixels'] or cmp['text'] or not got['ok']:
                    got['left'].update({n: 'check' for n in got['moved']})
                    got['moved'] = []
                else:
                    os.replace(new, path)
            out['moved'] = got['moved']
            out['left'].update(got['left'])
    except Exception as e:
        out['error'] = f'{type(e).__name__}: {e}'[-600:]
        out['left'].update({n: why for n in go if colorder.late(first[n])})
    out['left'] = {str(n): out['left'][n] for n in sorted(out['left'])}
    out['seconds'] = round(time.time() - t0, 1)
    return out


column_flags = colorder.flags


def hidden_lines(path, src, tmp):
    """After auto-tag: lines of the text that the tagger marked as decoration get their tags back, or are listed for a person
    (lib/hiddenlines.py). path: the tagged file, changed in place only when every check of the result passes; src: the PDF it was
    tagged from (what is decoration there stays so). Nothing here stops the book: when a check or the step fails, the earlier file
    stays and the lines are listed. Returns the record for intake.json (`hidden_lines`)."""
    t0 = time.time()
    out = {'restored': [], 'left': [], 'crowded': {}}
    lines, held = [], {}
    try:
        found = hiddenlines.find(path, src)
        lines, held = found['lines'], found['held']
        out['crowded'] = {str(n): k for n, k in found['crowded'].items()}
        if found['own']:
            out['decoration_in_the_original'] = found['own']
        new = os.path.join(tmp, 'hidden-lines.pdf')
        done = hiddenlines.restore(path, new, lines)
        if done:
            wrong = hiddenlines.right(path, new, done)
            cmp = compare(path, new)
            out['check'] = {
                'pixels_differ': cmp['pixels'],
                'text_differs': cmp['text'],
                'page_count': cmp['page_count'],
                'tags': wrong or 'as expected',
            }
            if wrong or cmp['page_count'] or cmp['pixels'] or cmp['text']:
                raise RuntimeError('the result did not pass its own check')
            os.replace(new, path)
            out['restored'] = [{k: d[k] for k in ('page', 'text', 'lines', 'tag', 'joined')} for d in done]
    except Exception as e:
        out['error'] = f'{type(e).__name__}: {e}'[-600:]
        for x in lines:
            x['why'] = x['why'] or 'check'
    out['left'] = [{'page': x['page'], 'text': x['text'], 'why': x['why']} for x in lines if x['why']]
    out['seconds'] = round(time.time() - t0, 1)
    out['to_check'] = hiddenlines.to_check([x for x in lines if x['why']], held)
    return out


def hidden_lines_of_earlier(rec, path, src):
    """An intake made before that step, used again: its record (rec) gets the same search, read only, so that these lines are listed. path: its PDF,
    which the saved AI reply was written for, so nothing is given back; src: the original. Returns whether rec was completed."""
    if 'hidden_lines' in rec or not (rec.get('result') or {}).get('pdf') or not os.path.exists(path):
        return False
    t0 = time.time()
    out = {'restored': [], 'left': [], 'crowded': {}, 'reused': True}
    lines, held = [], {}
    try:
        with pikepdf.open(src) as a, pikepdf.open(path) as b:
            same = len(a.pages) == len(b.pages)  # split spreads: the original's pages are others
        found = hiddenlines.find(path, src if same else None)
        lines, held = found['lines'], found['held']
        out['crowded'] = {str(n): k for n, k in found['crowded'].items()}
        if found['own']:
            out['decoration_in_the_original'] = found['own']
        for x in lines:
            x['why'] = x['why'] or 'reused'
    except Exception as e:
        out['error'] = f'{type(e).__name__}: {e}'[-600:]
    out['left'] = [{'page': x['page'], 'text': x['text'], 'why': x['why']} for x in lines]
    out['seconds'] = round(time.time() - t0, 1)
    out['to_check'] = hiddenlines.to_check(lines, held)
    rec['hidden_lines'] = out
    pages = set()
    for what, why, ps, check in hiddenlines.flags(out):
        rec.setdefault('flags', []).append({'what': what, 'why': why, **({'pages': ps} if ps else {}), 'check': check})
        pages |= set(ps or [])
    try:  # the printed page numbers of the pages it names, for intake.md
        with pikepdf.open(path) as p_:
            rec['cited_labels'] = {
                **{str(n): str(p_.pages[n - 1].label) for n in sorted(pages)},
                **(rec.get('cited_labels') or {}),
            }
    except Exception:
        pass  # no page labels, or malformed ones: PDF pages only
    return True


# ------------------------------------------------------------------ intake.md: the record for a person
def _pages(ps, labels):
    """PDF page numbers as collapsed ranges, with printed labels where they exist and differ: "PDF 381–386 (printed 391–396)"."""
    ps = sorted({int(p) for p in ps or []})
    out, i = [], 0

    def lab(p):
        return (labels or {}).get(str(p))

    while i < len(ps):
        j = i
        while j + 1 < len(ps) and ps[j + 1] == ps[j] + 1:
            j += 1
        a, b = ps[i], ps[j]
        la, lb = lab(a), lab(b)
        txt = f'PDF {a}' if a == b else f'PDF {a}–{b}'
        if la and lb and (la != str(a) or lb != str(b)):
            txt += (
                f' (printed {la})'
                if a == b
                else (f' (printed {la} to {lb})' if '–' in la + lb else f' (printed {la}–{lb})')
            )  # spreads: "210–211"
        out.append(txt)
        i = j + 1
    return ', '.join(out) if out else 'none'


def column_row(co, labels):
    """The line of intake.md's steps for column_order's record."""
    return (
        'Scanned pages in columns',
        (
            'put in column order: ' + _pages(co['moved'], labels)
            if co.get('moved')
            else 'none had to be put in column order'
        )
        + (f'; to check: {_pages(co["left"], labels)}' if co.get('left') else '')
        + ('; not checked: the check could not be made' if co.get('error') and not co.get('left') else '')
        + f' ({co.get("seconds", 0):.0f} seconds'
        + (f', {co["autotag"]["seconds"] or 0:.0f} of them for the second auto-tagging)' if co.get('autotag') else ')'),
    )


def intake_glance(rec):
    """The numbers behind intake.md's "Overview", kept in intake.json (and so in record.json) as `glance`."""
    o, tt, fl = rec.get('ocr') or {}, rec.get('text_test') or {}, rec.get('flags') or []
    ocr_pages = o.get('pages_with_ocr_text') or []
    v = (rec.get('review') or {}).get('ocr_text_approved')
    flagged = ocr_layer_flagged(rec)  # an existing OCR layer the test flagged needs the same approval
    ocr_open = bool(ocr_pages or flagged) and not (
        isinstance(v, dict) and v.get('verdict') == 'approved' and not ocrpages.left(rec)
    )  # #227: an approval counts for the pages it names
    ocr_open = ocr_open or bool(
        ocrpages.no_text_words(rec)
    )  # B1.1: and none answers for the scanned pages without text
    sc = [p for p in tt.get('pages') or [] if p.get('cer') is not None]
    return {
        'schema': 'intake-glance/0.1',
        'status': rec.get('status'),
        'needs_person': sum(1 for f in fl if f.get('check')) + (1 if ocr_open else 0),
        'notes': sum(1 for f in fl if not f.get('check')),
        'ocr_pages': ocr_pages,
        'picture_pages': o.get('image_pages_without_text') or [],
        'ocr_layer_flagged': flagged,
        'placeholder_alt_removed': (rec.get('checks') or {}).get('placeholder_alt_removed'),
        'text_test': {
            'verdict': tt.get('verdict'),
            'median_cer': tt.get('median_cer'),
            'sampled': len(sc),
            'suspicious_added': sum(1 for p in sc if p.get('suspicious')),
            'front_matter_skipped': bool(tt.get('front_matter_skipped')),
            'best': min(sc, key=lambda p: p['cer'])['page'] if sc else None,
            'best_cer': min(p['cer'] for p in sc) if sc else None,
            'worst': max(sc, key=lambda p: p['cer'])['page'] if sc else None,
            'worst_cer': max(p['cer'] for p in sc) if sc else None,
            'over_ok': sorted(p['page'] for p in sc if p['cer'] > CER_OK),
            'over_bad': sorted(p['page'] for p in sc if p['cer'] > CER_BAD),
        },
    }


def glance_lines(rec, labels):
    """intake.md's "## Overview" block (checklist 1.2, 3.1, rule 2), from rec['glance']."""
    g = rec.get('glance') or intake_glance(rec)
    st = g['status']
    t = g['text_test']

    def P(ps):
        return _pages(ps, labels)

    def pl(n, w):
        return f'{n} {w}{"" if n == 1 else "s"}'

    if st == 'done':
        parts = ['auto-tagged']
        if g['ocr_pages']:
            parts.append(f'OCR text added on {pl(len(g["ocr_pages"]), "page")} ({P(g["ocr_pages"])})')
        if g['picture_pages']:
            parts.append(f'{pl(len(g["picture_pages"]), "scanned page")} without OCR text ({P(g["picture_pages"])})')
        ph = g.get('placeholder_alt_removed') or {}
        if ph.get('figures') or ph.get('links'):
            parts.append(
                f'placeholder alt text removed from {ph.get("figures", 0):,} figures and {ph.get("links", 0):,} links'
            )
        result = 'ready for the pipeline: ' + ' · '.join(parts)
    else:
        result = {'planned': 'plan only, nothing changed', 'stopped': 'stopped for a person', 'failed': 'failed'}.get(
            st, st or 'not finished'
        ) + f': {rec.get("summary") or "no summary recorded"}'
    L = [
        '## Overview',
        '',
        f'**Result:** {result}  ',
        f'**Needs a person:** {g["needs_person"]} (below) · **Notes:** {g["notes"]}  ',
    ]
    v = (rec.get('review') or {}).get('ocr_text_approved')
    if g['ocr_pages'] or g.get('ocr_layer_flagged'):
        L.append(
            '**OCR text reviewed by a person:** '
            + (intake_words(rec) or 'not reviewed (on the review page, or with review_ocr.py)')
        )
    L.append('')
    if t['sampled']:
        n_ok = len(t['over_ok'])
        head = {
            'usable': 'Yes, usable.' if not n_ok else f'Usable overall, with {pl(n_ok, "page")} to check by eye.',
            'doubtful': 'Doubtful: a person decides.',
            'unusable': 'No: unusable.',
        }.get(t['verdict'], f'{t["verdict"]}.')
        L += [
            f'**Is the existing text trustworthy?** {head}',
            f"{pl(t['sampled'], 'sample page')} {'was' if t['sampled'] == 1 else 'were'} read by OCR and compared with the PDF's own text.",
            'The samples are spread evenly through the book'
            + (', skipping the front matter.' if t['front_matter_skipped'] else '.')
            + (
                f' {pl(t["suspicious_added"], "page")} that looked suspicious {"was" if t["suspicious_added"] == 1 else "were"} added.'
                if t['suspicious_added']
                else ''
            ),
        ]
        if t['median_cer'] is not None:
            L.append(f'On a typical page, {differ_words(t["median_cer"])}.')
        L.append(
            f'Characters that differ: best page {t["best_cer"]:.1%} ({P([t["best"]])}) · worst {t["worst_cer"]:.1%} ({P([t["worst"]])})'
            + (
                f' · {pl(n_ok, "page")} over 5%: {P(t["over_ok"])}'
                + (f' ({len(t["over_bad"])} of them over 15%: {P(t["over_bad"])})' if t['over_bad'] else '')
                if n_ok
                else ' · no page over 5%'
            )
            + '.'
        )
        L += [
            'How to read this: 5% or less = usable · 5–15% = a person decides · over 15% = unusable.',
            "The book is judged on a typical page (the median), so a few bad pages don't stop it; they are listed for a person.",
            "Even a perfect text layer doesn't score 0%: OCR makes its own mistakes.",
            'A bad page can mean the text layer is wrong there, or that OCR misread the page (tables, pictures, phonetic symbols, foreign words).',
            '',
        ]
    elif t['verdict'] == 'not tested':
        L += ['**Is the existing text trustworthy?** Not tested: no page had a text layer.', '']
    items = []
    for f in rec.get('flags') or []:
        if not f.get('check'):
            continue
        w, why, ps = f['what'], f.get('why') or '', f.get('pages') or []
        if w == 'Text layer' and 'unusable' in why:
            txt = f'Text layer unusable on {pl(len(ps), "sample page")}'
        elif w == 'Text layer' and 'partly disagree' in why:
            txt = f'Text layer doubtful on {pl(len(ps), "sample page")}'
        elif w == 'CJK OCR: needs a person':
            txt = 'CJK OCR text needs a person'
        elif w == 'Low-resolution scans':
            txt = 'Low-resolution scan' + ('s' if len(ps) != 1 else '') + ', read enlarged by OCR'
        else:
            txt = w
        items.append(txt + (f': {P(ps)}' if ps else ''))
    if (g['ocr_pages'] or g.get('ocr_layer_flagged')) and (
        not (isinstance(v, dict) and v.get('verdict') == 'approved') or ocrpages.left(rec)
    ):
        what, open_ = ocr_finding(rec)  # #227: with some pages approved, the others only
        items.append(what + (f': {P(open_)}' if open_ else ' (the existing OCR layer was flagged)'))
    none = sorted({*ocrpages.undecided(rec), *ocrpages.with_choice(rec, ocrpages.REPAIR)})  # B1.1
    if none:
        items.append(f'Scanned pages without OCR text need a decision: {P(none)}')
    if items:
        L += ['**Needs a person**'] + [f'{i}. {x}' for i, x in enumerate(items, 1)] + ['']
    return L


def write_md(rec, path):
    """intake.md beside intake.json: the same record for a person, for every outcome (planned, done, stopped, failed,
    skipped). Rewritten whenever intake.json is saved, and by review_ocr.py when a verdict is recorded."""
    o, t, tt = rec.get('ocr') or {}, (rec.get('triage') or {}).get('counts') or {}, rec.get('text_test') or {}
    c, tv, lang = rec.get('checks') or {}, rec.get('tools') or {}, rec.get('language') or {}
    labels = rec.get('cited_labels') or {}
    st = rec.get('status') or 'not finished'
    L = [
        f'# Intake: {(rec.get("original") or {}).get("file", "file name not recorded")}',
        '',
        f'**Status:** {st}: {rec.get("summary") or "no summary recorded"}  ',
        ' · '.join(
            x
            for x in [
                f'{(rec.get("original") or {}).get("pages")} pages'
                if (rec.get('original') or {}).get('pages')
                else None,
                rec.get('written'),
                f'OCR_LANG {lang["ocr_lang"]}' if lang.get('ocr_lang') else None,
                ', '.join(
                    f'{k} {v}'
                    for k, v in (
                        ('Tesseract', tv.get('tesseract')),
                        ('OCRmyPDF', tv.get('ocrmypdf')),
                        ('OpenDataLoader', tv.get('opendataloader_pdf')),
                    )
                    if v
                )
                or None,
            ]
            if x
        ),
    ]
    if st == 'skipped':
        L += ['', 'The PDF already has a tag tree: intake leaves it alone and the pipeline works on the original.']
        if ocrpages.required(rec):
            L += [
                '',
                '**OCR text reviewed by a person:** '
                + (intake_words(rec) or 'not reviewed (on the review page, or with review_ocr.py)'),
            ]  # #224: an edited copy
        open(path, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
        return
    L += [''] + glance_lines(rec, labels)
    rows = []
    tg = rec.get('tag_tree') or {}
    if tg.get('status') == 'placeholder':
        figs = tg.get('figures') or []
        rows.append(
            (
                'Existing tag tree',
                'a placeholder ('
                + ', '.join(f'{k.lstrip("/")} {v}' for k, v in (tg.get('elements') or {}).items())
                + '; no text structure): set aside, the book is auto-tagged. Figures with alt text recorded: '
                f'{sum(1 for f in figs if f.get("kind") == "publisher")} publisher, {sum(1 for f in figs if f.get("kind") == "placeholder")} placeholder',
            )
        )
    if t:
        rows.append(('Pages', ' · '.join(f'{v} {k.replace("-", " ")}' for k, v in t.items())))
    if tt:
        v = tt.get('verdict') or 'not tested'
        rows.append(
            (
                'Text-layer test (1.2)',
                v
                + (
                    f': {differ_words(tt["median_cer"])} on a typical page ({tt["scored"]} sample pages)'
                    if tt.get('median_cer') is not None and tt.get('scored')
                    else ''
                ),
            )
        )
    olt = rec.get('ocr_layer_test') or {}
    if olt:
        rows.append(
            (
                'Existing OCR layer (scanned pages)',
                olt.get('verdict', 'not tested')
                + (
                    f': {differ_words(olt["median_cer"])} from a fresh reading '
                    f'by a different OCR model on a typical page ({olt.get("scored")} sample pages)'
                    if olt.get('median_cer') is not None
                    else ''
                )
                + ('; diacritics missing from the layer' if olt.get('diacritics') else ''),
            )
        )
    cp = rec.get('cjk_probe') or {}
    if cp:
        rows.append(
            (
                "CJK on pages to be OCR'd",
                (_pages(cp['cjk_pages_from_ocr'], labels) + ' (from the OCR text)')
                if cp.get('cjk_pages_from_ocr')
                else (
                    _pages(cp.get('cjk_pages'), labels)
                    + (
                        f' ({cp["pages_checked"]} of {cp["pages_to_ocr"]} pages checked)'
                        if cp.get('pages_checked', 0) < cp.get('pages_to_ocr', 0)
                        else ''
                    )
                )
                if cp.get('cjk_pages')
                else 'none found',
            )
        )
    if st == 'planned' or not o:
        pl = rec.get('plan') or {}
        rows.append(
            (
                'Plan',
                (
                    f'OCR ({pl.get("ocr_mode")} mode) on {_pages(pl.get("ocr_pages"), labels)}'
                    if pl.get('ocr_pages')
                    else 'no OCR'
                )
                + ('; then auto-tagging' if pl.get('autotag') else ''),
            )
        )
    if o:
        rows.append(('OCR text added', _pages(o.get('pages_with_ocr_text'), labels)))
        rows.append(('Scanned pages without OCR text', _pages(o.get('image_pages_without_text'), labels)))
    co = rec.get('column_order')
    if co:
        rows.append(column_row(co, labels))
    cov = c.get('coverage')
    if st == 'done':
        rows.append(
            (
                'Checks',
                'appearance and text unchanged after '
                + ('OCR and ' if o else '')
                + 'auto-tagging'
                + (f'; tag tree reaches {cov["tagged"]:,} text runs, {cov["untagged"]} untagged' if cov else '')
                + '; bookmarks, links and page labels kept',
            )
        )
    if o.get('pages_with_ocr_text'):
        rows.append(
            ('OCR text reviewed by a person', intake_words(rec) or 'not reviewed (record a verdict with review_ocr.py)')
        )
    if rows:
        L += ['', '| | |', '|---|---|'] + [f'| {a} | {b} |' for a, b in rows]
    fl = rec.get('flags') or []

    def item(f):
        return (
            f'- **{f["what"]}**' + (f' ({_pages(f.get("pages"), labels)})' if f.get('pages') else '') + f': {f["why"]}'
        )

    ch = [f for f in fl if f.get('check')]
    nt = [f for f in fl if not f.get('check')]
    L += ['', '## For a person (CHECK)', ''] + ([item(f) for f in ch] or ['- none'])
    L += ['', '## Notes', ''] + ([item(f) for f in nt] or ['- none'])
    open(path, 'w', encoding='utf-8').write('\n'.join(L) + '\n')


# ------------------------------------------------------------------ main
def other_letters(text):
    """Letters of a script other than Latin, Chinese, Japanese or Korean, by the first word of their Unicode name
    (GREEK, CYRILLIC, ARABIC…). IPA and other Latin extensions are LATIN, so a book with phonetic spellings counts as
    Latin script (--languages only: scripts() is unchanged for intake's own choices)."""
    c = collections.Counter()
    for ch in text:
        if not ch.isalpha():
            continue
        w = unicodedata.name(ch, 'UNKNOWN').split(' ', 1)[0]
        if w not in ('LATIN', 'CJK', 'HIRAGANA', 'KATAKANA', 'HANGUL', 'MODIFIER', 'HALFWIDTH', 'FULLWIDTH'):
            c[w] += 1
    return c


OSD_TEXT_CONF = (
    4.0  # --languages: Tesseract's orientation confidence at or above this = the scanned page has text to read.
)
#   Calibrated 2026-11-07 on 14 sampled pages of 7 books: text pages 4.7–20 (sojourners' and
#   expedition's Latin pages, a Korean scan 12.8); covers, pictures and Part openers with a few
#   words beside a graphic 0.08–3.4 (ilokano's cover read "Cyrillic", expedition's Part openers
#   "Cyrillic", a dwellings page "Devanagari"); several gave no reading at all. Its script
#   confidence doesn't tell them apart (the Korean scan's is 0.15), so it isn't used. A page under
#   it is "no text to read": OCR'd as English, as before (intake's CJK check still reads every page).
OSD_CJK_CONF = 1.5  # a reading of a CJK script (Korean, Japanese, Han) counts from this lower confidence (R9, Patrick's
#   test 2026-11-07: a low-resolution Korean newspaper scan, KTimes 1985 8 2, read "Korean" at 1.9,
#   was not asked, and its estimate ran 3.5 minutes to intake's CJK stop before the question came).
#   None of the 14 calibration pages under 4.0 was read as a CJK script; a wrong one costs only a
#   question, with Korean or Japanese suggested and Han never guessed.
STRAY_MAJORITY_MIN = (
    4  # --languages (review 06 M2, 2026-12-04): a script read on exactly ONE sampled scanned page is set aside
)
#   as a stray when the most-read script has at least this many readable pages and either the
#   majority is Latin and the stray is neither Latin nor CJK (teika: 11 Latin pages and one
#   "Cyrillic" reading asked an "other script" question that a Latin book never needed), or the
#   majority is Han and the stray is kana or Hangul (yao-intelligences: Han pages and one "Hangul"
#   reading preselected Korean on a Chinese book). A CJK reading among Latin pages always counts
#   (a few CJK pages in an English book are what the question is for), and so does a script read
#   on 2+ pages or any reading when the majority has fewer pages than this.
TEXT_CJK_MIN, TEXT_OTHER_MIN, TEXT_OTHER_SHARE = 5, 50, 0.05  # text-layer letters before a script counts: a stray CJK
#   character, or the Greek letters of a math book (under 5% of its letters), don't
#   make the language matter


def osd_readable(d):
    """#91: whether Tesseract's script reading counts as a scanned page with text to read (shared by scripts_seen and
    suggest_language so the two cannot drift)."""
    return bool(
        (d.get('orient_conf') or 0) >= OSD_TEXT_CONF
        or (OSD_SCRIPTS.get(d.get('script')) and (d.get('orient_conf') or 0) >= OSD_CJK_CONF)
    )


def _midpoint_order(xs):
    """Order remaining pages spread across the list (binary-subdivision midpoint order), never clustered at the front."""
    if not xs:
        return []
    out, q = [], collections.deque([(0, len(xs) - 1)])
    while q:
        lo, hi = q.popleft()
        if lo > hi:
            continue
        mid = (lo + hi) // 2
        out.append(xs[mid])
        if lo <= mid - 1:
            q.append((lo, mid - 1))
        if mid + 1 <= hi:
            q.append((mid + 1, hi))
    return out


def scan_sample_order(scan_pages):
    """#91: (target, max_tries, ordered_pages) for OSD sampling on scanned pages.
    target = min(12, 5 + len(scan_pages) // 25) readable pages; skips up to 3 front and 3 back scanned pages when pages
    remain to spare; spreads the first pass evenly across the interior, then visits remaining interior pages in midpoint
    order and skipped edge pages last; caps total OSD attempts at min(len(scan_pages), target * 2)."""
    n = len(scan_pages)
    if not n:
        return 0, 0, []
    target = min(12, 5 + n // 25)
    trim = min(3, (n - target) // 2) if n > target else 0
    interior = list(scan_pages[trim : n - trim] if trim else scan_pages)
    edges = list(scan_pages[:trim]) + (list(scan_pages[n - trim :]) if trim else [])
    if len(interior) <= target:
        first = list(interior)
    elif target == 1:
        first = [interior[len(interior) // 2]]
    else:
        first = [interior[round(i * (len(interior) - 1) / (target - 1))] for i in range(target)]
    seen = set(first)
    rest = [p for p in interior if p not in seen]
    return target, min(n, target * 2), first + _midpoint_order(rest) + edges


def scripts_seen(doc, text_pages, scan_pages, tmp, detail=None, others=None):
    """3.7: the scripts in the text layer (every 40th text page or so) and Tesseract's script detection on scanned pages
    (#91: 5–12 readable pages, skipping covers/back matter when pages remain to spare, capped at 2x target tries):
    (text-layer script counts, Vietnamese letters, OSD's script names, OSD's scripts as kana / hangul / han).
    The one reader of a book's scripts: intake's own OCR language choice and the --languages pass use it."""
    sc = collections.Counter()
    viet = 0
    step = max(1, len(text_pages) // 40)
    for i in text_pages[::step]:
        t_ = doc[i - 1].get_textpage().get_text_range()
        sc += scripts(t_)
        viet += sum(1 for ch in t_ if ch in VIET_LETTERS)
        if others is not None:
            others += other_letters(t_)
    osd = collections.Counter()
    target, max_tries, order = scan_sample_order(scan_pages)
    readable, tried = 0, 0

    def osd_img(i):
        img = os.path.join(tmp, f'osd{i}.png')
        render(doc, i - 1, OCR_DPI, img)
        return img

    with contextlib.closing(
        read_each(order[:max_tries], osd_img, lambda i, img, **kw: osd_detail(img, **kw), tesseract_jobs())
    ) as each:
        for i, d in each:
            s = d['script']
            tried += 1
            if detail is not None:
                detail.append({'page': i, **d})  # --languages: each sampled page's reading
            if osd_readable(d):  # review 02 M1: low-conf noise never feeds main()'s found_/cjk_seen
                readable += 1
                if s:
                    osd[s] += 1
            if readable >= target:
                break
    found_ = collections.Counter()
    for s, n in osd.items():
        found_[OSD_SCRIPTS.get(s, s)] += n  # "Korean" and "Hangul" alike
    return sc, viet, osd, found_


def suggest_language(sc, viet, pages, others=None):
    """Whether the OCR language matters for the pages to be OCR'd, and the suggestion (#45 D4, part 1 of #37; Patrick,
    2026-11-07): ask when kana, Hangul, Vietnamese letters, Chinese characters, another script, more than one script, or
    text whose script couldn't be told is seen; don't ask for the Latin script only, or when no text was found on the
    sampled scanned pages (a cover, a picture): those are OCR'd as English, as before. Japanese and Chinese are never
    guessed. pages: osd_detail() per sampled scanned page. "Latin only" and "no text found" are kept apart in `found`."""
    seen = [d for d in pages if osd_readable(d)]

    def kind(d):  # 18-N2 (Patrick, 2026-11-07): a "Japanese" reading under OSD_TEXT_CONF
        k = OSD_SCRIPTS.get(
            d['script'], d['script']
        )  #   counts as Chinese characters: asked, nothing preselected (never
        return (
            'han' if k == 'kana' and (d.get('orient_conf') or 0) < OSD_TEXT_CONF else k
        )  #   guess Japanese vs Chinese)

    scan = collections.Counter(kind(d) for d in seen if d.get('script'))
    stray = []  # review 06 M2: one-page readings against a clear majority
    if scan:  #   (only the question: main()'s found_ and its CJK CHECK keep
        top, n_top = scan.most_common(1)[0]  #   every reading, since a missed CJK page costs more there)
        if n_top >= STRAY_MAJORITY_MIN:
            for k, n in list(scan.items()):
                if n != 1 or k == top:
                    continue
                if (top == 'Latin' and k not in ('Latin', 'kana', 'hangul', 'han')) or (
                    top == 'han' and k in ('kana', 'hangul')
                ):
                    stray += [{'page': d['page'], 'script': k} for d in seen if d.get('script') and kind(d) == k]
                    del scan[k]
    unknown = [d['page'] for d in seen if not d.get('script')]
    kana = sc['kana'] >= TEXT_CJK_MIN or scan['kana'] > 0
    hangul = sc['hangul'] >= TEXT_CJK_MIN or scan['hangul'] > 0
    han = sc['han'] >= TEXT_CJK_MIN or scan['han'] > 0
    others = others or collections.Counter()
    n_other, letters = (
        sum(others.values()),
        sum(sc[k] for k in ('latin', 'kana', 'hangul', 'han')) + sum(others.values()),
    )
    other = (n_other >= TEXT_OTHER_MIN and n_other >= TEXT_OTHER_SHARE * max(letters, 1)) or any(
        k not in ('Latin', 'kana', 'hangul', 'han') for k in scan
    )
    latin = sc['latin'] > 0 or scan['Latin'] > 0
    raw = collections.Counter(kind(d) for d in seen if d.get('script'))
    ev = {
        'sampled_scans': len(pages),
        'scan_pages': pages,
        'scan_scripts': dict(raw),
        'stray_readings': stray,
        'scans_with_no_text': len(pages) - len(seen),
        'text_layer': {k: sc[k] for k in ('kana', 'hangul', 'han', 'latin') if sc.get(k)},
        'text_other_scripts': dict(others),
        'vietnamese_letters': viet,
    }
    if kana and hangul:
        s, found = None, 'mixed'
    elif kana:
        s, found = 'jpn+eng', 'cjk'
    elif hangul:
        s, found = 'kor+eng', 'cjk'
    elif han:
        s, found = None, 'cjk'
    elif viet >= VIET_MIN:
        s, found = 'vie+eng', 'vietnamese'
    elif other:
        s, found = 'eng' if latin and sc['latin'] >= TEXT_OTHER_MIN else None, 'other'  # asked; English preselected
    elif unknown:
        s, found = (
            'eng' if latin and sc['latin'] >= TEXT_OTHER_MIN else None,
            'unknown',
        )  #   when the text layer is Latin
    elif latin:
        s, found = 'eng', 'latin'
    else:
        s, found = 'eng', 'none'
    return {
        'suggestion': s,
        'ask': found not in ('latin', 'none'),
        'found': found,
        'han_only': han and not kana and not hangul,
        'evidence': ev,
    }


def languages_only(SRC, OUTD):
    """--languages (#45 D4): page triage and scripts_seen() only, no text-layer test, no CJK check, no OCR, no change to
    intake.json (its reuse check is untouched): <out_dir>/languages.json = {needs_ocr, pages_to_ocr, ask (the language
    matters: suggest_language), found, suggestion, han_only, evidence}. needs_ocr is false for a tagged PDF, with OCR=off, or with no image-only page (FORCE_OCR=1: every page)."""
    out = {
        'schema': 'intake-languages/2',
        'written': now(),
        'file': os.path.basename(SRC),
        'sha256': sha256(SRC),
        'needs_ocr': False,
        'pages_to_ocr': 0,
        'ask': False,
        'found': None,
        'suggestion': None,
        'han_only': False,
        'evidence': {},
    }

    def done(why=None):
        if why:
            out['why'] = why
        json.dump(out, open(os.path.join(OUTD, 'languages.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        print(
            f'intake --languages: {"pages to OCR: " + str(out["pages_to_ocr"]) if out["needs_ocr"] else "no page needs OCR"}'
            + (f', found: {out["found"]}' if out['found'] else '')
            + (', the language is asked' if out['ask'] else '')
            + (f', suggested {out["suggestion"]}' if out['suggestion'] else '')
        )
        return 0

    try:
        pdf = pikepdf.open(SRC)
    except Exception:
        return done('the PDF could not be opened here: the full intake says why')
    if support.unsupported(pdf) or tag_status(pdf)[0] == 'tagged' or os.environ.get('OCR') == 'off':
        pdf.close()
        return done('no OCR: tagged, not supported, or OCR=off')
    inv = [page_inventory(pg) for pg in pdf.pages]
    for i in empty_text_pages(SRC, inv):
        inv[i - 1] = page_inventory(pdf.pages[i - 1], text_drawn=False)
    pdf.close()
    kinds = collections.defaultdict(list)
    for i, x in enumerate(inv, 1):
        kinds[x['kind']].append(i)
    scan_pages = kinds['image-only']
    text_pages = kinds['text'] + kinds['ocr-layer']
    to_ocr = list(range(1, len(inv) + 1)) if os.environ.get('FORCE_OCR') == '1' else scan_pages
    out['pages_to_ocr'] = len(to_ocr)
    out['needs_ocr'] = bool(to_ocr)
    if not to_ocr:
        return done()
    doc = pdfium.PdfDocument(SRC)
    tmp = tempfile.mkdtemp(prefix='intake_', dir=OUTD)
    pages, others = [], collections.Counter()
    try:
        sc, viet, osd, found_ = scripts_seen(doc, text_pages, to_ocr, tmp, pages, others)
    finally:
        doc.close()
        shutil.rmtree(tmp, ignore_errors=True)
    if pages and all(p.get('orient_conf') is None for p in pages):  # review 12 N1: "no text" may mean OSD didn't run
        print(
            f'intake --languages: note: Tesseract gave no orientation reading on any of the {len(pages)} sampled scans '
            '(blank pages, or its osd.traineddata missing): counted as no text to read'
        )
    out.update(suggest_language(sc, viet, pages, others))
    return done()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if len(args) != 2:
        sys.exit(__doc__.split('\n\n')[0])
    SRC, OUTD = os.path.abspath(args[0]), os.path.abspath(args[1])
    PLAN_ONLY = '--plan-only' in sys.argv
    os.makedirs(OUTD, exist_ok=True)
    if '--languages' in sys.argv:
        return languages_only(SRC, OUTD)
    settings = {
        'FORCE_OCR': os.environ.get('FORCE_OCR') == '1',
        'REOCR': os.environ.get('REOCR') == '1',
        'OCR': os.environ.get('OCR', 'auto'),
        'OCR_LANG': os.environ.get('OCR_LANG') or None,
        'plan_only': PLAN_ONLY,
        'KEEP_CJK_PAGES': sorted(
            {int(x) for x in re.findall(r'\d+', os.environ.get('KEEP_CJK_PAGES') or '')}
        ),  # review 06 H1
        'REOCR_PAGES': chosen_pages(os.environ.get('REOCR_PAGES')),  # #227: only these pages are read again
        'thresholds': {
            'cer_ok': CER_OK,
            'cer_bad': CER_BAD,
            'ocr_dpi': OCR_DPI,
            'sample': SAMPLE,
            'extra': EXTRA,
            'min_scored': MIN_SCORED,
            'score_min_chars': SCORE_MIN_CHARS,
            'score_image_cover': SCORE_IMAGE_COVER,
            'cjk_chars': CJK_CHARS,
            'cjk_share': CJK_SHARE,
            'image_only_cover': IMAGE_ONLY_COVER,
            'ocr_layer_cover': OCR_LAYER_COVER,
            'pua_check': PUA_CHECK,
            'front_skip_from': FRONT_SKIP_FROM,
            'front_skip_share': FRONT_SKIP_SHARE,
            'front_skip_min': FRONT_SKIP_MIN,
            'outside_min_chars': OUTSIDE_MIN_CHARS,
            'gap_share': GAP_SHARE,
            'gap_min_breaks': GAP_MIN_BREAKS,
            'narrow_gap': NARROW_GAP,
            'narrow_book_rate': NARROW_BOOK_RATE,
            'scan_min_cover': SCAN_MIN_COVER,
            'tile_dpi': TILE_DPI,
            'tile_px': TILE_PX,
            'tile_max': TILE_MAX,
        },
    }
    J = os.path.join(OUTD, 'intake.json')
    PDF_OUT = os.path.join(OUTD, 'intake.pdf')
    from review import (
        editedocr,
    )  # #224: an edited copy takes over which OCR text requires approval, and what is approved

    src_sha = sha256(SRC)
    run_dir = os.path.dirname(os.path.abspath(OUTD))
    prior_cjk, prior_kept, prior_re = (
        {},
        [],
        {},
    )  # review 06 H1: the stop's counts for pages a person keeps (KEEP_CJK_PAGES), and
    try:  #   the pages offered for reading again (#227); another PDF's record counts for nothing
        pj_ = json.load(open(J))
        ol_ = pj_.get('ocr_layer_test') or {}
        if pj_['original']['sha256'] == src_sha:
            prior_cjk, prior_kept, prior_re = (
                ol_.get('cjk_on_images') or {},
                (ol_.get('cjk_kept') or {}).get('pages') or [],
                pj_.get('reread') or {},
            )
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    # an earlier finished intake for the same file and settings is reused (batch estimate → run, FROM= reruns)
    if os.path.exists(J) and not PLAN_ONLY:
        old = json.load(open(J))
        was = lambda k: old.get('settings', {}).get(k, {'REOCR': False, 'KEEP_CJK_PAGES': [], 'REOCR_PAGES': []}.get(k))
        same = old.get('original', {}).get('sha256') == src_sha and all(
            was(k) == settings[k] for k in ('FORCE_OCR', 'REOCR', 'OCR', 'OCR_LANG', 'KEEP_CJK_PAGES', 'REOCR_PAGES')
        )
        if os.environ.get('INTAKE_REUSE') == '1' and old.get('original', {}).get('sha256') == src_sha:
            other = [
                k for k in ('REOCR', 'REOCR_PAGES', 'KEEP_CJK_PAGES') if os.environ.get(k) and was(k) != settings[k]
            ]
            if other:  # #227: a choice of pages is never applied to an intake made for another one
                print(
                    f'intake: stopped: the saved intake was made with another choice of pages ({", ".join(other)}). It is left as it is. Run this PDF again '
                    'without INTAKE_REUSE=1: its AI decisions are then made anew'
                )
                return 3
            same = True  # FROM= rerun: the saved reply was written for this intake result
        elif same and old.get('status') == 'skipped':  # skipped by an older intake: still a real tag tree today?
            with pikepdf.open(SRC) as p_:
                same = tagged(p_)
        if (
            same
            and old.get('status') == 'skipped'
            or same
            and old.get('status') == 'done'
            and (
                not old.get('result', {}).get('pdf')
                or (os.path.exists(PDF_OUT) and sha256(PDF_OUT) == old['result'].get('sha256'))
            )
        ):
            if (
                old.get('status') == 'done'
            ):  # derived only: the glance and intake.md follow the current code, and lines never looked for are listed
                hidden_lines_of_earlier(old, PDF_OUT, SRC)
                old['glance'] = intake_glance(old)
                json.dump(old, open(J, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
            elif (more := editedocr.take_over(run_dir, old)) is not old:  # one made before it did
                old = more
                old['glance'] = intake_glance(old)
                json.dump(old, open(J, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
            write_md(old, os.path.join(OUTD, 'intake.md'))
            print(f'intake: reusing the earlier intake ({old["status"]}: {old.get("summary")})')
            return 0
    rec = {
        'schema': SCHEMA,
        'written': now(),
        'original': {'file': os.path.basename(SRC), 'sha256': src_sha},
        'settings': settings,
        'tools': {},
        'status': None,
        'summary': None,
        'flags': [],
        'steps': [],
        'checks': {},
        'result': {'pdf': None},
        'review': {'ocr_text_approved': None},
    }  # set by review_ocr.py (rule 2)
    page_labels = {}

    def save():
        cited = (
            {int(p) for f in rec['flags'] for p in f.get('pages') or []}
            | set((rec.get('plan') or {}).get('ocr_pages') or [])
            | {
                int(p)
                for k in ('pages_with_ocr_text', 'image_pages_without_text')
                for p in (rec.get('ocr') or {}).get(k) or []
            }
            | {int(r['page']) for r in (rec.get('text_test') or {}).get('pages') or [] if r.get('page') is not None}
        )
        rec['cited_labels'] = {
            str(p): page_labels[p] for p in sorted(cited) if p in page_labels
        }  # printed labels for intake.md
        for p, lab in ((rec.get('spreads') or {}).get('printed') or {}).items():  # a spread: both printed numbers
            if int(p) in cited and page_labels.get(int(p), str(p)) == str(p):
                rec['cited_labels'][str(p)] = lab
        if rec.get('status') != 'skipped' or 'taken_over' in rec:
            rec['glance'] = intake_glance(rec)  # intake.md's "Overview" numbers
        json.dump(rec, open(J, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        write_md(rec, os.path.join(OUTD, 'intake.md'))

    def flag(what, why, pages=None, check=True):
        rec['flags'].append({'what': what, 'why': why, **({'pages': pages} if pages else {}), 'check': check})

    ocr_check = None  # OCRmyPDF's check of its PDF, at work beside the steps after OCR (#227)

    def ocr_bad(wait=True):
        """Did that check find an error? Its words and exit code go into the OCR step, as when OCRmyPDF makes the check itself."""
        bad = ocr_check.failed(wait) if ocr_check else None
        if bad:
            next(s for s in rec['steps'] if s['step'] == 'ocr').update(exit=bad, log_tail=ocr_check.said()[-1500:])
        return bad

    def stop(status, why, code):
        bad = ocr_bad()  # it comes first: what stopped the book later may only follow from it
        if bad:
            status, why, code = (
                'failed',
                f'OCRmyPDF failed (exit {bad}, its check of the PDF it wrote): see intake.json',
                1,
            )
        rec['status'] = status
        rec['summary'] = why
        save()
        print(f'intake: {status}: {why}')
        return code

    if os.path.exists(PDF_OUT):
        os.remove(PDF_OUT)
    # ---- open
    try:
        pdf = pikepdf.open(SRC)
    except pikepdf.PasswordError:
        return stop('stopped', support.LOCKED, 3)  # the same words as audit.py / apply.py
    except Exception as e:
        return stop('failed', support.cannot_open(e), 1)
    rec['original']['pages'] = len(pdf.pages)
    rec['original']['encrypted'] = pdf.is_encrypted
    if support.protected(pdf) and not support.unsupported(pdf):
        return stop('stopped', support.PROTECTED, 3)  # a PDF 2.0 one gets that reason below
    if support.draft(pdf):
        return stop('stopped', support.DRAFT, 3)  # #227: a draft from the review page
    kraw = (
        os.environ.get('KEEP_CJK_PAGES') or ''
    )  # review 09 L-B: a comma list of pages the last CJK stop named (or kept before)
    if kraw.strip():
        named = set(prior_cjk.get('pages') or []) | set(prior_kept)
        if not re.fullmatch(r'\s*\d+(\s*,\s*\d+)*\s*', kraw):
            return stop(
                'stopped',
                f'KEEP_CJK_PAGES must be a comma list of page numbers, such as 35,41 (given: {kraw[:60]!r})',
                3,
            )
        bad = [p_ for p_ in settings['KEEP_CJK_PAGES'] if not 1 <= p_ <= len(pdf.pages) or p_ not in named]
        if bad:
            return stop(
                'stopped',
                f'KEEP_CJK_PAGES names {"page" if len(bad) == 1 else "pages"} {", ".join(map(str, bad))}, which the last CJK '
                f'stop of this run did not name'
                + (
                    f' (it named {", ".join(map(str, sorted(named)))})'
                    if named
                    else " (no CJK stop is recorded in this run folder: run it in the stopped run's folder, with RUN_DIR for a book of a batch)"
                )
                + ': only pages the check stopped on can be kept',
                3,
            )
    if (os.environ.get('REOCR_PAGES') or '').strip():  # #227: only these pages are read again
        both = sorted(set(settings['REOCR_PAGES'] or []) & set(settings['KEEP_CJK_PAGES']))
        try:
            reread.parse(os.environ['REOCR_PAGES'], len(pdf.pages))
            why = ''
        except ValueError as e:
            why = f'REOCR_PAGES: {e}'
        why = why or (
            'REOCR=1 and REOCR_PAGES are both set: choose one (REOCR=1 reads every scanned page again, REOCR_PAGES only the pages named)'
            if settings['REOCR']
            else 'REOCR_PAGES and FORCE_OCR=1 are both set: choose one'
            if settings['FORCE_OCR']
            else 'REOCR_PAGES requires OCR_LANG: the language of the pages is never guessed (e.g. chi_tra+eng, jpn+eng, kor+eng)'
            if not settings['OCR_LANG']
            else f'PDF {reread.spell(both)} is in both REOCR_PAGES and KEEP_CJK_PAGES: a page is either read again or keeps its existing text'
            if both
            else ''
        )
        if why:
            return stop('stopped', why, 3)
    if '/PageLabels' in pdf.Root:
        try:
            page_labels.update({i: str(pg.label) for i, pg in enumerate(pdf.pages, 1)})
        except Exception:
            pass
    rec['original']['pdf_version'] = support.version(pdf)
    why = support.unsupported(pdf)  # PDF 2.0 / namespaced tags: tagged or not, a person takes it
    if why:
        pdf.close()
        flag('Not supported yet: PDF 2.0', why)
        return stop('stopped', why, 3)
    rec['original']['producer'] = (
        str(pdf.docinfo.get('/Producer', '')).strip() or None if '/Info' in pdf.trailer else None
    )
    ts, tinfo = tag_status(pdf, figures=True)
    rec['tag_tree'] = {'status': ts, **{k: v for k, v in tinfo.items() if k != 'figures'}}
    if ts == 'tagged':
        pdf.close()
        rec['summary'] = 'none (already tagged)'
        rec['status'] = 'skipped'
        rec.update(editedocr.take_over(run_dir, rec, {}))
        save()
        print('intake: already tagged, nothing to do')
        return 0
    if ts == 'placeholder':  # 10.5: a tree with no text structure is no tag tree; it is set aside
        figs = tinfo.get('figures') or []
        rec['tag_tree']['figures'] = figs  # the publisher's alt text, recorded only (passing it on is a later step)
        pub = [f for f in figs if f['kind'] == 'publisher']
        phd = [f for f in figs if f['kind'] == 'placeholder']
        els = ', '.join(f'{k.lstrip("/")} {v}' for k, v in tinfo['elements'].items())
        pft = tinfo.get('page_figure_tree')
        if pft:
            flag(
                'Placeholder tag tree',
                f'tag tree with one figure per page and {tinfo["text_elements"]} text elements ({els}): '
                f'page-sized figures on {pft["figure_pages"]} of {len(pdf.pages)} pages, text elements on {pft["text_pages"]}, so it says '
                'nothing about the text: treated as untagged. The old tree (with its element counts and any publisher alt text) is '
                "recorded in the run's intake record and removed from intake's working copy (the original is unchanged); the book is auto-tagged, "
                'which tags the text of its few text elements again',
                check=False,
            )
        else:
            flag(
                'Placeholder tag tree',
                f'the PDF has a tag tree with no text structure ({els}; MarkInfo '
                f'{ {None: "missing", True: "true", False: "Marked false"}[tinfo["markinfo"]] }): it is treated as untagged. The old '
                "tree is removed from intake's working copy (the original is unchanged) and the book is auto-tagged"
                + (
                    f'. {len(phd)} of its figures had alt text that says nothing (e.g. "{phd[0]["alt"]}"): recorded as placeholder alt'
                    if phd
                    else ''
                ),
                check=False,
            )
        if pub:
            flag(
                'Publisher alt text',
                f'{len(pub)} figures in the old tag tree carry the publisher\'s alt text (e.g. "{pub[0]["alt"][:80]}"). '
                "It is recorded in the run's intake record but not yet carried into the auto-tagged PDF: a person compares it "
                'with the alt text the pipeline writes',
                sorted({f['page'] for f in pub if f['page']})[:20],
            )
    # ---- 1. triage
    t0 = time.time()
    inv = [page_inventory(pg) for pg in pdf.pages]
    empty = empty_text_pages(SRC, inv)  # text operators that draw no character: judged by the images
    for i in empty:
        inv[i - 1] = page_inventory(pdf.pages[i - 1], text_drawn=False)
    pdf.close()
    kinds = collections.defaultdict(list)
    for i, x in enumerate(inv, 1):
        kinds[x['kind']].append(i)
    rec['triage'] = {
        'pages': {k: v for k, v in kinds.items()},
        'counts': {k: len(v) for k, v in kinds.items()},
        'seconds': round(time.time() - t0, 1),
    }
    sp = detect_spreads(SRC)  # 4.1: two printed pages per PDF page (never split)
    if sp:
        rec['spreads'] = sp
    if empty:
        rec['triage']['empty_text_pages'] = empty
        flag(
            'Text objects with no characters',
            f'{len(empty)} pages have text operators that draw no character (e.g. an empty '
            "text object over a scan): they are triaged by their images, so a scanned page is OCR'd",
            empty[:20],
            check=False,
        )
    scan_pages = kinds['image-only']
    text_pages = kinds['text'] + kinds['ocr-layer']
    only_ = set(settings['REOCR_PAGES'] or [])
    own_ = sorted(only_ - set(kinds['ocr-layer']) - set(scan_pages))  # #227
    if own_:
        return stop(
            'stopped',
            f'REOCR_PAGES names PDF {reread.spell(own_)}, which {"is no scanned page" if len(own_) == 1 else "are no scanned pages"}: '
            'only scanned pages can be read again by OCR. A page with its own text keeps it',
            3,
        )
    low = sorted(i for i in scan_pages if (inv[i - 1]['scan_dpi'] or 0) < OCR_DPI)
    if low:
        rec['triage']['low_dpi_pages'] = {str(i): inv[i - 1]['scan_dpi'] for i in low}
    if not text_pages and not scan_pages:
        return stop('stopped', 'no page has text or a page image: nothing to tag', 3)
    # ---- tools
    tv = tool_versions()
    rec['tools'] = tv
    if not tv['tesseract']:
        return stop('failed', INSTALL['tesseract'], 1)
    # ---- language (3.7): scripts in the text layer, and Tesseract's script detection on image-only pages
    doc = pdfium.PdfDocument(SRC)
    tmp = tempfile.mkdtemp(prefix='intake_', dir=OUTD)
    try:
        sc, viet, osd, found_ = scripts_seen(doc, text_pages, scan_pages, tmp)
        lang_why = []
        han_no_kana = False
        if settings['OCR_LANG']:
            ocr_lang = score_lang = settings['OCR_LANG']
            lang_why.append('set by OCR_LANG')
        else:  # 3.7: OCR on the pages to be OCR'd uses eng unless OCR_LANG says
            langs = ['eng']  #   otherwise; these packs only read sample pages for the 1.2 test
            if sc['kana'] or found_['kana']:
                langs.append('jpn')
                lang_why.append('kana found: Japanese (text-layer test only)')
            if sc['hangul'] or found_['hangul']:
                langs.append('kor')
                lang_why.append('hangul found: Korean (text-layer test only)')
            if viet >= VIET_MIN:
                langs.append('vie')
                lang_why.append('Vietnamese letters found (text-layer test only)')
            han_no_kana = (sc['han'] or found_['han']) and 'jpn' not in langs
            if han_no_kana:
                lang_why.append(
                    'Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) with no kana: Chinese or Japanese is not guessed'
                )
            score_lang, ocr_lang = '+'.join(langs), 'eng'

        def installed(lang, what):
            missing = [l for l in lang.split('+') if l not in tv['tesseract_langs']]
            if missing:
                flag(
                    'OCR language',
                    f'Tesseract has no language pack for {", ".join(missing)}: {what} used what is installed '
                    '(brew install tesseract-lang)',
                )
            return '+'.join(l for l in lang.split('+') if l in tv['tesseract_langs']) or 'eng'

        ocr_lang = installed(ocr_lang, 'OCR')
        score_lang = ocr_lang if score_lang == settings['OCR_LANG'] else installed(score_lang, 'the text-layer test')
        rec['language'] = {
            'text_layer_scripts': dict(sc),
            'scan_scripts': dict(osd),
            'ocr_lang': ocr_lang,
            'score_lang': score_lang,
            'why': lang_why,
        }
        cjk_seen = any(sc[k] or found_[k] for k in ('han', 'kana', 'hangul'))

        def lang_flag(pages):  # a CHECK only when OCR text is planned (plan-only) or kept (run)
            if cjk_seen and pages and not any(l in ocr_lang for l in ('jpn', 'chi', 'kor')):
                flag(
                    'OCR language',
                    'Chinese, Japanese or Korean text was found and OCR_LANG names no CJK pack, so OCR used English '
                    'only. Set OCR_LANG (e.g. chi_tra+eng, jpn+eng or kor+eng) and run again, or a person reads the CJK text on the '
                    "OCR'd pages",
                    pages,
                )

        cjk_pack = any(l in score_lang for l in ('jpn', 'chi', 'kor'))
        # ---- every text page: private-use characters (3.6), text outside the visible page area, word breaks (3.4)
        L = layer_scan(doc, text_pages)
        pua, pua_pages, layer_text, visible_text, outside = (
            L['pua'],
            L['pua_pages'],
            L['text'],
            L['visible'],
            L['outside'],
        )
        rec['outside_page_area'] = {
            'chars': sum(outside.values()),
            'pages': sorted(outside),
            'per_page': {str(k): v for k, v in outside.items()},
        }
        if outside:
            flag(
                'Text outside the page area',
                f'{sum(outside.values())} characters on {len(outside)} pages lie outside the visible '
                'page area (CropBox): no one sees them on screen or in print, but a screen reader reads them unless they are '
                "marked as artifacts (e.g. a printer's slug). Not used in the text-layer test; first 20 pages listed",
                sorted(outside)[:20],
            )
        gaps, narrow = L['gaps'], L['narrow']
        rec['word_breaks'] = {
            'space_characters': L['real'],
            'gaps_only': L['gen'],
            'pages_relying_on_gaps': gaps,
            'share_of_text_pages': round(len(gaps) / max(len(text_pages), 1), 3),
            'narrow_gaps': L['narrow_total'],
            'narrow_per_text_page': round(L['narrow_total'] / max(len(text_pages), 1), 2),
            'pages_with_narrow_gaps': {str(k): v for k, v in narrow.items()},
        }
        if len(gaps) / max(len(text_pages), 1) > GAP_SHARE:
            flag(
                'Word breaks rely on gaps',
                f'{len(gaps) / max(len(text_pages), 1):.0%} of text pages ({len(gaps)} of {len(text_pages)}) '
                'mark most word breaks only by a gap between letters, with no space character (checklist 3.4). A note: readers '
                'infer such gaps differently; narrow ones are checked separately',
                check=False,
            )
        rate = L['narrow_total'] / max(len(text_pages), 1)
        if L['narrow_total']:
            worst = [p for p, _ in sorted(narrow.items(), key=lambda kv: (-kv[1], kv[0]))[:20]]
            flag(
                'Narrow word gaps',
                f'{rate:.1f} narrow word breaks per text page on average ({L["narrow_total"]} in all): gaps '
                f'narrower than {NARROW_GAP:.0%} of the type size with no space character (checklist 3.4), where readers such as '
                'Acrobat may run words together (e.g. "concernedwithChinese" on bringing PDF 86). '
                + (
                    f'At or above {NARROW_BOOK_RATE} per page: a CHECK. The 20 pages with the most are listed'
                    if rate >= NARROW_BOOK_RATE
                    else f'Below {NARROW_BOOK_RATE} per page: a note'
                ),
                sorted(worst) if rate >= NARROW_BOOK_RATE else None,
                check=rate >= NARROW_BOOK_RATE,
            )
        n_pua = sum(pua.values())
        rec['private_use'] = {'count': n_pua, 'pages': pua_pages, 'ranges': private_use_ranges(pua)}
        if n_pua > PUA_CHECK:
            top = rec['private_use']['ranges'][0]
            flag(
                'Private-use characters',
                f'{n_pua} characters on {len(pua_pages)} pages of the text layer use private-use codes '
                f'(most: {top["range"]}, {top["what"]}): a screen reader may read nothing or nonsense for them (checklist 3.6). '
                "Every range is in the run's intake record; the first 20 pages are listed",
                pua_pages[:20],
            )
        # ---- 2. text-layer test (1.2)
        tt = {'pages': [], 'verdict': 'not tested', 'median_cer': None}
        if text_pages:

            def unscorable(i):
                """Why page i cannot be scored fairly against OCR, or None."""
                if inv[i - 1]['image_cover'] >= SCORE_IMAGE_COVER:
                    return 'image', f'images cover {inv[i - 1]["image_cover"]:.0%} of the page'
                t = visible_text[i]
                n = len(norm(t))
                if n < SCORE_MIN_CHARS:
                    return 'short', f'only {n} characters in the text layer'
                s = scripts(t)
                cjk = s['han'] + s['kana'] + s['hangul']
                letters = sum(s.values()) or 1
                if not cjk_pack and (cjk >= CJK_CHARS or cjk / letters >= CJK_SHARE):
                    return 'cjk', f'{cjk} CJK characters and the OCR language has no CJK pack'
                m = math_symbols(t)
                if m >= MATH_SYMBOLS_NO_FONT or inv[i - 1]['math_fonts'] and m >= MATH_SYMBOLS:
                    return 'math', f'math on the page ({m} math symbols or Greek letters' + (
                        ', math fonts' if inv[i - 1]['math_fonts'] else ''
                    ) + '): OCR cannot read it'
                return None

            why_not = {i: unscorable(i) for i in text_pages}
            tt['unscorable_in_book'] = dict(collections.Counter(w[0] for w in why_not.values() if w))
            scorable = [i for i in text_pages if not why_not[i]]
            skip = (
                max(FRONT_SKIP_MIN, math.ceil(FRONT_SKIP_SHARE * len(text_pages)))
                if len(text_pages) >= FRONT_SKIP_FROM
                else 0
            )
            body = text_pages[skip:]
            tt['front_matter_skipped'] = text_pages[:skip]
            ns = min(SAMPLE, len(body))  # fewer text pages than SAMPLE: take them all
            spread = sorted({body[int(k * (len(body) - 1) / max(ns - 1, 1))] for k in range(ns)})
            used, chosen, rows = set(spread), [i for i in spread if not why_not[i]], []
            for i in spread:  # an unscorable spread page is replaced by the next scorable page
                if not why_not[i]:
                    continue  #   further into the book (never an earlier one)
                rep_ = next((q for q in scorable if q > i and q not in used), None)
                rows.append({'page': i, 'verdict': 'not scored', 'reason': why_not[i][1], 'replaced_by': rep_})
                if rep_ is not None:
                    used.add(rep_)
                    chosen.append(rep_)
            sus = []
            for i in text_pages:
                if len(sus) >= EXTRA:
                    break
                if i in used:
                    continue
                t = layer_text[i]
                s = scripts(t)
                words = t.split()
                if s['private_use'] > 5 or sum(1 for w in words if len(w) >= 25 and w.isalpha()) >= 3:
                    sus.append(i)
            for i in sus:
                if why_not[i]:
                    rows.append({'page': i, 'verdict': 'not scored', 'reason': why_not[i][1], 'suspicious': True})
            t1 = time.time()

            def tt_img(i):
                img = os.path.join(tmp, f'p{i}.png')
                render(doc, i - 1, OCR_DPI, img)
                return img

            for i, ocr in read_each(
                sorted(chosen + [i for i in sus if not why_not[i]]),
                tt_img,
                lambda i, img, **kw: tesseract_text(img, score_lang, **kw),
                tesseract_jobs(),
            ):
                layer = visible_text[i]
                s = scripts(layer)
                a, b = norm(ocr), norm(layer)
                ci, ca = cer(a, b), bag_diff(a, b)
                c = min(ci, ca)
                ma, mb = marked_letters(a), marked_letters(b)
                if (
                    c > CER_OK and mb >= MARKS_MIN and mb >= MARKS_MISSED * ma
                ):  # the layer has the marks, OCR did not read them
                    a2, b2 = strip_marks(a), strip_marks(b)
                    c2 = min(cer(a2, b2), bag_diff(a2, b2))
                    if c2 <= CER_OK:  # the letters agree: OCR's fault, not the layer's; never passed, a person looks
                        rows.append(
                            {
                                'page': i,
                                'verdict': 'not scored',
                                'reason': f'OCR did not read the diacritics ({mb} marked '
                                f'letters in the text layer, {ma} in OCR; {c:.0%} with them, {c2:.0%} without)',
                                'marks': True,
                                'cer_with_marks': round(c, 3),
                                'cer_without_marks': round(c2, 3),
                            }
                        )
                        continue
                v = 'usable' if c <= CER_OK else ('unusable' if c > CER_BAD else 'doubtful')
                if v == 'usable' and ci > CER_OK:
                    v = 'usable (reading order differs)'
                wo, wl = len(ocr.split()), len(layer.split())
                rows.append(
                    {
                        'page': i,
                        'chars': len(b),
                        'ocr_chars': len(a),
                        'suspicious': i in sus,
                        'cer': round(c, 3),
                        'cer_in_order': round(ci, 3),
                        'cer_any_order': round(ca, 3),
                        'verdict': v,
                        'words_ratio': round(wl / max(wo, 1), 2),
                        'private_use': s['private_use'],
                    }
                )
            tt['pages'] = sorted(rows, key=lambda r: r['page'])
            scored = [r for r in tt['pages'] if 'cer' in r]
            tt['scored'] = len(scored)
            tt['not_scored'] = len(tt['pages']) - len(scored)
            mk = [r['page'] for r in tt['pages'] if r.get('marks')]
            if mk:  # on a scan's OCR layer the marks may be missing from the layer: a CHECK;
                tt['diacritics_not_read_pages'] = mk  #   on born-digital text it is the OCR that missed them: a note
                mk_ocr = [p for p in mk if inv[p - 1]['kind'] == 'ocr-layer']
                mk_txt = [p for p in mk if p not in mk_ocr]
                if mk_ocr:
                    flag(
                        'Text layer: diacritics',
                        'on these sample pages (an existing OCR layer) OCR read the letters but not '
                        'their diacritics (tone marks, accents), so the page was not scored: a person compares the marks in '
                        'the text layer with the page image',
                        mk_ocr,
                    )
                if mk_txt:
                    flag(
                        'Text layer: diacritics',
                        'on these sample pages OCR read the letters but not the diacritics (tone '
                        'marks, accents) that the born-digital text layer has, so the page was not scored (the OCR missed '
                        'them, not the text layer)',
                        mk_txt,
                        check=False,
                    )
            mp = [
                r['page']
                for r in tt['pages']
                if r.get('verdict') == 'not scored' and str(r.get('reason', '')).startswith('math')
            ]
            if mp:
                tt['math_pages_not_scored'] = mp
            if scored:
                med = statistics.median(r['cer'] for r in scored)
                tt['median_cer'] = round(med, 3)
            if len(scored) < MIN_SCORED:
                tt['verdict'] = (
                    'not enough pages scored'  # the flag waits for the scanned pages' own test (text_scope, below)
                )
            else:
                tt['verdict'] = 'usable' if med <= CER_OK else ('unusable' if med > CER_BAD else 'doubtful')
            if scored:
                bad = [r['page'] for r in scored if r['verdict'] == 'unusable']
                if bad and tt['verdict'] != 'unusable':
                    flag('Text layer', 'these sample pages have an unusable text layer although most do not', bad)
                tt['doubtful_pages'] = [r['page'] for r in scored if r['verdict'] == 'doubtful']
                runs = [r['page'] for r in scored if r.get('words_ratio', 1) < SPACING_LOW]
                if runs:
                    tt['words_run_together_pages'] = runs
                    flag(
                        'Words run together',
                        'the text layer has fewer word breaks than the printed page (checklist 3.4): '
                        'a screen reader may read several words as one',
                        runs,
                    )
            tt['seconds'] = round(time.time() - t1, 1)
        rec['text_test'] = tt
        # ---- 2b. an existing OCR layer on scanned pages (1.2, 3.1, 3.7): read again by a different model, CHECK only
        ocrl = [
            i
            for i in text_pages
            if inv[i - 1]['kind'] == 'ocr-layer'
            or inv[i - 1]['invisible_ops']
            and inv[i - 1]['image_cover'] >= OCR_LAYER_COVER
        ]
        if ocrl:
            ol = {'layer_pages': ocrl, 'pages': [], 'verdict': 'not tested', 'median_cer': None, 'sample': OCRL_SAMPLE}
            skip = max(FRONT_SKIP_MIN, math.ceil(FRONT_SKIP_SHARE * len(ocrl))) if len(ocrl) >= FRONT_SKIP_FROM else 0
            body = ocrl[skip:] or ocrl
            ns = min(OCRL_SAMPLE, len(body))
            pick = sorted({body[int(k * (len(body) - 1) / max(ns - 1, 1))] for k in range(ns)})
            from lib import plumb_fix  # noqa: F401
            import pdfplumber

            t1 = time.time()
            mv_ocr = mv_layer = 0
            mark_pages = []
            word_pages = []
            rows, how = (
                {},
                {},
            )  # page -> its row; page -> (its layer's text, read with, script, Tesseract model, how it is compared)

            def ol_img(i):
                img = os.path.join(tmp, f'ol{i}.png')
                render(doc, i - 1, OCR_DPI, img)
                return img

            def ol_pages(pl):
                """The sample pages to read again; a page that can't be scored gets its row here."""
                for i in pick:
                    page = doc[i - 1]
                    layer = page.get_textpage().get_text_bounded(*page.get_cropbox())
                    alt = ''.join(c['text'] for c in pl.pages[i - 1].chars)
                    src_ = 'pdfium'
                    if (
                        len(INVISIBLE.sub('', alt)) > 2 * len(INVISIBLE.sub('', layer)) + 20
                    ):  # e.g. Acrobat's hidden vertical OCR
                        layer, src_ = alt, 'pdfplumber'
                    s = scripts(layer)
                    script = (
                        max(('kana', 'hangul', 'han'), key=lambda k: s[k])
                        if s['kana'] + s['hangul'] + s['han'] >= CJK_CHARS
                        else 'latin'
                    )
                    if s['kana'] >= CJK_CHARS:
                        script = 'kana'
                    model = '+'.join(
                        m
                        if m in tv['tesseract_langs'] or m.split('/')[-1] not in tv['tesseract_langs']
                        else m.split('/')[-1]
                        for m in SCRIPT_MODELS[script].split('+')
                    )  # Debian/Ubuntu packages list script/Latin as "Latin"
                    if any(m not in tv['tesseract_langs'] for m in model.split('+')):
                        rows[i] = {
                            'page': i,
                            'verdict': 'not scored',
                            'reason': f'Tesseract model {model} is not installed',
                        }
                        continue
                    f = norm if script == 'latin' else norm_cjk
                    if len(f(layer)) < SCORE_MIN_CHARS:
                        rows[i] = {
                            'page': i,
                            'verdict': 'not scored',
                            'reason': f'only {len(f(layer))} characters in the OCR layer',
                        }
                        continue
                    how[i] = layer, src_, script, model, f
                    yield i

            with pdfplumber.open(SRC) as pl:
                for i, (words, ocr) in read_each(
                    ol_pages(pl), ol_img, lambda i, img, **kw: tesseract_words(img, how[i][3], **kw), tesseract_jobs()
                ):
                    layer, src_, script, model, f = how[i]
                    m = max(math_symbols(ocr), math_symbols(layer))
                    if script == 'latin' and m >= MATH_SYMBOLS:  # (CJK text uses ～ and stray Greek: not math)
                        rows[i] = {
                            'page': i,
                            'verdict': 'not scored',
                            'reason': f'math on the page ({m} math symbols or Greek letters)',
                        }
                        continue
                    a, b = f(ocr), f(layer)
                    c = min(cer(a, b), bag_diff(a, b))
                    a2, b2 = strip_marks(a), strip_marks(b)
                    c2 = min(cer(a2, b2), bag_diff(a2, b2))  # the letters alone
                    mo, ml_ = (
                        (marked_vowels(ocr), marked_vowels(layer))
                        if script == 'latin' and c2 <= CER_BAD
                        else (None, None)
                    )
                    lacks = mo is not None and mo >= MARKED_VOWELS and ml_ < MARKS_LAYER_SHARE * mo
                    c_marks = c
                    if lacks:
                        c = c2  # the marks are what differ: the page is judged on its letters, the marks CHECKed
                    toks = set(re.sub(r'\W', '', x.lower()) for x in layer.split())
                    conf = [
                        re.sub(r'\W', '', t.lower()) for t, cf in words if cf >= 90 and len(re.sub(r'\W', '', t)) >= 3
                    ]
                    row = {
                        'page': i,
                        'script': script,
                        'model': model,
                        'layer_read_with': src_,
                        'chars': len(b),
                        'cer': round(c, 3),
                        'verdict': 'usable' if c <= CER_OK else ('unusable' if c > CER_BAD else 'doubtful'),
                        'confident_words_missing': round(sum(1 for t in conf if t not in toks) / len(conf), 3)
                        if conf and script == 'latin'
                        else None,
                    }
                    if mo is not None:  # marks count only where the letters agree (junk pages have stray marks)
                        row['marked_vowels_ocr'], row['marked_vowels_layer'] = mo, ml_
                        mv_ocr += mo
                        mv_layer += ml_
                        if lacks:
                            mark_pages.append(i)
                            row['cer_with_marks'] = round(c_marks, 3)
                        row['marks_in_words'] = word_vowels(
                            ocr
                        )  # kept for every page: a record without it is from before this check (lib/intakerows.py)
                        if lacks and row['marks_in_words'] >= MARKED_IN_WORDS:
                            word_pages.append(i)
                    rows[i] = row
            ol['pages'] = [rows[i] for i in pick]
            scored = [r for r in ol['pages'] if 'cer' in r]
            ol['scored'] = len(scored)
            ol['seconds'] = round(time.time() - t1, 1)
            if any(r.get('layer_read_with') == 'pdfplumber' for r in scored):
                ol['note'] = 'PDFium reads little of this OCR layer; read with pdfplumber'
            if scored:
                med = statistics.median(r['cer'] for r in scored)
                ol['median_cer'] = round(med, 3)
                ol['verdict'] = 'usable' if med <= CER_OK else ('unusable' if med > CER_BAD else 'doubtful')
                worst = [r['page'] for r in sorted(scored, key=lambda r: -r['cer']) if r['cer'] > CER_OK]
                if ol['verdict'] != 'usable':
                    flag(
                        'OCR layer',
                        f'the existing OCR layer on the scanned pages and a fresh reading by a different OCR model disagree '
                        f'({differ_words(med)} on a typical page, {len(scored)} sample pages; worst first): a person compares these pages '
                        "with the page image. The layer is kept as it is (it may be the library's record)",
                        worst[:20],
                    )
                elif worst:
                    flag(
                        'OCR layer',
                        f'on these sample pages the existing OCR layer and a fresh OCR reading partly disagree (over '
                        f'{CER_OK:.0%}); on a typical page they agree',
                        worst[:20],
                    )
                n_lat = sum(1 for r in scored if 'marked_vowels_ocr' in r)
                if n_lat and mv_ocr / n_lat >= MARKED_VOWELS and mv_layer < MARKS_LAYER_SHARE * mv_ocr:
                    ol['diacritics'] = {
                        'marked_vowels_ocr': mv_ocr,
                        'marked_vowels_layer': mv_layer,
                        'pages': mark_pages,
                    }
                    flag(
                        'OCR layer: diacritics',
                        f'the page images show diacritics the existing OCR layer lacks ({mv_ocr} marked vowels '
                        f'read on {n_lat} sample pages, {mv_layer} in the layer: e.g. ŏ/ŭ lost as o/u). The OCR model reads the marks '
                        "only roughly, so a person compares the pages; the layer is not changed. A re-OCR in the book's language is "
                        'suggested (REOCR=1 with OCR_LANG; in the app, choose the language under "Language of the Scanned Pages")',
                        mark_pages[:20] or None,
                    )
                elif (
                    word_pages
                ):  # #227: single pages in a book whose other pages have few marks: named only (no new OCR is
                    ol['marks_on_pages'] = {
                        'pages': word_pages,
                        'compared': n_lat,
                    }  #   suggested, and the layer isn't flagged)
                    flag(
                        'OCR layer: marks on sample pages',
                        f'a fresh OCR reading found marks (such as ā or ō) on {len(word_pages)} of the {n_lat} sample pages '
                        'compared that the existing OCR layer lacks. Only sample pages were compared',
                        word_pages[:20],
                        check=False,
                    )
            else:
                ol['verdict'] = 'not enough pages scored'
                why_ = sorted({str(r.get('reason')) for r in ol['pages'] if r.get('reason')})
                flag(
                    'OCR layer not checked',
                    'the existing OCR layer on the scanned pages could not be compared with a fresh OCR '
                    'reading on any sample page ('
                    + ('; '.join(why_)[:300] or 'no sample page')
                    + '): a person compares a few pages with '
                    'the page image',
                    [r['page'] for r in ol['pages']][:20],
                )
            # #121: a Latin layer over CJK print reads as Latin noise on both sides, so the sample page images are also
            #   probed for CJK, as before OCR (up to LAYER_CJK_SAMPLE pages, stopping at the first that holds CJK)
            have = [l for l in CJK_PROBE_LANGS.split('+') if l in tv['tesseract_langs']]
            keep_ = set(
                settings['KEEP_CJK_PAGES']
            )  # review 06 H1: pages a person kept: never probed (the samples are drawn as
            latin_ = not any(
                r.get('script') in ('kana', 'hangul', 'han') for r in ol['pages']
            )  #   before, then these skipped)
            if latin_ and not have and not settings['REOCR']:  # #227: nothing was looked at, which is never a pass
                flag(
                    'OCR layer: CJK not checked',
                    f'none of the Tesseract packs {CJK_PROBE_LANGS} is installed: Chinese, Japanese or Korean '
                    'text that the existing OCR text lacks cannot be detected (brew install tesseract-lang)',
                )
            elif (
                latin_ and not settings['REOCR'] and len(have) < len(CJK_PROBE_LANGS.split('+'))
            ):  # some packs: the others' text can be missed
                flag(
                    'OCR layer: CJK not checked',
                    f'the Tesseract packs {"+".join(l for l in CJK_PROBE_LANGS.split("+") if l not in have)} are not installed: '
                    'text in those languages that the existing OCR text lacks may not be detected (brew install tesseract-lang)',
                )
            if have and latin_:

                def olc_img(i):
                    img = os.path.join(tmp, f'olc{i}.png')
                    render(doc, i - 1, OCR_DPI, img)
                    return img

                is_text = {}  # page -> its scan is a page of text (scan_page_is_text), worked out once

                def pics():
                    pages = kinds['ocr-layer']
                    is_text.update(
                        (i, (got or scan_page_is_text(doc, i))[0])
                        for i, got in zip(pages, pagework.each(_measuring, (SRC, 'ink'), pages))
                    )
                    return [i for i in pages if not is_text[i]]

                unread = {}  # page -> marks outside the layer's boxes (lib/cjkpages.py), worked out once

                def marks_of(i):
                    if i not in unread:
                        unread[i] = cjkpages.unread_marks(doc[i - 1])
                    return unread[i]

                def marks_of_text():
                    pages = [i for i in kinds['ocr-layer'] if is_text[i]]
                    todo = [i for i in pages if i not in unread]
                    unread.update(zip(todo, pagework.each(_measuring, (SRC, 'marks'), todo)))
                    return {i: unread[i] for i in pages}

                hit, by_, ol['cjk_probe'] = layer_cjk_hits(
                    pick,
                    pics if not settings['REOCR'] else None,
                    keep_ | only_,
                    None,  # REOCR_PAGES: the rest keeps its text, so it gets the full check
                    lambda pages: probe_each(pages, olc_img, '+'.join(have), tesseract_jobs()),
                    glossary=lambda: cjkpages.glossary_pages(visible_text, kinds['ocr-layer'], marks_of),
                    marks=lambda: cjkpages.marks_pages(marks_of_text(), len(inv)),
                    layer=kinds['ocr-layer'],
                )
                ol['cjk_probe']['langs'] = '+'.join(have)
                poss = ol['cjk_probe'].pop('possible', None)
                if hit:
                    ol['cjk_on_images'] = {
                        'pages': sorted(hit),
                        'cjk_characters': {str(k): v[0] for k, v in sorted(hit.items())},
                        'cjk_distinct': {str(k): v[1] for k, v in sorted(hit.items())},
                        'found_by': {str(k): by_[k] for k in sorted(hit)},
                        **({'cjk_script': ol['cjk_probe'].pop('scripts')} if ol['cjk_probe'].get('scripts') else {}),
                        **(
                            {'script_counts': ol['cjk_probe'].pop('script_counts')}
                            if ol['cjk_probe'].get('script_counts')
                            else {}
                        ),
                        **(
                            {
                                'weak_pages': ol['cjk_probe']['weak_pages'],
                                'signal': 'weak' if len(ol['cjk_probe']['weak_pages']) == len(hit) else 'strong',
                            }
                            if ol['cjk_probe'].get('weak_pages')
                            else {'signal': 'strong'}
                        ),
                        **(
                            {'weak_together': len(ol['cjk_probe']['possible_together'])}
                            if ol['cjk_probe'].get('possible_together')
                            else {}
                        ),
                    }
                    if not settings['REOCR']:  # the page images, for the run page's question (webapp/lang.py)
                        for k in sorted(hit)[:CJK_STOP_IMAGES]:
                            try:
                                render(doc, k - 1, 60, os.path.join(OUTD, f'cjk_page_{k}.png'))
                            except Exception:
                                pass
                    flag(
                        'OCR layer: CJK missing',
                        'The page images show Chinese, Japanese or Korean text that the existing OCR text lacks, so these pages would reach the AI as '
                        'pictures of text. The text was read again (REOCR=1)'
                        if settings['REOCR']
                        else cjk_stop_words(hit, ol['cjk_probe'], not reread.whole_only(ol))[0],
                        sorted(hit),
                    )
                elif (
                    poss and not settings['REOCR']
                ):  # #154 Tier 2: borderline probe (charts, maps, rotated CJK tables): CHECK only, never stops
                    ol['cjk_possible'] = poss
                    flag(
                        'OCR layer: possible CJK',
                        'The CJK check read a weak CJK signal on these pages (often charts, maps, dense diacritics '
                        'or handwriting, occasionally rotated or sparse CJK text). The run continued; check whether these pages hold Chinese, '
                        'Japanese or Korean text missing from the OCR layer',
                        poss['pages'],
                    )
            if keep_:  # review 06 H1: a person kept the existing OCR text on these pages (the
                ck = {}  #   app writes its name, date and the stop's counts in cjk_keep.json)
                try:
                    ck = json.load(open(os.path.join(OUTD, 'cjk_keep.json'), encoding='utf-8'))
                except (OSError, ValueError):
                    pass
                if not isinstance(ck, dict) or sorted(ck.get('pages') or []) != sorted(keep_):
                    ck = {}  # set otherwise (terminal, batch)
                cnt = {}
                for p_ in sorted(keep_):
                    c_ = (ck.get('counts') or {}).get(str(p_)) or (
                        {
                            'cjk_characters': prior_cjk['cjk_characters'][str(p_)],
                            'cjk_distinct': (prior_cjk.get('cjk_distinct') or {}).get(str(p_)),
                        }
                        if str(p_) in (prior_cjk.get('cjk_characters') or {})
                        else None
                    )
                    if c_:
                        cnt[str(p_)] = c_
                ol['cjk_kept'] = {'pages': sorted(keep_), 'by': ck.get('by'), 'at': ck.get('at'), 'counts': cnt}
                if ck.get('by') or ck.get('at'):
                    rec['reocr_choice'] = {
                        'answer': 'keep',
                        'pages': sorted(keep_),
                        'by': ck.get('by') or '',
                        'when': ck.get('at'),
                    }  # review 08 C5
                flag(
                    'OCR layer: CJK kept',
                    'a person kept the existing OCR text on these pages although the CJK check read Chinese, '
                    'Japanese or Korean text on their images (KEEP_CJK_PAGES'
                    + (f', {ck["by"]}' if ck.get('by') else '')
                    + '): '
                    'they go to the AI as pictures, and any CJK text on them is not in the text layer',
                    sorted(keep_),
                    check=False,
                )
            if ol.get('diacritics') or ol.get('cjk_on_images'):
                rec['reocr_suggested'] = {
                    'why': (['diacritics'] if ol.get('diacritics') else [])
                    + (['cjk'] if ol.get('cjk_on_images') else []),
                    'pages': (ol.get('diacritics') or {}).get('pages') or (ol.get('cjk_on_images') or {}).get('pages'),
                }
            if (
                not settings['REOCR'] and 'eng' in tv['tesseract_langs']
            ):  # #227: pages read as if upright; reported, never changed
                side = sideways.find(
                    {i: doc[i - 1].get_textpage().get_text_bounded(*doc[i - 1].get_cropbox()) for i in ocrl},
                    [i for i in ocrl if i not in only_]
                    + (
                        scan_pages if settings['OCR'] == 'off' else []
                    ),  # else OCR reads them, and they are looked at afterwards
                    lambda p_: four_ways(doc, p_, tmp, tesseract_jobs()),
                    lambda p_: sideways.ink_of(doc[p_ - 1]),
                )
                ol['sideways_checked'] = (
                    True  # nothing found is not the same as nobody looked (audit.py's tables need to know)
                )
                if side:
                    ol['sideways'] = side
                for w_, y_, pp_ in sideways.say(side):
                    flag(w_, y_, pp_)
            rec['ocr_layer_test'] = ol
        if text_pages:  # #227: what the two tests covered, and what a person is told about it
            tt['scope'] = text_scope(text_pages, ocrl, rec.get('ocr_layer_test'))
            note = text_layer_note(tt, rec.get('ocr_layer_test'))
            if note:
                flag('Text layer', note[0], check=note[1])
        # ---- the plan
        force = tt['verdict'] == 'unusable'
        plan = {'ocr_mode': None, 'ocr_pages': [], 'autotag': True}
        # born-digital text or math: OCR may simply not read it, so FORCE_OCR (which would replace the text) is not suggested
        written = (
            BORN_DIGITAL.search(rec['original'].get('producer') or '')
            or tt.get('math_pages_not_scored')
            or sum(1 for i in text_pages if inv[i - 1]['math_fonts']) >= max(3, 0.1 * len(text_pages))
        )
        why_ocr = (
            (
                f'the producer ({rec["original"]["producer"][:40]}) writes text rather than scanning it'
                if BORN_DIGITAL.search(rec['original'].get('producer') or '')
                else 'the book has math'
            )
            if written
            else None
        )
        if settings['REOCR'] and settings['FORCE_OCR']:
            rec['plan'] = plan
            return stop(
                'stopped',
                'REOCR=1 and FORCE_OCR=1 are both set: choose one (REOCR keeps the page images, FORCE_OCR redraws them)',
                3,
            )
        if force and not settings['FORCE_OCR']:
            rec['plan'] = plan
            if written:
                flag(
                    'Text layer unusable',
                    f'OCR and the text layer disagree ({differ_words(tt["median_cer"])} on a typical page), but '
                    f'{why_ocr}: OCR may simply not read this text (math, tone marks, tables). A person compares a few sample '
                    'pages with the page image and decides; replacing the text with OCR is not suggested',
                )
                return stop(
                    'stopped',
                    f'text layer unusable by OCR ({differ_words(tt["median_cer"])}), but {why_ocr}: a person compares pages and decides',
                    3,
                )
            flag(
                'Text layer unusable',
                f'OCR and the text layer disagree ({differ_words(tt["median_cer"])} on a typical page). '
                'Run again with FORCE_OCR=1 to replace the text with OCR text over page images, or send the book to a person',
            )
            return stop(
                'stopped',
                f'text layer unusable ({differ_words(tt["median_cer"])}): flagged; FORCE_OCR=1 would OCR every page',
                3,
            )
        dpages = tt.get('doubtful_pages') or None
        if tt['verdict'] == 'doubtful':
            flag(
                'Text layer',
                f'OCR and the text layer partly disagree ({differ_words(tt["median_cer"])} on a typical page): '
                'a person should compare a few pages'
                + (', starting with the doubtful ones listed' if dpages else '')
                + (
                    f' ({why_ocr}: OCR may not read this text well)'
                    if written
                    else '; FORCE_OCR=1 would replace the text with OCR text'
                ),
                dpages,
            )
        elif dpages and tt['verdict'] != 'unusable':
            flag(
                'Text layer',
                f'OCR and the text layer partly disagree ({CER_OK:.0%}–{CER_BAD:.0%}) on these sample pages'
                + ('; on a typical page they agree' if tt['verdict'] == 'usable' else ''),
                dpages,
            )
        if force:
            plan['ocr_mode'] = 'force'
            plan['ocr_pages'] = list(range(1, len(inv) + 1))
            flag(
                'Force OCR',
                'FORCE_OCR=1: every page is now a page image with OCR text over it; the original text layer '
                'was replaced. OCR text is machine output: a person should check it before it ships',
            )
        elif scan_pages and not settings['REOCR']:
            if settings['OCR'] == 'off':
                flag('OCR off', 'OCR=off: these image-only pages have no text for a screen reader', scan_pages)
            else:
                plan['ocr_mode'] = 'skip'
                plan['ocr_pages'] = scan_pages
        olt = rec.get('ocr_layer_test') or {}
        kept_ = settings['KEEP_CJK_PAGES']
        redo = settings['REOCR'] or bool(only_)
        seen_chars, cjk_seen = {}, {}
        if redo and not force:  # #121: read the existing OCR layer's pages again (redo mode)
            rp = reocr_pages(kinds, scan_pages, settings['OCR'], only=None if settings['REOCR'] else only_, keep=kept_)
            if not rp['reocr']:
                flag(
                    'Re-OCR',
                    'REOCR=1, but no page has an existing OCR layer'
                    + (" that isn't kept by a person" if kept_ else '')
                    + ': nothing was read again'
                    if settings['REOCR']
                    else 'REOCR_PAGES names only pages with no text at all, which OCR reads anyway: no existing text was replaced',
                    check=False,
                )
                if rp['image']:
                    plan['ocr_mode'] = 'skip'
                    plan['ocr_pages'] = rp['image']
            else:
                plan['ocr_mode'] = 'redo'
                plan['ocr_pages'] = rp['reocr'] + rp['image']
                plan['ocr_pages'].sort()
                plan['reocr_pages'] = rp['reocr']
        rec['plan'] = plan
        hit_ = (olt.get('cjk_on_images') or {}).get(
            'pages'
        ) or []  # #227: every page a check named for this PDF, by an earlier run here too
        named0 = {int(p_) for p_ in prior_cjk.get('pages') or []} | {
            int(p_) for p_, y_ in (prior_re.get('proposed') or {}).items() if y_ == reread.NAMED
        }
        named = sorted(named0 | set(hit_))
        if (
            hit_ or redo and not force
        ):  # which pages can be read again without the rest, and what was asked (webapp/lang.py shows it)
            why = reread.whole_only(olt)
            poor = [r['page'] for r in olt.get('pages') or [] if r.get('verdict') == 'unusable']
            prop = reread.proposal(
                named, kinds['ocr-layer'], scan_pages if settings['OCR'] != 'off' else [], kept_, poor
            )
            rec['reread'] = {
                'offer': 'book' if why else 'pages',
                **({'offer_why': why} if why else {}),
                'proposed': {str(k): v for k, v in prop.items()},
                'asked': sorted(only_),
                'kept': kept_,
            }
            if only_ and why:
                return stop(
                    'stopped',
                    f'REOCR_PAGES names some pages, but only the whole PDF can be read again. {why} Run it with REOCR=1 instead',
                    3,
                )
        if hit_ and not settings['REOCR']:  # review 04 H2 (interim, until #119)
            again = reread.spell(p_ for p_ in set(prop) | only_ if prop.get(p_) != reread.NO_TEXT).replace(' ', '')
            return stop(
                'stopped',
                cjk_stop_words(hit_, olt['cjk_probe'], not why)[1]
                + ': run again with '
                + ('REOCR=1' if why else f'REOCR_PAGES={again}')
                + f' and OCR_LANG naming the language, or with KEEP_CJK_PAGES={",".join(map(str, sorted(set(hit_) | set(kept_))))} '
                'to keep the existing OCR text on those pages',
                3,
            )
        # ---- CJK text on the pages to be OCR'd (3.7): never guessed; OCR_LANG must name the language
        if plan['ocr_mode'] in ('skip', 'redo') and plan['ocr_pages']:
            have = [l for l in CJK_PROBE_LANGS.split('+') if l in tv['tesseract_langs']]
            if not have:
                flag(
                    'CJK check not run',
                    f'none of the Tesseract packs {CJK_PROBE_LANGS} is installed: CJK text on the OCR pages '
                    'cannot be detected (brew install tesseract-lang)',
                )
            else:
                found, details, strong_h = {}, {}, set()
                cjk_lang = any(l in ocr_lang for l in ('chi', 'jpn', 'kor'))
                ps = plan['ocr_pages']
                if len(ps) <= PROBE_ALL_MAX or only_:
                    mode = 'all'  # #227: chosen pages are few, and each is compared with its new text
                elif cjk_lang or plan['ocr_mode'] == 'redo':
                    mode = 'sample'  # redo: hundreds of pages, a sample
                else:
                    mode = 'until the first CJK page'
                todo = ocrlang.cjk_probe_todo(
                    ps, mode, PROBE_SAMPLE
                )  # a sample spread through the book first (one order, read back
                #   by the AI language check's page search: lib/ocrlang.py)
                checked = 0

                def cjk_img(p):
                    img = os.path.join(tmp, f'cjk{p}.png')
                    render(doc, p - 1, OCR_DPI, img)
                    return img

                def vert_img(p):
                    img = os.path.join(tmp, f'vert{p}.png')
                    render(doc, p - 1, OCR_DPI, img)
                    return img

                with contextlib.closing(
                    probe_each(todo, cjk_img, '+'.join(have), tesseract_jobs())
                ) as each:  # TESSERACT_JOBS at once (#220)
                    for p, pr_ in each:
                        checked += 1
                        details[p] = pr_
                        if pr_['cn']:
                            found[p] = pr_['cn']
                        if cjk_page_strong(pr_):
                            strong_h.add(p)
                            if mode == 'until the first CJK page':
                                break
                if (
                    plan['ocr_mode'] == 'redo' and not PLAN_ONLY
                ):  # #227: the pages a check named and the pages next to them, whatever the sample was: what they show, to compare
                    details.update(
                        probe_each(
                            [
                                p
                                for p in sorted(set(named) | {p_ for p_, y_ in prop.items() if y_ != reread.NO_TEXT})
                                if p in plan['reocr_pages'] and p not in details
                            ],
                            cjk_img,
                            '+'.join(have),
                            tesseract_jobs(),
                        )
                    )
                    seen_chars = dict(details)
                cjk_seen = {
                    p: max(d_['cn'], d_['n60']) for p, d_ in details.items()
                }  # #227: any such character at all, below the check's own limit too (lib/ocrpages.py)
                vhave = [l for l in VERT_PROBE_LANGS.split('+') if l in tv['tesseract_langs']]
                try_vert = bool(vhave) and '_vert' not in ocr_lang

                def read_vert(pages):
                    return probe_each(pages, vert_img, '+'.join(vhave), tesseract_jobs())

                probed = {p: details[p] for p in plan['ocr_pages'] if p in details}
                vt_det = (
                    vertical_trial(probed, strong_h, read_vert, lambda p: sideways.ink_of(doc[p - 1]))
                    if try_vert
                    else {}
                )
                vert_won = {
                    p: vp_ for p, vp_ in vt_det.items() if reads_vertically(vp_)
                }  # each page for itself: one that is vertical says nothing about another
                cjk_seen.update({p: max(vp_['cn'], vp_['n60']) for p, vp_ in vert_won.items()})
                cjk_pages = sorted(strong_h | set(vert_won))
                unsure = [p for p in weak_cjk_pages(probed, strong_h) if p not in vert_won] if cjk_pages else []
                rec['cjk_probe'] = {
                    'langs': '+'.join(have),
                    'min_chars': CJK_PROBE_MIN,
                    'min_conf': CJK_PROBE_CONF,
                    'mode': mode,
                    'pages_checked': checked,
                    'pages_to_ocr': len(ps),
                    'cjk_characters': {str(p): n for p, n in found.items()},
                    'cjk_pages': cjk_pages,
                    'script_counts': {
                        str(p): {s: vert_won.get(p, details[p]).get(s) or 0 for s in ('han', 'kana', 'hangul')}
                        for p in cjk_pages
                    },  # #227: to hold the language chosen against
                    **({'possible_pages': unsure} if unsure else {}),
                }
                part = f' ({checked} of {len(ps)} pages to OCR checked)' if checked < len(ps) else ''
                vert, only_vert = [], []
                if cjk_pages and try_vert:
                    more_ = sorted((p for p in cjk_pages if p not in vt_det), key=lambda p: -found.get(p, 0))[
                        : max(0, VERT_SAMPLE - len(vt_det))
                    ]
                    vt_det.update(read_vert(more_))
                    trial = vertical_verdict(probed, vt_det, strong_h)
                    rec['cjk_probe']['vertical_trial'] = {'langs': '+'.join(vhave), 'gain': VERT_GAIN, **trial}
                    vert = trial['vertical_pages']
                    only_vert = [] if vert else sorted(vert_won)
                vhint = (
                    (
                        f' Vertical text is likely (on {len(vert)} of the trial pages, the _vert packs read {VERT_GAIN}x or more of the '
                        'CJK characters): add the matching _vert pack, e.g. OCR_LANG=jpn_vert+jpn+eng, kor_vert+kor+eng or '
                        'chi_tra_vert+chi_tra+eng'
                    )
                    if vert
                    else ''
                )
                if only_vert:  # no reason to call the whole PDF vertical, but the other packs would miss these
                    vhint = f' Only the _vert packs read the text on {page_words(only_vert)}: look whether it is vertical there, and add the matching _vert pack if so.'
                if unsure:
                    vhint += (
                        '.' if vert else ''
                    ) + f' There may be some on {page_words(unsure)} too: too little was read there to say so.'
                if cjk_pages and not cjk_lang:
                    flag(
                        'OCR language needed',
                        "these pages to be OCR'd hold Chinese, Japanese or Korean text, and the language is never "
                        f'guessed: set OCR_LANG (e.g. chi_tra+eng, chi_sim+eng, jpn+eng, kor+eng) and run again.{part}'
                        + vhint,
                        cjk_pages,
                    )
                    return stop(
                        'stopped',
                        f"CJK text on pages to be OCR'd ({', '.join(map(str, cjk_pages))}{'; ' + part.strip(' ()') if part else ''}): set OCR_LANG and run again"
                        + (
                            ' (vertical text likely: add a _vert pack)'
                            if vert
                            else f' (only the _vert packs read {page_words(only_vert)})'
                            if only_vert
                            else ''
                        ),
                        3,
                    )
                if vert:
                    flag(
                        'Vertical text likely',
                        f'OCR_LANG={ocr_lang} has no _vert pack, but these pages read better with one.' + vhint,
                        vert,
                    )
                elif only_vert:
                    flag('Vertical text likely', f'OCR_LANG={ocr_lang} has no _vert pack.' + vhint, only_vert)
                if cjk_pages and not (
                    mode == 'sample' and not PLAN_ONLY
                ):  # a full run with a sample: listed from the OCR text
                    flag(
                        'CJK OCR: needs a person',
                        f"these pages hold CJK text{part}, OCR'd with OCR_LANG={ocr_lang}: CJK OCR is often wrong "
                        "(on an earlier test book's glossary, many entries were junk) and multi-column CJK lists may be read across the columns; a person "
                        'checks the text and its reading order'
                        + ('.' + vhint if vhint and not vert and not only_vert else ''),
                        cjk_pages,
                    )
        if rec.get('spreads'):  # 6.1-6.4: the tag tree reads a spread half by half
            rec['spreads']['order'] = spread_order(rec, ocr_lang)
            pr = rec['spreads']['printed']
            flag('Two printed pages per PDF page', spread_why(rec['spreads'], None), rec['spreads']['pages'][:20])
        if PLAN_ONLY:  # at run time these are raised for the pages that keep OCR text
            lowp = [p for p in plan['ocr_pages'] if p in low]
            if lowp:
                flag(
                    'Low-resolution scans',
                    f'scanned below {OCR_DPI} dpi (checklist 2.1): OCR will read them enlarged, '
                    'so recognition errors are more likely (a note: a full run flags the pages that keep OCR text)',
                    lowp,
                    check=False,
                )
            if plan['ocr_mode'] == 'force':
                lang_flag(plan['ocr_pages'])  # skip mode: the CJK check above
            rec['status'] = 'planned'
            rec['summary'] = describe(rec)
            save()
            print(f'intake plan: {rec["summary"]}')
            return 0
        # ---- tools the plan needs
        need = (['ocrmypdf'] if plan['ocr_mode'] else []) + ['java', 'opendataloader_pdf']
        for t in need:
            if not tv.get(t) or t == 'java' and tv['java'] < 11:
                return stop('failed', INSTALL[t], 1)
        if plan['ocr_mode'] and not re.match(r'^(1[7-9]|[2-9]\d)\.', tv['ocrmypdf'] or ''):
            return stop('failed', f'OCRmyPDF 17 or later is needed (found {tv["ocrmypdf"]}): brew upgrade ocrmypdf', 1)
        before = keepers(SRC)
        rec['checks']['original'] = {k: v for k, v in before.items() if k != 'page_labels'}
        cur = os.path.join(tmp, 'work.pdf')
        shutil.copyfile(SRC, cur)
        if (
            rec['tag_tree']['status'] == 'placeholder'
        ):  # set the placeholder tree aside (working copy only), then check nothing moved
            remove_tag_tree(cur)
            cmp = compare(SRC, cur)
            rec['checks']['placeholder_tree_removed'] = {
                'pixels_differ': cmp['pixels'],
                'text_differs': cmp['text'],
                'page_count': cmp['page_count'],
            }
            if cmp['page_count'] or cmp['pixels'] or cmp['text']:
                return stop(
                    'failed',
                    f'removing the placeholder tag tree changed pages (appearance {cmp["pixels"][:8]}, text {cmp["text"][:8]}): stopped',
                    1,
                )
        strip = (
            [p for p in (rec['triage'].get('empty_text_pages') or []) if p in plan['ocr_pages']]
            if plan['ocr_mode'] == 'skip'
            else []
        )
        if strip:  # OCRmyPDF skips a page with any text object: drop the empty ones first
            done, left = strip_empty_text(cur, strip)
            cmp = compare(SRC, cur)
            rec['checks']['empty_text_removed'] = {
                'pages': done,
                'left_in_forms': left,
                'pixels_differ': cmp['pixels'],
                'text_differs': cmp['text'],
                'page_count': cmp['page_count'],
            }
            if cmp['page_count'] or cmp['pixels'] or cmp['text']:
                return stop(
                    'failed',
                    f'removing empty text objects changed pages (appearance {cmp["pixels"][:8]}, text {cmp["text"][:8]}): stopped',
                    1,
                )
            if left:
                flag(
                    'Empty text objects left',
                    'on these pages the empty text objects sit inside form XObjects and were left as '
                    'they are, so OCRmyPDF may skip the pages: a person checks that they got OCR text',
                    left,
                )
        # ---- 3. OCR
        if plan['ocr_mode']:
            out = os.path.join(tmp, 'ocr.pdf')
            cmd = (
                [
                    'ocrmypdf',
                    '--mode',
                    plan['ocr_mode'],
                    '--output-type',
                    'pdf',
                    '--optimize',
                    '0',
                    '--oversample',
                    str(OCR_DPI),
                    '-l',
                    ocr_lang,
                ]
                + (['--pages', ','.join(map(str, plan['ocr_pages']))] if plan['ocr_mode'] in ('skip', 'redo') else [])
                + [cur, out]
            )
            if plan['ocr_mode'] == 'redo':  # #121 (M9): the layer being replaced, kept on record (text and hash)
                rec['reocr'] = keep_old_layer(cur, plan['reocr_pages'], OUTD, rec, ocr_lang)
                if named0 and any(l in ocr_lang for l in ('jpn', 'chi', 'kor')):  # the pages the CJK stop named, and
                    try:  #   those the AI check's page search found (#211, same PDF): read by the AI even
                        sr = json.load(
                            open(os.path.join(OUTD, 'ai_lang_cjk_search.json'), encoding='utf-8')
                        )  # when Tesseract's
                        found_ = (
                            [int(x) for x in sr.get('found') or []] if sr.get('pdf_sha256') == src_sha else []
                        )  # new text holds
                    except (OSError, ValueError, AttributeError, TypeError):
                        found_ = []  #   few CJK characters (Sample T12:
                    rec['reocr']['cjk_stop_pages'] = sorted(
                        (named0 | set(found_)) & set(plan['reocr_pages'])
                    )  # handwriting, 9-11)
                sa = stop_answer(
                    OUTD, settings.get('OCR_LANG'), prior_cjk.get('pages'), sorted(only_), src_sha
                )  # review 08 C5 + review 10 nit; #227
                if sa:
                    rec['reocr_choice'] = {
                        'answer': sa['answer'],
                        'pages': plan['reocr_pages'],
                        'by': sa['by'],
                        'when': sa['when'],
                        'stop_pages': sa.get('stop_pages') or [],
                        **({'scope': 'pages'} if only_ else {}),
                    }
            t1 = time.time()
            r, ocr_check = ocr_to(cmd, tmp)
            rec['steps'].append(
                {
                    'step': 'ocr',
                    'tool': f'OCRmyPDF {tv["ocrmypdf"]} / Tesseract {tv["tesseract"]}',
                    'command': ' '.join(cmd[:-2]) + ' <in> <out>',
                    'seconds': round(time.time() - t1, 1),
                    'exit': r.returncode,
                    'log_tail': (r.stderr or '')[-1500:],
                }
            )
            if r.returncode != 0:
                return stop('failed', f'OCRmyPDF failed (exit {r.returncode}): see intake.json', 1)
            # image-only pages whose OCR text is not text-like keep no OCR text (they are pictures)
            if plan['ocr_mode'] in ('skip', 'redo'):
                od = pdfium.PdfDocument(out)
                kept, dropped, off_, saved_ = [], [], {}, None
                for i in [
                    p_ for p_ in plan['ocr_pages'] if p_ not in (plan.get('reocr_pages') or [])
                ]:  # image-only pages only
                    text = od[i - 1].get_textpage().get_text_range()
                    ok, good, toks = textlike(text)
                    (kept if ok else dropped).append({'page': i, 'words': good, 'tokens': toks})
                    if not ok:
                        off_[i] = {'words': good, 'tokens': toks, 'text': text}
                od.close()
                if dropped:  # #227, B1.1: saved first, for the person who looks at the page (lib/ocrpages.py)
                    saved_ = prepinput.save(out, OUTD, off_, cjk_seen)
                    strip_ocr_layer(out, [d['page'] for d in dropped])
                rec['ocr'] = {
                    'mode': plan['ocr_mode'],
                    'pages_with_ocr_text': sorted([k['page'] for k in kept] + (plan.get('reocr_pages') or [])),
                    'image_pages_without_text': [d['page'] for d in dropped],
                    'per_page': kept + dropped,
                    **({prepinput.KEY: saved_} if saved_ else {}),
                }
                if plan['ocr_mode'] == 'redo':
                    rec['ocr']['reocr_pages'] = plan['reocr_pages']
                    import gzip  # a page that came back with under half the characters it had (any

                    old_ = json.load(
                        gzip.open(os.path.join(OUTD, 'old_ocr_layer.json.gz'), 'rt', encoding='utf-8')
                    )  # old text,
                    ns_ = lambda s: len(
                        re.sub(r'\s+', '', s)
                    )  # CJK characters counted as characters) has lost text (review 04 M4)
                    od = pdfium.PdfDocument(out)

                    def thin_(p_):
                        o_ = ns_(old_.get(str(p_), ''))
                        return o_ > 0 and ns_(od[p_ - 1].get_textpage().get_text_range()) < 0.5 * o_

                    thin = [p_ for p_ in plan['reocr_pages'] if thin_(p_)]
                    new_ = {p_: od[p_ - 1].get_textpage().get_text_range() for p_ in plan['reocr_pages']}
                    od.close()
                    rr = rec['reread'] = reread.result(
                        rec['reread'],
                        old={p_: old_.get(str(p_), '') for p_ in new_},
                        new=new_,
                        seen=seen_chars,
                        scanned=kinds['ocr-layer'],
                        images=[p_ for p_ in plan['ocr_pages'] if p_ not in new_],
                        language=ocr_lang,
                    )  # #227: compared page by page
                    for w_, y_, pp_ in reread.say(rr):
                        flag(w_, y_, pp_)
                    if thin:
                        rec['ocr']['reocr_little_text'] = thin
                        flag(
                            'OCR text read again: little or no text',
                            'on these pages the new OCR reading found less than half the text the '
                            'old layer had (the old text is kept in old_ocr_layer.json.gz): a person compares each with its page image, or the '
                            'book is run again with its existing text',
                            thin[:20],
                        )
                    flag(
                        'OCR text read again',
                        f'{"REOCR_PAGES" if only_ else "REOCR=1"}: the existing OCR text on {len(plan["reocr_pages"])} page{"s" if len(plan["reocr_pages"]) != 1 else ""} '
                        f'was replaced by a new OCR reading ({ocr_lang}); the page images are unchanged (checked pixel for pixel). The old '
                        'text is kept in old_ocr_layer.json.gz. The new text is machine output: a person compares it with the page images '
                        'and approves it before the book ships'
                        + (f'. {rr["unchecked"]}' if rr.get('unchecked') else ''),
                        plan['reocr_pages'] if only_ else plan['reocr_pages'][:20],
                    )
                if dropped:
                    few_ = [d['page'] for d in dropped if d['tokens']]
                    flag(
                        'Image pages with no text',
                        'image-only pages where OCR found no text, or too little that reads as words: left as pictures for the figure step (alt text). '
                        + (
                            f'Something was read on {_pages(few_, rec.get("cited_labels") or {})}, and is kept for the review page. '
                            if few_
                            else ''
                        )
                        + 'A person decides about each on the review page: a picture only, or text a reader needs',
                        [d['page'] for d in dropped],
                        check=False,
                    )
            else:
                rec['ocr'] = {'mode': 'force', 'pages_with_ocr_text': plan['ocr_pages']}
            ocr_pages = rec['ocr']['pages_with_ocr_text']
            looked = ocr_pages + (
                rec['ocr'].get('image_pages_without_text') or []
            )  # a sideways page can come back with no text at all
            if (
                looked and 'eng' in tv['tesseract_langs']
            ):  # #227: new OCR text can read a sideways page as if upright too
                od = pdfium.PdfDocument(out)
                side = sideways.find(
                    {i: od[i - 1].get_textpage().get_text_range() for i in range(1, len(od) + 1)},
                    looked,
                    lambda p_: four_ways(od, p_, tmp, tesseract_jobs()),
                    lambda p_: sideways.ink_of(od[p_ - 1]),
                )
                od.close()
                rec['ocr']['sideways_checked'] = True
                if side:
                    rec['ocr']['sideways'] = side
                for w_, y_, pp_ in sideways.say(side, new=True):
                    flag(w_, y_, pp_)
            if plan['ocr_mode'] == 'force':
                lang_flag(ocr_pages)
            cmp = compare(cur, out, redrawn=set(plan['ocr_pages']) if plan['ocr_mode'] == 'force' else set())
            text_changed_ok = [p for p in cmp['text'] if p in ocr_pages]
            bad_px = cmp['pixels']
            bad_tx = [p for p in cmp['text'] if p not in ocr_pages]
            rec['checks']['after_ocr'] = {
                'pixels_differ': bad_px,
                'text_differs_outside_ocr_pages': bad_tx,
                'pages_that_gained_text': text_changed_ok,
                'page_count': cmp['page_count'],
                'keepers': keepers(out),
            }
            if cmp['page_count'] or bad_px or bad_tx:
                return stop(
                    'failed',
                    f'OCR changed pages it should not have (appearance {bad_px[:8]}, text {bad_tx[:8]}): stopped',
                    1,
                )
            if plan['ocr_mode'] == 'skip':
                missing_txt = [p for p in ocr_pages if p not in text_changed_ok]
                if missing_txt:
                    flag('OCR', 'OCR text was expected on these pages but none was added', missing_txt)
                lowk = [p for p in ocr_pages if p in low]
                if lowk:
                    flag(
                        'Low-resolution scans',
                        f'scanned below {OCR_DPI} dpi (checklist 2.1): OCR read them enlarged, '
                        'so recognition errors are more likely',
                        lowk,
                    )
            # 3.6: characters the OCR text font could not map come out as U+FFFD or private-use codes
            od = pdfium.PdfDocument(out)
            bad = {}
            for p_ in ocr_pages:
                t = od[p_ - 1].get_textpage().get_text_range()
                n = sum(1 for ch in t if ch == '\ufffd' or 0xE000 <= ord(ch) <= 0xF8FF)
                if n:
                    bad[p_] = n
            junk = {p_: junk_stats(od[p_ - 1].get_textpage().get_text_range()) for p_ in ocr_pages}
            cp = rec.get('cjk_probe') or {}
            if cp.get('mode') == 'sample':  # the probe read a sample: the CJK pages come from the OCR text itself
                cnt = {
                    p_: sum(1 for ch in od[p_ - 1].get_textpage().get_text_range() if cjk_char(ch)) for p_ in ocr_pages
                }
                cp['cjk_pages_from_ocr'] = sorted(p_ for p_, n in cnt.items() if n >= CJK_PROBE_MIN)
                if cp['cjk_pages_from_ocr']:
                    flag(
                        'CJK OCR: needs a person',
                        f"these pages hold CJK text (from the OCR text), OCR'd with OCR_LANG={ocr_lang}: CJK OCR "
                        'is often wrong and multi-column CJK lists may be read across the columns; a person checks the text and its '
                        'reading order',
                        cp['cjk_pages_from_ocr'],
                    )
            od.close()
            rec['ocr']['unmapped_characters'] = bad
            rec['ocr']['junk'] = {str(p_): j for p_, j in junk.items()}
            jp = sorted(p_ for p_, j in junk.items() if j['tokens'] >= JUNK_MIN_TOKENS and j['share'] >= JUNK_SHARE)
            if jp:
                flag(
                    'OCR text looks like junk',
                    f'on these pages {JUNK_SHARE:.0%} or more of the OCR tokens look like junk (symbols, '
                    'capital clusters with no vowel, letters mixed with digits), e.g. '
                    + ', '.join(f'"{x}"' for x in junk[jp[0]]['examples'][:5])
                    + ': a person compares the text with the page image',
                    jp,
                )
            if bad:
                flag(
                    'OCR characters not mapped',
                    f'{sum(bad.values())} OCR characters have no Unicode value in the text layer (checklist 3.6)',
                    sorted(bad),
                )
            cur = out
        scanned_ = sorted(set(kinds['ocr-layer']) | set((rec.get('ocr') or {}).get('pages_with_ocr_text') or []))
        if (
            scanned_
        ):  # #227: Hawaiian beside its English on each line: not read by the AI (lib/pagereads.py), so a person is told
            od = pdfium.PdfDocument(cur)
            haw_ = [p_ for p_ in scanned_ if pagereads.unread_hawaiian(od[p_ - 1].get_textpage().get_text_range())]
            od.close()
            if haw_:
                rec['hawaiian_beside_english'] = haw_
                flag(
                    'Hawaiian beside English',
                    "these pages seem to print Hawaiian and its English side by side on each line (a song with its translation, a lesson). The AI doesn't read such "
                    'pages, so ʻokina and kahakō that the OCR text lacks stay missing: a person who reads Hawaiian compares the Hawaiian words with the page',
                    haw_,
                )
        # ---- 4. auto-tag
        if ocr_bad(wait=False):
            return stop('failed', '', 1)  # OCRmyPDF's check has ended and found an error: no tagging for nothing
        hidden = bool(plan['ocr_mode']) or bool(kinds['ocr-layer'])  # invisible OCR text must not be filtered out
        tagged_out, step, oom = run_tagger(cur, os.path.join(tmp, 'odl'), hidden, len(inv), tv)
        rec['steps'].append(step)
        if oom:
            return stop('failed', TAGGER_OOM, 1)
        if step['error'] or not os.path.exists(tagged_out):
            return stop('failed', f'auto-tagging failed: {step["error"] or "no output file"}', 1)
        # #127 (rule 1, 3.6): put back the spans that set how text is spoken (ActualText), which the tagger drops
        rs = tagfix.restore(cur, tagged_out)
        rec['checks']['actualtext_restored'] = {
            'spans': rs['spans'],
            'pages': {str(k): v for k, v in rs['pages'].items()},
            'values': dict(rs['values'].most_common(30)),
            'misfits': [{'page': p, 'stream': s, 'why': w} for p, s, w in rs['misfits'][:30]],
        }
        if rs['spans']:
            flag(
                'Spoken text restored',
                f'the auto-tagger dropped {rs["spans"]} marked span{"" if rs["spans"] == 1 else "s"} that set how their text is spoken '
                f'(ActualText: {spoken_values(rs["values"])}); they were put back, so the text reads as in the original',
                sorted(rs['pages']),
                check=False,
            )
        lv = tagfix.lost_values(
            cur, tagged_out
        )  # review 09 H-A: the whole file, after the restore: every spoken text kept?
        if lv:
            rec['checks']['actualtext_restored']['values_lost'] = {str(p): v[:10] for p, v in sorted(lv.items())[:30]}
            for p, v in sorted(lv.items()):
                if not any(m[0] == p for m in rs['misfits']):
                    rs['misfits'].append((p, None, f'spoken text missing after tagging ({", ".join(v[:3])})'))
            rec['checks']['actualtext_restored']['misfits'] = [
                {'page': p, 'stream': s_, 'why': w} for p, s_, w in rs['misfits'][:30]
            ]
        if rs['misfits']:
            flag(
                'Spoken text not restored',
                f'{len(rs["misfits"])} places where the auto-tagger dropped spoken text (ActualText) could not '
                f'be put back safely (e.g. {rs["misfits"][0][2]}): a person checks what a screen reader says there',
                sorted({p for p, _, _ in rs['misfits'] if p})[:20],
            )
        cmp = compare(cur, tagged_out, near=True)
        rec['checks']['after_autotag'] = {
            'pixels_differ': cmp['pixels'],
            'text_differs': cmp['text'],
            'page_count': cmp['page_count'],
            'tile_passed': cmp['tile_passed'],
            'reordered': cmp['reordered'],
            'read_differently': cmp['read_differently'],
        }
        if cmp['read_differently']:
            rdl = cmp['read_differently']
            n = sum(r['characters'] for r in rdl)
            ld = sum(r['letters_digits'] for r in rdl)
            letters = ''.join(r['letters_digits_read_differently'] for r in rdl)[:40]
            flag(
                'Read differently, drawn the same',
                f'on these pages the auto-tagger split text runs without changing what is drawn: '
                'the same glyphs in the same places, fonts and spoken text, and a second reader (pdfplumber) reads the same text. '
                f'The PDFium text check reads {n} characters differently: {n - ld} symbols, {ld} letters and digits'
                + (f' ("{letters}")' if letters else '')
                + " (each page listed in the run's intake record)",
                [r['page'] for r in rdl],
                check=False,
            )
        if cmp['reordered']:
            flag(
                'Text reordered by auto-tagging',
                'on these pages the text holds exactly the same characters as before, in a different '
                'order: the tagger re-sequenced text runs, so text extraction meets some fragments elsewhere. Nothing was lost; '
                "the moved fragments are listed in the run's intake record and in this report, and the tag tree sets the reading order",
                [r['page'] for r in cmp['reordered']],
                check=False,
            )
        if cmp['tile_passed']:
            flag(
                'Appearance passed at 300 dpi',
                f'these pages differed by more than {NEAR:.2%} of a softened 72-dpi page after '
                f'auto-tagging, but at {TILE_DPI} dpi no quarter-inch tile has more than {TILE_MAX} changed pixels (edge rounding '
                'where a text run was split)',
                [r['page'] for r in cmp['tile_passed']],
                check=False,
            )
        if cmp['page_count'] or cmp['pixels'] or cmp['text']:
            return stop(
                'failed',
                f'auto-tagging changed page appearance or text (appearance {cmp["pixels"][:8]}, text {cmp["text"][:8]}): stopped',
                1,
            )
        with pikepdf.open(tagged_out) as tp:
            if not tagged(tp, page_figure_trees=False):
                return stop('failed', 'auto-tagging produced no tag tree', 1)
        # 5.1: a whole-page scan under OCR text is the page, not a figure: it becomes decoration only on a page of text
        #   (scan_page_is_text), on pages with an existing OCR layer (#128) and, since review 04 (decision 4), on pages intake
        #   OCR'd itself (before, every one lost its scan Figure, so a plate with a caption was decorated)
        if plan['ocr_mode']:
            rec['ocr']['scan_images_marked_decoration'] = []  # (as before: always there when intake OCR'd)
        layer_pages = list(kinds['ocr-layer'])  # with an existing OCR layer (also when read again by REOCR)
        ocr_done = [
            p_ for p_ in (rec['ocr']['pages_with_ocr_text'] if plan['ocr_mode'] else []) if p_ not in layer_pages
        ]
        if ocr_done or layer_pages:
            art = page_scans_step(tagged_out, rec, layer_pages, ocr_done, settings['KEEP_CJK_PAGES'], flag)
            cmp = compare(
                cur, tagged_out, near=True, only=set(art['pages'])
            )  # only those pages' content changed (shared forms are misfits)
            if cmp['pixels'] or cmp['text']:
                return stop('failed', 'marking page scans as decoration changed a page: stopped', 1)
        ph = drop_placeholder_alt(tagged_out)
        rec['checks']['placeholder_alt_removed'] = ph
        if rec.get('spreads'):  # each spread read half by half: tree order only, checked
            res, left = reorder_spreads(tagged_out, rec['spreads'], rec['spreads']['order'].startswith('right'))
            cmp = compare(cur, tagged_out, near=True)
            rec['checks']['spreads_reordered'] = {
                'pages': {str(k): v for k, v in res.items()},
                'left_as_tagged': {str(k): v for k, v in left.items()},
                'pixels_differ': cmp['pixels'],
                'text_differs': cmp['text'],
            }
            for f in rec['flags']:
                if f['what'] == 'Two printed pages per PDF page':
                    f['why'] = spread_why(rec['spreads'], rec['checks']['spreads_reordered'])
            if cmp['pixels'] or cmp['text']:
                return stop('failed', 'reordering spread pages changed a page: stopped', 1)
        if ph['figures'] or ph['links']:
            flag(
                'Placeholder alt text removed',
                f'the auto-tagger wrote alt text that says nothing ({ph["figures"]} figures "image N", '
                f'{ph["links"]} links "Annotation"); it was removed, so those figures count as having no alt text (the AI or a '
                'person writes it) and each link is read by its own text',
                check=False,
            )
        # #168: the tagger's references to nothing (a page kid for a form's run or the next page's, a Figure into a shared blank
        #   image): removed with their index slots, and an element left with nothing removed too, before the audit sees them
        with pikepdf.open(tagged_out, allow_overwriting_input=True) as tp:
            sr = strays.repair(tp, empties='remove')
            if sum(sr['removed'].values()):
                tp.save(tagged_out)
        rec['checks']['strays'] = {k: v for k, v in sr.items() if k != 'emptied'}
        n_sr = sr['removed']['page_kids'] + sr['removed']['stm_kids']
        if n_sr:
            flag(
                'Stray tag-tree references removed',
                f'the auto-tagger left {n_sr:,} references to text that is not drawn where they '
                f'point ({sr["removed"]["page_kids"]:,} to page text, {sr["removed"]["stm_kids"]:,} into forms; the text itself is '
                f'named by another tag, or nothing is there)'
                + (
                    f'; {sr["removed"]["elements"]} tags left with nothing in them removed'
                    if sr['removed']['elements']
                    else ''
                ),
                sr['pages'][:20],
                check=False,
            )
        if sr['kept']:
            flag(
                'Stray tag-tree references kept',
                f'{sr["kept"]} references to text not drawn where they point were kept, because '
                f'they may be the only pointer to text nearby (e.g. {sr["kept_listed"][0]["why"]}): a person checks what a screen '
                'reader reads there',
                sorted({x['page'] for x in sr['kept_listed']})[:20],
            )
        # #227 (1.3.1): text in a drawing that several pages share, tagged on each of them: a copy for each page, compared before it is used
        rec['checks']['form_copies'] = form_copies(tagged_out, tmp, flag)
        # #227 (6.2, 6.4): scanned pages in columns, read straight across them by the tagger, are put in column order: tree order
        #   only, compared before it is used. Spread pages have their own order (above)
        halves = set((rec.get('spreads') or {}).get('pages') or [])
        scanned_ = [p_ for p_ in scanned_ if p_ not in halves]
        if scanned_:
            co = column_order(
                tagged_out, cur, scanned_, tmp, lambda src_, dir_: run_tagger(src_, dir_, hidden, len(inv), tv)[:2]
            )
            rec['column_order'] = co
            for f_ in column_flags(co):
                flag(*f_)
        # #227 (4.2, 4.3, 5.5): a line of the text that the tagger took for a running head gets its tag back, compared before it is used
        rec['hidden_lines'] = hidden_lines(tagged_out, cur, tmp)
        for f_ in hiddenlines.flags(rec['hidden_lines']):
            flag(*f_)
        cov = coverage(tagged_out)
        rec['checks']['coverage'] = cov
        total = cov['tagged'] + cov['artifact'] + cov['untagged']
        if cov['untagged'] and cov['untagged'] / max(total, 1) > 0.02:
            flag(
                'Untagged text',
                f'{cov["untagged"]} text runs were left out of the tag tree by auto-tagging '
                '(e.g. tiny or off-page text the tagger skips): the pipeline checks list them',
                cov['untagged_pages'][:20],
            )
        after = keepers(tagged_out)
        rec['checks']['keepers_after'] = {k: v for k, v in after.items() if k != 'page_labels'}
        lost = [k for k in ('pages', 'bookmarks', 'links') if (before[k] or 0) > (after[k] or 0)]
        if before['page_labels'] != after['page_labels']:
            lost.append('page_labels')
        if lost:
            return stop('failed', f'auto-tag or OCR lost {", ".join(lost)}: stopped', 1)
        if ocr_bad():
            return stop('failed', '', 1)  # no result without OCRmyPDF's check: this waits for it
        shutil.copyfile(tagged_out, PDF_OUT)
        rec['result'] = {'pdf': 'intake.pdf', 'sha256': sha256(PDF_OUT)}
        rec['status'] = 'done'
        rec['summary'] = describe(rec)
        save()
        print(f'intake: {rec["summary"]}')
        return 0
    except Exception:  # a broken PDF can make a later step fail before its check has ended
        if ocr_bad():
            return stop('failed', '', 1)
        raise
    finally:
        if ocr_check:
            ocr_check.end()
        try:
            doc.close()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)


def describe(rec):
    """One line for the batch summary and review.md."""
    if rec.get('status') == 'skipped':
        return rec.get('summary')
    plan, o = rec.get('plan') or {}, rec.get('ocr') or {}
    parts = ['placeholder tag tree set aside'] if (rec.get('tag_tree') or {}).get('status') == 'placeholder' else []
    if plan.get('ocr_mode') == 'force':
        parts.append(f'force OCR, {len(plan["ocr_pages"])} pages')
    elif plan.get('ocr_mode') == 'redo':
        parts.append(
            f'existing OCR text read again on {len(plan.get("reocr_pages") or [])} pages' + ('' if o else ' (planned)')
        )
    elif plan.get('ocr_mode') and not o:
        parts.append(
            f'OCR planned for {len(plan["ocr_pages"])} image-only page{"s" if len(plan["ocr_pages"]) != 1 else ""}'
        )
    if plan.get('ocr_mode') in ('skip', 'redo') and o:
        n, m = (
            len(set(o.get('pages_with_ocr_text', [])) - set(o.get('reocr_pages') or [])),
            len(o.get('image_pages_without_text', [])),
        )
        if n:
            parts.append(f'OCR {n} page{"s" if n != 1 else ""}')
        if m:
            parts.append(f'{m} scanned page{"s" if m != 1 else ""} without OCR text')
    off = next((f for f in rec.get('flags') or [] if f['what'] == 'OCR off'), None)
    if off:
        parts.append(f'OCR off: {len(off.get("pages") or [])} image-only pages without text')
    parts.append('auto-tagged' if rec.get('status') == 'done' else 'auto-tag planned')
    v = (rec.get('text_test') or {}).get('verdict')
    if v == 'not enough pages scored':  # #227: not said when the scanned pages' own test answers for the book
        sc_, ol_ = (rec.get('text_test') or {}).get('scope') or {}, rec.get('ocr_layer_test') or {}
        if not (
            sc_.get('body') == 'scanned'
            and ol_.get('verdict') == 'usable'
            and (sc_.get('body_scored') or 0) >= MIN_SCORED
        ):
            parts.append('text layer: not enough pages scored')
    elif v and v not in ('usable', 'not tested'):
        parts.append(f'text layer {v}')
    ol = rec.get('ocr_layer_test') or {}
    if ol.get('verdict') in ('doubtful', 'unusable'):
        parts.append(f'OCR layer {ol["verdict"]}')
    if ol.get('diacritics'):
        parts.append('OCR layer lacks diacritics')
    return ' · '.join(parts)


if __name__ == '__main__':
    sys.exit(main())
