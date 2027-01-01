"""What a person presses or ticks is written like a sentence ("Finish review", "Keep this text as my choice"); headings, dialog titles, folds,
labels and statuses stay in Title Case (Patrick, 2026-12-24). The sources are read here, not one drawn page: a button in a state no other test
draws is covered too, and so is one that is added later. A name that should keep its capitals goes into one of the short lists below.

    python -m pytest tests/test_button_names.py -q
"""

import re
from pathlib import Path
import pytest

HERE = Path(__file__).resolve().parents[1]
SOURCES = sorted(
    [p for d in ('lib', 'review', 'webapp') for p in (HERE / d).glob('*') if p.suffix in ('.py', '.js', '.html')]
    + [p for p in HERE.glob('*.py') if re.match(r'app\.|manual_|report|review_', p.name)]
)  # what writes a page: the other steps write logs

NAMES = {
    'Trash',
    'Adobe',
    'Acrobat',
    'Session',
    'Section',
    'Hawaiian',
    'Pidgin',
}  # words with a capital of their own (AI, OCR, PDF have no lowercase letters: never found)
SHOWN = (
    'Not Applicable',
    'Not Reviewed',
    'Deferred',
    'Text Contrast',
    'Run Actions',
    'Session Notes',
    'Small Sections Read Late',
    'Sections',
    'Compare First',
    'Quick View',
    'Figures and Tables Moved',
    'Tables and Lists – Converted to Text',
    'Add a word form',
)  # statuses, sections, cards and boxes a button names
TITLES = {  # titles that open with a verb: dialogs, headings, folds, labels, statuses
    'Add a Book',
    'Add a Decision',
    'Bring Back an Edited PDF',
    'Change Language',
    'Clean Up Space',
    'Clear This PDF',
    'Download Not Available',
    'Find Similar Headings',
    'Finish Review',
    'Go to Page',
    'Keep the Existing OCR Text',
    'Mark as Shipped',
    'Move These PDFs to Trash',
    'Move This Batch to Trash',
    'Move This PDF to Trash',
    'Move This Run to Trash',
    'Move the Selected PDFs to Trash',
    'Put Back',
    'Record Again',
    'Record New Results',
    'Record a Verdict',
    'Record the Results',
    'Reset Every Setting to Its Default',
    'Review Again',
    'Run Details Unavailable',
    'Review Copy',
    'Review First',
    'Review OCR Text',
    'Review Sessions of This Run',
    'Review Without the Missing Suggestions',
    'Run Date',
    'Run Name',
    'Run Record',
    'Set in This Session',
    'Set in a Previous Session',
    'Ship Condition',
    'Show Another Page',
    'Show the Page',
    'Upload Size',
    'Use Document Structure',
    'Use This Tag',
    'View the Accessibility Statement',
}

WORD = r"[A-Za-z][A-Za-z'’]*"
RUN = re.compile(WORD + r'(?:[ -]' + WORD + r')+')
VERBS = (
    'Add Apply Approve Bring Cancel Change Choose Clean Clear Close Continue Delete Discard Dismiss Download Edit End Evaluate Export Find Finish '
    'Get Give Go Hide Keep Leave Load Look Make Mark Move Open Pick Print Put Record Re-run Reject Remove Rename Replace Reset Restore Return '
    'Review Run Save Select Send Set Ship Show Start Stop Suggest Switch Tag Take Test Try Undo Unship Update Upload Use View Write Zoom'
).split()
VERB_FIRST = re.compile(r"""(?<=['"“>])((?:%s)(?: [\w'’-]+?){1,8})(?=\\?['"”<(…:?]| \(|$)""" % '|'.join(VERBS), re.M)
TITLE_CASED = re.compile(r'\b(?:tc|title_case)\(')


def in_title_case(text):
    """The runs of words in `text` with a capital a sentence would not have."""
    for s in SHOWN:
        text = text.replace(s, '|')
    return [
        m[0]
        for m in RUN.finditer(text)
        if any(re.fullmatch(r"[A-Z][a-z'’]+", w) and w not in NAMES for w in re.split('[ -]', m[0])[1:])
    ]


def pressed(t):
    """(place, source) of every button, link, tick and "choose one" line of a source file, the code between its texts included."""
    for m in re.finditer(r'<(button|a|option|label)\b(?:(?!<\1\b).){0,1500}?</\1>', t, re.S):
        s = m[0]
        if m[1] == 'label' and not re.search(r'type="(?:checkbox|radio)"', s):
            continue  # a field's label stays in Title Case
        if m[1] == 'option' and ('value=""' not in s or 'Change Language' in s):
            continue  # a choice; "Change Language" is the list's own label
        if 'name="view"' in s:
            continue  # the views of "Show:" are names, as the statuses they show
        if 'View the Accessibility Statement' in s:
            continue  # a link of reports from before 2026-11-01, taken out when they are shown
        yield m.start(), s
    for m in re.finditer(r"\b(?:radio|opt)\('\w+', '[^'\n]*'", t):
        yield m.start(), m[0]  # the scripts' helpers for one choice of several


def without_left_list(t):
    """page.html without nav(): its links are the names of the page's sections."""
    if 'function nav() {' not in t:
        return t
    a = t.index('function nav() {')
    b = t.index("getElementById('navList').innerHTML = h;", a)
    return t[:a] + '\n' * t.count('\n', a, b) + t[b:]


def wrong(t):
    out = []
    for at, s in pressed(t):
        seen = [re.sub(r'<[^<>]*>', '|', s)] + re.findall(
            r'(?:aria-label|title)="(.*?)(?<!\\)">?', s, re.S
        )  # what is on the page, then its name for a screen reader
        out += [(t.count('\n', 0, at) + 1, x) for y in seen for x in in_title_case(y)]
        if TITLE_CASED.search(s):
            out.append((t.count('\n', 0, at) + 1, 'made Title Case by the code'))
    # a button's name kept in a list or quoted in a sentence: a whole text that opens with a verb, an f-string's own choice of two verbs included
    t = re.sub(r"""(?<=f['"])\{["'](\w+)["'] if [^{}\n]*\}""", r'\1', t)
    return out + [
        (t.count('\n', 0, m.start()) + 1, m[1])
        for m in VERB_FIRST.finditer(t)
        if in_title_case(m[1]) and m[1].rstrip("'") not in TITLES
    ]


@pytest.mark.parametrize('path', SOURCES, ids=lambda p: str(p.relative_to(HERE)))
def test_buttons_links_and_ticks_are_written_like_sentences(path):
    assert wrong(without_left_list(path.read_text(encoding='utf8'))) == []


SMALL = set('a an the and or of to in on for by from with as'.split())


def sentence_headings(t):
    """The headings of plain text in `t` with a word that Title Case would capitalize: a dialog's title keeps its capitals beside a button of the same name."""
    return [
        m[1]
        for m in re.finditer(r'<h[1-6]\b[^<>]*>((?:[^<>{}\'\\]|\\\')+)</h[1-6]>', t.replace("\\'s", '’s'))
        if any(w[0].islower() and w not in SMALL for w in re.findall(WORD, re.sub(r'\(.*?\)', '', m[1])))
    ]


@pytest.mark.parametrize('path', SOURCES, ids=lambda p: str(p.relative_to(HERE)))
def test_headings_and_dialog_titles_stay_in_title_case(path):
    assert sentence_headings(path.read_text(encoding='utf8')) == []


def test_a_dialog_title_like_a_sentence_is_found():
    assert sentence_headings(
        r"""'<h2 id="d">Clear this PDF\'s files</h2><h2>Mark as Shipped</h2><h3>Pages (optional)</h3>'"""
    ) == ['Clear this PDF’s files']


@pytest.mark.parametrize(
    'new',
    [
        '<button type="button">Keep This Line</button>',
        """h += '<button id="' + id + '">' + (on ? 'Undo' : 'Hide the Line Again') + '</button>';""",
        """'<a class="pp-btn" href="' + esc(u) + '">Open the Folder</a>'""",
        '<label><input type="checkbox" id="x"> Also Hide the Others</label>',
        '<select><option value="">Choose a Reason</option></select>',
        '<button type="button" aria-label="Close the List"><span aria-hidden="true">×</span></button>',
        "'<button>' + esc(tc(name)) + '</button>'",
        "f'<button>{E(title_case(name))}</button>'",
        "const NEXT = { retry: ['retry', 'Try the Step Again'] };",
        "radio('pages', 'Only These Pages')",
        """words = f'{"Hide" if open_ else "Show"} the PDF List ({n})'""",
        """'Then press "Save the Changes" to go on.'""",
    ],
)
def test_a_new_button_in_title_case_is_found(new):
    assert wrong(new)


@pytest.mark.parametrize(
    'fine',
    [
        '<button>Finish review</button>',
        '<button>Move to Trash</button>',
        '<a href="#x">Review OCR text</a>',
        '<h2>Finish Review</h2>',
        '<button>Mark 3 checks as Not Applicable</button>',
        '<label for="x">Session Name</label>',
        '<summary>All 62 Additional Page Numbers</summary>',
        "'<h2>' + tc(title) + '</h2><button>Close</button>'",
    ],
)
def test_names_titles_and_sentences_pass(fine):
    assert wrong(fine) == []


def test_the_scan_reads_the_buttons_there_are():
    """A change in how the pages are written must not leave the first test with nothing to read."""
    n = {p.name: len(list(pressed(p.read_text(encoding='utf8')))) for p in SOURCES}
    assert n['page.html'] > 150 and n['panel.js'] > 60 and n['report_html.py'] > 10, n
