"""report_html.py: the offline dashboards beside review.md and summary.md. No model, nothing sent, no internet.

    python3 report_html.py RUN_DIR [RUN_DIR ...]     review.html for each finished run (report.py runs this itself)
    python3 report_html.py --summary BATCH_DIR       summary.html for a batch, plus review.html for each of its books

Every number comes from the run's `glance` in record.json (lib/glance.py), the same numbers as review.md's
"Overview"; a run made before glance existed gets it computed from its record.json and review.md. Each page is one
file: the CSS is inlined (colours from review/palette.css, the app's one set), there are no external scripts, and it
reads in full without JavaScript. JavaScript only adds the issue filter, the keyboard page strip and sorting.
The pages quote book text as review.md does, so they stay under runs/ and are never committed.
"""

import sys, os, re, json, html, tempfile, threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import autoclear, c2groups  # noqa: E402   (#227: what was applied automatically, and what was approved in a group)
from lib import glance as G  # noqa: E402
from lib import dates as D  # noqa: E402
from lib import sections as S  # noqa: E402
from lib import origin  # noqa: E402
from lib import keptscans  # noqa: E402   (#227: whose choice a kept alt text is)
from lib import report_html_helpers as H, samerows  # noqa: E402  (#227: a joined row's sources)
from lib import todo as TD  # noqa: E402   (#223: the "To-Do" steps)
from lib import verarules  # noqa: E402   (#227: the rules veraPDF could not run)
from lib import topics as TP  # noqa: E402   (#223: topic filters and repeating-template folds in "Deferred")
from lib.titles import title_case as TC  # noqa: E402   (headings, toggles, column headers, card titles: Title Case)

HERE = os.path.dirname(os.path.abspath(__file__))


def _css(name):
    with open(os.path.join(HERE, 'review', name), encoding='utf-8') as f:
        return f.read()


PALETTE = _css('palette.css')
_BASE = """
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
a { color: var(--accent); }
.replaced, .edits { border: 2px solid var(--change); border-radius: 8px; padding: 8px 12px; margin: 8px 0; background: var(--panel); }
.linked, .advisory-note { border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px; margin: 8px 0; background: var(--panel); }   /* made from a hand edit of … (#98); what a person may look at (lib/report_html_helpers.py) */
.edits ul { margin: 4px 0 0; padding-left: 20px; } .edits p { margin: 0; }   /* this PDF's edited copies (#98) */
.card-review { margin: 0 0 16px; } .card-review pre { background: var(--panel); border: 1px solid var(--line); border-radius: 6px; padding: 8px; overflow-x: auto; }
.vh { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.skip { position: absolute; left: -999px; } .skip:focus { left: 8px; top: 8px; background: var(--panel); padding: 4px 8px; z-index: 9; }
header.top { background: var(--panel); border-bottom: 1px solid var(--line); padding: 12px 16px; }
header.top h1 { font-size: 19px; margin: 0 0 4px; overflow-wrap: anywhere; }
.meta { color: var(--muted); font-size: 13px; }
main { max-width: 1200px; margin: 0 auto; padding: 16px; }
h2 { font-size: 17px; margin: 22px 0 8px; padding-bottom: 4px; border-bottom: 1px solid var(--line); }
.ship { background: var(--panel); border: 1px solid var(--line); border-left: 6px solid var(--reject); border-radius: 8px; padding: 9px 14px 11px; }   /* the text 1 px up, the card the same height */
.ship.yes { border-left-color: var(--ok); }
.ship h2 { margin: 0 0 4px; font-size: 17px; border: 0; padding: 0; } .ship p { margin: 6px 0 0; } .ship ul { margin: -2px 0 0; padding-left: 20px; }
/* each requirement's mark (a bullet, or a check mark when satisfied) centred in one 20px column, in the text's colour */
.ship li { list-style: none; position: relative; }
.ship p.st { margin: 0 0 6px; } .mc td.res { white-space: nowrap; } .mc .pre { white-space: pre-wrap; }
.mc h3 { font-size: 15px; margin: 14px 0 4px; }   /* under the section's own 17 px heading, as the folded sections' h3 */
.ship li .mark { position: absolute; left: -20px; top: 0; width: 20px; height: 1.5em; display: flex; align-items: center; justify-content: center; color: var(--ink); }
.ship li .mark .bul { display: block; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }   /* not .dot: the cards use that name */
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin: 14px 0; }
.card { background: var(--panel); border: 1px solid var(--line); border-top: 5px solid var(--line); border-radius: 8px; padding: 10px 14px; }
.card.good { border-top-color: var(--ok); } .card.bad { border-top-color: var(--reject); } .card.warn { border-top-color: var(--change); }
.card h3 { font-size: 13px; margin: 0; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: .04em; }
.card .big { font-size: 26px; font-weight: 650; margin: 2px 0; } .card .lab { font-weight: 600; } .card p { margin: 2px 0; font-size: 13px; color: var(--muted); }
table { border-collapse: collapse; width: 100%; background: var(--panel); font-size: 14px; }
th, td { border: 1px solid var(--line); padding: 4px 8px; text-align: left; vertical-align: top; overflow-wrap: normal; word-break: normal; }
th { white-space: nowrap; }
.tw { overflow-x: auto; max-width: 100%; margin: 0 0 8px; position: relative; } .tw > table { margin: 0; } .tw:focus { outline: 3px solid var(--accent); outline-offset: 2px; } /* relative: the .vh spans inside are clipped by it (no sideways page scroll at 320 px) */
a.pg { white-space: nowrap; }
th { background: var(--sunk); } td.num, th.num { text-align: right; white-space: nowrap; }
.chart { display: grid; grid-template-columns: minmax(120px, max-content) 1fr; gap: 4px 10px; align-items: center; margin: 6px 0 8px; font-size: 13px; }
.bar { height: 12px; background: var(--line); border-radius: 3px; overflow: hidden; } .bar i { display: block; height: 100%; background: var(--accent); }
.bar i.after { background: var(--change); }
.tag { display: inline-block; font-size: 12px; font-weight: 600; padding: 0 6px; border-radius: 4px; border: 1px solid var(--line); white-space: nowrap; }
.tag { color: var(--ink); background: var(--line); border-color: transparent; }   /* categories: soft grey pills, like the item badges */
.tag.safety { color: var(--reject); background: transparent; border-color: var(--reject); }   /* a failed safety check: the strip's red */
.dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; background: var(--change); margin-right: 6px; vertical-align: middle; }
li.need { list-style: none; position: relative; } li.need > .dot { position: absolute; left: -1.05em; top: .5em; margin: 0; }   /* the dot is the bullet */
.key { font-size: 13px; color: var(--ink); margin: 4px 0 10px; }
.tag.ok { color: var(--ok); background: transparent; border-color: var(--ok); }
.strip { display: flex; flex-wrap: wrap; gap: 2px; padding: 6px; background: var(--panel); border: 1px solid var(--line); border-radius: 6px; }
.strip:focus { outline: none; } .strip:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }   /* keyboard only */
.cell { width: 9px; height: 18px; background: var(--line); border-radius: 2px; }
.cell.person { background: var(--change); }
.cell.safety { background: repeating-linear-gradient(45deg, var(--reject) 0 3px, var(--panel) 3px 5px); }
.cell.active { outline: 2px dotted var(--ink); outline-offset: 1px; }
.cell.pinned { outline: 2px solid var(--accent); outline-offset: 2px; }
#stripinfo { min-height: 1.5em; margin: 6px 0 2px; font-size: 14px; } #strippreview { min-height: 1.5em; margin: 0 0 6px; font-size: 14px; }
.sw { display: inline-block; width: 9px; height: 18px; background: var(--line); border-radius: 2px; vertical-align: middle; margin: 0 10px 0 4px; }
.sw.pinned { outline: 2px solid var(--accent); outline-offset: 2px; } .sw.active { outline: 2px dotted var(--ink); outline-offset: 1px; }
.legend .sw { margin: 0 6px 0 16px; }
.legend { font-size: 13px; color: var(--muted); } .legend .cell { display: inline-block; vertical-align: middle; margin: 0 4px 0 10px; }
details.sec { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; margin: 0 0 8px; padding: 0 12px; }
details.sec > summary { cursor: pointer; padding: 8px 0; } details.sec > summary h3 { display: inline; font-size: 15px; margin: 0; }
details.sec > summary .count { display: inline-block; margin-left: 8px; padding: 0 8px; border-radius: 999px; background: var(--line); color: var(--ink); font-size: 12px; font-weight: 600; }
details.sec > summary .count.need { background: transparent; border: 1.5px solid var(--change); color: var(--change); }
details.sec[open] > summary { border-bottom: 1px solid var(--line); margin-bottom: 8px; }
code { font-size: 13px; background: var(--bg); padding: 0 3px; border-radius: 3px; }
.filter { margin: 6px 0; } select, button { font: inherit; color: var(--ink); background: var(--panel); border: 1px solid var(--line); border-radius: 6px; padding: 3px 8px; }
th button { border: 0; background: none; padding: 0; font-weight: 700; cursor: pointer; text-align: left; }
.note { color: var(--muted); font-size: 13px; }
details.fold { margin-top: 6px; font-size: 13px; } details.fold summary { cursor: pointer; color: var(--ink); font-size: 15px; }   /* blue is for links only; the toggle at the body text size */
[tabindex="-1"]:focus { outline: none; }                     /* a heading or message focused by script: no outline (Tab focus keeps its own) */
details.fold.plain summary { color: var(--ink); }            /* all five passed: a plain toggle, still with its arrow */
td.nowrap, span.nowrap { white-space: nowrap; }
/* a session's own name, under its number: one line up to about 40 characters; a longer one wraps at spaces in a 26em
   column, and only a single word too long for it breaks (never cut short with "…") */
.sname { display: block; white-space: nowrap; }
.sname.long { white-space: normal; width: 26em; max-width: 26em; overflow-wrap: break-word; }
p.sumline { margin-bottom: 0; } p.snotes { margin-top: 0; }   /* a session's "Session notes" button, right under its line */
td.notes { vertical-align: middle; }
button.nopen { font: inherit; color: var(--accent); background: none; border: 0; padding: 0 2px; min-height: 24px; text-decoration: underline; cursor: pointer; }
/* a session's notes: a pop-up box (the script's notes box), not modal (a part's full results are, in the same box), moved by its title bar, resized from its corner */
dialog.ndlg { position: fixed; margin: 0; padding: 0; inset: auto; width: min(520px, 92vw); height: 300px; min-width: 220px; min-height: 120px;
              max-width: 100vw; max-height: 100vh; resize: both; overflow: hidden; z-index: 50; border: 1px solid var(--muted); border-radius: 6px;
              background: var(--panel); color: var(--ink); box-shadow: 0 6px 24px rgba(0, 0, 0, .35); }
dialog.ndlg[open] { display: flex; flex-direction: column; } dialog.ndlg::backdrop { background: rgb(0 0 0 / .6); }
.nbar { display: flex; align-items: center; gap: 4px; padding: 4px 6px 4px 12px; background: var(--bg); border-bottom: 1px solid var(--line); cursor: move; user-select: none; touch-action: none; }
.nbar h2 { flex: 1; font-size: 15px; margin: 0; padding: 0; border: 0; overflow-wrap: anywhere; }
.nbar h2:focus { outline: none; }                   /* the full results' heading, focused when the box opens */
dialog.ndlg button { min-width: 28px; min-height: 28px; padding: 0 6px; border: 0; background: none; color: var(--ink); font-size: 18px; line-height: 1; cursor: pointer; }
.nbody { flex: 1; overflow: auto; overscroll-behavior: contain; padding: 10px 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
dialog.ndlg :focus-visible { outline: 3px solid var(--accent); outline-offset: -3px; }
hr.thin { border: 0; border-top: 1px solid var(--line); margin: 14px 0 8px; } h3.rev-sub { font-size: 15px; margin: 0 0 4px; }
ul.checks { list-style: none; padding-left: 4px; margin: 4px 0 0; }
h2.inline { display: inline; font-size: 15px; border: 0; margin: 0; padding: 0; }
.nw { white-space: nowrap; }
.secsearch { margin: 4px 0 8px; } .secsearch input { width: min(320px, 100%); }
span.fulltext { display: block; margin: 4px 0 2px; } span.fulltext[hidden] { display: none; }
span.fulltext .ftp { display: block; margin: 4px 0; padding-left: 10px; border-left: 2px solid var(--line); }
button.ftb { font: inherit; font-size: 13px; color: var(--accent); background: none; border: 0; padding: 0 4px; margin-left: 4px; cursor: pointer; white-space: nowrap;
             display: inline-block; min-height: 24px; min-width: 24px; line-height: 24px; vertical-align: baseline; }   /* WCAG 2.5.8 target size */
button.ftb .tri::before { content: "▸"; display: inline-block; width: 1em; }      /* closed */
button.ftb[aria-expanded="true"] .tri::before { content: "▾"; }                    /* open */
.hit { scroll-margin-top: 8px; } .hit, .hit:focus { outline: 2px solid var(--accent); outline-offset: 1px; }   /* where a Details link landed: kept while it has focus */
@media (max-width: 640px) { main { padding: 10px; } .chart { grid-template-columns: 1fr; } }
/* the accessibility evaluation: a summary per part, its full results in the notes box (print: in place) */
.mc .mcpart { margin: 8px 0 12px; } .mc .mcpart > p { margin: 4px 0; } .mc ul.mcfail { margin: 4px 0; }
.mcfull table { width: 100%; table-layout: auto; } .mcfull td.note { max-width: 120ch; overflow-wrap: anywhere; } .mcfull td.item { min-width: 14em; width: 30%; }
.js .mcfull { display: none; } .nbody.html { white-space: normal; } .nbody .mcfull { display: block; }
.newly { color: var(--change); font-weight: 600; }        /* "N newly failing" on the veraPDF card: the words say it, the colour adds */
@media print { .js .mcfull { display: block; } button.nopen.mcopen { display: none; } }
@media (max-width: 600px) { .mcfull td.item { min-width: 6em; width: auto; } }   /* the inline full results at 320 px, script off (J4) */
"""
CSS = PALETTE + _BASE + _css('report-page.css') + _css('scorecard.css')  # review.html: #223's design
# summary.html: none of the Report Page's design, only the few layout rules the two pages share
SUMMARY_CSS = (
    PALETTE
    + _BASE
    + """
header.top {padding:16px max(16px, (100% - 1120px)/2)}
header.top h1 {font-size:21px;letter-spacing:-.02em}
header.top .meta {font-size:14px}
header.top .meta a {white-space:nowrap}
#main {overflow-wrap:anywhere}
body:not(:has(#pdfrem-panel,#pdfrem-version)) #main {max-width:1152px}
#main :focus-visible,header.top a:focus-visible {outline:3px solid var(--accent);outline-offset:2px}
#main [tabindex="-1"]:not(.hit):focus,#main [tabindex="-1"]:not(.hit):focus-visible {outline:none}
@media(forced-colors:active){#main :focus-visible {outline-color:Highlight}}
@media(max-width:650px){#main {padding-left:10px;padding-right:10px}}
"""
)
E = html.escape

PAGE_REF = re.compile(
    r'(?<![\w/])PDF (\d+)(?!\d|\.\d)(?:–(\d+))?( \(printed [^)<]*\))?'
)  # whole word; not "veraPDF 1.30.3" or "PDF 2.0"


def _pg_link(m):
    a, b, printed = m.group(1), m.group(2), m.group(3) or ''
    if not b:
        return f'<a class="pg" href="#pg-{a}">PDF&nbsp;{a}{printed}</a>'
    return f'<a class="pg" href="#pg-{a}">PDF&nbsp;{a}</a>–<a class="pg" href="#pg-{b}" aria-label="PDF {b}">{b}</a>{printed}'  # a range: each end


def page_links(h):
    """Every page reference ("PDF 152 (printed 143)", "PDF 381–386") in HTML text becomes a link to that page's cell in the
    page strip; in a range, each end links to its own page. Text already inside a link is left alone."""
    return ''.join(
        seg if seg.startswith('<a ') else PAGE_REF.sub(_pg_link, seg) for seg in re.split(r'(<a [^>]*>.*?</a>)', h)
    )


def page_refs(text):
    """Every page a text names, a range counting all its pages (for "Mentioned in")."""
    out = set()
    for m in PAGE_REF.finditer(text):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        out.update(range(a, b + 1) if 0 <= b - a <= 2000 else (a, b))
    return out


_REF = r'PDF \d+(?:–\d+)?(?: \(printed [^)<]*\))?'
PAGE_LIST = re.compile(
    rf'(?P<open> \((?:(?P<n>[\d,]+): )?|: )?(?P<list>{_REF}(?:(?:, and |, | and ){_REF}){{3,}})(?: and (?P<more>\d+) more(?P<unit> pages?)?)?(?P<close>(?(open)\)?))'
)
PPI_LIST = re.compile(rf'(?:\d+ figures? at )?\d+ ppi on {_REF}(?:; (?:\d+ figures? at )?\d+ ppi on {_REF}){{3,}}')


def count_pages(t, pages):
    """#227: a row's text with each list of more than three pages or page ranges as its number ("compare 48 pages against the scan"), and the pages
    those lists named: "All Pages" has to hold them. Up to three stay, a range among them, and so does a list that counts more pages than are known."""
    named = set()

    def one(m):
        ps = page_refs(m['list'])
        k = len(ps) + int(m['more'] or 0) * bool(m['unit'])
        if k > len(ps | set(pages or [])):
            return m[0]
        named.update(ps)
        o, n = m['open'] or '', m['n']
        words = f'{"more than " if m["more"] and not m["unit"] else ""}{k:,} pages'
        part = re.split(r'[;·:] ', t[: m.start()])[-1]  # what the list belongs to: it may give the number already
        if o == ': ' and part.startswith('pages '):
            return f': {k:,}{m["close"]}'  # "pages over 5%: 7"
        if (
            o
            and (not o.startswith(' (') or m['close'])
            and re.search(rf'(?<![\d,]){k:,} (?:\w+ ){{0,2}}pages?\b', part)
        ):
            return '' if o != ': ' else m['close']
        return f'{" (" if o.startswith(" (") else o}{f"{n} on " if n and n != f"{k:,}" else ""}{words}{m["close"]}'

    def ppi(m):
        ps = page_refs(m[0])
        at = sorted({int(x) for x in re.findall(r'(\d+) ppi on', m[0])})
        named.update(ps)
        return f'{at[0]}{f" to {at[-1]}" if len(at) > 1 else ""} ppi on {len(ps):,} pages'

    t = re.sub(r'(ppi on PDF [^;]*; and \d+ more)(?= · |$)', r'\1 figures', t)  # the figures not listed, never pages
    return PAGE_LIST.sub(one, PPI_LIST.sub(ppi, t)), named


def page_lists(t):
    """#227: the page lists of a row that names several, [(what the list belongs to, its pages, "4 more pages" it counts without naming them)]:
    "9 likely (PDF 2, …) · 5 unclear (PDF 7, …)". [] when fewer than two of its parts name pages."""
    parts, depth, at = [], 0, 0
    for m in re.finditer(r'[()]|; | · ', t):
        if m[0] in '()':
            depth = max(0, depth + (1 if m[0] == '(' else -1))
        elif not depth:
            parts.append(t[at : m.start()])
            at = m.end()
    parts.append(t[at:])
    out = []
    for i, x in enumerate(parts):
        m = PAGE_REF.search(x)
        if not m:
            continue
        what = re.sub(r'(?: \((?:[\d,]+: )?|: | on | at )$', '', x[: m.start()])
        if i == 0:
            what = what.split(': ', 1)[-1]  # the row's own headline
        if what.count('(') > what.count(')'):
            what = what[: what.rindex(' (')]  # "missing (222 vowels read" says it before the parenthesis
        more = re.search(r' and (\d+ more(?: pages?)?)\)?$', x)
        out.append((what[:1].upper() + what[1:], page_refs(x), more[1] if more else ''))
    return out if len(out) > 1 and all(w for w, _, _ in out) else []


DATED = re.compile(r'(.{1,80}?) on (?:' + '|'.join(D.MONTHS) + r') \d{1,2}, \d{4}')


def why_line(why):
    """A requirement's reason, on a line of its own, opens with a capital. A person's name at its start stays as it was typed, and a
    word written with a capital inside ("veraPDF") as it is."""
    m = DATED.match(why)
    named = m and not re.search(r'\bby\b|[,;:(]', m[1])
    return why if named or not re.match('[a-z]+(?![A-Za-z])', why) else why[0].upper() + why[1:]


def json_block(obj):
    """JSON safe inside <script type="application/json">: <, > and & as \\u escapes (the app's own blocks do the same:
    webapp/home.py first_answer), so no text in it can end the block or hide the report's script after it ("<!--" and a
    later "<script" would). JSON.parse reads it back unchanged."""
    return json.dumps(obj).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


SCHEME = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]*:')


def safe_href(u):
    """A link review.md's text may make live: "#…", http:, https: or a relative path. Any other scheme (javascript:,
    data:, …) is refused. u is the link's address as inline() found it (review.md's text escaped once), so it is unescaped
    first: the check reads the address as written in review.md. The href attribute is that text escaped again, so the
    browser reads it with the same scheme, or none: escaping only adds "&", which can't be part of a scheme (review 18 L1)."""
    raw = html.unescape(u)
    return raw.startswith('#') or raw.lower().startswith(('http://', 'https://')) or not SCHEME.match(raw)


def inline(t, links=True):
    """One line of review.md text as HTML: escaped first, then `code`, **bold**, [links](relative, #anchor or http) and
    page references (links to the page strip). A link to any other scheme (javascript:, data:, …) stays as its text."""
    t = E(t, quote=False)
    t = re.sub(r'`([^`]+)`', r'<code>\1</code>', t)
    t = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', t)
    t = re.sub(
        r'\[([^\]]+)\]\(((?:#|https?://|[\w./-]+)[^)\s]*)\)',
        lambda m: f'<a href="{E(m.group(2))}">{m.group(1)}</a>' if safe_href(m.group(2)) else m.group(0),
        t,
    )
    return page_links(t) if links else t


NOWRAP = re.compile(
    r'^(?:\*\*CHECK\*\*|CHECK|OK|Not Checked|FAILED.*|—|not counted|not run|page: not on this tag'
    r'|[\d.,%$ –+/-]+'  # numbers, counts, WCAG criteria ("1.3.1, 4.1.2")
    r'|(?:ISO 14289-1 )?\d+(?:\.\d+)*-\d+(?: \(unclassified\))?'  # veraPDF rule IDs ("7.2-34")
    r'|PDF \d+(?:–\d+)?(?: \(printed [^)]*\))?)$'
)  # one page reference


def td(c):
    """A table cell: status, number, rule-ID and single-page cells don't wrap; text cells wrap between words only."""
    return f'<td{' class="nw"' if NOWRAP.match(c.strip()) else ""}>{inline(c)}</td>'


def full_toggle(it):
    """The whole text of an item's excerpts (record.json `sections` → `full`), as a block below the line. Without JavaScript
    it is simply shown; with it, it starts hidden and an inline "show full text" button (aria-expanded, aria-controls) opens it.
    Spans, not divs or paragraphs, so the block is valid inside a paragraph, list item or table cell."""
    fs = [f for _, f in it.get('full') or []]
    if not fs or not it.get('id'):
        return ''
    return (
        f'<span class="fulltext" id="{E(it["id"])}-full">'
        + ''.join(f'<span class="ftp">{inline(f, False)}</span>' for f in fs)
        + '</span>'
    )


def item_inline(it, skip=0):
    """An item's text as HTML (WCAG only), its first `skip` characters (a list marker) left out; parts marked "nolink"
    keep their page references as plain text (they name another book's pages)."""
    out = []
    for t, links in S.parts_wcag(it):
        if skip:
            t, skip = t[skip:], max(0, skip - len(t))
        out.append(inline(t, links))
    return ''.join(out)


def md_html(lines, prefix=None):
    """The subset of Markdown review.md uses: tables, bullet lists, paragraphs, inline code, bold and links. With a prefix,
    every list item and table row gets its own id (prefix-1, prefix-2, …) so a link can land on it; returns (html, items)
    where items are (id, the line as written)."""
    out, items, i = [], [], 0

    def nid(raw):
        if not prefix:
            return ''
        items.append((f'{prefix}-{len(items) + 1}', raw))
        return f' id="{E(items[-1][0])}"'

    while i < len(lines):
        l = lines[i]
        if l.startswith('|'):
            rows = []
            while i < len(lines) and lines[i].startswith('|'):
                rows.append(lines[i])
                i += 1
            head = len(rows) > 1 and re.match(r'^\|[-:| ]+\|$', rows[1].strip())
            body = [r for r in rows if not re.match(r'^\|[-:| ]+\|$', r.strip())]
            out.append('<div class="tw"><table>')
            for k, r in enumerate(body):
                cells = S.cells(r)
                if head and k == 0:
                    out.append('<tr>' + ''.join(f'<th scope="col">{inline(TC(c))}</th>' for c in cells) + '</tr>')
                else:
                    out.append(f'<tr{nid(r)}>' + ''.join(td(c) for c in cells) + '</tr>')
            out.append('</table></div>')
            continue
        if l.startswith('- '):
            out.append('<ul>')
            while i < len(lines) and lines[i].startswith('- '):
                out.append(f'<li{nid(lines[i])}>{inline(lines[i][2:])}</li>')
                i += 1
            out.append('</ul>')
            continue
        if l.strip():
            out.append(f'<p>{inline(l)}</p>')
        i += 1
    return '\n'.join(out), items


def page(title, body, script='', css=CSS):
    return (
        f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{E(title)}</title>\n<style>{css}</style>\n</head>\n<body>\n<a class="skip" href="#main">Skip to the content</a>\n{body}\n'
        + (f'<script>\n{script}\n</script>\n' if script else '')
        + '</body>\n</html>\n'
    )


def page_labels(pdf):
    """{page: label} as pikepdf's own page.label gives them. It looks the label up again for each page, over a millisecond a page (#227: nearly all
    the time an older result took to open). Here the document's list of labels is read once, for fixed labels and plain numbers; a page with any
    other label (roman numerals, letters) is still looked up."""
    from pikepdf import NumberTree

    pages = list(pdf.pages)
    n = len(pages)
    out = {}
    if '/PageLabels' not in pdf.Root:
        return {i: str(i) for i in range(1, n + 1)}
    starts = sorted((int(k), d) for k, d in NumberTree(pdf.Root.PageLabels).items() if 0 <= int(k) < n)
    for (a, d), b in zip(starts, [k for k, _ in starts[1:]] + [n]):
        pre, style, first = str(d.get('/P', '')), d.get('/S'), d.get('/St', 1)
        if style is None:
            out.update((i + 1, pre) for i in range(a, b))
        elif style == '/D' and isinstance(first, int):
            out.update((i + 1, f'{pre}{first + i - a}') for i in range(a, b))
    return {i: out[i] if i in out else str(pg.label) for i, pg in enumerate(pages, 1)}


def labels_of(R, rec):
    try:
        import pikepdf
        from lib import pikeloops  # noqa: F401

        with pikepdf.open(os.path.join(R, rec['document']['output'])) as p:
            labels = page_labels(p)
    except Exception:
        labels = {}
    from lib import pagenums

    return G.with_spread_labels(
        pagenums.cited(labels, rec.get('verify')), rec.get('intake')
    )  # the same spread labels as report.py


def han_pages(R, rec=None):
    """The Han-only runs' pages, from record.json (apply.han_only_pages, round 18); none for a run recorded before."""
    try:
        rec = rec or json.load(open(os.path.join(R, 'record.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [p for p in ((rec.get('apply') or {}).get('han_only_pages') or []) if isinstance(p, int)]


UNFINISHED_OCR = 'the existing OCR layer is )'


def stale_glance(rec):
    """#223: a stored glance worked out again from record.json `sections` when it is read, in two cases only; every other
    stored glance is read as it is.
      - review 02 M7: stored before unplaced word forms needed a person, in a run whose review.md lists some (`sections`
        keyed lang:refused:…). Its "Needs a person" total leaves them out while the page marks them.
      - its OCR Text Approval line ends in the unfinished "the existing OCR layer is )" (a layer flagged for reasons the
        sentence had no words for)."""
    g = rec.get('glance') or {}
    if rec.get('sections_version') != S.VERSION:
        return False
    if any(UNFINISHED_OCR in (s.get('text') or '') for s in g.get('ship') or []):
        return True
    if 'language_unplaced' in (g.get('needs_person') or {}):
        return False
    return any(
        (it.get('key') or '').startswith('lang:refused:')
        for s in rec.get('sections') or []
        for it in s.get('items') or []
    )


def glance_of(R, rec=None, labels=None):
    """The run's glance: from record.json, or computed from record.json and review.md for a run made before it existed
    (or before the current glance schema). Its release/-derived parts (the PAC and screen-reader lines, ready, status) are
    worked out now from the run's release/ (a previous result's: its run's), compared with the record's
    document.output_sha256 only: an offline dashboard never hashes the PDF."""
    from lib import release as REL
    from review import ocrcover

    rec = ocrcover.current(
        R, rec or json.load(open(os.path.join(R, 'record.json'), encoding='utf-8'))
    )  # #227: an older approval of the OCR text, read for what it was given for
    rel = REL.load(REL.run_dir_of(R), rec)
    if rec.get('glance', {}).get('schema') == G.SCHEMA and not stale_glance(rec):
        g = G.with_release(rec['glance'], rec, rel, labels=labels)
    elif rec.get('sections_version') == S.VERSION:
        g = G.glance(
            rec,
            None,
            labels if labels is not None else labels_of(R, rec),
            han_pages(R, rec),
            sections=rec['sections'],
            release=rel,
        )
    else:
        md = open(os.path.join(R, 'review.md'), encoding='utf-8').read()
        g = G.glance(rec, md, labels if labels is not None else labels_of(R, rec), han_pages(R, rec), release=rel)
    run = REL.run_dir_of(R)
    if run != os.path.abspath(R):  # a previous result's own page: "Previous version (…)" (note (c))
        from review import sessions as RS

        cid = RS.current_id(
            json.load(open(os.path.join(run, 'record.json'), encoding='utf-8'))
            if os.path.exists(os.path.join(run, 'record.json'))
            else {}
        )
        label = f'Session {int(cid)}' if str(cid).isdigit() else 'the version applied without a review'
        g = G.as_earlier(g, rel, (rec.get('document') or {}).get('output_sha256'), label)
    return g


def need_items(secs, issues=()):
    """{section anchor: [item ids]} of what needs a person, counted exactly as the Overview counts it (lib/glance.py):
    the automated checks a person has to look at (lib/glance.py needs_look; not the OCR words row when the pipeline's list
    counts all it failed for), every deferral by the AI, and the executor's deferrals by kind and page (all Han-only
    runs: 1; a kind on several pages: its first item on each page; a kind with no page: its first item). PDF/UA-only
    deferrals are not counted. issues: the Overview's own. One stored before the OCR words row was counted once (#227) still
    counts it, as review.md does, and so do the dots until the run is refreshed: then all three change together."""
    out = {}
    whats = [
        it['key'][5:]
        for x in secs
        if x.get('key') in G.LEFT_KEYS
        for it in x['items']
        if (it.get('key') or '').startswith('exec:') and it.get('scope') != 'pdfua'
    ]
    kept = any(str(i.get('text') or '').startswith(G.FAIL_LABEL[G.OCRW_ROW] + ':') for i in issues)
    for x in secs:
        k, ids = x.get('key'), []
        if k == 'automated-checks':
            for it in x['items']:
                cells = it['text'][2:].rstrip(' |').split(' | ', 2) if it['kind'] == 'row' else []
                if (
                    len(cells) == 3
                    and G.needs_look(cells[1], cells[0])
                    and (kept or not G.counted_below(cells[0], cells[2], whats))
                ):
                    ids.append(it['id'])
        elif k == 'deferred-by-the-ai':
            ids = [it['id'] for it in x['items'] if (it.get('key') or '').startswith('ai:')]
        elif k in G.LEFT_KEYS:
            exe = [it for it in x['items'] if (it.get('key') or '').startswith('exec:') and it.get('scope') != 'pdfua']
            paged = {it['key'] for it in exe if it.get('pages')}
            seen = set()
            for it in exe:
                if it['key'] == 'exec:han':
                    ids.append(it['id'])
                    continue
                marks = [(it['key'], q) for q in it.get('pages') or []] if it['key'] in paged else [(it['key'], None)]
                new = [m for m in marks if m not in seen]
                if new:
                    ids.append(it['id'])
                    seen.update(new)
        elif k == 'language-tags':  # #223: each place the executor could not tag (lib/glance.py `unplaced`)
            ids = [it['id'] for it in x['items'] if (it.get('key') or '').startswith('lang:refused:') and it.get('id')]
        if ids:
            out[x['anchor']] = ids
    return out


def need_counts(secs, issues):
    """{section anchor: findings}: the Overview's own findings, each counted in the section its "Details" link opens (its item's,
    else the one it names, else "Automated Checks"), so the section numbers always add up to the total. A finding that holds
    several (language tags) counts as many."""
    at = {it['id']: x['anchor'] for x in secs for it in x['items'] if it.get('id')}
    own = {x['anchor'] for x in secs}
    checks = next((x['anchor'] for x in secs if x.get('key') == 'automated-checks'), None)
    out = {}
    for i in issues:
        a = at.get(i.get('item')) or (i.get('where') or {}).get('anchor')
        a = a if a in own else checks
        out[a] = out.get(a, 0) + i.get('n', 1)
    return out


NOT_PLACED = ('**Not placed by the pipeline (', '**Not placed by the executor (')  # the second in records before #227

# #227: the pipeline's own fixed phrases in older records (the two earlier names of "Deferred by the Pipeline", and "the executor"), on the
# page only: review.md and record.json keep their words. Each is a whole phrase of the report, so nothing the AI wrote and no book text changes.
OLD_NAMES = [
    *((r, G.LEFT_ROW) for r in G.OLD_ROWS),
    *((a, b) for t in G.OLD_TITLES for a, b in ((TC(t), G.LEFT_NAME), (t, G.LEFT_TITLE))),
    ('Executor applied every decision', G.APPLIED_ROWS[0]),
    ('Not placed by the executor', 'Not placed by the pipeline'),
    ('Rejected by validation or by the executor;', 'Rejected by validation or by the pipeline;'),
    ('was made a heading by the executor,', 'was made a heading by the pipeline,'),
    ('so the executor left them as figures', 'so the pipeline left them as figures'),
    (' more line was hidden by the executor.', ' more line was hidden by the pipeline.'),
    (' more lines were hidden by the executor.', ' more lines were hidden by the pipeline.'),
]


def new_names(t):
    for a, b in OLD_NAMES:
        t = t.replace(a, b)
    return t


def unplaced_first(items):
    """#223 B2, the page only (review.md keeps its order): in "Language Tags", "Not placed by the pipeline (N)" and its
    list come right after the opening paragraph. The group runs from its paragraph to the next paragraph of the section's
    own (not an indented line of the list)."""
    a = next((k for k, it in enumerate(items) if it['kind'] == 'p' and it['text'].startswith(NOT_PLACED)), None)
    first = next((k for k, it in enumerate(items) if it['kind'] == 'p'), None)
    if a is None or first is None or a <= first + 2:
        return items
    b = next(
        (
            k
            for k in range(a + 1, len(items))
            if items[k]['kind'] in ('p', 'head') and not items[k]['text'][:1].isspace()
        ),
        len(items),
    )
    group = items[a:b] + ([] if items[b - 1]['kind'] == 'blank' else [{'kind': 'blank', 'text': ''}])
    at = first + 1 + (1 if first + 1 < len(items) and items[first + 1]['kind'] == 'blank' else 0)
    return items[:at] + group + items[at:a] + items[b:]


UNPLACED_WHY = re.compile(r'^- (.+): (\d[\d,]*)$')


def unplaced_words(texts):
    """#223 (Patrick, 09): "Not placed by the pipeline" reason lines in the review page's words (langresult.WHY_WORDS), as
    new runs write them, so an old run's page reads the same. texts: the section's lines in order. Only a top-level
    "- <apply.py's reason>: N" line inside that group changes, and only when the reason is a WHY_WORDS key exactly (new runs'
    lines hold its values, which never equal a key). Returns {index: new text}; review.md and record.json keep their words."""
    from lib import langresult as LR

    out, on = {}, False
    for k, t in enumerate(texts):
        if t.startswith(NOT_PLACED):
            on = True
            continue
        if not on or not t.strip():
            continue
        if t.startswith('**') or not (t.startswith('- ') or t[:1].isspace()):
            break  # the group's end: the section's next paragraph
        m = UNPLACED_WHY.match(t)
        if m and m.group(1) in LR.WHY_WORDS:
            out[k] = f'- {LR.WHY_WORDS[m.group(1)]}: {m.group(2)}'
    return out


def items_html(items, need=()):
    """A section's items (record.json `sections`) as HTML, WCAG only: an item marked "pdfua" is left out, and so is each
    PDF/UA-only part of a line. Every item keeps its id, so a link can land on it; an item in `need` gets a "Needs a
    person" tag. Returns (html, [(id, text)])."""
    out, listed, i = [], [], 0
    DOT = '<span class="dot" aria-hidden="true"></span><span class="vh">Needs a person: </span>'
    items = [it for it in items if it.get('scope') != 'pdfua']

    def idattr(it):
        if not it.get('id'):
            return ''
        listed.append(
            (it['id'], ''.join(t for t, links in S.parts_wcag(it) if links))
        )  # no-link parts: not this book's pages
        return f' id="{E(it["id"])}"' + (
            ' data-entry="no"' if it.get('entry') is False else ''
        )  # a note: filtered, but not counted

    while i < len(items):
        it = items[i]
        k = it['kind']
        if k in ('head', 'row', 'sep'):
            out.append('<div class="tw"><table>')
            while i < len(items) and items[i]['kind'] in ('head', 'row', 'sep'):
                x = items[i]
                i += 1
                if x['kind'] == 'sep':
                    continue
                if x['kind'] == 'head':
                    out.append(
                        '<tr>'
                        + ''.join(f'<th scope="col">{inline(TC(c))}</th>' for c in S.cells(S.text_wcag(x)))
                        + '</tr>'
                    )
                else:
                    raw = S.cells(S.text_wcag(x))
                    cs = [td(c) for c in raw]
                    if x.get('full'):  # the toggle goes into the cell that holds the first excerpt
                        k_ = next((j for j, c in enumerate(raw) if any(e in c for e, _ in x['full'])), len(cs) - 1)
                        cs[k_] = cs[k_][:-5] + full_toggle(x) + '</td>'
                    if x.get('id') in need:
                        k_ = cs[0].index('>') + 1
                        cs[0] = cs[0][:k_] + DOT + cs[0][k_:]
                    out.append(f'<tr{idattr(x)}>' + ''.join(cs) + '</tr>')
            out.append('</table></div>')
            continue
        if k == 'li':
            out.append('<ul>')
            while i < len(items) and items[i]['kind'] == 'li':
                x = items[i]
                i += 1
                nd = x.get('id') in need
                sub = []  # review.md's "  - " lines under this item: a nested list
                while i < len(items) and items[i]['kind'] == 'p' and S.text_wcag(items[i]).startswith('  - '):
                    y = items[i]
                    i += 1
                    nd_ = y.get('id') in need
                    sub.append(
                        f'<li{idattr(y)} data-sub="1"{' class="need"' if nd_ else ""}>{DOT if nd_ else ""}{item_inline(y, 4)}{full_toggle(y)}</li>'
                    )  # round 18: counted with its parent, as the heading counts
                out.append(
                    f'<li{idattr(x)}{' class="need"' if nd else ""}>{DOT if nd else ""}{item_inline(x, 2)}{full_toggle(x)}'
                    + (f'<ul>{"".join(sub)}</ul>' if sub else '')
                    + '</li>'
                )
            out.append('</ul>')
            continue
        if k == 'quote':
            out.append(f'<blockquote{idattr(it)}>{item_inline(it, 2)}{full_toggle(it)}</blockquote>')
        elif k == 'p' and S.text_wcag(it).strip():
            out.append(f'<p{idattr(it)}>{item_inline(it)}{full_toggle(it)}</p>')
        i += 1
    return '\n'.join(out), listed


# review.html reports WCAG only: review.md (the record) keeps the PDF/UA-only rules and wording, the page leaves them out
WCAG_ONLY = [
    (re.compile(r'\s*·\s*\d+ PDF/UA-only rules? not counted'), ''),
    (re.compile(r' \(ISO 14289-1 [\d.]+(?:-\d+)?, PDF/UA\)'), ''),
    (re.compile(r'PDF/UA requires embedded fonts \([\d.]+\); a person'), 'A person'),
    (re.compile(r'ISO 14289-1 (\d)'), r'\1'),
    (re.compile(r'Rules that only PDF/UA requires are listed apart and do not count\. '), ''),
    (re.compile(r'Not yet classified as WCAG or PDF/UA-only'), 'Not yet classified as WCAG'),
]


def wcag_only(lines):
    out, skip = [], False
    for l in lines:
        if l.startswith('PDF/UA-only, not required for WCAG'):
            skip = True
            continue
        if skip:
            if l.startswith('- ') or not l.strip():
                continue
            skip = False
        for rx, to in WCAG_ONLY:
            l = rx.sub(to, l)
        out.append(l)
    return out


def _plain(t):
    return re.sub(r'[*`]', '', t)


SEARCH_MIN = 20  # a section with this many items or more gets a search box
KIND = {
    'check': 'Automated Check',
    'executor': G.LEFT_TITLE,
    'ai': 'Deferred by the AI',
    'ship': 'Ship Condition',
    'safety': 'Safety',
}  # in the order of the "Show" list and of the "i" beside it
ABOUT = {
    'check': 'An automated test identified an issue that requires human attention. Tests that could not be completed are also listed here.',  # #227: what the "i" says of each source (Patrick's words, 2026-12-24)
    'executor': 'A repair or decision was left unresolved because it could not be safely carried out without human judgment.',
    'ai': 'The AI could not confidently make a decision and provides its reason for deferring.',
    'ship': 'A requirement under "Ready to Ship?" remains incomplete, such as the OCR text review.',
    'safety': 'The remediated PDF contains unintended changes from the source PDF, such as text or a picture that has moved, changed or disappeared on a page, or words lost or altered by mistake in the text read by screen readers.',
}

STATUS_WORDS = {
    'approved': 'Approved',
    'changed': 'Changed',
    'rejected': 'Rejected',
    'seen': 'Seen (deferrals and notes)',
    'accepted_unreviewed': 'Accepted without review',
}  # what was applied automatically has a table of its own (auto_html)
COUNT_WORDS, counts_text = G.COUNT_WORDS, G.counts_text

SESSION_TABLE = (
    '<div class="tw" tabindex="0"><table><caption class="vh">{cap}</caption><thead><tr><th scope="col">Session</th><th scope="col">From</th>'
    '<th scope="col">Reviewer</th><th scope="col">Date</th><th scope="col">Status</th><th scope="col">Carried</th>'
    '<th scope="col">Changed in the Session</th><th scope="col">Changes from the AI</th><th scope="col">Choices</th><th scope="col">Notes</th></tr></thead><tbody>{rows}</tbody></table></div>'
)

NAME_LINE = 40  # a session name up to this many characters stays on one line in the tables


def session_name(x):
    """'Session 5: Chapters 1–4 pass', or 'Session 5' (records made before sessions had names have none). Escaped."""
    return f'Session {int(x["id"])}' + (f': {E(x["name"])}' if x.get('name') else '')


def notes_open(x, label='Notes'):
    """A session's notes: a button that opens them, read-only, in the page's pop-up box (the script's notes box), with the
    text beside it, hidden (plain text, never through inline(): a person's text is not markdown); 'none' without."""
    if not x.get('notes'):
        return 'none'
    title = f'Notes: Session {int(x["id"])}' + (f' · {x["name"]}' if x.get('name') else '')
    return (
        f'<button type="button" class="nopen" data-session="{int(x["id"])}" data-title="{E(title)}">{label}</button>'
        f'<span class="ntext" hidden>{E(x["notes"])}</span>'
    )


def manual_card(R, rec, g=None, labels=None):
    """The Accessibility Evaluation section (decision 7, 2026-10-31): nothing while no result is recorded; then the Read
    Scorecard. No <section> inside it: the app finds its end on a run page by the first </section> (webapp/server.py
    without_results), and swaps in a newer one when results are recorded (webapp/panel.js syncCards)."""
    B = scorecard(R, rec, g, labels)
    return (
        ['<section class="mc" aria-labelledby="mc-h"><h2 id="mc-h">Accessibility Evaluation</h2>'] + B + ['</section>']
        if B
        else []
    )


# the matrix's words and classes: the automated labels, what needs a person first, then a person's results, Fails first
AUTO_CLASS = (
    ('Requires a Person', 'person'),
    ('Passed', 'pass'),
    ('Found', 'info'),
    ('None Found', 'info'),
    ('Not Checked', 'none'),
)
RESULT_CLASS = (('fail', 'fail'), ('pass', 'pass'), ('na', 'info'))
NOT_COUNTED = {
    'not recorded': 'Not Recorded Yet',
    'earlier version': 'On a Previous Version',
    'could not be read': 'Could Not Be Read in Full',
}
NOT_ASKED = 'Not Asked in This Part'


def _said(cls, text):
    return f'<span class="sc-{cls}">{E(text)}</span>'


def scorecard_sentence(parts):
    """The scorecard's first paragraph: which parts are completed, then how many of their checks passed, have an issue noted
    or do not apply. Only a part completed for this version is counted."""
    done = [x for x in parts if x['state'] == 'completed']
    rest = [x for x in parts if x not in done]
    if not done and all(x['state'] == 'not recorded' for x in rest):
        return 'No evaluation is recorded for this version yet. Only the automated checks are shown.'
    why = {
        'not recorded': 'is not recorded yet',
        'earlier version': 'was completed on a previous version and does not count for this one',
        'could not be read': 'could not be read in full and has to be recorded again',
    }
    S_ = [f'The {x["name"]} part is completed' for x in done] + [
        f'The {x["name"]} part {why[x["state"]]}' for x in rest
    ]
    if not rest:
        S_ = ['Both parts of the evaluation are completed']
    elif len(rest) > 1 and all(x['state'] == 'earlier version' for x in rest):
        S_ = ['Both parts of the evaluation were completed on a previous version and do not count for this one']
    if rest:
        S_[-1] += ', so this assessment is incomplete'
    n = {r: sum(x['results'].count(r) for x in done) for r in ('pass', 'fail', 'na')}
    total = sum(n.values())
    if total and n['pass'] == total:
        S_.append(f'All {total} checks passed')
    elif total:
        said = [
            w
            for r, w in (
                ('pass', f'{n["pass"]} passed'),
                ('fail', f'{n["fail"]} {"has" if n["fail"] == 1 else "have"} an issue noted'),
                ('na', f'{n["na"]} {"does" if n["na"] == 1 else "do"} not apply to this book'),
            )
            if n[r]
        ]
        S_.append(
            f'Of {total} checks, '
            + (', '.join(said[:-1]) + ', and ' + said[-1] if len(said) > 2 else ' and '.join(said))
        )
    return '. '.join(S_) + '.'


def scorecard(R, rec, g=None, labels=None, base='', hx=3):
    """The Read Scorecard: the evaluation by area, as lines of HTML; none while nothing is recorded or shipped. In order: a
    sentence; per part who, when and with what, and "View full results", which opens them in the page's notes box (they sit
    in the page after the button); the failed checks with their notes; the six areas (lib/release.py AREAS), what the
    automated checks found (lib/evidence.py) beside what a person recorded; the shipments; what none of it tells. Every
    state is named and counted in words, so "Not Checked" is never read as a pass. All details are in the page: the script
    only folds them, and print shows them all. g: the live glance; base: the report's address, for a page that is not the
    report; hx: its headings' level. A person's text is shown as typed."""
    from lib import evidence as V, release as REL

    v = eval_view(R, rec)
    if not v:
        return []
    ev = V.of_run(R, rec, g)
    part = {x['sec']: x for x in v['parts']}
    B = [f'<p class="sc-sum">{E(scorecard_sentence(v["parts"]))}</p>']
    for x in v['parts']:
        # its full results repeat the details below, so print leaves them out, unless something is only in them
        B.append(
            f'<div class="mcpart{" sc-shown" if x["shown"] else ""}"><p><strong>{E(x["name"])}:</strong> {E(x["words"])}</p>'
        )
        if x['with']:
            B.append(f'<p class="sc-with">{E(" · ".join(x["with"]))}</p>')
        if x['full'] is not None:
            B.append(
                f'<button type="button" class="nopen mcopen" data-session="mc-{x["sec"]}" data-html="1" data-title="{E(x["name"])}: Full Results" hidden>View full results<span class="vh"> {E(x["for"])}</span></button>'
                f'<div class="mcfull">{x["full"]}</div>'
            )
        B[-1] += '</div>'  # on the part's last line, as before (the page joins B with newlines)
    fails = [(x['name'], lab, note) for x in v['parts'] for lab, note in x['fails']]
    if fails:
        B.append(
            f'<h{hx}>Issues Noted ({len(fails)})</h{hx}><ul class="mcfail" role="list">'
            + ''.join(
                f'<li><strong>{E(lab)}</strong> <span class="sc-part">{E(name)}</span>'
                + (f'<p class="pre">{E(note)}</p></li>' if note else '<p class="sc-no">No note was added.</p></li>')
                for name, lab, note in fails
            )
            + '</ul>'
        )
    cols = ['Automated Checks'] + [REL.SECTION_NAMES[s] for s in REL.SECTIONS]
    rows = []
    for a, name, keys in REL.AREAS:
        n = [ev[k]['label'] for k in keys]
        cells = [
            ' '.join(
                _said(c, f'{n.count(w)} {"Require a Person" if w == V.PERSON and n.count(w) > 1 else w}')
                for w, c in AUTO_CLASS
                if w in n
            )
        ]
        for s in REL.SECTIONS:
            ks = [k for k in keys if REL.section_of(k) == s]
            p = part[s]
            got = [(p['items'].get(k) or {}).get('result') for k in ks]
            cells.append(
                _said('none', NOT_ASKED)
                if not ks
                else _said('none', NOT_COUNTED[p['state']])
                if p['state'] != 'completed'
                else ' '.join(
                    _said(
                        c,
                        f'{got.count(r)} '
                        + (
                            ('Issue Noted' if got.count(r) == 1 else 'Issues Noted')
                            if r == 'fail'
                            else REL.RESULT_NAMES[r]
                        ),
                    )
                    for r, c in RESULT_CLASS
                    if r in got
                )
            )
        rows.append(
            f'<tr role="row" class="sc-area"><th role="rowheader" scope="row"><span class="sc-name" data-det="sc-{a}">{E(name)}</span></th>'
            + ''.join(f'<td role="cell" data-h="{E(h)}">{c}</td>' for h, c in zip(cols, cells))
            + '</tr>'
            f'<tr role="row" class="sc-det" id="sc-{a}"><td role="cell" colspan="{len(cols) + 1}"><ul role="list">'
            + ''.join(_check(k, ev[k], part[REL.section_of(k)], labels, base) for k in keys)
            + '</ul></td></tr>'
        )
    B.append(
        f'<h{hx} id="sc-h">Condition by Area</h{hx}><p class="sc-tools"><button type="button" class="ftb sc-all" hidden>Show all details</button></p>'
        '<table class="sc" role="table" aria-labelledby="sc-h"><thead role="rowgroup"><tr role="row">'
        + ''.join(f'<th role="columnheader" scope="col">{E(h)}</th>' for h in ['Area'] + cols)
        + '</tr></thead><tbody role="rowgroup">'
        + ''.join(rows)
        + '</tbody></table>'
    )
    for x in v['parts']:
        if x['notes']:
            B.append(f'<h{hx}>Other Notes: {E(x["name"])}</h{hx}><p class="pre">{E(x["notes"])}</p>')
    if v['ships']:
        B.append(
            f'<h{hx}>Shipments</h{hx}><ul>'
            + ''.join(
                f'<li>Shipment {E(str(x["n"]))}: by {E(x["by"])} on {E(x["day"])}'  # no statement, no `where` (Patrick, 2026-11-01)
                + (
                    f', withdrawn by {E(x["withdrawn"]["by"])} on {E(x["withdrawn"]["day"])}: {E(x["withdrawn"]["reason"])}'
                    if x['withdrawn']
                    else ''
                )
                + '</li>'
                for x in v['ships']
            )
            + '</ul>'
        )
    B.append(
        f'<h{hx}>What This Does Not Tell You</h{hx}><ul class="sc-limits"><li>"Not Checked" means that no automated check looked at it. It does not mean that it passed.</li>'
        '<li>Some checks look at sample pages, not at every page.</li>'
        '<li>The evaluation is about this version of the PDF only, and it is a record of what a person found, not a legal certification.</li></ul>'
    )
    return B


def _check(k, e, p, labels, base):
    """One check in an area's details: what the automated check found, then the person's result and note."""
    from lib import evidence as V, release as REL

    val = e['value']
    res = (p['items'].get(k) or {}) if p['state'] == 'completed' else {}
    lang = f' lang="{E(val["lang"])}"' if val and val['lang'] else ''
    return (
        f'<li><p><strong>{E(REL.label(p["sec"], k))}</strong> <span class="sc-part">{E(p["name"])}</span></p>'
        f'<p>Automated Check: {_said(dict(AUTO_CLASS)[e["label"]], e["label"])}. {E(e["text"])}'
        + (f' Where: {E(G.pages_text(e["pages"], labels))}.' if e['pages'] else '')
        + (
            f' <a href="{E(base)}#{E(e["section"])}">{"View Deferred" if e["section"] == V.DEFERRED else "View details"}<span class="vh"> for {E(REL.label(p["sec"], k))}</span></a>'
            if e['section']
            else ''
        )
        + '</p>'
        + (f'<p>Title in the PDF: <span{lang}>{E(val["title"])}</span></p>' if val and val['title'] else '')
        + '<p>Result: '
        + (
            _said(dict(RESULT_CLASS)[res['result']], REL.RESULT_NAMES[res['result']])
            if res
            else _said('none', NOT_COUNTED[p['state']])
        )
        + '</p>'
        + (f'<p>{E(REL.OWN_CHECK_SAVED)}</p>' if REL.unconfirmed(res) else '')
        + (f'<p class="pre">Note: {E(res["note"])}</p>' if res.get('note') else '')
        + '</li>'
    )


# review 13 L1: each "View full results" names its part for a screen reader's list of buttons (a visually hidden ending)
FOR_PART = {'pac': 'for PAC 2026', 'screen_reader': 'for the Screen-Reader Test'}


def eval_view(R, rec):
    """The evaluation's results as data, once anything is recorded or shipped (else None): per part its name, its line in
    words, its Fails with their notes ((label, note), not for a previous version's), and its full results as escaped HTML
    (None while nothing is recorded); then the shipments. For the scorecard, also `items` (the checklist's own), their
    `results`, `with` (the programs and pages used), `notes`, and `shown`: all of its full results are in the scorecard too.
    scorecard() draws review.html's section from it; the app's evaluation box (webapp/manualpage.py strip(), panel.js)
    draws the same words in one line per part only beside a report made before the scorecard."""
    from lib import release as REL

    rel = REL.load(REL.run_dir_of(R))
    cur = (rec.get('document') or {}).get('output_sha256')
    if not REL.any_recorded(rel) and not rel.get('shipped'):
        return None
    parts = []
    for sec in REL.SECTIONS:
        p = REL.part(rel, sec, cur)
        c = p['check']
        name = REL.SECTION_NAMES[sec]
        if p['state'] == 'not recorded':
            parts.append(
                {
                    'sec': sec,
                    'name': name,
                    'for': FOR_PART.get(sec, f'for {name}'),
                    'state': p['state'],
                    'words': 'Not completed for this version',
                    'issues': 0,
                    'fails': [],
                    'full': None,
                    'items': {},
                    'results': [],
                    'with': [],
                    'notes': '',
                    'shown': False,
                }
            )
            continue
        ses = (
            f'Session {int(c["pdf"]["session"])}' if str((c.get('pdf') or {}).get('session') or '').isdigit() else None
        )
        words = {
            'completed': f'Completed by {c.get("by")} on {D.day(c.get("recorded"))}',
            'could not be read': f'Recorded by {c.get("by")} on {D.day(c.get("recorded"))}, but it could not be read in full: record it again',
            'earlier version': f'Completed on a previous version{" (" + ses + ")" if ses else ""} by {c.get("by")} on {D.day(c.get("recorded"))} · '
            'it does not count for this version',
        }[p['state']]
        fails = (
            [(REL.label(sec, k), ((c.get('items') or {}).get(k) or {}).get('note') or '') for k in p['issues']]
            if p['issues'] and p['state'] != 'earlier version'
            else []
        )
        f = c.get('fields') or {}
        fields = (
            [f'Checked By: {E(c.get("by"))}']
            + [f'{E(lab)}: {E(f[k])}' for k, (lab, _) in REL.FIELDS[sec].items() if f.get(k)]
            + [f'{E(lab)} (no longer asked): {E(f[k])}' for k, lab in REL.RETIRED[sec]['fields'].items() if f.get(k)]
            + ([f'Pages Checked: {E(f["pages_checked"])}'] if f.get('pages_checked') else [])
        )
        rows = []
        items = c.get('items') or {}
        for x in REL.CHECKLIST[sec] + list(REL.RETIRED[sec]['items'].values()):
            retired = x['key'] in REL.RETIRED[sec]['items']
            if retired and x['key'] not in items:
                continue
            it = items.get(x['key']) or {}
            res = REL.RESULT_NAMES.get(it.get('result'), 'Not answered')
            lab = x['label'] + (' (no longer asked)' if retired else '')
            rows.append(
                f'<tr><td class="item">{E(lab)}</td><td class="res">{"<strong>" + E(res) + "</strong>" if it.get("result") == "fail" else E(res)}</td>'
                f'<td class="note">{E(it.get("note") or "")}</td></tr>'
            )
        full = (
            f'<p>{" · ".join(fields)}</p><div class="tw"><table><thead><tr><th scope="col">Item</th><th scope="col">Result</th><th scope="col">Notes</th></tr></thead><tbody>'
            + ''.join(rows)
            + '</tbody></table></div>'
            + (f'<p><strong>Other Notes:</strong></p><p class="pre">{E(c["notes"])}</p>' if c.get('notes') else '')
        )
        parts.append(
            {
                'sec': sec,
                'name': name,
                'for': FOR_PART.get(sec, f'for {name}'),
                'state': p['state'],
                'words': words,
                'issues': len(p['issues']) if p['state'] == 'completed' else 0,
                'fails': fails,
                'full': full,
                'items': {k: it for k, it in items.items() if k in REL.SPEC[sec] and isinstance(it, dict)},
                'results': [items[x['key']]['result'] for x in REL.CHECKLIST[sec]] if p['state'] == 'completed' else [],
                'with': [f'{lab}: {f[k]}' for k, (lab, _) in REL.FIELDS[sec].items() if f.get(k)]
                + ([f'Pages Checked: {f["pages_checked"]}'] if f.get('pages_checked') else [])
                if p['state'] == 'completed'
                else [],
                'notes': c.get('notes') or '' if p['state'] == 'completed' else '',
                'shown': p['state'] == 'completed'
                and not any(k in items for k in REL.RETIRED[sec]['items'])
                and not any(f.get(k) for k in REL.RETIRED[sec]['fields']),
            }
        )
    ships = [
        {
            'n': x.get('n'),
            'by': x.get('by'),
            'day': D.day(x.get('shipped')),
            'withdrawn': {
                'by': x['withdrawn'].get('by'),
                'day': D.day(x['withdrawn'].get('date')),
                'reason': x['withdrawn'].get('reason'),
            }
            if x.get('withdrawn')
            else None,
        }
        for x in rel.get('shipped') or []
    ]
    return {'parts': parts, 'ships': ships}


def review_card(R, rec, labels=None):
    """The "Review" section: one line for the current session, its row (earlier sessions folded), each decision's review
    status, and the command that reopens the review (folded). labels: labels_of(), read here when not given."""
    rv = rec.get('review') or {}
    wo = rec.get('workorder') or {}
    printed = labels_of(R, rec) if labels is None else labels
    B = ['<section class="card-review" aria-labelledby="rev-h"><h2 id="rev-h">Review of the AI\'s Decisions</h2>']
    pend = rv.get('pending') or {}
    if pend.get('status') == 'finished':
        B.append(
            f'<p><strong>Session {int(pend["session"])} ({E(pend.get("reviewer") or "")}) is finished but not applied</strong>: this result is older '
            f"than the latest sign-off. To apply it, open this book's run page in the app and select "
            f'"Apply Session {int(pend["session"])}."</p>'
        )
    ss = rv.get('sessions') or []
    if ss:
        cur = rv.get('session')

        def frm(x):
            f = x.get('from')
            return (
                "the AI's decisions"
                if f in ('ai', None)
                else 'the recorded summary'
                if f == 'summary'
                else f'Session {int(f)}'
            )

        def row(x):
            c = x.get('counts') or {}
            what = (
                'summary only: '
                if x.get('summary_only') and not x.get('inferred')
                else 'inferred from the summary: '
                if x.get('inferred')
                else ''
            ) + (counts_text(c) or 'no counts recorded')
            carried = (f'{x["carried"]} from {frm(x)}' if x.get('carried') else 'none') + (
                f' · not carried: {x["not_carried"]}' if x.get('not_carried') else ''
            )
            mark = ' <strong>(current)</strong>' if x['id'] == cur else ''
            name = (
                f'<span class="sname{" long" if len(x["name"]) > NAME_LINE else ""}">{E(x["name"])}</span>'
                if x.get('name')
                else ''
            )
            return (
                f'<tr><td><span class="nowrap">{int(x["id"])}{mark}</span>{name}</td><td class="nowrap">{E(frm(x))}</td><td>{E(x.get("reviewer") or "")}</td><td class="nowrap">{E(D.day(x.get("date"), "") if x.get("date") else "")}</td>'
                f'<td>{E(x.get("status") or "")}</td><td class="nowrap">{E(carried)}</td><td>{x.get("since_start") or 0}</td><td>{x.get("changes") or 0}</td><td>{E(what)}</td>'
                f'<td class="notes">{notes_open(x)}</td></tr>'
            )

        now = [x for x in ss if x['id'] == cur]
        earlier = sorted((x for x in ss if x['id'] != cur), key=lambda x: int(x['id']), reverse=True)  # newest first
        if now:
            x = now[0]
            c = x.get('counts') or {}
            said = lambda k: counts_text({k: c.get(k), f'{k}_in_group': c.get(f'{k}_in_group')})
            parts = (
                (
                    [said('approved') or '0 approved']
                    + [t for t in [said('changed')] if t]
                    + [said('rejected') or '0 rejected', f'{c.get("accepted_unreviewed") or 0} accepted without review']
                    + [t for t in [said(autoclear.COUNT)] if t]
                )
                if c
                else ['counts not recorded']
            )
            sl = ' class="sumline"' if x.get('notes') else ''
            B.append(
                f'<p{sl}><strong>{session_name(x)}</strong> · {E(x.get("reviewer") or "reviewer not recorded")} · '
                f'{E(x.get("date") or "date not recorded")} · ' + ' · '.join(parts) + '</p>'
            )
            if x.get('notes'):
                B.append(f'<p class="snotes">{notes_open(x, "Session notes")}</p>')  # right under the line
            B.append(SESSION_TABLE.format(cap='The current review session', rows=row(x)))
        if earlier:
            B.append(
                f'<details class="fold"><summary>Previous Sessions ({len(earlier)})</summary>'
                + SESSION_TABLE.format(cap='Previous review sessions', rows=''.join(row(x) for x in earlier))
                + '</details>'
            )
    ds = rv.get('decisions')
    if ds:
        by = {}
        for d in ds:
            by.setdefault(d['status'], []).append(d)
        B.append(
            '<hr class="thin"><h3 class="rev-sub">Decisions in This Session</h3>'
        )  # the counts are in the session's line above
        B += auto_html(rv.get('workorder'), ds, printed)
        for k in STATUS_WORDS:
            if k not in by:
                continue
            trs = ''.join(
                f'<tr><td>{E(d["kind"])}</td><td>{E(d["label"])}</td><td>{E(cited_page(d["page"], printed, d.get("page_label")) if d.get("page") else "")}</td>'
                f'<td>{E((lambda b: f"approved by {b['reviewer']} on {D.day(b.get('date'))}, for the earlier version" if b else "")(d.get("approved_before")) or keptscans.kept_row(d) or STATUS_WORDS.get(k, k).split(" (")[0].lower() + (" (inferred)" if d.get("inferred") else ""))}'
                f'{E(", session " + str(int(d["set_in"]))) if d.get("set_in") and not d.get("kept_in") and not d.get("approved_before") else ""}</td><td>{E(d.get("note") or "")}</td></tr>'
                for d in by[k]
            )
            B.append(
                f'<details class="fold"><summary>{E(TC(STATUS_WORDS[k]))}: {len(by[k])}</summary><div class="tw" tabindex="0"><table><thead><tr>'
                '<th scope="col">Type</th><th scope="col">Decision</th><th scope="col">Page</th><th scope="col">Status, Set In</th><th scope="col">Note</th></tr></thead>'
                f'<tbody>{trs}</tbody></table></div></details>'
            )
    elif rv.get('workorder'):
        c = rv['workorder'].get('counts') or {}
        B.append(
            '<p>Per-decision choices were not recorded for this review (' + E(counts_text(c) or 'no counts') + ').</p>'
        )
        B += auto_html(rv['workorder'], None, printed)
    else:
        kinds = {k: G.n_decisions({k: v}) for k, v in wo.items() if k not in G.META}
        kinds = {k: c for k, c in kinds.items() if c}
        n = G.n_decisions(wo)
        nf = G.n_forms(wo)
        B.append(
            f'<p>{n:,} decisions, all applied without review by a person: '
            + E(
                ', '.join(f'{v:,} {k.replace("_", " ")}' for k, v in kinds.items())
                + (f' · {G.forms_text(nf)}' if nf else '')
            )
            + '.</p>'
        )
    B.append('</section>')  # the terminal commands are in docs/app-run-page.md and review-again.md
    return B


def cited_page(p, printed, saved=None):
    """ "PDF 10 (printed ix)". printed: labels_of(); its '' is a page whose printed number can't be told, cited by its PDF page alone. saved: the label
    kept with a decision, only for a page that printed doesn't have (the finished PDF couldn't be opened)."""
    lab = printed.get(p, saved)
    return f'PDF {p}' + (f' (printed {lab})' if lab and str(lab) != str(p) else '')


def auto_html(rv, ds, printed):
    """Wave C2, apart from what a person decided one by one: "Applied Automatically", each with its evidence, and "Approved in a Group" and "Rejected in a
    Group", the presses in "Suggested Groups" (their rows are among the approved and the rejected ones below). rv: review.json; ds: the record's decision list; printed: labels_of()."""
    B, by = [], {d.get('id'): d for d in ds or []}
    no = {}
    for x in autoclear.unproven(rv):
        no.setdefault(x['id'], []).append(x['why'])

    def pages(ps):
        ps = sorted({p for p in ps if p})
        at = {d['page']: d['page_label'] for d in ds or [] if d.get('page') and d.get('page_label')}
        return ', '.join(cited_page(p, printed, at.get(p)) for p in ps[:6]) + (
            f' and {len(ps) - 6} additional pages'
            if len(ps) > 7
            else f', {cited_page(ps[6], printed, at.get(ps[6]))}'
            if len(ps) == 7
            else ''
        )

    def table(name, n, intro, heads, rows):
        B.append(
            f'<details class="fold"><summary>{name}: {n}</summary><p>{intro}</p><div class="tw" tabindex="0"><table><thead><tr>'
            + ''.join(f'<th scope="col">{h}</th>' for h in heads)
            + '</tr></thead><tbody>'
            + ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>' for r in rows)
            + '</tbody></table></div></details>'
        )

    if autoclear.of(rv):
        table(
            'Applied Automatically',
            autoclear.count(rv),
            'The PDF itself proves each of these, so no person was asked. They are not approvals.',
            ('Decision', 'Page', 'Before', 'Now', 'Evidence', 'Review'),
            [
                (
                    E(r.get('label') or autoclear.NAMES.get(r.get('rule')) or 'Decision'),
                    E(pages(r.get('pages') or [r.get('page')]) or 'Whole PDF'),
                    E(r.get('was') or ''),
                    E(r.get('now') or ''),
                    '<br>'.join(E(x) for x in r.get('evidence') or []),
                    'No individual review'
                    + (
                        f'. <strong>Not confirmed in the finished PDF: {E("; ".join(no[r["id"]]))}</strong>'
                        if r['id'] in no
                        else ''
                    ),
                )
                for r in autoclear.of(rv)
            ],
        )
    approved, rejected = c2groups.approved_of(rv), c2groups.rejected_of(rv)
    if approved or rejected:
        reviewer = rv.get('reviewer') or 'The reviewer'
        for word, presses in (('Approved', approved), ('Rejected', rejected)):
            if not presses:
                continue
            who, rows = c2groups.people(presses, reviewer), []
            for press in presses:
                ids = [r['id'] for r in press.get('rows') or []] + [
                    f'add:retype:{obj}' for obj in press.get('more') or []
                ]
                got = [by.get(id_) or {} for id_ in ids]
                name = press.get('name') or 'Suggested Group'
                if len(who) > 1:
                    name += f' ({c2groups.people([press], reviewer)[0]})'
                labels = '<br>'.join(E(d['label']) for d in got if d.get('label'))
                rows.append((E(name), f'{len(got):,}', labels, E(pages(d.get('page') for d in got))))
            intro = (
                f'{" and ".join(who)} {word.lower()} these together in "Suggested Groups", after they were shown side by side. '
                f'They are also counted and listed under "{word}".'
            )
            table(
                f'{word} in a Group',
                f'{c2groups.count(presses):,}',
                E(intro),
                ('Group', 'Decisions', f'What Was {word}', 'Page'),
                rows,
            )
    return B


def edit_links_html(R, rec, today=None):
    """The link between a run and its hand-edited copies (#98), as notes before "Ready to Ship?": on a parent, each copy
    brought back from it (hand_edits.json), with its state as of this build; on a copy, the run it was made from. Links
    are relative, so they work offline and in the app; a folder that is gone is said in words. [] for neither."""
    from lib import editlinks as EL
    import datetime

    out = []
    kids = EL.copies(R)
    if kids:

        def li(c):
            href = EL.rel_page(R, c['run']) if c['state'] == 'finished' else None
            name = f'<a href="{E(href)}">{E(c["name"])}</a>' if href else f'<strong>{E(c["name"])}</strong>'
            return (
                f'<li>{name}: edited by {E(c["by"] or "a person (name not given)")} on {E(D.day(c["when"]))}, '
                f'note: "{E(c["note"] or "no note given")}". {E(EL.words(c["state"]))}</li>'
            )

        n = len(kids)
        out.append(
            f'<div class="edits" role="note"><p><strong>Edited Copies</strong> '
            f'(as of {E(D.day(today or datetime.date.today().isoformat()))}): this PDF was edited by hand and brought back as '
            + ('a new run' if n == 1 else f'{n} new runs')
            + '. Evaluate and ship the version you mean to keep.</p><ul>'
            + ''.join(li(c) for c in kids)
            + '</ul></div>'
        )
    par = EL.parent(R, rec)
    if par:
        href = EL.rel_page(R, par['run'])
        out.append(
            '<p class="linked" role="note">Made from a hand edit of '
            + (
                f'<a href="{E(href)}">{E(par["label"])}</a>.'
                if href
                else f'<strong>{E(par["label"])}</strong>'
                + (
                    ": that run's folder is no longer there."
                    if par['state'] == 'removed'
                    else ' (that run has no dashboard).'
                )
            )
            + '</p>'
        )
    return out


def review_html(R, rec=None, md=None, labels=None, banner=None, out=None):
    """review.html of run folder R, written to `out` (default R/review.html; the app passes a file of its own: webapp/pages.py)."""
    from review import ocrcover

    rec = rec or json.load(open(os.path.join(R, 'record.json'), encoding='utf-8'))
    md = md if md is not None else open(os.path.join(R, 'review.md'), encoding='utf-8').read()
    labels = labels if labels is not None else labels_of(R, rec)
    g = glance_of(R, rec, labels)
    doc, run = rec.get('document') or {}, rec.get('run') or {}
    book = doc.get('file') or 'file name not recorded'

    def pgl(n):
        lab = labels.get(int(n), '')
        return f'PDF {n}' + (f' (printed {lab})' if lab and lab != str(n) else '')

    lines = md.split('\n')
    if rec.get('sections_version') == S.VERSION:  # drawn from record.json `sections`: the same data as review.md
        secs = rec['sections']
        blocks = []
        need = need_items(secs, g.get('issues') or [])
        n_of = need_counts(secs, g.get('issues') or [])
        start = next((k for k, x in enumerate(secs) if x.get('key') == 'automated-checks'), len(secs))
        for x in secs[start:]:
            if x['level'] == 3 and not any(it['kind'] != 'blank' and it.get('scope') != 'pdfua' for it in x['items']):
                continue  # only PDF/UA-only lines
            b = {
                'title': x['title'],
                'h2': x['level'] == 2,
                'anchor': x['anchor'],
                'lines': [it['text'] for it in x['items']],
            }
            its = (
                unplaced_first(x['items']) if x['anchor'].endswith('language-tags') else x['items']
            )  # #223 B2: the page's order
            if x['anchor'].endswith('language-tags'):  # #223 (09): an old run's reasons in the review page's words
                new = unplaced_words([it['text'] for it in its])
                its = [dict(it, text=new[k]) if k in new else it for k, it in enumerate(its)]
            b['need'] = n_of.get(x['anchor'], 0)
            b['html'], b['items'] = items_html(its, set(need.get(x['anchor'], [])))
            b['entries'] = sum(
                it.get('n_entries', 1)
                for it in x['items']  # a grouped line counts the entries it holds
                if it['kind'] in ('li', 'row')
                and it.get('id')
                and it.get('scope') != 'pdfua'
                and it.get('entry') is not False
            )
            blocks.append(b)
        title = next((x for x in secs if x.get('key') == 'title'), {'items': []})
        run_details = [
            S.text_wcag(it)
            for it in title['items']
            if it['kind'] != 'blank' and not it['text'].startswith('Automated checks are evidence')
        ]
    else:  # a run made before `sections`: read review.md
        start = next(
            (k for k, l in enumerate(lines) if l.lower() == '## automated checks'), len(lines)
        )  # Title Case from 2026-11
        blocks, cur = [], None
        for l in lines[start:]:
            m3 = re.match(r'^### (\d+)\. (.+?)\s*$', l)
            if l.startswith('## ') or m3:
                cur = {'title': l[3:].strip() if not m3 else f'{m3.group(1)}. {m3.group(2)}', 'h2': not m3, 'lines': []}
                blocks.append(cur)
            elif cur is not None:
                cur['lines'].append(l)
        for b in blocks:
            b['anchor'] = G.slug(b['title'])
            ls = b['lines']
            if b['anchor'].endswith('language-tags'):  # #223 (09): the review page's words, as with `sections`
                new = unplaced_words(ls)
                ls = [new.get(k, l) for k, l in enumerate(ls)]
            b['html'], b['items'] = md_html(wcag_only(ls), b['anchor'])
        head = lines[
            1 : next(
                (
                    k
                    for k, l in enumerate(lines)
                    if l.lower() in ('## overview', '## at a glance', '## automated checks')
                ),
                len(lines),
            )
        ]
        run_details = [l for l in head if l.strip() and not l.startswith('Automated checks are evidence')]
    for b in blocks:
        b['title'], b['html'] = new_names(b['title']), new_names(b['html'])  # after the anchors: links keep landing
    from lib import release as REL

    if REL.any_recorded(REL.load(REL.run_dir_of(R))):  # the section below replaces review.md's own, on both paths (H8)
        blocks = [
            b
            for b in blocks
            if b['anchor'] not in REL.EVAL_ANCHORS and b['title'].strip().lower() not in REL.EVAL_HEADINGS
        ]
    by_anchor = {b['anchor']: b for b in blocks}

    def item_for(x):
        if x.get('item'):
            return x['item']  # from record.json `sections`: the id of its own line
        b = by_anchor.get(x['where']['anchor'])
        f = x.get('find')
        if not b or not f:
            return None
        f = _plain(f)
        return next((iid for iid, raw in b['items'] if f in _plain(raw)), None)

    ai = origin.summary(rec, None)
    mp = run.get('original_call') or (ai if run.get('response_from') else run)  # 11.5: the call that wrote the reply
    B = [
        f'<header class="top"><h1>Review: {E(book)}</h1><div class="meta">'
        + ' · '.join(
            E(x)
            for x in [
                f'run {"/".join(os.path.normpath((rec.get("review") or {}).get("run") or R).split(os.sep)[-2:])}',
                f'{doc.get("pages") or "pages not counted"} pages',
                *(
                    [run['no_model']]
                    if run.get('no_model')
                    # a PDF edited by hand, brought back for review
                    else [
                        f'model {mp.get("model") or run.get("model") or "not recorded"}',
                        f'prompt {mp.get("prompt_file") or "not recorded"}',
                    ]
                ),
                (
                    'AI cost $0'
                    if run.get('no_model')
                    else f'AI cost {origin.words(ai)[0]} · this run: no new AI request'
                    if run.get('response_from')
                    else f'AI cost {origin.words(ai)[0]}'
                    if ai.get('cost_usd') is not None
                    else 'cost: AI request did not finish'
                ),
                *(
                    ["a comparison of changed code, not an exact replay of the AI's answers"]
                    if (rec.get('replay') or {}).get('mode') == 'compare'
                    else []
                ),
                *(
                    ["a saved work order that doesn't say which PDF it was made for"]
                    if run.get('saved_source') == 'not named'
                    else []
                ),
                f'run {D.when(run.get("started"), "start time not recorded")}',
            ]
        )
        + ' · <a href="review.md">review.md</a> (the record, as text)</div></header>',
        '<main id="main" tabindex="-1">',
    ]  # the skip link's target takes focus
    if REL.run_dir_of(R) == os.path.abspath(R):
        B += edit_links_html(R, rec)  # the run itself, never a previous version (#98)
    # ---- ready to ship
    st = g.get('status') or {}
    met = [s for s in g['ship'] if s.get('ok') is True]
    steps = TD.steps(g, ocrcover.current(R, rec), labels)
    # the shipped file itself, a requirement no longer met: it was met at "Mark as shipped", so it changed since then. The
    # status stays Shipped (it is about the shipped copy), amber, and the steps are never "before shipping"
    after_ship = (
        bool(steps) and st.get('name') == REL.SHIPPED and bool(st.get('shipped_current')) and not st.get('warning')
    )
    green = (
        (st.get('name') or '') in ('Ready', 'Shipped') and not st.get('warning') and not after_ship
    )  # Shipped has Ready's green status, never with a warning (N8)
    # #223 B2: the card lists the requirements met; each one missing is a step under "To-Do". A requirement's details sit on
    # their own grey line without the outer parentheses (this page only: 03-designer-final.md, decided by silence)
    saf = sorted(g['safety'], key=lambda x: x['ok'])
    saf_bad = [x for x in saf if not x['ok']]
    safety_fold = (
        (
            f'<details class="fold{"" if saf_bad else " plain"}"{" open" if saf_bad else ""}><summary>The {len(saf)} Safety Checks'
            f' <span class="side">· {len(saf) - len(saf_bad)} of {len(saf)} checks OK</span></summary><ul class="checks">'
            + ''.join(
                f'<li>{"OK ✔" if x["ok"] else "<strong>NOT CHECKED</strong>" if x.get("state") == "not checked" else "<strong>NOT MET</strong>" if x.get("state") == "input" else "<strong>FAILED ✘</strong>"} {E(x["what"])}'
                + (f' ({E(x["detail"])})' if x.get('detail') else '')
                + '</li>'
                for x in saf
            )
            + '</ul></details>'
        )
        if saf
        else ''
    )

    def req(s):
        value, why = TD.split(s['text'])
        return (
            f'<li class="met"><span class="mark" aria-hidden="true">✓</span><span class="n">{E(G.ship_name(s))}:</span> <strong>{E(value)}</strong>'
            + (f'<span class="why">{E(why_line(why))}</span>' if why else '')
            + '</li>'
        )

    all_met = len(met) == len(g['ship'])
    tone = (
        ' yes'
        if green
        else ' pending'
        if after_ship
        else {'Pending Evaluation': ' pending', 'Previous version': ' previous'}.get(st.get('name'), '')
    )  # the status word's colour (report-page.css)
    B.append(
        f'<section class="ship{tone}" aria-labelledby="ship-h"><h2 id="ship-h">Ready to Ship?</h2>'
        + (
            f'<p class="st">Status: <strong>{E(st["text"])}</strong>'
            + (f' · {E(st["newer"])}' if st.get('newer') else '')
            + '</p>'
            if st
            else ''
        )
        # role="list": Safari drops a list's role when its bullets are styled away; the marks are hidden (the words say it)
        # 11 (Patrick): all met, the list is shown open under a plain summary line (no fold); the five checks keep theirs
        + (
            f'<p class="tally allmet"><span aria-hidden="true">✓ </span>All {len(met)} requirements met</p><ul role="list" class="metline">'
            + ''.join(req(s) for s in met)
            + '</ul>'
            + safety_fold
            if all_met
            else f'<p class="tally">{len(met)} of {len(g["ship"])} requirements met</p>'
            + (f'<ul role="list" class="metline">{"".join(req(s) for s in met)}</ul>' if met else '')
        )
    )
    B.append('</section>' + H.notices(rec, by_anchor, pgl, page_links))
    if banner:
        B.insert(1, f'<p class="replaced" role="note">{banner}</p>')
    from lib import release as REL  # an earlier version whose PDF "Clean up space" took: drawn from the

    if REL.run_dir_of(R) != os.path.abspath(
        R
    ):  # record each time the page is built, so a rebuild keeps it (review 18 K8)
        gone = next((x for x in REL.removed(R) if x.get('version') == os.path.basename(os.path.abspath(R))), None)
        if gone:
            B.insert(
                2 if banner else 1,
                f'<p class="replaced" role="note">Its PDF was removed on {E(D.day(gone.get("removed")))} '
                '("Clean up space"), to free space. Its records and decisions are kept.</p>',
            )
        rev_card = []
    else:
        rev_card = review_card(R, rec, labels)
    ad, vg = g['ai_decisions'], g['verapdf']
    looked = G.needs_looked_text(g)  # "What Needs a Person" in this version's evaluation (2026-10-31)
    lk = g.get('needs_looked') or {}
    if looked and lk.get('result') == 'pass':  # a Pass: green, "Considered during the evaluation" (Patrick, 2026-11-01)
        looked = looked[0].upper() + looked[1:]
    nf = vg.get('newly_failing')
    v_after = (rec.get('verapdf') or {}).get('after')
    vera_sub = (
        (
            f'{vg["before_checks"]:,} → {vg["after_checks"]:,} places · '
            if 'before_checks' in vg
            else f'{vg["after_checks"]:,} place{"" if vg["after_checks"] == 1 else "s"} · '
        )
        if vg.get('ran_after')
        else (E(vg.get('not_run') or '') + ' · ')
    ) + (
        f'<span class="newly">{len(nf)} newly failing</span>'
        if nf
        else '0 newly failing'
        if nf is not None
        else '<span class="newly">newly failing: not checked</span> ('
        + E(vg.get('not_compared') or 'veraPDF did not run on both files')
        + ')'
    )
    if vg.get('ran_after') and (once := verarules.once_note((rec.get('verapdf') or {}).get('before'), v_after)):
        vera_sub += f'. {once}'
    if left := verarules.not_checked(
        v_after, G.contrast.of(rec) is not None
    ):  # the line for a reader, the rule numbers folded
        vera_left = f'<p>{E(left)}</p><details><summary>Rules Not Checked</summary><p>{E(", ".join(verarules.not_run(v_after)))}</p></details>'
    else:
        vera_left = ''
    # ---- #223 B2: the Record's "Summary" row (was the cards): veraPDF, the AI's decisions, the fixes; the safety checks
    # when not all requirements are met (else they are in the status card's fold)
    cards = [
        (
            'veraPDF (WCAG Rules)',
            ('good' if vg.get('after_rules') == 0 else 'warn') if vg.get('ran_after') else 'warn',
            (f'{vg.get("before_rules", "–")} → {vg["after_rules"]}' if vg.get('ran_after') else 'Not run'),
            vera_sub,
            vera_left,
        ),
        (
            'Decisions (no AI call)' if ad.get('no_model') else 'AI decisions',
            'good' if g['ship'][0]['ok'] else 'warn',
            f'{G.ai_count(ad):,}',
            E(
                f'approved by {ad["reviewed"]["reviewer"]} on {D.day(ad["reviewed"]["date"])}'
                if ad.get('reviewed') and g['ship'][0]['ok']
                else 'reviewed, not signed off'
                if ad.get('reviewed')
                else 'Not reviewed by a person'
            )
            + E(G.added_text(ad)),
            '',
        ),
    ]
    summary_in = (
        '<div class="cards">'
        + ''.join(
            f'<div class="card {cls}"><h3>{E(TC(t))}</h3><div class="big">{E(big)}</div><p>{sub}</p>{more}</div>'
            for t, cls, big, sub, more in cards
        )
        + '</div>'
        + (
            '<div class="fixed"><h3>Fixed Automatically (no AI)</h3><p>'
            + ' · '.join(
                E(f'{x["what"]} {x["count"]:,}') for x in sorted(g['fixed_automatically'], key=lambda x: -x['count'])
            )
            + '</p></div>'
            if g['fixed_automatically']
            else ''
        )
        + ('' if all_met else safety_fold)
    )
    summary_side = ' · '.join(
        [
            f'WCAG rules failing {vg.get("before_rules", "–")} → {vg["after_rules"]}'
            if vg.get('ran_after')
            else 'veraPDF not run',
            f'{G.ai_count(ad):,} {"decisions" if ad.get("no_model") else "AI decisions"}{G.added_text(ad)}',
        ]
    )
    run_in = ('<ul>' + ''.join(f'<li>{inline(l)}</li>' for l in run_details) + '</ul>') if run_details else ''
    # ---- issues, in full; "Details" opens the folded section at the very item (without JavaScript: the section)
    iss = g['issues']

    def link_of(x, says=None):
        w = x['where']
        iid = item_for(x)
        hb = next((b for b in blocks if iid and any(i_ == iid for i_, _ in b['items'])), None) or by_anchor.get(
            w['anchor']
        )  # where it lands
        hn = re.match(r'(\d+)\. ', hb['title']) if hb else None
        return (
            f'<a href="#{E(hb["anchor"] if hb else w["anchor"])}"'
            + (f' data-item="{E(iid)}"' if iid else '')
            + f'>Details{" in Section " + hn.group(1) if hn else ""}<span class="vh">: {E(says or x["text"])}'
            + (f' (in {E(hb["title"])})' if hb and not hn else '')
            + '</span></a>'
        )

    def links_of(
        x,
    ):  # its own link, then those of the findings joined into it (lib/samerows.py): one per line, each item once
        ls = {}
        for y in [x] + [a_ for a_ in x.get('also') or [] if a_.get('item') and a_.get('where')]:
            a = link_of(
                y, count_pages(y['text'], y.get('pages'))[0] if y.get('kind') != 'ai' else None
            )  # a screen reader names the link with the row's text: no 48 page numbers there either
            if '>Details<' in a and any(re.search('>(?:More )?Details<', b) for b in ls.values()):
                a = a.replace('>Details<', '>More Details<', 1)  # two links never read the same
            ls.setdefault(a[: a.index('>')], a)  # the opening tag: the section and the item it opens
        return (
            next(iter(ls.values()))
            if len(ls) == 1
            else '<ul class="links" role="list">' + ''.join(f'<li>{a}</li>' for a in ls.values()) + '</ul>'
        )

    # #223 B2 + survey 10: a finding tied to a requirement still missing is listed with its step (only safety, ship or check
    # findings — never AI or executor deferrals, even when an AI deferral starts with "OCR text"); the rest go to "Deferred"
    _SAFETY_FAIL = tuple(G.FAIL_LABEL[n] + ':' for n, _ in G.SAFETY if n in G.FAIL_LABEL)

    def tie(x):
        if x.get('kind') not in ('safety', 'ship', 'check'):
            return None
        t = x['text']
        if x['kind'] == 'safety' or any(t.startswith(n + ':') for n, _ in G.SAFETY) or t.startswith(_SAFETY_FAIL):
            return 'Safety Checks'
        if t.startswith('OCR text'):
            return 'OCR Text Approval'
        if t.startswith(('Work order reviewed by a person', 'Work order not approved')):
            return 'Work Order Approval'
        return None

    open_reqs = {s_['name'] for s_ in steps}
    tied = {}
    for x in iss:
        if tie(x) in open_reqs:
            tied.setdefault(tie(x), []).append(x)
    rest = [x for x in iss if tie(x) not in open_reqs]

    def n_(xs):
        return sum(x.get('n', 1) for x in xs)

    n_tied = sum(n_(v) for v in tied.values())
    n_all, n_rest = n_(iss), n_(rest)
    if steps:
        # Survey 4: state remaining steps and findings without contradiction (never "All are listed under Deferred" above steps)
        parts = [
            x
            for x in [f'{n_tied:,} linked below' if n_tied else '', f'{n_rest:,} under "Deferred"' if rest else '']
            if x
        ]
        step_w = f'{len(steps)} step{"" if len(steps) == 1 else "s"} to complete before shipping.'
        warn_w = ''
        if after_ship:
            others = len([s_ for s_ in steps if s_['name'] != 'OCR Text Approval'])
            what = ' and '.join(
                x
                for x in [
                    'the OCR text approval changed' if others < len(steps) else '',
                    f'{others} requirement{"" if others == 1 else "s"} {"is" if others == 1 else "are"} no longer met'
                    if others
                    else '',
                ]
                if x
            )
            step_w, warn_w = (
                '',
                f'<p class="notice"><strong>Warning:</strong> {what} after this PDF was shipped. The shipped copy has not changed.</p>',
            )
        find_w = (
            f' What Needs a Person: {n_all:,} finding{"" if n_all == 1 else "s"} ({", ".join(parts)}).' if n_all else ''
        )
        B.append(
            f'<section aria-labelledby="iss-h" class="steps-sec band blue"><h2 id="iss-h" tabindex="-1">To-Do <span class="cnt">({len(steps)})</span></h2><div class="body">'
            + warn_w
            + (f'<p class="intro">{(step_w + find_w).strip()}</p>' if step_w or find_w else '')
            + '<ul class="steps" role="list">'
        )
        for s_ in steps:
            do = TD.standalone(s_)
            B.append(
                f'<li><h3><span class="n">{E(s_["name"])}:</span> {E(s_["value"])}</h3>'
                + (f'<p class="why">{E(why_line(s_["why"]))}</p>' if s_['why'] else '')
                + (
                    f'<p class="do" data-step="{E(s_["key"])}"'
                    + (f' data-n="{int(s_["session"])}"' if s_.get('session') else '')
                    + f'>{E(do)}</p>'
                    if do
                    else ''
                )
                + (safety_fold if s_.get('fold') else '')  # review 06 R1: the five checks under the failed step
                + (
                    '<ul role="list" class="group-issue tied">'
                    + ''.join(
                        f'<li data-kind="{x["kind"]}"><div>{E(x["text"])}</div>{f'<div class="note">{E(x["note"])}</div>' if x.get("note") else ""}<div class="refs">{links_of(x)}</div></li>'
                        for x in tied.get(s_['name'], [])
                    )
                    + '</ul>'
                    if tied.get(s_['name'])
                    else ''
                )
                + '</li>'
            )
        B.append('</ul></div></section>')
    mc = manual_card(R, rec, g, labels)  # the evaluation's results, once anything is recorded
    if mc:
        n_iss = re.search(r'(\d+) issues? noted', st.get('text') or '')
        ev = next((s_ for s_ in g['ship'] if s_['what'] == G.SHIP_EVAL), None)
        name = (
            f'Accessibility Evaluation: {TC(n_iss.group(0))}'
            if n_iss
            else f'Accessibility Evaluation: {TD.split(ev["text"])[0]}'
            if ev
            else 'Accessibility Evaluation'
        )
        # folded until it is opened (Patrick's hands-on review); print shows it open (report-page.css)
        mc[0] = '<section class="mc band teal" aria-labelledby="mc-h"><details id="mc-fold"><summary>' + mc[0][
            mc[0].index('<h2') :
        ].replace('>Accessibility Evaluation</h2>', f'>{E(name)}</h2></summary><div class="body">')
        mc[-1] = '</div></details>' + mc[-1]
        B += mc
    considered = bool(looked and lk.get('result') == 'pass')
    head = f'<h2 id="other-h">Deferred <span class="cnt">({n_rest})</span></h2>'
    if looked:  # the evaluation's answer beside the title, in its bar (Patrick, 2026-12-23)
        head = f'<div class="hbar">{head}<p class="considered">{"✓ " + E(looked) if considered else E(looked[0].upper() + looked[1:])}</p></div>'
    B.append(
        f'<section aria-labelledby="other-h" class="band {"green" if considered else "amber"}">{head}<div class="body">'
    )
    if rest:  # 11 (Patrick): the findings shown, never folded
        frows = TP.fold_issues(rest)  # proposal 12 + P3/P6: repeating executor templates fold, counting findings
        order = {
            t: i for i, t in enumerate((*TP.TOPICS, TP.OTHER))
        }  # by topic, as the buttons go (Patrick, 2026-12-23); within one, the checks stay first
        frows.sort(key=lambda r: order.get(r['topic'], order[TP.OTHER]))
        kinds = [k for k in KIND if any(k in samerows.sources(x) for x in rest)]
        t_counts = {t: sum(r['count'] for r in frows if r['topic'] == t) for t in TP.TOPICS}
        other_n = sum(r['count'] for r in frows if r['topic'] == TP.OTHER)
        # P7: visual order and Tab order match; source + search first (as in My Workspace), then the topic row
        ctrl = []
        about = (
            '<button type="button" class="src-i" id="srcinfo" aria-label="About the sources" aria-expanded="false" aria-controls="srcpop"><span aria-hidden="true">i</span></button>'
            '<div class="srcpop" id="srcpop" popover="manual"><button type="button" class="srcpop-x" aria-label="Close"><span aria-hidden="true">×</span></button>'
            '<h3>Where These Findings Come From</h3>'
            + ''.join(f'<p><strong>{E(KIND[k])}:</strong> {E(ABOUT[k])}</p>' for k in kinds)
            + '</div>'
        )
        if len(kinds) == 1:
            ctrl.append(f'<span class="fctrl one">Source: {E(KIND[kinds[0]])}{about}</span>')
        if len(kinds) > 1:
            ctrl.append(
                f'<span class="fctrl"><label for="kind">Show</label> <select id="kind"><option value="" data-label="All sources">All sources ({n_rest})</option>'
                + ''.join(
                    f'<option value="{k}" data-label="{E(KIND[k])}">{E(KIND[k])} ({n_([x for x in rest if k in samerows.sources(x)])})</option>'
                    for k in kinds
                )
                + f'</select>{about}</span>'
            )
        ctrl.append(
            '<span class="fctrl"><label for="defq">Search<span class="vh"> Deferred</span></label> <input type="search" id="defq"></span>'
        )
        B.append(
            '<div class="filter" hidden id="filterbox">'
            + ' '.join(ctrl)
            + ' <span id="shown" class="vh" aria-live="polite"></span></div>'
        )  # Patrick's item 3 (07) + P7: one live region
        tbtns = [f'<button type="button" aria-pressed="true" data-topic="" data-label="All">All ({n_rest})</button>']
        for t_ in TP.TOPICS:
            c_ = t_counts[t_]
            lbl = TP.display(t_)
            tbtns.append(
                f'<button type="button" aria-pressed="false" data-topic="{TP.SLUGS[t_]}" data-label="{E(lbl)}"'
                + (' data-empty="1"' if c_ == 0 else '')
                + f'>{E(lbl)} ({c_})</button>'
            )
        if other_n:
            tbtns.append(
                f'<button type="button" aria-pressed="false" data-topic="{TP.SLUGS[TP.OTHER]}" data-label="{TP.OTHER}">{TP.OTHER} ({other_n})</button>'
            )
        B.append(
            '<div class="topics" role="group" aria-label="Filter by Category" hidden id="topicbox">'
            + ''.join(tbtns)
            + '</div>'
        )

        def fold_target(r):
            w = r['where'] or {'anchor': G.LEFT_KEYS[0]}
            hb = by_anchor.get(w['anchor'])
            hn = re.match(r'(\d+)\. ', hb['title']) if hb else None
            return (hb['anchor'] if hb else w['anchor']), hb, hn

        def fold_link(r):
            anc, hb, hn = fold_target(r)
            return (
                f'<a href="#{E(anc)}">Details{" in Section " + hn.group(1) if hn else ""}'
                f'<span class="vh">: {E(r["text"])}'
                + (f' (in {E(hb["title"])})' if hb and not hn else '')
                + '</span></a>'
            )

        B.append(
            '<div class="tw" id="isswrap"><table id="issues"><colgroup><col class="col-iss"><col class="col-src"><col class="col-pg"><col class="col-det"></colgroup>'
            '<tr><th scope="col">Issue</th><th scope="col">Category</th><th scope="col">Pages</th><th scope="col">Details</th></tr>'
        )

        def note(t):
            return f'<br><span class="note">{E(t)}</span>' if t else ''

        def runs_of(ps):
            runs = []
            for p in sorted(ps):
                if runs and p == runs[-1][1] + 1:
                    runs[-1][1] = p
                else:
                    runs.append([p, p])
            return runs

        def named(ps, more=''):
            return page_links(
                E(
                    ', '.join(
                        G.page_range_text(a_, b_, labels) if b_ > a_ else G.pages_text([a_], labels)
                        for a_, b_ in runs_of(ps)
                    )
                    + (f', and {more}' if more else '')
                )
            )

        def all_pages(
            ps, more='', lists=()
        ):  # "28 pages, PDF 45 to PDF 245" names two of them: the whole list behind a toggle, one line for each list the row's words hold
            if len(ps) <= 4 or (len(runs_of(ps)) == 1 and not lists):
                return ''
            if not lists:
                return f'<details class="allpg"><summary>All Pages</summary>{named(ps, more)}</details>'
            left = set(ps) - set().union(*(p for _, p, _ in lists))
            open_ = [i for i, x in enumerate(lists) if x[2]]
            if (
                left and len(open_) == 1 and lists[open_[0]][2] == f'{len(left)} more page{"s" * (len(left) != 1)}'
            ):  # the pages it counted without naming them are known
                i = open_[0]
                lists = [*lists[:i], (lists[i][0], lists[i][1] | left, ''), *lists[i + 1 :]]
                left = set()
            lines = [f'{E(w)}: {named(p, m)}' for w, p, m in lists] + (
                [f'Other pages: {named(left, more)}'] if left else []
            )
            return f'<details class="allpg"><summary>All Pages</summary><ul>{"".join(f"<li>{x}</li>" for x in lines)}</ul></details>'

        def short_pages(t, ps):  # the page list a row ends with, when the "Pages" column holds the very same pages
            m = re.search(r'(?:: | on | \()(PDF \d(?:[^;:]|(?<=printed ).)*?)\)?$', t)
            cut = t[: m.start()] if m else t
            cut += ')' * (cut.count('(') - cut.count(')'))  # "titles (3: PDF 18)" becomes "titles (3)"
            return (
                cut
                if m
                and ps
                and page_refs(m.group(1)) == set(ps)
                and not re.sub(r'PDF [\d–]+|\(printed [^)]*\)|and|[, ()]', '', m.group(1))
                else t
            )

        for r in frows:
            slug = TP.SLUGS.get(r['topic'], TP.SLUGS[TP.OTHER])
            ptxt = (G.pages_text(r['pages'], labels) if r['pages'] else '') if r['folded'] else r['first']['pages_text']
            ps, counted = (
                r['pages'],
                [
                    count_pages(o, r['pages']) if r['kind'] != 'ai' else (o, set())
                    for o in (
                        r['originals']
                        if r['folded']
                        else [short_pages(r['text'], r['pages']) if r['kind'] != 'ai' else r['text']]
                    )
                ],
            )
            gone = set().union(*(n_ for _, n_ in counted)) - set(ps or [])
            if gone:
                ps = sorted({*(ps or []), *gone})
                ptxt = G.pages_text(ps, labels) + (
                    f', and {r["first"]["more_places"]}' if not r['folded'] and r['first'].get('more_places') else ''
                )  # every page the text no longer lists stands in "Pages"
            if r['folded']:
                origs = [o for o, _ in counted]
                anc, hb, hn = fold_target(r)
                shared = (
                    max(set(r['notes']), key=lambda x_: (r['notes'].count(x_), x_)) if r.get('notes') else ''
                )  # said once, under the list; an item with another reason says its own
                if not r.get('notes') or (r['notes'].count(shared) < 2 and len(r['notes']) > 1):
                    shared = ''
                one_ = r.get('notes') and len(set(r['notes'])) == 1
                lis = ''.join(
                    f'<li{' hidden data-overflow="1"' if i_ >= 5 else ""}>{E(o)}{"" if r["notes"][i_] == shared else note(r["notes"][i_])}</li>'
                    for i_, o in enumerate(origs)
                )
                more = (
                    (
                        f'<p class="more-link">and {len(origs) - 5} more — <a href="#{E(anc)}">see '
                        f'{"Section " + hn.group(1) if hn else E(hb["title"]) if hb else "details"}</a></p>'
                    )
                    if len(origs) > 5
                    else ''
                )
                cell = f'{E(r["text"])}:{note(shared if one_ or not shared else "For the lines with no reason of their own: " + shared)}<ul class="grouped">{lis}</ul>{more}'
                lnk = fold_link(r)
            else:
                nt = (
                    r['first'].get('note') or ''
                )  # #227: what the pipeline's check found on the pages; first on the AI's rows, since it changes what is left to do
                txt = counted[0][0]
                cell = (
                    f'<span class="note">{E(nt)}</span><br>{E(txt)}' if r['kind'] == 'ai' and nt else E(txt) + note(nt)
                )
                lnk = links_of(r['first'])
            srcs = samerows.sources(r['first'])  # each on its own line, the row that stays first
            B.append(
                f'<tr data-kind="{" ".join(srcs)}" data-topic="{slug}" data-count="{r["count"]}">'
                f'<td>{cell}</td><td><span class="tag">{E(TP.display(r["topic"]))}</span>'
                + ''.join(f'<span class="src {k}">{E(KIND[k])}</span>' for k in srcs)
                + '</td>'
                f'<td>{page_links(E(ptxt)) or H.no_pages(r["first"])}{all_pages(ps, "" if r["folded"] else r["first"].get("more_places", ""), page_lists(r["text"]) if not r["folded"] and counted[0][1] else ())}</td><td class="nw">{lnk}</td></tr>'
            )
        B.append('</table></div><p id="defempty" class="defempty" hidden></p>')
    else:
        B.append('<p>Nothing is deferred.</p>')
    done = g.get('answered') or []  # #227: said by the AI, answered in full by the pipeline since: shown, not counted
    if done:
        B.append(
            f'<p>Deferred by the AI and since answered by the pipeline, not counted ({len(done)}):</p><ul class="answered">'
            + ''.join(
                f'<li>{E(x["text"])} ({E(x["pages_text"])})<br><span class="note">{E(x.get("note") or "")}</span> {link_of(x)}</li>'
                for x in done
            )
            + '</ul>'
        )

    # Survey 4: scope the line under the Deferred table to what Deferred shows (so its parts sum to Deferred (N)),
    # and state any other findings under "To-Do" or "Language Tags" beside it.
    # A finding from two sources counts under each, as in "Show", and the line says so.
    def of_(*ks):
        return [x for x in rest if set(ks) & set(samerows.sources(x))]

    d_ai, d_exec, d_chk = n_(of_('ai')), n_(of_('executor')), n_(of_('check', 'safety', 'ship'))
    several = samerows.several_text(n_([x for x in rest if len(samerows.sources(x)) > 1]))
    by_src = [
        f'{d_ai:,} deferred by the AI',
        f'{d_exec:,} deferred by the pipeline{H.pipeline_note(rest)}',
        f'{d_chk:,} automated check{"" if d_chk == 1 else "s"}',
    ]
    also = [x for x in [f'{n_tied:,} under "To-Do"' if n_tied else ''] if x]
    tail = f' (also {", ".join(also)}; {n_all:,} in all)' if also else ''
    B.append(
        f'<p class="bysource">Deferred, by source: {" · ".join(by_src)}{tail}{f". {several}." if several else ""}</p></div></section>'
    )
    # ---- page strip (one Tab stop with JavaScript), and the plain list that works without it; descriptions in full
    n_pages = int(g.get('pages') or 0)
    lv, notes = g['page_level'], g['page_notes']
    mentions = {}  # page → the sections that name it, with the first such item in each
    for b in blocks:
        for iid, text in b['items']:
            for p in page_refs(text):
                if not any(x[1] == b['anchor'] for x in mentions.get(p, [])):
                    mentions.setdefault(p, []).append((iid, b['anchor'], b['title']))
    # ---- #223 B2: "Record", five closed rows, each with a one-line summary: Pages, Summary, Review of the AI's Decisions,
    # Details by Section, Run Record
    B.append(
        '<section class="record band slate" aria-labelledby="rec-h"><h2 id="rec-h">Record</h2><div class="body">'
        '<p class="evidence">Automated checks are evidence, not legal sign-off. The accessibility evaluation (PAC 2026 and a '
        'screen-reader test) is the final check by a person.</p>'
    )

    def row(title, side, inner, rid='', hid=''):
        return (
            f'<details class="rec"{f" id={chr(34)}{rid}{chr(34)}" if rid else ""}><summary><strong{f" id={chr(34)}{hid}{chr(34)}" if hid else ""}>{E(title)}</strong>'
            f' <span class="side">{E(side)}</span></summary><div class="in">' + inner + '</div></details>'
        )

    if n_pages:
        B.append(
            f'<details class="rec" id="pages-row"><summary><strong id="pg-h">Pages</strong> <span class="side">{len(lv):,} of {n_pages:,} pages have something listed</span></summary><div class="in">'
            '<p class="legend">Each cell is one page, in order.'
            '<span class="cell safety"></span>safety check failed<span class="cell person"></span>needs a person<span class="cell"></span>nothing listed'
            '<span class="sw pinned"></span>pinned<span class="sw active"></span>preview</p>'
        )
        B.append(
            '<div class="strip" id="strip" aria-hidden="true">'
            + ''.join(
                f'<span class="cell {lv.get(str(p), "")}" id="pg-{p}" data-p="{p}" data-l="{E(pgl(p))}" data-lv="{lv.get(str(p), "")}"'
                f' data-n="{E(" · ".join(notes.get(str(p), [])))}" title="{E(pgl(p))}"></span>'
                for p in range(1, n_pages + 1)
            )
            + '</div>'
            '<div id="stripinfo" aria-live="polite"></div><div id="strippreview" aria-live="polite"></div><div id="stripstatus" class="vh" role="status"></div>'
            '<script type="application/json" id="mentions">'
            + json_block({p: [[i, t] for i, _, t in v] for p, v in mentions.items()})
            + '</script>'
        )
        listed = sorted(lv, key=int)
        B.append(
            f'<details id="pagelist"><summary>Pages with Something Listed ({len(listed)})</summary><ul>'
            + ''.join(
                f'<li><a class="pg" href="#pg-{p}">{E(pgl(p))}</a>: {"safety check failed: " if lv[p] == "safety" else ""}{E("; ".join(notes.get(p, [])))}</li>'
                for p in listed
            )
            + '</ul></details></div></details>'
        )
    B.append(row('Summary', summary_side, summary_in, rid='summary-row'))
    if rev_card:  # the run itself, not a previous version (#98)
        rv_html = ''.join(rev_card)
        rv_html = rv_html.replace(
            '<section class="card-review" aria-labelledby="rev-h"><h2 id="rev-h">Review of the AI\'s Decisions</h2>',
            '<div class="card-review">',
            1,
        )
        rv_html = rv_html[: rv_html.rfind('</section>')] + '</div>'
        sl = re.search(r'<p(?: class="sumline")?><strong>(Session[^<]*)</strong>(.*?)</p>', rv_html)
        side = (
            re.sub(r'<[^>]+>', '', sl.group(1) + sl.group(2)).replace('&amp;', '&')
            if sl
            else 'Not reviewed by a person'
            if not (rec.get('review') or {}).get('sessions')
            else 'Review recorded'
        )
        B.append(row("Review of the AI's Decisions", side, rv_html, rid='review-row', hid='rev-h'))
    # ---- review.md's sections, collapsible, in the same order (WCAG only)
    shown_blocks = [b for b in blocks if not (b['h2'] and b['title'].lower() == 'for a person to check')]
    n_need = sum(1 for b in shown_blocks if b.get('need'))
    B.append(
        f'<details class="rec" id="secs-row"><summary><strong id="secs-h">Details by Section</strong> <span class="side">{len(shown_blocks)} sections'
        f'{f", {n_need} with something for a person" if n_need else ""}</span></summary><div class="in">'
        '<p class="key"><span class="dot" aria-hidden="true"></span>needs a person</p><div class="index">'
    )
    for b in blocks:
        if b['h2'] and b['title'].lower() == 'for a person to check':  # Title Case from 2026-11
            if any(x.strip() for x in b['lines']):
                B.append('</div><h3 class="group">For a Person to Check</h3><div class="index">')
            continue
        n_items = (
            b['entries'] if 'entries' in b else len(re.findall(r'<(?:li|tr) id=', b['html']))
        )  # real entries: rows and list items, not notes
        cnt = f'{n_items} item{"" if n_items == 1 else "s"}' if n_items else ''
        nn = b.get('need') or 0  # the Overview's definition, see need_items()
        needb = (
            (
                f'<span class="vh"> · </span><span class="count need"><span aria-hidden="true">{nn}</span>'
                f'<span class="vh">{nn} need{"s" if nn == 1 else ""} a person</span></span>'
            )
            if nn
            else ''
        )
        opened = ''  # every section starts closed
        search = (
            (
                f'<div class="secsearch" hidden><label for="q-{E(b["anchor"])}">Search This Section</label> '
                f'<input type="search" id="q-{E(b["anchor"])}"> <span class="found note" aria-live="polite"></span></div>'
            )
            if n_items >= SEARCH_MIN
            else ''
        )
        shown_t = (
            re.sub(r' \((\d+)\)$', '', b['title'])
            if re.search(r' \((\d+)\)$', b['title']) and int(re.search(r'\((\d+)\)$', b['title']).group(1)) == n_items
            else b['title']
        )
        B.append(
            f'<details class="sec" id="{E(b["anchor"])}"{opened}><summary><h3>{E(TC(shown_t))}</h3>'
            + (f'<span class="count">{E(cnt)}</span>' if cnt else '')
            + needb
            + '</summary>'
            + search
            + b['html']
            + '</details>'
        )
    B.append('</div></div></details>')
    B.append(
        row(
            'Run Record',
            'Run details, costs, and software',
            run_in or '<p>No run details were recorded.</p>',
            rid='run-details',
        )
    )
    B.append('</div></section></main>')
    script = (
        r"""
(function () {
  // one highlight at a time: a Details or page link marks where it landed; the next click elsewhere clears it
  function clearHit() { var h = document.querySelector('.hit'); if (h) h.classList.remove('hit'); }
  function land(el) {
    clearHit(); el.setAttribute('tabindex', '-1'); el.classList.add('hit');   // centred, unless it is about as tall as the window: its heading would be above the top
    for (var d = el.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;
    el.scrollIntoView({block: el.getBoundingClientRect().height > window.innerHeight * 0.7 ? 'start' : 'center'}); el.focus({preventScroll: true});
  }
  // a table's box scrolls sideways on a narrow screen; only then is it a Tab stop (and named), so it can be scrolled by keyboard
  function tableName(w) {               // the box's name: its section's heading (numbered when the section has several tables)
    var sec = w.closest('details.sec') || w.closest('section'), hd = sec && sec.querySelector('h2, h3');
    var name = (hd ? hd.textContent.trim() : 'Table'), all = sec ? sec.querySelectorAll('.tw') : [w];
    return (all.length > 1 ? name + ', table ' + (Array.prototype.indexOf.call(all, w) + 1) : name) + ' (scrolls sideways)';
  }
  function fitTables() {
    Array.prototype.forEach.call(document.querySelectorAll('.tw'), function (w) {
      if (w.scrollWidth > w.clientWidth + 1) { w.tabIndex = 0; w.setAttribute('role', 'region'); w.setAttribute('aria-label', tableName(w)); }
      else { w.removeAttribute('tabindex'); w.removeAttribute('role'); w.removeAttribute('aria-label'); }
    });
  }
  fitTables(); window.addEventListener('resize', fitTables); document.addEventListener('toggle', fitTables, true);
  var t = document.getElementById('issues'), box = document.getElementById('filterbox'), tbox = document.getElementById('topicbox');
  if (t && (box || tbox)) {
    if (box) box.hidden = false;
    if (tbox) tbox.hidden = false;
    var sel = document.getElementById('kind'), q = document.getElementById('defq'), shown = document.getElementById('shown'),
        empty = document.getElementById('defempty'), wrap = document.getElementById('isswrap');
    var rows = Array.prototype.slice.call(t.querySelectorAll('tr[data-kind]'));
    var curTopic = '', curTopicLabel = '', qTimer = null;
    function fromSource(r, k) { return r.getAttribute('data-kind').split(' ').indexOf(k) >= 0; }   // a joined row has two
    function rowCount(r) { return parseInt(r.getAttribute('data-count') || '1', 10) || 1; }
    function matchCount(r, v) {
      if (!v) return rowCount(r);
      var grp = r.querySelector('ul.grouped');
      if (!grp) return rowCount(r);
      var lis = grp.querySelectorAll('li'), hits = 0;
      for (var i = 0; i < lis.length; i++) if (lis[i].textContent.toLowerCase().indexOf(v) >= 0) hits++;
      return hits || rowCount(r);
    }
    function rowText(r) {                // and what the findings joined into it are called, said in their links
      var t = (r.cells[0] ? r.cells[0].textContent : '') + ' ' + (r.cells[2] ? r.cells[2].textContent : '');
      Array.prototype.forEach.call(r.querySelectorAll('ul.links li + li .vh'), function (h) { t += ' ' + h.textContent; });
      return t.toLowerCase();
    }
    function emptyMsg(tp, src, v) {
      if (tp && src && v) return 'No findings for this category and source matching this search.';
      if (tp && src) return 'No findings for this category and source.';
      if (tp && v) return 'No findings for this category matching this search.';
      if (src && v) return 'No findings from this source matching this search.';
      if (tp) return 'No findings for this category.';
      if (src) return 'No findings from this source.';
      return 'No findings match this search.';
    }
    function updateSources() {
      if (!sel) return;
      Array.prototype.forEach.call(sel.options, function (opt) {
        var k = opt.value, n = 0;
        rows.forEach(function (r) {
          if ((!curTopic || r.getAttribute('data-topic') === curTopic) && (!k || fromSource(r, k))) n += rowCount(r);
        });
        opt.textContent = (opt.getAttribute('data-label') || opt.textContent) + ' (' + n + ')';
      });
    }
    function applyFilter(announce, debounce) {
      var src = sel ? sel.value : '', v = q ? q.value.trim().toLowerCase() : '', n = 0;
      rows.forEach(function (r) {
        var okT = !curTopic || r.getAttribute('data-topic') === curTopic;
        var okK = !src || fromSource(r, src);
        var okQ = !v || rowText(r).indexOf(v) >= 0;
        var on = okT && okK && okQ;
        r.hidden = !on;
        var grp = r.querySelector('ul.grouped');
        if (grp) {
          var lis = grp.querySelectorAll('li'), more = r.querySelector('.more-link'), hits = 0;
          if (on && v) {
            for (var i = 0; i < lis.length; i++) if (lis[i].textContent.toLowerCase().indexOf(v) >= 0) hits++;
            for (var i = 0; i < lis.length; i++) {
              lis[i].hidden = hits ? (lis[i].textContent.toLowerCase().indexOf(v) < 0) : (lis[i].getAttribute('data-overflow') === '1');
            }
            if (more) more.hidden = hits > 0;
          } else {
            for (var i = 0; i < lis.length; i++) lis[i].hidden = lis[i].getAttribute('data-overflow') === '1';
            if (more) more.hidden = false;
          }
        }
        if (on) n += matchCount(r, v);
      });
      if (empty && wrap) {
        if (n === 0) { empty.textContent = emptyMsg(curTopic, src, v); empty.hidden = false; wrap.hidden = true; }
        else { empty.hidden = true; wrap.hidden = false; }
      }
      fitTables();
      if (!announce || !shown) return;
      var parts = [];
      if (curTopicLabel) parts.push(curTopicLabel);
      if (sel && src) parts.push(sel.options[sel.selectedIndex].getAttribute('data-label') || src);
      if (v) parts.push('search "' + q.value.trim() + '"');
      var msg = n + (n === 1 ? ' finding' : ' findings') + ' shown' + (parts.length ? ': ' + parts.join(', ') : '');
      clearTimeout(qTimer);
      if (debounce) qTimer = setTimeout(function () { shown.textContent = msg; }, 350);
      else shown.textContent = msg;
    }
    if (tbox) {
      var btns = Array.prototype.slice.call(tbox.querySelectorAll('button[data-topic]'));
      btns.forEach(function (b) {
        b.addEventListener('click', function () {
          btns.forEach(function (o) { o.setAttribute('aria-pressed', o === b ? 'true' : 'false'); });
          curTopic = b.getAttribute('data-topic') || '';
          curTopicLabel = curTopic ? (b.getAttribute('data-label') || '') : '';
          updateSources(); applyFilter(true, false);
        });
      });
    }
    if (sel) sel.addEventListener('change', function () { applyFilter(true, false); });
    if (q) q.addEventListener('input', function () { applyFilter(true, true); });
    // the "i" about the sources: its box opens and closes like the ones on the review page (WCAG 1.4.13). While the pointer rests on either it stays; a
    // click, a tap or the keyboard keeps it until it is closed; "×" and Escape give the focus back. A popover, since the section cuts off what leaves it
    var ib = document.getElementById('srcinfo'), pop = document.getElementById('srcpop'), kept = false, ptimer = null;
    if (ib && pop && pop.showPopover) {
      var isOpen = function () { return ib.getAttribute('aria-expanded') === 'true'; };
      var openPop = function () {
        clearTimeout(ptimer); if (isOpen()) return;
        pop.showPopover(); ib.setAttribute('aria-expanded', 'true');
        var r = ib.getBoundingClientRect(), vw = document.documentElement.clientWidth, w = pop.offsetWidth, h = pop.offsetHeight;
        var up = r.bottom + 6 + h > window.innerHeight && r.top - 6 - h > 0, from = document.getElementById('filterbox').getBoundingClientRect().left;      // never left of the bar, unless the window is too narrow
        pop.style.left = (Math.max(16, Math.min(Math.max(from, r.right - w), vw - 16 - w)) + window.pageXOffset) + 'px';
        pop.style.top = ((up ? r.top - 6 - h : r.bottom + 6) + window.pageYOffset) + 'px';
      };
      var closePop = function (back) { clearTimeout(ptimer); if (!isOpen()) return; kept = false; pop.hidePopover(); ib.setAttribute('aria-expanded', 'false'); if (back) ib.focus(); };
      ib.addEventListener('click', function () { if (isOpen() && kept) closePop(true); else { openPop(); kept = true; } });
      pop.querySelector('.srcpop-x').addEventListener('click', function () { closePop(true); });
      [ib, pop].forEach(function (el) {
        el.addEventListener('mouseenter', openPop);
        el.addEventListener('mouseleave', function () { if (!kept) { clearTimeout(ptimer); ptimer = setTimeout(function () { closePop(false); }, 150); } });
      });
      document.addEventListener('keydown', function (e) {
        if (e.key !== 'Escape' || !isOpen()) return;
        var a = document.activeElement, mine = kept || a === ib || pop.contains(a);
        if (mine) { e.preventDefault(); e.stopPropagation(); }
        closePop(mine);
      }, true);
      window.addEventListener('resize', function () { closePop(pop.contains(document.activeElement)); });
    }
  }
  // the page strip: one Tab stop. Hover and the arrow keys preview a page; a click or Enter pins it (its details stay, and
  // while pinned, a preview shows on its own line below); clicking the pinned cell, clicking outside the strip, or Escape unpins
  var s = document.getElementById('strip'), info = document.getElementById('stripinfo'), pre = document.getElementById('strippreview'),
      ann = document.getElementById('stripstatus'), mj = document.getElementById('mentions'), mentions = mj ? JSON.parse(mj.textContent) : {};
  var cells = s ? s.querySelectorAll('.cell') : [], cur = 0, pinned = -1;
  function label(i) { return cells[i].getAttribute('data-l'); }
  function fill(el, i, lead) {          // a page's details: what needs a person, and each section that names it, linked to the item
    el.textContent = '';
    if (lead) {                         // a swatch like the cell's outline; the word stays for screen readers
      var sw = document.createElement('span'); sw.className = 'sw ' + (lead === 'Pinned' ? 'pinned' : 'active'); sw.setAttribute('aria-hidden', 'true'); el.appendChild(sw);
      var v = document.createElement('span'); v.className = 'vh'; v.textContent = lead + ' '; el.appendChild(v);
    }
    var c = cells[i], n = c.getAttribute('data-n'), m = mentions[c.getAttribute('data-p')] || [];
    var base = label(i) + ': ' + (n || 'nothing needs a person'), stop = /[.!?]$/.test(base) ? '' : '.';   // no doubled full stop
    el.appendChild(document.createTextNode(base + stop + (m.length ? ' Mentioned in: ' : '')));
    m.forEach(function (x, k) {
      var a = document.createElement('a'); a.href = '#' + x[0]; a.textContent = x[1]; el.appendChild(a);
      el.appendChild(document.createTextNode(k < m.length - 1 ? ' · ' : '.'));
    });
  }
  function setActive(i) {
    cells[cur].classList.remove('active'); cells[cur].removeAttribute('aria-selected'); cur = i;
    cells[i].classList.add('active'); cells[i].setAttribute('aria-selected', 'true'); s.setAttribute('aria-activedescendant', cells[i].id);
  }
  function preview(i) {
    setActive(i);
    if (pinned < 0) fill(info, i, '');
    else if (i !== pinned) fill(pre, i, 'Preview');
    else pre.textContent = '';
  }
  function optLabel(i) {
    var lv = cells[i].getAttribute('data-lv');
    cells[i].setAttribute('aria-label', label(i) + ': ' + (lv === 'safety' ? 'safety check failed' : lv === 'person' ? 'needs a person' : 'nothing listed')
                          + (i === pinned ? ', pinned' : ''));
  }
  function pin(i) {
    var was = pinned; pinned = i;
    if (was >= 0) { cells[was].classList.remove('pinned'); optLabel(was); }
    cells[i].classList.add('pinned'); optLabel(i); setActive(i); fill(info, i, 'Pinned'); pre.textContent = '';
    ann.textContent = label(i) + ' pinned';
  }
  function unpin() {
    if (pinned < 0) return;
    var i = pinned; pinned = -1; cells[i].classList.remove('pinned'); optLabel(i); pre.textContent = ''; fill(info, cur, '');
    ann.textContent = label(i) + ' unpinned';
  }
  function goPage(c) {                  // from a page link: that page, pinned, with everything listed for it
    // #223 B2: the strip sits in the "Pages" row of "Record", closed by default: every fold around it opens first
    for (var d = s.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;
    pin(Array.prototype.indexOf.call(cells, c)); s.scrollIntoView({block: 'center'}); s.focus({preventScroll: true});
  }
  if (s) {
    s.removeAttribute('aria-hidden'); s.setAttribute('role', 'listbox'); s.setAttribute('tabindex', '0');
    s.setAttribute('aria-label', 'Pages, one per cell: arrow keys to move, Enter to pin a page, Escape to unpin');
    Array.prototype.forEach.call(cells, function (c, i) {
      c.setAttribute('role', 'option'); c.removeAttribute('title'); optLabel(i);
      c.addEventListener('mouseenter', function () { preview(i); });
      c.addEventListener('click', function () { if (pinned === i) unpin(); else pin(i); s.focus({preventScroll: true}); });
    });
    s.addEventListener('mouseleave', function () { if (pinned >= 0) pre.textContent = ''; });
    s.addEventListener('focus', function () { preview(cur); });
    s.addEventListener('keydown', function (e) {
      var k = e.key, i = cur, row = Math.max(1, Math.round(s.clientWidth / 11));
      if (k === 'Enter' || k === ' ') { e.preventDefault(); if (pinned === cur) unpin(); else pin(cur); return; }
      if (k === 'Escape') { if (pinned >= 0) { e.preventDefault(); unpin(); } return; }
      if (k === 'ArrowRight') i++; else if (k === 'ArrowLeft') i--; else if (k === 'ArrowDown') i += row; else if (k === 'ArrowUp') i -= row;
      else if (k === 'Home') i = 0; else if (k === 'End') i = cells.length - 1; else return;
      e.preventDefault(); preview(Math.max(0, Math.min(cells.length - 1, i)));
    });
  }
  document.addEventListener('click', function (e) {
    var inStrip = s && (s.contains(e.target) || info.contains(e.target) || pre.contains(e.target));
    var a = e.target.closest && e.target.closest('a[href^="#"]');
    var el = a && document.getElementById(a.getAttribute('data-item') || a.getAttribute('href').slice(1));
    if (s && !inStrip && !(el && el.classList.contains('cell'))) unpin();     // a click outside the strip unpins
    if (!el) { if (!(s && s.contains(e.target))) clearHit(); return; }
    e.preventDefault(); if (el.classList.contains('cell')) { clearHit(); goPage(el); } else land(el);
    history.replaceState(null, '', '#' + el.id);
  });
  if (location.hash) {
    var h = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (h) { if (h.classList.contains('cell')) goPage(h); else land(h); }
  }
})();
(function () {
  // "show full text": the block starts hidden; an inline button at the end of the excerpt opens and closes it
  function setOpen(btn, open) {
    var blk = document.getElementById(btn.getAttribute('aria-controls'));
    blk.hidden = !open; btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    btn.querySelector('.lab').textContent = open ? 'hide full text' : 'show full text';
  }
  Array.prototype.forEach.call(document.querySelectorAll('span.fulltext'), function (blk) {
    var b = document.createElement('button'); b.type = 'button'; b.className = 'ftb'; b.setAttribute('aria-controls', blk.id);
    b.innerHTML = '<span class="tri" aria-hidden="true"></span><span class="lab"></span>';
    blk.parentNode.insertBefore(b, blk); setOpen(b, false);
    b.addEventListener('click', function () { setOpen(b, b.getAttribute('aria-expanded') !== 'true'); });
  });
  // search inside a long section: rows and list items that do not contain the words are hidden; the count is read out.
  // An item that matches only in its hidden full text shows that text (clearing the search leaves it open)
  function shownText(it) {
    var c = it.cloneNode(true); Array.prototype.forEach.call(c.querySelectorAll('span.fulltext, button.ftb'), function (x) { x.remove(); });
    return c.textContent.toLowerCase();
  }
  Array.prototype.forEach.call(document.querySelectorAll('.secsearch'), function (box) {
    box.hidden = false;
    var q = box.querySelector('input'), out = box.querySelector('.found'), items = box.parentNode.querySelectorAll('li[id], tr[id]');
    var total = box.parentNode.querySelectorAll('li[id]:not([data-entry="no"]):not([data-sub]), tr[id]:not([data-entry="no"])').length;   // as the badge counts (round 18: a nested line counts with its parent)
    q.addEventListener('input', function () {
      var v = q.value.trim().toLowerCase(), n = 0, notes = 0;
      Array.prototype.forEach.call(items, function (it) {
        var on = !v || it.textContent.toLowerCase().indexOf(v) >= 0; it.hidden = !on;
        if (on && !it.hasAttribute('data-sub')) { if (it.getAttribute('data-entry') === 'no') notes++; else n++; }
        if (v && on && shownText(it).indexOf(v) < 0)
          Array.prototype.forEach.call(it.querySelectorAll('button.ftb'), function (b) {
            var blk = document.getElementById(b.getAttribute('aria-controls'));
            if (blk && blk.textContent.toLowerCase().indexOf(v) >= 0) setOpen(b, true);
          });
      });
      out.textContent = v ? n + ' of ' + total + ' shown' + (notes ? ', and ' + notes + ' note' + (notes === 1 ? '' : 's') : '') : '';
    });
  });
})();
"""
        + _css('scorecard.js')
        + f'PdfremCard(document);{H.CLEAR_SEARCH}'
    )  # the notes and full-results boxes, and the scorecard's folding
    out = out or os.path.join(R, 'review.html')
    tmp = f'{out}.{os.getpid()}.tmp'  # whole or not at all: a stop mid-write never leaves half a page
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(page(f'Review: {book}', '\n'.join(B), script))
    os.replace(tmp, out)
    return out


def safety_state(g):
    """'ok', 'failed' (a check that is present failed), 'not met' (#223 A4: the only failing check is "all content tagged
    or decoration", and what is untagged is the input's own) or 'not checked' (none failed, but the run recorded fewer than
    the five checks, none at all included, or was made before verify compared the result with its input): the same rule
    as glance.safety_line() (review 16 J3; review 04 N3)."""
    if g.get('safety_ok'):
        return 'ok'
    bad = [x for x in g.get('safety') or [] if not x['ok']]
    if any(not x.get('state') for x in bad):
        return 'failed'
    if any(x.get('state') == 'not checked' for x in bad):
        return 'not checked'
    return 'not met' if bad else 'not checked'


_BATCH_LOCKS, _BATCH_LOCKS_LOCK = {}, threading.Lock()


def summary_html(Bdir):
    """summary.html for a batch folder (see _summary_html), one rebuild at a time per batch in this process: the app
    rebuilds it in a thread after each Record, and two Records close together would otherwise write it at once."""
    key = os.path.realpath(Bdir)
    with _BATCH_LOCKS_LOCK:
        lk = _BATCH_LOCKS.setdefault(key, threading.Lock())
    with lk:
        return _summary_html(Bdir)


def summary_rows(Bdir, build=False):
    """The batch dashboard's rows, one per book folder, most work first (summary.html, and the app's batch page draws the
    same rows: #45 P8). build: a missing review.html is built (summary.html's own rebuild only)."""
    from lib import editlinks as EL

    rows = []
    for name in sorted(os.listdir(Bdir)):
        R = os.path.join(Bdir, name)
        if not os.path.isdir(R):
            continue
        rp = os.path.join(R, 'record.json')
        if os.path.exists(rp):
            rec = json.load(open(rp, encoding='utf-8'))
            labels = labels_of(R, rec)
            g = glance_of(R, rec, labels)
            if build and not os.path.exists(os.path.join(R, 'review.html')):
                from lib import runlock  # the book's own writers hold its record lock; a busy book keeps no page

                try:
                    with runlock.record_lock(R, runlock.REQUEST_WAIT):
                        review_html(R, rec, None, labels)
                except runlock.Busy:
                    pass
            vg = g['verapdf']
            rows.append(
                {
                    'name': name,
                    'done': True,
                    'ready': g['ready'],
                    'needs': g['needs_person']['total'],
                    'np': g['needs_person'],
                    'ai': G.ai_count(g['ai_decisions']),
                    'reviewed': g['ship'][0]['ok'],
                    'safety': safety_state(g),
                    'status': (g.get('status') or {}).get('text') or ('Ready' if g['ready'] else 'Not Ready'),
                    'st': (g.get('status') or {}).get('name'),
                    'vb': vg.get('before_rules'),
                    'va': vg.get('after_rules'),
                    'new': len(vg.get('newly_failing') or []),
                    'skipped': len(verarules.not_run((rec.get('verapdf') or {}).get('after'))),
                    'cost': origin.summary(rec)['cost_usd'],
                    'pages': (rec.get('document') or {}).get('pages'),  # the AI call's cost (11.5)
                    'edited': [
                        {
                            'label': c['name'],
                            'state': c['state'],
                            'href': EL.rel_page(Bdir, c['run']) if c['state'] == 'finished' else None,
                        }
                        for c in EL.copies(R)
                    ],
                }
            )  # #98: a book with an edited copy, so the right one is shipped
        elif os.path.exists(os.path.join(R, '_intake', 'intake.json')):
            ij = json.load(open(os.path.join(R, '_intake', 'intake.json'), encoding='utf-8'))
            rows.append(
                {
                    'name': name,
                    'done': False,
                    'status': f'{ij.get("status") or "not finished"}: {ij.get("summary") or ""}',
                }
            )
    rows.sort(key=lambda r: (not r['done'], -(r.get('needs') or 0)))
    return rows


def edited_mark(r):
    """summary.html's Status cell: the edited copies of this book, each linked when it has a dashboard (#98)."""
    ed = r.get('edited') or []
    if not ed:
        return ''
    from lib import editlinks as EL

    return (
        f'<br><span class="note">Edited cop{"y" if len(ed) == 1 else "ies"}: '
        + ', '.join(
            (f'<a href="{E(c["href"])}">{E(c["label"])}</a>' if c.get('href') else E(c['label']))
            + f' ({E(EL.words(c["state"], inline=True))})'
            for c in ed
        )
        + '</span>'
    )


def batch_title(Bdir):
    """The batch's plain name, as the app shows it (runs/.app/run-names.json), else its folder's name."""
    B = os.path.normpath(os.path.abspath(Bdir))
    lab = os.path.basename(B)
    try:
        name = json.load(
            open(os.path.join(os.path.dirname(os.path.dirname(B)), '.app', 'run-names.json'), encoding='utf-8')
        )['batches'][lab]['name']
    except (OSError, ValueError, KeyError, TypeError):
        name = None
    return name if isinstance(name, str) and name.strip() else lab


def _summary_html(Bdir):
    """summary.html for a batch folder: one row per book, most work first; each book's review.html is (re)built."""
    rows = summary_rows(Bdir, build=True)
    mx = max([1] + [r['needs'] for r in rows if r['done']])
    skipped = [r.get('skipped') for r in rows]
    label = batch_title(Bdir)
    B = [
        f'<header class="top"><h1>Batch {E(label)}</h1><div class="meta">{len(rows)} books · <a href="summary.md">summary.md</a> (cost, time and model per book)'
        ' · each book name opens its dashboard</div></header><main id="main" tabindex="-1">',
        f'<p><strong>Ready:</strong> {sum(1 for r in rows if r.get("st") == "Ready")} · <strong>Shipped:</strong> {sum(1 for r in rows if r.get("st") == "Shipped")} · '
        f'<strong>Pending Evaluation:</strong> {sum(1 for r in rows if r.get("st") == "Pending Evaluation")} · of {len(rows)} books · '
        f'<strong>Needs a person:</strong> {sum(r.get("needs") or 0 for r in rows):,} items · '
        f'<strong>Safety checks failed:</strong> {sum(1 for r in rows if r["done"] and r["safety"] == "failed")} books'
        + (
            f' · not met: {nm_} books'
            if (nm_ := sum(1 for r in rows if r['done'] and r['safety'] == 'not met'))
            else ''
        )
        + (
            f' · not checked: {nc_} books'
            if (nc_ := sum(1 for r in rows if r['done'] and r['safety'] == 'not checked'))
            else ''
        )
        + '</p>',
        '<p class="note">Sorted by "Needs a person", most work first. Automated checks are evidence, not sign-off.'
        + (f' veraPDF: {E(vn_)}' if (vn_ := verarules.batch_note(skipped)) else '')
        + '</p>',
        '<div class="tw"><table id="books"><thead><tr>'
        + ''.join(
            f'<th scope="col"{' class="num"' if n else ""} data-k="{k}"{' aria-sort="descending"' if k == "needs" else ""}>{E(t)}</th>'
            for t, k, n in (
                ('Book', 'name', 0),
                ('Status', 'status', 0),
                ('Needs a Person', 'needs', 1),
                ('AI Decisions', 'ai', 1),
                ('Safety', 'safety', 0),
                ('veraPDF WCAG Rules', 'va', 1),
                ('AI Cost', 'cost', 1),
                ('Pages', 'pages', 1),
            )
        )
        + '</tr></thead><tbody>',
    ]
    for r in rows:
        if not r['done']:
            B.append(f'<tr><td>{E(r["name"])}</td><td colspan="7">{E(r["status"])}</td></tr>')
            continue
        B.append(
            f'<tr><td data-v="{E(r["name"])}"><a href="{E(r["name"])}/review.html">{E(r["name"])}</a></td>'
            f'<td data-v="{E(r["status"])}">{E(r["status"])}{"" if r["reviewed"] else " <span class=note>(not reviewed)</span>"}{edited_mark(r)}</td>'
            f'<td class="num" data-v="{r["needs"]}">{r["needs"]} <span class="bar" style="display:inline-block;width:80px;vertical-align:middle" aria-hidden="true"><i style="width:{100 * r["needs"] / mx:.0f}%"></i></span>'
            f'<br><span class="note">{r["np"]["ai_deferrals"]} deferred by the AI · {r["np"]["executor_deferrals"]} deferred by the pipeline · {r["np"]["check_rows"]} automated check{"" if r["np"]["check_rows"] == 1 else "s"}'
            + (f' · {r["np"]["several_sources"]} from more than one source' if r['np'].get('several_sources') else '')
            + (
                f' · {r["np"]["language_unplaced"]} language tag{"" if r["np"]["language_unplaced"] == 1 else "s"} not placed'
                if r['np'].get('language_unplaced')
                else ''
            )
            + '</span></td>'
            f'<td class="num" data-v="{r["ai"]}">{r["ai"]:,}</td>'
            f'<td data-v="{ {"ok": 3, "not met": 2, "not checked": 1}.get(r["safety"], 0) }"><span class="tag {"ok" if r["safety"] == "ok" else "safety" if r["safety"] == "failed" else ""}">'
            f'{ {"ok": "OK", "failed": "Failed", "not met": "Not Met"}.get(r["safety"], "Not Checked") }</span></td>'
            f'<td class="num" data-v="{r["va"] if r["va"] is not None else -1}">'
            + (f'{r["vb"] if r["vb"] is not None else "–"} → {r["va"]}' if r['va'] is not None else 'not run')
            + (f' <strong>({r["new"]} new)</strong>' if r['new'] else '')
            + (
                f'<br><span class="note">{E(own_)}</span>'
                if (own_ := verarules.own_note(r['skipped'], skipped))
                else ''
            )
            + '</td>'
            f'<td class="num" data-v="{r["cost"] or 0}">'
            + (
                f'{origin.money(r["cost"])}<br><span class="note">{origin.money(r["cost"] / r["pages"])} per page</span>'
                if r['cost'] is not None and r['pages']
                else f'{origin.money(r["cost"])}'
                if r['cost'] is not None
                else 'not recorded'
            )
            + '</td>'
            f'<td class="num" data-v="{r["pages"] or 0}">{r["pages"] or "not counted"}</td></tr>'
        )
    B.append('</tbody></table></div></main>')
    script = r"""
(function () {
  function fitTables() {               // the table's box scrolls sideways on a narrow screen: only then is it a Tab stop
    Array.prototype.forEach.call(document.querySelectorAll('.tw'), function (w) {
      if (w.scrollWidth > w.clientWidth + 1) { w.tabIndex = 0; w.setAttribute('role', 'region'); w.setAttribute('aria-label', 'Books (scrolls sideways)'); }
      else { w.removeAttribute('tabindex'); w.removeAttribute('role'); w.removeAttribute('aria-label'); }
    });
  }
  fitTables(); window.addEventListener('resize', fitTables);
  var t = document.getElementById('books'); if (!t) return;
  var ths = t.querySelectorAll('th');
  Array.prototype.forEach.call(ths, function (th, col) {
    var b = document.createElement('button'); b.type = 'button'; b.textContent = th.textContent; th.textContent = ''; th.appendChild(b);
    b.addEventListener('click', function () {
      var desc = th.getAttribute('aria-sort') !== 'descending';
      Array.prototype.forEach.call(ths, function (h) { h.removeAttribute('aria-sort'); });
      th.setAttribute('aria-sort', desc ? 'descending' : 'ascending');
      var body = t.tBodies[0], rs = Array.prototype.slice.call(body.rows);
      rs.sort(function (a, b) {
        var x = a.cells[col] && a.cells[col].getAttribute('data-v'), y = b.cells[col] && b.cells[col].getAttribute('data-v');
        if (x === null) return 1; if (y === null) return -1;
        var nx = parseFloat(x), ny = parseFloat(y), c = (!isNaN(nx) && !isNaN(ny)) ? nx - ny : x.localeCompare(y);
        return desc ? -c : c;
      });
      rs.forEach(function (r) { body.appendChild(r); });
    });
  });
})();"""
    out = os.path.join(Bdir, 'summary.html')
    fd, tmp = tempfile.mkstemp(
        dir=Bdir, prefix='.summary.', suffix='.tmp'
    )  # whole or not at all, and its own temp file:
    try:  # readers take no lock; two processes may write
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(page(f'Batch {label}', '\n'.join(B), script, SUMMARY_CSS))
        os.chmod(tmp, 0o644)  # as the file was before (mkstemp makes 0600)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return out


def rebuild_batch(R, say=print):
    """A book in a batch folder: rebuild the batch's summary.html (summary.md stays the batch run's own record)."""
    B = os.path.dirname(os.path.abspath(R))
    if os.path.exists(os.path.join(B, 'summary.html')):
        try:
            summary_html(B)
            say(f'  {os.path.join(B, "summary.html")} rebuilt')
        except Exception as e:
            say(f'  note: summary.html not rebuilt ({type(e).__name__}: {e})')


def refresh_page(P, say=print):
    """A run linked to a hand-edited copy (#98): the parent a copy was made from, or a copy whose parent moved. Its
    review.html drawn again, under its record lock, so the link and the copy's state are current; then its batch's
    summary.html, when it is in one. A previous result (reviews/versions/<id>/) is never drawn again: its own page keeps
    its "replaced by" note, and it lists no copies. Never stops the caller: a busy run or a failure is a note, and the
    next rebuild (report_html.py RUN_DIR) catches up."""
    if not P or not os.path.isfile(os.path.join(P, 'record.json')):
        return
    from lib import runlock, release as REL

    if REL.run_dir_of(P) != os.path.abspath(P):
        return
    try:
        with runlock.record_lock(P, runlock.REQUEST_WAIT):
            out = review_html(P)
        say(f'  {out} rebuilt: it lists the edited copies')
    except runlock.Busy:
        say(f'  note: {os.path.join(P, "review.html")} not rebuilt (the run is busy); report_html.py "{P}" rebuilds it')
    except Exception as e:
        say(f'  note: {os.path.join(P, "review.html")} not rebuilt ({type(e).__name__}: {e})')
    rebuild_batch(P, say)


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == '--summary':
        for d in a[1:]:
            print(f'summary: {summary_html(d)}')
    else:
        for d in a:
            print(f'dashboard: {review_html(d)}')
