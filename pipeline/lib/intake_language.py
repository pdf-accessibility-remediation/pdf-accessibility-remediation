"""intake_language.py: which language the scanned pages may be in, from counts that intake.py has already made (checklist 3.7).

    osd_readable(d)              whether Tesseract's script detection on a page counts as text to read
    scan_sample_order(pages)     which scanned pages to try, and how many
    other_letters(text)          letters of scripts other than Latin, Chinese, Japanese and Korean
    suggest_language(…)          whether a person is asked for the OCR language, and what is suggested

intake.py's scripts_seen() reads the pages. No file is opened, no tool started and no setting read here.
"""

import collections, unicodedata

# Tesseract OSD's script names (5.5.3 says "Korean", not "Hangul")
OSD_SCRIPTS = {
    'Japanese': 'kana',
    'Hiragana': 'kana',
    'Katakana': 'kana',
    'Korean': 'hangul',
    'Hangul': 'hangul',
    'Han': 'han',
    'HanS': 'han',
    'HanT': 'han',
}
VIET_LETTERS = set(chr(o) for o in range(0x1EA0, 0x1EFA)) | set('ĂăĐđƠơƯư')
# This many Vietnamese letters in the sampled text layer: vie reads the 1.2 sample pages
VIET_MIN = 50

# --languages: Tesseract's orientation confidence at or above this = the scanned page has text to read.
#   Calibrated 2026-11-07 on 14 sampled pages of 7 books: text pages 4.7–20 (sojourners' and
#   expedition's Latin pages, a Korean scan 12.8); covers, pictures and Part openers with a few
#   words beside a graphic 0.08–3.4 (ilokano's cover read "Cyrillic", expedition's Part openers
#   "Cyrillic", a dwellings page "Devanagari"); several gave no reading at all. Its script
#   confidence doesn't tell them apart (the Korean scan's is 0.15), so it isn't used. A page under
#   it is "no text to read": OCR'd as English, as before (intake's CJK check still reads every page).
OSD_TEXT_CONF = 4.0
# A reading of a CJK script (Korean, Japanese, Han) counts from this lower confidence (R9, Patrick's
#   test 2026-11-07: a low-resolution Korean newspaper scan, KTimes 1985 8 2, read "Korean" at 1.9,
#   was not asked, and its estimate ran 3.5 minutes to intake's CJK stop before the question came).
#   None of the 14 calibration pages under 4.0 was read as a CJK script; a wrong one costs only a
#   question, with Korean or Japanese suggested and Han never guessed.
OSD_CJK_CONF = 1.5
# --languages (review 06 M2, 2026-12-04): a script read on exactly ONE sampled scanned page is set aside
#   as a stray when the most-read script has at least this many readable pages and either the
#   majority is Latin and the stray is neither Latin nor CJK (teika: 11 Latin pages and one
#   "Cyrillic" reading asked an "other script" question that a Latin book never needed), or the
#   majority is Han and the stray is kana or Hangul (yao-intelligences: Han pages and one "Hangul"
#   reading preselected Korean on a Chinese book). A CJK reading among Latin pages always counts
#   (a few CJK pages in an English book are what the question is for), and so does a script read
#   on 2+ pages or any reading when the majority has fewer pages than this.
STRAY_MAJORITY_MIN = 4
# Text-layer letters before a script counts: a stray CJK character, or the Greek letters of a math book (under 5% of its letters),
#   don't make the language matter
TEXT_CJK_MIN, TEXT_OTHER_MIN, TEXT_OTHER_SHARE = 5, 50, 0.05


def other_letters(text: str) -> collections.Counter:
    """Letters of a script other than Latin, Chinese, Japanese or Korean, by the first word of their Unicode name
    (GREEK, CYRILLIC, ARABIC…). IPA and other Latin extensions are LATIN, so a book with phonetic spellings counts as
    Latin script (--languages only: scripts() is unchanged for intake's own choices)."""
    c = collections.Counter()
    for ch in text:
        if not ch.isalpha():
            continue
        w = unicodedata.name(ch, 'UNKNOWN').split(' ', 1)[0]
        if w not in ('LATIN', 'CJK', 'HIRAGANA', 'KATAKANA', 'HANGUL', 'MODIFIER', 'HALFWIDTH', 'FULLWIDTH'):
            c[w] += 1
    return c


def osd_readable(d: dict) -> bool:
    """#91: whether Tesseract's script reading counts as a scanned page with text to read (shared by scripts_seen and
    suggest_language so the two cannot drift)."""
    return bool(
        (d.get('orient_conf') or 0) >= OSD_TEXT_CONF
        or (OSD_SCRIPTS.get(d.get('script')) and (d.get('orient_conf') or 0) >= OSD_CJK_CONF)
    )


def _midpoint_order(xs: list[int]) -> list[int]:
    """Order remaining pages spread across the list (binary-subdivision midpoint order), never clustered at the front."""
    if not xs:
        return []
    out, q = [], collections.deque([(0, len(xs) - 1)])
    while q:
        lo, hi = q.popleft()
        if lo > hi:
            continue
        mid = (lo + hi) // 2
        out.append(xs[mid])
        if lo <= mid - 1:
            q.append((lo, mid - 1))
        if mid + 1 <= hi:
            q.append((mid + 1, hi))
    return out


def scan_sample_order(scan_pages: list[int]) -> tuple[int, int, list[int]]:
    """#91: (target, max_tries, ordered_pages) for OSD sampling on scanned pages.
    target = min(12, 5 + len(scan_pages) // 25) readable pages; skips up to 3 front and 3 back scanned pages when pages
    remain to spare; spreads the first pass evenly across the interior, then visits remaining interior pages in midpoint
    order and skipped edge pages last; caps total OSD attempts at min(len(scan_pages), target * 2)."""
    n = len(scan_pages)
    if not n:
        return 0, 0, []
    target = min(12, 5 + n // 25)
    trim = min(3, (n - target) // 2) if n > target else 0
    interior = list(scan_pages[trim : n - trim] if trim else scan_pages)
    edges = list(scan_pages[:trim]) + (list(scan_pages[n - trim :]) if trim else [])
    if len(interior) <= target:
        first = list(interior)
    elif target == 1:
        first = [interior[len(interior) // 2]]
    else:
        first = [interior[round(i * (len(interior) - 1) / (target - 1))] for i in range(target)]
    seen = set(first)
    rest = [p for p in interior if p not in seen]
    return target, min(n, target * 2), first + _midpoint_order(rest) + edges


def _script_kind(d: dict) -> str | None:
    """The script of a page's reading. 18-N2 (Patrick, 2026-11-07): a "Japanese" reading under OSD_TEXT_CONF counts as Chinese
    characters: asked, nothing preselected (never guess Japanese vs Chinese)."""
    k = OSD_SCRIPTS.get(d['script'], d['script'])
    return 'han' if k == 'kana' and (d.get('orient_conf') or 0) < OSD_TEXT_CONF else k


def suggest_language(sc: dict[str, int], viet: int, pages: list[dict], others: dict | None = None) -> dict:
    """Whether the OCR language matters for the pages to be OCR'd, and the suggestion (#45 D4, part 1 of #37; Patrick,
    2026-11-07): ask when kana, Hangul, Vietnamese letters, Chinese characters, another script, more than one script, or
    text whose script couldn't be told is seen; don't ask for the Latin script only, or when no text was found on the
    sampled scanned pages (a cover, a picture): those are OCR'd as English, as before. Japanese and Chinese are never
    guessed. pages: osd_detail() per sampled scanned page. "Latin only" and "no text found" are kept apart in `found`."""
    seen = [d for d in pages if osd_readable(d)]
    scan = collections.Counter(_script_kind(d) for d in seen if d.get('script'))
    # review 06 M2: one-page readings against a clear majority (only the question: main()'s found_ and its CJK CHECK keep every
    #   reading, since a missed CJK page costs more there)
    stray = []
    if scan:
        top, n_top = scan.most_common(1)[0]
        if n_top >= STRAY_MAJORITY_MIN:
            for k, n in list(scan.items()):
                if n != 1 or k == top:
                    continue
                if (top == 'Latin' and k not in ('Latin', 'kana', 'hangul', 'han')) or (
                    top == 'han' and k in ('kana', 'hangul')
                ):
                    stray += [
                        {'page': d['page'], 'script': k} for d in seen if d.get('script') and _script_kind(d) == k
                    ]
                    del scan[k]
    unknown = [d['page'] for d in seen if not d.get('script')]
    kana = sc['kana'] >= TEXT_CJK_MIN or scan['kana'] > 0
    hangul = sc['hangul'] >= TEXT_CJK_MIN or scan['hangul'] > 0
    han = sc['han'] >= TEXT_CJK_MIN or scan['han'] > 0
    others = others or collections.Counter()
    n_other = sum(others.values())
    letters = sum(sc[k] for k in ('latin', 'kana', 'hangul', 'han')) + sum(others.values())
    other = (n_other >= TEXT_OTHER_MIN and n_other >= TEXT_OTHER_SHARE * max(letters, 1)) or any(
        k not in ('Latin', 'kana', 'hangul', 'han') for k in scan
    )
    latin = sc['latin'] > 0 or scan['Latin'] > 0
    raw = collections.Counter(_script_kind(d) for d in seen if d.get('script'))
    ev = {
        'sampled_scans': len(pages),
        'scan_pages': pages,
        'scan_scripts': dict(raw),
        'stray_readings': stray,
        'scans_with_no_text': len(pages) - len(seen),
        'text_layer': {k: sc[k] for k in ('kana', 'hangul', 'han', 'latin') if sc.get(k)},
        'text_other_scripts': dict(others),
        'vietnamese_letters': viet,
    }
    # Another script, or one that couldn't be told, is asked about; English is preselected when the text layer is Latin
    english = 'eng' if latin and sc['latin'] >= TEXT_OTHER_MIN else None
    if kana and hangul:
        s, found = None, 'mixed'
    elif kana:
        s, found = 'jpn+eng', 'cjk'
    elif hangul:
        s, found = 'kor+eng', 'cjk'
    elif han:
        s, found = None, 'cjk'
    elif viet >= VIET_MIN:
        s, found = 'vie+eng', 'vietnamese'
    elif other:
        s, found = english, 'other'
    elif unknown:
        s, found = english, 'unknown'
    elif latin:
        s, found = 'eng', 'latin'
    else:
        s, found = 'eng', 'none'
    return {
        'suggestion': s,
        'ask': found not in ('latin', 'none'),
        'found': found,
        'han_only': han and not kana and not hangul,
        'evidence': ev,
    }
