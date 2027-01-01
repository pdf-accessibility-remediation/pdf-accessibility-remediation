"""review/items.py: the cards of the review page: every decision of the work order with its context and priority group.

    items = build_items(wo, digest, order, ro)        the cards, in the order the page and the saved decisions know them by
    _index(digest)                                    the digest's lists by object, style, page and word id
    pages_to_render(items, N)                         sets the cards' page images

The notes a card shows (a likely running head, a table unlike its like, alt text that quotes the page) are made here too.
"""

import collections, functools, os, re
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

from lib import (
    auditrows,
    blankpics,
    captionplaces,
    headfilter,
    intakerows,
    keeplines,
    keptscans,
    labeljoin,
    langreq,
    langtag,
    latetext,
    morenumbers,
    ocrwords,
    readorder,
    tablegroups,
    tagnuls,
    topics,
    workorder_check,
)
from review.basics import load, table_value
from review.order import _order_findings, chain_previews, figures_card


LEVELS = sorted(workorder_check.ALLOWED - {'Figure'}, key=lambda t: (not t.startswith('H'), t))
HEADING = {'H1', 'H2', 'H3', 'H4', 'H5', 'H6'}
GROUPS = {
    1: 'H1 and title',
    2: 'Style-wide mappings',
    3: 'Heading-level changes',
    4: 'Screen reader exclusions',
    5: 'Reading order',
    6: 'Page-Specific Notes',
    7: 'Book-Wide Notes',
    8: 'Misread OCR words',
}
MOST_FIRST = (2, 8)  # groups ordered by how much of the book a card changes (page.html has the same)
READING = ('move_section', 'move_to_document_start', 'adopt_orphans')  # decisions that change the reading order
MOVES_CONTENT = ('captions',)  # other keys that move content (a caption into its figure's Div): group 5 too
PAGE_REF = re.compile(r'PDF (\d+)(?:\s*[–-]\s*(\d+))?')
PAGE_PNG = re.compile(r'(\d+)\.png$')
ADD_KINDS = {
    'retype': 'Heading or tag change',
    'alt': 'Alt text',
    'actual_text': 'Spoken text (glyph in text)',
    'decoration': 'Mark as decoration',
    'page_figures': 'Alt text',
    'tables': 'Table rows and headers',
    'rolemap': 'Style mapping',
    'document': 'Document',
    'ocr_words': 'OCR words',
    'move_section': 'Section move',
    'scan_table': 'Table on a scan',
    'text_page': 'Page treated as text',  # #227: these two have sections of their own (review/approvals.py)
    'rule_heading': 'Heading set by a rule',  # and this one too (lib/ruleheads.py)
    'page_numbers': 'Additional page numbers',  # #227: on the card of the rule that hides them (lib/morenumbers.py)
    'keep_line': 'Line that a hiding rule hides',  # #227: on the rule's card, or in a place of its own (lib/keeplines.py)
    'heading_group': 'Lines made headings',  # and this one (lib/headgroups.py)
    'move_text': 'Text read late',  # and this one (lib/latetext.py)
    labeljoin.KIND: 'Chapter label joined to its title',  # and this one (lib/labeljoin.py)
}
MAPPABLE = workorder_check.ALLOWED - {'Figure'} | {'H'}  # a style mapped to one of these can be given a new level


def _index(digest):
    """The digest's lists by object, style, page and word id: what the items and the addable targets are looked up in."""
    labels = {}
    for row in digest.get('page_map') or []:
        p, lab = (str(row).split('|') + ['', ''])[:2]
        if p.isdigit():
            labels[int(p)] = lab
    by_obj = {}
    # the last: named by an answer from an earlier digest
    for k in (
        'elements',
        'heading_candidates',
        'headings',
        'figures',
        'lists',
        'tables',
        'tables_not_shown',
        'not_shown_lines',
    ):
        for x in digest.get(k) or []:
            by_obj.setdefault(x['obj'], {**x, '_from': k})
    for k in captionplaces.GROUPS:
        for x in digest.get(k) or []:
            # its own page and style where captionplaces.with_places() put them, else those of its table or list
            if x.get('caption'):
                by_obj.setdefault(
                    x['caption']['obj'],
                    {'style': 'Caption', 'page': x.get('page'), **x['caption'], '_from': 'captions'},
                )
    sheet_of = {}  # word id -> (sheet image, its cell on the sheet, when the audit recorded it)
    # a place's id is no form's
    for sh in [
        *(digest.get('ocr_word_sheets') or []),
        *(digest.get('ocr_place_sheets') or []),
    ]:
        for i in range(sh['ids'][0], sh['ids'][1] + 1):
            sheet_of[i] = (sh['image'], (sh.get('cells') or {}).get(str(i)))
    return (
        labels,
        by_obj,
        {s['style']: s for s in digest.get('styles') or []},
        {f['obj']: f for f in digest.get('figures') or []},
        {pf['page']: pf for pf in digest.get('page_figures') or []},
        {w['id']: w for w in digest.get('ocr_words') or []},
        sheet_of,
    )


def label_says(R: str, run_dir: str | None = None) -> dict[int, str]:
    """{page: the number it prints, or ''} where the PDF's page label says another (lib/pagenums.py disputed()), from this session's trial run or the
    run's record. For the words on the page only: the labels in _index(), which the rules and the automatic decisions read, stay the PDF's own."""
    from lib import pagenums

    got = pagenums.says(load(os.path.join(R, '_audit', 'dryrun.json')) or {})
    return got or pagenums.says((load(os.path.join(run_dir or R, 'record.json')) or {}).get('verify'))


def _block_name(what: str, i: int, page: int | None, n: int | None, one: str, many: str) -> str:
    said = ([f'PDF {page}'] if page else []) + ([f'{n:,} {one if n == 1 else many}'] if n else [])
    return f'{what} {i:,}' + (': ' + ', '.join(said) if said else '')


BLOCKS = {'lists': 'List', 'tables': 'Table', 'tables_not_shown': 'Table'}  # the digest's list -> what stands in it


def place_name(what: str, page: int | None) -> str:
    """The name of a block that block_names() doesn't know: "Table on PDF 12", or "Table" alone. Never its object number, which says nothing to a person."""
    return f'{what} on PDF {page}' if page else what


def scan_table_label(offer: dict[str, Any]) -> str:
    """The name of a table offered from a scan: "Table on PDF 30", or "Table on PDF 30–32" when it goes on over several pages (its `pages`)."""
    pages = sorted({p for p in offer.get('pages') or [] if type(p) is int})
    if len(pages) < 2:
        return place_name('Table', offer.get('page'))
    return f'Table on PDF {pages[0]}–{pages[-1]}'


def label_scan_tables(targets: list[dict]) -> None:
    """Names the scanned tables among the addable targets (approvals.addable()) by every page they stand on."""
    for t in targets:
        if t.get('kind') == 'scan_table':
            t['label'] = scan_table_label(t['offer'])


def _by_page(blocks: list[dict]) -> Iterator[tuple[int, dict]]:
    return enumerate(sorted(blocks, key=lambda x: x.get('page') or 10**9), 1)


def block_names(digest: dict) -> dict[str, str]:
    """#227: {object: its name for a person}, "Table 13: PDF 128, 4 rows" and "List 5: PDF 12, 6 entries", numbered in the order of the pages."""
    lists, tables = _by_page(digest.get('lists') or []), _by_page(tablegroups.all_tables(digest))
    return {
        **{x['obj']: _block_name('List', i, x.get('page'), x.get('items'), 'entry', 'entries') for i, x in lists},
        **{x['obj']: _block_name('Table', i, x.get('page'), x.get('rows'), 'row', 'rows') for i, x in tables},
    }


def low_ppi(digest: dict) -> dict[str, float]:
    """{figure obj: ppi} of the figures the audit found drawn at a low resolution (issue #97, lib/lowres.py): their
    cards show it, so the reviewer knows which images a person should replace by hand."""
    return {x['obj']: x['ppi'] for x in digest.get('low_resolution') or [] if isinstance(x, dict) and x.get('obj')}


def figure_notes(f: dict) -> list[str]:
    """#227: what the audit noticed about a figure, as sentences for its card (lib/auditrows.py has the report's lines)."""
    out = [auditrows.photo_words(f['photographs'])] if f.get('photographs') else []
    if f.get('looks_like_text'):
        out.append(auditrows.TEXT_PAGE)
    c = f.get('later_caption') or {}
    if c.get('text'):
        n = c.get('figures_between') or 0
        out.append(
            f'A caption follows {n} figure{"" if n == 1 else "s"} further on and may belong to any of them: "{c["text"]}"'
        )
    return out


ALT_QUOTES_NOTE = (
    'This alt text quotes words printed on the page (marked above), such as a caption, a name or a title: {n} characters, spaces not '
    'counted. A screen reader may read them twice. Check that the alt text describes the picture and does not copy lines of the page.'
)
ALT_QUOTES_START = 'This alt text quotes words printed on the page'


def alt_quote_notes(R: str, items: list[dict], digest: dict) -> None:
    """102c: the cards of the AI's alt texts on kept page scans that quote words of the page's printed text get a note to
    check (keptscans.alt_verdict 'check', as apply.py logs it), with how many characters. The page's text is fulltext.json's kept_page_text.
    #227: such a card, and that of a refused text, also gets the copied words' places and the share (context.quote), and every one of these
    cards is known as such (context.kept_scan). Run again on the same items, it changes nothing."""
    kt = (load(os.path.join(R, '_audit', 'fulltext.json')) or {}).get('kept_page_text') or {}
    if not kt:
        return
    kf = {f['obj']: f for f in digest.get('figures') or [] if f.get('kept_by_picture_test')}
    for it in items:
        f = kf.get(it.get('context', {}).get('obj')) if it.get('key') == 'alt' else None
        t = kt.get(str(f.get('page')), '') if f and isinstance(it.get('ai'), str) else ''
        if t:
            it['context']['kept_scan'] = True
        q = keptscans.quote(it['ai'], t) if t else None
        if not q:
            continue
        c = it['context']
        c['quote'] = {**q, 'spans': [list(x) for x in q['spans']]}
        if q['kind'] == 'check':  # first of its notes: it is what an approval here is about
            c['notes'] = [ALT_QUOTES_NOTE.format(n=q['copied'])] + [
                n for n in c.get('notes') or [] if not str(n).startswith(ALT_QUOTES_START)
            ]


def unreadable_scans(pdf: str, digest: dict) -> dict[str, str]:
    """#227 (231b): {figure obj: 'sideways', 'upside_down' or 'pieces'} of the page scans apply.py doesn't hide on the AI's decision alone: the page's text can't
    stand in for them (keptscans.unreadable, from the intake record beside the run's input PDF)."""
    ps = keptscans.unreadable(pdf)
    return {
        f['obj']: ps[f['page']]
        for f in digest.get('figures') or []
        if f.get('page') in ps and (f.get('area_pct') or 0) >= 100 * keptscans.PAGE_SCAN_AREA
    }


ONLY_COPY = 'so this picture may be the only usable copy of the page. Look at the page before hiding it.'


def unreadable_note(kind: str, then: str) -> str:
    w = keptscans.UNREADABLE_WHY[kind]
    return f'{w[0].upper()}{w[1:]}, {then}'


def unreadable_scan_notes(items: list[dict], scans: dict[str, str]) -> None:
    """The AI's cards on those figures: what to look at, and the mark that problems() warns from (its decoration cards)."""
    for it in items:
        c = it.setdefault('context', {})
        o = c.get('obj') or str(it.get('id')).partition(':')[2]
        if o not in scans or not (it.get('key') == 'alt' or str(it.get('id')).startswith('artifacts.elements:')):
            continue
        if it['key'] == 'alt':
            note = unreadable_note(
                scans[o],
                "so this alt text can't be compared with it. Check that it describes the picture and does not copy lines of the page.",
            )
        else:
            c['unreadable'] = scans[o]
            note = unreadable_note(scans[o], ONLY_COPY)
        if note not in (c.get('notes') or []):
            c['notes'] = list(c.get('notes') or []) + [note]


def unreadable_scans_again(data: dict, ai: dict, digest: dict) -> None:
    """#227 (234r F1): the same for a review prepared before these notes existed, when its saved items are loaded: the notes, the mark and the offered
    "Mark as decoration" it lacks. No id, AI value or saved answer changes. A PDF or record that can't be read adds nothing (apply.py's own guard stays)."""
    try:
        scans = unreadable_scans(data.get('pdf') or '', digest)
    except Exception:
        return
    if not scans:
        return
    unreadable_scan_notes(data['items'], scans)
    from review import core

    adds = data.setdefault('addable', {})
    have = {t['id'] for t in adds.get('decoration') or []}
    new = [t for t in core.addable(ai, digest, scans=scans).get('decoration') or [] if t['id'] not in have]
    if new:
        adds['decoration'] = (adds.get('decoration') or []) + new
        data['add_kinds'] = ADD_KINDS


def heading_notes(x: dict, to: str | None = '') -> list[str]:
    """#227: a heading that repeats a line printed at the top of nearby pages, or a line the audit takes for something else (lib/headfilter.py)."""
    if x.get('unlikely') in headfilter.REASONS and str(to or '').startswith('H'):
        kind = headfilter.REASONS[x['unlikely']][0]
        return [
            f'This looks like {"an" if kind[0] in "aeiou" else "a"} {kind}, so it may not be a heading. Compare it with the page.'
        ]
    return {
        'likely': [
            'The same line comes back at the top of nearby pages, so this is likely a running head and not a heading. Compare it with the page.'
        ],
        'unclear': [
            'The same line comes back at the top of nearby pages. This may be the real heading that the running head repeats, or the running head itself. Compare it with the page.'
        ],
    }.get(x.get('running_head')) or []


def alike_notes(wo: dict, digest: dict, labels: dict) -> dict[str, str]:
    """#227: {obj: a sentence} for every table of a group that looks alike and wasn't treated alike (lib/tablegroups.py): the report lists the same groups."""
    out = {}
    for g in tablegroups.uneven(tablegroups.all_tables(digest), wo):
        ts = [t for x in g.values() for t in x]
        how = '; '.join(
            f'{len(x):,} {auditrows.headers_say(k)} ({intakerows.spell([t.get("page") for t in x], labels)})'
            for k, x in sorted(g.items(), key=lambda kx: -len(kx[1]))
        )
        for t in ts:
            out[t['obj']] = (
                f"{len(ts):,} tables of this book have this first row and as many columns, and the AI didn't treat them the same way: {how}. Either can be appropriate. Compare them with the pages."
            )
    return out


def table_notes(
    x: dict, it: dict, by_obj: dict[str, dict], labels: dict, alike: dict[str, str] | None = None
) -> list[str]:
    """#227: a table that looks like others the AI treated in another way, that may carry on the one before it, or that the AI read as printing no
    column names."""
    m = x.get('may_continue') or {}
    b = by_obj.get(m.get('obj')) or {}
    out = [alike[x['obj']]] if x.get('obj') in (alike or {}) else []
    if it.get('no_headers') is True:
        out.append('The AI found no column names in this table, so every cell is read as data.')
    if m:
        lab = labels.get(b.get('page'))
        where = (
            f' on PDF {b["page"]}' + (f' (printed {lab})' if lab and str(lab) != str(b['page']) else '')
            if b.get('page')
            else ''
        )
        out.append(
            f'It starts where the table{where} ends, with as many columns, and does not print the column names again. If it carries on that table, '
            'its cells have to be linked to those headers by hand.'
        )
    return out


class _Known(NamedTuple):
    """What the digest says about the targets of the decisions: _index()'s lists, and what the notes and the names are made from."""

    labels: dict[int, str]
    by_obj: dict[str, dict]
    styles: dict[str, dict]
    figs: dict[str, dict]
    pfigs: dict[int, dict]
    words: dict[int, dict]
    sheet_of: dict[int, tuple]
    cited: dict[int, str]  # the page numbers for a sentence that names another page
    low: dict[str, Any]
    names: dict[str, str]
    alike: dict[str, str]


def _known(wo: dict, digest: dict, printed: dict | None) -> _Known:
    index = _index(digest)
    cited = {**index[0], **(printed or {})}
    return _Known(*index, cited, low_ppi(digest), block_names(digest), alike_notes(wo, digest, cited))


def _add_card(
    items: list[dict],
    labels: dict[int, str],
    /,
    id_: str,
    key: str,
    kind: str,
    loc: list | None,
    ai: Any,
    label: str,
    page: int | None = None,
    before: Any = None,
    edit: str | None = None,
    field: str | None = None,
    options: list | None = None,
    pages: list | None = None,
    **context: Any,
) -> None:
    """One card at the end of items. context: what the page shows beside the decision; what is empty is left out."""
    if context.get('confidence') is None and isinstance(ai, dict):
        context['confidence'] = ai.get('confidence')  # any kind of decision can carry one
    context = {k: v for k, v in context.items() if v not in (None, '', [])}
    items.append(
        {
            'id': id_,
            'key': key,
            'kind': kind,
            'loc': loc,
            'field': field,
            'ai': ai,
            'before': before,
            'label': label,
            'page': page,
            'page_label': labels.get(page) if page else None,
            'pages': pages,
            'edit': edit,
            'options': options,
            'context': context,
            'priority': None,
            'images': [],
        }
    )


def _level_of(known: _Known, obj: Any) -> Any:
    x = known.by_obj.get(obj) or {}
    return x.get('level') or x.get('style')


def _retype_cards(add: Callable, wo: dict, known: _Known) -> None:
    for i, it in enumerate(wo.get('retype') or []):
        x = known.by_obj.get(it.get('obj')) or {}
        add(
            f'retype:{it.get("obj")}',
            'retype',
            'Heading or tag change',
            ['retype', i],
            it.get('type'),
            x.get('text') or it.get('obj'),
            page=x.get('page'),
            before=_level_of(known, it.get('obj')),
            edit='level',
            field='type',
            options=sorted(workorder_check.ALLOWED, key=lambda t: (not t.startswith('H'), t)),
            why=it.get('why'),
            confidence=it.get('confidence'),
            obj=it.get('obj'),
            notes=heading_notes(x, it.get('type')),
        )


def _style_cards(add: Callable, wo: dict, digest: dict, known: _Known) -> None:
    heads = collections.defaultdict(list)
    for h in digest.get('headings') or []:
        if h.get('running_head'):
            heads[h.get('style')].append(h.get('page'))
    for s, t in (wo.get('rolemap') or {}).items():
        st = known.styles.get(s) or {}
        pr = st.get('pages') or [None, None]
        add(
            f'rolemap:{s}',
            'rolemap',
            'Style mapping',
            ['rolemap', s],
            t,
            f'Every "{s}" element',
            page=pr[0],
            pages=pr,
            before=st.get('maps_to'),
            edit='level',
            options=LEVELS,
            count=st.get('count'),
            samples=(st.get('samples') or [])[:4],
            style=s,
            notes=[
                f'{len(heads[s]):,} of these {"looks like a running head" if len(heads[s]) == 1 else "look like running heads"} ({intakerows.spell(heads[s], known.labels)}).'
            ]
            if s in heads
            else [],
        )


def _spoken_cards(add: Callable, wo: dict, known: _Known) -> None:
    for i, it in enumerate(wo.get('actual_text') or []):
        x = known.by_obj.get(it.get('obj')) or {}
        add(
            f'actual_text:{it.get("obj")}',
            'actual_text',
            'Spoken text',
            ['actual_text', i],
            it.get('text'),
            x.get('text') or it.get('obj'),
            page=x.get('page'),
            before=x.get('text'),
            edit='text',
            field='text',
            why=it.get('why'),
            obj=it.get('obj'),
        )


def _merge_cards(add: Callable, wo: dict, known: _Known) -> None:
    for i, it in enumerate(wo.get('merges') or []):
        add(
            f'merges:{i}',
            'merges',
            'Heading merge',
            ['merges', i],
            it,
            f'Merge "{it.get("style")}" into the {it.get("direction")} {"/".join(it.get("with") or [])}',
            why=it.get('why'),
        )
    for i, it in enumerate(wo.get('join') or []):
        line, head = known.by_obj.get(it.get('obj')) or {}, known.by_obj.get(it.get('into')) or {}
        add(
            f'join:{it.get("obj")}',
            'join',
            'Heading merge',
            ['join', i],
            it,
            line.get('text') or it.get('obj'),
            page=line.get('page') or head.get('page'),
            before=_level_of(known, it.get('obj')),
            why=it.get('why'),
            confidence=it.get('confidence'),
            obj=it.get('obj'),
            into=head.get('text') or it.get('into'),
        )


def _document_cards(add: Callable, wo: dict, digest: dict) -> None:
    doc = digest.get('document') or {}
    for k, v in (wo.get('document') or {}).items():
        add(
            f'document.{k}',
            'document',
            'Document',
            ['document', k],
            v,
            {
                'title': 'Title',
                'lang': 'Language',
                'display_doc_title': 'Title shown in the window',
                'remove_empty_acroform': 'Empty form definition',
            }.get(k, k),
            before=doc.get(k),
            edit={'title': 'text', 'lang': 'lang'}.get(k),
        )


def _alt_cards(add: Callable, wo: dict, known: _Known) -> None:
    for i, it in enumerate(wo.get('alt') or []):
        f = known.figs.get(it.get('obj')) or {}
        add(
            f'alt:{it.get("obj")}',
            'alt',
            'Alt text',
            ['alt', i],
            it.get('alt'),
            f'Figure {it.get("obj")}',
            page=f.get('page'),
            before=tagnuls.shown(f.get('alt')),
            edit='text',
            field='alt',
            figure=f.get('image'),
            area_pct=f.get('area_pct'),
            why=it.get('why'),
            confidence=it.get('confidence'),
            obj=it.get('obj'),
            low_ppi=known.low.get(it.get('obj')),
            notes=figure_notes(f),
        )
    for i, it in enumerate(wo.get('page_figures') or []):
        pf = known.pfigs.get(it.get('page')) or {}
        add(
            f'page_figures:{it.get("page")}',
            'page_figures',
            'Alt text',
            ['page_figures', i],
            it.get('alt'),
            f'Whole page {it.get("page")} as one figure',
            page=it.get('page'),
            edit='text',
            field='alt',
            figure=pf.get('image'),
            why=it.get('why'),
        )


def _table_cards(add: Callable, wo: dict, known: _Known) -> None:
    by_obj, names, alike = known.by_obj, known.names, known.alike
    for i, it in enumerate(wo.get('tables') or []):
        x = by_obj.get(it.get('obj')) or {}
        add(
            f'tables:{it.get("obj")}',
            'tables',
            'Table rows and headers',
            ['tables', i],
            table_value(it),
            names.get(it.get('obj')) or place_name('Table', x.get('page')),
            page=x.get('page'),
            before={'header_cells': x.get('header_cells')},
            edit='table',
            first_rows=x.get('first_rows'),
            rows=x.get('rows'),
            cols=x.get('cols'),
            row_shapes=x.get('row_shapes'),
            notes=table_notes(x, it, by_obj, known.cited, alike),
            row_reading={k: it[k] for k in ('title_rows', 'note_rows', 'group_rows', 'repeat_rows') if it.get(k)},
            why=it.get('why'),
            obj=it.get('obj'),
        )
    for key in ('flatten', 'keep_lists'):
        for i, it in enumerate(wo.get(key) or []):
            x = by_obj.get(it.get('obj')) or {}
            add(
                f'{key}:{it.get("obj")}',
                key,
                'Lists and tables',
                [key, i],
                it,
                names.get(it.get('obj')) or place_name(BLOCKS.get(x.get('_from'), 'Element'), x.get('page')),
                page=x.get('page'),
                first=x.get('first_items') or x.get('first_rows'),
                why=it.get('why'),
                notes=[alike[it['obj']]] if it.get('obj') in alike else [],
            )


def _artifact_cards(add: Callable, wo: dict, known: _Known) -> None:
    a = wo.get('artifacts') or {}
    for i, it in enumerate(a.get('elements') or []):
        f = known.figs.get(it.get('obj')) or {}
        add(
            f'artifacts.elements:{it.get("obj")}',
            'artifacts',
            'Decoration',
            ['artifacts', 'elements', i],
            it,
            f'Figure {it.get("obj")} as decoration'
            + (f' ({name})' if (name := topics.staff_label(it.get('label'))) else ''),
            page=f.get('page'),
            figure=f.get('image'),
            notes=[*figure_notes(f), *([blankpics.NOTE] if it.get(blankpics.FOUND_BY) == blankpics.PIPELINE else [])],
        )
    for sub in ('text_rules', 'untagged'):
        for i, it in enumerate(a.get(sub) or []):
            pr = it.get('pages') or [None, None]
            add(
                f'artifacts.{sub}:{i}',
                'artifacts',
                'Decoration',
                ['artifacts', sub, i],
                it,
                topics.staff_label(it.get('label')) or ('Text rule' if sub == 'text_rules' else 'Untagged content'),
                page=pr[0],
                pages=pr,
                regex=it.get('regex'),
                band=it.get('band'),
                where=it.get('where'),
                type=it.get('type'),
            )


def _ocr_cards(add: Callable, wo: dict, known: _Known) -> None:
    for i, it in enumerate(wo.get('ocr_words') or []):
        w = known.words.get(it.get('id')) or {}
        sheet, cell = known.sheet_of.get(it.get('id'), (None, None))
        add(
            f'ocr_words:{it.get("id")}',
            'ocr_words',
            'OCR words',
            ['ocr_words', i],
            it.get('reads'),
            f'OCR read "{it.get("text")}"',
            page=(w.get('pages') or [None])[0],
            before=it.get('text'),
            edit='text',
            field='reads',
            count=it.get('count') or w.get('count'),
            word=f'word/{it.get("id")}.png' if cell else None,
            sheet=None if cell else sheet,
            word_id=it.get('id'),
        )
    form_reads = {it.get('id'): it.get('reads') for it in wo.get('ocr_words') or []}
    # one place of a form, read otherwise than the form or not read at all
    for i, it in enumerate(wo.get('ocr_places') or []):
        if ocrwords.as_its_form(it, form_reads):  # the form's card decides it (follow_forms)
            continue
        sheet, cell = known.sheet_of.get(it['id'], (None, None))
        add(
            f'ocr_places:{it["id"]}',
            'ocr_places',
            'OCR words',
            ['ocr_places', i],
            it.get('reads'),
            f'OCR read "{it["text"]}" in this place',
            page=it['page'],
            before=it['text'],
            edit='text',
            field='reads',
            form_reads=form_reads.get(it['of']),
            unread=it.get('unread'),
            word=f'word/{it["id"]}.png' if cell else None,
            sheet=None if cell else sheet,
            word_id=it['id'],
        )
    for i, it in enumerate(wo.get('page_readings') or []):  # read_pages.py (#49): a whole page transcribed by the AI
        pg_ = it.get('page') if isinstance(it, dict) else None
        add(
            f'page_readings:{i}',
            'page_readings',
            'Page readings',
            ['page_readings', i],
            (it or {}).get('text'),
            f'AI reading of page {known.labels.get(pg_) or pg_}',
            page=pg_ if isinstance(pg_, int) else None,
            edit='text',
            field='text',
        )


def _deferral_cards(add: Callable, wo: dict) -> None:
    for i, it in enumerate(wo.get('deferrals') or []):
        ps = (
            [p for p in it.get('pages') or [] if isinstance(p, int) and not isinstance(p, bool)]
            if isinstance(it, dict)
            else []
        )
        pr = it.get('page_range') if isinstance(it, dict) else None
        if (
            isinstance(pr, list)
            and len(pr) == 2
            and all(isinstance(p, int) and not isinstance(p, bool) for p in pr)
            and pr[0] <= pr[1]
        ):
            ps = ps + pr
        add(
            f'deferrals:{i}',
            'deferrals',
            'Deferred by the AI',
            ['deferrals', i],
            it,
            (it or {}).get('what') or 'Deferral',
            page=min(ps) if ps else None,
            pages=[min(ps), max(ps)] if ps else None,
            why=(it or {}).get('why'),
        )


def _move_cards(add: Callable, wo: dict, order: list | None, ro: dict | None) -> None:
    """The section moves, each with its preview and what became of it in the trial run."""
    mss = [
        (i, m) for i, m in enumerate(readorder.moves(wo)) if isinstance(m.get('pages'), list) and len(m['pages']) == 2
    ]
    pvs = chain_previews(order, [(m['pages'], m.get('before_page')) for _, m in mss], (ro or {}).get('removed_by'))
    dr = (ro or {}).get('dryrun') or {}
    trials = dr.get('section_moves') or ([dr['section_move']] if dr.get('section_move') else [])
    for k, ((i, ms), pv) in enumerate(zip(mss, pvs)):  # card ids: move_section, then move_section:1, :2
        (a, b), c = ms['pages'], ms.get('before_page')
        add(
            'move_section' if k == 0 else f'move_section:{k}',
            'move_section',
            'Reading order',
            ['move_section'] if isinstance(wo.get('move_section'), dict) else ['move_section', i],
            ms,
            f'Section on PDF {a}–{b} read before PDF {c}',
            page=a if isinstance(a, int) else None,
            pages=[a, b] if all(isinstance(x, int) for x in (a, b)) else None,
            edit='move',
            before_page=c,
            why=ms.get('why'),
            trial=trials[k] if k < len(trials) else None,
            move_number=k + 1 if len(mss) > 1 else None,
            **pv,
        )


def _read_first_cards(add: Callable, wo: dict, known: _Known) -> None:
    for i, o in enumerate(wo.get('move_to_document_start') or []):
        f = known.figs.get(o) or {}
        add(
            f'move_to_document_start:{i}',
            'move_to_document_start',
            'Reading order',
            ['move_to_document_start', i],
            o,
            f'{"Figure" if f else "Element"} {o} read first',
            page=f.get('page') or 1,
            figure=f.get('image'),
            area_pct=f.get('area_pct'),
        )


def _orphan_cards(add: Callable, wo: dict, digest: dict) -> None:
    for i, r in enumerate(wo.get('adopt_orphans') or []):
        ps = r.get('pages') if isinstance(r, dict) else None
        ps = ps if isinstance(ps, list) and len(ps) == 2 and all(isinstance(p, int) for p in ps) else None
        runs = [
            {
                'page': u['page'],
                'runs': [
                    x['text']
                    for x in u.get('runs') or []
                    if x.get('kind') == 'orphan' and (x.get('text') or '').strip()
                ],
                'count': u.get('orphan_runs'),
            }
            for u in (digest.get('unowned_content') or []) + (digest.get('unowned_not_shown') or [])
            if ps and ps[0] <= u.get('page', 0) <= ps[1] and u.get('orphan_runs')
        ]
        add(
            f'adopt_orphans:{i}',
            'adopt_orphans',
            'Reading order',
            ['adopt_orphans', i],
            r,
            topics.staff_label((r or {}).get('label')) or 'Orphan text',
            page=ps[0] if ps else None,
            pages=ps,
            orphans=runs[:6],
        )


def _page_approval(f: dict, contradicted: bool) -> bool:
    """Whether "Approve all on this page" may approve a word form. #227: never one whose code its explanations contradict, unseen with a page
    of others. 274: nor a word with Hawaiian marks as Pidgin."""
    return bool(
        f.get('tag')
        and f.get('confidence') == 'high'
        and 'cjk:han_only' not in (f.get('class') or [])
        and f.get('group') != 'existing'
        and f.get('why') != 'varies'
        and not contradicted
        and not (str(f.get('lang')).split('-')[0] == 'hwc' and ocrwords.hawaiian_marks(f.get('form')))
    )


def _language_cards(add: Callable, lp: dict, contexts: dict | None) -> None:
    """#118: one row per word form a person decides (review 06, stage D)."""
    pages_of = collections.defaultdict(set)
    for pg_, _segs, fi_ in langreq.rows(lp):
        pages_of[fi_].add(pg_)
    # #227: codes their explanations contradict
    clash = {i: c for c in langtag.code_conflicts(lp.get('forms')) for i in c['forms']}
    wrong = publisher_tags(lp.get('forms'))  # #227: English words the publisher tagged as another language
    # Latin-script names and English words left untagged are listed, not decided, unless the AI tagged nothing at all (then every form is a row)
    rows = set(langreq.to_decide(lp.get('forms')))
    left = langtag.pidgin_left(lp.get('forms'), contexts, rows)
    # #227 (291): after the rows, the optional Pidgin fold's, the clear ones first
    for i in sorted(rows) + sorted(left, key=lambda i: (not left[i]['clear'], i)):
        f = lp['forms'][i]
        ps = sorted(pages_of.get(i) or [])
        rd = f.get('reading') if isinstance(f.get('reading'), dict) else None
        # #124: the printed reading names the row's language
        reading_bulk = reading_match(f, rd) if 'cjk:han_only' in (f.get('class') or []) else False
        suggested = {}
        if i in left:  # #227 (291): the AI's words, a person's tag
            suggested = {
                'suggest': 'hwc',
                'suggest_name': langtag.name('hwc'),
                'pidgin_bulk': left[i]['clear'] or None,
                'pidgin_why': langtag.PIDGIN_WHY.get(left[i]['why']),
            }
        add(
            f'language:{f.get("key") or i}',
            'language_parts',
            'Languages',
            ['language_parts', 'forms', i],
            f.get('lang') if f.get('tag') else None,
            f.get('form') or '',
            page=ps[0] if ps else None,
            pages=[ps[0], ps[-1]] if ps else None,
            edit='lang',
            field='lang',
            lang_name=langtag.name(f.get('lang')) if f.get('tag') and f.get('lang') else None,
            group=f.get('group'),
            why=f.get('why'),
            evidence=f.get('evidence'),
            current=f.get('current'),
            carried=f.get('carried'),
            places=f.get('places'),
            page_list=ps[:30],
            form_key=f.get('key'),
            bulk=_page_approval(f, i in clash) or None,
            needs_person=bool(f.get('person')) or None,
            confidence=f.get('confidence'),
            # an untagged answer's language (review 14, 2)
            guess=f.get('lang') if not f.get('tag') and f.get('lang') else None,
            rule=f.get('rule'),
            reading=rd,
            reading_bulk=reading_bulk or None,
            rule_bulk=rule_match(f) or None,  # #132: the row the reading rule decided
            no_answer=f.get('no_answer'),  # #137: why there is no AI answer
            # proposal 14: the dictionary marks
            latin_list=f.get('latin_list') or None,
            latin_phrase=f.get('latin_phrase') or None,
            # #227
            code_conflict={k: clash[i][k] for k in ('lang', 'name', 'says', 'says_name', 'named', 'of')}
            if i in clash
            else None,
            publisher_tag=wrong.get(i),
            # #215: only a correction holds it, and the corrected words around it
            found_in=f.get('found_in'),
            corrected_pages=f.get('corrected_pages'),
            snippet=f.get('snippet') if f.get('found_in') else None,
            **suggested,
        )


def _note_card(add: Callable, wo: dict, N: int) -> None:
    refs = sorted({int(m.group(1)) for m in PAGE_REF.finditer(wo['notes_for_reviewer']) if 1 <= int(m.group(1)) <= N})
    add(
        'notes_for_reviewer',
        'notes_for_reviewer',
        'Deferred by the AI',
        ['notes_for_reviewer'],
        wo['notes_for_reviewer'],
        'Note to the reviewer from the AI',
        page=refs[0] if refs else None,
        page_refs=refs,
    )


# The keys of the work order that have cards of their own above, or need none
OWN_CARDS = {
    'retype',
    'headings_kept',
    'rolemap',
    'actual_text',
    'merges',
    'join',
    'document',
    'alt',
    'page_figures',
    'tables',
    'flatten',
    'keep_lists',
    'artifacts',
    'ocr_words',
    'ocr_places',
    'page_readings',
    'deferrals',
    'notes_for_reviewer',
    'schema',
    keeplines.KEY,
    labeljoin.KEY,
    morenumbers.KEY,
    latetext.KEY,
    *READING,
} | workorder_check.META


def _other_cards(add: Callable, wo: dict, ro: dict | None) -> None:
    listed = set(OWN_CARDS)
    if langreq.has_forms(wo.get('language_parts') or {}):
        listed.add('language_parts')
    if figures_card(ro):
        listed.add('fix_figure_order')  # the "Figures and Tables Moved" card is that decision
    for k, v in wo.items():
        if k not in listed:
            add(f'key:{k}', k, 'Reading order' if k in MOVES_CONTENT else 'Other decisions', [k], v, k)


def _priority(it: dict, N: int) -> int | None:
    """The card's priority group, by fixed rules, no model. None: it has none."""
    k, b, ai = it['key'], it['before'], it['ai']
    if k == 'document' and it['id'] == 'document.title':
        return 1
    if k in ('retype', 'rolemap') and ('H1' in (b, ai)) and b != ai:
        return 1
    if k == 'rolemap':
        return 2
    if k == 'join':
        return 3
    if k == 'retype' and b != ai and (b in HEADING or ai in HEADING):
        return 3
    if k == 'artifacts' and it['loc'][1] in ('text_rules', 'untagged'):
        return 4
    if k in READING or k in MOVES_CONTENT or k == 'reading_order':
        return 5
    if k == 'deferrals':
        p = it['pages']
        return 6 if p and (p[1] - p[0] + 1) <= N / 2 else 7
    if k == 'notes_for_reviewer':
        return 6 if it['context'].get('page_refs') else 7
    if k in ('ocr_words', 'ocr_places'):  # #224: each changes the spoken text everywhere the word is printed
        return 8
    return None


def build_items(
    wo: dict,
    digest: dict,
    order: list | None = None,
    ro: dict | None = None,
    contexts: dict | None = None,
    printed: dict | None = None,
) -> list[dict]:
    """order: the reading order's entries, for the move preview. ro: the whole reading order (reading_order()); with it,
    each finding no decision answers becomes a card (seen only), and each text rule's card lists what it hides.
    printed: label_says(), for the sentences that name another page; the page itself words the rest (page.html printedNo()).
    The order of the calls is the order of the cards."""
    N = digest['source']['pages']
    known = _known(wo, digest, printed)
    items: list[dict] = []
    add = functools.partial(_add_card, items, known.labels)
    _retype_cards(add, wo, known)
    _style_cards(add, wo, digest, known)
    _spoken_cards(add, wo, known)
    _merge_cards(add, wo, known)
    _document_cards(add, wo, digest)
    _alt_cards(add, wo, known)
    _table_cards(add, wo, known)
    _artifact_cards(add, wo, known)
    _ocr_cards(add, wo, known)
    _deferral_cards(add, wo)
    _move_cards(add, wo, order, ro)
    _read_first_cards(add, wo, known)
    _orphan_cards(add, wo, digest)
    lp = wo.get('language_parts') or {}
    if langreq.has_forms(lp):
        _language_cards(add, lp, contexts)
    if wo.get('notes_for_reviewer'):
        _note_card(add, wo, N)
    _other_cards(add, wo, ro)
    if ro:
        _order_findings(ro, add, items, wo)
    for it in items:
        it['priority'] = _priority(it, N)
    return items


def order(items: list[dict]) -> list[dict]:
    """Priority items by group, then page (style mappings: most elements first; misread words: the most frequent first)."""

    def key(it):
        g = it['priority']
        return (
            g,
            -(it['context'].get('count') or 0) if g in MOST_FIRST else 0,
            it['page'] if it['page'] is not None else 10**9,
        )

    return sorted([it for it in items if it['priority']], key=key)


def page_images(it: dict, N: int) -> list[str]:
    """Page images to show beside an item or an addable target: its page, and the pages either side of a heading decision."""
    ps = [it['page']] if it['page'] else []
    if it['page'] and (it.get('priority') in (1, 3) or it['key'] == 'retype'):
        ps = [it['page'] - 1, it['page'], it['page'] + 1]
    if it['key'] == 'notes_for_reviewer':
        ps = it['context'].get('page_refs', [])[:6]
    if it['key'] == 'reading_order':
        ps = it['context'].get('show_pages', [])[:6]
    if it['key'] in READING and it.get('pages'):
        c = it['context'].get('before_page')
        ps = sorted(set(it['pages'] + ([c - 1, c] if it['key'] == 'move_section' and isinstance(c, int) else [])))[:6]
    return [f'review_pages/page_{p:03d}.png' for p in ps if 1 <= p <= N]


def pages_to_render(items: list[dict], N: int) -> list[int]:
    """Sets every item's page images; returns the priority items' pages, in review order.
    They are not rendered here: the review server renders each page the first time the browser asks for it."""
    for it in items:
        it['images'] = page_images(it, N)
    want = []
    for it in order(items):
        want += [p for p in (int(PAGE_PNG.search(x).group(1)) for x in it['images']) if p not in want]
    return want


TAG_MIN = 5  # word forms with one wrong publisher's tag that make a group


def publisher_tags(forms: list | None) -> dict[int, dict]:
    """#227: {index: {lang, name, of}} of the English words that carry one and the same publisher's tag for another language, each found with high
    confidence. A box decides the group: every tag removed ("rejected") or kept ("approved"). An answer of medium confidence stays a decision of its own."""
    by = collections.defaultdict(list)
    for i, f in enumerate(forms or []):
        if (
            isinstance(f, dict)
            and isinstance(f.get('current'), str)
            and f['current']
            and not f.get('tag')
            and f.get('why') == 'english'
            and f.get('confidence') == 'high'
            and f['current'].split('-')[0].lower() != 'en'
        ):
            by[f['current']].append(i)
    return {
        i: {'lang': c, 'name': langtag.name(c) or c, 'of': len(ix)}
        for c, ix in by.items()
        if len(ix) >= TAG_MIN
        for i in ix
    }


def reading_match(f: dict, rd: Any) -> bool:
    """#124: a row written only in Chinese characters qualifies for "Approve forms with matching readings" when its
    tag (high or medium confidence, one language, never a publisher's tag) has the language the reading printed beside
    the characters names (lib/hanreading.py: computed from the text, never from the AI's evidence; bibliography entries
    are not evidence), and no reading names another language."""
    if not (isinstance(rd, dict) and f.get('tag') and f.get('lang') and f.get('confidence') in ('high', 'medium')):
        return False
    if f.get('rule'):
        return False  # #132: the rule's language is the reading itself: compared with itself
    if f.get('group') == 'existing' or f.get('current') or f.get('why') == 'varies':
        return False
    if not rd.get('lang') or list(rd.get('langs') or []) != [rd['lang']]:
        return False  # none, or mixed
    from lib import scripts

    return scripts.primary(rd['lang']) == scripts.primary(f['lang'])


def rule_match(f: dict) -> bool:
    """#132 (reading-rule follow-up): a row the reading rule decided (`rule`: reading) with a tag, never a publisher's tag
    or a mixed answer, qualifies for "Approve forms decided by their printed reading": only the printed reading stands
    behind it, and the button says so."""
    return bool(
        f.get('rule') == 'reading'
        and f.get('tag')
        and f.get('lang')
        and f.get('group') != 'existing'
        and not f.get('current')
        and f.get('why') != 'varies'
    )


def with_caption_places(R: str, digest: dict) -> dict:
    """The digest with each caption's own page, for the cards (lib/captionplaces.py). An older audit didn't keep it: then the finished run's record has it."""
    fulltext = load(os.path.join(R, '_audit', 'fulltext.json')) or {}
    record = (
        None
        if captionplaces.KEY in fulltext
        else load(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json'))
    )
    return captionplaces.with_places(digest, fulltext, (record or {}).get('apply'))
