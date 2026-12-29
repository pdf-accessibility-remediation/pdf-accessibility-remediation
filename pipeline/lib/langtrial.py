"""#187: Quiet trial pass for language-tag reachability before the first review.

Unified with review/core.py::dry_run() (review 02 H2): during `review_workorder.py --prepare`,
apply.py runs once on a temporary copy with every AI language form enabled (`tag: True`,
unfiltered places, valid non-document placeholder tag when the AI left `lang` empty). The
trial PDF is discarded and only the compact language-parts result is saved as `trial_lang.json`,
which `review/core.py::lang_untaggable()` reads before any real apply result exists and
`report.py` removes once a real result is built.

Caveat (review 02 L3): when a page fails pixel verification during `fix_language_parts`,
apply.py's `alone()` retries per MCID `('r', m)`. Because the trial enables every AI form at
once, a place sharing an MCID with another form that a reviewer later leaves untagged could
rarely behave differently on the real apply; the real apply's own record (`record.json`)
always replaces `trial_lang.json` after Finish review.
"""

import collections, copy, hashlib, json, os
from lib import plumb_fix, langreq, langresult, langtag, plpages, scripts  # noqa: F401

TRIAL_FILE = 'trial_lang.json'
SCHEMA = 'lang-trial/0.1'


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _sha_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def has_forms(ai_wo):
    """True when the AI work order carries language_parts word forms worth testing (H5: excludes non-overridden
    dictionary-rule forms, which are not shown as per-row items on the review page)."""
    lp = (ai_wo or {}).get('language_parts')
    if not isinstance(lp, dict) or not lp.get('forms'):
        return False
    return any(
        isinstance(f, dict) and not (f.get('rule') == 'dictionary' and not f.get('dict_override')) for f in lp['forms']
    )


def _primary(tag):
    n = langtag.norm(tag) if tag else None
    return (n or str(tag or '')).split('-', 1)[0].lower()


def _placeholder_lang(doc_lang):
    return 'de' if _primary(doc_lang or 'en') == 'fr' else 'fr'


def trial_workorder(ai_wo, base_wo=None):
    """Build (trial_wo, trial_lp) from ai_wo (or base_wo): every non-dictionary form in language_parts.forms is
    enabled (`tag: True`), unfiltered (`picked` cleared), and given a valid non-document BCP-47
    tag if the AI left `lang` empty or set it to the document language. Non-overridden `rule == 'dictionary'`
    forms stay `tag: False` (#162, H5) so prepare() never renders hundreds of pages for book-level dictionary spans."""
    wo = copy.deepcopy(base_wo if base_wo is not None else (ai_wo or {}))
    lp = wo.get('language_parts')
    if not isinstance(lp, dict) or not lp.get('forms'):
        return wo, None
    doc_lang = ((wo.get('document') or {}).get('lang') if isinstance(wo.get('document'), dict) else None) or 'en'
    doc_prim = _primary(doc_lang) or 'en'
    ph = _placeholder_lang(doc_lang)
    any_tested = False
    for f in lp['forms']:
        if not isinstance(f, dict):
            continue
        if f.get('rule') == 'dictionary' and not f.get('dict_override'):
            f['tag'] = False
            continue
        any_tested = True
        f['tag'] = True
        f.pop('picked', None)
        lg = langtag.norm(f.get('lang')) if f.get('lang') else None
        if not lg or _primary(lg) == doc_prim:
            f['lang'] = ph
    return (wo, lp) if any_tested else (wo, None)


def _compact_apply_lp(lang_log):
    """Keep only the compact fields langresult.read() needs (no full per-span list)."""
    ll = lang_log if isinstance(lang_log, dict) else {}
    spans = ll.get('spans') if isinstance(ll.get('spans'), list) else []
    hj = list(ll.get('hyphen_joined') or [])
    for x in spans:
        if isinstance(x, dict) and x.get('hyphen'):
            hj.append({'key': x.get('key'), 'pids': list(x.get('pids') or [])})
    rs = ll.get('rule_spans') if isinstance(ll.get('rule_spans'), dict) else langresult.rule_spans(spans)
    return {
        'record': ll.get('record'),
        'refused_places': list(ll.get('refused_places') or []),
        'local_rule_places': list(ll.get('local_rule_places') or []),
        'hyphen_joined': hj,
        'rule_spans': rs,
    }


def save_trial(run_dir, pdf_path, ai_wo, trial_lp, apply_log, seconds):
    """Persist R/trial_lang.json from a trial apply.py log. Returns the saved path or None."""
    if not trial_lp or not isinstance(apply_log, dict):
        return None
    out_path = os.path.join(run_dir, TRIAL_FILE)
    data = {
        'schema': SCHEMA,
        'pdf_sha256': _sha256_file(pdf_path),
        'ai_sha256': _sha_json(ai_wo),
        'seconds': seconds,
        'language_parts': trial_lp,
        'apply_language_parts': _compact_apply_lp(apply_log.get('language_parts')),
    }
    tmp = out_path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, out_path)
    return out_path


def _load_valid(run_dir, pdf_path, ai_wo):
    if not run_dir or not pdf_path or not os.path.isfile(pdf_path):
        return None
    p = os.path.join(run_dir, TRIAL_FILE)
    if not os.path.isfile(p):
        return None
    try:
        d = json.load(open(p, encoding='utf-8'))
        if not isinstance(d, dict) or d.get('schema') != SCHEMA:
            return None
        if d.get('pdf_sha256') != _sha256_file(pdf_path):
            return None
        if d.get('ai_sha256') != _sha_json(ai_wo):
            return None
        return d
    except (OSError, ValueError, TypeError):
        return None


def valid(run_dir, pdf_path, ai_wo):
    """True when R/trial_lang.json exists and matches both the current PDF and workorder.ai.json."""
    return _load_valid(run_dir, pdf_path, ai_wo) is not None


def read_trial(run_dir, pdf_path, ai_wo):
    """Read R/trial_lang.json into langresult.read()'s form when valid, else None."""
    d = _load_valid(run_dir, pdf_path, ai_wo)
    if d is None:
        return None
    return langresult.read(d.get('language_parts'), d.get('apply_language_parts'))


def predict_local_rules(pdf_path, ai_wo):
    """Fallback predictor when trial_lang.json is absent (e.g. REVIEW_DRYRUN=off or older runs):
    find runs that apply.py's fixed kana/Hangul rule tags on its own (matching apply.py lines
    1745-1746). Returns {(page, mcid): lang_code}."""
    lp = (ai_wo or {}).get('language_parts')
    if not pdf_path or not os.path.isfile(pdf_path) or not isinstance(lp, dict):
        return {}
    pages_needed = {pg for pg, _segs, _fi in langreq.rows(lp)}
    if not pages_needed:
        return {}
    doc_lang = ((ai_wo.get('document') or {}).get('lang') if isinstance(ai_wo.get('document'), dict) else None) or 'en'
    kana_runs = lp.get('kana_runs')
    explicit = {
        (int(r['page']), int(r['mcid'])): r.get('lang')
        for r in (lp.get('runs') or [])
        if isinstance(r, dict) and r.get('page') and r.get('mcid') is not None and r.get('lang')
    }
    out = {}
    pl = None
    try:
        pl = plpages.Lazy(pdf_path)
        n_pages = len(pl.pages)
        for pno in sorted(pages_needed):
            if not (1 <= pno <= n_pages):
                continue
            by_m = collections.defaultdict(list)
            for c in pl.page(pno).chars:
                m = c.get('mcid')
                if m is not None and c.get('mcs') is None:
                    by_m[m].append(c.get('text') or '')
            for m, cs in by_m.items():
                if (pno, m) in explicit:
                    out[(pno, m)] = explicit[(pno, m)]
                    continue
                t = ''.join(cs)
                k = scripts.kind(t)
                if not k:
                    continue
                what, val = scripts.action(k, t, doc_lang, kana_runs)
                if what == 'tag' and val:
                    out[(pno, m)] = val
    except Exception:
        return {}
    finally:
        if pl is not None:
            try:
                pl.close()
            except Exception:
                pass
    return out
