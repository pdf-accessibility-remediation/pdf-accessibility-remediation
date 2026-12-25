"""#227: why a line on the "Deferred" list needs a person, in words for library staff. The log (apply.py), review.md's own sections and
the validator keep their words; this module only reads them. A reason with no entry here is shown as the log wrote it, so a new reason
is never lost."""
import re, collections

KEPT = 'Hiding the line would also hide other text of the book, so it was left. Mark only the running head as decoration in the PDF.'
MISS = 'The rule found no such line there. Compare its wording with the printed page, and mark any running head still read aloud as decoration.'
WHY = [(re.compile(p, re.S), t) for p, t in (
    (r'^nothing was hidden by this rule', MISS),
    (r'^other text stands visible in its band', 'Other text stands at that place on the page, but not in the words the rule names. Compare the page, and mark any running head still read aloud as decoration.'),
    (r"^its spacing differs from the rule's pattern", "The line is spaced differently from the words the rule names. Mark it as decoration in the PDF."),
    (r'^the rule matched it, but it was not hidden', 'The rule names this line, but it was not hidden. Mark it as decoration in the PDF.'),
    (r'^a tag owns the run, and this rule', 'The line belongs to a tag, and the rule covers only text without one. Mark the line as decoration in the PDF.'),
    (r'^(?:its tag holds other text too|the line is split across tags|part of the line is in another tag|the line guard kept it)', KEPT),
    (r'^the same result on the same PDF every time', 'Found by the pipeline from the printed layout and left as it is. Correct the tags in the PDF.'),
    (r'^set the right tag \(e\.g\. haw, en\), or remove it', 'Choose the right language for these words, or remove the language.'),
    (r'^AI text is a draft: a person who reads (.+?) checks each page', r'The text the AI read is a draft. A person who reads \1 compares each page with the scan before the book ships.'),
    (r"^the AI's reading of these pages did not match the OCR's lines", "The AI's reading didn't match the lines of the OCR text, so it was kept as a draft and not placed in the PDF. A person who reads the language compares the page with the scan."),
    (r"^part of the AI's (reading could not be placed .*?)\.?(?: A person who reads the language compares the reading with the page)?\.?$", r"Part of the AI's \1. Correct the OCR text there."),    # logs before 2026-12-24 end with that sentence
    (r'^each may be split across text operators or drawn in(?:side)? a form.*?; a person checks them: (.*)$', "The AI read these words, but the pipeline could not find them again in the page's text, so they are still read as the OCR has them. Correct them in the OCR text: \\1"),
    (r"^the pipeline can't follow the text there; a person checks each page against the scan: (.*?)(?: \((\d+) of (\d+) places?\))?$", r'These words could not be corrected in every place. Compare the page with the scan: \1'),
    (r'^(\d+) figures on page$', r'The page has \1 figures, so which one the caption belongs to is not certain. Group each caption with its figure.'),
    (r'^tied to tagged text on (PDF \d+.*)$', r'The page has no tagged text, so the link was tied to text on \1. Check that the link is read in the right place.'),
)]
NONE = [(re.compile(p), t) for p, t in (                 # the log gives no reason for these
    (r'^CJK mixed with Latin in one run$', 'The languages stand in one piece of text, so each could not be tagged alone. Set the language of each part in the PDF.'),
    (r'^elements still outside the Document$', "These tags stand outside the document's main tag, so a screen reader may leave them out. Move them inside it."),
    (r'^\d+ more language names whose words look like another language$', 'Choose the right language for these words, or remove the language.'),
)]

RULE = re.compile(r'\brule \d+ \(("[^"]*"), (PDF [\d–]+(?: \(printed [^)]*\))?)\) on (PDF .+?)(?=; |: |\.$|$)')
def rule_words(t):
    """rule 7 ("X", PDF 3–9) on PDF 11 → "X" on PDF 11 (hidden on PDF 3–9): a rule's number says nothing on the page."""
    return RULE.sub(r'\1 on \3 (hidden on \2)', t)

def why(what, reason):
    """One reason of the log in plain words; the same reason is said once however many lines it stands for."""
    r = rule_words(re.sub(r' \(\d+[a-z]\)', '', str(reason or '').strip()))       # a build round's number, "(124b)", says nothing to staff
    if not r: return next((t for p, t in NONE if p.match(str(what or ''))), '')
    whole = next((m.expand(t) for p, t in WHY if (m := p.match(r))), None)
    if whole and not re.match(r'^(?:its |the line |the rule |part of |a tag owns)', r): return whole
    out = []                                             # a hiding rule's reasons, one per group of lines: "a (3 lines); b (1 line)"
    for x in re.split(r'(?<=line\)|ines\)); ', r):
        s = next((m.expand(t) for p, t in WHY if (m := p.match(x))), x)
        if out and out[-1].endswith('.'): s = s[:1].upper() + s[1:]
        if s not in out: out.append(s)
    s = ' '.join(out)
    return s[:1].upper() + s[1:] + ('' if s.endswith(('.', '…')) or re.search(r': [^.]*$', s) else '.')

KINDS = (  # the kinds of decision apply.py refuses: (its line in the log, what staff read)
    (re.compile(r'^artifact '), ('text to hide as a running head, page number or other decoration', 'texts to hide as running heads, page numbers or other decoration')),
    (re.compile(r'^/S '), ('change of tag type', 'changes of tag type')),
    (re.compile(r'^alt '), ('alt text', 'alt texts')), (re.compile(r'^actual_text '), ('spoken text', 'spoken texts')),
    (re.compile(r'^/Lang '), ('language', 'languages')), (re.compile(r'^off-page text'), ('text outside the page', 'texts outside the page')),
    (re.compile(r'^merge'), ('joining of two tags', 'joinings of two tags')), (re.compile(r'^table'), ('table change', 'table changes')),
    (re.compile(r'^toc'), ('contents page', 'contents pages')), (re.compile(r'^rolemap'), ('tag name', 'tag names')))
REFUSED = [(re.compile(p, re.S), t) for p, t in (
    (r'^element is not a single marked-content run', 'the tag holds more than that one piece of text'),
    (r'^not in the structure tree', 'the tag is no longer in the document'),
    (r'^alt text on the page scan', "it repeats the page's own text"),
    (r'^the spoken text adds or changes words', 'it adds or changes words'),
    (r'^a font whose strings', "the page's font can't be edited safely"),
    (r'^(?:bad page range|toc.*bad page range)', 'the AI listed single pages where a first and a last page are expected'),
    (r'^(?:next|previous) sibling is not one of', 'the text beside it is not the kind the change needs'),
    (r'^no element carries this tag', 'no tag of that name is in the document'),
    (r'^the table has too few rows', 'the table has too few rows for it'),
    (r"^the text's number is used twice on the page", 'the page numbers two pieces of text alike, so the right one is not certain'),
    (r'^no printed text found under this element', 'no printed text was found under the tag'),
    (r'^too different from the OCR text', 'the reading is too different from the OCR text to be a misreading of it'),
    (r'^the reply predates', 'its readings were made for an earlier version of the OCR text'),
    (r'^the audit finds no section read out of place', 'no section was found out of place there'),
    (r'^unknown style', 'the document has no such style'),
)]
def refused(r, late=None):
    """One refusal in plain words. late: pages of a refused section move that the pipeline itself lists as read far after their place."""
    if late and str(r or '').startswith('the audit finds no section read out of place'): return "the pipeline's check for moves doesn't cover short sections like this one, although these pages are read far after their place"
    return next((t for p, t in REFUSED if p.match(str(r or '').strip())), str(r or 'no reason was recorded').strip().rstrip('.'))
def refused_counts(items):
    """"12 texts to hide as … (the tag holds …) · 3 alt texts (…)" of apply.py's rejected and failed decisions, most first; the pages the log names."""
    c = collections.Counter()
    for x in items:
        op = str(x.get('op') or ''); k = next((n for p, n in KINDS if p.match(op)), ('other decision', 'other decisions'))
        c[k, refused(x.get('why') or x.get('error'))] += 1
    return ' · '.join(f'{n:,} {k[n != 1]} ({w})' for (k, w), n in c.most_common())

DROPPED = {  # the validator's `where`: (one, several, what a person does)
    'artifacts.text_rules': ('A rule for hiding running heads was not used', '{n} rules for hiding running heads were not used', 'These running heads may still be read aloud. Mark them as decoration.'),
    'toc': ('The AI\'s decision on a contents page was not used', 'The AI\'s decisions on {n} contents pages were not used', 'Check that the contents page is tagged as a table of contents.'),
    'move_section': ('A section the AI wanted to move was left where it is', '{n} sections the AI wanted to move were left where they are', 'Check the reading order there.'),
    'ocr_words': ('The AI\'s reading of a misread word was not used', 'The AI\'s readings of {n} misread words were not used', 'Compare these words with the scan, and correct them in the OCR text.'),
    'rolemap': ('A tag name the AI gave was not used', '{n} tag names the AI gave were not used', 'Check how this style is read.'),
}
def dropped(where): return DROPPED.get(where) or DROPPED.get(str(where).split('[')[0]) or ('A decision by the AI was not used', '{n} decisions by the AI were not used', 'Check the pages named.')

TOPIC = {'artifacts.text_rules': 'Page Furniture', 'toc': 'Headings and Contents', 'move_section': 'Reading Order', 'ocr_words': 'OCR and Text', 'rolemap': 'Tags and Structure'}
def item_pages(d):
    """The pages a dropped decision names: `pages` in any shape, or the item itself when it is a list of pages."""
    it = d.get('item'); ps = d['pages'] if d.get('pages') else it.get('pages') if isinstance(it, dict) else it
    ps = [ps] if isinstance(ps, int) else ps if isinstance(ps, list) else []
    ps = [p for p in ps if isinstance(p, int) and not isinstance(p, bool)]
    return sorted(range(ps[0], ps[1] + 1)) if str(d.get('where')) == 'move_section' and len(ps) == 2 and ps[0] <= ps[1] <= ps[0] + 2000 else sorted(ps)

def late(far, page):
    """The note of the row for short sections read far after their printed page. far: the page each is read after -> their pages."""
    ps = [p for p in far if isinstance(p, int)]
    after = '' if not ps else f' They are read after {page(ps[0])}.' if len(ps) == 1 else f' The furthest are read after {page(max(ps))}.'
    return f"A screen reader reads these places long after the text around them.{after} Move each back to its printed place in the PDF's tags, or confirm that it reads well where it is."

def whys(what, reasons, n_pages=0):
    """The grey note under one of the pipeline's rows: its reasons in plain words, each once."""
    if what == 'caption' and len(reasons) > 1: return 'Each of these pages has several figures, so which one the caption belongs to is not certain. Group each caption with its figure.'
    out = list(dict.fromkeys(x for r in reasons or [None] if (x := why(what, r))))
    if str(what).startswith('Endnotes built from'): out.append('The pages listed are the ones to check.')
    if n_pages > 100 and any(x == MISS for x in out): out.append(f'The rule covers {n_pages:,} pages, so look at a few of them first.')
    return ' '.join(out)

def no_unplaced(t):
    """The CJK readings row without the count of characters not placed: "Characters of AI readings not placed" says it."""
    return re.sub(r" · part of the AI's reading could not be placed in the OCR text, so a screen reader doesn't read it: (?:PDF \d+(?: \(printed [^)]*\))?, \d+ of \d+ Chinese, Japanese or Korean characters(?: \(nothing from this reading was attached\))?(?:; )?)+", '', t)

def covers(v, pages):
    """The approval names no pages (it is for all of them), or names every one of these. Pages that are not known are never covered."""
    if not v.get('pages'): return True
    spans = [[int(n) for n in p.split('-')] for p in re.sub(r'\s', '', str(v['pages'])).replace('–', '-').split(',') if re.fullmatch(r'\d+(?:-\d+)?', p)]
    return bool(pages) and all(any(s[0] <= p <= s[-1] for s in spans) for p in pages)
def closed_by(name, v):
    """An "Automated Checks" row whose work is the check the approval of the OCR text records (v: that approval)."""
    if name.startswith('Page readings: a person who reads Hawaiian'): return 'hawaiian' in str(v.get('reads') or '').lower()    # the approval asks for it only when the box is there
    return name.startswith(('CJK page readings:', 'OCR text added where pages had none', 'Existing OCR layer agrees'))

FIRST = ' Up to three pages are named for each word.'     # the audit's list keeps no more (audit.py)
def left_out(where, ds):
    """What the decisions left out said, for the note: the words the AI read, its reason to move a section, the styles it named."""
    its = [d['item'] for d in ds if isinstance(d.get('item'), dict)]; one = lambda xs: list(dict.fromkeys(str(x).strip() for x in xs if x))
    if where == 'ocr_words':
        both = [f'"{d["text"]}" as "{d["item"]["reads"]}"' for d in ds if d.get('text') and isinstance(d.get('item'), dict) and d['item'].get('reads')]      # what the page's text says, recorded since #227
        if both: return f'The AI read {", ".join(dict.fromkeys(both))}.' + (FIRST if any(d.get('pages') for d in ds) else '')
        return (f'The AI read: {", ".join(chr(34) + x + chr(34) for x in w)}.' if (w := one(i.get('reads') for i in its)) else '')
    if where == 'rolemap': return (f'Style{"" if len(w) == 1 else "s"} in the PDF: {", ".join(chr(34) + x + chr(34) for x in w)}.' if (w := one(k for i in its for k in i)) else '')
    if where == 'move_section': return ' '.join(f'The AI said: {x.rstrip(".")}.' for x in one(i.get('why') for i in its))
    return ''

ONE = {'captions': 'caption', 'pages': 'page', 'places': 'place', 'words': 'word', 'checks': 'check', 'figures': 'figure', 'bookmarks': 'bookmark', 'characters': 'character', 'areas': 'area', 'forms': 'form', 'alt texts': 'alt text'}
def tidy(t):
    """A row's own words for the page: no zero counts, singular forms, no unexplained technical words."""
    t = re.sub(r'0 characters on 0 pages marked as decoration · (\d[\d,]*) left as they are', r'\1 characters left as they are', t)
    a, b = (t.split(': ', 1) + [''])[:2] if ': ' in t else (t, '')
    if ' · ' in b:
        parts = [x for x in b.split(' · ') if not re.match(r'^0 (?!of )', x)]
        if parts: b = ' · '.join(parts)
    elif re.match(r'^0 \w+$', b): b = ''
    t = f'{a}: {b}' if b else a
    t = re.sub(r'\b1 (' + '|'.join(ONE) + r')\b', lambda m: '1 ' + ONE[m.group(1)], t)
    t = re.sub(r'\b1 word given their\b', '1 word given its', t)
    t = re.sub(r'^1 OCR word forms with a reading were not found', '1 OCR word form with a reading was not found', t)
    t = t.replace(' (page: not on this tag)', ' (the page is not known)').replace('they carry an attribute', 'they carry settings of their own')
    t = re.sub(r'\b(\d+) H1\b', r'\1 headings at level 1', t).replace('several H1s usually mean', 'several usually mean')
    t = re.sub(r'^(\d+ figures?) below (\d+) ppi', r'\1 below \2 pixels per inch (ppi)', t)
    t = re.sub(r'cjk ocr: needs a person', 'some pages hold Chinese, Japanese or Korean text', t, flags=re.I); t = re.sub(r'ocr text looks like junk', 'some of the text looks unreadable', t, flags=re.I)
    return t
