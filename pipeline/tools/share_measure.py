"""share_measure.py: #215 part 1, measured. No model, no cost; reads only synthetic pages and the committed baseline intakes.

    python3 tools/share_measure.py OUT_DIR [--books ko-hanja-scan,romanization-ocr,ilokano]

Two questions, each answered on the synthetic OCRmyPDF-shaped page (tests/test_cjk_page_readings.cjk_layer, spaced: every
printed word's box known) and on the regression books' OCR layers (tests/baseline/<book>/_intake/intake.pdf):

1. Words the OCR missed (Patrick's answer 2): how often the OCR leaves a usable gap for them (lib/ocrgap's rule), and how
   far the word written there is from its print. A miss is made by taking a word out of the layer (its operator drawn
   empty, its place kept): the person's correction then holds it again, and apply.py writes it in the gap. Measured, per
   missed word: placed or not (and why not), its centre against the centre of the OCR's own box for it (the print, as
   the OCR found it), and whether pdfplumber and PDFium read it in its place; verify.py on each result. Also, on the
   layers as they are (nothing taken out), how many gaps between two words of a line would hold a three-letter word: the
   room the OCR leaves anyway.
2. A word rewritten into its own width, longer than the OCR's word (#224: no limit on how much longer): each word of the
   page lengthened to r times its letters (r = 1.5, 2, 3, 4, 6), and per r: (a) how far the word's end and the next word's
   start move (pdfplumber character boxes, points), (b) whether pdfplumber and PDFium read every word whole, (c)
   verify.py's text and pixel checks.

Output: OUT_DIR/measure.json and OUT_DIR/measure.md (the table for docs/review-ocr.md).
"""

import os, sys, json, subprocess, argparse, statistics, collections, re

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.join(PIPE, 'tests'))
from lib import pdfium_fix, pikeloops, plumb_fix, ocrgap  # noqa: F401,E402  plumb_fix before pdfplumber
import pikepdf, pdfplumber, pypdfium2  # noqa: E402

PY = sys.executable
RATIOS = (1.5, 2, 3, 4, 6)
SYN_LINES = [
    ['The', 'quick', 'brown', 'fox', 'jumps'],
    ['over', 'the', 'lazy', 'dog', 'and'],
    ['runs', 'far', 'away', 'from', 'home'],
    ['while', 'a', 'small', 'bird', 'sings'],
    ['in', 'the', 'old', 'green', 'tree'],
]


def run_apply(src, out, corr_json):
    env = dict(os.environ, VERAPDF='off', APPLY_OCR_CORRECTIONS=corr_json)
    wo = out + '.wo.json'
    json.dump({}, open(wo, 'w'))
    r = subprocess.run(
        [PY, os.path.join(PIPE, 'apply.py'), src, wo, out], cwd=PIPE, env=env, capture_output=True, text=True
    )
    if r.returncode:
        raise RuntimeError(r.stdout[-1500:] + r.stderr[-1500:])
    r = subprocess.run(
        [PY, os.path.join(PIPE, 'verify.py'), src, out], cwd=PIPE, env=env, capture_output=True, text=True
    )
    if r.returncode:
        raise RuntimeError(r.stdout[-1500:] + r.stderr[-1500:])
    return json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))


def page_words(path, swap=None):
    """{page: the OCR words in drawing order, each marked content's text split}: the words apply.py pairs a correction
    with. swap: {(page, MCID): text} put in place of a run's words."""
    runs = collections.OrderedDict()
    with pdfplumber.open(path) as p:
        n = len(p.pages)
        for k, pg in enumerate(p.pages, 1):
            for c in pg.chars:
                if c.get('mcid') is not None and c.get('tag') != 'Artifact':
                    runs.setdefault((k, c['mcid']), []).append(c['text'])
    out = {k: [] for k in range(1, n + 1)}
    for (k, m), t in runs.items():
        out[k] += ((swap or {}).get((k, m)) or ''.join(t)).split()
    return {k: ' '.join(v) for k, v in out.items()}


def chars_by_mcid(path):
    out = collections.defaultdict(list)
    with pdfplumber.open(path) as p:
        for n, pg in enumerate(p.pages, 1):
            for c in pg.chars:
                if c.get('mcid') is not None:
                    out[(n, 'form' if c.get('mcs') is not None else 'page', c['mcid'])].append(
                        c
                    )  # object numbers change on save
    return out


def pdfium_text(path):
    d = pypdfium2.PdfDocument(path)
    try:
        return [d[i].get_textpage().get_text_range() for i in range(len(d))]
    finally:
        d.close()


def centre(cs):
    cs = [c for c in cs if c['text'].strip()]
    if not cs:
        return None
    return (
        (min(c['x0'] for c in cs) + max(c['x1'] for c in cs)) / 2,
        (min(c['top'] for c in cs) + max(c['bottom'] for c in cs)) / 2,
    )


def words_of_layer(path):
    """[(page, form key, [(instruction index, MCID), …] per BT)] for each OCR form's text objects."""
    out = []
    with pikepdf.open(path) as p:
        for n, pg in enumerate(p.pages, 1):
            for k, x in (pg.Resources.get('/XObject') or {}).items():
                if x.get('/Subtype') != '/Form':
                    continue
                ins = list(pikepdf.parse_content_stream(x))
                line, mc = None, []
                for i, it in enumerate(ins):
                    op = str(it.operator)
                    if op == 'BT':
                        line = []
                    elif op == 'ET' and line is not None:
                        out.append((n, str(k), line))
                        line = None
                    elif op == 'BDC' and '/MCID' in it.operands[1]:
                        mc.append(int(it.operands[1].MCID))
                    elif op == 'EMC' and mc:
                        mc.pop()
                    elif op == 'Tj' and line is not None and mc:
                        line.append((i, mc[-1]))
    return out


def knock_out(src, dst, picks):
    """Copy src with each picked (page, form key, instruction index) Tj drawn empty: the OCR missed that word."""
    with pikepdf.open(src) as p:
        by = collections.defaultdict(set)
        for n, k, i in picks:
            by[(n, k)].add(i)
        for (n, k), idx in by.items():
            x = p.pages[n - 1].Resources.XObject[k]
            ins = list(pikepdf.parse_content_stream(x))
            for i in idx:
                ins[i] = pikepdf.ContentStreamInstruction([pikepdf.String(b'')], pikepdf.Operator('Tj'))
            x.write(pikepdf.unparse_content_stream(ins))
        p.save(dst)


def corr_file(path, items):
    json.dump({'review': {'ocr_corrections': items}}, open(path, 'w'))
    return path


def measure_missed(name, src, out_dir, rounds, truth=None):
    """Knock out, in each round, one inner word per line (the k-th, k = 1 …), put each back by a correction, and measure.
    truth: the page's printed words in order, where the layer itself has real misses (the scan): a knocked-out word whose
    word before is not printed right before it sits beside a real miss, and its gap holds both (marked, kept apart)."""
    pairs = set(zip(truth, truth[1:])) if truth else None
    lines = [(n, k, L) for n, k, L in words_of_layer(src) if len(L) >= 3]
    full = page_words(src)
    orig = chars_by_mcid(src)
    rows, results = [], []
    for k in range(1, rounds + 1):
        picks = [(n, fk, L[k][0], L[k - 1][1], L[k][1], L[k + 1][1]) for n, fk, L in lines if k < len(L) - 1]
        if not picks:
            break
        dst = os.path.join(out_dir, f'{name}_miss{k}.pdf')
        knock_out(src, dst, [(n, fk, i) for n, fk, i, _a, _m, _x in picks])
        base = page_words(dst)
        items = [{'page': p, 'text': full[p], 'base': base[p]} for p in sorted(full) if full[p] != base[p]]
        out = os.path.join(out_dir, f'{name}_miss{k}_out.pdf')
        log, v = run_apply(dst, out, corr_file(out + '.corr.json', items))
        res = chars_by_mcid(out)
        txt = pdfium_text(out)
        no_gap = collections.Counter()
        for pg in (log.get('ocr_corrections') or {}).get('pages') or []:
            for why, c in (pg.get('no_gap') or {}).items():
                no_gap[why] += c
        results.append(
            {
                'round': k,
                'missed': len(picks),
                'verify_text_pages_changed': v['text_pages_changed'],
                'verify_pixel_pages': v['pixel_pages_differing'],
                'added': v.get('ocr_text_added'),
                'in_gaps': sum(pg.get('missed_in_gaps', 0) for pg in log['ocr_corrections']['pages']),
                'off_print': sum(pg.get('missed_off_print', 0) for pg in log['ocr_corrections']['pages']),
                'spoken': sum(pg.get('spans', 0) for pg in log['ocr_corrections']['pages']),
                'no_gap': dict(no_gap),
            }
        )
        gapped = collections.Counter(
            (pg['page'], a_, w_) for pg in log['ocr_corrections']['pages'] for a_, w_ in pg.get('missed_words') or []
        )
        for n, fk, i, anchor, miss, after in picks:
            key, akey = (n, 'form', miss), (n, 'form', anchor)
            n_text = ''.join(c['text'] for c in orig.get((n, 'form', after), [])).strip()
            if key not in orig or akey not in orig:
                continue
            printed = orig[key]
            a_orig = orig[akey]
            word = ''.join(c['text'] for c in printed).strip()
            a_text = ''.join(c['text'] for c in a_orig).strip()
            placed = bool(gapped[(n, a_text, word)])
            if placed:
                gapped[(n, a_text, word)] -= 1
            got = res.get(akey, [])[len(a_orig) :] if placed else []
            cp, cq = centre(printed), centre(got)
            dist = ((cp[0] - cq[0]) ** 2 + (cp[1] - cq[1]) ** 2) ** 0.5 if cp and cq else None
            flat = re.sub(r'\s', '', txt[n - 1])
            rows.append(
                {
                    'round': k,
                    'page': n,
                    'word': word,
                    'after': a_text,
                    'placed': placed,
                    **(
                        {'beside_a_real_miss': (a_text, word) not in pairs or (word, n_text) not in pairs}
                        if pairs is not None
                        else {}
                    ),
                    'plumber_reads_it': ''.join(c['text'] for c in got).strip() == word if placed else None,
                    'pdfium_reads_in_place': (a_text + word).replace(' ', '') in flat,
                    'centre_distance_pt': round(dist, 2) if dist is not None else None,
                    'size_pt': round(statistics.median([c['size'] for c in printed]), 2) if printed else None,
                }
            )
    return rows, results


def natural_gaps(src):
    """On the layer as it is: per gap between two words of one text object, whether a three-letter Latin word (3 × 500
    thousandths of an em, at the line's scaling) would fit by lib/ocrgap's rule."""
    fit, total = 0, 0
    with pikepdf.open(src) as p:
        for pg in p.pages:
            for _k, x in (pg.Resources.get('/XObject') or {}).items():
                if x.get('/Subtype') != '/Form':
                    continue
                fonts = {str(n): f for n, f in ((x.get('/Resources') or {}).get('/Font') or {}).items()}
                maps = {}

                def width(font, b):
                    wid = maps.get(font.objgen)
                    if wid is None:
                        wid = {}
                        d = font.get('/DescendantFonts')
                        if not d:
                            return None
                        W = list(d[0].get('/W') or [])
                        i = 0
                        while i < len(W):
                            a = int(W[i])
                            if isinstance(W[i + 1], pikepdf.Array):
                                for j, w in enumerate(W[i + 1]):
                                    wid[a + j] = float(w)
                                i += 2
                            else:
                                for c in range(a, int(W[i + 1]) + 1):
                                    wid[c] = float(W[i + 2])
                                i += 3
                        wid['dw'] = float(d[0].get('/DW', 1000))
                        maps[font.objgen] = wid
                    if len(b) % 2:
                        return None
                    cs = [int.from_bytes(b[k : k + 2], 'big') for k in range(0, len(b), 2)]
                    return sum(wid.get(c, wid['dw']) for c in cs), len(cs)

                ins = list(pikepdf.parse_content_stream(x))
                lay = ocrgap.layout(ins, fonts, width)
                idx = sorted(lay)
                for a, b in zip(idx, idx[1:]):
                    if lay[a]['bt'] != lay[b]['bt'] or lay[a]['x1'] is None:
                        continue
                    total += 1
                    g, _why = ocrgap.gap(lay, a, b, 3 * 500.0)
                    fit += bool(g)
    return fit, total


def font_shape(src):
    """The OCR text's fonts, and whether they have OCRmyPDF's shape: the only layers whose font widths this tool reads
    (apply.py corrects the others too, in the hidden font: lib/hidfont.py)."""
    shapes = collections.Counter()
    with pikepdf.open(src) as p:
        for pg in p.pages:
            seen = []
            for res in [pg.get('/Resources')] + [
                x.get('/Resources')
                for x in ((pg.get('/Resources') or {}).get('/XObject') or {}).values()
                if x.get('/Subtype') == '/Form'
            ]:
                for f in ((res or {}).get('/Font') or {}).values():
                    seen.append(f)
            for f in seen:
                d = f.get('/DescendantFonts')
                tu = f.get('/ToUnicode')
                src_ = tu.read_bytes().decode('latin-1') if isinstance(tu, pikepdf.Stream) else ''
                ok = (
                    str(f.get('/Subtype')) == '/Type0'
                    and str(f.get('/Encoding')) == '/Identity-H'
                    and d is not None
                    and isinstance(d[0].get('/CIDToGIDMap'), pikepdf.Stream)
                    and 'bfrange' not in src_
                    and 'beginbfchar' in src_
                )
                shapes[(str(f.get('/Subtype')), re.sub(r'^/[A-Z]{6}\+', '/', str(f.get('/BaseFont'))), ok)] += 1
    return shapes


def lengthened(word, r):
    """The word's letters made r times as many (its own letters repeated): a longer reading of the same OCR word."""
    core = word.strip()
    n = max(len(core) + 1, round(len(core) * r))
    return (core * (n // max(1, len(core)) + 1))[:n]


def far_end(cs, letters=True):
    """Where the word ends along its line: its last letter's end (letters), or its last character's, space included."""
    cs = [c for c in cs if c['text'].strip()] if letters else list(cs)
    return max(c['x1'] for c in cs) if cs[0].get('upright', True) else max(c['bottom'] for c in cs)


def measure_ratio(name, src, out_dir):
    """The first word of each line lengthened to r times; (a) (b) (c) per r."""
    lines = [(n, k, L) for n, k, L in words_of_layer(src) if len(L) >= 2]
    full = page_words(src)
    orig = chars_by_mcid(src)
    key_of = {(kk[0], kk[2]): kk for kk in orig if kk[1] == 'form'}
    out = {}
    for r in RATIOS:
        swap, changed = {}, []
        for n, fk, L in lines:
            key, nk = key_of.get((n, L[0][1])), key_of.get((n, L[1][1]))
            if key is None:
                continue
            w = ''.join(c['text'] for c in orig[key]).strip()
            if not w or ' ' in w:
                continue
            longer = lengthened(w, r)
            swap[(n, L[0][1])] = longer
            changed.append((n, key, nk, w, longer))
        new_text = page_words(src, swap)
        items = [{'page': p, 'text': new_text[p], 'base': full[p]} for p in sorted(full) if new_text[p] != full[p]]
        o = os.path.join(out_dir, f'{name}_r{r}.pdf')
        log, v = run_apply(src, o, corr_file(o + '.corr.json', items))
        res = chars_by_mcid(o)
        txt = [re.sub(r'\s', '', t) for t in pdfium_text(o)]
        end, box, nxt, plumber_ok, pdfium_ok = [], [], [], 0, 0
        for n, key, nk, w, longer in changed:
            a, b = orig[key], res.get(key, [])
            if not b or not any(c['text'].strip() for c in b):
                continue
            end.append(abs(far_end(a) - far_end(b)))
            box.append(abs(far_end(a, False) - far_end(b, False)))
            if nk and res.get(nk):
                nxt.append(abs(orig[nk][0]['x0'] - res[nk][0]['x0']) + abs(orig[nk][0]['top'] - res[nk][0]['top']))
            plumber_ok += ''.join(c['text'] for c in b).strip() == longer
            pdfium_ok += longer in txt[n - 1]
        rw = sum(pg.get('rewritten', 0) for pg in log['ocr_corrections']['pages'])
        out[str(r)] = {
            'words': len(changed),
            'rewritten': rw,
            'end_shift_max_pt': round(max(end), 3) if end else None,
            'box_end_shift_max_pt': round(max(box), 3) if box else None,
            'next_word_shift_max_pt': round(max(nxt), 3) if nxt else None,
            'plumber_reads_whole': plumber_ok,
            'pdfium_reads_whole': pdfium_ok,
            'verify_text_pages_changed': v['text_pages_changed'],
            'verify_pixel_pages': v['pixel_pages_differing'],
        }
    return out


SCAN_LINES = [
    ('The', 'old', 'house', 'stood', 'near', 'the', 'quiet', 'river', 'bank'),
    ('where', 'children', 'played', 'every', 'summer', 'afternoon', 'until', 'dark'),
    ('Their', 'mother', 'called', 'them', 'home', 'for', 'a', 'simple', 'meal'),
    ('of', 'fish', 'and', 'rice', 'cooked', 'over', 'an', 'open', 'fire'),
    ('Later', 'they', 'sang', 'songs', 'their', 'grandparents', 'had', 'taught', 'them'),
]
SCAN_FAINT = {(0, 4), (1, 3), (2, 5), (3, 2), (4, 3), (1, 6), (3, 6)}  # printed so faint that Tesseract misses them
SCAN_FONT = '/System/Library/Fonts/Supplemental/Times New Roman.ttf'


def scan_layer(out_dir):
    """A synthetic scanned page (Latin text at 300 dpi, some words printed faint) OCR'd by the installed OCRmyPDF, its
    layer then tagged as intake tags one (each word its own marked content, a P per line). -> (path, {word: printed box
    in points [x0, top, x1, bottom]} for each faint word), or (None, why)."""
    import shutil
    from PIL import Image, ImageDraw, ImageFont

    if not shutil.which('ocrmypdf') or not os.path.exists(SCAN_FONT):
        return None, 'OCRmyPDF or the font is not installed'
    dpi = 300
    im = Image.new('L', (int(8.5 * dpi), 4 * dpi), 255)
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(SCAN_FONT, 48)
    boxes = {}
    for n, L in enumerate(SCAN_LINES):
        x, y = 150, 150 + n * 110
        for k, w in enumerate(L):
            d.text((x, y), w, fill=242 if (n, k) in SCAN_FAINT else 0, font=f)
            if (n, k) in SCAN_FAINT:
                b = d.textbbox((x, y), w, font=f)
                boxes[(n, k)] = [v / dpi * 72 for v in b]
            x += d.textlength(w + ' ', font=f)
    scan, ocr, tagged = (os.path.join(out_dir, f'scan_{s}.pdf') for s in ('image', 'ocr', 'tagged'))
    im.save(scan, resolution=dpi)
    r = subprocess.run(
        ['ocrmypdf', '--output-type', 'pdf', '-l', 'eng', '--optimize', '0', scan, ocr], capture_output=True, text=True
    )
    if r.returncode:
        return None, 'OCRmyPDF failed: ' + r.stderr[-300:]
    with pikepdf.open(ocr) as p:
        pg = p.pages[0]
        k = 0
        mcrs = []
        root = p.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
        doc = p.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
        paras, parent = [], []
        for _name, x in pg.Resources.XObject.items():
            if x.get('/Subtype') != '/Form':
                continue
            out = []
            for it in pikepdf.parse_content_stream(x):
                if str(it.operator) == 'BT':
                    paras.append(
                        p.make_indirect(
                            pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg.obj)
                        )
                    )
                    paras[-1].K = pikepdf.Array()
                if str(it.operator) == 'Tj':
                    out.append(
                        pikepdf.ContentStreamInstruction(
                            [pikepdf.Name.P, pikepdf.Dictionary(MCID=k)], pikepdf.Operator('BDC')
                        )
                    )
                    out.append(it)
                    out.append(pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')))
                    paras[-1].K.append(pikepdf.Dictionary(Type=pikepdf.Name.MCR, MCID=k, Pg=pg.obj, Stm=x))
                    parent.append(paras[-1])
                    k += 1
                else:
                    out.append(it)
            x.write(pikepdf.unparse_content_stream(out))
            x.StructParents = 1
        doc.K = pikepdf.Array(paras)
        root.K = pikepdf.Array([doc])
        root.ParentTree = p.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array([1, pikepdf.Array(parent)])))
        root.ParentTreeNextKey = 2
        pg.obj.StructParents = 0
        p.Root.StructTreeRoot = root
        p.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
        p.Root.Lang = pikepdf.String('en')
        p.save(tagged)
    return tagged, {f'{n}:{k}': b for (n, k), b in boxes.items()}


def measure_true_misses(src, boxes, out_dir):
    """The scan's faint words, which the OCR really missed: the person's text puts them back; where each lands."""
    truth = ' '.join(' '.join(L) for L in SCAN_LINES)
    o = os.path.join(out_dir, 'scan_true_out.pdf')
    log, v = run_apply(src, o, corr_file(o + '.corr.json', [{'page': 1, 'text': truth, 'base': page_words(src)[1]}]))
    pg = log['ocr_corrections']['pages'][0]
    res = chars_by_mcid(o)
    orig = chars_by_mcid(src)
    rows = []
    gapped = {w for _a, ws in pg.get('missed_words') or [] for w in ws.split()}
    for key, b in boxes.items():
        n, k = map(int, key.split(':'))
        word = SCAN_LINES[n][k]
        got = None
        for mk, cs in res.items():  # the added characters: past the run's own, on this word's line
            extra = cs[len(orig.get(mk, [])) :]
            t = ''.join(c['text'] for c in extra)
            if word in t.split():
                at = t.split().index(word)
                pieces = t.split()
                start = len(' '.join(pieces[:at])) + (1 if at else 0)
                got = [c for c in extra[start : start + len(word)]]
                if abs(centre(got)[1] - (b[1] + b[3]) / 2) < 6:
                    break
                got = None
        cq = centre(got) if got else None
        dist = ((cq[0] - (b[0] + b[2]) / 2) ** 2 + (cq[1] - (b[1] + b[3]) / 2) ** 2) ** 0.5 if cq else None
        rows.append(
            {
                'word': word,
                'line': n + 1,
                'in_gap': word in gapped,
                'centre_distance_pt': round(dist, 2) if dist is not None else None,
                'horizontal_pt': round(cq[0] - (b[0] + b[2]) / 2, 2) if cq else None,
                'size_pt': round(b[3] - b[1], 1),
            }
        )
    return {
        'log': {
            k: pg.get(k)
            for k in (
                'missed_in_gaps',
                'missed_words',
                'missed_off_print',
                'off_print_words',
                'no_gap',
                'changes',
                'rewritten',
                'spans',
            )
        },
        'verify': {
            k: v.get(k) for k in ('text_pages_changed', 'pixel_pages_differing', 'ocr_text_rewritten', 'ocr_text_added')
        },
        'pdfium': pdfium_text(o)[0],
        'words': rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--books', default='ko-hanja-scan,romanization-ocr,ilokano')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    from test_cjk_page_readings import cjk_layer

    report = {'rule': {'GAP_MIN': ocrgap.GAP_MIN, 'GAP_MAX': ocrgap.GAP_MAX}, 'layers': {}}
    syn = cjk_layer(os.path.join(a.out, 'synthetic.pdf'), lines=SYN_LINES, spaced=True)
    layers = [('synthetic', syn)]
    scan, boxes = scan_layer(a.out)
    if scan:
        layers.append(('scan (OCRmyPDF)', scan))
        report['true_misses'] = measure_true_misses(scan, boxes, a.out)
    else:
        report['scan'] = boxes
    layers += [
        (b, os.path.join(PIPE, 'tests', 'baseline', b, '_intake', 'intake.pdf')) for b in a.books.split(',') if b
    ]
    for name, src in layers:
        shapes = font_shape(src)
        entry = {'fonts': [{'font': k[1], 'type': k[0], 'writable': k[2], 'count': v} for k, v in shapes.items()]}
        if not any(k[2] for k in shapes):
            entry['writable'] = False
            report['layers'][name] = entry
            print(name, "not measured: another program's layer")
            continue
        entry['writable'] = True
        fit, total = natural_gaps(src)
        entry['natural_gaps'] = {'gaps': total, 'hold_a_3_letter_word': fit}
        rows, rounds = measure_missed(
            name, src, a.out, rounds=6, truth=[w for L in SCAN_LINES for w in L] if src == scan else None
        )
        entry['missed'] = {'rounds': rounds, 'words': rows}
        entry['ratio'] = measure_ratio(name, src, a.out)
        report['layers'][name] = entry
        print(name, 'done')
    json.dump(report, open(os.path.join(a.out, 'measure.json'), 'w'), indent=1, ensure_ascii=False)
    md = [
        '| layer | missed words | placed in a gap | read in place (pdfplumber / PDFium) | centre to print, median / max (pt) | no gap: why |',
        '|---|---|---|---|---|---|',
    ]
    for name, e in report['layers'].items():
        if not e.get('writable'):
            md.append(
                f'| {name} | (not measured, a layer from another program: {", ".join(sorted({f["type"] + " " + f["font"] for f in e["fonts"]}))}) | | | | |'
            )
            continue
        beside = [w for w in e['missed']['words'] if w.get('beside_a_real_miss')]
        ws = [w for w in e['missed']['words'] if not w.get('beside_a_real_miss')]
        placed = [w for w in ws if w['placed']]
        if beside:
            md.append(
                f'| {name}, beside a word the OCR really missed (its gap holds both) | {len(beside)} | {sum(w["placed"] for w in beside)} | | '
                f'{round(statistics.median([w["centre_distance_pt"] for w in beside if w["centre_distance_pt"] is not None]), 2)} / '
                f'{round(max(w["centre_distance_pt"] for w in beside if w["centre_distance_pt"] is not None), 2)} | |'
            )
        ds = [w['centre_distance_pt'] for w in placed if w['centre_distance_pt'] is not None]
        why = collections.Counter()
        for r in e['missed']['rounds']:
            why.update(r['no_gap'])
        md.append(
            f'| {name} | {len(ws)} | {len(placed)} | {sum(w["plumber_reads_it"] for w in placed)} / {sum(w["pdfium_reads_in_place"] for w in placed)} | '
            f'{round(statistics.median(ds), 2) if ds else "-"} / {round(max(ds), 2) if ds else "-"} | {", ".join(f"{k} {v}" for k, v in why.items()) or "-"} |'
        )
    md += [
        '',
        '| layer | r | words | rewritten | last letter end moved, max (pt) | word end with its space moved, max (pt) | next word moved, max (pt) | read whole (pdfplumber / PDFium) | verify (text, pixels) |',
        '|---|---|---|---|---|---|---|---|---|',
    ]
    for name, e in report['layers'].items():
        for r, x in (e.get('ratio') or {}).items():
            md.append(
                f'| {name} | {r} | {x["words"]} | {x["rewritten"]} | {x["end_shift_max_pt"]} | {x["box_end_shift_max_pt"]} | {x["next_word_shift_max_pt"]} | '
                f'{x["plumber_reads_whole"]} / {x["pdfium_reads_whole"]} | {x["verify_text_pages_changed"] or "ok"}, {x["verify_pixel_pages"] or "ok"} |'
            )
    tm = report.get('true_misses')
    if tm:
        md += [
            '',
            '| word the OCR really missed (scan) | line | in a gap | centre to print (pt) | along the line (pt) |',
            '|---|---|---|---|---|',
        ]
        for w in tm['words']:
            md.append(
                f'| {w["word"]} | {w["line"]} | {w["in_gap"]} | {w["centre_distance_pt"]} | {w["horizontal_pt"]} |'
            )
        md += [
            '',
            f'verify: {tm["verify"]}',
            '',
            'PDFium reads: ' + ' / '.join(l.strip() for l in tm['pdfium'].splitlines()),
        ]
    md += ['', '| layer | gaps between two words | would hold a 3-letter word |', '|---|---|---|']
    for name, e in report['layers'].items():
        if e.get('natural_gaps'):
            md.append(f'| {name} | {e["natural_gaps"]["gaps"]} | {e["natural_gaps"]["hold_a_3_letter_word"]} |')
    open(os.path.join(a.out, 'measure.md'), 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
