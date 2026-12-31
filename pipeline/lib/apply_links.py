"""apply_links.py: links: their tags, their alt text, and the words that say where they go.

op_links(run, spec)              each link's area tied to its printed words
op_link_text(run, spec)          an empty link tag around the words under its area
describe_url_links(run, …)       a link that prints only an address says the sentence around it, also where a line change cuts the address
settle_line_ends(run)            the words in those sentences whole again where the hyphen step joined them
links_as_they_were(run), settle_link_alts(run), drop_link_alts(run)    an alt text that says less than the printed words goes
name_links(run), name_contents_links(run)    links that said "link object", and links in a contents entry
space_heading_links(run)         a heading's link says the heading's accepted spoken text where only the spaces differ
"""

import bisect, collections, dataclasses, decimal, itertools, re
from collections.abc import Callable, Iterable, Iterator
from typing import Any

import pikepdf

from lib import (
    gaptext,
    hyphens,
    inputrole,
    langreq,
    licencelinks,
    linkalts,
    linkentry,
    linknames,
    linksentence,
    listrule,
    noroomwords,
    tagnuls,
)
from lib.apply_back import _bm_type
from lib.apply_figures import readable
from lib.apply_forms import _form_check, drawn_here, elem_of, form_of, form_slot_why, index_set, kid_for, run_spoken
from lib.apply_language import lang_refuse, unspoken_owner
from lib.apply_parts import alt_goes, live_types, run_owner
from lib.apply_run import PG, ApplyRun, guarded, guarded_step, ok
from lib.apply_spoken import _on, _sp_under, hy_off, undo_whole_tag
from lib.apply_text import GT, desc_runs, pages_of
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
from lib.linkentry import only_a_date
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
    run.WEB_LINKS = []  # every link that leads to a web address or says one, as a UrlLink (describe_url_links)
    run.URL_NAMES = []  # one UrlName for each printed web address that a link says (describe_url_links)
    run.SENTENCE_OF = {}  # {a link's area: its UrlName, with what review.md lists about it}
    run.KEEPS_HYPHEN = {}  # {the two parts of a word that a soft hyphen cuts: whether the book writes it with a hyphen}
    run.LINE_TEXT = []  # one text: the book's, line by line in lower case, read when the first such word is asked about
    run.SPACES_KNOWN = set()  # the pages whose narrow spaces have their note (_spaces_known)


def _spaces_known(run: ApplyRun, chars: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same characters, once every narrow space of their pages has its note from its whole line (noroomwords.say_which): a link's name is
    read from a part of a line."""
    chars = list(chars)
    for pno in {char['pg'] for char in chars if char.get('pg')} - run.SPACES_KNOWN:
        run.SPACES_KNOWN.add(pno)
        streams = collections.defaultdict(list)
        for char in run.PL.pages[pno - 1].chars:
            streams[char.get('mcs')].append(char)
        for stream in streams.values():
            noroomwords.say_which(stream)
    return chars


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
    settle_line_ends(run)  # before name_links(), which can take a link's sentence as its tag's alt text
    _count_url_names(run)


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


def _description(area: pikepdf.Object) -> str:
    """A link area's description, without the NUL characters that a publisher's file can have at its end: a link's name is made from it."""
    return str(area.get('/Contents', '')).rstrip(tagnuls.NUL)


def name_links(run: ApplyRun):
    """#227, levels 2 and 3: a link that still says "link object" has no printed words. A picture in it with an alt text of its own names
    it; else its description does, where the link leads somewhere that can be read. A web link whose description doesn't hold its
    address, or whose areas say the address and pieces of it, takes the address as both: the words under its area are often parts of
    other lines. A link that says the entry of its own address keeps it. The other links stay as they are and are listed."""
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
        said = list(dict.fromkeys(re.sub(r'\s+', ' ', _description(a)).strip() for a in on))
        name = ' '.join(said)
        # a line change cuts an address: each area says the whole of it or a piece
        pieces = isinstance(to, str) and len(said) > 1 and all(part in to for part in said)
        if not names_a_link(name):
            name = f'Go to page {run.labels.get(to, to)}' if isinstance(to, int) else to
        listed = [run.SENTENCE_OF.get(a.objgen) for a in on]
        # lib/linkentry.py found the link's own address in the text of that entry
        its_entry = all(x and x.row.get('how') == 'entry' and x.row['description'] == name for x in listed)
        web = (
            isinstance(to, str)
            and not its_entry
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
        _unlist(run, [name for name in unsaid if name])


def _entry_pieces(
    run: ApplyRun, tag: pikepdf.Dictionary, depth: int = 0
) -> Iterator[tuple[list[dict[str, Any]], str | None]]:
    """What a contents entry reads, in tag order, without an entry inside it: (the characters of each run, None), or (those of a part, its spoken
    text). The Span of a word that this run joined is no such part: a run has all the characters that it had before pieces of it went into Spans,
    so the word is in them already."""
    for kid in kids(run, tag):
        page = run.eff_pg.get((kid if is_elem(run, kid) else tag).objgen)
        if not is_elem(run, kid):
            places, spoken = [run_of(run, kid, page)], None
        elif _bm_type(run, kid) in ('TOC', 'TOCI') or depth > 30:
            continue
        elif '/ActualText' in kid and kid.objgen not in run.PAIR_SPANS:
            places, spoken = desc_runs(run, kid, page), str(kid.ActualText)
        else:
            yield from _entry_pieces(run, kid, depth + 1)
            continue
        found = [c for place in places if place and place[0] for c in run.RI.chars_at(*place) if readable(c)]
        if found or spoken is not None:
            yield found, spoken


def _whole_at_line_ends(chars: list[dict[str, Any]], joined: dict[int, int]) -> list[dict[str, Any]]:
    """The characters without the line-end hyphens of _joined_line_ends(), each word's second half joined to its first (`_join`, lib/gaptext.py)."""
    here = {id(char) for char in chars}
    out, second = [], None
    for char in chars:
        if joined.get(id(char)) in here:
            second = joined[id(char)]
        elif second is None:
            out.append(char)
        elif id(char) == second:
            out.append({**char, '_join': True})
            second = None
    return out


def _entry_words(run: ApplyRun, entry: pikepdf.Dictionary, joined: dict[int, int]) -> str | None:
    """A contents entry's own words in tag order, with spaces from gaps, without those of an entry inside it. A part with spoken text reads as
    that; None when such a part stands in an entry without space characters. joined: _joined_line_ends()."""
    if '/ActualText' in entry or '/Alt' in entry:
        return None
    parts: list[tuple[list[dict[str, Any]], str | None]] = []
    for chars, spoken in _entry_pieces(run, entry):
        if spoken is None and parts and parts[-1][1] is None:
            parts[-1][0].extend(chars)
        else:
            parts.append((chars, spoken))
    text, before = '', []
    for chars, spoken in parts:
        printed = [char for char in chars if char['text'].strip()]
        if spoken is None:
            whole = linknames.without_silent_soft_hyphens(_whole_at_line_ends(chars, joined))
            spoken = _whole_words(run, GT(run, whole))
        if text[-1:].strip() and spoken[:1].strip() and before and printed:
            _both, apart = gaptext.breaks(before + printed, lambda pno: run.PL.pages[pno - 1].chars)
            text += ' ' if apart[len(before)] else ''
        text += spoken
        before = printed
    return text if len(parts) < 2 or ' ' in text else None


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
    joined = _joined_line_ends(run) if found else {}
    changed, kept, above = [], [], None
    for entry, areas in found:
        leads = {
            (link_target(run, a), dest_place(run, a)) if times[a.objgen] == 1 else (None, None) for _tag, a in areas
        }
        to = leads.pop()[0] if len(leads) == 1 else None
        words = _entry_words(run, entry, joined) if isinstance(to, int) else None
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
            was = _description(area)
            if area.objgen not in ours and linknames.stays(was, printed):
                continue
            name = linknames.with_own_words(was, new)
            if name == was:
                continue
            area.Contents = pikepdf.String(name)
            if '/Alt' in tag and str(tag.Alt).rstrip(tagnuls.NUL) == was:  # name_links() gave it the same words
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


def _keeps_hyphen(run: ApplyRun, first: str, second: str) -> bool:
    """Whether a word that a soft hyphen cuts at the end of a line is written with a hyphen: by the book's own spellings, then the word list."""
    if (first, second) not in run.KEEPS_HYPHEN:
        if not run.LINE_TEXT:
            out, last = [], None
            for page in run.PL.pages:
                for char in page.chars:
                    if last is not None and char['text'].strip():
                        out.append('' if linknames.same_line(last, char) else '\n')
                    out.append(char['text'])
                    last = char if char['text'].strip() else last
                last = None
                out.append('\n')
            run.LINE_TEXT.append(re.sub('[\u2010\u2011]', '-', ''.join(out).lower()))
        whole, inner = (
            collections.Counter({word: len(re.findall(rf'(?<![\w-]){re.escape(word)}(?![\w-])', run.LINE_TEXT[0]))})
            for word in (f'{first}{second}'.lower(), f'{first}-{second}'.lower())
        )
        run.KEEPS_HYPHEN[first, second] = hyphens.decide(first, second, whole, inner)[0] == 'printed'
    return run.KEEPS_HYPHEN[first, second]


def _whole_words(run: ApplyRun, text: str) -> str:
    """`text` as a link's name has it: no word cut by a soft hyphen, and none of the characters that some files put into their text by mistake."""
    return linknames.without_soft_hyphens(text.replace('\x00', ''), run.bind(_keeps_hyphen))


def contents_for(run: ApplyRun, pno, a, text, fix, notes=None):
    notes = run.NOTES if notes is None else notes
    t = re.sub(r'\s+', ' ', _whole_words(run, text)).strip()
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
        _spaces_known(run, sel)
        full = ' '.join(linknames.readable(sorted(cs, key=lambda x: (round(x['x0']), order[id(x)]))) for _, cs in rows)
        full = re.sub(r'\s+', ' ', _whole_words(run, full)).strip()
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
        said = [c for i in order for c in run.RI.chars_at(*units[i][0])]
        said = linknames.without_silent_spaces(_spaces_known(run, said))
        text = GT(run, linknames.without_silent_soft_hyphens(said))
        text = re.sub(r'\s+', ' ', _whole_words(run, text)).strip()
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
        if mapped(run, S(el)) == 'Link':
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


def _holds_area(run: ApplyRun, kid: Any, area: pikepdf.Dictionary) -> bool:
    return area.is_indirect and is_objr(run, kid) and same(kid.get('/Obj'), area)


def _live_annotations(run: ApplyRun) -> set[tuple[int, int]]:
    """The object number of every annotation that a page lists, of whatever kind: links, form fields, lines, notes and their pop-ups."""
    return {
        annotation.objgen
        for page in run.pages
        for annotation in (page.obj.get('/Annots') or [])
        if isinstance(annotation, pikepdf.Dictionary) and annotation.is_indirect
    }


def _is_stale(run: ApplyRun, kid: Any, live: set[tuple[int, int]]) -> bool:
    """Whether a tag's kid is a reference to an annotation that no page lists (live: those that one does) or that the file no longer has, so that
    there is nothing to read. A reference to something else, a picture or a form's drawing, is none."""
    if not is_objr(run, kid):
        return False
    area = kid.get('/Obj')
    if area is None:
        return True
    if not isinstance(area, pikepdf.Dictionary) or not area.is_indirect or area.objgen in live:
        return False
    kind = area.get('/Type')
    return '/Subtype' in area if kind is None else str(kind) == '/Annot'


def _area_holders(run: ApplyRun) -> dict[tuple[int, int], list[pikepdf.Dictionary]]:
    """{an annotation: every tag that holds it, of whatever type and wherever it stands, the root of the tag tree included}, in tree order."""
    out: dict[tuple[int, int], list[pikepdf.Dictionary]] = {}
    for tag in [run.st, *(el for el, _parent in all_elems(run))]:
        for kid in kids(run, tag):
            area = kid.get('/Obj') if is_objr(run, kid) else None
            if not isinstance(area, pikepdf.Object) or not area.is_indirect:
                continue
            holders = out.setdefault(area.objgen, [])
            if not any(same(tag, one) for one in holders):
                holders.append(tag)
    return out


def _let_go(run: ApplyRun, tag: pikepdf.Dictionary, area: pikepdf.Dictionary) -> None:
    """Takes the area out of a tag; whatever else the tag holds stays. A tag with nothing left is for fix_empty_tags(), which knows what keeps one."""
    inside = kids(run, tag)
    rest = [kid for kid in inside if not _holds_area(run, kid, area)]
    if len(rest) != len(inside):
        set_kids(run, tag, rest)


def _only_holder(
    run: ApplyRun, area: pikepdf.Dictionary, link: pikepdf.Dictionary, holders: list[pikepdf.Dictionary]
) -> None:
    """The area is held by this Link alone, and once, and the index of the tags names it. Called when the Link has it: an area is never without a tag."""
    for tag in holders:
        if not same(tag, link):
            _let_go(run, tag, area)
    inside = kids(run, link)
    again = [n for n, kid in enumerate(inside) if _holds_area(run, kid, area)][1:]
    if again:
        set_kids(run, link, [kid for n, kid in enumerate(inside) if n not in again])
    pt_set_key(run, int(area.StructParent), link)


def _bare_wrapper(run: ApplyRun, tag: pikepdf.Dictionary, area: pikepdf.Dictionary, live: set[tuple[int, int]]) -> bool:
    """Whether a tag beside the Document is only there for this area, so that it can move to the area's words as its Link. What else it holds would
    be lost then."""
    return (
        same(run.parent_of.get(tag.objgen), run.st)
        and (mapped(run, S(tag)) == 'Link' or S(tag) == 'Index')
        and all(_holds_area(run, kid, area) or _is_stale(run, kid, live) for kid in kids(run, tag))
    )


def _tie(
    run: ApplyRun,
    pno: int,
    a: pikepdf.Dictionary,
    words: tuple[str, list[tuple], bool],
    holders: list[pikepdf.Dictionary],
    W: pikepdf.Dictionary | None,
    live: set[tuple[int, int]],
) -> pikepdf.Dictionary:
    """Puts the area into a Link at its words and gives that Link. words: the text under the area, its runs, and whether those are under it as a whole.
    holders: the tags that hold the area now; W: the one among them that _bare_wrapper() found. live: _live_annotations()."""
    text, under, whole = words
    home = next((h for h in (_link_around(run, run_owner(run, pno, r)) for r in under) if h is not None), None)
    if home is not None:
        ks = [k for k in kids(run, home) if not _is_stale(run, k, live)]
        if not any(is_objr(run, k) and same(k.get('/Obj'), a) for k in ks):
            ks.append(pikepdf.Dictionary(Type=pikepdf.Name('/OBJR'), Obj=a, Pg=run.pages[pno - 1].obj))
        set_kids(run, home, ks)
        ok(run, 'links: joined existing Link')
        return home
    # a Link beside the Document that holds several areas and no words: each area gets a Link of its own, at its own words
    links = [
        h
        for h in holders
        if mapped(run, S(h)) == 'Link'
        and (not same(run.parent_of.get(h.objgen), run.st) or not all(is_objr(run, k) for k in kids(run, h)))
    ]
    if links:
        ok(run, 'links: already tied to a Link inside the document')
        return next((h for h in links if desc_runs(run, h, run.eff_pg.get(h.objgen))), links[-1])
    if W is None:
        W = new_elem(run, 'Link', run.st, [])
        # the root's children as a list, also a single one: a PDF without a doubly held link stays the same file
        set_kids(run, run.st, kids(run, run.st))
        ok(run, 'links: new Link element created')
    W.S = pikepdf.Name('/Link')
    tree_set(run, W, '/Pg', run.pages[pno - 1].obj)
    objr = pikepdf.Dictionary(Type=pikepdf.Name('/OBJR'), Obj=a, Pg=run.pages[pno - 1].obj)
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
    if under:
        o = run_owner(run, pno, under[-1])
        if o is None:
            raise ValueError('no owner for MCID under link')
        same_owner = all(same(run_owner(run, pno, r), o) for r in under)
        _let_go(run, o, a)  # between two pieces of its words it would keep them out of the Link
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
            return W
        i = max(x for x in idxs if x is not None) if any(x is not None for x in idxs) else len(kids(run, o)) - 1
        tree_set(run, W, '/K', pikepdf.Array([objr]))
        tree_set(run, W, '/P', o)
        ks = kids(run, o)
        ks.insert(i + 1, W)
        set_kids(run, o, ks)
        run.parent_of[W.objgen] = o
        ok(run, 'links: placed after shared text')
        return W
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
    return W


def op_links(run: ApplyRun, spec):
    reindex(run)
    fix = [(f, r) for f, r in spec.get('toc_text_fixes', [])]
    links = [
        (pno, a)
        for pno, p in enumerate(run.pages, 1)
        for a in (p.obj.get('/Annots') or [])
        if isinstance(a, pikepdf.Dictionary) and str(a.get('/Subtype')) == '/Link'
    ]
    live = _live_annotations(run)  # not the links alone: a form field or a line keeps its tag
    # an edited result: its links have the earlier run's names, or a person's
    own_names = run.ROLE == 'handedit' and inputrole.edited_result(run.SRC)
    held = _area_holders(run)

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
        text = linknames.readable(_spaces_known(run, said), web=_leads_to_web(a))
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
        if '/StructParent' not in a or nt_find(run, run.st.ParentTree, int(a.StructParent)) is None:
            _add_struct_parent(run, a)
        holders = held.get(a.objgen, [])
        W = next((h for h in holders if _bare_wrapper(run, h, a, live)), None)
        link = _tie(run, pno, a, (text, under, bool(wholly)), holders, W, live)
        _only_holder(run, a, link, holders)
        if W is not None:  # it moved, or it is empty now
            set_kids(run, run.st, without(kids(run, run.st), W))
        if a.is_indirect:
            held[a.objgen] = [link]

    for pno, a in links:
        place(pno, a)
    stale = 0  # references to annotations that sit on no page: nothing to read
    for el in [run.st, *(el for el, _ in all_elems(run))]:
        ks = kids(run, el)
        keep = [k for k in ks if not _is_stale(run, k, live)]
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
                is_elem(run, k) and S(k) == 'Link' and all(_is_stale(run, g, live) for g in kids(run, k))
                for k in kids(run, el)
            )
        ):
            set_kids(run, par, without(kids(run, par), el))
            ok(run, 'links: dead Reference shell removed')
    reindex(run)
    describe_url_links(run, links)


URL_ONLY = re.compile(r'\s*(?:https?://|www\.)\S+\s*')


INLINE = listrule.INLINE - {'Annot'} | {'Note', 'Lbl'}


Pieces = list[
    tuple[str, dict[str, Any] | None]
]  # linknames.pieces(): what is read, and the character that it comes from


def _read(run: ApplyRun, groups: list[list[tuple]]) -> Pieces:
    """The text of these runs for a link's description, with its spaces as linknames.readable() reads them, so that the addresses in it and the
    words around them are whole, and with a space between two groups. On a page that draws no spaces (words placed apart, #223) the spaces come
    from the gaps."""
    parts: list[list[dict]] = []
    for group in groups:
        parts.append([])
        for place in group:
            if place in run.JOIN_STARTS:
                parts.append([])
            parts[-1] += run.RI.chars_at(*place) if place[0] else []
    chars = _spaces_known(run, (char for part in parts for char in part))
    drawn = ' '.join(''.join(char['text'] or '' for char in part) for part in parts)
    if len(GT(run, chars).split()) > 2 * len(drawn.split()):
        found = gaptext.breaks(linknames.without_silent_soft_hyphens(chars), lambda pno: run.PL.pages[pno - 1].chars)
        return [
            piece for char, apart in zip(*found) for piece in ([(' ', None)] if apart else []) + [(char['text'], char)]
        ]
    out: Pieces = []
    for at, part in enumerate(parts):
        out += ([(' ', None)] if at else []) + linknames.pieces(part)
    return out


def _joined(pieces: Pieces) -> str:
    return ''.join(text for text, _char in pieces)


def _kid_places(run: ApplyRun, parent: pikepdf.Dictionary, kid: Any) -> list[tuple]:
    """The runs under one kid of a tag: a tag's own, or the one that the kid is."""
    if is_elem(run, kid):
        return desc_runs(run, kid, run.eff_pg.get(kid.objgen))
    place = run_of(run, kid, run.eff_pg.get(parent.objgen))
    return [place] if place else []


def _said_text(run: ApplyRun, tag: pikepdf.Dictionary) -> str:
    """The tag's text as _read() has it."""
    return _joined(_read(run, [desc_runs(run, tag, run.eff_pg.get(tag.objgen))]))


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


@dataclasses.dataclass
class Block:
    """The text that a link's sentence is read from: the tag it stands in, and each piece of the text with the character that it comes from."""

    tag: pikepdf.Dictionary | None
    pieces: Pieces
    one_tag: bool = False  # the text is all of that tag's own, and nothing of the tags beside it
    text: str = dataclasses.field(init=False)
    starts: list[int] = dataclasses.field(init=False)  # where each piece begins in the text

    def __post_init__(self) -> None:
        self.text = _joined(self.pieces)
        self.starts = [0, *itertools.accumulate(len(text) for text, _char in self.pieces)][:-1]

    def char(self, at: int) -> dict[str, Any] | None:
        """The character that the text has at this place, None for a space that no character draws."""
        return self.pieces[bisect.bisect_right(self.starts, at) - 1][1]

    def cut(self, at: int) -> tuple[Pieces, Pieces]:
        """The pieces before and after a place in the text."""
        first = bisect.bisect_left(self.starts, at)
        if not first or first < len(self.starts) and self.starts[first] == at or at >= len(self.text):
            return self.pieces[:first], self.pieces[first:]
        text, char = self.pieces[first - 1]  # a place inside a piece
        inside = at - self.starts[first - 1]
        return [*self.pieces[: first - 1], (text[:inside], char)], [(text[inside:], None), *self.pieces[first:]]


def _holds_blocks(run: ApplyRun, tag: pikepdf.Dictionary) -> bool:
    """Whether a tag holds whole paragraphs, notes and headings, so that its text is never one sentence."""
    return is_container(run, tag) or mapped(run, S(tag)) in ('Document', 'Div')


def _beside(run: ApplyRun, parent: pikepdf.Dictionary, tag: pikepdf.Dictionary) -> list[list[tuple]]:
    """The runs of a tag that stands among the paragraphs of its section, and of what its sentence can go on in, each block by itself. A note goes on
    in the note beside it only where a sentence is cut (the second begins with a small letter). The text of a link without a paragraph goes on in
    the text and the paragraphs beside it. A heading, another note, a caption, a list, a table, a figure and a section each end it."""
    around = kids(run, parent)
    own = next(at for at, kid in enumerate(around) if is_elem(run, kid) and same(kid, tag))
    is_note = mapped(run, S(tag)) == 'Note'

    def kind(at: int) -> str | None:
        return mapped(run, S(around[at])) if is_elem(run, around[at]) else None

    def goes_on(second: int, new: int) -> bool:
        """Whether the sentence can go on into the kid at `new`. second: the later one of the two that would be joined."""
        if is_note:
            return (
                kind(new) == 'Note'
                and _joined(_read(run, [_kid_places(run, parent, around[second])])).lstrip()[:1].islower()
            )
        return kind(new) in {None, 'P', *INLINE} - {'Note'}

    first = last = own
    size = 0
    while first and size < 2 * SENTENCE and goes_on(first, first - 1):
        first -= 1
        size += sum(len(run.RI.chars_at(*place)) for place in _kid_places(run, parent, around[first]) if place[0])
    size = 0
    while last + 1 < len(around) and size < 2 * SENTENCE and goes_on(last + 1, last + 1):
        last += 1
        size += sum(len(run.RI.chars_at(*place)) for place in _kid_places(run, parent, around[last]) if place[0])
    groups: list[list[tuple]] = [[]]
    for at in range(first, last + 1):
        apart = kind(at) in ('P', 'Note')
        groups += [[]] if apart else []
        groups[-1] += _kid_places(run, parent, around[at])
        groups += [[]] if apart else []
    return [group for group in groups if group]


def _block_of(run: ApplyRun, tag: Any) -> Block:
    """The text around a link: that of the paragraph, the entry or the note that its tag stands in, never that of a whole section."""
    if not isinstance(tag, pikepdf.Dictionary):
        return Block(None, [])
    in_a_note = False
    while tag.objgen in run.parent_of and mapped(run, S(tag)) in INLINE:
        parent = run.parent_of[tag.objgen]
        is_note = mapped(run, S(tag)) == 'Note'
        if _holds_blocks(run, parent):
            groups = _beside(run, parent, tag)
            return Block(tag, _read(run, groups), one_tag=is_note and len(groups) == 1)
        in_a_note = in_a_note or is_note
        tag = parent
    if tag.objgen not in run.parent_of:
        return Block(None, [])
    own = _read(run, [desc_runs(run, tag, run.eff_pg.get(tag.objgen))])
    return Block(tag, own, one_tag=not in_a_note)  # a note inside a paragraph is only a part of its text


@dataclasses.dataclass
class UrlLink:
    """One link area that leads to a web address or says one."""

    page: int
    area: pikepdf.Dictionary
    uri: str
    said: str  # its description before this step
    tag: Any
    own: set[int]  # its printed characters, each by its id()

    @property
    def address(self) -> str:
        """The description, or only the web address in it where the rest is the day it was read."""
        return linknames.address_alone(self.said).strip()

    def says_address(self) -> bool:
        """Whether the description is a web address and nothing else but the day it was read."""
        marks = ' .,;:()'
        return (
            bool(URL_ONLY.fullmatch(self.address))
            or bool(self.uri)
            and self.address.strip(marks) == self.uri.strip(marks)
        )

    def says_part_of_entry(self) -> bool:
        """Whether the description is the end of an entry with the link's own address in it ("Harbor Press. Online: https://…"): its area also covers
        the words before the address."""
        found = (
            re.search(linknames.address_in(_trimmed(self.uri)), self.said)
            if linknames.ADDRESS.match(self.uri)
            else None
        )
        return found is not None and linkentry.ends_with_a_pointer(self.said[: found.start()])

    def says(self, text: str) -> None:
        self.area.Contents = pikepdf.String(text)


@dataclasses.dataclass
class UrlName:
    """One printed web address, and the links that say it: a line change cuts an address into two areas, each with a piece of it."""

    row: dict[str, Any]  # what review.md lists
    block: Block
    span: tuple[int, int] | None  # where the block's text has the address
    links: list[UrlLink] = dataclasses.field(default_factory=list)
    others: set[str] = dataclasses.field(default_factory=set)  # the addresses that links near it lead to, its own too

    def still_said(self) -> list[UrlLink]:
        """The links that have the listed description now."""
        return [x for x in self.links if str(x.area.get('/Contents', '')) == self.row['description']]


def _url_link(run: ApplyRun, pno: int, area: pikepdf.Dictionary) -> UrlLink | None:
    uri = str(area.A.get('/URI', '')) if _leads_to_web(area) else ''
    said = str(area.get('/Contents', ''))
    if not uri and not URL_ONLY.fullmatch(linknames.address_alone(said)):
        return None
    found = nt_find(run, run.st.ParentTree, int(area.StructParent)) if '/StructParent' in area else None
    tag = found[0].Nums[found[1]] if found else None
    under = {id(char) for char in rect_chars(run, pno, area)}
    tagged = set()
    if isinstance(tag, pikepdf.Dictionary) and tag.objgen in run.parent_of and mapped(run, S(tag)) == 'Link':
        places = desc_runs(run, tag, run.eff_pg.get(tag.objgen))
        tagged = [char for place in places if place[0] for char in run.RI.chars_at(*place)]
        tagged = {id(char) for char in tagged} if any(char['text'].strip() for char in tagged) else set()
    # an area around two lines also covers the words beside the address: the tag has the link's own, if it holds more than spaces
    return UrlLink(pno, area, uri, said, tag, under & tagged or tagged or under)


def _list_suspect(run: ApplyRun, link: UrlLink) -> None:
    """A link address that looks broken is listed, not changed."""
    uri = link.uri
    if uri and (uri.count(')') > uri.count('(') or uri.count(']') > uri.count('[') or re.search(r'[.,;:]$', uri)):
        run.log.setdefault('link_addresses_suspect', []).append(
            {
                'page': link.page,
                'uri': uri,
                'why': 'the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken',
            }
        )


def _trimmed(address: str) -> str:
    """An address without the punctuation after it: a closing bracket that it has no opening for belongs to the sentence."""
    address = address.rstrip('.,;:')
    while address.endswith(')') and address.count(')') > address.count('('):
        address = address[:-1].rstrip('.,;:')
    return address


ADDRESS_WORD = re.compile(r'[^\s<>()\[\]\u201c\u201d"]+')
ADDRESS_MARK = re.compile(
    r'[/_=&%?#~@]|\w\.\w'
)  # what a word of a book doesn't have, and the next line of a web address does


def _address_end(block: Block, end: int, linked: set[int]) -> int:
    """Where a printed address ends that the text has up to `end`: some links lead to less than the page prints. It goes on over the characters of the
    links that lead to the same address (linked), and on a new line only where the next word is one of an address."""
    while end and end < len(block.text):
        begin = end
        while begin < len(block.text) and block.text[begin].isspace():
            begin += 1
        word = ADDRESS_WORD.match(block.text, begin)
        last, char = block.char(end - 1), block.char(begin) if word else None
        if word is None or char is None or last is None or id(char) not in linked:
            return end
        new_line = not linknames.same_line(last, char)
        stop = begin
        while stop < word.end():  # as far as the links go, and to the end of the line
            here = block.char(stop)
            if here is None or id(here) not in linked or not linknames.same_line(char, here):
                break
            stop += 1
        more = _trimmed(block.text[begin:stop])
        if not more or not new_line and (begin > end or more[0] in '.,;:'):
            return end
        if new_line and (not ADDRESS_MARK.search(more) or linknames.ADDRESS.match(more)):
            return end
        end = begin + len(more)
        if len(more) < stop - begin:
            return end
    return end


def _find_address(block: Block, link: UrlLink, linked: set[int]) -> tuple[tuple[int, int] | None, bool]:
    """(where the block's text has the link's address, whether that is the place under the link): a list can print one address many times. A link that
    says something else than an address is asked about the one that it leads to alone: its words are no address."""
    addresses = {_trimmed(link.uri)} | ({_trimmed(link.address)} if link.says_address() else set())
    first = None
    for address in sorted(addresses - {''}, key=len, reverse=True):
        # the printed URL may break across lines
        for hit in re.finditer(linknames.address_in(address), block.text):
            span = hit.start(), _address_end(block, hit.end(), linked)
            if any(id(block.char(at)) in link.own for at in range(*span)):
                return span, True
            first = first or hit.span()
    return first, False


def _addresses_near(run: ApplyRun, pno: int) -> set[str]:
    """The web addresses that the links on a page and on the pages beside it lead to."""
    pages = list(run.pages)[max(0, pno - 2) : pno + 1]
    return {str(a.A.get('/URI', '')) for page in pages for a in page.obj.get('/Annots') or [] if _leads_to_web(a)}


def _sentence_around(run: ApplyRun, name: UrlName, before: str, after: str) -> tuple[str | None, str]:
    """(the book's own sentence around an address without the address, '') or (None, why a person must write the description)."""
    near = linksentence.around(before[-SENTENCE:], after[:SENTENCE], name.others)
    t = linksentence.plain(before[:-SENTENCE]) + near + linksentence.plain(after[SENTENCE:])
    t = linksentence.sentence(t, whole=mapped(run, S(name.block.tag)) == 'Caption')
    t = linknames.without_soft_hyphens(t, run.bind(_keeps_hyphen))
    pre, post = t.split(linksentence.OWN, 1)  # review 06 R2: the URL ended its sentence, and the words left only
    pre = re.sub(r'(?:https?://|www\.)\S+', '', pre).strip()  # point to it ("For details, see <url>."): no words
    ends = not re.search(r'[^\W_]', post)
    # 07: every word only points; "LC record available at", "TRaNS: … DOI:" name where the link goes
    points = re.search(r'(?:\b(?:see|at|visit|from|via|here|on)|:)$', pre.rstrip(' ([<'), re.I) and all(
        w.lower() in linkentry.POINTING_ONLY for w in re.findall(r'[^\W\d_]+', pre)
    )
    if ends and points or (ends or only_a_date(post)) and linkentry.only_points(pre):
        return None, 'the sentence around the URL only points to it; a person must write the description'
    t = t.replace(linksentence.OWN, '')
    t = re.sub(r'(?:https?://|www\.)\S+', '', t)  # other URLs in the same sentence: removed too, never rewritten
    t = re.sub(r'\(\s*\)|\[\s*\]|<\s*>', '', t)
    t = re.sub(r'\s+([.,;:!?)])', r'\1', re.sub(r'\s+', ' ', t)).strip()
    t = re.sub(r'([.,;:])[.,;:]+', r'\1', t).strip(' ,;:')
    t = re.sub(r'([.!?][\u201d"\u2019])[.,]', r'\1', t)
    t = re.sub(r'(?:(?<=[.!?])\s+|(?<=\)\.))\d{1,3}\.$', '', t)  # the next note's number
    if not re.search(r'[^\W\d_]{2,}', t):
        return None, 'no words around the URL in its sentence; a person must write the description'
    if only_a_date(t):
        return None, 'the sentence around the URL only gives a date; a person must write the description'
    return t, ''


ENTRY = {'P', 'LBody', 'LI', 'Note', 'BibEntry'}  # the tags that hold one entry of a list of works, or one note


def _destination(address: str) -> tuple[str, str, str]:
    """The place that a web address leads to: its site, whose letters can be small or large, and the way on it, whose letters count (/A is not /a).
    With http or https, and with or without a slash at the end of the way."""
    found = re.fullmatch(r'(?:https?://)?([^/?#]*)([^?#]*)(.*)', re.sub(r'\s+', '', address), re.I)
    return found[1].lower(), found[2].rstrip('/'), found[3]


def _one_destination(run: ApplyRun, name: UrlName) -> bool:
    """Whether all web links in the text around an address lead to one place."""
    here = {id(char) for _text, char in name.block.pieces if char is not None}
    return len({_destination(link.uri or link.address) for link in run.WEB_LINKS if link.own & here}) == 1


def _name_from_text(run: ApplyRun, name: UrlName, before: str, after: str) -> dict[str, Any]:
    """What a row of review.md gets: the sentence around an address, or the rest of its entry where that sentence names nothing (lib/linkentry.py),
    as `description`, and how; or why a person must write it."""
    said, why = _sentence_around(run, name, before, after)
    if said is not None:
        return {'description': said}
    block = name.block
    if block.one_tag and mapped(run, S(block.tag)) in ENTRY and _one_destination(run, name):
        entry = linkentry.of(*(linknames.without_soft_hyphens(t, run.bind(_keeps_hyphen)) for t in (before, after)))
        if entry:
            return {'description': re.sub(r'\s+([.,;:!?)])', r'\1', entry), 'how': 'entry'}
    return {'description': None, 'why': why}


def _describe(run: ApplyRun, name: UrlName) -> None:
    """One printed address: every link that says it, or a piece of it, gets the licence's name, the sentence around it or the rest of its entry."""
    row, block = name.row, name.block
    for link in name.links:
        licence = licence_name(run, link.page, link.area, link.tag, block.tag, block.text, link.uri)
        if licence:
            for each in name.links:
                each.says(licence)
            link.tag.Alt = pikepdf.String(licence)
            row.update(description=licence, how='licence')
            return
    if name.span is None:
        row['why'] = 'the URL was not found in the text around the link'
        return
    before, after = block.text[: name.span[0]], block.text[name.span[1] :]
    row.update(_name_from_text(run, name, before, after))
    if row['description'] is not None:
        for link in name.links:
            link.says(row['description'])


def describe_url_links(run: ApplyRun, live: list[tuple[int, pikepdf.Dictionary]]) -> None:
    """A link whose description is only a URL gets the book's own sentence around it, with the URL removed: no new words.
    In a caption the whole caption is used. Where that sentence only points to the address, gives a date or has no other words, the rest of the
    entry that the address belongs to is used, if the text proves that it is one entry with one address (lib/linkentry.py). Else the
    description stays and the link is listed for a person. The day that the address was read, and the end of the entry before it, can stand in the
    description too, where the link's area covers them. A link address that looks broken (an unmatched closing bracket or trailing punctuation) is listed, not changed.
    A link to a Creative Commons licence takes the licence's name as the page prints it (licence_name).
    An address that a line change cuts can have a link area on each line. They are one address: one row in review.md, and the same sentence."""
    out = run.log.setdefault('link_descriptions', [])
    links = run.WEB_LINKS
    links[:] = [link for link in (_url_link(run, pno, a) for pno, a in live) if link]
    linked = collections.defaultdict(set)
    for link in links:
        linked[link.uri] |= link.own
        _list_suspect(run, link)
    # 07 (the 19-book rerun): one reading per tag. This step writes only the annotations' /Contents, which the text doesn't have.
    blocks: dict[tuple, Block] = {}
    names: dict[tuple, UrlName] = {}
    for link in links:
        whole = link.says_address() or link.says_part_of_entry()
        if not whole and not (linknames.ADDRESS.match(link.uri) and re.fullmatch(r'\S+', link.address)):
            continue  # it says words, or an e-mail address
        key = link.tag.objgen if isinstance(link.tag, pikepdf.Dictionary) else link.area.objgen
        if key not in blocks:
            blocks[key] = _block_of(run, link.tag)
        block = blocks[key]
        span, own = _find_address(block, link, linked[link.uri])
        if not whole:  # a piece of an address, or one word that leads to it
            piece = linknames.closed(link.address).strip('.,;:()')
            if not own or not piece or piece not in linknames.closed(block.text[slice(*span)]):
                continue
        place = (link.uri, id(block.char(span[0]))) if own else link.area.objgen
        if place not in names:
            row = {'page': link.page, 'url': link.uri or link.address, 'description': None}
            names[place] = UrlName(row, block, span, others=_addresses_near(run, link.page))
        names[place].links.append(link)
        run.SENTENCE_OF[link.area.objgen] = names[place]
    for name in names.values():
        _describe(run, name)
        out.append(name.row)
        run.URL_NAMES.append(name)
    _count_url_names(run)


def _count_url_names(run: ApplyRun) -> None:
    """The lines of log['applied'] about these links, counted from the rows that review.md lists, so that the two always agree. After every
    step that changes a row."""
    rows = run.log.get('link_descriptions') or []
    listed = {id(row) for row in rows}
    more = sum(max(0, len(name.still_said()) - 1) for name in run.URL_NAMES if id(name.row) in listed)
    for label, count in (
        (
            'links: URL-only description replaced by the sentence around it',
            sum(1 for row in rows if row['description'] and not row.get('how')),
        ),
        (
            'links: URL-only description replaced by the rest of its entry',
            sum(1 for row in rows if row['description'] and row.get('how') == 'entry'),
        ),
        (
            'links: named by the licence printed beside them',
            sum(1 for row in rows if row['description'] and row.get('how') == 'licence'),
        ),
        ('links: the same description for the rest of an address on another line', more),
    ):
        if count:
            run.log['applied'][label] = count
        else:
            run.log['applied'].pop(label, None)


def _joined_line_ends(run: ApplyRun) -> dict[int, int]:
    """{the id() of each line-end hyphen that a reader no longer says: that of the first character after it}. Only pairs whose Span is in the finished
    tag tree: one that was planned, or written and taken back since, is still read with its hyphen. A record doesn't name its pair, so where some of
    the same word on one page were taken back, none of them counts."""
    done = collections.defaultdict(list)
    for hid in run.HY_DONE:
        _page, pair = run.HY_CAND[hid]
        if isinstance(pair, dict) and pair.get('second'):
            plan = run._HY_BY[hid]
            done[plan['page'], plan['spoken'], plan['text']].append(pair)
    written = collections.Counter((r['page'], r['spoken'], r['text']) for r in run.HYR['written'])
    read = collections.Counter(
        (run.eff_pg.get(tag.objgen), str(tag.ActualText))
        for tag, _parent in all_elems(run)
        if tag.objgen in run.PAIR_SPANS and '/ActualText' in tag
    )
    return {
        id(pair['hy']): id(pair['second'][0])
        for (page, spoken, text), pairs in done.items()
        if len(pairs) == written[page, spoken, text] and read[page, spoken] >= len(pairs)
        for pair in pairs
    }


def _without_line_ends(pieces: Pieces, joined: dict[int, int]) -> str:
    """The text without the hyphens of _joined_line_ends(), and without a space between the two parts of their words."""
    out, skip = [], 0
    for at, (text, char) in enumerate(pieces):
        if skip:
            skip -= 1
            continue
        if char is not None and id(char) in joined:
            after = at + 1
            while after < len(pieces) and not pieces[after][0].strip():
                after += 1
            if after < len(pieces) and id(pieces[after][1]) == joined[id(char)]:
                skip = after - at - 1
                continue
        out.append(text)
    return ''.join(out)


@guarded_step('links: words whole at line ends')
def settle_line_ends(run: ApplyRun) -> None:
    """The sentences of describe_url_links() with their line-end words whole ("Janu-|ary" as "January"), once the hyphen step's Spans are written and
    settled. Each hyphen goes by the character that it is, so one that the book keeps ("self-care") stays, and no address changes. A sentence that
    turns out to say nothing now ("See infor-|mation at") goes back to the address and is listed for a person."""
    joined = _joined_line_ends(run)
    if not joined:
        return

    def letters(text: str) -> str:
        return re.sub(r'[\W_]+', '', text)

    for name in run.URL_NAMES:
        early, how = name.row['description'], name.row.get('how')
        if early is None or how == 'licence' or len(name.still_said()) != len(name.links):
            continue
        before, after = name.block.cut(name.span[0])[0], name.block.cut(name.span[1])[1]
        now = _without_line_ends(before, joined), _without_line_ends(after, joined)
        if now == (_joined(before), _joined(after)):
            continue
        found = _name_from_text(run, name, *now)
        said = found['description']
        # the same words as before, with other hyphens and spaces; or no longer from the same part of the text
        if said is None or found.get('how') != how or letters(said) == letters(early):
            name.row.pop('how', None)
            name.row.update(found)
            for link in name.links:
                link.says(link.said if said is None else said)


def _unlist(run: ApplyRun, renamed: list[UrlName]) -> None:
    """What a link no longer says isn't listed: the rows of the addresses whose links name_links() gave another name, unless another line's link
    still says the sentence."""
    gone = {id(name.row) for name in renamed if name.row['description'] is None or not name.still_said()}
    run.log['link_descriptions'] = [row for row in run.log['link_descriptions'] if id(row) not in gone]
    _count_url_names(run)
