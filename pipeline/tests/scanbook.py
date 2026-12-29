"""scanbook.py: an invented scanned book taken through the pipeline's real steps, for tests (#227): audit, the review stop, a
verdict on the OCR text, Finish review, apply, verify, report, then "Review again" and the re-apply. No model, no OCR, no
veraPDF, no book content. Not a test file itself.
"""

import hashlib, io, os, re, subprocess, sys

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
import pikepdf  # noqa: E402
from review import core, ocr as O, sessions as S  # noqa: E402
from lib import glance as G  # noqa: E402

quiet = lambda *a, **k: None

sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()


def layer(path, pages):
    """An OCRmyPDF shaped book: pages = [[[word, …] per line] per page]; each page's OCR layer is a form of its own, every word its own marked content under one P.
    A word '|' is not drawn: a column gap."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    chars = sorted({c for pg in pages for line in pg for w in line for c in w + ' '})
    names = ['.notdef'] + [f'g{k}' for k in range(1, len(chars) + 1)]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({})
    fb.updateHead(created=0x7C259DC0, modified=0x7C259DC0)
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 500))
    pen.lineTo((400, 500))
    pen.closePath()
    box = pen.glyph()
    fb.setupGlyf({n: box for n in names})
    fb.setupHorizontalMetrics({n: (1000, 0) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({'familyName': 'TestOCR', 'styleName': 'Regular'})
    fb.setupOS2()
    fb.setupPost()
    fb.font.recalcTimestamp = False
    buf = io.BytesIO()
    fb.font.save(buf)
    pdf = pikepdf.new()
    codes = {ch: k + 1 for k, ch in enumerate(chars)}
    N = pikepdf.Name
    D = pikepdf.Dictionary
    tu = (
        '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n'
        + ''.join(
            f'{len(b)} beginbfchar\n'
            + ''.join(f'<{c:04X}> <{ch.encode("utf-16-be").hex().upper()}>\n' for ch, c in b)
            + 'endbfchar\n'
            for b in [list(codes.items())[i : i + 100] for i in range(0, len(codes), 100)]
        )
        + 'endcmap\nend\nend\n'
    )
    desc = pdf.make_indirect(
        D(
            Type=N.FontDescriptor,
            FontName=N('/TestOCR'),
            Flags=4,
            FontBBox=[0, -200, 1000, 800],
            ItalicAngle=0,
            Ascent=800,
            Descent=-200,
            CapHeight=700,
            StemV=80,
            FontFile2=pdf.make_stream(buf.getvalue()),
        )
    )
    cid = pdf.make_indirect(
        D(
            Type=N.Font,
            Subtype=N.CIDFontType2,
            BaseFont=N('/TestOCR'),
            CIDSystemInfo=D(Registry=pikepdf.String('Adobe'), Ordering=pikepdf.String('Identity'), Supplement=0),
            FontDescriptor=desc,
            DW=1000,
            W=pikepdf.Array([1, pikepdf.Array([1000] * len(chars))]),
            CIDToGIDMap=pdf.make_stream(b''.join(k.to_bytes(2, 'big') for k in range(len(chars) + 1))),
        )
    )
    font = pdf.make_indirect(
        D(
            Type=N.Font,
            Subtype=N.Type0,
            BaseFont=N('/TestOCR'),
            Encoding=N('/Identity-H'),
            DescendantFonts=pikepdf.Array([cid]),
            ToUnicode=pdf.make_stream(tu.encode()),
        )
    )
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root))
    kids, nums = [], []
    for pn, lines in enumerate(pages):
        body, k = [], 0
        for n, line in enumerate(lines):
            ws = []
            for w in line:
                if w == '|':
                    ws.append('66 0 Td')
                    continue
                ws.append(
                    f'100 Tz /P <</MCID {k}>> BDC <{"".join(f"{codes[c]:04X}" for c in w + " ")}> Tj EMC {11 * len(w + " ")} 0 Td'
                )
                k += 1
            body.append(f'BT 3 Tr 40 {760 - 14 * n} Td /F1 11 Tf ' + ' '.join(ws) + ' ET')
        fx = pdf.make_indirect(pikepdf.Stream(pdf, '\n'.join(body).encode()))
        fx.Type = N.XObject
        fx.Subtype = N.Form
        fx.BBox = [0, 0, 1600, 792]
        fx.Resources = D(Font=D(F1=font))
        fx.StructParents = 2 * pn + 1
        pdf.pages.append(
            pikepdf.Page(
                D(
                    Type=N.Page,
                    MediaBox=[0, 0, 1600, 792],
                    Resources=D(XObject=D(OCR=fx)),
                    StructParents=2 * pn,
                    Contents=pikepdf.Stream(pdf, b'q /OCR Do Q\n'),
                )
            )
        )
        pg = pdf.pages[-1].obj
        p_ = pdf.make_indirect(D(Type=N.StructElem, S=N.P, P=doc, Pg=pg))
        p_.K = pikepdf.Array([D(Type=N.MCR, MCID=i, Pg=pg, Stm=fx) for i in range(k)])
        kids.append(p_)
        nums += [2 * pn + 1, pikepdf.Array([p_] * k)]
    doc.K = pikepdf.Array(kids)
    root.K = pikepdf.Array([doc])
    root.ParentTree = pdf.make_indirect(D(Nums=pikepdf.Array(nums)))
    root.ParentTreeNextKey = 2 * len(pages)
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.Root.Lang = pikepdf.String('ko')
    pdf.docinfo['/Producer'] = 'Synthetic OCR'
    pdf.docinfo['/Title'] = 'Synthetic scanned book'
    pdf.save(path, deterministic_id=True)
    return path


class Book:
    out = 'book_remediated.pdf'

    def __init__(b, root, pages, readings, lang='kor+eng', wo=None):
        b.R = os.path.join(str(root), 'run')
        b.pdf = os.path.join(b.R, '_intake', 'intake.pdf')
        os.makedirs(os.path.dirname(b.pdf))
        layer(b.pdf, pages)
        n = list(range(1, len(pages) + 1))
        core.save(
            b.ij,
            {
                'status': 'done',
                'original': {'file': 'book.pdf', 'sha256': 'a' * 64, 'pages': len(pages)},
                'settings': {'OCR_LANG': lang},
                'language': {'ocr_lang': lang},
                'tools': {'tesseract': '5'},
                'ocr': {'pages_with_ocr_text': n, 'mode': 'skip'},
                'result': {'pdf': 'intake.pdf'},
                'flags': [],
                'review': {'ocr_text_approved': None},
            },
        )
        b.run('audit.py', b.pdf, os.path.join(b.R, '_audit'))
        dg = os.path.join(b.R, '_audit', 'digest.json')
        ai = {
            'source': {'file': 'intake.pdf', 'sha256': sha(b.pdf)},
            'decided_by': 'invented',
            'page_readings': [{'page': p, 'text': t, 'kind': 'cjk'} for p, t in sorted(readings.items())],
            **(wo or {}),
        }
        core.save(os.path.join(b.R, 'workorder.ai.json'), ai)
        core.save(os.path.join(b.R, 'run.json'), {'model': 'none', 'digest_sha256': sha(dg)[:16]})
        b.ai = ai
        S.first_basis(b.R, b.pdf)
        core.prepare(b.R, b.pdf)

    desk = property(lambda b: S.P(b.R)['dir'] if b.rec else b.R)  # where the open review's files are
    ij = property(lambda b: os.path.join(b.R, '_intake', 'intake.json'))
    intake = property(lambda b: core.load(b.ij))
    rec = property(lambda b: core.load(os.path.join(b.R, 'record.json')))
    pdf_out = property(lambda b: os.path.join(b.R, b.out))

    def run(b, script, *a, **env):
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, script), *map(str, a)],
            cwd=PIPE,
            env={**os.environ, 'VERAPDF': 'off', **env},
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
        return r

    cards = property(
        lambda b: O.draft_cards(b.R, b.intake, b.rec)
    )  # the AI readings of draft pages a person chooses about

    def pick(b, page, choice='use', newer=False):
        """One choice as the review page sends it: for the exact wording shown."""
        d = next(d for d in b.cards if d['page'] == page and d['newer'] == newer)
        return {'page': page, 'sha256': d['sha256'], 'choice': choice}

    def verdict(b, v='approved', who='Kim', drafts=(), **k):
        """A test action on invented text; never a person's approval of a book. drafts: pages whose shown reading is used, or choices (pick). Sent as a page
        that was loaded just now sends it, with the mark of what it shows (seen: another mark)."""
        return O.record(
            b.R,
            {
                'verdict': v,
                'reviewer': who,
                'reason': 'compared with the scan',
                'reads': ['Korean'] if v == 'approved' else [],
                'seen': O.live(b.R)['state'],
                'cjk_readings': [b.pick(x) if isinstance(x, int) else x for x in drafts],
                **k,
            },
            via='page',
        )[0]

    def card(b, has):
        """The open review's card of the page reading that holds these characters."""
        return next(
            i['id']
            for i in core.load(os.path.join(b.desk, 'review_items.json'))['items']
            if i['key'] == 'page_readings' and has in str(i['ai'])
        )

    def choose(b, d, where=None):
        """What the review page auto-saves: {item id: {'status', 'value'}}."""
        w = where or b.desk
        f = os.path.join(w, 'review_decisions.json')
        cur = core.load(f) or {'reviewer': 'Kim', 'decisions': {}, 'additions': []}
        cur['decisions'].update(d)
        cur['reviewer'] = 'Kim'
        core.save(f, cur)

    def finish(b, w):
        items = core.load(os.path.join(w, 'review_items.json'))['items']
        d = (core.load(os.path.join(w, 'review_decisions.json')) or {}).get('decisions') or {}
        ai = core.load(os.path.join(w, 'workorder.ai.json'))
        return core.finish(
            w,
            ai,
            core.apply_decisions(ai, items, d),
            'Kim',
            '2026-12-18',
            'page',
            decisions=d,
            items=items,
            gap_default='invented',
        )

    def first(b):
        """Finish review and the first apply, as run_api.sh does it."""
        b.finish(b.R)
        wo = os.path.join(b.R, 'workorder.json')
        fx = b.ij if O.corrections(b.intake) else ''
        b.run('apply.py', b.pdf, wo, b.pdf_out, APPLY_OCR_CORRECTIONS=fx)
        b.run('verify.py', b.pdf, b.pdf_out)
        b.run('report.py', b.R, os.path.join(b.R, '_audit'), f'--pdf={b.out}', f'--input={b.pdf}')
        return b

    def again(b, d=None, before=None, src=None):
        """Review again, with choices d, Finish and re-apply; before(b): what happens while the review is open."""
        s = S.open_session(b.R, b.rec, src, None, src is not None, say=quiet)
        if d:
            b.choose(d)
        if before:
            before(b)
        b.finish(b.desk)
        s = S.finish_session(b.R, s, b.rec)
        was = os.environ.get('VERAPDF')
        os.environ['VERAPDF'] = 'off'
        try:
            return S.reapply(b.R, s, say=quiet)
        finally:
            os.environ.pop('VERAPDF') if was is None else os.environ.update(VERAPDF=was)

    def spoken(b, n=1, path=None):
        """What a screen reader gets on page n: the OCR text, each ActualText span by its spoken text."""
        with pikepdf.open(path or b.pdf_out) as pdf:
            fx = pdf.pages[n - 1].Resources.XObject.OCR
            f = fx.Resources.Font.F1
            m = {
                int(a, 16): bytes.fromhex(c).decode('utf-16-be')
                for a, c in re.findall(r'<([0-9A-F]{4})> <([0-9A-F]+)>', f.ToUnicode.read_bytes().decode('latin-1'))
            }
            out, at = [], None
            for x in pikepdf.parse_content_stream(fx):
                op = str(x.operator)
                if op == 'BDC' and isinstance(x.operands[1], pikepdf.Dictionary) and '/ActualText' in x.operands[1]:
                    at = str(x.operands[1].ActualText)
                    out.append(at)
                elif op == 'EMC':
                    at = None
                elif op == 'Tj' and at is None:
                    t = bytes(x.operands[0])
                    out.append(''.join(m.get(int.from_bytes(t[i : i + 2], 'big'), '?') for i in range(0, len(t), 2)))
        return ' '.join(''.join(out).split())

    def status(b):
        r = b.rec
        s = next((x for x in (r.get('glance') or {}).get('ship') or [] if x['what'] == 'OCR text approved'), {})
        md = open(os.path.join(b.R, 'review.md'), encoding='utf-8').read()
        row = next((l for l in md.split('\n') if l.startswith(f'| {G.OCR_ROW} |')), '')
        return {
            'approved': ((b.intake['review'].get('ocr_text_approved') or {}).get('verdict')),
            'record': ((r['intake']['review'].get('ocr_text_approved') or {}).get('verdict')),
            'ship': s.get('ok'),
            'text': s.get('text'),
            'row': row,
        }
