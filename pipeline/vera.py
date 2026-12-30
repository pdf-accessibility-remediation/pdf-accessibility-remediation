"""vera.py: run veraPDF (WCAG 2.2 machine profile) on one PDF and sort its failures into WCAG and PDF/UA-only.

    python vera.py FILE.pdf OUT.json     validate FILE.pdf, write the summary to OUT.json
    python vera.py --renew FILE.pdf OUT.json   the same, only when OUT.json is missing or was made with another profile;
                                         a result that can't be made again is kept as it is
    python vera.py --outdated OUT.json   exit 0 if OUT.json was made with another profile than today's, else 1
    python vera.py --check               exit 0 if veraPDF runs (or VERAPDF=off), else print why and exit 1

audit.py runs it on the original and verify.py on the result, each in the background while their own checks run:
    job = vera.start(pdf); ...; summary = vera.finish(job)

veraPDF is found from $VERAPDF (path to the `verapdf` launcher), else `verapdf` on PATH; VERAPDF=off skips it.
The profile is pinned in verapdf/WCAG-2-2-Machine.xml; verapdf/rules.json says which success criterion each rule
belongs to, or why it is PDF/UA-only. A rule not listed there counts as WCAG and is listed as unclassified.
The profile includes the PDF/UA-1 rules, so one run serves both the WCAG count and the PDF/UA view. 28 of its rules name
their objects as veraPDF's own PDF/UA-1 profile does, because the names in the published file make no checks; 11 others
still make none and are written into each result as rules_not_run (lib/verarules.py, #227).

Each failed rule also says who can fix it:

    executor   apply.py fixes it by itself, whatever the work order says (flags, links, note IDs, the OCR layer's font,
               role-map loops and remaps of standard tags, Lang spelling, header-cell scope, tags directly in a list)
    model      it needs a decision the work order can carry (alt text, headings, language, untagged content, role map,
               a table's rows and columns that don't add up); 'key' names the work-order key and 'objs' the tags it failed on
    person     nothing in the pipeline fixes it (fonts, Formula alt, the PDF/UA claim), or the AI isn't told about it yet:
               the 28 rules on tables, lists, contents and headings built from the wrong tags, except 7.2-19

The full summary goes to verapdf.json (audit) and the verify JSON (verify); report.py compares the two.
pdfua_check(summary) is the digest's view, in the shape decide.py reads (it sends the model only the 'model' rules, and
the count of the others). The 28 rules are left out of it, so what the AI is sent stays the same.
"""

import sys, os, re, json, shutil, subprocess, tempfile, time, hashlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import verarules
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, 'verapdf', 'WCAG-2-2-Machine.xml')
RULES = json.load(open(os.path.join(HERE, 'verapdf', 'rules.json'), encoding='utf-8'))['rules']


def time_limit():
    """Seconds: VERAPDF_TIMEOUT, or 900 when it is not set or not a whole number above 0 ("15m")."""
    try:
        most = int(os.environ.get('VERAPDF_TIMEOUT') or 0)
    except ValueError:
        most = 0
    return most if most > 0 else 900


TIMEOUT = time_limit()  # the largest sample takes under 10
SHOWN = 20  # the failed checks kept as tags and examples, and all the AI is told of
LISTED = 500  # failed checks veraPDF lists per rule: pages come from these (#227). Not -1: over 10,000 in all, veraPDF drops some of every rule's
SEVERITY = ('critical', 'major', 'minor', 'cosmetic')

EXECUTOR = {
    '6.2-1',
    '7.1-10',
    '7.1-11',
    '7.9-1',
    '7.9-2',
    '7.18.1-2',
    '7.18.3-1',
    '7.18.5-1',
    '7.18.5-2',
    '7.21.8-1',
    '7.1-6',
    '7.1-7',
    '7.2-29',  # apply.py: role-map loops and remaps of standard tags, Lang spelling
    '7.2-19',
}  # a tag directly in a list gets a list item (lib/listkids.py); an unclear list is left for a person
# A rule the work order can fix, and the work-order key that fixes it (the model is told the key). A model rule with no
# key here (other than a language rule, fixed by document.lang) is sent with key null and listed in review.md.
KEY = {
    '7.1-1': 'artifacts',
    '7.1-2': 'artifacts',
    '7.1-3': 'artifacts',
    '7.1-5': 'rolemap',
    '7.1-9': 'document',
    '7.3-1': 'alt',
    '7.5-1': 'tables',
    '7.5-2': 'tables',  # fix_th_scope sets the plain cases; header rows the table lacks are a decision
    '4.1.2-18': 'retype',
    '4.1.2-19': 'retype',
    **{f'7.2-{n}': 'flatten' for n in (15, 41, 42, 43)},
}  # a table's rows and columns that don't add up
MODEL = {'7.1-3', '7.1-5', '7.1-9', *KEY}
PERSON = {
    '5-1',
    '7.7-1',
    '1.4.10-1',
    '7.18.6.2-2',
}  # PDF/UA claim (a person's sign-off); Formula alt, Figure BBox, media alt: no key fixes them


def who(rule: str, tags: list[str] | None) -> str:
    if rule in EXECUTOR:  # before ADDED: one of these 28 has a repair of its own
        return 'executor'
    if rule in verarules.ADDED:
        return 'person'  # #227: until a repair is agreed; "flatten" would take the table or list apart
    if rule in MODEL:
        return 'model'
    if rule in PERSON:
        return 'person'
    tags = set(tags or [])
    if tags & {'alt-text', 'figure', 'heading'} and not tags & {'annotation', 'table'}:
        return 'model'
    if 'lang' in tags:
        return 'model'
    return 'person'


def key_for(rule, tags):
    return KEY.get(rule) or ('document' if 'lang' in (tags or []) else None)


def profile_sha():
    return hashlib.sha256(open(PROFILE, 'rb').read()).hexdigest()[:12]


def outdated(s):
    return verarules.ran(s) and s.get('profile_sha256') != profile_sha()  # made with another set of rules than today's


def find():
    """(launcher path, None) or (None, reason it can't run)."""
    v = os.environ.get('VERAPDF', '')
    if v == 'off':
        return None, 'not run: VERAPDF=off'
    path = v or shutil.which('verapdf')
    if not path:
        return None, 'not run: veraPDF not installed (see README, "Verification with veraPDF")'
    if not (os.path.isfile(path) and os.access(path, os.X_OK)):
        return None, f'not run: VERAPDF={v} is not an executable file'
    return path, None


def version():
    path, why = find()
    if not path:
        return None, why
    try:
        r = subprocess.run([path, '--version'], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f'not run: {path} --version failed ({e})'
    m = re.search(r'veraPDF\s+(\S+)', r.stdout)
    return (
        (f'veraPDF {m.group(1)}', None)
        if r.returncode == 0 and m
        else (
            None,
            f'not run: {path} --version failed: {" ".join((r.stderr or r.stdout).split())[:200] or "no output"}',
        )
    )


def start(pdf):
    """Start veraPDF on pdf in the background. Returns a job for finish()."""
    path, why = find()
    job = {'pdf': pdf, 'why': why, 't0': time.time()}
    if not path:
        return job
    job['out'], job['err'] = tempfile.TemporaryFile(), tempfile.TemporaryFile()
    try:
        job['proc'] = subprocess.Popen(
            [path, '-p', PROFILE, '--format', 'json', '--maxfailuresdisplayed', str(LISTED), os.path.abspath(pdf)],
            stdout=job['out'],
            stderr=job['err'],
        )
    except OSError as e:
        job['why'] = f'not run: could not start {path} ({e})'
    return job


def finish(job):
    """Wait for the job and return its summary, or {'not_run': reason}."""
    if job.get('why'):
        return {'not_run': job['why']}
    p = job['proc']
    try:
        rc = p.wait(timeout=max(1, TIMEOUT - (time.time() - job['t0'])))
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        return {'not_run': f'not run: veraPDF took longer than {TIMEOUT} s (set VERAPDF_TIMEOUT)'}
    job['out'].seek(0)
    job['err'].seek(0)
    raw, err = job['out'].read(), job['err'].read().decode('utf-8', 'replace')
    try:
        rep = json.loads(raw)['report']
    except (ValueError, KeyError):
        last = [
            l for l in err.splitlines() if l.strip() and 'WARNING' not in l and not re.match(r'\w{3} \d+, \d{4}', l)
        ]
        return {'not_run': f'veraPDF failed (exit {rc}): {(last[-1] if last else "no report written")[:300]}'}
    ms = (rep['jobs'][0].get('processingTime') or {}).get('difference')
    return summarize(rep, job['pdf'], round(ms / 1000, 1) if ms is not None else None)


def run(pdf):
    return finish(start(pdf))


_PAGE = re.compile(r'pages\[(\d+)\]')
_OBJ = re.compile(r'\((\d+) 0 obj (?:SE|SA|PD)\w*')
_EX = re.compile(r'\((\d+) (\d+) obj (?:SE\w+ )?([^)]*)\)')
_SE = re.compile(r'\((\d+) (\d+) obj SE\w+ [^)]*\)')  # a structure element (tag) in a check's context


def _example(check):
    """One failed check as an example object: its obj, tag type, PDF page (if the context names one) and message."""
    ctx = check.get('context') or ''
    pg = _PAGE.findall(ctx)
    objs = _EX.findall(ctx)
    o = objs[-1] if objs else None
    return {
        'obj': f'{o[0]} {o[1]}' if o else None,
        'type': o[2] if o else None,
        'page': int(pg[-1]) + 1 if pg else None,
        'message': (check.get('errorMessage') or '')[:160],
    }


def _struct_pages(pdf, objnums):
    """Object numbers of structure elements -> first page each one draws on (None if it draws nothing)."""
    if not objnums:
        return {}
    import pikepdf
    from lib import pikeloops  # noqa: F401

    out = {}
    with pikepdf.open(pdf) as doc:
        pidx = {p.obj.objgen: i + 1 for i, p in enumerate(doc.pages)}

        def first_page(o, depth=0):
            if depth > 40 or not isinstance(o, pikepdf.Dictionary):
                return None
            pg = o.get('/Pg')
            if pg is not None and pg.objgen in pidx:
                return pidx[pg.objgen]
            k = o.get('/K')
            for kid in k if isinstance(k, pikepdf.Array) else [k] if k is not None else []:
                r = first_page(kid, depth + 1)
                if r:
                    return r
            return None

        for n in objnums:
            try:
                out[n] = first_page(doc.get_object((n, 0)))
            except Exception:
                out[n] = None  # an object veraPDF names but pikepdf can't resolve: no page shown
    return out


def summarize(rep, pdf, seconds):
    job = rep['jobs'][0]
    res = job.get('validationResult') or []
    res = res[0] if isinstance(res, list) and res else res
    if not res or job.get('taskException') or res.get('jobEndStatus') not in (None, 'normal'):
        why = (
            (job.get('taskException') or {}).get('exceptionMessage')
            or (res or {}).get('jobEndStatus')
            or 'no validation result'
        )
        return {'not_run': f'veraPDF could not validate the file: {str(why)[:300]}'}
    tool = next(
        (
            f'veraPDF {r["version"]}'
            for r in rep.get('buildInformation', {}).get('releaseDetails', [])
            if r.get('id') == 'apps'
        ),
        'veraPDF',
    )
    rules, objs = [], set()
    for rs in res['details'].get('ruleSummaries') or []:
        if rs.get('status', rs.get('ruleStatus', '')).lower() != 'failed':
            continue
        rid = f'{rs["clause"]}-{rs["testNumber"]}'
        cls = RULES.get(rid)
        pages, rule_objs = set(), set()
        for c in rs.get('checks') or []:
            ctx = c.get('context', '')
            m = _PAGE.search(ctx)
            if m:
                pages.add(int(m.group(1)) + 1)
            else:
                o = _OBJ.findall(ctx)
                if o:
                    rule_objs.add(int(o[-1]))
        objs |= rule_objs
        first = (rs.get('checks') or [])[:SHOWN]
        msgs = [c.get('errorMessage') for c in first if c.get('errorMessage')]
        named = lambda cs: sorted(
            {f'{m[0]} {m[1]}' for c in cs for m in _SE.findall(c.get('context', ''))[-1:]},
            key=lambda o: int(o.split()[0]),
        )
        se_objs, se_all = named(first), named(rs.get('checks') or [])
        rules.append(
            {
                'id': rid,
                'spec': 'WCAG 2.2' if 'WCAG' in rs.get('specification', '') else 'ISO 14289-1',
                'description': rs.get('description', ''),
                'severity': next((t for t in SEVERITY if t in (rs.get('tags') or [])), None),
                'failed': rs.get('failedChecks', 0),
                'shown': len(rs.get('checks') or []),
                'scope': cls['scope'] if cls else 'wcag',
                'wcag': cls.get('wcag', []) if cls else [],
                'why': cls.get('why') if cls else None,
                'unclassified': cls is None,
                'tags': rs.get('tags') or [],
                'who': who(rid, rs.get('tags')),
                'key': key_for(rid, rs.get('tags')) if who(rid, rs.get('tags')) == 'model' else None,
                'objs': se_objs[:SHOWN],
                **({'objs_all': se_all} if len(se_all) > len(se_objs) else {}),
                'examples': [_example(c) for c in first[:5]],
                'pages': sorted(pages),
                '_objs': sorted(rule_objs),
                'example': msgs[0][:240] if msgs else None,
            }
        )
    obj_page = _struct_pages(pdf, objs)
    for r in rules:
        r['pages'] = sorted(set(r['pages']) | {obj_page[o] for o in r.pop('_objs') if obj_page.get(o)})
    rules.sort(
        key=lambda r: (
            r['scope'] != 'wcag',
            SEVERITY.index(r['severity']) if r['severity'] in SEVERITY else 9,
            -r['failed'],
            r['id'],  # veraPDF doesn't list rules in a fixed order: two with the same count always stand in this one
        )
    )
    w = [r for r in rules if r['scope'] == 'wcag']
    u = [r for r in rules if r['scope'] != 'wcag']
    return {
        'tool': tool,
        'profile': res.get('profileName', os.path.basename(PROFILE)),
        'profile_sha256': profile_sha(),
        'rules_not_run': list(verarules.CANT_RUN),
        'seconds': seconds,
        'compliant': bool(res.get('compliant')),
        'passed_rules': res['details'].get('passedRules'),
        'failed_rules': res['details'].get('failedRules'),
        'totals': {
            'wcag_failed_rules': len(w),
            'wcag_failed_checks': sum(r['failed'] for r in w),
            'ua_only_failed_rules': len(u),
            'ua_only_failed_checks': sum(r['failed'] for r in u),
            'unclassified': [r['id'] for r in rules if r['unclassified']],
        },
        'rules': rules,
    }


def pdfua_check(s):
    """The digest's view of a summary, or {'skipped': why}: every failed rule with who fixes it. decide.py sends the
    model only the 'model' rules. verarules.ADDED are left out, as if they had not run (#227): the request and the digest
    of an earlier audit stay the same, byte for byte."""
    if 'not_run' in s:
        return {'skipped': s['not_run']}
    told = [r for r in s['rules'] if r['id'] not in verarules.ADDED]
    left = len(s['rules']) - len(told)
    failed = s['failed_rules'] - left if left else s['failed_rules']
    return {
        'tool': s['tool'],
        'profile': s['profile'],
        'compliant': s['compliant'] or bool(left and not failed),
        'failed_rules': failed,
        'rules': [
            {
                'rule': r['id'],
                'description': r['description'][:240],
                'tags': r['tags'],
                'failed': r['failed'],
                'who': r['who'],
                'key': r.get('key'),
                'examples': r['examples'],
                **(
                    {'objs': r.get('objs') or [], **({'objs_all': r['objs_all']} if r.get('objs_all') else {})}
                    if r['who'] == 'model'
                    else {}
                ),
            }
            for r in told
        ],
    }


def line(s):
    """One line for the terminal."""
    if 'not_run' in s:
        return s['not_run']
    none = len(verarules.not_run(s))  # veraPDF counts them as passed
    if s['compliant']:
        return f'{s["tool"]}: passes ({s["passed_rules"] - none} rules, {none} not checked)'
    t, by = s['totals'], {}
    for r in s['rules']:
        by[r['who']] = by.get(r['who'], 0) + 1
    return (
        f'{s["tool"]}: {t["wcag_failed_rules"]} WCAG rules failed ({t["wcag_failed_checks"]} checks) · '
        f'{t["ua_only_failed_rules"]} PDF/UA-only rules failed · fixed by '
        + ' · '.join(f'{k} {by[k]}' for k in ('executor', 'model', 'person') if k in by)
        + f' · {none} rules not checked'
        + (f' · {s["seconds"]} s' if s['seconds'] is not None else '')
    )


if __name__ == '__main__':
    if sys.argv[1:] == ['--check']:
        v, why = version()
        if v:
            print(v)
            sys.exit(0)
        print(why)
        sys.exit(0 if why == 'not run: VERAPDF=off' else 1)
    if sys.argv[1:2] == ['--outdated']:
        sys.exit(0 if outdated(json.load(open(sys.argv[2], encoding='utf-8'))) else 1)
    renew = sys.argv[1:2] == ['--renew']
    if renew:
        del sys.argv[1]
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    if renew and os.path.exists(sys.argv[2]):
        old = json.load(open(sys.argv[2], encoding='utf-8'))
        if not outdated(old):
            sys.exit(0)
        s = run(sys.argv[1])
        if 'not_run' in s:
            print(f'the earlier result is kept: {s["not_run"]}')
            sys.exit(0)
    else:
        s = run(sys.argv[1])
    json.dump(s, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(line(s))
