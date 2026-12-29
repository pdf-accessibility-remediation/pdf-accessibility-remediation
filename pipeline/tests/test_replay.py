"""test_replay.py: saved AI answers used again (lib/replay.py, lib/replayevidence.py; docs/batch-runs.md, docs/testing.md).

    python -m pytest tests/test_replay.py -q

Synthetic records, audits and a three-figure PDF; no book content and no model. The whole-pipeline tests run run_api.sh with
every urlopen call written to a file (the witness): an AI request would show there as a POST.
- What a saved bundle refuses in both modes: another book, another intake, a swapped or altered file, missing metadata.
- exact: anything the AI was shown that differs is named and stops the run. compare: each answer is used, left out or
  missing, with its reason, and the result never reads as an exact replay.
- A review's decisions, approval and release state never enter a bundle.
"""

import copy, hashlib, json, os, shutil, subprocess, sys
from pathlib import Path
import pikepdf, pytest
from PIL import Image

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, 'tests'), os.path.join(HERE, 'tools')]
from lib import figpasses as F, replay as RP, replayevidence as EV
from test_figure_requests_run import env, figures_pdf


@pytest.fixture(autouse=True)
def no_inherited_settings(monkeypatch):
    for k in ('REPLAY_MODE', 'REPLAY_REQUIRED', 'LANG_REPLY', 'PAGES_REPLY', 'PAGE_READS', 'LANG_TAGS', *RP.OPTIONS):
        monkeypatch.delenv(k, raising=False)


def load(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def dump(p, d):
    Path(p).write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')


def picture(p, colour):
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', (8, 6), colour).save(p)


def audit(folder, book='a'):
    """Two figures, one OCR word sheet, a Hawaiian page (2) and a CJK page (5)."""
    A = Path(folder)
    for name, c in (
        ('figures/x.png', 'red'),
        ('figures/y.png', 'blue'),
        ('ocr_words/s.png', 'white'),
        ('page_reads/2.png', 'green'),
        ('page_reads/5.png', 'grey'),
    ):
        picture(A / name, c)
    dump(
        A / 'digest.json',
        {
            'source': {'file': f'{book}.pdf', 'sha256': book, 'pages': 6},
            'document': {'title': 'T'},
            'figures': [
                {'obj': '1 0', 'page': 1, 'image': 'figures/x.png', 'next': {'text': 'Figure 1.'}},
                {'obj': '2 0', 'page': 3, 'image': 'figures/y.png'},
            ],
            'ocr_word_sheets': [{'ids': ['w1', 'w9'], 'image': 'ocr_words/s.png'}],
            'headings': [{'obj': '7 0', 'page': 1, 'text': 'One'}, {'obj': '8 0', 'page': 4, 'text': 'Two'}],
            'page_map': ['1|i|One', '2|ii|x'],
            'pdfua_check': {'tool': 'veraPDF 1.30.3', 'rules': [{'rule': '7.3-1', 'objs': ['1 0']}, {'rule': '7.1-3'}]},
        },
    )
    dump(
        A / 'lang_candidates.json',
        {'places': [], 'words': {}, 'reading': {'asked': ['grow', 'join']}, 'stats': {'places': 0}},
    )
    dump(A / 'fulltext.json', {'reading_order': ['a', 'b']})
    dump(
        A / 'page_reads.json',
        {
            'rule': 'normal',
            'pages': [
                {'page': 2, 'kind': 'haw', 'image': 'page_reads/2.png'},
                {'page': 5, 'kind': 'cjk', 'image': 'page_reads/5.png'},
            ],
        },
    )
    return A


def record(A, src, pages=(2, 5), **more):
    """A finished run's record of that audit, with its page readings."""
    h = RP.sha(src)
    t = {x[0]: x for x in RP.selection(A)['targets']}
    rows = [{'page': p, 'kind': t[p][1], 'finish': 'stop', 'image_sha256': t[p][2][:16]} for p in pages]
    rec = {
        'raw_reply': '```json\n{"alt": []}\n```',
        'document': {'file': 'a.pdf', 'sha256': h},
        'run': {'model': 'm', 'temperature': 0, 'source': {'sha256': h}},
        'workorder': {'page_readings': [{'page': p, 'kind': t[p][1], 'text': f'page {p} text'} for p in pages]},
        'page_reads': {'pages': rows, 'input_sha256': h, 'cost_usd': 0.2},
        'ai_outcome': {'pages': {'why': 'done'}},
        'validation_dropped': [],
        **more,
    }
    rec['saved_steps'] = RP.seal(rec, A)
    return rec


@pytest.fixture
def saved(tmp_path):
    """(reply, source, audit folder, run folder) of one sealed and exported run."""
    src = tmp_path / 'a.pdf'
    src.write_bytes(b'pdf a')
    A = audit(tmp_path / 'audit')
    R = tmp_path / 'run'
    R.mkdir()
    reply = tmp_path / 'a.txt'
    RP.export(record(A, src), reply)
    dump(R / 'workorder.json', {})
    return reply, src, A, R


def use(saved, monkeypatch, mode=None):
    """What run_api.sh does before the work order: settings, then verify. Returns the plan."""
    reply, src, A, R = saved
    if mode:
        monkeypatch.setenv('REPLAY_MODE', mode)
    for k, v in RP.settings(str(reply), src, R):
        if v:
            monkeypatch.setenv(k, v)
        else:
            monkeypatch.delenv(k, raising=False)
    RP.verify(str(reply), src, A, R)
    return RP.plan(R)


def refuses(saved, monkeypatch, why, mode=None):
    with pytest.raises((ValueError, KeyError, OSError)) as e:
        use(saved, monkeypatch, mode)
    assert why in str(e.value), str(e.value)


# ------------------------------------------------------------------ both modes: the bundle itself
BOTH = pytest.mark.parametrize('mode', ['exact', 'compare'])


@BOTH
def test_an_unchanged_audit_uses_every_answer(saved, monkeypatch, mode):
    p = use(saved, monkeypatch, mode)
    assert (
        p['lineage'] == 'sealed'
        and p['changes'] == {}
        and p['images'] == {}
        and {u['status'] for u in p['pages'].values()} == {'same'}
    )
    RP.restore_pages(os.environ['PAGES_REPLY'], saved[3])
    assert [x['text'] for x in load(saved[3] / 'workorder.json')['page_readings']] == ['page 2 text', 'page 5 text']
    run = load(saved[3] / 'page_reads_run.json')
    assert run['cost_usd'] == 0 and run['original_cost_usd'] == 0.2


def test_the_pages_a_section_skips_are_no_change_in_the_evidence(saved, monkeypatch):
    """#227: today's audit also records which pages each section holds. An answer saved before that is still used as it is."""
    A = saved[2]
    order = [{'id': '4 0', 'first': 2, 'last': 9}, 'b']

    def evidence(es):
        dump(A / 'fulltext.json', {'reading_order': es})
        return EV.audit(A)['fulltext']

    old = evidence(order)
    assert (
        evidence([{**order[0], 'ranges': [[2, 3], [7, 9]]}, 'b']) == old
        and evidence([{**order[0], 'last': 8}, 'b']) != old
    )


def test_the_places_of_captions_are_no_change_in_the_evidence(saved):
    """#227: today's audit also records where each caption of a table or list stands, for the review page. An answer saved before that is still used as it is."""
    folder = saved[2]

    def evidence(text):
        dump(folder / 'fulltext.json', text)
        return EV.audit(folder)['fulltext']

    old = evidence({'reading_order': ['a']})
    assert evidence({'reading_order': ['a'], 'captions': {}}) == old
    assert (
        evidence({'reading_order': ['a'], 'captions': {'9 0': {'page': 22, 'text': 'Notes', 'style': 'Caption'}}})
        == old
    )
    assert evidence({'reading_order': ['b'], 'captions': {}}) != old


@BOTH
@pytest.mark.parametrize('part', ['reply', 'pages'])
def test_a_swap_with_another_book_of_the_same_length_is_refused(saved, tmp_path, monkeypatch, mode, part):
    src2 = tmp_path / 'b.pdf'
    src2.write_bytes(b'pdf b')
    other = tmp_path / 'b.txt'
    rec = record(audit(tmp_path / 'audit_b', 'b'), src2)
    rec['raw_reply'] = rec['raw_reply'].replace('alt', 'toc')
    for x in rec['workorder']['page_readings']:
        x['text'] = x['text'].replace('text', 'txet')
    rec['saved_steps']['evidence'] = RP.evidence(rec)
    RP.export(rec, other)
    a, b = (saved[0], other) if part == 'reply' else (Path(f'{saved[0]}.pages.json'), Path(f'{other}.pages.json'))
    if part == 'reply':
        assert a.stat().st_size == b.stat().st_size
    shutil.copyfile(b, a)
    refuses(saved, monkeypatch, 'wrong work order' if part == 'reply' else 'switched reply', mode)


@BOTH
def test_another_original_or_another_intake_is_refused(saved, monkeypatch, tmp_path, mode):
    reply, src, A, R = saved
    other = tmp_path / 'other.pdf'
    other.write_bytes(b'pdf x')
    refuses((reply, other, A, R), monkeypatch, 'wrong original PDF', mode)
    with pytest.raises(ValueError, match='wrong pipeline input'):
        RP.verify(str(reply), other, A, R)


@BOTH
def test_altered_metadata_and_missing_files_are_refused(saved, monkeypatch, mode):
    meta = Path(f'{saved[0]}.meta.json')
    good = meta.read_text()
    d = json.loads(good)
    d['saved_steps']['selection']['targets'].pop()
    dump(meta, d)
    refuses(saved, monkeypatch, 'damaged metadata', mode)
    meta.write_text(good.replace('"model"', '"model": "n", "model"', 1))
    refuses(saved, monkeypatch, 'duplicate JSON field', mode)
    meta.write_text(good)
    Path(f'{saved[0]}.pages.json').unlink()
    refuses(saved, monkeypatch, 'missing, extra or switched', mode)


def test_missing_metadata_is_refused_where_a_bundle_is_expected(saved, monkeypatch):
    os.remove(f'{saved[0]}.meta.json')
    refuses(saved, monkeypatch, 'sidecar without declaration')
    os.remove(f'{saved[0]}.pages.json')
    monkeypatch.setenv('REPLAY_REQUIRED', '1')
    refuses(saved, monkeypatch, 'missing bundle metadata')
    monkeypatch.delenv('REPLAY_REQUIRED')
    assert use(saved, monkeypatch)['lineage'] == 'manual'  # a hand-written reply still works, named as one


def test_an_unknown_mode_is_refused(saved, monkeypatch):
    refuses(saved, monkeypatch, 'REPLAY_MODE is exact or compare', 'fast')


def test_another_steps_file_from_the_environment_is_refused(saved, monkeypatch):
    for k in ('LANG_REPLY', 'PAGES_REPLY'):
        monkeypatch.setenv(k, '/elsewhere.json')
        refuses(saved, monkeypatch, 'conflicting ' + k)
        monkeypatch.delenv(k)


def test_the_runs_settings_replace_the_callers(saved, monkeypatch):
    monkeypatch.setenv('LANG_GROW', 'off')
    monkeypatch.setenv('DICT_LANG', 'haw')
    monkeypatch.setenv('PAGE_READS', 'all')
    got = dict(RP.settings(str(saved[0]), saved[1], saved[3]))
    assert got['LANG_GROW'] == '' and got['DICT_LANG'] == '' and got['PAGE_READS'] == '1' and got['LANG_TAGS'] == 'on'


@pytest.mark.parametrize(
    'name',
    [
        'language_run.json',
        'page_reads_run.json',
        'ai_override.json',
        'release',
        'reviews',
        'review.json',
        'workorder.ai.json',
        'passes.json',
    ],
)
def test_a_used_destination_is_refused(saved, monkeypatch, name):
    (saved[3] / name).mkdir() if name in ('release', 'reviews') else (saved[3] / name).write_text('{}')
    refuses(saved, monkeypatch, f'fresh destination, found {name}')


def test_exporting_again_removes_an_earlier_exports_files(saved, tmp_path):
    reply, src, A, _ = saved
    Path(f'{reply}.language.json').write_text('old')
    rec = record(A, src)
    rec.pop('page_reads')
    rec['workorder'] = {}
    rec['ai_outcome'] = {}
    rec['saved_steps'] = RP.seal(rec, A)
    RP.export(rec, reply)
    assert not os.path.exists(f'{reply}.language.json') and not os.path.exists(f'{reply}.pages.json')


# ------------------------------------------------------------------ the audit kept in a folder
def test_an_audit_made_with_other_settings_is_not_reused(saved, monkeypatch):
    A = saved[2]
    assert RP.cached(A)
    monkeypatch.setenv('PAGE_READS', 'all')
    assert not RP.cached(A)
    monkeypatch.delenv('PAGE_READS')
    monkeypatch.setenv('LANG_GROW', 'off')
    assert not RP.cached(A)
    d = load(A / 'lang_candidates.json')
    d['reading']['asked'] = ['join']
    dump(A / 'lang_candidates.json', d)
    assert RP.cached(A)


# ------------------------------------------------------------------ exact: what the AI was shown
def change(A, what):
    d, pr = load(A / 'digest.json'), load(A / 'page_reads.json')
    if what == 'a caption':
        d['figures'][0]['next']['text'] = 'Figure 9.'
    elif what == 'a crop, same size':
        picture(A / 'figures/x.png', 'pink')
    elif what == 'the order':
        d['figures'].reverse()
    elif what == 'a figure gone':
        d['figures'].pop()
    elif what == 'a new figure':
        picture(A / 'figures/z.png', 'black')
        d['figures'].append({'obj': '3 0', 'page': 6, 'image': 'figures/z.png'})
    elif what == 'a word sheet':
        picture(A / 'ocr_words/s.png', 'black')
    elif what == 'one more page':
        picture(A / 'page_reads/6.png', 'black')
        pr['pages'].append({'page': 6, 'kind': 'haw', 'image': 'page_reads/6.png'})
    elif what == 'a page gone':
        pr['pages'].pop()
    elif what == 'a page picture':
        picture(A / 'page_reads/2.png', 'pink')
    elif what == 'a page kind':
        pr['pages'][0]['kind'] = 'cjk'
    elif what == 'every page read':
        pr['rule'] = 'PAGE_READS=all'
    elif what == 'the full text':
        dump(A / 'fulltext.json', {'reading_order': ['b', 'a']})
    dump(A / 'digest.json', d)
    dump(A / 'page_reads.json', pr)


CHANGES = [
    'a caption',
    'a crop, same size',
    'the order',
    'a figure gone',
    'a new figure',
    'a word sheet',
    'one more page',
    'a page gone',
    'a page picture',
    'a page kind',
    'every page read',
    'the full text',
]


@pytest.mark.parametrize('what', CHANGES)
def test_exact_stops_at_any_change_and_names_the_other_mode(saved, monkeypatch, what):
    change(saved[2], what)
    refuses(saved, monkeypatch, 'REPLAY_MODE=compare')
    assert RP.plan(saved[3]) == {}


@pytest.mark.parametrize('what', CHANGES)
def test_compare_goes_on_and_lists_the_change(saved, monkeypatch, what):
    change(saved[2], what)
    p = use(saved, monkeypatch, 'compare')
    assert (
        p['changes']
        and RP.words(p)[0].startswith('Comparison of changed code, not an exact replay')
        and any('Changed since the AI answered' in w for w in RP.words(p))
    )


def test_the_validators_version_and_order_are_not_evidence(saved, monkeypatch):
    d = load(saved[2] / 'digest.json')
    d['pdfua_check']['tool'] = 'veraPDF 2'
    d['pdfua_check']['rules'].reverse()
    d['source']['file'] = 'clone.pdf'
    dump(saved[2] / 'digest.json', d)
    assert use(saved, monkeypatch)['changes'] == {}


PICTURES = pytest.mark.parametrize(
    'names',
    [
        ['figures/x.png'],
        ['ocr_words/s.png'],
        ['page_reads/2.png'],
        ['page_reads/5.png'],
        ['figures/x.png', 'figures/y.png', 'ocr_words/s.png', 'page_reads/2.png', 'page_reads/5.png'],
    ],
    ids='+'.join,
)


def saved_another_way(path):
    """The same picture in other bytes, as another zlib or Pillow (Linux for macOS) writes it."""
    before, seen = path.read_bytes(), RP.ev.pixels(path)
    with Image.open(path) as im:
        im.load()
        im.save(path, compress_level=0)
    assert path.read_bytes() != before and RP.ev.pixels(path) == seen


def one_pixel(path):
    with Image.open(path) as im:
        im.load()
        r, g, b = im.getpixel((3, 2))
        im.putpixel((3, 2), (r, g, b ^ 1))
        im.save(path)


@BOTH
@PICTURES
def test_the_same_picture_saved_another_way_is_the_same_picture(saved, monkeypatch, mode, names):
    """Figure crops, word sheets and page readings (Hawaiian and CJK), one kind at a time and all together."""
    for name in names:
        saved_another_way(saved[2] / name)
    p = use(saved, monkeypatch, mode)
    assert p['changes'] == {} and p['images'] == {} and {u['status'] for u in p['pages'].values()} == {'same'}
    RP.restore_pages(os.environ['PAGES_REPLY'], saved[3])
    assert [x['text'] for x in load(saved[3] / 'workorder.json')['page_readings']] == ['page 2 text', 'page 5 text']


@pytest.mark.parametrize(
    'name, says',
    [
        ('figures/x.png', 'images: 1 changed (figures 1 0)'),
        ('ocr_words/s.png', 'images: 1 changed (ocr_word_sheets words w1-w9)'),
        ('page_reads/2.png', 'page selection: changed'),
        ('page_reads/5.png', 'page selection: changed'),
    ],
)
def test_one_changed_pixel_is_another_picture(saved, monkeypatch, name, says):
    one_pixel(saved[2] / name)
    is_another_picture(saved, monkeypatch, name, says)


def is_another_picture(saved, monkeypatch, name, says):
    """Refused in exact with nothing applied; in a comparison only this picture's answer is left out. Returns the plan."""
    refuses(saved, monkeypatch, says, 'exact')
    assert RP.plan(saved[3]) == {}
    p = use(saved, monkeypatch, 'compare')
    RP.restore_pages(os.environ['PAGES_REPLY'], saved[3])
    skipped = [
        *(k for k, v in p['images'].items() if v['status'] == 'skipped'),
        *(k for k, v in p['pages'].items() if v['status'] == 'skipped'),
    ]
    assert skipped == [
        {'figures/x.png': '1 0', 'ocr_words/s.png': 'words w1-w9', 'page_reads/2.png': '2', 'page_reads/5.png': '5'}[
            name
        ]
    ]
    assert [str(x['page']) for x in load(saved[3] / 'workorder.json')['page_readings']] == [
        q for q in ('2', '5') if q not in skipped
    ]
    return p


def one_color_apart(before, after, how):
    """An 8 x 6 picture saved twice with the same pixel data: the one pixel of its own color is transparent, or has another palette entry."""
    im = Image.new('RGB' if how == 'transparent' else 'P', (8, 6), (255, 0, 0) if how == 'transparent' else 0)
    if how == 'transparent':
        im.putpixel((3, 2), (1, 2, 3))
        im.save(before)
        im.save(after, transparency=(1, 2, 3))
    else:
        im.putpalette([255, 0, 0, 1, 2, 3])
        im.putpixel((3, 2), 1)
        im.save(before)
        im.putpalette([255, 0, 0, 9, 2, 3])
        im.save(after)
    with Image.open(before) as a, Image.open(after) as b:
        assert (a.mode, a.tobytes()) == (b.mode, b.tobytes())
        a, b = a.convert('RGBA'), b.convert('RGBA')
        assert sum(a.getpixel((x, y)) != b.getpixel((x, y)) for x in range(8) for y in range(6)) == 1


@pytest.mark.parametrize('how', ['transparent', 'palette'])
@pytest.mark.parametrize(
    'name, says',
    [
        ('figures/x.png', 'images: 1 changed (figures 1 0)'),
        ('ocr_words/s.png', 'images: 1 changed (ocr_word_sheets words w1-w9)'),
        ('page_reads/2.png', 'page selection: changed'),
        ('page_reads/5.png', 'page selection: changed'),
    ],
)
def test_a_color_changed_outside_the_pixel_data_is_another_picture(saved, monkeypatch, tmp_path, name, says, how):
    """A PNG keeps a transparent color and its palette beside the pixels."""
    reply, src, A, _ = saved
    one_color_apart(A / name, tmp_path / 'after.png', how)
    RP.export(record(A, src), reply)
    saved_another_way(A / name)
    assert use(saved, monkeypatch, 'exact')['changes'] == {}
    (saved[3] / RP.PLAN).unlink()
    shutil.copyfile(tmp_path / 'after.png', A / name)
    is_another_picture(saved, monkeypatch, name, says)


@pytest.mark.parametrize('mode, color', [('RGB', (1, 2, 3)), ('L', 7), ('RGBA', (1, 2, 3, 4))])
def test_the_pixel_hash_of_an_ordinary_picture_never_changes(tmp_path, mode, color):
    """The baselines' seals hold it."""
    im = Image.new(mode, (8, 6), color)
    im.save(tmp_path / 'a.png')
    assert (
        RP.ev.pixels(tmp_path / 'a.png')
        == hashlib.sha256(repr((mode, (8, 6))).encode() + im.tobytes()).hexdigest()[:16]
    )


EACH = pytest.mark.parametrize(
    'name, says',
    [
        ('figures/x.png', 'images: 1 changed (figures 1 0)'),
        ('ocr_words/s.png', 'images: 1 changed (ocr_word_sheets words w1-w9)'),
        ('page_reads/2.png', 'page selection: changed'),
        ('page_reads/5.png', 'page selection: changed'),
    ],
)


def older_seal(saved, monkeypatch, version=None):
    """The run sealed and exported as before the pixel hash had a version: a transparent color and the palette left out of it."""
    reply, src, A, _ = saved

    def raw(path):
        with Image.open(path) as im:
            return hashlib.sha256(repr((im.mode, im.size)).encode() + im.tobytes()).hexdigest()[:16]

    with monkeypatch.context() as m:
        m.setattr(RP.ev, 'pixels', raw)
        rec = record(A, src)
    rec['saved_steps'].pop('pixel_version')
    if version is not None:
        rec['saved_steps']['pixel_version'] = version
    RP.export(rec, reply)
    return rec


@EACH
def test_an_older_seal_never_accepts_a_picture_that_lost_its_transparent_color(
    saved, monkeypatch, tmp_path, name, says
):
    """Its hash of the transparent picture is today's hash of the opaque one, so only the files' bytes can tell them apart."""
    reply, src, A, R = saved
    one_color_apart(tmp_path / 'opaque.png', A / name, 'transparent')
    kept = (A / name).read_bytes()
    older_seal(saved, monkeypatch)
    for mode in ('exact', 'compare'):  # the picture it was made from still fits
        p = use(saved, monkeypatch, mode)
        assert p['changes'] == {} and p['images'] == {} and {u['status'] for u in p['pages'].values()} == {'same'}
        (R / RP.PLAN).unlink()
    old = load(f'{reply}.meta.json')['saved_steps']
    then = [*(x[4] for x in old['audit']['images']), *(t[3] for t in old['selection']['targets'])]
    assert RP.ev.pixels(tmp_path / 'opaque.png') in then and RP.ev.pixels(A / name) not in then
    shutil.copyfile(tmp_path / 'opaque.png', A / name)
    is_another_picture(saved, monkeypatch, name, says)
    assert kept != (A / name).read_bytes()


@EACH
@pytest.mark.parametrize('version', [None, 1, 3, '2'], ids=repr)
def test_a_seal_of_another_pixel_version_is_held_to_the_files_bytes(saved, monkeypatch, name, says, version):
    older_seal(saved, monkeypatch, version)
    path = saved[2] / name
    with Image.open(path) as im:
        im.load()
        im.save(path, compress_level=0)
    is_another_picture(saved, monkeypatch, name, says)


def test_a_replay_of_an_older_seal_never_gives_it_todays_version(saved, monkeypatch):
    reply, src, A, R = saved
    assert record(A, src)['saved_steps']['pixel_version'] == RP.ev.PIXEL_VERSION == 2
    rec = older_seal(saved, monkeypatch)
    use(saved, monkeypatch, 'exact')
    assert 'pixel_version' not in RP.seal(rec, A, RP.plan(R))
    RP.export(record(A, src), reply)
    (R / RP.PLAN).unlink()
    use(saved, monkeypatch, 'exact')
    assert RP.seal(rec, A, RP.plan(R))['pixel_version'] == 2


def test_every_baseline_holds_todays_pixel_version():
    """Else its pictures would be compared by their bytes, which differ between macOS and Linux."""
    metas = sorted(Path(HERE, 'tests/baseline').glob('*/reply.txt.meta.json'))
    assert len(metas) == 12 and {load(m)['saved_steps'].get('pixel_version') for m in metas} == {RP.ev.PIXEL_VERSION}


@pytest.mark.parametrize(
    'name, says',
    [
        ('figures/x.png', 'images: 1 changed (figures 1 0)'),
        ('ocr_words/s.png', 'images: 1 changed (ocr_word_sheets words w1-w9)'),
        ('page_reads/2.png', 'page selection: changed'),
    ],
)
def test_a_missing_picture_is_refused_or_left_out_alone(saved, monkeypatch, name, says):
    (saved[2] / name).unlink()
    p = is_another_picture(saved, monkeypatch, name, says)
    assert {x['why'] for x in p['images'].values()} == (
        set() if name.startswith('page_reads') else {'the picture is missing'}
    )


def test_a_picture_missing_then_and_now_is_never_the_same(saved, monkeypatch):
    reply, src, A, _ = saved
    (A / 'figures/x.png').unlink()
    RP.export(record(A, src), reply)
    refuses(saved, monkeypatch, 'images: 1 changed (figures 1 0)', 'exact')
    assert use(saved, monkeypatch, 'compare')['images'] == {
        '1 0': {'group': 'figures', 'status': 'skipped', 'why': 'the picture is missing'}
    }


def test_page_pictures_are_compared_by_their_bytes_only_when_a_seal_holds_no_pixels():
    def same(was, now):
        return RP.same_targets(was, now, by_pixels=True)

    now = [[2, 'haw', 'bytes', 'pixels']]
    assert not RP.same_targets([[2, 'haw', 'other bytes', 'pixels']], now) and RP.same_targets(
        [[2, 'haw', 'bytes', 'other pixels']], now
    )  # an older seal
    assert same([[2, 'haw', 'other bytes', 'pixels']], now) and not same([[2, 'haw', 'bytes', 'other pixels']], now)
    for old in ([2, 'haw', 'bytes', None], [2, 'haw', 'bytes']):
        assert same([old], now) and not same([[*old[:2], 'other bytes', *old[3:]]], now)
    assert (
        not same([[3, 'haw', 'bytes', 'pixels']], now)
        and not same([[2, 'cjk', 'bytes', 'pixels']], now)
        and not same([], now)
    )
    for absent in ([2, 'haw', None, None], [2, 'haw', '', ''], [2, 'haw', None]):
        assert not same([absent], now) and not same(now, [absent]) and not same([absent], [absent])


@BOTH
@pytest.mark.parametrize('bad', [[2, 'haw'], [2, 'haw', 'bytes', 'pixels', 'more'], 'haw', None], ids=repr)
def test_a_page_not_recorded_in_full_is_damaged_metadata(saved, monkeypatch, mode, bad):
    reply, src, A, _ = saved
    rec = record(A, src)
    rec['saved_steps']['selection']['targets'][0] = bad
    RP.export(rec, reply)
    refuses(saved, monkeypatch, 'damaged metadata', mode)
    with pytest.raises(ValueError, match='damaged metadata'):
        RP.page_units({}, [bad], [])


@BOTH
def test_a_page_picture_missing_when_sealed_stops_both_modes_even_when_it_is_back(saved, monkeypatch, mode):
    reply, src, A, _ = saved
    rec = record(A, src)
    rec['saved_steps']['selection']['targets'][0][2:] = [None, None]
    RP.export(rec, reply)
    refuses(saved, monkeypatch, 'page selection: changed' if mode == 'exact' else 'wrong or unbound page image', mode)


def test_a_reading_that_names_no_picture_is_held_back_without_a_seal(saved, monkeypatch):
    """An older reply: nothing shows that the page picture is the one that was read."""
    reply, src, A, R = saved
    rec = record(A, src)
    rec.pop('saved_steps')
    rec['page_reads']['pages'][0].pop('image_sha256')
    RP.export(rec, reply)
    refuses(saved, monkeypatch, 'PDF 2: the reading does not name its page picture', 'exact')
    assert use(saved, monkeypatch, 'compare')['pages']['2']['status'] == 'skipped'
    RP.restore_pages(os.environ['PAGES_REPLY'], R)
    assert [x['page'] for x in load(R / 'workorder.json')['page_readings']] == [5]
    left = load(R / 'page_reads_run.json')['pages'][0]
    assert (left['finish'], left['unused_text']) == ('not_used', 'page 2 text')


# ------------------------------------------------------------------ compare: figures, sheets, pages
@pytest.mark.parametrize(
    'what, key, status',
    [
        ('a crop, same size', '1 0', 'skipped'),
        ('a figure gone', '2 0', 'unmatched'),
        ('a new figure', '3 0', 'uncovered'),
        ('a word sheet', 'words w1-w9', 'skipped'),
    ],
)
def test_compare_judges_each_picture(saved, monkeypatch, what, key, status):
    change(saved[2], what)
    p = use(saved, monkeypatch, 'compare')
    assert {k: v['status'] for k, v in p['images'].items()} == {key: status} and not RP.complete(p)


@pytest.mark.parametrize(
    'what, page, status',
    [
        ('a page picture', '2', 'skipped'),
        ('a page kind', '2', 'skipped'),
        ('a page gone', '5', 'unmatched'),
        ('one more page', '6', 'uncovered'),
    ],
)
def test_compare_uses_only_the_page_readings_that_still_fit(saved, monkeypatch, what, page, status):
    reply, src, A, R = saved
    change(A, what)
    p = use(saved, monkeypatch, 'compare')
    assert {k: v['status'] for k, v in p['pages'].items() if v['status'] != 'same'} == {page: status}
    RP.restore_pages(os.environ['PAGES_REPLY'], R)
    used = [x['page'] for x in load(R / 'workorder.json')['page_readings']]
    assert used == [q for q in (2, 5) if str(q) != page]
    left = [x for x in load(R / 'page_reads_run.json')['pages'] if x['finish'] == 'not_used']
    assert [x['page'] for x in left] == [q for q in (2, 5) if q not in used] and all(
        'text' not in x and x['unused_text'] for x in left
    )


def test_a_comparison_exported_again_still_holds_the_first_runs_answers_and_evidence(saved, monkeypatch, tmp_path):
    """A chain of reruns never upgrades itself: the second bundle is judged against what the AI was first shown."""
    reply, src, A, R = saved
    change(A, 'a page picture')
    use(saved, monkeypatch, 'compare')
    RP.restore_pages(os.environ['PAGES_REPLY'], R)
    rec = record(A, src)
    rec['workorder'] = load(R / 'workorder.json')
    pr = load(R / 'page_reads_run.json')
    rec['page_reads'] = {**pr, 'pages': [{k: v for k, v in x.items() if k != 'text'} for x in pr['pages']]}
    rec['saved_steps'] = RP.seal(rec, A, RP.plan(R))
    again = tmp_path / 'again.txt'
    RP.export(rec, again)
    assert [x['text'] for x in load(f'{again}.pages.json')['pages']] == ['page 2 text', 'page 5 text']
    a, b = load(f'{reply}.meta.json')['saved_steps'], load(f'{again}.meta.json')['saved_steps']
    assert a['audit'] == b['audit'] and a['selection'] == b['selection']
    monkeypatch.setenv('REPLAY_MODE', 'exact')
    monkeypatch.delenv('PAGES_REPLY')
    R2 = tmp_path / 'r2'
    R2.mkdir()
    refuses((again, src, A, R2), monkeypatch, 'REPLAY_MODE=compare')


def test_an_older_bundle_is_used_as_before_and_never_called_exact(saved, monkeypatch, tmp_path):
    reply, src, A, R = saved
    rec = record(A, src)
    rec.pop('saved_steps')
    RP.export(rec, reply)
    assert use(saved, monkeypatch)['lineage'] == 'legacy'
    s = RP.seal(rec, A, RP.plan(R))
    assert s['legacy'] and 'audit' not in s  # its replay claims no evidence either
    change(A, 'a page picture')
    refuses(saved, monkeypatch, 'wrong or unbound page image')
    p = use(saved, monkeypatch, 'compare')
    assert p['pages']['2']['status'] == 'skipped' and any(
        'without a record of what the AI was shown' in w for w in RP.words(p)
    )


# ------------------------------------------------------------------ page readings: partial, malformed, mixed kinds
def partial(saved, **row):
    reply, src, A, _ = saved
    rec = record(A, src, pages=(2,))
    rec['page_reads']['pages'].append({'page': 5, 'kind': 'cjk', 'finish': 'error', 'error': 'no reply', **row})
    rec['ai_outcome'] = {'pages': {'why': 'error', 'words': 'stopped'}}
    rec['saved_steps'] = RP.seal(rec, A)
    return rec


def test_a_partly_read_mixed_book_keeps_its_readings_and_its_failure(saved, monkeypatch):
    reply, _, _, R = saved
    RP.export(partial(saved), reply)
    use(saved, monkeypatch)
    RP.restore_pages(os.environ['PAGES_REPLY'], R)
    RP.outcomes(str(reply), R)
    assert [x['page'] for x in load(R / 'workorder.json')['page_readings']] == [2]
    assert [x['finish'] for x in load(R / 'page_reads_run.json')['pages']] == ['stop', 'error']
    out = load(R / 'ai_outcome.json')
    assert out['pages']['why'] == 'error' and out['replayed'] is True


@pytest.mark.parametrize(
    'case', ['missing without a failure', 'text with a failure', 'empty text', 'duplicate', 'bad number', 'bad kind']
)
def test_malformed_page_records_are_refused(saved, case):
    reply, src, A, _ = saved
    rec = record(A, src)
    pr = rec['page_reads']['pages']
    good = rec['workorder']['page_readings']
    if case == 'missing without a failure':
        pr.pop()
        good.pop()
    elif case == 'text with a failure':
        pr[1]['finish'] = 'error'
    elif case == 'empty text':
        good[1]['text'] = ' '
    elif case == 'duplicate':
        pr.append(dict(pr[1]))
    elif case == 'bad number':
        pr[1]['page'] = '5'
    elif case == 'bad kind':
        pr[1]['kind'] = 'jp'
    rec['saved_steps'] = RP.seal(rec, A)
    with pytest.raises(ValueError):
        RP.export(rec, reply)


@pytest.mark.parametrize('case', ['unlisted', 'out of order', 'duplicate', 'wrong kind', 'another picture'])
def test_a_page_file_given_by_hand_is_held_to_the_listed_pages(saved, case):
    reply, src, A, _ = saved
    d = load(f'{reply}.pages.json')
    rows = d['pages']
    for x in rows:
        x.update(model='m', prompt_sha256='p')
    d.update(model='m', prompt_sha256='p')
    RP.validate_pages(d, RP.selection(A), False)
    if case == 'unlisted':
        rows[1]['page'] = 4
    elif case == 'out of order':
        rows.reverse()
    elif case == 'duplicate':
        rows[1]['page'] = 2
    elif case == 'wrong kind':
        rows[1]['kind'] = 'haw'
    elif case == 'another picture':
        rows[1]['image_sha256'] = rows[0]['image_sha256']
    with pytest.raises(ValueError):
        RP.validate_pages(d, RP.selection(A), False)


def test_page_readings_of_two_models_are_used_when_the_record_names_both(saved, monkeypatch):
    """#227: a retry keeps the finished readings whichever model made them."""
    reply, src, A, R = saved
    rec = record(A, src)
    pr = rec['page_reads']
    pr.update(model='new', prompt_sha256='p', earlier_models=['old'])
    [x.update(model=m, prompt_sha256='p') for x, m in zip(pr['pages'], ('old', 'new'))]
    rec['saved_steps'] = RP.seal(rec, A)
    RP.export(rec, reply)
    use(saved, monkeypatch)
    RP.restore_pages(os.environ['PAGES_REPLY'], R)
    got = load(R / 'page_reads_run.json')
    assert (got['model'], got['earlier_models'], [x['model'] for x in got['pages']]) == ('new', ['old'], ['old', 'new'])
    d = load(f'{reply}.pages.json')
    RP.validate_pages(d, RP.selection(A), False)
    d.pop('earlier_models')
    with pytest.raises(ValueError, match='wrong page model'):
        RP.validate_pages(d, RP.selection(A), False)


@pytest.mark.parametrize('by_kind', [False, True])
def test_page_readings_of_an_earlier_prompt_are_used_when_the_record_names_it(saved, monkeypatch, by_kind):
    """#227: a retry keeps the finished readings also when the page prompt has changed since; a record with CJK pages names it for each kind."""
    reply, src, A, R = saved
    rec = record(A, src)
    pr = rec['page_reads']
    [x.update(model='m', prompt_sha256=p) for x, p in zip(pr['pages'], ('p', 'older'))]
    pr.update(model='m', prompt_sha256='p', **({} if by_kind else {'earlier_prompts': ['older']}))
    if by_kind:
        pr['models'] = {
            'haw': {'model': 'm', 'prompt_sha256': 'p'},
            'cjk': {'model': 'm', 'prompt_sha256': 'c', 'earlier_prompts': ['older']},
        }
    rec['saved_steps'] = RP.seal(rec, A)
    RP.export(rec, reply)
    use(saved, monkeypatch)
    RP.restore_pages(os.environ['PAGES_REPLY'], R)
    got = load(R / 'page_reads_run.json')
    named = got['models']['cjk'] if by_kind else got
    assert named['earlier_prompts'] == ['older'] and [x['prompt_sha256'] for x in got['pages']] == ['p', 'older']
    d = load(f'{reply}.pages.json')
    RP.validate_pages(d, RP.selection(A), False)
    (d['models']['cjk'] if by_kind else d).pop('earlier_prompts')
    with pytest.raises(ValueError, match='wrong page prompt_sha256'):
        RP.validate_pages(d, RP.selection(A), False)


# ------------------------------------------------------------------ the language step's answers
def lang_plan(R, mode, lineage='sealed'):
    dump(R / RP.PLAN, {'mode': mode, 'lineage': lineage, 'changes': {}, 'images': {}, 'pages': {}})


def test_language_answers_are_matched_by_place_and_by_text(tmp_path):
    old = {'same': ['p', 'q'], 'text': ['p', 'q'], 'moved': ['p', 'q'], 'gone': ['p', 'q'], 'undecided': ['p', 'q']}
    now = {'same': ['p', 'q'], 'text': ['p', 'Q'], 'moved': ['P', 'Q'], 'new': ['p', 'q'], 'undecided': ['p', 'q']}
    lang_plan(tmp_path, 'compare')
    skip = RP.languages(tmp_path, now, old, {'same', 'text', 'moved'})
    p = RP.plan(tmp_path)['language']
    assert list(skip) == ['moved'] and {k: v['status'] for k, v in p['forms'].items()} == {
        'text': 'frozen',
        'moved': 'skipped',
        'gone': 'unmatched',
        'new': 'uncovered',
    }
    assert p['used'] == 2 and not RP.complete(RP.plan(tmp_path))
    lang_plan(tmp_path, 'exact')
    with pytest.raises(ValueError, match='4 word forms'):
        RP.languages(tmp_path, now, old, {'same', 'text', 'moved'})
    assert RP.languages(tmp_path, old, old, {'same', 'text', 'moved'}) == {}


def test_language_answers_saved_without_places_are_used_and_counted(tmp_path):
    lang_plan(tmp_path, 'exact', 'legacy')
    assert RP.languages(tmp_path, {'a': ['p', 'q']}, None, {'a'}) == {}
    assert RP.plan(tmp_path)['language']['unbound'] == 1


@pytest.mark.parametrize(
    'bad',
    [
        {},
        {'decisions': []},
        {'decisions': {'x': 'ja'}},
        {'decisions': {'x': {}}},
        {'decisions': {'x': {'lang': 3}}},
        {'decisions': {}, 'requests': ['x']},
    ],
)
def test_malformed_language_files_are_refused(bad):
    with pytest.raises(ValueError):
        RP.validate_language(bad)


def test_an_empty_language_step_and_a_step_that_was_off_stay_apart(saved):
    reply, src, A, _ = saved
    rec = record(A, src, language_run={'decisions': {}, 'requests': []})
    RP.export(rec, reply)
    assert load(f'{reply}.language.json')['decisions'] == {}
    rec = record(A, src)
    RP.export(rec, reply)
    assert not os.path.exists(f'{reply}.language.json')
    rec = record(A, src, ai_outcome={'pages': {'why': 'done'}, 'language': {'why': 'saved'}})
    with pytest.raises(ValueError, match='missing language step'):
        RP.export(rec, reply)


# ------------------------------------------------------------------ the AI's decisions, never a person's
def test_a_reviewed_run_gives_the_ais_answers_only(saved):
    reply, src, A, _ = saved
    rec = record(A, src)
    ai = copy.deepcopy(rec['workorder'])
    rec.update(
        workorder_ai=ai,
        review={'workorder': {'reviewer': 'Kim', 'approved': True}},
        release={'ready': True},
        ai_override={'by': 'Kim'},
    )
    rec['workorder'] = {'page_readings': [{'page': 2, 'kind': 'haw', 'text': 'Kim wrote this'}]}
    rec['saved_steps'] = RP.seal(rec, A)
    RP.export(rec, reply)
    every = reply.read_text() + Path(f'{reply}.meta.json').read_text() + Path(f'{reply}.pages.json').read_text()
    assert 'Kim' not in every and [x['text'] for x in load(f'{reply}.pages.json')['pages']] == [
        'page 2 text',
        'page 5 text',
    ]
    rec.pop('workorder_ai')
    rec['saved_steps'] = RP.seal(rec, A)
    with pytest.raises(ValueError, match='lack original AI evidence'):
        RP.export(rec, reply)


def test_a_record_changed_after_its_run_is_refused(saved):
    reply, src, A, _ = saved
    rec = record(A, src)
    rec['raw_reply'] += ' '
    with pytest.raises(ValueError, match='decision record changed'):
        RP.export(rec, reply)


@pytest.mark.parametrize(
    'damage, says',
    [
        (lambda b: b[:60], 'cut short or is not JSON'),
        (lambda b: b'', 'cut short or is not JSON'),
        (lambda b: b'\xff\xfe' + b, 'cut short or is not JSON'),
        (lambda b: b'[1, 2]', 'not the record of a run'),
        (lambda b: b.replace(b'"raw_reply"', b'"run": {}, "raw_reply"'), 'duplicate JSON field'),
    ],
)
def test_a_damaged_record_is_named_and_makes_nothing(tmp_path, damage, says):
    """Review 08 of #227: a cut record.json stopped the batch with a Python error."""
    from test_webapp import stub_vera

    runs = tmp_path / 'runs'
    old = runs / 'batches/old/bk'
    old.mkdir(parents=True)
    body = json.dumps({'raw_reply': '{}', 'run': {'model': 'm'}, 'document': {'file': 'bk.pdf'}}).encode()
    (old / 'record.json').write_bytes(damage(body))
    pdf = tmp_path / 'bk.pdf'
    pdf.write_bytes(b'%PDF-1.4 x')
    lst = tmp_path / 'books.txt'
    lst.write_text(f'bk {pdf}\n')
    (tmp_path / 'bin').mkdir()
    e = dict(
        os.environ,
        AUTO='1',
        FROM='old',
        RUNS_DIR=str(runs),
        VERAPDF=stub_vera(str(tmp_path / 'bin')),
        PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''),
    )
    r = subprocess.run(
        ['bash', 'batch_api.sh', 'new', str(lst)], cwd=HERE, env=e, capture_output=True, text=True, timeout=300
    )
    out = r.stdout + r.stderr
    assert (
        r.returncode and 'stopped: bk: ' in out and says in out and 'Nothing was made' in out and 'Traceback' not in out
    ), out
    assert not (runs / 'batches/new/bk.reply.txt').exists() and not (runs / 'batches/new/bk').exists()


def test_damaged_files_of_a_saved_reply_are_named(saved, monkeypatch):
    meta = Path(str(saved[0]) + '.meta.json')
    whole = meta.read_bytes()
    meta.write_bytes(whole[:80])
    refuses(saved, monkeypatch, 'meta.json is damaged')
    d = json.loads(whole)
    d.pop('checksum')
    meta.write_text(json.dumps(d))
    with pytest.raises(KeyError) as e:
        use(saved, monkeypatch)
    assert RP.reason(e.value) == 'the saved files are incomplete: "checksum" is missing'


def test_an_intake_is_copied_without_its_approval(tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    a.mkdir()
    (a / 'intake.pdf').write_bytes(b'x')
    dump(
        a / 'intake.json',
        {'status': 'done', 'review': {'ocr_text_approved': {'by': 'Kim'}, 'ocr_text_corrections': ['x']}},
    )
    RP.copy_intake(a, b)
    assert load(b / 'intake.json')['review'] == {'ocr_text_approved': None} and (b / 'intake.pdf').read_bytes() == b'x'


# ------------------------------------------------------------------ the work order and the figure requests
def test_a_decision_refused_now_but_used_then_stops_exact_and_is_listed_by_compare(saved, monkeypatch):
    R = saved[3]
    use(saved, monkeypatch)
    lost = [{'where': 'alt', 'item': {'obj': '9 0', 'alt': 'x'}, 'why': 'unknown object'}]
    with pytest.raises(ValueError, match='1 saved decisions would be refused now'):
        RP.decided(R, lost, {}, {})
    os.remove(R / RP.PLAN)
    use(saved, monkeypatch, 'compare')
    RP.decided(R, lost, {}, {})
    p = RP.plan(R)
    assert p['workorder']['not_used'] == [
        {'where': 'alt', 'target': '9 0', 'why': 'unknown object'}
    ] and not RP.complete(p)


def test_a_figures_context_is_its_own():
    """The same picture under another caption, page heading or style example is not the same question."""
    import test_figure_passes as T

    d = T.digest(6)
    items = d['figures'][2:5]
    wo, ex = {'captions': {'a': 1}}, [{'obj': '1000 0', 'alt': 'x'}]
    base = F.contexts(d, None, items, wo, ex)
    d2 = copy.deepcopy(d)
    d2['figures'][3]['next']['text'] = 'Another caption.'
    now = F.contexts(d2, None, d2['figures'][2:5], wo, ex)
    assert [k for k in base if base[k] != now[k]] == [items[1]['obj']]
    assert all(
        a != b for a, b in zip(base.values(), F.contexts(d, None, items, wo, [{'obj': '1000 0', 'alt': 'y'}]).values())
    )
    assert all(a != b for a, b in zip(base.values(), F.contexts(d, None, items, {'captions': {'a': 2}}, ex).values()))


# ------------------------------------------------------------------ run_api.sh, end to end
WITNESS = (
    'import os, urllib.request, urllib.error\n'
    'def stop(req, *a, **k):\n'
    '    with open(os.environ["WITNESS"], "a") as f: print("POST" if getattr(req, "data", None) else "GET", getattr(req, "full_url", req), file=f)\n'
    '    raise urllib.error.URLError("no network in this test")\n'
    'urllib.request.urlopen = stop\n'
)


@pytest.fixture(scope='module')
def book(tmp_path_factory):
    """A tagged three-figure PDF, its audit, and a sealed bundle of a run that wrote three alt texts."""
    d = tmp_path_factory.mktemp('replay')
    src = figures_pdf(d / 'book.pdf', 3)
    A = d / 'audit'
    subprocess.run([sys.executable, 'audit.py', str(src), str(A)], cwd=HERE, env=env(), check=True, capture_output=True)
    objs = [f['obj'] for f in load(A / 'digest.json')['figures']]
    reply = (
        '```json\n'
        + json.dumps({'alt': [{'obj': o, 'alt': f'Block number {n}.'} for n, o in enumerate(objs, 1)]})
        + '\n```'
    )
    h = RP.sha(src)
    rec = {
        'raw_reply': reply,
        'document': {'file': 'book.pdf', 'sha256': h},
        'run': {'model': 'anthropic/claude-sonnet-5.5', 'temperature': 0, 'source': {'sha256': h}},
        'workorder': {},
        'validation_dropped': [],
    }
    rec['saved_steps'] = RP.seal(rec, A)
    RP.export(rec, d / 'reply.txt')
    (d / 'witness').mkdir()
    (d / 'witness' / 'sitecustomize.py').write_text(WITNESS)
    return d, src, A, objs


def run(book, R, **kw):
    d, src, A, _ = book
    seen = d / f'{R.name}.witness'
    if not (R / '_audit').exists() and not (R / 'workorder.ai.json').exists():
        shutil.copytree(A, R / '_audit')
    r = subprocess.run(
        ['bash', 'run_api.sh', str(src), 'book', 'x'],
        cwd=HERE,
        capture_output=True,
        text=True,
        timeout=300,
        env=env(RUN_DIR=R, INTAKE='off', AUTO='1', PYTHONPATH=d / 'witness', WITNESS=seen, **kw),
    )
    posts = [l for l in (seen.read_text().splitlines() if seen.exists() else []) if l.startswith('POST')]
    assert posts == [], posts  # on every path, errors included
    return r


def alts(R):
    with pikepdf.open(next(R.glob('*remediated.pdf'))) as pdf:
        return [str(k.Alt) if '/Alt' in k else None for k in pdf.Root.StructTreeRoot.K.K if k.S == '/Figure']


def test_exact_restores_the_pdf_and_its_record_seals_the_same_evidence(book, tmp_path):
    R = tmp_path / 'one'
    r = run(book, R, REPLY=book[0] / 'reply.txt', REPLAY_REQUIRED='1')
    assert r.returncode == 0, r.stdout + r.stderr
    rec = load(R / 'record.json')
    assert (
        alts(R) == ['Block number 1.', 'Block number 2.', 'Block number 3.']
        and rec['cost_total_usd'] == 0
        and not rec.get('review')
    )
    assert (
        rec['replay']['mode'] == 'exact'
        and rec['replay']['lineage'] == 'sealed'
        and 'Comparison of changed code' not in (R / 'review.md').read_text()
    )
    assert (
        rec['saved_steps']['audit'] == load(book[0] / 'reply.txt.meta.json')['saved_steps']['audit']
        and not (R / RP.PLAN).exists()
    )
    RP.export(rec, tmp_path / 'two.txt')  # and a replay of the replay
    R2 = tmp_path / 'two'
    r = run(book, R2, REPLY=tmp_path / 'two.txt', REPLAY_REQUIRED='1')
    assert r.returncode == 0, r.stdout + r.stderr
    assert alts(R2) == alts(R)


def test_a_changed_audit_stops_exact_and_is_compared_when_asked(book, tmp_path):
    R = tmp_path / 'stop'
    shutil.copytree(book[2], R / '_audit')
    d = load(R / '_audit/digest.json')
    d['figures'][0]['next'] = {'style': 'Caption', 'text': 'Another caption.'}
    dump(R / '_audit/digest.json', d)
    f = R / '_audit' / d['figures'][1]['image']
    size = Image.open(f).size
    Image.new('RGB', size, 'black').save(f)  # the same size, another picture
    R2 = tmp_path / 'compare'
    shutil.copytree(R, R2)
    r = run(book, R, REPLY=book[0] / 'reply.txt')
    assert r.returncode != 0 and 'REPLAY_MODE=compare' in r.stdout + r.stderr and not (R / 'workorder.json').exists()
    r = run(book, R2, REPLY=book[0] / 'reply.txt', REPLAY_MODE='compare')
    assert r.returncode == 0, r.stdout + r.stderr
    rec, md = load(R2 / 'record.json'), (R2 / 'review.md').read_text()
    assert alts(R2) == ['Block number 1.', None, 'Block number 3.']
    assert (
        rec['replay']['complete'] is False
        and rec['replay']['workorder']['status'] == 'frozen'
        and rec['replay']['images'][book[3][1]]['status'] == 'skipped'
    )
    assert 'Comparison of changed code, not an exact replay' in md and "no longer match the book's figures" in md
    import regression

    now = regression.prompt_name()  # saved replies are replayed under their own prompt, with a note
    assert regression.own_prompt({'prompt': now}) == regression.own_prompt({}) == (None, None)
    was, note = regression.own_prompt({'prompt': 'workorder_v16.md'})
    assert was.endswith('/prompts/workorder_v16.md') and 'workorder_v16.md' in note and now in note
    with pytest.raises(SystemExit, match='not in prompts/'):
        regression.own_prompt({'prompt': 'workorder_v18.md'})
    with pytest.raises(SystemExit, match='never a baseline'):
        (tmp_path / 'book').mkdir()
        shutil.copyfile(R2 / 'record.json', tmp_path / 'book/record.json')
        regression.seed(str(tmp_path), ['book'])


def test_a_review_of_a_replay_is_its_own_and_is_not_exported(book, tmp_path):
    R = tmp_path / 'rev'
    r = run(book, R, REPLY=book[0] / 'reply.txt', REPLAY_REQUIRED='1', REVIEW='1')
    assert r.returncode == 0, r.stdout + r.stderr
    assert (
        (R / 'workorder.ai.json').exists() and not (R / 'review.json').exists() and not list(R.glob('*remediated.pdf'))
    )
    r = run(book, R)
    assert r.returncode != 0 and 'waiting for a review' in r.stdout
    wo = load(R / 'workorder.json')
    wo['alt'][0]['alt'] = 'Kim wrote this.'
    dump(R / 'workorder.json', wo)
    dump(R / 'review.json', {'reviewer': 'Kim', 'date': '2026-12-17', 'method': 'page', 'changes': []})
    kept = (R / 'workorder.ai.json').read_text()
    dump(R / 'workorder.ai.json', {**json.loads(kept), 'alt': []})
    r = run(book, R)
    assert r.returncode != 0 and 'changed since review stop' in r.stdout + r.stderr  # the AI's side is frozen
    (R / 'workorder.ai.json').write_text(kept)
    r = run(book, R)
    assert r.returncode == 0, r.stdout + r.stderr
    rec = load(R / 'record.json')
    assert alts(R)[0] == 'Kim wrote this.' and not (R / 'release').exists()
    RP.export(rec, tmp_path / 'next.txt')
    assert 'Kim' not in (tmp_path / 'next.txt').read_text() + (tmp_path / 'next.txt.meta.json').read_text()


def test_a_saved_reply_never_asks_again(book, tmp_path):
    r = run(book, tmp_path / 'retry', REPLY=book[0] / 'reply.txt', AI_RETRY='1')
    assert r.returncode != 0 and 'refusing AI_RETRY' in r.stdout
    r = run(book, tmp_path / 'none', REPLAY_REQUIRED='1')
    assert r.returncode != 0 and 'missing saved reply' in r.stdout
