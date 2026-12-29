"""#227 (row 39): the level that the pipeline set for a caption is judged once more in the finished tag tree (lib/captionlevels.py, apply.py's
settle_caption_levels), and review.md says what the finished PDF has. Made-up books only: each tag carries its name in /T."""

import copy
import json
import re
import shutil

import pikepdf
import pytest

import test_missed_h1
from lib import captionlevels, captionplaces, headlist, workorder_check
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
                self.depth = dict(reversed([*self._depths(outline.root, 1)]))  # of alike titles the first: the caption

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
    (folder / 'run.json').write_text(
        json.dumps({'model': 'test', 'more_passes': {'requests': 1, 'items': {'tables': 1}, 'caption_levels': changed}})
    )
    run('apply.py', src, folder / 'workorder.json', folder / 'b.pdf', env={'PYTHONPATH': PIPE})
    run('verify.py', src, folder / 'b.pdf')
    run('report.py', folder, tmp_path / 'audit', '--keep')
    result = Result(folder, order)
    assert not result.log['failed']
    return result


def aligned(tmp_path, tree, level, order=None, kind='tables', rolemap=None, group='grid', pages=ITS_PAGES):
    """The whole way from the audit: the AI gives the caption this level, align() sets the usual one where the digest shows no fault."""
    src, at, digest = audited(tmp_path, tree, rolemap, pages)
    wo = {
        **(order(at) if order else {}),
        'flatten': [{'obj': at[group], 'why': 'a frame'}],
        'retype': [{'obj': at['NOTES'], 'type': level}],
    }
    changed = captionlevels.align(digest, wo, [answer(at, level, kind)])
    return finish(tmp_path, src, wo, changed)


def set_before(tmp_path, tree, was, now, order=None, rolemap=None, group='grid', marked=True, pages=ITS_PAGES):
    """The same with a level that an order already has, whatever align() would say of it today."""
    src, at, _digest = audited(tmp_path, tree, rolemap, pages)
    mark = {'ai_level': was} if marked else {}
    wo = {
        **(order(at) if order else {}),
        'flatten': [{'obj': at[group], 'why': 'a frame'}],
        'retype': [{'obj': at['NOTES'], 'type': now, **mark}],
    }
    return finish(
        tmp_path, src, wo, [{'obj': at['NOTES'], 'page': 1, 'text': 'NOTES', 'was': was, 'now': now, 'same': 2}]
    )


def went_back(result, was, now):
    """The caption has the AI's level in the PDF, in the bookmarks and in the report, and no level is skipped."""
    assert result.skipped == []
    assert result.types['NOTES'] == was
    assert result.listed() == [] and result.after() == [was]
    assert [(r['was'], r['now']) for r in result.log['caption_levels']['reverted']] == [(now, was)]
    assert (
        result.log['caption_levels']['kept'] == []
        and result.record['apply']['caption_levels'] == result.log['caption_levels']
    )
    assert result.log['applied'][f'retype → {was}'] == 1 and f'retype → {now}' not in result.log['applied']


# ------------------------------------------------------------------ the four cases of the second check
def long_list():
    """A list that starts on PDF 2 and holds an H3 on PDF 3 and an H2 on PDF 4. Its caption comes last, on PDF 4."""
    items = [
        E('LI', f'item {n}', E('LBody', f'body {n}', *inside))
        for n, inside in enumerate(
            (
                [E('P', 'first', at=(2, 100, 72))],
                [head('H3', 'Inner', 3), E('P', 'second', at=(3, 100, 72))],
                [head('H2', 'Outer', 4), E('P', 'third', at=(4, 100, 72))],
            )
        )
    ]
    return [
        head('H1', 'Book', 1),
        head('H2', 'Part', 1, 80),
        E('L', 'grid', *items, E('Caption', 'NOTES', at=(4, 300, 72))),
        *later('H4'),
    ]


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
    tree = [
        head('H1', 'Book', 1),
        head('H2', 'Part', 1, 80),
        head('H3', 'Chapter', 2),
        head('H2', 'Late', 1, 300),
        grid(3),
        *later('H4'),
    ]
    result = aligned(tmp_path, tree, 'H3')
    assert result.order['retype'][0]['type'] == 'H4'  # the digest shows no fault
    went_back(result, 'H3', 'H4')


def test_a_heading_whose_join_was_refused(tmp_path):
    tree = [
        head('H1', 'Book', 1),
        head('H2', 'Part', 1, 80),
        head('H3', 'Chapter', 2),
        E('Sect', 'apart', head('H2', 'Sub', 3)),
        grid(3),
        *later('H4'),
    ]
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
    tree = [
        head('H1', 'Book', 1),
        head('H2', 'Part', 1, 80),
        grid(2),
        head('Entry', 'Line', 3),
        head('H4', 'Section', 4),
        head('H2', 'NOTES ', 6, 200),
        head('H2', 'NOTES  ', 6, 220),
    ]
    result = aligned(tmp_path, tree, 'H3', lambda at: ENTRIES, rolemap={'Entry': 'H3'})
    assert result.order['retype'][0]['type'] == 'H2' and result.types['Line'] in ('TOCI', 'Reference')
    went_back(result, 'H3', 'H2')


# ------------------------------------------------------------------ what stays
def test_a_caption_that_fits_keeps_the_usual_level(tmp_path):
    """A list with a caption far before it doesn't stand in the way. The report names the caption's own page."""
    far = E(
        'L',
        'far',
        E('LI', 'one', E('LBody', 'one body', E('P', 'a line', at=(1, 300, 72)))),
        E('Caption', 'A list', at=(1, 280, 72)),
    )
    tree = [head('H1', 'Book', 1), far, head('H2', 'Part', 2), head('H3', 'Chapter', 2, 80), grid(4), *later('H4')]
    order = {'flatten': [{'why': 'a frame'}]}
    src, at, digest = audited(tmp_path, tree)
    order = {
        'flatten': [{'obj': at[name], 'why': 'a frame'} for name in ('grid', 'far')],
        'retype': [{'obj': at['NOTES'], 'type': 'H2'}, {'obj': at['A list'], 'type': 'H2'}],
    }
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
    result = set_before(
        tmp_path,
        tree,
        'H3',
        'H2',
        lambda at: {**order, 'join': [{'obj': at['Sub'], 'into': at['Book']}], 'headings_kept': [at['Book']]},
        rolemap={'P': 'P'},
    )
    assert [row['text'] for row in result.log['made_text']] == ['Sub'] and result.types['Sub'] == 'P'
    assert (
        result.types['NOTES'] == 'H2' and result.skipped == [[1, 4]] and result.log['caption_levels']['reverted'] == []
    )  # the title, then the first cell
    assert 'Sub' not in result.depth and result.depth['NOTES'] == 2


def test_a_heading_that_changes_after_the_bookmarks_were_made(tmp_path):
    """A person makes the heading before it an H1, which is carried out late. The level is judged again then, and the bookmarks are made again."""
    test_missed_h1.case(tmp_path, retype={'First Harbor': 'H2', 'Third Harbor': 'H3'}, page=3)
    src, out = tmp_path / 'b.pdf', tmp_path / 'out.pdf'
    order = json.loads((tmp_path / 'workorder.json').read_text())
    (made,) = json.loads((tmp_path / 'out.pdf.log.json').read_text())['missed_h1']
    assert (made['text'], made['to']) == ('Second Harbor', 'H2')
    order['retype'][1]['ai_level'] = 'H2'
    for choice, level in ((None, 3), ('H1', 2)):
        if choice:
            order['rule_headings'] = [
                {
                    'id': made['obj'],
                    'step': 'missed_h1',
                    'obj': made['obj'],
                    'page': 2,
                    'text': made['text'],
                    'type': choice,
                    'by': 'Kim',
                }
            ]
        (tmp_path / 'workorder.json').write_text(json.dumps(order))
        run('apply.py', src, tmp_path / 'workorder.json', out, '--role=intake')
        run('verify.py', src, out, '--role=intake')
        log = json.loads((tmp_path / 'out.pdf.log.json').read_text())
        assert not log['failed'] and [h['level'] for h in log['headings']][-1] == level
        assert [bool(log['caption_levels'][key]) for key in ('kept', 'reverted')] == [level == 3, level == 2]
        assert json.loads((tmp_path / 'out.pdf.verify.json').read_text())['headings']['skipped_levels'] == []
        with pikepdf.open(out) as pdf, pdf.open_outline() as outline:
            assert [item.title for item in outline.root[-1].children][-1:] == (
                ['Third Harbor'] if choice else ['Second Harbor']
            )


def test_an_order_without_the_mark_is_carried_out_as_it_is(tmp_path):
    """One from before the mark, and one where a person approved the level or chose it."""
    result = set_before(tmp_path, BETWEEN, 'H3', 'H4', marked=False)
    assert result.types['NOTES'] == 'H4' and result.skipped == [[2, 4]]
    assert result.after() == ['H4'] and 'caption_levels' not in result.log


# ------------------------------------------------------------------ a file whose role map gives a standard tag another meaning
CHAPTERS = [head('H1', 'Book', 1), head('H2', 'Part', 1, 80), head('H3', 'Chapter', 2)]
SAME_WORDS = [head('Head_C', 'NOTES ', 6, 200), head('Head_C', 'NOTES  ', 6, 220)]


@pytest.mark.parametrize('meaning', ['H5', 'P'])
@pytest.mark.parametrize('marked', [True, False], ids=['set by the pipeline', 'approved by a person'])
def test_the_role_map_of_the_file_does_not_change_the_level_of_a_caption(tmp_path, meaning, marked):
    """The file says that its own H4 tags are something else. The caption's H4 is this order's, like that of the headings with the same words."""
    tree = [*CHAPTERS, grid(3), *SAME_WORDS, head('H4', 'Its own', 6, 240)]
    styles, rolemap = {'rolemap': {'Head_C': 'H4'}}, {'Head_C': 'H3', 'H4': meaning}
    if marked:
        result = aligned(tmp_path, tree, 'H3', lambda at: styles, rolemap=rolemap)
        assert result.order['retype'][0]['ai_level'] == 'H3' and result.listed() == [('H3', 'H4')]
        assert result.log['caption_levels']['reverted'] == []
    else:
        result = set_before(tmp_path, tree, 'H3', 'H4', lambda at: styles, rolemap=rolemap, marked=False)
    assert result.types['NOTES'] == 'H4' and result.after() == ['H4'] and result.skipped == []
    assert result.types['Its own'] == meaning
    assert result.depth['NOTES'] == 4 and [
        row['level'] for row in result.log['headings'] if row['text'] == 'NOTES'
    ] == [4, 4, 4]


@pytest.mark.parametrize('meaning', ['H5', 'P'])
def test_a_caption_that_skips_a_level_goes_back_in_such_a_file_too(tmp_path, meaning):
    tree = [*CHAPTERS[:2], grid(3), *CHAPTERS[2:], *SAME_WORDS]
    result = set_before(
        tmp_path,
        tree,
        'H3',
        'H4',
        lambda at: {'rolemap': {'Head_C': 'H4'}},
        rolemap={'Head_C': 'H3', 'H4': meaning, 'H3': 'P'},
    )
    went_back(result, 'H3', 'H4')
    assert result.depth['NOTES'] == 3


NESTED = [head('H1', 'Book', 1), head('Head_A', 'Part', 1, 80), head('Head_B', 'Section', 2)]


@pytest.mark.parametrize('meaning', ['P', 'H3'])
def test_the_bookmarks_have_the_levels_of_the_finished_tags(tmp_path, meaning):
    src, _at, _digest = audited(tmp_path, NESTED, {'Head_A': 'H3', 'Head_B': 'H4', 'H2': meaning})
    result = finish(tmp_path, src, {'rolemap': {'Head_A': 'H2', 'Head_B': 'H3'}}, [])
    assert [row['level'] for row in result.log['headings']] == [1, 2, 3] and result.skipped == []
    assert result.depth == {'Book': 1, 'Part': 2, 'Section': 3}


def test_the_bookmarks_of_the_file_stay_as_they_are(tmp_path):
    src, _at, _digest = audited(tmp_path, NESTED, {'Head_A': 'H3', 'Head_B': 'H4', 'H2': 'P'})
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        with pdf.open_outline() as outline:
            outline.root.append(pikepdf.OutlineItem('Its own bookmark', 1))
        pdf.save(src)
    result = finish(tmp_path, src, {'rolemap': {'Head_A': 'H2', 'Head_B': 'H3'}}, [])
    assert result.depth == {'Its own bookmark': 1} and result.log['bookmarks']['built'] is False


def test_the_new_level_of_a_standard_heading_is_the_one_it_gets(tmp_path):
    """The file says that H2 is an H4 and that H3 is a paragraph. The order makes every H2 an H3."""
    src, _at, _digest = audited(
        tmp_path, [head('H1', 'Book', 1), head('H2', 'Part', 1, 80), head('H3', 'Its own', 2)], {'H2': 'H4', 'H3': 'P'}
    )
    result = finish(tmp_path, src, {'rolemap': {'H2': 'H3'}}, [])
    assert (result.types['Part'], result.types['Its own']) == ('H3', 'P') and result.depth == {'Book': 1, 'Part': 2}


@pytest.mark.parametrize('meaning, ends_as', [('P', 'P'), ('H3', 'H3')])
def test_a_style_that_the_order_does_not_name_keeps_its_meaning(tmp_path, meaning, ends_as):
    """The file maps the style to H2, and says that H2 is something else. Head_A becomes an H2 by the order, so its own way ends there."""
    tree = [
        head('H1', 'Book', 1),
        head('Head_A', 'Part', 1, 80),
        head('Style_X', 'Line', 2),
        head('Style_Y', 'Other', 3),
    ]
    src, _at, _digest = audited(tmp_path, tree, {'Head_A': 'H3', 'Style_X': 'H2', 'Style_Y': 'Head_A', 'H2': meaning})
    result = finish(tmp_path, src, {'rolemap': {'Head_A': 'H2'}}, [])
    with pikepdf.open(tmp_path / 'run' / 'b.pdf') as pdf:
        roles = {str(key)[1:]: str(value)[1:] for key, value in pdf.Root.StructTreeRoot.RoleMap.items()}
    assert (roles['Head_A'], roles['Style_X'], 'H2' in roles) == ('H2', ends_as, False)
    assert [(row['text'], row['level']) for row in result.log['headings'] if row['text'] == 'Line'] == (
        [('Line', 3)] if ends_as == 'H3' else []
    )
    assert result.depth.get('Line') == (3 if ends_as == 'H3' else None) and result.depth['Part'] == 2


def test_a_caption_style_that_the_file_calls_a_paragraph(tmp_path):
    """The style leads to Caption, and the file says that a Caption is a paragraph. At an end of its table it stays a caption, as the tag Caption itself does."""
    tree = [
        *CHAPTERS[:2],
        table(E('Label', 'Top', at=(2, 100, 72)), row('a', 120, 2), row('b', 140, 2), name='own'),
        E('Label', 'Alone', at=(3, 100, 72)),
    ]
    src, _at, _digest = audited(tmp_path, tree, {'Label': 'Caption', 'Caption': 'P'})
    result = finish(tmp_path, src, {}, [])
    with pikepdf.open(tmp_path / 'run' / 'b.pdf') as pdf:
        assert str(pdf.Root.StructTreeRoot.RoleMap.Label) == '/P'
    assert result.types['Top'] == 'Caption' and result.types['Alone'] in ('Label', 'P')
    assert not (result.log.get('table_kids') or {}).get('found')


def test_the_second_caption_of_a_table_is_a_heading_like_any_other(tmp_path):
    """The file maps every Caption to H3. A table keeps the first one of its two. The other one is an H3, has a bookmark, and is the heading before the next caption."""
    two = table(
        E('Caption', 'Top', at=(2, 100, 72)),
        row('a', 120, 2),
        row('b', 140, 2),
        E('Caption', 'Bottom', at=(2, 160, 72)),
        name='two',
    )
    result = set_before(tmp_path, [*CHAPTERS[:2], two, grid(3), *later('H4')], 'H2', 'H4', rolemap={'Caption': 'H3'})
    assert (result.types['Top'], result.types['Bottom'], result.types['NOTES']) == ('Caption', 'H3', 'H4')
    assert result.log['caption_levels']['reverted'] == [] and result.skipped == []
    assert 'Top' not in result.depth and (result.depth['Bottom'], result.depth['NOTES']) == (3, 4)


def test_the_report_has_the_final_type_of_every_tag(tmp_path):
    """A tag that the order makes a paragraph, and that is a contents entry in the end."""
    tree = [*CHAPTERS, head('Entry', 'Line', 4)]
    src, at, _digest = audited(tmp_path, tree, {'Entry': 'H3'})
    result = finish(
        tmp_path,
        src,
        {
            'retype': [{'obj': at['Line'], 'type': 'P'}, {'obj': at['Chapter'], 'type': 'H2'}],
            'toc': {'item_styles': ['P'], 'pages': [4, 4]},
        },
        [],
    )
    says = dict(re.findall(r'\| (Line|Chapter) \| [^|]+ \| (\w+) \|', result.report))
    assert says == {name: result.types[name] for name in ('Line', 'Chapter')} and says['Line'] != 'P'


# ------------------------------------------------------------------ where the caption stands
def far_caption(tmp_path, order=None):
    """A list that starts on PDF 20 and ends on PDF 22 with its caption. The book has so many captions that the digest lists none of them by itself."""
    many = [
        E(
            'L',
            f'list {n}',
            E('LI', f'item {n}', E('LBody', f'body {n}', E('P', f'line {n}', at=(1 + n // 4, 100 + 80 * (n % 4), 72)))),
            E('Caption', f'Label {n}', at=(1 + n // 4, 140 + 80 * (n % 4), 72)),
        )
        for n in range(31)
    ]
    items = [
        E('LI', f'far item {page}', E('LBody', f'far body {page}', E('P', f'far line {page}', at=(page, 100, 72))))
        for page in (20, 21, 22)
    ]
    far = E('L', 'grid', *items, E('Caption', 'Notes', at=(22, 300, 72)))
    src, at, digest = audited(tmp_path, [head('H1', 'Book', 1, 40), head('H2', 'Part', 1, 60), *many, far], pages=24)
    assert at['Notes'] not in [row['obj'] for row in digest['elements']]
    assert [row['page'] for row in digest['lists'] if row['obj'] == at['grid']] == [20]
    return src, at, {'flatten': [{'obj': at['grid'], 'why': 'a frame'}], 'retype': [{'obj': at['Notes'], 'type': 'H3'}]}


def older_audit(folder):
    """The audit as it was before it kept the place of a caption."""
    path = folder / 'fulltext.json'
    kept = json.loads(path.read_text())
    assert kept.pop('captions')
    path.write_text(json.dumps(kept))


@pytest.mark.parametrize('older', [False, True], ids=['this audit', 'an older one'])
def test_the_report_names_the_page_of_a_caption_far_from_the_start_of_its_list(tmp_path, older):
    src, _at, order = far_caption(tmp_path)
    if older:
        older_audit(tmp_path / 'audit')
    result = finish(tmp_path, src, order, [])
    assert re.findall(r'\| ([^|]+) \| Notes \| ([^|]+) \| (\w+) \|', result.report) == [('PDF 22', 'Caption', 'H3')]


def test_the_card_shows_the_page_of_a_caption_far_from_the_start_of_its_list(tmp_path):
    src, at, order = far_caption(tmp_path)
    folder = tmp_path / 'review'
    shutil.copytree(tmp_path / 'audit', folder / '_audit')
    kept = (folder / '_audit' / 'digest.json').read_bytes()
    (folder / 'workorder.ai.json').write_text(
        json.dumps({'schema': 'workorder/0.2', 'source': {'file': 'b.pdf'}, **order})
    )
    core.prepare(str(folder), src)
    (card,) = [
        item
        for item in json.loads((folder / 'review_items.json').read_text())['items']
        if item['id'] == f'retype:{at["Notes"]}'
    ]
    assert (card['page'], card['label'], card['before']) == (22, 'Notes', 'Caption')
    assert card['images'] == [f'review_pages/page_{page:03d}.png' for page in (21, 22, 23)]
    assert (folder / '_audit' / 'digest.json').read_bytes() == kept


@pytest.mark.parametrize('key', ['lists', 'lists_not_shown', 'tables', 'tables_not_shown'])
def test_the_place_of_a_caption_for_every_kind_of_group(key):
    digest = {'source': {'pages': 30}, key: [{'obj': '8 0', 'page': 20, 'caption': {'obj': CAPTION, 'text': 'Notes'}}]}
    before = copy.deepcopy(digest)
    kept, finished = (
        {'captions': {CAPTION: {'page': 22, 'text': 'Notes', 'style': 'Label'}}},
        {'headings': [headlist.entry(23, 'Notes', 'H3', 'H3', CAPTION)]},
    )
    for fulltext, log, page, style in (
        (kept, finished, 22, 'Label'),
        ({}, finished, 23, 'Caption'),
        (None, None, 20, 'Caption'),
    ):
        (item,) = core.build_items(
            {'retype': [{'obj': CAPTION, 'type': 'H3'}]}, captionplaces.with_places(digest, fulltext, log)
        )
        assert (item['page'], item['label'], item['before']) == (page, 'Notes', style)
    assert digest == before


# ------------------------------------------------------------------ the rule by itself
@pytest.mark.parametrize(
    'levels, given, back',
    [
        ([1, 2, 4], {2: 3}, [2]),  # a skip before it
        ([2, 2, 4], {1: 3}, [1]),  # a skip after it
        ([1, 2, 3, 4], {3: 2}, []),
        ([1, 4], {1: 3}, [1]),  # one level was skipped, now two are
        ([1, 3], {1: 4}, []),  # and the other way it got better
        ([4], {0: 2}, []),
        ([1, 4, 4], {1: 2, 2: 2}, [1, 2]),  # the second one fitted only beside the first
        ([1, 3, 4, 4, 4], {2: 2, 3: 2}, []),
        ([2, 3, 4, 5], {1: 2, 2: 2, 3: 2}, []),
        ([1, 3, 4, 5], {1: 2, 2: 2, 3: 2}, [1, 2, 3]),
        ([1, 2, 4], {}, []),
    ],
)
def test_which_captions_go_back(levels, given, back):
    assert sorted(captionlevels.taken_back(list(enumerate(levels)), given)) == back


# ------------------------------------------------------------------ a person's choice
CAPTION = '9 0'
AI = {'retype': [{'obj': CAPTION, 'type': 'H4', 'ai_level': 'H3'}]}
DIGEST = {'source': {'pages': 4}, 'elements': [{'obj': CAPTION, 'style': 'Caption', 'page': 3, 'text': 'NOTES'}]}


@pytest.mark.parametrize(
    'decision, rows',
    [
        ({}, AI['retype']),
        ({'status': 'approved'}, [{'obj': CAPTION, 'type': 'H4'}]),
        ({'status': 'changed', 'value': 'H4'}, [{'obj': CAPTION, 'type': 'H4'}]),
        ({'status': 'changed', 'value': 'H2'}, [{'obj': CAPTION, 'type': 'H2'}]),
        ({'status': 'rejected'}, None),
    ],
    ids=['not reviewed', 'approved', 'the same level', 'another level', 'rejected'],
)
def test_a_level_that_a_person_approves_or_sets_is_never_taken_back(decision, rows):
    items = core.build_items(AI, DIGEST)
    reviewed = core.apply_decisions(AI, items, {f'retype:{CAPTION}': decision})
    assert reviewed.get('retype') == rows
    assert [captionlevels.set_here(row) for row in reviewed.get('retype') or []] == (
        [True] if not decision else [False] if rows else []
    )
    changes = core.diff(AI, reviewed)
    assert len(changes) == (
        1 if decision.get('value') == 'H2' or decision.get('status') == 'rejected' else 0
    )  # an approval is no change
    assert 'ai_level' not in json.dumps(changes) or decision.get('status') == 'rejected'


def test_a_group_of_lines_that_a_person_made_headings_wins(tmp_path):
    """The same level, chosen for many lines at once, beside an entry that still has the mark."""

    def group(at):
        line = {'obj': at['NOTES'], 'page': 3, 'text': 'NOTES', 'by': 'Kim', 'on': '2026-12-28'}
        return {'heading_groups': [{'id': 'g', 'level': 'H4', 'lines': [line]}]}

    result = set_before(tmp_path, BETWEEN, 'H3', 'H4', group)
    assert result.types['NOTES'] == 'H4' and 'caption_levels' not in result.log


def test_the_mark_passes_the_check_of_the_order():
    digest = {
        **DIGEST,
        'headings': [],
        'figures': [],
        'tables': [{'obj': '8 0', 'page': 3, 'caption': {'obj': CAPTION, 'text': 'NOTES'}}],
        'styles': [],
    }
    order = {'flatten': [{'obj': '8 0', 'why': 'a frame'}], **copy.deepcopy(AI)}
    assert workorder_check.check(order, digest, set(), set()) == []
    assert order['retype'] == AI['retype']


def test_an_answer_of_the_ai_can_not_set_the_mark():
    order = copy.deepcopy(AI)
    captionlevels.forget(order)
    assert order == {'retype': [{'obj': CAPTION, 'type': 'H4'}]}


BACK = {
    'caption_levels': {'kept': [], 'reverted': [{'obj': CAPTION, 'page': 3, 'was': 'H4', 'now': 'H3'}]},
    'headings': [headlist.entry(1, 'Part', 'H2', 'H2', '5 0'), headlist.entry(3, 'NOTES', 'H3', 'H3', CAPTION)],
}


def test_a_reopened_review_says_which_level_the_result_has():
    items = core.build_items(AI, DIGEST)
    captionlevels.note_on_cards(items, BACK)
    captionlevels.note_on_cards(items, BACK)
    (note,) = items[0]['context']['notes']
    assert (
        note
        == 'This heading is an H3 in the current result, because H4 skips a heading level there. It becomes an H4 only if you approve that level here.'
    )
    captionlevels.note_on_cards(items, None)  # a result without a log


def test_a_reopened_review_warns_when_the_approved_level_skips_one():
    by_obj = {CAPTION: DIGEST['elements'][0]}
    basis = json.loads(json.dumps(headlist.basis(BACK, AI)))
    assert [h['level'] for h in headlist.after(basis, AI, by_obj, {})] == [2, 3]
    approved = {'retype': [{'obj': CAPTION, 'type': 'H4'}]}
    heads = headlist.after(basis, approved, by_obj, {})
    assert [h['level'] for h in heads] == [2, 4]
    assert 'A heading level is skipped here' in headlist.notes(heads)[f'retype:{CAPTION}'][0]['say']
