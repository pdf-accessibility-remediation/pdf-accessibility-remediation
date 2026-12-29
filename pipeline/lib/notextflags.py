"""notextflags.py (#227, B1.1): which scanned pages without OCR text a person must look at one by one, and why.

The review page can mark a whole sheet of such pages as pictures at once ("Select all on this sheet"). Only pages with no sign of text may be marked that
way, and the server says which those are, each time: what the browser reports is never proof. A page with any reason here has to be selected by itself.

    flags(intake, digest, wo, pdf)   {page: [reason, …]} for every page intake left without text (lib/ocrpages.py dropped); [] for one with no sign

The AI's description of a picture is used here only to ask for more attention, never to approve anything."""

import collections, os, re
from lib import ocrpages as OP, pikeloops  # noqa: F401  (pikeloops: loops over a PDF's own lists)
import pikepdf

QUOTED = re.compile(
    r'[“"„«‘][^”"»’]*\w[^”"»’]*[”"»’]|\b(?:title[ds]?|reads?|reading|text|words?|letter(?:s|ing)|inscri\w+|caption\w*|label\w*|heading|printed|handwrit\w+|written|says|lists?|names?|spells?)\b',
    re.I,
)
CONTENTS = re.compile(r'^\W*(?:table of )?contents\W*$', re.I)
ENTRY = re.compile(r'^(.*\w.*?)[\s.·…]+(\d{1,4})\s*$')
FIRST, LAST = 'It is the first page of the PDF', 'It is the last page of the PDF'
NAMED = 'The contents list or a bookmark points to it'
NOT_COMPARED = 'The contents list and the bookmarks could not be compared with it'
CJK, CJK_UNKNOWN = (
    'Chinese, Japanese or Korean characters may be printed on it',
    'It was not checked for Chinese, Japanese or Korean characters',
)
QUOTES, NO_ALT = 'The description of its picture speaks of words', 'Its picture has no description yet'
READ, READ_UNKNOWN = 'OCR read something on it', 'How much OCR read on it is not known'


def _bare(t):
    return re.sub(r'\W+', '', str(t or '')).casefold()


def _contents(pdf, digest):
    """The PDF pages that the printed contents list names, from its lines ("PART 1. The Base 1"): their printed numbers are placed by the headings whose
    text the same list gives. The page after each is taken along: a part's title often stands on two pages."""
    from lib import pdfium_fix  # noqa: F401
    import pypdfium2 as pdfium

    first = {}
    for row in digest.get('page_map') or []:
        p, _, line = (str(row).split('|', 2) + ['', ''])[:3]
        if p.isdigit():
            first[int(p)] = line
    starts = [p for p, line in first.items() if CONTENTS.match(line)]
    if not starts:
        return set()
    doc = pdfium.PdfDocument(pdf)
    rows, seen = [], set()
    try:
        for p in starts:
            while p <= len(doc) and p not in seen:
                got = [
                    m
                    for l in doc[p - 1].get_textpage().get_text_range().splitlines()
                    for m in [ENTRY.match(l.strip())]
                    if m
                ]
                if len(got) < 3:
                    break
                seen.add(p)
                rows += [
                    (_bare(re.sub(r'^\W*(?:chapter|part)?\s*[\divxlc]+[.:)]\s+', '', m[1], flags=re.I)), int(m[2]))
                    for m in got
                ]
                p += 1
    finally:
        doc.close()
    at = collections.defaultdict(set)
    for h in digest.get('headings') or []:
        t, p = _heading(h)
        if t and p and p not in seen:
            at[_bare(t)].add(p)
    off = collections.Counter(
        p - n for t, n in rows if len(t) > 5 for h, ps in at.items() if t in h or len(h) > 5 and h in t for p in ps
    )
    if not off:
        return set() if not rows else None
    d = off.most_common(1)[0][0]
    return {n + d + k for _, n in rows for k in (0, 1)}


def _bookmarks(pdf):
    """The PDF pages that the PDF's own bookmarks lead to, read from the PDF: the digest lists none when they all have one level. The page after each is
    taken along, as in the contents list: a bookmark can lead to the page before a part's title. A bookmark without a page names none. None: there are bookmarks, and no page could be read from them."""
    from lib import pdfium_fix  # noqa: F401
    import pypdfium2 as pdfium

    with pikepdf.open(pdf) as p:
        there = '/First' in (p.Root.get('/Outlines') or {})
    if not there:
        return set()
    doc = pdfium.PdfDocument(pdf)
    try:
        at = [d.get_index() for b in doc.get_toc() for d in [b.get_dest()] if d]
    finally:
        doc.close()
    return {i + 1 + k for i in at if i is not None for k in (0, 1)} or None


def _heading(h):
    """(text, page) of a heading in the digest, which lists them as "obj|page|…|text" lines or as objects."""
    if isinstance(h, dict):
        return h.get('text'), h.get('page')
    if isinstance(h, (list, tuple)):
        ps = [x for x in h if isinstance(x, int) and not isinstance(x, bool)]
        ts = [x for x in h if isinstance(x, str)]
        return (max(ts, key=len) if ts else None), (ps[-1] if ps else None)
    xs = str(h).split('|')
    ps = [int(x) for x in xs if x.strip().isdigit()]
    return xs[-1], ps[-1] if ps else None


def flags(intake, digest, wo, pdf):
    pages = OP.dropped(intake)
    if not pages:
        return {}
    out = {p: [] for p in pages}
    n = (intake.get('original') or {}).get('pages') or 0
    ocr = intake.get('ocr') or {}
    probe = intake.get('cjk_probe') or {}
    kept = (ocr.get('no_text_kept') or {}).get('pages') or {}
    per = {x.get('page'): x for x in ocr.get('per_page') or [] if isinstance(x, dict)}
    digest = digest if isinstance(digest, dict) else {}
    wo = wo if isinstance(wo, dict) else {}
    there = bool(pdf) and os.path.isfile(pdf)
    try:
        got = _contents(pdf, digest) if digest and there else None
    except Exception:
        got = None
    try:
        marks = _bookmarks(pdf) if there else None
    except Exception:
        marks = None
    named = (
        {
            b[2] + k
            for b in digest.get('bookmarks') or []
            if isinstance(b, (list, tuple)) and len(b) > 2 and isinstance(b[2], int)
            for k in (0, 1)
        }
        | (got or set())
        | (marks or set())
    )
    alts = {x.get('obj'): x.get('alt') for x in wo.get('alt') or [] if isinstance(x, dict)}
    hidden = {x.get('obj') for x in (wo.get('artifacts') or {}).get('elements') or [] if isinstance(x, dict)}
    figures = collections.defaultdict(list)
    for f in digest.get('figures') or []:
        if isinstance(f, dict):
            figures[f.get('page')].append(f)
    for p, why in out.items():
        r = kept.get(str(p)) or {}
        if p == 1:
            why.append(FIRST)
        if p == n:
            why.append(LAST)
        if p in named:
            why.append(NAMED)
        elif got is None or marks is None:
            why.append(NOT_COMPARED)
        c = (
            r['cjk']
            if 'cjk' in r
            else (probe.get('cjk_characters') or {}).get(
                str(p), 0 if probe and probe.get('pages_checked') == probe.get('pages_to_ocr') is not None else None
            )
        )
        if c:
            why.append(CJK)
        elif c is None:
            why.append(CJK_UNKNOWN)
        said = [
            alts.get(f.get('obj')) or f.get('alt') or f.get('actual_text')
            for f in figures[p]
            if f.get('obj') not in hidden
        ]
        if not digest or any(not str(a or '').strip() for a in said):
            why.append(NO_ALT)
        if any(QUOTED.search(str(a or '')) for a in said):
            why.append(QUOTES)
        pieces = r.get('tokens', (per.get(p) or {}).get('tokens'))
        if pieces:
            why.append(READ)
        elif pieces is None:
            why.append(READ_UNKNOWN)
    return out
