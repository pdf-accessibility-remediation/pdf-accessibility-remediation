"""test_cjk_page_readings.py: AI readings of scanned CJK pages (#119), from the audit to the output PDF. Synthetic PDFs only
(an OCRmyPDF-shaped invisible layer built here: one text object per line, a Type0 font with a ToUnicode map); no
Tesseract, no network (read_pages.py runs against a fake OpenRouter).

    python -m pytest tests/test_cjk_page_readings.py -q

Checks: a CJK page's reading is matched to the OCR's lines and written into each word's hidden text (a dropped character
kept, a line read as junk filled by order), with verify.py allowing exactly those changes and the page image unchanged;
a page whose lines don't match is left alone as a draft for a person; the audit lists scanned pages with CJK as kind cjk;
read_pages.py reads them with the CJK model and prompt, never keeps a refusal, and marks their readings kind cjk.
"""

import pytest
import hashlib, io, json, os, runpy, subprocess, sys, urllib.request
import pikepdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from test_decide_allowance import Resp  # noqa: E402
from lib import cjkocr  # noqa: E402

MODELS = [
    'anthropic/claude-sonnet-5.5',
    'anthropic/claude-sonnet-5.6',
    'google/gemini-3.8-flash',
    'google/gemini-4-carbon',
]


def fake(calls, reply):
    """OpenRouter for these tests: the model list (Claude and Gemini, images in), the key, and each chat request answered
    by reply(body, n); calls gets each request body."""

    def urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, 'full_url') else req
        if url.endswith('/models'):
            return Resp(
                {
                    'data': [
                        {
                            'id': m,
                            'pricing': {
                                'prompt': '0.000001',
                                'completion': '0.000004' if m.startswith('anthropic/') else '0.000002',
                            },
                            'architecture': {'input_modalities': ['text', 'image']},
                            'context_length': 1000000,
                            'top_provider': {'max_completion_tokens': 64000},
                            'supported_parameters': ['max_tokens', 'temperature']
                            + (['reasoning'] if m != 'anthropic/claude-sonnet-5.5' else []),
                        }
                        for m in MODELS
                    ]
                }
            )
        if url.endswith('/key'):
            return Resp({'data': {'limit_remaining': 100}})
        if url.endswith('/credits'):
            return Resp({'data': {'total_credits': 100, 'total_usage': 0}})
        calls.append(req.data)
        return Resp(reply(json.loads(req.data), len(calls)))

    return urlopen


LINES = [
    ['大韓民國의', '首都', '서울에는'],  # the OCR as read: line 2 is Latin noise, line 3 dropped 文
    ['날', 'MEE', '소뻐으로'],
    ['漢字는', '오랫동안', '公式', '書에'],
]
READING = '大韓民國의 首都 서울에는\n날 博物館과 公園으로\n漢字는 오랫동안 公式 文書에'


def cjk_layer(path, lines=LINES, producer='Synthetic OCR', sizes=None, spaced=False, missed=()):
    """An OCRmyPDF 17 shaped page: an image-free page whose OCR layer is a form XObject drawn once, each line its own
    BT … ET, each word its own Tj in render mode 3 with a Type0 Identity-H font (single-code ToUnicode, CIDToGIDMap
    stream, /W), each word in its own marked content under one P. Each word is placed 60 points after the one before;
    spaced (#215): each word right after the one before and its space (its own width), so the words don't overlap;
    missed: {(line, word)} words the OCR missed: not drawn, their place left empty (a gap of their width)."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    chars = sorted({c for line in lines for w in line for c in w + ' '})
    names = ['.notdef'] + [f'g{k}' for k in range(1, len(chars) + 1)]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({})
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 500))
    pen.lineTo((400, 500))
    pen.closePath()
    box = pen.glyph()
    fb.setupGlyf({n: box for n in names})
    fb.setupHorizontalMetrics({n: (1000, 0) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({'familyName': 'TestCJKOCR', 'styleName': 'Regular'})
    fb.setupOS2()
    fb.setupPost()
    buf = io.BytesIO()
    fb.font.save(buf)
    pdf = pikepdf.new()
    codes = {ch: k + 1 for k, ch in enumerate(chars)}
    tu = (
        '/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo\n<</Registry (Adobe)\n/Ordering (UCS)\n/Supplement 0\n>> def\n'
        '/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n'
        f'{len(codes)} beginbfchar\n'
        + ''.join(f'<{c:04X}> <{ch.encode("utf-16-be").hex().upper()}>\n' for ch, c in codes.items())
        + 'endbfchar\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
    )
    desc = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.FontDescriptor,
            FontName=pikepdf.Name('/TestCJKOCR'),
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
        pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.CIDFontType2,
            BaseFont=pikepdf.Name('/TestCJKOCR'),
            CIDSystemInfo=pikepdf.Dictionary(
                Registry=pikepdf.String('Adobe'), Ordering=pikepdf.String('Identity'), Supplement=0
            ),
            FontDescriptor=desc,
            DW=1000,
            W=pikepdf.Array([1, pikepdf.Array([1000] * len(chars))]),
            CIDToGIDMap=pdf.make_stream(b''.join(k.to_bytes(2, 'big') for k in range(len(chars) + 1))),
        )
    )
    font = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type0,
            BaseFont=pikepdf.Name('/TestCJKOCR'),
            Encoding=pikepdf.Name('/Identity-H'),
            DescendantFonts=pikepdf.Array([cid]),
            ToUnicode=pdf.make_stream(tu.encode()),
        )
    )
    hexw = lambda w: ''.join(f'{codes[ch]:04X}' for ch in w)
    body, k = [], 0
    for n, line in enumerate(lines):
        words = []
        for x, w in enumerate(line):
            step = len(w + ' ') * (sizes or {}).get(n, 11) if spaced else 60
            if (n, x) in missed:
                words.append(f'{step} 0 Td')
                continue
            words.append(f'100 Tz /P <</MCID {k}>> BDC <{hexw(w + " ")}> Tj EMC {step} 0 Td')
            k += 1
        body.append(
            f'BT 3 Tr 72 {700 - 30 * n} Td /F1 {(sizes or {}).get(n, 11)} Tf ' + ' '.join(words) + ' ET'
        )  # sizes: {line: font size}
    fx = pdf.make_indirect(pikepdf.Stream(pdf, '\n'.join(body).encode()))
    fx.Type = pikepdf.Name.XObject
    fx.Subtype = pikepdf.Name.Form
    fx.BBox = [0, 0, 612, 792]
    fx.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    fx.StructParents = 1
    page = pikepdf.Dictionary(
        Type=pikepdf.Name.Page,
        MediaBox=[0, 0, 612, 792],
        Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(OCR=fx)),
        StructParents=0,
        Contents=pikepdf.Stream(pdf, b'q /OCR Do Q\n'),
    )
    pdf.pages.append(pikepdf.Page(page))
    pg = pdf.pages[0].obj
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=root))
    p_ = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=pg))
    p_.K = pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.MCR, MCID=i, Pg=pg, Stm=fx) for i in range(k)])
    doc.K = pikepdf.Array([p_])
    root.K = pikepdf.Array([doc])
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array([1, pikepdf.Array([p_] * k)])))
    root.ParentTreeNextKey = 2
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('ko')
    pdf.docinfo['/Producer'] = producer
    pdf.docinfo['/Title'] = 'Synthetic CJK OCR test'
    pdf.save(path, deterministic_id=True)
    return path


def run(script, *args):
    r = subprocess.run(
        [sys.executable, os.path.join(HERE, script), *map(str, args)],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=HERE,
    )
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return r


def page_text(path):
    import pypdfium2

    return pypdfium2.PdfDocument(path)[0].get_textpage().get_text_range()


def apply_reading(tmp_path, reading=READING, **extra):
    src = cjk_layer(str(tmp_path / 'ocr.pdf'))
    wo = tmp_path / 'wo.json'
    wo.write_text(
        json.dumps({'page_readings': [{'page': 1, 'text': reading, 'kind': 'cjk', **extra}]}, ensure_ascii=False)
    )
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    return src, out, json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))


def test_a_cjk_reading_is_written_into_each_lines_words(tmp_path):
    src, out, log, v = apply_reading(tmp_path)
    r = log['page_readings'][0]
    assert r['kind'] == 'cjk' and r['lines'] == 3 and r['matched'] == 3 and r['share'] == 1.0 and not r.get('draft')
    assert ['MEE', '博物館과'] in r['changes'] and ['書에', '文書에'] in r[
        'changes'
    ]  # junk line filled by order; 文 kept
    t = page_text(out)
    assert '博物館과' in t and '公園으로' in t and '文書에' in t and 'MEE' not in t and '大韓民國의' in t
    assert r['rewritten'] == r['operators'] and r['spans'] == 0  # rewritten in place: Acrobat reads it
    assert (
        v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
        and v['ocr_text_rewritten']['words'] == r['changed']
    )
    assert any('CJK pages read by the AI' in d['what'] for d in log['deferred'])


def test_a_reading_changes_cjk_words_only_and_leaves_latin_words_as_the_ocr_read_them(tmp_path):
    """Sample T38: a reading writes straight quotes for the printed curly ones, Markdown asterisks for italics, an en dash
    for a hyphen. Only words with CJK characters (in the OCR text or the reading) are rewritten; the others keep the OCR."""
    lines = [['大韓民國의', '“kings”', '首都'], ['날', 'MEE', '(887-946).'], ['漢字는', 'Jiu', '書에']]
    src = cjk_layer(str(tmp_path / 'ocr.pdf'), lines=lines)
    reading = '大韓民國의 "kings" 首都\n날 博物館과 (887–946).\n漢字는 *Jiu 文書에'
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'page_readings': [{'page': 1, 'text': reading, 'kind': 'cjk'}]}, ensure_ascii=False))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    r = json.load(open(out + '.log.json'))['page_readings'][0]
    assert sorted(map(tuple, r['changes'])) == [('MEE', '博物館과'), ('書에', '文書에')] and r['latin_kept'] == 3, r
    t = page_text(out)
    assert '“kings”' in t and '(887-946).' in t and '*' not in t and '博物館과' in t
    v = json.load(open(out + '.verify.json'))
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []


def test_a_page_whose_lines_do_not_match_is_a_draft_for_a_person(tmp_path):
    src, out, log, v = apply_reading(tmp_path, reading='全く別の行\nまた別の行\nさらに別の行\n四つ目')
    r = log['page_readings'][0]
    assert r['draft'] and r['changed'] == 0 and r['share'] < 0.7
    assert page_text(out) == page_text(src)  # nothing attached
    assert any(d['what'].startswith('CJK OCR: needs a person') and d['pages'] == [1] for d in log['deferred'])
    assert v['text_pages_changed'] == []


DRAFT = '全く別の行\nまた別の行\nさらに別の行\n四つ目'
approved = lambda text, page=1: f'{page}:{cjkocr.reading_sha(text)}'  # #227: the exact wording, never the page alone


def test_a_draft_a_reader_approved_is_attached_as_spoken_text(tmp_path):
    src = cjk_layer(str(tmp_path / 'ocr.pdf'))
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'page_readings': [{'page': 1, 'text': DRAFT, 'kind': 'cjk'}]}, ensure_ascii=False))
    out = str(tmp_path / 'out.pdf')
    r_ = subprocess.run(
        [sys.executable, os.path.join(HERE, 'apply.py'), src, str(wo), out],
        capture_output=True,
        text=True,
        cwd=HERE,
        env=dict(os.environ, VERAPDF='off', APPLY_CJK_CHECKED=approved(DRAFT)),
    )
    assert r_.returncode == 0, r_.stderr[-2000:]
    run('verify.py', src, out)
    log, v = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    r = log['page_readings'][0]
    assert r['checked_draft'] and not r.get('draft') and r['share'] < 0.7 and r['changed'] > 0
    assert r['spans'] == r['operators'] and r['rewritten'] == 0  # spoken text only: the OCR text is unchanged
    import pikepdf

    with pikepdf.open(out) as p:
        xo = next(x for x in p.pages[0].Resources.XObject.values() if x.get('/Subtype') == '/Form')
        acts = [
            str(i.operands[1].ActualText)
            for i in pikepdf.parse_content_stream(xo)
            if str(i.operator) == 'BDC' and '/ActualText' in i.operands[1]
        ]
    assert ''.join(''.join(acts).split()) == ''.join(
        DRAFT.split()
    )  # the reader's text, in order (4 lines over 3: two joined)
    assert v['pixel_pages_differing'] == []
    assert not any(d['what'].startswith('CJK OCR: needs a person') for d in log['deferred'])


def test_a_draft_is_left_alone_without_the_approval(tmp_path):
    src, out, log, v = apply_reading(
        tmp_path, reading=DRAFT, checked_by='person'
    )  # a flag in the order is not an approval
    assert log['page_readings'][0]['draft'] and page_text(out) == page_text(src)


def test_the_ocr_verdict_approves_draft_pages_only_with_i_read():
    from review import ocr as O

    intake = {'ocr': {'pages_with_ocr_text': [1, 2]}}
    base = {'verdict': 'approved', 'reviewer': 'Kim', 'reason': 'read against the scans', 'reads': ['Japanese']}
    card = lambda p: {
        'page': p,
        'sha256': cjkocr.reading_sha(f'reading {p}'),
        'attached': False,
        'newer': False,
        'corrected': False,
        'stuck': None,
        'again': False,
    }
    use = lambda p: {'cjk_readings': [{'page': p, 'sha256': cjkocr.reading_sha(f'reading {p}'), 'choice': 'use'}]}
    v = O.check({**base, **use(2)}, intake, 10, '2026-11-22', drafts=[card(2), card(5)])
    assert v['cjk_drafts'] == [2] and [x['page'] for x in v['cjk_choices']] == [2]
    for f, why in (
        ({**base, **use(3)}, 'not a CJK draft page'),
        ({**base, 'reads': [], **use(2)}, 'reads'),
        ({**base, 'verdict': 'not approved', **use(2)}, 'approved'),
        ({**base, 'cjk_drafts': [2]}, 'a page number does not approve'),
    ):
        with pytest.raises(ValueError, match=why):
            O.check(f, intake, 10, '2026-11-22', drafts=[card(2), card(5)])
    assert 'cjk_drafts' not in O.check(
        base, intake, 10, '2026-11-22', drafts=[card(2)]
    )  # not attached: no choice needed


def test_only_the_stored_wording_goes_to_apply(tmp_path):
    from review import ocr as O

    ok = lambda **pages: {
        p[1:]: [{'sha256': cjkocr.reading_sha(t), 'reviewer': 'Kim', 'reads': ['Japanese']}] for p, t in pages.items()
    }
    R = str(tmp_path)
    rv = lambda **k: {'review': k}
    assert O.cjk_checked(
        R,
        rv(
            ocr_text_approved={'verdict': 'approved', 'reads': ['Japanese'], 'cjk_drafts': [10, 2]},
            cjk_readings_approved=ok(p10='b', p2='a'),
        ),
    ) == [approved('a', 2), approved('b', 10)]
    assert O.cjk_checked(R, rv(ocr_text_approved=None, cjk_readings_approved=ok(p2='a'))) == [
        approved('a', 2)
    ]  # the verdict on the whole text ended for another page
    assert O.cjk_checked(R, rv(ocr_text_approved={'verdict': 'not approved'}, cjk_readings_approved=ok(p2='a'))) == []
    assert (
        O.cjk_checked(R, rv(ocr_text_approved={'verdict': 'approved', 'reads': ['Japanese'], 'cjk_drafts': [2]})) == []
    )  # page numbers alone, and no result to take the wording from
    assert (
        O.cjk_checked(R, rv(cjk_readings_approved=ok(p2='a'), ocr_corrections=[{'page': 2, 'text': 'x'}])) == []
        and O.cjk_checked(R, {}) == []
        and O.cjk_checked(R, None) == []
    )


@pytest.mark.parametrize(
    'given',
    [
        '1',
        '1:',
        '1:' + 'a' * 64,
        '2:' + cjkocr.reading_sha(DRAFT),
        '1:' + cjkocr.reading_sha(DRAFT)[:16],
        '1:' + cjkocr.reading_sha(DRAFT + ' '),
    ],
)
def test_apply_attaches_no_draft_by_its_page_or_by_another_wording(tmp_path, given):
    r, _text, log = placed(tmp_path, [['iB', 'Wi'], ['zz']], DRAFT, APPLY_CJK_CHECKED=given)
    assert (
        r['draft']
        and not r.get('checked_draft')
        and bool(r.get('other_wording')) == (given.startswith('1:') and len(given) == 66)
    )
    assert any(d['what'].startswith('Changed AI readings waiting for approval') for d in log['deferred']) == bool(
        r.get('other_wording')
    )


def test_the_ocr_section_lists_the_runs_drafts_with_their_readings():
    from review import ocr as O

    rec = {
        'apply': {
            'page_readings': [
                {'page': 2, 'kind': 'cjk', 'draft': True, 'share': 0.2},
                {'page': 3, 'kind': 'cjk', 'share': 1.0},
                {'page': 4, 'kind': 'cjk', 'checked_draft': True, 'share': 0.1},
                {'page': 5, 'draft': True},
            ]
        },
        'workorder': {
            'page_readings': [
                {'page': 2, 'text': '甲', 'kind': 'cjk'},
                {'page': 3, 'text': '乙', 'kind': 'cjk'},
                {'page': 4, 'text': '丙', 'kind': 'cjk'},
                {'page': 5, 'text': 'hā'},
            ]
        },
    }
    assert O.cjk_drafts(rec) == [
        {'page': 2, 'reading': '甲', 'share': 0.2, 'attached': False},
        {'page': 4, 'reading': '丙', 'share': 0.1, 'attached': True},
    ]
    assert O.cjk_drafts(None) == []


def test_the_audit_lists_scanned_pages_with_cjk_as_kind_cjk(tmp_path):
    src = cjk_layer(str(tmp_path / 'ocr.pdf'), lines=LINES * 3)  # 20+ CJK characters, producer says OCR
    A = tmp_path / '_audit'
    run('audit.py', src, A)
    pr = json.load(open(A / 'page_reads.json'))
    assert [(p['page'], p['kind']) for p in pr['pages']] == [(1, 'cjk')] and (A / pr['pages'][0]['image']).exists()
    src2 = cjk_layer(str(tmp_path / 'born.pdf'), lines=LINES * 3, producer='Microsoft Word')  # not a scan: never read
    A2 = tmp_path / '_audit2'
    run('audit.py', src2, A2)
    assert json.load(open(A2 / 'page_reads.json'))['pages'] == []


def read_pages(tmp_path, monkeypatch, pages, reply, before=None):
    """read_pages.py in this process against a fake OpenRouter; pages: [(page, kind)]. before(A, R): what the run folder holds already."""
    from PIL import Image

    A = tmp_path / '_audit'
    (A / 'page_reads').mkdir(parents=True)
    R = tmp_path / 'run'
    R.mkdir()
    listed = []
    for page, kind in pages:
        Image.new('L', (200, 260), 255).save(A / 'page_reads' / f'page_{page:04d}.png')
        listed.append(
            {
                'page': page,
                'label': None,
                'kind': kind,
                'image': f'page_reads/page_{page:04d}.png',
                **({'cjk': 120} if kind == 'cjk' else {'share': 0.9}),
            }
        )
    (A / 'page_reads.json').write_text(json.dumps({'pages': listed}))
    (A / 'digest.json').write_text(json.dumps({'source': {'sha256': 'x'}}))
    (R / 'workorder.json').write_text(json.dumps({'document': {'title': 'T'}}))
    (R / 'run.json').write_text(json.dumps({'model': 'anthropic/claude-sonnet-5.5'}))
    if before:
        before(A, R)
    calls = []
    monkeypatch.setattr(urllib.request, 'urlopen', fake(calls, reply))
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-not-a-key')
    monkeypatch.setenv('COST_HISTORY', str(tmp_path / 'ledger.jsonl'))
    monkeypatch.setenv('AI_PARALLEL', '1')
    monkeypatch.setattr(sys, 'argv', ['read_pages.py', str(A), str(R)])
    monkeypatch.chdir(HERE)
    try:
        runpy.run_path(os.path.join(HERE, 'read_pages.py'), run_name='__main__')
    except SystemExit as e:
        assert not e.code or e.code == 0, e.code
    return R, [json.loads(c) for c in calls]


def test_cjk_pages_are_read_with_their_own_model_and_prompt(tmp_path, monkeypatch):
    def reply(body, n):
        txt = (
            READING
            if 'Chinese, Japanese or Korean' in json.dumps(body, ensure_ascii=False)
            else 'Ua hele mai ka wahine'
        )
        return {
            'choices': [{'message': {'content': txt}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 900, 'completion_tokens': 300, 'cost': 0.002},
        }

    R, bodies = read_pages(tmp_path, monkeypatch, [(1, 'cjk'), (2, 'haw')], reply)
    models = sorted(b['model'] for b in bodies)
    assert models == ['anthropic/claude-sonnet-5.5', 'anthropic/claude-sonnet-5.6']
    cjk_body = next(b for b in bodies if b['model'] == 'anthropic/claude-sonnet-5.6')
    assert 'Chinese, Japanese or Korean' in cjk_body['messages'][0]['content'][1]['text'] and cjk_body['provider'] == {
        'data_collection': 'deny'
    }
    assert cjk_body['reasoning'] == {'effort': 'low'}  # as measured
    assert not any('temperature' in b for b in bodies)  # although both models' listings take one
    wo = json.load(open(R / 'workorder.json'))
    assert wo['page_readings'] == [
        {'page': 1, 'text': READING, 'kind': 'cjk'},
        {'page': 2, 'text': 'Ua hele mai ka wahine'},
    ]
    rec = json.load(open(R / 'page_reads_run.json'))
    assert {p['page']: p.get('kind') for p in rec['pages']} == {1: 'cjk', 2: None} and rec['models']['cjk'][
        'model'
    ] == 'anthropic/claude-sonnet-5.6'


@pytest.mark.parametrize('model, reused', [('google/gemini-3.8-flash', False), ('anthropic/claude-sonnet-5.6', True)])
def test_the_test_tool_does_not_take_an_answer_to_a_request_with_a_temperature(tmp_path, monkeypatch, model, reused):
    """tools/cjk_ocr_test.py sent temperature 0 to every model but Claude. An answer cached then is not today's, and its file stays as it is."""
    from tools import cjk_ocr_test

    sent = []

    def urlopen(req, timeout=None):
        sent.append(json.loads(req.data))
        return Resp({'choices': [{'message': {'content': 'today'}, 'finish_reason': 'stop'}], 'usage': {'cost': 0.001}})

    monkeypatch.setattr(urllib.request, 'urlopen', urlopen)
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-not-a-key')
    content = [{'type': 'text', 'text': 'a line'}]
    name = hashlib.sha256(json.dumps([model, content, 100, 1], sort_keys=True).encode()).hexdigest()[:24]
    earlier = tmp_path / 'cache' / f'{name}.json'
    earlier.parent.mkdir()
    earlier.write_text('{"text": "earlier"}')
    for _again in range(2):  # today's own answer is cached too
        answer = cjk_ocr_test.call(str(tmp_path), model, content, 100)
        assert answer['text'] == ('earlier' if reused else 'today')
    assert len(sent) == (0 if reused else 1) and not any('temperature' in body for body in sent)
    assert earlier.read_text() == '{"text": "earlier"}'


def test_a_refusal_is_paid_for_but_never_used(tmp_path, monkeypatch):
    def reply(body, n):
        return {
            'choices': [
                {
                    'message': {
                        'content': "I can't transcribe this page. Reproducing it would mean copying copyrighted material."
                    },
                    'finish_reason': 'stop',
                }
            ],
            'usage': {'prompt_tokens': 900, 'completion_tokens': 40, 'cost': 0.001},
        }

    R, _ = read_pages(tmp_path, monkeypatch, [(1, 'cjk')], reply)
    rec = json.load(open(R / 'page_reads_run.json'))
    assert rec['pages'][0]['finish'] == 'refused' and rec['cost_usd'] == 0.001
    assert 'page_readings' not in json.load(open(R / 'workorder.json'))


def test_the_cjk_model_can_be_set_apart(tmp_path, monkeypatch):
    def reply(body, n):
        return {
            'choices': [{'message': {'content': READING}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 900, 'completion_tokens': 300, 'cost': 0.002},
        }

    monkeypatch.setenv('PAGE_READS_CJK_MODEL', 'google/gemini-4-carbon')
    _, bodies = read_pages(tmp_path, monkeypatch, [(1, 'cjk')], reply)
    assert [b['model'] for b in bodies] == ['google/gemini-4-carbon']


SONNET, FLASH = 'anthropic/claude-sonnet-5.6', 'google/gemini-3.8-flash'


@pytest.mark.parametrize(
    'finish, setting, asked, by',
    [
        ('stop', None, [2], FLASH),  # the earlier default's reading stays, and the page left is read by the same model
        ('refused', None, [1, 2], SONNET),  # nothing finished to keep: today's default
        ('stop', SONNET, [2], SONNET),  # the setting wins for the page left; the reading already made stays
        ('retired', None, [2], SONNET),
    ],
)  # its model isn't on OpenRouter any more: the same, with today's default
def test_a_run_begun_with_the_earlier_model_never_pays_for_its_readings_twice(
    tmp_path, monkeypatch, finish, setting, asked, by
):
    """#227: the default for CJK pages changed. A run whose first pages the earlier model read goes on with that model."""
    first = FLASH if finish != 'retired' else 'google/retired'
    finish = finish.replace('retired', 'stop')
    kept = first if finish == 'stop' else by
    import hashlib
    from lib import pagereads

    def before(A, R):
        prompt = open(os.path.join(HERE, '..', 'prompts', pagereads.CJK_PROMPT_NAME), encoding='utf-8').read()
        page = {
            'page': 1,
            'kind': 'cjk',
            'text': READING,
            'finish': finish,
            'model': first,
            'prompt_sha256': hashlib.sha256(prompt.encode()).hexdigest()[:16],
            'image_sha256': hashlib.sha256((A / 'page_reads' / 'page_0001.png').read_bytes()).hexdigest()[:16],
            'cost_usd': 0.004,
        }
        (R / 'page_reads_run.json').write_text(json.dumps({'pages': [page], 'cost_usd': 0.004}))

    monkeypatch.delenv('PAGE_READS_CJK_MODEL', raising=False)
    if setting:
        monkeypatch.setenv('PAGE_READS_CJK_MODEL', setting)
    R, bodies = read_pages(
        tmp_path,
        monkeypatch,
        [(1, 'cjk'), (2, 'cjk')],
        lambda body, n: {
            'choices': [{'message': {'content': READING}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 900, 'completion_tokens': 300, 'cost': 0.002},
        },
        before,
    )
    rec = json.load(open(R / 'page_reads_run.json'))
    assert [b['model'] for b in bodies] == [by] * len(asked) and rec['cost_usd'] == round(0.004 + 0.002 * len(asked), 6)
    assert [(p['page'], p['model'], p['finish']) for p in rec['pages']] == [(1, kept, 'stop'), (2, by, 'stop')] and rec[
        'models'
    ]['cjk']['model'] == by
    assert rec['models']['cjk'].get('earlier_models') == ([kept] if kept != by else None) and rec['estimate'][
        'cjk_to_read'
    ] == len(asked)


def test_with_nothing_left_to_read_the_record_names_the_models_that_read(tmp_path, monkeypatch):
    """#227: a setting for the CJK pages' model that no page is sent to isn't put down as the one that read them."""
    import hashlib
    from lib import pagereads

    def before(A, R):
        prompt = open(os.path.join(HERE, '..', 'prompts', pagereads.CJK_PROMPT_NAME), encoding='utf-8').read()
        (R / 'page_reads_run.json').write_text(
            json.dumps(
                {
                    'cost_usd': 0.004,
                    'pages': [
                        {
                            'page': n,
                            'kind': 'cjk',
                            'text': READING,
                            'finish': 'stop',
                            'model': m,
                            'prompt_sha256': hashlib.sha256(prompt.encode()).hexdigest()[:16],
                            'finished_at': at,
                            'image_sha256': hashlib.sha256(
                                (A / 'page_reads' / f'page_{n:04d}.png').read_bytes()
                            ).hexdigest()[:16],
                            'cost_usd': 0.002,
                        }
                        for n, m, at in ((1, FLASH, 20), (2, OTHER, 10))
                    ],
                }
            )
        )

    monkeypatch.setenv('PAGE_READS_CJK_MODEL', SONNET)
    OTHER = 'google/gemini-4-carbon'
    R, bodies = read_pages(tmp_path, monkeypatch, [(1, 'cjk'), (2, 'cjk')], None, before)
    M = json.load(open(R / 'page_reads_run.json'))['models']['cjk']
    assert bodies == [] and (M['model'], M['earlier_models']) == (
        FLASH,
        [OTHER],
    )  # the last finished one, and the other


def test_one_model_for_both_kinds_keeps_their_prompts_apart(tmp_path, monkeypatch):
    """The CJK pages' model and the work order's can be the same: each page still gets its own kind's prompt, and only its kind's reading."""

    def before(A, R):
        (R / 'run.json').write_text(json.dumps({'model': SONNET}))

    R, bodies = read_pages(
        tmp_path,
        monkeypatch,
        [(1, 'cjk'), (2, 'haw')],
        lambda body, n: {
            'choices': [{'message': {'content': READING}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 900, 'completion_tokens': 300, 'cost': 0.002},
        },
        before,
    )
    rec = json.load(open(R / 'page_reads_run.json'))
    M = rec['models']
    assert [b['model'] for b in bodies] == [SONNET] * 2 and [
        'Hanja' in b['messages'][0]['content'][1]['text'] for b in bodies
    ] == [True, False]
    assert M['haw']['model'] == M['cjk']['model'] == SONNET and M['haw']['prompt_sha256'] != M['cjk']['prompt_sha256']
    assert [p['prompt_sha256'] for p in rec['pages']] == [M['cjk']['prompt_sha256'], M['haw']['prompt_sha256']] and [
        p.get('kind') for p in rec['pages']
    ] == ['cjk', None]


@pytest.mark.parametrize('was, now, sent', [('cjk', 'cjk', 0), (None, 'haw', 0), ('cjk', 'haw', 1), (None, 'cjk', 1)])
def test_a_reading_made_with_an_earlier_prompt_stays_for_its_own_kind_only(tmp_path, monkeypatch, was, now, sent):
    """#227: the prompt no longer tells the kinds apart, so a page that is now listed as the other kind is read again."""
    import hashlib

    def before(A, R):
        (R / 'page_reads_run.json').write_text(
            json.dumps(
                {
                    'cost_usd': 0.004,
                    'pages': [
                        {
                            'page': 1,
                            **({'kind': was} if was else {}),
                            'text': 'first',
                            'finish': 'stop',
                            'model': SONNET,
                            'prompt_sha256': 'older',
                            'cost_usd': 0.004,
                            'image_sha256': hashlib.sha256(
                                (A / 'page_reads' / 'page_0001.png').read_bytes()
                            ).hexdigest()[:16],
                        }
                    ],
                }
            )
        )

    monkeypatch.delenv('PAGE_READS_CJK_MODEL', raising=False)
    R, bodies = read_pages(
        tmp_path,
        monkeypatch,
        [(1, now)],
        lambda body, n: {
            'choices': [{'message': {'content': READING}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 900, 'completion_tokens': 300, 'cost': 0.002},
        },
        before,
    )
    rec = json.load(open(R / 'page_reads_run.json'))
    by = (rec.get('models') or {}).get(now) or rec
    assert (
        len(bodies) == sent
        and (rec['pages'][0]['text'] == 'first') == (not sent)
        and rec['estimate']['reused'] == 1 - sent
    )
    assert by.get('earlier_prompts') == (None if sent else ['older']) and by['prompt_sha256'] != 'older'


def test_the_expected_cost_is_asked_for_by_each_pages_own_prompt(tmp_path, monkeypatch):
    """#227: a page's figure comes from the calls made with its own prompt, by the model it is sent to, at that model's price."""
    from lib import costhistory as H

    asked, expected = [], H.expected
    monkeypatch.setattr(
        H,
        'expected',
        lambda q, *a, **k: asked.append([(x.get('prompt'), x['model'], x['prices']) for x in q])
        or expected(q, *a, **k),
    )
    monkeypatch.setenv('PAGE_READS_CJK_MODEL', FLASH)
    read_pages(
        tmp_path,
        monkeypatch,
        [(1, 'cjk'), (2, 'haw')],
        lambda body, n: {
            'choices': [{'message': {'content': READING}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 900, 'completion_tokens': 300, 'cost': 0.002},
        },
    )
    assert asked and all(
        a
        == [
            ('page_reading_cjk_v1.md', FLASH, (0.000001, 0.000002)),
            ('page_reading_v1.md', 'anthropic/claude-sonnet-5.5', (0.000001, 0.000004)),
        ]
        for a in asked
    )


# ---------------------------------------------------------------- the whole chain, run_api.sh with a fake OpenRouter
FAKE = """
import os, sys, json, io, urllib.request
class _R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
def _urlopen(req, *a, **k):
    url = req.full_url if hasattr(req, 'full_url') else str(req)
    if url.endswith('/models'):
        d = {'data': [{'id': m, 'pricing': {'prompt': '0.000002', 'completion': '0.00001'}, 'context_length': 1000000,
                       'architecture': {'input_modalities': ['text', 'image']}, 'top_provider': {'max_completion_tokens': 64000},
                       'supported_parameters': ['max_tokens', 'temperature', 'reasoning']} for m in ('anthropic/claude-sonnet-5.5', 'anthropic/claude-sonnet-5.6')]}
    elif url.endswith('/key'): d = {'data': {'limit_remaining': 100.0}}
    elif url.endswith('/credits'): d = {'data': {'total_credits': 100, 'total_usage': 0}}
    else:
        body = json.loads(req.data)
        with open(os.environ['FAKE_LOG'], 'a') as f: f.write(body['model'] + chr(10))
        text = os.environ['FAKE_READING'] if 'Transcribe the text on this scanned page' in json.dumps(body) else chr(96) * 3 + 'json' + chr(10) + json.dumps({'document': {'lang': 'ko', 'title': 'Synthetic CJK OCR test'}}) + chr(10) + chr(96) * 3
        d = {'model': body['model'], 'choices': [{'message': {'content': text}, 'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 1000, 'completion_tokens': 200, 'cost': 0.002}}
    return _R(json.dumps(d).encode())
urllib.request.urlopen = _urlopen
"""


def test_the_whole_chain_reads_a_cjk_scan_and_says_so_in_review_md(tmp_path):
    (tmp_path / 'fake').mkdir()
    (tmp_path / 'fake' / 'sitecustomize.py').write_text(FAKE)
    src = cjk_layer(str(tmp_path / 'book.pdf'), lines=LINES * 3)
    reading = '\n'.join([READING] * 3)
    env = dict(
        os.environ,
        PYTHONPATH=str(tmp_path / 'fake'),
        FAKE_LOG=str(tmp_path / 'requests.log'),
        FAKE_READING=reading,
        VERAPDF='off',
        RUN_DIR=str(tmp_path / 'run'),
        INTAKE='off',
        AUTO='1',
        LANG_TAGS='off',
        OPENROUTER_API_KEY='test-not-a-key',
        COST_HISTORY=str(tmp_path / 'ledger.jsonl'),
        RUNS_DIR=str(tmp_path / 'runs'),
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''),
    )
    for k in ('REPLY', 'FROM', 'REVIEW', 'PAGE_READS', 'PAGE_READS_CJK_MODEL', 'KEEP'):
        env.pop(k, None)
    r = subprocess.run(
        ['bash', 'run_api.sh', src, 'book', 'c119'], cwd=HERE, env=env, capture_output=True, text=True, timeout=600
    )
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert (
        open(tmp_path / 'requests.log').read().split() == ['anthropic/claude-sonnet-5.6'] * 2
    )  # the work order and the page
    assert '1 CJK page · anthropic/claude-sonnet-5.6' in r.stdout
    R = tmp_path / 'run'
    rec = json.load(open(R / 'record.json'))
    pr = rec['apply']['page_readings'][0]
    assert pr['kind'] == 'cjk' and pr['matched'] == 9 and pr['changed'] > 0 and not pr.get('draft')
    out = next(p for p in os.listdir(R) if p.endswith('_remediated.pdf'))
    t = page_text(str(R / out))
    assert t.count('博物館과') == 3 and 'MEE' not in t
    md = open(R / 'review.md', encoding='utf-8').read()
    assert 'CJK page readings: a person who reads the language checked each page read by the AI' in md
    assert '1 of 1 scanned CJK pages read by the AI' in md and '. CJK Pages Read by the AI (1 pages' in md
    assert 'mostly Hawaiian' not in md  # the Hawaiian row stays away


def test_each_word_keeps_its_own_space(tmp_path):
    """Two OCR boxes of one printed word keep the space between them: dropping it made pdfium drop characters whose box
    overlaps the next word's (a real OCRmyPDF layer, 2026-11-22). Every character of the reading is there."""
    src = cjk_layer(str(tmp_path / 'ocr.pdf'), lines=[['大韓民國의', '首都'], ['날', '博物', '館과', '公園으로']])
    wo = tmp_path / 'wo.json'
    wo.write_text(
        json.dumps(
            {'page_readings': [{'page': 1, 'text': '大韓民國의 首都\n날 博物館과 公園으로', 'kind': 'cjk'}]},
            ensure_ascii=False,
        )
    )
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    assert json.load(open(out + '.log.json'))['page_readings'][0]['changed'] == 0  # the OCR read every word right
    assert '博物 館과' in page_text(out)


def test_a_word_kept_as_printed_is_read_once(tmp_path):
    """#227: the OCR's line and the reading's have as many words by chance. 市 stays, because "GARDEN" can't take its place, and 花園
    doesn't become 花園市 beside it."""
    src = cjk_layer(str(tmp_path / 'ocr.pdf'), lines=[['花園', '市', 'GARDENCITY'], ['山門', '右橋']], spaced=True)
    wo = tmp_path / 'wo.json'
    wo.write_text(
        json.dumps(
            {'page_readings': [{'page': 1, 'text': '花園市 GARDEN CITY\n山門 石橋', 'kind': 'cjk'}]}, ensure_ascii=False
        )
    )
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    r = json.load(open(out + '.log.json'))['page_readings'][0]
    assert (
        cjkocr.letters(page_text(out)) == '花園市山門石橋' and r['changes'] == [['右橋', '石橋']] and r['unplaced'] == 0
    )
    v = json.load(open(out + '.verify.json'))
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []


def test_furigana_read_as_its_own_line_is_blanked(tmp_path):
    """Japanese with furigana: the OCR read the small kana above the line as a line of its own (drawn at a much smaller
    size); the reading leaves furigana out, so that line is not paired, and its words are blanked: a screen reader
    reads 今日 once, not 今日きょう."""
    lines = [['きょう', 'かぜ'], ['今日は', '朝から', '風が', '強く'], ['山の', '上には'], ['白い', '雲が']]
    src = cjk_layer(str(tmp_path / 'ocr.pdf'), lines=lines, sizes={0: 5})
    wo = tmp_path / 'wo.json'
    wo.write_text(
        json.dumps(
            {'page_readings': [{'page': 1, 'text': '今日は朝から風が強く\n山の上には\n白い雲が', 'kind': 'cjk'}]},
            ensure_ascii=False,
        )
    )
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    r = json.load(open(out + '.log.json'))['page_readings'][0]
    t = page_text(out)
    assert r['furigana_lines'] == 1 and 'きょう' not in t and 'かぜ' not in t and '今日は' in t
    v = json.load(open(out + '.verify.json'))
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []


def test_a_small_line_that_is_not_kana_is_kept(tmp_path):
    lines = [['注1', '出典'], ['今日は', '朝から'], ['山の', '上には'], ['白い', '雲が']]  # a footnote: small, not kana
    src = cjk_layer(str(tmp_path / 'ocr.pdf'), lines=lines, sizes={0: 5})
    wo = tmp_path / 'wo.json'
    wo.write_text(
        json.dumps(
            {'page_readings': [{'page': 1, 'text': '今日は朝から\n山の上には\n白い雲が', 'kind': 'cjk'}]},
            ensure_ascii=False,
        )
    )
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    assert json.load(open(out + '.log.json'))['page_readings'][0]['furigana_lines'] == 0 and '出典' in page_text(out)


def test_finishing_a_review_passes_the_approved_drafts_to_apply(tmp_path, monkeypatch):
    from review import sessions as S, core

    R = str(tmp_path / 'run')
    p = S.P(R)
    os.makedirs(p['sessions'])
    os.makedirs(os.path.join(R, '_intake'))
    core.save(os.path.join(R, 'record.json'), {'document': {'output': 'b_remediated.pdf'}})
    core.save(
        os.path.join(R, '_intake', 'intake.json'),
        {
            'review': {
                'ocr_text_approved': {'verdict': 'approved', 'reads': ['Japanese'], 'cjk_drafts': [4, 9]},
                'cjk_readings_approved': {str(n): [{'sha256': cjkocr.reading_sha(DRAFT)}] for n in (9, 4)},
            }
        },
    )
    core.save(os.path.join(p['sessions'], '003.workorder.json'), {'source': {'sha256': 'abc'}})
    core.save(p['ai'], {})
    monkeypatch.setattr(S, 'check_basis', lambda R, rec, pdf: ({'input': {'sha256': 'abc'}}, 'in.pdf', {}))
    monkeypatch.setattr(S, 'fulltext_for', lambda *a: None)
    seen = {}

    def fake_run(args, say, what, quiet=False, env=None):
        seen['env'] = env
        raise S.Refused('stop here')

    monkeypatch.setattr(S, '_run', fake_run)
    with pytest.raises(S.Refused, match='stop here'):
        S.reapply(R, {'id': '003', 'review': {}}, say=lambda *a: None)
    assert seen['env'] == {
        'APPLY_CJK_CHECKED': approved(DRAFT, 4) + ',' + approved(DRAFT, 9),
        'APPLY_OCR_CORRECTIONS': '',
    }  # #210: none, set empty so none is inherited


def test_the_audit_also_lists_the_pages_the_cjk_stop_named(tmp_path):
    """#173, Sample T12: handwritten Japanese re-OCR'd with jpn+eng gave 9-11 CJK characters a page, under CJK_READ_MIN; the
    pages intake's CJK stop named (intake.json reocr.cjk_stop_pages, beside the PDF) are read whenever they hold any."""
    d = tmp_path / '_intake'
    d.mkdir()
    src = cjk_layer(str(d / 'intake.pdf'), lines=LINES[:1])  # one line: fewer than 20 CJK characters
    A = tmp_path / '_audit'
    run('audit.py', src, A)
    assert json.load(open(A / 'page_reads.json'))['pages'] == []  # no stop recorded: under the bar, not read
    (d / 'intake.json').write_text(json.dumps({'reocr': {'pages': [1], 'language': 'jpn+eng', 'cjk_stop_pages': [1]}}))
    A2 = tmp_path / '_audit2'
    run('audit.py', src, A2)
    pr = json.load(open(A2 / 'page_reads.json'))
    assert [(p['page'], p['kind'], p.get('cjk_stop')) for p in pr['pages']] == [
        (1, 'cjk', True)
    ] and 'CJK stop named' in pr['rule']


# ------------------------------------------------------------------ #227: what the finished page doesn't hold of a reading is counted and listed
def placed(tmp_path, lines, reading, **env):
    """apply.py on an invented page: (the page's row in the log, the finished page's characters, the log)."""
    src, wo, out = str(tmp_path / 'ocr.pdf'), tmp_path / 'wo.json', str(tmp_path / 'out.pdf')
    if not os.path.exists(src):
        cjk_layer(src, lines=lines)  # made once: its font carries the time it was made
    wo.write_text(json.dumps({'page_readings': [{'page': 1, 'text': reading, 'kind': 'cjk'}]}, ensure_ascii=False))
    r = subprocess.run(
        [sys.executable, os.path.join(HERE, 'apply.py'), src, str(wo), out],
        capture_output=True,
        text=True,
        cwd=HERE,
        env=dict(os.environ, VERAPDF='off', **env),
    )
    assert r.returncode == 0, r.stderr[-2000:]
    log = json.load(open(out + '.log.json'))
    return log['page_readings'][0], cjkocr.letters(page_text(out)), log


NOTICE = 'Characters of AI readings not placed (1 page)'
EIGHT = [
    w.split()
    for w in (
        'The harbor was quiet that morning',
        'and the boats stayed on the sand',
        'A letter came from the island',
        'asking for rope and lamp oil',
        '12 345 6789',
        'so it was sent back unopened',
        'The rain began before the evening',
        'and the road was closed again',
    )
]
FOUR = [
    'hsin 心 the mind of the master',
    'tao 道 the way that was lost',
    'li 理 a pattern in the stone',
    'jen 仁 to be kind to others',
]


@pytest.mark.parametrize(
    'lines, reading, draft, gone',
    [
        ([['山門', '石橋'], ['大火', '木材']], '山門 石橋\n大火 木材', False, ''),  # the OCR had every character
        ([['山門', '右橋'], ['大火', '木材']], '山門 石橋\n大火 木材', False, ''),  # one put right: nothing is missing
        ([['山門', '石橋'], ['大火', '木材']], '山門 石橋\n祠堂\n大火 木材', False, '祠堂'),  # a line the OCR missed
        (
            [['山門', '石橋'], ['大火', '木材']],
            '山門 石橋\n山門\n大火 木材',
            False,
            '山門',
        ),  # the same word printed twice, read once by the OCR
        (
            [['山山', '石橋'], ['大火', '木材']],
            '山山 石橋\n大火 木材\n山',
            False,
            '山',
        ),  # one character, repeated elsewhere
        (
            [['首都3', '山門'], ['大火', '木材']],
            '首部 山門\n大火 木材',
            False,
            '部',
        ),  # the word keeps the OCR's text for its note number
        (
            [['li', '3B', 'pattern'], ['tao', 'iB', 'way']],
            'li 理 pattern\ntao 道 way',
            False,
            '理',
        ),  # one of two placed
        (
            [['The', 'ship', 'left'], ['at', 'noon', 'today']],
            'The ship left\nat noon today',
            False,
            '',
        ),  # no such character in the reading
        (
            [['大火', '木材'], ['山門', '石橋'], ['祠堂', '族譜']],
            '祠堂 族譜\n大火 木材\n山門 石橋',
            True,
            '',
        ),  # another order, all of it on the page
        ([['iB', 'Wi']], '山門 石橋\n大火 木材', True, '山門石橋大火木材'),  # noise only
        (
            [['44', '祠堂3'], ['山門', '石橋'], ['大火', '木材']],
            '44\n山門 石橋\n祠堂\n大火 木材',
            False,
            '',
        ),  # 祠堂 stands on the line matched to the page number
    ],
)
def test_the_readings_characters_missing_from_the_page_are_counted(tmp_path, lines, reading, draft, gone):
    r, text, log = placed(tmp_path, lines, reading)
    assert bool(r.get('draft')) is draft and r['reading_chars'] == len(cjkocr.letters(reading))
    assert r['unplaced'] == len(gone) and ''.join(x['chars'] for x in r.get('unplaced_lines') or []) == gone
    assert all(reading.split('\n')[x['n']] == x['line'] for x in r.get('unplaced_lines') or [])
    assert [d['pages'] for d in log['deferred'] if d['what'] == NOTICE] == (
        [[1]] if gone and not draft else []
    )  # a draft is listed as a draft, not twice


def test_seven_of_eight_lines_matched_and_nothing_attached_is_said(tmp_path):
    """Review 22 N3: eight English lines, a reading of other lines. Enough lines match by chance for the page to be no draft,
    nothing is written, and every Chinese character of the reading is missing."""
    r, text, log = placed(tmp_path, EIGHT, '\n'.join(FOUR * 3))
    assert r['lines'] == 8 and r['matched'] == 7 and not r.get('draft') and r['changed'] == 0 and text == ''
    assert (r['unplaced'], r['reading_chars'], len(r['unplaced_lines'])) == (12, 12, 12)
    assert any(d['what'] == NOTICE and 'PDF 1, 12 of 12' in d['why'] for d in log['deferred'])


def test_a_reading_line_broken_in_two_keeps_what_the_ocr_has_of_it(tmp_path):
    """The OCR has one line where the reading has two: the second half has no line of its own. The OCR's words for it stay
    (cjkocr.side_by_side); a half the OCR misread is named, as before."""
    r, text, _ = placed(tmp_path, [['山門', '石橋'], ['大火', '木材']], '山門\n石橋\n大火 木材')
    assert text == '山門石橋大火木材' and r['unplaced'] == 0
    (tmp_path / 'b').mkdir()
    r, text, _ = placed(tmp_path / 'b', [['山門', '右矯'], ['大火', '木材']], '山門\n石橋\n大火 木材')
    assert r['unplaced_lines'] == [{'n': 1, 'line': '石橋', 'chars': '石橋'}] and '石橋' not in text


GAP = '□' * 5  # a word drawn nowhere: a column gap of its width


def columns(tmp_path, lines, reading):
    """placed() for an invented page whose '|' words are column gaps, then verify.py: (the page's row in the log, the page's CJK)."""
    cjk_layer(
        str(tmp_path / 'ocr.pdf'),
        lines=[[GAP if w == '|' else w for w in line.split(' ')] for line in lines],
        spaced=True,
        sizes={n: 6 for n in range(len(lines))},
        missed={(n, k) for n, line in enumerate(lines) for k, w in enumerate(line.split(' ')) if w == '|'},
    )
    r, text, _ = placed(tmp_path, None, '\n'.join(reading))
    run('verify.py', str(tmp_path / 'ocr.pdf'), str(tmp_path / 'out.pdf'))
    v = json.load(open(str(tmp_path / 'out.pdf') + '.verify.json'))
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []
    return r, text


def test_two_languages_side_by_side_both_get_their_reading(tmp_path):
    """#227: the OCR reads across the columns, the reading goes down them. The second column's words take their own lines, and a misread one
    is put right; before, they were all taken out, with the page still counted as matched."""
    r, text = columns(
        tmp_path,
        ['The library opens | 圖書舘 開放', 'Books are lent | 書籍 借閱'],
        ['The library opens', 'Books are lent', '圖書館開放', '書籍借閱'],
    )
    assert (
        text == '圖書館開放書籍借閱'
        and r['changes'] == [['圖書舘', '圖書館']]
        and (r['unplaced'], r['reading_chars']) == (0, 9)
    )
    assert sorted(r['parts']) == [[0, 2, 2], [1, 3, 2]] and 'kept_elsewhere' not in r


def test_a_word_that_stays_is_logged_and_not_counted_as_missing(tmp_path):
    r, text = columns(
        tmp_path,
        ['The library opens | 櫃檯', 'Books are lent'],
        ['The library opens', 'Books are lent', '請歸還書籍至服務櫃檯'],
    )
    assert (
        text == '櫃檯' and r['changes'] == [] and (r['kept_elsewhere'], r['kept_elsewhere_list']) == (1, [[0, '櫃檯']])
    )
    assert (
        r['unplaced_lines'] == [{'n': 2, 'line': '請歸還書籍至服務櫃檯', 'chars': '請歸還書籍至服務'}]
        and 'parts' not in r
    )


def test_an_item_number_read_as_a_character_goes_in_a_column_too(tmp_path):
    r, text = columns(
        tmp_path,
        ['The library opens | 口 圖書館 開放', 'Books are lent | 日 服務 櫃檯'],
        ['The library opens', 'Books are lent', '① 圖書館開放', '② 服務櫃檯'],
    )
    assert text == '圖書館開放服務櫃檯' and sorted(r['changes']) == [['口', ''], ['日', '']]


def test_a_word_the_columns_line_does_have_stays(tmp_path):
    """As many words by chance: 市 meets "GARDEN", which it can't become. The line holds 市, so it is no item number."""
    r, text = columns(
        tmp_path,
        ['The library opens | 花園 市 GARDENCITY', 'Books are lent'],
        ['The library opens', 'Books are lent', '花園市 GARDEN CITY'],
    )
    assert text == '花園市' and r['changes'] == [] and r['parts'] == [[0, 2, 3]] and r['unplaced'] == 0


def test_a_character_read_as_a_mark_stays_in_a_line_that_is_not_cut(tmp_path):
    r, text, _ = placed(tmp_path, [['一', '山門', '石橋'], ['大火', '木材']], '- 山門 石橋\n大火 木材')
    assert text == '一山門石橋大火木材' and r['changes'] == []


def test_a_reading_line_written_on_another_line_is_counted_there(tmp_path):
    """The reading's first line is paired with an OCR line of Latin words, which can't take its characters; the column below has them."""
    r, text = columns(
        tmp_path, ['Tosho N Library', 'Books are lent | 圖書館 開放'], ['Tosho N 圖書館 開放', 'Books are lent']
    )
    assert text == '圖書館開放' and r['parts'] == [[1, 0, 2]] and r['unplaced'] == 0


def test_a_turned_line_is_not_cut(tmp_path):
    """The words' places are measured along the page, so a turned line's gaps aren't known: two characters don't stay in it, as in a line
    without a gap."""
    src = cjk_layer(
        str(tmp_path / 'ocr.pdf'),
        lines=[['The', 'library', 'opens', GAP, '櫃檯'], ['Books', 'are', 'lent']],
        spaced=True,
        sizes={0: 6, 1: 6},
        missed={(0, 3)},
    )
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        form = pdf.pages[0].obj.Resources.XObject.OCR
        form.write(form.read_bytes().replace(b' 72 700 Td', b' 0.99 0.1 -0.1 0.99 72 700 Tm', 1))
        pdf.save(src)
    r, text, _ = placed(tmp_path, None, 'The library opens\nBooks are lent\n請歸還書籍至服務櫃檯')
    assert text == '' and r['changes'] == [['櫃檯', '']] and 'kept_elsewhere' not in r


def test_upright_text_is_cut_along_its_own_line(tmp_path):
    """OCRmyPDF turns an upright line with cm, outside the text object: its places run down the column. Two tiers it read as one line are cut."""
    src = cjk_layer(
        str(tmp_path / 'ocr.pdf'),
        lines=[['圖書館', '開放', GAP, '服務', '櫃臺'], ['書籍', '借閱', GAP, '閱覽室', '安靜']],
        spaced=True,
        sizes={0: 6, 1: 6},
        missed={(0, 2), (1, 2)},
    )
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        form = pdf.pages[0].obj.Resources.XObject.OCR
        body = form.read_bytes()
        for n in (0, 1):
            body = body.replace(
                b'BT 3 Tr 72 %d Td' % (700 - 30 * n), b'Q q 0 -1 1 0 %d 720 cm BT 3 Tr 0 0 Td' % (500 - 30 * n)
            )
        form.write(b'q ' + body + b' Q')
        pdf.save(src)
    r, text, _ = placed(tmp_path, None, '圖書館開放\n書籍借閱\n服務櫃檯\n閱覽室安靜')
    assert (
        text == '圖書館開放服務櫃檯書籍借閱閱覽室安靜'
        and sorted(r['parts']) == [[0, 2, 2], [1, 1, 2]]
        and r['changes'] == [['櫃臺', '櫃檯']]
    )


def test_a_line_the_ai_left_out_can_be_read_as_a_like_one_and_is_listed(tmp_path):
    """A limit (docs/cjk-ocr.md): 第三章 is printed and the AI left it out; the OCR missed 第四章, which the AI has. The words it replaced are listed."""
    from review import ocr as O

    reading = ['The library opens', 'Books are lent', '第四章 圖書館之歷史']
    r, text = columns(tmp_path, ['The library opens | 第三章 圖書館之將來', 'Books are lent'], reading)
    assert (
        text == '第四章圖書館之歷史'
        and r['unplaced'] == 0
        and r['changes'] == [['第三章', '第四章'], ['圖書館之將來', '圖書館之歷史']]
    )
    (page,) = O.cjk_removed(
        {
            'apply': {'page_readings': [r]},
            'workorder': {'page_readings': [{'page': 1, 'text': '\n'.join(reading), 'kind': 'cjk'}]},
        }
    )
    assert [(w['word'], w['by']) for w in page['words']] == [('第三章', '第四章'), ('圖書館之將來', '圖書館之歷史')]


# The person is shown every line the rule above acted on (lib/cjkocr.py across), so that what can go wrong there can be found
def across(r, reading):
    from review import ocr as O

    return O.cjk_removed(
        {
            'apply': {'page_readings': [r]},
            'workorder': {'page_readings': [{'page': 1, 'text': '\n'.join(reading), 'kind': 'cjk'}]},
        }
    )


part = lambda ocr, by, line, n, first=False: {'ocr': ocr, 'by': by, 'line': line, 'n': n, 'first': first}


def test_stray_characters_that_stay_are_shown(tmp_path):
    """Drawback 1: 櫃檯 stays, right or not, and no word of the page was replaced: the page is listed for that alone."""
    reading = ['The library opens', 'Books are lent', '請歸還書籍至服務櫃檯']
    r, text = columns(tmp_path, ['The library opens | 櫃檯', 'Books are lent'], reading)
    (page,) = across(r, reading)
    assert (
        text == '櫃檯'
        and (page['words'], page['total']) == ([], 0)
        and page['stayed'] == [{'word': '櫃檯', 'line': 'The library opens 櫃檯'}]
        and 'parts' not in page
    )


def test_a_like_line_read_in_place_of_one_left_out_is_shown_first(tmp_path):
    """Drawback 2: 第三章 is printed, 第四章 is read."""
    reading = ['The library opens', 'Books are lent', '圖書館開放', '第四章 圖書館之歷史']
    r, _ = columns(tmp_path, ['The library opens | 圖書館 開放', 'Books are lent | 第三章 圖書館之將來'], reading)
    (page,) = across(r, reading)
    assert page['parts'] == [
        part('第三章 圖書館之將來', '第四章 圖書館之歷史', 'Books are lent 第三章 圖書館之將來', 3, True),
        part('圖書館 開放', '圖書館 開放', 'The library opens 圖書館 開放', 2),
    ]


def test_a_part_with_the_ais_own_misreading_is_shown(tmp_path):
    """Drawback 3: the AI's 圖書管, listed also where the OCR read the same and no word was replaced."""
    (tmp_path / 'b').mkdir()
    for d, word, changes in ((tmp_path, '圖書館', [['圖書館', '圖書管']]), (tmp_path / 'b', '圖書管', [])):
        reading = ['The library opens', 'Books are lent', '圖書管每日開放']
        r, text = columns(d, [f'The library opens | {word} 每日開放', 'Books are lent'], reading)
        (page,) = across(r, reading)
        assert (
            text == '圖書管每日開放'
            and r['changes'] == changes
            and page['parts'] == [part(f'{word} 每日開放', '圖書管 每日開放', f'The library opens {word} 每日開放', 2)]
            and page['total'] == len(changes)
        )


def test_a_page_without_lines_across_columns_and_an_older_result_show_none(tmp_path):
    reading = ['山門 石橋', '大火 木材']
    r, _, _ = placed(tmp_path, [['山門', '右橋'], ['大火', '木材']], '\n'.join(reading))
    (page,) = across(r, reading)
    assert (
        not {'parts', 'parts_text', 'kept_elsewhere_list'} & set(r)
        and set(page) == {'page', 'reading', 'total', 'words'}
        and page['total'] == 1
    )
    (tmp_path / 'b').mkdir()
    reading = ['The library opens', 'Books are lent', '圖書館開放', '請歸還書籍至服務櫃檯']
    r, _ = columns(tmp_path / 'b', ['The library opens | 圖書館 開放', 'Books are lent | 櫃檯'], reading)
    (page,) = across(r, reading)
    assert len(page['parts']) == len(page['stayed']) == 1
    r.pop('parts_text')
    (page,) = across(r, reading)
    assert (
        'parts' not in page and page['stayed'][0]['word'] == '櫃檯'
    )  # a result from before the parts' text was kept still opens


def test_a_page_with_no_ocr_line_is_a_draft_with_its_characters_counted(tmp_path):
    r, _, log = placed(tmp_path, [[]], '山門 石橋')
    assert (
        r['draft']
        and r['lines'] == 0
        and (r['unplaced'], r['reading_chars']) == (4, 4)
        and not any(d['what'] == NOTICE for d in log['deferred'])
    )


def test_an_approval_attaches_a_draft_and_changes_nothing_on_a_page_attached_in_part(tmp_path):
    (tmp_path / 'a').mkdir()
    (tmp_path / 'b').mkdir()
    r, text, log = placed(
        tmp_path / 'a', [['iB', 'Wi']], '山門 石橋\n大火 木材', APPLY_CJK_CHECKED=approved('山門 石橋\n大火 木材')
    )
    assert (
        r['checked_draft']
        and r['unplaced'] == 0
        and r['reading_chars'] == 8
        and not any(d['what'] == NOTICE for d in log['deferred'])
    )
    part = ([['山門', '石橋'], ['大火', '木材']], '山門 石橋\n祠堂\n大火 木材')
    r1, t1, _ = placed(tmp_path / 'b', *part)
    before = (tmp_path / 'b' / 'out.pdf').read_bytes()
    r2, t2, _ = placed(tmp_path / 'b', *part, APPLY_CJK_CHECKED=approved(part[1]))
    assert r1 == r2 and t1 == t2 and r1['unplaced'] == 2 and (tmp_path / 'b' / 'out.pdf').read_bytes() == before


def test_text_hidden_as_decoration_is_on_the_page():
    assert cjkocr.unplaced('山門\n大火 木材', {1: '大火木材'}, ['山門12']) == (
        6,
        0,
        [],
    )  # a running head, an artifact by then
    assert cjkocr.unplaced('山門\n山門\n大火', {2: '大火'}, ['山門'])[1:] == (
        2,
        [{'n': 1, 'line': '山門', 'chars': '山門'}],
    )  # each place counts once
    assert (
        cjkocr.unplaced('ア・イ', {}, [])[:2] == (2, 2)
        and cjkocr.unplaced('', {}, ['山']) == (0, 0, [])
        and cjkocr.unplaced(None, {}, []) == (0, 0, [])
    )


def test_what_stands_on_a_line_matched_to_one_without_cjk_is_on_the_page():
    """239r F5: a page number matched to an OCR line that keeps four characters. The page said 32 characters missing, and 28 were."""
    reading, paired = '44\n山門 石橋\n祠堂 族譜\n大火 木材', {0: '祠堂族譜 any', 1: '山門', 3: '大火'}
    assert cjkocr.unplaced(reading, paired, []) == (
        12,
        4,
        [{'n': 1, 'line': '山門 石橋', 'chars': '石橋'}, {'n': 3, 'line': '大火 木材', 'chars': '木材'}],
    )
    assert cjkocr.unplaced(reading, {**paired, 0: '44 any'}, [])[1] == 8  # it holds none: 祠堂 族譜 is missing


def test_the_review_page_gets_partly_attached_readings_apart_from_the_drafts():
    from review import ocr as O

    L = [{'n': 1, 'line': '祠堂', 'chars': '祠堂'}]
    rows = [
        {'page': 1, 'draft': True, 'share': 0.1, 'unplaced': 2, 'reading_chars': 2, 'unplaced_lines': L},
        {'page': 2, 'unplaced': 2, 'reading_chars': 6, 'unplaced_lines': L},
        {'page': 3, 'unplaced': 0, 'reading_chars': 6},
        {'page': 4, 'checked_draft': True, 'unplaced': 0, 'reading_chars': 6},
        {'page': 5},
    ]  # 5: an older record
    rec = {
        'apply': {'page_readings': [{'kind': 'cjk', **x} for x in rows]},
        'workorder': {'page_readings': [{'page': p, 'text': '山門\n祠堂', 'kind': 'cjk'} for p in range(1, 6)]},
    }
    assert (
        O.cjk_unplaced(rec) == [{'page': 2, 'reading': '山門\n祠堂', 'chars': 2, 'of': 6, 'lines': L}]
        and O.cjk_unplaced(None) == []
    )
    drafts = [x['page'] for x in O.cjk_drafts(rec)]
    assert drafts == [1, 4]
    with pytest.raises(ValueError, match='not a CJK draft page'):
        O.check(
            {
                'verdict': 'approved',
                'reviewer': 'Kim',
                'reason': 'read',
                'reads': ['Chinese'],
                'cjk_readings': [{'page': 2, 'sha256': cjkocr.reading_sha('山門\n祠堂'), 'choice': 'use'}],
            },
            {'ocr': {'pages_with_ocr_text': [1, 2]}},
            9,
            '2026-12-18',
            drafts=[
                {
                    'page': p,
                    'sha256': cjkocr.reading_sha('山門\n祠堂'),
                    'attached': p == 4,
                    'newer': False,
                    'corrected': False,
                }
                for p in drafts
            ],
        )


def test_the_report_the_record_and_the_saved_reply_say_the_same(tmp_path):
    """A batch of one book with one extra line in the reading, and again from its own saved replies: record.json, review.md and the list
    of deferrals name the page and the count."""
    (tmp_path / 'fake').mkdir()
    (tmp_path / 'fake' / 'sitecustomize.py').write_text(FAKE)
    src = cjk_layer(str(tmp_path / 'book.pdf'), lines=LINES * 3)
    got = {}
    env = dict(
        os.environ,
        PYTHONPATH=str(tmp_path / 'fake'),
        FAKE_LOG=str(tmp_path / 'requests.log'),
        FAKE_READING='\n'.join([READING] * 3 + ['祠堂 族譜']),
        VERAPDF='off',
        INTAKE='off',
        AUTO='1',
        PAGE_READS='1',
        LANG_TAGS='off',
        OPENROUTER_API_KEY='test-not-a-key',
        COST_HISTORY=str(tmp_path / 'ledger.jsonl'),
        RUNS_DIR=str(tmp_path / 'runs'),
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''),
    )
    for k in ('REPLY', 'FROM', 'REVIEW', 'PAGE_READS_CJK_MODEL', 'KEEP', 'RUN_DIR'):
        env.pop(k, None)
    for label, extra in (('one', {}), ('two', {'FROM': 'one'})):
        r = subprocess.run(
            ['bash', 'batch_api.sh', label, src],
            cwd=HERE,
            env={**env, **extra},
            capture_output=True,
            text=True,
            timeout=600,
        )
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
        R = tmp_path / 'runs' / 'batches' / label / 'book'
        rec = json.load(open(R / 'record.json'))
        md = open(R / 'review.md', encoding='utf-8').read()
        x = rec['apply']['page_readings'][0]
        got[label] = {
            k: x[k]
            for k in ('reading_chars', 'unplaced', 'unplaced_lines', 'changed', 'changes', 'changed_at', 'ocr_lines')
        }
        from review import ocr as O

        gone = O.cjk_removed(rec)
        assert [(r['page'], r['total'], len(r['words'])) for r in gone] == [
            (1, x['changed'], x['changed'])
        ] and f'**OCR words no longer read: {x["changed"]}.**' in md  # the same list in the report and on the page
        assert x['unplaced'] == 4 and x['unplaced_lines'] == [{'n': 9, 'line': '祠堂 族譜', 'chars': '祠堂族譜'}]
        assert (
            f'PDF 1, 4 of {x["reading_chars"]} Chinese, Japanese or Korean characters' in md
            and f'| 4 of {x["reading_chars"]}: 祠堂族譜 |' in md
            and NOTICE in md
        )
    assert (
        got['one'] == got['two']
        and open(tmp_path / 'requests.log').read().split() == ['anthropic/claude-sonnet-5.6'] * 2
    )  # the second run asked nothing


# ------------------------------------------------------------------ #227: every OCR word a reading replaced, for a person to compare with the page
def test_every_replaced_word_is_listed_past_the_old_limits(tmp_path):
    from review import ocr as O

    lines = [['漢字는', 'Kdw', 'Veltrin', '書에'] for _ in range(90)] + [['首都3', '公園으로', '날'] for _ in range(60)]
    reading = '\n'.join(['漢字는 博物館과 公園으로 文書에'] * 90 + ['首都 公園으로 날'] * 60)
    src = cjk_layer(str(tmp_path / 'ocr.pdf'), lines=lines)
    wo = {'page_readings': [{'page': 1, 'text': reading, 'kind': 'cjk'}]}
    (tmp_path / 'wo.json').write_text(json.dumps(wo, ensure_ascii=False))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, tmp_path / 'wo.json', out)
    log = json.load(open(out + '.log.json'))
    r = log['page_readings'][0]
    assert (
        r['changed'] == len(r['changes']) == len(r['changed_at']) == 270
        and r['cjk_words_kept'] == len(r['cjk_words_kept_list']) == 60
    )
    (page,) = O.cjk_removed({'apply': log, 'workorder': wo})
    assert (page['page'], page['total'], len(page['words'])) == (1, 270, 270)
    w = next(x for x in page['words'] if x['word'] == 'Veltrin')
    assert w == {
        'word': 'Veltrin',
        'by': '公園으로',
        'line': '漢字는 Kdw Veltrin 書에',
        'why': 'replaced',
        'name': True,
    }
    assert sum(x['name'] for x in page['words']) == 180 and not any(
        x['name'] for x in page['words'] if x['word'] == '書에'
    )  # three letters can be a name too
    old = {**r, 'changes': r['changes'][:200]}
    old.pop('changed_at')
    old.pop('ocr_lines')  # a record from before: cut, and it says so
    (page,) = O.cjk_removed({'apply': {'page_readings': [old]}, 'workorder': wo})
    assert (page['total'], len(page['words'])) == (270, 200) and page['words'][0]['line'] == ''
    assert (
        O.cjk_removed(None)
        == O.cjk_removed({'apply': {'page_readings': [{'page': 1, 'kind': 'cjk', 'draft': True, 'changes': []}]}})
        == []
    )


def test_an_approved_drafts_hidden_words_and_taken_out_words_say_why(tmp_path):
    from review import ocr as O

    r, _text, _log = placed(
        tmp_path,
        [['Veltrin', '12%', 'zz']],
        '山門 石橋\n大火 木材\n祠堂',
        APPLY_CJK_CHECKED=approved('山門 石橋\n大火 木材\n祠堂'),
    )
    (page,) = O.cjk_removed(
        {
            'apply': {'page_readings': [r]},
            'workorder': {'page_readings': [{'page': 1, 'text': '山門 石橋\n大火 木材\n祠堂', 'kind': 'cjk'}]},
        }
    )
    assert (
        r['checked_draft']
        and {w['why'] for w in page['words']} == {'draft'}
        and {w['word']: w['name'] for w in page['words']} == {'Veltrin': True, '12%': True, 'zz': False}
    )


@pytest.mark.parametrize(
    'word, by, reading, yes',
    [
        ('Veltrin', '山', '山門', True),
        ('Veltrin', '山', '山門 veltrin', False),
        ('Łu', '山', '山門', True),
        ('Lu', '山', '山門', False),
        ('T.', '', '山門', True),
        ('t.', '', '山門', False),
        ('12%', '', '山門', True),
        ('12', '12', '', False),
        ('１９２３', '大正', '大正', True),
        ('１９２３', '', '1923 大正', False),
        ('Ｖｅｌｔ', '山', '山門', True),
        ('3', '', '第三', True),
        ('¥', '', '山門', True),
        ('†', '', '山門', True),
        ('ve\u0301', '', 'vé', False),
        ('—', '', '山門', False),
        ('祠堂', '', '山門', True),
        ('祠堂', '', '山堂', False),
        ('祠堂', '山', '山門', False),
        ('祠', '', '山門', False),
        ('', '山', '山門', False),
    ],
)
def test_words_that_may_be_printed_come_first(word, by, reading, yes):
    assert cjkocr.may_be_printed(word, by, reading) is yes


# ------------------------------------------------------------------ review 10 F4 + review 12 F15: inside a CJK word, only its CJK characters change
@pytest.mark.parametrize(
    'word, reading, line, ok',
    [
        ('“Tang唐”', '"Tang唐"', None, False),
        ('首都”', '首都"', None, False),
        ('首都3', '首都', None, False),
        ('「Ran」', '「ラン」', None, False),
        ('MEE', '博物館과', '날 博物館과 公園으로', True),
        ('MEE,', '博物館과,', '날 博物館과, 公園으로', True),
        ('書에', '文書에', None, True),
        ('Tang', 'Tang唐', None, True),
        ('MEE3', '博物館', None, False),
        # review 12 F15: Latin-only OCR words that are English words or appear in the reading line stay untouched
        ('Tang', '唐', 'Tang 唐', False),
        ('the', '唐', 'the 唐', False),
        ('kings', '王', 'kings 王', False),
        ('Ming', '明', 'Ming 明', False),
        ('Qian', '錢', 'Qian 錢', False),
        ('Qian', '錢', '錢', True),
    ],
)
def test_a_reading_changes_only_the_cjk_characters_of_a_word(word, reading, line, ok):
    assert cjkocr.keeps_print(word, reading, line=line) is ok


def test_a_cjk_words_quotes_digits_and_latin_letters_keep_the_ocr_text(tmp_path):
    """review 10 F4 + review 12 F15: the four mixed words and Latin-only OCR words that are English ("Ming") or appear
    elsewhere on the reading line ("Qian") keep the OCR text and are logged; noise ("MEE") and CJK words are rewritten."""
    lines = [
        ['大韓民國의', '“Tang唐”', '首都”'],
        ['날', 'MEE', '首都3'],
        ['漢字는', '「Ran」', '書에'],
        ['Ming', 'Qian', '史'],
    ]
    src = cjk_layer(str(tmp_path / 'ocr.pdf'), lines=lines)
    reading = '大韓民國의 "Tang唐" 首都"\n날 博物館과 首都\n漢字는 「ラン」 文書에\n明 錢 史Qian'
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'page_readings': [{'page': 1, 'text': reading, 'kind': 'cjk'}]}, ensure_ascii=False))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    r = json.load(open(out + '.log.json'))['page_readings'][0]
    assert sorted(map(tuple, r['changes'])) == [('MEE', '博物館과'), ('書에', '文書에')], r
    assert r['cjk_words_kept'] == 7 and all(
        pair in [tuple(x) for x in r['cjk_words_kept_list']]
        for pair in [
            ('“Tang唐”', '"Tang唐"'),
            ('首都”', '首都"'),
            ('首都3', '首都'),
            ('「Ran」', '「ラン」'),
            ('Ming', '明'),
            ('Qian', '錢'),
        ]
    )
    t = page_text(out)
    assert '“Tang唐”' in t and '首都3' in t and '「Ran」' in t and '博物館과' in t and 'Ming' in t and 'Qian' in t
    v = json.load(open(out + '.verify.json'))
    assert v['text_pages_changed'] == [] and v['pixel_pages_differing'] == []
