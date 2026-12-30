"""lib/picidentity.py: when a picture looks exactly the same in two places of a PDF, and when nobody can say so."""

import zlib
from typing import Any

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name
from lib import picidentity as pid

RAW = bytes(range(0, 48))  # 4 x 4 in RGB, no two rows alike


def picture(pdf: pikepdf.Pdf, raw: bytes = RAW, **more: Any) -> pikepdf.Stream:
    said = dict(Width=4, Height=4, ColorSpace=Name.DeviceRGB, BitsPerComponent=8)
    said = {k: v for k, v in {**said, **more}.items() if v is not None}
    return pdf.make_stream(raw, Type=Name.XObject, Subtype=Name.Image, **said)


def form(pdf: pikepdf.Pdf, content: bytes, resources: Dictionary | None, box: tuple = (0, 0, 100, 100), **more: Any):
    if resources is not None:
        more['Resources'] = resources
    return pdf.make_stream(content, Type=Name.XObject, Subtype=Name.Form, BBox=Array(box), **more)


def places(pdf: pikepdf.Pdf, content: bytes, resources: Dictionary, **page: Any) -> list[pid.Place]:
    p = pdf.add_blank_page(page_size=(400, 400))
    p.obj.Contents = pdf.make_stream(content)
    p.obj.Resources = resources
    for k, v in page.items():
        p.obj['/' + k] = v
    return pid.drawn(p)


def both(pdf: pikepdf.Pdf, content: bytes, resources: Dictionary, **page: Any) -> tuple[pid.Place, pid.Place]:
    got = places(pdf, content, resources, **page)
    assert len(got) == 2
    return got[0], got[1]


def res(**xs: Any) -> Dictionary:
    return Dictionary(XObject=Dictionary(**xs))


TWO = b'q 40 0 0 40 10 10 cm /A Do Q q 40 0 0 40 200 210 cm /B Do Q'


# ------------------------------------------------------------------ the picture itself
def test_copies_are_one_picture_however_they_are_packed():
    pdf, pics = pikepdf.new(), pid.Pictures()
    packed = picture(pdf)
    packed.write(zlib.compress(RAW), filter=Name.FlateDecode)
    keys = {pics.key(x) for x in (picture(pdf), picture(pdf), packed, picture(pdf, Decode=Array([0, 1] * 3)))}
    assert len(keys) == 1  # a Decode that says what holds without it changes nothing


@pytest.mark.parametrize(
    'more',
    [
        {'Decode': Array([1, 0] * 3)},
        {'BitsPerComponent': 4},
        {'ColorSpace': Array([Name.CalRGB, Dictionary(WhitePoint=Array([0.95, 1, 1.09]))])},
        {'Mask': Array([0, 3, 0, 3, 0, 3])},
        {'Width': 2, 'Height': 8},
    ],
)
def test_the_same_bytes_with_other_colors_are_another_picture(more):
    pdf, pics = pikepdf.new(), pid.Pictures()
    assert pics.key(picture(pdf)) != pics.key(picture(pdf, **more))


def test_masks_count_with_their_own_pixels_and_decode():
    pdf, pics = pikepdf.new(), pid.Pictures()
    mask = lambda raw=bytes(range(16)), **more: picture(pdf, raw, ColorSpace=Name.DeviceGray, **more)
    keys = [
        pics.key(picture(pdf, SMask=m))
        for m in (mask(), mask(), mask(bytes(16)), mask(Decode=Array([1, 0])), mask(Matte=Array([0, 0, 0])))
    ]
    assert keys[0] == keys[1] and len(set(keys)) == 4 and pics.key(picture(pdf)) not in keys


def test_a_palette_is_compared_by_what_it_says():
    pdf, pics = pikepdf.new(), pid.Pictures()
    paint = lambda table: Array([Name.Indexed, Name.DeviceRGB, 1, pdf.make_stream(table)])
    a, b, c = (picture(pdf, bytes(16), ColorSpace=paint(t)) for t in (b'abcdef', b'abcdef', b'abcdeg'))
    assert pics.key(a) == pics.key(b) != pics.key(c)


def test_a_picture_only_a_viewer_can_unpack_is_compared_as_it_is_stored():
    pdf, pics = pikepdf.new(), pid.Pictures()
    a, b, c = picture(pdf), picture(pdf), picture(pdf)
    a.write(b'\xff\xd8same', filter=Name.DCTDecode)
    b.write(b'\xff\xd8same', filter=Name.DCTDecode)
    c.write(b'\xff\xd8same', filter=Name.DCTDecode, decode_parms=Dictionary(ColorTransform=0))
    assert pics.key(a) == pics.key(b) != pics.key(c)


def test_a_picture_with_a_stand_in_is_not_compared():
    pdf = pikepdf.new()
    with pytest.raises(ValueError, match='switched off'):
        pid.Pictures().key(picture(pdf, OC=Dictionary(Type=Name.OCG)))


# ------------------------------------------------------------------ how a place draws it
def test_the_same_drawing_elsewhere_on_the_page_looks_the_same():
    pdf = pikepdf.new()
    a, b = both(pdf, TWO, res(A=picture(pdf), B=picture(pdf)))
    assert pid.alike(a.look, b.look) and a.box == (10, 10, 50, 50) and b.box == (200, 210, 240, 250)


@pytest.mark.parametrize(
    'second',
    [
        b'q 60 0 0 60 200 200 cm /A Do Q',  # larger
        b'q 0 40 -40 0 240 200 cm /A Do Q',  # turned
        b'q -40 0 0 40 240 200 cm /A Do Q',  # mirrored
        b'q 200 200 20 40 re W n 40 0 0 40 200 200 cm /A Do Q',  # cut in half
        b'q /Half gs 40 0 0 40 200 200 cm /A Do Q',  # half transparent
    ],
)
def test_another_drawing_of_it_looks_different(second):
    pdf = pikepdf.new()
    r = res(A=picture(pdf))
    r.ExtGState = Dictionary(Half=Dictionary(ca=0.5))
    a, b = both(pdf, b'q 40 0 0 40 10 10 cm /A Do Q ' + second, r)
    assert a.look and b.look and not pid.alike(a.look, b.look)


def test_one_form_drawn_in_two_ways_gives_two_looks_and_in_one_way_one():
    pdf = pikepdf.new()
    f = form(pdf, b'q 40 0 0 40 0 0 cm /I Do Q', res(I=picture(pdf)))
    a, b = both(pdf, b'q 1 0 0 1 10 10 cm /F Do Q q 1 0 0 1 200 200 cm /F Do Q', res(F=f))
    assert pid.alike(a.look, b.look)
    a, b = both(pdf, b'q 1 0 0 1 10 10 cm /F Do Q q 0 1 -1 0 300 200 cm /F Do Q', res(F=f))
    assert a.look and b.look and not pid.alike(a.look, b.look)


def test_a_nested_form_takes_the_picture_of_its_own_resources():
    pdf, pics = pikepdf.new(), pid.Pictures()
    one, two = picture(pdf), picture(pdf, RAW[::-1])
    inner = form(pdf, b'q 40 0 0 40 0 0 cm /I Do Q', None)  # names no resources: those of the form around it hold
    f, g = (form(pdf, b'/N Do', res(N=inner, I=x)) for x in (one, two))
    a, b = both(pdf, b'q 1 0 0 1 10 10 cm /F Do Q q 1 0 0 1 200 200 cm /G Do Q', res(F=f, G=g, I=one))
    assert pid.alike(a.look, b.look) and pics.key(a.picture) == pics.key(one) and pics.key(b.picture) == pics.key(two)


def test_the_page_turned_the_other_way_makes_up_for_a_turned_drawing():
    pdf = pikepdf.new()
    r = lambda: res(A=picture(pdf))
    (flat,) = places(pdf, b'q 40 0 0 40 10 10 cm /A Do Q', r())
    (turned,) = places(pdf, b'q 0 40 -40 0 100 100 cm /A Do Q', r(), Rotate=90)
    (page,) = places(pdf, b'q 40 0 0 40 10 10 cm /A Do Q', r(), Rotate=90)
    assert pid.alike(flat.look, turned.look) and not pid.alike(turned.look, page.look)


def test_a_stencil_takes_the_color_in_force_there():
    pdf = pikepdf.new()
    s = picture(pdf, bytes([0xA0, 0x50, 0xA0, 0x50]), ColorSpace=None, BitsPerComponent=1, ImageMask=True)
    draw = b' q 40 0 0 40 %d 10 cm /A Do Q '
    a, b = both(pdf, b'1 0 0 rg' + draw % 10 + draw % 200, res(A=s))
    assert pid.alike(a.look, b.look)
    a, b = both(pdf, b'1 0 0 rg' + draw % 10 + b'0 0 1 rg' + draw % 200, res(A=s))
    assert a.look and b.look and not pid.alike(a.look, b.look)
    a, b = both(pdf, b'q 1 0 0 rg' + draw % 10 + b'Q' + draw % 200, res(A=s))
    assert not pid.alike(a.look, b.look)  # Q takes the color back


def test_a_cut_out_that_takes_nothing_off_changes_nothing():
    pdf = pikepdf.new()
    wide = b'q 190 190 80 80 re W n 40 0 0 40 200 200 cm /A Do Q'
    lines = b'q 190 190 m 270 190 l 270 270 l 190 270 l h W n 40 0 0 40 200 200 cm /A Do Q'
    first = b'q 40 0 0 40 10 10 cm /A Do Q '
    for second in (wide, lines):
        a, b = both(pdf, first + second, res(A=picture(pdf)))
        assert pid.alike(a.look, b.look)


# ------------------------------------------------------------------ places nobody can be sure of
ONE = b'q 40 0 0 40 100 100 cm /A Do Q '


@pytest.mark.parametrize(
    'content, why',
    [
        (b'q 100 100 m 140 100 l 120 140 l h W n 40 0 0 40 100 100 cm /A Do Q', 'no rectangle'),
        (b'q BT /T 40 Tf 7 Tr (O) Tj ET 40 0 0 40 100 100 cm /A Do Q', 'shape of letters'),
        (ONE + b'0 g 110 110 10 10 re f', 'painted over'),
        (ONE + b'0 G 0.2 w 90 120 m 150 120 l S', 'painted over'),
        (ONE + b'q 20 0 0 20 110 110 cm /B Do Q', 'painted over'),
        (ONE + b'q 20 0 0 20 110 110 cm BI /W 1 /H 1 /CS /G /BPC 8 ID \x00 EI Q', 'painted over'),
        (ONE + b'/S sh', 'painted over'),
        (b'/OC /L BDC ' + ONE + b'EMC', 'switched off'),
        (b'/Mult gs ' + ONE, 'mixed'),
        (b'/Soft gs ' + ONE, 'through a mask'),
        (b'0 g 90 90 60 60 re f /Half gs ' + ONE, 'shows through'),
        (b'q 40 0 0 40 900 100 cm /A Do Q', 'nothing of it shows'),
        (b'/Lost gs ' + ONE, 'could not be read'),
    ],
)
def test_a_place_that_cannot_be_compared_says_why(content, why):
    pdf = pikepdf.new()
    r = res(A=picture(pdf), B=picture(pdf))
    r.ExtGState = Dictionary(
        Mult=Dictionary(BM=Name.Multiply), Half=Dictionary(ca=0.5), Soft=Dictionary(SMask=Dictionary(S=Name.Alpha))
    )
    r.Properties = Dictionary(L=Dictionary(Type=Name.OCG))
    r.Shading = Dictionary(S=Dictionary(ShadingType=2, ColorSpace=Name.DeviceGray))
    got = places(pdf, content, r)[0]
    assert got.look is None and why in got.refused


def test_what_lies_beside_or_under_a_solid_picture_does_not_matter():
    pdf = pikepdf.new()
    for content in (
        ONE + b'0 g 140 100 50 40 re f',  # touches its edge
        b'0 g 90 90 60 60 re f ' + ONE,  # under it
        b'1 g 0 0 400 400 re f /Half gs ' + ONE,  # white paper under a transparent one
        ONE + b'q 0 0 50 50 re W n 0 g 0 0 400 400 re f Q',  # cut off before it gets there
    ):
        r = res(A=picture(pdf))
        r.ExtGState = Dictionary(Half=Dictionary(ca=0.5))
        assert places(pdf, content, r)[0].look, content


def test_a_picture_in_the_content_and_one_under_a_link_are_refused():
    pdf = pikepdf.new()
    (x,) = places(pdf, b'q 40 0 0 40 0 0 cm BI /W 1 /H 1 /CS /G /BPC 8 ID \x00 EI Q', Dictionary())
    assert x.picture is None and x.look is None and 'inside the content' in x.refused
    link = Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=Array([90, 90, 150, 150]))
    (x,) = places(pdf, ONE, res(A=picture(pdf)), Annots=Array([link]))
    assert x.look is None and 'a link' in x.refused


def test_a_number_inside_a_form_is_the_forms_own():
    pdf = pikepdf.new()
    f = form(pdf, b'/Figure <</MCID 1>> BDC q 40 0 0 40 0 0 cm /I Do Q EMC', res(I=picture(pdf)))
    plain = form(pdf, b'q 40 0 0 40 0 0 cm /I Do Q', res(I=picture(pdf)))
    a, b = both(pdf, b'q /F Do Q /Figure <</MCID 1>> BDC q 1 0 0 1 200 200 cm /G Do Q EMC', res(F=f, G=plain))
    assert a.mark == (f.objgen, 1) and b.mark == (None, 1)


def test_letters_on_a_picture():
    assert pid.covered((0, 0, 40, 40), [(10, 10, 15, 20)])
    assert not pid.covered((0, 0, 40, 40), [(40.0, 0, 60, 40), (-9, -9, 0.3, 50)])


def test_sizes_a_program_rounded_differently_look_the_same():
    pdf = pikepdf.new()
    first = b'q 40 0 0 40 10 10 cm /A Do Q q 40 0 0 %s 200 200 cm /A Do Q'
    a, b = both(pdf, first % b'40.04', res(A=picture(pdf)))
    assert pid.alike(a.look, b.look)
    a, b = both(pdf, first % b'40.4', res(A=picture(pdf)))
    assert not pid.alike(a.look, b.look) and not pid.alike(None, None)


def test_a_name_without_a_picture_draws_nothing():
    pdf = pikepdf.new()
    (x,) = places(pdf, ONE + b'/Gone Do', res(A=picture(pdf)))
    assert x.look


# ------------------------------------------------------------------ what else its tag holds
FIGURE = b'/Figure <</MCID 1>> BDC '
BESIDE = b'0 g 100 300 120 60 re f '  # touches no picture


def tagged(pdf: pikepdf.Pdf, content: bytes) -> pid.Place:
    """The first picture (not one written in the content) of a page that can draw a second picture, a shading, a font and forms: one form with a rectangle, one with that form and the
    picture, one that numbers its rectangle itself, and an empty one."""
    square = form(pdf, b'0 g 50 50 20 20 re f', Dictionary())
    r = res(
        A=picture(pdf),
        B=picture(pdf, RAW[::-1]),
        Square=square,
        Both=form(pdf, b'/Square Do q 40 0 0 40 0 0 cm /A Do Q', res(Square=square, A=picture(pdf))),
        Own=form(pdf, b'/P <</MCID 7>> BDC 0 g 50 50 20 20 re f EMC', Dictionary()),
        Empty=form(pdf, b'q 0 0 5 5 re W n Q', Dictionary()),
        Other=pdf.make_stream(b'', Type=Name.XObject, Subtype=Name.PS),
    )
    r.Shading = Dictionary(S=Dictionary(ShadingType=2, ColorSpace=Name.DeviceGray))
    return next(p for p in places(pdf, content, r) if p.picture is not None)


@pytest.mark.parametrize(
    'extra',
    [
        *(b'0 g 0 G 100 300 120 60 re ' + o + b' ' for o in (b'f', b'F', b'f*', b'S', b's', b'B', b'B*', b'b', b'b*')),
        b'q 100 300 20 20 re W n /S sh Q ',
        b'q 20 0 0 20 300 300 cm /B Do Q ',
        b'q 20 0 0 20 300 300 cm /A Do Q ',  # the same picture again
        b'q 20 0 0 20 300 300 cm BI /W 1 /H 1 /CS /G /BPC 8 ID \x00 EI Q ',
        b'q 1 0 0 1 200 200 cm /Square Do Q ',
        b'q 1 0 0 1 200 200 cm /Own Do Q ',
        b'/Artifact BMC ' + BESIDE + b'EMC ',
        b'/Span <</MCID 2>> BDC ' + BESIDE + b'EMC ',
        b'q 0 0 5 5 re W n ' + BESIDE + b'Q ',  # cut off, so nothing of it shows
        b'1 g 100 300 120 60 re f ',  # white
        b'/Other Do ',
        b'/Gone Do ',
    ],
)
def test_a_tag_that_draws_anything_besides_the_picture_is_refused(extra):
    for content in (FIGURE + extra + ONE + b'EMC', FIGURE + ONE + extra + b'EMC'):
        place = tagged(pikepdf.new(), content)
        assert place.look is None and place.refused == 'its tag also draws something else', content


@pytest.mark.parametrize('show', [b'(IV) Tj', b'[-200 (I) 20 (V)] TJ', b"(IV) '", b'0 0 (IV) "', b'3 Tr (IV) Tj'])
def test_a_tag_that_also_holds_text_is_refused(show):
    text = b'BT /T 12 Tf 300 300 Td ' + show + b' ET '
    for content in (FIGURE + text + ONE + b'EMC', FIGURE + ONE + text + b'EMC'):
        place = tagged(pikepdf.new(), content)
        assert place.look is None and place.refused == 'its tag also holds text', content


def test_a_tag_whose_form_draws_more_than_the_picture_is_refused():
    draw = b'q 1 0 0 1 100 100 cm /Both Do Q '
    assert tagged(pikepdf.new(), draw).look  # in no tag, nothing else would be hidden with it
    assert tagged(pikepdf.new(), FIGURE + draw + b'EMC').refused == 'its tag also draws something else'


def test_a_tag_that_goes_on_elsewhere_on_the_page_is_refused():
    place = tagged(pikepdf.new(), FIGURE + ONE + b'EMC ' + FIGURE + BESIDE + b'EMC')
    assert place.refused == 'its tag also draws something else'


def test_a_tag_with_nothing_but_the_picture_can_be_compared():
    for content in (
        FIGURE + ONE + b'EMC',
        BESIDE + FIGURE + ONE + b'EMC ' + BESIDE,  # outside the tag
        b'/P <</MCID 0>> BDC BT /T 12 Tf 300 300 Td (IV) Tj ET EMC ' + FIGURE + ONE + b'EMC',
        FIGURE + b'q 90 90 60 60 re W n ' + ONE + b'Q EMC',  # a cut-out paints nothing
        FIGURE + b'n f BT /T 12 Tf () Tj [-200] TJ ET /Empty Do ' + ONE + b'EMC',  # none of these does
    ):
        place = tagged(pikepdf.new(), content)
        assert place.look and place.refused is None, content
