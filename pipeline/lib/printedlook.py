"""printedlook.py: how a heading is printed, in the digest beside its size and bold share (#227, 08a).

Two ranks of headings are often printed in one size and one weight: "Problems with Technology" in bold, "Lag" below it in bold italics. The AI
got only size and bold share, so it gave both one level. This adds what tells them apart:

    look(chars, text)   {'font', 'italic', 'caps'} of a line: the name of the font most of it is set in, without the letters a PDF adds in front;
                        the share set in an italic font; the share of its letters that stand in words printed all in capitals
    FORMAT              what the AI is told about them

It only describes. No level, tag or text is changed because of it, and an answer saved before these fields existed stays usable as it is.
"""

import collections, re

ADDED = re.compile(r'^(?:[A-Z]{6}\+)+')  # a subset's prefix: "ABCDEF+MinionPro-It"
ITALIC = re.compile(
    r'Ital|italic|ITALIC|(?i:obliq|[-,][a-z]*(?<!dig)(?<!cap)ital)|[-,][A-Za-z]*It(?![a-z])'
)  # "MinionPro-It", "MinionPro-BoldIt", "SERIF-ITAL" and "OBLIQUE" too, "Digital" not
FORMAT = (
    '. size, bold, italic, caps and font say how it is printed: bold and italic are the share set in such a font, caps is the share of its letters in words all '
    'in capitals, font is the one most of it is set in. On a scan the text recognition guesses the font'
)


def font(name):
    return ADDED.sub('', str(name or '')).strip() or None


def is_italic(name):
    return bool(ITALIC.search(font(name) or ''))


def caps(text):
    """Of the letters that have a small form, the share in words with no small letter. A single letter ("I", "A") counts only when there is no longer word."""
    words = [[c for c in w if c.lower() != c.upper()] for w in re.findall(r'[^\W\d_]+', text or '')]
    words = [w for w in words if len(w) > 1] or [w for w in words if w]
    n = sum(map(len, words))
    return round(sum(len(w) for w in words if all(c == c.upper() for c in w)) / n, 2) if n else 0.0


def look(chars, text):
    """chars: pdfplumber's characters of the line; text: the line as it reads. None for each when nothing prints, like size and bold."""
    names = [c.get('fontname') for c in chars if (c.get('text') or '').strip()]
    if not names:
        return {'font': None, 'italic': None, 'caps': None}
    return {
        'font': collections.Counter(map(font, names)).most_common(1)[0][0],
        'italic': round(sum(map(is_italic, names)) / len(names), 2),
        'caps': caps(text),
    }
