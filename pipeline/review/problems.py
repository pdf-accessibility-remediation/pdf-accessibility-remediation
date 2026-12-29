"""review/problems.py: the check's verdict on the reviewed order, each problem on the card it belongs to.

probs, open_ = problems(R, ai_wo, items, decisions, additions, adds)    {fields, conflicts, unplaced, …} and the gaps left
fix(why, pages)                                                         what to do about a reason, in the page's words
"""

import copy, json, os, re
from typing import Any, NamedTuple

from lib import (
    glyphtext,
    headgroups,
    headlist,
    keeplines,
    keptscans,
    labeljoin,
    langtag,
    latetext,
    morenumbers,
    ocrwords,
    readorder,
    ruleheads,
    workorder_check,
)
from review import approvals
from review.basics import load
from review.decisions import add_entries, apply_decisions
from review.dictrule import apply_dictionary_rule
from review.gaps import gaps, heads_of


def card_of(items: list[dict], entry: dict) -> str | None:
    """The id of the card a dropped entry ({where, item, why}) came from, or None: the items under the same key (and field),
    then the one whose target is named in the dropped entry."""
    parts = str(entry.get('where') or '').split('.')
    same = [
        it
        for it in items
        if it['loc']
        and it['loc'][0] == parts[0]
        and (len(parts) < 2 or len(it['loc']) < 2 or str(it['loc'][1]) == parts[1])
    ]
    if len(same) == 1:
        return same[0]['id']
    text = json.dumps(entry.get('item'), ensure_ascii=False)
    hits = [
        it
        for it in same
        if it['id'].partition(':')[2]
        and (
            json.dumps(it['id'].partition(':')[2], ensure_ascii=False) in text
            or json.dumps(it.get('ai'), ensure_ascii=False) == text
        )
    ]
    return hits[0]['id'] if len(hits) == 1 else None


# What to do about each reason the check (lib/workorder_check.py) or add_entries gives, for the page: sentence case, no
# file names. Keyed by the reason with its numbers as N (_key); {pages} is the book's page count, {moves} the most
# section moves a work order may hold. A reason with no entry is shown as it is (test_review_core pins that none is missing).
# review 11 M2 (Patrick's wording): one text per finding, each opening with what was found; shown without the generic
# "This is the AI's choice" tail ('tail': False), which repeated its last sentence
ALT_KEEP = 'Keep this text as my choice'  # #227: the button under such a message (review/page.html)


def alt_copies_fix(q: dict) -> str:
    """#227: the message on the card of an alt text refused for its copied words (q: keptscans.quote): what was found, the way around
    it, then keeping it where that is offered."""
    pct = keptscans.share_words(q['share'])
    if q['by'] == 'share':
        t = f'{"More than half" if round(100 * q["share"]) > 51 else "About half"} of this alt text ({pct}) repeats words printed on the page (marked above), '
    else:
        t = f'This alt text repeats a passage of {q["run"]} characters printed on the page (marked above, spaces not counted), '
    t += "so it is not written into the PDF. A screen reader may read the marked words twice: here, and in the page's text. "
    if q['keep'] is True:
        t += (
            'To avoid this, select "Change" and take out the marked words. '
            f'If the description needs its quoted words, select "{ALT_KEEP}". '
        )
    elif q['keep'] == 'characters':
        t += (
            "It also holds Chinese, Japanese or Korean characters that the page's OCR text lacks, so it can't be kept as it is. "
            'Select "Change" and describe the picture without them. '
        )
    else:
        t += 'Too much of it is copied for it to be kept as it is. Select "Change" and describe the picture. '
    return t + 'Select "Reject" when the image is only printed text.'


def alt_repeats(share: float, run: int, added: bool = False) -> str:
    """#227: the line on the card of a person's alt text that still copies as much of the page as a refused one (keptscans.still_copies)."""
    n = (
        f'a passage of {run} characters printed on the page (spaces not counted)'
        if run >= keptscans.ALT_COPY_RUN and share < keptscans.ALT_COPY_SHARE
        else f'words printed on the page ({keptscans.share_words(share)})'
    )
    return f'This text {"" if added else "still "}repeats {n}. It is written into the PDF as it is and listed in the report. A screen reader may read those words twice.'


ALT_CJK_FIX = (
    "This alt text holds Chinese, Japanese or Korean characters that the page's OCR text lacks. The AI must not write "
    'the book\'s text, so the alt text can\'t carry them. Select "Change" and describe the picture, or select "Reject" '
    'when the image is only printed text.'
)
FIX = {
    'unknown key': 'The pipeline does not know this decision, so it cannot be applied. Reject it.',
    approvals.AGAIN: 'What is shown has changed since this was approved. Compare it with the page again, then decide.',
    approvals.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who approved this.',
    approvals.ALT_TOO: 'You added a description for this page. Remove it under "Added by You", or keep the page as a picture.',
    approvals.ALT_CARD: 'This page is treated as text, so it has no picture left to describe. Reject the other card, or keep the page as a picture.',
    ruleheads.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    ruleheads.UNKNOWN: 'This heading is no longer among those listed. Select "Clear choice".',
    keeplines.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    keeplines.UNTAGGED: 'This line is not fully tagged, so this choice can\'t be applied. Select "Clear choice". If the line belongs to the text, add a tag for it in the PDF by hand.',
    keeplines.UNKNOWN: 'This line is no longer among those listed. Select "Clear choice".',
    labeljoin.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    labeljoin.UNKNOWN: 'This chapter label is no longer among those listed. Select "Clear choice".',
    morenumbers.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    morenumbers.AGAIN: 'The list of additional page numbers has changed since it was approved. Compare it with the pages again, then decide.',
    morenumbers.UNKNOWN: 'These page numbers are no longer among those offered. Take this choice back, then decide again.',
    latetext.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    latetext.AGAIN: 'This text, or the places to choose from, changed since this was chosen. Compare it with the page again, then choose again.',
    latetext.UNKNOWN: 'This place is no longer among those listed. Select "Clear choice", then choose again.',
    ruleheads.ELSEWHERE: 'Another card already decides the level of this heading. Remove that decision, or select "Clear choice" here.',
    headgroups.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose these lines.',
    headgroups.UNKNOWN: 'A line of this group is no longer among those listed. Select "Undo this choice …" on this group.',
    headgroups.ELSEWHERE: 'Another card already decides the level of one of these lines. Remove that decision, or deselect the line here.',
    headgroups.TWICE: 'One line is selected in two groups. Deselect it in one of them.',
    'unknown obj': 'This points at something the audit did not find in the book. Reject it.',
    'not a single-run figure listed in the digest': 'Only a figure drawn as one image can be hidden as decoration. Reject this choice.',
    'bad regex': 'The text pattern is not valid, so the rule cannot be applied. Reject it.',
    'band must be top, bottom or any': 'The rule must say top, bottom or anywhere on the page. Reject it.',
    'bad page range': 'The pages must be two page numbers from 1 to {pages}, first and last. A rule for running heads may also list three or more pages in rising order. Reject this choice.',
    'needs regex or where: in_figure': 'The rule says neither what text it hides nor that the text is inside a figure. Reject it.',
    'unknown style': 'The book has no such style. Reject this choice.',
    'target not allowed': 'Choose one of the tags in the list.',
    'type not allowed': 'Choose one of the tags in the list.',
    'not a figure or empty alt': 'Write alt text that says what the figure shows. If it needs none, reject this choice instead.',
    'its image was not sent (over --max-images), so the alt was written unseen': 'The AI wrote this without seeing the figure. Look at it and write the alt text.',
    'a blank picture whose image was not sent, so the alt was written unseen': 'Every pixel of this picture is white, so the AI was not sent it and wrote this without seeing it. '
    'Reject this choice, or write the alt text yourself if the page shows something.',
    workorder_check.HEADING_ELSEWHERE: 'The AI left a heading to a person but named another page for it. Look at the level of the heading itself.',
    ocrwords.TOO_MANY: 'The scan may print this word with an ʻokina in one place and without in another, and the AI saw only one place. '
    'Compare the places with the scan. Add a reading only when all of them are printed alike.',
    'not PDF page numbers in range': 'Use page numbers from 1 to {pages}.',
    'not one of the topics': 'The AI did not choose one of the ten topics, so this deferral is listed under "Other".',
    'not a page listed in page_figures': 'The audit did not find this page as a whole-page figure. Reject this choice.',
    'empty alt': 'Write alt text that says what the page shows. If it needs none, reject this choice instead.',
    'its page image was not sent (over --max-images), so the alt was written unseen': 'The AI wrote this without seeing the page. Look at it and write the alt text.',
    'unknown id': 'The audit found no such word. Reject this choice.',
    'its word sheet was not sent': 'The AI did not see this word. Look at the image and type what it says.',
    'empty': 'Type the word as it is printed, or reject this choice to keep the OCR text.',
    'not one word': 'Type one word, with no spaces, of at most 80 characters.',
    'same as the OCR text': 'This is what the OCR already reads. Type the corrected word, or reject this choice.',
    'adds a punctuation mark the OCR text does not have': 'This adds a punctuation mark that the OCR text does not have. Remove the mark. If the page image shows it, use "Correct the text" on that page under "OCR Text".',  # #224
    'too different from the OCR text to be a misreading of it': 'This is too different from what the OCR read to be a misreading of it. Check the word in the image.',
    'not a list or table listed in the digest': 'The audit found no such list or table. Reject this choice.',
    'not a table listed in the digest': 'The audit found no such table. Reject this choice.',
    'also flattened': 'This table is also set to be flattened. Keep one of the two choices and reject the other.',
    'header_rows and header_cols must be whole numbers 0-3': 'Choose 0 to 3 header rows and 0 to 3 header columns.',
    'title_rows and note_rows must be whole numbers 0-3': 'Choose 0 to 3 title rows and 0 to 3 note rows.',
    'group_rows and repeat_rows must list row numbers in the table': 'Group Rows and Repeated Header Rows must list row numbers that are in the table, as shown in the row list, separated by commas.',
    'no header rows or columns': 'Choose at least one header row or column. If the table has no headers, reject this choice.',
    'the same table twice': 'This table is decided twice. Keep one choice and reject or remove the other.',
    'passages must be a list, each with its text': 'The reading does not say which passage of the page it is for, so it cannot be applied. Reject it: the page keeps its OCR text.',  # #227
    'the same page twice': 'This page has two readings. Keep one and reject the other.',
    'kind is haw (Hawaiian) or cjk (Chinese, Japanese, Korean: #119)': 'Reject this reading: its page kind is not one the pipeline reads.',
    'not a BCP 47 language tag': 'Choose a language from the list, or choose Other and type a language tag such as en-US or haw.',
    workorder_check.LIST_FLATTENED: 'One choice keeps this list as a list, and another turns it into paragraphs. Keep one of the two choices and reject the other.',
    'not a list the one-item rule would flatten': 'Nothing would flatten this list, so there is nothing to keep. Reject this choice.',
    'unknown style or direction': 'The book has no such style. Reject this choice.',
    'no such style': 'The book has no such style. Reject this choice.',
    'unknown styles': 'Some styles named here are not in the book. Reject this choice.',
    'not a contents entry': 'The choice does not say which entries make up the table of contents, so it cannot be applied. Reject it.',  # #227
    'standard tag style in toc requires a pages range': 'The choice does not say which pages hold the table of contents, so it could change the whole book. Reject it.',
    'bad page': 'Use a page number from 1 to {pages}.',
    'bad pages': 'Use page numbers from 1 to {pages}: the first and last pages of the section, and the page it is read before.',
    'the audit finds no section read out of place in these pages or where it lands': 'Nothing is read out of place in these pages, or where the section would land. Check the page numbers.',
    'more than N section moves': 'At most {moves} sections can be moved. Reject one of the moves.',
    'its pages overlap another section move': 'These pages overlap another section move. Change the pages of one, or reject one.',
    'it lands inside the pages of another section move': 'This would be read in the middle of another moved section. Change where one of them is read, or reject one.',
    'not something the review can add (a decision the AI made is changed on its card)': 'This can no longer be added. Remove it, and change the choice on its card instead.',
    'added twice': 'This is added twice. Remove one.',
    'already decided: change it on its card': "The AI already decided this. Remove this addition and change the AI's choice on its card.",
    'the AI marked this figure as decoration: reject that decision first': 'The AI marked this figure as decoration. Reject that choice first, or remove this alt text.',
    'a work order holds at most N section moves: change or reject one on its card first': 'At most {moves} sections can be moved. Change or reject one of the other moves first.',
    'empty title': "Type the book's title. An empty title is worse than none: screen readers announce nothing for the document.",  # #59
    'empty spoken text': 'Type what a screen reader should say for this passage, or reject this choice to keep the printed text.',
    'the first page is after the last': 'The first page comes after the last. Put the lower page number first.',
    'it lands inside its own pages': 'The section would be read before itself. Choose a page outside its own pages, or reject the move.',
    'the same order marks this figure as decoration': 'This figure is also marked as decoration. Keep the alt text or the decoration choice, and reject the other.',
    # "Add a word form" (#176 round 08, item 13): review/core.add_form and review/addform.chosen
    "the PDF's text can't be searched here": "This word form can't be checked here. Remove it, and add it again on the review page.",
    'not a language tag the PDF can take': 'Choose a language from the list, or a valid tag under "Custom tag".',
    'already listed': 'This word form is already listed. Remove this addition and decide the word form in its row.',
    'not in the PDF': "This word form is no longer found in the PDF's text. Remove it.",
    'no places chosen': 'Select at least one place, or remove this word form.',
    'a place is no longer in the PDF': "A place chosen for this word form is no longer in the PDF's text. Remove the word form and add it again.",
    "a place can't take a language tag": "A place chosen for this word form can't take a language tag. Remove the word form and add it again.",
    'overlaps another added word form': 'A place of this word form is also a place of another added word form. Remove one of the two.',
    'overlaps the word form "X", which you tagged': 'A place of this word form overlaps a word form you tagged. Remove this addition, or change its places to leave that word form out.',
    'overlaps the word form "X", which is tagged': 'A place of this word form overlaps a word form that is tagged. Remove this addition, or change its places to leave that word form out.',
    "this run's language tags are in an older form": "This run's language tags were made by an older version of the pipeline, so no word form can be added. Remove it.",
}
# #82: a table reading that doesn't fit the table, by the code lib/tablegrid.py gives (every code in tablegrid.CODES needs one:
# test_review_problems pins it). {row} is the row counted from 1, as the reviewer counts it (the work order counts from 0).
TABLE_FIX = {
    'row_not_in_table': 'Row {row} is named in Group Rows or Repeated Header Rows but is not in the table. Change it, or reject this choice.',
    'no_data_rows': 'The title, header and note rows leave no data rows in this table. Choose fewer title, header or note rows, or reject this choice.',
    'not_one_thing': 'Row {row} is read as a title, note or group row but holds more than one thing. Change Title Rows, Note Rows or Group Rows, or reject this choice.',
    'outside_data_rows': 'Row {row} is read as a group or repeated header row but is not among the data rows. Change Group Rows or Repeated Header Rows, or reject this choice.',
    'empty_group_row': 'Row {row} is read as a group row but is empty. Take it out of Group Rows, or reject this choice.',
    'group_and_repeat': 'Row {row} is in both Group Rows and Repeated Header Rows. Keep it in one of them.',
    'removed_row_spans_down': "A cell in row {row} reaches down into the next row, so that row can't be taken out of the table as a title or note. Lower Title Rows or Note Rows, or reject this choice.",
    'header_spans_into_data': 'A header cell in row {row} reaches down into the data rows. Change the number of header rows so the cell stays inside them, or reject this choice.',
    'too_few_columns': 'Row {row} has no more cells than there are header columns, so it would have no data cells. Choose fewer header columns, or reject this choice.',
    'span_across_header_cols': 'A cell in row {row} reaches across the edge of the header columns. Change the number of header columns, or reject this choice.',
    'span_into_removed_row': "A cell in row {row} reaches into a title or note row, so that row can't be taken out of the table. Lower Title Rows or Note Rows, or reject this choice.",
    'not_only_cells': "Row {row} is read as a title or note row but holds something other than cells, so it can't be taken out of the table. Lower Title Rows or Note Rows, or reject this choice.",
    'link_in_removed_row': "Row {row} is read as a title or note row but holds a link, so it can't be taken out of the table. Lower Title Rows or Note Rows, or reject this choice.",
    'has_caption': "The table already has a caption, so its title rows can't become one. Set Title Rows to 0, or reject this choice.",
    'no_page_in_removed_row': "The text of row {row}, read as a title or note, has no page in the tag tree, so it can't be taken out of the table. Lower Title Rows or Note Rows, or reject this choice.",
}
# choices that clash, not one bad value
CONFLICT = {
    'also flattened',
    workorder_check.LIST_FLATTENED,
    'the same table twice',
    'more than N section moves',
    'its pages overlap another section move',
    'it lands inside the pages of another section move',
    'added twice',
    'already decided: change it on its card',
    'the AI marked this figure as decoration: reject that decision first',
    'a work order holds at most N section moves: change or reject one on its card first',
    'the same order marks this figure as decoration',
    ruleheads.ELSEWHERE,
    headgroups.ELSEWHERE,
    headgroups.TWICE,
}


def _key(why):
    # review 11 L4
    return re.sub(
        r'the word form ".*?", which', 'the word form "X", which', re.sub(r'(more than|at most) \d+', r'\1 N', str(why))
    )


def fix(why: str, pages: int, code: str | None = None, row: int | None = None) -> str:
    """What to do about a reason, for the page. A table reading that doesn't fit comes with its code and row (from 0)."""
    if code in TABLE_FIX:
        return TABLE_FIX[code].format(row=row + 1 if isinstance(row, int) else '')
    t = FIX.get(_key(why))
    return t.format(pages=pages, moves=readorder.MAX_MOVES) if t else str(why)[:1].upper() + str(why)[1:] + '.'


def languages() -> list[list[str]]:
    """The language list for the page's Language field: [[tag, name], …] by name, from lib/langtag.py's names, with
    English (US) and (UK) beside English. A tag not in it is typed under Other."""
    named = {**langtag.NAMES, 'en-US': 'English (US)', 'en-GB': 'English (UK)'}
    return sorted(([t, n] for t, n in named.items()), key=lambda x: x[1])


class _Order(NamedTuple):
    """The reviewed work order as the check read it, with what the passes below look up in it."""

    wo: dict  # each entry carries its card's id under "_card"
    digest: dict
    pages: int  # the book's page count
    items: list
    ids: set  # every card and every addition the page can name
    moves: list
    tables: list
    decisions: dict
    set_in: dict


def _marked(ai_wo, items):
    """A copy of the AI's work order in which each entry a card holds names that card."""
    marked = copy.deepcopy(ai_wo)
    for it in items:
        x = marked
        try:
            for k in it['loc'] or [None]:
                x = x[k]
        except (KeyError, IndexError, TypeError):
            x = None
        if isinstance(x, dict):
            x['_card'] = it['id']
    return marked


def _card(o, d):
    """The card a dropped entry belongs to, or None."""
    it, w = d.get('item'), str(d.get('where') or '')
    if isinstance(it, dict) and it.get('_card'):
        return it['_card']
    if w.startswith('document.'):
        return next((c for c in (w, f'add:document:{w[9:]}') if c in o.ids), None)
    if w == 'rolemap' and isinstance(it, dict) and len(it) == 1:
        s = next(iter(it))
        return next((c for c in (f'rolemap:{s}', f'add:rolemap:{s}') if c in o.ids), None)
    return card_of(o.items, d)


def _origin(o, c):
    """Whose choice a card holds: review, earlier or ai (see problems)."""
    if c.startswith('add:'):
        return 'review'
    if (o.decisions.get(c) or {}).get('status') == 'changed':
        return 'earlier' if c in o.set_in else 'review'
    return 'ai'


def _page_ok(o, p):
    return isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= o.pages


def _whole_move(o, m):
    """True when a section move names two pages and a landing page that are all in the book."""
    ps = m.get('pages') if isinstance(m, dict) else None
    return bool(
        isinstance(ps, list) and len(ps) == 2 and all(_page_ok(o, p) for p in ps) and _page_ok(o, m.get('before_page'))
    )


def _others(o, why, it):
    """The other cards a clash names."""
    if why in ('its pages overlap another section move', 'it lands inside the pages of another section move'):
        (a, b), c = it['pages'], it['before_page']
        return [
            m.get('_card')
            for m in o.moves
            if m is not it
            and _whole_move(o, m)
            and (
                (a <= m['pages'][1] and m['pages'][0] <= b)
                if why.startswith('its')
                else (m['pages'][0] <= c <= m['pages'][1] or a <= m['before_page'] <= b)
            )
        ]
    if why.startswith('more than'):
        return [m.get('_card') for m in o.moves if m is not it]
    if why == 'the same table twice':
        return [t.get('_card') for t in o.tables if t is not it and t.get('obj') == it.get('obj')]
    if why in ('also flattened', workorder_check.LIST_FLATTENED):
        return [f'flatten:{it.get("obj")}']
    if why == 'the same order marks this figure as decoration':
        return [f'artifacts.elements:{it.get("obj")}']  # #59
    return []


def _wrong_parts(o, move):
    """Which of a section move's page boxes are wrong: a, b, before_page."""
    ps = move.get('pages') if isinstance(move.get('pages'), list) and len(move['pages']) == 2 else None
    return ([f for f, v in zip(('a', 'b'), ps) if not _page_ok(o, v)] if ps else ['a', 'b']) + (
        [] if _page_ok(o, move.get('before_page')) else ['before_page']
    )


def _dropped_problems(o, dropped, out):
    """Each entry the check drops: a field, a clash, or no card's."""
    N = o.pages
    for d in dropped:
        why, c = d['why'], _card(o, d)
        if c is None or c not in o.ids:
            out['unplaced'].append(
                {'where': d.get('where'), 'why': why, 'fix': fix(why, N, d.get('code'), d.get('row'))}
            )
            continue
        if _key(why) in CONFLICT:
            cs = list(dict.fromkeys([x for x in _others(o, why, d['item']) if x in o.ids] + [c]))
            out['conflicts'].append({'cards': cs, 'why': why, 'fix': fix(why, N), 'origin': _origin(o, c)})
            continue
        p = {'card': c, 'why': why, 'fix': fix(why, N, d.get('code'), d.get('row')), 'origin': _origin(o, c)}
        if why == 'bad pages' and isinstance(d['item'], dict):
            p['parts'] = _wrong_parts(o, d['item'])
        out['fields'].append(p)


def _alt_problems(o, page_text, out):
    """review 09 M-B: apply.py's alt-text guard, shown on the card before "Finish review". page_text: {page: the page's text}
    for the pages whose text the picture test read."""
    kept = {f['obj']: f for f in o.digest.get('figures') or [] if f.get('kept_by_picture_test')}
    for a in o.wo.get('alt') or []:
        if not isinstance(a, dict):
            continue
        f, c = kept.get(a.get('obj')), a.get('_card')
        if not f or not c or c not in o.ids:
            continue
        text = page_text.get(str(f.get('page')), '')
        # a person's words are written, with a line that says so
        if a.get('changed_by') or str(a.get('why') or '').startswith(('added by ', 'added in review')):
            still = keptscans.still_copies(a.get('alt'), text) if isinstance(a.get('alt'), str) else None
            if still:
                out.setdefault('repeats', []).append(
                    {'card': c, 'say': alt_repeats(*still, added=c.startswith('add:'))}
                )
            continue
        if keptscans.decision(a, text):
            continue  # #227: kept as it is, by a person
        verdict, words = keptscans.alt_verdict(a.get('alt'), text)
        # 102c: a short quoted phrase is no problem here; its card says to check it (alt_quote_notes)
        if verdict == 'refused':
            out['fields'].append(_alt_refused(o, a, c, text, words))


def _alt_refused(o, a, c, text, words):
    """The problem on the card (c) of an alt text the guard refuses."""
    rep = words.startswith('it repeats')
    q = keptscans.quote(a['alt'], text) if rep else None
    return {
        'card': c,
        'origin': _origin(o, c),
        'tail': False,
        'fix': alt_copies_fix(q) if rep else ALT_CJK_FIX,
        **({'keep': True} if rep and q['keep'] is True else {}),  # the button under the message
        'why': (
            "this alt text repeats the page's own printed text"
            if rep
            else "this alt text holds Chinese, Japanese or Korean characters that the page's OCR text lacks"
        ),
    }


def _glyph_problems(o, out):
    """#125 (M3): warn on AI decoration of inline glyph images."""
    glyphs = {f['obj']: f for f in o.digest.get('figures') or [] if f.get('glyph_in_text')}
    if not glyphs:
        return
    for el in (o.wo.get('artifacts') or {}).get('elements') or []:
        if not isinstance(el, dict):
            continue
        f, c = glyphs.get(el.get('obj')), el.get('_card')
        if not f or not c or c not in o.ids or el.get('changed_by') or glyphtext.is_person_why(el.get('why')):
            continue
        out['fields'].append(
            {
                'card': c,
                'origin': _origin(o, c),
                'tail': False,
                'fix': 'Reject this card, then add spoken text or mark it as decoration under "Add a decision".',
                'why': 'this is a tiny glyph image inside running text; the executor refuses AI decoration of it',
            }
        )


def _scan_problems(o, out):
    """#227 (231b): the same for a page scan whose page has no usable text."""
    unreadable = {it['id'] for it in o.items if (it.get('context') or {}).get('unreadable')}
    if not unreadable:
        return
    for el in (o.wo.get('artifacts') or {}).get('elements') or []:
        if (
            not isinstance(el, dict)
            or el.get('_card') not in unreadable
            or el.get('changed_by')
            or str(el.get('why') or '').startswith(('added by ', 'added in review'))
        ):
            continue
        out['fields'].append(
            {
                'card': el['_card'],
                'origin': _origin(o, el['_card']),
                'tail': False,
                'fix': 'Reject this card, then describe the figure or mark it as decoration under "Add a decision".',
                'why': "the text of this page may not be usable, so the picture of the page is not hidden on the AI's decision alone",
            }
        )


def _group_line_cards(o, r, rule_adds):
    """#227: the cards that also decide a line of a refused heading group."""
    lines = set(r.get('lines') or [])
    rule = [t['id'] for t in rule_adds if (t.get('offer') or {}).get('obj') in lines]
    twin = [
        g['_card'] for g in o.wo.get(headgroups.KEY) or [] if g.get('_card') and lines & {x['obj'] for x in g['lines']}
    ]
    return [x for obj in sorted(lines) for x in (f'retype:{obj}', f'add:retype:{obj}')] + rule + twin


def _refused_others(o, aid, why, rule_adds):
    """The other cards that a refused addition (aid) clashes with."""
    kind, _, target = aid[4:].partition(':')
    if why == ruleheads.ELSEWHERE:
        obj = next(((t.get('offer') or {}).get('obj') for t in rule_adds if t['id'] == aid), None)
        return [f'retype:{obj}', f'add:retype:{obj}']
    if why.startswith('already decided'):
        return [f'{kind}:{target}']
    if 'decoration' in why:
        return [f'artifacts.elements:{target}']
    if why.startswith('a work order'):
        return [m.get('_card') for m in o.moves]
    return []


def _refused_problems(o, refused, adds, out):
    """Each addition that add_entries refused: a clash with other cards, or the addition's own field."""
    rule_adds = (adds or {}).get(ruleheads.KIND) or []
    for r in refused:
        aid, why = r['id'], r['why']
        if why in (headgroups.ELSEWHERE, headgroups.TWICE):
            other = _group_line_cards(o, r, rule_adds)
        elif _key(why) in CONFLICT:
            other = _refused_others(o, aid, why, rule_adds)
        else:
            out['fields'].append({'card': aid, 'why': why, 'fix': fix(why, o.pages), 'origin': 'review'})
            continue
        out['conflicts'].append(
            {
                'cards': list(dict.fromkeys([x for x in other if x in o.ids] + [aid])),
                'why': why,
                'fix': fix(why, o.pages),
                'origin': 'review',
            }
        )


def _heading_notes(o, heads, out):
    """The heading notes beside each choice, for a result that lists its headings (heads: gaps.heads_of, or None)."""
    for h in heads or []:  # a level that the reviewer added to a style has its own card
        if h.get('card') not in o.ids and f'add:{h.get("card")}' in o.ids:
            h['card'] = f'add:{h["card"]}'
    if heads is None:
        return
    out['heads'] = headlist.notes(heads)
    ones = headlist.second(heads)
    if len(ones) == 1:
        # the only H1: "What the Check Finds" says so where it was one of several
        out['h1'] = headlist.keys(heads)[id(ones[0])]


def problems(
    R: str,
    ai_wo: dict,
    items: list[dict],
    decisions: dict[str, dict],
    additions: list[dict] | None,
    adds: dict[str, list[dict]] | None,
    reviewer: str = '',
    set_in: dict | None = None,
    forms: Any = None,
    dict_state: dict | None = None,
    earlier: dict | None = None,
) -> tuple[dict[str, Any], list[dict]]:
    """The check's verdict on the reviewed order, card by card, and the gaps left after it: ({fields, conflicts, unplaced}, gaps).
    The order is built as for Finish (apply_decisions, add_entries), each entry marked with its card first, then checked.
      fields:    [{card, why, fix, origin, parts?}]  a card whose own value fails a rule (parts: which of a move's page boxes)
      conflicts: [{cards, why, fix, origin}]         choices that clash (two moves overlap, an addition the AI already decided)
      unplaced:  [{where, why, fix}]                 what the check drops that no card holds: left out, as before; never blocks Finish
      heads:     {card: [{say, links}]}  (only for a result that lists its headings) a skipped level, a second H1, or smaller headings left behind, beside the choice (#227)
      repeats:   [{card, say}]  (only when there are any) a person's alt text that still copies the page's words: a line, never a problem (#227)
    origin: review (changed or added in this review), earlier (set in an earlier session: set_in), ai (the AI's choice, untouched)."""
    # looked up when called, so a replaced core.check is the one that runs
    from review import core

    digest = load(os.path.join(R, '_audit', 'digest.json'))
    wo = apply_decisions(_marked(ai_wo, items), items, decisions, reviewer, earlier)
    if dict_state is not None or ((ai_wo.get('language_parts') or {}).get('dictionary_rule') is not None):
        apply_dictionary_rule(wo, dict_state, reviewer=reviewer)
    refused = add_entries(wo, additions, adds, reviewer, mark=True, forms=forms)
    ids = {it['id'] for it in items} | {
        f'add:{a.get("kind")}:{a.get("target")}' for a in additions or [] if isinstance(a, dict)
    }
    # both lists are taken before the check, which drops entries from the work order
    moves, tables = list(readorder.moves(wo)), list(wo.get('tables') or [])
    o = _Order(wo, digest, digest['source']['pages'], items, ids, moves, tables, decisions, set_in or {})
    for a in (wo.get('alt') or []) + (wo.get('page_figures') or []):  # "." says nothing: the same as an empty text
        if isinstance(a, dict) and isinstance(a.get('alt'), str) and not re.search(r'\w', a['alt']):
            a['alt'] = ''
    out: dict[str, Any] = {'fields': [], 'conflicts': [], 'unplaced': []}
    _dropped_problems(o, core.check(R, wo), out)
    page_text = (load(os.path.join(R, '_audit', 'fulltext.json')) or {}).get('kept_page_text') or {}
    if page_text:
        _alt_problems(o, page_text, out)
    _glyph_problems(o, out)
    _scan_problems(o, out)
    for c, aid in approvals.clashes(items, decisions, additions):
        out['conflicts'].append(
            {
                'cards': [c, aid],
                'why': approvals.ALT_CARD,
                'fix': fix(approvals.ALT_CARD, o.pages),
                'origin': 'review',
            }
        )
    _refused_problems(o, refused, adds, out)
    heads = heads_of(R, wo, digest)
    _heading_notes(o, heads, out)
    return out, gaps(wo, digest, ai_wo, heads)
