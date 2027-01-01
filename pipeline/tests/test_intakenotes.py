"""lib/intakenotes.py: intake's notes in the report, in words for staff, from an intake.json saved by an older version and from one of today.

python -m pytest tests/test_intakenotes.py -q
"""

import copy
import functools
import json
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest
from test_band_whole_lines import report

import intake as intake_module
from lib import intakenotes

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
RAW = re.compile(
    r'[A-Z]{2,}_[A-Z]+|\bRE?OCR=|\bOCR=|\w+\.json|review\.md|_vert\b|\b(?:chi|jpn|kor)\w*\+eng|on bringing|glossary'
)
NARROW = (
    '0.1 narrow word breaks per text page on average (6 in all): gaps narrower than 19% of the type size with no space character (checklist 3.4), '
    'where readers such as Acrobat may run words together (e.g. "concernedwithChinese"{}). Below 10 per page: a note'
)
CJK = (
    "these pages hold CJK text{}, OCR'd {}: CJK OCR is often wrong {}and multi-column CJK lists may be read across the columns; "
    'a person checks the text and its reading order'
)
HINT = (
    ' Vertical text is likely (on 2 of the trial pages, the _vert packs read 1.5x or more of the CJK characters): add the matching _vert pack, '
    'e.g. OCR_LANG=jpn_vert+jpn+eng, kor_vert+kor+eng or chi_tra_vert+chi_tra+eng'
)

# (what, the note of an older version, the note as it is shown)
SAVED = [
    ('Narrow word gaps', NARROW.format(' on bringing PDF 86'), NARROW.format('')),
    (
        'Narrow word gaps',
        '70 word breaks on 9 pages are gaps narrower than 19% (e.g. "concernedwithChinese" on bringing PDF 86). First 20 pages listed',
        '70 word breaks on 9 pages are gaps narrower than 19% (e.g. "concernedwithChinese"). First 20 pages listed',
    ),
    (
        'CJK OCR: needs a person',
        CJK.format('', 'with OCR_LANG=kor', "(on an earlier test book's glossary, many entries were junk) "),
        CJK.format('', 'in Korean', ''),
    ),
    (
        'CJK OCR: needs a person',
        CJK.format('', 'with OCR_LANG=chi_tra+eng', "(sojourners' glossary: many entries junk) "),
        CJK.format('', 'in Chinese (Traditional) and English', ''),
    ),
    (
        'CJK OCR: needs a person',
        CJK.format(' (from the OCR text)', 'with OCR_LANG=jpn_vert+jpn+eng', ''),
        CJK.format(' (from the OCR text)', 'in Japanese (vertical text), Japanese and English', ''),
    ),
    (
        'CJK OCR: needs a person',
        CJK.format(' (12 of 40 pages to OCR checked)', 'with OCR_LANG=yid+eng', ''),
        CJK.format(' (12 of 40 pages to OCR checked)', 'in the language chosen', ''),
    ),
    (
        'Vertical text likely',
        'OCR_LANG=jpn+eng has no _vert pack, but these pages read better with one.' + HINT,
        'OCR reads these pages in Japanese and English, but they read better with the OCR pack for vertical text. Vertical text is likely (on 2 of the '
        'trial pages, the OCR packs for vertical text read 1.5x or more of the CJK characters): read them again with the OCR pack for vertical text of '
        'their language',
    ),
    (
        'Vertical text likely',
        'OCR_LANG=jpn+eng has no _vert pack. Only the _vert packs read the text on page 1: look whether it is vertical there, and add the matching '
        '_vert pack if so.',
        'OCR reads these pages in Japanese and English, without the OCR pack for vertical text. Only the OCR packs for vertical text read the text on '
        'page 1: look whether it is vertical there, and read it again with that pack if so.',
    ),
    (
        'Text layer',
        'OCR and the text layer partly disagree (median character error 5%): a person should compare a few pages, starting with the doubtful ones '
        'listed; FORCE_OCR=1 would replace the text with OCR text',
        'OCR and the text layer partly disagree (median character error 5%): a person should compare a few pages, starting with the doubtful ones listed',
    ),
    (
        'Text reordered by auto-tagging',
        'on these pages the text holds exactly the same characters as before, in a different order. Nothing was lost; the moved fragments are listed in '
        'intake.json and review.md, and the tag tree sets the reading order',
        'on these pages the text holds exactly the same characters as before, in a different order. Nothing was lost; the moved fragments are listed in '
        "the run's intake record and in this report, and the tag tree sets the reading order",
    ),
    (
        'Private-use characters',
        '900 characters on 40 pages of the text layer use private-use codes (checklist 3.6). Ranges in intake.json; first 20 pages listed',
        "900 characters on 40 pages of the text layer use private-use codes (checklist 3.6). Every range is in the run's intake record; the first 20 "
        'pages are listed',
    ),
    (
        'OCR layer: diacritics',
        'the page images show diacritics the existing OCR layer lacks. A re-OCR is suggested (REOCR=1 with OCR_LANG; in the app, choose the language '
        'under "Language of the Scanned Pages")',
        'the page images show diacritics the existing OCR layer lacks. A re-OCR is suggested (in the app, choose the language under "Language of the '
        'Scanned Pages")',
    ),
    (
        'OCR language',
        'Chinese, Japanese or Korean text was found, and the OCR language (eng) has no CJK pack. Set OCR_LANG to an installed CJK pack (e.g. '
        "chi_tra+eng, jpn+eng or kor+eng) and run again, or a person reads the CJK text on the OCR'd pages",
        'Chinese, Japanese or Korean text was found, and the OCR language (eng) has no CJK pack. Run the book again with Chinese, Japanese or Korean as '
        "the OCR language, or a person reads the CJK text on the OCR'd pages",
    ),
    (
        'Force OCR',
        'FORCE_OCR=1: every page is now a page image with OCR text over it',
        'Every page is now a page image with OCR text over it',
    ),
    (
        'OCR off',
        'OCR=off: these image-only pages have no text for a screen reader',
        'OCR was turned off. These image-only pages have no text for a screen reader',
    ),
    (
        'OCR layer: CJK missing',
        'The page images show Chinese, Japanese or Korean text that the existing OCR text lacks. The text was read again (REOCR=1)',
        'The page images show Chinese, Japanese or Korean text that the existing OCR text lacks. The text was read again',
    ),
    (
        'Re-OCR',
        "REOCR=1, but no page has an existing OCR layer that isn't kept by a person: nothing was read again",
        "The existing OCR text was to be read again, but no page has an existing OCR layer that isn't kept by a person: nothing was read again",
    ),
    (
        'Re-OCR',
        'REOCR_PAGES names only pages with no text at all, which OCR reads anyway: no existing text was replaced',
        'The pages chosen to be read again are all pages with no text at all, which OCR reads anyway: no existing text was replaced',
    ),
    *(
        (
            'OCR text read again',
            f'{setting}: the existing OCR text on 3 pages was replaced by a new OCR reading (chi_tra+eng); the page images are unchanged. The old text '
            'is kept in old_ocr_layer.json.gz. The new text is machine output',
            'The existing OCR text on 3 pages was replaced by a new OCR reading in Chinese (Traditional) and English; the page images are unchanged. '
            "The old text is kept with the run's files. The new text is machine output",
        )
        for setting in ('REOCR=1', 'REOCR_PAGES')
    ),
    (
        'OCR text read again: little or no text',
        'on these pages the new OCR reading found less than half the text the old layer had (the old text is kept in old_ocr_layer.json.gz): a person '
        'compares each',
        "on these pages the new OCR reading found less than half the text the old layer had (the old text is kept with the run's files): a person "
        'compares each',
    ),
]


@pytest.mark.parametrize('what, saved, shown', SAVED)
def test_an_older_note_is_shown_in_the_words_of_today(what, saved, shown):
    note = {'what': what, 'why': saved, 'pages': [1]}
    kept = copy.deepcopy(note)
    assert intakenotes.plain_why(note) == shown and not RAW.search(shown)
    assert note == kept  # the saved note stays
    assert intakenotes.plain_why({**note, 'why': shown}) == shown  # nothing to change in a note of today


def test_every_rule_is_used_by_one_of_these_notes():
    for what, begins, phrase, _words in intakenotes.OLD:
        assert any(w == what and begins.match(why) and phrase.search(why) for w, why, _shown in (*SAVED, *HINTED)), (
            phrase.pattern
        )


HINTED = [
    ('CJK OCR: needs a person', CJK.format('', 'with OCR_LANG=jpn+eng', '') + '.' + hint, '')
    for hint in (
        HINT,
        ' Only the _vert packs read the text on page 1: look whether it is vertical there, and add the matching _vert pack if so.',
    )
]


@pytest.mark.parametrize('what, saved, _shown', HINTED)
def test_a_hint_at_vertical_text_after_the_note_is_plain_too(what, saved, _shown):
    said = intakenotes.plain_why({'what': what, 'why': saved})
    assert 'OCR packs for vertical text' in said and not RAW.search(said)


@pytest.mark.parametrize(
    'what, why',
    [
        # a word of the book, quoted by a note of another kind
        (
            'OCR text looks like junk',
            'most tokens look like junk, e.g. "OCR_LANG=kor", "FORCE_OCR=1:", "on bringing PDF 86", "intake.json"',
        ),
        ('Read differently, drawn the same', '3 characters (e.g. "concernedwithChinese" on bringing PDF 86)'),
        # the same kind of note, but not in the pipeline's words
        ('Narrow word gaps', 'The author writes of "concernedwithChinese" on bringing PDF 86'),
        ('Narrow word gaps', '3 narrow word breaks (e.g. "a letter on bringing PDF 86")'),
        ('Text layer', 'A person wrote: FORCE_OCR=1 would replace the text with OCR text'),
        ('CJK OCR: needs a person', 'the page prints "OCR_LANG=kor"'),
        ('Something new', NARROW.format(' on bringing PDF 86')),
        ('Narrow word gaps', ''),
    ],
)
def test_any_other_text_stays(what, why):
    assert intakenotes.plain_why({'what': what, 'why': why}) == why


@pytest.mark.parametrize(
    'note', [{}, {'what': 'Narrow word gaps'}, {'what': 'Narrow word gaps', 'why': None}, {'what': None, 'why': None}]
)
def test_a_note_without_words_is_empty(note):
    assert intakenotes.plain_why(note) == ''


@pytest.mark.parametrize(
    'codes, said',
    [
        ('eng', 'English'),
        ('kor+eng', 'Korean and English'),
        ('jpn_vert+jpn+eng', 'Japanese (vertical text), Japanese and English'),
        ('xyz', 'the language chosen'),
        ('xyz+eng', 'the language chosen'),
        ('', 'the language chosen'),
        (None, 'the language chosen'),
    ],
)
def test_a_setting_is_said_by_its_languages(codes, said):
    assert intakenotes.languages(codes) == said


def test_intake_takes_these_words_for_its_own_notes():
    assert intake_module.languages is intakenotes.languages and intake_module.PACK is intakenotes.PACK


# ------------------------------------------------------------------ the whole report
@functools.cache
def saved_intake(book: str) -> str:
    with open(os.path.join(HERE, 'baseline', book, '_intake', 'intake.json'), encoding='utf-8') as file:
        return file.read()


def made(tmp_path, intake: dict, log: dict | None = None, hand_edit: dict | None = None) -> tuple[str, str]:
    """(review.md, review.html) of a made-up run with this intake.json, which the report has to leave as it is."""
    report(tmp_path, [], log or {})
    run = tmp_path / 'run'
    (run / '_intake').mkdir()
    path = run / '_intake' / 'intake.json'
    path.write_text(json.dumps(intake, ensure_ascii=False), encoding='utf-8')
    before = path.read_bytes()
    if hand_edit:
        (run / '_handedit').mkdir()
        (run / '_handedit' / 'hand_edit.json').write_text(json.dumps(hand_edit), encoding='utf-8')
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'report.py'), str(run), str(tmp_path / 'audit'), '--keep'],
        check=True,
        capture_output=True,
    )
    assert path.read_bytes() == before
    return (run / 'review.md').read_text(encoding='utf-8'), (run / 'review.html').read_text(encoding='utf-8')


def notes_of(md: str) -> list[str]:
    return [x for x in md.splitlines() if re.match(r'- \*\*(?:Narrow word gaps|CJK OCR: needs a person)\*\*: ', x)]


def written_now(monkeypatch, saved: dict) -> list[dict]:
    """The notes that intake.py's own steps write today about the numbers of this saved intake.json."""
    flags = []
    job = SimpleNamespace(
        rec={'cjk_probe': copy.deepcopy(saved.get('cjk_probe'))},
        flag=lambda what, why, pages=None, check=True: flags.append(
            {'what': what, 'why': why, 'pages': pages or [], 'check': check}
        ),
        doc=None,
        ocr_lang=saved['language']['ocr_lang'],
        plan_only=False,
    )
    breaks = saved['word_breaks']
    if breaks['narrow_gaps']:
        counts = saved['triage']['counts']
        job.text_pages = list(range(1, sum(counts.get(kind, 0) for kind in ('text', 'ocr-layer')) + 1))
        read = {
            'text': {},
            'visible': {},
            'pua': {},
            'pua_pages': [],
            'outside': {},
            'gaps': breaks['pages_relying_on_gaps'],
            'narrow': {int(page): count for page, count in breaks['pages_with_narrow_gaps'].items()},
            'real': breaks['space_characters'],
            'gen': breaks['gaps_only'],
            'narrow_total': breaks['narrow_gaps'],
        }
        monkeypatch.setattr(intake_module, 'layer_scan', lambda _doc, _pages: read)
        intake_module.look_at_text_layer(job)
    if job.rec['cjk_probe']['cjk_pages']:
        assert intake_module.say_cjk(job, 'all', [], [], []) is None
    return flags


@pytest.mark.parametrize(
    'book, what',
    [
        ('ilokano', 'Narrow word gaps'),
        ('romanization-ocr', 'Narrow word gaps'),
        ('ko-hanja-scan', 'CJK OCR: needs a person'),
    ],
)
def test_an_old_intake_and_a_new_one_give_the_same_report(tmp_path, monkeypatch, book, what):
    """The three books keep an intake.json with the old notes. In the new one intake.py itself wrote the note, from the same numbers."""
    old = json.loads(saved_intake(book))
    (before,) = [note for note in old['flags'] if note['what'] == what]
    (now,) = [note for note in written_now(monkeypatch, old) if note['what'] == what]
    assert before['why'] != now['why'] == intakenotes.plain_why(before) == intakenotes.plain_why(now)
    assert not RAW.search(now['why'])
    new = copy.deepcopy(old)
    new['flags'] = [{**note, 'why': now['why']} if note['what'] == what else note for note in new['flags']]
    pages = []
    for name, intake in (('old', old), ('new', new)):
        (tmp_path / name).mkdir()
        pages.append(made(tmp_path / name, intake))
    (old_md, old_html), (new_md, new_html) = pages
    assert notes_of(old_md) == notes_of(new_md) != []
    for text in (old_md, old_html, new_md, new_html):
        assert not re.search(r'on bringing PDF|OCR_LANG|FORCE_OCR|earlier test book', text)


def test_the_words_of_a_person_and_of_the_book_stay_in_the_report(tmp_path):
    words = 'I saw "concernedwithChinese" on bringing PDF 86 and set OCR_LANG=kor with FORCE_OCR=1, see intake.json'
    intake = json.loads(saved_intake('ilokano'))
    intake['flags'].append({'what': 'OCR text looks like junk', 'why': f'e.g. "{words}"', 'pages': [1], 'check': True})
    md, page = made(tmp_path, intake, hand_edit={'by': 'Ana', 'when': '2026-12-30', 'note': words, 'to': 'review'})
    assert f'Note: {words}' in md and f'e.g. "{words}"' in md
    assert page.replace('&quot;', '"').count(words) >= 2
    (narrow,) = notes_of(md)
    assert 'on bringing' not in narrow


def test_a_text_layer_that_was_replaced_names_no_setting(tmp_path):
    intake = json.loads(saved_intake('ko-hanja-scan'))
    intake['text_test'] = {'verdict': 'unusable', 'median_cer': 0.4, 'pages': []}
    md, page = made(tmp_path, intake)
    assert 'on a typical page): it was replaced with OCR text over page images' in md and 'FORCE_OCR' not in md + page
