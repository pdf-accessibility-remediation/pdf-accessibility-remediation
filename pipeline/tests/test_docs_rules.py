"""test_docs_rules.py: the docs rules a script can check (#202; "Writing the docs" in docs/testing.md).

    python -m pytest tests/test_docs_rules.py -q

- The pipeline diagram is the same in README.md and docs/index.md, with lines of 46 characters or less.
- Every docs page has front matter with a title; every page but the top-level ones has a parent (a group, or a page in a
  group with its grand_parent), and is listed on its group page or its parent page. nav_order is a whole number, once per
  group.
- No sponsor-checklist step numbers in docs/; no "To check" row left in notes/checklist-coverage.md.
- Every link from one docs page to another lands on a page that exists and, with #anchor, on one of its headings (the CI
  link check does this too, online; this one runs with the unit tests).
Reads only README.md, docs/ and notes/; nothing is sent anywhere.
"""

import os, re, collections

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = os.path.join(ROOT, 'docs')
TOP = {
    'index.md',
    'get-started.md',
    'review-and-ship.md',
    'how-it-works.md',
    'developers.md',
    'troubleshooting.md',
    'glossary.md',
}  # the top level of the sidebar: Overview, the four groups, Troubleshooting and Glossary


def read(*p):
    return open(os.path.join(ROOT, *p), encoding='utf-8').read()


def pages():
    return sorted(f for f in os.listdir(DOCS) if f.endswith('.md'))


def front(md):
    """The page's front matter as {key: value}, or None when it has none."""
    t = read('docs', md)
    if not t.startswith('---\n'):
        return None
    return dict(re.match(r'(\w+): *(.*)$', ln).groups() for ln in t[4 : t.index('\n---', 3)].split('\n') if ln.strip())


def diagram(rel):
    """The first code block of the file: the pipeline diagram."""
    m = re.search(r'^```\n(.*?)^```$', read(rel), re.S | re.M)
    return m.group(1)


def anchors(md):
    """The #anchors the docs site gives a page's headings (as test_webapp_panel.doc_anchors)."""
    out, seen, fence = [], {}, False
    for ln in read('docs', md).split('\n'):
        if ln.startswith('```'):
            fence = not fence
        m = None if fence else re.match(r'#{1,6} (.*)$', ln)
        if m:
            a = re.sub(r'[^\w\- ]', '', m.group(1).strip().lower()).replace(' ', '-')
            out.append('%s-%d' % (a, seen[a]) if a in seen else a)
            seen[a] = seen.get(a, 0) + 1
    return out


def test_the_pipeline_diagram_is_the_same_in_the_readme_and_the_overview():
    d = diagram('README.md')
    assert d == diagram('docs/index.md')
    assert 'decide.py' in d and 'name_languages.py' in d
    assert [ln for ln in d.split('\n') if len(ln) > 46] == []


def test_every_page_sits_in_the_sidebar_and_is_listed_where_it_belongs():
    fm = {p: front(p) for p in pages()}
    assert [p for p, f in fm.items() if not f or not f.get('title')] == []
    title = {f['title']: p for p, f in fm.items()}
    orders = collections.defaultdict(list)
    for p, f in fm.items():
        assert re.fullmatch(r'\d+', f.get('nav_order', '')), (p, 'nav_order')
        if p in TOP:
            assert 'parent' not in f, p
            orders['(top)'].append(f['nav_order'])
            continue
        assert f.get('parent') in title, (p, 'parent', f.get('parent'))
        parent = title[f['parent']]
        if 'grand_parent' in f:
            assert fm[parent].get('parent') == f['grand_parent'], (p, 'grand_parent')
        else:
            assert parent in TOP, (p, 'a page under a page needs grand_parent')
        assert '](%s' % p in read('docs', parent), (p, 'not listed on', parent)
        orders[f['parent']].append(f['nav_order'])
    for g, ns in orders.items():
        assert len(ns) == len(set(ns)), (g, sorted(ns))


def test_no_checklist_numbers_in_the_docs_and_no_row_left_to_check():
    bad = [
        (p, m.group(0))
        for p in pages()
        for m in re.finditer(r'(?i)checklist \d+\.\d+|sponsor rule \d', read('docs', p))
    ]
    assert bad == []
    assert '| To check |' not in read('notes', 'checklist-coverage.md')


def test_links_between_docs_pages_land_on_a_page_and_a_heading():
    known = {p: set(anchors(p)) for p in pages()}
    bad = []
    for p in pages():
        t = re.sub(r'^```.*?^```$', '', read('docs', p), flags=re.S | re.M)
        for target, anchor in re.findall(r'\]\(([\w-]+\.md)?(?:#([\w-]+))?\)', t):
            target = target or p
            if target not in known:
                bad.append((p, target))
            elif anchor and anchor not in known[target]:
                bad.append((p, target + '#' + anchor))
    assert bad == []
