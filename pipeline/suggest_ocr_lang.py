"""suggest_ocr_lang.py: "Suggest language with AI" (#211 (Intake: suggest OCR language with a small vision-AI check when local
detection cannot tell Chinese from Japanese)). PAID, one small request, and only when you say yes.

    python suggest_ocr_lang.py RUN_DIR --pdf PDF --kind first|cjk|reocr --choices CODE,CODE,… [--dry-run] [--reply FILE]
                               [--model ID] [--max-usd N] [--book-max-usd N] [--plan SHA] [--yes]

RUN_DIR is a run waiting on "Language of the Scanned Pages" with nothing preselected; PDF is the original it was started
from; --kind is the question (first: before intake, Han characters with no kana; cjk: intake's CJK stop; reocr: CJK under an
existing OCR layer that lacks it); --choices are the OCR languages the question offers (webapp/books.py OCR_CHOICES as
installed). A question about Chinese, Japanese or Korean text (--kind cjk or reocr, or a 'first' question whose scans showed
Han characters with no kana or Hangul, or both kana and Hangul) lets the AI answer only with the CJK packs, with
prompts/ocr_lang_cjk_v1.md; any other question (another script, or none told) with every offered language, with
prompts/ocr_lang_v1.md (lib/ocrlang.py scope). Up to 4 scanned pages (lib/ocrlang.py pick_pages; a CJK question with fewer than 4 flagged pages first probes
for more with intake's CJK probe, up to 24 pages or 90 seconds, saved in RUN_DIR/_intake/ai_lang_cjk_search.json and reused;
OCR_LANG_SEARCH=off skips it) are rendered at 150 DPI into
RUN_DIR/_intake/ai_lang_pages/ and sent in ONE request, always with data_collection: deny. The answer is one of the offered
codes or null, with a reason in plain words (anything else is read as null, with a note), saved to
RUN_DIR/_intake/ai_lang_suggestion.json. It is only a suggestion: the run page preselects it and a person still chooses
and selects "Continue"; nothing goes on by itself.

--dry-run saves the estimate (RUN_DIR/_intake/ai_lang_estimate.json) and stops: the app shows its ceiling before any spend.
--plan SHA (the app's Spend): refused unless what would be sent is exactly what the estimate shown covered. The step refuses
before any request when its worst case passes --max-usd (default OCR_LANG_MAX_USD, else $0.10), when the PDF's spending so
far plus it passes --book-max-usd (BOOK_MAX_USD, else the per-PDF limit of lib/costs.py), or when the credit is lower. It
asks y/N unless AUTO=1 or --yes. The model is anthropic/claude-sonnet-5.6 unless --model or OCR_LANG_AI_MODEL names another.
--reply FILE uses a saved answer instead of a request (no cost, no network: the tests and the app's test mode).
Exit 1: refused or failed, with the reason.
"""

import sys, os, json, argparse, datetime, base64, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import ocrlang as OL, costread, costs, aisend, requestbudget, sendcheck, settings
from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them


def load_env():
    d = HERE
    while True:
        p = os.path.join(d, '.env')
        if os.path.isfile(p):
            for line in open(p, encoding='utf-8'):
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, v = line.split('=', 1)
                    k = k.strip().removeprefix('export ').strip()
                    if not os.environ.get(k):
                        os.environ[k] = v.strip().strip('"').strip("'")
            return
        if os.path.dirname(d) == d:
            return
        d = os.path.dirname(d)


def get(url, key=None):
    h = {'User-Agent': 'pdfremproto1', **({'Authorization': f'Bearer {key}'} if key else {})}
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return json.load(r)


def num(name, default):
    try:
        return float(settings.get(name) or default)
    except ValueError:
        sys.exit(f'refused: {name} must be a number: {settings.get(name)}')


def body_of(p, prompt, R):
    """The one request: the page images, then the prompt; data_collection: deny always."""
    content = [
        {
            'type': 'image_url',
            'image_url': {
                'url': 'data:image/jpeg;base64,'
                + base64.b64encode(open(os.path.join(R, i['file']), 'rb').read()).decode('ascii')
            },
        }
        for i in p['images']
    ]
    content.append({'type': 'text', 'text': prompt})
    b = {
        'model': p['model'],
        'max_tokens': p['max_tokens'],
        'usage': {'include': True},
        'provider': {'data_collection': 'deny'},
        'messages': [{'role': 'user', 'content': content}],
    }
    if p['model'].startswith('google/'):
        b['reasoning'] = {'effort': 'low'}  # as measured in the calibration (03 §2)
    return b


def cjk_prober(pdf):
    """(probe, langs, close) for the CJK page search, with intake's own probe and its strong-page test (review 06 M3: the same
    cjk_probe + cjk_page_strong as the CJK stop, at its 300 DPI); (None, why, None) when Tesseract or its CJK packs are missing.
    The PDF is opened at the first probe only (a reused search never opens it)."""
    import subprocess, tempfile, shutil

    try:
        have_ = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True, timeout=30).stdout.split(
            '\n'
        )[1:]
    except (OSError, subprocess.SubprocessError):
        return None, 'Tesseract is not installed', None
    import intake

    have = [l for l in intake.CJK_PROBE_LANGS.split('+') if l in {x.strip() for x in have_}]
    if not have:
        return None, f'none of the Tesseract packs {intake.CJK_PROBE_LANGS} is installed', None
    st = {}

    def probe(pg):
        if 'doc' not in st:
            import pypdfium2 as pdfium

            st['doc'] = pdfium.PdfDocument(pdf)
            st['tmp'] = tempfile.mkdtemp(prefix='ai_lang_search_')
        img = os.path.join(st['tmp'], f'p{pg}.png')
        intake.render(st['doc'], pg - 1, intake.OCR_DPI, img)
        try:
            with intake.places.place():
                r = intake.cjk_probe(
                    img, '+'.join(have), detail=True
                )  # one of the computer's places for page work (#227)
        finally:
            os.remove(img)
        return {'strong': intake.cjk_page_strong(r), **{k: r[k] for k in ('cn', 'cd', 'med60', 'ln2')}}

    def close():
        if 'doc' in st:
            st['doc'].close()
            shutil.rmtree(st['tmp'], ignore_errors=True)

    return probe, '+'.join(have), close


def find_cjk_pages(R, pdf, kind, flagged, scanned, skip):
    """Review 06 M3: a CJK question with fewer than 4 flagged pages looks for more before topping up (OCR_LANG_SEARCH=off
    turns it off). Returns the search's summary for the plan, or None when not needed."""
    if len({int(x) for x in flagged}) >= OL.N_PAGES or not settings.not_off('OCR_LANG_SEARCH'):
        return None
    probe, langs, close = cjk_prober(pdf)
    if probe is None:
        return {'found': [], 'not_run': langs}
    done = []
    if kind == 'cjk':
        import intake

        done = OL.stop_probed(OL._load(os.path.join(OL.intake_dir(R), 'intake.json')), intake.PROBE_SAMPLE)
    try:
        d = OL.search(
            R,
            OL.sha_file(pdf),
            kind,
            flagged,
            scanned,
            skip,
            probe,
            done,
            langs=langs,
            on_start=lambda: print('▶ cjk page search', flush=True),
        )
    finally:
        close()
    if not d['reused']:
        print(f'✓ cjk page search: {d["seconds"]:.1f}s', flush=True)
    return {k: d.get(k) for k in ('found', 'seconds', 'stopped', 'reused')} | {
        'probed': len(d.get('probed') or []),
        'skipped_as_probed': d.get('skipped_as_probed'),
    }


def plan(R, pdf, kind, choices, model, template, prompt_file, sc='all'):
    """What would be sent, rendered now (the same input gives the same images): {pdf_sha256, kind, pages, images, model, …}."""
    if kind not in OL.KINDS:
        raise OL.Stop(f'--kind must be one of {", ".join(OL.KINDS)}')
    if not os.path.isfile(pdf):
        raise OL.Stop(f'the PDF {pdf} is not there')
    if not choices:
        raise OL.Stop('no language is offered (--choices)')
    flagged, scanned, skip = OL.pages_for(R, kind, pdf)
    cs = find_cjk_pages(R, pdf, kind, flagged, scanned, skip) if sc == 'cjk' else None
    pages = OL.pick_pages(list(flagged) + list((cs or {}).get('found') or []), scanned, skip)
    if not pages:
        raise OL.Stop('no scanned page to send')
    images = OL.render(pdf, pages, os.path.join(OL.intake_dir(R), OL.PAGES_DIR))
    prompt = OL.prompt_text(template, choices)
    p = {
        'pdf_sha256': OL.sha_file(pdf),
        'kind': kind,
        'pages': pages,
        'flagged': sorted({int(x) for x in flagged}),
        'images': images,
        'model': model,
        'prompt_file': prompt_file,
        'prompt_sha256': OL.prompt_sha(template),
        'choices': [c for c, _ in choices],
        'max_tokens': OL.MAX_TOKENS,
        'input_est': OL.input_estimate(images, prompt),
        'scope': sc,
        **({'cjk_search': cs} if cs else {}),
    }
    p['plan_sha256'] = OL.plan_sha(p)
    return p, prompt


def save(R, d):
    p = os.path.join(OL.intake_dir(R), OL.SAVED)
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)


def answered(R, p, text, cost, worst_unknown, calls, outcome, finish=None):
    """The answer saved: one offered code or None, its reason, and what it cost this folder."""
    allowed = p['choices']
    r = (
        OL.parse(text, allowed, finish)
        if outcome == 'done'
        else {
            'lang': None,
            'reason': '',
            'note': {'cut_off': "the AI's reply was cut off", 'failed': 'the AI request failed'}[outcome],
        }
    )
    d = {
        'schema': 'ocr-lang-suggestion/1',
        'date': datetime.datetime.now().isoformat(timespec='seconds'),
        'pdf_sha256': p['pdf_sha256'],
        'kind': p['kind'],
        'scope': p.get('scope'),
        'pages': p['pages'],
        'model': p['model'],
        'prompt_file': p['prompt_file'],
        'prompt_sha256': p['prompt_sha256'],
        'choices': allowed,
        'plan_sha256': p['plan_sha256'],
        'data_collection': 'deny',
        'outcome': outcome,
        **r,
        **({'cjk_search': p['cjk_search']} if p.get('cjk_search') else {}),
        'cost_usd': requestbudget.rounded_up(cost),
        **({'worst_usd': aisend.rounded_up(worst_unknown)} if worst_unknown else {}),
        **({'calls': calls} if calls else {}),
    }
    old = OL.saved(R)  # an earlier check's money stays counted (a new one replaces its answer only)
    if old and (old.get('cost_usd') or old.get('worst_usd') or old.get('earlier_cost_usd')):
        d['earlier_cost_usd'] = requestbudget.rounded_up(
            float(old.get('earlier_cost_usd') or 0) + float(old.get('cost_usd') or 0) + float(old.get('worst_usd') or 0)
        )
    save(R, d)
    return d


def words(d):
    if d['lang']:
        return f'suggested {d["lang"]}: {d["reason"]}'
    return 'no single language: ' + (d.get('note') or d.get('reason') or 'no reason given')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('run_dir')
    ap.add_argument('--pdf', required=True)
    ap.add_argument('--kind', required=True)
    ap.add_argument('--choices', required=True)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--reply', default=None)
    ap.add_argument('--model', default=None)
    ap.add_argument('--yes', action='store_true')
    ap.add_argument('--plan', default=None)
    ap.add_argument('--pdf-sha256', default=None)
    ap.add_argument('--max-usd', type=float, default=None)
    ap.add_argument('--book-max-usd', type=float, default=None)
    args = ap.parse_args(argv)
    R, pdf = costread.for_step(os.path.abspath(args.run_dir)), os.path.abspath(args.pdf)
    if args.pdf_sha256 and (why := sendcheck.other_pdf(pdf, args.pdf_sha256)):
        sys.exit(f'refused before any AI request: {why}')
    dry = args.dry_run or bool(settings.get('ESTIMATE'))
    max_usd = args.max_usd if args.max_usd is not None else num('OCR_LANG_MAX_USD', OL.DEFAULT_MAX_USD)
    book_max = (
        args.book_max_usd
        if args.book_max_usd is not None
        else num('BOOK_MAX_USD', costs.DEFAULT_LIMITS['per_book_usd'])
    )
    model = args.model or settings.get('OCR_LANG_AI_MODEL') or OL.DEFAULT_MODEL
    try:
        from webapp import books as BK

        names = dict(BK.OCR_CHOICES)
    except Exception:
        names = {}
    codes = [c.strip() for c in args.choices.split(',') if c.strip()]
    bad = [c for c in codes if c not in names]
    if bad:
        sys.exit(f'refused: not an OCR language the app offers: {", ".join(bad)}')
    sc = OL.scope(R, args.kind)  # a CJK question: the CJK packs only (a reply of another is read as none)
    codes = OL.offered(sc, codes)
    if not codes:
        sys.exit('refused: none of the languages offered is one the AI may answer with for this question')
    pf = OL.prompt_path(HERE, OL.prompt_file(sc))
    if not pf:
        sys.exit(f'refused: no prompt file {OL.prompt_file(sc)} in pipeline/prompts/ or prompts/')
    template = open(pf, encoding='utf-8').read()
    try:
        p, prompt = plan(R, pdf, args.kind, [(c, names[c]) for c in codes], model, template, os.path.basename(pf), sc)
    except OL.Stop as e:
        sys.exit(f'refused: {e}')
    cs_ = p.get('cjk_search') or {}
    print(
        f'AI language check: pages {", ".join(map(str, p["pages"]))} ({len(p["flagged"])} flagged'
        + (f', {len(cs_.get("found") or [])} found by the CJK page search' if cs_ else '')
        + f') · {model}'
    )
    if args.plan and args.plan != p['plan_sha256']:
        sys.exit(
            'refused before any AI request: the pages, model, instructions or languages changed since the estimate was shown; get a new estimate'
        )
    if args.reply:
        try:
            text = open(os.path.abspath(args.reply), encoding='utf-8').read()
        except OSError as e:
            sys.exit(f'refused: the saved reply {args.reply} cannot be read ({e})')
        d = answered(R, p, text, 0.0, 0.0, None, 'done')
        print(f'AI language check: saved reply used, no cost ({words(d)})')
        return 0
    load_env()
    key = settings.get('OPENROUTER_API_KEY')
    try:
        m = next((x for x in get('https://openrouter.ai/api/v1/models')['data'] if x['id'] == model), None)
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        sys.exit(f'refused: could not reach OpenRouter to look up the model: {e}')
    if m is None:
        sys.exit(f'refused: model "{model}" is not on OpenRouter')
    if 'image' not in ((m.get('architecture') or {}).get('input_modalities') or []):
        sys.exit(f'refused: {model} cannot take images')
    pin, pout = float(m['pricing']['prompt']), float(m['pricing']['completion'])
    worst = aisend.rounded_up(p['input_est'] * OL.INPUT_MARGIN * pin + p['max_tokens'] * pout)
    credit = aisend.credit_left(get, key) if key else None  # what the key's limit and the account's balance leave
    est = {
        'schema': 'ocr-lang-estimate/1',
        **{k: v for k, v in p.items()},
        'price_per_million': [round(pin * 1e6, 4), round(pout * 1e6, 4)],
        'worst_case_usd': worst,
        'cap_usd': max_usd,
        'written': datetime.datetime.now().isoformat(timespec='seconds'),
    }
    if credit is not None:
        est['credit_available_usd'] = round(credit, 4)
    with open(os.path.join(OL.intake_dir(R), OL.ESTIMATE), 'w', encoding='utf-8') as f:
        json.dump(est, f, indent=1, ensure_ascii=False)
    spent = costs.book_spent(R)
    print(f'AI language check: Max Estimated Cost: ${worst:.2f} · Limit: ${max_usd:.2f}')
    if worst > max_usd:
        sys.exit(
            f'refused before any AI request: the check could cost up to ${worst:.2f}, more than the limit of ${max_usd:.2f}. '
            f'To run it, raise the limit for this run: OCR_LANG_MAX_USD={costs.up(worst):.2f}'
        )
    if not dry and spent + worst > book_max:
        sys.exit(
            f'refused before any AI request: this PDF has spent ${spent:.2f} and the check could add ${worst:.2f}, more than the limit of '
            f'${book_max:.2f} per PDF. To run it, raise the limit for this run: BOOK_MAX_USD={int(spent + worst) + 1}'
        )
    if dry:
        print('dry run: nothing sent')
        return 0
    if not key:
        sys.exit(
            'refused: no OPENROUTER_API_KEY: put it in a .env file in pipeline/ or a folder above it, or export it'
        )
    if credit is not None and credit < worst:
        sys.exit(f'refused: the check could cost up to ${worst:.2f}, more than the ${credit:.2f} of credit left')
    if not (settings.get('AUTO') or args.yes):
        try:
            ok = input(f'Send {len(p["pages"])} page image(s) to the AI now (up to ${worst:.2f})? [y/N] ')
        except EOFError:
            ok = 'n'
        if not ok.strip().lower().startswith('y'):
            print('not sent')
            return 0
    changed = lambda: sendcheck.other_pdf(pdf, p['pdf_sha256'])
    sendcheck.arm(sendcheck.Gate(R, changed, (pdf,)))  # the request and its second try ask it first
    limits = {
        'check': (max_usd, 0.0),
        'per-PDF': (book_max, spent),
        'credit': (credit, 0.0),
    }
    budget = aisend.Budget(limits, {'1': worst})
    r = aisend.call(
        aisend.openrouter(key, 300),
        body_of(p, prompt, R),
        '1',
        worst,
        budget,
        label='AI language check',
        readable=OL.readable,
    )
    f_ = r['final']
    outcome = 'failed' if 'error' in f_ else 'cut_off' if f_.get('finish') == 'length' else 'done'
    calls = [
        {
            k: c.get(k)
            for k in (
                'attempt',
                'seconds',
                'cost',
                'finish',
                'error',
                'why',
                'worst_usd',
                'input_tokens',
                'output_tokens',
            )
            if c.get(k) is not None
        }
        for c in r['calls']
    ]
    d = answered(R, p, f_.get('text') or '', r['cost_usd'], r['worst_usd'], calls, outcome, f_.get('finish'))
    print(f'AI language check: ${(d["cost_usd"] or 0) + (d.get("worst_usd") or 0):.4f} · {words(d)}')
    return 0 if outcome == 'done' else 1


if __name__ == '__main__':
    sys.exit(main())
