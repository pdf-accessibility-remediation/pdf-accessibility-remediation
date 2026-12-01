"""test_carryover.py: an earlier run's decisions carried onto a PDF edited by hand, by content (#105): lib/carryover.py.

    python -m pytest tests/test_carryover.py -q

Tiny hand-made PDFs (tests/test_tagdiff.py, tests/test_handedit.py), the edited one saved with its objects renumbered. No book
content; nothing is sent anywhere.
"""
import pytest
from lib import carryover
from test_tagdiff import page_pdf, BLOCKS, TABLE
from test_handedit import figures_pdf

def sides(tmp_path, base_kw=None, edited_kw=None, builder=page_pdf):
    b = carryover.read(builder(tmp_path / 'b.pdf', **(base_kw or {})))
    e = carryover.read(builder(tmp_path / 'e.pdf', **{'shuffle' if builder is figures_pdf else 'renumber': True, **(edited_kw or {})}))
    return b, e

def obj_of(side, role=None, text=None, fig=None):
    if fig is not None: return list(side['figs'])[fig]['obj'] if isinstance(side['figs'], list) else None
    return next(e['obj'] for e in side['els'] if e['role'] == role and (text is None or text in e['own'] or text in e['text']))

def test_a_text_element_is_found_again_after_its_object_numbers_changed(tmp_path):
    b, e = sides(tmp_path)
    ob, oe = obj_of(b, 'H2', 'river'), obj_of(e, 'H2', 'river')
    assert ob != oe
    wo, c = carryover.carry({'retype': [{'obj': ob, 'type': 'H3'}], 'rolemap': {'X': 'H3'}}, b, e, True)
    assert wo['retype'] == [{'obj': oe, 'type': 'H3'}] and wo['rolemap'] == {'X': 'H3'}
    assert c['items'][f'retype:{oe}']['how'] == 'text' and c['not_carried'] == []

def test_a_figure_is_found_by_its_image_and_a_changed_image_is_left_to_a_person(tmp_path):
    b, e = sides(tmp_path, edited_kw={'colors': (b'\x00\xff\x00', b'\xff\x00\x00')}, builder=figures_pdf)
    blue, red = b['figs'][0], b['figs'][1]
    wo, c = carryover.carry({'alt': [{'obj': blue['obj'], 'alt': 'blue'}, {'obj': red['obj'], 'alt': 'red'}]}, b, e, True)
    new_red = next(f['obj'] for f in e['figs'] if f['shas'] == red['shas'])
    assert wo['alt'] == [{'obj': new_red, 'alt': 'red'}] and c['items'][f'alt:{new_red}']['how'] == 'image'
    assert [n['obj'] for n in c['not_carried']] == [blue['obj']] and 'image' in c['not_carried'][0]['why']

def test_a_repeated_text_is_not_guessed(tmp_path):
    blocks = BLOCKS + [('P', 'The second paragraph follows it.')]
    b, e = sides(tmp_path, {'blocks': blocks}, {'blocks': blocks})
    wo, c = carryover.carry({'retype': [{'obj': obj_of(b, 'P', 'second'), 'type': 'H3'}]}, b, e, False)
    assert 'retype' not in wo and 'more than once' in c['not_carried'][0]['why']

def test_a_repeated_text_is_decided_by_its_page_only_when_the_pages_are_the_same(tmp_path):
    # the same text twice on one page: still two candidates on that page, so never carried even with the same page count
    blocks = BLOCKS + [('P', 'The second paragraph follows it.')]
    b, e = sides(tmp_path, {'blocks': blocks}, {'blocks': blocks})
    wo, c = carryover.carry({'retype': [{'obj': obj_of(b, 'P', 'second'), 'type': 'H3'}]}, b, e, True)
    assert 'retype' not in wo

def test_an_element_whose_text_was_edited_is_not_carried(tmp_path):
    b, e = sides(tmp_path, edited_kw={'blocks': [BLOCKS[0], ('P', 'A different opening sentence.')] + BLOCKS[2:]})
    wo, c = carryover.carry({'actual_text': [{'obj': obj_of(b, 'P', 'first'), 'text': 'x'}]}, b, e, True)
    assert 'actual_text' not in wo and 'reads the same' in c['not_carried'][0]['why']

def test_a_table_is_found_by_its_cells_and_by_its_place_when_a_cell_changed(tmp_path):
    b, e = sides(tmp_path, {'table': TABLE}, {'table': TABLE})
    wo, c = carryover.carry({'tables': [{'obj': obj_of(b, 'Table'), 'header_rows': 1}]}, b, e, True)
    assert wo['tables'][0]['obj'] == obj_of(e, 'Table') and c['items'][f'tables:{obj_of(e, "Table")}']['how'] == 'text'
    other = [row[:] for row in TABLE]; other[2] = [('TD', '1991', ''), ('TD', '99', '')]
    (tmp_path / 'x').mkdir()
    b, e = sides(tmp_path / 'x', {'table': TABLE}, {'table': other})
    wo, c = carryover.carry({'tables': [{'obj': obj_of(b, 'Table'), 'header_rows': 1}]}, b, e, True)
    assert c['items'][f'tables:{obj_of(e, "Table")}']['how'] == 'position'

def test_page_based_keys_are_carried_only_with_the_same_page_count(tmp_path):
    b, e = sides(tmp_path)
    wo, c = carryover.carry({'sections': {'toc_pages': [2]}, 'artifacts': {'text_rules': [{'label': 'x', 'pages': [1, 1]}]}}, b, e, True)
    assert wo['sections'] == {'toc_pages': [2]} and 'text_rules' in wo['artifacts'] and 'sections' in c['keys']
    wo, c = carryover.carry({'sections': {'toc_pages': [2]}, 'artifacts': {'text_rules': [{'label': 'x', 'pages': [1, 1]}]}}, b, e, False)
    assert 'sections' not in wo and 'artifacts' not in wo and {n['key'] for n in c['not_carried']} == {'sections', 'artifacts'}
    assert all('page count' in n['why'] for n in c['not_carried'])

def test_the_ocr_and_language_readings_and_the_notes_are_never_carried(tmp_path):
    b, e = sides(tmp_path)
    wo, c = carryover.carry({'ocr_words': {'1': 'x'}, 'page_readings': [1], 'language_parts': [1], 'deferrals': [1],
                             'notes_for_reviewer': 'n', 'document': {'title': 'T'}}, b, e, True)
    assert wo == {'document': {'title': 'T'}}

def test_two_decisions_on_tags_that_match_the_same_tag_keep_none(tmp_path):
    b, e = sides(tmp_path, {'table': TABLE}, {'table': TABLE})
    t = obj_of(b, 'Table')
    wo, c = carryover.carry({'tables': [{'obj': t, 'header_rows': 1}, {'obj': t, 'header_rows': 0}]}, b, e, True)
    assert len(wo['tables']) == 1 and 'same tag' in c['not_carried'][0]['why']

def test_what_the_checks_drop_is_listed_in_words(tmp_path):
    info = {'items': {'alt:9 0': {}}, 'keys': [], 'not_carried': []}
    carryover.apply_dropped(info, [{'where': 'alt', 'item': {'obj': '9 0', 'alt': 'x'}, 'why': 'unknown obj'}])
    assert info['items'] == {} and 'unknown obj' in info['not_carried'][0]['why'] and info['not_carried'][0]['label']

def test_the_files_are_picked_by_their_recorded_sha256(tmp_path):
    import json, hashlib, os
    P, C = tmp_path / 'p', tmp_path / 'c'; (P / 'reviews').mkdir(parents=True); (C / '_handedit').mkdir(parents=True)
    base = page_pdf(tmp_path / 'base.pdf'); child = page_pdf(C / '_handedit' / 'input.pdf', renumber=True)
    sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
    (P / 'reviews' / 'basis.json').write_text(json.dumps({'input': {'path': base, 'sha256': sha(base)}}))
    assert carryover.pick_files(str(P), str(C), {'source': {'sha256': sha(child)}}) == (base, child, None)
    assert carryover.pick_files(str(P), str(C), {'source': {'sha256': 'x'}})[2]
    (P / 'reviews' / 'basis.json').write_text(json.dumps({'input': {'path': base, 'sha256': 'changed'}}))
    assert 'no longer' in carryover.pick_files(str(P), str(C), {'source': {'sha256': sha(child)}})[2]

def test_decide_no_model_carries_by_content_only_for_an_edited_original(tmp_path):
    """decide.py --no-model end to end: the figure's alt follows its image to a new object number; the changed image is listed."""
    import json, hashlib, subprocess, sys, os
    from test_handedit import PIPE
    sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
    base = figures_pdf(tmp_path / 'orig.pdf'); R = tmp_path / 'child'; (R / '_handedit').mkdir(parents=True)
    child = figures_pdf(R / '_handedit' / 'input.pdf', colors=(b'\x00\xff\x00', b'\xff\x00\x00'), shuffle=True)
    b, e = carryover.read(base), carryover.read(child)
    blue, red = b['figs']; new_red = next(f['obj'] for f in e['figs'] if f['shas'] == red['shas'])
    P = tmp_path / 'parent'; (P / 'reviews').mkdir(parents=True)
    (P / 'reviews' / 'basis.json').write_text(json.dumps({'input': {'path': base, 'sha256': sha(base)}}))
    (P / 'record.json').write_text(json.dumps({'workorder': {'alt': [{'obj': blue['obj'], 'alt': 'blue'}, {'obj': red['obj'], 'alt': 'red'}],
                                                              'sections': {'toc_pages': [1]}}}))
    (R / '_handedit' / 'hand_edit.json').write_text(json.dumps({'parent': {'run': str(P)}, 'pages': [1, 1], 'base': 'original'}))
    A = tmp_path / 'audit'; A.mkdir()
    (A / 'digest.json').write_text(json.dumps({'source': {'file': 'e.pdf', 'sha256': sha(child), 'pages': 1}, 'elements': [], 'styles': [],
                                               'figures': [{'obj': f['obj'], 'page': 1} for f in e['figs']]}))
    r = subprocess.run([sys.executable, 'decide.py', str(A), str(R), '--no-model'], cwd=PIPE, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    wo, run = json.load(open(R / 'workorder.json')), json.load(open(R / 'run.json'))
    assert wo['alt'] == [{'obj': new_red, 'alt': 'red'}] and wo['sections'] == {'toc_pages': [1]}
    assert run['carried_from_parent'] == ['sections'] and run['carry']['items'] == {f'alt:{new_red}': {'how': 'image', 'page_before': 1, 'page': 1}}
    assert [n['obj'] for n in run['carry']['not_carried']] == [blue['obj']] and run['carry']['keys'] == []
    # the same edit brought back on the remediated result carries no object-based decision (their numbers are in the file already)
    h = json.load(open(R / '_handedit' / 'hand_edit.json')); h['base'] = 'output'
    (R / '_handedit' / 'hand_edit.json').write_text(json.dumps(h)); os.remove(R / 'workorder.json')
    assert subprocess.run([sys.executable, 'decide.py', str(A), str(R), '--no-model'], cwd=PIPE, capture_output=True).returncode == 0
    wo, run = json.load(open(R / 'workorder.json')), json.load(open(R / 'run.json'))
    assert 'alt' not in wo and 'carry' not in run
