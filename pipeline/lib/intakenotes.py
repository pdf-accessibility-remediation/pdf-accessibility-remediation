"""intakenotes.py: intake's own notes (`flags` of intake.json) in words for library staff.

languages(codes)   an OCR language setting as its languages are called: "kor+eng" -> "Korean and English"
plain_why(note)    a note's `why` as the report shows it

A saved intake.json is not made again, so its notes keep the words of the version that wrote them: settings, file names, and an example from
another book. plain_why() puts the words of today in their place. It changes a note only when its `what` and its beginning are the pipeline's
own, and in it only the pipeline's own phrase: a word that a note quotes from the book, and a note of any other kind, stay as they are. What a
person wrote never comes here. intake.json and the record keep the note as it was saved.
"""

import re
from collections.abc import Callable
from typing import Any

from lib.intakerows import PACKS

NAMES = {
    **PACKS,
    'chi_tra_vert': 'Chinese (Traditional, vertical text)',
    'chi_sim_vert': 'Chinese (Simplified, vertical text)',
    'jpn_vert': 'Japanese (vertical text)',
    'kor_vert': 'Korean (vertical text)',
    'eng': 'English',
    'mri': 'Hawaiian or Māori',
    'vie': 'Vietnamese',
    'tgl': 'Tagalog',
    'fra': 'French',
    'deu': 'German',
    'spa': 'Spanish',
}
CHOSEN = 'the language chosen'  # for a setting with a language that has no name here


def languages(codes: object) -> str:
    """The languages of an OCR setting, or "the language chosen" when one of them has no name here."""
    names = [NAMES.get(code) for code in str(codes or '').split('+')]
    if not all(names):
        return CHOSEN
    return ', '.join(names[:-1]) + (' and ' if len(names) > 1 else '') + names[-1]


CJK = 'CJK OCR: needs a person'
VERTICAL = 'Vertical text likely'
AGAIN = 'OCR text read again'
PACK = 'the OCR pack for vertical text'

Words = str | Callable[[re.Match[str]], str]
# (the note's `what`, how its `why` begins, the phrase to change, its words now)
OLD: tuple[tuple[str, re.Pattern[str], re.Pattern[str], Words], ...] = tuple(
    (what, re.compile(begins), re.compile(phrase), words)
    for what, begins, phrase, words in (
        (
            'Narrow word gaps',
            r'[\d.,]+ (?:narrow )?word breaks ',
            r'(?<=\(e\.g\. "concernedwithChinese") on bringing PDF \d+(?=\))',
            '',
        ),
        (
            CJK,
            r'these pages hold CJK text',
            r"^(these pages hold CJK text[^,]*, OCR'd) with OCR_LANG=([\w+]+)(?=: CJK OCR is often wrong)",
            lambda m: f'{m[1]} in {languages(m[2])}',
        ),
        (
            CJK,
            r'these pages hold CJK text',
            r"(?<=: CJK OCR is often wrong) \((?:sojourners' glossary: many entries junk|on an earlier test book's glossary, many entries were junk)\)",
            '',
        ),
        (
            VERTICAL,
            r'OCR_LANG=',
            r'^OCR_LANG=([\w+]+) has no _vert pack, but these pages read better with one',
            lambda m: f'OCR reads these pages in {languages(m[1])}, but they read better with {PACK}',
        ),
        (
            VERTICAL,
            r'OCR_LANG=',
            r'^OCR_LANG=([\w+]+) has no _vert pack',
            lambda m: f'OCR reads these pages in {languages(m[1])}, without {PACK}',
        ),
        *(
            (what, begins, phrase, words)
            for what, begins in ((CJK, r'these pages hold CJK text'), (VERTICAL, r'OCR_LANG='))
            for phrase, words in (
                (r'(?<=of the trial pages, )the _vert packs read', 'the OCR packs for vertical text read'),
                (
                    r': add the matching _vert pack, e\.g\. OCR_LANG=jpn_vert\+jpn\+eng, kor_vert\+kor\+eng or chi_tra_vert\+chi_tra\+eng',
                    ': read them again with the OCR pack for vertical text of their language',
                ),
                (r'Only the _vert packs read the text on', 'Only the OCR packs for vertical text read the text on'),
                (
                    r'(?<=look whether it is vertical there), and add the matching _vert pack if so',
                    ', and read it again with that pack if so',
                ),
            )
        ),
        (
            'Text layer',
            r'OCR and the text layer partly disagree ',
            r'; FORCE_OCR=1 would replace the text with OCR text$',
            '',
        ),
        (
            'Text reordered by auto-tagging',
            r'on these pages the text holds exactly the same characters',
            r'(?<=the moved fragments are listed in )intake\.json and review\.md',
            "the run's intake record and in this report",
        ),
        (
            'Private-use characters',
            r'\d+ characters on \d+ pages of the text layer ',
            r'Ranges in intake\.json; first (\d+) pages listed$',
            r"Every range is in the run's intake record; the first \1 pages are listed",
        ),
        (
            'OCR layer: diacritics',
            r'the page images show diacritics ',
            r'\(REOCR=1 with OCR_LANG; in the app, choose',
            '(in the app, choose',
        ),
        (
            'OCR language',
            r'Chinese, Japanese or Korean text was found, ',
            r'Set OCR_LANG to an installed CJK pack \(e\.g\. chi_tra\+eng, jpn\+eng or kor\+eng\) and run again',
            'Run the book again with Chinese, Japanese or Korean as the OCR language',
        ),
        ('Force OCR', r'FORCE_OCR=1: ', r'^FORCE_OCR=1: every page is now', 'Every page is now'),
        ('OCR off', r'OCR=off: ', r'^OCR=off: these', 'OCR was turned off. These'),
        ('OCR layer: CJK missing', r'The page images show ', r'(?<=The text was read again) \(REOCR=1\)$', ''),
        (
            'Re-OCR',
            r'REOCR=1, but ',
            r'^REOCR=1, but no page',
            'The existing OCR text was to be read again, but no page',
        ),
        (
            'Re-OCR',
            r'REOCR_PAGES names only ',
            r'^REOCR_PAGES names only pages with',
            'The pages chosen to be read again are all pages with',
        ),
        (AGAIN, r'REOCR(?:_PAGES|=1): ', r'^REOCR(?:_PAGES|=1): the existing', 'The existing'),
        (
            AGAIN,
            r'REOCR(?:_PAGES|=1): ',
            r'(?<=The old text is kept) in old_ocr_layer\.json\.gz(?=\.)',
            " with the run's files",
        ),
        (
            AGAIN,
            r'REOCR(?:_PAGES|=1): ',
            r'(?<= was replaced by a new OCR reading) \(([\w+]+)\)',
            lambda m: f' in {languages(m[1])}',
        ),
        (
            f'{AGAIN}: little or no text',
            r'on these pages the new OCR reading found less than half ',
            r'(?<=\(the old text is kept) in old_ocr_layer\.json\.gz(?=\))',
            " with the run's files",
        ),
    )
)


def plain_why(note: dict[str, Any]) -> str:
    """The `why` of one of intake's notes, for the report. The note itself is not changed."""
    saved = str(note.get('why') or '')
    said = saved
    for what, begins, phrase, words in OLD:
        if note.get('what') == what and begins.match(saved):
            said = phrase.sub(words, said, count=1)
    return said
