"""lib/topics.py: the ten topics for "Deferred" findings on the report page (#223), plus "Other".

Every automated check, veraPDF rule and executor deferral gets a fixed topic keyed on its identifier (the check row's
exact name, the veraPDF rule id, or the executor deferral's `what`), never by keyword guessing. AI deferrals carry a
`topic` written by decide.py's model (workorder_v14+); older replies and unknown values land in "Other".

    TOPICS                 the ten topics, in display order
    OTHER                  "Other", shown on the page only when it has findings
    DISPLAY                canonical topic name -> display label shown on the report page
    display(topic)         display label for a topic (canonical name unless mapped in DISPLAY)
    SLUGS                  topic name -> short HTML data-topic slug
    normalize(raw)         canonical topic name from TOPICS (case/space insensitive), or None
    ai_topic(raw)          normalize(raw) or OTHER
    expects_topic(prompt)  True for workorder_v14.md or later
    for_check(name)        topic for an Automated Checks row name
    for_vera(rule_id)      topic for a veraPDF rule id
    for_exec(what)         topic for an executor deferral's `what`
    topic_of(issue)        fallback from a glance issue dict (its stored `topic`, else by text/kind)
    fold_issues(issues)    fold repeating executor templates (P3) into grouped rows, keeping finding counts (P6)
"""

import re

TOPICS = (
    'OCR and Text',
    'Languages',
    'Headings and Contents',
    'Tables and Lists',
    'Reading Order',
    'Figures and Alt Text',
    'Links',
    'Page Furniture',
    'Tags and Structure',
    'Checks',
)
OTHER = 'Other'

DISPLAY = {
    'Page Furniture': 'Running Heads and Page Numbers',
}


def display(topic):
    """Label shown on the report page; stored topic strings, prompts and TOPICS keep the canonical name."""
    return DISPLAY.get(topic, topic)


SLUGS = {
    'OCR and Text': 'ocr',
    'Languages': 'languages',
    'Headings and Contents': 'headings',
    'Tables and Lists': 'tables',
    'Reading Order': 'order',
    'Figures and Alt Text': 'figures',
    'Links': 'links',
    'Page Furniture': 'furniture',
    'Tags and Structure': 'structure',
    'Checks': 'checks',
    'Other': 'other',
}

_BY_FOLD = {t.casefold(): t for t in TOPICS}


def normalize(raw):
    """Canonical topic name in TOPICS (ignoring case and extra whitespace), or None."""
    if not isinstance(raw, str):
        return None
    return _BY_FOLD.get(' '.join(raw.split()).casefold())


def ai_topic(raw):
    """Topic for an AI deferral: canonical name in TOPICS, else OTHER."""
    return normalize(raw) or OTHER


def expects_topic(prompt_file):
    """True when `prompt_file` is workorder_v14.md or later (the prompt asks for a topic on each deferral)."""
    return prompt_version(prompt_file) >= 14


def prompt_version(prompt_file: str | None) -> int:
    """The number of a work-order prompt file (workorder_v20.md: 20), 0 when the name doesn't say one."""
    m = re.search(r'workorder_v(\d+)', str(prompt_file or ''))
    return int(m.group(1)) if m else 0


def names_every_heading(prompt_file: str | None) -> bool:
    """workorder_v20.md or later: the answer names each heading that it leaves as it is, and no image of a blank picture is sent."""
    return prompt_version(prompt_file) >= 20


# ------------------------------------------------------------------ Automated Checks rows (report.py)
CHECK_ROWS = {
    # OCR and Text
    'Published text unchanged': 'OCR and Text',
    'Invisible OCR text: every glyph defined': 'OCR and Text',
    'OCR words: every printed spelling attached': 'OCR and Text',
    'OCR words: none joined or split by a rewrite': 'OCR and Text',
    'OCR words: each corrected where the scan was read': 'OCR and Text',
    'Page readings: a person who reads Hawaiian checked each page read by the AI': 'OCR and Text',
    'CJK page readings: a person who reads the language checked each page read by the AI': 'OCR and Text',
    'OCR text corrected by a person': 'OCR and Text',
    'Fonts: every glyph defined (no .notdef)': 'OCR and Text',
    'Fonts: every embedded font program could be read': 'OCR and Text',
    'Fonts: embedded and mapped to Unicode': 'OCR and Text',
    'Text layer agrees with OCR of the page (checklist 1.2)': 'OCR and Text',
    'Existing OCR layer agrees with a fresh OCR reading (checklist 1.2, 3.1)': 'OCR and Text',
    'CJK text not in the layer (checklist 3.7)': 'OCR and Text',
    'Words separated in the text layer (checklist 3.4)': 'OCR and Text',
    'OCR text added where pages had none (checklist 3.1)': 'OCR and Text',
    'OCR text reviewed by a person': 'OCR and Text',
    'Characters with no Unicode value (checklist 3.6)': 'OCR and Text',
    'Private-use characters (checklist 3.6)': 'OCR and Text',
    'OCR text: every page read in the direction it is printed': 'OCR and Text',  # #227: lib/intakerows.py
    'OCR text: no page in single letters and digits': 'OCR and Text',
    'OCR text read again: note numbers kept': 'OCR and Text',
    'OCR text read again: missing characters found': 'OCR and Text',
    'OCR text: Hawaiian marks checked beside the English': 'OCR and Text',
    'OCR text: the checks covered every page': 'OCR and Text',
    'OCR text: the language chosen fits the characters on the page': 'OCR and Text',
    'OCR text: marks on the sample pages are in the text': 'OCR and Text',
    'Soft hyphens on scanned pages: each one at its line end': 'OCR and Text',  # lib/hyphenlines.py
    # Languages
    'Language tags hold their words': 'Languages',
    'OCR words sent for a reading were read': 'OCR and Text',
    "Language codes agree with the AI's explanations": 'Languages',
    "Language chosen at intake's CJK stop (checklist 3.7)": 'Languages',
    # Headings and Contents
    'Headings: no skipped levels': 'Headings and Contents',
    'Headings: exactly one H1 (the title)': 'Headings and Contents',
    'Headings: none empty, very long or repeated in a row (2.4.6)': 'Headings and Contents',
    'Bookmarks present (documents over 9 pages)': 'Headings and Contents',
    # Tables and Lists
    'No empty tables': 'Tables and Lists',
    'Printed tables have table tags': 'Tables and Lists',  # #227: lib/auditrows.py
    'Tables: column names settled': 'Tables and Lists',
    'Tables that look alike have the same headers': 'Tables and Lists',
    'Long lists shown to the AI in full': 'Tags and Structure',
    'Additional requests: what did not fit into the first one': 'Tags and Structure',
    'Headings: none that looks like a running head': 'Headings and Contents',
    'Notes: no empty Note tags': 'Tags and Structure',
    'Figures: one picture in each page scan': 'Figures and Alt Text',
    'Figures: no page of plain text kept as a picture': 'Figures and Alt Text',
    'Symbols inside words have text': 'OCR and Text',
    'Every Note has a unique ID': 'Tables and Lists',
    'Tables: every table has header cells (1.3.1)': 'Tables and Lists',
    # Reading Order
    'One printed page per PDF page (checklist 4.1, 6.1–6.4)': 'Reading Order',
    'Tab order follows the tag structure on pages with links or other annotations': 'Reading Order',
    'Reading order: no page jumps back up a column (1.3.2)': 'Reading Order',
    'Reading order: no page in columns is read across them (1.3.2)': 'Reading Order',
    'Reading order: no section moved away from its printed place by this run (1.3.2)': 'Reading Order',
    'Text moved by a person is read where it was put': 'Reading Order',
    # Figures and Alt Text
    'Figure requests: every figure seen by the AI': 'Figures and Alt Text',
    'Page-level figure wrap': 'Figures and Alt Text',
    'No paragraph holding only figures': 'Figures and Alt Text',
    'Every caption grouped with its figure': 'Figures and Alt Text',
    'Figures: none with empty or placeholder alt': 'Figures and Alt Text',
    'Figures: no AI alt text on a page scan quotes the printed page': 'Figures and Alt Text',  # 102c
    'Alt text: none like a file name or repeated on many figures (1.1.1)': 'Figures and Alt Text',
    # Links
    'No link whose only text is a URL': 'Links',
    'Every link tied to its text and described': 'Links',
    'No link nested inside another': 'Links',
    'Link text: none like "click here" (2.4.4)': 'Links',
    # Page Furniture
    'Text outside the visible page area marked as decoration': 'Page Furniture',
    'Running heads: no other printed line hidden like one': 'Page Furniture',  # #227: lib/auditrows.py
    'Hidden lines read aloud again are read at their place': 'Page Furniture',  # lib/restorecheck.py
    # Tags and Structure
    'All content tagged or marked as decoration': 'Tags and Structure',
    'Untagged paths: none left': 'Tags and Structure',
    'Empty tags removed when proven empty': 'Tags and Structure',
    'Tag-tree index points only into the tree': 'Tags and Structure',
    'No empty tags': 'Tags and Structure',
    'Tag tree consistent': 'Tags and Structure',
    'All marked text reachable from the tag tree': 'Tags and Structure',
    'One Document root': 'Tags and Structure',
    # Checks (explicit)
    'Every page looks the same as the original': 'Checks',
    'Auto-tagging kept every page as it was': 'Checks',
    'Only alt texts differ from the PDF that was edited': 'Checks',  # lib/altonly.py
    'Work order reviewed by a person before it was applied': 'Checks',
    'Model reply held one work order': 'Checks',
    'The pipeline applied every decision': 'Checks',
    'Executor applied every decision': 'Checks',  # records before #227's wording
    'Nothing deferred by the pipeline': 'Checks',
    'Nothing left for a person by the pipeline': 'Checks',  # the same row in records before 2026-12-24
    'Nothing deferred by the executor': 'Checks',  # and before #224's wording
    'Title and language set': 'Checks',
    'Title is not a file name or placeholder (2.4.2)': 'Checks',
    'veraPDF WCAG 2.2 (machine): no WCAG failures': 'Checks',
    'veraPDF: no rule newly failing or failing more often': 'Checks',
    'Text contrast: none below the WCAG limit (1.4.3)': 'Checks',
}

CHECK_PREFIXES = (
    ('Figures: none below ', 'Figures and Alt Text'),
    ('veraPDF WCAG', 'Checks'),
    ('veraPDF PDF/UA', 'Checks'),
)


def for_check(name, strict=False):
    """Topic for a check row name from report.py's Automated Checks table."""
    s = str(name or '')
    if s in CHECK_ROWS:
        return CHECK_ROWS[s]
    for pre, topic in CHECK_PREFIXES:
        if s.startswith(pre):
            return topic
    return None if strict else 'Checks'


# ------------------------------------------------------------------ veraPDF WCAG rules (verapdf/rules.json)
VERA_RULES = {
    # Tags and Structure: tagging, artifacts, RoleMap, StructTreeRoot, Form XObjects, annotations, formulas
    '6.2-1': 'Tags and Structure',
    '7.1-1': 'Tags and Structure',
    '7.1-2': 'Tags and Structure',
    '7.1-3': 'Tags and Structure',
    '7.1-5': 'Tags and Structure',
    '7.1-6': 'Tags and Structure',
    '7.1-7': 'Tags and Structure',
    '7.1-11': 'Tags and Structure',
    '7.1-12': 'Tags and Structure',
    '7.7-1': 'Tags and Structure',
    '7.18.1-1': 'Tags and Structure',
    '7.18.1-2': 'Tags and Structure',
    '7.18.1-3': 'Tags and Structure',
    '7.18.4-1': 'Tags and Structure',
    '7.18.4-2': 'Tags and Structure',
    '7.20-2': 'Tags and Structure',
    '4.1.2-16': 'Tags and Structure',
    '4.1.2-17': 'Tags and Structure',
    # Languages: natural language on content, outlines, Alt/ActualText/E, annotations, form fields, valid BCP 47
    '7.2-2': 'Languages',
    '7.2-21': 'Languages',
    '7.2-22': 'Languages',
    '7.2-23': 'Languages',
    '7.2-24': 'Languages',
    '7.2-25': 'Languages',
    '7.2-29': 'Languages',
    '7.2-30': 'Languages',
    '7.2-31': 'Languages',
    '7.2-32': 'Languages',
    '7.2-34': 'Languages',
    # Tables and Lists: Table/TR/THead/TBody/TFoot/TH/TD and L/LI/LBody/Lbl
    '7.2-3': 'Tables and Lists',
    '7.2-4': 'Tables and Lists',
    '7.2-5': 'Tables and Lists',
    '7.2-6': 'Tables and Lists',
    '7.2-7': 'Tables and Lists',
    '7.2-8': 'Tables and Lists',
    '7.2-9': 'Tables and Lists',
    '7.2-10': 'Tables and Lists',
    '7.2-11': 'Tables and Lists',
    '7.2-12': 'Tables and Lists',
    '7.2-13': 'Tables and Lists',
    '7.2-14': 'Tables and Lists',
    '7.2-15': 'Tables and Lists',
    '7.2-16': 'Tables and Lists',
    '7.2-17': 'Tables and Lists',
    '7.2-18': 'Tables and Lists',
    '7.2-19': 'Tables and Lists',
    '7.2-20': 'Tables and Lists',
    '7.2-36': 'Tables and Lists',
    '7.2-37': 'Tables and Lists',
    '7.2-38': 'Tables and Lists',
    '7.2-39': 'Tables and Lists',
    '7.2-40': 'Tables and Lists',
    '7.2-41': 'Tables and Lists',
    '7.2-42': 'Tables and Lists',
    '7.2-43': 'Tables and Lists',
    '7.5-1': 'Tables and Lists',
    '7.5-2': 'Tables and Lists',
    # Headings and Contents: TOC/TOCI and H/H1..H6
    '7.2-26': 'Headings and Contents',
    '7.2-27': 'Headings and Contents',
    '7.2-28': 'Headings and Contents',
    '7.4.4-1': 'Headings and Contents',
    '7.4.4-2': 'Headings and Contents',
    '7.4.4-3': 'Headings and Contents',
    '4.1.2-18': 'Headings and Contents',
    '4.1.2-19': 'Headings and Contents',
    '4.1.2-29': 'Headings and Contents',
    # Figures and Alt Text: Figure alt, media clip alt, figure BBox
    '7.3-1': 'Figures and Alt Text',
    '7.18.6.2-2': 'Figures and Alt Text',
    '1.4.10-1': 'Figures and Alt Text',
    # Reading Order: page Tabs /S
    '7.18.3-1': 'Reading Order',
    # Links: Link tagging and description
    '7.18.5-1': 'Links',
    '2.4.9-1': 'Links',
    # OCR and Text: ToUnicode, .notdef, repeated chars, tiny text
    '7.21.7-1': 'OCR and Text',
    '7.21.7-2': 'OCR and Text',
    '7.21.8-1': 'OCR and Text',
    '1.3.1-1': 'OCR and Text',
    '1.3.1-2': 'OCR and Text',
    '1.4.4-1': 'OCR and Text',
    # Checks: DisplayDocTitle, encryption P key, contrast
    '7.1-10': 'Checks',
    '7.16-1': 'Checks',
    '1.4.3-1': 'Checks',
}


def for_vera(rule_id, strict=False):
    """Topic for a veraPDF rule id (e.g. '7.3-1')."""
    s = str(rule_id or '')
    if s in VERA_RULES:
        return VERA_RULES[s]
    return None if strict else 'Checks'


# ------------------------------------------------------------------ Executor deferrals (apply.py)
# Each entry matches `what` (or its grouped form `what (N)` from lib/glance.py).
EXEC_EXACT = {
    'caption': 'Figures and Alt Text',
    'Han-only runs (ja vs zh)': 'Languages',
    'CJK mixed with Latin in one run': 'Languages',
    'Chinese, Japanese or Korean text mixed with Latin letters in one passage': 'Languages',
    'link on text that is missing from the tag tree': 'Links',
    'link on a page with no tagged text': 'Links',
    'the source file already claims PDF/UA conformance': 'Checks',
    'invisible OCR-layer font with no defined glyphs: blank-glyph replacement undone': 'OCR and Text',
    'font maps not checked (3.6)': 'OCR and Text',
    'elements still outside the Document': 'Tags and Structure',
}

EXEC_PATTERNS = (
    # 70c A-report: a band rule's own result, anchored on its 1-based rule number (never an AI deferral's wording)
    (re.compile(r'^running (?:head|foot) ".*" \(rule \d+\) (?:left visible|hid nothing) on '), 'Page Furniture'),
    # #227 (169d Gap 6): the lines a band rule names on pages outside its range, one item per book
    (
        re.compile(
            r'^(?:Running heads still read aloud|Lines (?:to check|that may be running heads)) on pages (?:their|a) hiding rule leaves out: '
        ),
        'Page Furniture',
    ),
    # 70c B-report: the grouped page-number item
    (re.compile(r'^Possible (?:page numbers still read as text|running heads on one page only): '), 'Page Furniture'),
    (re.compile(r'^Headings without a decision by the AI: '), 'Headings and Contents'),  # lib/headcover.py
    # #227 (287): hidden lines that look like neither a running head nor a page number (lib/oddlines.py), and a line a person kept that is gone
    (
        re.compile(
            r"^(?:Lines hidden by the AI's rules that may be part of the text|Hidden lines that may be part of the text|Chapter and part labels (?:that screen readers read|kept readable)): |^.{1,40}: line (?:chosen to be read by screen readers|to keep readable) not found$"
        ),
        'Page Furniture',
    ),  # the second of each: results saved before 2026-12-25
    # 124b: the pipeline's own structure checks (lib/structrows.py), and a band rule's lines outside its band
    (re.compile(r"^Pages with text a screen reader can't reach: "), 'Tags and Structure'),
    (
        re.compile(
            r'^(?:Running heads still read aloud near the top or bottom of the page|Possible running heads still read aloud|Text that may be a running head, still read aloud): '
        ),
        'Page Furniture',
    ),
    (re.compile(r'^Running heads still read aloud although a hiding rule names them: '), 'Page Furniture'),  # 140r L1
    (
        re.compile(r'^Structure to check: contents (?:page|entries)[^;]*(?:; contents entries[^;]*)?$'),
        'Headings and Contents',
    ),  # #227: only contents pages; with other findings beside them, the next line
    (re.compile(r'^Structure to check: '), 'Tags and Structure'),
    (re.compile(r'^Numbered equations on at least '), 'OCR and Text'),  # #227 (181c)
    (re.compile(r'^Pages that use a math font: '), 'OCR and Text'),  # #227
    (re.compile(r'^Paragraphs that open with a large first letter: '), 'OCR and Text'),  # #227
    (re.compile(r'^(?:Endnotes built from their printed lines: |Notes marked \* on )'), 'Tags and Structure'),  # #227
    (
        re.compile(r'^[Rr]unning (?:head|foot) ".*"(?: \(rule \d+\))? still read near the (?:top|bottom) of the page'),
        'Page Furniture',
    ),
    (re.compile(r'^text rule ".+" matched no text on '), 'Page Furniture'),
    (re.compile(r'^text rule ".+" hid nothing on '), 'Page Furniture'),
    (re.compile(r'^[Rr]unning (?:head|foot) ".+" was not hidden on '), 'Page Furniture'),
    (re.compile(r'^running head ".+" could not be hidden on '), 'Page Furniture'),
    (
        re.compile(r'^(?:[Rr]unning (?:head|foot) )?".+" (?:not found|left visible) on '),
        'Page Furniture',
    ),  # #227: the page's words (glance._plain_exec)
    (re.compile(r'^[Rr]unning heads (?:not found|left visible) on '), 'Page Furniture'),
    (re.compile(r'^".+" was not hidden on '), 'Page Furniture'),
    (re.compile(r'^".+" could not be hidden on '), 'Page Furniture'),
    (re.compile(r'^[Rr]unning heads were not hidden on '), 'Page Furniture'),
    (re.compile(r'^running heads could not be hidden on '), 'Page Furniture'),
    (re.compile(r'^\d+ orphan runs? in the .+ band (?:was|were) not matched by rule "'), 'Page Furniture'),
    (re.compile(r'^\d+ captions not grouped: several figures on the page'), 'Figures and Alt Text'),
    (re.compile(r'^\d+ runs? of text only in Han characters '), 'Languages'),
    (re.compile(r'^/Lang ".*" on .+ names .+, but '), 'Languages'),
    (re.compile(r'^Language tag ".*".* names .+, but '), 'Languages'),
    (re.compile(r'^\d+ more language (?:names|tags) whose words look like another language'), 'Languages'),
    (re.compile(r'^/Lang ".*" on .+ is not a language tag'), 'Languages'),
    (re.compile(r'^Language tag ".*".* is not a (?:valid )?language (?:tag|code)'), 'Languages'),
    (re.compile(r'^\d+ more (?:/Lang values|language tags) that are not (?:valid )?language tags'), 'Languages'),
    (re.compile(r'^\d+ more invalid language tags'), 'Languages'),
    (re.compile(r'^\d+ (?:table )?header cell\(s\)(?: \(TH\))? whose direction is unclear'), 'Tables and Lists'),
    (re.compile(r'^\d+ tags? directly inside a table, but not a row or a caption'), 'Tables and Lists'),  # #227
    (re.compile(r'^the role map looped \('), 'Tags and Structure'),
    (re.compile(r'^\d+ OCR word forms with a reading were not found in the page text'), 'OCR and Text'),
    (re.compile(r'^OCR word forms not corrected in every place'), 'OCR and Text'),
    (re.compile(r'^OCR words with a reading of their own that were not corrected'), 'OCR and Text'),
    (re.compile(r'^OCR words left with their OCR spelling in single places'), 'OCR and Text'),
    (re.compile(r'^OCR words that the AI read in two ways'), 'OCR and Text'),
    (re.compile(r'^\d+ corrections? of the OCR text by a person not attached'), 'OCR and Text'),
    (re.compile(r'^\d+ (?:Hawaiian )?pages read by the AI'), 'OCR and Text'),
    (re.compile(r'^\d+ CJK pages read by the AI'), 'OCR and Text'),
    (re.compile(r'^CJK OCR: needs a person \(\d+ pages\)'), 'OCR and Text'),
    (re.compile(r'^Characters of AI readings not placed \(\d+ pages?\)'), 'OCR and Text'),
    (re.compile(r'^Changed AI readings waiting for approval \(\d+ pages?\)'), 'OCR and Text'),
    (re.compile(r'^Approved AI readings that could not be attached \(\d+ pages?\)'), 'OCR and Text'),
)


def for_exec(what, strict=False):
    """Topic for an executor deferral's `what` (before or after glance's ' (N)' grouping)."""
    s = str(what or '')
    base = re.sub(r' \(\d+\)$', '', s)
    if s in EXEC_EXACT:
        return EXEC_EXACT[s]
    if base in EXEC_EXACT:
        return EXEC_EXACT[base]
    for pat, topic in EXEC_PATTERNS:
        if pat.match(s) or pat.match(base):
            return topic
    return None if strict else 'Checks'


# ------------------------------------------------------------------ Glance's own sentences (lib/glance.py)
GLANCE_SENTENCES = (
    (
        re.compile(
            r'^OCR text (?:not (?:yet )?reviewed|not approved|approved, but a chosen AI reading|waiting for a language reader)'
        ),
        'OCR and Text',
    ),
    (re.compile(r'^Text named by two tags \('), 'Tags and Structure'),
    (re.compile(r'^Sections read away from their printed place by (?:the pipeline|this run) \('), 'Reading Order'),
    (re.compile(r'^Reading order jumps back up a column \('), 'Reading Order'),
    (re.compile(r'^Text read across the columns(?: \(|:)'), 'Reading Order'),
    (re.compile(r'^(?:\d+|Some) figures without alt text, or with placeholder alt'), 'Figures and Alt Text'),
    (re.compile(r'^veraPDF: '), 'Checks'),
)


def topic_of(issue, strict=False):
    """Topic for a glance issue dict (used as fallback when a caller holds a pre-0.6 issue without `topic`)."""
    if isinstance(issue, dict) and issue.get('topic'):
        t = issue['topic']
        return t if t in SLUGS else OTHER
    kind = (issue or {}).get('kind')
    text = str((issue or {}).get('text') or '')
    if kind == 'ai':
        return OTHER
    if kind == 'executor':
        return for_exec(text, strict=strict)
    m = re.search(r'\(veraPDF ([\d.]+-\d+),', text)
    if m:
        return for_vera(m.group(1), strict=strict)
    for pat, topic in GLANCE_SENTENCES:
        if pat.match(text):
            return topic
    if ': ' in text:
        head = text.split(': ', 1)[0]
        got = for_check(head, strict=True)
        if got:
            return got
    got = for_check(text, strict=True)
    if got:
        return got
    return None if strict else 'Checks'


# ------------------------------------------------------------------ Folding repeating executor templates (P3, P6, round 20 item 5)
_RH_PREFIX = re.compile(r'^(?:running\s+heads?)\s*[:,\-–—]?\s*', re.IGNORECASE)
_RH_WORD = re.compile(r'\brunning\s+heads?\b', re.IGNORECASE)


def _strip_outer_parens(s):
    """Strip a single pair of matching outer parentheses when the entire string is wrapped in them."""
    if len(s) >= 2 and s[0] == '(' and s[-1] == ')':
        depth = 0
        for i, ch in enumerate(s):
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            if depth == 0 and i < len(s) - 1:
                return s
        if depth == 0:
            return s[1:-1].strip()
    return s


# the AI's own mark in a label: "hidden filler text (untagged-owner)", beside a rule "hidden filler text (tagged)" for the same text
_OWNER = re.compile(r'\s*\((un)?tagged(?:[-_ ]owner)?\)', re.IGNORECASE)
# labels of a hiding rule for something else than running heads, running feet and page numbers
_OTHER_TEXT = re.compile(
    r'\b(?:table|column)[- ](?:header|heading|name|title)s?\b|\bheader rows?\b|\b(?:filler|hidden) text\b|\bwatermarks?\b',
    re.IGNORECASE,
)
_RULE_ROW = re.compile(r'^running (?:head|foot) "(.+?)"(?= )', re.IGNORECASE | re.DOTALL)
_HIDDEN_ROW = re.compile(r'^artifact: "(.+)"(?: \([^()"]*\))?$', re.DOTALL)


def staff_label(label: object) -> str:
    """The AI's label of a rule as staff read it: its mark for text with or without a tag in plain words, which tell apart two rules for the same text.
    '' for a label that is such a mark alone."""
    text = str(label or '')
    if not _OWNER.sub('', text).strip():
        return ''
    return _OWNER.sub(lambda mark: f' (where it has {"no" if mark[1] else "a"} tag)', text).strip()


def names_other_text(label: object) -> bool:
    """The label says that the rule is for something else than a running head or a page number, such as a table's header row."""
    return bool(_OTHER_TEXT.search(str(label or '')))


def rule_row(what: object) -> str:
    """What apply.py's log says of a hiding rule, as staff read it: `running head "repeated table header" left visible on PDF 2` names a running
    head that is none. Any other text stays as it is."""
    text = str(what or '')
    if missed := _ORPHAN_UNMATCHED.match(text):
        return f'{text[: missed.start(3)]}{staff_label(missed[3])}{text[missed.end(3) :]}'
    named = _RULE_ROW.match(text)
    if not named:
        return text
    label = staff_label(named[1])
    kind = '' if names_other_text(label) else text[: named.start(1) - 1]
    return f'{kind}"{label}"{text[named.end() :]}'


def changed_row(step: object) -> str:
    """One kind of change in apply.py's log, as staff read it: the label of a hiding rule in `artifact: "…"` as staff_label() has it."""
    text = str(step or '')
    named = _HIDDEN_ROW.match(text)
    return f'{text[: named.start(1)]}{staff_label(named[1]) or named[1]}{text[named.end(1) :]}' if named else text


def clean_rh_label(label):
    """Strip a leading 'running head' (and ':', ',' or '-') and a single pair of outer parentheses (#223 L2, survey 23 item 3)."""
    s = _RH_PREFIX.sub('', staff_label(label)).strip()
    return _strip_outer_parens(s)


def has_rh_words(label):
    """True when `label` already contains 'running head(s)' so we do not prepend 'running head ' again."""
    return bool(_RH_WORD.search(str(label or '')))


def rh_deferred_what(label, verb, where, foot=False):
    """Plain-language executor deferral wording for a running-head rule that hid nothing (verb: 'was not hidden' or 'could not be hidden' in the
    log, 'not found' or 'left visible' on the page)."""
    clean = clean_rh_label(label)
    if not clean:
        plural = 'were not hidden' if verb == 'was not hidden' else verb
        return f'running heads {plural} on {where}'
    if has_rh_words(clean) or names_other_text(clean):
        return f'"{clean}" {verb} on {where}'
    return f'running {"foot" if foot else "head"} "{clean}" {verb} on {where}'


_MORE_LANG_MISFIT = re.compile(
    r'^(\d+) more language (?:names|tags) whose words look like another language(?: \(\d+\))?$'
)
_MORE_LANG_BAD = re.compile(
    r'^(\d+) more (?:/Lang values|language tags) that are not (?:valid )?language tags(?: \(\d+\))?$'
)
_TEXT_RULE_NONE = re.compile(
    r'^(?:(?:text rule|[Rr]unning (?:head|foot)) )?"(.+)" (?:matched no text|was not hidden|not found) on (.+)$'
)
_TEXT_RULE_NONE_EMPTY = re.compile(r'^[Rr]unning heads (?:were not hidden|not found) on (.+)$')
_TEXT_RULE_HID = re.compile(
    r'^(?:(?:text rule|[Rr]unning (?:head|foot)) )?"(.+)" (?:hid nothing|could not be hidden|left visible) on (.+)$'
)
_TEXT_RULE_HID_EMPTY = re.compile(r'^[Rr]unning heads (?:could not be hidden|left visible) on (.+)$')
_ORPHAN_UNMATCHED = re.compile(r'^(\d+) orphan runs? in the (.+) band (?:was|were) not matched by rule "(.+)"(.*)$')
_PDF_REF = re.compile(r'\bPDF (\d+)(?:[–-](\d+))?')
_QUOTED = re.compile(r'"(.+?)"')

FOLD_TEMPLATES = (
    (
        'text_rule_none',
        re.compile(
            r'^(?:(?:(?:text rule|[Rr]unning (?:head|foot)) )?".+" (?:matched no text|was not hidden|not found)|[Rr]unning heads (?:were not hidden|not found)) on '
        ),
    ),
    (
        'text_rule_hid',
        re.compile(
            r'^(?:(?:(?:text rule|[Rr]unning (?:head|foot)) )?".+" (?:hid nothing|could not be hidden|left visible)|[Rr]unning heads (?:could not be hidden|left visible)) on '
        ),
    ),
    ('orphan_unmatched', re.compile(r'^\d+ orphan runs? in the .+ band (?:was|were) not matched by rule "')),
    ('th_unclear', re.compile(r'^\d+ (?:table )?header cell\(s\)(?: \(TH\))? whose direction is unclear')),
    ('table_kids', re.compile(r'^\d+ tags? directly inside a table, but not a row or a caption')),
    ('lang_misfit', re.compile(r'^(?:/Lang|Language tag) ".*"(?: on .+)? names .+, but ')),
    ('lang_misfit', _MORE_LANG_MISFIT),
    ('lang_bad', re.compile(r'^(?:/Lang|Language tag) ".*"(?: on .+)? is not a (?:valid )?language tag')),
    ('lang_bad', _MORE_LANG_BAD),
)


def fold_key(issue):
    """Template id for a repeating executor finding, else None. AI deferrals and check rows never fold."""
    if not isinstance(issue, dict) or issue.get('kind') != 'executor' or issue.get('sources'):
        return None  # a finding from two sources keeps a row of its own
    text = str(issue.get('text') or '')
    for tid, pat in FOLD_TEMPLATES:
        if pat.match(text):
            return tid
    return None


def _pages_in_text(text):
    out = []
    for m in _PDF_REF.finditer(str(text or '')):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if 0 < a <= b and b - a <= 2000:
            out.extend(range(a, b + 1))
        elif a > 0:
            out.append(a)
    return out


def short_item(tid, text):
    """Plain-language item label inside a grouped executor row (no technical "text rule ... matched no text" or "/Lang")."""
    s = str(text or '')
    if tid == 'text_rule_none':
        m = _TEXT_RULE_NONE.match(s)
        if m:
            lbl = clean_rh_label(m.group(1))
            return f'"{lbl}" on {m.group(2)}' if lbl else f'running heads on {m.group(2)}'
        m = _TEXT_RULE_NONE_EMPTY.match(s)
        if m:
            return f'running heads on {m.group(1)}'
    elif tid == 'text_rule_hid':
        m = _TEXT_RULE_HID.match(s)
        if m:
            lbl = clean_rh_label(m.group(1))
            return f'"{lbl}" on {m.group(2)}' if lbl else f'running heads on {m.group(2)}'
        m = _TEXT_RULE_HID_EMPTY.match(s)
        if m:
            return f'running heads on {m.group(1)}'
    elif tid == 'orphan_unmatched':
        m = _ORPHAN_UNMATCHED.match(s)
        if m:
            return f'"{staff_label(m.group(3))}" ({m.group(1)} unmarked run{"" if m.group(1) == "1" else "s"} in the {m.group(2)} margin)'
    elif tid in ('lang_misfit', 'lang_bad'):
        s = re.sub(r'^/Lang ("[^"]*") on \S+ on ', r'Language tag \1 on ', s)
        s = re.sub(r'^/Lang ("[^"]*") on ', r'Language tag \1 on ', s)
        s = s.replace('is not a language tag', 'is not a valid language tag')
        s = s.replace('more /Lang values that are not language tags', 'more invalid language tags')
    return s


def _places(item: dict) -> int:
    """How many places one finding stands for (its `count`)."""
    count = item.get('count')
    return count if isinstance(count, int) and not isinstance(count, bool) and count > 0 else 1


def _tags_sentence(what: str, items: list[dict], rest: re.Pattern) -> str:
    """ "28 language tags … (20 in the 13 lines below, 8 more)". rest: matches the item that only counts those which the log doesn't list."""
    counted = [rest.match(str(item.get('text') or '')) for item in items]
    more = sum(int(found.group(1)) for found in counted if found)
    listed = [_places(item) for item, found in zip(items, counted, strict=True) if not found]
    named, lines = sum(listed), len(listed)
    if named == lines:
        parts = [f'{named} listed'] if more else []
    else:
        parts = [
            f'{named} in the {f"{lines} lines" if lines > 1 else "line"} below'
            if more
            else f'in the {lines} lines below'
        ]
    if more:
        parts.append(f'{more} more')
    return f'{named + more} {what}' + (f' ({", ".join(parts)})' if parts else '')


def fold_sentence(tid, items, pages):
    """The plain-language heading for a grouped row of repeating executor findings."""
    n = sum(map(_places, items))
    if tid in ('text_rule_none', 'text_rule_hid'):
        labels = [m.group(1) for it in items if (m := _QUOTED.search(str(it.get('text') or '')))]
        kind = 'texts that hiding rules name' if any(map(names_other_text, labels)) else 'running heads or feet'
        return f'{n} {kind} {"not found" if tid == "text_rule_none" else "left visible"}'
    if tid == 'orphan_unmatched':
        return f'{n} running-head rules missed unmarked text'
    if tid == 'th_unclear':
        np = len(pages) if pages else n
        return f'{np} page{"" if np == 1 else "s"} with table header cells whose direction is unclear'
    if tid == 'table_kids':
        np = len(pages) if pages else n
        return f'{np} page{"" if np == 1 else "s"} with tags directly inside a table that are not a row or a caption'
    if tid == 'lang_misfit':
        return _tags_sentence('language tags whose words look like another language', items, _MORE_LANG_MISFIT)
    if tid == 'lang_bad':
        return _tags_sentence('invalid language tags', items, _MORE_LANG_BAD)
    return f'{n} findings'


def fold_issues(issues):
    """Group repeating executor templates (2 or more findings of the same template in one run) into one entry at the
    position of the first finding, keeping each finding's count (P6: sum of `count` == len(issues)) and originals list."""
    groups = {}
    for x in issues:
        k = fold_key(x)
        if k:
            groups.setdefault((k, x['kind']), []).append(x)
    out, done = [], set()
    for x in issues:
        k = fold_key(x)
        gk = (k, x['kind']) if k else None
        if gk and len(groups[gk]) >= 2:
            if gk in done:
                continue
            done.add(gk)
            items = groups[gk]
            pages = sorted(
                {p for it in items for p in (it.get('pages') or _pages_in_text(it.get('text'))) if isinstance(p, int)}
            )
            out.append(
                {
                    'kind': x['kind'],
                    'topic': x.get('topic') or topic_of(x),
                    'text': fold_sentence(k, items, pages),
                    'pages': pages,
                    'count': sum(it.get('n', 1) for it in items),
                    'originals': [short_item(k, it['text']) for it in items],
                    'notes': [it.get('note') or '' for it in items],
                    'where': x.get('where'),
                    'first': items[0],
                    'folded': True,
                }
            )
        else:
            out.append(
                {
                    'kind': x['kind'],
                    'topic': x.get('topic') or topic_of(x),
                    'text': x['text'],
                    'pages': list(x.get('pages') or _pages_in_text(x.get('text'))),
                    'count': x.get('n', 1),
                    'originals': None,
                    'where': x.get('where'),
                    'first': x,
                    'folded': False,
                }
            )
    return out
