"""review/gaps.py: what is still missing once the reviewed order is applied, and what the person changed in it.

gaps(wo, digest, ai, heads)      [{id, what, title, rule, links, add?}]: a warning each, never a block
heads_of(R, wo, digest)          the result's headings with the order's choices put in, for the levels
diff(ai, final)                  [{where, id, change, ai, person}]
"""

import json, os, re
from typing import Any

from lib import (
    auditrows,
    captionlevels,
    headgroups,
    headlist,
    keeplines,
    keptscans,
    labeljoin,
    latetext,
    morenumbers,
    ruleheads,
    tablegroups,
    workorder_check,
)
from review import approvals, restorelines
from review.basics import load
from review.items import _index, with_caption_places


def _level(style, wo, styles):
    st = styles.get(style) or {}
    return (wo.get('rolemap') or {}).get(style) or st.get('maps_to') or style


def heads_of(R: str, wo: dict, digest: dict) -> list[dict] | None:
    """#227 (283): the current result's headings in reading order with wo's choices put in (lib/headlist.py). None in a first review, and for a result
    from before that list was written: then the levels are judged from the digest and the order alone, unless a person made a group of lines headings.
    The audit's file of those lines holds every heading of the PDF, so the list is made from it."""
    # looked up when called, so a replaced core.group_lines is the one that runs
    from review import core

    _labels, by_obj, styles, *_rest = _index(digest)
    b = load(os.path.join(R, headlist.FILE))
    need = {*headgroups.retypes(wo), *(b or {}).get('types', ())} - {None}
    if any((by_obj.get(o) or {}).get('_from') == 'captions' for o in need):
        # a caption that a choice makes a heading goes where it stands
        by_obj = _index(with_caption_places(R, digest))[1]
    if headgroups.KEY in wo or need - by_obj.keys():
        rows = (core.group_lines(R) or {}).get('lines') or []
        rank = {x['obj']: i for i, x in enumerate(rows)}
        split = {
            r.get('obj')
            for it in wo.get(headgroups.KEY) or []
            if isinstance(it, dict)
            for r in it.get('lines') or []
            if isinstance(r, dict) and r.get('cut')
        }
        # a heading separated from its text is a new tag: its own words, never the whole paragraph's
        by_obj = {
            **{x['obj']: x for x in rows if x['obj'] in need},
            **by_obj,
            **{x['obj']: x for x in rows if x['obj'] in split},
        }
        if not b and rows:
            b = {
                'rows': [
                    headlist.entry(x['page'], x['text'], x.get('style'), x['level'], x['obj'])
                    for x in rows
                    if x.get('level')
                ],
                'types': {},
                'roles': {},
                'offers': {},
            }
        if b and need & rank.keys() - (b.get('place') or {}).keys():
            b = {**b, 'place': rank}
    return headlist.after(b, wo, by_obj, styles)


H1_RULE = 'A book should have a single H1 heading for its title.'


def _place(key, say, text='', **at):
    return {'key': key, 'say': say, 'text': text, **{k: v for k, v in at.items() if v is not None}}


def _quoted(text):
    return f'"{text}"' if str(text or '').strip() else '(no text)'


def _head_place(h):
    """A heading of the result: its card, or the Add form for one that no choice decides"""
    return {
        'say': _quoted(h['text']),
        **headlist.link(h),
        **({'add': {'kind': 'retype', 'target': h['obj']}} if h.get('obj') and not h.get('card') else {}),
    }


def _skip_links(skips):
    """Two places for each skipped level, the heading before and the one after, with one key: the one after's, so the place
    stays the same (and open) when another heading comes to stand before it. skips: [(key, [(level, place), (level, place)])]"""
    out = []
    for key, ((a, one), (b, two)) in skips:
        no = [f'H{n}' for n in range(a + 1, b)]
        out += [
            {**one, 'key': key, 'level': a},
            {
                **two,
                'key': key,
                'level': b,
                'mid': f'then, with no {", ".join(no[:-1]) + " or " if no[1:] else ""}{no[-1]} between them:',
            },
        ]
    return out


def gaps(wo: dict, digest: dict, ai: dict | None = None, heads: list[dict] | None = None) -> list[dict]:
    """What is still missing once the order is applied: [{id, what, title, rule, links, add?}]. A warning, not a block: the reviewer can
    add what is missing, or finish and say why. add is {kind, target} for the add form. ai: the AI's own order, for what
    a person rejected. heads: heads_of(), which knows the headings that a rule made too.
    `what` is a sentence, which names the first few places. links has every place: {key (the same from one check to the next), say (its row), text (its
    words in `what`, or ''), card?, page?, level?, add?}. A skipped level has two, with one key; the second has `mid`, the words between them."""
    labels, by_obj, styles, figs, pfigs, words, sheet_of = _index(digest)
    out, key = [], headlist.keys(heads or [])
    # H1s: every element of a style at H1, then the retypes moving single elements on or off H1
    h1 = {s: st.get('count') or 0 for s, st in styles.items() if _level(s, wo, styles) == 'H1'}
    n, moved = sum(h1.values()), []
    for it in wo.get('retype') or []:
        x = by_obj.get(it.get('obj')) or {}
        was = _level(x.get('style'), wo, styles) if x.get('style') else None
        if was == 'H1' and it.get('type') != 'H1':
            n -= 1
        if was != 'H1' and it.get('type') == 'H1':
            t = str(x.get('text') or it.get('obj'))
            n += 1
            moved.append(
                _place(
                    it.get('obj'),
                    _quoted(t),
                    f'"{t[:60]}" (PDF p. {x.get("page")})',
                    page=x.get('page'),
                    card=it.get('_card') or f'retype:{it.get("obj")}',
                )
            )
    where = [
        _place(
            f'style:{s}',
            f'Every "{s}" element ({c})',
            f'every "{s}" element ({c})',
            card=f'rolemap:{s}' if s in (wo.get('rolemap') or {}) else None,
        )
        for s, c in h1.items()
        if c
    ] + moved
    ones = headlist.second(heads or [])
    one = {'id': 'h1', 'title': 'H1 Headings', 'rule': H1_RULE}
    if heads is not None:
        n = len(ones)
    if n > 1 and ones:
        out.append(
            {
                **one,
                'what': f'{n} H1s: '
                + '; '.join(headlist.say(h) for h in ones[:6])
                + (f'; and {n - 6} more' if n > 6 else '')
                + f'. {H1_RULE}',
                'links': [{'key': key[id(h)], **_head_place(h)} for h in ones],
            }
        )
    elif n < 1:
        out.append(
            {
                **one,
                'what': 'No H1: once this review is applied, no element is a level-1 heading (the book title). '
                'Add one under Heading or tag change.',
                'add': {'kind': 'retype'},
                'links': [_place('none', 'No heading is an H1 yet', add={'kind': 'retype'})],
            }
        )
    elif n > 1:
        out.append(
            {**one, 'what': f'About {n} H1s: ' + '; '.join(x['text'] for x in where) + f'. {H1_RULE}', 'links': where}
        )
    # figures that end up with no alt or ActualText and are not marked as decoration (#125 M3)
    alt = {it.get('obj') for it in wo.get('alt') or [] if str(it.get('alt') or '').strip()}
    at_objs = {it.get('obj') for it in wo.get('actual_text') or [] if str(it.get('text') or '').strip()}
    # #227: no picture left to describe
    deco = {it.get('obj') for it in (wo.get('artifacts') or {}).get('elements') or []} | {
        it.get('obj') for it in wo.get('text_pages') or []
    }
    bare_all = [
        o
        for o, f in figs.items()
        if not str(f.get('alt') or '').strip()
        and not str(f.get('actual_text') or '').strip()
        and o not in alt
        and o not in at_objs
        and o not in deco
    ]
    bare_glyphs = [o for o in bare_all if figs[o].get('glyph_in_text')]
    bare = [o for o in bare_all if not figs[o].get('glyph_in_text')]
    if bare_glyphs:
        pages = sorted({figs[o].get('page') for o in bare_glyphs if isinstance(figs[o].get('page'), int)})
        on = (
            (
                ', on PDF '
                + ', '.join(map(str, pages[:12]))
                + (f' and {len(pages) - 12} more pages' if len(pages) > 12 else '')
            )
            if pages
            else ''
        )
        out.append(
            {
                'id': 'glyphs_without_text',
                'what': f'{len(bare_glyphs)} tiny glyph image{"s" if len(bare_glyphs) != 1 else ""} inside running text '
                'with no spoken text (ActualText)' + on,
                'add': {'kind': 'actual_text', 'target': bare_glyphs[0]},
                'objs': bare_glyphs,
                'title': 'Symbols Without Spoken Text',
                'rule': 'A small picture of a character inside the text requires the words that a screen reader says for it.',
                'links': [
                    _place(o, 'No spoken text', page=figs[o].get('page'), add={'kind': 'actual_text', 'target': o})
                    for o in bare_glyphs
                ],
            }
        )
    if bare:
        # pages, not object numbers (round 24): a person finds a figure by its page; the objects stay in 'objs' for the add form
        pages = sorted({figs[o].get('page') for o in bare if isinstance(figs[o].get('page'), int)})
        on = (
            (
                ', on PDF '
                + ', '.join(map(str, pages[:12]))
                + (f' and {len(pages) - 12} more pages' if len(pages) > 12 else '')
            )
            if pages
            else ''
        )
        out.append(
            {
                'id': 'figures_without_alt',
                'what': f'{len(bare)} figure{"s" if len(bare) != 1 else ""} with no alt text '
                'and not marked as decoration' + on,
                'add': {'kind': 'alt', 'target': bare[0]},
                'objs': bare,
                'title': 'Figures Without Alt Text',
                'rule': 'A figure requires alt text, unless it is only decoration.',
                'links': [
                    _place(o, 'No alt text', page=figs[o].get('page'), add={'kind': 'alt', 'target': o}) for o in bare
                ],
            }
        )
    done = {it.get('page') for it in wo.get('page_figures') or [] if str(it.get('alt') or '').strip()}
    left = [p for p in pfigs if p not in done]
    if left:
        out.append(
            {
                'id': 'page_figures_without_alt',
                'what': f'{len(left)} whole-page figure{"s" if len(left) != 1 else ""} '
                'with no alt text, on PDF '
                + ', '.join(map(str, left[:12]))
                + (f' and {len(left) - 12} more pages' if len(left) > 12 else ''),
                'add': {'kind': 'page_figures', 'target': left[0]},
                'title': 'Whole-Page Figures Without Alt Text',
                'rule': 'A page that is one picture requires alt text.',
                'links': [_place(p, 'No alt text', page=p, add={'kind': 'page_figures', 'target': p}) for p in left],
            }
        )
    out += _gaps_59(wo, digest, by_obj, styles, figs, ai, heads)
    return out


# #59: warnings, not refusals (the review can finish with a reason; the report lists them)
ALT_LONG = 300  # a longer alt text is right as often as not (a map, a diagram): its card says how long it is, and nothing waits for it (review/page.html ALT_LONG)
PLACEHOLDER_ALT = re.compile(
    r'(?i)^(an? |the )?(image|figure|fig\.?|picture|pic|photo(graph)?|graphic|illustration|img|placeholder|alt( text)?)( ?\d+)?\.?$'
)
FILE_NAME_ALT = re.compile(r'(?i)^\S+\.(png|jpe?g|gif|tiff?|bmp|svg|webp|eps|psd)$|^(img|dsc|dscn|scan)[_-]?\d+$')


def _norm_words(t):
    return ' '.join(re.sub(r'[^\w]+', ' ', str(t or '').lower()).split())


def alt_problem(alt: str | None, near: str = '') -> str | None:
    """Why alt text says nothing a reader can use, or None: a placeholder word, a file name, the nearby caption repeated
    word for word. Its length is no such reason: a long one can still be used."""
    a = str(alt or '').strip()
    if not a:
        return None
    if PLACEHOLDER_ALT.match(a):
        return 'a placeholder ("' + a[:40] + '")'
    if FILE_NAME_ALT.match(a):
        return 'a file name ("' + a[:40] + '")'
    if len(_norm_words(near)) >= 8 and _norm_words(a) == _norm_words(near):
        return 'only the caption beside it, repeated'
    return None


def _gaps_59(wo, digest, by_obj, styles, figs, ai=None, heads=None):
    out = []
    doc = digest.get('document') or {}
    own = str(doc.get('title') or doc.get('xmp_title') or '').strip()
    t = (wo.get('document') or {}).get('title') if isinstance(wo.get('document'), dict) else None
    title, on_card = (
        {
            'title': 'Document Title',
            'rule': 'A screen reader says the title when the PDF is opened. It should be the one on the title page.',
        },
        {'card': 'document.title'},
    )
    add = {'add': {'kind': 'document', 'target': 'title'}}
    if not (str(t or '').strip() or own):
        out.append(
            {
                'id': 'no_title',
                'what': 'No document title: once this review is applied, the PDF has no title for a screen reader to '
                'announce (WCAG 2.4.2). Add one under Document.',
                **({} if t is not None else add),
                **title,
                'links': [_place('title', 'No title', **(add if t is None else on_card))],
            }
        )
    elif auditrows.title_kept(wo, ai, own):  # #227: it may be right, but no one has said so
        # rejected: the title is set on the AI's own card, not added
        ais = 'title' in ((ai or {}).get('document') or {})
        out.append(
            {
                'id': 'title_kept',
                'what': ("The AI's title was rejected" if ais else 'The AI set no title')
                + f', so the PDF keeps its own: “{own}”. '
                'Compare it with the title page. To confirm or change it, set the title under Document.',
                **({} if ais else add),
                **title,
                'links': [
                    _place(
                        'title',
                        f'The PDF keeps its own title: “{own}”',
                        'set the title under Document' if ais else '',
                        **(on_card if ais else add),
                    )
                ],
            }
        )
    bad = []  # alt text that says nothing a reader can use
    for it in wo.get('alt') or []:
        if not isinstance(it, dict):
            continue
        f = figs.get(it.get('obj')) or {}
        why = alt_problem(
            it.get('alt'), ((f.get('next') or {}).get('text') if isinstance(f.get('next'), dict) else '') or ''
        )
        if why:
            bad.append((f.get('page'), why, f'alt:{it.get("obj")}'))
    for it in wo.get('page_figures') or []:
        if isinstance(it, dict):
            why = alt_problem(it.get('alt'))
            if why:
                bad.append((it.get('page'), why, f'page_figures:{it.get("page")}'))
    if bad:  # each part links to its card on the page (Patrick, 6l)
        txt = [f'PDF {p}: {w}' if p else w for p, w, _c in bad]
        out.append(
            {
                'id': 'weak_alt',
                'what': f"{len(bad)} alt text{'s' if len(bad) != 1 else ''} a reader can't use: "
                + '; '.join(txt[:6])
                + (f'; and {len(bad) - 6} more' if len(bad) > 6 else '')
                + '. Say what the figure shows.',
                'title': "Alt Texts a Reader Can't Use",
                'rule': 'An alt text should say what the figure shows, not "image", a file name or the caption again. '
                'Fixing it with "Change" or choosing "Reject" closes the gap; "Approve" leaves it open. A rejected figure still requires a new alt text, unless it is only decoration.',
                # still: said beside an approved one, which stays open
                'links': [
                    _place(c, w[0].upper() + w[1:], t, page=p, card=c, still='still needs change')
                    for t, (p, w, c) in zip(txt, bad)
                ],
            }
        )
    # heading levels that skip (an H2 followed by an H4), in page order, once the order's retypes and style mappings apply
    retype = {it.get('obj'): it.get('type') for it in wo.get('retype') or [] if isinstance(it, dict)}
    hs, seen = [], set()
    for k in ('headings', 'heading_candidates', 'not_shown_lines', 'elements'):
        for i, x in enumerate(digest.get(k) or []):
            o = x.get('obj')
            if o in seen or (k == 'elements' and o not in retype):
                continue
            lv = retype.get(o) or (
                _level(x.get('style'), wo, styles)
                if k not in ('heading_candidates', 'not_shown_lines')
                else (wo.get('rolemap') or {}).get(x.get('style'))
            )
            if (
                k == 'headings'
                and o not in retype
                and x.get('level')
                and not (wo.get('rolemap') or {}).get(x.get('style'))
            ):
                lv = x['level']
            if isinstance(lv, str) and re.fullmatch(r'H[1-6]', lv) and isinstance(x.get('page'), int):
                seen.add(o)
                hs.append((x['page'], k != 'headings', i, int(lv[1]), x))
    hs.sort(key=lambda h: h[:3])
    skips = [(a, b) for a, b in zip(hs, hs[1:]) if b[3] > a[3] + 1]
    skip = {
        'id': 'heading_skips',
        'title': 'Heading Levels Skipped',
        'rule': 'A screen reader user moves by level, so a skipped level reads as a missing section.',
    }
    if heads is not None:  # #227: from the result's own list. A place that a choice touched comes first
        skips = headlist.skipped(heads)
        near = skips[: headlist.NAMED]
        key = headlist.keys(heads)
        if skips:
            out.append(
                {
                    **skip,
                    'what': f'{len(skips)} heading level{"s" if len(skips) != 1 else ""} skipped: '
                    + '; '.join(f'{headlist.say(a)} then {headlist.say(b)}' for a, b, _t in near)
                    + (f'; and {len(skips) - len(near)} more' if len(skips) > len(near) else '')
                    + '. '
                    + skip['rule'],
                    'links': _skip_links(
                        [(key[id(b)], [(h['level'], _head_place(h)) for h in (a, b)]) for a, b, _t in skips]
                    ),
                }
            )
    elif skips:
        say = lambda h: f'H{h[3]} "{str(h[4].get("text") or "")[:50]}" (PDF {h[0]})'
        place = lambda h: (
            h[3],
            {
                'say': _quoted(h[4].get('text')),
                'text': say(h),
                'page': h[0],
                **({'card': f'retype:{h[4].get("obj")}'} if h[4].get('obj') in retype else {}),
            },
        )
        out.append(
            {
                **skip,
                'what': f'{len(skips)} heading level{"s" if len(skips) != 1 else ""} skipped: '
                + '; '.join(f'{say(a)} then {say(b)}' for a, b in skips[:4])
                + (f'; and {len(skips) - 4} more' if len(skips) > 4 else '')
                + '. '
                + skip['rule'],
                'links': _skip_links([(b[4].get('obj'), [place(a), place(b)]) for a, b in skips]),
            }
        )
    # header columns the executor will refuse (lib/tablegrid.py: a data row with that many cells or fewer)
    tabs = {x['obj']: x for x in tablegroups.all_tables(digest)}
    refuse = []
    for it in wo.get('tables') or []:
        if not isinstance(it, dict) or not isinstance(it.get('header_cols'), int) or it['header_cols'] <= 0:
            continue
        x = tabs.get(it.get('obj')) or {}
        hc = it['header_cols']
        first = (
            int(it.get('title_rows') or 0) + int(it.get('header_rows') or 0)
            if all(isinstance(it.get(k, 0), int) for k in ('title_rows', 'header_rows'))
            else 0
        )
        # a row the audit clipped (audit.py clip, 100 characters) may hide cells
        rows = [r for r in (x.get('first_rows') or [])[first:] if isinstance(r, str) and not r.endswith('…')]
        if (isinstance(x.get('cols'), int) and x['cols'] <= hc) or any(len(r.split(' | ')) <= hc for r in rows):
            refuse.append(
                (
                    f'PDF {x.get("page")}' if x.get('page') else str(it.get('obj')),
                    f'tables:{it.get("obj")}',
                    x.get('page'),
                    hc,
                )
            )
    if refuse:
        out.append(
            {
                'id': 'header_cols_refused',
                'what': f'{len(refuse)} table{"s" if len(refuse) != 1 else ""} with more header columns '
                'than a row has cells, so the pipeline will refuse the reading: '
                + ', '.join(r[0] for r in refuse[:8])
                + '. Lower the header columns.',
                'title': 'Header Columns',
                'rule': "A table can't have more header columns than a row has cells. Lower the header columns.",
                'links': [
                    _place(c, f'{n} header column{"s" if n != 1 else ""}', t, page=p, card=c) for t, c, p, n in refuse
                ],
            }
        )
    return out


def _ident(x):
    if isinstance(x, dict):
        for k in ('obj', 'id', 'page', 'label', 'style', 'what'):
            if x.get(k) is not None:
                return f'{k} {x[k]}'
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def diff(ai: Any, final: Any, where: str = '') -> list[dict]:
    """What changed from the AI's order to the reviewed one: [{where, id, change: changed|removed|added, ai, person}]. The
    language step's word forms are left out: the "Languages" section's decisions are counted in language_review, and a
    form's decision would otherwise count as one removed and one added (review 12, M2)."""
    out = []
    if isinstance(ai, dict) and isinstance(final, dict):
        for k in list(ai) + [k for k in final if k not in ai]:
            if not where and (k in workorder_check.META or k in ('language_parts', 'figure_review', restorelines.KEY)):
                continue  # figure_review: what the page showed, no change of its own
            w = f'{where}.{k}' if where else k
            if not where and k in approvals.KEYS:
                out += [
                    {'where': k, 'change': 'added', 'person': approvals.short(k, x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue  # #227: without the book's words
            if not where and k == ruleheads.KEY:
                out += [{'where': k, 'change': 'added', 'person': ruleheads.short(x)} for x in final.get(k) or []]
                continue
            # #227: one row for each figure a person leaves; none when the whole step is off
            if not where and k == 'figures_stay':
                if final.get('fix_figure_order') is not False:
                    out += [
                        {'where': k, 'change': 'added', 'person': {f: x[f] for f in ('page', 'name') if x.get(f)}}
                        for x in final[k]
                    ]
                continue
            if not where and k == keeplines.KEY:
                out += [
                    {'where': k, 'change': 'added', 'person': keeplines.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue
            if not where and k == labeljoin.KEY:
                out += [
                    {'where': k, 'change': 'added', 'person': labeljoin.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue
            # those applied automatically are nobody's change: review.json lists them under autoclear.KEY
            if not where and k == morenumbers.KEY:
                out += [
                    {'where': k, 'change': 'added', 'person': morenumbers.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or []) and not morenumbers.automatic(x)
                ]
                continue
            if not where and k == latetext.KEY:
                out += [
                    {'where': k, 'change': 'added', 'person': latetext.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue
            if not where and k == headgroups.KEY:
                out += [
                    {'where': k, 'change': 'added', 'person': headgroups.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue
            if k not in final:
                out.append({'where': w, 'change': 'removed', 'ai': ai[k]})
            elif k not in ai:
                out.append({'where': w, 'change': 'added', 'person': final[k]})
            elif ai[k] != final[k]:
                if isinstance(ai[k], (dict, list)) and type(ai[k]) is type(final[k]):
                    out += diff(ai[k], final[k], w)
                else:
                    out.append({'where': w, 'change': 'changed', 'ai': ai[k], 'person': final[k]})
        return out
    if isinstance(ai, list) and isinstance(final, list):
        said = []
        # #227: a kept text is the AI's own words, so nobody is said to have written them; an approval changes nothing
        if where == 'alt':
            was = {_ident(x): x for x in ai}
            said = [
                {
                    'where': where,
                    'id': _ident(x),
                    'change': 'kept',
                    'ai': {'alt': x.get('alt')},
                    'person': "the AI's text, "
                    + keptscans.signed('kept', x['quote_decision'].get('by'), x['quote_decision'].get('session')),
                }
                for x in final
                if isinstance(x, dict)
                and (x.get('quote_decision') or {}).get('how') == 'kept'
                and (was.get(_ident(x)) or {}).get('alt') == x.get('alt')
            ]
            final = [{k: v for k, v in x.items() if k != 'quote_decision'} if isinstance(x, dict) else x for x in final]
        if said:
            return diff(ai, final, where) + said
        if where == 'retype':  # an approval takes only the pipeline's mark off, which is no change of the decision
            ai, final = (
                [captionlevels.without_mark(x) if isinstance(x, dict) else x for x in rows] for rows in (ai, final)
            )
        ia, ib = [_ident(x) for x in ai], [_ident(x) for x in final]
        if len(set(ia)) != len(ia) or len(set(ib)) != len(ib):  # no usable identity: compare whole items
            ia = [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in ai]
            ib = [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in final]
        A, B = dict(zip(ia, ai)), dict(zip(ib, final))
        for i in ia:
            if i not in B:
                out.append({'where': where, 'id': i, 'change': 'removed', 'ai': A[i]})
            elif A[i] != B[i]:
                fields = (
                    [k for k in set(A[i]) | set(B[i]) if A[i].get(k) != B[i].get(k)]
                    if isinstance(A[i], dict) and isinstance(B[i], dict)
                    else None
                )
                out.append(
                    {
                        'where': where,
                        'id': i,
                        'change': 'changed',
                        'ai': {k: A[i].get(k) for k in fields} if fields else A[i],
                        'person': {k: B[i].get(k) for k in fields} if fields else B[i],
                    }
                )
        out += [{'where': where, 'id': i, 'change': 'added', 'person': B[i]} for i in ib if i not in A]
        return out
    return [] if ai == final else [{'where': where, 'change': 'changed', 'ai': ai, 'person': final}]
