"""apply_index.py: the tag-tree index in the PDF (the ParentTree), made to match the tag tree once every step has written.

pt_new_key(run, value)       a new entry, under the next free number
fix_parenttree(run)          each page's and form's entry holds the elements that own its marked content
fix_index(run)               no entry points outside the tag tree
fix_form_keys(run)           a form drawn in several places that holds nothing tagged loses its claim to an entry
fix_tabs(run)                a page with annotations is tabbed through in the order of the tags
"""

import collections

import pikepdf

from lib import tagfix
from lib.apply_forms import _form_uses_all
from lib.apply_run import ApplyRun, ok, rule_fix
from lib.apply_tree import S, is_elem, kids, pt_arr, pt_form_arr, reindex


# ================================================================== always, last: the tag-tree index matches the tree
def pt_new_key(run: ApplyRun, value):
    """A new key in the tag-tree index (ParentTree) holding value, after every key in use; returns the key. Shared by
    fix_parenttree and the leftover-text step (#223), which gives a page its first index array."""

    def keys(node, acc):
        if '/Nums' in node:
            acc += [int(node.Nums[j]) for j in range(0, len(node.Nums), 2)]
        for k in node.get('/Kids') or []:
            keys(k, acc)
        return acc

    if '/ParentTree' not in run.st:
        run.st.ParentTree = run.pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array()))
    key = max([int(run.st.get('/ParentTreeNextKey', 0))] + [k + 1 for k in keys(run.st.ParentTree, [])])
    node = run.st.ParentTree
    path = [node]
    while '/Kids' in node and len(node.Kids):
        node = node.Kids[len(node.Kids) - 1]
        path.append(node)
    if '/Nums' not in node:
        node.Nums = pikepdf.Array()
    node.Nums.append(key)
    node.Nums.append(value)
    for n in path:
        if '/Limits' in n:
            n.Limits = pikepdf.Array([n.Limits[0], key])
    run.st.ParentTreeNextKey = key + 1
    run._NTC.pop(run.st.ParentTree.objgen, None)  # nt_find's map of the tree: made again on next use
    return key


def fix_parenttree(run: ApplyRun):
    reindex(run)
    new_key = run.bind(pt_new_key)
    by_page = collections.defaultdict(list)
    for (pg, m), el in run.owner.items():
        if pg:
            by_page[pg].append((m, el))
    fixed = 0
    for pg, items in by_page.items():
        page = run.pages[pg - 1].obj
        arr = pt_arr(run, pg) if '/StructParents' in page else None
        if arr is None:
            arr = run.pdf.make_indirect(pikepdf.Array())
            page.StructParents = new_key(arr)
            arr = pt_arr(run, pg)
        for m, el in items:
            while len(arr) <= m:
                arr.append(None)
            cur = arr[m]
            if not (isinstance(cur, pikepdf.Dictionary) and cur.objgen == el.objgen):
                arr[m] = el
                fixed += 1
                if len(run.log.setdefault('parenttree_repaired', [])) < 200:
                    run.log['parenttree_repaired'].append(
                        {
                            'page': pg,
                            'mcid': m,
                            'was': None
                            if cur is None
                            else S(cur)
                            if isinstance(cur, pikepdf.Dictionary)
                            else str(cur)[:20],
                            'now': S(el),
                        }
                    )
    if fixed:
        ok(run, 'tag tree index: entries repaired', fixed)
    # #166: the forms' own arrays too, for a form drawn once (a form drawn in several places has one array for every draw):
    # each run one element names gets that element; a slot naming an element that holds no run of that number is cleared
    held, forms_, ffixed, fcleared = collections.defaultdict(dict), {}, 0, 0
    for (pg, m), lst in run.fowner.items():
        for o, f in lst:
            forms_[f.objgen] = f
            held[f.objgen].setdefault(m, set()).add(o.objgen)
    for og, f in forms_.items():
        if _form_uses_all(run).get(og, 0) != 1 or '/StructParents' not in f:
            continue
        arr = pt_form_arr(run, f)
        if arr is None:
            continue
        for m, els in held[og].items():
            if len(els) != 1:
                continue
            el = run.pdf.get_object(next(iter(els)))
            while len(arr) <= m:
                arr.append(None)
            if not (isinstance(arr[m], pikepdf.Dictionary) and arr[m].objgen == el.objgen):
                arr[m] = el
                ffixed += 1
        for i in range(len(arr)):
            if isinstance(arr[i], pikepdf.Dictionary) and arr[i].objgen not in held[og].get(i, set()):
                arr[i] = None
                fcleared += 1
    if ffixed:
        ok(run, 'tag tree index: form entries repaired', ffixed)
    if fcleared:
        ok(run, 'tag tree index: form entries naming an element that no longer holds the text cleared', fcleared)


# ================================================================== always, after the index is rebuilt: no entry may point outside the tree
def fix_index(run: ApplyRun):
    """ParentTree and IDTree entries that point at a tag no longer reachable from the StructTreeRoot (dangling) are
    cleared: a ParentTree entry becomes null (its key stays, so no page, form or annotation loses its index), and the
    IDTree is rewritten without the dangling names. Nothing on a page, no text and no reachable tag changes."""
    tree = set()
    stack = list(kids(run, run.st))
    while stack:
        n = stack.pop()
        if is_elem(run, n):
            tree.add(n.objgen)
            stack += kids(run, n)
    key_page = {int(p.obj['/StructParents']): i + 1 for i, p in enumerate(run.pages) if '/StructParents' in p.obj}
    res = run.log['index_cleanup'] = {'parenttree': [], 'idtree': []}

    def walk(node):
        if '/Nums' in node:
            a = node.Nums
            for j in range(1, len(a), 2):
                key, v = int(a[j - 1]), a[j]
                if isinstance(v, pikepdf.Array):
                    for m in range(len(v)):
                        el = v[m]
                        if isinstance(el, pikepdf.Dictionary) and el.objgen not in tree:
                            res['parenttree'].append(
                                {'key': key, 'mcid': m, 'page': key_page.get(key), 'tag': S(el) if '/S' in el else '?'}
                            )
                            v[m] = None
                elif isinstance(v, pikepdf.Dictionary) and v.objgen not in tree:
                    res['parenttree'].append({'key': key, 'page': None, 'tag': S(v) if '/S' in v else '?'})
                    a[j] = None
        for k in node.get('/Kids') or []:
            walk(k)

    if '/ParentTree' in run.st:
        walk(run.st.ParentTree)
    if '/IDTree' in run.st:
        pairs = []

        def idw(node):
            if '/Names' in node:
                nm = node.Names
                for j in range(0, len(nm), 2):
                    pairs.append((bytes(nm[j]), nm[j + 1]))
            for k in node.get('/Kids') or []:
                idw(k)

        idw(run.st.IDTree)
        keep = []
        for k, v in pairs:
            if isinstance(v, pikepdf.Dictionary) and v.objgen in tree:
                keep.append((k, v))
            else:
                res['idtree'].append(
                    {
                        'id': k.decode('latin-1'),
                        'tag': (S(v) if '/S' in v else 'not a tag')
                        if isinstance(v, pikepdf.Dictionary)
                        else 'null: points at nothing',
                    }
                )
        if res['idtree']:
            flat = []
            for k, v in sorted(keep, key=lambda kv: kv[0]):
                flat += [pikepdf.String(k), v]
            run.st.IDTree = pikepdf.Dictionary(Names=pikepdf.Array(flat))
    if res['parenttree']:
        ok(run, 'tag tree index: entries pointing outside the tree cleared (ParentTree)', len(res['parenttree']))
    if res['idtree']:
        ok(run, 'tag tree index: entries pointing outside the tree removed (IDTree)', len(res['idtree']))


def fix_form_keys(run: ApplyRun):
    """A form drawn in several places that claims a place in the tag-tree index and holds nothing tagged (a cover motif)
    loses the claim: veraPDF's 7.20-2 fails it for that alone. Every condition is in tagfix.idle_form_keys; a form that
    holds tagged text keeps its key, and its fault. Nothing on a page, no text and no tag changes."""
    out = run.log['form_keys_removed'] = []
    for f, where in tagfix.idle_form_keys(run.pdf, run.pages):
        del f['/StructParents']
        out.append({'pages': sorted(set(where)), 'draws': len(where)})
    if out:
        ok(run, 'tag tree index: unused claims of reused graphics removed', len(out))
        rule_fix(run, '7.20-2', len(out))


def fix_tabs(run: ApplyRun):
    """Every page with annotations (links, notes) gets /Tabs /S: the keyboard and a screen reader move through them in
    the order of the tag structure, not by position or by the order they were added (PDF/UA, WCAG 2.4.3)."""
    n = 0
    for page in run.pages:
        if page.obj.get('/Annots') and str(page.obj.get('/Tabs')) != '/S':
            page.obj.Tabs = pikepdf.Name('/S')
            n += 1
    if n:
        ok(run, 'tab order: /Tabs /S set on pages with annotations', n)
    run.log['tabs_set'] = n
    rule_fix(run, '7.18.3-1', n)
