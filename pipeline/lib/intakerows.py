"""intakerows.py (#227): what intake found about the OCR text that only a person can settle, as checks rows and review.md lines (the same shape
as lib/auditrows.py). report.py, lib/glance.py and the review page's OCR Text section (review/ocr.py) all read it, so one page is counted once.

    findings(intake, pages, skip)   [{name, slug, detail, title, intro, lines: [(text, [pages])]}], only for what was found
    page_notes(intake, skip)  {page: [sentence]} for the page's card in the OCR Text section
    said(intake)              intake's own notes (`flags`) that these rows replace, so nothing is listed twice

Every line is a suspicion from a comparison, never a verified error, and a page that isn't listed is not thereby correct. Text read again
replaces the old text, so an old finding about such a page is left out. Runs made before a field existed have no such row, except the one on marks
(ā, ō): `_marks` works it out from the counts an old intake saved. skip: the pages that use a math font (verify.py), whose signs are no such marks.
"""

import re

SIDEWAYS, PIECES, NOTES, MISSING, FIT, COVER = (
    'OCR text: every page read in the direction it is printed',
    'OCR text: no page in single letters and digits',
    'OCR text read again: note numbers kept',
    'OCR text read again: missing characters found',
    'OCR text: the language chosen fits the characters on the page',
    'OCR text: the checks covered every page',
)
HAWAIIAN = 'OCR text: Hawaiian marks checked beside the English'
MARKS = 'OCR text: marks on the sample pages are in the text'
NAMES = (
    SIDEWAYS,
    PIECES,
    NOTES,
    MISSING,
    HAWAIIAN,
    COVER,
    FIT,
    MARKS,
)  # a new one goes last: a record keeps a row's place in this list
SECTION = 'OCR Text to Check'
LEAD = "These are likely findings from comparing the text with the page images. No page was changed because of them, and a page that isn't listed may still hold errors."
MARKED_VOWELS, MARKS_LAYER_SHARE = (
    5,
    0.10,
)  # as in intake.py: 5 or more marked vowels in the new reading, and under 10% as many in the text
PACKS = {'chi_tra': 'Chinese (Traditional)', 'chi_sim': 'Chinese (Simplified)', 'jpn': 'Japanese', 'kor': 'Korean'}
OLD, NEW = "the PDF's own OCR text", 'the new OCR text'
LITTLE = 'with little or no usable text for a screen reader to speak'
NO_PACK = re.compile(r'no language pack for ([\w, +/-]+?):')


def n_of(n, one, many=None):
    return f'{n:,} {one if n == 1 else many or one + "s"}'


def _and(xs):
    xs = list(xs)
    return ', '.join(xs[:-1]) + ' and ' + xs[-1] if len(xs) > 1 else ''.join(xs)


def spell(ps, labels=None):
    """Every page, runs shortened: "PDF 35 to 37, 41 (printed 29 to 31, 35)"."""
    ps = _ints(ps)
    runs = []
    for p in ps:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    lab = lambda p: str((labels or {}).get(p) or p)
    words = lambda f: ', '.join(f(a) if a == b else f'{f(a)}{" to " if b > a + 1 else ", "}{f(b)}' for a, b in runs)
    if any((labels or {}).get(p) == '' for p in ps):
        return f'PDF {words(str)}'  # a page whose printed number can't be told
    return f'PDF {words(str)}' + (f' (printed {words(lab)})' if any(lab(p) != str(p) for p in ps) else '')


def _ints(xs):
    return sorted({int(x) for x in xs or [] if str(x).isdigit()})


def _dict(x):
    return x if isinstance(x, dict) else {}


def _turned(intake):
    """[(source, {'sideways', 'upside', 'pieces', 'unread', 'little', 'little_upside', 'little_unread'})] for the PDF's own OCR text and for intake's."""
    o, layer, out = _dict(intake.get('ocr')), _dict(intake.get('ocr_layer_test')), []
    again = set(_ints(_dict(intake.get('reread')).get('read'))) | set(_ints(o.get('pages_with_ocr_text')))
    for src, x, skip in ((OLD, _dict(layer.get('sideways')), again), (NEW, _dict(o.get('sideways')), set())):
        at = {
            int(p): (_dict(v).get('direction') == 180, bool(_dict(v).get('little_text')))
            for p, v in _dict(x.get('pages')).items()
            if str(p).isdigit() and int(p) not in skip
        }
        keep = lambda k: [p for p in _ints(x.get(k)) if p not in skip and p not in at]
        way = lambda *k: sorted(p for p, v in at.items() if v == k)
        out.append(
            (
                src,
                {
                    'sideways': way(False, False),
                    'upside': way(True, False),
                    'little': way(False, True),
                    'little_upside': way(True, True),
                    'pieces': sorted(set(keep('unclear')) | set(keep('upright'))),
                    'unread': keep('not_looked_at'),
                    'little_unread': keep('little_text_not_looked_at'),
                },
            )
        )
    return out


def _marks(intake, skip=()):
    """([page], how many sample pages were compared): sample pages whose print seems to have marks (ā, ō) that the PDF's own OCR text lacks (#227). Not the
    pages read by OCR since, and nothing when intake flagged the whole text for it. An intake made before the field saved the counts of each page, but not
    whether the marks stand in ordinary words (`marks_in_words`), so its pages come from the counts, less the pages in `skip` and those where the marks
    made no difference (`cer_with_marks` no higher than `cer`): there the new reading saw them in a drawing, not in a word of the text."""
    layer = _dict(intake.get('ocr_layer_test'))
    m = _dict(layer.get('marks_on_pages'))
    again = set(_ints(_dict(intake.get('reread')).get('read'))) | set(
        _ints(_dict(intake.get('ocr')).get('pages_with_ocr_text'))
    )
    ps, of = _ints(m.get('pages')), m.get('compared')
    counted = [r for r in layer.get('pages') or [] if isinstance(r, dict) and r.get('marked_vowels_ocr') is not None]
    if not m and not any('marks_in_words' in r for r in counted):
        ps, of = (
            [
                p
                for p in _ints(
                    r.get('page')
                    for r in counted
                    if r['marked_vowels_ocr'] >= MARKED_VOWELS
                    and (r.get('marked_vowels_layer') or 0) < MARKS_LAYER_SHARE * r['marked_vowels_ocr']
                    and not ((r.get('chars') or 0) <= 5000 and r.get('cer_with_marks', 1) <= r.get('cer', 0))
                )  # on a longer page the rounding hides 5 marks
                if p not in set(skip)
            ],
            len(counted),
        )
    return ([] if layer.get('diacritics') else [p for p in ps if p not in again]), of


def _saw(v):
    """What the check saw on a page whose new characters may be misread. `different` (newer records): the same few characters over and over, as long dashes are read."""
    n, d = v.get('seen') or 0, v.get('different')
    if isinstance(d, int) and d and n >= 6:
        return f'only {n_of(d, "different character")}'
    return n or 'none'


def han_only(intake):
    """The pages intake's check named, when it read Chinese characters on them and no kana or Hangul on any: [page], else None. None too when nothing is known
    about a page (a record made before the characters were counted), or when the Japanese pack was not there to read kana with."""
    layer = _dict(intake.get('ocr_layer_test'))
    c = _dict(layer.get('cjk_on_images'))
    own = _dict(intake.get('cjk_probe'))
    own = own if own.get('cjk_pages') else {}  # own: the stop for pages without text
    counts, named = _dict((own or c).get('script_counts')), _ints(own.get('cjk_pages') or c.get('pages'))
    packs = str((own or c).get('langs') or _dict(layer.get('cjk_probe')).get('langs') or '').split('+')
    all_ = [_dict(counts.get(str(p))) for p in named]
    if (
        not named
        or 'jpn' not in packs
        or any(not isinstance(v.get(k), int) for v in all_ for k in ('han', 'kana', 'hangul'))
    ):
        return None
    return named if any(v['han'] for v in all_) and not any(v['kana'] or v['hangul'] for v in all_) else None


SOME = 3  # kana or Hangul on one page before they speak against a language: on 45 counted pages (2026-12-18) a single one came up three times, as misread print can give, and the next count was 4
TOTAL, SPREAD = (
    6,
    4,
)  # on pages that each hold fewer: at least 6 in all, and one for every 4 pages counted. Misread print gave about one for every 15 pages, so a long PDF's strays don't add up to a note
SCRIPTS = {'kana': ('jpn', 'Japanese kana'), 'hangul': ('kor', 'Korean Hangul')}
NAMES_OF = {'chi': 'Chinese', 'jpn': 'Japanese', 'kor': 'Korean'}


def families(lang):
    """{'chi', 'jpn', 'kor', 'eng', …}: every language of an OCR choice, whatever its form ("chi_tra+jpn_vert+eng")."""
    return {x.split('_')[0] for x in str(lang or '').split('+') if x}


def chosen(lang):
    """The Chinese, Japanese and Korean in an OCR language, as words ("Japanese", "Chinese and Japanese"), or ''."""
    return _and([n for k, n in NAMES_OF.items() if k in families(lang)])


def uncovered(lang):
    """The scripts that the languages chosen don't cover, taken together: a script that one of them covers is never in it. Only with Chinese or Japanese among them."""
    ls = families(lang)
    return [k for k, (covers, _) in SCRIPTS.items() if covers not in ls] if ls & {'chi', 'jpn'} else []


def needs_kana(lang):
    return 'jpn' in families(lang) and not families(lang) & {
        'chi',
        'kor',
    }  # Han characters alone fit Chinese and Korean


def stopped_counts(intake):
    """{page: {'han', 'kana', 'hangul'}} of the pages intake's stop named: pages without text to be read by OCR, else pages whose OCR text lacks characters."""
    c = _dict(intake.get('cjk_probe'))
    layer = _dict(_dict(intake.get('ocr_layer_test')).get('cjk_on_images'))
    return {
        int(p): _dict(v)
        for p, v in _dict((c if c.get('cjk_pages') else layer).get('script_counts')).items()
        if str(p).isdigit()
    }


def enough(ns):
    """[page]: where one script's characters count, from {page: number}, each page once. A page with SOME of them counts alone. Pages with fewer count together, when they hold enough in all."""
    ns = {p: n for p, n in ns.items() if isinstance(n, int)}
    few = {p: n for p, n in ns.items() if n < SOME}
    n = sum(few.values())
    return sorted(
        [p for p in ns if p not in few] + [p for p, x in few.items() if x and n >= max(TOTAL, len(few) / SPREAD)]
    )


def against(counts, lang):
    """{'kana': [page], 'hangul': [page]}: characters on the page images that the Chinese or Japanese chosen does not cover. counts: {page: counts}. Only real numbers count: an older record gives nothing."""
    return {k: ps for k in uncovered(lang) for ps in [enough({p: v.get(k) for p, v in counts.items()})] if ps}


NO_FIT = 'The language chosen for the reading may not fit the page, or its print may be hard to read'


def _covered(intake):
    """{page: {'kana' | 'hangul': count}}: after OCR, characters seen on a page's image that the Chinese or Japanese chosen does not cover, and that the page's new text does not hold in that number.
    Each page comes from one count: pages read again, or pages without text."""
    r = _dict(intake.get('reread'))
    new = _dict(r.get('scripts'))
    again = set(_ints(r.get('read')))
    seen = {k: {} for k in SCRIPTS}
    layer = {
        **_dict(_dict(_dict(intake.get('ocr_layer_test')).get('cjk_on_images')).get('script_counts')),
        **_dict(r.get('saw')),
    }
    for counts, lang, mine in (
        (layer, r.get('language'), lambda p: p in again),
        (
            _dict(_dict(intake.get('cjk_probe')).get('script_counts')),
            _dict(intake.get('settings')).get('OCR_LANG'),
            lambda p: p not in again,
        ),
    ):
        for p, v in ((int(p), _dict(v)) for p, v in counts.items() if str(p).isdigit() and mine(int(p))):
            for k in uncovered(lang):
                n, have = v.get(k), _dict(new.get(str(p))).get(k) if p in again else None
                if isinstance(n, int):
                    seen[k][p] = 0 if isinstance(have, int) and have >= n else n
    out = {}
    for k, ns in seen.items():
        for p in enough(ns):
            out.setdefault(p, {})[k] = ns[p]
    return {p: out[p] for p in sorted(out)}


def _covered_words(intake, p, found):
    r = _dict(intake.get('reread'))
    lang = chosen(r.get('language') if p in _ints(r.get('read')) else _dict(intake.get('settings')).get('OCR_LANG'))
    few = [
        (k, [v[k] for v in _covered(intake).values() if 0 < v.get(k, 0) < SOME]) for k, n in found.items() if n < SOME
    ]  # why so few on this page count at all
    return (
        f'It was read as {lang}, and the check read {_and(f"{n:,} {SCRIPTS[k][1]}" for k, n in found.items())} on the page image'
        + (f' ({_and(f"{sum(ns):,} {SCRIPTS[k][1]} on {len(ns):,} such pages" for k, ns in few)})' if few else '')
        + '. The new text may lack or misread them. They can also be a quotation, or misread print'
    )


def language(intake):
    """{page: words}: pages whose characters speak against the language chosen, after they were read by OCR. Only pages the check looked at. It never says which language is right."""
    new, seen = _again(intake), _covered(intake)
    return {
        p: '. '.join(([new[p]] if p in new else []) + ([_covered_words(intake, p, seen[p])] if p in seen else []))
        for p in sorted({*new, *seen})
    }


def _again(intake):
    """The same for pages the check named, read again, whose new text itself speaks against the language."""
    r = _dict(intake.get('reread'))
    new = _dict(r.get('scripts'))
    c = _dict(_dict(intake.get('ocr_layer_test')).get('cjk_on_images'))
    saw = _dict(c.get('script_counts'))
    nr = _dict(r.get('not_repaired'))
    out = {}
    for p in _ints(
        [*(c.get('pages') or []), *(p for p, why in _dict(r.get('proposed')).items() if why == 'named by the check')]
    ):  # chosen pages: the stop's own list is gone by then
        v, x = _dict(new.get(str(p))), _dict(nr.get(str(p)))
        if x.get('written') == 0 and x.get('seen'):
            out[p] = NO_FIT
        elif needs_kana(r.get('language')) and v.get('kana') == 0 and v.get('han'):
            k = _dict(saw.get(str(p))).get('kana')
            out[p] = (
                f'It was read as Japanese, and the new text holds {n_of(v["han"], "Han character")} (used in Chinese and Japanese) and no Japanese kana'
                + (f', where the check read {k:,} kana' if k else '')
                + '. Japanese text usually has kana. A list of names may have none'
            )
    return out


def _notes(intake):
    """({page: words}, {'lost', 'changed', 'kept', 'not_compared'}). An earlier record holds only how many a page lost."""
    r = _dict(intake.get('reread'))
    old = _dict(_dict(intake.get('ocr')).get('reocr_notes_lost'))
    if r.get('notes'):
        out = {}
        for p, v in _dict(r['notes']).items():
            lost, changed, nc = v.get('lost') or [], v.get('changed') or [], v.get('not_compared') or 0
            out[int(p)] = '; '.join(
                ([f'{_and(map(str, lost))} may be lost'] if lost else [])
                + ([f'{_and(map(str, changed))} may be misread'] if changed else [])
                + ([f'{nc} could not be compared'] if nc else [])
            )
        return out, _dict(r.get('notes_total'))
    if old.get('pages') and 'reread' not in intake:
        return {int(p): f'{n_of(n, "note number")} may be lost or misread' for p, n in _dict(old['pages']).items()}, {
            'lost_or_changed': old.get('lost'),
            'compared': old.get('compared'),
        }
    return {}, {}


def _cover(intake):
    """[(sentence, pages)]: what limited the checks. Each names what was not looked at, never what is wrong."""
    tools, flags = _dict(intake.get('tools')), {f.get('what') for f in intake.get('flags') or [] if isinstance(f, dict)}
    have, out = tools.get('tesseract_langs'), []
    gone = [n for c, n in PACKS.items() if isinstance(have, list) and c not in have]
    which = _and(gone) if gone else 'Chinese, Japanese or Korean'
    for title, where in (
        ('OCR layer: CJK not checked', "that the PDF's own OCR text lacks"),
        ('CJK check not run', 'on the pages read by OCR'),
    ):
        if title in flags:
            out.append(
                (
                    f'{which} text {where} may have been missed: {"this language pack is" if len(gone) == 1 else "these language packs are"} not installed on this computer',
                    [],
                )
            )
    m = next(
        (
            m
            for f in intake.get('flags') or []
            if isinstance(f, dict) and f.get('what') == 'OCR language'
            for m in [NO_PACK.search(str(f.get('why') or ''))]
            if m
        ),
        None,
    )
    if m:
        names = [PACKS.get(c.strip(), '') for c in m[1].split(',')]
        out.append(
            (
                f'The OCR reading did not use every language chosen for this PDF: {"the pack for " + _and(n for n in names if n) if any(names) else "a language pack"} is not installed on this computer',
                [],
            )
        )
    layer = _dict(intake.get('ocr_layer_test'))
    if layer and isinstance(have, list) and have and 'eng' not in have and not layer.get('sideways_checked'):
        out.append(
            (
                'Pages printed sideways were not looked for: the English language pack is not installed on this computer',
                [],
            )
        )
    many = sorted({p for _, t in _turned(intake) for p in t['little_unread']})
    if many:
        out.append(
            (
                'Pages with little text whose direction of print was not checked, because the PDF has many of them: {pages}. Some may be printed sideways',
                many,
            )
        )
    r = _dict(intake.get('reread'))
    read, kept = set(_ints(r.get('read'))), set(_ints(r.get('kept')))
    if read:
        by = [p for p, why in _dict(r.get('proposed')).items() if why == 'next to a named page' and str(p).isdigit()]
        left = [p for p in _ints(by) if p not in read and p not in kept]
        if left:
            out.append(
                (
                    'Next to a page with missing characters, and not read again: {pages}. The same text may go on there',
                    left,
                )
            )
        if kept:
            out.append(('Kept by a person although the check found characters missing: {pages}', sorted(kept)))
        c = r.get('compared')  # a record without the count (made before it was kept) says nothing here: it isn't 0
        if isinstance(c, int) and c < len(read):
            out.append(
                (
                    f'Only {c:,} of the {len(read):,} pages read again were compared with the page image for missing characters'
                    if c
                    else 'The pages read again were not compared with the page image for missing characters',
                    [],
                )
            )
        n = r.get('left') or 0
        if r.get('scope') == 'pages' and n > len(left) + len(kept):
            out.append(
                (
                    f'{n_of(n, "scanned page")} in all kept {"its" if n == 1 else "their"} earlier OCR text and {"was" if n == 1 else "were"} not read again. Missing characters there may not have been found',
                    [],
                )
            )
    return out


def findings(intake, pages, skip=()):
    """pages(list of page numbers) -> their words ("PDF 9 (printed 3), PDF 12")."""
    if not isinstance(intake, dict):
        return []
    out, turned = [], _turned(intake)

    def add(name, slug, detail, title, intro, lines):
        out.append({'name': name, 'slug': slug, 'detail': detail, 'title': title, 'intro': intro, 'lines': lines})

    def row(kinds):
        lines = [(f'{words} ({src}): {pages(t[k])}', t[k]) for src, t in turned for k, words in kinds if t[k]]
        return lines, sorted({p for _, ps in lines for p in ps})

    lines, ps = row((('sideways', 'Printed sideways'), ('upside', 'Printed upside down')))
    little = [
        (f'{words}, {LITTLE}: {pages(q)}', q)
        for k, words in (('little', 'Printed sideways'), ('little_upside', 'Printed upside down'))
        for q in [sorted({p for _, t in turned for p in t[k]} - set(ps))]
        if q
    ]
    why = ' '.join(
        (
            [
                'OCR read them as if they were upright, so their text is single letters and digits in no order, and a screen reader speaks it that way.'
            ]
            if lines
            else []
        )
        + (
            [f'{"Others have" if lines else "They have"} little or no text that a screen reader can speak as words.']
            if little
            else []
        )
    )
    lines += little
    ps = sorted({p for _, q in lines for p in q})
    if ps:
        add(
            SIDEWAYS,
            'sideways',
            f'{n_of(len(ps), "page")} ({pages(ps)})',
            'Pages Printed Sideways',
            f'{why} The printed page is unchanged. Each page requires a person to type or correct its text, or to describe the page.',
            lines,
        )
    lines, ps = row(
        (
            ('pieces', 'The direction of the print is unclear'),
            ('unread', 'The direction of the print was not checked, because too many pages were like this'),
        )
    )
    if ps:
        add(
            PIECES,
            'pieces',
            f'{n_of(len(ps), "page")} ({pages(ps)})',
            'Pages Whose Text Is in Pieces',
            'their OCR text is mostly single letters and digits. They may hold a table, a chart or a formula, or print set in more than one direction. Compare each page with its text.',
            lines,
        )
    notes, t = _notes(intake)
    if notes:
        ps = sorted(notes)
        c = t.get('lost_or_changed') if 'lost_or_changed' in t else None
        n = c if c is not None else (t.get('lost') or 0) + (t.get('changed') or 0)
        of = t.get('compared') if c is not None else n + (t.get('kept') or 0)
        add(
            NOTES,
            'notes',
            f'{n:,} of {of:,} compared ({pages(ps)})' if n and of else pages(ps),
            'Note Numbers That May Be Lost',
            'the new OCR text was compared with the earlier text. The small raised numbers of footnotes are often read as punctuation. The printed pages are unchanged and show them. '
            'Compare these pages before the OCR text is approved.',
            [(f'{pages([p])}: {notes[p]}', [p]) for p in ps],
        )
    r = _dict(intake.get('reread'))
    nr, un = _dict(r.get('not_repaired')), _dict(r.get('unclear'))
    fit = language(intake)
    first = {p: fit.pop(p) for p in sorted(fit) if p not in _ints(r.get('read'))}
    also = lambda p: f'. {fit[int(p)]}' if int(p) in fit else ''
    alone = [p for p in fit if str(p) not in nr and str(p) not in un]
    if nr or un or fit:
        ps = _ints([*nr, *un, *fit])
        add(
            MISSING,
            'missing',
            _and(
                ([f'{n_of(len(nr), "page")} where characters still seem to be missing'] if nr else [])
                + ([f'{n_of(len(un), "page")} to compare'] if un else [])
                + ([f'{n_of(len(fit), "page")} where the language chosen may not fit'] if fit else [])
            )
            + f' ({pages(ps)})',
            'Characters That May Still Be Missing',
            'these pages were read again for Chinese, Japanese or Korean. The counts come from two machine readings, and the page may print more than either of them read. A person who reads the language compares each page.',
            [
                (
                    f'{pages([int(p)])}: the new text holds {v.get("written") or 0} of about {v.get("seen") or 0} characters the check read on the page{also(p)}',
                    [int(p)],
                )
                for p, v in sorted(nr.items(), key=lambda x: int(x[0]))
            ]
            + [
                (
                    f'{pages([int(p)])}: the new text holds {v.get("written") or 0} characters, and the check saw {_saw(v)} on the page. They may be misread print{also(p)}',
                    [int(p)],
                )
                for p, v in sorted(un.items(), key=lambda x: int(x[0]))
            ]
            + [(f'{pages([p])}: {fit[p][0].lower() + fit[p][1:]}', [p]) for p in alone],
        )
    if first:
        add(
            FIT,
            'language',
            f'{n_of(len(first), "page")} where the language chosen may not fit ({pages(sorted(first))})',
            'Characters That May Not Fit the Language Chosen',
            'the check read characters on these pages that the OCR language chosen does not cover. A person compares each page with its text.',
            [(f'{pages([p])}: {w[0].lower() + w[1:]}', [p]) for p, w in first.items()],
        )
    haw = _ints(intake.get('hawaiian_beside_english'))
    if haw:
        add(
            HAWAIIAN,
            'hawaiian',
            f'{n_of(len(haw), "page")} ({pages(haw)})',
            'Hawaiian Printed beside Its English',
            'these pages seem to print Hawaiian and its English side by side on each line. The AI does not read such pages, so an ʻokina or a kahakō that the OCR missed stays missing. '
            'A person who reads Hawaiian compares the Hawaiian words with the page.',
            [(pages([p]), [p]) for p in haw],
        )
    mk, of = _marks(intake, skip)
    if mk:
        add(
            MARKS,
            'marks',
            f'{n_of(len(mk), "page")} ({pages(mk)})',
            'Marks That the OCR Text May Lack',
            f'on {len(mk):,} of the {of or len(mk):,} sample pages compared, the printed page seems to show marks such as ā or ō that its OCR text lacks. Only sample pages were compared, '
            'so other pages may lack them too. Signs in a formula or a drawing can look like such marks, and words corrected since may have theirs already. '
            'Compare the names and the words in other languages with the page.',
            [(pages([p]), [p]) for p in mk],
        )
    cover = _cover(intake)
    if cover:
        add(
            COVER,
            'cover',
            cover[0][0].format(pages=pages(cover[0][1])) + (f' (and {len(cover) - 1} more)' if len(cover) > 1 else ''),
            'What the Checks Did Not Cover',
            'nothing is known to be wrong here, but errors of this kind may not have been found.',
            [(s.format(pages=pages(ps)) if ps else s, ps) for s, ps in cover],
        )
    return out


def page_notes(intake, skip=()):
    out = {}

    def say(ps, words):
        for p in ps:
            out.setdefault(p, []).append(words)

    if not isinstance(intake, dict):
        return out
    for _, t in _turned(intake):
        say(t['sideways'], 'printed sideways, and read as if upright: the text is in no order')
        say(t['upside'], 'printed upside down, and read as if upright: the text is in no order')
        say(t['little'], f'printed sideways, {LITTLE}')
        say(t['little_upside'], f'printed upside down, {LITTLE}')
        say(t['pieces'] + t['unread'], 'the text is mostly single letters and digits: compare it with the page')
    for p, words in _notes(intake)[0].items():
        say([p], f'note numbers compared with the earlier text: {words}')
    r = _dict(intake.get('reread'))
    for p, v in _dict(r.get('not_repaired')).items():
        say(
            [int(p)],
            f'characters may still be missing: {v.get("written") or 0} of about {v.get("seen") or 0} the check read on the page',
        )
    for p, v in _dict(r.get('unclear')).items():
        say([int(p)], f'{v.get("written") or 0} characters may be misread print: the check saw {_saw(v)} on the page')
    for p, words in language(intake).items():
        say([p], words[0].lower() + words[1:])
    say(
        _ints(intake.get('hawaiian_beside_english')),
        'Hawaiian beside its English: compare the ʻokina and kahakō with the page',
    )
    say(_marks(intake, skip)[0], 'the page seems to show marks such as ā or ō that the text lacks: compare them')
    return out


def said(intake):
    """Intake writes the same findings as notes of its own (its `flags`). Those a row here says in full are left out of the report's intake list."""
    names = {f['name'] for f in findings(intake, lambda ps: '')}
    rows = {
        'OCR layer: pages printed sideways': SIDEWAYS,
        'New OCR text: pages printed sideways': SIDEWAYS,
        'OCR layer: text in pieces': PIECES,
        'New OCR text: text in pieces': PIECES,
        'OCR layer: sideways pages with little text': SIDEWAYS,
        'New OCR text: sideways pages with little text': SIDEWAYS,
        'OCR layer: direction not checked': COVER,
        'New OCR text: direction not checked': COVER,
        'OCR text read again: note numbers lost': NOTES,
        'OCR text read again: not repaired': MISSING,
        'OCR text read again: characters to compare': MISSING,
        'OCR layer: CJK not checked': COVER,
        'CJK check not run': COVER,
        'Hawaiian beside English': HAWAIIAN,
        'OCR layer: marks on sample pages': MARKS,
    }
    return [
        f
        for f in intake.get('flags') or []
        if isinstance(f, dict)  # "OCR language" also says that no pack was chosen, which no row says
        and (
            rows.get(f.get('what')) in names
            or f.get('what') == 'OCR language'
            and NO_PACK.search(str(f.get('why') or ''))
        )
    ]
