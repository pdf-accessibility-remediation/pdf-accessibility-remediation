"""apply_paths.py: untagged lines and boxes that carry no content become decoration (Artifact), and nothing else does."""

import collections
from typing import Any

import pikepdf

from lib import plpages, tagfix
from lib.apply_run import ApplyRun, ok
from lib.apply_tree import _parsed

PAINT_OPS = {'S', 's', 'f', 'F', 'f*', 'B', 'B*', 'b', 'b*'}
PATH_OPS = {'m', 'l', 'c', 'v', 'y', 're', 'h', 'W', 'W*'}
STROKES, FILLS = {'S', 's', 'B', 'B*', 'b', 'b*'}, {'f', 'F', 'f*', 'B', 'B*', 'b', 'b*'}
PATH_LEAVE = {  # why an untagged path was left alone, in the order the tests run
    'rotated': 'page is rotated: positions not checked',
    'props': 'inside marked content that carries properties (ActualText, optional content)',
    'pattern': 'painted with a pattern (a pattern can draw text or images)',
    'annot': 'overlaps a link or other annotation',
    'drawing': 'part of an untagged drawing (touches untagged text or images): a person should tag it as a Figure with alt text',
    'tagged': 'in a shared form that is also drawn inside tagged content',
}


def _mul(a, b):
    return [
        a[0] * b[0] + a[1] * b[2],
        a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2],
        a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4],
        a[4] * b[1] + a[5] * b[3] + b[5],
    ]


def _pt(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _touch(b, boxes, pad=1.0):
    return any(b[0] - pad < x1 and x0 < b[2] + pad and b[1] - pad < y1 and y0 < b[3] + pad for x0, y0, x1, y1 in boxes)


def _page_boxes(run: ApplyRun, pno: int) -> dict[str, Any]:
    """Where a page's untagged text and images, its tagged text and its annotations stand, for the paths drawn on it."""
    page = run.pages[pno - 1]
    mb = [float(v) for v in page.mediabox]
    pc = run.PL.pages[pno - 1]

    def place(c):  # from the sheet's lower left corner, as the paths and annotations below
        b = plpages.in_pdf(pc, c['x0'], c['top'], c['x1'], c['bottom'])
        return b[0] - mb[0], b[1] - mb[1], b[2] - mb[0], b[3] - mb[1]

    free = [c for c in pc.chars if c.get('mcid') is None and c.get('tag') != 'Artifact']
    free += [i for i in pc.images if i.get('mcid') is None and i.get('tag') != 'Artifact']
    boxes = [place(c) for c in free]
    tagged = [place(c) for c in pc.chars if c.get('mcid') is not None]
    annots = []
    for a in page.obj.get('/Annots') or []:
        if isinstance(a, pikepdf.Dictionary) and '/Rect' in a:
            r = [float(v) for v in a.Rect]
            annots.append(
                (min(r[0], r[2]) - mb[0], min(r[1], r[3]) - mb[1], max(r[0], r[2]) - mb[0], max(r[1], r[3]) - mb[1])
            )
    return {
        'boxes': boxes,
        'tagged': tagged,
        'annots': annots,
        'rotated': pc.rotation != 0,
        'ctm': [1, 0, 0, 1, -mb[0], -mb[1]],
        'thin': [],
    }


def _underline(b: tuple, tagged: list[tuple]) -> bool:
    """A thin horizontal stroke sitting under one run of tagged text, no wider than the text: listed for a person,
    because an underline can carry meaning (emphasis, a sound in a romanization)."""
    if b[3] - b[1] > 1.5 or b[2] - b[0] < 2:
        return False
    above = sorted(
        (t for t in tagged if t[0] < b[2] and b[0] < t[2] and t[1] - 3 <= b[3] <= t[1] + 0.4 * (t[3] - t[1])),
        key=lambda t: t[0],
    )
    if not above:
        return False
    if any(y[0] - x[2] > 6 for x, y in zip(above, above[1:])):
        return False
    covered = sum(max(0, min(b[2], t[2]) - max(b[0], t[0])) for t in above)
    return above[0][0] - 3 <= b[0] and b[2] <= above[-1][2] + 3 and covered >= 0.6 * (b[2] - b[0])


def fix_paths(run: ApplyRun):
    """A vector path (a rule, border, box or line) drawn outside any tag and outside any artifact is marked as decoration
    when nothing ties it to content: it is not inside marked content that carries properties, it is not painted with a
    pattern, it does not overlap an annotation, and it does not touch untagged text or untagged images on its page (that
    would make it part of an untagged drawing, which needs a Figure tag instead). A path in a shared form XObject is
    changed only if it qualifies everywhere the form is drawn; the form is edited once."""
    parsed, streams, rec, spans, under = {}, {}, collections.defaultdict(list), {}, collections.defaultdict(int)

    def instrs(key, stream):
        if key not in parsed:
            parsed[key] = _parsed(run, stream)
            streams[key] = stream
        return parsed[key]

    def scan(key, stream, ctm, pno, res, outer, ctx, depth=0):
        if depth > 12:
            return
        stack, gs, m, fpat, spat, start, pts = [], [], ctm, False, False, None, []
        xo = (res or {}).get('/XObject') or {}
        for i, ins in enumerate(instrs(key, stream)):
            op, ops = str(ins.operator), ins.operands
            if start is not None and op not in PATH_OPS and op not in PAINT_OPS and op != 'n':
                start, pts = None, []  # something other than path building inside a path: leave that path alone
            if op in ('BDC', 'BMC'):
                # named too (H1)
                props = (tagfix.bdc_props(ops, res) or (ops[1] if len(ops) > 1 else None)) if op == 'BDC' else None
                stack.append(
                    'art'
                    if str(ops[0]) == '/Artifact'
                    else 'mc'
                    if isinstance(props, pikepdf.Dictionary) and '/MCID' in props
                    else 'props'
                    if props is not None
                    else 'plain'
                )
                continue
            if op == 'EMC':
                if stack:
                    stack.pop()
                continue
            if op == 'q':
                gs.append((m, fpat, spat))
                continue
            if op == 'Q':
                if gs:
                    m, fpat, spat = gs.pop()
                continue
            if op == 'cm':
                m = _mul([float(v) for v in ops], m)
                continue
            if op in ('cs', 'g', 'rg', 'k', 'sc'):
                fpat = False
                continue
            if op in ('CS', 'G', 'RG', 'K', 'SC'):
                spat = False
                continue
            if op == 'scn':
                fpat = bool(ops) and isinstance(ops[-1], pikepdf.Name)
                continue
            if op == 'SCN':
                spat = bool(ops) and isinstance(ops[-1], pikepdf.Name)
                continue
            if op in PATH_OPS:
                if start is None:
                    start = i
                if op in ('m', 'l'):
                    pts.append(_pt(m, float(ops[0]), float(ops[1])))
                elif op == 'c':
                    pts += [_pt(m, float(ops[k]), float(ops[k + 1])) for k in (0, 2, 4)]
                elif op in ('v', 'y'):
                    pts += [_pt(m, float(ops[k]), float(ops[k + 1])) for k in (0, 2)]
                elif op == 're':
                    x, y, w, h = (float(v) for v in ops)
                    pts += [_pt(m, x, y), _pt(m, x + w, y), _pt(m, x, y + h), _pt(m, x + w, y + h)]
                continue
            if op == 'n':
                start, pts = None, []
                continue
            if op in PAINT_OPS:
                if start is not None and pts and not ('art' in stack or 'mc' in stack) and outer != 'art':
                    if outer == 'mc':
                        rec[(key, i)].append('tagged')
                    else:
                        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                        b = (min(xs), min(ys), max(xs), max(ys))
                        v = (
                            'rotated'
                            if ctx['rotated']
                            else 'props'
                            if 'props' in stack
                            else 'pattern'
                            if (fpat and op in FILLS) or (spat and op in STROKES)
                            else 'annot'
                            if _touch(b, ctx['annots'], 0)
                            else 'drawing'
                            if _touch(b, ctx['boxes'])
                            else 'ok'
                        )
                        rec[(key, i)].append(v)
                        spans[(key, i)] = start
                        if v == 'ok' and b[3] - b[1] <= 1.5:
                            ctx['thin'].append(b)
                        if v == 'ok' and _underline(b, ctx['tagged']):
                            under[(key, i, pno)] = b
                start, pts = None, []
                continue
            if op == 'Do':
                x = xo.get(ops[0])
                if x is not None and str(x.get('/Subtype')) == '/Form':
                    inner = outer or ('art' if 'art' in stack else 'mc' if 'mc' in stack else None)
                    fm = [float(v) for v in x.get('/Matrix', [1, 0, 0, 1, 0, 0])]
                    scan(('form', x.objgen), x, _mul(fm, m), pno, x.get('/Resources') or res, inner, ctx, depth + 1)

    for pno in range(1, len(run.pages) + 1):
        page = run.pages[pno - 1]
        ctx = _page_boxes(run, pno)
        scan(('page', pno), page, ctx['ctm'], pno, page.obj.get('/Resources'), None, ctx)
        # a segment of a longer ruled line (a table rule) is not an underline
        for k in [k for k in under if k[2] == pno]:
            b = under[k]
            if any(
                t is not b and abs(t[1] - b[1]) < 0.75 and (abs(t[0] - b[2]) < 1.5 or abs(b[0] - t[2]) < 1.5)
                for t in ctx['thin']
            ):
                del under[k]
    take = collections.defaultdict(dict)
    left = collections.Counter()
    left_pages = collections.defaultdict(set)
    first_page = {}
    for key, i, pno in under:
        first_page.setdefault((key, i), pno)
    for (key, i), vs in rec.items():
        if all(v == 'ok' for v in vs):
            take[key][i] = spans[(key, i)]
        else:
            why = next(k for k in PATH_LEAVE if k in vs)
            left[why] += 1
            if key[0] == 'page':
                left_pages[why].add(key[1])
    props = pikepdf.Dictionary(Type=pikepdf.Name('/Layout'))
    n = 0
    for key, paints in take.items():
        starts = set(paints.values())
        out = []
        for i, ins in enumerate(parsed[key]):
            if i in starts:
                out.append(
                    pikepdf.ContentStreamInstruction([pikepdf.Name('/Artifact'), props], pikepdf.Operator('BDC'))
                )
            out.append(ins)
            if i in paints:
                out.append(pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC')))
                n += 1
        data = pikepdf.unparse_content_stream(out)
        if key[0] == 'page':
            run.pages[key[1] - 1].obj.Contents = run.pdf.make_stream(data)
        else:
            streams[key].write(data)
    ul = collections.Counter(p for (key, i, p) in under if i in take.get(key, {}))
    if n:
        ok(run, 'artifact: untagged path with no content (rule, border, line)', n)
    run.log['paths'] = {
        'artifacted': n,
        'in_forms': sum(len(v) for k, v in take.items() if k[0] == 'form'),
        'left': {PATH_LEAVE[k]: c for k, c in left.items()},
        'left_pages': {PATH_LEAVE[k]: sorted(v)[:12] for k, v in left_pages.items()},
        'underlines': [{'page': p, 'count': c} for p, c in sorted(ul.items())],
    }
