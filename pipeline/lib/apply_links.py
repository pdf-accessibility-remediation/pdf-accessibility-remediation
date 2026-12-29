"""apply_links.py: links: their tags, their alt text, and the words that say where they go.

op_links(run, spec)              each link's area tied to its printed words
op_link_text(run, spec)          an empty link tag around the words under its area
describe_url_links(run, …)       a link that prints only an address
links_as_they_were(run), settle_link_alts(run), drop_link_alts(run)    an alt text that says less than the printed words goes
name_links(run), name_contents_links(run)    links that said "link object", and links in a contents entry
space_heading_links(run)         a heading's link says the heading's accepted spoken text where only the spaces differ
"""

import collections, decimal, re
from collections.abc import Callable, Iterator
from typing import Any

import pikepdf

from lib import inputrole, langreq, licencelinks, linkalts, linknames, listrule
from lib.apply_back import _bm_type
from lib.apply_figures import readable
from lib.apply_forms import _form_check, drawn_here, elem_of, form_of, form_slot_why, index_set, kid_for, run_spoken
from lib.apply_language import lang_refuse, unspoken_owner
from lib.apply_parts import alt_goes, live_types, run_owner
from lib.apply_run import PG, ApplyRun, guarded, ok
from lib.apply_spoken import _on, _sp_under, hy_off, undo_whole_tag
from lib.apply_text import GT, desc_runs, elem_gaptext, pages_of
from lib.apply_tree import (
    S,
    all_elems,
    elem_text,
    is_container,
    is_elem,
    is_objr,
    kids,
    mapped,
    mc_entry_index,
    mcr,
    new_elem,
    nt_find,
    pt_set,
    pt_set_key,
    pt_set_mcid,
    reindex,
    run_of,
    same,
    set_kids,
    tree_set,
    without,
)
from lib.sections import excerpt


def setup(run: ApplyRun) -> None:
    run.ALT_GOES = {}  # {a link with printed text that its alt text would hide from a reader: (the tag, that alt text, why)}
    run.NAMED_BY_PICTURE = set()  # the "link object" links without printed text whose picture says something
    run.ENTRY_OF = {}  # {a link that still says "link object": the printed text of the contents entry it stands in}
    run.NAMED = {}
    if '/Names' in run.pdf.Root and '/Dests' in run.pdf.Root.Names:
        _walk_names(run, run.pdf.Root.Names.Dests)
    if '/Dests' in run.pdf.Root:
        for k, v in run.pdf.Root.Dests.items():
            run.NAMED[str(k).lstrip('/').encode()] = v
    run.LINK_SAID = []  # each link with the words its description was made from (_nl_links)
    run.LINK_PLACES = {}  # {the area of each of those links: the place that it led to then}
    run.NAMED_LINKS = {}  # {a link that said "link object": (its tag, what review.md lists about its new name)}
    run.SENTENCE_OF = {}  # {a link's area: what review.md lists about its description that was only a URL}


def _page_of_tag(run: ApplyRun, tag: pikepdf.Dictionary, above: int | None) -> int | None:
    return run.eff_pg.get(tag.objgen, above)


def _chars_of_run(run: ApplyRun, place: tuple) -> list[dict]:
    return run.RI.chars_at(*place)


def _why_alt_goes(run: ApplyRun, link: pikepdf.Dictionary) -> str:
    """linkalts.why_it_goes() for a tag of the PDF as it stands now, as long as its text can be read by its marks (before fix_language_parts)."""
    return linkalts.why_it_goes(
        link,
        run.eff_pg.get(link.objgen),
        linkalts.Reader(run.bind(_page_of_tag), run.bind(run_of), run.bind(_chars_of_run)),
    )


def links_as_they_were(run: ApplyRun) -> None:
    """#227 (301q row 10, 304r): before any step, the links whose alt text says less than their printed words (lib/linkalts.py). It goes at the end
    of the run; until then every step treats the link's words as read (unspoken_owner). settle_link_alts() asks again before anything is written."""
    now = live_types(run)
    links = [e for e, _parent in all_elems(run) if '/Alt' in e and now(S(e)) == 'Link']
    places = collections.Counter(e.objgen for e in links)
    for e in links:
        why = _why_alt_goes(run, e) if places[e.objgen] == 1 else ''
        if why:
            run.ALT_GOES[e.objgen] = (e, str(e.Alt), why)


def settle_link_alts(run: ApplyRun) -> None:
    """Right before the language step writes its Spans, when every step that moves or hides text is done and the text can still be read by its marks:
    each alt text of links_as_they_were() is asked about again, as the tags stand now. One that stays after all (its words were hidden, another
    step gave the link a name, the tag is a figure now) hides its words, so nothing may be written for them: what is planned there is refused, and
    a whole run's language tag is taken back. After this the answer is final: a trial, the language step and the end of the run go by it."""
    reindex(run)
    now = live_types(run)
    for og, (link, _alt, why) in list(run.ALT_GOES.items()):
        in_tree = og in run.parent_of
        if in_tree and alt_goes(run, link) and now(S(link)) not in ('Figure', 'Formula') and _why_alt_goes(run, link):
            if why == 'placeholder' and now(S(link)) == 'Link' and not names_a_link(said_without_alt(run, link)):
                run.NAMED_BY_PICTURE.add(og)
            continue
        del run.ALT_GOES[og]
        if in_tree and '/Alt' in link:
            _nothing_said_under(run, link)
    for link, _parent in all_elems(run):
        if '/Alt' in link and now(S(link)) == 'Link' and is_placeholder(str(link.Alt)) and not alt_goes(run, link):
            _keep_entry(run, link, now)


def _keep_entry(run: ApplyRun, link: pikepdf.Dictionary, now: Callable[[str], str]) -> None:
    """For name_links(): the printed text of the contents entry that this link stands in, as long as it can be read by its marks."""
    up = run.parent_of.get(link.objgen)
    while up is not None and up.objgen in run.parent_of and now(S(up)) not in ('TOCI', 'TOC'):
        up = run.parent_of[up.objgen]
    if up is not None and now(S(up)) == 'TOCI':
        run.ENTRY_OF[link.objgen] = elem_text(run, up)


def _nothing_said_under(run: ApplyRun, link: pikepdf.Dictionary) -> None:
    """Take back or refuse what the language, hyphen and split-word steps placed under a link whose alt text is read instead (as spoken_whole does
    for a heading's own spoken text). Before fix_language_parts, so nothing but whole-run tags is written yet."""
    why = langreq.SPOKEN_WHY
    for phrase in run._HY_PHRASES:
        if run.HY_ON.get(phrase['hyphen']) and _sp_under(run, phrase['owner'], link):
            hy_off(run, phrase['hyphen'], why)
    for (pno, mcid), parts in run._LANG_SPLITS.items():
        if not _sp_under(run, elem_of(run, pno, mcid), link):
            continue
        for part in parts:
            if 'hyphen' in part or part.get('spoken_refused') or not _on(run, part):
                continue
            part['spoken_refused'] = True
            if 'phrase' not in part:  # a phrase is refused once, below
                lang_refuse(run, pno, mcid, why, part)
    for phrase in run._LANG_PHRASES:
        if phrase.get('spoken_refused') or not _on(run, phrase) or not _sp_under(run, phrase['owner'], link):
            continue
        phrase['spoken_refused'] = True
        place = phrase.get('place') or {}
        refused = {'text': phrase['form'], 'lang': phrase['lang'], 'key': place.get('key'), 'pid': place.get('pid')}
        if place.get('pieces'):
            refused.update(piece=place['piece'], pieces=place['pieces'])
        lang_refuse(run, phrase['page'], phrase['segs'][0][0], why, refused)
    for pno, mcid in [whole for whole in run._LANG_UNDO if _sp_under(run, elem_of(run, *whole), link)]:
        undo_whole_tag(run, pno, mcid, why)


def drop_link_alts(run: ApplyRun) -> None:
    """The alt texts that settle_link_alts() let go, and no others, last, so that no step sees a change. Asked by the tags as they are now: a link
    whose words are all hidden since keeps its alt text, and then nothing was written for them either. "link object" is counted by itself (#227),
    and name_links() takes it from a link that only a picture names, and gives a name to the links that still say it."""
    reindex(run)
    placeholders, gone = [], []
    for og, (link, alt, why) in run.ALT_GOES.items():
        if (
            og in run.NAMED_BY_PICTURE
            or og not in run.parent_of
            or not alt_goes(run, link)
            or not desc_runs(run, link, run.eff_pg.get(og))
        ):
            continue
        del link['/Alt']
        page = min(pages_of(run, link, run.eff_pg.get(og)) - {None}, default=None)
        if why == 'placeholder':
            placeholders.append(page)
        else:
            gone.append({'page': page, 'alt': linkalts.shown(alt), 'why': why})
    if placeholders:
        run.log['link_placeholders'] = {'count': len(placeholders), 'pages': sorted(set(placeholders) - {None})}
        ok(run, 'link: placeholder alt text taken away', len(placeholders))
    if gone:
        run.log['link_alts'] = sorted(gone, key=lambda x: x['page'] or 0)
        ok(run, 'link: alt text that said less than the printed words taken away', len(gone))


is_placeholder, names_a_link = linkalts.placeholder, linkalts.names


def said_without_alt(run: ApplyRun, e, depth=0):
    """What a reader says for a tag without its alt text: the spoken text of the tag or of a tag inside it goes before the print."""
    if '/ActualText' in e or depth > 30:
        return str(e.get('/ActualText', ''))
    pg = run.eff_pg.get(e.objgen)
    runs = [k if is_elem(run, k) else run_of(run, k, pg) for k in kids(run, e)]
    return ' '.join(
        said_without_alt(run, k, depth + 1)
        if is_elem(run, k)
        else ''.join(c['text'] for c in run.RI.chars_at(*k) if readable(c))
        for k in runs
        if is_elem(run, k) or k and k[0]
    )


def link_target(run: ApplyRun, a):
    """Where a link leads: its web address, its page in the book, or None: missing, outside the book, a script or a file, or two places."""
    act = a.get('/A')
    uri = str(act.get('/URI', '')).strip() if act is not None and str(act.get('/S')) == '/URI' else ''
    try:
        dp = dest_page(run, a)
        if act is None or '/Dest' not in a:
            return uri or dp
        d = dest_page(run, pikepdf.Dictionary(Dest=a.Dest))
        return dp if dp == d and not uri else None
    except Exception:
        return None  # a target written in a way that can't be read


def own_entry(said, entry):
    """A contents link's description without the words of the entry above that its area touches: said ends with the whole entry the link stands in."""
    m = re.fullmatch(r'(.*), page (\w+)', said, re.S)
    full, own = (f'{m[1]} {m[2]}' if m else said), ''.join(entry.split())
    if not any(map(str.isalpha, own)) or not ''.join(full.split()).endswith(own):
        return said
    at = len(full)
    left = len(own)
    while left:
        at -= 1
        left -= not full[at].isspace()
    return said[at:] if at < len(m[1] if m else said) else said


def name_links(run: ApplyRun):
    """#227, levels 2 and 3: a link that still says "link object" has no printed words. A picture in it with an alt text of its own names
    it; else its description does, where the link leads somewhere that can be read. A web link whose description doesn't hold its
    address, or whose areas say the address and pieces of it, takes the address as both: the words under its area are often parts of
    other lines. The other links stay as they are and are listed."""
    now, unnamed, on_page, unsaid = live_types(run), [], {}, []

    def told(e):
        return any(
            is_elem(run, k) and (any(names_a_link(str(k[x])) for x in ('/Alt', '/ActualText') if x in k) or told(k))
            for k in kids(run, e)
        )

    for og in [og for og, (e, _) in run.NAMED_LINKS.items() if og not in run.parent_of]:
        del run.NAMED_LINKS[og]  # its page part was hidden or taken out since
    for e, _ in all_elems(run):
        # its words were hidden since
        lost = e.objgen != (0, 0) and e.objgen in run.NAMED_LINKS and not desc_runs(run, e, run.eff_pg.get(e.objgen))
        if not lost and not ('/Alt' in e and now(S(e)) == 'Link' and is_placeholder(str(e.Alt))):
            continue
        run.NAMED_LINKS.pop(e.objgen, None)
        on = [k.Obj for k in kids(run, e) if is_objr(run, k)]
        if not on_page:
            on_page.update({a.objgen: q for q, pg in enumerate(run.pages, 1) for a in pg.obj.get('/Annots') or []})
        p = on and on_page.get(on[0].objgen) or run.eff_pg.get(e.objgen)
        if told(e):
            del e['/Alt']
            run.NAMED_LINKS[e.objgen] = (e, {'page': p, 'name': None, 'from': 'picture'})
            continue
        to = {link_target(run, a) for a in on}
        to = to.pop() if len(to) == 1 else None
        if to is None:
            unnamed.append({'page': p})
            continue
        said = list(dict.fromkeys(re.sub(r'\s+', ' ', str(a.get('/Contents', ''))).strip() for a in on))
        name = ' '.join(said)
        # a line change cuts an address: each area says the whole of it or a piece
        pieces = isinstance(to, str) and len(said) > 1 and all(part in to for part in said)
        if not names_a_link(name):
            name = f'Go to page {run.labels.get(to, to)}' if isinstance(to, int) else to
        web = (
            isinstance(to, str)
            and re.match(r'(?:https?://|www\.)', to, re.I)
            and (to not in name or pieces)
            and not licencelinks.says(name, to)
        )
        new = to if web else own_entry(name, run.ENTRY_OF.get(e.objgen, ''))
        if new != name:
            name = new
            for a in on:
                a.Contents = pikepdf.String(name)
                unsaid.append(run.SENTENCE_OF.get(a.objgen))
        e.Alt = pikepdf.String(name)
        run.NAMED_LINKS[e.objgen] = (
            e,
            {
                'page': p,
                'name': name,
                **({'from': 'address', 'areas': [on_page.get(a.objgen) for a in on]} if web else {'from': 'target'}),
            },
        )
    if run.NAMED_LINKS:
        run.log['links_named'] = sorted((r for _, r in run.NAMED_LINKS.values()), key=lambda r: r['page'] or 0)
        ok(run, 'link: given a name', len(run.NAMED_LINKS))
    if unnamed:
        run.log['links_unnamed'] = unnamed
    if any(unsaid):
        # what a link no longer says isn't listed
        run.log['link_descriptions'] = [x for x in run.log['link_descriptions'] if not any(x is y for y in unsaid)]


def _entry_pieces(run: ApplyRun, tag: pikepdf.Dictionary, depth: int = 0) -> Iterator[str | list[dict]]:
    """What a contents entry reads, in tag order, without an entry inside it: the characters of each run, or a part's spoken text."""
    for kid in kids(run, tag):
        if not is_elem(run, kid):
            own_run = run_of(run, kid, run.eff_pg.get(tag.objgen))
            if own_run and own_run[0]:
                yield [c for c in run.RI.chars_at(*own_run) if readable(c)]
        elif _bm_type(run, kid) in ('TOC', 'TOCI') or depth > 30:
            continue
        elif '/ActualText' in kid:
            yield str(kid.ActualText)
        else:
            yield from _entry_pieces(run, kid, depth + 1)


def _entry_words(run: ApplyRun, entry: pikepdf.Dictionary) -> str | None:
    """A contents entry's own words in tag order, with spaces from gaps, without those of an entry inside it. A part with spoken text reads as
    that; None when such a part stands in an entry without space characters, where the gap beside it can't be told."""
    if '/ActualText' in entry or '/Alt' in entry:
        return None
    parts, chars = [], []
    for piece in _entry_pieces(run, entry):
        if isinstance(piece, list):
            chars += piece
            continue
        if chars:
            parts.append(GT(run, chars))
            chars = []
        parts.append(piece)
    if chars:
        parts.append(GT(run, chars))
    return ''.join(parts) if len(parts) < 2 or ' ' in ''.join(parts) else None


def _is_link_area(run: ApplyRun, kid: Any) -> bool:
    """Whether a tag's kid is the clickable area of a link."""
    return (
        is_objr(run, kid)
        and isinstance(kid.get('/Obj'), pikepdf.Dictionary)
        and str(kid.Obj.get('/Subtype')) == '/Link'
    )


def name_contents_links(run: ApplyRun) -> None:
    """#227: a link in a contents entry says that entry and its page, where the entry proves the page itself (lib/linknames.py). After name_links()
    and after the steps that build the entries: until now a link says the words under its area, which can be parts of the lines around it."""
    now = live_types(run)
    entries = [e for e, _parent in all_elems(run) if now(S(e)) == 'TOCI']
    found = [
        (e, linknames.links_of(e, run.bind(kids), run.bind(is_elem), run.bind(_is_link_area), lambda tag: now(S(tag))))
        for e in entries
    ]
    times = collections.Counter(a.objgen for _entry, areas in found for _tag, a in areas)
    fixes = (run.wo.get('links') or {}).get('toc_text_fixes') or []
    numbers = {run.CITED.get(p, label) for p, label in run.labels.items()} - {''}
    # the links whose name this run wrote; op_links() keeps the others of an edited PDF
    ours = {a.objgen for _pno, a, _text, _fix in run.LINK_SAID}
    ours |= {
        k.Obj.objgen
        for e, said in run.NAMED_LINKS.values()
        if said['from'] == 'target'
        for k in kids(run, e)
        if is_objr(run, k)
    }
    changed, kept, above = [], [], None
    for entry, areas in found:
        leads = {
            (link_target(run, a), dest_place(run, a)) if times[a.objgen] == 1 else (None, None) for _tag, a in areas
        }
        to = leads.pop()[0] if len(leads) == 1 else None
        words = _entry_words(run, entry) if isinstance(to, int) else None
        if words is None:
            continue
        for wrong, right in fixes:
            words = re.sub(wrong, right, words)
        printed = run.CITED.get(to, run.labels.get(to))
        new = linknames.said(words, printed)
        if new is None:
            continue
        unclear, above = linknames.several(words, numbers, above), printed
        if unclear:
            kept.append({'page': run.eff_pg.get(entry.objgen), 'entry': words, 'why': 'several'})
            continue
        for tag, area in areas:
            was = str(area.get('/Contents', ''))
            if area.objgen not in ours and linknames.stays(was, printed):
                continue
            name = linknames.with_own_words(was, new)
            if name == was:
                continue
            area.Contents = pikepdf.String(name)
            if '/Alt' in tag and str(tag.Alt) == was:  # name_links() gave it the same words
                tag.Alt = pikepdf.String(name)
                if tag.objgen in run.NAMED_LINKS:
                    run.NAMED_LINKS[tag.objgen][1]['name'] = name
            changed.append({'page': run.eff_pg.get(tag.objgen), 'was': was, 'now': name})
    if kept:
        run.log['links_entries_unclear'] = kept
    if changed:
        run.log['links_by_entry'] = changed
        ok(run, 'links: named by their own contents entry', len(changed))
    space_heading_links(run)


HEADING = re.compile(r'H\d?')


def _tags_under(run: ApplyRun, tag: pikepdf.Dictionary, depth: int = 0) -> Iterator[pikepdf.Dictionary]:
    """Every tag inside this one, in reading order."""
    for kid in kids(run, tag):
        if is_elem(run, kid):
            yield kid
            if depth < 30:
                yield from _tags_under(run, kid, depth + 1)


def _only_link(run: ApplyRun, heading: pikepdf.Dictionary, now: Callable[[str], str]) -> tuple | None:
    """(the Link tag, its area) of a heading that holds one link with one area, and no picture. None for any other, and for one in a contents list."""
    up = heading
    while up is not None and up.objgen in run.parent_of:
        if now(S(up)) in ('TOC', 'TOCI'):
            return None
        up = run.parent_of[up.objgen]
    inside = list(_tags_under(run, heading))
    links = [tag for tag in inside if now(S(tag)) == 'Link']
    if len(links) != 1 or any(now(S(tag)) in ('Figure', 'Formula', 'TOC', 'TOCI') for tag in inside):
        return None
    areas = [kid for kid in kids(run, links[0]) if is_objr(run, kid)]
    if len(areas) != 1 or not _is_link_area(run, areas[0]) or '/ActualText' in links[0]:
        return None
    return links[0], areas[0].Obj


def _reading_stands(run: ApplyRun, item: dict, heading: pikepdf.Dictionary, link: pikepdf.Dictionary) -> bool:
    """Whether the heading is still read as its accepted spoken text: from its own tag, or from every one of the tags on the words that differ,
    and then the link has to hold all words of the heading."""
    if item['outcome'] == 'whole':
        return str(heading.get('/ActualText', '')) == item['spoken']
    pieces = [group['spoken'] for group in item.get('groups') or []]
    if item['outcome'] != 'narrowed' or not pieces or '/ActualText' in heading:
        return False
    spoken = iter([str(tag.ActualText) for tag in _tags_under(run, heading) if '/ActualText' in tag])
    all_words = desc_runs(run, heading, run.eff_pg.get(heading.objgen))
    return all(piece in spoken for piece in pieces) and all_words == desc_runs(run, link, run.eff_pg.get(link.objgen))


def _same_place(run: ApplyRun, area: pikepdf.Dictionary) -> bool:
    """Whether a link leads to one place in this PDF, the one it led to when op_links() described it."""
    if '/AA' in area or ('/A' in area and '/Dest' in area) or not isinstance(link_target(run, area), int):
        return False
    return dest_place(run, area) == run.LINK_PLACES.get(area.objgen)


def space_heading_links(run: ApplyRun) -> None:
    """The last step for the links' names: a heading's own link says the heading's accepted spoken text where the two differ in their spaces alone.
    Only a name that this run wrote changes, with the alt text that name_links() took from it. A link without an alt text gets none."""
    reindex(run)
    now = live_types(run)
    headings = [(item, run._SP_EL.get(item['obj'])) for item in run.SPOKEN['items']]
    readings = collections.Counter(heading.objgen for _item, heading in headings if heading is not None)
    ours = {area.objgen for _pno, area, _text, _fix in run.LINK_SAID}
    found = []
    for item, heading in headings:
        if heading is None or readings[heading.objgen] != 1 or heading.objgen not in run.parent_of:
            continue
        own = _only_link(run, heading, now) if HEADING.fullmatch(now(S(heading))) else None
        if own is None or own[1].objgen not in ours or not _same_place(run, own[1]):
            continue
        name = linknames.spaced_as(str(own[1].get('/Contents', '')), item['spoken'])
        if name and _reading_stands(run, item, heading, own[0]):
            found.append((heading, *own, name))
    if not found:
        return
    held = collections.Counter(
        kid.Obj.objgen for tag, _ in all_elems(run) for kid in kids(run, tag) if is_objr(run, kid)
    )
    on_pages = collections.defaultdict(list)
    for pno, page in enumerate(run.pages, 1):
        for area in page.obj.get('/Annots') or []:
            on_pages[area.objgen].append(pno)
    changed = []
    for heading, link, area, name in found:
        page = {place[0] for place in desc_runs(run, heading, run.eff_pg.get(heading.objgen))}
        if held[area.objgen] != 1 or len(on_pages[area.objgen]) != 1 or page != set(on_pages[area.objgen]):
            continue
        was = str(area.Contents)
        if '/Alt' in link:
            _tag, row = run.NAMED_LINKS.get(link.objgen, (None, {}))
            if str(link.Alt) != was or row.get('from') != 'target' or row['name'] != was:
                continue  # another name than this run's
            link.Alt = pikepdf.String(name)
            row['name'] = name
        area.Contents = pikepdf.String(name)
        changed.append({'page': on_pages[area.objgen][0], 'was': was, 'now': name})
    if changed:
        run.log['links_by_heading'] = changed
        ok(run, 'links: given the spacing of their heading', len(changed))


def _walk_names(run: ApplyRun, node):
    if '/Names' in node:
        a = node.Names
        for j in range(0, len(a), 2):
            run.NAMED[bytes(a[j])] = a[j + 1]
    for k in node.get('/Kids') or []:
        _walk_names(run, k)


def dest_of(run: ApplyRun, a: pikepdf.Dictionary) -> pikepdf.Array | None:
    """The place in this PDF that a link leads to, as the list that names its page, or None."""
    act, d = a.get('/A'), None
    if act is not None and str(act.get('/S')) == '/GoTo':
        d = act.get('/D')
    elif '/Dest' in a:
        d = a.Dest
    if isinstance(d, pikepdf.String):
        d = run.NAMED.get(bytes(d))
    elif isinstance(d, pikepdf.Name):
        d = run.NAMED.get(str(d).lstrip('/').encode())
    if isinstance(d, pikepdf.Dictionary) and '/D' in d:
        d = d.D
    return d if isinstance(d, pikepdf.Array) and len(d) and isinstance(d[0], pikepdf.Dictionary) else None


def dest_page(run: ApplyRun, a: pikepdf.Dictionary) -> int | None:
    """The page that a link leads to in this PDF, or None."""
    d = dest_of(run, a)
    return None if d is None else run.pidx.get(d[0].objgen)


def dest_place(run: ApplyRun, a: pikepdf.Dictionary) -> tuple | None:
    """The page and the place on it that a link leads to: two links to different places of one page differ here."""
    d = dest_of(run, a)
    return (
        None
        if d is None
        else (
            run.pidx.get(d[0].objgen),
            *(round(float(x), 1) if isinstance(x, (int, float, decimal.Decimal)) else str(x) for x in list(d)[1:]),
        )
    )


def rect_chars(run: ApplyRun, pno, a):
    H = float(run.PL.pages[pno - 1].height)
    r = [float(v) for v in a.Rect]
    x0, x1 = sorted((r[0], r[2]))
    y0, y1 = sorted((r[1], r[3]))
    return [
        c
        for c in run.PL.pages[pno - 1].chars
        if x0 <= (c['x0'] + c['x1']) / 2 <= x1 and y0 <= H - (c['top'] + c['bottom']) / 2 <= y1
    ]


def side_by_side(run: ApplyRun, o, pno, runs):
    """({each run (stream, MCID): its form or None}, its index in o's /K, True when they stand side by side there and can all go
    into a link: a run in a form only when the form's own tag entry can be written)."""
    fm = {r: (form_of(run, pno, r[0]) if r[0] is not None else None) for r in runs}
    idxs = [mc_entry_index(run, o, pno, r[1], fm[r].objgen if fm[r] is not None else None) for r in runs]
    movable = all(
        r[0] is None or (fm[r] is not None and not form_slot_why(run, kid_for(run, pno, r[1], fm[r], None)))
        for r in runs
    )
    return fm, idxs, movable and None not in idxs and sorted(idxs) == list(range(min(idxs), min(idxs) + len(idxs)))


def runs_into(run: ApplyRun, W, o, pno, runs, fm, idxs):
    """The runs of o as children for link W (the caller writes W's /K and o's), with the tag index naming W."""
    ks = kids(run, o)
    out = [mcr(run, pno, r[1]) if fm[r] is None else kid_for(run, pno, r[1], fm[r], ks[i]) for r, i in zip(runs, idxs)]
    for r in runs:
        if fm[r] is None:
            pt_set_mcid(run, pno, r[1], W)
            run.owner[(pno, r[1])] = W
        else:
            pt_set(run, pno, r[1], W, fm[r])
            index_set(run, pno, r[1], W, fm[r])  # #166: the form's own entry
    return out


def _leads_to_web(area: pikepdf.Dictionary) -> bool:
    action = area.get('/A')
    return action is not None and str(action.get('/S')) == '/URI'


def contents_for(run: ApplyRun, pno, a, text, fix, notes=None):
    notes = run.NOTES if notes is None else notes
    t = re.sub(r'\s+', ' ', text).strip()
    if _leads_to_web(a):
        return t or str(a.A.URI)
    dp = dest_page(run, a)
    if pno in run.TOC_PAGES:
        r = [float(v) for v in a.Rect]
        H = float(run.PL.pages[pno - 1].height)
        top, bot = H - max(r[1], r[3]), H - min(r[1], r[3])
        sel = [
            c
            for c in run.PL.pages[pno - 1].chars
            if c.get('tag') != 'Artifact' and top - 3 <= (c['top'] + c['bottom']) / 2 <= bot + 3
        ]
        rows = []
        for c in sorted(sel, key=lambda c: c['bottom']):
            if rows and abs(rows[-1][0] - c['bottom']) < 6:
                rows[-1][1].append(c)
            else:
                rows.append([c['bottom'], [c]])
        order = {id(c): i for i, c in enumerate(run.PL.pages[pno - 1].chars)}
        full = ' '.join(linknames.readable(sorted(cs, key=lambda x: (round(x['x0']), order[id(x)]))) for _, cs in rows)
        full = re.sub(r'\s+', ' ', full).strip()
        for f_, r_ in fix:
            full = re.sub(f_, r_, full)
        m = re.match(r'^(.*?)\s*([0-9]+|[ivxlc]+)$', full)
        if m and m.group(1):
            return f'{m.group(1)}, page {m.group(2)}'
        if full:
            return full
    if pno in notes and dp is not None and dp not in notes:
        n = re.search(r'(\d+)\.?\s*$', t)
        if n:
            return f'Note {n.group(1)}: back to the reference in the text'
    if dp in notes and pno not in notes:
        n = re.search(r'(\d+)\s*$', t)
        if n:
            return f'Note {n.group(1)}'
    if pno >= run.INDEX_FROM:
        u = t.strip(' .,;:')
        nn = re.fullmatch(r'(\d+)n(\d+)', u)
        if nn:
            return f'Page {nn.group(1)}, note {nn.group(2)}'
        if re.fullmatch(r'[\divxlc]+', u):
            return f'Page {u}'
        if re.fullmatch(r'[\divxlc]+\s*[–-]\s*[\divxlc]+', u):
            return f'Pages {u}'
        if dp:
            return f'Page {run.labels.get(dp, dp)}'
    t = re.sub(r'^((?:figure|chapter) \d+)\)$', r'\1', t)
    if t:
        return t
    return f'Go to page {run.labels.get(dp, dp)}' if dp else 'Link'


NOTE_MARK = re.compile(r'\W?(?:\d{1,4}|[*†‡§¶#]+)\W?')


def _printed_run(run: ApplyRun, k, o, pno):
    """(run, k when k is a Span around it and nothing else) for a child k of o that is one whole run on page pno, or None."""
    if not is_elem(run, k):
        r = run_of(run, k, run.eff_pg.get(o.objgen))
        return (r, None) if r and r[0] == pno else None
    if (
        mapped(run, S(k)) != 'Span'
        or '/Alt' in k
        or '/ActualText' in k
        or len(kids(run, k)) != 1
        or is_elem(run, kids(run, k)[0])
    ):
        return None
    r = run_of(run, kids(run, k)[0], run.eff_pg.get(k.objgen))
    return (r, k) if r and r[0] == pno else None


def _own_spoken(run: ApplyRun, r):
    """Why the marks of run r = (page, stream, MCID) can't be read or carry a spoken text of their own, or None."""
    n = len(run.RI.chars_at(*r))
    f = form_of(run, r[0], r[1]) if r[1] is not None else None
    if r[1] is not None and f is None:
        return 'the text is drawn inside a nested form'
    return (
        (drawn_here(run, r[0], r[2], n) if f is None else _form_check(run, r[0], r[2], f, n))
        or run_spoken(run, r[0], r[2], f)
        or None
    )


def op_link_text(run: ApplyRun, _=None):
    """#227, level 1: a link that holds nothing but its area and says "link object", with its printed words right beside it. The words
    go into the link, in their order, and the placeholder goes at once: before the language step, which passes over text under a
    tag with an alt text, and before every step that plans a change by the tag a run is in."""
    reindex(run)
    now = live_types(run)
    empty = [
        e
        for e, _ in all_elems(run)
        if '/Alt' in e
        and now(S(e)) == 'Link'
        and is_placeholder(str(e.Alt))
        and kids(run, e)
        and all(map(run.bind(is_objr), kids(run, e)))
    ]
    if not empty:
        return
    on = {
        a.objgen: (pno, a)
        for pno, p in enumerate(run.pages, 1)
        for a in (p.obj.get('/Annots') or [])
        if str(a.get('/Subtype')) == '/Link' and '/Rect' in a
    }

    @guarded(run, 'link')
    def fill(L):
        o = run.parent_of.get(L.objgen)
        mine = [on.get(k.Obj.objgen) for k in kids(run, L)]
        if o is None or None in mine or len({p for p, _ in mine}) != 1:
            return
        pno = mine[0][0]
        n, why = o, unspoken_owner(run, o)
        while n is not None and not why:
            why = n.objgen in run._SP_PENDING
            n = run.parent_of.get(n.objgen)  # its spoken text is placed later
        if why:
            return
        letters = lambda cs: {id(c) for c in cs if c['text'].strip() and c.get('tag') != 'Artifact'}
        area = set().union(*(letters(rect_chars(run, pno, a)) for _, a in mine))
        ks = kids(run, o)
        at = next(i for i, k in enumerate(ks) if same(k, L))
        units = {}
        for step in (-1, 1):
            blank, i = [], at + step
            while 0 <= i < len(ks):
                u = _printed_run(run, ks[i], o, pno)
                if u is None or _own_spoken(run, u[0]):
                    break
                cs = run.RI.chars_at(*u[0])
                own = letters(cs)
                if not own and cs and not any(c['text'].strip() for c in cs):
                    blank.append((i, u))  # a space between two of its words
                elif own and len(own & area) >= 0.9 * len(own):
                    units.update(blank)
                    units[i] = u
                    blank = []
                else:
                    break
                i += step
        words = {c for r, _ in units.values() for c in letters(run.RI.chars_at(*r))}
        if not words or area - words:
            return
        if any(
            letters(rect_chars(run, pno, a)) & words
            for q, a in on.values()
            if q == pno and a.objgen not in {x.objgen for _, x in mine}
        ):
            return  # another link's words too
        order = sorted(units)
        mc = [units[i][0][1:] for i in order if units[i][1] is None]
        fm = {r: side_by_side(run, o, pno, [r]) for r in mc}
        if not all(t[2] for t in fm.values()):
            return
        said = linknames.without_silent_spaces(c for i in order for c in run.RI.chars_at(*units[i][0]))
        text = re.sub(r'\s+', ' ', GT(run, said)).strip()
        if not names_a_link(text):
            return
        dp = dest_page(run, mine[0][1])
        into = dict(
            zip(mc, runs_into(run, L, o, pno, mc, {r: t[0][r] for r, t in fm.items()}, [t[1][0] for t in fm.values()]))
        )
        for i in order:
            sp = units[i][1]
            if sp is None:
                continue
            if '/Pg' not in sp:
                tree_set(run, sp, '/Pg', run.pages[pno - 1].obj)  # it had its page from o
            tree_set(run, sp, '/P', L)
            run.parent_of[sp.objgen] = L
        set_kids(
            run, L, [units[i][1] if units[i][1] is not None else into[units[i][0][1:]] for i in order] + kids(run, L)
        )
        del L['/Alt']
        ks = [k for i, k in enumerate(ks) if i not in units]
        # as op_links ties a new link to a note
        if (
            dp in run.NOTES
            and pno not in run.NOTES
            and pno not in run.TOC_PAGES
            and S(o) != 'Reference'
            and NOTE_MARK.fullmatch(text)
        ):
            R = new_elem(run, 'Reference', o, [L], pg=pno)
            tree_set(run, L, '/P', R)
            run.parent_of[L.objgen] = R
            run.parent_of[R.objgen] = o
            ks = [R if same(k, L) else k for k in ks]
        set_kids(run, o, ks)
        run.NAMED_LINKS[L.objgen] = (L, {'page': pno, 'name': text, 'from': 'words'})

    for L in empty:
        fill(L)
    reindex(run)


def _all_keys(node, acc: list[int]) -> list[int]:
    """The keys of a number tree, added to acc."""
    if '/Nums' in node:
        acc += [int(node.Nums[j]) for j in range(0, len(node.Nums), 2)]
    for k in node.get('/Kids') or []:
        _all_keys(k, acc)
    return acc


def _add_struct_parent(run: ApplyRun, a) -> None:
    """Give an annotation that has none a new ParentTree key (appended at the end of the number tree)."""
    key = max([int(run.st.get('/ParentTreeNextKey', 0))] + [k + 1 for k in _all_keys(run.st.ParentTree, [])])
    node = run.st.ParentTree
    path = [node]
    while '/Kids' in node and len(node.Kids):
        node = node.Kids[len(node.Kids) - 1]
        path.append(node)
    if '/Nums' not in node:
        node.Nums = pikepdf.Array()
    node.Nums.append(key)
    node.Nums.append(None)
    for n in path:
        if '/Limits' in n:
            n.Limits = pikepdf.Array([n.Limits[0], key])
    a.StructParent = key
    run.st.ParentTreeNextKey = key + 1


def _link_around(run: ApplyRun, el):
    """The Link that el is, or stands in; None without one near."""
    for _ in range(5):
        if el is None or same(el, run.st) or is_container(run, el) or S(el) in ('Document', 'Div'):
            return None
        if mapped(run, S(el)) == 'Link' and not same(run.parent_of.get(el.objgen), run.st):
            return el
        el = run.parent_of.get(el.objgen)


def _run_at(c: dict) -> tuple:
    return (c.get('mcs'), c['mcid'])  # #166: a run is its stream and its MCID


def _nearest_tagged(run: ApplyRun, pno: int, a) -> tuple[dict, int]:
    """The tagged character nearest to the annotation, and its page. On a page without one: the last before it, else the first after."""
    H = float(run.PL.pages[pno - 1].height)
    x0, y0, x1, y1 = [float(v) for v in a.Rect]
    cy = H - (y0 + y1) / 2
    near = min(
        (
            c
            for c in run.PL.pages[pno - 1].chars
            if c.get('mcid') is not None and run_owner(run, pno, _run_at(c)) is not None
        ),
        key=lambda c: abs(c['top'] - cy) + abs(c['x0'] - x0) / 10,
        default=None,
    )
    npg = pno
    if near is None:  # nothing tagged on this page: last tagged text before it, else first after
        for d in [x for k in range(1, len(run.pages)) for x in (-k, k)]:
            q = pno + d
            if not 1 <= q <= len(run.pages):
                continue
            cs = [
                c
                for c in run.PL.pages[q - 1].chars
                if c.get('mcid') is not None and run_owner(run, q, _run_at(c)) is not None
            ]
            if cs:
                near, npg = (cs[-1] if d < 0 else cs[0]), q
                break
        if near is None:
            raise ValueError('no tagged text in the document')
        run.log['deferred'].append(
            {
                'page': pno,
                'what': 'link on a page with no tagged text',
                'why': f'tied to tagged text on {PG(run, npg)}',
            }
        )
    return near, npg


def op_links(run: ApplyRun, spec):
    reindex(run)
    fix = [(f, r) for f, r in spec.get('toc_text_fixes', [])]
    live = [
        (pno, a)
        for pno, p in enumerate(run.pages, 1)
        for a in (p.obj.get('/Annots') or [])
        if str(a.get('/Subtype')) == '/Link'
    ]
    live_ids = {a.objgen for _, a in live}
    # an edited result: its links have the earlier run's names, or a person's
    own_names = run.ROLE == 'handedit' and inputrole.edited_result(run.SRC)
    wrapper = {}
    for k in kids(run, run.st):
        if is_elem(run, k) and S(k) in ('Link', 'Index'):
            for g in kids(run, k):
                if is_objr(run, g):
                    wrapper[g.Obj.objgen] = k
    objr_home = {}  # annotation -> element inside the Document that already holds it
    for el, par in all_elems(run):
        if same(par, run.st):
            continue
        for g in kids(run, el):
            if is_objr(run, g):
                objr_home[g.Obj.objgen] = el

    @guarded(run, 'link')
    def place(pno, a):
        chars = rect_chars(run, pno, a)
        pagechars = run.PL.pages[pno - 1].chars

        under = []
        for c in chars:
            if c.get('mcid') is not None and _run_at(c) not in under:
                under.append(_run_at(c))
        inside = {id(c) for c in chars}

        def whole_run(r):
            return all(id(c) in inside for c in pagechars if c.get('mcid') is not None and _run_at(c) == r)

        wholly = [r for r in under if whole_run(r)]
        if wholly:
            under = wholly
            said = [c for c in pagechars if c.get('mcid') is not None and _run_at(c) in wholly]
        else:
            said = chars
        text = linknames.readable(said, web=_leads_to_web(a))
        if _leads_to_web(a):
            text = linknames.own_address(text, str(a.A.get('/URI', '')))
        to = dest_page(run, a)
        if own_names and linknames.stays(str(a.get('/Contents', '')), run.CITED.get(to, run.labels.get(to))):
            ok(run, 'links: the description in the edited PDF kept')  # the earlier run's, or one that a person wrote
        else:
            a.Contents = pikepdf.String(contents_for(run, pno, a, text, fix))
            ok(run, 'links: /Contents set')
            run.LINK_SAID.append((pno, a, text, fix))
            run.LINK_PLACES[a.objgen] = dest_place(run, a)
        W = wrapper.get(a.objgen)
        if '/StructParent' not in a:
            _add_struct_parent(run, a)
        home = next((h for h in (_link_around(run, run_owner(run, pno, r)) for r in under) if h is not None), None)
        if home is not None:
            ks = [k for k in kids(run, home) if not (is_objr(run, k) and k.Obj.objgen not in live_ids)]
            if not any(is_objr(run, k) and k.Obj.objgen == a.objgen for k in ks):
                ks.append(pikepdf.Dictionary(Type=pikepdf.Name('/OBJR'), Obj=a, Pg=run.pages[pno - 1].obj))
            set_kids(run, home, ks)
            pt_set_key(run, int(a.StructParent), home)
            if W is not None:
                set_kids(run, run.st, without(kids(run, run.st), W))
            prev = objr_home.get(a.objgen)  # another element inside the document held it too
            if prev is not None and not same(prev, home):
                set_kids(run, prev, [k for k in kids(run, prev) if not (is_objr(run, k) and k.Obj.objgen == a.objgen)])
            objr_home[a.objgen] = home
            ok(run, 'links: joined existing Link')
            return
        if W is None:
            h = objr_home.get(a.objgen)
            if h is not None and mapped(run, S(h)) == 'Link':
                pt_set_key(run, int(a.StructParent), h)
                ok(run, 'links: already tied to a Link inside the document')
                return
            W = new_elem(run, 'Link', run.st, [])
            pt_set_key(run, int(a.StructParent), W)
            ok(run, 'links: new Link element created')
        W.S = pikepdf.Name('/Link')
        tree_set(run, W, '/Pg', run.pages[pno - 1].obj)
        objr = pikepdf.Dictionary(Type=pikepdf.Name('/OBJR'), Obj=a, Pg=run.pages[pno - 1].obj)
        set_kids(run, run.st, without(kids(run, run.st), W))
        # the link's text is not in the tag tree
        if under and not all(run_owner(run, pno, r) is not None for r in under):
            run.log['deferred'].append(
                {
                    'page': pno,
                    'what': 'link on text that is missing from the tag tree',
                    'why': f'tied to the nearest tagged text instead: "{excerpt(text)}"',
                }
            )
            under = []
        whole = bool(under) and all(whole_run(r) for r in under)
        if under:
            o = run_owner(run, pno, under[-1])
            if o is None:
                raise ValueError('no owner for MCID under link')
            same_owner = all(same(run_owner(run, pno, r), o) for r in under)
            fm, idxs, together = side_by_side(run, o, pno, under)
            if whole and same_owner and together:
                ks = kids(run, o)
                lo, hi = min(idxs), max(idxs)
                tree_set(run, W, '/K', pikepdf.Array(runs_into(run, W, o, pno, under, fm, idxs) + [objr]))
                dp = dest_page(run, a)
                if dp in run.NOTES and pno not in run.NOTES and S(o) != 'Reference':
                    R = new_elem(run, 'Reference', o, [W], pg=pno)
                    tree_set(run, W, '/P', R)
                    ks[lo : hi + 1] = [R]
                    ok(run, 'links: note reference wrapped')
                else:
                    tree_set(run, W, '/P', o)
                    ks[lo : hi + 1] = [W]
                    ok(run, 'links: wraps its text')
                set_kids(run, o, ks)
                run.parent_of[W.objgen] = o
                run.eff_pg[W.objgen] = pno
                return
            i = max(x for x in idxs if x is not None) if any(x is not None for x in idxs) else len(kids(run, o)) - 1
            tree_set(run, W, '/K', pikepdf.Array([objr]))
            tree_set(run, W, '/P', o)
            ks = kids(run, o)
            ks.insert(i + 1, W)
            set_kids(run, o, ks)
            run.parent_of[W.objgen] = o
            ok(run, 'links: placed after shared text')
            return
        near, npg = _nearest_tagged(run, pno, a)
        o = run_owner(run, npg, _run_at(near))
        nf = form_of(run, npg, near.get('mcs')) if near.get('mcs') is not None else None
        i = mc_entry_index(run, o, npg, near['mcid'], nf.objgen if nf is not None else None)
        tree_set(run, W, '/K', pikepdf.Array([objr]))
        tree_set(run, W, '/P', o)
        ks = kids(run, o)
        ks.insert((i if i is not None else len(ks) - 1) + 1, W)
        set_kids(run, o, ks)
        run.parent_of[W.objgen] = o
        ok(run, 'links: placed beside nearest text')

    for pno, a in live:
        place(pno, a)
    stale = 0  # references to annotations that sit on no page: nothing to read
    for el, _ in all_elems(run):
        ks = kids(run, el)
        keep = [k for k in ks if not (is_objr(run, k) and k.Obj.objgen not in live_ids)]
        if len(keep) != len(ks):
            stale += len(ks) - len(keep)
            set_kids(run, el, keep)
    if stale:
        ok(run, 'links: references to off-page annotations removed', stale)
    reindex(run)
    for el, par in all_elems(run):
        if (
            S(el) == 'Reference'
            and not elem_text(run, el).strip()
            and kids(run, el)
            and all(
                is_elem(run, k)
                and S(k) == 'Link'
                and all(is_objr(run, g) and g.Obj.objgen not in live_ids for g in kids(run, k))
                for k in kids(run, el)
            )
        ):
            set_kids(run, par, without(kids(run, par), el))
            ok(run, 'links: dead Reference shell removed')
    reindex(run)
    describe_url_links(run, live)


URL_ONLY = re.compile(r'\s*(?:https?://|www\.)\S+\s*')


INLINE = listrule.INLINE - {'Annot'} | {'Note', 'Lbl'}


# Review 06 R2 as Patrick settled it (07): a URL that ended its sentence "where the remaining words only point to it" is
# listed for a person. The words that only point or fill in such a sentence; any other word (a name, "record", "license",
# a title) says where the link goes, and the sentence stays the description.
POINTING_ONLY = {
    'see',
    'at',
    'visit',
    'from',
    'via',
    'here',
    'for',
    'details',
    'detail',
    'more',
    'further',
    'information',
    'info',
    'please',
    'go',
    'to',
    'available',
    'online',
    'can',
    'be',
    'found',
    'is',
    'are',
    'also',
    'click',
    'and',
    'or',
    'the',
    'a',
    'an',
    'this',
    'link',
    'links',
    'website',
    'web',
    'site',
    'page',
    'on',
}

# The words of a date, and of the day an address was read: "Accessed October 3, 2023."
DATE_ONLY = {
    'accessed',
    'retrieved',
    'visited',
    'viewed',
    'consulted',
    'checked',
    *('january', 'february', 'march', 'april', 'may', 'june'),
    *('july', 'august', 'september', 'october', 'november', 'december'),
    *('jan', 'feb', 'mar', 'apr', 'jun', 'jul', 'aug', 'sep', 'sept', 'oct', 'nov', 'dec'),
}
DATE_FILL = {'last', 'in', 'as', 'of', 'by', 'st', 'nd', 'rd', 'th'}


def only_a_date(text: str) -> bool:
    """Whether a sentence without its address says no more than a date, with or without words that point: "See (accessed May 5, 2021)." names
    nothing. A month that a line change cut ("Octo-ber") counts as one word."""
    whole = re.sub(r'(?<=[^\W\d_])[-\u00ad]\s?(?=[a-z])', '', text)
    words = {word.lower() for word in re.findall(r'[^\W\d_]+', whole)}
    return bool(words & DATE_ONLY) and words <= POINTING_ONLY | DATE_ONLY | DATE_FILL


def _said_text(run: ApplyRun, tag: pikepdf.Dictionary) -> str:
    """The tag's text for a link's description: elem_text(), with its spaces as linknames.readable() reads them, so that the addresses in it
    and the words around them are whole."""
    parts: list[list[dict]] = [[]]
    for place in desc_runs(run, tag, run.eff_pg.get(tag.objgen)):
        if place in run.JOIN_STARTS:
            parts.append([])
        parts[-1] += run.RI.chars_at(*place) if place[0] else []
    return ' '.join(linknames.readable(chars) for chars in parts)


def whole_sentence(run: ApplyRun, pno, blk, text):
    """blk's text with the paragraphs before it on this page while it starts inside a sentence, or inside a bracket that the one before opened: a
    tagger can cut one printed paragraph in two."""
    while blk.objgen in run.parent_of and (text.lstrip()[:1].islower() or re.match(r'[^()]{0,30}\)', text.lstrip())):
        ks = [k for k in kids(run, run.parent_of[blk.objgen]) if is_elem(run, k)]
        at = next((i for i, k in enumerate(ks) if same(k, blk)), 0)
        blk = next((k for k in reversed(ks[:at]) if elem_text(run, k).strip()), None)
        if blk is None or mapped(run, S(blk)) != 'P' or pages_of(run, blk) - {None} != {pno}:
            break
        was = _said_text(run, blk).rstrip()
        if not text.lstrip()[:1].islower() and was.count('(') <= was.count(')'):
            break
        text = was + ' ' + text
    return text


def licence_name(run: ApplyRun, pno, a, el, blk, text, uri):
    """The licence's printed name for a link that says only a Creative Commons address, or None (lib/licencelinks.py). The link's description and its
    Link tag's alt text both have to be that address, or missing on the tag: a name that anyone gave stays."""
    if not licencelinks.ADDRESS.fullmatch(uri) or str(a.get('/Contents', '')).strip() != uri:
        return None
    if (
        not isinstance(el, pikepdf.Dictionary)
        or S(el) != 'Link'
        or any(link_target(run, k.Obj) != uri for k in kids(run, el) if is_objr(run, k))
    ):
        return None
    cs = run.PL.pages[pno - 1].chars
    rows = []
    # by line, and below in drawing order
    for c in sorted((c for c in cs if c['text'].strip()), key=lambda c: (c['top'], c['x0'])):
        if rows and min(rows[-1][1], c['bottom']) - max(rows[-1][0], c['top']) > 0.3 * (c['bottom'] - c['top']):
            rows[-1][2].append(c)
        else:
            rows.append((c['top'], c['bottom'], [c]))
    by_line = '\n'.join(''.join(c['text'] for c in sorted(r[2], key=lambda c: c['x0'])) for r in rows)
    others = [
        str((x.get('/A') or {}).get('/URI', ''))
        for x in run.pages[pno - 1].obj.get('/Annots') or []
        if isinstance(x, pikepdf.Dictionary) and isinstance(x.get('/A', None), pikepdf.Dictionary)
    ]
    name = licencelinks.name(
        uri, whole_sentence(run, pno, blk, text) if text else '', [by_line, ''.join(c['text'] for c in cs)], others
    )
    return (
        name
        if name
        and ('/Alt' not in el or str(el.Alt).strip() in (uri, name) or is_placeholder(str(el.Alt)) or alt_goes(run, el))
        else None
    )


SENTENCE = 2000  # characters before and after an address: more than its sentence


def _around_address(run: ApplyRun, pno: int, own: str, before: str, after: str) -> str:
    """The text before and after a link's address, which stands as NUL, without the whole addresses that the other links on this page and the
    pages beside it lead to, also those that a line change cuts."""
    near = before[-SENTENCE:] + '\x00' + after[:SENTENCE]
    pages = list(run.pages)[max(0, pno - 2) : pno + 1]
    others = {str(a.A.get('/URI', '')) for page in pages for a in page.obj.get('/Annots') or [] if _leads_to_web(a)}
    for address in sorted(others - {own}, key=len, reverse=True):
        if linknames.ADDRESS.match(address):
            # not the beginning of a longer address; with the number of the next note
            near = re.sub(linknames.address_in(address) + r'/?(?![/?=&%#_~-]*\w)(?:\.\d{1,3}(?=\.\s))?', '', near)
    return before[:-SENTENCE] + near + after[SENTENCE:]


def describe_url_links(run: ApplyRun, live):
    """A link whose description is only a URL gets the book's own sentence around it, with the URL removed: no new words.
    In a caption the whole caption is used. If no words are left, the description stays and the link is listed for a
    person. A link address that looks broken (an unmatched closing bracket or trailing punctuation) is listed, not changed.
    A link to a Creative Commons licence takes the licence's name as the page prints it (licence_name)."""
    out = run.log.setdefault('link_descriptions', [])
    # 07 (the 19-book rerun): one reading per block. Pearl's 20 URL-only links share one 562,052-character Story, read
    # twice per link (text, then spaces from gaps): +16 s. This loop writes only the annotations' /Contents, which neither
    # elem_text nor elem_chars reads, so a block's text and gap text stay the same across its links.
    memo = {}
    for pno, a in live:
        act = a.get('/A')
        uri = str(act.get('/URI', '')) if act is not None and str(act.get('/S')) == '/URI' else ''
        if uri and (uri.count(')') > uri.count('(') or uri.count(']') > uri.count('[') or re.search(r'[.,;:]$', uri)):
            run.log.setdefault('link_addresses_suspect', []).append(
                {
                    'page': pno,
                    'uri': uri,
                    'why': 'the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken',
                }
            )
        cur = str(a.get('/Contents', ''))
        if not URL_ONLY.fullmatch(cur) and not (uri and cur.strip(' .,;:()') == uri.strip(' .,;:()')):
            continue
        el = None
        if '/StructParent' in a:
            r = nt_find(run, run.st.ParentTree, int(a.StructParent))
            el = r[0].Nums[r[1]] if r else None
        blk = el if isinstance(el, pikepdf.Dictionary) else None
        while blk is not None and blk.objgen in run.parent_of and mapped(run, S(blk)) in INLINE:
            blk = run.parent_of[blk.objgen]
        entry = run.SENTENCE_OF[a.objgen] = {'page': pno, 'url': uri or cur.strip(), 'description': None}
        if blk is not None and blk.objgen in run.parent_of and blk.objgen in memo:
            text = memo[blk.objgen]
        else:
            text = elem_text(run, blk) if blk is not None and blk.objgen in run.parent_of else ''
            if text:  # #223: a page that draws no spaces (words placed apart): spaces from gaps,
                gt = elem_gaptext(run, blk)  # taken only when they differ from the text in spacing alone (L-e)
                spaced = len(gt.split()) > 2 * len(text.split()) and re.sub(r'\s+', '', gt) == re.sub(r'\s+', '', text)
                text = gt if spaced else _said_text(run, blk)
            if blk is not None and blk.objgen in run.parent_of:
                memo[blk.objgen] = text
        licence = licence_name(run, pno, a, el, blk, text, uri)
        if licence:
            a.Contents = pikepdf.String(licence)
            el.Alt = pikepdf.String(licence)
            entry.update(description=licence, how='licence')
            out.append(entry)
            ok(run, 'links: named by the licence printed beside them')
            continue
        printed = ''.join(c['text'] for c in rect_chars(run, pno, a))
        hit = None

        def trim(u):  # a closing bracket the URL has no opening for belongs to the sentence
            u = u.rstrip('.,;:')
            while u.endswith(')') and u.count(')') > u.count('('):
                u = u[:-1].rstrip('.,;:')
            return u

        for cand in sorted(
            {trim(re.sub(r'\s+', '', printed)), trim(uri), trim(cur.strip())} - {''}, key=len, reverse=True
        ):
            # the printed URL may break across lines
            hit = re.search(linknames.address_in(cand), text)
            if hit:
                break
        if hit is None:
            entry['why'] = 'the URL was not found in the text around the link'
            out.append(entry)
            continue
        t = _around_address(run, pno, uri, text[: hit.start()], text[hit.end() :])
        # a note or an entry that ends in an address runs into the next one's number or name: no space is read at a line change inside an address
        t = re.sub(r'(?<=\x00)([.!?][\u201d"\u2019)]*)(?=\d{1,3}\.\s|[A-Z][^\W\d_]*[\s,.])', r'\1 ', t)
        t = re.sub(r'\s+', ' ', t).strip()
        if mapped(run, S(blk)) != 'Caption':
            # also before a note number
            parts = re.split(r'(?<=[.!?])\s+(?=[A-Z\u00C0-\u024F\u201c"(\[]|\d{1,3}\.\s)', t)
            t = next(p for p in parts if '\x00' in p)
        pre, post = t.split('\x00', 1)  # review 06 R2: the URL ended its sentence, and the words left only
        pre = re.sub(r'(?:https?://|www\.)\S+', '', pre).strip()  # point to it ("For details, see <url>."): no words
        # 07: every word only points;
        if (
            not re.search(r'[^\W_]', post)
            and re.search(r'(?:\b(?:see|at|visit|from|via|here)|:)$', pre.rstrip(' ([<'), re.I)
            and all(w.lower() in POINTING_ONLY for w in re.findall(r'[^\W\d_]+', pre))
        ):
            # "LC record available at", "TRaNS: … DOI:" name where the link goes
            entry['why'] = 'the sentence around the URL only points to it; a person must write the description'
            out.append(entry)
            continue
        t = t.replace('\x00', '')
        t = re.sub(r'(?:https?://|www\.)\S+', '', t)  # other URLs in the same sentence: removed too, never rewritten
        t = re.sub(r'\(\s*\)|\[\s*\]|<\s*>', '', t)
        t = re.sub(r'\s+([.,;:!?)])', r'\1', re.sub(r'\s+', ' ', t)).strip()
        t = re.sub(r'([.,;:])[.,;:]+', r'\1', t).strip(' ,;:')
        t = re.sub(r'([.!?][\u201d"\u2019])[.,]', r'\1', t)
        t = re.sub(r'(?:(?<=[.!?])\s+|(?<=\)\.))\d{1,3}\.$', '', t)  # the next note's number
        if not re.search(r'[^\W\d_]{2,}', t):
            entry['why'] = 'no words around the URL in its sentence; a person must write the description'
            out.append(entry)
            continue
        if only_a_date(t):
            entry['why'] = 'the sentence around the URL only gives a date; a person must write the description'
            out.append(entry)
            continue
        a.Contents = pikepdf.String(t)
        entry['description'] = t
        out.append(entry)
        ok(run, 'links: URL-only description replaced by the sentence around it')
