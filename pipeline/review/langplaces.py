"""review/langplaces.py: where the word forms of the "Languages" section stand in the PDF, and which of those places a tag can reach.

correction_forms(pdf, …)              the word forms only a person's correction of the OCR text holds
lang_untaggable(R, …)                 the places of each row that a language tag can't reach
word_form_search(R, …)                the search behind "Add a word form" (review/addform.py)
varies_places(lp, it, search)         a row's own places, for a person to choose from
"""

import collections, os
from collections.abc import Iterable
from typing import Any

from lib import langreq, langresult, langtag, ocrfix, ocrwords, okinaplaces, spokenwords
from review.basics import LANG_KIND, load
from review.dictrule import language_filter_info
from review.items import _index
from review.langrows import FOUND_IN, held_back_info, language_summary


def correction_forms(pdf: str | None, corrections: Any, lp: dict | None, doc_lang: str | None = None) -> list[dict]:
    """The word forms that only a correction holds: [{key, form, group, class, places, pages}], the places in the finder's
    shape, on the OCR characters (a corrected word is its whole run; a word the OCR missed is a phrase on the word before
    it, the run it is written into). A form is new when the finder does not find it on that page without the correction
    and its key (the language step's: group|form) is not already in lp, the work order's language_parts (those keep
    their decisions). A stale correction (lib/ocrfix.stale) holds none: apply.py leaves it out. [] when lp has no forms
    (the language step did not run) or there are no corrections."""
    if not langreq.has_forms(lp) or not corrections or not pdf or not os.path.isfile(pdf):
        return []
    from lib import pikeloops, plumb_fix, plpages, langcands  # noqa: F401  plumb_fix before pdfplumber reads a page
    import pikepdf

    have = {k for f in lp.get('forms') or [] if isinstance(f, dict) for k in [f.get('key'), *(f.get('trimmed') or [])]}
    out = collections.OrderedDict()
    PL = plpages.Lazy(pdf)
    try:
        with pikepdf.open(pdf) as pk:
            for c in corrections:
                p = c.get('page')
                if (
                    not isinstance(p, int)
                    or isinstance(p, bool)
                    or not 1 <= p <= len(PL.pages)
                    or not str(c.get('text') or '').strip()
                ):
                    continue
                before = langcands.book(PL, pages={p}, doc_lang=doc_lang, pdf=pk)
                after = langcands.book(
                    PL, pages={p}, doc_lang=doc_lang, pdf=pk, spoken={'corrected': {p: ocrfix.texts(c)}}
                )
                old = {f'{f["group"]}|{f["form"]}' for f in langreq.forms(before['places'])}
                for f in langreq.forms(after['places']):
                    k = f'{f["group"]}|{f["form"]}'
                    if f['group'] == 'existing' or k in old or k in have:
                        continue
                    e = out.setdefault(
                        k,
                        {
                            'key': k,
                            'form': f['form'],
                            'group': f['group'],
                            'class': f['class'],
                            'places': [],
                            'pages': [],
                        },
                    )
                    # the words around its first place, the corrected words (as the step's contexts)
                    if 'snippet' not in e:
                        q = next((x for x in f['places'] if x.get('w0') is not None), None)
                        if q is not None:
                            e['snippet'] = langreq.place_text(q, after['words'])[:2000]
                    e['places'] += f['places']
                    if p not in e['pages']:
                        e['pages'].append(p)
    finally:
        PL.close()
    return list(out.values())


def add_correction_rows(ai_wo: dict, found: list[dict]) -> None:
    """Each form correction_forms found, appended to ai_wo's language_parts as a form a person decides (`person`, no AI
    language, `found_in`: correction, `corrected_pages`), its places as rows in the shape the language step writes
    (langreq.to_rows). Undecided, it is not tagged; "Change Language" tags it at Finish like any other row."""
    lp = ai_wo.get('language_parts')
    if not langreq.has_forms(lp):
        return
    for e in found:
        i = len(lp['forms'])
        lp['forms'].append(
            {
                'key': e['key'],
                'form': e['form'],
                'group': e['group'],
                'class': e['class'],
                'lang': None,
                'confidence': None,
                'why': None,
                'tag': False,
                'person': True,
                'places': len(e['places']),
                'found_in': FOUND_IN,
                'corrected_pages': sorted(e['pages']),
                **({'snippet': e['snippet']} if e.get('snippet') else {}),
            }
        )
        for p in e['places']:
            if p.get('segments'):
                lp['parts'].append(
                    [p['page'], [list(x) for x in p['segments']], i] + ([list(p['breaks'])] if p.get('breaks') else [])
                )
                lp['version'] = 3
            else:
                lp['parts'].append([p['page'], p['mcid'], p['first'], p['last'], i])


def drop_correction_rows(ai_wo: dict) -> None:
    """Takes the rows add_correction_rows added out of ai_wo's language_parts again (they come last), so they can be found
    anew after a correction is saved, edited or removed."""
    lp = ai_wo.get('language_parts')
    if not langreq.has_forms(lp):
        return
    keep = [i for i, f in enumerate(lp['forms']) if not (isinstance(f, dict) and f.get('found_in') == FOUND_IN)]
    if len(keep) == len(lp['forms']):
        return
    new = {o: n for n, o in enumerate(keep)}
    parts = []
    for r in lp['parts']:
        page, segs, *fi = langreq.parse_row(r)
        if page is None or not fi:
            parts.append(r)
            continue
        if fi[0] not in new:
            continue
        r = list(r)
        if len(r) == 5:
            r[4] = new[fi[0]]
        else:
            r[2] = new[fi[0]]
        parts.append(r)
    lp['forms'] = [lp['forms'][i] for i in keep]
    lp['parts'] = parts


def correction_items(ai_wo: dict, digest: dict) -> list[dict]:
    """The review page's rows for the forms add_correction_rows added (build_items' own rows, those only)."""
    # looked up when called, so a replaced core.build_items is the one that runs
    from review import core

    return [
        it
        for it in core.build_items(ai_wo, digest)
        if it.get('kind') == LANG_KIND and (it.get('context') or {}).get('found_in') == FOUND_IN
    ]


def rewritten_pages(ai_wo: dict | None, digest: dict | None) -> set[int]:
    """The pages apply.py rewrites from OCR (page readings, and the pages of OCR words given a reading): no language tag
    on part of a word there (#215: apply.py refuses part of a rewritten word only; the review predicts it page-wide)."""
    words = {w.get('id'): w for w in (digest or {}).get('ocr_words') or [] if isinstance(w, dict)}
    out = {
        r.get('page')
        for r in (ai_wo or {}).get('page_readings') or []
        if isinstance(r, dict) and isinstance(r.get('page'), int)
    }
    for w in (ai_wo or {}).get('ocr_words') or []:
        if isinstance(w, dict) and w.get('reading'):
            pg = (words.get(w.get('id')) or {}).get('page')
            if isinstance(pg, int):
                out.add(pg)
    return out


class _PartOfRun:
    """Whether a place is only part of its run, read from the review's PDF (asked only for rows on a page rewritten from
    OCR). True when the page can't be read."""

    def __init__(self, pdf, trouble):
        self.pdf, self.trouble = pdf, trouble
        self.reader = None
        self.chars = {}  # page → its characters, None when they could not be read

    def __call__(self, pg, m, a, b):
        from review import addform

        if pg not in self.chars:
            try:
                from lib import plpages

                if self.reader is None:
                    self.reader = plpages.Pages(self.pdf)
                self.chars[pg] = self.reader.pages[pg - 1].chars
            except Exception as e:
                self.chars[pg] = None
                self.trouble.append(type(e).__name__)
        return True if self.chars[pg] is None else addform.part_of_run(self.chars[pg], m, a, b)


def _refused_row(pid, pg, why, heading=False):
    """A place that a tag can't reach, with the reason in words."""
    return {
        'id': pid,
        'page': pg,
        'why': langresult.why_words(why, heading),
        **({'heading': True} if heading else {}),
    }


def _rule_row(pid, pg, lang):
    """A place inside a run that a fixed rule tags as lang."""
    script = 'Hangul' if str(lang).startswith('ko') else 'kana'
    return {
        'id': pid,
        'page': pg,
        'why': langresult.RULE_WHY.format(script=script, lang=langtag.name(lang) or lang),
        'rule': lang,
    }


def _result_row(e, pid, pg, run):
    """What the result says of one place of a word form (e: the form in lib/langresult.read's answer; run: the tag tree's
    entry for the place's run, or None): its row, or None when it is tagged."""
    if pid in e['refused']:
        why = e['refused'][pid]
        return _refused_row(pid, pg, why, bool(run and run[1]) if why == langreq.SPOKEN_WHY else False)
    if pid in e['rule']:
        return _rule_row(pid, pg, e['rule'][pid])
    return None


def _added_rows(res, walk):
    """review 25 C9: earlier additions ("Added by a Person"), from the result: ({form: its places a tag can't reach},
    {form: {'joined', 'part'}})."""
    added, added_more = {}, {}
    for k, e in res['forms'].items():
        if not str(k).startswith('added|'):
            continue
        name = str(k).split('|', 1)[1]
        lst = []
        jn = list(e['joined'])  # review 29 N1: a broken word's second half, and places tagged in part
        pt = [
            {'id': pid, 'page': e['pages'][pid], **v, 'why': langresult.why_words(v['why'])}
            for pid, v in e['part'].items()
        ]
        if jn or pt:
            added_more[name] = {'joined': len(jn), 'part': pt}
        for pid in e['places']:
            pg = e['pages'][pid]
            try:
                run = walk.get((pg, int(pid.split(':', 1)[1].split('.', 1)[0])))
            except (ValueError, IndexError):
                run = None
            row = _result_row(e, pid, pg, run)
            if row:
                lst.append(row)
        if lst:
            added[name] = lst
    return added, added_more


def lang_untaggable(
    R: str,
    run_dir: str | None,
    data: dict[str, Any],
    ai_wo: dict[str, Any],
    digest: dict[str, Any],
    items: list | None,
    trouble: list | None = None,
) -> dict[str, Any]:
    """Review 25 A, E (Patrick's rule): the places of each language row that a tag can't reach, and the runs the search
    greys. With a result (Review again): the executor's own refusals and the places its fixed rule's runs hold, exact, for
    the word forms it tagged (lib/langresult.py); for the others (a form the AI left untagged that a person may tag) the
    result's tag tree, walked once (spoken text, Figure, Formula). Before a result: predicted from the review's PDF (its own
    spoken text, Figure, Formula) and the pages rewritten from OCR; where a tag would change how the page looks, and where
    the work order's spoken text keeps a whole element (#180), are known only after the PDF is processed. → {'result', 'exact', 'runs': {(page, MCID): words},
    'rows': {form key: [{'id': place id, 'page', 'why': words, 'heading'?, 'rule'?}]}}.
    trouble: a list that gets a word for each thing that could not be read (review/ahead.py keeps no such answer)."""
    from lib import langboxes, langtrial

    trouble = [] if trouble is None else trouble
    rec = load(os.path.join(run_dir, 'record.json')) if run_dir and run_dir != R else None
    out_pdf = ((rec or {}).get('document') or {}).get('output') if isinstance(rec, dict) else None
    res, walk, local_rules, result = None, {}, {}, bool(out_pdf and os.path.isfile(os.path.join(run_dir, out_pdf)))
    try:
        if result:
            walk = langboxes.untaggable_runs(os.path.join(run_dir, out_pdf))
            res = langresult.read(
                (rec.get('workorder') or {}).get('language_parts'), (rec.get('apply') or {}).get('language_parts')
            )
        else:
            # #180, review 02 H3 (Patrick): the work order's spoken text no longer covers a whole element, and where it
            # falls back is known only after the PDF is processed (merges and links aren't applied to the review's PDF); #187
            walk = langboxes.untaggable_runs(data.get('pdf'))
            res = langtrial.read_trial(R, data.get('pdf'), ai_wo)
            if res is None:
                local_rules = langtrial.predict_local_rules(data.get('pdf'), ai_wo)
    except Exception as e:
        walk = walk or {}
        trouble.append(type(e).__name__)
    rewritten = rewritten_pages(ai_wo, digest)
    part_on = _PartOfRun(data.get('pdf'), trouble)
    rows_of = collections.defaultdict(list)
    for pg, segs, fi in langreq.rows((ai_wo or {}).get('language_parts') or {}):
        rows_of[fi].append((pg, segs))
    exact = bool(res and res['exact'])
    out, joined, part = {}, {}, {}
    for it in items or []:
        if it.get('kind') != LANG_KIND:
            continue
        c = it.get('context') or {}
        key = c.get('form_key')
        fi = (it.get('loc') or [None, None, None])[2]
        if not key or not isinstance(fi, int) or c.get('current'):
            continue
        lst = []
        e = res['forms'].get(key) if exact else None
        for pg, segs in rows_of.get(fi, []):
            pid = langreq.row_id(pg, segs)
            if e is not None and pid in e['pages']:
                if pid in e['joined']:
                    joined.setdefault(key, []).append(pid)  # review 27 B: one word with another half
                if pid in e['part']:
                    p = e['part'][pid]
                    part.setdefault(key, []).append({'id': pid, 'page': pg, **p, 'why': langresult.why_words(p['why'])})
                row = _result_row(e, pid, pg, walk.get((pg, segs[0][0])))
                if row:
                    lst.append(row)
                continue
            hit = next((walk[(pg, sg[0])] for sg in segs if (pg, sg[0]) in walk), None)
            if hit:
                lst.append(_refused_row(pid, pg, hit[0], hit[1]))
            # #215: whole words are tagged there
            elif pg in rewritten and any(part_on(pg, m, a, b) for m, a, b in segs):
                lst.append(_refused_row(pid, pg, 'text rewritten from OCR: whole pieces of text only'))
            else:
                rule = next((local_rules[(pg, sg[0])] for sg in segs if (pg, sg[0]) in local_rules), None)
                if rule:
                    lst.append(_rule_row(pid, pg, rule))
        if lst:
            out[key] = lst
    added, added_more = _added_rows(res, walk) if exact else ({}, {})
    return {
        'result': result,
        'exact': exact,
        'runs': {k: langresult.why_words(v[0], v[1]) for k, v in walk.items()},
        'rows': out,
        'added': added,
        'added_more': added_more,
        'joined': joined,
        'part': part,
    }


def _is_local(item: dict) -> bool:
    """A spoken text that the pipeline wrote for the space between two joined lines. It stands in the PDF like the others, but no decision asked for it."""
    return item.get('source') == 'local' or item.get('outcome') == 'join_space'


def mark_spoken(items: list[dict], R: str, run_dir: str | None) -> None:
    """#180, review 02 L5: with a result, each "Spoken text" row's context gets `placed`, where the executor put that spoken
    text (on the corrected words only, not needed, or the whole element and why), from the result's record. A space that the
    pipeline added itself (_is_local) is no answer to a card. #224: each OCR word's, how many of its places have the printed
    spelling and which pages are left."""
    rec = load(os.path.join(run_dir, 'record.json')) if run_dir and run_dir != R else None
    atc = ((rec or {}).get('apply') or {}).get('actual_text_checked') or {} if isinstance(rec, dict) else {}
    sp = ((rec or {}).get('apply') or {}).get('spoken_text') or {} if isinstance(rec, dict) else {}
    by = {
        x.get('obj'): x
        for x in (sp.get('items') or []) + (atc.get('accepted_different') or [])
        if isinstance(x, dict) and not _is_local(x)
    }
    ow = ((rec or {}).get('apply') or {}).get('ocr_words') or {} if isinstance(rec, dict) else {}
    forms = {x.get('text'): x for x in ow.get('by_form') or [] if isinstance(x, dict)}
    single = {x['id']: okinaplaces.place_says(x, ocrwords.PLACE_SAYS) for x in ow.get('by_place') or []}
    for it in items or []:
        if it.get('key') == 'ocr_places':
            says = single.get(it['context'].get('word_id'))
            if says:
                it['context']['placed'] = says
            else:
                it['context'].pop('placed', None)
            continue
        if it.get('key') not in ('actual_text', 'ocr_words'):
            continue
        c = it.setdefault('context', {})
        word = it['key'] == 'ocr_words'
        x = forms.get(it.get('before')) if word else by.get(c.get('obj'))
        if rec is not None and x is not None:
            c['placed'] = ocrwords.placed_words(x, ow) if word else spokenwords.placed_words(x)
        else:
            c.pop('placed', None)


def mark_untaggable(items: list[dict] | None, ut: dict | None) -> None:
    """Review 25: each language row's context gets `untag` (lang_untaggable's list for its form) and `ptag`, its places a
    tag can reach (the rows it has, less those)."""
    for it in items or []:
        c = it.get('context') or {}
        if it.get('kind') != LANG_KIND:
            continue
        lst = (ut or {}).get('rows', {}).get(c.get('form_key')) or []
        if lst:
            c['untag'] = lst
        else:
            c.pop('untag', None)
        # review 27: a broken word's second half is not a place of its own
        jn = (ut or {}).get('joined', {}).get(c.get('form_key')) or []
        pt = (ut or {}).get('part', {}).get(c.get('form_key')) or []  # ... and a place tagged in part is tagged
        for k_, v_ in (('joined', jn), ('part', pt)):
            if v_:
                c[k_] = v_
            else:
                c.pop(k_, None)
        c['ptag'] = max((c.get('places') or 0) - len(lst) - len(jn), 0)


def mark_correction_untaggable(items: list[dict] | None, ai_wo: dict | None, ut: dict | None) -> None:
    """#215: mark newly added "Found in OCR Corrections" rows against ut['runs'] (no extra tag-tree walk), updating
    ut['rows'] for their form keys and calling mark_untaggable."""
    runs = (ut or {}).get('runs') or {}
    rows_map = ut.setdefault('rows', {}) if isinstance(ut, dict) else {}
    lp = (ai_wo or {}).get('language_parts') or {}
    rows_of = collections.defaultdict(list)
    for pg, segs, fi in langreq.rows(lp):
        rows_of[fi].append((pg, segs))
    for it in items or []:
        if it.get('kind') != LANG_KIND:
            continue
        c = it.get('context') or {}
        key = c.get('form_key')
        fi = (it.get('loc') or [None, None, None])[2]
        if not key or not isinstance(fi, int):
            continue
        lst = []
        for pg, segs in rows_of.get(fi, []):
            hit = next((runs[(pg, sg[0])] for sg in segs if (pg, sg[0]) in runs), None)
            if hit:
                lst.append({'id': langreq.row_id(pg, segs), 'page': pg, 'why': hit})
        if lst:
            rows_map[key] = lst
        else:
            rows_map.pop(key, None)
    mark_untaggable(items, ut)


def corrections_now(run_dir: str) -> dict[int, Any]:
    """#215: the run's corrections of the OCR text as {page: {text, base, start}} (run_dir/_intake/intake.json, review/ocr.py),
    the ones apply.py attaches at Finish."""
    from review import ocr as O

    return {
        c['page']: ocrfix.texts(c)
        for c in O.corrections(load(os.path.join(run_dir, '_intake', 'intake.json')) or {})
        if c['text'].strip()
    }


def word_form_search(
    R: str, run_dir: str, data: dict, ai_wo: dict, digest: dict, items: list[dict], untag: Any = None
) -> Any:
    """The review server's "Add a word form" search (review/addform.Search) for this review: the PDF the decisions are made
    on, the AI's language_parts (forms already listed, rows not to overlap), the page labels, the word forms held back
    (the language step's list, and every candidate the audit found that the list lacks), the pages apply.py rewrites
    from OCR (page readings, and the pages of OCR words given a reading), the document's language, and where each row
    sits on the page (its fold and its place there)."""
    from review import addform

    labels = _index(digest)[0]
    lp = ai_wo.get('language_parts') or {}
    have = (
        {addform.key(f.get('form')) for f in (lp.get('forms') or []) if isinstance(f, dict)}
        if langreq.has_forms(lp)
        else set()
    )
    held = [h for h in (held_back_info(R, run_dir) or {}).get('forms') or [] if isinstance(h, str)]
    lfi = language_filter_info(R, run_dir) or {}
    filtered_keys = {
        addform.key(x.get('form'))
        for x in ((lfi.get('ocr_misreads') or {}).get('forms') or [])
        if isinstance(x, dict) and x.get('form')
    }
    for smp in ((lfi.get('excluded') or {}).get('samples') or {}).values():
        if isinstance(smp, list):
            for s in smp:
                if isinstance(s, dict) and s.get('form'):
                    filtered_keys.add(addform.key(s['form']))
                elif isinstance(s, str):
                    filtered_keys.add(addform.key(s))
    lc = load(os.path.join(R, '_audit', 'lang_candidates.json')) or load(
        os.path.join(run_dir or R, '_audit', 'lang_candidates.json')
    )
    if isinstance(lc, dict) and not lfi:
        held += [f['form'] for f in langreq.forms(lc.get('places') or []) if addform.key(f['form']) not in have]
    elif isinstance(lc, dict) and lfi:
        held_keys = {addform.key(h) for h in held}
        held += [
            f['form']
            for f in langreq.forms(lc.get('places') or [])
            if addform.key(f['form']) not in have
            and addform.key(f['form']) not in filtered_keys
            and addform.key(f['form']) in held_keys
        ]
    words = {w.get('id'): w for w in digest.get('ocr_words') or [] if isinstance(w, dict)}
    rewritten = {
        r.get('page')
        for r in ai_wo.get('page_readings') or []
        if isinstance(r, dict) and isinstance(r.get('page'), int)
    }
    rewritten |= {w['page'] for w in ai_wo.get('ocr_places') or []}
    for w in ai_wo.get('ocr_words') or []:
        if isinstance(w, dict):
            rewritten |= {p for p in (words.get(w.get('id')) or {}).get('pages') or [] if isinstance(p, int)}
    where = {}
    for g in language_summary(items)['groups']:
        for n_, i in enumerate(g['ids']):
            where[i] = {'id': i, 'group': g['group'], 'index': n_}
    forms = lp.get('forms') or []

    def row_of(f):
        i = next((k for k, x in enumerate(forms) if x is f), None)
        return where.get(f'language:{f.get("key") or i}')

    return addform.Search(
        data.get('pdf'),
        lp,
        labels=labels,
        held=held,
        rewritten=rewritten,
        doc_lang=(ai_wo.get('document') or {}).get('lang'),
        row_of=row_of,
        untag=(untag or {}).get('runs'),  # review 25 E: the server's one walk (N2)
        # #215: words only a correction holds are found too
        corrected=corrections_now(run_dir or R),
    )


def released_keys(items: list[dict] | None, decisions: dict[str, dict]) -> list[str]:
    """The keys of the word forms a reviewer has decided to leave untagged ("Leave untagged" on a form the AI tagged, or
    approving a form the AI left untagged), which no longer block an addition's place (review 11 L3). A form the PDF
    already tags, or one not decided yet, stays as it is."""
    out = []
    for it in items or []:
        if it.get('kind') != LANG_KIND:
            continue
        c = it.get('context') or {}
        d = (decisions or {}).get(it['id']) or {}
        st = d.get('status')
        if c.get('current') or not c.get('form_key'):
            continue
        if st == 'rejected' or (st == 'approved' and not it.get('ai') and not c.get('suggest')):
            out.append(c['form_key'])
    return out


VARIES_LINE = (
    'The AI was unsure: this word form is a name in some places and a word in others. Select the places to tag.'
)


def varies_places(lp: dict | None, it: dict, search: Any) -> dict[str, Any]:
    """Round 18 (Patrick): a row the AI answered "varies" lists its own places for a person to choose: [{id, page, label,
    context}] in the form's order, each with the words around it when the search finds it (context ['before', 'form',
    'after'] as "Add a word form" shows it), else '' (the page still names it). Round 21 (Patrick): every other row's
    "Places" fold lists them the same way (all ticked there), without the "varies" line."""
    fi = (it.get('loc') or [None, None, None])[2]
    forms = (lp or {}).get('forms') or []
    if not isinstance(fi, int) or not 0 <= fi < len(forms):
        return {'places': [], 'total': 0}
    f = forms[fi]
    try:
        res = search.occurrences(f.get('form') or '') if search is not None else {}
    except Exception:
        res = {}
    found = {p['id']: p for p in res.get('places') or []} if res.get('state') == 'found' else {}
    labels = getattr(search, 'labels', {}) or {}
    mine = [(pg, segs) for pg, segs, fi_ in langreq.rows(lp) if fi_ == fi]
    ids = {langreq.row_id(pg, segs) for pg, segs in mine}
    # review 19 L2: one occurrence the search reads as several rows (a word broken at a line end: its two halves) is one
    # entry, its id the rows' ids joined by ";", so its halves are ticked together, never half a word
    occ_of = {}
    for sp in found.values():
        rids = [
            langreq.row_id(r[0], [[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1]) for r in sp.get('rows') or []
        ]
        if len(rids) > 1 and set(rids) <= ids:
            for x in rids:
                occ_of[x] = (';'.join(rids), sp)
    out, seen = [], set()
    for pg, segs in mine:
        pid = langreq.row_id(pg, segs)
        oid, sp = occ_of.get(pid) or (pid, found.get(pid) or {})
        if oid in seen:
            continue
        seen.add(oid)
        ut = {u['id']: u for u in (it.get('context') or {}).get('untag') or []}
        spk = next((ut[x] for x in oid.split(';') if x in ut), None)  # review 25: either half of a broken word
        out.append(
            {
                'id': oid,
                'page': pg,
                'label': sp.get('label') or labels.get(pg) or labels.get(str(pg)),
                'context': sp.get('context') or '',
                # round 30 (+ mixed italics): bool or [[chunk, bool], ...]
                **({'italic': sp['italic']} if 'italic' in sp else {}),
                # review 25: no box, why
                **(
                    {
                        'untag': {
                            'why': spk['why'],
                            **({'heading': True} if spk.get('heading') else {}),
                            **({'rule': spk['rule']} if spk.get('rule') else {}),
                        }
                    }
                    if spk
                    else {}
                ),
            }
        )
    return {
        'places': out,
        'total': len(out),
        **({'line': VARIES_LINE} if f.get('why') == 'varies' and not (it.get('context') or {}).get('suggest') else {}),
    }


def word_form_view(
    res: dict, others: Iterable[dict] = (), search: Any = None, released: Iterable[str] = ()
) -> dict[str, Any]:
    """A search's answer for the page: the first addform.SHOWN places (no rows: the page names places by id), with how
    many more there are. others: the reviewer's other additions ({target, value}); a place inside one of theirs can't be
    ticked (round 08b)."""
    from review import addform

    res = addform.release(res, released)
    if others and search is not None:
        k = addform.key(res.get('form'))
        taken = []
        for a in others:
            if addform.key(a.get('target')) == k:
                continue
            rows, why = addform.chosen(
                search.find(a['target']), a.get('value') if isinstance(a.get('value'), dict) else {}
            )
            if not why:
                taken.append((addform.norm(a['target']), rows))
        res = addform.mark_taken(res, taken)
    r = dict(res)
    if r.get('places') is not None:
        r['more'] = max(0, len(r['places']) - addform.SHOWN)
        r['places'] = [{k: v for k, v in p.items() if k != 'rows'} for p in r['places'][: addform.SHOWN]]
    return r


def _has_total(a):
    t = (a.get('value') or {}).get('total') if isinstance(a.get('value'), dict) else None
    return not isinstance(t, bool) and isinstance(t, (int, float)) and t > 0


def added_totals(saved: dict, items: list[dict], search: Any, base_more: dict | None = None) -> dict[str, dict]:
    """UI Fix 3 (review 02 L2): copy base_more (untag['added_more']) without mutating nested dicts, and fill 'total'
    taggable places via addform.Search for any older saved 'language_form' addition lacking a positive value.total.
    search may be a Search instance or a zero-arg factory, called lazily only when an older addition needs it."""
    out = {k: dict(v) for k, v in (base_more or {}).items() if isinstance(v, dict)}
    adds = (
        [
            a
            for a in (saved.get('additions') or [])
            if isinstance(a, dict)
            and a.get('kind') == 'language_form'
            and isinstance(a.get('target'), str)
            and a['target'].strip()
        ]
        if isinstance(saved, dict)
        else []
    )
    need = [a for a in adds if not _has_total(a)]
    if not need:
        return out
    s = search() if callable(search) else search
    if s is None:
        return out
    decs = saved.get('decisions') if isinstance(saved.get('decisions'), dict) else {}
    released = released_keys(items, decs)
    for a in need:
        t = a['target']
        others = [x for x in adds if x is not a and x.get('target') != t]
        try:
            res = word_form_view(s.find(t), others, s, released)
            if res.get('state') == 'found' and isinstance(res.get('ok'), int) and res['ok'] > 0:
                out.setdefault(t, {})['total'] = res['ok']
        except Exception:
            pass
    return out
