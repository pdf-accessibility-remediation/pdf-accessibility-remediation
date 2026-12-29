"""review/dictrule.py: the Dictionary Language Rule on the review page, the word forms the language filter left out, and suspected OCR misreads (#162)."""

import os
from typing import Any

from lib import langreq, langtag
from review.basics import load
from review.langrows import LANG_PAGE


def language_filter_info(R: str, run_dir: str | None = None) -> dict[str, Any]:
    """Read excluded forms, suspected OCR misreads, and initial dictionary sample from reviews/_audit/language_filter.json
    (fast small file kept for Review again), language_run.json (first review), or record.json's language_status fallback."""
    run_dir = run_dir or R
    lf = (
        load(os.path.join(R, '_audit', 'language_filter.json'))
        or load(os.path.join(R, 'reviews', '_audit', 'language_filter.json'))
        or load(os.path.join(run_dir, 'reviews', '_audit', 'language_filter.json'))
        or {}
    )
    excl = lf.get('excluded')
    mis = lf.get('ocr_misreads')
    dsamp = lf.get('dictionary_sample')
    if not (excl and mis and dsamp):
        lr = load(os.path.join(R, 'language_run.json')) or load(os.path.join(run_dir, 'language_run.json')) or {}
        if not excl:
            excl = lr.get('excluded')
        if not mis:
            mis = lr.get('ocr_misreads')
        if not dsamp and isinstance(lr.get('dictionary_rule'), dict):
            dsamp = lr['dictionary_rule'].get('sample')
    if not (excl and mis):
        rec = load(os.path.join(run_dir, 'record.json')) or {}
        st = rec.get('language_status') if isinstance(rec.get('language_status'), dict) else {}
        if not excl:
            excl = st.get('excluded')
        if not mis:
            mis = st.get('ocr_misreads')
    return {
        'excluded': excl if isinstance(excl, dict) and excl.get('total') else None,
        'ocr_misreads': mis if isinstance(mis, dict) and mis.get('count') else None,
        'dictionary_sample': dsamp if isinstance(dsamp, list) else None,
    }


def candidate_contexts(R: str, run_dir: str | None = None) -> dict[str, Any]:
    """Fast context map ({form_text: snippet, key: snippet}) from _audit/lang_candidates.json or reviews/_audit/fulltext.json
    so /dict-sample never searches the PDF synchronously (#162)."""
    run_dir = run_dir or R
    out = {}
    lc = None
    for base in (run_dir, R):
        p = os.path.join(base, '_audit', 'lang_candidates.json')
        if os.path.isfile(p):
            lc = load(p)
            if isinstance(lc, dict):
                break
    if isinstance(lc, dict) and isinstance(lc.get('places'), list) and isinstance(lc.get('words'), dict):
        words = lc['words']
        for pl in lc['places']:
            if not isinstance(pl, dict):
                continue
            fm = pl.get('form') or pl.get('text') or ''
            if not fm or fm in out or pl.get('w0') is None:
                continue
            try:
                ctx = langreq.place_text(pl, words)
            except Exception:
                ctx = ''
            if ctx:
                out[fm] = ctx[:300]
        return out
    return out


def _fulltext_snippet(fulltext, pg, form):
    """Single-page fallback snippet from reviews/_audit/fulltext.json (in memory, no PDF scan)."""
    if not (isinstance(fulltext, dict) and pg and form):
        return ''
    txt = fulltext.get(str(pg)) or ''
    if not txt:
        return ''
    i = txt.casefold().find(form.casefold())
    if i < 0:
        return ''
    lo = max(0, i - 60)
    hi = min(len(txt), i + len(form) + 60)
    pre = txt[lo:i].strip()
    hit = txt[i : i + len(form)]
    post = txt[i + len(form) : hi].strip()
    return f'{pre} [{hit}] {post}'.strip()


def dict_rule_record(x: Any) -> dict | None:
    """Sanitize a browser-submitted dictionary_rule draft state for review_decisions.json."""
    if not isinstance(x, dict):
        return None
    lang = x.get('lang')
    lang = str(lang).strip()[:64] if isinstance(lang, str) and lang.strip() else None
    ovs = {}
    if isinstance(x.get('overrides'), dict):
        for k, v in list(x['overrides'].items())[:5000]:
            if not isinstance(k, str) or len(k) > 400 or not isinstance(v, dict):
                continue
            act = v.get('action')
            if act not in ('change', 'untag'):
                continue
            ov = {'action': act}
            if act == 'change' and isinstance(v.get('lang'), str) and v['lang'].strip():
                ov['lang'] = v['lang'].strip()[:64]
            if isinstance(v.get('places'), list):
                ov['places'] = [str(p)[:200] for p in v['places'] if isinstance(p, str)][:2000]
            ovs[k] = ov
    out = {'confirmed': bool(x.get('confirmed')), 'declined': bool(x.get('declined')), 'lang': lang, 'overrides': ovs}
    if out['confirmed'] and out['declined']:
        out['confirmed'] = False
    if isinstance(x.get('sample_shown'), int) and not isinstance(x.get('sample_shown'), bool) and x['sample_shown'] > 0:
        out['sample_shown'] = min(x['sample_shown'], 500)
    return out


def dictionary_sample(
    ai_wo: dict | None,
    R: str,
    run_dir: str | None = None,
    seed: int = 0,
    n: int = 30,
    search: Any = None,
    contexts: dict | None = None,
    flt_info: dict | None = None,
) -> list[dict]:
    """Stratified sample of up to n dictionary-rule word forms for review-page inspection (#162).
    Never calls search.occurrences() synchronously: pulls context snippets from language_contexts,
    saved dictionary_sample, _audit/lang_candidates.json, or reviews/_audit/fulltext.json."""
    import random

    # looked up when called, so a replaced core.language_contexts is the one that runs
    from review import core

    lp = (ai_wo or {}).get('language_parts') or {}
    forms = lp.get('forms') or []
    dict_idx = [i for i, f in enumerate(forms) if isinstance(f, dict) and f.get('rule') == 'dictionary']
    if not dict_idx:
        return []
    first_pg = {}
    for pg, _segs, fi in langreq.rows(lp):
        if fi not in first_pg or pg < first_pg[fi]:
            first_pg[fi] = pg
    dict_idx.sort(key=lambda i: (first_pg.get(i, 0), forms[i].get('form') or ''))
    rng = random.Random(int(seed or 0))
    if len(dict_idx) <= n:
        picks = list(dict_idx)
    else:
        k = len(dict_idx)
        bands = [dict_idx[: k // 3], dict_idx[k // 3 : 2 * k // 3], dict_idx[2 * k // 3 :]]
        picks, seen = [], set()
        per = max(1, n // 3)
        for b in bands:
            if not b:
                continue
            for idx_ in rng.sample(b, min(per, len(b))):
                if idx_ not in seen:
                    seen.add(idx_)
                    picks.append(idx_)
        rest = [idx_ for idx_ in dict_idx if idx_ not in seen]
        if len(picks) < n and rest:
            picks += rng.sample(rest, min(n - len(picks), len(rest)))
        picks.sort(key=lambda i: (first_pg.get(i, 0), forms[i].get('form') or ''))
    ctxs = contexts if isinstance(contexts, dict) else core.language_contexts(run_dir or R)
    fi_ = flt_info if isinstance(flt_info, dict) else language_filter_info(R, run_dir)
    saved_samp = {x.get('key'): x.get('context') for x in (fi_.get('dictionary_sample') or []) if isinstance(x, dict)}
    cand_ctx = None
    fulltext = None
    out = []
    for i in picks[:n]:
        f = forms[i]
        key = f.get('key') or f'form{i}'
        fm = f.get('form') or ''
        ctx = ctxs.get(key) or saved_samp.get(key) or ctxs.get(fm) or ''
        if not ctx:
            if cand_ctx is None:
                cand_ctx = candidate_contexts(R, run_dir)
            ctx = cand_ctx.get(fm) or ''
        if not ctx and first_pg.get(i):
            if fulltext is None:
                ft = None
                for base in (run_dir or R, R):
                    for rel in (
                        os.path.join('reviews', '_audit', 'fulltext.json'),
                        os.path.join('_audit', 'fulltext.json'),
                    ):
                        p = os.path.join(base, rel)
                        if os.path.isfile(p):
                            ft = load(p)
                            if isinstance(ft, dict):
                                break
                    if isinstance(ft, dict):
                        break
                fulltext = ft if isinstance(ft, dict) else {}
            ctx = _fulltext_snippet(fulltext, first_pg.get(i), fm)
        out.append({'key': key, 'form': fm, 'places': f.get('places') or 1, 'page': first_pg.get(i), 'context': ctx})
    return out


def dictionary_search(ai_wo: dict | None, query: str | None, limit: int = 30) -> list[dict]:
    """Fast substring search across `rule == 'dictionary'` forms in language_parts for per-form overrides (#162)."""
    from lib import langcands

    q = langcands.apos_drop(str(query or '').strip().casefold())
    if not q:
        return []
    lp = (ai_wo or {}).get('language_parts') or {}
    forms = lp.get('forms') or []
    pages_of = {}
    hits = []
    for i, f in enumerate(forms):
        if not isinstance(f, dict) or f.get('rule') != 'dictionary':
            continue
        fm = f.get('form') or ''
        if q in langcands.apos_drop(fm.casefold()):
            hits.append((i, f))
            if len(hits) >= limit:
                break
    hit_set = {i for i, _ in hits}
    if hit_set:
        for pg, _segs, fi in langreq.rows(lp):
            if fi in hit_set:
                pages_of.setdefault(fi, set()).add(pg)
    return [
        {
            'key': f.get('key') or f'form{i}',
            'form': f.get('form') or '',
            'places': f.get('places') or 1,
            'pages': sorted(pages_of.get(i) or [])[:6],
            'lang': f.get('lang'),
        }
        for i, f in hits
    ]


def dictionary_rule_info(
    ai_wo: dict | None, R: str, run_dir: str | None = None, saved: dict | None = None
) -> dict[str, Any] | None:
    """Review-page view of the book-level Dictionary Language Rule (#162), or None when absent."""
    lp = (ai_wo or {}).get('language_parts') or {}
    dr = lp.get('dictionary_rule')
    if not isinstance(dr, dict):
        return None
    sd = (saved or {}).get('dictionary_rule') if isinstance(saved, dict) else None
    sd = sd if isinstance(sd, dict) else {}
    lang = sd.get('lang') if 'lang' in sd else dr.get('lang')
    confirmed = bool(sd.get('confirmed')) if 'confirmed' in sd else bool(dr.get('confirmed'))
    declined = bool(sd.get('declined')) if 'declined' in sd else bool(dr.get('declined'))
    overrides = sd.get('overrides') if isinstance(sd.get('overrides'), dict) else {}
    fi = language_filter_info(R, run_dir)
    sample = fi.get('dictionary_sample') or dictionary_sample(ai_wo, R, run_dir, seed=0, n=30)
    return {
        'scope': dr.get('scope') or 'entries',
        'lang': lang,
        'lang_name': langtag.name(lang) if lang else None,
        'custom': bool(lang and not langtag.valid_part(lang) and langtag.registered(lang)),
        'confirmed': confirmed,
        'declined': declined,
        'brackets_ai': bool(dr.get('brackets_ai')),
        'forms': int(
            dr.get('forms')
            or sum(1 for f in lp.get('forms') or [] if isinstance(f, dict) and f.get('rule') == 'dictionary')
        ),
        'places': int(dr.get('places') or 0),
        'exceptions': dr.get('exceptions') or {},
        'sample': sample[:30],
        'overrides': overrides,
        'sample_shown': int(sd.get('sample_shown') or len(sample[:30]) or 30),
    }


def apply_dictionary_rule(
    wo: dict | None, dict_state: dict | None, reviewer: str | None = None, date: str | None = None
) -> None:
    """Apply the reviewer's Dictionary Language Rule confirmation/decline/overrides onto wo['language_parts'] (#162).
    Fail-closed (H3): unconfirmed or declined forms always carry tag=False."""
    lp = (wo or {}).get('language_parts')
    if not isinstance(lp, dict) or not isinstance(lp.get('dictionary_rule'), dict):
        return
    dr = lp['dictionary_rule']
    ds = dict_state if isinstance(dict_state, dict) else {}
    raw_lang = ds.get('lang') if 'lang' in ds else dr.get('lang')
    lang = None
    custom = False
    if isinstance(raw_lang, str) and raw_lang.strip():
        cand = langtag.without_suppressed_script(langtag.shortest(raw_lang.strip()) or raw_lang.strip())
        if langtag.valid_part(cand):
            lang = cand
        else:
            c2 = langtag.custom(raw_lang.strip())
            if c2 and langtag.registered(c2):
                lang = c2
                custom = True
    confirmed = bool(ds.get('confirmed')) and not bool(ds.get('declined')) and bool(lang)
    declined = bool(ds.get('declined'))
    overrides = ds.get('overrides') if isinstance(ds.get('overrides'), dict) else {}
    dr['lang'] = lang
    dr['custom'] = custom
    dr['confirmed'] = confirmed
    dr['declined'] = declined
    if confirmed or declined:
        if reviewer:
            dr['by'] = reviewer.strip()
        if date:
            dr['date'] = date
    if ds.get('sample_shown'):
        dr['sample_shown'] = int(ds['sample_shown'])
    forms = lp.get('forms') or []
    ov_count = 0
    for i, f in enumerate(forms):
        if not isinstance(f, dict) or f.get('rule') != 'dictionary':
            continue
        key = f.get('key') or f'form{i}'
        ov = overrides.get(key)
        if isinstance(ov, dict) and ov.get('action') in ('change', 'untag'):
            ov_count += 1
            f['dict_override'] = True
            if ov['action'] == 'untag':
                f['tag'] = False
                f['decided'] = 'untagged'
                f.pop('picked', None)
            else:
                ol = str(ov.get('lang') or '').strip()
                oc = langtag.without_suppressed_script(langtag.shortest(ol) or ol)
                if langtag.valid_part(oc):
                    f['lang'] = oc
                    f['tag'] = True
                    f['decided'] = 'changed'
                    f.pop('custom', None)
                else:
                    c2 = langtag.custom(ol)
                    if c2 and langtag.registered(c2):
                        f['lang'] = c2
                        f['tag'] = True
                        f['decided'] = 'changed'
                        f['custom'] = True
                    else:
                        f['tag'] = False
                        f['decided'] = 'untagged'
                if isinstance(ov.get('places'), list) and f.get('tag'):
                    mine = {langreq.row_id(pg_, sg_) for pg_, sg_, fi_ in langreq.rows(lp) if fi_ == i}
                    pk = sorted({y for x in ov['places'] if isinstance(x, str) for y in x.split(';')} & mine)
                    if pk and len(pk) < len(mine):
                        f['picked'] = pk
                    elif not pk:
                        f['tag'] = False
                        f['decided'] = 'untagged'
                        f.pop('picked', None)
                    else:
                        f.pop('picked', None)
        else:
            f.pop('dict_override', None)
            f.pop('picked', None)
            if confirmed:
                f['lang'] = lang
                f['tag'] = True
                f['decided'] = 'tagged'
                if custom:
                    f['custom'] = True
                else:
                    f.pop('custom', None)
            elif declined:
                f['tag'] = False
                f['decided'] = 'untagged'
            else:
                f['lang'] = lang
                f['tag'] = False
                f.pop('decided', None)
    dr['overrides'] = ov_count


def ocr_misreads_page(
    R: str, run_dir: str | None = None, start: int = 0, n: int = LANG_PAGE, flt_info: dict | None = None
) -> dict[str, Any]:
    """Paginated slice of Suspected OCR Misreads (c5) for the review page's informational fold (#162)."""
    fi = flt_info if isinstance(flt_info, dict) else language_filter_info(R, run_dir)
    mis = fi.get('ocr_misreads')
    if not mis or not mis.get('count'):
        return {'total': 0, 'listed': 0, 'start': 0, 'rows': []}
    rows = mis.get('forms') or []
    return {'total': int(mis['count']), 'listed': len(rows), 'start': start, 'rows': rows[start : start + n]}


def excluded_forms_all(R: str, run_dir: str | None = None, flt_info: dict | None = None) -> dict[str, list]:
    """Full per-category excluded word-form lists ({kind: [{form, pages}, ...]}), for "Add a word form"'s note (#162; #220:
    excluded_index; the page no longer lists them).
    Reads excluded['forms'] when saved; on older runs that saved only 20-form samples, reconstructs the full lists once
    from _audit/lang_candidates.json when available, else falls back to excluded['samples']."""
    run_dir = run_dir or R
    fi = flt_info if isinstance(flt_info, dict) else language_filter_info(R, run_dir)
    excl = fi.get('excluded')
    if not isinstance(excl, dict) or not excl.get('total'):
        return {}
    if isinstance(excl.get('forms'), dict) and any(excl['forms'].values()):
        return excl['forms']
    # Older run (saved samples only): reconstruct full lists once from _audit/lang_candidates.json if present
    lc = None
    for base in (run_dir, R):
        p = os.path.join(base, '_audit', 'lang_candidates.json')
        if os.path.isfile(p):
            lc = load(p)
            if isinstance(lc, dict):
                break
    if isinstance(lc, dict) and isinstance(lc.get('places'), list) and isinstance(lc.get('words'), dict):
        try:
            from lib import langfilter

            fs = langreq.forms(lc['places'])
            dig = load(os.path.join(run_dir, '_audit', 'digest.json')) or load(
                os.path.join(R, 'reviews', '_audit', 'digest.json')
            )
            flt = langfilter.filter_forms(fs, lc['words'], digest=dig, run_dir=run_dir, dict_scope='off')
            rebuilt = (flt.get('excluded') or {}).get('forms')
            if isinstance(rebuilt, dict) and any(rebuilt.values()):
                return _rebuilt_for_run(rebuilt, excl)
        except Exception:
            pass
    return excl.get('samples') if isinstance(excl.get('samples'), dict) else {}


def _rebuilt_for_run(rebuilt, excl):
    """The rows to list for an older run (saved samples only, #220), per kind it saved. The rebuild uses today's filter,
    so it can differ from what the run did: when it agrees (same counts, every saved sample in it) it is listed as it
    is. Otherwise each saved kind lists its rebuilt rows, web addresses and file names under fragments (where the filter
    listed them before they had a kind of their own), and any saved sample missing from them, so no row is lost. The
    counts stay the run's; the page gives both numbers when they differ."""
    saved = {k: int(n or 0) for k, n in (excl.get('by_kind') or {}).items()}
    samples = excl.get('samples') if isinstance(excl.get('samples'), dict) else {}
    fm = lambda x: x.get('form') if isinstance(x, dict) else x
    if {k: len(v) for k, v in rebuilt.items() if v} == {k: n for k, n in saved.items() if n} and all(
        fm(x) in {fm(y) for y in rebuilt.get(k) or []} for k, v in samples.items() for x in v
    ):
        return rebuilt
    out = {}
    for k in saved:
        rows = list(rebuilt.get(k) or [])
        web = (rebuilt.get('web') or []) if k == 'fragments' and 'web' not in saved else []
        have = {fm(x) for x in rows}
        extra = [x for x in samples.get(k) or [] if fm(x) not in have]
        if web or extra:
            rows = sorted(
                rows + web + extra, key=lambda x: (((x.get('pages') or [0])[0] if isinstance(x, dict) else 0), fm(x))
            )
        out[k] = rows
    return out


def excluded_index(forms_map: dict[str, list] | None) -> dict[str, str]:
    """#220: {word-form key: kind} for the forms the filter left out before the AI request (forms_map: excluded_forms_all,
    an older run's rebuilt lists included), so "Add a word form" can say why a form it finds was not sent. The key is
    addform.key (case, spacing and apostrophes ignored); a form listed under two kinds keeps the first in EXCLUDED_KINDS."""
    from review import addform

    out = {}
    for k in EXCLUDED_KINDS + tuple(x for x in (forms_map or {}) if x not in EXCLUDED_KINDS):
        for x in (forms_map or {}).get(k) or []:
            f = x.get('form') if isinstance(x, dict) else x
            if isinstance(f, str) and f.strip():
                out.setdefault(addform.key(f), k)
    return out


EXCLUDED_KINDS = ('scientific', 'fragments', 'respellings', 'web')  # the filter's kinds, in review.md's order
