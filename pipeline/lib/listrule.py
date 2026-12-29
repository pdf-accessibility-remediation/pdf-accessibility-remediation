"""listrule.py: the one-item list rule, shared by audit.py (marks the lists in the digest) and apply.py (applies it).

OpenDataLoader sometimes takes the first word of a paragraph's line ("as", "at", "them", a year such as "1876") for a
list label and wraps the whole paragraph in a one-item list. A list counts as such a false list when it has exactly one
item, made of one label and one body, and the label is not a list marker. A marker is a bullet symbol on its own, or a
number, letter or roman numeral followed by "." or ")" or enclosed in parentheses. Its text becomes a paragraph again; what
else the body holds (a real list, more paragraphs, a table) follows that paragraph as it was (plan()).
"""

import collections, re

MARKER = re.compile(
    r'^(?:[•◦▪▫‣⁃●○■□◆◇►▶➢✓✔∙·*–—-]'
    r'|\(?(?:\d{1,3}|[A-Za-z]|[ivxlcdm]{1,6}|[IVXLCDM]{1,6})[.)]'
    r'|\((?:\d{1,3}|[A-Za-z]|[ivxlcdm]{1,6}|[IVXLCDM]{1,6})\))$'
)


def is_marker(label):
    """True if the label text (white space ignored) is a real list marker."""
    return bool(MARKER.match(re.sub(r'\s+', '', label or '')))


def is_false_one_item_list(item_count, parts, label):
    """item_count: LIs in the list; parts: the standard types of the LI's children in order; label: the Lbl's text."""
    return (
        item_count == 1 and sorted(parts) == ['LBody', 'Lbl'] and bool((label or '').strip()) and not is_marker(label)
    )


# ---- what the rule does with such a list (#227, 152b): one answer for the audit, which hides a list only when the rule handles it, and the executor
INLINE = {
    'Span',
    'Link',
    'Quote',
    'Code',
    'Reference',
    'Em',
    'Strong',
    'Sub',
    'Annot',
    'BibEntry',
}  # tags that stand inside a line of text
HOLDS_GROUP = {
    '',
    'StructTreeRoot',
    'Document',
    'DocumentFragment',
    'Part',
    'Art',
    'Sect',
    'Div',
    'BlockQuote',
    'Aside',
    'NonStruct',
    'Index',
    'LBody',
    'TD',
    'TH',
}
PARAGRAPH, OPENED, LEAVE = 'one paragraph', 'a paragraph and what it holds', 'left alone'
SPOKEN = ('/ActualText', '/Alt', '/E')  # text for the whole tag: lost, or spoken twice, once the tag goes
_BARE = re.compile(r'\(?(?:\d{1,3}|[A-Za-z]|[ivxIVX]{1,4})')
_LOST_PERIOD = re.compile(
    r'\s*[.)](?:\s*[^\W\d_]|\s+["\'“”‘’«(\[]*\s*\w)'
)  # ". Turn", ". 8 Haji", '. "The two', ". ____"; never ".5 cm" or ".1"
Plan = collections.namedtuple('Plan', 'case why li lbl body cut label lang')


def plan(el, parent_kind, kids, is_elem, kind, text, form_why, picture_page):
    """What the rule does with the L el, or None when it is not such a list. kids(n): its kids; kind(n): its standard type; text(n): its text;
    form_why(kids): why their form runs can't move, or None; picture_page(n): a picture is tagged on n's page.
    case: PARAGRAPH (text and inline tags only: one paragraph), OPENED (blocks after the text: a paragraph, then body kids from `cut` on, unchanged),
    or LEAVE with its reason. lang: the language that must move to the pieces, because the tag that carries it goes."""
    lis = kids(el)
    if len(lis) != 1 or not is_elem(lis[0]) or kind(lis[0]) != 'LI':
        return None
    li, parts = lis[0], kids(lis[0])
    if not all(is_elem(k) for k in parts) or sorted(kind(k) for k in parts) != ['LBody', 'Lbl']:
        return None
    lbl, body = sorted(parts, key=kind, reverse=True)
    label = re.sub(r'\s+', ' ', text(lbl)).strip()
    if not is_false_one_item_list(1, ['Lbl', 'LBody'], label):
        return None

    def inside(
        n, depth=0
    ):  # an inline tag with nothing but inline tags below it (a label counts: "[1]" in a Reference)
        return depth < 30 and all(kind(k) in INLINE | {'Lbl'} and inside(k, depth + 1) for k in kids(n) if is_elem(k))

    ks = kids(body)
    wraps = [is_elem(k) and kind(k) in INLINE for k in ks]
    cut = next((i for i, k in enumerate(ks) if is_elem(k) and not wraps[i]), len(ks))
    lead = kids(lbl) + ks[:cut]
    langs = [str(n['/Lang']) if '/Lang' in n else None for n in (li, lbl, body)]
    lang = langs[2] or langs[0]
    own = str(el['/Lang']) if '/Lang' in el else None

    def why():
        if not all(kind(k) in INLINE for k in kids(lbl) if is_elem(k)):
            return 'the label holds a block'
        if not all(inside(k) for k in kids(lbl) + ks if is_elem(k) and kind(k) in INLINE):
            return 'a link or another inline tag holds a block'
        if any(not is_elem(k) or wraps[i] for i, k in enumerate(ks[cut:], cut)):
            return 'text follows a block'
        if any(s in n for n in (li, lbl, body) for s in SPOKEN):
            return 'a tag that would go has its own spoken text'
        if (langs[1] or langs[0] or lang or own) != (lang or own):
            return 'its label and its text are in different languages'
        if cut < len(ks) and parts[0].objgen == body.objgen:
            return 'the label comes after the text'
        if cut < len(ks) and parent_kind not in HOLDS_GROUP:
            return f"a group of tags can't stand in its parent tag ({parent_kind})"
        bare = re.sub(r'\s+', '', label)
        if _BARE.fullmatch(bare) and (cut < len(ks) or bare.strip('(').isdigit()) and _LOST_PERIOD.match(text(body)):
            if cut < len(ks) or not picture_page(lbl):
                return (
                    'the label is a number or letter whose period stands in the text'  # a caption's number is no list's
                )
        return form_why(lead)

    w = why()
    return Plan(LEAVE if w else OPENED if cut < len(ks) else PARAGRAPH, w, li, lbl, body, cut, label, lang)


# ---- what a list's items are (#227): facts for the AI and a person, never a decision
ROWS, YEARS, CAPTIONS = 'rows of numbers', 'each opens with a year', 'captions'
_NUM = re.compile(r'[(\[$£¥€]*[-+–—]?[\d,.:/%–—-]*\d[\d,.:/%–—-]*[)\]%*†‡]*')
_YEAR = re.compile(r'[(\[]?(1[4-9]\d\d|20\d\d)([a-z]?)(?!\w)')
_CAPTION = re.compile(r'\W*(?:figure|fig\.|plate|map|table|chart|photo(?:graph)?)\s*(?:\d+|[ivxl]+\b)', re.I)


def items_are(texts):
    """texts: the full text of every item -> ROWS (four words in five are numbers, three or more an item: a table's rows), YEARS (each item
    opens with a year, none earlier than the one before: one author's works, or a chronology), CAPTIONS, or None."""
    if len(texts) < 2:
        return None
    words = [w for t in texts for w in t.split()]
    y = [_YEAR.match(t.strip()) for t in texts]
    if len(words) >= 3 * len(texts) and sum(bool(_NUM.fullmatch(w)) for w in words) >= 0.8 * len(words):
        return ROWS
    if all(_CAPTION.match(t) for t in texts):
        return CAPTIONS
    if all(y) and all((a[1], a[2]) <= (b[1], b[2]) for a, b in zip(y, y[1:])):
        return YEARS
    return None
