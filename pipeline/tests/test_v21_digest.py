"""What the digest for prompts/workorder_v21.md says more exactly than the one before it: veraPDF's rules in one order (vera.py), the own page of a table's or
a list's caption (lib/digestrows.py, lib/captionlevels.py), and the running-head mark only on the text that is printed there (lib/runheads.py). Made-up PDFs
and pages only, nothing is sent.

    python -m pytest tests/test_v21_digest.py -q
"""

import collections
import difflib
import itertools
import json
import os
import subprocess
import sys

import pikepdf
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import vera  # noqa: E402
from lib import captionlevels, captionplaces, digestrows, runheads, scantables  # noqa: E402
from test_figure_requests_run import book, decide, small_audit  # noqa: E402,F401  (book is a fixture)

PROMPTS = os.path.join(os.path.dirname(HERE), 'prompts')
V21 = os.path.join(PROMPTS, 'workorder_v21.md')
N = pikepdf.Name


# ------------------------------------------------------------------ veraPDF's rules
def failed(clause, count, *tags):
    return {
        'status': 'failed',
        'specification': 'ISO 14289-1:2014',
        'clause': clause,
        'testNumber': 1,
        'failedChecks': count,
        'tags': list(tags),
        'description': f'rule {clause}',
        'checks': [],
    }


def summary(rules, tmp_path):
    result = {'details': {'ruleSummaries': rules, 'passedRules': 1, 'failedRules': len(rules)}, 'compliant': False}
    return vera.summarize({'jobs': [{'validationResult': [result]}]}, str(tmp_path / 'none.pdf'), 1.0)


def test_rules_with_equal_counts_give_the_same_digest_in_any_order(tmp_path):
    rules = [failed('7.1', 4), failed('7.18.1', 4), failed('7.2', 4), failed('7.21.7', 9), failed('7.4.2', 1)]
    seen = set()
    for order in itertools.permutations(rules):
        whole = summary(list(order), tmp_path)
        seen.add(json.dumps([vera.pdfua_check(whole), whole['rules']], ensure_ascii=False).encode())
    assert len(seen) == 1


def test_scope_severity_and_count_still_come_before_the_rule_id(tmp_path):
    worst, mild = vera.SEVERITY[0], vera.SEVERITY[-1]
    wcag, other = (
        next(rid for rid, x in vera.RULES.items() if (x['scope'] == 'wcag') is is_wcag) for is_wcag in (True, False)
    )

    def rule(rid, count, tag):
        clause, _, number = rid.rpartition('-')
        return {**failed(clause, count, tag), 'testNumber': int(number)}

    ids = lambda rows: [r['id'] for r in summary(rows, tmp_path)['rules']]
    assert ids([rule(other, 99, worst), rule(wcag, 1, mild)]) == [wcag, other]
    assert ids([failed('1', 1, mild), failed('2', 1, worst)]) == ['2-1', '1-1']
    assert ids([failed('1', 3, worst), failed('2', 8, worst)]) == ['2-1', '1-1']
    assert ids([failed('2', 3, worst), failed('1', 3, worst)]) == ['1-1', '2-1']


# ------------------------------------------------------------------ a caption's own page
def captioned_pdf(path):
    """Three pages. A list starts on page 1 and its caption is printed on page 2; a table's caption is on page 2 and its rows are on page 3."""
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
    lines = [['Some text of the book', 'first entry', 'second entry'], ['DRILLS', 'WORDS'], ['a', 'b', 'c', 'd']]
    for number, texts in enumerate(lines):
        content = ''.join(
            f'/P <</MCID {mcid}>> BDC BT /F1 11 Tf 72 {500 - 20 * mcid} Td ({text}) Tj ET EMC\n'
            for mcid, text in enumerate(texts)
        )
        pdf.pages.append(
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=N.Page,
                    MediaBox=[0, 0, 432, 576],
                    StructParents=number,
                    Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                    Contents=pikepdf.Stream(pdf, content.encode()),
                )
            )
        )
    root = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructTreeRoot))
    owners = [[None] * len(texts) for texts in lines]

    def tag(kind, parent, *kids, at=None):
        node = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N('/' + kind), P=parent))
        if at:
            page, mcid = at
            node.Pg, node.K = pdf.pages[page - 1].obj, mcid
            owners[page - 1][mcid] = node
        else:
            node.K = pikepdf.Array([make(node) for make in kids])
        return node

    leaf = lambda kind, page, mcid: lambda parent: tag(kind, parent, at=(page, mcid))
    group = lambda kind, *kids: lambda parent: tag(kind, parent, *kids)
    root.K = tag(
        'Document',
        root,
        leaf('P', 1, 0),
        group('L', group('LI', leaf('LBody', 1, 1)), group('LI', leaf('LBody', 1, 2)), leaf('Caption', 2, 0)),
        group(
            'Table',
            leaf('Caption', 2, 1),
            group('TR', leaf('TD', 3, 0), leaf('TD', 3, 1)),
            group('TR', leaf('TD', 3, 2), leaf('TD', 3, 3)),
        ),
    )
    nums = pikepdf.Array()
    for number, row in enumerate(owners):
        nums.append(number)
        nums.append(pikepdf.Array(row))
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=nums))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    return str(path)


def test_the_digest_gives_each_caption_its_own_page(tmp_path):
    out = tmp_path / 'audit'
    r = subprocess.run(
        [sys.executable, 'audit.py', captioned_pdf(tmp_path / 'book.pdf'), str(out)],
        cwd=HERE,
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    digest = json.loads((out / 'digest.json').read_text(encoding='utf-8'))
    (group,) = [*digest['lists'], *(digest.get('lists_not_shown') or [])]
    (table,) = [*digest['tables'], *(digest.get('tables_not_shown') or [])]
    assert (group['page'], group['caption']['text'], group['caption']['page']) == (1, 'DRILLS', 2)
    assert (table['caption']['text'], table['caption']['page']) == ('WORDS', 2)
    kept = json.loads((out / 'fulltext.json').read_text(encoding='utf-8'))[captionplaces.KEY]
    assert [kept[x['caption']['obj']]['page'] for x in (group, table)] == [2, 2]


def test_a_caption_without_a_known_page_gets_none():
    given = {'caption': {'obj': '7 0', 'text': 'DRILLS'}}
    assert digestrows.captioned(given, None) == given and digestrows.captioned({}, 4) == {}
    assert digestrows.captioned(given, 4) == {'caption': {'obj': '7 0', 'text': 'DRILLS', 'page': 4}}
    assert given == {'caption': {'obj': '7 0', 'text': 'DRILLS'}}


CAPTION = '900 0'


def caption_digest(kind, own=None, listed=None, pages=(3, 9)):
    """A digest whose one table or list has the caption NOTES. own: the caption's own page (workorder_v21); listed: its page in `elements`."""
    group = {'obj': '100 0', 'page': pages[0], 'caption': {'obj': CAPTION, 'text': 'NOTES'}}
    if own is not None:
        group['caption']['page'] = own
    if kind.startswith('tables'):
        group['pages'] = list(pages)
    heads = [('H1', 1, 'Book'), ('H4', 5, 'NOTES'), ('H4', 6, 'NOTES')]
    return {
        'headings': [
            {'obj': f'{i} 0', 'style': h, 'level': h, 'page': p, 'text': t} for i, (h, p, t) in enumerate(heads, 1)
        ],
        'elements': [{'obj': CAPTION, 'page': listed, 'style': 'Caption', 'text': 'NOTES'}] if listed else [],
        kind: [group],
    }


@pytest.mark.parametrize('kind', ['tables', 'tables_not_shown', 'lists', 'lists_not_shown'])
def test_the_own_page_is_preferred_and_an_older_digest_reads_as_before(kind):
    pages = lambda **keys: captionlevels._pages_of_captions(caption_digest(kind, **keys)).get(CAPTION)
    old = (3, 9) if kind.startswith('tables') else (3, None)
    assert pages(own=7) == (7, 7) and pages(own=7, listed=4) == (7, 7)
    assert pages() == old and pages(listed=4) == (4, 4)
    assert pages(own='7') == old and pages(own=True) == old  # no page number: as if it weren't there
    none = caption_digest(kind)
    del none[kind][0]['caption']
    assert captionlevels._pages_of_captions(none) == {}


def aligned(digest, given='H2'):
    row = {'obj': CAPTION, 'type': given}
    wo = {'retype': [dict(row)]}
    result = {'kind': 'lists', 'outcome': 'done', 'kept': {'retype': [row]}}
    return captionlevels.align(digest, wo, [result]), wo['retype'][0]['type']


def test_a_lists_caption_is_aligned_on_its_own_page():
    """NOTES is an H4 twice, on PDF 5 and 6. After them an H4 skips no level, but right after the H1 it would."""
    digest = lambda **keys: caption_digest('lists', **keys)
    assert aligned(digest()) == ([], 'H2')  # an older digest doesn't say where the list's caption can stand
    changed, level = aligned(digest(own=8))
    assert level == 'H4' and [(x['page'], x['was'], x['now']) for x in changed] == [(8, 'H2', 'H4')]
    assert aligned(digest(own=3)) == ([], 'H2')


# ------------------------------------------------------------------ the running-head mark
HEAD, HEIGHT = 'The Valley People', 800


def glyphs(text, y, run, x0=40, size=8):
    """The characters of one marked run. run: (stream or None, MCID)."""
    return [
        {
            'text': c,
            'x0': x0 + i * 5,
            'x1': x0 + i * 5 + 5,
            'top': y,
            'bottom': y + size,
            'size': size,
            'mcs': run[0],
            'mcid': run[1],
        }
        for i, c in enumerate(text)
    ]


def scan(run=(None, 0), extra=(), split=False):
    """Eight pages with the same line at their top, and text below. split: each word of the line is a run of its own. extra: more characters on page 44."""
    chars = {}
    for page in range(40, 48):
        words, x, row = HEAD.split() if split else [HEAD], 40, []
        for i, word in enumerate(words):
            row += glyphs(word, 30, (run[0], run[1] + i), x0=x)
            x += (len(word) + 1) * 5
        row += [c for i in range(12) for c in glyphs(f'Body line {page} number {i}', 90 + 14 * i, (None, 50 + i))]
        chars[page] = row + (list(extra) if page == 44 else [])
    words = {page: (scantables.page_words(cs), HEIGHT) for page, cs in chars.items()}
    return chars, runheads.without_numbers(runheads.top_lines(words))


def marked(book_scan, runs, page=44, text=HEAD, kids=()):
    """The mark of one heading with these runs, as audit.py asks for it."""
    chars, tops = book_scan
    by_run = collections.defaultdict(list)
    for at, cs in chars.items():
        for c in cs:
            by_run[at, c['mcs'], c['mcid']].append(c)
    tag = {'mcids': runs, 'kids': [{'mcids': r, 'kids': []} for r in kids]}
    heading = {'obj': '1 0', 'page': page, 'text': text}
    found = runheads.mark([heading], tops, {'1 0': digestrows.printing_runs(tag, by_run)})
    assert heading == {'obj': '1 0', 'page': page, 'text': text}  # nothing of the comparison reaches the digest's row
    return found.get('1 0')


def test_only_the_heading_printed_in_the_top_line_is_marked():
    body = glyphs(HEAD, 400, (None, 30))
    book_scan = scan(extra=body)
    assert marked(book_scan, [(44, None, 0)]) == 'likely'
    assert marked(book_scan, [(44, None, 30)]) is None  # the same words, further down
    assert marked(book_scan, [(44, None, 0), (44, None, 30)]) is None  # both places


def test_a_form_and_the_page_with_the_same_number_are_two_runs():
    in_form = scan(run=(81, 3), extra=glyphs(HEAD, 400, (None, 3)))
    assert marked(in_form, [(44, 81, 3)]) == 'likely' and marked(in_form, [(44, None, 3)]) is None
    on_page = scan(run=(None, 3), extra=glyphs(HEAD, 400, (81, 3)))
    assert marked(on_page, [(44, None, 3)]) == 'likely' and marked(on_page, [(44, 81, 3)]) is None
    two_forms = scan(run=(81, 3), extra=glyphs(HEAD, 400, (82, 3)))
    assert marked(two_forms, [(44, 82, 3)]) is None


def test_a_head_of_several_runs_is_marked_whoever_holds_them():
    book_scan = scan(split=True, extra=glyphs(' ', 30, (None, 9), x0=300))
    runs = [(44, None, i) for i in range(3)]
    assert marked(book_scan, runs) == 'likely'
    assert marked(book_scan, [], kids=[[r] for r in runs]) == 'likely'  # each in a tag of its own inside the heading
    assert marked(book_scan, [*runs, (44, None, 9)]) == 'likely'  # a run of spaces prints nothing
    assert marked(book_scan, [*runs, (44, None, 55)]) is None  # and one that prints text of the body


def test_what_is_not_certain_stays_without_a_mark():
    book_scan = scan(split=True)
    runs = [(44, None, i) for i in range(3)]
    assert marked(book_scan, []) is None
    assert marked(book_scan, [*runs, (44, None, 77)]) is None  # a run that the page doesn't have
    assert marked(book_scan, [*runs[:2], (45, None, 2)]) is None  # a part on another page
    assert marked(book_scan, [(45, None, i) for i in range(3)]) is None  # the same numbers on another page
    chars, tops = book_scan
    assert runheads.mark([{'obj': '1 0', 'page': 44, 'text': HEAD}], tops, {}) == {}
    assert runheads.mark([{'obj': '1 0', 'page': 44, 'text': HEAD}], tops) == {
        '1 0': 'likely'
    }  # compared by the caller


# ------------------------------------------------------------------ the prompt
def test_v21_changes_only_what_the_digest_says_of_captions_and_running_heads():
    old, new = (open(os.path.join(PROMPTS, f'workorder_v{n}.md'), encoding='utf-8').read() for n in (20, 21))
    a, b = old.split(), new.split()
    changes = [x for x in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if x[0] != 'equal']
    assert sum(j2 - j1 - (i2 - i1) for _op, i1, i2, j1, j2 in changes) == len(b) - len(a) > 0
    lines = [n for n, (x, y) in enumerate(zip(old.split('\n'), new.split('\n')), 1) if x != y]
    assert old.count('\n') == new.count('\n') and lines == [
        18
    ]  # the digest's fields: no rule and no part of the answer
    line = new.split('\n')[17]
    assert '`running_head`' in line and 'own `page`' in line and '`running_head`' not in old


def test_v21_is_loaded_and_sent_as_the_prompt(book, tmp_path):
    audit, runs = small_audit(book, tmp_path, 12), {}
    for number in (20, 21):
        folder = tmp_path / f'v{number}'
        folder.mkdir()
        prompt = os.path.join(PROMPTS, f'workorder_v{number}.md')
        r = decide(audit, folder, '--dry-run', '--prompt', prompt, DECIDE_SWEEP=folder / 'sweep.json')
        assert r.returncode == 0, r.stdout + r.stderr
        runs[number] = json.loads((folder / 'run.json').read_text(encoding='utf-8'))
    assert runs[21]['prompt_file'] == 'workorder_v21.md' and runs[20]['prompt_sha256'] != runs[21]['prompt_sha256']
    assert runs[20]['user_sha256'] == runs[21]['user_sha256']
