"""lib/evidence.py: what the automated checks found for each of the accessibility evaluation's checks (lib/release.py
CHECKLIST), for the Read Scorecard in the report and the evaluation page.

    ev = evidence(rec, glance)                     # {check key: {label, text, pages, section, none, value}}

Worked out from record.json each time a page is drawn: never stored, never a suggestion, and it selects nothing. What a
person recorded stays in release/checks.json (lib/release.py, which never imports this file).

label is one of LABELS, in the words of the contrast check (lib/contrast.py):
    Passed              an automated check looked at this and found nothing wrong
    Found               something was counted, or only part of it was checked: neither a pass nor a problem
    None Found          the check ran and the book has none
    Requires a Person   something a person has to look at
    Not Checked         no automated check looks at this, or this version has no result: never a pass
text says why, in one or two sentences. pages: the PDF pages it is about. section: the anchor in the report it points to
('' without one). none: the record shows the book has none of what the check asks about, which is the only case where
"Not Applicable" may be offered in one step (never for formulas: most equations carry no tag, #227). value: the title and the language themselves, on the checks that ask for them.

Fail closed: a result the record does not have is never read as zero or as a pass. A sentence says only what its results
show, "Passed" needs all of them, and a check that cannot be worked out reads "Not Checked" without stopping the others."""

import json, os, re, sys
from lib import contrast, glance as G, langtag, ocrpages as OP, release as REL, structrows, verarules

PASSED, FOUND, NONE_FOUND, PERSON, NOT_CHECKED = LABELS = (
    'Passed',
    'Found',
    'None Found',
    'Requires a Person',
    'Not Checked',
)
DEFERRED = 'other-h'  # the heading of "Deferred" in the report (report_html.py)
many = contrast.many

# CHECKLIST's `found` kinds: the tag that is counted, its name, and the words that show a deferral is about it. What the AI
# deferred is not tagged, so no tag does not mean the book has none: a book can have eight tables left as plain text.
KINDS = {
    'figures': (
        'Figure',
        'figure',
        r'\b(figures?|images?|pictures?|illustrations?|photos?|photographs?|drawings?|diagrams?|charts?|graphs?|maps?)\b',
    ),
    'tables': ('Table', 'table', r'\btables?\b(?! of contents)|\btabular\b'),
    'links': ('Link', 'link', r'\b(hyper)?links?\b|\burls?\b|\bweb address'),
    'lists': ('L', 'list', r'\b(sub)?lists?\b'),
    'formulas': ('Formula', 'formula', r'\b(formula|equation|math)'),
}


def _d(x, *ks):
    for k in ks:
        x = x.get(k) if isinstance(x, dict) else None
    return x


def _n(x):
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def _l(x):
    return x if isinstance(x, list) else None


def _pages(xs):
    return sorted({x['page'] for x in xs or [] if isinstance(x, dict) and isinstance(x.get('page'), int)})


def _be(n, one, more):
    return one if n == 1 else more


# ------------------------------------------------------------------ what the book has
def count(rec, kind):
    """How many the PDF has of one of CHECKLIST's `found` kinds, or None when the record can't say (never 0)."""
    if kind == 'ocr_pages':  # the pages the app added OCR text to
        got = _d(rec, 'intake', 'ocr', 'pages_with_ocr_text')
        if got:
            return len(got)
        return (
            0 if _d(rec, 'intake', 'status') == 'done' and not own_ocr(rec) else None
        )  # intake left out: nobody looked
    types = _d(rec, 'verify', 'tree', 'types')
    return _n(types.get(KINDS[kind][0], 0)) if isinstance(types, dict) else None


def ocr_unsettled(rec):
    """B1.1: the scanned pages whose text from character recognition was not kept, and those where a person had it put back: while a book has one, nothing
    says that OCR doesn't apply to it, however few pages have such text."""
    put = _d(rec, 'apply', 'restored_text')
    return sorted({*OP.dropped(_d(rec, 'intake')), *_pages(_l(_d(put, 'pages'))), *_pages(_l(_d(put, 'refused')))})


def own_ocr(rec):
    """The PDF came with OCR text of its own (intake tests such a layer; it does not count its pages)."""
    return bool(_d(rec, 'intake', 'ocr_layer_test'))


# A deferral that opens with the contents page ("On the contents page …"). Wider than structrows.OPENS_CONTENTS, which decides the
# report's notes and counts, so the two stay apart. ALSO: it goes on to headings, so it is not about the contents only: it names them after
# "and", "or" or a new sentence, says something is not tagged as a heading, or has a sentence that opens with chapter titles.
CONTENTS = re.compile(r'^\W*(?:on\s+)?(?:the\s+)?(?:table\s+of\s+)?contents\b(?!\s+headings?\b)', re.I)
ALSO = re.compile(
    r'(?:\b(?:and|or)\b|[.;])[^,]*\bheadings?\b|\bnot\s+(?:tagged|marked)\s+as\s+(?:an?\s+)?headings?\b'
    r'|[.;]\s+(?:the\s+)?(?:chapter|section|part)\s+(?:titles?|labels?|numbers?|openers?)\b',
    re.I,
)
HEADING = re.compile(r'(?<!column )(?<!row )(?<!table )(?<!running )\bheadings?\b', re.I)
# a contents page whose entries are not links: what it lacks, not a link the book has ("no link tags" can be a link that isn't tagged)
UNLINKED = re.compile(
    r'\bno\s+(?:(?:[\w-]+\s+){1,3}(?:or|and)\s+)?(?:any\s+|working\s+|internal\s+)?links?\b(?!\s+(?:go|goes|point|points|lead|leads|work|works|open|opens|match|matches|reach|reaches|tags?)\b)'
    r'|\bwithout\s+(?:any\s+|working\s+)?links?\b(?!\s+tags?\b)|\b(?:do|does|are|is)\s+not\s+(?:(?:have|carry|contain|include)\s+(?:any\s+|working\s+)?)?links?\b(?!\s+tags?\b)',
    re.I,
)


def contents_only(d):
    """True for an AI deferral about the contents page and nothing else, by the words it opens with."""
    what = str(_d(d, 'what') or '')
    return bool(CONTENTS.match(what)) and not ALSO.search(what)


def deferred_text(rec, unlinked=True):
    """What the report lists as deferred: by the AI, with its note to the reviewer, and by the executor, with the changes it
    refused or could not make (a table it could not tag). None when the record has nothing from the AI to read.
    unlinked=False leaves out a contents deferral's words that its entries have no links; the rest of it stays."""
    wo = _d(rec, 'workorder')
    if not isinstance(wo, dict) or not ('deferrals' in wo or 'notes_for_reviewer' in wo):
        return None

    def words(d, *ks):
        return ' '.join(str(d.get(k) or '') for k in ks) if isinstance(d, dict) else str(d)

    ds = [
        words(d, 'topic', 'what', 'why')
        if unlinked or not contents_only(d)
        else UNLINKED.sub('', words(d, 'topic', 'what', 'why'))
        for d in _l(wo.get('deferrals')) or []
    ]
    # an operation's name joins its words with "_" ("fix_tables"); an error's text is Python's ("list index out of range"), so it is not read
    refused = [
        words(x, 'op', *ks).replace('_', ' ')
        for name, ks in (('rejected', ('why',)), ('failed', ('args',)))
        for x in _l(_d(rec, 'apply', name)) or []
    ]
    return '\n'.join(
        ds
        + [str(wo.get('notes_for_reviewer') or '')]
        + [str(x) for x in _l(_d(rec, 'apply', 'deferred')) or []]
        + refused
    )


FLATTENED = re.compile(
    r'(?:flatten: false|one-item) (list|table) → paragraph'
)  # apply.py's count of each kind it turned into paragraphs


def flattened(rec, kind):
    """How many tables or lists of the original this version turned into paragraphs: no longer tagged, and a decision to look at."""
    done = _d(rec, 'apply', 'applied')
    return (
        sum(_n(n) or 0 for k, n in done.items() if (m := FLATTENED.match(k)) and m.group(1) == KINDS[kind][1])
        if isinstance(done, dict) and kind in KINDS
        else 0
    )


def mentioned(rec, kind):
    """True when the report mentions this kind among what was deferred; None when the record has no deferrals to read.
    A match of words: a false one costs the evaluator one selection, a missed one would record a wrong result."""
    t = deferred_text(rec, kind != 'links')
    return None if t is None else bool(re.search(KINDS[kind][2], t, re.I))


def equation_pages(rec):
    """The pages where verify.py found numbered equations (lib/equations.py, #227), or None when this version was made before that check."""
    found = _l(_d(rec, 'verify', 'structure_rules', 'equations'))
    return None if found is None else _pages(found)


def font_pages(rec):
    """The other pages that use a math font (#227), or None when this version was made before that check."""
    found = _l(_d(rec, 'verify', 'structure_rules', 'math_fonts'))
    return None if found is None else sorted({p for p in found if isinstance(p, int)} - set(equation_pages(rec) or ()))


def nothing_found(rec, kind):
    """True only when the record shows there is none. Anything it can't show is False."""
    return (
        count(rec, kind) == 0
        and not (kind == 'ocr_pages' and ocr_unsettled(rec))
        and not flattened(rec, kind)
        and (kind == 'ocr_pages' or mentioned(rec, kind) is False)
        and not (kind == 'formulas' and (equation_pages(rec) or font_pages(rec)))
    )


# ------------------------------------------------------------------ one function per check: (label, text[, pages[, section]])
def _vera(rec, g):
    a, b = (_n(_d(rec, 'verapdf', when, 'totals', 'wcag_failed_rules')) for when in ('after', 'before'))
    if a is None:
        return NOT_CHECKED, 'veraPDF, the automated WCAG check, has no result for this version.'
    vb, va = _d(rec, 'verapdf', 'before'), _d(rec, 'verapdf', 'after')
    was = (
        f' {many(b, "rule")} failed {verarules.given(rec).removeprefix("there ")}.'
        if b and verarules.comparable(vb, va)
        else ''
    )
    line_ = verarules.not_checked(va, contrast.of(rec) is not None)
    rest = f' {line_}' if line_ else ''
    if a:
        return (
            PERSON,
            f'{many(a, "WCAG rule")} {_be(a, "fails", "fail")} in veraPDF, the automated WCAG check.{was}{rest}',
        )
    return PASSED, f'No WCAG rule fails in veraPDF, the automated WCAG check.{was}{rest}'


def _title(rec, g, lang=True):
    doc = _d(rec, 'verify', 'doc')
    if not isinstance(doc, dict) or 'title' not in doc:
        return NOT_CHECKED, 'This version has no result for the title.'
    bad, good, gaps = [], [], []
    if not doc['title']:
        bad.append('The title is not set.')
    else:
        shown, generic = doc.get('DisplayDocTitle'), _d(rec, 'verify', 'wcag', 'title_generic')
        if generic:
            bad.append('The title looks like a file name.')
        if shown is False:
            bad.append('The window shows the file name, not the title.')
        good.append('The title is set and shown in the window.' if shown else 'The title is set.')
        if shown is None:
            gaps.append('Whether the window shows it was not checked.')
        if generic is None:
            gaps.append('Whether it looks like a file name was not checked.')
    if lang:
        if doc.get('lang'):
            good.append(f'Document language: {langtag.name(doc["lang"]) or "a language the app has no name for"}.')
        elif 'lang' in doc:
            bad.append('The document language is not set.')
        else:
            gaps.append('The document language was not checked.')
    return (PERSON, ' '.join(bad + gaps)) if bad else (FOUND, ' '.join(good + gaps))


def _safety(rec, g):
    want = [label for _, label in G.SAFETY]
    xs = [s for s in _l(_d(g, 'safety')) or [] if isinstance(s, dict) and s.get('what') in want]
    if not xs:
        return NOT_CHECKED, 'This version has no result for the safety checks.'
    bad = [s for s in xs if not s.get('ok')]
    old = [s for s in bad if s.get('state') == 'not checked']
    bad = [s for s in bad if s not in old]
    if bad:
        return PERSON, f'{len(bad)} of the {len(want)} safety checks {_be(len(bad), "requires", "require")} a person.'
    limit = ' They do not compare headings, lists or tables with the printed page.'
    left = len(want) - len(xs) + len(old)
    if left:
        return (
            FOUND,
            f'{len(xs) - len(old)} of the {len(want)} safety checks passed. {many(left, "check")} {_be(left, "was", "were")} not made on this version.{limit}',
        )
    return PASSED, f'The {len(want)} safety checks passed.{limit}'


def _colour(rec, g):
    return NOT_CHECKED, 'No automated check looks for meaning given by color alone.'


def _contrast(rec, g):
    c = contrast.evidence(rec)
    return c['label'], c['text'], c['pages'], c['section']


def _images(rec, g):
    ocr = _d(rec, 'intake', 'ocr')
    ps = sorted(set(_d(ocr, 'pages_with_ocr_text') or []) | set(_d(ocr, 'image_pages_without_text') or []))
    said = ([f'{many(len(ps), "scanned or picture-only page")}.'] if ps else []) + (
        ['The original has scanned pages with OCR text of their own.'] if own_ocr(rec) else []
    )
    if said:
        return FOUND, ' '.join(said + ['Pictures of text on other pages are not checked.']), ps
    return NOT_CHECKED, 'No automated check looks for images of text.'


def _needs_person(rec, g):
    n = _n(_d(g, 'needs_person', 'total'))
    if n is None:
        return NOT_CHECKED, 'This version has no count of the items that need a person.'
    if not n:
        return NONE_FOUND, 'The report lists nothing for a person to look at.'
    return PERSON, f'The report lists {many(n, "item")} for a person to look at.', [], DEFERRED


def _languages(rec, g):
    la, st = _d(rec, 'verify', 'language'), _d(rec, 'language_status')
    if not isinstance(la, dict) or _n(la.get('mismatches')) is None:
        return NOT_CHECKED, 'This version was made before language tags were checked.'
    if la['mismatches']:
        return (
            PERSON,
            f'{many(la["mismatches"], "language tag")} {_be(la["mismatches"], "does", "do")} not match the text.',
        )
    state, waiting = _d(st, 'state'), _d(st, 'candidates')
    held, lost = (
        _n(_d(st, 'held_back', 'count')),
        _n(_d(st, 'unplaced', 'count')),
    )  # lost: words it could not put under one tag
    why = (
        f'{many(held, "word form")} {_be(held, "was", "were")} not sent to the language step'
        if held
        else None
        if state == 'decided' or waiting == 0
        else G.LANG_NOT_DONE.get(state, 'this version does not say whether other languages were looked for')
    )
    untagged = f' {many(lost, "word")} that may be in another language could not be tagged.' if lost else ''
    by = {}
    for k, v in (la.get('by_language') or {}).items():
        by[langtag.name(k) or 'Other'] = by.get(langtag.name(k) or 'Other', 0) + v
    if la.get('haw_elements'):
        by['Hawaiian'] = by.get('Hawaiian', 0) + la['haw_elements']
    if by:
        top = sorted(by.items(), key=lambda x: (-x[1], x[0]))
        return FOUND, (
            'Tagged: '
            + ', '.join(f'{k} ({v:,})' for k, v in top[:4])
            + (f' and {many(len(top) - 4, "more language")}' if len(top) > 4 else '')
            + '.'
            + (f' Other passages may not be tagged: {why}.' if why else '')
            + untagged
        )
    if why:
        return NOT_CHECKED, f'No passages are tagged: {why}.{untagged}'
    if lost:
        return (
            PERSON,
            f'No passages are tagged.{untagged}',
            sorted({p for f in _l(_d(st, 'unplaced', 'forms')) or [] for p in _l(_d(f, 'pages')) or [] if _n(p)}),
        )
    if waiting != 0:
        return NONE_FOUND, 'The language step ran and tagged no passages.'
    return NONE_FOUND, 'The automated check found no words in another language.' + (
        ' Only the text in the PDF was checked, and character recognition (OCR) may have misread it.'
        if count(rec, 'ocr_pages') or own_ocr(rec)
        else ''
    )


def heading_deferrals(rec):
    """What the AI left for a person about headings: its deferrals under "Headings and Contents", except those only about the
    contents page. A deferral with no topic (an older run) counts when it names headings."""
    return [
        d
        for d in _l(_d(rec, 'workorder', 'deferrals')) or []
        if isinstance(d, dict)
        and not contents_only(d)
        and (d['topic'] == 'Headings and Contents' if d.get('topic') else HEADING.search(str(d.get('what') or '')))
    ]


def _headings(rec, g):
    c, w, sk = (
        _d(rec, 'verify', 'headings', 'counts'),
        _d(rec, 'verify', 'wcag', 'headings'),
        _l(_d(rec, 'verify', 'headings', 'skipped_levels')),
    )
    if not isinstance(c, dict):
        return NOT_CHECKED, 'This version has no count of headings.'
    n = sum(c.values())
    top = _n(c.get('H1', 0))
    left = heading_deferrals(rec)
    more = f' The AI left {many(len(left), "decision")} about headings for a person. Check "Deferred."' if left else ''
    at = {p for d in left for p in structrows._cited(d)}
    to = [DEFERRED] if left else []
    if not n:
        return PERSON, f'No headings are tagged.{more}', sorted(at), *to
    tests = (('empty', 'empty'), ('long', 'very long'), ('repeated', 'repeated in a row'))
    bad = [f'{len(_d(w, k)):,} {t}' for k, t in tests if _d(w, k)] + ([many(len(sk), 'skipped level')] if sk else [])
    one = (
        ''
        if top == 1
        else f' {"None is" if not top else f"{top:,} are"} at the top level (H1), where only the title belongs.'
    )
    if bad or one or left:
        return (
            PERSON,
            f'{many(n, "heading")}{": " + ", ".join(bad) if bad else ""}.{one}{more}',
            sorted(at | set(_pages([x for k, _ in tests for x in _l(_d(w, k)) or []]))),
            *to,
        )
    if sk is None or any(_l(_d(w, k)) is None for k, _ in tests):
        return (
            FOUND,
            f'{many(n, "heading")}. Whether any is empty, very long, repeated or skips a level was not fully checked.',
        )
    return (
        PASSED,
        f'{many(n, "heading")}. None is empty, very long or repeated in a row, no level is skipped, and one heading is at the top level (H1).',
    )


def _order(rec, g):
    ro = _d(rec, 'verify', 'wcag', 'reading_order')
    n, jumps, moved = (
        _n(_d(ro, 'pages_checked')),
        _n(_d(ro, 'flagged_count')),
        _n(_d(rec, 'verify', 'wcag', 'section_order', 'new_count')),
    )
    if not n or jumps is None:
        return NOT_CHECKED, 'The reading order was not checked in this version.'
    up, across = (
        _pages(_l(ro.get('flagged'))),
        _pages(_l(ro.get('read_across'))),
    )  # verify.py's doubt list holds both: each page is said once
    across = [p for p in across if p not in up]
    doubt = sorted(
        {p for p in _l(_d(rec, 'verify', 'structure_rules', 'column_order', 'in_doubt')) or [] if _n(p)}
        - {*up, *across}
    )
    bad = (
        ([f'The reading order jumps back up a column on {many(jumps, "page")}.'] if jumps else [])
        + ([f'The text is read straight across the columns on {many(len(across), "page")}.'] if across else [])
        + ([f'The order of the columns could not be confirmed on {many(len(doubt), "page")}.'] if doubt else [])
        + ([f'{many(moved, "section")} {_be(moved, "is", "are")} read away from the printed place.'] if moved else [])
    )
    if bad:
        return (
            PERSON,
            ' '.join(bad),
            sorted(
                {
                    *up,
                    *across,
                    *doubt,
                    *_pages(
                        [x for x in _l(_d(rec, 'verify', 'wcag', 'section_order', 'flagged')) or [] if _d(x, 'new')]
                    ),
                }
            ),
        )
    say = f'No page of the {n:,} checked jumps back up a column.'
    if moved is None:
        return FOUND, f'{say} Whether any section moved was not checked.'
    return PASSED, f'{say} No section moved away from its printed place.'


def _ocr(rec):
    n = count(rec, 'ocr_pages')
    own = own_ocr(rec)
    said = (
        [f'{many(n, "page")} {_be(n, "has", "have")} text the app added from character recognition (OCR).'] if n else []
    ) + ([f'The original {"also " if n else ""}has scanned pages with OCR text of their own.'] if own else [])
    if odd := ocr_unsettled(rec):  # its text was not kept, or a person had it put back
        put = [p for p in odd if p in _pages(_l(_d(rec, 'apply', 'restored_text', 'pages')))]
        out = [p for p in odd if p not in put]
        said += (
            [
                f'{many(len(out), "scanned page")} {_be(len(out), "has", "have")} no text in this PDF, because the recognized text was not kept.'
            ]
            if out
            else []
        ) + ([f'The recognized text of {many(len(put), "scanned page")} was put back.'] if put else [])
    if said:
        return PERSON, ' '.join(said), sorted({*(_d(rec, 'intake', 'ocr', 'pages_with_ocr_text') or []), *odd})
    if n is None:
        return NOT_CHECKED, 'Whether any page has text from character recognition (OCR) was not recorded.'
    return NONE_FOUND, 'No pages have text from character recognition (OCR).'


def _equations(rec, ps, fonts):
    """Formulas on a version with numbered equations or math fonts: how many pages at least, and the pages. verify.py leaves out the
    equations whose Formula tag has a description, so each page listed has one that needs a person; so for the pages with a math font."""
    n = count(rec, 'formulas')
    at = f'at least {many(len(ps), "page")} with numbered equations'
    font = f'{many(len(fonts), "other page" if ps else "page")} that {_be(len(fonts), "uses", "use")} a math font'
    if ps:
        text = (
            f'{many(n, "formula")}. The automated check also found {at} that have no description.'
            if n
            else f'The automated check found {at}.'
        )
    else:
        text = (
            f'{many(n, "formula")}. The automated check also found {font}.'
            if n
            else f'The automated check found {font}.'
        )
    if ps and fonts:
        text += f' It also found {font}.'
    if fonts:
        text += ' Such a font usually means formulas.'
    if n == 0:
        text += ' No formulas are tagged.'
    ps = sorted({*ps, *fonts})
    return (PERSON, text, ps, DEFERRED) if mentioned(rec, 'formulas') else (PERSON, text, ps)


def _kind(rec, kind):
    if kind == 'ocr_pages':
        return _ocr(rec)
    eqs = equation_pages(rec) if kind == 'formulas' else None
    fonts = font_pages(rec) if kind == 'formulas' else None
    if eqs or fonts:
        return _equations(rec, eqs or [], fonts or [])
    n = count(rec, kind)
    one = KINDS[kind][1]
    w = _d(rec, 'verify', 'wcag')
    if n is None:
        return NOT_CHECKED, f'This version has no count of {one}s.'
    flat = flattened(rec, kind)
    turned = f' {many(flat, one)} from the original {_be(flat, "was", "were")} turned into paragraphs.' if flat else ''
    if not n:
        said = mentioned(rec, kind)
        if flat and said:
            return (
                PERSON,
                f'No {one}s are tagged.{turned} The report also mentions {one}s. Check "Deferred."',
                [],
                DEFERRED,
            )
        if flat:
            return PERSON, f'No {one}s are tagged.{turned}'
        if said:
            return (
                PERSON,
                f'No {one}s are tagged, but the report mentions {"math" if kind == "formulas" else one + "s"}. Check "Deferred."',
                [],
                DEFERRED,
            )
        if said is None:
            return NOT_CHECKED, f'No {one}s are tagged. Whether any were left for a person was not recorded.'
        if kind != 'formulas':
            return NONE_FOUND, f'No {one}s are tagged, and the report mentions none.'
        return NONE_FOUND, 'No formulas are tagged' + (
            '. No automated check looks for formulas that are not tagged.'
            if eqs is None
            else ', and no numbered equations were found. Equations without a number at the right are not looked for.'
            if fonts is None
            else ', and no numbered equations and no math fonts were found. Other formulas can be missed, and scanned pages have no fonts to check.'
        )
    if kind == 'figures':
        empty, odd = _n(_d(rec, 'verify', 'figures', 'generic_or_empty')), _n(_d(w, 'alt_text', 'flagged'))
        bad = max(empty or 0, odd or 0)  # the same figure can be in both counts
        if bad:
            return (
                PERSON,
                f'{bad:,} of {many(n, "figure")} {_be(bad, "has", "have")} missing, placeholder or repeated alt text.',
                _pages(_d(w, 'alt_text', 'examples')),
            )
        if empty is None and odd is None:
            return NOT_CHECKED, f'{many(n, "figure")}. The alt text was not checked in this version.'
        if empty is None or odd is None:
            return FOUND, f'{many(n, "figure")}. ' + (
                'Missing alt text was not checked.'
                if empty is None
                else 'None has placeholder alt text. Repeated alt text was not checked.'
            )
        return (
            PASSED,
            f'{many(n, "figure")}, {_be(n, "with", "all with")} alt text. Whether it is accurate is not checked.',
        )
    if kind == 'tables':
        bad = _l(_d(w, 'tables_without_header'))
        if bad is None:
            return NOT_CHECKED, f'{many(n, "table")}. Header cells were not checked in this version.{turned}'
        if bad:
            return (
                PERSON,
                f'{len(bad):,} of {many(n, "table")} {_be(len(bad), "has", "have")} no header cells.{turned}',
                _pages(bad),
            )
        return (
            PASSED,
            f'{many(n, "table")}, {_be(n, "with", "all with")} header cells. Whether they are the right ones is not checked.{turned}',
        )
    if kind == 'links':
        nc, gen = _n(_d(rec, 'verify', 'tree', 'annotations_without_Contents')), _l(_d(w, 'links_generic'))
        if nc or gen:
            bad = ([f'{nc:,} without a description'] if nc else []) + (
                [f'{len(gen):,} with unclear text'] if gen else []
            )
            return PERSON, f'{many(n, "link")}: {", ".join(bad)}.', _pages(gen)
        if nc is None and gen is None:
            return NOT_CHECKED, f'{many(n, "link")}. Their text and descriptions were not checked in this version.'
        if nc is None:
            return (
                FOUND,
                f'{many(n, "link")}. None has unclear text such as "click here." Descriptions were not checked.',
            )
        if gen is None:
            return (
                FOUND,
                f'{many(n, "link")}, {_be(n, "with", "all with")} a description. Unclear text was not checked.',
            )
        return (
            PASSED,
            f'{many(n, "link")}, {_be(n, "with", "all with")} a description. None has unclear text such as "click here."',
        )
    if kind == 'lists':
        return FOUND, f'{many(n, "list")}. How they are announced is not checked.{turned}'
    return FOUND, f'{many(n, "formula")}. Whether {_be(n, "it is", "they are")} read correctly is not checked.'


RULES = {
    'pac_wcag': _vera,
    'title_language': _title,
    'spot_check': _safety,
    'colour': _colour,
    'contrast': _contrast,
    'images_of_text': _images,
    'needs_person': _needs_person,
    'title_announced': lambda rec, g: _title(rec, g, False),
    'languages': _languages,
    'headings': _headings,
    'reading_order': _order,
}


def value(rec):
    """The title and the language themselves, so the evaluator can compare them with the book: {title, lang, language}."""
    doc = _d(rec, 'verify', 'doc') or {}
    lang = doc.get('lang') if isinstance(doc.get('lang'), str) else None
    return {'title': str(doc.get('title') or ''), 'lang': lang or '', 'language': langtag.name(lang) or ''}


def evidence(rec, glance=None):
    """{check key: {label, text, pages, section, none, value}} for every check of the evaluation. glance: the version's live
    glance (report_html.glance_of), so the counts are the page's own; without it, the one stored in the record."""
    rec = rec if isinstance(rec, dict) else {}
    g = glance if glance is not None else rec.get('glance')
    out = {}
    for sec in REL.SECTIONS:
        for x in REL.CHECKLIST[sec]:
            k, kind = x['key'], x.get('found')
            none = False
            try:
                got = _kind(rec, kind) if kind else RULES[k](rec, g)
                none = bool(kind) and nothing_found(rec, kind)
                val = value(rec) if k in ('title_language', 'title_announced') else None
            except Exception as e:  # one odd value in a record never stops the other checks
                print(f'evidence: {k}: {type(e).__name__}: {e}', file=sys.stderr)
                got, none, val = (NOT_CHECKED, 'What the automated check found could not be read.'), False, None
            label, text, pages, section = *got, *([], '')[len(got) - 2 :]
            out[k] = {
                'label': label,
                'text': text,
                'pages': list(pages),
                'section': section,
                'none': none,
                'value': val,
            }
    return out


def never_scanned(R, rec):
    """True for a PDF that came tagged, so intake counted no OCR pages, when the audit found no sign of a scan: no page is one image, and the
    program that made it is no OCR program (blind QA #15). A PDF with one whole-page image keeps "was not recorded": it may be a scan."""
    it = rec.get('intake') if isinstance(rec.get('intake'), dict) else {}
    if it.get('status') != 'skipped' or it.get('ocr') or it.get('ocr_layer_test'):
        return False
    for p in (('_audit', 'digest.json'), ('reviews', '_audit', 'digest.json')):
        try:
            tq = json.load(open(os.path.join(R, *p), encoding='utf-8')).get('text_quality')
        except (OSError, ValueError, AttributeError):
            continue
        return (
            isinstance(tq, dict) and tq.get('producer_says_ocr') is False and tq.get('pages_with_full_page_image') == 0
        )
    return False


def of_run(R, rec, g):
    """evidence(), with what only the run folder can say (never_scanned): the evaluation form and the report's scorecard say the same."""
    ev = evidence(rec, g)
    if (ev.get('ocr_pages') or {}).get('label') == NOT_CHECKED and never_scanned(R, rec):
        ev['ocr_pages'] = {
            **ev['ocr_pages'],
            'label': NONE_FOUND,
            'text': 'No page of this book has OCR text.',
            'none': True,
        }
    return ev
