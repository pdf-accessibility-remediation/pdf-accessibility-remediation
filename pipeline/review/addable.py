"""review/addable.py: what a person can add that the AI did not decide (an H1, an alt text, a section move).

adds = addable(wo, digest, ro, scans, printed)     {kind: [target]}, only the kinds that have any
"""

import functools
from collections.abc import Collection

from lib import readorder, tablegroups, tagnuls, workorder_check
from review.basics import table_value
from review.items import (
    ADD_KINDS,
    LEVELS,
    MAPPABLE,
    ONLY_COPY,
    _index,
    alike_notes,
    block_names,
    figure_notes,
    heading_notes,
    low_ppi,
    page_images,
    table_notes,
    unreadable_note,
)
from review.order import chain_previews


def _add(
    out, labels, N, /, kind, target, label, page=None, before=None, default=None, edit=None, options=None, **context
):
    """One target into out[kind]. labels: the pages' printed labels; N: the book's page count."""
    it = {
        'id': f'add:{kind}:{target}',
        'kind': kind,
        'key': kind,
        'target': target,
        'label': label,
        'page': page,
        'page_label': labels.get(page) if page else None,
        'before': before,
        'default': default,
        'edit': edit,
        'options': options,
        'context': {k: v for k, v in context.items() if v not in (None, '', [])},
    }
    it['images'] = page_images(it, N)
    out[kind].append(it)


def _add_headings(add, wo, digest, styles):
    decided = {it.get('obj') for it in wo.get('retype') or [] if isinstance(it, dict)}
    levels = sorted(workorder_check.ALLOWED, key=lambda t: (not t.startswith('H'), t))
    for k in ('headings', 'heading_candidates', 'elements'):
        for x in digest.get(k) or []:
            if x['obj'] in decided:
                continue
            decided.add(x['obj'])
            lv = x.get('level') or (styles.get(x.get('style')) or {}).get('maps_to') or x.get('style')
            add(
                'retype',
                x['obj'],
                x.get('text') or x['obj'],
                page=x.get('page'),
                before=lv,
                default=lv if lv in workorder_check.ALLOWED else 'P',
                edit='level',
                options=levels,
                style=x.get('style'),
                size=x.get('size'),
                next=x.get('next'),
                notes=heading_notes(x),
            )


def _add_figures(add, wo, digest, figs, scans):
    low = low_ppi(digest)
    has_alt = {it.get('obj') for it in wo.get('alt') or [] if isinstance(it, dict)}
    has_at = {it.get('obj') for it in wo.get('actual_text') or [] if isinstance(it, dict)}
    decoration = {it.get('obj') for it in (wo.get('artifacts') or {}).get('elements') or [] if isinstance(it, dict)}
    for o, f in figs.items():
        # #125 (M3): tiny inline glyph images get ActualText (or decoration override for ornaments)
        if f.get('glyph_in_text'):
            if o not in has_at:
                add(
                    'actual_text',
                    o,
                    f'Figure {o} (glyph in text)',
                    page=f.get('page'),
                    before=f.get('actual_text'),
                    default=f.get('actual_text') or '',
                    edit='text',
                    figure=f.get('image'),
                    area_pct=f.get('area_pct'),
                    next=(f.get('next') or {}).get('text'),
                    decoration=f'artifacts.elements:{o}' if o in decoration else None,
                    glyph_in_text=True,
                )
            add(
                'decoration',
                o,
                f'Figure {o} (inline ornament)',
                page=f.get('page'),
                before=f.get('actual_text') or f.get('alt'),
                default='ornament',
                edit='text',
                figure=f.get('image'),
                area_pct=f.get('area_pct'),
                next=(f.get('next') or {}).get('text'),
                decoration=f'artifacts.elements:{o}' if o in decoration else None,
                glyph_in_text=True,
            )
        kind = (scans or {}).get(o)
        if kind:  # #227 (231b): the AI's hide is refused, so a person can confirm it here
            add(
                'decoration',
                o,
                f'Figure {o} (page scan)',
                page=f.get('page'),
                before=tagnuls.shown(f.get('alt')),
                default='page scan',
                edit='text',
                figure=f.get('image'),
                area_pct=f.get('area_pct'),
                decoration=f'artifacts.elements:{o}' if o in decoration else None,
                unreadable=kind,
                notes=[unreadable_note(kind, ONLY_COPY)],
            )
        if o in has_alt:
            continue
        add(
            'alt',
            o,
            f'Figure {o}',
            page=f.get('page'),
            before=tagnuls.shown(f.get('alt')),
            default='',
            edit='text',
            figure=f.get('image'),
            area_pct=f.get('area_pct'),
            next=(f.get('next') or {}).get('text'),
            # the AI hid it: reject that first
            decoration=f'artifacts.elements:{o}' if o in decoration else None,
            low_ppi=low.get(o),
            notes=figure_notes(f),
            glyph_in_text=True if f.get('glyph_in_text') else None,
        )


def _add_whole_pages(add, wo, pfigs):
    done = {it.get('page') for it in wo.get('page_figures') or [] if isinstance(it, dict)}
    for p, pf in pfigs.items():
        if p not in done:
            add(
                'page_figures',
                p,
                f'Whole page {p} as one figure',
                page=p,
                default='',
                edit='text',
                figure=pf.get('image'),
            )


def _add_tables(add, wo, digest, by_obj, cited):
    done = {it.get('obj') for k in ('tables', 'flatten') for it in wo.get(k) or [] if isinstance(it, dict)}
    alike = alike_notes(wo, digest, cited)
    names = block_names(digest)
    for x in tablegroups.all_tables(digest):
        if x['obj'] not in done:
            add(
                'tables',
                x['obj'],
                names[x['obj']],
                page=x.get('page'),
                before={'header_cells': x.get('header_cells')},
                default=table_value({'header_rows': 1}),
                edit='table',
                first_rows=x.get('first_rows'),
                rows=x.get('rows'),
                cols=x.get('cols'),
                row_shapes=x.get('row_shapes'),
                notes=table_notes(x, {}, by_obj, cited, alike),
            )


def _add_styles(add, wo, styles):
    rm = wo.get('rolemap') or {}
    for s, st in styles.items():
        if s in rm or (st.get('maps_to') or s) not in MAPPABLE:
            continue
        pr = st.get('pages') or [None, None]
        add(
            'rolemap',
            s,
            f'Every "{s}" element',
            page=pr[0],
            before=st.get('maps_to'),
            default=st.get('maps_to') if st.get('maps_to') in LEVELS else 'P',
            edit='level',
            options=LEVELS,
            count=st.get('count'),
            samples=(st.get('samples') or [])[:4],
            style=s,
        )


def _add_document(add, wo, digest):
    doc = digest.get('document') or {}
    d = wo.get('document') or {}
    for k, label, edit in (('title', 'Title', 'text'), ('lang', 'Language', 'lang')):
        if k not in d:
            add('document', k, label, before=doc.get(k), default=doc.get(k) or '', edit=edit)


def _add_ocr_words(add, wo, words, sheet_of):
    done = {it.get('id') for it in wo.get('ocr_words') or [] if isinstance(it, dict)}
    for i, w in words.items():
        if i in done:
            continue
        sheet, cell = sheet_of.get(i, (None, None))
        add(
            'ocr_words',
            i,
            f'OCR read "{w.get("text")}"',
            page=(w.get('pages') or [None])[0],
            before=w.get('text'),
            default=w.get('text'),
            edit='text',
            count=w.get('count'),
            word=f'word/{i}.png' if cell else None,
            sheet=None if cell else sheet,
            word_id=i,
        )


def _add_moves(add, wo, ro):
    es = (ro or {}).get('entries') or []
    have = [
        (m['pages'], m.get('before_page'))
        for m in readorder.moves(wo)
        if isinstance(m.get('pages'), list) and len(m['pages']) == 2
    ]
    if es and len(have) < readorder.MAX_MOVES:
        # never before a block the rules remove
        flagged = {x['i'] for x in ro.get('flagged') or []} | set(ro.get('removed') or [])
        for x in ro.get('flagged') or []:
            if x.get('hidden_by_rules') or x.get('tied_by') or x.get('cleared_by'):
                continue
            if any(isinstance(p[0], int) and isinstance(p[1], int) and p[0] <= x['first'] <= p[1] for p, _ in have):
                continue  # the AI moves it
            e = es[x['i']]
            # #227: printed inside pages another section skips, so before that one goes on
            b = x['next'] if 'after' in x else suggest_before(es, x['i'], flagged)
            pv = chain_previews(es, have + [([x['first'], x['last']], b)], ro.get('removed_by'))[-1]
            if pv.get('candidates') != 1 or not pv.get('host_found'):
                continue  # the executor would refuse it: not offered
            add(
                'move_section',
                e['id'],
                f'{e.get("style") or "Section"} on PDF {x["first"]}'
                + (f': “{str(e.get("text")).strip()[:60]}”' if (e.get('text') or '').strip() else ''),
                page=x['first'],
                before=readorder.where(x),
                default={'pages': [x['first'], x['last']], 'before_page': b},
                edit='move',
                **pv,
            )


def addable(
    wo: dict, digest: dict, ro: dict | None = None, scans: dict | None = None, printed: dict | None = None
) -> dict[str, list[dict]]:
    """What a person can add that the AI did not decide, by kind: targets from the digest lists only, so the checks
    apply to an addition as they do to the AI's decisions. A target the AI already decided is changed on its card instead.
    ro (the reading order): a section move for each section read out of place that the work order does not take care
    of and no move of the AI's covers, while the work order holds fewer than readorder.MAX_MOVES; its preview comes
    after the AI's moves, as apply.py makes them.
    scans (unreadable_scans): the page scans only a person's own decision can hide. printed: as for build_items()."""
    labels, by_obj, styles, figs, pfigs, words, sheet_of = _index(digest)
    out = {k: [] for k in ADD_KINDS}
    add = functools.partial(_add, out, labels, digest['source']['pages'])
    _add_headings(add, wo, digest, styles)
    _add_figures(add, wo, digest, figs, scans)
    _add_whole_pages(add, wo, pfigs)
    _add_tables(add, wo, digest, by_obj, {**labels, **(printed or {})})
    _add_styles(add, wo, styles)
    _add_document(add, wo, digest)
    _add_ocr_words(add, wo, words, sheet_of)
    _add_moves(add, wo, ro)
    return {k: v for k, v in out.items() if v}


def suggest_before(es: list[dict], i: int, flagged: Collection[int] = ()) -> int | None:
    """The page to read entry i before, to put it back in its printed place: the first page of the earliest sibling that
    reads in page order and starts after it (None when it belongs at the end). flagged: indexes to pass over (siblings
    out of place, and those the text rules remove)."""
    e = es[i]
    later = [
        x['first']
        for j, x in enumerate(es)
        if j != i
        and j not in flagged
        and x.get('parent') == e.get('parent')
        and not x.get('skip')
        and x.get('first') is not None
        and x['first'] > e['first']
    ]
    return min(later) if later else None
