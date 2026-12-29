"""cjkpages.py: which pages of an existing Latin OCR layer may print Chinese, Japanese or Korean characters that the layer
dropped (#227, checklist 3.1 and 3.7). Local, no OCR, no model: it only picks the pages that intake's own check then reads.

    glossary_pages(doc, pages, marks)   -> pages headed as a glossary or a list of characters, with their neighbors
    marks_pages(marks, is_text, last)   -> pages of text with far more unread character-sized marks than the book usually has
    unread_marks(page)                  -> how many character-sized marks of a page lie outside the layer's text boxes

A glossary whose characters the OCR dropped looks like a page of plain text, so neither of the older samples (3 sample pages,
8 picture-like pages) reaches it. Measured on 349 open scanned books that passed: 22 print such characters, none was found by
the older samples, the headings find 18 and the marks the other four, with no false stop (handoff 227-deferrals/06 and 12).
"""

import re, statistics
from lib.plpages import as_seen

GLOSSARY_MAX = 48  # at most this many glossary pages are read per book, those with the most unread marks: a running
#   head can carry the word on every page of the book (174 and 68 such pages in two of the 349)
MARKS_BACK, MARKS_REST = (
    6,
    4,
)  # pages with many unread marks read per book: up to 6 in the last third (notes, bibliographies, name
#   lists), then the 4 with the most marks among all the others
MARKS_MIN, MARKS_TIMES = 7, 3  # "many": at least 7 marks, and at least 3 times the book's median page of text
BACK_FROM = 0.66
MARKS_DPI, MARKS_GRAY, MARKS_PAD = 100, 150, 2
MARK_H, MARK_W = (8, 24), (7, 130)  # a CJK character at 8 to 14 pt is 11 to 20 px at 100 dpi; a few may touch in a row
RUNS_MAX = 60000  # a page this busy is a halftone or a photo, never a page of text with dropped characters
HEAD_LINES, HEAD_CHARS = 3, 60  # a heading: one of the first three lines or the last line, shorter than 60 characters
HEAD = re.compile(
    r'glossar|characterlist|listof[a-z]{0,12}characters|chinesecharacters|japanesecharacters|koreancharacters|sinograph|kanji|hanzi|hanja'
    r'|ideograph|romaniz|romanis|transliterat|chineseterms|japaneseterms|koreanterms|chinesenames|japanesenames|koreannames|namesandterms'
    r'|termsandnames|listofnames|listofterms|termlist|wordlist'
)  # matched on the line's letters alone: the OCR puts
#   spaces and capitals anywhere in a heading


def headed(text):
    """True when a page's text opens or closes with a line that names a glossary or a list of characters, names or terms."""
    L = [x.strip() for x in (text or '').splitlines() if x.strip()]
    return any(len(x) < HEAD_CHARS and HEAD.search(re.sub(r'[^a-z]', '', x.lower())) for x in L[:HEAD_LINES] + L[-1:])


def glossary_pages(texts, pages, marks):
    """texts: {page: its text}; pages: the pages with an OCR layer; marks(page) -> unread marks (called only past the cap).
    The headed pages, the page before each and the two after, kept to GLOSSARY_MAX by unread marks. Sorted."""
    ok = set(pages)
    head = {p for p in ok if headed(texts.get(p))}
    out = sorted({h + d for h in head for d in (-1, 0, 1, 2)} & ok)
    return out if len(out) <= GLOSSARY_MAX else sorted(sorted(out, key=lambda p: (-marks(p), p))[:GLOSSARY_MAX])


def marks_pages(marks, last):
    """marks: {page of text: unread marks}; last: the book's number of pages. Sorted."""
    if not marks:
        return []
    least = max(MARKS_MIN, MARKS_TIMES * statistics.median(marks.values()))
    big = sorted((p for p in marks if marks[p] >= least), key=lambda p: (-marks[p], p))
    back = [p for p in big if p > BACK_FROM * last][:MARKS_BACK]
    return sorted(back + [p for p in big if p not in back][:MARKS_REST])


def unread_marks(page):
    """How many character-sized marks of a page (an open PDFium page) lie outside its text boxes. The page's outer edge is
    left out (scanner shadows)."""
    from PIL import Image, ImageDraw, ImageChops, ImageFilter

    s = MARKS_DPI / 72
    img = page.render(scale=s, grayscale=True).to_pil()
    area, turn = page.get_bbox(), page.get_rotation()
    w, h = img.size
    ink = img.point(lambda v: 255 if v < MARKS_GRAY else 0)
    mask = Image.new('L', img.size, 0)
    dr = ImageDraw.Draw(mask)
    tp = page.get_textpage()
    for box in ([0, 0, w, int(h * 0.03)], [0, int(h * 0.97), w, h], [0, 0, int(w * 0.04), h], [int(w * 0.96), 0, w, h]):
        dr.rectangle(box, fill=255)
    for i in range(tp.count_rects()):
        x0, top, x1, bot = as_seen(tp.get_rect(i), area, turn)
        dr.rectangle([x0 * s - MARKS_PAD, top * s - MARKS_PAD, x1 * s + MARKS_PAD, bot * s + MARKS_PAD], fill=255)
    raw = ImageChops.subtract(ink, mask).filter(ImageFilter.MaxFilter(3)).tobytes()
    RUN = re.compile(b'\xff+')
    parent, box, above = (
        [],
        [],
        [],
    )  # marks are joined runs of ink, row by row (union-find; no numpy in the environment)

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for y in range(h):
        row = []
        for m in RUN.finditer(raw, y * w, (y + 1) * w):
            x0, x1 = m.start() - y * w, m.end() - y * w
            k = len(parent)
            parent.append(k)
            box.append([x0, y, x1, y + 1])
            row.append((x0, x1, k))
            for p0, p1, j in above:
                if p0 <= x1 and x0 <= p1:
                    u, v = find(j), find(k)
                    if u != v:
                        parent[v] = u
                        a, c = box[u], box[v]
                        box[u] = [min(a[0], c[0]), min(a[1], c[1]), max(a[2], c[2]), max(a[3], c[3])]
        above = row
        if len(parent) > RUNS_MAX:
            return 0
    n = 0
    for k in range(len(parent)):
        if find(k) != k:
            continue
        x0, y0, x1, y1 = box[k]
        W, H = x1 - x0, y1 - y0
        if MARK_H[0] <= H <= MARK_H[1] and MARK_W[0] <= W <= MARK_W[1]:
            n += max(1, round(W / H))
    return n
