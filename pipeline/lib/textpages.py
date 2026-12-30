"""textpages.py: scanned pages kept as pictures that look like plain text, offered to a person as one group (#227; checklist 8.1, WCAG 1.1.1).

Intake keeps a page's scan as a Figure when its image holds more than the OCR text explains. Some of those pages are only text. A person may say so
for the pages they ticked; the page's picture then stops being a Figure, and its text, which is in the tag tree already, is what a reader hears.
Nothing is hidden without that decision, and a page is offered only when its text can be read.

    offers(figures, text, intake, out_dir, source)   writes text_pages.json; called by audit.py. With the audit's open pages it also finds the
                                                     pages of tables and forms (lib/textclumps.py)
    to_reach(figures)                                the figures whose pages offers() needs in `text`
    reached(words, tagged)                           (words a screen reader reaches, all words, lines that look like a formula) of one page
    sha(offer)                                       one hash over what the person saw; the decision holds for it and no other
    still_text(reached_now, offer)                   '' or one sentence: the executor's second look, just before the picture is taken out
"""

import hashlib, json, os, re
from lib import scantables, tablereview, textclumps

VERSION, FILE = 1, 'text_pages.json'
WORDS_MIN, SHARE = (
    12,
    0.9,
)  # fewer words than this are no page of text; the share of its words that must be in the tag tree
FORMULA_LINES = (
    2  # this many lines with one letter before "=" ("k = 3 m") make a page of formulas, and formulas go to a person
)
PLAIN = 'almost nothing but lines of text is printed on it'
WITH_LINES = 'almost nothing but text and ruled lines is printed on it'
TABLE_THERE = 'This page holds a table. As text, the table is read as running text until the table is built as well.'
FORMULA = re.compile(r'(?:^|[\s(\[+\-−*/|])[^\W\d_](?: ?\d)?[\'’′]? ?[=≥≤≠≈] ?\S')


def formula_lines(words):
    """How many of the page's lines look like a formula. What stands in parentheses doesn't count: "(N = 5)" is how tables and sentences give a number of cases. A rare or badly read formula is missed: no sign of one isn't proof."""
    return (
        sum(
            bool(FORMULA.search(re.sub(r'\([^()]*\)', ' ', ' '.join(w[4] for w in q['w']))))
            for q in scantables.lines_of(words)[0]
        )
        if words
        else 0
    )


def reached(words, tagged):
    """words: scantables.page_words() of the page. tagged: the (stream, MCID) runs that belong to an element other than a Figure."""
    return sum(bool(w[5]) and w[5] <= tagged for w in words), len(words), formula_lines(words)


def to_reach(figures):
    return [f for f in figures if f.get('looks_like_text')] + textclumps.figures_to_look_at(figures)


def offers(figures, text, intake, out_dir, source, pages=None):
    """figures: the digest's. text: {page: reached() of it}. Every page scan marked looks_like_text is offered or named with a reason.
    pages: the audit's open pages. With them the other page scans are looked at too, and one that holds only text, tables and forms is offered when
    nothing speaks against it. When something does, it isn't named here: it stays in the list of pictures, where it stands today."""
    side = tablereview.directions(intake)
    out = {'version': VERSION, 'source_sha256': source, 'offers': [], 'not_offered': []}
    formed = textclumps.pages_of_text(figures, pages, out_dir) if pages is not None else {}
    for f in figures:
        seen = formed.get(f['obj'])
        if not f.get('looks_like_text') and seen is None:
            continue
        p = f['page']
        got, whole, formulas = (*text.get(p, (0, 0)), 0)[:3]
        why = (
            'the direction of its print was not checked'
            if side is None
            else side[p]
            if p in side
            else 'a person kept it as a picture'
            if (f.get('kept_by_picture_test') or {}).get('reason')
            else 'it already has a description'
            if f.get('alt') or f.get('actual_text')
            else 'it holds more than one picture'
            if f.get('photographs') or not f.get('single_run')
            else 'none of its text can be read by a screen reader'
            if not got
            else 'too few of its words can be read by a screen reader'
            if got < WORDS_MIN or got < SHARE * whole
            else 'some of its lines look like formulas'
            if formulas >= FORMULA_LINES
            else 'its picture could not be drawn'
            if not f.get('image')
            else ''
        )
        if why and seen is not None:
            continue
        if why:
            out['not_offered'].append({'obj': f['obj'], 'page': p, 'why': why})
            continue
        crop = os.path.join(out_dir, f['image'])
        out['offers'].append(
            {
                'obj': f['obj'],
                'page': p,
                'label': f.get('label'),
                'crop': f['image'],
                'crop_sha256': hashlib.sha256(open(crop, 'rb').read()).hexdigest(),
                'text_words': got,
                'source': source,
                'why': PLAIN if seen is None else WITH_LINES,
                **({'text_note': TABLE_THERE} if seen is not None and seen.tables else {}),
            }
        )
    if out['offers'] or out['not_offered']:
        json.dump(out, open(os.path.join(out_dir, FILE), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return out


def sha(offer):
    return hashlib.sha256(
        json.dumps(offer, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    ).hexdigest()


def still_text(reached_now, offer):
    """reached_now: the first number of reached() on the page as it is now."""
    if reached_now >= max(1 if offer.get('restored') else WORDS_MIN, SHARE * offer['text_words']):
        return ''  # restored: a person asked for this page's text (lib/prepinput.py), which may be a title of 4 words
    return f'Only {reached_now} of the {offer["text_words"]} words on this page can still be read by a screen reader, so its picture was kept.'
