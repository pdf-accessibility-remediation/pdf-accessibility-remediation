"""dictlayout.py: entry-start headword and column-layout detection for dictionaries (#162).
Local only (pdfplumber): no model, no network.

    dictlayout.entries(pdf_path, pages=None)  -> (headwords_by_page, stats)
    dictlayout.sample_layout(pdf_path, n=16)  -> stats over a sample of body pages (fast dictionary detection)

An entry starts on a line whose first word sits at the column's left margin (the column's leftmost
line-start cluster with enough lines) and either is set in a bold face (style mode: the whole bold
run at the line start counts as the headword) or, when the line starts in a regular face, is simply
the first word of that line (position mode). Two columns are detected by a near-empty vertical
gutter in the middle 35–65% of the page.
"""

import re, collections
from lib import plumb_fix  # noqa: F401
import pdfplumber

BOLD = re.compile(r'Bold|Black|Heavy|Semibold|Demi|-Bd|Bd$|BdIt', re.I)


def _norm(t):
    return re.sub(r'^[^\w]+|[^\w]+$', '', str(t or ''), flags=re.U).lower()


def _clusters(vals, gap=1.6):
    vals = sorted(vals)
    out = []
    for v in vals:
        if out and v - out[-1][-1] <= gap:
            out[-1].append(v)
        else:
            out.append([v])
    return [(sum(c) / len(c), len(c)) for c in out]


def _page_lines(pg):
    ws = pg.extract_words(extra_attrs=['fontname', 'size'], keep_blank_chars=False)
    if len(ws) < 12:
        return [], None
    ws.sort(key=lambda w: w['top'])
    lines = []
    for w in ws:
        sz = float(w.get('size') or 10.0)
        for L in lines[-6:]:
            if abs(L['top'] - w['top']) <= 0.45 * sz:
                L['w'].append(w)
                break
        else:
            lines.append({'top': w['top'], 'w': [w]})
    width = int(pg.width) + 2
    cov = [0] * width
    for L in lines:
        xs = set()
        for w in L['w']:
            x0 = max(0, int(w['x0']))
            x1 = min(width - 1, int(w['x1']))
            for x in range(x0, x1 + 1):
                xs.add(x)
        for x in xs:
            cov[x] += 1
    n = len(lines)
    lo, hi = int(pg.width * 0.35), int(pg.width * 0.65)
    best = (0, 0)
    cur = None
    for x in range(lo, hi):
        if cov[x] <= 0.06 * n:
            if cur is None:
                cur = x
            if x - cur + 1 > best[0]:
                best = (x - cur + 1, cur)
        else:
            cur = None
    split = best[1] + best[0] / 2 if best[0] >= 2 else None
    return lines, split


def _extract_page(pg):
    """Return (headwords, is_two_col, has_hanging_margin) for one pdfplumber page."""
    lines, split = _page_lines(pg)
    if not lines:
        return [], False, False
    segs = []
    for L in lines:
        ws = sorted(L['w'], key=lambda w: w['x0'])
        if split is None:
            parts = [(0, ws)]
        else:
            a = [w for w in ws if (w['x0'] + w['x1']) / 2 < split]
            b = [w for w in ws if (w['x0'] + w['x1']) / 2 >= split]
            parts = [(0, a), (1, b)]
        for c, p in parts:
            if p:
                segs.append((c, p[0]['x0'], p))
    if not segs:
        return [], False, False
    hw = []
    hanging = False
    for c in {s[0] for s in segs}:
        S = [s for s in segs if s[0] == c]
        cl = [x for x in _clusters([s[1] for s in S]) if x[1] >= max(3, 0.1 * len(S))]
        if not cl:
            continue
        m = cl[0][0]
        if len(cl) >= 2 and cl[1][0] - m >= 4.0:
            hanging = True
        for s in S:
            if abs(s[1] - m) > 1.8:
                continue
            first = s[2][0]
            bold = BOLD.search(first.get('fontname') or '') is not None
            run = []
            if bold:
                for w in s[2]:
                    if BOLD.search(w.get('fontname') or ''):
                        run.append(w)
                    else:
                        break
            words_norm = [x for x in (_norm(w['text']) for w in (run if bold else [first])) if x]
            if words_norm:
                hw.append({'bold': bold, 'words': words_norm})
    return hw, split is not None, hanging


def entries(pdf_path, pages=None):
    """Read entry-start headwords from pdf_path for the given 1-based page numbers (None: every page).
    Returns (headwords_by_page {pno: set(lower_word)}, stats)."""
    hw_set = {}
    stats = collections.Counter()
    with pdfplumber.open(pdf_path) as pl:
        total = len(pl.pages)
        pnos = sorted({p for p in pages if 1 <= p <= total}) if pages is not None else list(range(1, total + 1))
        for pno in pnos:
            pg = pl.pages[pno - 1]
            try:
                hw, two_col, hanging = _extract_page(pg)
            except Exception:
                stats['page_error'] += 1
                continue
            finally:
                try:
                    pg.close()
                except Exception:
                    pass  # best-effort page resource release; pdfplumber closes on exit
            if not hw and not two_col:
                continue
            stats['pages'] += 1
            stats['two_col'] += int(two_col)
            stats['hanging'] += int(hanging)
            stats['entry_lines'] += len(hw)
            stats['bold_entry_lines'] += sum(1 for h in hw if h['bold'])
            ws = set()
            for h in hw:
                ws.update(h['words'])
            if ws:
                hw_set[pno] = ws
    return hw_set, dict(stats)


def sample_layout(pdf_path, n=16):
    """Inspect up to n evenly spaced interior pages of pdf_path for dictionary layout signals.
    Returns stats dict (fast: milliseconds to ~1 s on a 600-page PDF)."""
    with pdfplumber.open(pdf_path) as pl:
        total = len(pl.pages)
    if total <= 0:
        return {'pages': 0, 'two_col': 0, 'hanging': 0, 'entry_lines': 0, 'bold_entry_lines': 0}
    lo = min(total, max(1, int(total * 0.12)))
    hi = max(lo, int(total * 0.88))
    span = hi - lo + 1
    if span <= n:
        pick = list(range(lo, hi + 1))
    else:
        pick = [lo + int(round(i * (span - 1) / (n - 1))) for i in range(n)]
    _, st = entries(pdf_path, pages=pick)
    st['sampled'] = len(pick)
    return st
