"""lib/carryover.py: carry an earlier run's decisions onto a PDF edited by hand, by what the targets hold (#105).

    from lib import carryover
    base, child, why = carryover.pick_files(parent_run, child_run, child_digest)  # the two files the decisions are matched between
    part, carry = carryover.carry(parent_wo, base, child)                         # the work order's carried part + what was left out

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
Nothing is sent anywhere and no file is written.
"""
import os, json, re, copy, unicodedata
from lib import plumb_fix  # noqa: F401  patches pdfplumber before it reads a page
from lib import handedit, headgroups, tagdiff, pagemap, keeplines, morenumbers

OBJ_KEYS = ('retype', 'actual_text', 'alt', 'tables', 'flatten', 'keep_lists')    # lists of {'obj': …}
STYLE_KEYS = ('rolemap', 'merges', 'lists', 'notes', 'captions', 'document', 'language', 'fix_figure_order',
              'remove_empty_containers')
WORDS = {'sections': 'contents, notes and index pages', 'links': 'contents-text fixes', 'page_figures': 'whole-page figures',
         'move_section': 'section moves', 'adopt_orphans': 'orphan text', 'toc': 'contents entries', 'artifacts': 'running-head rules',
         'keep_lines': 'hidden lines a person decided on', 'page_numbers': 'additional page numbers a person decided on'}

def _key(t): return re.sub(r'\s+', '', unicodedata.normalize('NFC', t or ''))
def _load(p):
    try:
        with open(p, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return None
def _sha(p):
    import hashlib
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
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
    cands += [os.path.join(H, f) for f in sorted(os.listdir(H)) if f.lower().endswith('.pdf')] if os.path.isdir(H) else []
    child = next((c for c in cands if os.path.isfile(c) and want and _sha(c) == want), None)
    if not child: return None, None, 'the edited PDF the new run works on could not be found'
    return b['path'], child, None

# ------------------------------------------------------------------ what a file holds
def _under(els, i, key, depth=0):
    """All of an element's text (its own and every tag below it), as one string without white space."""
    e = els[i]; t = _key(e.get(key) or '')
    return t + ''.join(_under(els, k, key, depth + 1) for k in e['kids'] if depth < 40)

def _dims(els, i):
    rows = [k for k in _descend(els, i) if els[k]['role'] == 'TR']
    return len(rows), max([sum(1 for c in els[r]['kids'] if els[c]['role'] in ('TH', 'TD')) for r in rows] or [0])

def _descend(els, i, depth=0):
    out = []
    for k in els[i]['kids']:
        out.append(k)
        if depth < 40: out += _descend(els, k, depth + 1)
    return out

def read(path):
    """{'els': tagdiff.walk, 'figs': handedit.figures, 'pages': count, 'fps': pagemap.fingerprints} of a PDF, or None when it has no
    tag tree."""
    imgs, chars = handedit.read(path)
    els = tagdiff.walk(path, chars)
    if els is None: return None
    return {'els': els, 'figs': handedit.figures(path, imgs), 'pages': len(imgs), 'fps': pagemap.fingerprints(imgs, chars)}

class Side:
    """One file's targets, indexed once: figures by object, elements by object, tables and lists with their text and place."""
    def __init__(self, d):
        self.d, self.els = d, d['els']
        self.by_obj = {e['obj']: i for i, e in enumerate(self.els) if e['obj']}
        self.figs = {f['obj']: f for f in d['figs']}
        self.kind = {}                                  # element index -> ('text'|'table'|'list', key)
        for i, e in enumerate(self.els):
            if e['role'] == 'Table': self.kind[i] = ('table', _under(self.els, i, 'text') or _under(self.els, i, 'own'))
            elif e['role'] == 'L': self.kind[i] = ('list', _under(self.els, i, 'own'))
            else: self.kind[i] = ('text', _key(e['text'] if e['role'] in ('TH', 'TD') or e['role'].startswith('H') else e['own']))
    def page(self, obj):
        if obj in self.figs: return self.figs[obj]['page']
        i = self.by_obj.get(obj); return self.els[i]['page'] if i is not None else None
    def label(self, obj):
        i = self.by_obj.get(obj)
        t = (self.els[i]['own'] or self.els[i]['text']) if i is not None else ''
        if not t and obj in self.figs and self.figs[obj].get('alt'): t = self.figs[obj]['alt']
        t = re.sub(r'\s+', ' ', t or '').strip()
        return t[:60] + ('…' if len(t) > 60 else '')

def _where(side, i): return (side.els[i]['page'], side.els[i]['role'])

def _match_element(obj, base, child, pm, want):
    """(child obj, how) or (None, why) for an element-like target; want: 'text', 'table' or 'list'."""
    i = base.by_obj.get(obj)
    if i is None: return None, 'the earlier file has no such tag any more'
    kind, key = base.kind[i]
    role = base.els[i]['role']
    if want == 'any': want = kind
    if kind != want: return None, 'it is not the kind of tag the decision was about'
    pool = lambda s: [j for j, (k, x) in s.kind.items() if k == kind and x == key and s.els[j]['role'] == role and s.els[j]['obj']]
    pb, pc = (pool(base), pool(child)) if key else ([], [])
    if len(pb) == 1 and len(pc) == 1: return child.els[pc[0]]['obj'], 'text'
    pg = base.els[i]['page']
    cp, how, _ = pagemap.shift(pm, pg) if pg else (None, None, None)      # the page the edit gave it (#195)
    if cp:
        if how == 'same':                               # a repeat is settled only on a page found again as it was
            hb = [j for j in pb if base.els[j]['page'] == pg]; hc = [j for j in pc if child.els[j]['page'] == cp]
            if len(hb) == 1 and len(hc) == 1 and hb[0] == i: return child.els[hc[0]]['obj'], 'text'
        if kind != 'text':                              # a table or list whose text changed: the same place on the same page
            at = lambda s, q: [j for j, (k, x) in s.kind.items() if k == kind and s.els[j]['role'] == role and s.els[j]['page'] == q and s.els[j]['obj']]
            ab, ac = at(base, pg), at(child, cp)
            if len(ab) == len(ac) and i in ab and _dims(base.els, i) == _dims(child.els, ac[ab.index(i)]):
                return child.els[ac[ab.index(i)]]['obj'], 'position'
    if not key: return None, 'it holds no text to match by'
    if len(pb) > 1 or len(pc) > 1: return None, 'the same text appears more than once'
    return None, 'nothing in the edited PDF reads the same'

def _match_figure(obj, base, child, pm):
    f = base.figs[obj]; shas = tuple(s for s in f['shas'] if s)
    if not shas: return None
    pool = lambda s: [o for o, g in s.figs.items() if tuple(x for x in g['shas'] if x) == shas]
    pb, pc = pool(base), pool(child)
    if len(pb) == 1 and len(pc) == 1: return pc[0], 'image'
    if not pc: return None, 'its image is not in the edited PDF'
    cp, how, _ = pagemap.shift(pm, f['page']) if f['page'] else (None, None, None)
    if cp and how == 'same':
        hb = [o for o in pb if base.figs[o]['page'] == f['page']]; hc = [o for o in pc if child.figs[o]['page'] == cp]
        if len(hb) == len(hc) and obj in hb: return hc[hb.index(obj)], 'image'
    return None, 'the same picture appears more than once'

def target(obj, key, base, child, pm):
    """(child obj, how) or (None, why) for one parent target."""
    if obj in base.figs and key in ('alt', 'artifacts.elements', 'move_to_document_start'):
        r = _match_figure(obj, base, child, pm)
        if r is not None: return r
        if not base.figs[obj]['shas']: return None, 'it holds no image to match by'
    want = {'tables': 'table', 'keep_lists': 'list'}.get(key, 'any')
    if key == 'flatten': want = 'any'
    return _match_element(obj, base, child, pm, want)

# ------------------------------------------------------------------ the work order
def carry(parent_wo, base, child, pm=None):
    """The part of `parent_wo` that carries onto the edited file (base, child: `read` results of the two files; pm: their page map
    from lib/pagemap.py, made here when not given)."""
    B, C = Side(base), Side(child)
    pm = pm or pagemap.align(base['fps'], child['fps'])
    wo, items, not_carried, keys, unsure = {}, {}, [], [], set()
    def skip(key, obj, why, page=None, label=None, by=None):      # by: who chose it, for review.md only: the review page names no person
        not_carried.append({'key': key, 'obj': obj, 'page': page if page is not None else (B.page(obj) if obj else None),
                            'label': label or (B.label(obj) if obj else WORDS.get(key, key)), 'why': why, **({'by': by} if by else {})})
    def move(key, obj):
        if not isinstance(obj, str): skip(key, None, 'it names no tag'); return None
        r = target(obj, key, B, C, pm)
        if r[0] is None: skip(key, obj, r[1]); return None
        return r
    for key in OBJ_KEYS:
        used, out = set(), []
        for it in parent_wo.get(key) or []:
            r = move(key, it.get('obj') if isinstance(it, dict) else None)
            if not r: continue
            if r[0] in used: skip(key, it['obj'], 'two earlier decisions match the same tag'); continue
            used.add(r[0]); out.append({**{k: v for k, v in it.items() if k != 'quote_decision'}, 'obj': r[0]})     # #227: decided for the other PDF's page
            items[f'{key}:{r[0]}'] = {'how': r[1], 'page_before': B.page(it['obj']), 'page': C.page(r[0])}
        if out: wo[key] = out
    a = copy.deepcopy(parent_wo.get('artifacts') or {})
    els, used = [], set()
    for it in a.get('elements') or []:
        r = move('artifacts.elements', it.get('obj'))
        if not r: continue
        if r[0] in used: skip('artifacts.elements', it['obj'], 'two earlier decisions match the same tag'); continue
        used.add(r[0]); els.append({**it, 'obj': r[0]})
        items[f'artifacts.elements:{r[0]}'] = {'how': r[1], 'page_before': B.page(it['obj']), 'page': C.page(r[0])}
    moves = []
    for o in parent_wo.get('move_to_document_start') or []:
        r = move('move_to_document_start', o)
        if r: moves.append(r[0]); items[f'move_to_document_start:{len(moves) - 1}'] = {'how': r[1], 'page_before': B.page(o), 'page': C.page(r[0])}
    if moves: wo['move_to_document_start'] = moves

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
            if pr is None: out.append(it); continue
            r, how, why = (pagemap.shift_rule if sub == 'text_rules' else pagemap.shift_range)(pm, pr)
            if r is None: skip('artifacts', None, why, page=pr[0] if pr and isinstance(pr[0], int) else None, label=it.get('label') or WORDS['artifacts']); continue
            out.append({**it, 'pages': r}); note(f'artifacts.{sub}:{len(out) - 1}', pr[0], r[0], how)
        return out
    text_rules, untagged = rules('text_rules'), rules('untagged')
    if els or text_rules or untagged:
        wo['artifacts'] = {**({'elements': els} if els else {}), **({'text_rules': text_rules} if text_rules else {}),
                           **({'untagged': untagged} if untagged else {})}
        keys.append('artifacts')
    sec, sstate = parent_wo.get('sections'), None                # sstate: how sure the contents pages are (links follow it)
    if isinstance(sec, dict) and sec:
        out, hows = {k: copy.deepcopy(v) for k, v in sec.items() if k not in ('toc_pages', 'notes_pages', 'index_from')}, []
        def part(label, why, pg0): skip('sections', None, why, page=pg0, label=label); unsure.add('sections')
        if sec.get('toc_pages'):
            new_pages = []
            for p0 in sec['toc_pages'] if isinstance(sec['toc_pages'], list) else []:
                n, how, why = pagemap.shift(pm, p0)
                if n is None: part('contents pages', why, p0 if isinstance(p0, int) else None)
                else: new_pages.append(n); hows.append(how)
            if new_pages: out['toc_pages'] = sorted(set(new_pages))
        if sec.get('notes_pages'):
            r, how, why = pagemap.shift_range(pm, sec['notes_pages'])
            if r is None: part('notes pages', why, None)
            else: out['notes_pages'] = r; hows.append(how)
        if sec.get('index_from'):
            n, how, why = pagemap.shift(pm, sec['index_from'])
            if n is None: part('the index', why, sec['index_from'] if isinstance(sec['index_from'], int) else None)
            else:
                if any(p > n for p in pm['added']): how = 'place'      # a page added after its first page may be inside the index
                out['index_from'] = n; hows.append(how)
        if out:
            wo['sections'] = out; keys.append('sections')
            sstate = 'place' if 'place' in hows or 'sections' in unsure else 'same'
            if sstate == 'place': unsure.add('sections')
        else: unsure.discard('sections')
    for k in ('toc', 'adopt_orphans', 'move_section', 'page_figures', 'links'):
        v = parent_wo.get(k)
        if not v: continue
        if k == 'toc':
            r, how, why = pagemap.shift_range(pm, v.get('pages')) if isinstance(v, dict) and v.get('pages') is not None else (None, 'same', None)
            if why: skip(k, None, why)
            else: wo[k] = {**copy.deepcopy(v), **({'pages': r} if r else {})}; keys.append(k)
        elif k == 'page_figures':
            out = []
            for it in v if isinstance(v, list) else []:
                n, how, why = pagemap.shift(pm, it.get('page') if isinstance(it, dict) else None)
                if n is None: skip(k, None, why, page=it.get('page') if isinstance(it, dict) else None, label=f'whole page {it.get("page")} as one figure' if isinstance(it, dict) else None); continue
                out.append({**it, 'page': n}); note(f'page_figures:{n}', it['page'], n, how)
            if out: wo[k] = out; keys.append(k)
        elif k in ('adopt_orphans', 'move_section'):
            out = []
            for it in v if isinstance(v, list) else []:
                r, how, why = pagemap.shift_range(pm, pages_of(it))
                bp = it.get('before_page') if k == 'move_section' and isinstance(it, dict) else None
                if r is not None and bp is not None:
                    bn, bhow, why = pagemap.shift(pm, bp)
                    if bn is None: r = None
                    elif bhow == 'place': how = 'place'
                if r is None: skip(k, None, why, page=it.get('pages', [None])[0] if isinstance(it, dict) and isinstance(it.get('pages'), list) and it['pages'] else None,
                                   label=it.get('label') or it.get('why') or WORDS[k] if isinstance(it, dict) else WORDS[k]); continue
                out.append({**it, 'pages': r, **({'before_page': bn} if bp is not None else {})})
            if out: wo[k] = out; keys.append(k)
        else:                                            # links: the contents text fixes, applied where the contents pages are
            if sec and sstate is None: skip(k, None, 'it follows the contents pages, which were not carried')
            else:
                wo[k] = copy.deepcopy(v); keys.append(k)
                if sstate == 'place' or (sstate is None and (pm['added'] or pm['removed'])): unsure.add(k)   # no map of the contents pages to lean on
    for k in STYLE_KEYS:
        if k in parent_wo and parent_wo[k] not in (None, {}, []): wo[k] = copy.deepcopy(parent_wo[k]); keys.append(k)
    for k, what in (('tables_from_scans', 'a table approved on a scanned page'), ('text_pages', 'a scanned page treated as text')):
        for it in parent_wo.get(k) or []:
            skip(k, None, 'a person approved it for the earlier version of this PDF only: check whether the edited PDF still has it, and approve it again if it is offered', page=it.get('page') if isinstance(it, dict) else None, label=what)
    for it in parent_wo.get('rule_headings') or []:    # the rules look at the edited PDF anew
        it = it if isinstance(it, dict) else {}; v = str(it.get('type') or '')
        skip('rule_headings', None, f'a person chose {"not a heading" if v == "P" else f"level {v[1:]} ({v})" if v else "its level"} for it in the earlier version of this PDF: check it in the edited PDF, and choose again if "Headings Set by a Rule" lists it',
             page=it.get('page'), label=f'heading “{it["text"]}”' if it.get('text') else 'a choice for a heading set by a rule', by=it.get('by'))
    n = len(headgroups.retypes(parent_wo))
    if n:                                              # the edited PDF's own lines are grouped anew
        skip('heading_groups', None, 'a person chose them in the earlier version of this PDF: check these headings in the edited PDF, and choose again if "Lines That Look Like Headings" lists them', label=f'{n} {"line" if n == 1 else "lines"} made a heading')
    for it in parent_wo.get('figures_stay') or []:     # the trial run on the edited PDF finds the moves anew
        it = it if isinstance(it, dict) else {}
        skip('figures_stay', None, 'a person chose it for the earlier version of this PDF only: untick the figure again under "Figures and Tables Moved" if it is listed there', page=it.get('page'), label='a figure or table left where it is read', by=it.get('by'))
    out = []                                         # #227 (287): what a person chose for a line that a hiding rule named goes with its page
    for it in parent_wo.get(keeplines.KEY) or []:
        n, how, why = (None, None, keeplines.faulty(it)) if keeplines.faulty(it) else pagemap.shift(pm, it['page'])
        if n is None: skip(keeplines.KEY, None, why, page=it.get('page') if isinstance(it, dict) else None, label=f'a line that a person chose to {"let screen readers read" if it.get("choice", "keep") == "keep" else "hide"}: "{it.get("text")}"' if isinstance(it, dict) else None); continue
        out.append({**it, 'page': n, **({'id': keeplines.name_of({**it, 'page': n})} if it.get('edge') and isinstance(it.get('at'), (int, float)) else {})})
    if out: wo[keeplines.KEY] = out; keys.append(keeplines.KEY)
    out, lost = morenumbers.carry(parent_wo.get(morenumbers.KEY), lambda p: pagemap.shift(pm, p))      # #227 (288): the same for the page numbers they saw
    for why, ps, choice in lost:
        skip(morenumbers.KEY, None, why, page=ps[0] if ps else None, label=f'{len(ps)} additional page number{"" if len(ps) == 1 else "s"} that a person chose to {"hide" if choice == "hide" else "let screen readers read"}, on PDF {", ".join(map(str, ps[:12]))}{", …" if len(ps) > 12 else ""}' if ps else None)
    if out: wo[morenumbers.KEY] = out; keys.append(morenumbers.KEY)
    for k in unsure: items[f'key:{k}'] = {'how': 'page_place', 'page_before': None, 'page': None}     # their cards say why they are to check
    return wo, {'items': items, 'keys': sorted(set(keys)), 'unsure_keys': sorted(unsure), 'pages': pagemap.summary(pm), 'not_carried': not_carried}

def apply_dropped(carry_info, dropped):
    """Move what lib/workorder_check.check() dropped from the carried part (its `dropped` list) into `not_carried`, in words."""
    for d in dropped:
        it = d.get('item'); obj = it.get('obj') if isinstance(it, dict) else it if isinstance(it, str) else None
        key = d.get('where')
        carry_info['items'].pop(f'{key}:{obj}', None)
        carry_info['not_carried'].append({'key': key, 'obj': obj, 'page': None, 'label': WORDS.get(key) or 'a carried decision',
                                          'why': f'the checks refused it on the edited PDF ({d.get("why")})'})
    return carry_info
