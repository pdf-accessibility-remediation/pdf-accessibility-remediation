"""cjk_samples.py: the regression test's own Korean and Japanese documents (#74). Free, no network.

    python3 tools/cjk_samples.py --font-dir DIR [--out DIR] [--scan-out DIR] [--chrome PATH] [--only NAME]

No openly licensed book whose main language is Chinese, Japanese or Korean could be committed (2026-11-29: ScholarSpace's
24 Japanese items carry no Creative Commons license, its 14 Chinese items are CC BY-NC-ND and untagged, so intake would
have to change them, and it has no Korean item). These two documents fill the gap. Their text is written for this project
(we hold the rights), set in Noto Serif CJK (SIL Open Font License 1.1, which allows embedding and redistribution; each
font is cut to the document's characters, converted to TrueType outlines and renamed "CJK Sample Serif", see
to_truetype), and printed to tagged PDF by headless Chrome, a real producer's tag tree (Skia/PDF):

    ko-essay.pdf      Korean, horizontal: document language ko; hangul; Chinese characters alone (Hanja) that are read
                      in the document's language; a Japanese word in kana and English words, which need tags; headings,
                      a list and a table with a header row
    ja-tategaki.pdf   Japanese, vertical (tategaki, writing-mode vertical-rl): document language ja; furigana as Ruby
                      and RT tags; Chinese characters alone read in the document's language; a Korean word in hangul
                      and an English word, which need tags; a horizontal page after the vertical ones
    ko-hanja-scan.pdf Korean in mixed script (Hangul and Hanja), printed and then turned into 300-dpi page images with
                      no text (samples/scanned/): intake OCRs it with Tesseract's kor pack, which misreads Hanja, and the
                      CJK page readings (#119) read it again

--font-dir holds NotoSerifKR-Regular.otf, NotoSerifKR-Bold.otf, NotoSerifJP-Regular.otf and NotoSerifJP-Bold.otf (the
subset OTFs of github.com/notofonts/noto-cjk, Serif/SubsetOTF/KR and JP). --out defaults to ../samples/tagged, --scan-out to ../samples/scanned. Needs Chrome
and fontTools (`pip install fonttools`: this tool's only, not in requirements.txt, since nothing else uses it).
Chrome's output varies with its version, so the committed PDFs are the baseline's input, not this script's: run it
again only to make a new sample, then re-seed its baseline.
"""

import os, re, sys, argparse, subprocess, tempfile, shutil, html

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CHROME = [
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
]

STYLE = """
@font-face { font-family: Body; src: url("file://{font_dir}/{reg}"); font-weight: 400; }
@font-face { font-family: Body; src: url("file://{font_dir}/{bold}"); font-weight: 700; }
@page {{ size: A5; margin: 18mm 16mm; }}
body {{ font-family: Body; font-size: 10.5pt; line-height: 1.75; }}
h1 {{ font-size: 17pt; margin: 0 0 0.8em; }}
h2 {{ font-size: 12.5pt; margin: 1.2em 0 0.4em; }}
table {{ border-collapse: collapse; margin: 0.6em 0; }}
th, td {{ border: 0.5pt solid #444; padding: 0.2em 0.6em; text-align: left; }}
.page {{ break-after: page; }}
"""

# ------------------------------------------------------------------ the Korean document (our own text)
KO = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>한지 이야기</title><style>{style}</style></head><body>
<h1>한지 이야기</h1>
<p>한지(韓紙)는 닥나무 껍질로 만드는 우리 종이이다. 예부터 선비들은 붓, 먹, 벼루와 함께 종이를 文房四友라고 불렀다.
朝鮮 시대에는 나라에서 종이를 만드는 관청을 두기도 하였다.</p>
<h2>만드는 과정</h2>
<p>한지를 만드는 과정은 다음과 같다. 모든 과정이 손으로 이루어지며, 날씨가 좋을 때 말린 종이가 가장 질기다.</p>
<ol>
<li>닥나무를 베어 찐 뒤 껍질을 벗긴다.</li>
<li>껍질을 잿물에 삶아 부드럽게 한다.</li>
<li>방망이로 두드려 섬유를 풀고, 물에 풀어 발로 떠낸다.</li>
<li>떠낸 종이를 겹쳐 눌러 물기를 빼고 한 장씩 말린다.</li>
</ol>
<h2>다른 나라의 종이</h2>
<p>이웃 나라에도 비슷한 종이가 있다. 일본에서는 이를 わし라고 부르고, 영어로는 흔히 mulberry paper라고 옮긴다.
최근에는 미술관에서 오래된 그림을 고칠 때 한지를 쓰는 일이 늘어 conservation 분야에서도 관심이 높다.</p>
<table>
<caption>종이의 이름</caption>
<thead><tr><th scope="col">나라</th><th scope="col">이름</th><th scope="col">주원료</th></tr></thead>
<tbody>
<tr><td>한국</td><td>한지(韓紙)</td><td>닥나무</td></tr>
<tr><td>일본</td><td>わし</td><td>닥나무, 삼지닥나무</td></tr>
<tr><td>중국</td><td>宣紙</td><td>청단나무</td></tr>
</tbody></table>
<h2>오늘날의 한지</h2>
<p>오늘날 한지는 책과 편지뿐 아니라 등, 옷, 가구에도 쓰인다. 千年을 간다는 말처럼, 잘 만든 한지는 오래 두어도 색이 쉽게 변하지 않는다.
이 글은 시험을 위해 새로 쓴 것이다.</p>
</body></html>"""

# ------------------------------------------------------------------ the Japanese document, vertical (our own text)
JA = """<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>庭の四季</title><style>{style}
.v {{ writing-mode: vertical-rl; height: 170mm; }}
.v h1, .v h2 {{ margin: 0 0 0 1em; }}
.tcy {{ text-combine-upright: all; }}
@font-face {{ font-family: Hangul; src: url("file://{font_dir}/NotoSerifKR-Regular.otf"); }}
.hangul {{ font-family: Hangul; }}
</style></head><body>
<div class="v page">
<h1>庭の四季</h1>
<p>祖母の家の庭には、小さな池と古い<ruby>石灯籠<rt>いしどうろう</rt></ruby>がある。春になると、池のまわりに
<ruby>菫<rt>すみれ</rt></ruby>が咲き、<span class="tcy">4</span>月の終わりには藤の花が棚から垂れ下がる。</p>
<p>夏の夕方、祖母は縁側に座って<ruby>団扇<rt>うちわ</rt></ruby>を使いながら、昔の話をしてくれた。
若いころ一年だけ過ごした釜山では、近所の人に<span class="hangul">김치</span>の漬け方を習ったという。</p>
<h2>秋と冬</h2>
<p>秋には楓が赤く色づき、池の水面に落ちた葉が<ruby>錦<rt>にしき</rt></ruby>のように広がる。冬の朝、
石灯籠に積もった雪を見ると、祖母はいつも「雪見」という言葉を口にした。</p>
</div>
<div class="v page">
<h2>庭の手入れ</h2>
<p>庭は手をかけなければすぐに荒れる。祖母は毎朝、落ち葉を掃き、苔に水をやった。苔は乾くと茶色になるが、
雨のあとには驚くほど青くなる。英語でmossと呼ばれるこの植物を、祖母は家族のように大切にしていた。</p>
<p>この文章は試験のために新しく書いたものである。</p>
</div>
<h2>付記</h2>
<p>この資料は、縦書きの文書を処理する流れを確かめるために作った。最後のページだけ横書きにしてある。</p>
</body></html>"""

# ------------------------------------------------------------------ the scanned Korean page with Hanja (our own text)
KO_HANJA = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>韓紙의 歷史</title><style>{style}
body {{ font-size: 11.5pt; line-height: 1.9; }}
</style></head><body>
<div class="page">
<h1>韓紙의 歷史</h1>
<p>韓紙는 닥나무의 껍질을 原料로 하여 만든 우리 固有의 종이이다. 三國時代에 이미 종이를 만드는 技術이 있었으며,
高麗時代에는 그 品質이 뛰어나 中國에까지 이름이 알려졌다. 朝鮮時代에는 造紙署라는 官廳을 두어 나라에서 쓰는
종이를 만들게 하였다.</p>
<p>韓紙의 特徵은 질기고 오래 간다는 데 있다. 닥나무 纖維가 길고 서로 단단히 얽혀 있어서, 잘 만든 종이는 千年이
지나도 쉽게 傷하지 않는다. 그래서 옛 書冊과 文書가 오늘날까지 傳해질 수 있었다.</p>
</div>
<h2>製造 過程</h2>
<p>닥나무를 베어 쪄서 껍질을 벗긴 뒤, 잿물에 삶아 부드럽게 한다. 이것을 방망이로 두드려 纖維를 풀고, 물에 풀어
발로 한 장씩 떠낸다. 떠낸 종이는 여러 장을 겹쳐 눌러 물기를 빼고, 볕이 좋은 날 말린다.</p>
<p>마지막으로 말린 종이를 방망이로 다시 두드려 表面을 고르게 한다. 이 過程을 搗砧이라고 하는데, 종이가 더욱 단단해지고
붓이 잘 나가게 된다. 地方마다 原料와 方法이 조금씩 달라서, 全州와 原州의 韓紙는 오늘날에도 그 이름이 널리 알려져 있다.</p>
<h2>오늘날의 韓紙</h2>
<p>近來에는 韓紙가 美術品의 保存과 修理에도 쓰인다. 外國의 博物館에서도 오래된 그림을 고칠 때 韓紙를 찾는 일이
늘고 있다. 이 글은 試驗을 위하여 새로 쓴 것이다.</p>
</body></html>"""

DOCS = {
    'ko-essay': (KO, 'NotoSerifKR-Regular.otf', 'NotoSerifKR-Bold.otf'),
    'ja-tategaki': (
        re.sub(
            r'<p>.*?</p>', lambda m: m.group(0).replace('\n', ''), JA, flags=re.S
        ),  # Japanese has no space at a line break
        'NotoSerifJP-Regular.otf',
        'NotoSerifJP-Bold.otf',
    ),
}  # its one hangul word (김치) in NotoSerifKR-Regular,
#   with no lang attribute: the pipeline finds its language
DOCS['ko-hanja-scan'] = (KO_HANJA, 'NotoSerifKR-Regular.otf', 'NotoSerifKR-Bold.otf')
SCANS = {'ko-hanja-scan'}  # printed, then turned into page images: no text layer, so intake OCRs it (samples/scanned/)
DPI = 300


def chrome(path=None):
    for p in ([path] if path else []) + CHROME:
        if p and os.path.exists(p):
            return p
    sys.exit('refused: no Chrome found (pass --chrome PATH)')


FONTS = ('NotoSerifKR-Regular.otf', 'NotoSerifKR-Bold.otf', 'NotoSerifJP-Regular.otf', 'NotoSerifJP-Bold.otf')


def to_truetype(src, dst, text, family):
    """The font cut to `text` (layout features and vertical metrics kept, for vertical text and furigana), its CFF outlines
    turned into TrueType ones, and renamed (a modified version under the OFL). Chrome's PDF backend (Skia) embeds only
    TrueType outlines as fonts: a CFF font comes out as Type3 glyphs, while the collection's CJK books carry two-byte
    Type0 fonts, which is what the language step must split."""
    from fontTools import subset
    from fontTools.ttLib import TTFont, newTable
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    opts = subset.Options()
    opts.layout_features = ['*']
    opts.name_IDs = ['*']
    opts.notdef_outline = True
    f = TTFont(src)
    s = subset.Subsetter(opts)
    s.populate(text=text)
    s.subset(f)
    gs = f.getGlyphSet()
    order = f.getGlyphOrder()
    glyf = newTable('glyf')
    glyf.glyphOrder = order
    glyf.glyphs = {}
    for g in order:
        pen = TTGlyphPen(gs)
        gs[g].draw(Cu2QuPen(pen, 1.0, reverse_direction=True))
        glyf[g] = pen.glyph()
    f['glyf'] = glyf
    f['loca'] = newTable('loca')
    f['maxp'].tableVersion = 0x00010000
    for k in (
        'maxZones',
        'maxTwilightPoints',
        'maxStorage',
        'maxFunctionDefs',
        'maxInstructionDefs',
        'maxStackElements',
        'maxSizeOfInstructions',
        'maxComponentElements',
    ):
        setattr(f['maxp'], k, 0)
    f['maxp'].maxZones = 1
    f['head'].glyphDataFormat = 0
    f['head'].indexToLocFormat = 0
    f['post'].formatType = 2.0
    f['post'].extraNames = []
    f['post'].mapping = {}
    f['post'].glyphOrder = order
    for t in ('CFF ', 'VORG'):
        if t in f:
            del f[t]
    f.sfntVersion = '\0\1\0\0'
    style = 'Bold' if 'Bold' in src else 'Regular'
    for r in f['name'].names:
        if r.nameID in (1, 16):
            r.string = family
        elif r.nameID == 4:
            r.string = f'{family} {style}'
        elif r.nameID == 6:
            r.string = f'{family.replace(" ", "")}-{style}'
        elif r.nameID == 3:
            r.string = f'{family.replace(" ", "")}-{style};cjk_samples'
    f.save(dst)


def build(name, font_dir, out, exe):
    doc, reg, bold = DOCS[name]
    for f in FONTS:
        if not os.path.exists(os.path.join(font_dir, f)):
            sys.exit(f'refused: {f} is not in {font_dir}')
    tmp = tempfile.mkdtemp(prefix='cjk-samples-')
    try:
        text = re.sub(r'<[^>]+>', '', doc.split('</style>')[-1]) + '0123456789（）「」、。・ー'
        for f in FONTS:
            to_truetype(
                os.path.join(font_dir, f),
                os.path.join(tmp, f.replace('.otf', '.ttf')),
                text,
                'CJK Sample Serif ' + ('KR' if 'KR' in f else 'JP') + (' Bold' if 'Bold' in f else ''),
            )
        fd = html.escape(tmp)
        style = (
            STYLE.replace('{font_dir}', fd)
            .replace('{reg}', reg.replace('.otf', '.ttf'))
            .replace('{bold}', bold.replace('.otf', '.ttf'))
        )
        style = style.replace('{{', '{').replace('}}', '}')
        page = (
            doc.replace('{style}', style)
            .replace('{font_dir}', fd)
            .replace('NotoSerifKR-Regular.otf', 'NotoSerifKR-Regular.ttf')
        )
        page = page.replace('{{', '{').replace('}}', '}')
        src = os.path.join(tmp, f'{name}.html')
        open(src, 'w', encoding='utf-8').write(page)
        dst = os.path.join(out, f'{name}.pdf')
        subprocess.run(
            [
                exe,
                '--headless',
                '--disable-gpu',
                '--no-pdf-header-footer',
                f'--user-data-dir={tmp}/profile',
                f'--print-to-pdf={dst}',
                'file://' + src,
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        if name in SCANS:
            scan(dst)
        print(f'{dst}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def scan(path):
    """The printed PDF turned into a scan in place: each page a 300-dpi grayscale image, slightly blurred and turned a
    little, as a flatbed scan of a printed page; nothing else on the page (no text, no tags), so intake must OCR it.
    Deterministic: no random noise, so the same text and fonts give the same pages."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter

    sys.path.insert(0, os.path.dirname(HERE))
    from lib import pdfium_fix  # noqa: F401

    doc = pdfium.PdfDocument(path)
    imgs = []
    for i in range(len(doc)):
        im = doc[i].render(scale=DPI / 72, grayscale=True).to_pil().convert('L')
        im = im.rotate(0.35 if i % 2 == 0 else -0.25, resample=Image.BICUBIC, fillcolor=255).filter(
            ImageFilter.GaussianBlur(0.6)
        )
        imgs.append(
            im.point(lambda v: 30 if v < 110 else (242 if v > 200 else v))
        )  # ink not quite black, paper not quite white
    doc.close()
    imgs[0].save(path, 'PDF', resolution=DPI, save_all=True, append_images=imgs[1:])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--font-dir', required=True)
    ap.add_argument('--out', default=os.path.join(ROOT, 'samples', 'tagged'))
    ap.add_argument('--chrome', default=None)
    ap.add_argument('--scan-out', default=os.path.join(ROOT, 'samples', 'scanned'))
    ap.add_argument('--only', default=None, help='ko-essay, ja-tategaki or ko-hanja-scan')
    a = ap.parse_args(argv)
    exe = chrome(a.chrome)
    os.makedirs(a.out, exist_ok=True)
    for name in [a.only] if a.only else DOCS:
        out = a.scan_out if name in SCANS else a.out
        os.makedirs(out, exist_ok=True)
        build(name, a.font_dir, out, exe)


if __name__ == '__main__':
    main()
