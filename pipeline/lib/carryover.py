"""lib/carryover.py: carry an earlier run's decisions onto a PDF edited by hand, by what the targets hold (#105).

    from lib import carryover
    base, child, why = carryover.pick_files(parent_run, child_run, child_digest)  # the two files the decisions are matched between
    part, carry = carryover.carry(parent_wo, base, child, same_pages)             # the work order's carried part + what was left out

`handedit.py import … --base original` starts from the ORIGINAL, whose object numbers an editor renumbers, so the earlier work
order's `"12 0"` names mean nothing in the edited file. Each object-keyed decision is moved to the element of the edited file
that holds the same thing:
  figures (`alt`, a figure in `artifacts.elements`, `move_to_document_start`)  the same set of image sha256 (lib/handedit.py)
  text elements (`retype`, `actual_text`, …)   the same role and text without white space, once in each file
  tables, lists (`tables`, `flatten`, `keep_lists`)   the same cell/item text, else the same place on the same page
A match must be unique in both files; a repeated text or image is decided by its page only when both files have the same
number of pages and the same number of such elements there. Anything else is not carried, with a reason in words: a person
decides it on the review page. Page-based keys (contents pages, running-head rules, …) are carried only when the page count is
the same; style-based keys (`rolemap`, `merges`, …) and the document's title and language as they are. Never carried: the OCR
word readings, page readings and language parts (tied to the earlier OCR), deferrals and the reviewer's notes.
`carry` returns the part of a work order that goes through lib/workorder_check.check() like any other, and a dict
{'items': {item id: {'how', 'page_before', 'page'}}, 'keys': [...], 'not_carried': [{'key', 'obj', 'page', 'label', 'why'}]}.
Nothing is sent anywhere and no file is written.
"""
import os, json, re, copy, unicodedata
from lib import plumb_fix  # noqa: F401  patches pdfplumber before it reads a page
from lib import handedit, tagdiff

OBJ_KEYS = ('retype', 'actual_text', 'alt', 'tables', 'flatten', 'keep_lists')    # lists of {'obj': …}
PAGE_KEYS = ('sections', 'links', 'page_figures', 'move_section', 'adopt_orphans', 'toc')
STYLE_KEYS = ('rolemap', 'merges', 'lists', 'notes', 'captions', 'document', 'language', 'fix_figure_order',
              'remove_empty_containers')
WORDS = {'sections': 'contents, notes and index pages', 'links': 'contents-text fixes', 'page_figures': 'whole-page figures',
         'move_section': 'section moves', 'adopt_orphans': 'orphan text', 'toc': 'contents entries', 'artifacts': 'running-head rules'}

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
    """{'els': tagdiff.walk, 'figs': handedit.figures, 'pages': count} of a PDF, or None when it has no tag tree."""
    imgs, chars = handedit.read(path)
    els = tagdiff.walk(path, chars)
    if els is None: return None
    return {'els': els, 'figs': handedit.figures(path, imgs), 'pages': len(imgs)}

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

def _match_element(obj, base, child, same_pages, want):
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
    if same_pages and pg:
        hb = [j for j in pb if base.els[j]['page'] == pg]; hc = [j for j in pc if child.els[j]['page'] == pg]
        if len(hb) == 1 and len(hc) == 1 and hb[0] == i: return child.els[hc[0]]['obj'], 'text'
        if kind != 'text':                              # a table or list whose text changed: the same place on the same page
            at = lambda s: [j for j, (k, x) in s.kind.items() if k == kind and s.els[j]['role'] == role and s.els[j]['page'] == pg and s.els[j]['obj']]
            ab, ac = at(base), at(child)
            if len(ab) == len(ac) and i in ab and _dims(base.els, i) == _dims(child.els, ac[ab.index(i)]):
                return child.els[ac[ab.index(i)]]['obj'], 'position'
    if not key: return None, 'it holds no text to match by'
    if len(pb) > 1 or len(pc) > 1: return None, 'the same text appears more than once'
    return None, 'nothing in the edited PDF reads the same'

def _match_figure(obj, base, child, same_pages):
    f = base.figs[obj]; shas = tuple(s for s in f['shas'] if s)
    if not shas: return None
    pool = lambda s: [o for o, g in s.figs.items() if tuple(x for x in g['shas'] if x) == shas]
    pb, pc = pool(base), pool(child)
    if len(pb) == 1 and len(pc) == 1: return pc[0], 'image'
    if not pc: return None, 'its image is not in the edited PDF'
    if same_pages:
        hb = [o for o in pb if base.figs[o]['page'] == f['page']]; hc = [o for o in pc if child.figs[o]['page'] == f['page']]
        if len(hb) == len(hc) and obj in hb: return hc[hb.index(obj)], 'image'
    return None, 'the same picture appears more than once'

def target(obj, key, base, child, same_pages):
    """(child obj, how) or (None, why) for one parent target."""
    if obj in base.figs and key in ('alt', 'artifacts.elements', 'move_to_document_start'):
        r = _match_figure(obj, base, child, same_pages)
        if r is not None: return r
        if not base.figs[obj]['shas']: return None, 'it holds no image to match by'
    want = {'tables': 'table', 'keep_lists': 'list'}.get(key, 'any')
    if key == 'flatten': want = 'any'
    return _match_element(obj, base, child, same_pages, want)

# ------------------------------------------------------------------ the work order
def carry(parent_wo, base, child, same_pages):
    """The part of `parent_wo` that carries onto the edited file (base, child: `read` results of the two files)."""
    B, C = Side(base), Side(child)
    wo, items, not_carried, keys = {}, {}, [], []
    def skip(key, obj, why, page=None):
        not_carried.append({'key': key, 'obj': obj, 'page': page if page is not None else (B.page(obj) if obj else None),
                            'label': B.label(obj) if obj else WORDS.get(key, key), 'why': why})
    def move(key, obj):
        if not isinstance(obj, str): skip(key, None, 'it names no tag'); return None
        r = target(obj, key, B, C, same_pages)
        if r[0] is None: skip(key, obj, r[1]); return None
        return r
    for key in OBJ_KEYS:
        used, out = set(), []
        for it in parent_wo.get(key) or []:
            r = move(key, it.get('obj') if isinstance(it, dict) else None)
            if not r: continue
            if r[0] in used: skip(key, it['obj'], 'two earlier decisions match the same tag'); continue
            used.add(r[0]); out.append({**it, 'obj': r[0]})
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
    rules = {k: a[k] for k in ('text_rules', 'untagged') if a.get(k)}
    if rules and not same_pages: skip('artifacts', None, 'the page count changed, so the pages of these rules may have moved')
    else: keys += ['artifacts'] if els or rules else []
    if els or (rules and same_pages): wo['artifacts'] = {**({'elements': els} if els else {}), **(rules if same_pages else {})}
    moves, mkeys = [], []
    for o in parent_wo.get('move_to_document_start') or []:
        r = move('move_to_document_start', o)
        if r: moves.append(r[0]); items[f'move_to_document_start:{len(moves) - 1}'] = {'how': r[1], 'page_before': B.page(o), 'page': C.page(r[0])}
    if moves: wo['move_to_document_start'] = moves
    for k in PAGE_KEYS:
        v = parent_wo.get(k)
        if not v: continue
        if same_pages: wo[k] = copy.deepcopy(v); keys.append(k)
        else: skip(k, None, 'the page count changed, so its pages may have moved')
    for k in STYLE_KEYS:
        if k in parent_wo and parent_wo[k] not in (None, {}, []): wo[k] = copy.deepcopy(parent_wo[k]); keys.append(k)
    return wo, {'items': items, 'keys': sorted(set(keys)), 'not_carried': not_carried}

def apply_dropped(carry_info, dropped):
    """Move what lib/workorder_check.check() dropped from the carried part (its `dropped` list) into `not_carried`, in words."""
    for d in dropped:
        it = d.get('item'); obj = it.get('obj') if isinstance(it, dict) else it if isinstance(it, str) else None
        key = d.get('where')
        carry_info['items'].pop(f'{key}:{obj}', None)
        carry_info['not_carried'].append({'key': key, 'obj': obj, 'page': None, 'label': WORDS.get(key) or 'a carried decision',
                                          'why': f'the checks refused it on the edited PDF ({d.get("why")})'})
    return carry_info
