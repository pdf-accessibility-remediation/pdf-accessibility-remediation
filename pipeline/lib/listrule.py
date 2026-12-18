"""listrule.py: the one-item list rule, shared by audit.py (marks the lists in the digest) and apply.py (applies it).

OpenDataLoader sometimes takes the first word of a paragraph's line ("as", "at", "them", a year such as "1876") for a
list label and wraps the whole paragraph in a one-item list. A list counts as such a false list when it has exactly one
item, made of one label and one body, and the label is not a list marker. A marker is a bullet symbol on its own, or a
number, letter or roman numeral followed by "." or ")" or enclosed in parentheses.
"""
import re

MARKER = re.compile(r'^(?:[•◦▪▫‣⁃●○■□◆◇►▶➢✓✔∙·*–—-]'
                    r'|\(?(?:\d{1,3}|[A-Za-z]|[ivxlcdm]{1,6}|[IVXLCDM]{1,6})[.)]'
                    r'|\((?:\d{1,3}|[A-Za-z]|[ivxlcdm]{1,6}|[IVXLCDM]{1,6})\))$')

def is_marker(label):
    """True if the label text (white space ignored) is a real list marker."""
    return bool(MARKER.match(re.sub(r'\s+', '', label or '')))

def is_false_one_item_list(item_count, parts, label):
    """item_count: LIs in the list; parts: the standard types of the LI's children in order; label: the Lbl's text."""
    return item_count == 1 and sorted(parts) == ['LBody', 'Lbl'] and bool((label or '').strip()) and not is_marker(label)



# ---- what a list's items are (#227): facts for the AI and a person, never a decision
ROWS, YEARS, CAPTIONS = 'rows of numbers', 'each opens with a year', 'captions'
_NUM = re.compile(r'[(\[$£¥€]*[-+–—]?[\d,.:/%–—-]*\d[\d,.:/%–—-]*[)\]%*†‡]*')
_YEAR = re.compile(r'[(\[]?(1[4-9]\d\d|20\d\d)([a-z]?)(?!\w)')
_CAPTION = re.compile(r'\W*(?:figure|fig\.|plate|map|table|chart|photo(?:graph)?)\s*(?:\d+|[ivxl]+\b)', re.I)


def items_are(texts):
    """texts: the full text of every item -> ROWS (four words in five are numbers, three or more an item: a table's rows), YEARS (each item
    opens with a year, none earlier than the one before: one author's works, or a chronology), CAPTIONS, or None."""
    if len(texts) < 2: return None
    words = [w for t in texts for w in t.split()]; y = [_YEAR.match(t.strip()) for t in texts]
    if len(words) >= 3 * len(texts) and sum(bool(_NUM.fullmatch(w)) for w in words) >= .8 * len(words): return ROWS
    if all(_CAPTION.match(t) for t in texts): return CAPTIONS
    if all(y) and all((a[1], a[2]) <= (b[1], b[2]) for a, b in zip(y, y[1:])): return YEARS
    return None
