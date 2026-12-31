"""auditrows.py (#227): what the audit marked for a person, as checks rows and review.md lines (report.py draws both, lib/glance.py reads
the names). Each finding is a likelihood from positions and words, never a decision: nothing was changed because of it.

    findings(digest, wo, log, pages, run)   [{name, slug, detail, title, intro, lines: [(text, [pages])]}], only for what was found. run: its more_passes
                                       says what additional requests asked the AI about (lib/morepasses.py); its answer_saved: the AI's answer
                                       is an earlier run's, so today's counts need not be those of the list it saw
    buildable(found, offers)           which printed tables with no tag the review page can build, and why it can't build the others
    boxes(pages), with_ids(…)          for the audit: which of them each offer and each refusal is, so that buildable() never has to guess
    symbols(full, digest)              the symbols drawn inside words that have no text, grouped by drawing
    still_heading(h, wo, log)          whether a heading the audit marked is still tagged as one after the work order
    title_kept(wo, ai, title)          what to say when the work order sets no title and the file's own is kept (report row and review page)
    photo_words(photographs)           the sentence about a scan that holds several photographs (report and figure card)
"""

import collections
import re
from typing import Any

from lib import glyphtext, headfilter, headgroups, plainwhy, rulemisses, tablegroups
from lib.workorder_check import pages_named

LISTS, TABLES, HEADS, NOTES, COLUMNS, PHOTOS, TEXT_PAGES, SYMBOLS = (
    'Long lists shown to the AI in full',
    'Printed tables have table tags',
    'Headings: none that looks like a running head',
    'Notes: no empty Note tags',
    'Tables: column names settled',
    'Figures: one picture in each page scan',
    'Figures: no page of plain text kept as a picture',
    'Symbols inside words have text',
)
HIDDEN = (
    'Running heads: no other printed line hidden like one'  # found by intake (lib/hiddenlines.py), listed with the rest
)
HIDDEN_ROW = 'Lines hidden by the automatic tagging that may be part of the text'  # its row; lib/oddlines.py has one for the lines the AI's rules hide
ALIKE = 'Tables that look alike have the same headers'
NAMES = (
    LISTS,
    TABLES,
    HEADS,
    NOTES,
    COLUMNS,
    PHOTOS,
    TEXT_PAGES,
    SYMBOLS,
    HIDDEN,
    ALIKE,
)  # a new one goes last: a record keeps a row's place in this list
SECTION = 'Pages the Audit Marked for a Person'
TEXT_PAGE = 'This page looks like plain text, not a picture. Nothing was hidden because of it.'
KINDS = {
    'lists': ('list', 'lists'),
    'headings': ('heading', 'headings'),
    'heading_candidates': ('line that looks like a heading', 'lines that look like headings'),
    'tables': ('table', 'tables'),
    'unowned_content': ('page with text outside the tag tree', 'pages with text outside the tag tree'),
}


def n_of(n, one, many=None):
    return f'{n:,} {one if n == 1 else many or one + "s"}'


def _and(xs):
    return ', '.join(xs[:-1]) + ' and ' + xs[-1] if len(xs) > 1 else ''.join(xs)


KEPT = 'kept from the source PDF: '


def title_kept(wo, ai, title):
    """wo: the work order as applied; ai: the AI's own, when a person reviewed it. None when the order sets a title, a person's included, or the file has
    none. The kept title may be right, so nothing here calls it wrong."""
    has = lambda w: isinstance((w or {}).get('document'), dict) and 'title' in w['document']
    if has(wo) or not str(title or '').strip():
        return None
    return (
        KEPT
        + ("the AI's title was not used" if has(ai) else 'the AI set no title')
        + ', so a person confirms this one against the title page'
    )


def photo_words(p):
    """{'count', 'at', 'other_areas'?} -> the sentence for a person."""
    more = p.get('other_areas') or 0
    return (
        f'This page holds {p["count"]} photographs ({", ".join(p.get("at") or [])})'
        + (f' and {n_of(more, "other printed area")}' if more else '')
        + '. They share one description: check that it covers each one, in this order.'
    )


def symbols(full, digest):
    """Symbols drawn as tiny pictures inside words, with no alt or spoken text in the file: [{'image', 'places': [{obj, page, label, image, before,
    after, box?}]}], one group per drawing (the same picture data, byte for byte; a symbol without that stands alone), most places first.
    box: where the drawing stands on its page (the figure's bbox_pt), when the audit knows it."""
    figs = digest.get('figures') or []
    at = {f['obj']: {'box': f['bbox_pt']} for f in figs if f.get('bbox_pt')}
    has = {f['obj'] for f in figs if str(f.get('alt') or '').strip() or str(f.get('actual_text') or '').strip()}
    by = {}
    for g in full.get('glyphs_in_text') or []:
        if g.get('obj') not in has:
            by.setdefault(g.get('same_drawing') or ('alone', g.get('obj')), []).append(
                {
                    **{k: g.get(k) for k in ('obj', 'page', 'label', 'image', 'before', 'after')},
                    **at.get(g.get('obj'), {}),
                    **({'drawing': g['same_drawing']} if g.get('same_drawing') else {}),
                }
            )
    return [
        {'image': next((x['image'] for x in ps if x['image']), None), 'places': ps}
        for ps in sorted(by.values(), key=lambda ps: (-len(ps), ps[0]['page'] or 0))
    ]


def still_heading(h, wo, log):
    o, text = h.get('obj'), str(h.get('text') or '').strip()
    if any(row.get('obj') == o for row in log.get('made_text') or []):
        return False
    for it in wo.get('retype') or []:
        if it.get('obj') == o:
            return str(it.get('type') or '').startswith('H')
    if o in headgroups.retypes(wo):
        return True
    if any(it.get('obj') == o for it in (wo.get('artifacts') or {}).get('elements') or []):
        return False
    to = (wo.get('rolemap') or {}).get(h.get('style'))
    if to and not str(to).startswith('H'):
        return False
    kept = {(x.get('page'), ' '.join(str(x.get('text') or '').split())) for x in log.get('text_rules_refused') or []}
    missed = rulemisses.inactive(log)
    for n, r in enumerate(
        (wo.get('artifacts') or {}).get('text_rules') or [], 1
    ):  # a running-head rule whose words are the whole heading
        if n in missed:
            continue
        ps = r.get('pages') or []
        try:
            hit = r.get('regex') and text and re.search(r['regex'], text)
        except re.error:
            hit = None
        if (
            hit
            and hit.group(0).strip() == text
            and (len(ps) < 2 or (h.get('page') or 0) in pages_named(ps))
            and (h.get('page'), ' '.join(text.split())) not in kept
        ):
            return False
    return True


def _unlikely(why, rest, digest, pages):
    """What the lines left out as most likely no headings look like, and where the others are, which a person checks first (lib/headfilter.py)."""
    if not why:
        return ''
    n = sum(why.values())
    others = sorted({x['page'] for x in digest.get('not_shown_lines') or [] if not x.get('unlikely') and x.get('page')})
    if n == rest:
        return f'. {"It is" if n == 1 else "They are"} most likely not {"a heading" if n == 1 else "headings"} ({headfilter.say(why)})'
    return (
        f'. Of these, {n:,} {"is" if n == 1 else "are"} most likely not {"a heading" if n == 1 else "headings"} ({headfilter.say(why)})'
        + (f'. Check the other {rest - n:,} first, on {pages(others)}' if others else '')
    )


def boxes(pages: list[tuple[int, Any, list[dict[str, Any]], float]]) -> list[list[float]]:
    """pages: scantables.book()'s argument. Where each of its entries stands on the page, in the entries' order. The digest doesn't hold it."""
    return [
        region['bbox']
        for _page, _label, regions, _height in pages
        for region in regions
        if region['kind'] in ('table', 'unclear')
    ]


def _named(
    places: list[int], places_of_box: dict[int, tuple], offered: list[dict[str, Any]], refused: list[dict[str, Any]]
) -> dict[int, dict[str, str]]:
    """One page: {place of an entry: {'offer': id} or {'refused': id}}. An offer is the one entry in the same box. The others were refused, one after the
    other. {} when a box isn't there exactly once, or when the counts don't fit."""
    if len(offered) + len(refused) != len(places):
        return {}
    named = {}
    for offer in offered:
        same = [place for place in places if places_of_box[place] == tuple(offer.get('bbox') or ())]
        if len(same) != 1 or same[0] in named:
            return {}
        named[same[0]] = {'offer': offer['id']}
    left = [place for place in places if place not in named]
    return named | {place: {'refused': row['id']} for place, row in zip(left, refused)}


def _on_each_page(offered: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The offers page by page: one over several pages (lib/tablespan.py) stands on each of them, with the box and the rows it has there."""
    out = []
    for offer in offered:
        if not offer.get('parts'):
            out.append(offer)
            continue
        for part in offer['parts']:
            rows = part['header'] + offer['rows'][slice(*part['rows'])]
            out.append({**offer, 'page': part['page'], 'bbox': part['bbox'], 'rows': rows})
    return out


def with_ids(found: list[dict[str, Any]], table_boxes: list[list[float]], offers: dict[str, Any]) -> dict[str, Any]:
    """tablereview.offers()'s answer with an id for each refusal, and `tables`: one row for each of the digest's scan_tables (found), in their order,
    {page, offer: id} or {page, refused: id}, or the page alone when it isn't sure. table_boxes: boxes()."""
    count, refused = collections.Counter(), []
    for row in offers.get('not_offered') or []:
        count[row['page']] += 1
        refused.append({**row, 'id': f'x-{row["page"]}-{count[row["page"]]}'})
    of_box = {place: tuple(box) for place, box in enumerate(table_boxes)}
    named, offered = {}, _on_each_page(offers.get('offers') or [])
    if len(found) == len(table_boxes):
        for page in {entry['page'] for entry in found}:
            places = [place for place, entry in enumerate(found) if entry['page'] == page]
            named |= _named(
                places,
                of_box,
                [o for o in offered if o['page'] == page],
                [r for r in refused if r['page'] == page],
            )
    return {
        **offers,
        'not_offered': refused,
        'tables': [{'page': entry['page'], **named.get(place, {})} for place, entry in enumerate(found)],
    }


Answer = tuple[str, str]  # (offer id, '') or ('', why the table can't be built)


def _by_id(
    entries: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    offered: list[dict[str, Any]],
    refused: list[dict[str, Any]],
) -> list[Answer]:
    """One page: the answers of its entries, by the ids that with_ids() gave them. [] unless the page's ids are there exactly once each."""
    answers = {('offer', o.get('id')): (o.get('id'), '') for o in offered} | {
        ('refused', r.get('id')): ('', r.get('why')) for r in refused
    }
    named = [(kind, row[kind]) for row in rows for kind in ('offer', 'refused') if row.get(kind)]
    if (
        len(answers) != len(offered) + len(refused)
        or len(rows) != len(entries)
        or any(('offer' in row) == ('refused' in row) for row in rows)
    ):
        return []
    if len(set(named)) != len(named) or set(named) != set(answers):
        return []
    return [answers[name] for name in named]


def _rows_apart(entry: dict[str, Any], offer: dict[str, Any]) -> int:
    return abs((entry.get('rows') or 0) - len(offer.get('rows') or []))


def _by_look(
    entries: list[dict[str, Any]], offered: list[dict[str, Any]], refused: list[dict[str, Any]]
) -> list[Answer]:
    """One page of a run whose audit gave no ids: the answers of its entries, by caption, columns and rows. [] when two entries fit an offer
    equally well, or when several are left with different reasons: which reason belongs to which isn't known."""
    answers = {}
    for offer in offered:
        fit = [
            place
            for place, entry in enumerate(entries)
            if entry.get('caption') == offer.get('caption') and entry.get('cols') == len(offer.get('cols') or [])
        ]
        nearest = min((_rows_apart(entries[place], offer) for place in fit), default=None)
        best = [place for place in fit if _rows_apart(entries[place], offer) == nearest]
        if len(best) != 1 or best[0] in answers:
            return []
        answers[best[0]] = (offer['id'], '')
    left = [place for place in range(len(entries)) if place not in answers]
    if len(left) != len(refused) or len({row.get('why') for row in refused}) > 1:
        return []
    answers |= {place: ('', row.get('why')) for place, row in zip(left, refused)}
    return [answers[place] for place in range(len(entries))]


def buildable(found: list[dict[str, Any]], offers: dict[str, Any] | None) -> dict[int, Answer]:
    """{id(entry): (offer id, '') or ('', why not)} for the digest's scan_tables, by what the audit kept for the review page (lib/tablereview.py): every
    entry is offered there or not_offered with a reason. An entry isn't in it when that isn't known: the run has no such file, the file doesn't fit the
    entries, or two of the page's tables can't be told apart."""
    offers = offers or {}
    offered = _on_each_page(offers.get('offers') or [])
    refused, tables = offers.get('not_offered') or [], offers.get('tables')
    if len(offered) + len(refused) != len(found):
        return {}
    with_names = isinstance(tables, list)
    if with_names and [row.get('page') for row in tables] != [entry.get('page') for entry in found]:
        return {}
    known = {}
    for page in {entry.get('page') for entry in found}:
        here = [entry for entry in found if entry.get('page') == page]
        built, by_hand = ([row for row in rows if row.get('page') == page] for rows in (offered, refused))
        answers = (
            _by_id(here, [row for row in tables if row.get('page') == page], built, by_hand)
            if with_names
            else _by_look(here, built, by_hand)
        )
        known |= {id(entry): answer for entry, answer in zip(here, answers)}
    return known


def _entries_of(built: dict[str, Any], entries: list[dict[str, Any]], can: dict[int, Answer]) -> list[dict[str, Any]]:
    """The entry of a table that was built, or its entries, one on each of its pages: by its id, else the only one of its page with this caption and
    these columns, or the only one of its page. [] when it isn't known. An entry whose id is known to be another one is never taken."""
    if built.get('pages'):
        return [entry for entry in entries if can.get(id(entry), ('', ''))[0] == built.get('id')]
    here = [entry for entry in entries if entry.get('page') == built.get('page')]
    if built.get('id'):
        named = [entry for entry in here if can.get(id(entry), ('', ''))[0] == built['id']]
        if named:
            return named[:1]
        here = [entry for entry in here if not can.get(id(entry), ('', ''))[0]]
    alike = [
        entry
        for entry in here
        if entry.get('caption') == built.get('caption') and entry.get('cols') == built.get('cols')
    ]
    found = alike or here
    return found if len(found) == 1 else []


def _built_beside(count: int) -> str:
    """For the line of a table on a page where a table was built that can't be told from it."""
    if not count:
        return ''
    return f". {n_of(count, 'table')} of this page {'was' if count == 1 else 'were'} built already, and it isn't known which"


def _carries_on(entry: dict[str, Any], pages: Any) -> str:
    before = entry.get('continues') or {}
    return f'; may carry on from {pages([before["page"]])} ({before.get("why")})' if before.get('page') else ''


def _hidden_beside(found: list[dict[str, Any]], offers: dict[str, Any], pages: Any) -> dict[int, str]:
    """{id(entry): what stands beside this table and is hidden from a screen reader}, for the digest's scan_tables (scantables.hidden_headings())."""
    out = collections.defaultdict(str)
    for row in offers.get('hidden') or []:
        page = row['page']
        if 'table' in row:
            here = [entry for entry in found if entry.get('page') == page][row['table'] :][:1]
            words = [f'"{row[key]}"' for key in ('hidden_title', 'hidden_names', 'hidden_below') if row.get(key)]
            said = f'. Hidden from a screen reader beside it: {", ".join(words)}'
        else:
            here = [entry for entry in found if entry.get('page') == page - 1][-1:]
            here = here or [entry for entry in found if entry.get('page') == page + 1][:1]
            said = f'. Another part of it on {pages([page])} shows only with lines that are hidden from a screen reader'
        for entry in here:
            out[id(entry)] += said
    return out


def _look_at_each(can: dict[int, Answer], left: list[dict[str, Any]]) -> str:
    """What to do when it isn't known for every table whether the review page can build it. left: those that nobody left as ordinary text."""
    if any(can.get(id(entry), ('', ''))[0] for entry in left):
        return (
            'look at each page. The tables whose line says so can still be built under "Tables on Scanned Pages" on the review page. '
            'Tag the other real tables by hand.'
        )
    return 'look at each page and tag the real tables by hand.'


def _like_text(
    figures: list[dict[str, Any]], log: dict[str, Any], offers: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The page pictures that look like text and are still pictures, and why the review page can't treat some of them as text. The digest marks pages
    of plain text; pages of tables and forms are known only from the offers (lib/textclumps.py)."""
    done = {row.get('obj') for row in (log.get('text_pages') or {}).get('as_text') or []}
    offered = {row.get('obj') for row in offers.get('offers') or []}
    left = [f for f in figures if (f.get('looks_like_text') or f.get('obj') in offered) and f.get('obj') not in done]
    return left, {row.get('obj'): row['why'] for row in offers.get('not_offered') or [] if row.get('why')}


def headers_say(k):
    if k == 'flatten':
        return 'converted to text'
    if k is None:
        return 'without a decision'
    said = [n_of(n, one) for n, one in zip(k, ('header row', 'header column')) if n]
    return 'with ' + (' and '.join(said) or 'no headers')


def findings(digest, wo, log, pages, full=None, hidden=None, run=None, left=None, offers=None, text_offers=None):
    """pages(list of page numbers) -> their words ("PDF 9 (printed 3), PDF 12"). hidden: hiddenlines.to_check() of an untagged original.
    left(kinds, targets=…, page=…) -> (how many of them a person chose to leave as they are, "by … on …"): review/leftasis.py's who(). They stay findings.
    offers, text_offers: what the review page can build or treat as text (lib/tablereview.py and textpages.py's files)."""
    out = []
    left_by = left or (lambda *a, **k: (0, ''))

    def add(name, slug, detail, title, intro, lines):
        out.append({'name': name, 'slug': slug, 'detail': detail, 'title': title, 'intro': intro, 'lines': lines})

    span = lambda r: list(range(r[0], r[1] + 1))
    kept = lambda k: digest.get(k) or (full or {}).get(
        k
    )  # decide.py's cut writes them into the digest; an older run has them in fulltext.json
    more = (run or {}).get('more_passes') or {}
    asked = more.get('items') or {}
    left = {
        k: v
        for k, v in (digest.get('left_out') or {}).items()
        if isinstance(v, dict) and v['total'] - v['shown'] > (asked.get(k) or 0)
    }
    gone = {l['obj']: l for l in digest.get('lists_not_shown') or []}

    def outermost(l):
        while l.get('inside') in gone:
            l = gone[l['inside']]
        return l

    within = (
        [] if asked.get('lists') else [l for l in gone.values() if outermost(l).get('inside')]
    )  # the list around these was shown, so left_out doesn't count them
    if left or within:
        lines = []
        short = []
        again = bool(
            (run or {}).get('answer_saved')
        )  # again: the numbers are today's, not those of the list the AI saw then
        only = (
            left.get('heading_candidates') if len(left) == 1 and not within else None
        )  # nothing but lines the checks judged unlikely was left out
        judged = (
            (only.get('unlikely') or {})
            if only
            and sum((only.get('unlikely') or {}).values())
            == only['total'] - only['shown'] - (asked.get('heading_candidates') or 0)
            else {}
        )
        for k, v in left.items():
            ps = sorted({p for r in v.get('pages_not_shown') or [] for p in span(r)})
            one, many = KINDS.get(k, (k, k))
            unseen = (
                digest.get('not_shown_lines')
                if k == 'heading_candidates'
                else kept('headings_not_shown')
                if k == 'headings'
                else [l for l in kept('lists_not_shown') or [] if not l.get('inside')]
                if k == 'lists'
                else None
            ) or []
            if asked.get(k) and k == 'heading_candidates':
                unseen = [x for x in unseen if x.get('unlikely')]  # the likely ones went into additional requests
            rest = v['total'] - v['shown'] - (asked.get(k) or 0)
            if len(unseen) == rest:
                ps = sorted(
                    {x['page'] for x in unseen if x.get('page')}
                )  # the lines' own pages: the note's stretches run across pages between them
            inside = (
                (kept('lists_inside_not_shown') or 0) - len(within) if k == 'lists' else 0
            )  # 150r L2: lists inside those
            if inside:
                ps = sorted(
                    {
                        *ps,
                        *(
                            l['page']
                            for l in gone.values()
                            if l.get('inside') and not outermost(l).get('inside') and l.get('page')
                        ),
                    }
                )
            total, shown, them = (
                n_of(v['total'], one, many),
                v['total'] - rest,
                'it for no heading' if rest == 1 else 'them for no headings',
            )
            where = (f', and {n_of(inside, one, many)} inside {"it" if rest == 1 else "them"}' if inside else '') + (
                f', on {pages(ps)}' if ps else ''
            )
            if judged and again:
                brief, text = (
                    f'{n_of(rest, "line")} left out by the current checks, which take {them}',
                    f'{total}, {rest:,} of them left out by the current checks{where}',
                )
            elif judged:
                brief, text = (
                    f'{n_of(rest, "line")} not sent to the AI: the automated checks take {them}',
                    f'{total}, {shown:,} sent to the AI'
                    + (f'. The other {rest:,} {"is" if rest == 1 else "are"} on {pages(ps)}' if ps else ''),
                )
            elif again:
                brief, text = (
                    f'{total}, {rest:,} over the current limit',
                    f'{total}, {rest:,} of them over the current limit{where}{_unlikely(v.get("unlikely"), rest, digest, pages)}',
                )
            else:
                brief, text = (
                    f'{total}, {shown:,} shown to the AI',
                    f'{total}, {shown:,} shown to the AI. The AI was not shown the other {rest:,}{where}{_unlikely(v.get("unlikely"), rest, digest, pages)}',
                )
            short.append(brief)
            lines.append((text, ps))
        if within:
            ps = sorted({l['page'] for l in within if l.get('page')})
            short.append(f'{n_of(len(within), "list")} inside other lists')
            lines.append(
                (
                    f'{n_of(len(within), "list")} inside other lists. The AI was shown the outer list, not {"this one" if len(within) == 1 else "these"}'
                    + (f', on {pages(ps)}' if ps else ''),
                    ps,
                )
            )
        one = left.get('heading_candidates') or {}
        heads = (
            not within
            and len(left) == 1
            and bool(one)
            and one.get('at_page_edge') == one['total'] - one['shown'] - (asked.get('heading_candidates') or 0)
        )
        saved = (
            ' This run used an answer that was saved earlier. The numbers are the current ones, and the AI may have been shown another selection then.'
            if again
            else ''
        )
        add(
            LISTS,
            'lists',
            '; '.join(short),
            'Lines not sent to the AI' if judged else 'Not shown to the AI',
            (
                (
                    f'the automated checks take these lines for no headings: {headfilter.they(judged)}. '
                    if judged
                    else ''
                )
                + ('T' if judged else 't')
                + 'hese lines at the top or bottom of their page are its page number, carry it, or come back on the pages around it. Each keeps its tag, unless a hiding rule hides the line.'
                if heads
                else f'the automated checks take these lines for no headings: {headfilter.they(judged)}. They keep the tags they had.'
                if judged
                else 'by the current limits, not all of these would be shown to the AI. Check them on these pages.'
                if again
                else 'the AI did not see all of these, so nothing was decided about the rest. They keep the tags they had; check them on these pages.'
            )
            + saved,
            lines,
        )
        if heads:
            out[-1]['fine'] = True  # nothing that may be a heading was left out: said, not counted
    st = list(digest.get('scan_tables') or [])
    can, beside = buildable(st, offers), _hidden_beside(st, offers or {}, pages)
    unplaced = collections.Counter()  # page: tables built there that can't be told from others of the page
    for b in (log.get('tables_from_scans') or {}).get('built') or []:  # built by a person's approval: no longer missing
        done = {id(entry) for entry in _entries_of(b, st, can)}
        if not done:
            unplaced[b.get('page')] += 1
        st = [x for x in st if id(x) not in done]
    if st:
        sure, unsure = [x for x in st if x.get('kind') == 'table'], [x for x in st if x.get('kind') != 'table']

        def kept_text(x):  # who left it as ordinary text on the review page
            if id(x) in can:
                return left_by(('scan_table',), targets=(can[id(x)][0],))[1] if can[id(x)][0] else ''
            k, who = left_by(('scan_table',), page=x['page'])
            return who if k == sum(1 for y in st if y.get('page') == x['page']) else ''

        def ways(x):
            return (
                ''
                if id(x) not in can or kept_text(x)
                else '. Can still be built on the review page'
                if can[id(x)][0]
                else f". Can't be built on the review page: {can[id(x)][1]}"
            )

        def one(x):
            who = kept_text(x)
            return (
                f'{pages([x["page"]])}: {"likely a table" if x.get("kind") == "table" else "tabular in part, unclear"}, about {x.get("rows")} rows × {x.get("cols")} columns'
                + (f', "{x["caption"]}"' if x.get('caption') else '')
                + (f' ({", ".join(x.get("why") or [])})' if x.get('why') else '')
                + _carries_on(x, pages)
                + (f'. Left as ordinary text {who}' if who else '')
                + beside.get(id(x), '')
                + ways(x)
                + _built_beside(unplaced[x['page']]),
                [x['page']],
            )

        known = all(id(x) in can for x in st)
        text = sum(1 for x in st if kept_text(x))
        build = sum(1 for x in st if known and can[id(x)][0]) - text
        hand = len(st) - build - text
        said = (
            ([f'{build:,} can still be built on the review page'] if build else [])
            + ([f'{hand:,} {"has" if hand == 1 else "have"} to be tagged by hand'] if hand else [])
            + ([f'{text:,} left as ordinary text'] if text else [])
        )
        add(
            TABLES,
            'tables',
            ' · '.join(
                (
                    [
                        f'{n_of(len(sure), "likely printed table")} with no table tag ({pages([x["page"] for x in sure])})'
                    ]
                    if sure
                    else []
                )
                + (
                    [f'{n_of(len(unsure), "area")} tabular in part, unclear ({pages([x["page"] for x in unsure])})']
                    if unsure
                    else []
                )
                + ([', '.join(said)] if known else [])
            ),
            'Printed tables with no table tag',
            'their words stand in rows and columns on the scan, but a screen reader reads them as ordinary text. Read from positions only: '
            + (
                _look_at_each(can, [x for x in st if not kept_text(x)])
                if not known
                else 'compare each with its page. '
                + (
                    'Those that can still be built are under "Tables on Scanned Pages" on the review page. '
                    if build
                    else ''
                )
                + (
                    f'{"The others" if build or text else "The real tables"} are to be tagged by hand after the review{", where the page holds a table" if build or text else ""}: each line gives the reason.'
                    if hand
                    else ''
                )
            ).strip(),
            [one(x) for x in st],
        )
    hs = [h for h in digest.get('headings') or [] if h.get('running_head') and still_heading(h, wo, log)]
    if hs:
        likely = [h for h in hs if h['running_head'] == 'likely']
        unclear = len(hs) - len(likely)
        add(
            HEADS,
            'heads',
            _and(([f'{len(likely):,} likely'] if likely else []) + ([f'{unclear:,} unclear'] if unclear else []))
            + f' on {pages([h.get("page") for h in hs])}',
            'Headings that look like running heads',
            'the same line comes back at the top of nearby pages. "Unclear" may be the real heading that the running head repeats. Check each one.',
            [
                (
                    f'"{" ".join(str(h.get("text") or "").split())}" · {pages([h.get("page")])} · {h["running_head"]}',
                    [h.get('page')],
                )
                for h in hs
            ],
        )
    en = digest.get('empty_notes') or {}
    if en.get('count'):
        tags = (
            "all of the book's Note tags"
            if en.get('note_tags') == en['count']
            else f'of {en.get("note_tags"):,}'
            if en.get('note_tags')
            else ''
        )
        add(
            NOTES,
            'notes',
            f'{n_of(en["count"], "Note tag")} with nothing inside' + (f' ({tags})' if tags else ''),
            'Note tags with nothing inside',
            'a screen reader gets nothing from them. Check how the printed notes are tagged.',
            [
                (
                    f'{n_of(en["count"], "empty Note tag")}'
                    + (f', on pages including {pages(en["pages"])}' if en.get('pages') else ''),
                    en.get('pages') or [],
                )
            ],
        )
    flat = {x.get('obj') for x in wo.get('flatten') or []}
    read = {x.get('obj'): x for x in wo.get('tables') or []}
    tables = tablegroups.all_tables(digest)
    by = {t['obj']: t for t in tables}
    lines = []
    for t in tables:
        if t['obj'] in flat:
            continue
        m = t.get('may_continue') or {}
        none = (read.get(t['obj']) or {}).get('no_headers') is True
        before = by.get(m.get('obj'))
        if m or none:
            lines.append(
                (
                    f'{pages([t.get("page")])}: prints no column names'
                    + (f' and may carry on the table on {pages([before.get("page")])}' if before else '')
                    + ". If it does, link its cells to that table's headers by hand",
                    [t.get('page')],
                )
            )
    for x in log.get('table_rows_to_check') or []:
        lines.append(
            (
                f'{pages([x.get("page")])}: row{"s" if len(x["rows"]) > 1 else ""} {_and([str(r + 1) for r in x["rows"]])} repeat{"" if len(x["rows"]) > 1 else "s"} the column names in the middle of '
                'the page. Left as data: make them headers by hand if they are column names',
                [x.get('page')],
            )
        )
    if lines:
        add(
            COLUMNS,
            'columns',
            f'{n_of(len(lines), "table")} to check on {pages([p for _, ps in lines for p in ps])}',
            'Tables whose column names need a look',
            'a cell with no header is read out without its column name.',
            lines,
        )
    lost = {
        o for f in more.get('failed') or [] for o in f.get('objs') or []
    }  # tables of a request that did not finish: listed for a person already
    uneven = tablegroups.uneven([t for t in tables if t['obj'] not in lost], wo)
    lines = []
    for g in uneven:
        ts = [t for x in g.values() for t in x]
        row = tablegroups.first_row(ts[0])
        row = row[:80].rstrip() + '…' if len(row) > 80 else row
        lines.append(
            (
                f'{len(ts):,} tables with the first row "{row}": '
                + '; '.join(
                    f'{len(x):,} {headers_say(k)} ({pages([t.get("page") for t in x])})'
                    for k, x in sorted(g.items(), key=lambda kx: -len(kx[1]))
                ),
                sorted({t['page'] for t in ts if t.get('page')}),
            )
        )
    if lines:
        add(
            ALIKE,
            'alike',
            f'{n_of(len(lines), "group")} of alike tables with different headers on {pages(sorted({p for _, ps in lines for p in ps}))}',
            'Tables that look alike with different headers',
            'they have the same number of columns and the same first row, but were not treated the same way. Both may be right: compare them with the pages.',
            lines,
        )
    figs = digest.get('figures') or []
    ph = [f for f in figs if f.get('photographs')]
    tx, no = _like_text(figs, log, text_offers or {})
    if ph:
        add(
            PHOTOS,
            'photographs',
            f'{n_of(len(ph), "page scan holds", "page scans hold")} several photographs under one description ({pages([f.get("page") for f in ph])})',
            'Several photographs under one description',
            'the page is one picture in the PDF, so one description must cover all of them.',
            [(f'{pages([f.get("page")])}: {photo_words(f["photographs"])}', [f.get('page')]) for f in ph],
        )
    if tx:
        add(
            TEXT_PAGES,
            'text-pages',
            f'{n_of(len(tx), "page")} ({pages([f.get("page") for f in tx])})',
            'Pictures that look like pages of plain text',
            'almost nothing is printed on them besides lines of text. Nothing was hidden because of it. A page without this mark can still be plain text.',
            [
                (
                    pages([f.get('page')])
                    + (
                        f': kept as a picture {w}'
                        if (w := left_by(('text_page',), targets=(f.get('obj'),))[1])
                        else f" can't be treated as text on the review page: {no[f['obj']]}"
                        if f.get('obj') in no
                        else ''
                        if f.get('looks_like_text')
                        else ': text with ruled lines. Can be treated as text on the review page'
                    ),
                    [f.get('page')],
                )
                for f in tx
            ],
        )
    done = (
        {x.get('obj') for x in wo.get('actual_text') or [] if str(x.get('text') or '').strip()}
        | {x.get('obj') for x in wo.get('alt') or [] if str(x.get('alt') or '').strip()}
        | {
            x.get('obj')
            for x in (wo.get('artifacts') or {}).get('elements') or []
            if glyphtext.is_person_decision(wo, x)
        }
    )
    gs = [(i, [p for p in g['places'] if p['obj'] not in done]) for i, g in enumerate(symbols(full or {}, digest), 1)]
    gs = [(i, ps) for i, ps in gs if ps]
    if gs:
        ps = [p for _, g in gs for p in g]

        def without(g):
            k, who = left_by(('actual_text',), targets={p['obj'] for p in g})
            return (
                ''
                if not k
                else f'. Left without text {who}'
                if k == len(g)
                else f'. {n_of(k, "place")} of these {len(g):,} left without text {who}'
            )

        add(
            SYMBOLS,
            'symbols',
            f'{n_of(len(ps), "symbol")} inside words on {n_of(len({p["page"] for p in ps}), "page")}, {n_of(len(gs), "different drawing")}: {pages([p["page"] for p in ps])}',
            'Symbols inside words with no text',
            'each is a letter or sound mark drawn as a tiny picture, so a screen reader skips it in the middle of the word. No text is suggested, because no AI may '
            'write the document\'s text. On the review page, "Symbols Inside Words" shows each drawing: a person enters what it stands for. ▯ marks its place.',
            [
                (
                    f'Drawing {i}, {n_of(len(g), "place")}: '
                    + ' · '.join(f'{pages([p["page"]])} "{p["before"] or ""}▯{p["after"] or ""}"' for p in g)
                    + without(g),
                    sorted({p['page'] for p in g if p['page']}),
                )
                for i, g in gs
            ],
        )
    groups, many = (
        plainwhy.hidden_groups(hidden or {}),
        {int(p): n for p, n in ((hidden or {}).get('many') or {}).items()},
    )
    if groups or many:
        add(
            HIDDEN,
            'hidden',
            n_of(len({p for _, ps in groups for p in ps} | set(many)), 'page'),
            HIDDEN_ROW,
            "the auto-tagger marked them as decoration before the AI saw the book, and no decision of the AI hid them. They don't look like running heads or page numbers, so they may be part of the text. "
            'Compare each with its page. A line that belongs to the text requires a tag.',
            [(f'"{t}": {pages(ps)}', ps) for t, ps in groups]
            + [
                (
                    f'{pages([p])}: {many[p]:,} lines that may belong to a map, a diagram or a table. {plainwhy.MANY}',
                    [p],
                )
                for p in sorted(many)
            ],
        )
    return out
