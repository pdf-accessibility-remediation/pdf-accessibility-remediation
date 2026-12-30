"""A page number that a scan's text layer puts at the end of the page's last paragraph, inside the page's form XObject: it is hidden, the paragraph
keeps its text, and a number in the text stays. Made-up pages."""

import pikepdf
import pytest

from lib import apply_hiding
from test_band_rules import apply
from test_page_numbers_added import NUM, OPEN, numbered, said

PAGES = (5, 6, *OPEN)
FOOT = {p: str(p + 40) for p in PAGES}


def layer(tmp_path, foot=None, above=None):
    """30 numbered pages. On PAGES the whole page is one form with one <P>: a line of text (MCID 0), a line with the number `above` in it (1 to 3),
    a last line (4), and the number `foot` in two pieces ("4", "5 "; 5 and 6)."""
    src = numbered(tmp_path, dict.fromkeys(PAGES, 'no'))
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        root = pdf.Root.StructTreeRoot
        for key, p in enumerate(PAGES, 30):
            page = pdf.pages[p - 1].obj
            number = (foot or FOOT)[p]
            pieces = [
                ('First line of the page', 72, 600),
                ('about ', 72, 588),
                (f'{above[p] if above else "seven"}', 104, 588),
                (' more', 130, 588),
                ('and its last line, which ends here ', 72, 50),
                (number[:1], 290, 30),
                (number[1:] + ' ', 295.56, 30),
            ]
            drawn = [
                f'/P <</MCID {n}>> BDC BT /F1 10 Tf {x} {y} Td ({text}) Tj ET EMC'
                for n, (text, x, y) in enumerate(pieces)
            ]
            form = pdf.make_stream('\n'.join(drawn).encode())
            form.Type, form.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
            form.BBox, form.StructParents = [0, 0, 612, 792], key
            form.Resources = pikepdf.Dictionary(Font=page.Resources.Font)
            page.Resources.XObject = pikepdf.Dictionary(Fx=form)
            page.Contents = pdf.make_stream(b'/Fx Do')
            (tag,) = [el for el in root.K[0].K if el.Pg.objgen == page.objgen]
            tag.K = pikepdf.Array(
                [pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=page, Stm=form, MCID=n) for n in range(len(pieces))]
            )
            root.ParentTree.Nums.append(key)
            root.ParentTree.Nums.append(pdf.make_indirect(pikepdf.Array([tag] * len(pieces))))
        root.ParentTreeNextKey = 30 + len(PAGES)
        pdf.save(src, deterministic_id=True)
    return src


def read(out, p):
    """(the text a tag holds, the text that is hidden) of a page's form."""
    with pikepdf.open(out) as pdf:
        page = pdf.pages[p - 1].obj
        doc = pdf.Root.StructTreeRoot.K[0]
        held = {int(k.MCID) for el in doc.K if el.Pg.objgen == page.objgen for k in el.K if '/Stm' in k}
        tagged, hidden, stack = '', '', []
        for operands, operator in pikepdf.parse_content_stream(page.Resources.XObject.Fx):
            op = str(operator)
            if op in ('BDC', 'BMC'):
                mcid = operands[1].get('/MCID') if op == 'BDC' and isinstance(operands[1], pikepdf.Dictionary) else None
                stack.append(None if mcid is None else int(mcid))
            elif op == 'EMC':
                stack.pop()
            elif op == 'Tj':
                if any(n in held for n in stack):
                    tagged += str(operands[0])
                else:
                    hidden += str(operands[0])
        return tagged, hidden.strip()


def text(above='seven'):
    return f'First line of the pageabout {above} moreand its last line, which ends here '


def test_the_number_leaves_the_paragraph_and_its_text_stays(tmp_path, monkeypatch):
    log, out = apply(tmp_path, layer(tmp_path), [NUM], monkeypatch)
    assert not log['failed'] and sorted(sum(said(log).values(), [])) == [*PAGES]
    assert {p: read(out, p) for p in PAGES} == {p: (text(), str(p + 40)) for p in PAGES}


def test_it_is_this_step_that_hides_the_ones_the_rule_leaves(tmp_path, monkeypatch):
    monkeypatch.setattr(apply_hiding, '_more_numbers', lambda run, plan: [])
    _, out = apply(tmp_path, layer(tmp_path), [NUM], monkeypatch)
    assert {p: read(out, p)[1] for p in OPEN} == dict.fromkeys(OPEN, '')


def test_the_same_number_in_the_text_stays(tmp_path, monkeypatch):
    _, out = apply(tmp_path, layer(tmp_path, above=FOOT), [NUM], monkeypatch)
    assert {p: read(out, p) for p in PAGES} == {p: (text(p + 40), str(p + 40)) for p in PAGES}


@pytest.mark.parametrize('wrong', ['99', '1952'])
def test_a_number_at_the_foot_that_is_not_the_pages_stays(tmp_path, monkeypatch, wrong):
    _, out = apply(tmp_path, layer(tmp_path, foot={**FOOT, 13: wrong}), [NUM], monkeypatch)
    assert read(out, 13) == (text() + wrong + ' ', '')
    assert read(out, 12) == (text(), '52') and read(out, 20) == (text(), '60')
