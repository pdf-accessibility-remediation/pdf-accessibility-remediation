"""ocrpages.py (#227): which pages an approval of the OCR text is for, in one place (lib/glance.py, lib/plainwhy.py, review/ocr.py, review/ocrcover.py,
the run page, review_ocr.py).

    required(intake)     the pages whose OCR text requires a person's approval
    approved(v)          the pages the recorded verdict approves; None: every page
    left(intake)         the required pages without an approval yet, once a verdict names pages
    waiting(intake)      the pages without an approval now, with a verdict or without one
    undecided(intake)    the pages intake left without text that no person has looked at yet: no verdict answers these (B1.1)

An approval with an empty "Pages" field is for every page. One that names pages is for those only, and the ones recorded before it still count for
theirs: they stay in the new verdict's `earlier`, newest first, each with who gave it and the pages it still stands for. A page belongs to one part
only, the last one that named it. A verdict recorded before `earlier` existed counts for its own pages: nothing is added up from its history."""

import re

try:
    from . import intakerows
except ImportError:
    import intakerows

APPROVED, SENT = 'approved', 'sent to a language reader'

# B1.1: a page whose OCR text intake did not keep (ocr.image_pages_without_text) needs a decision of its own, recorded page by page in
# review.no_text_pages. An approval of the OCR text is about text that is there, so it answers none of them: not one with an empty "Pages" field, nor one for
# every page. Each decision: {choice, picture, heading, reviewer, recorded, …}. PICTURE: the page shows no text a reader needs. TEXT: the saved text goes back on
# the page (lib/prepinput.py), and then needs the approval any OCR text needs; picture says what is heard of the page's image beside it, heading the level the
# text is read as (none: paragraphs). REPAIR: the page shows text that OCR could not read, so a person adds it by hand; it stays open until an edited copy has it.
DECISIONS, DECISIONS_WERE = 'no_text_pages', 'no_text_history'
PICTURE, TEXT, REPAIR = CHOICES = ('picture_only', 'text', 'repair')
ONLY_TEXT, MORE = 'only_text', 'more'
KEPT = (
    'verdict',
    'reviewer',
    'date',
    'recorded',
    'pages',
    'to',
    'reason',
    'reads',
    'via',
    'session',
    'checked_on',
)  # what a part keeps of its verdict


def listed(s):
    """ "1-5, 9" -> {1, 2, 3, 4, 5, 9}; None for an empty one, which means every page. Text that names no page approves none: never every page."""
    if not str(s or '').strip():
        return None
    out = set()
    for p in re.sub(r'\s', '', str(s)).replace('–', '-').split(','):
        if re.fullmatch(r'\d+(?:-\d+)?', p):
            a, b = int(p.split('-')[0]), int(p.split('-')[-1])
            out |= set(range(a, min(b, a + 20000) + 1))
    return out


def span(ps):
    """[1, 2, 3, 9] -> "1-3, 9": as the "Pages" field takes it."""
    out = []
    for p in sorted(set(ps)):
        if out and out[-1][1] == p - 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return ', '.join(f'{a}' if a == b else f'{a}-{b}' for a, b in out)


def named(s):
    """ "page 3" or "pages 1-3, 9", from the "Pages" field."""
    return f'{"page" if str(s).strip().isdigit() else "pages"} {s}'


def still(ps):
    """ "PDF 6-10 still require approval": the sentence every place uses."""
    return f'PDF {span(ps)} still {"requires" if len(set(ps)) == 1 else "require"} approval'


def _nums(ps):
    return {p for p in ps or [] if isinstance(p, int) and not isinstance(p, bool)}


def dropped(intake):
    """The pages whose OCR text intake did not keep, in order."""
    return sorted(_nums(((intake or {}).get('ocr') or {}).get('image_pages_without_text')))


def decisions(intake):
    """{page: its decision} for those pages; a decision that says nothing known is none."""
    d = ((intake or {}).get('review') or {}).get(DECISIONS)
    d = d if isinstance(d, dict) else {}
    return {
        p: d[str(p)] for p in dropped(intake) if isinstance(d.get(str(p)), dict) and d[str(p)].get('choice') in CHOICES
    }


def with_choice(intake, choice):
    return [p for p, d in decisions(intake).items() if d['choice'] == choice]


def undecided(intake):
    had = decisions(intake)
    return [p for p in dropped(intake) if p not in had]


def no_text_words(intake):
    """What the pages without text still wait for, as parts of a sentence; [] when nothing."""
    a, b = undecided(intake), with_choice(intake, REPAIR)
    return (
        [
            f'PDF {span(a)} {"has" if len(a) == 1 else "have"} no OCR text and still {"needs" if len(a) == 1 else "need"} a decision'
        ]
        if a
        else []
    ) + (
        [f'the text on PDF {span(b)} is missing from this PDF: add it by hand, then upload the edited copy']
        if b
        else []
    )


def required(intake):
    """The pages whose OCR text requires approval: where intake added it, where a person corrected it, and of a layer the test flagged every page that
    has the layer, because the doubt is about the layer and not about the sample (intake's `layer_pages`; an intake without it whose test looked at pages that
    triage counts as text: those pages of the book too). With any of these, the pages intake marked for a person as well. A layer flagged only for some pages (Chinese, Japanese or Korean text
    it lacks, or that a person kept) requires those. A page without OCR text requires nothing, until a person asks for the text intake took off it."""
    it = intake or {}
    ol = it.get('ocr_layer_test') or {}
    num = lambda ps: {p for p in ps or [] if isinstance(p, int) and not isinstance(p, bool)}
    out = num((it.get('ocr') or {}).get('pages_with_ocr_text'))
    own = num((ol.get('cjk_kept') or {}).get('pages'))
    on = ol.get('cjk_on_images')
    own |= num(on.get('pages') if isinstance(on, dict) else on if isinstance(on, list) else None)
    whole = (
        ol.get('verdict') in ('doubtful', 'unusable', 'not enough pages scored')
        or bool(ol.get('diacritics'))
        or bool(on)
        and not own
    )
    if whole:
        kinds = (it.get('triage') or {}).get('pages') or {}
        tested = num(p.get('page') for p in ol.get('pages') or [] if isinstance(p, dict))
        layer = num(ol.get('layer_pages')) or num(kinds.get('ocr-layer'))
        own |= layer | tested | (num(kinds.get('text')) if tested - layer else set())
    own |= num((it.get('taken_over') or {}).get('pages'))  # #224: an edited copy (review/editedocr.py)
    if whole and not own:
        own = set(
            range(1, ((it.get('original') or {}).get('pages') or 0) + 1)
        )  # no list of its pages: all of them, never none
    out |= own | set(
        with_choice(it, TEXT)
    )  # before the test below: in a book where every scan was left without text, these are the only ones
    return (
        out
        | num(intakerows.page_notes(it))
        | num(c.get('page') for c in (it.get('review') or {}).get('ocr_corrections') or [] if isinstance(c, dict))
        if out
        else out
    )


def verdict_of(intake):
    v = ((intake or {}).get('review') or {}).get('ocr_text_approved')
    return v if isinstance(v, dict) else None


def parts(v):
    """The verdict and the earlier ones that still count for some pages, newest first."""
    return [v] + [x for x in v.get('earlier') or [] if isinstance(x, dict)] if isinstance(v, dict) else []


def approved(v, ok=None):
    """The pages the verdict's approvals stand for; None: every page. ok: only the parts it says yes to."""
    out = set()
    for x in parts(v):
        if x.get('verdict') != APPROVED or ok and not ok(x):
            continue
        ps = listed(x.get('pages'))
        if ps is None:
            return None
        out |= ps
    return out


def standing(v):
    """Some page has an approval in this verdict, its own or an earlier one's."""
    a = approved(v)
    return a is None or bool(a)


def left(intake, v=None):
    """The required pages no approval stands for, and any page a "not approved" or "sent" still names, once a verdict names pages; [] with no verdict
    and with one for every page, whatever it says."""
    v = v or verdict_of(intake)
    a = approved(v)
    return (
        [] if a is None or not a and not (v or {}).get('pages') else sorted((required(intake) | set(answered(v))) - a)
    )


def ended(rv):
    """The approval a reset ended, whole, from the history; None when it isn't there."""
    at = ((rv.get('ocr_text_reset') or {}).get('approved') or {}).get('recorded')
    return next(
        (
            h
            for h in (rv.get('history') or [])[::-1]
            if isinstance(h, dict) and h.get('verdict') == APPROVED and h.get('recorded') == at
        ),
        None,
    )


def waiting(intake):
    """Every page without an approval now. Once a later change ended the approval: the changed pages, and those it never named."""
    rv = (intake or {}).get('review') or {}
    v = verdict_of(intake)
    if v:
        return left(intake) if v.get('pages') or standing(v) else sorted(required(intake))
    r = rv.get('ocr_text_reset')
    was = ended(rv) if isinstance(r, dict) else None
    if not was:
        return sorted(required(intake))
    return sorted({p for p in [*(r.get('pages') or []), r.get('page')] if isinstance(p, int)} | set(left(intake, was)))


def together(xs, *more):
    """[(part, its pages)] in page order, one person's same verdicts of one day as one. more: other fields that keep two of them apart."""
    out = {}
    for x, ps in xs:
        out.setdefault(repr([x.get(k) or None for k in ('verdict', 'reviewer', 'date', 'to', *more)]), (x, set()))[
            1
        ].update(ps)
    return sorted((x for x in out.values() if x[1]), key=lambda x: min(x[1]))


def answered(v):
    """{page: its part} of the pages a "not approved" or "sent to a language reader" names: they are said with that verdict."""
    return {p: x for x in reversed(parts(v)) if x.get('verdict') != APPROVED for p in listed(x.get('pages')) or ()}


def part(v, pages):
    """What a new verdict keeps of this one, for these pages."""
    return {**{k: v[k] for k in KEPT if v.get(k)}, 'pages': span(pages)}
