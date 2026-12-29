"""#227: page scans that look like plain text, offered to a person as one group (lib/textpages.py), and the audit's files for both kinds of offer.
Synthetic pages, invented words."""

import json, os, subprocess, sys
import pikepdf, pytest
import scanpages as sp
from lib import textpages as tp

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REC = {'ocr_layer_test': {'sideways_checked': True}}


def fig(page, **k):
    return {
        'obj': f'{page}0 0',
        'page': page,
        'label': str(page),
        'image': 'figures/p.png',
        'single_run': True,
        'alt': None,
        'kept_by_picture_test': {'ink_outside_text': 0.05},
        'looks_like_text': True,
        **k,
    }


def offers(tmp_path, figures, text, rec=REC):
    (tmp_path / 'figures').mkdir(exist_ok=True)
    (tmp_path / 'figures' / 'p.png').write_bytes(b'invented')
    return tp.offers(figures, text, rec, str(tmp_path), 's' * 64)


def test_a_mixed_group_offers_only_pages_whose_text_is_read(tmp_path):
    figs = [
        fig(1),
        fig(2),
        fig(3),
        fig(4, looks_like_text=None),
        fig(5, photographs={'count': 2}),
        fig(6, alt='A map'),
        fig(7, kept_by_picture_test={'reason': 'kept by a person'}),
        fig(8, single_run=False),
        fig(9),
    ]
    got = offers(
        tmp_path,
        figs,
        {1: (200, 200), 2: (0, 180), 3: (100, 180), 4: (200, 200), **{p: (150, 150) for p in (5, 6, 7, 8)}, 9: (8, 8)},
    )
    assert [(o['page'], o['text_words'], o['obj']) for o in got['offers']] == [(1, 200, '10 0')]
    why = {x['page']: x['why'] for x in got['not_offered']}
    assert (
        set(why) == {2, 3, 5, 6, 7, 8, 9}
        and 'none of its text' in why[2]
        and 'too few' in why[3]
        and 'more than one picture' in why[5]
        and 'description' in why[6]
        and 'person' in why[7]
    )
    assert json.load(open(tmp_path / tp.FILE)) == got


def test_a_page_whose_print_may_not_run_upright_is_not_offered(tmp_path):
    side = {'ocr': {'sideways_checked': True, 'sideways': {'pages': {'1': {'direction': 90}}, 'unclear': [2]}}}
    got = offers(tmp_path, [fig(1), fig(2), fig(3)], {p: (200, 200) for p in (1, 2, 3)}, side)
    assert [o['page'] for o in got['offers']] == [3]
    for old in (None, {}, {'ocr_layer_test': {}}):
        assert offers(tmp_path, [fig(3)], {3: (200, 200)}, old)['offers'] == []  # an older record: nobody looked


def test_nothing_to_offer_writes_no_file(tmp_path):
    assert (
        offers(tmp_path, [fig(1, looks_like_text=None)], {1: (200, 200)})['offers'] == []
        and not (tmp_path / tp.FILE).exists()
    )


def test_the_second_look_and_the_hash(tmp_path):
    (o,) = offers(tmp_path, [fig(1)], {1: (200, 200)})['offers']
    assert (
        tp.still_text(200, o) == tp.still_text(180, o) == ''
        and '179 of the 200' in tp.still_text(179, o)
        and tp.still_text(0, o)
    )
    assert tp.sha({**o, 'text_words': 199}) != tp.sha(o) != tp.sha({**o, 'crop_sha256': '0'}) and tp.sha(
        json.loads(json.dumps(o))
    ) == tp.sha(o)


def test_words_under_a_figure_or_untagged_are_not_reached():
    w = lambda m: [0, 0, 1, 1, 'word', m]
    assert tp.reached(
        [w({(0, 1)}), w({(0, 2), (0, 3)}), w({(0, 3), (0, 4)}), w(set()), w({(7, 1)})], {(0, 1), (0, 2), (0, 3)}
    ) == (2, 5, 0)


def page(*lines):
    return [
        [60 + 40 * i, 100 + 14 * j, 90 + 40 * i, 110 + 14 * j, t, {(0, 100 * j + i)}]
        for j, line in enumerate(lines)
        for i, t in enumerate(line.split())
    ]


PROSE = ['The keeper counted the boats', 'again when the rain had gone'] * 8


def test_a_page_of_formulas_is_not_offered_as_text(tmp_path):
    """Formulas go to a person: read out as a row of letters, they say nothing."""
    for two in (['q = m + 3 k', 'k = 4 r'], ['Rate = 2 x q = 7', "where b 1 = 'c"], ['u ≥ v', 'sum t=9 w']):
        W = page(*PROSE, *two)
        told = {m for w in W for m in w[5]}
        got = tp.reached(W, told)
        assert got == (len(W), len(W), 2), two
        r = offers(tmp_path, [fig(1), fig(2)], {1: got, 2: tp.reached(page(*PROSE), told)})
        assert [o['page'] for o in r['offers']] == [2] and r['not_offered'][0][
            'why'
        ] == 'some of its lines look like formulas'


@pytest.mark.parametrize(
    'lines',
    [
        ['Boats (n = 14) Nets (n = 9)', 'and the rest (r = .44) did not', 'Baskets (N = 7) (N = 31)'],
        ['1 basket = 6 melons', '1 cart = 40 baskets'],
        ['reeds of 2n = 52 grew there', 'later 2n = 64'],
        ['Tau = -.31', 'Tau = .27'],
        ['x = not counted'],
        ['A B C', 'a + b'],
    ],
)
def test_numbers_of_cases_units_and_one_note_are_no_formulas(lines):
    assert tp.formula_lines(page(*PROSE, *lines)) < tp.FORMULA_LINES


def test_the_count_changes_nothing_in_an_offer(tmp_path):
    """An offer, and so its hash, is the same as before the formula lines were counted."""
    (a,), (b,) = (offers(tmp_path, [fig(1)], {1: t})['offers'] for t in ((200, 200), (200, 200, 1)))
    assert a == b


def audit(path, out):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), path, out],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr[-900:]
    return json.load(open(os.path.join(out, 'digest.json'))), r.stdout


def test_the_audit_writes_the_table_offers_beside_the_digest(tmp_path):
    path = sp.plain(str(tmp_path / 'intake.pdf'))
    sp.intake(path)
    digest, said = audit(path, str(tmp_path / 'audit'))
    got = json.load(open(tmp_path / 'audit' / 'table_offers.json'))
    assert (
        [o['id'] for o in got['offers']] == ['t-1-1']
        and got['intake_sha256'] == digest['source']['sha256']
        and (tmp_path / 'audit' / got['offers'][0]['crop']).exists()
    )
    assert (
        len(digest['scan_tables']) == 1
        and 'table_offers' not in json.dumps(digest)
        and '1 of 1 scanned tables offered' in said
    )
    sp.intake(path, checked=False)
    _, said = audit(path, str(tmp_path / 'old'))
    got = json.load(open(tmp_path / 'old' / 'table_offers.json'))  # an intake record from before the direction check
    assert got['offers'] == [] and [x['page'] for x in got['not_offered']] == [1] and '0 of 1' in said


def test_a_record_of_another_file_is_not_believed(tmp_path):
    path = sp.plain(str(tmp_path / 'intake.pdf'))
    rec = sp.intake(path)
    rec['result']['sha256'] = '0' * 64
    (tmp_path / 'intake.json').write_text(json.dumps(rec))
    _, _ = audit(path, str(tmp_path / 'audit'))
    got = json.load(open(tmp_path / 'audit' / 'table_offers.json'))
    assert got['offers'] == [] and got['intake_sha256'] is None


def test_the_audit_offers_a_text_page_kept_as_a_picture(tmp_path):
    """The page's scan is a Figure, its words are paragraphs of their own."""
    from PIL import Image, ImageDraw

    im = Image.new('L', (sp.W * 2, sp.H * 2), 255)
    d = ImageDraw.Draw(im)
    lines = sp.prose(40, 30)
    path = str(tmp_path / 'intake.pdf')
    sp.pdf(path, [(lines, [])])
    for line in lines:
        for x, y, t in line:
            d.rectangle([2 * x + 1, 2 * y + 3, 2 * (x + 4.2 * len(t)), 2 * y + 12], fill=0)
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        pg = p.pages[0].obj
        x = p.make_stream(im.tobytes())
        x.Type, x.Subtype, x.Width, x.Height, x.ColorSpace, x.BitsPerComponent = (
            pikepdf.Name.XObject,
            pikepdf.Name.Image,
            *im.size,
            pikepdf.Name.DeviceGray,
            8,
        )
        n = sum(map(len, lines))
        st = p.Root.StructTreeRoot
        pg.Resources.XObject = pikepdf.Dictionary(Im0=x)
        pg.Contents = p.make_stream(
            f'/Figure <</MCID {n}>> BDC q {sp.W} 0 0 {sp.H} 0 0 cm /Im0 Do Q EMC\n'.encode()
            + pg.Contents.read_bytes().replace(b'/F1 8 Tf', b'3 Tr /F1 8 Tf')
        )
        f = p.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, P=st.K[0], Pg=pg, K=pikepdf.Array([n])
            )
        )
        st.K[0].K.append(f)
        st.ParentTree.Nums[1].append(f)
        p.save(path, deterministic_id=True)
    rec = sp.intake(path)
    rec['page_scans'] = {'kept_as_figure': {'1': 0.05}}
    (tmp_path / 'intake.json').write_text(json.dumps(rec))
    digest, said = audit(path, str(tmp_path / 'audit'))
    (fg,) = digest['figures']
    assert fg['looks_like_text']
    (o,) = json.load(open(tmp_path / 'audit' / 'text_pages.json'))['offers']
    assert (o['obj'], o['page'], o['text_words'], o['crop']) == (
        fg['obj'],
        1,
        n,
        fg['image'],
    ) and '1 page pictures offered as text' in said
