"""notapplied.py: review.md's "Decisions Not Applied" in words for library staff, drawn in review.html as well. The log (apply.py) and the
validator name a decision by its operation and by the number of a tag ("artifact folio (118, 0)", "artifacts.elements"), which nobody can look up;
the record keeps those words. Here each decision has its kind, what the AI wrote for it, its page and the reason.

located(refused, moves, page_of)     the refused decisions, each with the page it is for
with_text(decisions, elements, …)    the decisions on hiding a tag, each with the tag's text
lines(decisions, …)                  the section's lines under its heading
hiding_refused(log)                  the texts that a rule was to hide and that stayed, with their pages
rule_note(text, log, cite)           what to say beside a sentence of the AI's on such a rule
"""

import collections
import re
from collections.abc import Callable
from typing import Any

from lib import plainwhy, topics
from lib.sections import in_cell, line

MANY = 10  # with more, a table of what they have in common comes first
SHOWN = 160  # characters of a text that the AI wrote

# the validator's `where`: the kind of decision. The first that fits
DROPPED = (
    ('artifacts.elements', 'item to hide as decoration'),
    ('artifacts.text_rules', 'rule for hiding running heads or page numbers'),
    ('artifacts.untagged', 'rule for text without a tag'),
    ('artifacts', 'text to hide as decoration'),
    ('toc', 'contents page'),
    ('ocr_words', 'reading of a misread word'),
    ('rolemap', 'tag name'),
    ('alt', 'alt text'),
    ('page_figures', 'picture of a whole page'),
    ('page_readings', 'reading of a page'),
    ('actual_text', 'spoken text'),
    ('retype', 'change of tag type'),
    ('tables', 'table headers'),
    ('flatten', 'list or table to turn into paragraphs'),
    ('keep_lists', 'list to keep as a list'),
    ('join', 'line to join to a heading'),
    ('merge', 'joining of two tags'),
    ('move_section', 'section move'),
    ('captions', 'captions'),
    ('notes_for_reviewer', 'note for the reviewer'),
    ('notes', 'notes'),
    ('sections', 'section of the book'),
    ('document.title', 'document title'),
    ('document.lang', 'document language'),
    ('language_parts', 'language'),
    ('deferrals', 'note for a person'),
)
OTHER = 'decision by the AI'

# what apply.py's operation says beside its kind: a label of the AI's, a style of the book, a word
NAMED = (
    re.compile(r'^artifact (?!p\d+ mcid\b|\S+ \d+ mcid\b|PDF |\d+ \d+$)(.+?)(?: \(\d+, \d+\))?$', re.S),
    re.compile(r'^merge (.+?) \(\d+, \d+\)$', re.S),
    re.compile(r'^rolemap (.+?)(?: → .+)?$', re.S),
    re.compile(r'^ocr_words "(.+)"$', re.S),
    re.compile(r'^rule_headings (?!\d+ \d+$)(.*\s.*)$', re.S),
)
TAG = re.compile(r'(?:^| )\(?(\d+),? (\d+)\)?$')
PAGE = re.compile(r'\bPDF (\d+)\b|^artifact p(\d+) mcid\b')
WHICH_MOVE = re.compile(r'^move (\d+) \(PDF ')
# a reason that quotes the book: its own words after the kind of the reason
QUOTES = re.compile(r'(?:: )((?:the text in the PDF reads|printed) ".*)$', re.S)
COPIED = re.compile(r'^alt text on the page scan of .*? refused: (.*)$', re.S)
OBJECT = re.compile(r' ?\((?:Figure )?\d+ \d+\)')


def _number(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def located(
    refused: list[dict[str, Any]], moves: list[dict[str, Any]], page_of: Callable[[str], int | None]
) -> list[dict[str, Any]]:
    """apply.py's refused and failed decisions, each with the page it is for where that is known: a copy, since other steps read the log. moves: the
    work order's section moves, in order; page_of: the page of a tag."""
    out = []
    for row in refused:
        op, why = str(row.get('op') or ''), str(row.get('why') or '')
        found: dict[str, Any] = {}
        if _number(row.get('page')) is None:
            if op == 'move_section':
                named = WHICH_MOVE.match(why)
                at = int(named[1]) - 1 if named else 0 if len(moves) == 1 else -1
                pages = moves[at].get('pages') if 0 <= at < len(moves) else None
                if isinstance(pages, list) and len(pages) == 2 and all(map(_number, pages)) and pages[0] <= pages[1]:
                    found = {'page': pages[0], 'pages': pages}
            elif named := PAGE.search(op):
                found = {'page': int(named[1] or named[2])}
            elif (named := TAG.search(op)) and (page := _number(page_of(f'{named[1]} {named[2]}'))):
                found = {'page': page}
        out.append({**row, **found})
    return out


def with_text(
    decisions: list[Any], elements: dict[str, dict[str, Any]], fulltext: dict[str, Any] | None = None
) -> list[Any]:
    """The decisions, with the text of its tag (`tag_text`) for each that was to hide a tag: a copy, for the record. A report made again without the
    audit's files has it for the dropped decisions, read from the record, and not for the refused ones, read from apply.py's log. elements: the audit's tags by number; fulltext: its fulltext.json, the texts that the digest shortens."""
    whole = (fulltext or {}).get('elements') or {}
    out = []
    for row in decisions:
        tag = None
        if isinstance(row, dict) and not row.get('tag_text'):
            item, op = row.get('item'), str(row.get('op') or '')
            if op.startswith('artifact ') and (named := TAG.search(op)):
                tag = f'{named[1]} {named[2]}'
            elif str(row.get('where') or '').startswith('artifacts.elements'):
                tag = item.get('obj') if isinstance(item, dict) else item
        text = (whole.get(tag) or (elements.get(tag) or {}).get('text')) if isinstance(tag, str) else None
        out.append({**row, 'tag_text': _short(text)} if isinstance(text, str) and text.strip() else row)
    return out


def _short(text: object) -> str:
    said = ' '.join(str(text).split())
    return said if len(said) <= SHOWN else said[:SHOWN].rsplit(' ', 1)[0].rstrip(' ,;:.') + '…'


def _wrote(where: str, item: Any, row: dict[str, Any]) -> str:
    """What the AI wrote for a decision that the validator dropped, in quotation marks."""
    if isinstance(item, str):
        return f'"{_short(item)}"' if item.strip() and not plainwhy.TAG_NUMBER.match(item) else ''
    if not isinstance(item, dict):
        return ''
    if where.startswith('rolemap'):
        return ', '.join(f'"{_short(style)}" as "{_short(tag)}"' for style, tag in item.items())
    if item.get('reads'):
        was = f'"{_short(row["text"])}" as ' if row.get('text') else ''
        return f'{was}"{_short(item["reads"])}"'
    for key in ('label', 'title', 'alt', 'text', 'what', 'form'):
        if isinstance(item.get(key), str) and item[key].strip():
            return f'"{_short((topics.staff_label(item[key]) if key == "label" else "") or item[key])}"'
    styles = item.get('entry_styles')
    if isinstance(styles, list) and styles:
        return ', '.join(f'"{_short(style)}"' for style in styles)
    return f'"{_short(item["type"])}"' if where.startswith('retype') and item.get('type') else ''


def _kind(row: dict[str, Any]) -> tuple[str, str]:
    """(the kind of decision, what was written for it)."""
    op = str(row.get('op') or '')
    if op:
        kind = next((one for pattern, (one, _several) in plainwhy.KINDS if pattern.match(op)), OTHER)
        wrote = next((m[1] for pattern in NAMED if (m := pattern.match(op))), '')
        if op.startswith('artifact '):
            wrote = topics.staff_label(wrote) or wrote
        return kind, f'"{_short(wrote)}"' if wrote else ''
    where = str(row.get('where') or '')
    kind = next((kind for start, kind in DROPPED if where.startswith(start)), OTHER)
    return kind, _wrote(where, row.get('item'), row)


def _name(row: dict[str, Any]) -> str:
    kind, wrote = _kind(row)
    return kind[0].upper() + kind[1:] + (f': {wrote}' if wrote else '')


def _reason(row: dict[str, Any], count: int | None, quotes: bool = True) -> str:
    """Why it was not applied. quotes: with the words of the book that the reason names."""
    why = str(row.get('why') or row.get('error') or '')
    if copied := COPIED.match(why):
        said = copied[1] if quotes else plainwhy.refused(why)
    else:
        item = row.get('item') if row.get('item') is not None else row.get('pages')
        said = plainwhy.refused(why, None, item, count)
        if quotes and (own := QUOTES.search(why)) and own[1] not in said:
            said = f'{said}: {own[1]}'
    return OBJECT.sub('', said)


def _pages(row: dict[str, Any], count: int | None) -> list[int]:
    if row.get('op'):
        pages = row.get('pages') or [row.get('page')]
        pages = range(pages[0], pages[1] + 1) if len(pages) == 2 and all(map(_number, pages)) else pages
    else:
        pages = plainwhy.item_pages(row)
        if str(row.get('where') or '').startswith('toc') and len(pages) == 2 and 0 < pages[0]:
            pages = range(pages[0], min(pages[1], count or pages[1]) + 1)
    return [page for page in pages if _number(page) and page <= (count or page)]


def lines(
    decisions: list[dict[str, Any]],
    cite: Callable[[list[int]], str],
    count: int | None,
    built: Callable[[dict[str, Any]], str],
) -> list[str]:
    """One line for each decision, those that would read the same as one line with their number, and with more than MANY a table that counts those
    alike first. cite: words for a list of pages; count: the PDF's pages; built: what became of a contents page all the same."""
    out = []
    if len(decisions) > MANY:
        alike = collections.Counter((_name(row), _reason(row, count, quotes=False)) for row in decisions)
        out += ['| What | Why | Count |', '|---|---|---:|']
        out += [
            line(f'| {in_cell(name)} | {in_cell(why)} | {number} |', entry=False)
            for (name, why), number in alike.most_common()
        ]
        out += ['', 'Each one:', '']
    same: dict[tuple[str, str, tuple[int, ...]], int] = collections.Counter()
    for row in decisions:
        pages = _pages(row, count)
        on = f' on {cite(pages)}' if pages else ''
        text = f', the text "{row["tag_text"]}"' if row.get('tag_text') else ''
        why = f'{_reason(row, count)}{built(row)}'
        same[f'- **{_name(row)}**{on}{text}', why, tuple(pages)] += 1
    for (start, why, on_pages), number in same.items():
        places = f' ({number:,} places)' if number > 1 else ''
        end = '' if why.endswith(('.', '…')) else '.'
        out.append(line(f'{start}{places}: {why}{end}', pages=on_pages, n_entries=number if number > 1 else None))
    return out


# a sentence of the AI's on a rule that hides text, and one on text that is there twice
RULE = re.compile(r'\brules?\b', re.I)
HIDES = re.compile(r'\b(?:hid(?:e|es|den|ing)|decorations?|decorative|artifact(?:s|ed)?)\b', re.I)
NOT_HIDDEN = re.compile(
    r"(?:\b(?:no|not|never|cannot|without)|n't)\s+(?:\w+\s+){0,2}?(?:rules?|hid\w*|decorati\w+|artifact\w*)\b", re.I
)
TWICE = re.compile(r'\b(?:repeat\w*|twice|again|duplicate\w*|both printings)\b', re.I)
PDF_PAGES = re.compile(r'\bPDF (\d+)(?:\s*(?:[-–]|to)\s*(?:PDF )?(\d+))?')
SENTENCE = re.compile(r'(?<=[.!?])\s+(?=[^\sa-z])')
# what kind of text a sentence or a rule's label names: two that name different kinds are not about the same rule
TEXT_KINDS = {
    'number': re.compile(r'\bpage numbers?\b|\bfolios?\b', re.I),
    'head': re.compile(r'\brunning (?:head|foot|title|feet)\w*|\bpage (?:header|footer)s?\b', re.I),
    'table': re.compile(r'\btables?\b|\bcolumns?\b|\bheader rows?\b', re.I),
}
LEFT_VISIBLE = re.compile(
    r'^(?:running (?:head|foot) )?"(.+?)" (?:\(rule \d+\) )?(?:left visible|could not be hidden) on ', re.I | re.S
)


def label_key(text: object) -> str:
    """The label of a hiding rule in the one form that the refused tags and the pipeline's own rows are compared in."""
    return topics.clean_rh_label(text).casefold()


def hiding_refused(log: dict[str, Any] | None, left: bool = True) -> dict[str, set[int]]:
    """{the label of a hiding rule: the pages where its text was not hidden}. left: with the pipeline's own rows on a rule, not only the refused tags."""
    found: dict[str, set[int]] = {}
    for row in [*((log or {}).get('rejected') or []), *((log or {}).get('failed') or [])]:
        if isinstance(row, dict) and (named := NAMED[0].match(str(row.get('op') or ''))) and _number(row.get('page')):
            found.setdefault(label_key(named[1]), set()).add(row['page'])
    for row in ((log or {}).get('deferred') or []) if left else []:
        if isinstance(row, dict) and (named := LEFT_VISIBLE.match(str(row.get('what') or ''))):
            found.setdefault(label_key(named[1]), set()).update(p for p in row.get('pages') or [] if _number(p))
    return found


def _kinds(text: str) -> set[str]:
    return {kind for kind, pattern in TEXT_KINDS.items() if pattern.search(text)}


def rule_note(text: object, log: dict[str, Any] | None, cite: Callable[[list[int]], str]) -> str:
    """What to say after the AI's words on text that a rule hides, where that rule was not carried out on the page they name: the AI wrote them before
    that was known, and they stay as written. '' when nothing contradicts them. cite: words for a list of pages."""
    refused = hiding_refused(log)
    said: dict[tuple[bool, bool], set[int]] = {}
    for sentence in SENTENCE.split(str(text or '')) if refused else []:
        rule = bool(RULE.search(sentence))
        if not (rule or HIDES.search(sentence)) or NOT_HIDDEN.search(sentence):
            continue
        spans = [(int(m[1]), int(m[2] or m[1])) for m in PDF_PAGES.finditer(sentence)]
        about = _kinds(sentence)
        for label, pages in refused.items():
            on = {page for page in pages if any(first <= page <= last for first, last in spans)}
            of_label = _kinds(label)
            if on and not (about and of_label and not about & of_label):
                twice = bool(TWICE.search(sentence) or TWICE.search(label))
                said.setdefault((rule, twice), set()).update(on)
    return ' '.join(
        f'The pipeline could not {"apply this rule" if rule else "hide this text"} on {cite(sorted(pages))}, '
        f'so {"the text" if rule else "it"} may still be read {"twice" if twice else "aloud"}.'
        for (rule, twice), pages in said.items()
    )


def reviewer_note(
    text: object, log: dict[str, Any] | None, cite: Callable[[list[int]], str], undone: list[str]
) -> list[str]:
    """The AI's note for the reviewer, word for word, with what was not carried out of it. undone: the names of the sections that list such things."""
    beside = rule_note(text, log, cite)
    out = ['', f'Reviewer note from the AI: {text}', *(['', beside] if beside else [])]
    if undone:
        out += [
            '',
            'The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. '
            f'What was not done is listed under {" and ".join(undone)}.',
        ]
    return out
