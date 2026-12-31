"""#227: why a line on the "Deferred" list needs a person, in words for library staff. The log (apply.py), review.md's own sections and
the validator keep their words; this module only reads them. A reason with no entry here is shown as the log wrote it, so a new reason
is never lost."""

import re, collections
from collections.abc import Callable
from typing import Any
from lib import ocrpages as OP
from lib import topics, verarules

KEPT = 'Hiding the line would also hide other text of the book, so it was left. Mark only the running head or page number as decoration in the PDF.'
MISS = 'The rule found no such line there. Compare its wording with the printed page, and mark any running head or page number still read aloud as decoration.'
WHY = [
    (re.compile(p, re.S), t)
    for p, t in (
        (r'^nothing was hidden by this rule', MISS),
        (
            r'^nothing was hidden by these (\d+) rules on (\d+ pages?)',
            r'The \1 rules found no such line on \2. Compare their wording with the printed pages, and mark any running head or page number still read aloud as decoration.',
        ),
        (
            r'^other text stands visible in its band',
            'Other text stands at that place on the page, but not in the words the rule names. Compare the page, and mark any running head or page number still read aloud as decoration.',
        ),
        (
            r"^its spacing differs from the rule's pattern",
            'The line is spaced differently from the words the rule names. Mark it as decoration in the PDF.',
        ),
        (
            r'^the rule matched it, but it was not hidden',
            'The rule names this line, but it was not hidden. Mark it as decoration in the PDF.',
        ),
        (
            r'^a tag owns the run, and this rule',
            'The line belongs to a tag, and the rule covers only text without one. Mark the line as decoration in the PDF.',
        ),
        (
            r'^(?:its tag holds other text too|the line is split across tags|part of the line is in another tag|the line guard kept it)',
            KEPT,
        ),
        (
            r'^the same result on the same PDF every time',
            'Found by the pipeline from the printed layout and left as it is. Correct the tags in the PDF.',
        ),
        (
            r'^set the right tag \(e\.g\. haw, en\), or remove it',
            'Choose the right language for these words, or remove the language.',
        ),
        (
            r'^AI text is a draft: a person who reads (.+?) checks each page',
            r'The text the AI read is a draft. A person who reads \1 compares each page with the scan before the book ships.',
        ),
        (
            r"^the AI's reading of these pages did not match the OCR's lines",
            "The AI's reading didn't match the lines of the OCR text, so it was kept as a draft and not placed in the PDF. A person who reads the language compares the page with the scan.",
        ),
        (
            r"^part of the AI's (reading could not be placed .*?)\.?(?: A person who reads the language compares the reading with the page)?\.?$",
            r"Part of the AI's \1. Correct the OCR text there.",
        ),  # logs before 2026-12-24 end with that sentence
        (
            r'^each may be split across text operators or drawn in(?:side)? a form.*?; a person checks them: (.*)$',
            "The AI read these words, but the pipeline could not find them again in the page's text, so they are still read as the OCR has them. Correct them in the OCR text: \\1",
        ),
        (
            r"^the pipeline can't follow the text there; a person checks each page against the scan: (.*?)(?: \((\d+) of (\d+) places?\))?$",
            r'These words could not be corrected in every place. Compare the page with the scan: \1',
        ),
        (
            r'^(\d+) figures on page$',
            r'The page has \1 figures, so which one the caption belongs to is not certain. Group each caption with its figure.',
        ),
        (
            r'^tied to tagged text on (PDF \d+.*)$',
            r'The page has no tagged text, so the link was tied to text on \1. Check that the link is read in the right place.',
        ),
    )
]
NONE = [
    (re.compile(p), t)
    for p, t in (  # the log gives no reason for these
        (
            r'^CJK mixed with Latin in one run$',
            'The languages stand in one piece of text, so each could not be tagged alone. Set the language of each part in the PDF.',
        ),
        (
            r'^elements still outside the Document$',
            "These tags stand outside the document's main tag, so a screen reader may leave them out. Move them inside it.",
        ),
    )
]
MORE_NAMES = re.compile(r'^(\d+) more language names? whose words look like another language$')


def more_names(n):
    """The row for the language names after the first 20 (apply.py): where the words stand. The report lists the first 50 of all."""
    listed = 'The report lists these words' if n <= 30 else 'The report lists the first 30 of these words'
    return f'{listed} at the end of "Language names left for a person", in its "Language Tags" section. Choose the right language for each, or remove the language.'


RULE = re.compile(r'\brule \d+ \(("[^"]*"), (PDF [\d–]+(?: \(printed [^)]*\))?)\) on (PDF .+?)(?=; |: |\.$|$)')


def rule_words(t):
    """rule 7 ("X", PDF 3–9) on PDF 11 → "X" on PDF 11 (hidden on PDF 3–9): a rule's number says nothing on the page."""
    return RULE.sub(r'\1 on \3 (hidden on \2)', t)


def made_text(row: dict[str, Any]) -> str:
    """Why apply.py made a heading ordinary text (its log's `made_text`), for review.md."""
    if row.get('how') == 'title':
        return f'a part of the title "{row.get("into")}" that could not be joined to it; as a heading it would be read as a second title'
    return f'a running head: rule {row.get("rule")} names it but could not hide it, so it is still read aloud'


def why(what, reason):
    """One reason of the log in plain words; the same reason is said once however many lines it stands for."""
    r = rule_words(
        re.sub(r' \(\d+[a-z]\)', '', str(reason or '').strip())
    )  # a build round's number, "(124b)", says nothing to staff
    if m := MORE_NAMES.match(str(what or '')):
        return more_names(int(m[1]))
    if not r:
        return next((t for p, t in NONE if p.match(str(what or ''))), '')
    whole = next((m.expand(t) for p, t in WHY if (m := p.match(r))), None)
    if whole and not re.match(r'^(?:its |the line |the rule |part of |a tag owns)', r):
        return whole
    out = []  # a hiding rule's reasons, one per group of lines: "a (3 lines); b (1 line)"
    for x in re.split(r'(?<=line\)|ines\)); ', r):
        s = next((m.expand(t) for p, t in WHY if (m := p.match(x))), x)
        if out:
            s = s[:1].upper() + s[1:]
        if s.rstrip('.') not in [o.rstrip('.') for o in out]:
            if out and not out[-1].endswith(('.', '…')):
                out[-1] += '.'  # each reason a sentence of its own
            out.append(s)
    s = ' '.join(out)
    return said_once(s[:1].upper() + s[1:] + ('' if s.endswith(('.', '…')) or re.search(r': [^.]*$', s) else '.'))


AGAIN = re.compile(
    r' (?:Check them on the page and mark them as decoration|Mark (?:it|the line) as decoration in the PDF)\.'
)


def said_once(s):
    """ "Mark … as decoration" once in a note, however many reasons end with it (#227)."""
    return AGAIN.sub(lambda m: '' if 'as decoration' in s[: m.start()] else m[0], s)


KINDS = (  # the kinds of decision apply.py refuses: (its line in the log, what staff read)
    (
        re.compile(r'^artifact '),
        (
            'text to hide as a running head, page number or other decoration',
            'texts to hide as running heads, page numbers or other decoration',
        ),
    ),
    (re.compile(r'^(?:/S|retype) '), ('change of tag type', 'changes of tag type')),
    (re.compile(r'^alt '), ('alt text', 'alt texts')),
    (re.compile(r'^actual_text '), ('spoken text', 'spoken texts')),
    (re.compile(r'^(?:/Lang|lang) '), ('language', 'languages')),
    (re.compile(r'^off-page text'), ('text outside the page', 'texts outside the page')),
    (re.compile(r'^merge'), ('joining of two tags', 'joinings of two tags')),
    (re.compile(r'^join '), ('line to join to a heading', 'lines to join to a heading')),
    (re.compile(r'^table'), ('table change', 'table changes')),
    (re.compile(r'^flatten '), ('list to turn into paragraphs', 'lists to turn into paragraphs')),
    (re.compile(r'^keep_lists '), ('list to keep as a list', 'lists to keep as lists')),
    (re.compile(r'^heading_groups '), ('line that a person made a heading', 'lines that a person made headings')),
    (re.compile(r'^toc'), ('contents page', 'contents pages')),
    (re.compile(r'^rolemap'), ('tag name', 'tag names')),
    (re.compile(r'^move_section'), ('section move', 'section moves')),
    (re.compile(r'^move_text'), ('text that a person gave a place', 'texts that a person gave a place')),
    (re.compile(r'^keep_apart'), ('chapter label to keep separate', 'chapter labels to keep separate')),
    (
        re.compile(r'^figures_stay'),
        ('choice to leave a figure or table where it is read', 'choices to leave a figure or table where it is read'),
    ),
    (re.compile(r'^page(?:_figures| treated as text)'), ('picture of a whole page', 'pictures of whole pages')),
    (re.compile(r'^ocr_(?:words|places) '), ('reading of a misread word', 'readings of misread words')),
    (re.compile(r'^untagged '), ('rule for text without a tag', 'rules for text without a tag')),
    (re.compile(r'^caption'), ('caption', 'captions')),
    (re.compile(r'^figure order'), ('place of a figure', 'places of figures')),
    (re.compile(r'^rule_headings '), ("choice on a rule's heading", "choices on a rule's headings")),
)


def section_why(n, host):
    """Why apply.py did not move a section. n: how many sections stand on the pages the move names; host: a place for it was found."""
    if not n:
        return 'no section was found on the pages the move names'
    if n > 1:
        return f'{n} sections were found on the pages the move names, so the right one is not certain'
    return 'the place to move this section to was not found' if not host else 'the section was not moved'


OLD_MOVE = re.compile(r'^(\d+) candidate sections, host found: (True|False)$')  # logs before 2026-12-24
MOVE_TAG = re.compile(r'^move \d+ \(PDF [^)]*\): ')  # which of several moves, in the log
REFUSED = [
    (re.compile(p, re.S), t)
    for p, t in (
        (r'^element is not a single marked-content run', 'the tag holds more than that one piece of text'),
        (r'^not in the structure tree', 'the tag is no longer in the document'),
        (r'^alt text on the page scan', "it repeats the page's own text"),
        (r'^the spoken text adds or changes words', 'it adds or changes words or punctuation'),
        (r'^a font whose strings', "the page's font can't be edited safely"),
        (r'^(?:next|previous) sibling is not one of', 'the text beside it is not the kind the change needs'),
        (r'^no element carries this tag', 'no tag of that name is in the document'),
        (r'^the table has too few rows', 'the table has too few rows for it'),
        (
            r"^the text's number is used twice on the page",
            'the page numbers two pieces of text alike, so the right one is not certain',
        ),
        (r'^no printed text found under this element', 'no printed text was found under the tag'),
        (
            r'^too different from the OCR text',
            'the reading is too different from the OCR text to be a misreading of it',
        ),
        (r'^the reply predates', 'its readings were made for an earlier version of the OCR text'),
        (r'^the audit finds no section read out of place', 'no section was found out of place there'),
        (r'^unknown style', 'the document has no such style'),
        (r'^no place between two whole paragraphs', 'there is no place between two whole paragraphs at its page'),
        (
            r'^not a single-run figure listed in the digest',
            'only a figure drawn as one image can be hidden as decoration',
        ),
        (r'^not a list or table listed in the digest', 'no such list or table was found in the PDF'),
        (r'^not a table listed in the digest', 'no such table was found in the PDF'),
        (r'^not a page listed in page_figures', 'no picture that fills this page was found'),
        (r'^(?:unknown obj|no such object|not an object in the file)', 'no such item was found in the PDF'),
        (r'^unknown id', 'no such word was found in the OCR text'),
        (r'^unknown keys?\b', 'it is no kind of decision that the pipeline knows'),
        (r'^no such form', 'no such word was found in the PDF'),
        (
            r'^(?:its image was not sent|a blank picture whose image was not sent)',
            'the AI wrote it without seeing the picture',
        ),
        (r'^its page image was not sent', 'the AI wrote it without seeing the page'),
        (r'^its word sheet was not sent', 'the AI did not see this word'),
        (
            r'^(?:rule )?needs "?regex',
            'it says neither what text it is for nor that the text is inside a figure',
        ),
        (r'^bad regex', 'its text pattern is not valid'),
        (r'^band must be', 'it does not say where on the page the text stands'),
        (r'^(?:not a BCP 47|language tag not allowed)', 'it does not name a language that the pipeline can use'),
        (r'^style not in RoleMap', 'no tag of that name is in the document'),
        (r'^marked content not found', 'the text it names was not found on the page'),
        (r'^(?:run not in tree|entry not found)', 'the text it names is in no tag'),
        (r'^ActualText on a tiny glyph image', 'a person gives a small symbol inside the text its spoken text'),
        (r'^some untagged text is inside a form XObject', 'some of the text belongs to a reused drawing'),
        (r'^not wrapped in a Reference', 'the entry could not be tied to its page number'),
        (r'^(?:type|target) not allowed', "a tag can't be given that type"),
        (r'^not a [Ff]igure or empty alt', 'the tag is not a figure, or the alt text is empty'),
        (r'^not a Figure', 'the tag is not a figure'),
        (r'^(?:not an object$|not a \{|a value of the wrong kind)', 'it is not in the expected form'),
        (r'^(?:header_rows|title_rows) and ', 'it does not give a number of rows and columns from 0 to 3'),
        (r'^group_rows and ', "it names rows that the table doesn't have"),
        (r'^passages must be a list', 'it does not say which passage of the page it is for'),
        (r'^kind is haw', 'the pipeline does not read this kind of page'),
        (r'^run \(MCID\) not', 'it does not say which text it is for'),
        (r'^standard tag style', 'it does not say which pages it is for'),
        (
            r'^[A-Z]\w*(?:Error|Exception|Warning)\b',
            'the step stopped with an unexpected error, so a person inspects the PDF and the run log',
        ),
        (r'^the figure to leave where it is was not found', 'the figure or table was not found on that page'),
        (
            r'^\S+ has no place inside a table',
            "a table can't hold a tag of that type, and the tag could not be moved out of it safely",
        ),
        (
            r'^only some of the items of a list with a spoken text',
            "only a part of the list is contents entries, and the list can't be divided because one spoken text covers all of it",
        ),
        (r'^its text is now in a table', 'its text is now in a table that a person approved'),
        (
            r'^its tag is no longer there: the text was hidden',
            'another decision hid the text, joined its tag to another one or took it apart',
        ),
        (
            r'^the list around it would have no item left',
            'the list around it would be left without an item, so it was kept as a list. If the outer list is no real list either, turn that one into paragraphs: it takes this one with it',
        ),
        (
            r'^it stands between the items of another list',
            "it stands between the items of another list, where plain paragraphs aren't allowed, so it was kept as a list. If the outer list is no real list either, turn that one into paragraphs: it takes this one with it",
        ),
    )
]
BAD_PAGES = re.compile(
    r'^(?:toc.*)?bad page range|^the first page is after the last'
)  # lib/workorder_check.py range_why, apply.py op_toc


def bad_pages(r, item=None, n=None):
    """What is wrong with the pages a refused decision names. item: the decision, when the record keeps it; n: the PDF's page count."""
    if 'after the last' in r:
        return 'the first page it names comes after the last'
    ps = (
        next((item[k] for k in ('pages', 'page_range') if item.get(k) is not None), [])
        if isinstance(item, dict)
        else item
    )
    if item is None:
        return "the pages it names can't be used as given"
    if not isinstance(ps, list) or not ps or not all(isinstance(p, int) and not isinstance(p, bool) for p in ps):
        return 'it does not name a first and a last page'
    if min(ps) < 1 or (n and max(ps) > n):
        return 'it names a page that is not in the PDF'
    if len(ps) == 1:
        return 'it names one page where a first and a last page are expected'
    if len(set(ps)) < len(ps):
        return 'it names the same page twice'
    if ps != sorted(ps):
        return 'its pages are not in rising order'
    return 'the AI listed single pages where a first and a last page are expected'


def refused(r, late=None, item=None, n=None):
    """One refusal in plain words. late: pages of a refused section move that the pipeline itself lists as read far after their place."""
    if BAD_PAGES.match(str(r or '').strip()):
        return bad_pages(str(r), item, n)
    if late and str(r or '').startswith('the audit finds no section read out of place'):
        return "the pipeline's check for moves doesn't cover short sections like this one, although these pages are read far after their place"
    if r:
        r = MOVE_TAG.sub('', str(r).strip())
    if r and (m := OLD_MOVE.match(r)):
        return section_why(int(m[1]), m[2] == 'True')
    return next(
        (t for p, t in REFUSED if p.match(str(r or '').strip())), str(r or 'no reason was recorded').strip().rstrip('.')
    )


def refused_counts(items):
    """ "12 texts to hide as … (the tag holds …) · 3 alt texts (…)" of apply.py's rejected and failed decisions, most first; the pages the log names."""
    c = collections.Counter()
    for x in items:
        op = str(x.get('op') or '')
        k = next((n for p, n in KINDS if p.match(op)), ('other decision', 'other decisions'))
        c[k, refused(x.get('why') or x.get('error'))] += 1
    return ' · '.join(f'{n:,} {k[n != 1]} ({w})' for (k, w), n in c.most_common())


NOT_USED = ('A decision by the AI was not used', '{n} decisions by the AI were not used')
DROPPED = {  # the validator's `where`: (one, several, what a person does)
    'artifacts.elements': (
        *NOT_USED,
        'Look at each on its page. Mark those that are only decoration as decoration in the PDF.',
    ),
    'artifacts.text_rules': (
        'A rule for hiding running heads or page numbers was not used',
        '{n} rules for hiding running heads or page numbers were not used',
        'These lines may still be read aloud. Mark the running heads and page numbers among them as decoration in the PDF.',
    ),
    'toc': (
        "The AI's decision on a contents page was not used",
        "The AI's decisions on {n} contents pages were not used",
        'Check that the contents page is tagged as a table of contents.',
    ),
    'move_section': (
        'A section the AI wanted to move was left where it is',
        '{n} sections the AI wanted to move were left where they are',
        'Check the reading order there.',
    ),
    'ocr_words': (
        "The AI's reading of a misread word was not used",
        "The AI's readings of {n} misread words were not used",
        'Compare these words with the scan, and correct them in the OCR text.',
    ),
    'rolemap': (
        'A tag name the AI gave was not used',
        '{n} tag names the AI gave were not used',
        'Check how this style is read.',
    ),
}


def counted_elsewhere(detail: str, record: dict[str, Any], tags_listed: bool) -> bool:
    """The row "The pipeline applied every decision" failed only for what the Overview lists and counts by itself: decisions that validation
    dropped, and language tags not placed when they are listed (tags_listed). What apply.py refused has no other row, so the row counts then."""
    log = record.get('apply') or {}
    if log.get('rejected') or log.get('failed'):
        return False
    return (
        tags_listed
        or bool(record.get('validation_dropped'))
        and 'dropped by validation' in detail
        and 'not placed' not in detail
    )


def dropped(where):
    return DROPPED.get(where) or DROPPED.get(str(where).split('[')[0]) or (*NOT_USED, 'Check the pages named.')


TOPIC = {
    'artifacts.text_rules': 'Page Furniture',
    'toc': 'Headings and Contents',
    'move_section': 'Reading Order',
    'ocr_words': 'OCR and Text',
    'rolemap': 'Tags and Structure',
}


def item_pages(d):
    """The pages a dropped decision names: `pages` in any shape, or the item itself when it is a list of pages."""
    it = d.get('item')
    ps = d['pages'] if d.get('pages') else it.get('pages') if isinstance(it, dict) else it
    ps = [ps] if isinstance(ps, int) else ps if isinstance(ps, list) else []
    ps = [p for p in ps if isinstance(p, int) and not isinstance(p, bool)]
    return (
        sorted(range(ps[0], ps[1] + 1))
        if str(d.get('where')) == 'move_section' and len(ps) == 2 and ps[0] <= ps[1] <= ps[0] + 2000
        else sorted(ps)
    )


TAG_NUMBER = re.compile(r'^\s*\d+ \d+(?: R)?\s*$')  # the number of a tag in the PDF: nobody can look it up


def audit_pages(digest: dict[str, Any]) -> dict[str, int]:
    """{a tag: its page} from the audit's lists of tags and of figures: neither names them all. A tag that the two put on different pages is left
    out, since its page is not certain."""
    found: dict[str, set[int]] = {}
    for listed in ('elements', 'figures'):
        for row in digest.get(listed) or []:
            if isinstance(row, dict) and isinstance(row.get('obj'), str) and _is_page(row.get('page')):
                found.setdefault(row['obj'], set()).add(row['page'])
    return {tag: pages.pop() for tag, pages in found.items() if len(pages) == 1}


def _is_page(value: object, count: int | None = None) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= (count or value)


def with_pages(dropped: list[Any], digest: dict[str, Any], count: int | None) -> list[Any]:
    """The dropped decisions, with `pages` for each that names a tag and no page: the audit's page of that tag, which nothing can tell once the
    working files are gone. A copy: the validator's own words stay as they are. count: the PDF's page count."""
    at = audit_pages(digest or {})
    out = []
    for row in dropped or []:
        item = row.get('item') if isinstance(row, dict) else None
        tag = item.get('obj') if isinstance(item, dict) else item  # some lists of the work order name the tag only
        page = at.get(tag) if isinstance(tag, str) else None
        if page is not None and _is_page(page, count) and not item_pages(row):
            row = {**row, 'pages': [page]}
        out.append(row)
    return out


NOT_LINKS = re.compile(
    r'unresolved, (of which \d+ (?:is|are) )?not (?:a link|links)\b'
)  # unresolved_links() says it; headline() and to_do() read it


def places(tree: dict[str, Any], key: str, cite: Callable[[list[int]], str]) -> str:
    """ " (PDF 272, PDF 278 and 3 more pages)": where the findings of one kind are, by verify.py's record of the tag tree (lib/verifypages.py), or ''
    for a record without the places. cite: words for a list of pages."""
    count = lambda name: n if _is_page(n := tree.get(name)) else 0
    listed = tree.get(f'{key}_pages')
    pages = [p for p in listed if _is_page(p)] if isinstance(listed, list) else []
    more, nowhere = count(f'{key}_pages_more'), count(f'{key}_unlocated')
    said = cite(pages) if pages else ''
    if pages and more:
        said += f' and {more:,} more page{"" if more == 1 else "s"}'
    if nowhere:
        said += ('; ' if said else '') + f'the page of {nowhere:,} is not known'
    return f' ({said})' if said else ''


def unresolved_links(tree: dict[str, Any], cite: Callable[[list[int]], str]) -> str:
    """The detail of the row "Every link tied to its text and described". An annotation that is no link, such as a drawn line, is said to be one:
    nobody finds a link there."""
    nc = lambda name: 'not counted' if tree.get(name) is None else tree[name]
    other = tree.get('annotations_unresolved_nonlink')
    if not _is_page(other):
        other = ''
    elif other == tree.get('annotations_unresolved'):
        other = ', not a link' if other == 1 else ', not links'
    else:
        other = f', of which {other} {"is not a link" if other == 1 else "are not links"}'
    return ' · '.join(
        f'{nc(key)} {words}{places(tree, key, cite)}'
        for key, words in (
            ('annotations_unresolved', f'unresolved{other}'),
            ('annotations_without_Contents', 'without description'),
            ('stale_OBJRs', 'pointing to no annotation'),
        )
    )


def late(far, page):
    """The note of the row for short sections read far after their printed page. far: the page each is read after -> their pages."""
    ps = [p for p in far if isinstance(p, int)]
    after = (
        ''
        if not ps
        else f' They are read after {page(ps[0])}.'
        if len(ps) == 1
        else f' The furthest are read after {page(max(ps))}.'
    )
    return f"A screen reader reads these places long after the text around them.{after} Move each back to its printed place in the PDF's tags, or confirm that it reads well where it is."


def rule_heads(step, added, left=0):
    """(the row, its note) for the headings that a rule added or changed after the AI's decisions (lib/ruleheads.py), one row per rule and book.
    added: how many have a level now. left: how many titles stayed ordinary text."""
    where = 'In "Review again", "Headings Set by a Rule" shows each with its page: confirm or change its level there, or select "Not a heading".'
    if step == 'missed_h1':
        one = added == 1
        return (
            f'Heading levels set by a rule, to check ({added})',
            f'{"This line was" if one else "Each of these lines was"} tagged as another title of the book. A rule gave {"it" if one else "each"} the level of the same kind of heading on its page. {where}',
        )
    n = added + left
    what = (
        f'{n}: {added} added, {left} left as ordinary text'
        if added and left
        else f'{n}, left as ordinary text'
        if left
        else str(n)
    )
    did = [
        f'The contents page names {"this title" if n == 1 else "these titles"}, and the AI did not make {"it a heading" if n == 1 else "them headings"}.',
        ('A rule did.' if not left else f'A rule did for {added}.') if added else '',
        ('Its' if n == 1 else 'The' if not added else 'The other')
        + f' level{"s" if left > 1 else ""} could not be told, so {"it is" if left == 1 else "they are"} still ordinary text.'
        if left
        else '',
    ]
    return f'Headings from the contents page to check ({what})', ' '.join(x for x in (*did, where) if x)


LINES = 4  # different hidden lines quoted in one note


def hidden_lines(to_check):
    """The note of the row for printed lines hidden like running heads (hiddenlines.to_check): what stands there, and what a person does about it."""
    groups, many = hidden_groups(to_check), {int(p): n for p, n in (to_check.get('many') or {}).items()}
    on = collections.defaultdict(list)
    out = []
    if not groups and not many:
        return ''
    one = len(groups) == 1 and len(groups[0][1]) == 1 and not many
    said = (
        "It doesn't look like a running head or a page number, so it"
        if one
        else "They don't look like running heads or page numbers, so they"
    ) + ' may be part of the text'
    for t, ps in groups[:LINES]:
        on[tuple(ps)].append(f'"{t}"')
    rest = len(groups) - LINES
    out.append(
        said
        + (': ' + '; '.join(f'{_and(ts)} on PDF {_and([str(p) for p in ps])}' for ps, ts in on.items()) if on else '')
        + '.'
        + (f' {rest} more {"is" if rest == 1 else "are"} listed in "Details".' if rest > 0 else '')
    )
    if groups:
        out.append(
            'Compare it with its page. If it belongs to the text, it requires a tag.'
            if one
            else 'Compare each with its page. A line that belongs to the text requires a tag.'
        )
    if many:
        out.append(hidden_many(many))
    return ' '.join(out)


def hidden_many(many):
    """The sentences on the pages with more such lines than are quoted ({page: number of lines})."""
    ps = sorted(many)
    more = len(ps) - LINES
    if len(ps) == 1:
        return f'PDF {ps[0]}: {many[ps[0]]:,} lines that may belong to a map, a diagram or a table. {MANY}'
    return (
        f'These lines may belong to a map, a diagram or a table: {_and([f"{many[p]:,} on PDF {p}" for p in ps[:LINES]])}.'
        + (f' {more} more page{" is" if more == 1 else "s are"} listed in "Details".' if more > 0 else '')
        + ' '
        + MANY
    )


MANY = (
    'A map or a diagram requires a figure tag with alt text that covers these words. The lines of a table require tags.'
)


def hidden_groups(to_check):
    """[(a line's words, its pages)], lines with the same words joined, in page order."""
    by = {}
    for x in to_check.get('lines') or []:
        t = ' '.join(str(x['text']).split())
        ps = by.setdefault(t.casefold(), (t if len(t) <= 80 else t[:80].rstrip() + '…', []))[1]
        if x['page'] not in ps:
            ps.append(x['page'])
    return list(by.values())


def _and(xs):
    return ', '.join(xs[:-1]) + ' and ' + xs[-1] if len(xs) > 1 else ''.join(xs)


HIDING_ROW = re.compile(
    r'^(?:running (?:head|foot) )?"(.+?)"(?= )', re.I | re.S
)  # the log's row for one hiding rule: its label
HEAD_OR_NUMBER = re.compile(r'\b(the|any) running head or page number\b')


def whys(what, reasons, n_pages=0):
    """The grey note under one of the pipeline's rows: its reasons in plain words, each once."""
    if what == 'caption' and len(reasons) > 1:
        return 'Each of these pages has several figures, so which one the caption belongs to is not certain. Group each caption with its figure.'
    out = list(dict.fromkeys(x for r in reasons or [None] if (x := why(what, r))))
    if str(what).startswith('Endnotes built from'):
        out.append('The pages listed are the ones to check.')
    if n_pages > 100 and any(x == MISS for x in out):
        out.append(f'The rule covers {n_pages:,} pages, so look at a few of them first.')
    said = said_once(' '.join(out))
    rule = HIDING_ROW.match(str(what))
    if rule and topics.names_other_text(rule[1]):
        said = HEAD_OR_NUMBER.sub(lambda found: 'this text' if found[1] == 'the' else 'any such text', said)
    return said


def no_unplaced(t):
    """The CJK readings row without the count of characters not placed: "Characters of AI readings not placed" says it."""
    return re.sub(
        r" · part of the AI's reading could not be placed in the OCR text, so a screen reader doesn't read it: (?:PDF \d+(?: \(printed [^)]*\))?, \d+ of \d+ Chinese, Japanese or Korean characters(?: \(nothing from this reading was attached\))?(?:; )?)+",
        '',
        t,
    )


HAW = 'Page readings: a person who reads Hawaiian'
_haw = lambda x: 'hawaiian' in str(x.get('reads') or '').lower()


def covers(v, pages, name=''):
    """The approvals in v (lib/ocrpages.py) are for all pages, or for every one of these. Pages that are not known are never covered. name: the row, when
    only the approval of a person who reads its language counts."""
    a = OP.approved(v, _haw if name.startswith(HAW) else None)
    return a is None or bool(pages) and set(pages) <= a


def closed_by(name, v):
    """An "Automated Checks" row whose work is the check the approval of the OCR text records (v: that approval)."""
    if name.startswith(HAW):
        return any(
            _haw(x) for x in OP.parts(v) if x.get('verdict', OP.APPROVED) == OP.APPROVED
        )  # the approval asks for it only when the box is there
    return name.startswith(('CJK page readings:', 'OCR text added where pages had none', 'Existing OCR layer agrees'))


FIRST = ' Up to three pages are named for each word.'  # the audit's list keeps no more (audit.py)


def left_out(where, ds):
    """What the decisions left out said, for the note: the words the AI read, its reason to move a section, the styles it named."""
    its = [d['item'] for d in ds if isinstance(d.get('item'), dict)]
    one = lambda xs: list(dict.fromkeys(str(x).strip() for x in xs if x))
    if where == 'ocr_words':
        both = [
            f'"{d["text"]}" as "{d["item"]["reads"]}"'
            for d in ds
            if d.get('text') and isinstance(d.get('item'), dict) and d['item'].get('reads')
        ]  # what the page's text says, recorded since #227
        if both:
            return f'The AI read {", ".join(dict.fromkeys(both))}.' + (FIRST if any(d.get('pages') for d in ds) else '')
        return (
            f'The AI read: {", ".join(chr(34) + x + chr(34) for x in w)}.'
            if (w := one(i.get('reads') for i in its))
            else ''
        )
    if where == 'rolemap':
        return (
            f'Style{"" if len(w) == 1 else "s"} in the PDF: {", ".join(chr(34) + x + chr(34) for x in w)}.'
            if (w := one(k for i in its for k in i))
            else ''
        )
    if where == 'move_section':
        return ' '.join(f'The AI said: {x.rstrip(".")}.' for x in one(i.get('why') for i in its))
    return ''


ONE = {
    'captions': 'caption',
    'pages': 'page',
    'places': 'place',
    'words': 'word',
    'checks': 'check',
    'figures': 'figure',
    'bookmarks': 'bookmark',
    'characters': 'character',
    'areas': 'area',
    'forms': 'form',
    'alt texts': 'alt text',
}


def tidy(t):
    """A row's own words for the page: no zero counts, singular forms, no unexplained technical words."""
    t = re.sub(
        r'0 characters on 0 pages marked as decoration · (\d[\d,]*) left as they are',
        r'\1 characters left as they are',
        t,
    )
    a, b = (t.split(': ', 1) + [''])[:2] if ': ' in t else (t, '')
    if ' · ' in b:
        parts = [x for x in b.split(' · ') if not re.match(r'^0 (?!of )', x)]
        if parts:
            b = ' · '.join(parts)
    elif re.match(r'^0 \w+$', b):
        b = ''
    t = f'{a}: {b}' if b else a
    t = re.sub(r'\b1 (' + '|'.join(ONE) + r')\b', lambda m: '1 ' + ONE[m.group(1)], t)
    t = re.sub(r'\b1 word given their\b', '1 word given its', t)
    t = re.sub(r'^1 OCR word forms with a reading were not found', '1 OCR word form with a reading was not found', t)
    t = t.replace(' (page: not on this tag)', ' (the page is not known)').replace(
        'they carry an attribute', 'they carry settings of their own'
    )
    t = re.sub(r'\b1 characters left as they are', '1 character left as it is', t)
    t = re.sub(r'\b1 read-aloud characters\b', '1 read-aloud character', t)
    t = re.sub(r'\b(\d+) H1\b', r'\1 headings at level 1', t).replace(
        'several H1s usually mean', 'several usually mean'
    )
    t = re.sub(r'^(\d+ figures?) below (\d+) ppi', r'\1 below \2 pixels per inch (ppi)', t)
    t = re.sub(r'cjk ocr: needs a person', 'some pages hold Chinese, Japanese or Korean text', t, flags=re.I)
    t = re.sub(r'ocr text looks like junk', 'some of the text looks unreadable', t, flags=re.I)
    t = t.replace('; Low-resolution scans', '; low-resolution scans').replace(
        "the saved reply's readings were not used", "the AI's saved readings were not used"
    )
    return old_list(t.replace(' (listed)', ''))


NOT_RUN = re.compile(r'(?:not checked|not run)\.?')


def headline(name, d):
    """An "Automated Checks" row whose fixed headline (lib/glance.py FAIL_LABEL) would say something else than its detail d: the finding
    first, in words that fit it. None for every other row."""
    if NOT_RUN.fullmatch(d):
        return f'{re.sub(r" [(](?:checklist )?[0-9][^()]*[)]$", "", name)}: {d}'  # nothing was found, so nothing is said to be wrong
    if name.startswith('Long lists shown to the AI') and re.match(r'[\d,]+ lines? (?:not sent|left out)', d):
        return d  # auditrows: every line left out was judged no heading
    if name.startswith('Existing OCR layer agrees'):
        if d.startswith('not checked: '):
            return f'Existing OCR text layer not compared with a fresh OCR reading: {d[13:]}'
        m = re.match(
            r'(closely matches a second machine reading|usable)(.*?)(?:; diacritics missing from the layer \((.*)\))?$',
            d,
            re.S,
        )
        if m and m[3]:  # the letters match, the marks are the finding
            return f'Existing OCR text layer lacks marks such as ā or ō: {m[3].replace("in the layer: ", "in the layer, on ")}. Apart from that it closely matches a second machine reading{m[2]}'
    if name.startswith('Text layer agrees with OCR'):
        few = 'Text layer not compared with OCR on enough pages: '
        if d == 'not enough pages scored':
            return few + 'fewer than 5 sample pages could be compared'  # intake.py MIN_SCORED
        if d.startswith('not scored'):
            return 'Text layer not compared with OCR of the page: ' + d[10:].strip(' ()')
        if re.match(r'only \d+ scanned sample pages? could be compared', d):
            return few + d
    if name.startswith('Work order reviewed by a person'):
        n = lambda p: int(m[1].replace(',', '')) if (m := re.search(rf'([\d,]+) {p}', d)) else 0
        a, b, c = n('accepted without review'), n('edits not accepted by the check'), n('without a reason')
        said = [
            t
            for k, t in (
                (a, f'{a:,} decision{"s" * (a != 1)} not reviewed'),
                (b, f'{b} edit{"s" * (b != 1)} dropped by the check'),
                (c, f'{c} gap{"s" * (c != 1)} left without a reason'),
            )
            if k
        ]
        if said:
            return f'Work order not approved: {", ".join(said)} (reviewed by {d.split(" · ")[0]})'
    if name.startswith('Every link tied') and NOT_LINKS.search(d):
        return f'Annotations not tied to a tag: {d}'
    if name == 'Empty tags removed when proven empty':
        g = lambda p: int(m[1]) if (m := re.search(rf'(?:^| · )(\d+) {p}', d)) else 0
        gone, kept, lost = g('removed'), g('kept'), g(r'empty heading\(s\) with no heading text')
        where = re.search(r'they carry (?:an attribute|settings of their own)( \([^·]*\))?', d)
        said = (
            [
                f'{kept} empty tag{"s" * (kept != 1)} kept ({gone} removed): something refers to {"it" if kept == 1 else "them"}, or {"it carries settings of its" if kept == 1 else "they carry settings of their"} own'
                + ((where[1] or '') if where else '')
            ]
            if kept
            else []
        ) + (
            [
                f'{lost} empty heading{"s" * (lost != 1)} removed, with no text for {"it" if lost == 1 else "them"} found on the page'
            ]
            if lost
            else []
        )
        if said:
            return ' · '.join(said)
    return None


OLD_LIST = 'the AI read these words in an earlier version of the OCR text'


def old_list(t):
    """lib/ocrwords.py's reasons for readings made for another word list, in plain words; its own words stay in the log."""
    t = re.sub(
        r'the reply predates the OCR-word fingerprint, so its ids cannot be checked against the current word list',
        OLD_LIST,
        t,
    )
    return re.sub(
        r'the word list changed since(?: \((\d+) forms? then, (\d+) now\))?',
        lambda m: OLD_LIST + (f' ({m[1]} words then, {m[2]} now)' if m[1] else ''),
        t,
    )


BACK = 'then bring the PDF back with "Bring back an edited PDF" on this book\'s run page'


def _tags(what):
    return f"{what} in the PDF's tags, {BACK}."


ORDER = "Listen to these pages, or follow their tags in order, and compare them with the printed page. Correct the order in the PDF's tags where it is wrong."
SCAN = 'Compare the OCR text with the scan, then record a verdict in the review page\'s "OCR Text" section.'
LISTEN = 'Listen to these pages, and note in the accessibility evaluation which words are read wrongly.'
LEVELS = 'Change the level of a heading in "Review again". "Add a decision" there lists the headings that the AI did not decide on.'
FONTS = 'Ask the publisher for a PDF with the missing fonts in it, or embed them with Adobe Acrobat. Where a font has no character map, listen to its pages.'
TREE = 'Look at the places listed under "Details", and correct their tags in the PDF where it is required.'
LANGUAGE = 'Set the main language of the book under "Document" in "Review again".'
HAN_LANGUAGE = 'Choose the language of each on the review page\'s "Languages" section.'
WORDS_LANGUAGE = (
    'Look at the words listed, and set their language under "Languages" on the review page or in the PDF\'s tags.'
)
# without the language step, the review page's "Languages" section lists no words: what to do instead (the first as lib/todo.py says it)
NO_LANGUAGE_STEP = {
    HAN_LANGUAGE: 'This requires a new run of the original PDF with the language step turned on. The language is then chosen on the review page.',
    WORDS_LANGUAGE: _tags('Look at the words listed, and correct their language'),
}
RUN = 'The check did not run. Process the book again to check it.'
NO_OCR = 'Compare these pages with the scan, and note in the accessibility evaluation what is wrong or missing.'  # a book whose review page has no "OCR Text" section
TIE = 'Tie each link to its own words, with a description,'
ANNOTATIONS = 'Check each unresolved annotation and its tag association in the Tags panel. One that is not a link may be a line, a shape or a comment.'
DO = (  # what a person does about each kind of row, by the start of its `src` (lib/glance.py); the first that fits. #227: every kind has one (tests/test_deferred_list.py)
    # the safety checks and the approvals
    (
        ('All content tagged or marked as decoration', 'Untagged paths: none left', 'vera:7.1-3', 'vera:1.3.1'),
        _tags('Tag the content listed, or mark it as decoration,'),
    ),
    (('vera:7.1-1', 'vera:7.1-2'), _tags('Give this text one tag in its place, or mark it as decoration,')),
    (
        (
            'Every page looks the same as the original',
            'Published text unchanged',
            'Tag-tree index points only into the tree',
            'Fonts: every embedded font program could be read',
        ),
        'Do not ship this result. Keep the record: "Download the record (ZIP)" on this book\'s run page holds the evidence for a fix.',
    ),
    (('Work order reviewed by a person',), "Review the AI's decisions on the review page, from this book's run page."),
    (('OCR text reviewed by a person', 'OCR text added where pages had none', 'Existing OCR layer agrees'), SCAN),
    (
        ('Text layer agrees with OCR',),
        'Compare a few pages with what a screen reader reads there, and note wrong words in the accessibility evaluation.',
    ),
    (
        ('Page readings: a person who reads Hawaiian',),
        'Compare each page with the scan, then record it under "Pages in Hawaiian" on the review page.',
    ),
    (
        ('CJK page readings: ',),
        'Compare each page with the scan, then record a verdict in the review page\'s "OCR Text" section.',
    ),
    # the OCR text
    (
        ('CJK text not in the layer',),
        "Choose the book's OCR language when it is processed again, so that the pipeline reads this text.",
    ),
    (
        ('OCR text: the language chosen fits',),
        'Choose an OCR language that covers these characters, and process the book again.',
    ),
    (
        ('OCR text: every page read in the direction',),
        'Each page requires a person to type or correct its text in the review page\'s "OCR Text" section, or to describe the page.',
    ),
    (
        (
            'OCR text: no page in single letters',
            'OCR text: marks on the sample pages',
            'OCR text: Hawaiian marks',
            'OCR text read again: ',
        ),
        'Compare each page with its scan in the review page\'s "OCR Text" section, and correct the text there.',
    ),
    (
        ('OCR text: the checks covered every page',),
        'Look at these pages beside their scan before the OCR text is approved.',
    ),
    (('Words separated in the text layer',), LISTEN),
    (
        ('OCR text corrected by a person',),
        'Look at each correction in the review page\'s "OCR Text" section. The row there says why it is not in the PDF.',
    ),
    (
        ('OCR words: none joined',),
        'Compare these words with the page image. Where they are wrong, type them with the right spaces in the review page\'s "OCR Text" section.',
    ),
    (
        ('OCR words: every printed', 'OCR words: each corrected'),
        'Compare these words with the scan, and correct them in the review page\'s "OCR Text" section.',
    ),
    (
        ('Soft hyphens on scanned pages',),
        'Listen to these words. A word that a line end cuts must be read in its place, with no letter missing.',
    ),
    (
        ('OCR words sent for a reading',),
        'Look at these words on the page. "Add a decision" on the review page can give one its reading.',
    ),
    (
        (
            'Invisible OCR text: ',
            'Fonts: every glyph defined',
            'Private-use characters',
            'Characters with no Unicode',
            'vera:7.21',
        ),
        LISTEN,
    ),
    (('Fonts: embedded and mapped',), FONTS),
    (
        ('Text moved by a person is read where it was put',),
        'Listen to this text and to what stands around it. If it is read in the wrong place, choose its place in "Review again", or correct the order in the PDF\'s tags.',
    ),
    (
        ('Hidden lines read aloud again are read at their place',),
        f'Listen to these lines. Where one is missing or read in the wrong place, correct its tag in the PDF, {BACK}.',
    ),
    (
        ('Only alt texts differ from the PDF that was edited',),
        'More than alt text differs from the PDF that was edited. Compare the whole PDF with it before the book ships.',
    ),
    (
        ('One printed page per PDF page',),
        "Listen to these pages. The left page must be read before the right one: correct the order in the PDF's tags where it is not.",
    ),
    (('Auto-tagging kept every page',), 'Compare these pages with the original before the book ships.'),
    # figures
    (
        ('Figures: no AI alt text on a page scan quotes',),
        'Read each beside its picture. A caption or a name may belong in the description. Change the others in "Review again".',
    ),
    (
        ('Figures: one picture in each page scan',),
        'Check that the description covers each photograph in the order they are printed, and add what is left out in "Review again".',
    ),
    (
        ('Figures: no page of plain text',),
        'Tick the pages that hold only text under "Pages That Look Like Plain Text" in "Review again".',
    ),
    (('Figure requests: ',), 'Write the alt text of these figures in "Review again", or process the book again.'),
    (('Additional requests: ',), 'Decide these in "Review again", or process the book again.'),
    (
        ('Page-level figure wrap',),
        'Look at these pages. Each requires a figure tag with alt text when it holds a picture, and none when it holds only text.',
    ),
    (
        ('Figures: none with empty', 'vera:7.3-1', 'Alt text: none like a file name'),
        'Write alt text for each figure in "Review again", or mark it as decoration there when it says nothing.',
    ),
    (('Figures: none below ',), f'Ask the publisher for sharper pictures, put them in the PDF, {BACK}.'),
    (('Symbols inside words have text',), 'Give each its text under "Symbols Inside Words" on the review page.'),
    (
        ('exec:Pages that use a math font',),
        "Look for formulas on these pages. Someone who knows the subject writes the alt text of each in the PDF's tags.",
    ),
    (('vera:7.7-1',), "Someone who knows the subject writes the alt text of each formula in the PDF's tags."),
    (
        ('Text contrast: ',),
        "The pipeline does not change a book's colors. Look at the text, and note in the accessibility evaluation what is hard to read.",
    ),
    (
        ('Running heads: no other printed line',),
        'Compare each with its page. A line that belongs to the text requires a tag.',
    ),
    # headings, tables, lists, notes, links
    (
        ('Headings: none that looks like a running head',),
        'Compare each with the page. Change the ones that are not headings in "Review again".',
    ),
    (
        ('Headings: none empty',),
        f'Compare each with the page, and change the ones that are not headings in "Review again". A heading that repeats may be right. Remove an empty one in the PDF\'s tags, {BACK}.',
    ),
    (
        ('vera:7.4.4-2', 'vera:7.4.4-3'),
        'Give each unnumbered heading a level in "Review again". "Add a decision" there lists the headings that the AI did not decide on.',
    ),
    (('Headings: ', 'vera:7.4'), LEVELS),
    (
        ('Printed tables have table tags',),
        'Look at each page. Those that can still be built are under "Tables on Scanned Pages" in "Review again". Where another page holds a table, tag it as one in the PDF, with its header cells.',
    ),
    (
        ('Tables that look alike',),
        'Compare the tables of each group with their pages. Give those that are the same kind of table the same headers in "Review again".',
    ),
    (
        ('Tables: ', 'vera:7.5'),
        'Compare the header cells of these tables with the page, and correct them in "Review again".',
    ),
    (
        ('vera:7.2-3',),
        f"Something other than a row, such as a heading, stands directly in these tables. Move it into a cell or in front of the table in the PDF's tags, {BACK}.",
    ),
    (
        ('No empty tables', *(f'vera:7.2-{n}' for n in (*range(3, 17), 36, 37, 38, 39, 41, 42, 43))),
        _tags('Correct the rows and cells of these tables'),
    ),
    (
        ('vera:7.2-18', 'vera:7.2-19'),
        f"Something other than a list item, such as a table of contents, stands directly in these lists. Put each entry into a list item of its own in the PDF's tags, {BACK}.",
    ),
    (('vera:7.2-17', 'vera:7.2-20', 'vera:7.2-40'), _tags('Correct the items of these lists')),
    (('vera:7.2-26', 'vera:7.2-27', 'vera:7.2-28'), _tags('Correct the entries of the table of contents')),
    (
        ('Long lists shown to the AI',),
        'What the AI did not see keeps the tags it had. Look at these places on their pages.',
    ),
    (('Every caption grouped',), _tags('Put each caption with its figure')),
    (('No paragraph holding only figures',), _tags('Take these figures out of their paragraph tag')),
    (('Notes: ', 'Every Note has a unique ID'), _tags('Compare these notes with the printed page and correct them')),
    (
        ('Empty tags removed',),
        f'Look at the place of each in Adobe Acrobat\'s "Tags" panel. Remove it only when nothing on the page belongs to it, {BACK}.',
    ),
    (('No empty tags',), _tags('Remove the empty tags that nothing requires')),
    (('No link whose only text is a URL', 'Link text: '), _tags('Give each link words that say where it leads')),
    (
        ('No link nested',),
        f'In the Tags panel, move the inner link out of the other link. Check that each link contains the words that belong to it. {BACK[0].upper()}{BACK[1:]}.',
    ),
    (('Every link tied', 'vera:7.18.5', 'vera:2.4.9'), _tags(TIE)),
    (('vera:7.18.4', 'vera:4.1.2-'), 'Give each form field a name that says what to fill in, in Adobe Acrobat.'),
    (
        ('Tab order follows', 'vera:7.18.3'),
        'Set the tab order of these pages to follow the tags ("Use Document Structure" in Adobe Acrobat).',
    ),
    (
        ('vera:7.18',),
        'Tag or describe each of these items (a comment, a form field or a clip) in Adobe Acrobat, or remove it.',
    ),
    (('Bookmarks present',), 'Add bookmarks for the chapters in Adobe Acrobat.'),
    (('Text outside the visible page',), _tags('Mark this text as decoration')),
    (
        (
            'Tag tree consistent',
            'All marked text reachable',
            'One Document root',
            'vera:6.2-1',
            'vera:7.1-5',
            'vera:7.1-6',
            'vera:7.1-7',
            'vera:7.1-11',
            'vera:7.1-12',
        ),
        TREE,
    ),
    (
        ('vera:7.20-2',),
        "The check can't tell whether this text is read twice. Listen to these pages, and correct the PDF's tags where text is repeated or left out.",
    ),
    # title, language, order
    (
        ('Title ', 'vera:7.1-10'),
        'Compare the title and the language with the title page, and change them under "Document" in "Review again".',
    ),
    (tuple(f'vera:{r}' for r in sorted(verarules.NO_LANGUAGE)), LANGUAGE),
    (('Language ', 'vera:7.2-'), WORDS_LANGUAGE),
    (('Reading order: ', 'wcag:1.3.2'), ORDER),
    # the pipeline's own rows
    (
        ('The pipeline applied every decision', 'Executor applied every decision'),
        'Nothing was changed there. Look at each under "Decisions Not Applied", and make the change in "Review again" or in the PDF where it is still required.',
    ),
    (('Model reply held one work order',), "Review the AI's decisions with care: only one of its answers was used."),
    (('veraPDF', 'vera:'), TREE),
    (('exec:han',), HAN_LANGUAGE),
    (
        ('exec:Possible running heads on one page only',),
        'Compare them with the page, and mark the running heads among them as decoration in the PDF.',
    ),
    (
        ('exec:Headings without a decision by the AI',),
        'Compare the levels with the pages, and change them under "Headings" in "Review again".',
    ),
    (
        ('exec:Possible page numbers',),
        'Compare them with the page, and mark the page numbers among them as decoration in the PDF.',
    ),
    (
        (
            "exec:Lines hidden by the AI's rules that may be part of the text",
            'exec:Hidden lines that may be part of the text',
        ),
        'Compare each line with the page. Select "Let screen readers read this line" beside each that belongs to the text, in "Review again".',
    ),
    (
        ('exec:Chapter and part labels that screen readers read', 'exec:Chapter and part labels kept readable'),
        'Compare each line with the page. Select "Let screen readers skip this line" beside each that is a running head, in "Review again".',
    ),
    (('exec:',), 'Look at the pages named, and correct the tags in the PDF where it is required.'),
)
SAYS = re.compile(
    r'(?:^|[.!?:)"] )(?:Add|Ask|Change|Check|Choose|Compare|Correct|Give|Group|Listen|Look|Mark|Move|Open|Put|Record|Remove|Review|Set|Tag|Tick|Write)\b|(?:requires?|compares|decides?) '
)  # a note that says what to do already
NO_ALT = "it repeats the page's own text"
IN_PDF = re.compile(
    r'\b[Mm]ark [^.]*\bas decoration\b|\b(?:[Cc]orrect|[Mm]ove|[Ss]et) [^.]*\bPDF\b|\bMove them inside it\b|\bTag (?:it|them) as a note\b'
)  # work done in the PDF itself, outside the app: the note then says how it comes back
AI_PART = re.compile(r"(?<=\.) (?:The AI(?:'s)?|A section the AI|\d+ sections the AI) ")


def _fits(k, s):
    return k.startswith(s) and not (
        s.startswith('vera:') and s[-1].isdigit() and k[len(s) : len(s) + 1].isdigit()
    )  # 7.2-3 is not 7.2-30


def to_do(x, ocr=True, languages=True):
    """What a person does about one row: a fixed sentence for its kind (DO), or '' where the row's own note says it. The AI's rows are its own words.
    ocr: the review page has an "OCR Text" section for this book; languages: the language step ran, so its "Languages" section lists word forms."""
    src, text, note = str(x.get('src') or ''), x['text'], x.get('note') or ''
    if x['kind'] == 'ai' or src.startswith('ai:'):
        return ''
    if src.startswith(('exec:', 'dropped:', 'lang:', 'wcag:', 'check:Running heads: ')) and SAYS.search(note):
        return ''
    k = src[6:] if src.startswith('check:') else src
    if k.startswith('veraPDF') and 'different set of rules' in text:
        return 'Process the book again to compare it with the original.'
    if k.startswith('veraPDF') and re.search(r'\b[1-9]\d* (?:newly failing|failing more often)', text):
        if x.get('no_language') == 'all':
            return f'The PDF names no main language, which these checks require. {LANGUAGE}'
        return f'The pipeline made these faults{", except those about the language: the PDF names no main language" if x.get("no_language") else ""}. {TREE}'
    if k.startswith('veraPDF') and re.search(r'not run|not compared|did not', text):
        return 'veraPDF has to be installed on this computer. Then process the book again.'
    if re.search(r'\b(?:not checked|not run)\.?$', text):
        return RUN
    if k.startswith('Every link tied') and (m := NOT_LINKS.search(text)):
        links = m[1] or re.search(r'[1-9]\d* (?:without description|pointing to no annotation)', text)
        return f'{ANNOTATIONS} {_tags(TIE) if links else f"{BACK[0].upper()}{BACK[1:]}."}'
    if k == 'OCR text reviewed by a person':
        if 'waiting for a language reader' in text:
            return 'A person who reads the language records the verdict in the review page\'s "OCR Text" section.'
        if 'is not in this PDF' in text:
            return '"To-Do" says how to put it in.'
    t = next((t for ks, t in DO if any(_fits(k, s) for s in ks)), '')
    if k.startswith('One printed page per PDF page') and 'right half first' in text:
        t = t.replace(
            'The left page must be read before the right one', 'The right page must be read before the left one'
        )  # a vertical book
    if not languages:
        t = NO_LANGUAGE_STEP.get(t, t)
    return NO_OCR if not ocr and '"OCR Text"' in t else t


STRUCTURE = (
    (
        'contents page not tagged as contents',
        'tag the contents page as a table of contents, with one item for each entry',
    ),
    ('contents entries that appear to hold several', 'give each contents entry an item of its own'),
    ('notes tagged as lists', 'tag each note as a note'),
    ('index pages', 'tag the index as an index'),
    ('bibliography pages', 'tag each work in the bibliography as a bibliography entry'),
    (
        'bibliography entries without a tag',
        'tag each of these works as a bibliography entry, with all its lines in one tag',
    ),
    ('chapter labels read apart', 'put each chapter label and its title in one heading'),
)


def structure_to_do(text):
    """What to do about a "Structure to check" row: one action for each of its parts (lib/structrows.py), then how the PDF comes back."""
    did = [t for w, t in STRUCTURE if w in text]
    return (
        ''
        if not did
        else "Compare these pages with the PDF's tags in Adobe Acrobat: "
        + '; '.join(did)
        + f'. {BACK[0].upper()}{BACK[1:]}.'
    )


def advised(x, ocr=True, languages=True):
    """The row's note with what to do at its end, once. ocr, languages: as to_do() reads them."""
    note, t = x.get('note') or '', to_do(x, ocr, languages)
    if x['text'].startswith('Structure to check: ') and (s := structure_to_do(x['text'])):
        note = note.replace('Correct the tags in the PDF.', s)
    if NO_ALT in x['text'] and x['text'].startswith('Work-order decisions'):
        note = f'{note} {"The figure has no alt text from this decision" if re.search(r"1 alt text .{0,3}" + re.escape(NO_ALT), x["text"]) else "The figures have no alt text from these decisions"}.'.strip()
    for long, short in (
        ('Compare each page with the scan, then', 'Compare each page with the scan.'),
        ('Compare these words with the scan, and', DROPPED['ocr_words'][2]),
    ):  # the row's own shorter sentence for the same work
        if t.startswith(long) and note.endswith(short):
            note = note[: -len(short)].strip()
    s = ' '.join(p for p in (note, '' if t in note else t) if p)
    if (
        str(x.get('src') or '').startswith(('exec:', 'dropped:', 'lang:', 'wcag:'))
        and 'bring back an edited pdf' not in s.lower()
    ):  # a note stored before 2026-12-24 has the button's old name
        n = m.start() if (m := AI_PART.search(s)) else len(s)  # before what the AI said of it
        if IN_PDF.search(s[:n]):
            s = f'{s[:n]} {BACK[0].upper()}{BACK[1:]}.{s[n:]}'
    return s or None
