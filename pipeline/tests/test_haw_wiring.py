"""apply.py, the language finder, the work-order check and the replay with a page read for a passage (#227, checklist 3.1): the passage's
words take the reading's marks, the same words elsewhere on the page stay as they are. Made-up text."""

import json
import pytest
from lib import pagereads
import name_languages as N
import test_pagereads as T

LINES = [['the', 'na', 'of', 'old'], ['o', 'na', 'hale', 'o', 'ka', 'aina'], ['the', 'aina', 'na']]
TEXT = 'the nā of old\no nā hale o ka ʻāina\nthe ʻāina nā'
PASSAGE = pagereads.passage_record([w for x in LINES for w in x], 4, 9)


def drawn():
    return (
        'BT /F1 11 Tf '
        + ' '.join(
            f'1 0 0 1 {72 + 60 * k} {500 - 20 * n} Tm ({w}) Tj' for n, x in enumerate(LINES) for k, w in enumerate(x)
        )
        + ' ET'
    )


@pytest.mark.parametrize('in_form', [False, True], ids=['on the page', 'in a form'])
def test_only_the_passage_changes(tmp_path, in_form):
    src = T.hawaiian_pdf(str(tmp_path / 'p.pdf'), in_form, drawn())
    wo = tmp_path / 'wo.json'
    out = tmp_path / 'out.pdf'
    wo.write_text(
        json.dumps({'schema': 'workorder/0.2', 'page_readings': [{'page': 1, 'text': TEXT, 'passages': [PASSAGE]}]})
    )
    T.run('apply.py', src, wo, out)
    T.run('verify.py', src, out)
    assert T.spans(out) == ['nā', 'ʻāina']
    n = json.load(open(str(out) + '.log.json', encoding='utf-8'))['page_readings'][0]
    assert n['changed'] == 2 and n['in_passages'] == 6 and n['outside_kept'] == 3
    v = json.load(open(str(out) + '.verify.json', encoding='utf-8'))
    assert not v.get('pixel_pages_differing') and not v.get('text_pages_changed')
    wo.write_text(json.dumps({'schema': 'workorder/0.2', 'page_readings': [{'page': 1, 'text': TEXT}]}))
    T.run('apply.py', src, wo, out)
    assert T.spans(out) == [
        'nā',
        'nā',
        'ʻāina',
        'ʻāina ',
        'nā',
    ]  # without passages: the whole page; two words in spans side by side keep a space between them (#224)


def test_the_work_order_check_keeps_passages_and_refuses_a_broken_value():
    wo = {'page_readings': [{'page': 2, 'text': 'a', 'passages': [PASSAGE]}]}
    assert T.check(wo) == [] and wo['page_readings'][0]['passages'] == [PASSAGE]
    for bad in ([], None, 'x', [{}], [{'text': ' '}], [{'text': 'a', 'before': 1}]):
        wo = {'page_readings': [{'page': 2, 'text': 'a', 'passages': bad}]}
        assert len(T.check(wo)) == 1 and 'page_readings' not in wo


def test_the_language_finder_hears_the_same_words():
    sp = N.spoken_of(
        {'page_readings': [{'page': 1, 'text': TEXT, 'passages': [PASSAGE]}, {'page': 2, 'text': 'b'}]}, None
    )
    assert sp['pages'] == {1: {'text': TEXT, 'passages': [PASSAGE]}, 2: {'text': 'b'}}
    words = [w for x in LINES for w in x]
    assert sorted(pagereads.word_changes(words, sp['pages'][1])[0]) == [5, 9]


@pytest.mark.parametrize('in_form', [False, True], ids=['on the page', 'in a form'])
def test_a_word_written_by_two_operators_gets_its_reading(tmp_path, in_form):
    """An Acrobat OCR layer sets a word's last letter with an operator of its own: the marks still land on the right letters."""
    src = T.hawaiian_pdf(
        str(tmp_path / 'p.pdf'),
        in_form,
        'BT /F1 11 Tf 72 500 Td (ke ain) Tj 29.35 0 Td (a) Tj 6.12 0 Td ( o Hawai\x91) Tj 45.2 0 Td (i n) Tj 11.6 0 Td (a) Tj ET',
    )
    wo = tmp_path / 'wo.json'
    out = tmp_path / 'out.pdf'
    wo.write_text(
        json.dumps({'schema': 'workorder/0.2', 'page_readings': [{'page': 1, 'text': 'ke ʻāina o Hawaiʻi nā'}]})
    )
    T.run('apply.py', src, wo, out)
    T.run('verify.py', src, out)
    n = json.load(open(str(out) + '.log.json', encoding='utf-8'))['page_readings'][0]
    assert n['ocr_words'] == 5 and n['changed'] == 3
    assert T.spans(out) == [
        'ke ʻāin',
        'a',
        ' o Hawaiʻ',
        'i n',
        'ā',
    ]  # #224: every piece of a changed word is in a span, so the pieces are read as one word
    v = json.load(open(str(out) + '.verify.json', encoding='utf-8'))
    assert not v.get('pixel_pages_differing') and not v.get('text_pages_changed')
