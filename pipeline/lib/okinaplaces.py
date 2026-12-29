"""lib/okinaplaces.py: the places where the ʻokina that a reading begins with was not written, and how each report of them reads. No PDF library, no model.

apply.py writes that ʻokina only over a mark that the OCR text has in front of the word (lib/ocrwords.at_its_mark). Elsewhere a place is either

    partly corrected    the rest of the reading was written: 'aina aina with the reading ʻāina gives ʻāina āina
    unchanged           nothing else in the reading differs: 'Olena Olena with ʻOlena gives ʻOlena Olena

and either there is no mark, or the mark that is there opens a quotation and stays. The log counts what was written ('found' of ocr_words.by_form, which
verify.py holds against the PDF), so a partly corrected place is one of them. What a person reads names each place once.

    log_rows(counted)               apply.py's log: ocr_words.okina_left_out, [{text, page, how, why, places}]
    left_out(log_words, text)       the same rows, those of single places included (by_place), of one form or of all
    full(log_words)                 how many places have the whole reading, single places not counted
    counts(form, log_words)         (places with the whole reading, places that the form has in text a screen reader meets)
    one_by_one(form, log_words)     how many more were read one by one
    row_end, table_cell, card, place_says, place_line, reasons      the words for review.md's check, its table, the word's card, a single place's
                                    card, its line in review.md and the pipeline's own list

A log from before these rows were kept has only `no_mark`, the number of places of both kinds.
"""

from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any

PARTIAL, UNCHANGED = 'partial', 'unchanged'  # how
NO_MARK, QUOTATION = 'no_mark', 'quotation'  # why
KEY = 'okina_left_out'  # in the log's ocr_words, and in a by_place row: its `how`
ASKED = 'crop_reads'  # in such a by_place row: the reading of its crop, whole. Its `reads` is what was written, which verify.py holds against the PDF

SINCE = {NO_MARK: 'since the OCR text has no mark for it', QUOTATION: 'since the mark there opens a quotation'}
GROUPS = [(how, why) for how in (PARTIAL, UNCHANGED) for why in (NO_MARK, QUOTATION)]

Row = dict[str, Any]


def _some(count: int) -> str:
    return f'{count} place{"" if count == 1 else "s"}'


def log_rows(counted: Counter) -> list[Row]:
    """counted: {(form, page, how, why): places}."""
    return [
        {'text': text, 'page': page, 'how': how, 'why': why, 'places': places}
        for (text, page, how, why), places in sorted(counted.items())
        if places
    ]


def left_out(log_words: dict[str, Any], text: str | None = None, single: bool = True) -> list[Row]:
    rows = [row for row in log_words.get(KEY) or [] if isinstance(row, dict)]
    if single:
        rows += [
            {'text': row['text'], 'page': row['page'], 'how': row[KEY], 'why': NO_MARK, 'places': 1}
            for row in log_words.get('by_place') or []
            if row.get(KEY)
        ]
    return [row for row in rows if text is None or row['text'] == text]


def _count(rows: Iterable[Row], how: str | None = None, why: str | None = None) -> int:
    return sum(row['places'] for row in rows if how in (None, row['how']) and why in (None, row['why']))


def full(log_words: dict[str, Any]) -> int:
    written = sum(row.get('found') or 0 for row in log_words.get('by_form') or [])
    return written - _count(left_out(log_words, single=False), PARTIAL)


def full_single(log_words: dict[str, Any]) -> int:
    """The places corrected one by one that have their whole reading: never part of a form's own count."""
    return sum(row['outcome'] == 'placed' and not row.get(KEY) for row in log_words.get('by_place') or [])


def _own(form: Row, log_words: dict[str, Any] | None) -> list[Row]:
    return left_out(log_words, form.get('text', ''), single=False) if log_words else []


def counts(form: Row, log_words: dict[str, Any] | None = None) -> tuple[int, int]:
    """form: a row of by_form. #224: review.md, its checks and the word's card all count from here. A record from before not_placed was kept says nothing
    is left."""
    rows = _own(form, log_words)
    done = (form.get('found') or 0) + (form.get('in_page_readings') or 0) - _count(rows, PARTIAL)
    return done, done + _count(rows) + (form.get('not_placed') or 0)


def one_by_one(form: Row, log_words: dict[str, Any] | None = None) -> int:
    """How many places of a form were read one by one, but for those named as places without the ʻokina."""
    rows = left_out(log_words, form.get('text', '')) if log_words else []
    return (form.get('single_places') or 0) - (_count(rows) - _count(_own(form, log_words)))


def row_end(log_words: dict[str, Any], pages_text: Callable[[list[int]], str]) -> str:
    """The end of the report's row about OCR words. Each part is listed as an item of its own too, which lib/glance.py knows by these words."""
    rows, old = left_out(log_words), log_words.get('no_mark')
    if old and not rows:
        return f' · no ʻokina added in {_some(old["places"])}: {pages_text(old["pages"])}'
    said = ''
    for how, words in ((PARTIAL, 'corrected except for the ʻokina in'), (UNCHANGED, 'no ʻokina added in')):
        if count := _count(rows, how):
            said += f' · {words} {_some(count)}: {pages_text(sorted({r["page"] for r in rows if r["how"] == how}))}'
    return said


def table_cell(form: Row, log_words: dict[str, Any]) -> str:
    """The places of a form for review.md's table: those with the whole reading, then those without the ʻokina, then those read or left one by one."""
    done, all_ = counts(form, log_words)
    written = done - (form.get('in_page_readings') or 0)
    rows = left_out(log_words, form['text'])
    said = [
        f'{done} of {all_}'
        if form.get('not_placed')
        else str(written)
        if written
        else 'on pages read whole'
        if form.get('in_page_readings')
        else 'hidden'
        if form.get('hidden')
        else '',
        f'{single} read one by one' if (single := one_by_one(form, log_words)) else '',
        f'{form["unread_places"]} left as the OCR read it' if form.get('unread_places') else '',
    ]
    words = {PARTIAL: 'corrected except for the ʻokina', UNCHANGED: 'without the ʻokina'}
    said += [f'{n} {words[how]}, {SINCE[why]}' for how, why in GROUPS if (n := _count(rows, how, why))]
    if form.get('no_mark') and not rows:
        said.append(f'{form["no_mark"]} {words[UNCHANGED]}, {SINCE[NO_MARK]}')
    return ', '.join(filter(None, said)) or '**not found**'


CARD = {
    (PARTIAL, NO_MARK): 'Corrected except for the ʻokina in {}: the OCR text has no mark for one there.',
    (PARTIAL, QUOTATION): 'Corrected except for the ʻokina in {}: the mark there opens a quotation and was kept.',
    (UNCHANGED, NO_MARK): 'No ʻokina was added in front of the word in {}: the OCR text has no mark for one there.',
    (
        UNCHANGED,
        QUOTATION,
    ): 'No ʻokina was added in front of the word in {}: the mark there opens a quotation and was kept.',
}


def card(form: Row, log_words: dict[str, Any] | None = None) -> list[str]:
    """The sentences for the word's card on the review page."""
    rows = left_out(log_words, form.get('text', '')) if log_words else []
    if form.get('no_mark') and not rows:
        return [CARD[UNCHANGED, NO_MARK].format(_some(form['no_mark']))]
    return [CARD[group].format(_some(n)) for group in GROUPS if (n := _count(rows, *group))]


PLACE = {
    PARTIAL: 'Corrected in this place except for the ʻokina: the OCR text has no mark for one there.',
    UNCHANGED: 'Left as the OCR read it: the OCR text has no mark for the ʻokina there.',
}


def place_says(row: Row, usual: dict[str, str]) -> str | None:
    """What the last result did with one place of a form. usual: {its outcome: the sentence}."""
    return PLACE.get(row.get(KEY)) or usual.get(row['outcome'])


def place_line(row: Row, form_reads: str | None, usual: dict[str, str]) -> str | None:
    """review.md's line on one place of a form, after its page. None for a place that was corrected as its form was (form_reads): it is only counted. A place
    without its first ʻokina is never one of those, also when what was written there is the form's reading."""
    if row['outcome'] == 'placed' and not row.get(KEY) and row['reads'] == form_reads:
        return None
    read = (
        'has no reading of its own.'
        if row.get('unread')
        else f'was read from its own crop, as "{row.get(ASKED) or row["reads"]}".'
    )
    return f'"{row["text"]}", number {row["nth"]} of this word on the page, {read} {place_says(row, usual)}'


def reasons(rows: list[Row]) -> str:
    """For the one item of the pipeline's own list: each word with its pages, under what became of it and why."""
    heads = {PARTIAL: 'Corrected except for the ʻokina', UNCHANGED: 'Not changed'}
    parts = []
    for how, why in GROUPS:
        words: dict[str, set[int]] = {}
        for row in rows:
            if (row['how'], row['why']) == (how, why):
                words.setdefault(row['text'], set()).add(row['page'])
        if words:
            listed = ', '.join(
                f'"{text}" ({", ".join(f"PDF {page}" for page in sorted(pages))})' for text, pages in words.items()
            )
            parts.append(f'{heads[how]}, {SINCE[why]}: {listed}.')
    return ' '.join(parts)
