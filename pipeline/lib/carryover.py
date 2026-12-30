"""lib/carryover.py: carry an earlier run's decisions onto a PDF edited by hand, by what the targets hold (#105).

    from lib import carryover
    base, child, why = carryover.pick_files(parent_run, child_run, child_digest)  # the two files the decisions are matched between
    part, carry = carryover.carry(parent_wo, base, child)                         # the work order's carried part + what was left out
    part, carry = carryover.title_part(hand_edit, parent_record, digest, run)     # an edited RESULT: the approved title, still in the file,
                                                                                  # and the chapter labels that a person kept separate

`handedit.py import … --base original` starts from the ORIGINAL, whose object numbers an editor renumbers, so the earlier work
order's `"12 0"` names mean nothing in the edited file. Each object-keyed decision is moved to the element of the edited file
that holds the same thing:
  figures (`alt`, a figure in `artifacts.elements`, `move_to_document_start`)  the same set of image sha256 (lib/handedit.py)
  text elements (`retype`, `actual_text`, …)   the same role and text without white space, once in each file
  tables, lists (`tables`, `flatten`, `keep_lists`)   the same cell/item text, else the same place on the same page
A match must be unique in both files; a repeated text or image is decided by its page when lib/pagemap.py finds that page again
(`'same'`) and the same number of such elements are on it. Anything else is not carried, with a reason in words: a person
decides it on the review page. Page-based keys (contents pages, running-head rules, …) are moved to the pages the edit gave them
(#195): carried when the page map is sure, carried as a card to check (`how` `page_place`, and `sections`/`links` in `unsure_keys`,
so decide.py does not apply them quietly) when a page is paired only by its place, listed when the edit removed the page;
style-based keys (`rolemap`, `merges`, …) and the document's title and language as they are. Never carried: the OCR
word readings, page readings and language parts (tied to the earlier OCR), deferrals and the reviewer's notes. A table on a scan or a
text page a person approved (#227) is listed, never carried: the approval holds for the PDF it was given on and no other.
`carry` returns the part of a work order that goes through lib/workorder_check.check() like any other, and a dict
{'items': {item id: {'how', 'page_before', 'page'}}, 'keys': [...], 'unsure_keys': [...], 'pages': pagemap.summary,
'not_carried': [{'key', 'obj', 'page', 'label', 'why'}]}.
Nothing is sent anywhere, and only language_takeover() writes files.

The language approval of an edited RESULT (blind QA #13): `python3 -m lib.carryover RUN OUT`, called by run_api.sh between verify and report once
the edited copy's review is finished. Such a run makes no language request, so its languages would always read "Not Done". When the
earlier version's language tags were all reviewed and every one of them is in the new PDF, on the same text and with the same language, and none
was added, that review counts for the new PDF too, under its reviewer's name and date. Any difference, changed text or an added page:
nothing is taken over.
"""

import os, json, re, copy, collections, contextlib, functools, unicodedata
from collections.abc import Callable
from typing import Any
from lib import plumb_fix  # noqa: F401  patches pdfplumber before it reads a page
from lib import (
    figuresleft,
    handedit,
    headgroups,
    labeljoin,
    labelplaces,
    tagdiff,
    pagemap,
    keeplines,
    latetext,
    morenumbers,
    tagnuls,
)

OBJ_KEYS = ('retype', 'actual_text', 'alt', 'tables', 'flatten', 'keep_lists')  # lists of {'obj': …}
STYLE_KEYS = (
    'rolemap',
    'merges',
    'lists',
    'notes',
    'captions',
    'document',
    'language',
    'fix_figure_order',
    'remove_empty_containers',
)
WORDS = {
    'join': 'a label or subtitle joined to its title',
    'sections': 'contents, notes and index pages',
    'links': 'contents-text fixes',
    'page_figures': 'whole-page figures',
    'move_section': 'section moves',
    'adopt_orphans': 'orphan text',
    'toc': 'contents entries',
    'artifacts': 'running-head rules',
    'keep_lines': 'hidden lines a person decided on',
    'page_numbers': 'additional page numbers a person decided on',
    labeljoin.KEY: 'chapter labels a person kept separate from their titles',
}


def _key(t):
    return re.sub(r'\s+', '', unicodedata.normalize('NFC', t or ''))


def _load(p):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _sha(p):
    import hashlib

    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def pick_files(parent_run, child_run, child_digest):
    """(base path, child path, why): the file the earlier run's decisions were made on (the review basis's input, taken only when
    its sha256 is the one recorded) and the file the child run's digest was made from (by sha256, among the child's working
    copies). why is a sentence when either is missing, else None."""
    b = (_load(os.path.join(parent_run or '', 'reviews', 'basis.json')) or {}).get('input') or {}
    if not b.get('path') or not os.path.isfile(b['path']) or not b.get('sha256') or _sha(b['path']) != b['sha256']:
        return None, None, 'the file the earlier run was decided on is no longer there as it was'
    want = (child_digest.get('source') or {}).get('sha256')
    H, I = os.path.join(child_run, '_handedit'), os.path.join(child_run, '_intake')
    cands = [os.path.join(H, 'input.pdf'), os.path.join(I, 'intake.pdf')]
    cands += (
        [os.path.join(H, f) for f in sorted(os.listdir(H)) if f.lower().endswith('.pdf')] if os.path.isdir(H) else []
    )
    child = next((c for c in cands if os.path.isfile(c) and want and _sha(c) == want), None)
    if not child:
        return None, None, 'the edited PDF the new run works on could not be found'
    return b['path'], child, None


# ------------------------------------------------------------------ what a file holds
def _under(els, i, key, depth=0):
    """All of an element's text (its own and every tag below it), as one string without white space."""
    e = els[i]
    t = _key(e.get(key) or '')
    return t + ''.join(_under(els, k, key, depth + 1) for k in e['kids'] if depth < 40)


def _dims(els, i):
    rows = [k for k in _descend(els, i) if els[k]['role'] == 'TR']
    return len(rows), max([sum(1 for c in els[r]['kids'] if els[c]['role'] in ('TH', 'TD')) for r in rows] or [0])


def _descend(els, i, depth=0):
    out = []
    for k in els[i]['kids']:
        out.append(k)
        if depth < 40:
            out += _descend(els, k, depth + 1)
    return out


def read(path):
    """{'els': tagdiff.walk, 'figs': handedit.figures, 'pages': count, 'fps': pagemap.fingerprints, 'labels': labelplaces.find} of a PDF, or None when
    it has no tag tree."""
    imgs, chars = handedit.read(path)
    els = tagdiff.walk(path, chars)
    if els is None:
        return None
    return {
        'els': els,
        'figs': handedit.figures(path, imgs),
        'pages': len(imgs),
        'fps': pagemap.fingerprints(imgs, chars),
        'labels': labelplaces.find(els, chars),
    }


class Side:
    """One file's targets, indexed once: figures by object, elements by object, tables and lists with their text and place."""

    def __init__(self, d):
        self.d, self.els = d, d['els']
        self.by_obj = {e['obj']: i for i, e in enumerate(self.els) if e['obj']}
        self.figs = {f['obj']: f for f in d['figs']}
        self.kind = {}  # element index -> ('text'|'table'|'list', key)
        for i, e in enumerate(self.els):
            if e['role'] == 'Table':
                self.kind[i] = ('table', _under(self.els, i, 'text') or _under(self.els, i, 'own'))
            elif e['role'] == 'L':
                self.kind[i] = ('list', _under(self.els, i, 'own'))
            else:
                self.kind[i] = (
                    'text',
                    _key(e['text'] if e['role'] in ('TH', 'TD') or e['role'].startswith('H') else e['own']),
                )

    def page(self, obj):
        if obj in self.figs:
            return self.figs[obj]['page']
        i = self.by_obj.get(obj)
        return self.els[i]['page'] if i is not None else None

    def label(self, obj):
        i = self.by_obj.get(obj)
        t = (self.els[i]['own'] or self.els[i]['text']) if i is not None else ''
        if not t and obj in self.figs and self.figs[obj].get('alt'):
            t = self.figs[obj]['alt']
        t = re.sub(r'\s+', ' ', t or '').strip()
        return t[:60] + ('…' if len(t) > 60 else '')


def _where(side, i):
    return (side.els[i]['page'], side.els[i]['role'])


def _match_element(obj, base, child, pm, want):
    """(child obj, how) or (None, why) for an element-like target; want: 'text', 'table' or 'list'."""
    i = base.by_obj.get(obj)
    if i is None:
        return None, 'the earlier file has no such tag any more'
    kind, key = base.kind[i]
    role = base.els[i]['role']
    if want == 'any':
        want = kind
    if kind != want:
        return None, 'it is not the kind of tag the decision was about'
    pool = lambda s: [
        j for j, (k, x) in s.kind.items() if k == kind and x == key and s.els[j]['role'] == role and s.els[j]['obj']
    ]
    pb, pc = (pool(base), pool(child)) if key else ([], [])
    if len(pb) == 1 and len(pc) == 1:
        return child.els[pc[0]]['obj'], 'text'
    pg = base.els[i]['page']
    cp, how, _ = pagemap.shift(pm, pg) if pg else (None, None, None)  # the page the edit gave it (#195)
    if cp:
        if how == 'same':  # a repeat is settled only on a page found again as it was
            hb = [j for j in pb if base.els[j]['page'] == pg]
            hc = [j for j in pc if child.els[j]['page'] == cp]
            if len(hb) == 1 and len(hc) == 1 and hb[0] == i:
                return child.els[hc[0]]['obj'], 'text'
        if kind != 'text':  # a table or list whose text changed: the same place on the same page
            at = lambda s, q: [
                j
                for j, (k, x) in s.kind.items()
                if k == kind and s.els[j]['role'] == role and s.els[j]['page'] == q and s.els[j]['obj']
            ]
            ab, ac = at(base, pg), at(child, cp)
            if len(ab) == len(ac) and i in ab and _dims(base.els, i) == _dims(child.els, ac[ab.index(i)]):
                return child.els[ac[ab.index(i)]]['obj'], 'position'
    if not key:
        return None, 'it holds no text to match by'
    if len(pb) > 1 or len(pc) > 1:
        return None, 'the same text appears more than once'
    return None, 'nothing in the edited PDF reads the same'


def _match_figure(obj, base, child, pm):
    f = base.figs[obj]
    shas = tuple(s for s in f['shas'] if s)
    if not shas:
        return None
    pool = lambda s: [o for o, g in s.figs.items() if tuple(x for x in g['shas'] if x) == shas]
    pb, pc = pool(base), pool(child)
    if len(pb) == 1 and len(pc) == 1:
        return pc[0], 'image'
    if not pc:
        return None, 'its image is not in the edited PDF'
    cp, how, _ = pagemap.shift(pm, f['page']) if f['page'] else (None, None, None)
    if cp and how == 'same':
        hb = [o for o in pb if base.figs[o]['page'] == f['page']]
        hc = [o for o in pc if child.figs[o]['page'] == cp]
        if len(hb) == len(hc) and obj in hb:
            return hc[hb.index(obj)], 'image'
    return None, 'the same picture appears more than once'


def target(obj, key, base, child, pm):
    """(child obj, how) or (None, why) for one parent target."""
    if obj in base.figs and key in ('alt', 'artifacts.elements', 'move_to_document_start'):
        r = _match_figure(obj, base, child, pm)
        if r is not None:
            return r
        if not base.figs[obj]['shas']:
            return None, 'it holds no image to match by'
    want = {'tables': 'table', 'keep_lists': 'list'}.get(key, 'any')
    if key == 'flatten':
        want = 'any'
    return _match_element(obj, base, child, pm, want)


# ------------------------------------------------------------------ the work order
def _hidden_line_choices(parent_wo: dict, pm: dict, skip: Callable[..., None]) -> list[dict]:
    """#227 (287): what a person chose for a line that a hiding rule named goes with its page."""
    out = []
    for it in parent_wo.get(keeplines.KEY) or []:
        bad = keeplines.faulty(it)
        page, _how, why = (None, None, bad) if bad else pagemap.shift(pm, it['page'])
        if page is None:
            choice = (
                'let screen readers read' if isinstance(it, dict) and it.get('choice', 'keep') == 'keep' else 'hide'
            )
            skip(
                keeplines.KEY,
                None,
                why,
                page=it.get('page') if isinstance(it, dict) else None,
                label=f'a line that a person chose to {choice}: "{it.get("text")}"' if isinstance(it, dict) else None,
            )
            continue
        placed = it.get('edge') and isinstance(it.get('at'), (int, float))
        out.append({**it, 'page': page, **({'id': keeplines.name_of({**it, 'page': page})} if placed else {})})
    return out


def _labels_kept_apart(
    parent_wo: dict,
    shift: Callable[[int], tuple],
    skip: Callable[..., None],
    child: dict | None,
    base: dict | None = None,
) -> list[dict]:
    """The chapter labels that a person keeps apart from their titles go with their pages, as long as each still stands above its title: without the choice
    they would be joined again. The others are listed, with the title that the choice was made for. child, base: read() of the files."""
    out, lost = labeljoin.carry(
        parent_wo.get(labeljoin.KEY), shift, (child or {}).get('labels'), base.get('labels') if base else None
    )
    for why, it in lost:
        known = isinstance(it, dict)
        title = f' from "{it["into"]}"' if known and it.get('into') else ''
        skip(
            labeljoin.KEY,
            None,
            why,
            page=it.get('page') if known else None,
            label=f'a chapter label that a person chose to keep separate: "{it.get("text")}"{title}' if known else None,
            by=it.get('by') if known else None,
        )
    return out


def carry(parent_wo, base, child, pm=None):
    """The part of `parent_wo` that carries onto the edited file (base, child: `read` results of the two files; pm: their page map
    from lib/pagemap.py, made here when not given)."""
    B, C = Side(base), Side(child)
    pm = pm or pagemap.align(base['fps'], child['fps'])
    wo, items, not_carried, keys, unsure = {}, {}, [], [], set()

    def skip(
        key, obj, why, page=None, label=None, by=None
    ):  # by: who chose it, for review.md only: the review page names no person
        not_carried.append(
            {
                'key': key,
                'obj': obj,
                'page': page if page is not None else (B.page(obj) if obj else None),
                'label': label or (B.label(obj) if obj else WORDS.get(key, key)),
                'why': why,
                **({'by': by} if by else {}),
            }
        )

    def move(key, obj):
        if not isinstance(obj, str):
            skip(key, None, 'it names no tag')
            return None
        r = target(obj, key, B, C, pm)
        if r[0] is None:
            skip(key, obj, r[1])
            return None
        return r

    for key in OBJ_KEYS:
        used, out = set(), []
        for it in parent_wo.get(key) or []:
            r = move(key, it.get('obj') if isinstance(it, dict) else None)
            if not r:
                continue
            if r[0] in used:
                skip(key, it['obj'], 'two earlier decisions match the same tag')
                continue
            used.add(r[0])
            out.append(
                {**{k: v for k, v in it.items() if k != 'quote_decision'}, 'obj': r[0]}
            )  # #227: decided for the other PDF's page
            items[f'{key}:{r[0]}'] = {'how': r[1], 'page_before': B.page(it['obj']), 'page': C.page(r[0])}
        if out:
            wo[key] = out
    pairs = []
    for it in parent_wo.get('join') or []:  # two tags each: a pair goes on only whole
        ends = [move('join', it.get(end)) for end in ('obj', 'into')] if isinstance(it, dict) else [None, None]
        if all(ends):
            pairs.append({**it, 'obj': ends[0][0], 'into': ends[1][0]})
            items[f'join:{ends[0][0]}'] = {
                'how': ends[0][1],
                'page_before': B.page(it['obj']),
                'page': C.page(ends[0][0]),
            }
    if pairs:
        wo['join'] = pairs
    a = copy.deepcopy(parent_wo.get('artifacts') or {})
    els, used = [], set()
    for it in a.get('elements') or []:
        r = move('artifacts.elements', it.get('obj'))
        if not r:
            continue
        if r[0] in used:
            skip('artifacts.elements', it['obj'], 'two earlier decisions match the same tag')
            continue
        used.add(r[0])
        els.append({**it, 'obj': r[0]})
        items[f'artifacts.elements:{r[0]}'] = {'how': r[1], 'page_before': B.page(it['obj']), 'page': C.page(r[0])}
    moves = []
    for o in parent_wo.get('move_to_document_start') or []:
        r = move('move_to_document_start', o)
        if r:
            moves.append(r[0])
            items[f'move_to_document_start:{len(moves) - 1}'] = {
                'how': r[1],
                'page_before': B.page(o),
                'page': C.page(r[0]),
            }
    if moves:
        wo['move_to_document_start'] = moves

    # ---- page-based decisions: moved to the pages the edit gave them (#195)
    def note(item_id, before, after, how):
        """A card to check: the pages moved or were paired only by their place. Pages kept where they were stay as they are."""
        if how == 'place' or before != after:
            items[item_id] = {'how': 'page' if how == 'same' else 'page_place', 'page_before': before, 'page': after}

    def pages_of(it):
        return it.get('pages') if isinstance(it, dict) else None

    def rules(sub):
        """Running-head and untagged-text rules: each rule's `pages` moved; a rule the edit took the pages of is listed."""
        out = []
        for it in a.get(sub) or []:
            pr = pages_of(it)
            if pr is None:
                out.append(it)
                continue
            r, how, why = (pagemap.shift_rule if sub == 'text_rules' else pagemap.shift_range)(pm, pr)
            if r is None:
                skip(
                    'artifacts',
                    None,
                    why,
                    page=pr[0] if pr and isinstance(pr[0], int) else None,
                    label=it.get('label') or WORDS['artifacts'],
                )
                continue
            out.append({**it, 'pages': r})
            note(f'artifacts.{sub}:{len(out) - 1}', pr[0], r[0], how)
        return out

    text_rules, untagged = rules('text_rules'), rules('untagged')
    if els or text_rules or untagged:
        wo['artifacts'] = {
            **({'elements': els} if els else {}),
            **({'text_rules': text_rules} if text_rules else {}),
            **({'untagged': untagged} if untagged else {}),
        }
        keys.append('artifacts')
    sec, sstate = parent_wo.get('sections'), None  # sstate: how sure the contents pages are (links follow it)
    if isinstance(sec, dict) and sec:
        out, hows = (
            {k: copy.deepcopy(v) for k, v in sec.items() if k not in ('toc_pages', 'notes_pages', 'index_from')},
            [],
        )

        def part(label, why, pg0):
            skip('sections', None, why, page=pg0, label=label)
            unsure.add('sections')

        if sec.get('toc_pages'):
            new_pages = []
            for p0 in sec['toc_pages'] if isinstance(sec['toc_pages'], list) else []:
                n, how, why = pagemap.shift(pm, p0)
                if n is None:
                    part('contents pages', why, p0 if isinstance(p0, int) else None)
                else:
                    new_pages.append(n)
                    hows.append(how)
            if new_pages:
                out['toc_pages'] = sorted(set(new_pages))
        if sec.get('notes_pages'):
            r, how, why = pagemap.shift_range(pm, sec['notes_pages'])
            if r is None:
                part('notes pages', why, None)
            else:
                out['notes_pages'] = r
                hows.append(how)
        if sec.get('index_from'):
            n, how, why = pagemap.shift(pm, sec['index_from'])
            if n is None:
                part('the index', why, sec['index_from'] if isinstance(sec['index_from'], int) else None)
            else:
                if any(p > n for p in pm['added']):
                    how = 'place'  # a page added after its first page may be inside the index
                out['index_from'] = n
                hows.append(how)
        if out:
            wo['sections'] = out
            keys.append('sections')
            sstate = 'place' if 'place' in hows or 'sections' in unsure else 'same'
            if sstate == 'place':
                unsure.add('sections')
        else:
            unsure.discard('sections')
    for k in ('toc', 'adopt_orphans', 'move_section', 'page_figures', 'links'):
        v = parent_wo.get(k)
        if not v:
            continue
        if k == 'toc':
            r, how, why = (
                pagemap.shift_range(pm, v.get('pages'))
                if isinstance(v, dict) and v.get('pages') is not None
                else (None, 'same', None)
            )
            if why:
                skip(k, None, why)
            else:
                wo[k] = {**copy.deepcopy(v), **({'pages': r} if r else {})}
                keys.append(k)
        elif k == 'page_figures':
            out = []
            for it in v if isinstance(v, list) else []:
                n, how, why = pagemap.shift(pm, it.get('page') if isinstance(it, dict) else None)
                if n is None:
                    skip(
                        k,
                        None,
                        why,
                        page=it.get('page') if isinstance(it, dict) else None,
                        label=f'whole page {it.get("page")} as one figure' if isinstance(it, dict) else None,
                    )
                    continue
                out.append({**it, 'page': n})
                note(f'page_figures:{n}', it['page'], n, how)
            if out:
                wo[k] = out
                keys.append(k)
        elif k in ('adopt_orphans', 'move_section'):
            out = []
            for it in v if isinstance(v, list) else []:
                r, how, why = pagemap.shift_range(pm, pages_of(it))
                bp = it.get('before_page') if k == 'move_section' and isinstance(it, dict) else None
                if r is not None and bp is not None:
                    bn, bhow, why = pagemap.shift(pm, bp)
                    if bn is None:
                        r = None
                    elif bhow == 'place':
                        how = 'place'
                if r is None:
                    skip(
                        k,
                        None,
                        why,
                        page=it.get('pages', [None])[0]
                        if isinstance(it, dict) and isinstance(it.get('pages'), list) and it['pages']
                        else None,
                        label=it.get('label') or it.get('why') or WORDS[k] if isinstance(it, dict) else WORDS[k],
                    )
                    continue
                out.append({**it, 'pages': r, **({'before_page': bn} if bp is not None else {})})
            if out:
                wo[k] = out
                keys.append(k)
        else:  # links: the contents text fixes, applied where the contents pages are
            if sec and sstate is None:
                skip(k, None, 'it follows the contents pages, which were not carried')
            else:
                wo[k] = copy.deepcopy(v)
                keys.append(k)
                if sstate == 'place' or (sstate is None and (pm['added'] or pm['removed'])):
                    unsure.add(k)  # no map of the contents pages to lean on
    for k in STYLE_KEYS:
        if k in parent_wo and parent_wo[k] not in (None, {}, []):
            wo[k] = copy.deepcopy(parent_wo[k])
            keys.append(k)
    for k, what in (
        ('tables_from_scans', 'a table approved on a scanned page'),
        ('text_pages', 'a scanned page treated as text'),
    ):
        for it in parent_wo.get(k) or []:
            skip(
                k,
                None,
                'a person approved it for the earlier version of this PDF only: check whether the edited PDF still has it, and approve it again if it is offered',
                page=it.get('page') if isinstance(it, dict) else None,
                label=what,
            )
    for it in parent_wo.get('rule_headings') or []:  # the rules look at the edited PDF anew
        it = it if isinstance(it, dict) else {}
        v = str(it.get('type') or '')
        skip(
            'rule_headings',
            None,
            f'a person chose {"not a heading" if v == "P" else f"level {v[1:]} ({v})" if v else "its level"} for it in the earlier version of this PDF: check it in the edited PDF, and choose again if "Headings Set by a Rule" lists it',
            page=it.get('page'),
            label=f'heading “{it["text"]}”' if it.get('text') else 'a choice for a heading set by a rule',
            by=it.get('by'),
        )
    n = len(headgroups.retypes(parent_wo))
    if n:  # the edited PDF's own lines are grouped anew
        skip(
            'heading_groups',
            None,
            'a person chose them in the earlier version of this PDF: check these headings in the edited PDF, and choose again if "Lines That Look Like Headings" lists them',
            label=f'{n} {"line" if n == 1 else "lines"} made a heading',
        )
    for it in parent_wo.get('figures_stay') or []:  # the trial run on the edited PDF finds the moves anew
        it = it if isinstance(it, dict) else {}
        skip(
            'figures_stay',
            None,
            'a person chose it for the earlier version of this PDF only: untick the figure again under "Figures and Tables Moved" if it is listed there',
            page=it.get('page'),
            label=figuresleft.kept_label(it),
            by=it.get('by'),
        )
    for it in (
        parent_wo.get(latetext.KEY) or []
    ):  # the result has the text in its new place, and the trial run on the edited PDF looks for late text anew
        it = it if isinstance(it, dict) else {}
        skip(
            latetext.KEY,
            None,
            'a person chose its place in the earlier version of this PDF: check where the edited PDF reads it, and choose again if "Text Read Late" lists it',
            page=it.get('page'),
            label='text moved to where it is printed',
            by=it.get('by'),
        )
    for key, out in (
        (keeplines.KEY, _hidden_line_choices(parent_wo, pm, skip)),
        (labeljoin.KEY, _labels_kept_apart(parent_wo, lambda p: pagemap.shift(pm, p), skip, child, base)),
    ):
        if out:
            wo[key] = out
            keys.append(key)
    out, lost = morenumbers.carry(
        parent_wo.get(morenumbers.KEY), lambda p: pagemap.shift(pm, p)
    )  # #227 (288): the same for the page numbers they saw
    for why, ps, choice in lost:
        skip(
            morenumbers.KEY,
            None,
            why,
            page=ps[0] if ps else None,
            label=f'{len(ps)} additional page number{"" if len(ps) == 1 else "s"} that a person chose to {"hide" if choice == "hide" else "let screen readers read"}, on PDF {", ".join(map(str, ps[:12]))}{", …" if len(ps) > 12 else ""}'
            if ps
            else None,
        )
    if out:
        wo[morenumbers.KEY] = out
        keys.append(morenumbers.KEY)
    for k in unsure:
        items[f'key:{k}'] = {
            'how': 'page_place',
            'page_before': None,
            'page': None,
        }  # their cards say why they are to check
    return wo, {
        'items': items,
        'keys': sorted(set(keys)),
        'unsure_keys': sorted(unsure),
        'pages': pagemap.summary(pm),
        'not_carried': not_carried,
    }


def _titles(path):
    """The document titles a PDF gives a reader (its Info entry and its XMP), those that are set."""
    import pikepdf

    with pikepdf.open(path) as pdf:
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as m:
            x = m.get('dc:title')
        return [str(t) for t in (pdf.docinfo.get('/Title'), x) if t is not None and str(t).strip()]


def title_part(he, parent_rec, digest, run):
    """(work order part, carry) for a PDF edited from the RESULT: the document's title, when the edited PDF still has the one a person approved in the
    earlier run. It comes back as a review card holding that title, so the page doesn't ask for it to be typed again. carry['title'] says whose
    approval it was: {'title', 'reviewer', 'date', 'session', 'source': {'run', 'output_sha256'}}. ({}, None), so the page asks as for any title, when
    one of these can't be shown: the digest is of the edited file in `run`; that file was edited from the result the earlier run still has;
    the earlier review is applied, and its last choice for the title is a person's; the title went into that result, and is the only one in
    both files. The chapter labels that a person keeps apart from their titles come along too, whether the title of the book does or not: those that still
    stand above the same title in the edited PDF, and would be joined without the choice. The others are listed."""
    try:
        got = _title_carried(he, parent_rec, digest, run)
    except Exception:
        got = None  # a file that can't be read proves nothing
    not_carried = []

    def skip(key, obj, why, page=None, label=None, by=None):
        row = {'key': key, 'obj': obj, 'page': page, 'label': label or WORDS[key], 'why': why}
        not_carried.append(row | ({'by': by} if by else {}))

    order = parent_rec.get('workorder') if isinstance(parent_rec, dict) else None
    order = order if isinstance(order, dict) else {}
    child = _edited_as_read(he, digest, run) if order.get(labeljoin.KEY) else None
    apart = _labels_kept_apart(order, functools.partial(_page_after, he), skip, child)
    part = {labeljoin.KEY: apart} if apart else {}
    if not got and not not_carried:
        return part, None
    return {**part, **({'document': {'title': got['title']}} if got else {})}, {
        'items': {'document.title': {'how': 'text', 'page_before': None, 'page': None}} if got else {},
        **({'title': got} if got else {}),
        'keys': [],
        'unsure_keys': [],
        'not_carried': not_carried,
    }


def _page_after(he: Any, page: int) -> tuple[int | None, str | None, str | None]:
    """pagemap.shift() from what hand_edit.json keeps of the page map: the pages added and removed, and the others in their order."""
    he = he if isinstance(he, dict) else {}
    counts = he.get('pages') or [0, 1]
    seen = he.get('page_map') or ({'before': counts[0], 'after': counts[1]} if counts[0] == counts[1] else None)
    if not seen:
        return None, None, 'the pages of the edited PDF could not be matched'
    if not 1 <= page <= seen['before']:
        return None, None, 'its page is not in the earlier PDF'
    before = [n for n in range(1, seen['before'] + 1) if n not in (seen.get('removed') or [])]
    after = [n for n in range(1, seen['after'] + 1) if n not in (seen.get('added') or [])]
    if page not in before:
        return None, None, 'the edit removed its page'
    if len(before) != len(after):
        return None, None, 'the pages of the edited PDF could not be matched'
    return after[before.index(page)], 'same', None


def _edited_as_read(he: Any, digest: dict[str, Any], run: str) -> dict[str, Any] | None:
    """read() of the edited copy that the run works on, None when it isn't there as it was or can't be read."""
    try:
        path = _edited_copy(he if isinstance(he, dict) else {}, digest, run)
        return read(path) if path else None
    except Exception:
        return None  # a file that can't be read proves nothing


def _edited_copy(he: dict[str, Any], digest: dict[str, Any], run: str) -> str | None:
    """The file that the digest was made of: the edited copy (as brought back, or with its old alt text removed), or what the intake made of one of these. None
    when one of the copies is not there as it was."""
    H, ed, inp = os.path.join(run, '_handedit'), he.get('edited') or {}, he.get('input') or {}
    own = [
        (os.path.join(H, os.path.basename(str(x.get('file') or ''))), x.get('sha256'))
        for x in (ed, inp)
        if x.get('sha256')
    ]
    if not own or any(not os.path.isfile(p) or _sha(p) != h for p, h in own):
        return None
    now = (digest.get('source') or {}).get('sha256')
    path = next((p for p, h in own if h == now), None)
    if path:
        return path
    it = _load(os.path.join(run, '_intake', 'intake.json')) or {}
    made = os.path.join(run, '_intake', 'intake.pdf')
    ours = (it.get('original') or {}).get('sha256') in {h for _, h in own}
    return made if ours and now and os.path.isfile(made) and _sha(made) == now else None


def _title_carried(he, rec, digest, run):
    clean = lambda t: unicodedata.normalize('NFC', str(t or '')).strip()
    if (
        not isinstance(he, dict)
        or not isinstance(rec, dict)
        or he.get('base') != 'output'
        or he.get('confirmed_different')
        or not he.get('pages_matched')
    ):
        return None
    if not _edited_copy(he, digest, run):
        return None
    # the earlier result: one file, the same in the link, in the record and on the disk
    par, doc = he.get('parent') or {}, rec.get('document') or {}
    sha = he.get('base_sha256')
    base = os.path.join(par.get('run') or '', doc.get('output') or '')
    if (
        not sha
        or not doc.get('output')
        or not (sha == par.get('output_sha256') == doc.get('output_sha256'))
        or not os.path.isfile(base)
        or _sha(base) != sha
    ):
        return None
    # the choice: the applied review's, by a person whose session is on record
    rv = rec.get('review') or {}
    ss = {x.get('id'): x for x in rv.get('sessions') or [] if isinstance(x, dict)}
    rows = [
        d
        for d in rv.get('decisions') or []
        if isinstance(d, dict) and d.get('id') in ('document.title', 'add:document:title')
    ]
    if rv.get('pending') or (ss.get(rv.get('session')) or {}).get('status') != 'applied':
        return None
    if len(rows) != 1 or rows[0].get('status') not in ('approved', 'changed', 'added') or rows[0].get('inferred'):
        return None
    who = ss.get(rows[0].get('set_in') or rv['session']) or {}
    if who.get('status') not in ('applied', 'finished') or not str(who.get('reviewer') or '').strip():
        return None
    # the title: applied, dropped by no check, and the only one in both files
    was = (rec.get('workorder') or {}).get('document')
    title = was.get('title') if isinstance(was, dict) else None
    if not isinstance(title, str) or not clean(title):
        return None
    if any(
        str(d.get('where') or '').startswith('document')
        and 'title' in json.dumps([d.get('where'), d.get('item')], default=str)
        for d in rec.get('validation_dropped') or []
        if isinstance(d, dict)
    ):
        return None
    dd = digest.get('document') or {}
    has = [t for t in (dd.get('title'), dd.get('xmp_title')) if clean(t)]
    for ts in (has, _titles(base)):
        if not ts or any(clean(t) != clean(title) for t in ts):
            return None
    first = rows[0].get(
        'approved_before'
    )  # the earlier run is an edited copy too, and only kept the approval of the one before it: that person's
    if isinstance(first, dict) and str(first.get('reviewer') or '').strip():
        return {
            'title': title,
            'reviewer': first['reviewer'],
            'date': first.get('date'),
            'session': first.get('session'),
            'source': {'run': first.get('run'), 'output_sha256': sha},
        }
    return {
        'title': title,
        'reviewer': who['reviewer'],
        'date': who.get('date'),
        'session': who['id'],
        'source': {'run': os.path.basename(os.path.normpath(par['run'])), 'output_sha256': sha},
    }


def apply_dropped(carry_info, dropped):
    """Move what lib/workorder_check.check() dropped from the carried part (its `dropped` list) into `not_carried`, in words."""
    for d in dropped:
        it = d.get('item')
        obj = it.get('obj') if isinstance(it, dict) else it if isinstance(it, str) else None
        key = d.get('where')
        carry_info['items'].pop(f'{key}:{obj}', None)
        carry_info['not_carried'].append(
            {
                'key': key,
                'obj': obj,
                'page': None,
                'label': WORDS.get(key) or 'a carried decision',
                'why': f'the checks refused it on the edited PDF ({d.get("why")})',
            }
        )
    return carry_info


# ------------------------------------------------------------------ the language approval of an edited result (blind QA #13)
@contextlib.contextmanager
def reading(path):
    """For lib/pagework.py: a page number's characters that aren't white space (or have a spoken text), as (text, form, MCID, that spoken text of its
    marked content)."""
    import pdfplumber

    with pdfplumber.open(path) as pl:

        def one(n):
            p = pl.pages[n - 1]
            out = [
                (t, c.get('mcs'), c.get('mcid'), c.get('spoken'))
                for c in p.chars
                if (t := _key(c.get('text'))) or c.get('spoken')
            ]
            p.close()
            return out

        yield one


def _tag_runs(pdf, eff):
    """What the tag tree says of each run and page: ({(page, form or None, MCID): (language, (tag number, spoken text) or None)}, {page: Counter of
    the other texts tags carry for a reader}, {tag number: (page, language, spoken text)}). A tag without a /Lang has its nearest ancestor's; the
    outermost /ActualText is the one that is read. NUL characters at the end of a text don't count: apply.py takes them off (lib/tagnuls.py), and a
    PDF that was made before it did still has them."""
    import pikepdf

    def read(text):
        return str(text).rstrip(tagnuls.NUL)

    runs, said, spoke = {}, collections.defaultdict(collections.Counter), {}
    st = pdf.Root.get('/StructTreeRoot')
    if st is None:
        return runs, said, spoke
    pidx = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}
    rm = {str(k): str(v) for k, v in (st.get('/RoleMap') or {}).items()}

    def role(s):
        seen = set()
        while s in rm and s not in seen:
            seen.add(s)
            s = rm[s]
        return s

    stack, seen, n = [(k, None, '', None) for k in reversed(handedit._kids(st))], set(), 0
    while stack:
        e, pg, lang, spoken = stack.pop()
        if not isinstance(e, pikepdf.Dictionary):
            continue
        if e.is_indirect:
            if e.objgen in seen:
                continue
            seen.add(e.objgen)
        n += 1
        pg = pidx.get(e.Pg.objgen) if '/Pg' in e else pg
        if '/Lang' in e:
            lang = eff(e.Lang)
        for k in ('/E', '/Phoneme'):
            if k in e:
                said[pg][(k, lang, read(e[k]))] += 1
        if '/ActualText' in e and spoken is None:
            spoken = (n, read(e.ActualText))
            spoke[n] = (pg, lang, spoken[1])
        # alt text in the document's language is no part of the language review; on a tag that isn't a picture it is read in place of the text
        if '/Alt' in e and (lang or role(str(e.get('/S', ''))) not in ('/Figure', '/Formula')):
            said[pg][('/Alt', lang, read(e.Alt))] += 1
        for kid in reversed(handedit._kids(e)):
            if isinstance(kid, int):
                runs.setdefault((pg, None, kid), (lang, spoken))
                continue
            if not isinstance(kid, pikepdf.Dictionary):
                continue
            t, at = str(kid.get('/Type')), pidx.get(kid.Pg.objgen) if '/Pg' in kid else pg
            if t == '/MCR':
                runs.setdefault((at, kid.Stm.objgen[0] if '/Stm' in kid else None, int(kid.MCID)), (lang, spoken))
            elif t == '/OBJR':
                if lang:
                    said[at][('object', lang, '')] += 1
            else:
                stack.append((kid, pg, lang, spoken))
    return runs, said, spoke


def _mark_runs(page, eff):
    """What one page's own marked content says, forms it draws included: ({(form or None, MCID): language}, Counter of what a mark gives
    the text inside it, a spoken text only when there is none: reading() has the others). A stream that can't be read raises: nothing is then taken over."""
    import pikepdf
    from lib import tagfix, strays

    langs, said, seen = {}, collections.Counter(), set()
    todo = [(page, None, strays._res(page))]
    while todo:
        obj, key, res = todo.pop()
        open_ = []
        for x in pikepdf.parse_content_stream(obj, 'BDC BMC EMC Tj TJ \' "'):
            op = str(x.operator)
            a = x.operands
            if op in ('BDC', 'BMC'):
                pr = tagfix.bdc_props(a, res) if op == 'BDC' else None
                own = []
                if pr is not None:
                    if '/Lang' in pr:
                        if '/MCID' in pr:
                            langs.setdefault((key, int(pr.MCID)), eff(pr.Lang))
                        else:
                            own.append(('/Lang', eff(pr.Lang)))
                    own += [(k, str(pr[k])) for k in ('/ActualText', '/E', '/Alt') if k in pr]
                open_.append((own, []))
            elif op == 'EMC':
                if open_:
                    own, text = open_.pop()
                    t = b''.join(text)
                    for k, v in own:
                        if k != '/ActualText' or not t:
                            said[(k, v, t)] += 1
                    if open_:
                        open_[-1][1].append(t)
            elif open_:
                last = a[len(a) - 1] if len(a) else None
                for v in last if isinstance(last, pikepdf.Array) else [last]:
                    if isinstance(v, pikepdf.String):
                        open_[-1][1].append(bytes(v))
        for f in ((res or {}).get('/XObject') or {}).values():
            if (
                not isinstance(f, pikepdf.Stream)
                or str(f.get('/Subtype')) != '/Form'
                or (f.is_indirect and f.objgen in seen)
            ):
                continue
            if f.is_indirect:
                seen.add(f.objgen)
            todo.append((f, f.objgen[0] if f.is_indirect else plumb_fix.DIRECT, f.get('/Resources', res)))
    return langs, said


HYPHENS = re.compile('[-\u00ad\u2010\u2011]')


def _as_printed(spoken, text):
    """A spoken text that says what is printed, but for a hyphen or a space (apply.py joins words so at line ends): its language is the printed word's."""
    return HYPHENS.sub('', _key(spoken)) == HYPHENS.sub('', text)


def language_tags(path):
    """(the document's language, {page: (its text in the order it is drawn, as pieces (language, a tag's spoken text, a mark's spoken text, text),
    Counter of the other texts tags and marks give a reader)}). A piece's language is what a reader takes for it: its own mark's, else that of the
    nearest tag above it with one, '' for the document's own. So a /Lang on a section is seen on every paragraph in it, and a spoken text on the
    words it replaces."""
    import pikepdf
    from lib import (
        langtag,
        pagework,
        carryover as me,
    )  # me: the helper processes import the reader by its module's name

    norm = (
        lambda v: langtag.norm(v) or str(v).strip() or '?'
    )  # a value that is no language tag stays as written; an empty one says "unknown"
    with pikepdf.open(path) as pdf:
        doc = norm(pdf.Root.Lang) if '/Lang' in pdf.Root else ''
        eff = lambda v: '' if norm(v) == doc else norm(v)
        runs, said, spoke = _tag_runs(pdf, eff)
        marks = {n: _mark_runs(p, eff) for n, p in enumerate(pdf.pages, 1)}
    drawn, under, pages = (
        {},
        collections.defaultdict(list),
        range(1, len(marks) + 1),
    )  # under: the text a spoken text stands for
    for n, chars in zip(pages, pagework.each(me.reading, (path,), pages)):
        drawn[n] = out = []
        for t, form, m, mark in chars:
            lang, tag = ('', None) if m is None else runs.get((n, form, m)) or runs.get((n, None, m)) or ('', None)
            if m is not None:
                lang = marks[n][0].get((form, m), lang)
            tag, mark = tag and tag[0], mark and (n, *mark)
            for k in (tag, mark):
                if k:
                    under[k].append(t)
            if not t and not tag and not mark:
                continue
            if out and out[-1][:3] == [lang, tag, mark]:
                out[-1][3].append(t)
            else:
                out.append([lang, tag, mark, [t]])
    text = {k: ''.join(ts) for k, ts in under.items()}
    plain = {k for k, t in text.items() if _as_printed(k[2] if isinstance(k, tuple) else spoke[k][2], t)}
    for k, (pg, lang, v) in spoke.items():
        if k not in plain:
            said[pg][('/ActualText', lang, v)] += 1
    out = {}
    for n in pages:
        got = []
        for lang, tag, mark, ts in drawn[
            n
        ]:  # only what is read is compared: a paragraph tagged in two pieces reads as one
            x = (
                lang,
                None if tag is None or tag in plain else spoke[tag][2],
                None if mark is None or mark in plain else mark[2],
            )
            if x[1:] == (None, None) and not any(ts):
                continue
            if got and x[1:] == (None, None) and got[-1][:3] == x:
                got[-1][3].extend(ts)
            else:
                got.append((*x, list(ts)))
        out[n] = ([(*x[:3], ''.join(x[3])) for x in got], said.get(n, collections.Counter()) + marks[n][1])
    if said.get(None):
        out[0] = ([], said[None])  # tags that name no page
    return doc, out


def _reader():
    """Names the code that reads a PDF's language tags: a reading kept by another version of it is not used."""
    import hashlib, pdfplumber, pikepdf
    from lib import langtag, pagework, strays, tagfix

    h = hashlib.sha256(f'{pdfplumber.__version__} {pikepdf.__version__} {unicodedata.unidata_version}'.encode())
    for p in (
        __file__,
        *(m.__file__ for m in (handedit, langtag, pagework, plumb_fix, strays, tagfix)),
        os.path.join(os.path.dirname(langtag.__file__), 'langtag_registry.json'),
    ):
        h.update(_sha(p).encode())
    return h.hexdigest()


def language_marks(path, kept=None):
    """language_tags() with each page as one hash of what it holds: two pages with the same one are read alike. kept: (a JSON file, the PDF's
    sha256): the marks are taken from that file when they are of that PDF and this code made them, and written there when not."""
    import hashlib

    name = kept and {'schema': 'language_marks/1', 'pdf_sha256': kept[1], 'reader': _reader()}
    d = _load(kept[0]) if kept else None
    if (
        isinstance(d, dict)
        and all(d.get(k) == v for k, v in name.items())
        and isinstance(d.get('pages'), dict)
        and d['pages']
        and isinstance(d.get('language'), str)
    ):
        return d['language'], {int(p): v for p, v in d['pages'].items()}
    doc, pages = language_tags(path)
    out = {
        p: hashlib.sha256(
            repr((said, sorted((repr(k), n) for k, n in more.items()))).encode('utf-8', 'surrogatepass')
        ).hexdigest()
        for p, (said, more) in pages.items()
    }
    if kept:
        try:
            with open(kept[0] + '.tmp', 'w', encoding='utf-8') as f:
                json.dump({**name, 'language': doc, 'pages': out}, f)
            os.replace(kept[0] + '.tmp', kept[0])
        except OSError:
            pass  # nothing is kept: the next time takes as long again
    return doc, out


def same_language_tags(base, child, page_map, kept=None):
    """True when every text of the child PDF is read in the same language and with the same spoken text as in the base, on the pages the edit left.
    page_map: pagemap.summary. kept: language_marks() of the base, which never changes: a long scan takes half as long from the second time on."""
    (bd, b), (cd, c) = language_marks(base, kept), language_marks(child)
    gone = set(page_map.get('removed') or [])
    to = {p: i for i, p in enumerate((p for p in range(1, (page_map.get('before') or 0) + 1) if p not in gone), 1)}
    to[0] = 0
    if any(p not in to and p not in gone for p in b):
        return False
    return bd == cd and {to[p]: x for p, x in b.items() if p not in gone} == c


BASE_MARKS = 'language_base.json'  # in _handedit/, beside the record of the edit: hashes only, no text of the book


def _taken(d):
    """A language record that only says it was taken over: no decision of this run's own is in it."""
    return isinstance(d, dict) and isinstance(d.get('taken_over_from'), dict)


def _takeover(run, out, home):
    """({the language review as review.json holds it}, None), or (None, why not, in words)."""
    from lib import glance

    he, rv, wo = (
        _load(p)
        for p in (
            os.path.join(home, '_handedit', 'hand_edit.json'),
            os.path.join(run, 'review.json'),
            os.path.join(run, 'workorder.json'),
        )
    )
    if not all(isinstance(x, dict) for x in (he, rv, wo)) or not rv.get('reviewer'):
        return None, 'this is not a reviewed copy of an earlier version'
    if he.get('base') != 'output' or he.get('confirmed_different') or not he.get('pages_matched'):
        return None, 'the PDF was not edited from the earlier result'
    if wo.get('language_parts') or rv.get('language'):
        return None, 'this run has language decisions of its own'
    pm = he.get('page_map') or {}
    if pm.get('added') or any(not x.get('heard_same') for x in he.get('text_pages') or []):
        return None, 'the edit added or changed text, which may hold other languages'
    P = (he.get('parent') or {}).get('run') or ''
    rec = _load(os.path.join(P, 'record.json'))
    doc = (rec or {}).get('document') or {}
    base = os.path.join(P, doc.get('output') or '')
    if (
        not doc.get('output')
        or doc.get('output_sha256') != he.get('base_sha256')
        or not os.path.isfile(base)
        or _sha(base) != he['base_sha256']
    ):
        return None, 'the earlier version is no longer the file that was edited'
    lr = rec.get('language_review') or {}
    if not glance.language_line(rec)[0] or not lr.get('forms') or lr.get('not_reviewed') != 0 or not lr.get('reviewer'):
        return None, "the earlier version's languages were not reviewed"
    if not same_language_tags(base, out, pm, (os.path.join(home, '_handedit', BASE_MARKS), he['base_sha256'])):
        return None, 'the languages or the spoken texts are not the same as in the earlier version'
    return {
        'forms': lr['forms'],
        'not_reviewed': 0,
        'reviewer': lr['reviewer'],
        'date': lr.get('date'),
        'taken_over_from': {'run': os.path.basename(os.path.normpath(P)), 'output_sha256': he['base_sha256']},
    }, None


def language_takeover(run, out, home=None):
    """Writes the earlier version's language review into this run's review.json and marks its work order, or leaves the languages undecided. Returns a
    sentence for the terminal. An approval taken over before is taken back first and proved again, so it never outlives the PDF it was proved
    on. home: the run folder with _handedit, when `run` is the folder a new version is made in (review/sessions.py reapply)."""

    def put(name, change):
        p = os.path.join(run, name)
        d = _load(p)
        if not isinstance(d, dict) or change(d) is False:
            return
        tmp = p + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)

    def clear(key):
        def go(d):
            x = d.get(key)
            if not _taken(x) or (key == 'language_parts' and (x.get('forms') or x.get('parts'))):
                return False
            del d[key]

        return go

    for name in ('workorder.json', 'workorder.ai.json'):
        put(name, clear('language_parts'))
    put('review.json', clear('language'))
    try:
        got, why = _takeover(run, out, home or run)
    except Exception as e:
        got, why = None, f'the two versions could not be compared ({type(e).__name__}: {e})'
    if not got:
        return f'language approval not taken over: {why}'
    # no form and no part: apply.py has nothing to write from it. In the applied work order only: a later review starts from the AI's, without it
    mark = {
        'version': 2,
        'forms': [],
        'parts': [],
        'taken_over_from': {**got['taken_over_from'], 'reviewer': got['reviewer'], 'date': got['date']},
    }
    put('review.json', lambda d: d.update(language=got))
    put('workorder.json', lambda d: d.update(language_parts=mark))
    return f'language approval taken over from {got["taken_over_from"]["run"]} ({got["reviewer"]}): the edit changed no language and no spoken text'


if __name__ == '__main__':
    import sys
    from lib import carryover

    print('  ' + carryover.language_takeover(sys.argv[1], sys.argv[2]))
