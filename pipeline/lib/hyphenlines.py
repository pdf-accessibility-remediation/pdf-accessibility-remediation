"""hyphenlines.py: what review.md says about words broken by a hyphen at a line end and words split inside a line.

    hyphen_line(log, checked, scan)  the words joined at a line end (#176, checklist 3.3)
                                     and, on scanned pages, those whose hyphen is marked as a soft hyphen (scan)
    split_line(log, checked)         the words split by a space inside a line (#177)
    scan_checked(checks)             whether "Automated Checks" has a row for those marks
    scan_detail(checked, pages)      what that row says
    scan_check(number, checks, pg)   the section for a person, when the check after the run found a problem with those marks
    other_spoken_texts(checks)       spoken texts in the page content that are not such marks

A scanned page's hyphen is a soft hyphen in a hidden font now (lib/lineendfont.py). In the results of an older run it kept its character and got a
mark with a spoken text: `in_font` tells the two apart.

`checked` is what verify.py found (lib/verifyhyphens.py), `checks` all of verify.py's results. Each line comes with the empty line
before it; nothing is said, not even that line, when there is nothing to say.
"""

from collections.abc import Callable
from typing import Any

HY_GROUPS = (
    ('keep', ('keep their hyphen', 'keeps its hyphen'), ('keep',)),
    (
        'unsure',
        ("can't be told by the word list or the book", "can't be told by the word list or the book"),
        ('unsure',),
    ),
    (
        'place',
        (
            'sit at a page or column break, or have something between the halves',
            'sits at a page or column break, or has something between the halves',
        ),
        ('page_break', 'up', 'far', 'not_below', 'between'),
    ),
    (
        'cut',
        ('have a half cut short by a space inside the word', 'has a half cut short by a space inside the word'),
        ('cut_short', 'halves', 'no_second_half'),
    ),
    ('ocr', ('are in OCR text', 'is in OCR text'), ('ocr_rewritten', 'ocr_invisible')),
    ('picture', ('are printed over a page picture', 'is printed over a page picture'), ('over_picture',)),
    (
        'lang',
        ('have a language tag over part of the word', 'has a language tag over part of the word'),
        ('language_part_of_word', 'language_whole_run'),
    ),
)
SW_GROUPS = (
    (
        'other_step',
        (
            "are covered by a line-end pair or a heading's spoken text",
            "is covered by a line-end pair or a heading's spoken text",
        ),
        ('pair', 'heading'),
    ),
    (
        'owner',
        (
            'sit inside a link or a tag with its own spoken or alt text',
            'sits inside a link or a tag with its own spoken or alt text',
        ),
        ('link', 'url', 'spoken_owner'),
    ),
    (
        'lang',
        ('have a language tag over part of the word', 'has a language tag over part of the word'),
        ('language_part_of_word', 'language_whole_run'),
    ),
    (
        'place',
        (
            'have their pieces under different tags or apart in the content',
            'has its pieces under different tags or apart in the content',
        ),
        ('different_elements', 'runs', 'halves_runs', 'streams', 'not_next', 'text_between', 'not_placeable'),
    ),
    (
        'cut_off',
        ('have a first letter that stands apart from the rest', 'has a first letter that stands apart from the rest'),
        ('cut_off',),
    ),
    (
        'form',
        ('are in a form the page draws more than once', 'is in a form the page draws more than once'),
        ('form_twice',),
    ),
    ('ocr', ('are in OCR text', 'is in OCR text'), ('ocr_rewritten', 'ocr_invisible')),
    ('shape', ('are untagged or rotated text', 'is untagged or rotated text'), ('untagged', 'rotated')),
)
SW_JOINED_MARKS = ('inside_word', 'after_hyphen')
LISTED = 30  # problems listed in review.md; the record holds them all


def _drawn_with(words: int, unmarked: int, both: int) -> str:
    """How the words split inside a line were drawn: with a space that the publisher marked, or with one that only takes no room. both: the words
    with a space of each kind, which count among the marked ones, so that the marked words are never fewer than the publisher marked."""
    if not unmarked:
        return 'the publisher drew with a marked space inside them'
    if unmarked >= words and not both:
        return 'drawn with a space inside them that takes no room on the page'
    marked, alone = words - unmarked + both, unmarked - both
    said = [f'{marked:,} with a space that the publisher marked']
    if both:
        said.append(f'{both:,} of them also with one that takes no room on the page')
    if alone:
        said.append(f'{alone:,} with {"only such a space" if both else "one that takes no room on the page"}')
    return f'drawn with a space inside them ({", ".join(said)})'


def split_line(h, vh):
    """#177: review.md's one line on words split by a space inside a line (by verify.py's count): the
    words joined, the hyphenated compounds among them, the words left by reason (grouped as hyphen_line does), and the
    publisher's other marked spaces, which sit between words and need no change (the checklist's count of each pattern)."""
    if h.get('off'):
        return ['', 'Words split inside a line: not joined (the step was turned off for this run).']
    words, joined = vh.get('words'), vh.get('joined')
    if not words:
        return []
    by = {
        k: v for k, v in (vh.get('left_by_reason') or {}).items() if k != 'glyphs'
    }  # glyphs: a stream, not a word (counted below)
    parts = []
    for _k, (many, one), keys in SW_GROUPS:
        n_ = sum(by.pop(k, 0) for k in keys)
        if n_:
            parts.append(f'{n_:,} {one if n_ == 1 else many}')
    rest = sum(by.values())
    if rest:
        parts.append(f'{rest:,} {"was" if rest == 1 else "were"} refused by a check')
    left = words - (joined or 0)
    comp = vh.get('compounds') or 0
    line = (
        f'Words split inside a line: {joined or 0:,} of {words:,} words '
        f'{_drawn_with(words, vh.get("words_unmarked") or 0, vh.get("words_both") or 0)} are given their whole spelling as spoken text, so a screen reader reads them whole'
        + (
            f' ({comp:,} {"is a hyphenated compound" if comp == 1 else "are hyphenated compounds"} such as "thirty- one", read with the hyphen)'
            if comp
            else ''
        )
        + (
            f'; {left:,} {"is" if left == 1 else "are"} left as printed' + (f' ({"; ".join(parts)})' if parts else '')
            if left
            else ''
        )
        + '.'
    )
    marks = vh.get('marks') or {}
    between = sum(v for k, v in marks.items() if k not in SW_JOINED_MARKS and k != 'unread')
    if between:
        line += (
            f' {between:,} other marked {"space" if between == 1 else "spaces"} the publisher drew {"sits" if between == 1 else "sit"} '
            f'between words (a second space, after a dash or a line-end hyphen) and need{"s" if between == 1 else ""} no change.'
        )
    if marks.get('unread'):
        line += (
            f' {marks["unread"]:,} more {"sits" if marks["unread"] == 1 else "sit"} in content whose characters '
            f'could not be lined up with the page, so {"it was" if marks["unread"] == 1 else "they were"} not read.'
        )
    if vh.get('mismatches'):
        line += f' **The check after the run found {vh["mismatches"]} that do not match their word.**'
    if under := vh.get('under_spoken_text'):
        line += (
            f' **The check after the run found {under:,} inside text with its own spoken or alt text, '
            f'which is read instead of {"it" if under == 1 else "them"}.**'
        )
    return ['', line]


def _marked(in_font: bool, count: int) -> str:
    """What was done to the hyphens of scanned pages, and what was not."""
    if in_font:
        one = count == 1
        return (
            f'hidden {"hyphen replaced by a soft hyphen" if one else "hyphens replaced by soft hyphens"} at the same place, which means that '
            f'{"it is" if one else "they are"} there only because the line ends (the picture of the page and every other character stay as they were)'
        )
    return 'hyphen marked as a soft hyphen, which means that it is there only because the line ends (the OCR text itself is not changed)'


def hyphen_line(h: dict[str, Any], vh: dict[str, Any], scan: dict[str, Any] | None = None) -> list[str]:
    """#176: review.md's one line on line-end hyphens (checklist 3.3's count, by verify.py), after "What was changed".
    A count of 1 takes the singular verb (review 07, L2: "1 was refused by a check").
    scan: what verify.py found of the soft hyphens marked on scanned pages. Those words aren't left as printed, and the ones that vh didn't
    count are added to all the words. The line says what is in the PDF, and nothing about how a screen reader says such a hyphen: that is
    for the listening test."""
    if h.get('off'):
        return ['', 'Line-end hyphens: not joined (the step was turned off for this run).']
    scan = scan or {}
    marked, counted = scan.get('verified') or 0, scan.get('counted_as_left') or {}
    words, joined = (vh.get('line_end_words') or 0) + marked - sum(counted.values()), vh.get('joined')
    in_font = bool(scan.get('in_font'))
    problems = scan.get('mismatches') or 0
    if not words:  # with problems, "Marks for Broken Words" and the row in "Automated Checks" name them
        return []
    by = dict(vh.get('left_by_reason') or {})
    for reason, count in counted.items():
        by[reason] = by.get(reason, 0) - count
    parts = []
    for _k, (many, one), keys in HY_GROUPS:
        n_ = sum(by.pop(k, 0) for k in keys)
        if n_:
            parts.append(f'{n_:,} {one if n_ == 1 else many}')
    rest = sum(by.values())
    if rest:
        parts.append(f'{rest:,} {"was" if rest == 1 else "were"} refused by a check')
    left = words - (joined or 0) - marked
    line = (
        f'Line-end hyphens (checklist 3.3): {joined or 0:,} of {words:,} words broken at a line end are given their whole spelling as '
        f'spoken text, so a screen reader reads them whole'
        + (
            f'; {marked:,} on scanned pages {"has its" if marked == 1 else "have their"} {_marked(in_font, marked)}'
            if marked
            else ''
        )
        + (f'; {left:,} {"is" if left == 1 else "are"} left as printed ({"; ".join(parts)})' if left else '')
        + '.'
    )
    if vh.get('mismatches'):
        line += f' **The check after the run found {vh["mismatches"]} that do not match their pair.**'
    if problems:
        found = f'{problems:,} {"problem" if problems == 1 else "problems"}'
        line += f' **The check after the run found {found} with the soft hyphens marked on scanned pages.**'
    return ['', line]


# ------------------------------------------------------------------ the marks on scanned pages
def scan_checked(checks: dict[str, Any]) -> bool:
    """Whether the book has marks on scanned pages, or problems with them: then "Automated Checks" has a row for them."""
    checked = checks.get('scan_hyphens') or {}
    return bool(checked.get('marked') or checked.get('mismatches'))


def scan_detail(checked: dict[str, Any], pages: Callable[[list[int]], str]) -> str:
    """That row's detail. pages: page numbers in words; lib/glance.py reads the pages of the row from them."""
    marked, good = checked.get('marked') or 0, checked.get('verified') or 0
    detail = f'{good:,} of {marked:,} marked {"hyphen" if marked == 1 else "hyphens"} found at the end of {"its" if marked == 1 else "their"} line'
    problems = checked.get('problems') or []
    if problems:
        named = sorted({p['page'] for p in problems if p.get('page')})
        detail += (
            f' · {len(problems):,} {"problem" if len(problems) == 1 else "problems"}'
            + (f' on {pages(named)}' if named else '')
            + ' (see "Marks for Broken Words")'
        )
    if under := checked.get('under_spoken_text'):
        detail += f' · {under:,} {"tag" if under == 1 else "tags"} inside text with its own spoken text'
    return detail


def _problem_line(problem: dict[str, Any], pg: Callable[[Any], str]) -> str:
    where = pg(problem['page']) if problem.get('page') else 'Whole document'
    word = f', "{problem["word"]}"' if problem.get('word') else ''
    return f'- {where}{word}: {problem["why"]}.'


def scan_check(number: int, checks: dict[str, Any], pg: Callable[[Any], str], told: bool = False) -> list[str]:
    """The numbered section under "For a person to check", or [] when the marks are as they should be.

    It also names language and spoken-text tags that sit inside text with its own spoken text, unless the section on the work
    order's spoken texts told it (told): a book without such texts has no other place for it."""
    problems = (checks.get('scan_hyphens') or {}).get('problems') or []
    spoken = checks.get('spoken_text') or {}
    under = 0 if told else spoken.get('under_spoken_text') or 0
    if not problems and not under:
        return []
    count = len(problems) + under
    lines = [f'### {number}. Marks for broken words ({count:,})', '']
    if problems:
        lines += [
            'The check after the run did not find every soft hyphen on the scanned pages where it should be. '
            'A person checks these places before the PDF is used.',
            '',
            *(_problem_line(problem, pg) for problem in problems[:LISTED]),
        ]
        if len(problems) > LISTED:
            lines.append(f'- {len(problems) - LISTED:,} more are in the record.')
        lines.append('')
    if under:
        lines += [
            f'{under:,} language or spoken-text {"tag sits" if under == 1 else "tags sit"} inside text with its own spoken text, '
            f'so a screen reader may not use {"it" if under == 1 else "them"}. A person checks {"it" if under == 1 else "them"} in the tags.',
            '',
            *(
                f'- {pg(x.get("page"))}, "{x.get("text") or ""}"'
                for x in (spoken.get('under_spoken_text_examples') or [])[:LISTED]
            ),
            '',
        ]
    return lines


def other_spoken_texts(checks: dict[str, Any]) -> int:
    """Spoken texts in the page content, without the soft hyphens marked on scanned pages: those say nothing about OCR words. A soft hyphen of
    the hidden font is no spoken text, so it isn't taken off."""
    checked = checks.get('scan_hyphens') or {}
    marks, in_font = checked.get('soft_hyphens') or {}, checked.get('in_font') or {}
    added = (marks.get('result') or 0) - (marks.get('original') or 0)
    added -= (in_font.get('result') or 0) - (in_font.get('original') or 0)
    return max(0, ((checks.get('actual_text_spans') or {}).get('result') or 0) - added)
