"""workorder_check.py: the checks every work order goes through before apply.py sees it.

decide.py runs them on the model's reply; review_workorder.py runs the same checks on a work order a person has
reviewed, so an edit is held to the same rules as the AI's decision.

    dropped = check(wo, digest, not_sent, words_sent, order=None, tables=None)
    dropped = check_language_parts(wo, pages, places=None)     (also run by check(); #118, language tagging)

wo is changed in place: items that fail are removed and listed in `dropped` as {where, item, why}.
not_sent: figure objs (and "page N" for page figures) whose image was not sent to the model.
words_sent: ids of the OCR word forms whose word sheet was sent.
order: the audit's full reading order (fulltext.json's reading_order), for the section-move rule; without it the
digest's reading_order lines are used. A move is kept only when the audit finds a section read out of place
(lib/readorder.py) inside its pages, or at the page it lands before (of two swapped sections, either may be the one
flagged): a move the audit gives no reason for only re-nests a section or leaves it where it is.
tables: the audit's table layout (fulltext.json's table_layout, #82): each `tables` reading is tried on its table's cells
with lib/tablegrid.py, and one that doesn't fit is dropped with the refusal's sentence, and its `code` and `row` (from 0)
beside it, as apply.py would have rejected it. Without it (a run audited before #82) a reading is checked as before.
"""

import json, re, unicodedata
from collections.abc import Callable, Collection
from typing import Any
from lib import joinheads, labeljoin, readorder, langtag, langreq, ocrwords, tablegrid, latefig
from lib import topics

ALLOWED = {'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'P', 'Span', 'Caption', 'Note', 'Div', 'Figure'}
# Standard structure types (PDF 1.7 / PDF 2.0), for apply.py too: a style with one of these names is used through the whole
# book, so it never picks out the contents entries by itself
STANDARD_TYPES = {
    'Document',
    'DocumentFragment',
    'Part',
    'Art',
    'Sect',
    'Div',
    'Aside',
    'BlockQuote',
    'Caption',
    'TOC',
    'TOCI',
    'Index',
    'NonStruct',
    'Private',
    'H',
    'H1',
    'H2',
    'H3',
    'H4',
    'H5',
    'H6',
    'P',
    'L',
    'LI',
    'Lbl',
    'LBody',
    'Table',
    'TR',
    'TH',
    'TD',
    'THead',
    'TBody',
    'TFoot',
    'Span',
    'Quote',
    'Note',
    'Reference',
    'BibEntry',
    'Code',
    'Link',
    'Annot',
    'Ruby',
    'RB',
    'RT',
    'RP',
    'Warichu',
    'WT',
    'WP',
    'Figure',
    'Formula',
    'Form',
    'Title',
    'FENote',
    'Sub',
    'Em',
    'Strong',
}
KNOWN = {
    'schema',
    'sections',
    'artifacts',
    'document',
    'rolemap',
    'merges',
    'join',
    'actual_text',
    'retype',
    'headings_kept',
    'flatten',
    'alt',
    'move_to_document_start',
    'captions',
    'lists',
    'toc',
    'notes',
    'language',
    'links',
    'move_section',
    'fix_figure_order',
    'remove_empty_containers',
    'deferrals',
    'notes_for_reviewer',
    'adopt_orphans',
    'page_figures',
    'keep_lists',
    'ocr_words',
    'ocr_places',
    'tables',
    'page_readings',
    'language_parts',
}
META = {'source', 'decided_by', 'reviewed_by'}  # written by the pipeline, not by the model: never checked or dropped
PERSON = {
    'tables_from_scans',
    'text_pages',
    'rule_headings',
    'keep_lines',
    'page_numbers',
    'heading_groups',
    'figures_stay',
    'figure_review',
    'move_text',
    'restore_hidden_lines',
    labeljoin.KEY,
}  # #227: only a person decides these, on the review page (review/approvals.py, lib/ruleheads.py, lib/keeplines.py, lib/morenumbers.py, lib/headgroups.py, review/core.py decide_figures, lib/restoreline.py, lib/labeljoin.py). In the AI's order they are unknown keys
AT_THE_TOP = (
    'keep_lines',
    'page_numbers',
    labeljoin.KEY,
)  # #227: the AI keeps no hidden line and no label apart, and approves no page numbers; a person's stand at the top, never inside `artifacts`

JUNK = set("il1jtfrz;:'./|_~()¢£")  # what OCR turns unknown letters into: ñ → "ii", ṇ → "l;l" / "lJ" / "t:J."


def skeleton(t):
    return ''.join(c for c in unicodedata.normalize('NFKD', t.lower()) if not unicodedata.combining(c))


def distance(ocr, reading):
    """Edits from the OCR text to the reading, without diacritics. Changing or dropping an OCR junk character costs
    a quarter, any other edit 1: a letter garbled into several junk characters is cheap, a different word is not."""
    a, b = skeleton(ocr), skeleton(reading)
    row = [float(j) for j in range(len(b) + 1)]
    for ca in a:
        c = 0.25 if ca in JUNK else 1
        new = [row[0] + c]
        for j, cb in enumerate(b, 1):
            new.append(min(row[j] + c, new[j - 1] + 1, row[j - 1] + (0 if ca == cb else c)))
        row = new
    return row[-1]


def pages_named(ps):
    """The pages a hiding rule works on. Two numbers are a first and a last page, as the prompt asks; three or more are the
    pages themselves. Every step that reads a rule's `pages` reads them here, so none can take a list for its whole stretch."""
    return range(ps[0], ps[1] + 1) if len(ps) == 2 else ps


WRONG_KIND = 'a value of the wrong kind'
LIST_FLATTENED = 'a list that is also flattened'  # keep_lists and flatten both name it (review/core.py says what to do)
FORM = {
    **dict.fromkeys(('artifacts', 'rolemap', 'document', 'captions', 'notes', 'sections', 'links', 'language'), dict),
    **dict.fromkeys(
        (
            'actual_text',
            'retype',
            'alt',
            'deferrals',
            'page_figures',
            'flatten',
            'tables',
            'keep_lists',
            'merges',
            'join',
            'headings_kept',
            'move_to_document_start',
            'adopt_orphans',
            'lists',
        ),
        list,
    ),
}
LISTS_IN = (
    ('artifacts', 'elements'),
    ('artifacts', 'text_rules'),
    ('artifacts', 'untagged'),
    ('notes', 'styles'),
    ('sections', 'toc_pages'),
    ('links', 'toc_text_fixes'),
    ('language', 'runs'),
)


def lists_to_keep(wo: dict[str, Any], digest: dict[str, Any]) -> set[int | str]:
    """The lists `keep_lists` can name: those the one-item rule would make paragraphs, and those inside a list that `flatten` names (#227, 295r).
    Lists that the digest had no room to show count too (lib/digestfit.py). A list that `flatten` names itself can't be kept as well."""
    flattened = {
        it.get('obj')
        for it in wo.get('flatten') or []
        if isinstance(it, dict) and isinstance(it.get('obj'), (int, str))
    }
    known = [*(digest.get('lists') or []), *(digest.get('lists_not_shown') or [])]
    outer = {row['obj']: row.get('inside') for row in known}
    settled = {row['obj'] for row in known if row.get('flattened_by_rule')} | {
        *((digest.get('not_shown_objects') or {}).get('settled_lists') or ())
    }
    return (settled | {obj for obj in outer if flattened_around(obj, outer, flattened)}) - flattened


def lists_flattened(wo: dict[str, Any], digest: dict[str, Any]) -> set[int | str]:
    """The digest's lists that `flatten` names itself."""
    named = {
        it.get('obj')
        for it in wo.get('flatten') or []
        if isinstance(it, dict) and isinstance(it.get('obj'), (int, str))
    }
    settled = (digest.get('not_shown_objects') or {}).get('settled_lists') or ()
    return named & {
        *(row['obj'] for row in [*(digest.get('lists') or []), *(digest.get('lists_not_shown') or [])]),
        *settled,
    }


def why_not_kept(obj: int | str, may_keep: set[int | str], flattened_too: set[int | str]) -> str | None:
    if obj in may_keep:
        return None
    return LIST_FLATTENED if obj in flattened_too else 'not a list the one-item rule would flatten'


def flattened_around(obj: int | str, outer: dict[int | str, int | str | None], flattened: set[int | str]) -> bool:
    """A list around this one, at any depth, is named in `flatten`. outer: {list: the list it stands in}."""
    seen = {obj}
    around = outer.get(obj)
    while around is not None and around not in seen:
        if around in flattened:
            return True
        seen.add(around)
        around = outer.get(around)
    return False


def group_captions(digest: dict[str, Any]) -> dict[int | str, int | str]:
    """{caption: its table or list}, for the labels that are tagged as the caption of one."""
    rows = [x for key in ('tables', 'tables_not_shown', 'lists', 'lists_not_shown') for x in digest.get(key) or []]
    return {x['caption']['obj']: x['obj'] for x in rows if x.get('caption')}


CAPTION_STAYS = 'the caption of a table or list that stays one'
STYLE_STAYS = 'the style of a caption whose table or list stays one'
CAPTION_BECOMES = re.compile(r'P|H[1-6]')
CAPTION_TYPE = 'the caption of a table or list that is taken apart becomes a heading or a paragraph'


def why_caption_stays(group: int | str, wo: dict[str, Any], digest: dict[str, Any]) -> str | None:
    """A caption gets another tag only when its table or list is taken apart: by name, with the list around it, or by the one-item rule."""
    named = {it.get('obj') for it in wo.get('flatten') or []}
    kept = {it.get('obj') for it in wo.get('keep_lists') or [] if isinstance(it, dict)}
    lists = [row for key in ('lists', 'lists_not_shown') for row in digest.get(key) or []]
    outer = {row['obj']: row.get('inside') for row in lists}
    by_rule = {row['obj'] for row in lists if row.get('flattened_by_rule')}
    if group in named or group not in kept and (group in by_rule or flattened_around(group, outer, named)):
        return None
    return CAPTION_STAYS


def why_not_that_caption(
    row: dict[str, Any], caption_of: dict[int | str, int | str], wo: dict[str, Any], digest: dict[str, Any]
) -> str | None:
    """Why a `retype` of a caption can't be made, or None for one that can and for a tag that is no caption of a table or list."""
    if row['obj'] not in caption_of:
        return None
    if stays := why_caption_stays(caption_of[row['obj']], wo, digest):
        return stays
    return None if CAPTION_BECOMES.fullmatch(str(row.get('type'))) else CAPTION_TYPE


def styles_of_captions_that_stay(
    caption_of: dict[int | str, int | str], wo: dict[str, Any], digest: dict[str, Any]
) -> set[str]:
    """The styles that can't be mapped as a whole, because a caption of that style stays with its table or list. The digest names the style of a
    caption only when it lists it among its elements too; for any other one, every style that maps to Caption may be its style."""
    staying = [caption for caption, group in caption_of.items() if why_caption_stays(group, wo, digest)]
    if not staying:
        return set()
    any_caption = {s['style'] for s in digest['styles'] if s.get('maps_to') == 'Caption'}
    style_of = {
        x['obj']: x.get('style')
        for key in ('elements', 'headings', 'heading_candidates')
        for x in digest.get(key) or []
    }
    out: set[str] = set()
    for caption in staying:
        style = style_of.get(caption)
        out |= {style} if style else any_caption
    return out


def captions_go_with_groups(wo: dict[str, Any]) -> bool:
    """Whether every caption that the digest gives with a table or list is held to it, also one that the digest lists among its elements too.
    An answer to a prompt before v20 was never told of the pairs, so there only a caption that is listed nowhere else is held to its table."""
    by = wo.get('decided_by')
    if not by:
        return True
    asked = re.search(r'\bprompt (\S+)', str(by))
    return topics.names_every_heading(asked[1] if asked else None)


def check_joins(
    wo: dict[str, Any], digest: dict[str, Any], known: set[Any], drop: Callable[..., None]
) -> list[dict[str, Any]]:
    """The pairs of `join` that name two tags of the digest on one page. What only the tag tree can tell is apply.py's to check (lib/joinheads.py)."""
    page = {
        x['obj']: x.get('page') for key in ('elements', 'headings', 'heading_candidates') for x in digest.get(key) or []
    }
    pictures = {x['obj'] for x in digest.get('figures') or []}
    hidden = {it.get('obj') for it in (wo.get('artifacts') or {}).get('elements') or [] if isinstance(it, dict)}
    pairs = [(it.get('obj'), it.get('into')) if isinstance(it, dict) else (None, None) for it in wo['join']]
    seen: set[str] = set()
    out = []
    for it, (line, head) in zip(wo['join'], pairs):
        if not isinstance(line, str) or not isinstance(head, str):
            why = joinheads.FORM
        elif line == head:
            why = joinheads.ITSELF
        elif not {line, head} <= known or {line, head} & pictures:
            why = 'unknown obj'
        elif {line, head} & hidden:
            why = 'the same order hides one of the two'
        elif line in seen:
            why = joinheads.TWICE
        elif page.get(line) and page.get(head) and page[line] != page[head]:
            why = joinheads.PAGES
        else:
            why = joinheads.CHAIN if any(head == other for other, _into in pairs) else None
        if why:
            drop('join', it, why)
            continue
        seen.add(line)
        out.append(it)
    return out


HEADING_ELSEWHERE = 'a heading on another page than the ones this deferral names'


def check_deferred_objs(
    deferral: dict[str, Any], known: Collection[Any], digest: dict[str, Any], drop: Callable[..., None]
) -> None:
    """Keeps in `objs` the tags that the audit found, and of the headings only those on a page that the deferral names, when it names any: a heading
    named by mistake would count as decided, and nobody would look at it. The deferral itself always stays."""
    named = deferral.pop('objs')
    named = named if isinstance(named, list) else [named]
    pages = set(deferral.get('pages') or [])
    if span := deferral.get('page_range'):
        pages |= set(range(span[0], span[1] + 1))
    later = digest.get('headings_not_shown') or []
    page_of = {h['obj']: h.get('page') for h in [*(digest.get('headings') or []), *later]}
    good = []
    for obj in named:
        if not isinstance(obj, str) or obj not in known and obj not in page_of:
            why = 'unknown obj'
        elif pages and page_of.get(obj) and page_of[obj] not in pages:
            why = HEADING_ELSEWHERE
        else:
            good.append(obj)
            continue
        drop('deferrals.objs', {'what': deferral.get('what'), 'obj': obj}, why)
    if good:
        deferral['objs'] = list(dict.fromkeys(good))


def _reading_items(given: Any) -> list[Any]:
    """The readings of an answer, {"id": "reading"}, or of a checked order, [{id, reads, ...}]."""
    if isinstance(given, dict):
        return [{'id': key, 'reads': value} for key, value in given.items()]
    return given if isinstance(given, list) else []


def _why_no_reading(text: str, reads: str, one_place: bool) -> str | None:
    if not reads:
        return 'empty'
    if re.search(r'\s', reads) or len(reads) > 80:
        return ocrwords.NOT_ONE_WORD
    if reads == text:  # said of one place, it is an answer: the place doesn't take the reading of its form
        return None if one_place else 'same as the OCR text'
    if ocrwords.added_marks(text, reads):  # #224
        return ocrwords.ADDS_MARK
    if distance(text, reads) > max(2, 0.34 * len(skeleton(reads))):
        return ocrwords.TOO_DIFFERENT
    return None


def _as_an_ai_reading(reads: str, entry: dict[str, Any], drop: Callable[..., None] | None) -> str:
    """The reading with one character for the ʻokina. A quotation mark in front of the word is no letter of it, unless the OCR text has a mark there
    too: it stands outside the word, where the OCR text has it if the page does. drop: None for an older answer, whose record lists no such mark."""
    marked = bool(entry.get(ocrwords.MARK_BEFORE)) or entry['text'].startswith(ocrwords.OKINA)
    out = ocrwords.one_okina(reads, marked)
    if marked or not ocrwords.opens_with_a_quote(out):
        return out
    if drop:
        drop(
            'ocr_words', {'id': entry['id'], 'reads': reads}, ocrwords.QUOTE_LEFT_OUT, text=entry['text'], used=out[1:]
        )
    return out[1:]


def check_ocr_readings(
    items: list[Any],
    digest: dict[str, Any],
    sent: set[int],
    drop: Callable[..., None],
    by_place: bool = True,
    as_typed: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(the readings of word forms [{id, text, reads, count}], those of single places [{id, of, text, reads, page, nth, at}]) for the executor. An
    entry of the digest's ocr_places is one place of the form `of`: its reading holds there only, also when it is the reading of its form.

    by_place: the answer was asked about the places. A place without a reading of its own then keeps its OCR text where the reading of a form would
    be used, with the reason in `unread`: the print may spell it another way. A form with too many places for that gets no reading at all
    (ocrwords.TOO_MANY). as_typed: a person's order. The spelling of a reading stays, a place that a person left without a reading is read as its form
    is, and a person may give one reading to a form with many places."""
    words = {w['id']: w for w in digest.get('ocr_words') or []}
    places = {p['id']: p for p in digest.get('ocr_places') or []}
    forms, single = [], []
    why_open: dict[int, str] = {}
    for it in items:
        try:
            i = int(it.get('id')) if isinstance(it, dict) else None
        except (TypeError, ValueError, OverflowError):
            i = None
        entry = words.get(i) or places.get(i)
        if entry is None:
            drop('ocr_words', it, 'unknown id')
            continue
        reads = unicodedata.normalize('NFC', str(it.get('reads', '')).strip())
        if (
            i in places and it.get('unread') and reads == entry['text']
        ):  # a checked order again: nobody has read this place since
            why_open[i] = str(it['unread'])
            if as_typed:
                single.append({**_place_reading(entry, reads), 'unread': why_open[i]})
            continue
        reads = reads if as_typed else _as_an_ai_reading(reads, entry, drop if by_place else None)
        why = 'its word sheet was not sent' if i not in sent else _why_no_reading(entry['text'], reads, i in places)
        if (
            not why
            and i not in places
            and by_place
            and not as_typed
            and ocrwords.reaches_too_many(entry['text'], digest)
        ):
            why = ocrwords.TOO_MANY
        if why:
            drop(
                'ocr_words',
                it,
                why,
                text=entry['text'],
                pages=entry.get('pages') or [p for p in [entry.get('page')] if p],
            )
            why_open[i] = ocrwords.PLACE_UNSENT if i not in sent else ocrwords.PLACE_REFUSED
        elif i in places:
            single.append(_place_reading(entry, reads))
        else:
            forms.append({'id': i, 'text': entry['text'], 'reads': reads, 'count': entry['count']})
    if by_place and not as_typed:
        told = {x['id'] for x in single}
        for i, place in places.items():
            if i not in told and any(
                form['text'] in place['text'] for form in forms
            ):  # "Hawaii" is read in "Hawaii's" too (apply.py op_ocr_words)
                why = why_open.get(i) or (ocrwords.PLACE_LEFT_OUT if i in sent else ocrwords.PLACE_UNSENT)
                single.append({**_place_reading(place, place['text']), 'unread': why})
    single.sort(key=lambda x: x['id'])
    return forms, single


def _place_reading(place: dict[str, Any], reads: str) -> dict[str, Any]:
    return {
        **{k: place[k] for k in ('id', 'of', 'text')},
        'reads': reads,
        **{k: place[k] for k in ('page', 'nth', 'at')},
    }


def _check_person_keys(
    wo: dict[str, Any],
    last: int,
    drop: Callable[[str, Any, str], None],
    person: Callable[[dict[str, Any], Callable[[str, Any, str], None]], Any],
) -> None:
    """What only a person decides: person() is the review page's check of what they approved (#227), and decide.py's of what came along to a PDF edited by hand;
    an AI's answer has no such keys left here. last: the PDF's last page."""
    if labeljoin.KEY in wo and not labeljoin.keep_good(wo, last, drop):
        del wo[labeljoin.KEY]
    person(wo, drop)


def check(
    wo,
    digest,
    not_sent,
    words_sent,
    order=None,
    tables=None,
    check_topics=False,
    person=None,
    blanks_unseen: Collection[str] = (),
    every_caption: bool | None = None,
    as_typed: bool = False,
):
    """See the top of the file. blanks_unseen: the blank pictures (lib/blankpics.py) that the AI was told of without an image. every_caption: see
    captions_go_with_groups(); None: as the order itself says. The same prompt (v20) brought the readings of single places. as_typed: see
    check_ocr_readings()."""
    N = digest['source']['pages']
    objs = (
        {e['obj'] for e in digest['elements']}
        | {f['obj'] for f in digest['figures']}
        | {h['obj'] for h in digest.get('headings', [])}
        | {c['obj'] for c in digest.get('heading_candidates', [])}
    )
    # #227: what the audit found but the digest doesn't show (past a limit, or settled by the one-item rule): an answer saved from an
    # earlier digest, or a person, may still name it
    hid = digest.get('not_shown_objects') or {}
    objs |= {*hid.get('headings', ()), *hid.get('heading_candidates', ())}
    all_tables = [
        *digest.get('tables', []),
        *digest.get('tables_not_shown', []),
    ]  # the second: decided in additional requests (lib/morepasses.py)
    flat_objs = (
        {x['obj'] for x in digest.get('lists', [])}
        | {x['obj'] for x in all_tables}
        | {*hid.get('lists', ()), *hid.get('settled_lists', ())}
    )
    caption_of = group_captions(digest)
    told_of_captions = captions_go_with_groups(wo) if every_caption is None else every_caption
    if not told_of_captions:
        caption_of = {o: group for o, group in caption_of.items() if o not in objs}
    single = {f['obj'] for f in digest['figures'] if f.get('single_run')}
    styles = {s['style'] for s in digest['styles']}
    dropped = []

    def drop(where, item, why, **more):
        dropped.append({'where': where, 'item': item, 'why': why, **more})

    def page_ok(p):
        return isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= N

    BACKWARDS = 'the first page is after the last'  # #59: each number in range, and the range in order

    def range_why(ps, bad='bad page range'):
        if not (isinstance(ps, list) and len(ps) == 2 and all(page_ok(p) for p in ps)):
            return bad
        return BACKWARDS if ps[0] > ps[1] else None

    def rule_pages_why(ps):
        """The pages of a hiding rule: a range, or three or more pages in rising order (those the AI saw the line on)."""
        if (
            isinstance(ps, list)
            and len(ps) > 2
            and all(page_ok(p) for p in ps)
            and all(a < b for a, b in zip(ps, ps[1:]))
        ):
            return None
        return range_why(ps)

    for k in list(wo):
        if k not in KNOWN and k not in META and not (person and k in PERSON):
            drop(k, wo.pop(k), 'unknown key')
    if person:
        _check_person_keys(wo, N, drop, person)
    if isinstance(wo.get('deferrals'), (dict, str)):
        wo['deferrals'] = [wo['deferrals']]  # one deferral outside a list still reaches a person
    note = wo.get('notes_for_reviewer')
    if isinstance(note, list) and all(isinstance(x, str) for x in note):
        wo['notes_for_reviewer'] = ' '.join(note)
    elif 'notes_for_reviewer' in wo and not isinstance(note, str):
        wo.pop('notes_for_reviewer')
        if note is not None:
            drop('notes_for_reviewer', note, WRONG_KIND)
    for k, form in FORM.items():  # #227: one odd value costs its own entry, never the whole answer
        if k in wo and not isinstance(wo[k], form):
            v = wo.pop(k)
            if v is not None:
                drop(k, v, WRONG_KIND)
    for k, part in LISTS_IN:
        d = wo.get(k) or {}
        if part in d and not isinstance(d[part], list):
            v = d.pop(part)
            if v is not None:
                drop(f'{k}.{part}', v, WRONG_KIND)

    def keep(key, items, test):
        out = []
        for it in items or []:
            try:
                why = test(it)
            except (TypeError, ValueError, AttributeError, KeyError):
                why = WRONG_KIND
            if why:
                drop(key, it, why)
            else:
                out.append(it)
        return out

    if 'artifacts' in wo:
        a = wo['artifacts']
        for k in AT_THE_TOP:
            if k in a:
                drop(f'artifacts.{k}', a.pop(k), 'unknown key')
        a['elements'] = keep(
            'artifacts.elements',
            a.get('elements'),
            lambda it: None
            if it.get('obj') in single
            else ('not a single-run figure listed in the digest' if it.get('obj') in objs else 'unknown obj'),
        )

        def rule_ok(r):
            try:
                re.compile(r.get('regex', '.*'))
            except Exception:
                return 'bad regex'
            if r.get('band', 'any') not in ('top', 'bottom', 'any'):
                return 'band must be top, bottom or any'
            return rule_pages_why(r.get('pages', []))

        a['text_rules'] = keep('artifacts.text_rules', a.get('text_rules'), rule_ok)

        def untagged_ok(r):
            if range_why(r.get('pages', [])):
                return range_why(r.get('pages', []))
            if r.get('regex'):
                try:
                    re.compile(r['regex'])
                except Exception:
                    return 'bad regex'
                return None
            return None if r.get('where') == 'in_figure' else 'needs regex or where: in_figure'

        if 'untagged' in a:
            a['untagged'] = keep('artifacts.untagged', a.get('untagged'), untagged_ok)
    if 'rolemap' in wo:
        for s_, t in list(wo['rolemap'].items()):
            if s_ not in styles:
                drop('rolemap', {s_: t}, 'unknown style')
                del wo['rolemap'][s_]
            elif not isinstance(t, str) or t not in ALLOWED - {'Figure'}:
                drop('rolemap', {s_: t}, 'target not allowed')
                del wo['rolemap'][s_]
    for key in ('actual_text', 'retype', 'alt'):
        if key in wo:
            known = objs | caption_of.keys() if key == 'retype' else objs
            wo[key] = keep(key, wo[key], lambda it, known=known: None if it.get('obj') in known else 'unknown obj')
    if 'actual_text' in wo:  # #59: empty spoken text reads the passage as silence
        wo['actual_text'] = keep(
            'actual_text',
            wo['actual_text'],
            lambda it: None if isinstance(it.get('text'), str) and it['text'].strip() else 'empty spoken text',
        )
        deco_at = {
            it.get('obj') for it in (wo.get('artifacts') or {}).get('elements') or [] if isinstance(it, dict)
        }  # #125 (M3)
        wo['actual_text'] = keep(
            'actual_text',
            wo['actual_text'],
            lambda it: 'the same order marks this figure as decoration' if it.get('obj') in deco_at else None,
        )
    if 'retype' in wo:
        wo['retype'] = keep(
            'retype', wo['retype'], lambda it: None if it.get('type') in ALLOWED else 'type not allowed'
        )
    if 'alt' in wo:
        figs = {f['obj'] for f in digest['figures']}
        wo['alt'] = keep(
            'alt',
            wo['alt'],
            lambda it: WRONG_KIND
            if not isinstance(it.get('alt', ''), str)
            else None
            if it.get('obj') in figs and it.get('alt', '').strip()
            else 'not a figure or empty alt',
        )
        wo['alt'] = keep(
            'alt',
            wo['alt'],
            lambda it: 'its image was not sent (over --max-images), so the alt was written unseen'
            if it.get('obj') in not_sent
            else None,
        )
        wo['alt'] = keep(
            'alt',
            wo['alt'],
            lambda it: 'a blank picture whose image was not sent, so the alt was written unseen'
            if it.get('obj') in blanks_unseen
            else None,
        )
        deco = {
            it.get('obj') for it in (wo.get('artifacts') or {}).get('elements') or [] if isinstance(it, dict)
        }  # #59
        wo['alt'] = keep(
            'alt',
            wo['alt'],
            lambda it: 'the same order marks this figure as decoration' if it.get('obj') in deco else None,
        )
    if (
        'deferrals' in wo
    ):  # optional "pages" (PDF page ints), "page_range" ([first, last], v17+), "topic" (v14+); deferral always kept
        wo['deferrals'] = keep(
            'deferrals',
            [{'what': d_} if isinstance(d_, str) else d_ for d_ in wo['deferrals']],
            lambda d_: None if isinstance(d_, dict) else WRONG_KIND,
        )
        for d_ in wo['deferrals']:
            for k in ('what', 'why'):  # the words a person reads: whatever stands there is shown as text
                if k in d_ and not isinstance(d_[k], str):
                    d_[k] = json.dumps(d_[k], ensure_ascii=False) if d_[k] is not None else ''
            if 'pages' in d_:
                ps_ = d_['pages'] if isinstance(d_['pages'], list) else [d_['pages']]
                good = [p for p in ps_ if page_ok(p)]
                if len(good) != len(ps_):
                    drop('deferrals.pages', {'what': d_.get('what'), 'pages': ps_}, 'not PDF page numbers in range')
                if good:
                    d_['pages'] = good
                else:
                    del d_['pages']
            if 'page_range' in d_:
                why_r = range_why(d_['page_range'])
                if why_r:
                    drop('deferrals.page_range', {'what': d_.get('what'), 'page_range': d_.pop('page_range')}, why_r)
            if 'objs' in d_ and told_of_captions:  # v20+: the headings it leaves to a person, by obj (lib/headcover.py)
                check_deferred_objs(d_, objs | flat_objs | caption_of.keys(), digest, drop)
            if check_topics:  # review 13 P4: drop note only on v14+ replies; older replies go to "Other" silently
                norm = topics.normalize(d_.get('topic'))
                if norm:
                    d_['topic'] = norm
                else:
                    drop('deferrals.topic', {'what': d_.get('what'), 'topic': d_.get('topic')}, 'not one of the topics')
                    d_['topic'] = topics.OTHER
            elif 'topic' in d_:
                norm = topics.normalize(d_.get('topic'))
                d_['topic'] = norm if norm else topics.OTHER
    if 'page_figures' in wo:
        pfs = {pf['page']: pf for pf in digest.get('page_figures') or []}
        wo['page_figures'] = keep(
            'page_figures',
            wo['page_figures'],
            lambda it: 'not a page listed in page_figures'
            if not isinstance(it, dict) or it.get('page') not in pfs
            else WRONG_KIND
            if not isinstance(it.get('alt', ''), str)
            else 'empty alt'
            if not it.get('alt', '').strip()
            else 'its page image was not sent (over --max-images), so the alt was written unseen'
            if f'page {it["page"]}' in not_sent
            else None,
        )
    if 'ocr_words' in wo or 'ocr_places' in wo:
        readings = _reading_items(wo.pop('ocr_words', None)) + _reading_items(wo.pop('ocr_places', None))
        forms, single_places = check_ocr_readings(readings, digest, words_sent, drop, told_of_captions, as_typed)
        if forms:
            wo['ocr_words'] = forms
        if single_places:
            wo['ocr_places'] = single_places
    if (
        'page_readings' in wo
    ):  # whole-page readings of scanned pages (read_pages.py): [{page, text, kind?}], kind cjk for #119
        seen_p = set()

        def page_reading(it):
            if (
                not isinstance(it, dict)
                or not isinstance(it.get('page'), int)
                or isinstance(it.get('page'), bool)
                or not 1 <= it['page'] <= N
            ):
                return 'bad page'
            if not isinstance(it.get('text'), str) or not it['text'].strip():
                return 'empty'
            if it['page'] in seen_p:
                return 'the same page twice'
            if it.get('kind', 'haw') not in ('haw', 'cjk'):
                return 'kind is haw (Hawaiian) or cjk (Chinese, Japanese, Korean: #119)'
            if 'passages' in it and not (
                isinstance(it['passages'], list)
                and it['passages']
                and all(
                    isinstance(p, dict)
                    and isinstance(p.get('text'), str)
                    and p['text'].strip()
                    and all(isinstance(p.get(k, ''), str) for k in ('before', 'after'))
                    for p in it['passages']
                )
            ):
                return 'passages must be a list, each with its text'
            seen_p.add(it['page'])
            it['text'] = unicodedata.normalize('NFC', it['text'])

        wo['page_readings'] = keep(
            'page_readings', wo['page_readings'] if isinstance(wo['page_readings'], list) else [], page_reading
        )
        if not wo['page_readings']:
            del wo['page_readings']
    if 'flatten' in wo:
        wo['flatten'] = keep(
            'flatten',
            wo['flatten'],
            lambda it: None
            if isinstance(it, dict) and it.get('obj') in flat_objs
            else 'not a list or table listed in the digest',
        )
    if caption_of and 'retype' in wo:
        wo['retype'] = keep('retype', wo['retype'], lambda it: why_not_that_caption(it, caption_of, wo, digest))
    held_styles = styles_of_captions_that_stay(caption_of, wo, digest) if told_of_captions else set()
    for style in sorted(held_styles & (wo.get('rolemap') or {}).keys()):
        if wo['rolemap'][style] != 'Caption':
            drop('rolemap', {style: wo['rolemap'].pop(style)}, STYLE_STAYS)
    if 'tables' in wo:  # header rows / columns of a real table: [{obj, header_rows, header_cols}]
        flattened = {it.get('obj') for it in wo.get('flatten') or [] if isinstance(it, dict)}
        table_objs = {x['obj'] for x in all_tables}
        table_rows = {x['obj']: x.get('rows') for x in all_tables}

        def count_ok(v):
            return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 3

        def rows_ok(it, key):
            v = it.get(key, [])
            n = table_rows.get(it['obj'])
            return isinstance(v, list) and all(
                isinstance(r, int) and not isinstance(r, bool) and r >= 0 and (n is None or r < n) for r in v
            )

        wo['tables'] = keep(
            'tables',
            wo['tables'],
            lambda it: 'not a table listed in the digest'
            if not isinstance(it, dict) or it.get('obj') not in table_objs
            else 'also flattened'
            if it['obj'] in flattened
            else 'header_rows and header_cols must be whole numbers 0-3'
            if not (count_ok(it.get('header_rows', 0)) and count_ok(it.get('header_cols', 0)))
            else 'title_rows and note_rows must be whole numbers 0-3'
            if not (count_ok(it.get('title_rows', 0)) and count_ok(it.get('note_rows', 0)))
            else 'group_rows and repeat_rows must list row numbers in the table'
            if not (rows_ok(it, 'group_rows') and rows_ok(it, 'repeat_rows'))
            # #227 (Virtual): a table that prints no column names (it carries on the one before) is said so outright,
            # so its first data row stops being read as headers; a reading that only forgets them is still refused
            else 'no header rows or columns'
            if not (it.get('header_rows', 0) or it.get('header_cols', 0) or it.get('no_headers') is True)
            else None,
        )
        seen_t = set()
        wo['tables'] = keep(
            'tables', wo['tables'], lambda it: 'the same table twice' if it['obj'] in seen_t else seen_t.add(it['obj'])
        )
        fitting = []
        for it in wo['tables']:  # #82: the reading tried on the real cells of the table, as apply.py will see them
            lay = (tables or {}).get(it['obj'])
            try:
                if not lay:
                    raise LookupError
                plan = tablegrid.plan(
                    [[tablegrid.Cell(*c) for c in r] for r in lay['rows']],
                    group_rows=it.get('group_rows') or (),
                    repeat_rows=it.get('repeat_rows') or (),
                    **{k: it.get(k, 0) for k in ('title_rows', 'note_rows', 'header_rows', 'header_cols')},
                )
                tablegrid.check_leaving(
                    plan,
                    lay.get('caption'),
                    lay.get('other_rows') or (),
                    lay.get('link_rows') or (),
                    lay.get('nopage_rows') or (),
                )
            except tablegrid.Refused as e:
                drop('tables', it, str(e), code=e.code, row=e.row)
                continue
            except (LookupError, TypeError, ValueError):
                pass  # no layout, or one this version can't read: left to apply.py
            fitting.append(it)
        wo['tables'] = fitting
    if (
        isinstance(wo.get('document'), dict) and 'lang' in wo['document']
    ):  # a BCP 47 tag; spelling tidied (en_US -> en-US), never guessed
        from . import langtag

        tag = langtag.norm(wo['document']['lang']) if isinstance(wo['document']['lang'], str) else None
        if tag:
            wo['document']['lang'] = tag
        else:
            drop('document.lang', wo['document'].pop('lang'), 'not a BCP 47 language tag')
    if (
        isinstance(wo.get('document'), dict) and 'title' in wo['document']
    ):  # #59: an empty /Title fails WCAG 2.4.2 and PDF/UA
        t = wo['document']['title']
        if not isinstance(t, str) or not t.strip():
            drop('document.title', wo['document'].pop('title'), 'empty title')
    if 'runs' in (wo.get('language') or {}):
        wo['language']['runs'] = keep(
            'language.runs',
            wo['language']['runs'],
            lambda r: None
            if page_ok(r['page']) and isinstance(r['mcid'], int) and isinstance(r['lang'], str)
            else WRONG_KIND,
        )
    if 'keep_lists' in wo:
        may_keep, flattened_too = lists_to_keep(wo, digest), lists_flattened(wo, digest)
        wo['keep_lists'] = keep(
            'keep_lists', wo['keep_lists'], lambda it: why_not_kept(it['obj'], may_keep, flattened_too)
        )
    if 'merges' in wo:
        wo['merges'] = keep(
            'merges',
            wo['merges'],
            lambda r: None
            if r.get('style') in styles
            and r.get('direction') in ('next', 'prev')
            and all(w in styles for w in r.get('with', []))
            else 'unknown style or direction',
        )
    if 'headings_kept' in wo:  # nothing is done with these: they say that a heading was looked at (lib/headcover.py)
        wo['headings_kept'] = keep('headings_kept', wo['headings_kept'], lambda o: None if o in objs else 'unknown obj')
    if 'join' in wo:
        wo['join'] = check_joins(wo, digest, objs, drop)
    if 'move_to_document_start' in wo:
        wo['move_to_document_start'] = keep(
            'move_to_document_start', wo['move_to_document_start'], lambda o: None if o in objs else 'unknown obj'
        )
    if 'captions' in wo and not any(s_.startswith(str(wo['captions'].get('style', '\0'))) for s_ in styles):
        drop('captions', wo.pop('captions'), 'no such style')
    if 'toc' in wo:  # #227: a bad `pages` drops the whole entry. Taken out alone, it left the styles
        t_ = wo['toc']  # with no page limit: every paragraph of a book became a contents entry
        if (
            not isinstance(t_, dict)
            or not isinstance(t_.get('item_styles') or [], list)
            or not isinstance(t_.get('item_prefix') or '', str)
        ):
            drop('toc', wo.pop('toc'), 'not a contents entry')
        elif 'pages' in t_ and range_why(t_['pages']):
            drop('toc', wo.pop('toc'), range_why(t_['pages']))
        else:
            known = lambda x: isinstance(x, str) and x in styles  # a list or an object in item_styles is no style name
            bad_ = [x for x in t_.get('item_styles') or [] if not known(x)]
            if bad_:
                drop('toc', bad_, 'unknown styles')
                t_['item_styles'] = [x for x in t_['item_styles'] if known(x)]
            named = {
                *(t_.get('item_styles') or []),
                *(s_ for s_ in styles if t_.get('item_prefix') and s_.startswith(t_['item_prefix'])),
            }
            if not named:
                drop('toc', wo.pop('toc'), 'no such style')
            elif 'pages' not in t_ and named & STANDARD_TYPES:
                drop('toc', wo.pop('toc'), 'standard tag style in toc requires a pages range')
    if 'adopt_orphans' in wo:
        wo['adopt_orphans'] = keep('adopt_orphans', wo['adopt_orphans'], lambda r: range_why(r.get('pages', [])))
    if 'lists' in wo:
        wo['lists'] = keep('lists', wo['lists'], lambda r: None if r.get('first_style') in styles else 'unknown style')
    if 'notes' in wo:
        bad = [s_ for s_ in wo['notes'].get('styles', []) if not isinstance(s_, str) or s_ not in styles]
        if bad:
            drop('notes', bad, 'unknown styles')
            wo['notes']['styles'] = [s_ for s_ in wo['notes']['styles'] if isinstance(s_, str) and s_ in styles]
        if held := [s_ for s_ in wo['notes'].get('styles', []) if s_ in held_styles]:
            drop('notes', held, STYLE_STAYS)
            wo['notes']['styles'] = [s_ for s_ in wo['notes']['styles'] if s_ not in held_styles]
    if 'sections' in wo:
        sec = wo['sections']
        for k in ('notes_pages',):
            if k in sec and range_why(sec[k]):
                drop('sections', {k: sec[k]}, range_why(sec.pop(k)))
        if 'toc_pages' in sec:
            sec['toc_pages'] = [p for p in sec['toc_pages'] if page_ok(p)]
        if 'index_from' in sec and not page_ok(sec['index_from']):
            drop('sections', {'index_from': sec.pop('index_from')}, 'bad page')
    if 'move_section' in wo:  # one move (v8) or a list (v9): each checked, the shape kept
        ms, kept = wo['move_section'], []
        es = order if order else readorder.parse_lines(digest.get('reading_order'))
        away = (
            [(es[x['i']]['first'], es[x['i']]['last']) for x in readorder.out_of_order(es)] if es else None
        )  # None: no order to judge by
        late = (
            [(es[x['i']]['first'], es[x['i']]['last']) for x in readorder.read_late(es)] if es else []
        )  # #227: the small sections the pipeline lists as read late
        for m in [ms] if isinstance(ms, dict) else ms if isinstance(ms, list) else [ms]:
            if not (
                isinstance(m, dict)
                and isinstance(m.get('pages'), list)
                and len(m['pages']) == 2
                and all(page_ok(p) for p in m['pages'])
                and page_ok(m.get('before_page'))
            ):
                drop('move_section', m, 'bad pages')
            elif m['pages'][0] > m['pages'][1]:
                drop('move_section', m, BACKWARDS)
            elif m['pages'][0] <= m['before_page'] <= m['pages'][1]:
                drop('move_section', m, 'it lands inside its own pages')
            elif (
                latefig.asked(late, m['pages'], m['before_page'])
                and len(kept) < readorder.MAX_MOVES
                and m['pages'] not in [k['pages'] for k in kept]
            ):
                kept.append(m)  # each goes by its own pages: two on facing pages don't clash
            elif away is not None and not any(
                m['pages'][0] <= f <= m['pages'][1] or f == m['before_page'] for f, _ in away
            ):
                drop('move_section', m, 'the audit finds no section read out of place in these pages or where it lands')
            elif len(kept) == readorder.MAX_MOVES:
                drop('move_section', m, f'more than {readorder.MAX_MOVES} section moves')
            elif any(m['pages'][0] <= k['pages'][1] and k['pages'][0] <= m['pages'][1] for k in kept):
                drop('move_section', m, 'its pages overlap another section move')
            elif any(
                k['pages'][0] <= m['before_page'] <= k['pages'][1] or m['pages'][0] <= k['before_page'] <= m['pages'][1]
                for k in kept
            ):
                drop('move_section', m, 'it lands inside the pages of another section move')
            else:
                kept.append(m)
        if not kept:
            wo.pop('move_section')
        else:
            wo['move_section'] = kept[0] if isinstance(ms, dict) else kept
    if 'links' in wo:

        def fix_ok(x):
            if not (isinstance(x, list) and len(x) == 2 and all(isinstance(s_, str) for s_ in x)):
                return WRONG_KIND
            try:
                re.compile(x[0])
            except re.error:
                return 'bad regex'

        if 'toc_text_fixes' in wo['links']:
            wo['links']['toc_text_fixes'] = keep('links', wo['links']['toc_text_fixes'], fix_ok)
    dropped += check_language_parts(wo, N)
    return dropped


LANG_PART_KEYS = {
    'page',
    'mcid',
    'first',
    'last',
    'lang',
    'text',
    'form',
    'class',
    'confidence',
    'whole',
    'source',
    'why',
    'note',
}


def check_language_parts(wo, pages, places=None):
    """wo['language_parts'] = {'parts': [{page, mcid, first, last, lang, text?, form?, …}]}: language tags on words and
    passages, each a place in one marked-content run (first and last: character indexes within it, lib/langcands.py).
    A part is dropped when its page, run or indexes are not whole numbers in range, its language is not one the step may
    write (langtag.valid_part: shortest form, a named language, never 'jp', 'cn', 'eng' or a deprecated code), it
    overlaps another part in the same run, or (places given: the audit's candidate places, as (page, mcid, first, last))
    it is not one of them. Changes wo in place; returns the dropped parts as {where, item, why}."""
    dropped = []
    lp = wo.get('language_parts')
    if lp is None:
        return dropped
    if langreq.has_forms(lp):
        return _check_rows(lp, pages, dropped)
    if not isinstance(lp, dict) or not isinstance(lp.get('parts'), list):
        dropped.append({'where': 'language_parts', 'item': lp, 'why': 'not a {"parts": [...]} object'})
        wo.pop('language_parts')
        return dropped

    def whole(v):
        return isinstance(v, int) and not isinstance(v, bool)

    keep, seen = [], {}
    for it in lp['parts']:
        why = None
        if not isinstance(it, dict):
            why = 'not an object'
        elif set(it) - LANG_PART_KEYS:
            why = f'unknown keys: {sorted(set(it) - LANG_PART_KEYS)}'
        elif not (whole(it.get('page')) and 1 <= it['page'] <= pages):
            why = 'page not in the book'
        elif not (whole(it.get('mcid')) and it['mcid'] >= 0):
            why = 'run (MCID) not a whole number'
        elif not (whole(it.get('first')) and whole(it.get('last')) and 0 <= it['first'] <= it['last']):
            why = 'character indexes not in order'
        elif not langtag.valid_part(it.get('lang')):
            why = f'language tag not allowed: {it.get("lang")!r}' + (
                f' (shortest form: {langtag.shortest(it.get("lang"))})'
                if langtag.shortest(it.get('lang')) not in (None, it.get('lang'))
                else ''
            )
        elif places is not None and (it['page'], it['mcid'], it['first'], it['last']) not in places:
            why = 'not a candidate place found by the audit'
        else:
            key = (it['page'], it['mcid'])
            if any(not (it['last'] < a or it['first'] > b) for a, b in seen.get(key, [])):
                why = 'overlaps another part in the same run'
            else:
                seen.setdefault(key, []).append((it['first'], it['last']))
        if why:
            dropped.append({'where': 'language_parts', 'item': it, 'why': why})
        else:
            keep.append(it)
    lp['parts'] = keep
    return dropped


FORM_KEYS = {
    'key',
    'form',
    'group',
    'class',
    'lang',
    'confidence',
    'why',
    'evidence',
    'current',
    'tag',
    'person',
    'places',
    'context',
    'custom',
    'decided',
    'note',
    'rule',
    'reading',
    'group_approval',
    'no_answer',
    'carried',  # where a publisher's tag sits (review 12, C of #118): to_rows writes it (review 17 §4)
    'latin_list',
    'latin_phrase',  # proposal 14: the review page's dictionary marks (review 15, M1)
    'added',  # #176 round 08 item 13: a word form a person added ({by, on})
    'picked',  # #176 round 18/21: the places a person ticked (langreq.row_id strings)
    'suggested',  # #227 (291): a word the AI left untagged, decided on the optional Pidgin fold ({lang, from, by})
    'trimmed',  # #227: the longer forms this one was before an English "the" or "and" was cut (langreq.trim_english)
    'dict_override',
}  # #162 (M4): a reviewer's per-form override of the book-level dictionary rule
RULES = {'reading', 'dictionary'}  # lib/hanreading.RULE (#123), lib/langfilter.RULE (#162)
DICT_RULE_KEYS = {
    'scope',
    'lang',
    'custom',
    'confirmed',
    'declined',
    'brackets_ai',
    'forms',
    'places',
    'by',
    'date',
    'overrides',
    'sample_shown',
    'exceptions',
    'sha',
}
DICT_SCOPES = {'entries', 'headwords'}
from lib.langreq import (
    NO_ANSWER,
)  # why a form has no AI answer (#137); one list, so a new reason is never dropped here (#151, review 22 M3)

READING_KEYS = {'lang', 'langs', 'text', 'with', 'places', 'back'}
GROUP_APPROVALS = {
    'all_shown',
    'readings',
    'printed_reading',
    'code_conflict',
    'pidgin',
}  # the review page's group-approval buttons (#124; #132 the third; #227 the rest)


def _check_rows(lp, pages, dropped):
    """language_parts versions 2 and 3 (lib/langreq.to_rows): forms, and rows [page, mcid, first, last, form index] or
    [page, [[mcid, first, last], …], form index] (one place across several runs: #150, #161). The structure (one parent,
    next to each other, no spoken text) is the finder's and the executor's to check: this check has no PDF (review 02, M3). A form whose
    language is not one the step may write is not tagged (its `tag` set false, its places kept for a person); a row that is
    not five whole numbers in range, or that overlaps a row of a tagged form in the same run, is dropped."""
    forms = lp.get('forms') if isinstance(lp.get('forms'), list) else []
    lp['forms'] = forms
    dr = lp.get('dictionary_rule')
    if dr is not None:  # #162 (M4): validate book-level dictionary rule record
        if not isinstance(dr, dict):
            dropped.append({'where': 'language_parts.dictionary_rule', 'item': dr, 'why': 'not an object'})
            lp.pop('dictionary_rule', None)
            dr = None
        else:
            extra_dr = set(dr) - DICT_RULE_KEYS
            if extra_dr:
                dropped.append(
                    {
                        'where': 'language_parts.dictionary_rule',
                        'item': sorted(extra_dr),
                        'why': f'unknown keys: {sorted(extra_dr)}',
                    }
                )
                for k in extra_dr:
                    dr.pop(k, None)
            if dr.get('scope') not in DICT_SCOPES:
                dropped.append(
                    {
                        'where': 'language_parts.dictionary_rule',
                        'item': dr.get('scope'),
                        'why': 'scope not "entries" or "headwords"',
                    }
                )
                dr['confirmed'] = False
            if not isinstance(dr.get('confirmed'), bool):
                dropped.append(
                    {
                        'where': 'language_parts.dictionary_rule',
                        'item': dr.get('confirmed'),
                        'why': 'confirmed not a boolean',
                    }
                )
                dr['confirmed'] = False
            if 'declined' in dr and not isinstance(dr.get('declined'), bool):
                dropped.append(
                    {
                        'where': 'language_parts.dictionary_rule',
                        'item': dr.get('declined'),
                        'why': 'declined not a boolean',
                    }
                )
                dr['declined'] = False
            dl = dr.get('lang')
            if dl is not None and not langtag.valid_part(dl) and not (dr.get('custom') and langtag.registered(dl)):
                dropped.append(
                    {'where': 'language_parts.dictionary_rule', 'item': dl, 'why': f'language tag not allowed: {dl!r}'}
                )
                dr['lang'] = None
                dr['confirmed'] = False
            if dr.get('confirmed') and (not dr.get('lang') or dr.get('declined')):
                dropped.append(
                    {
                        'where': 'language_parts.dictionary_rule',
                        'item': dr.get('lang'),
                        'why': 'confirmed dictionary rule requires a valid language and must not be declined',
                    }
                )
                dr['confirmed'] = False
    dr_ok = bool(isinstance(dr, dict) and dr.get('confirmed') is True and not dr.get('declined'))
    for i, f in enumerate(forms):
        if not isinstance(f, dict):
            forms[i] = f = {'tag': False}
            dropped.append({'where': 'language_parts.forms', 'item': i, 'why': 'not an object'})
        if 'dict_override' in f and not isinstance(f.get('dict_override'), bool):
            dropped.append(
                {'where': 'language_parts.forms', 'item': f.get('form'), 'why': 'dict_override not a boolean'}
            )
            f.pop('dict_override')
        if f.get('rule') == 'dictionary' and not f.get('dict_override') and not dr_ok and f.get('tag'):
            f['tag'] = False  # H3 fail-closed: unconfirmed dictionary forms stay untagged
        extra = (
            set(f) - FORM_KEYS - {'_card'}
        )  # _card: the review page's marker for its own check (review/core.problems; review 08, M1)
        if extra:
            dropped.append(
                {'where': 'language_parts.forms', 'item': f.get('form'), 'why': f'unknown keys: {sorted(extra)}'}
            )
        if (
            f.get('lang') is not None
            and not langtag.valid_part(f.get('lang'))
            and not (f.get('custom') and langtag.registered(f.get('lang')))
        ):  # 6g: a person's custom tag
            dropped.append(
                {
                    'where': 'language_parts.forms',
                    'item': f.get('form'),
                    'why': f'language tag not allowed: {f.get("lang")!r}'
                    + (
                        f' (shortest form: {langtag.shortest(f.get("lang"))})'
                        if langtag.shortest(f.get('lang')) not in (None, f.get('lang'))
                        else ''
                    ),
                }
            )
            f['tag'] = False
            f['lang'] = None
        if f.get('tag') and not f.get('lang'):
            f['tag'] = False
        if 'rule' in f and f['rule'] not in RULES:  # #123: only the reading rule decides locally
            dropped.append(
                {'where': 'language_parts.forms', 'item': f.get('form'), 'why': f'not a local rule: {f["rule"]!r}'}
            )
            f.pop('rule')
        if (
            'no_answer' in f and f['no_answer'] not in NO_ANSWER
        ):  # #137 (review 02, L2): only the reasons the page can word
            dropped.append(
                {
                    'where': 'language_parts.forms',
                    'item': f.get('form'),
                    'why': f'not a no-answer reason: {f["no_answer"]!r}',
                }
            )
            f.pop('no_answer')
        r = f.get('reading')
        if r is not None and not (
            isinstance(r, dict)
            and set(r) <= READING_KEYS
            and (r.get('lang') is None or langtag.valid_part(r.get('lang')))
            and isinstance(r.get('langs', []), list)
            and all(langtag.valid_part(x) for x in r.get('langs', []))
        ):
            dropped.append(
                {'where': 'language_parts.forms', 'item': f.get('form'), 'why': 'reading not a reading record'}
            )
            f.pop('reading')
        if 'picked' in f and not (
            isinstance(f['picked'], list) and all(isinstance(x, str) for x in f['picked'])
        ):  # round 21: else every place
            dropped.append(
                {'where': 'language_parts.forms', 'item': f.get('form'), 'why': 'picked not a list of places'}
            )
            f['tag'] = False
            f.pop('picked')
        g = f.get('group_approval')
        if g is not None and not (isinstance(g, dict) and g.get('button') in GROUP_APPROVALS):
            dropped.append(
                {
                    'where': 'language_parts.forms',
                    'item': f.get('form'),
                    'why': 'group_approval not one of the group-approval buttons',
                }
            )
            f.pop('group_approval')
        s = f.get('suggested')
        if s is not None and not (
            isinstance(s, dict)
            and set(s) <= {'lang', 'from', 'by'}
            and langtag.valid_part(s.get('lang'))
            and s.get('from') == 'explanation'
        ):
            dropped.append(
                {'where': 'language_parts.forms', 'item': f.get('form'), 'why': 'suggested not a suggestion record'}
            )
            f.pop('suggested')
    keep, seen = [], {}
    for r in lp.get('parts') if isinstance(lp.get('parts'), list) else []:
        why = None
        page, segs, *fi = langreq.parse_row(r)  # one shape check for every reader (review 02, H2)
        if page is None:
            why = segs
        elif not 1 <= page <= pages:
            why = 'page not in the book'
        elif langreq.segments_problem(segs):
            why = langreq.segments_problem(segs)
        elif langreq.breaks_problem(segs, langreq.row_breaks(r)):
            why = langreq.breaks_problem(segs, langreq.row_breaks(r))  # #172
        elif not 0 <= fi[0] < len(forms):
            why = 'no such form'
        elif forms[fi[0]].get('tag'):  # each segment against every tagged row in its run, of either shape
            if any(not (b_ < a or a_ > b) for m, a_, b_ in segs for a, b in seen.get((page, m), [])):
                why = 'overlaps another part in the same run'
            else:
                for m, a_, b_ in segs:
                    seen.setdefault((page, m), []).append((a_, b_))
        if why:
            dropped.append({'where': 'language_parts', 'item': r, 'why': why})
        else:
            keep.append(r)
    lp['parts'] = keep
    mine = {}  # review 21 L3: `picked` names only the form's own places
    for page, segs, fi in langreq.rows(lp):
        mine.setdefault(fi, set()).add(langreq.row_id(page, segs))
    for i, f in enumerate(forms):
        if not isinstance(f.get('picked'), list):
            continue
        if f.get('current'):  # review 23 N5: a publisher's tag changes per word form only
            dropped.append(
                {
                    'where': 'language_parts.forms',
                    'item': f.get('form'),
                    'why': 'picked on a tag the PDF already has: the language changes at every place',
                }
            )
            f.pop('picked')
            continue
        pk = [x for x in f['picked'] if x in mine.get(i, ())]
        if len(pk) < len(f['picked']):
            dropped.append(
                {
                    'where': 'language_parts.forms',
                    'item': f.get('form'),
                    'why': f"picked names {len(f['picked']) - len(pk)} place(s) not among the form's own",
                }
            )
        if pk:
            f['picked'] = pk
        else:
            f['tag'] = False
            f.pop('picked')  # no place of its own left (or none named): left untagged
    return dropped
