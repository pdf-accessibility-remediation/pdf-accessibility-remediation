"""A line of an OCR layer that is set with a negative font size and written by two steps: the AI's reading of the page, then its reading of another
word. Such a line is written whole each time, and verify.py allows a change only when the log names the source's words and the final ones as one pair
(lib/apply_ocrwrite.py). Made-up pages, through the real apply.py and verify.py.

    python -m pytest tests/test_ocr_negative_size.py -q
"""

import collections
import json
import re
from types import SimpleNamespace

import pikepdf
from test_cjk_page_readings import cjk_layer
from test_ocr_corrections import form_ops, run, run_texts, tree
from test_ocr_word_pieces import unharmed

from lib import apply_ocrwrite

LINE = 'qnick fox jumpd'


def negative_layer(path, lines):
    """cjk_layer()'s page with every line at size -11, under a matrix that turns it upright again: it looks the same."""
    cjk_layer(path, lines=lines, spaced=True)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        form = next(iter(pdf.pages[0].Resources.XObject.values()))
        body = form.read_bytes().decode('latin-1')
        body, turned = re.subn(r'3 Tr 72 (\d+) Td /F1 11 Tf', r'3 Tr -1 0 0 -1 72 \1 Tm /F1 -11 Tf', body)
        assert turned == len(lines)
        form.write(re.sub(r'(?<=EMC )(\d+) 0 Td', r'-\1 0 Td', body).encode('latin-1'))
        pdf.save(path)
    return path


def test_two_steps_on_one_line_are_one_change_in_the_log(tmp_path):
    src = negative_layer(str(tmp_path / 'src.pdf'), [['The', LINE, 'over']])
    order, out = tmp_path / 'order.json', str(tmp_path / 'out.pdf')
    order.write_text(
        json.dumps(
            {
                'schema': 'workorder/0.2',
                'page_readings': [{'page': 1, 'text': 'The qnick fox jumped over'}],
                'ocr_words': [{'id': 1, 'text': 'qnick', 'reads': 'quick', 'count': 1}],
            }
        )
    )
    run('apply.py', src, order, out)
    run('verify.py', src, out)
    with open(f'{out}.log.json', encoding='utf-8') as file:
        log = json.load(file)
    with open(f'{out}.verify.json', encoding='utf-8') as file:
        ver = json.load(file)
    # both steps wrote the line in its own font
    assert [row['rewritten'] for row in (log['page_readings'][0], log['ocr_words'])] == [1, 1]
    assert run_texts(out)[1] == 'quick fox jumped ' and form_ops(out)[1] == []
    assert log['ocr_text_rewritten'] == {'1': [[f'{LINE} ', 'quick fox jumped ']]}
    assert len(log['ocr_text_rewritten_at']['1']) == 1
    unharmed(ver)
    assert tree(out) == tree(src)


def test_a_line_that_gets_spoken_text_keeps_its_change_in_the_log():
    """A step can also put the printed spelling around a line that an earlier step wrote. The step after it still finds the line's change."""
    change = [LINE, 'quick fox jumpd']
    parts = [change[1]]
    box = apply_ocrwrite._Container('page')
    box.w, box.out, box.src, box.prev, box.keeps = {4: 'quick fox jumped'}, [], {}, {}, {}
    box.noted = {4: (change, parts, parts, 0)}
    fixes = SimpleNamespace(adds={}, spans=True, n_sp=0)
    line = pikepdf.ContentStreamInstruction([pikepdf.String('x')], pikepdf.Operator('Tj'))
    apply_ocrwrite._wrap_spoken(SimpleNamespace(_SPAN_WHY=collections.Counter()), fixes, box, 4, line, (), 0, 3)
    ((place, (pair, whole, own, at)),) = box.keeps.items()
    assert str(box.out[place].operator) == 'Tj' and pair is change
    own[at] = 'quick fox jumped'
    assert apply_ocrwrite._flat(whole) == 'quick fox jumped'
