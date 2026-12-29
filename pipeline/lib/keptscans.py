"""lib/keptscans.py: page scans that intake's picture test kept as figures (#128, review 04 decision 4), and the guard on
their alt text (review 06 H2).

A whole-page scan under OCR text is decoration on a page of text; intake keeps it as a Figure when the image holds more than
text (a plate, a map, a photo page: SCAN_TEXT_INK). The audit marks those figures in the digest (kept_by_picture_test), so
the AI describes the picture instead of artifacting it as the page scan (prompts workorder_v12, figures_v2). Text pages land
there too (no line separates the pages), so the executor refuses alt text that transcribes the page's text (alt_verdict,
one rule for apply.py and the review page). Copied text is counted in runs of ALT_SHARED_RUN or more characters (white space
removed; letter case and the form of quotation marks and accents ignored) that are also in the page's OCR text:

  - refused: half the alt text (ALT_COPY_SHARE) or more lies in such runs, or one run is ALT_COPY_RUN characters or more. The
    alt would repeat text a screen reader already reads, and text the AI must never write (sponsor rule 1);
  - refused: a run of ALT_CJK_RUN or more Chinese, Japanese or Korean characters that the page's OCR text lacks: on a page
    whose CJK a person kept out of the layer (KEEP_CJK_PAGES), the alt would be the only copy of that text, transcribed by the AI;
  - written, and listed for a person to check: any shorter copied run. A description quotes a printed phrase (a caption,
    a name, a place) that the OCR text holds (Patrick, 2026-12-20; on 30 scanned books 386 of 391 alt texts the old any-run
    rule refused were descriptions that quoted their caption: handoff/227-deferrals/102c). The limit for one run was 50
    characters until 2026-12-24 (#227): 33 of the 48 texts it refused on 107 books were descriptions with one longer quote.

Refused alt text is not replaced (apply.py never invents alt text): the figure is left without alt and listed for a person. A text a
person wrote or changed is never refused; one that still copies that much is noted (still_copies).

On a page whose text intake found unusable (printed sideways or upside down, or in pieces: unreadable()), the page scan is all there is, so the
executor doesn't hide it as decoration on the AI's word (#227). The copy test above can't tell copied text there: it has no good text to compare with.
"""

import difflib, functools, os, re, json, hashlib, unicodedata
from lib import sideways

ALT_SHARED_RUN = 20  # a copied run this long counts (and alone is listed to check)
ALT_COPY_SHARE = 0.5  # refused when this share of the alt text, or more, is copied
ALT_COPY_RUN = 80  # refused when one copied run is this long or more (a long sentence)
ALT_KEEP_SHARE = 0.8  # a person can keep a refused text as it is up to this share (#227)
ALT_CJK_RUN = 6
PAGE_SCAN_AREA = 0.8  # a Figure covering this share of the visible page or more is the page scan (audit.py marks it)


def covers_page(box, vis):
    """box (x0, top, x1, bottom: the Figure's images on its page) covers PAGE_SCAN_AREA or more of the visible area vis,
    measured as audit.py measures area_pct (clipped to vis, rounded to 0.1%), so apply.py's guard and the audit's marker
    agree on which Figure is the page scan (review 11 L1)."""
    vx0, vt, vx1, vb = vis
    part = max(min(box[2], vx1) - max(box[0], vx0), 0) * max(min(box[3], vb) - max(box[1], vt), 0)
    return round(100 * part / max(max(vx1 - vx0, 0) * max(vb - vt, 0), 1), 1) >= 100 * PAGE_SCAN_AREA


_CJK = re.compile(r'[぀-ヿ㐀-䶿一-鿿가-힯豈-﫿\U00020000-\U0002fa1f]')


def _record(src):
    """The intake.json beside src (run_api.sh's _intake/intake.pdf), or None."""
    if os.path.basename(src) != 'intake.pdf':
        return None
    try:
        j = json.load(open(os.path.join(os.path.dirname(os.path.abspath(src)), 'intake.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return j if isinstance(j, dict) else None


def _this_file(src, j):
    """The record's result is src itself (its sha256)."""
    h = hashlib.sha256()
    with open(src, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest() == (j.get('result') or {}).get('sha256')


def unreadable(src):
    """{page: 'sideways', 'upside_down' or 'pieces'} of the scanned pages whose text intake found unusable (sideways.unreadable), so that their page scan is
    not hidden as if the text said the same: #227, checklist 8.1. From the same record as from_intake(), under the same conditions."""
    j = _record(src)
    if not j or not any(sideways.kinds(j.get(k)) for k in ('ocr_layer_test', 'ocr')) or not _this_file(src, j):
        return {}
    doc = []

    def text(p):
        import pypdfium2 as pdfium
        from lib import pdfium_fix  # noqa: F401

        if not doc:
            doc.append(pdfium.PdfDocument(src))
        return doc[0][p - 1].get_textpage().get_text_range() if p <= len(doc[0]) else ''

    out = sideways.unreadable(j, text)
    if doc:
        doc[0].close()
    return out


UNREADABLE_WHY = {
    'sideways': 'the page is printed sideways, and its text is missing or in no order',  # a clause: the log, the report and the review page
    'upside_down': 'the page is printed upside down, and its text is missing or in no order',
    'pieces': "the page's text may be in pieces",
}


def from_intake(src):
    """{page: {ink_outside_text, reason?, text_unusable?}} of the page scans intake kept as figures, read from the intake.json beside src
    (run_api.sh's _intake/intake.pdf) only when that record's result is this file (its sha256); {} otherwise (a tagged
    book, INTAKE=off, a file edited since). ink_outside_text is None for a page kept without being measured; reason is
    "kept by a person" for a page in KEEP_CJK_PAGES (review 08, decision 5: kept whatever its ink); text_unusable is 'sideways',
    'upside_down' or 'pieces' for a page of text kept because its text is not usable (#227; not a `reason`: lib/textpages.py reads
    any reason as a person's). The PDF is hashed only when the record names kept page scans (review 08 L8)."""
    j, out = _record(src), {}
    if not j:
        return {}
    for d in (
        (j.get('page_scans') or {}).get('kept_as_figure') or {},
        (j.get('ocr') or {}).get('scan_images_kept_as_figure') or {},
    ):
        for k, v in d.items():
            if str(k).isdigit():
                out[int(k)] = {'ink_outside_text': v}
    if not out or not _this_file(src, j):
        return {}
    for p in ((j.get('ocr_layer_test') or {}).get('cjk_kept') or {}).get('pages') or []:
        if isinstance(p, int) and p in out:
            out[p]['reason'] = 'kept by a person'
    for p, kind in kept_for_text(j).items():
        if p in out:
            out[p]['text_unusable'] = kind
    return out


def kept_for_text(intake):
    """{page: kind} of the page scans intake kept only because the page's text is not usable (#227), for the audit and the report."""
    return {
        int(k): v
        for d in (
            (intake.get('page_scans') or {}).get('kept_text_unusable') or {},
            (intake.get('ocr') or {}).get('scan_images_kept_text_unusable') or {},
        )
        for k, v in d.items()
        if str(k).isdigit()
    }


# Two forms of one sign are one sign to a reader, so the copy test takes them as equal (#227): straight and curly quotation marks, the
# marks printed or typed for the okina, and an accent stored as a sign of its own. The text itself is never changed.
_ACCENT = '̀-ͯᅠ-ᇿ᪰-᫿᷀-᷿⃐-⃿゙゚'  # signs that belong to the letter before them
_QUOTES = {ord(c): "'" for c in '‘’‛ʹʻʼʽˈ`´′'} | {ord(c): '"' for c in '“”„‟″«»'}
_LETTER = re.compile(f'[^\\s{_ACCENT}][{_ACCENT}]*|[{_ACCENT}]+')


@functools.lru_cache(maxsize=512)
def _folded(t):
    """(text, places): t as the copy test compares it (no white space, letter case ignored, one form for each quotation mark and
    accent), and for each of its characters the place in t of the letter it comes from, (start, end) with its accents."""
    out, at = [], []
    for m in _LETTER.finditer(t):
        f = unicodedata.normalize('NFC', unicodedata.normalize('NFC', m.group(0)).casefold()).translate(_QUOTES)
        out.append(f)
        at += [m.span()] * len(f)
    return ''.join(out), tuple(at)


def _squash(t, fold=True):
    return _folded(t or '')[0] if fold else re.sub(r'\s+', '', t or '')


def _cover(a, p):
    """(cover, longest) of a, both texts squashed: cover = for each character of a, whether it lies in a run of ALT_SHARED_RUN
    or more characters that p also has; longest = (length, the run), one contiguous piece of p."""
    n, cover, best, j = ALT_SHARED_RUN, [False] * len(a), (0, ''), 0
    if len(a) < n or not p:
        return cover, best
    grams = {p[i : i + n] for i in range(len(p) - n + 1)}
    for i in range(len(a) - n + 1):
        if a[i : i + n] not in grams:
            continue
        j = max(j, i + n)  # a[i-1:j] in p puts a[i:j] there too: each run is grown once
        while j < len(a) and a[i : j + 1] in p:
            j += 1
        cover[i:j] = [True] * (j - i)
        if j - i > best[0]:
            best = (j - i, a[i:j])
    return cover, best


def copied_runs(alt, page_text, fold=True):
    """(share, longest, copied, pieces) of alt copied from page_text, white space removed: share = the part of alt that lies
    in runs of ALT_SHARED_RUN or more characters the page text also has (0 to 1); longest = (length, the run) of the longest
    such run, one contiguous piece of the page text (two quotes side by side in the alt are two runs); copied = how many of
    the alt's characters lie in such runs; pieces = how many separate stretches of the alt they make. (0.0, (0, ''), 0, 0)
    when nothing is copied."""
    cover, best = _cover(_squash(alt, fold), _squash(page_text, fold))
    copied = sum(cover)
    pieces = sum(1 for k, c in enumerate(cover) if c and (k == 0 or not cover[k - 1]))
    return (copied / len(cover) if copied else 0.0), best, copied, pieces


def copied_spans(alt, page_text):
    """[(start, end)] of the stretches of alt that copied_runs() counts, as places in alt itself (its spaces and letter case
    as they are), for the review page's marks (#227). A mark never ends inside a word: a word counts as marked when more than
    half of it is copied (CJK text has no spaces between its words and is marked as it is)."""
    a, at = _folded(alt or '')
    raw = {k for i, c in enumerate(_cover(a, _squash(page_text))[0]) if c for k in range(*at[i])}
    on = set(raw)
    for m in _WORD.finditer(alt or ''):
        w = set(range(*m.span()))
        n = len(w & raw)
        if 0 < n < len(w) and not _CJK.search(m.group(0)):
            on = on | w if 2 * n > len(w) else on - w
    out, last = [], None
    for i, (s, e) in enumerate(dict.fromkeys(at)):  # a letter with its accents is one place
        if s not in (on or raw):
            continue
        if out and i == last + 1:
            out[-1][1] = e
        else:
            out.append([s, e])
        last = i
    return [tuple(x) for x in out]


_WORD = re.compile("(?:[^\\W_]|[{0}])+(?:['’‘`´-](?:[^\\W_]|[{0}])+)*".format(_ACCENT))


def _lacking_cjk(alt, page_text):
    """The first run of ALT_CJK_RUN or more CJK characters of alt that the page's text lacks, or None."""
    page_text = unicodedata.normalize('NFC', page_text or '')
    for m in re.finditer(
        _CJK.pattern + '{%d,}' % ALT_CJK_RUN, unicodedata.normalize('NFC', re.sub(r'\s+', '', alt or ''))
    ):
        cjk = m.group(0)
        if not any(cjk[i : i + ALT_CJK_RUN] in page_text for i in range(len(cjk) - ALT_CJK_RUN + 1)):
            return cjk
    return None


def quote(alt, page_text):
    """What the review page and the report say about a kept page scan's alt text that repeats the page's words, or None when
    it repeats none (#227): {kind: 'refused' or 'check', by: 'share' or 'run', share, run, copied, spans, keep}. keep: a person
    may keep a refused text as it is ("Keep this text as my choice"); 'share' instead when more than ALT_KEEP_SHARE of it
    is copied, 'characters' when it also holds CJK text the page's OCR text lacks."""
    share, (run, _), copied, _ = copied_runs(alt, page_text)
    if not run:
        return None
    lacks = _lacking_cjk(alt, page_text)
    kind = 'refused' if alt_verdict(alt, page_text)[0] == 'refused' else 'check'
    return {
        'kind': kind,
        'by': 'share' if share >= ALT_COPY_SHARE else 'run',
        'share': share,
        'run': run,
        'copied': copied,
        'spans': copied_spans(alt, page_text),
        'keep': 'characters' if lacks else 'share' if share > ALT_KEEP_SHARE else kind == 'refused',
    }


def share_words(share):
    """The share copied as the page and the report name it: never 50% or 80% for a share on the other side of the limit."""
    p = round(100 * share)
    if share < ALT_COPY_SHARE:
        p = min(p, round(100 * ALT_COPY_SHARE) - 1)
    if share > ALT_KEEP_SHARE:
        p = max(p, round(100 * ALT_KEEP_SHARE) + 1)
    return f'{p}%'


def repeats(share, run):
    """What the report and the card say a text copies (#227): its share, or the long passage that alone is over the limit."""
    return (
        f'it repeats a passage of {run} characters printed on the page, spaces not counted'
        if run >= ALT_COPY_RUN and share < ALT_COPY_SHARE
        else f'{share_words(share)} of it repeats words printed on the page'
    )


def still_copies(alt, page_text):
    """(share, run) of a text a person wrote or changed that still copies as much as a refused one, or None (#227). Patrick, 2026-12-24:
    such a text is written, whatever its share, and noted in the report and on its card. ALT_KEEP_SHARE is the limit of "Keep this
    text as my choice" only. This is the one place for that decision: to refuse such a text, apply.py and review/core.py ask here."""
    share, (run, _), _, _ = copied_runs(alt, page_text)
    return (share, run) if run >= ALT_COPY_RUN or run and share >= ALT_COPY_SHARE else None


def whose(ai, text):
    """'changed' for a person's text that still holds more than half of the AI's words, in their order, else 'written' (#227)."""
    a, b = ([_folded(m.group(0))[0] for m in _WORD.finditer(t or '')] for t in (ai, text))
    same = sum(x.size for x in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return 'changed' if 2 * same > len(a) else 'written'


def decided(how, by, alt, session=None):
    """The mark of a person's decision on the alt text of a kept page scan (#227), for its entry in the reviewed work order
    (`quote_decision`): how 'kept' ("Keep this text as my choice"), 'approved' (approved on its own card), 'changed' or 'written' (whose()),
    by whom, for which text, and the earlier session it was made in, if any. A kept or approved text stays the AI's words, so its entry gets
    no `changed_by`."""
    return {
        'how': how,
        'by': by,
        'sha256': hashlib.sha256(alt.encode('utf-8')).hexdigest(),
        **({'session': str(session)} if session else {}),
    }


def _mark(entry, hows):
    """(how, by, session) of the entry's mark when it is one of hows, for exactly this text, and says who (a name, or an earlier session whose
    record can't be read), else None."""
    m, alt = entry.get('quote_decision'), entry.get('alt')
    if not isinstance(m, dict) or not isinstance(alt, str) or m.get('how') not in hows:
        return None
    by = str(m.get('by') or '').strip()
    if not (by or m.get('session')) or m != decided(m['how'], m.get('by'), alt, m.get('session')):
        return None
    return m['how'], by, m.get('session')


def decision(entry, page_text):
    """(how, by, session) of the person's decision to use the AI's text that an alt entry carries, or None: the mark is for exactly this
    text, and a kept text is one that may be kept. An approval never lets a refused text through."""
    m = _mark(entry, ('kept', 'approved'))
    if not m:
        return None
    q = quote(entry['alt'], page_text)
    return m if q and (q['keep'] is True if m[0] == 'kept' else q['kind'] == 'check') else None


def persons(entry):
    """(how, by, session) for an alt entry a person wrote or changed: from its mark, else from the "added by ... in review" of an addition (an order
    reviewed before the marks existed)."""
    m = _mark(entry, ('changed', 'written'))
    if m:
        return m
    if entry.get('changed_by'):
        return 'person', '', None  # whose words they are isn't recorded
    by = re.match(r'added by (.+) in review', str(entry.get('why') or ''))
    return (
        ({'approved': 'approved', 'changed': 'changed'}.get(entry.get('ai_draft'), 'written')),
        by.group(1).strip() if by else '',
        None,
    )


def signed(word, by, session=None):
    """'kept by Kim', 'kept by Kim in Session 2' for a choice of an earlier session (two people can have one name), and 'kept in an earlier
    review' when that session's record can't be read (#227)."""
    if by:
        return f'{word} by {by}' + (f' in Session {int(session)}' if str(session or '').isdigit() else '')
    return f'{word} in an earlier review' if session else f'{word} by a person'


def kept_row(d):
    """What a row of the record's decision list (review/sessions.py decision_list) says of a text a person kept, '' for any other row."""
    return (
        "the AI's text, " + signed('kept', d.get('kept_by'), d.get('kept_in'))
        if d.get('kept_by') or d.get('kept_in')
        else ''
    )


def alt_verdict(alt, page_text, fold=True):
    """The guard on a kept page scan's alt text, for apply.py and the review page: ('refused', why), ('check', why) or
    (None, None). fold: letter case and the form of quotation marks and accents ignored in the copy test (the AI may change the case of a
    heading it copies, and types other signs than the page's text holds).
      refused  ALT_COPY_SHARE or more of the alt is copied, or one copied run is ALT_COPY_RUN characters or more: a
               transcription; or ALT_CJK_RUN or more CJK characters that the page's OCR text lacks;
      check    a shorter copied run (ALT_SHARED_RUN or more characters): a quoted phrase such as a caption, written and
               listed for a person to check."""
    share, (run, piece), copied, pieces = copied_runs(alt, page_text, fold)
    if run >= ALT_COPY_RUN:
        return 'refused', f'it repeats {run} characters of the page\'s OCR text ("{piece[:60]}")'
    if run and share >= ALT_COPY_SHARE:
        return (
            'refused',
            f'it repeats the page\'s OCR text in {round(100 * share)}% of its length (longest run {run} characters: "{piece[:60]}")',
        )
    cjk = _lacking_cjk(alt, page_text)
    if cjk:
        return (
            'refused',
            f'it holds {len(cjk)} Chinese, Japanese or Korean characters that the page\'s OCR text lacks ("{cjk[:30]}")',
        )
    if run:  # review 108r L4: the whole copy, so the largest stand out
        return 'check', (
            f'it quotes {run} characters of the page\'s OCR text ("{piece[:60]}")'
            + (
                f'; {copied} characters copied in all' + (f', in {pieces} places' if pieces > 1 else '')
                if copied > run
                else ''
            )
        )
    return None, None
