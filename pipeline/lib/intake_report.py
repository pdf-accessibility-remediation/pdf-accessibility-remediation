"""intake_report.py: intake's record in words for a person: intake.md, its "Overview", and the one-line summary.

    write_md(rec, path)        intake.md, from intake.json's record, for every outcome
    intake_glance(rec)         the numbers behind the "Overview", kept in the record as `glance`
    describe(rec)              one line for the batch summary and review.md
    spread_why(sp, done)       the CHECK about pages that hold two printed pages
    spoken_values(values)      restored ActualText values in a few words

Used by intake.py, and by review/ocr.py when a verdict is recorded. Everything comes from the record: no PDF is opened, and no setting
read here.
"""

import collections, unicodedata

from lib import ocrpages
from lib.glance import differ_words, intake_words, ocr_finding, ocr_layer_flagged
from lib.intake_text import CER_BAD, CER_OK, MIN_SCORED


def _pages(ps, labels) -> str:
    """PDF page numbers as collapsed ranges, with printed labels where they exist and differ: "PDF 381–386 (printed 391–396)"."""
    ps = sorted({int(p) for p in ps or []})
    out, i = [], 0

    def lab(p):
        return (labels or {}).get(str(p))

    while i < len(ps):
        j = i
        while j + 1 < len(ps) and ps[j + 1] == ps[j] + 1:
            j += 1
        a, b = ps[i], ps[j]
        la, lb = lab(a), lab(b)
        txt = f'PDF {a}' if a == b else f'PDF {a}–{b}'
        if la and lb and (la != str(a) or lb != str(b)):
            # spreads: "210–211"
            txt += (
                f' (printed {la})'
                if a == b
                else (f' (printed {la} to {lb})' if '–' in la + lb else f' (printed {la}–{lb})')
            )
        out.append(txt)
        i = j + 1
    return ', '.join(out) if out else 'none'


def spread_why(sp: dict, done: dict | None) -> str:
    """The CHECK text for spread pages: what is planned (done=None, plan-only or before auto-tagging) or what the reorder did."""
    rf = sp.get('order', '').startswith('right')
    how = f'half by half, {sp.get("order")}' + (
        '; within a half the body columns run right to left by position, and running heads, '
        'page numbers, ruby and stray OCR fragments go where their position falls'
        if rf
        else "; within a half the tagger's order is kept"
    )
    if done is None:
        what = f'Planned: after auto-tagging, the tag tree is put in reading order {how}'
    else:
        moved = [p for p, v in (done.get('pages') or {}).items() if v.get('reordered')]
        left = done.get('left_as_tagged') or {}
        what = (
            f'The tag tree was reordered on {len(moved)} of the {len(sp["pages"])} pages: {how}'
            + (f"; {len(left)} left in the tagger's order ({'; '.join(sorted(set(left.values())))})" if left else '')
            + (
                f"; on {len(sp['pages']) - len(moved) - len(left)} the tagger's order was already right"
                if len(sp['pages']) - len(moved) - len(left)
                else ''
            )
        )
    pr = sp.get('printed') or {}
    return (
        'these pages each hold two printed pages side by side (a spread; pages are never split). '
        + what
        + (
            f'. Both printed page numbers were read on {len(pr)} of them and are cited as "PDF N (printed a–b)"'
            if pr
            else ''
        )
        + ': a person checks the reading order and the page numbers'
    )


def spoken_values(values: collections.Counter) -> str:
    """Restored ActualText values in a few words: invisible characters by name, others quoted."""
    out = []
    for v, n in values.most_common(6):
        if len(v) == 1 and not unicodedata.category(v).startswith(('L', 'N', 'P', 'S')):
            out.append(f'{n} × {unicodedata.name(v, "character").lower()} (U+{ord(v):04X})')
        else:
            out.append(f'{n} × "{v[:20]}"')
    more = sum(values.values()) - sum(n for _, n in values.most_common(6))
    return ', '.join(out) + (f', {more} more' if more else '')


def column_row(co: dict, labels: dict | None) -> tuple[str, str]:
    """The line of intake.md's steps for column_order's record."""
    return (
        'Scanned pages in columns',
        (
            'put in column order: ' + _pages(co['moved'], labels)
            if co.get('moved')
            else 'none had to be put in column order'
        )
        + (f'; to check: {_pages(co["left"], labels)}' if co.get('left') else '')
        + ('; not checked: the check could not be made' if co.get('error') and not co.get('left') else '')
        + f' ({co.get("seconds", 0):.0f} seconds'
        + (f', {co["autotag"]["seconds"] or 0:.0f} of them for the second auto-tagging)' if co.get('autotag') else ')'),
    )


# ------------------------------------------------------------------ the Overview
def intake_glance(rec: dict) -> dict:
    """The numbers behind intake.md's "Overview", kept in intake.json (and so in record.json) as `glance`."""
    o, tt, fl = rec.get('ocr') or {}, rec.get('text_test') or {}, rec.get('flags') or []
    ocr_pages = o.get('pages_with_ocr_text') or []
    v = (rec.get('review') or {}).get('ocr_text_approved')
    # an existing OCR layer the test flagged needs the same approval
    flagged = ocr_layer_flagged(rec)
    # #227: an approval counts for the pages it names
    ocr_open = bool(ocr_pages or flagged) and not (
        isinstance(v, dict) and v.get('verdict') == 'approved' and not ocrpages.left(rec)
    )
    # B1.1: and none answers for the scanned pages without text
    ocr_open = ocr_open or bool(ocrpages.no_text_words(rec))
    sc = [p for p in tt.get('pages') or [] if p.get('cer') is not None]
    return {
        'schema': 'intake-glance/0.1',
        'status': rec.get('status'),
        'needs_person': sum(1 for f in fl if f.get('check')) + (1 if ocr_open else 0),
        'notes': sum(1 for f in fl if not f.get('check')),
        'ocr_pages': ocr_pages,
        'picture_pages': o.get('image_pages_without_text') or [],
        'ocr_layer_flagged': flagged,
        'placeholder_alt_removed': (rec.get('checks') or {}).get('placeholder_alt_removed'),
        'text_test': {
            'verdict': tt.get('verdict'),
            'median_cer': tt.get('median_cer'),
            'sampled': len(sc),
            'suspicious_added': sum(1 for p in sc if p.get('suspicious')),
            'front_matter_skipped': bool(tt.get('front_matter_skipped')),
            'best': min(sc, key=lambda p: p['cer'])['page'] if sc else None,
            'best_cer': min(p['cer'] for p in sc) if sc else None,
            'worst': max(sc, key=lambda p: p['cer'])['page'] if sc else None,
            'worst_cer': max(p['cer'] for p in sc) if sc else None,
            'over_ok': sorted(p['page'] for p in sc if p['cer'] > CER_OK),
            'over_bad': sorted(p['page'] for p in sc if p['cer'] > CER_BAD),
        },
    }


def _count(n: int, w: str) -> str:
    return f'{n} {w}{"" if n == 1 else "s"}'


def glance_lines(rec: dict, labels: dict | None) -> list[str]:
    """intake.md's "## Overview" block (checklist 1.2, 3.1, rule 2), from rec['glance']."""
    g = rec.get('glance') or intake_glance(rec)
    st = g['status']
    t = g['text_test']

    def P(ps):
        return _pages(ps, labels)

    pl = _count
    if st == 'done':
        parts = ['auto-tagged']
        if g['ocr_pages']:
            parts.append(f'OCR text added on {pl(len(g["ocr_pages"]), "page")} ({P(g["ocr_pages"])})')
        if g['picture_pages']:
            parts.append(f'{pl(len(g["picture_pages"]), "scanned page")} without OCR text ({P(g["picture_pages"])})')
        ph = g.get('placeholder_alt_removed') or {}
        if ph.get('figures') or ph.get('links'):
            parts.append(
                f'placeholder alt text removed from {ph.get("figures", 0):,} figures and {ph.get("links", 0):,} links'
            )
        result = 'ready for the pipeline: ' + ' · '.join(parts)
    else:
        result = {'planned': 'plan only, nothing changed', 'stopped': 'stopped for a person', 'failed': 'failed'}.get(
            st, st or 'not finished'
        ) + f': {rec.get("summary") or "no summary recorded"}'
    L = [
        '## Overview',
        '',
        f'**Result:** {result}  ',
        f'**Needs a person:** {g["needs_person"]} (below) · **Notes:** {g["notes"]}  ',
    ]
    if g['ocr_pages'] or g.get('ocr_layer_flagged'):
        L.append(
            '**OCR text reviewed by a person:** '
            + (intake_words(rec) or 'not reviewed (on the review page, or with review_ocr.py)')
        )
    L.append('')
    L += _trust_lines(t, P)
    items = _person_items(rec, g, P)
    if items:
        L += ['**Needs a person**'] + [f'{i}. {x}' for i, x in enumerate(items, 1)] + ['']
    return L


def _trust_lines(t: dict, P) -> list[str]:
    """ "Is the existing text trustworthy?", from the text-layer test's numbers. P writes page numbers."""
    pl = _count
    if not t['sampled']:
        if t['verdict'] == 'not tested':
            return ['**Is the existing text trustworthy?** Not tested: no page had a text layer.', '']
        return []
    n_ok = len(t['over_ok'])
    head = {
        'usable': 'Yes, usable.' if not n_ok else f'Usable overall, with {pl(n_ok, "page")} to check by eye.',
        'doubtful': 'Doubtful: a person decides.',
        'unusable': 'No: unusable.',
    }.get(t['verdict'], f'{t["verdict"]}.')
    L = [
        f'**Is the existing text trustworthy?** {head}',
        f"{pl(t['sampled'], 'sample page')} {'was' if t['sampled'] == 1 else 'were'} read by OCR and compared with the PDF's own text.",
        'The samples are spread evenly through the book'
        + (', skipping the front matter.' if t['front_matter_skipped'] else '.')
        + (
            f' {pl(t["suspicious_added"], "page")} that looked suspicious {"was" if t["suspicious_added"] == 1 else "were"} added.'
            if t['suspicious_added']
            else ''
        ),
    ]
    if t['median_cer'] is not None:
        L.append(f'On a typical page, {differ_words(t["median_cer"])}.')
    L.append(
        f'Characters that differ: best page {t["best_cer"]:.1%} ({P([t["best"]])}) · worst {t["worst_cer"]:.1%} ({P([t["worst"]])})'
        + (
            f' · {pl(n_ok, "page")} over 5%: {P(t["over_ok"])}'
            + (f' ({len(t["over_bad"])} of them over 15%: {P(t["over_bad"])})' if t['over_bad'] else '')
            if n_ok
            else ' · no page over 5%'
        )
        + '.'
    )
    return L + [
        'How to read this: 5% or less = usable · 5–15% = a person decides · over 15% = unusable.',
        "The book is judged on a typical page (the median), so a few bad pages don't stop it; they are listed for a person.",
        "Even a perfect text layer doesn't score 0%: OCR makes its own mistakes.",
        'A bad page can mean the text layer is wrong there, or that OCR misread the page (tables, pictures, phonetic symbols, foreign words).',
        '',
    ]


def _person_items(rec: dict, g: dict, P) -> list[str]:
    """The Overview's numbered list of what a person looks at. P writes page numbers."""
    pl = _count
    items = []
    for f in rec.get('flags') or []:
        if not f.get('check'):
            continue
        w, why, ps = f['what'], f.get('why') or '', f.get('pages') or []
        if w == 'Text layer' and 'unusable' in why:
            txt = f'Text layer unusable on {pl(len(ps), "sample page")}'
        elif w == 'Text layer' and 'partly disagree' in why:
            txt = f'Text layer doubtful on {pl(len(ps), "sample page")}'
        elif w == 'CJK OCR: needs a person':
            txt = 'CJK OCR text needs a person'
        elif w == 'Low-resolution scans':
            txt = 'Low-resolution scan' + ('s' if len(ps) != 1 else '') + ', read enlarged by OCR'
        else:
            txt = w
        items.append(txt + (f': {P(ps)}' if ps else ''))
    v = (rec.get('review') or {}).get('ocr_text_approved')
    if (g['ocr_pages'] or g.get('ocr_layer_flagged')) and (
        not (isinstance(v, dict) and v.get('verdict') == 'approved') or ocrpages.left(rec)
    ):
        # #227: with some pages approved, the others only
        what, open_ = ocr_finding(rec)
        items.append(what + (f': {P(open_)}' if open_ else ' (the existing OCR layer was flagged)'))
    # B1.1
    none = sorted({*ocrpages.undecided(rec), *ocrpages.with_choice(rec, ocrpages.REPAIR)})
    if none:
        items.append(f'Scanned pages without OCR text need a decision: {P(none)}')
    return items


# ------------------------------------------------------------------ intake.md
def write_md(rec: dict, path: str) -> None:
    """intake.md beside intake.json: the same record for a person, for every outcome (planned, done, stopped, failed,
    skipped). Rewritten whenever intake.json is saved, and by review_ocr.py when a verdict is recorded."""
    labels = rec.get('cited_labels') or {}
    st = rec.get('status') or 'not finished'
    L = _head_lines(rec, st)
    if st == 'skipped':
        L += ['', 'The PDF already has a tag tree: intake leaves it alone and the pipeline works on the original.']
        if ocrpages.required(rec):  # #224: an edited copy
            L += [
                '',
                '**OCR text reviewed by a person:** '
                + (intake_words(rec) or 'not reviewed (on the review page, or with review_ocr.py)'),
            ]
        open(path, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
        return
    L += [''] + glance_lines(rec, labels)
    rows = _before_ocr_rows(rec, labels) + _after_ocr_rows(rec, labels, st)
    if rows:
        L += ['', '| | |', '|---|---|'] + [f'| {a} | {b} |' for a, b in rows]
    fl = rec.get('flags') or []

    def item(f):
        return (
            f'- **{f["what"]}**' + (f' ({_pages(f.get("pages"), labels)})' if f.get('pages') else '') + f': {f["why"]}'
        )

    ch = [f for f in fl if f.get('check')]
    nt = [f for f in fl if not f.get('check')]
    L += ['', '## For a person (CHECK)', ''] + ([item(f) for f in ch] or ['- none'])
    L += ['', '## Notes', ''] + ([item(f) for f in nt] or ['- none'])
    open(path, 'w', encoding='utf-8').write('\n'.join(L) + '\n')


def _head_lines(rec: dict, st: str) -> list[str]:
    """The title, the status, and the book, time, language and tools in one line."""
    tv, lang = rec.get('tools') or {}, rec.get('language') or {}
    return [
        f'# Intake: {(rec.get("original") or {}).get("file", "file name not recorded")}',
        '',
        f'**Status:** {st}: {rec.get("summary") or "no summary recorded"}  ',
        ' · '.join(
            x
            for x in [
                f'{(rec.get("original") or {}).get("pages")} pages'
                if (rec.get('original') or {}).get('pages')
                else None,
                rec.get('written'),
                f'OCR_LANG {lang["ocr_lang"]}' if lang.get('ocr_lang') else None,
                ', '.join(
                    f'{k} {v}'
                    for k, v in (
                        ('Tesseract', tv.get('tesseract')),
                        ('OCRmyPDF', tv.get('ocrmypdf')),
                        ('OpenDataLoader', tv.get('opendataloader_pdf')),
                    )
                    if v
                )
                or None,
            ]
            if x
        ),
    ]


def _before_ocr_rows(rec: dict, labels) -> list[tuple[str, str]]:
    """The table's rows about the book as it came: its tags, its pages and its text."""
    t, tt = (rec.get('triage') or {}).get('counts') or {}, rec.get('text_test') or {}
    rows = []
    tg = rec.get('tag_tree') or {}
    if tg.get('status') == 'placeholder':
        figs = tg.get('figures') or []
        rows.append(
            (
                'Existing tag tree',
                'a placeholder ('
                + ', '.join(f'{k.lstrip("/")} {v}' for k, v in (tg.get('elements') or {}).items())
                + '; no text structure): set aside, the book is auto-tagged. Figures with alt text recorded: '
                f'{sum(1 for f in figs if f.get("kind") == "publisher")} publisher, {sum(1 for f in figs if f.get("kind") == "placeholder")} placeholder',
            )
        )
    if t:
        rows.append(('Pages', ' · '.join(f'{v} {k.replace("-", " ")}' for k, v in t.items())))
    if tt:
        v = tt.get('verdict') or 'not tested'
        rows.append(
            (
                'Text-layer test (1.2)',
                v
                + (
                    f': {differ_words(tt["median_cer"])} on a typical page ({tt["scored"]} sample pages)'
                    if tt.get('median_cer') is not None and tt.get('scored')
                    else ''
                ),
            )
        )
    olt = rec.get('ocr_layer_test') or {}
    if olt:
        rows.append(
            (
                'Existing OCR layer (scanned pages)',
                olt.get('verdict', 'not tested')
                + (
                    f': {differ_words(olt["median_cer"])} from a fresh reading '
                    f'by a different OCR model on a typical page ({olt.get("scored")} sample pages)'
                    if olt.get('median_cer') is not None
                    else ''
                )
                + ('; diacritics missing from the layer' if olt.get('diacritics') else ''),
            )
        )
    cp = rec.get('cjk_probe') or {}
    if cp:
        rows.append(
            (
                "CJK on pages to be OCR'd",
                (_pages(cp['cjk_pages_from_ocr'], labels) + ' (from the OCR text)')
                if cp.get('cjk_pages_from_ocr')
                else (
                    _pages(cp.get('cjk_pages'), labels)
                    + (
                        f' ({cp["pages_checked"]} of {cp["pages_to_ocr"]} pages checked)'
                        if cp.get('pages_checked', 0) < cp.get('pages_to_ocr', 0)
                        else ''
                    )
                )
                if cp.get('cjk_pages')
                else 'none found',
            )
        )
    return rows


def _after_ocr_rows(rec: dict, labels, st: str) -> list[tuple[str, str]]:
    """The table's rows about the plan, the OCR, the tagging and the checks."""
    o = rec.get('ocr') or {}
    rows = []
    if st == 'planned' or not o:
        pl = rec.get('plan') or {}
        rows.append(
            (
                'Plan',
                (
                    f'OCR ({pl.get("ocr_mode")} mode) on {_pages(pl.get("ocr_pages"), labels)}'
                    if pl.get('ocr_pages')
                    else 'no OCR'
                )
                + ('; then auto-tagging' if pl.get('autotag') else ''),
            )
        )
    if o:
        rows.append(('OCR text added', _pages(o.get('pages_with_ocr_text'), labels)))
        rows.append(('Scanned pages without OCR text', _pages(o.get('image_pages_without_text'), labels)))
    co = rec.get('column_order')
    if co:
        rows.append(column_row(co, labels))
    cov = (rec.get('checks') or {}).get('coverage')
    if st == 'done':
        rows.append(
            (
                'Checks',
                'appearance and text unchanged after '
                + ('OCR and ' if o else '')
                + 'auto-tagging'
                + (f'; tag tree reaches {cov["tagged"]:,} text runs, {cov["untagged"]} untagged' if cov else '')
                + '; bookmarks, links and page labels kept',
            )
        )
    if o.get('pages_with_ocr_text'):
        rows.append(
            ('OCR text reviewed by a person', intake_words(rec) or 'not reviewed (record a verdict with review_ocr.py)')
        )
    return rows


# ------------------------------------------------------------------ one line
def describe(rec: dict) -> str | None:
    """One line for the batch summary and review.md."""
    if rec.get('status') == 'skipped':
        return rec.get('summary')
    plan, o = rec.get('plan') or {}, rec.get('ocr') or {}
    parts = ['placeholder tag tree set aside'] if (rec.get('tag_tree') or {}).get('status') == 'placeholder' else []
    if plan.get('ocr_mode') == 'force':
        parts.append(f'force OCR, {len(plan["ocr_pages"])} pages')
    elif plan.get('ocr_mode') == 'redo':
        parts.append(
            f'existing OCR text read again on {len(plan.get("reocr_pages") or [])} pages' + ('' if o else ' (planned)')
        )
    elif plan.get('ocr_mode') and not o:
        parts.append(
            f'OCR planned for {len(plan["ocr_pages"])} image-only page{"s" if len(plan["ocr_pages"]) != 1 else ""}'
        )
    if plan.get('ocr_mode') in ('skip', 'redo') and o:
        n = len(set(o.get('pages_with_ocr_text', [])) - set(o.get('reocr_pages') or []))
        m = len(o.get('image_pages_without_text', []))
        if n:
            parts.append(f'OCR {n} page{"s" if n != 1 else ""}')
        if m:
            parts.append(f'{m} scanned page{"s" if m != 1 else ""} without OCR text')
    off = next((f for f in rec.get('flags') or [] if f['what'] == 'OCR off'), None)
    if off:
        parts.append(f'OCR off: {len(off.get("pages") or [])} image-only pages without text')
    parts.append('auto-tagged' if rec.get('status') == 'done' else 'auto-tag planned')
    v = (rec.get('text_test') or {}).get('verdict')
    if v == 'not enough pages scored':
        # #227: not said when the scanned pages' own test answers for the book
        sc_, ol_ = (rec.get('text_test') or {}).get('scope') or {}, rec.get('ocr_layer_test') or {}
        if not (
            sc_.get('body') == 'scanned'
            and ol_.get('verdict') == 'usable'
            and (sc_.get('body_scored') or 0) >= MIN_SCORED
        ):
            parts.append('text layer: not enough pages scored')
    elif v and v not in ('usable', 'not tested'):
        parts.append(f'text layer {v}')
    ol = rec.get('ocr_layer_test') or {}
    if ol.get('verdict') in ('doubtful', 'unusable'):
        parts.append(f'OCR layer {ol["verdict"]}')
    if ol.get('diacritics'):
        parts.append('OCR layer lacks diacritics')
    return ' · '.join(parts)
