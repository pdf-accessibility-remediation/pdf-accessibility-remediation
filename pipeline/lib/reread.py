"""reread.py: what a new OCR reading of an existing layer lost (#227, checklist 3.1 and 3.6). Local, no model, text only.

A whole-book re-read for Chinese, Japanese or Korean uses other language packs, and Tesseract then reads most superscript note numbers as
punctuation ("word.32" comes back as "word.?*"): on one test book 220 of 233. The old numbers are kept in old_ocr_layer.json.gz.

    note_numbers(old, new) -> (kept, [lost, …]) of one page: the old text's note numbers, by the word they stand after
"""
import re

NOTE = re.compile(r"([^\W\d_]{4,})([.,;:)\]!?\"'”’]{1,3})\s?(\d{1,3})(?=\s|$)")   # after punctuation only: "Chapter 12" and "page 3" are no notes
AFTER = r"([^\w\s]{0,8}\s?[^A-Za-z\s]{0,4})"
LEAST, SHARE = 5, 0.2               # reported from 5 lost numbers on, when they are at least 20% of those that could be compared

def note_numbers(old, new):
    kept, lost = 0, []
    for m in NOTE.finditer(old or ''):
        w = re.findall(r'(?<![^\W\d_])' + re.escape(m[1]) + AFTER, new or '')
        if len(w) != 1: continue                             # the word is missing or repeated: nothing to compare with
        if re.sub(r'\D', '', w[0]) == m[3]: kept += 1
        else: lost.append(m[1] + m[2] + m[3])
    return kept, lost

def notes_lost(old, new):
    """old, new: {page: text}. {'pages': {page: numbers lost}, 'lost', 'compared'} or None when too few to report."""
    pages, kept = {}, 0
    for p, t in old.items():
        k, l = note_numbers(t, new.get(p)); kept += k
        if l: pages[str(p)] = len(l)
    n = sum(pages.values())
    return {'pages': pages, 'lost': n, 'compared': n + kept} if n >= LEAST and n >= SHARE * (n + kept) else None
