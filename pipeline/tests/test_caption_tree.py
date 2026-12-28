"""#227 (row 39): the level that the pipeline set for a caption is judged once more in the finished tag tree (lib/captionlevels.py, apply.py's
settle_caption_levels), and review.md says what the finished PDF has. Made-up books only: each tag carries its name in /T."""
import copy
import json
import re

import pikepdf
import pytest

import test_missed_h1
from lib import captionlevels, headlist, workorder_check
from review import core
from test_hyphens import PIPE, run
from test_table_kids import E, elems, make, row, table

ITS_PAGES = 6


def grid(page, name='NOTES', of='grid'):
    """A table on this page, with a caption."""
    return table(E('Caption', name, at=(page, 100, 72)), row(f'{of} a', 120, page), row(f'{of} b', 140, page), name=of)


def head(level, name, page, y=60, **keys):
    return E(level, name, at=(page, y, 72), **keys)


def later(level, last=ITS_PAGES):
    """Two headings further on whose words say which level the caption gets. What leads to them skips no level."""
    steps = [head(f'H{n}', f'Step {n}', last, 40 + 20 * n) for n in range(2, int(level[1]))]
    return [*steps, head(level, 'NOTES ', last, 200), head(level, 'NOTES  ', last, 220)]


class Result:
    """The finished PDF, its checks and its report."""

    def __init__(self, folder, order):
        self.order = order
        self.log = json.loads((folder / 'b.pdf.log.json').read_text())
        self.skipped = json.loads((folder / 'b.pdf.verify.json').read_text())['headings']['skipped_levels']
        self.report = (folder / 'review.md').read_text(encoding='utf-8')
        self.record = json.loads((folder / 'record.json').read_text())
        with pikepdf.open(folder / 'b.pdf') as pdf:
            self.types = {str(el.T): str(el.S)[1:] for el in elems(pdf.Root.StructTreeRoot) if '/T' in el}
            with pdf.open_outline() as outline:
                self.depth = dict(reversed([*self._depths(outline.root, 1)]))      # of alike titles the first: the caption

    def _depths(self, items, depth):
        for item in items:
            yield item.title, depth
            yield from self._depths(item.children, depth + 1)

    def listed(self):
        """The levels that review.md says the pipeline set."""
        return re.findall(r'"NOTES", (H\d) from the AI, now (H\d) like', self.report)

    def after(self):
        """What the table of retyped elements says the caption is now."""
        return re.findall(r'\| NOTES \| [^|]+ \| (\w+) \|', self.report)


def audited(tmp_path, tree, rolemap=None, pages=ITS_PAGES):
    src, folder = str(tmp_path / 'b.pdf'), tmp_path / 'run'
    folder.mkdir()
    at = make(src, tree, rolemap, pages=pages)
    run('audit.py', src, tmp_path / 'audit')
    return src, at, json.loads((tmp_path / 'audit' / 'digest.json').read_text())


def answer(at, level, kind='tables'):
    return {'pass': '2', 'kind': kind, 'outcome': 'done', 'kept': {'retype': [{'obj': at['NOTES'], 'type': level}]}}


def finish(tmp_path, src, order, changed):
    """apply.py (with its own check of the tag tree), verify.py and report.py."""
    folder = tmp_path / 'run'
    order = {'schema': 'workorder/0.2', 'source': {'file': 'b.pdf'}, **order}
    (folder / 'workorder.json').write_text(json.dumps(order))
    (folder / 'run.json').write_text(json.dumps({'model': 'test', 'more_passes': {'requests': 1, 'items': {'tables': 1}, 'caption_levels': changed}}))
    run('apply.py', src, folder / 'workorder.json', folder / 'b.pdf', env={'PYTHONPATH': PIPE})
    run('verify.py', src, folder / 'b.pdf')
    run('report.py', folder, tmp_path / 'audit', '--keep')
    result = Result(folder, order)
    assert not result.log['failed']
    return result


def aligned(tmp_path, tree, level, order=None, kind='tables', rolemap=None, group='grid', pages=ITS_PAGES):
    """The whole way from the audit: the AI gives the caption this level, align() sets the usual one where the digest shows no fault."""
    src, at, digest = audited(tmp_path, tree, rolemap, pages)
    wo = {**(order(at) if order else {}), 'flatten': [{'obj': at[group], 'why': 'a frame'}], 'retype': [{'obj': at['NOTES'], 'type': level}]}
    changed = captionlevels.align(digest, wo, [answer(at, level, kind)])
    return finish(tmp_path, src, wo, changed)


def set_before(tmp_path, tree, was, now, order=None, rolemap=None, group='grid', marked=True, pages=ITS_PAGES):
    """The same with a level that an order already has, whatever align() would say of it today."""
    src, at, _digest = audited(tmp_path, tree, rolemap, pages)
    mark = {'ai_level': was} if marked else {}
    wo = {**(order(at) if order else {}), 'flatten': [{'obj': at[group], 'why': 'a frame'}], 'retype': [{'obj': at['NOTES'], 'type': now, **mark}]}
    return finish(tmp_path, src, wo, [{'obj': at['NOTES'], 'page': 1, 'text': 'NOTES', 'was': was, 'now': now, 'same': 2}])


def went_back(result, was, now):
    """The caption has the AI's level in the PDF, in the bookmarks and in the report, and no level is skipped."""
    assert result.skipped == []
    assert result.types['NOTES'] == was
    assert result.listed() == [] and result.after() == [was]
    assert [(r['was'], r['now']) for r in result.log['caption_levels']['reverted']] == [(now, was)]
    assert result.log['caption_levels']['kept'] == [] and result.record['apply']['caption_levels'] == result.log['caption_levels']
    assert result.log['applied'][f'retype → {was}'] == 1 and f'retype → {now}' not in result.log['applied']


# ------------------------------------------------------------------ the four cases of the second check
def long_list():
    """A list that starts on PDF 2 and holds an H3 on PDF 3 and an H2 on PDF 4. Its caption comes last, on PDF 4."""
    items = [E('LI', f'item {n}', E('LBody', f'body {n}', *inside)) for n, inside in enumerate((
        [E('P', 'first', at=(2, 100, 72))], [head('H3', 'Inner', 3), E('P', 'second', at=(3, 100, 72))], [head('H2', 'Outer', 4), E('P', 'third', at=(4, 100, 72))]))]
    return [head('H1', 'Book', 1), head('H2', 'Part', 1, 80), E('L', 'grid', *items, E('Caption', 'NOTES', at=(4, 300, 72))), *later('H4')]


def test_the_caption_at_the_end_of_a_long_list(tmp_path):
    """The digest gives the list's first page only, so the pipeline sets no level."""
    result = aligned(tmp_path, long_list(), 'H3', kind='lists')
    assert result.types['NOTES'] == 'H3' and result.skipped == []
    assert result.listed() == [] and result.after() == ['H3']
    assert 'ai_level' not in result.order['retype'][0]


def test_the_caption_at_the_end_of_a_long_list_that_has_the_usual_level(tmp_path):
    went_back(set_before(tmp_path, long_list(), 'H3', 'H4'), 'H3', 'H4')


def test_headings_that_are_read_in_another_order_than_their_pages(tmp_path):
    """Pages 1, 1, 2, 1, then the caption on PDF 3: the H2 that is read last before it stands on an earlier page than the H3."""
    tree = [head('H1', 'Book', 1), head('H2', 'Part', 1, 80), head('H3', 'Chapter', 2), head('H2', 'Late', 1, 300), grid(3), *later('H4')]
    result = aligned(tmp_path, tree, 'H3')
    assert result.order['retype'][0]['type'] == 'H4'      # the digest shows no fault
    went_back(result, 'H3', 'H4')


def test_a_heading_whose_join_was_refused(tmp_path):
    tree = [head('H1', 'Book', 1), head('H2', 'Part', 1, 80), head('H3', 'Chapter', 2), E('Sect', 'apart', head('H2', 'Sub', 3)), grid(3), *later('H4')]
    result = aligned(tmp_path, tree, 'H3', lambda at: {'join': [{'obj': at['Sub'], 'into': at['Chapter']}]})
    assert result.order['retype'][0]['type'] == 'H4' and result.log['rejected']
    went_back(result, 'H3', 'H4')


ENTRIES = {'toc': {'item_styles': ['Entry'], 'pages': [2, 3]}}


def test_a_heading_before_the_caption_that_becomes_a_contents_entry(tmp_path):
    tree = [head('H1', 'Book', 1), head('H2', 'Part', 1, 80), head('Entry', 'Line', 2), grid(4), *later('H4')]
    result = aligned(tmp_path, tree, 'H3', lambda at: ENTRIES, rolemap={'Entry': 'H3'})
    assert result.order['retype'][0]['type'] == 'H4' and result.types['Line'] in ('TOCI', 'Reference')
    went_back(result, 'H3', 'H4')


def test_a_heading_after_the_caption_that_becomes_a_contents_entry(tmp_path):
    tree = [head('H1', 'Book', 1), head('H2', 'Part', 1, 80), grid(2), head('Entry', 'Line', 3), head('H4', 'Section', 4), head('H2', 'NOTES ', 6, 200), head('H2', 'NOTES  ', 6, 220)]
    result = aligned(tmp_path, tree, 'H3', lambda at: ENTRIES, rolemap={'Entry': 'H3'})
    assert result.order['retype'][0]['type'] == 'H2' and result.types['Line'] in ('TOCI', 'Reference')
    went_back(result, 'H3', 'H2')


# ------------------------------------------------------------------ what stays
def test_a_caption_that_fits_keeps_the_usual_level(tmp_path):
    """A list with a caption far before it doesn't stand in the way. The report names the caption's own page."""
    far = E('L', 'far', E('LI', 'one', E('LBody', 'one body', E('P', 'a line', at=(1, 300, 72)))), E('Caption', 'A list', at=(1, 280, 72)))
    tree = [head('H1', 'Book', 1), far, head('H2', 'Part', 2), head('H3', 'Chapter', 2, 80), grid(4), *later('H4')]
    order = {'flatten': [{'why': 'a frame'}]}
    src, at, digest = audited(tmp_path, tree)
    order = {'flatten': [{'obj': at[name], 'why': 'a frame'} for name in ('grid', 'far')], 'retype': [{'obj': at['NOTES'], 'type': 'H2'}, {'obj': at['A list'], 'type': 'H2'}]}
    changed = captionlevels.align(digest, order, [answer(at, 'H2')])
    assert order['retype'][0] == {'obj': at['NOTES'], 'type': 'H4', 'ai_level': 'H2'}
    result = finish(tmp_path, src, order, [{**row, 'page': 3} for row in changed])
    assert result.skipped == [] and result.types['NOTES'] == 'H4' and result.depth['NOTES'] == 4
    assert result.listed() == [('H2', 'H4')] and result.after() == ['H4']
    assert '- PDF 4: "NOTES", H2 from the AI, now H4' in result.report
    assert result.log['caption_levels'] == {'kept': [{'obj': at['NOTES'], 'page': 4, 'type': 'H4'}], 'reverted': []}


BETWEEN = [head('H1', 'Book', 1), head('H2', 'Part', 1, 80), grid(3), *later('H4')]


def test_the_bookmarks_follow_the_final_level(tmp_path):
    result = set_before(tmp_path, BETWEEN, 'H3', 'H4')
    went_back(result, 'H3', 'H4')
    assert result.depth['NOTES'] == 3


def test_the_level_beside_it_is_the_one_its_style_gets(tmp_path):
    """The style of the heading before the caption was an H3 in the file, and this order makes it an H2. The bookmarks are nested by the new levels too."""
    tree = [head('H1', 'Book', 1), head('Head_A', 'Part', 1, 80), grid(3), *later('H4')]
    result = set_before(tmp_path, tree, 'H3', 'H4', lambda at: {'rolemap': {'Head_A': 'H2'}}, rolemap={'Head_A': 'H3'})
    went_back(result, 'H3', 'H4')
    assert (result.depth['Part'], result.depth['NOTES']) == (2, 3)


def test_a_paragraph_that_this_run_made_is_no_heading_beside_it(tmp_path):
    """The file has a role map entry for P, and the order makes every P an H4: also those of the cells, before the caption. The subtitle after the caption
    stays a paragraph, so the caption skips no level."""
    below = table(row('a', 100), row('b', 120), E('Caption', 'NOTES', at=(1, 140, 72)))
    tree = [head('H1', 'Book', 1), below, E('Sect', 'apart', head('H1', 'Sub', 1, 200)), *later('H2')]
    order = {'rolemap': {'P': 'H4'}}
    result = set_before(tmp_path, tree, 'H3', 'H2', lambda at: {**order, 'join': [{'obj': at['Sub'], 'into': at['Book']}], 'headings_kept': [at['Book']]}, rolemap={'P': 'P'})
    assert [row['text'] for row in result.log['made_text']] == ['Sub'] and result.types['Sub'] == 'P'
    assert result.types['NOTES'] == 'H2' and result.skipped == [[1, 4]] and result.log['caption_levels']['reverted'] == []      # the title, then the first cell
    assert 'Sub' not in result.depth and result.depth['NOTES'] == 2


def test_a_heading_that_changes_after_the_bookmarks_were_made(tmp_path):
    """A person makes the heading before it an H1, which is carried out late. The level is judged again then, and the bookmarks are made again."""
    test_missed_h1.case(tmp_path, retype={'First Harbor': 'H2', 'Third Harbor': 'H3'}, page=3)
    src, out = tmp_path / 'b.pdf', tmp_path / 'out.pdf'
    order = json.loads((tmp_path / 'workorder.json').read_text())
    made, = json.loads((tmp_path / 'out.pdf.log.json').read_text())['missed_h1']
    assert (made['text'], made['to']) == ('Second Harbor', 'H2')
    order['retype'][1]['ai_level'] = 'H2'
    for choice, level in ((None, 3), ('H1', 2)):
        if choice:
            order['rule_headings'] = [{'id': made['obj'], 'step': 'missed_h1', 'obj': made['obj'], 'page': 2, 'text': made['text'], 'type': choice, 'by': 'Kim'}]
        (tmp_path / 'workorder.json').write_text(json.dumps(order))
        run('apply.py', src, tmp_path / 'workorder.json', out, '--role=intake')
        run('verify.py', src, out, '--role=intake')
        log = json.loads((tmp_path / 'out.pdf.log.json').read_text())
        assert not log['failed'] and [h['level'] for h in log['headings']][-1] == level
        assert [bool(log['caption_levels'][key]) for key in ('kept', 'reverted')] == [level == 3, level == 2]
        assert json.loads((tmp_path / 'out.pdf.verify.json').read_text())['headings']['skipped_levels'] == []
        with pikepdf.open(out) as pdf, pdf.open_outline() as outline:
            assert [item.title for item in outline.root[-1].children][-1:] == (['Third Harbor'] if choice else ['Second Harbor'])


def test_an_order_without_the_mark_is_carried_out_as_it_is(tmp_path):
    """One from before the mark, and one where a person approved the level or chose it."""
    result = set_before(tmp_path, BETWEEN, 'H3', 'H4', marked=False)
    assert result.types['NOTES'] == 'H4' and result.skipped == [[2, 4]]
    assert result.after() == ['H4'] and 'caption_levels' not in result.log


# ------------------------------------------------------------------ the rule by itself
@pytest.mark.parametrize('levels, given, back', [
    ([1, 2, 4], {2: 3}, [2]),                      # a skip before it
    ([2, 2, 4], {1: 3}, [1]),                      # a skip after it
    ([1, 2, 3, 4], {3: 2}, []),
    ([1, 4], {1: 3}, [1]),                         # one level was skipped, now two are
    ([1, 3], {1: 4}, []),                          # and the other way it got better
    ([4], {0: 2}, []),
    ([1, 4, 4], {1: 2, 2: 2}, [1, 2]),             # the second one fitted only beside the first
    ([1, 3, 4, 4, 4], {2: 2, 3: 2}, []),
    ([2, 3, 4, 5], {1: 2, 2: 2, 3: 2}, []),
    ([1, 3, 4, 5], {1: 2, 2: 2, 3: 2}, [1, 2, 3]),
    ([1, 2, 4], {}, []),
])
def test_which_captions_go_back(levels, given, back):
    assert sorted(captionlevels.taken_back(list(enumerate(levels)), given)) == back


# ------------------------------------------------------------------ a person's choice
CAPTION = '9 0'
AI = {'retype': [{'obj': CAPTION, 'type': 'H4', 'ai_level': 'H3'}]}
DIGEST = {'source': {'pages': 4}, 'elements': [{'obj': CAPTION, 'style': 'Caption', 'page': 3, 'text': 'NOTES'}]}


@pytest.mark.parametrize('decision, rows', [
    ({}, AI['retype']),
    ({'status': 'approved'}, [{'obj': CAPTION, 'type': 'H4'}]),
    ({'status': 'changed', 'value': 'H4'}, [{'obj': CAPTION, 'type': 'H4'}]),
    ({'status': 'changed', 'value': 'H2'}, [{'obj': CAPTION, 'type': 'H2'}]),
    ({'status': 'rejected'}, None),
], ids=['not reviewed', 'approved', 'the same level', 'another level', 'rejected'])
def test_a_level_that_a_person_approves_or_sets_is_never_taken_back(decision, rows):
    items = core.build_items(AI, DIGEST)
    reviewed = core.apply_decisions(AI, items, {f'retype:{CAPTION}': decision})
    assert reviewed.get('retype') == rows
    assert [captionlevels.set_here(row) for row in reviewed.get('retype') or []] == ([True] if not decision else [False] if rows else [])
    changes = core.diff(AI, reviewed)
    assert len(changes) == (1 if decision.get('value') == 'H2' or decision.get('status') == 'rejected' else 0)      # an approval is no change
    assert 'ai_level' not in json.dumps(changes) or decision.get('status') == 'rejected'


def test_a_group_of_lines_that_a_person_made_headings_wins(tmp_path):
    """The same level, chosen for many lines at once, beside an entry that still has the mark."""
    def group(at):
        line = {'obj': at['NOTES'], 'page': 3, 'text': 'NOTES', 'by': 'Kim', 'on': '2026-12-28'}
        return {'heading_groups': [{'id': 'g', 'level': 'H4', 'lines': [line]}]}
    result = set_before(tmp_path, BETWEEN, 'H3', 'H4', group)
    assert result.types['NOTES'] == 'H4' and 'caption_levels' not in result.log


def test_the_mark_passes_the_check_of_the_order():
    digest = {**DIGEST, 'headings': [], 'figures': [],'tables': [{'obj': '8 0', 'page': 3, 'caption': {'obj': CAPTION, 'text': 'NOTES'}}], 'styles': []}
    order = {'flatten': [{'obj': '8 0', 'why': 'a frame'}], **copy.deepcopy(AI)}
    assert workorder_check.check(order, digest, set(), set()) == []
    assert order['retype'] == AI['retype']


def test_an_answer_of_the_ai_can_not_set_the_mark():
    order = copy.deepcopy(AI)
    captionlevels.forget(order)
    assert order == {'retype': [{'obj': CAPTION, 'type': 'H4'}]}


BACK = {'caption_levels': {'kept': [], 'reverted': [{'obj': CAPTION, 'page': 3, 'was': 'H4', 'now': 'H3'}]},
        'headings': [headlist.entry(1, 'Part', 'H2', 'H2', '5 0'), headlist.entry(3, 'NOTES', 'H3', 'H3', CAPTION)]}


def test_a_reopened_review_says_which_level_the_result_has():
    items = core.build_items(AI, DIGEST)
    captionlevels.note_on_cards(items, BACK)
    captionlevels.note_on_cards(items, BACK)
    note, = items[0]['context']['notes']
    assert note == 'This heading is an H3 in the current result, because H4 skips a heading level there. It becomes an H4 only if you approve that level here.'
    captionlevels.note_on_cards(items, None)      # a result without a log


def test_a_reopened_review_warns_when_the_approved_level_skips_one():
    by_obj = {CAPTION: DIGEST['elements'][0]}
    basis = json.loads(json.dumps(headlist.basis(BACK, AI)))
    assert [h['level'] for h in headlist.after(basis, AI, by_obj, {})] == [2, 3]
    approved = {'retype': [{'obj': CAPTION, 'type': 'H4'}]}
    heads = headlist.after(basis, approved, by_obj, {})
    assert [h['level'] for h in heads] == [2, 4]
    assert 'A heading level is skipped here' in headlist.notes(heads)[f'retype:{CAPTION}'][0]['say']
