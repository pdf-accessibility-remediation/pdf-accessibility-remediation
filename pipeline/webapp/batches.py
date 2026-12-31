"""webapp/batches.py: batches from the home page (#45, requirement 2; 01 §3.2 as amended by 03 §7). batch_api.sh is not
changed: the app runs each book's estimate itself (exactly batch_api.sh's own estimate command), adds them up, and the
batch's Spend runs batch_api.sh, which estimates again (intake and audits reused) and refuses on its own when over.

    start(s, setup, keys, label)   the book list, the batch's record, one free estimate job per book (ASK_LANG=1: D4)
    state(s, label)                          {label, phase, books: [{name, book, file, status, href}], totals, spend, …}
    spend(s, label, body)                    the batch job (webapp/spend.py authorize_batch): paid; one place of max_jobs,
                                             JOBS (batch_jobs) of its books in progress at once
    again(s, label)                          "Get new estimates for the unfinished PDFs": new estimates for the books without a result;
                                             the next Spend adds RETRY=1

    runs/.app/batches/<label>.books.txt      one book per line: <short name> <absolute path> (batch_api.sh's book list)
    runs/.app/batches/<label>.json           {label, created, langs: {name: OCR language answered}, reocr: {name: true}, keep: {name: [pages]},
                                             books: [{name, key, file, book}]} (reocr, keep: review 08 C6, answers at intake's CJK stop)
                                             (a batch made before D4 has one ocr_lang for every book instead)
    estimate job   ESTIMATE=1 RUN_DIR=runs/batches/<label>/<name> [OCR_LANG] bash run_api.sh <book> <name> <label>
    batch job      AUTO=1 JOBS=… BATCH_MAX_USD=… MAX_USD=… MODEL=… [OCR_LANG] [RETRY=1] bash batch_api.sh <label> <books.txt>

A short name is the book's cleaned file stem, unique in the batch ("-2", "-3"… for a second book of the same stem); a
path holding "#" or "|" (the book list's comment and result marks) is refused. Book statuses use the home page's words.
"""

import contextlib, datetime, fcntl, hashlib, json, os, re, threading, urllib.parse
from lib import costs, damage, plainerrors, staffwords, verarules
from . import allornone as AON
from . import batchlist as BL, config, jobs, books as BK, newrun as NR, home as HM, logs, lang as LG, runmeta as RM
from . import failures, savedfiles as SF, savedrun as SV


def meta_path(s, label):
    return os.path.join(s['jobs'], 'batches', f'{label}.json')


def record_of(s, label, rd=None):
    """The batch's record, for showing the batch: {} when it is missing or can't be used."""
    return SF.batch(meta_path(s, label), rd)


def record_for_work(s, label):
    """The same for whatever starts, sends or writes something of the batch: ValueError when there is one and it can't be used."""
    SF.refuse_batch(meta_path(s, label))
    return record_of(s, label)


def list_path(s, label):
    return os.path.join(s['jobs'], 'batches', f'{label}.books.txt')


def folder(s, label):
    return os.path.join(s['runs'], 'batches', label)


def books_of(s, label, rd=None, nm=None):
    """[{name, key, file, book}]: the app's record of the batch, else (a batch made from the terminal) its folders. rd, nm:
    the request's reader (home.reader) and names snapshot (#93)."""
    rd = rd or RM.load
    m = record_of(s, label)
    if m.get('books') is not None:
        return m['books']
    B = folder(s, label)
    out = []
    try:
        names = sorted(e.name for e in os.scandir(B) if e.is_dir() and not e.name.startswith('.'))
    except OSError:
        names = []
    for n in names:
        R = os.path.join(B, n)
        if not HM.is_run(R):
            continue
        doc, o = RM.document(rd(os.path.join(R, 'record.json'))), RM.known(R, rd)
        f, sha = doc['file'] or o['file'] or '', doc['sha256'] or o['sha256']
        out.append(
            {
                'name': n,
                'key': sha,
                'file': f,
                'book': (BK.name_of_sha(s, sha, f, nm) if sha else None) or BK.stem_name(f or n),
            }
        )
    return out


def exists(s, label):
    return os.path.isdir(folder(s, label)) or os.path.isfile(meta_path(s, label)) or os.path.isfile(list_path(s, label))


# ------------------------------------------------------------------ New Batch
def start(s, setup, keys, plain, estimate=True):
    """New Batch. `plain`: the Batch Name in the person's own words (optional); the folder label is derived from it
    (webapp/names.py label_for), and the plain name is kept by the app only. Each PDF moves into its own book folder
    (<label>/<name>/source/, R17), all or none. estimate=False: "Save batch for later" (S7): no estimates yet."""
    from . import names as NM

    plain = NM.clean_name(plain)
    if not plain:
        raise ValueError('Enter a name for the batch.')  # P10: required
    keys = [k for k in dict.fromkeys(keys or []) if isinstance(k, str)]
    if len(keys) < 2:
        raise ValueError('Select two or more PDFs for a batch.')
    cap = int(s.get('max_books_per_batch') or 50)
    if len(keys) > cap:
        raise ValueError(f'A batch can hold up to {cap} PDFs. Split them into two batches.')
    if not BL.fits(os.path.abspath(s['runs'])):  # each PDF moves into it
        raise ValueError(BL.FOLDER)
    bs, taken = [], set()
    for k in keys:
        b = BK.by_key(s, k)
        if not b:
            raise ValueError(
                "A selected book's file has changed or is gone. Go back to the home page to see the list again."
            )
        if BK.cant_start(b):
            raise ValueError(f'"{b["name"]}" {BK.cant_start(b)[2]}')
        if not BL.fits(os.path.basename(b['path'])):
            raise ValueError(f'"{b["name"]}" has a file name a batch can\'t use: add it again from the home page.')
        b['tagged'] = BK.read_meta(b['path']).get('tagged')
        if estimate:
            NR.check_untagged(
                s, setup, b
            )  # "Save batch for later" runs nothing: "Get the estimates" checks (start_saved)
        base, n = NR.clean_stem(b['path']), 1
        while (base if n == 1 else f'{base}-{n}') in taken:
            n += 1
        name = base if n == 1 else f'{base}-{n}'
        taken.add(name)
        bs.append({'name': name, 'key': b['key'], 'file': b['file'], 'book': b['name'], 'path': b['path']})
    os.makedirs(os.path.join(s['jobs'], 'batches'), exist_ok=True)
    for _ in range(20):  # two requests can fold to the same free label at once (07 L1):
        js_ = jobs.all_jobs(s['jobs'])  #   the second derives it again ("_2")
        label = NM.label_for(
            plain,
            'batch',
            lambda lab: (
                exists(s, lab)
                or any(jobs.related(j['run'], f'batches/{lab}') for j in js_)
                or jobs.names_run(s['jobs'], f'batches/{lab}')
            ),
        )
        if estimate:
            jobs.refuse_held(s['jobs'], f'batches/{label}')  # before any PDF is moved
        try:
            f = open(list_path(s, label), 'x', encoding='utf-8')
            break
        except FileExistsError:
            continue
    else:
        raise ValueError('A batch with this name is being started right now. Try again in a moment.')
    taken_ = []  # R17: every PDF into its own book folder, or none
    try:
        for b in bs:
            R = os.path.join(folder(s, label), b['name'])
            os.makedirs(R)
            orig = b['path']
            b['path'], mode = NR.take_pdf(s, b, R)
            taken_.append((b['path'], mode, orig, R))
    except Exception:
        for p, mode, orig, R in reversed(taken_):
            NR.give_back(s, p, mode, orig)
        for b in bs:
            for d in (os.path.join(folder(s, label), b['name'], 'source'), os.path.join(folder(s, label), b['name'])):
                try:
                    os.rmdir(d)
                except OSError:
                    pass
        for p in (folder(s, label), list_path(s, label)):
            try:
                os.rmdir(p) if os.path.isdir(p) else os.remove(p)
            except OSError:
                pass
        f.close()
        raise
    try:  # 18-N3: the book list and the record too, or the moves are undone
        with f:
            f.write(
                f'# batch {label}, made by the app {datetime.datetime.now().isoformat(timespec="seconds")}: <short name> <absolute path>\n'
            )
            for b in bs:
                f.write(f'{b["name"]} {b["path"]}\n')
        _write_meta(
            s,
            label,
            {
                'label': label,
                'created': datetime.datetime.now().isoformat(timespec='seconds'),
                'langs': {},
                'saved': not estimate,
                'books': [{k: b[k] for k in ('name', 'key', 'file', 'book')} for b in bs],
            },
        )
    except Exception:
        for p, mode, orig, R in reversed(taken_):
            NR.give_back(s, p, mode, orig)
        for b in bs:
            for d in (os.path.join(folder(s, label), b['name'], 'source'), os.path.join(folder(s, label), b['name'])):
                try:
                    os.rmdir(d)
                except OSError:
                    pass
        for p in (meta_path(s, label), list_path(s, label)):
            try:
                os.remove(p)
            except OSError:
                pass
        try:
            os.rmdir(folder(s, label))
        except OSError:
            pass
        raise
    if plain:
        NM.set_run_name(s, label, plain, kind='batches')
    if not estimate:
        return []
    return estimate_jobs(s, label, [b['name'] for b in bs])


# ------------------------------------------------------------------ a batch saved for later (S7, Patrick 2026-11-07)
def saved(s, label, nm=None):
    """A batch saved with "Save batch for later" whose estimates haven't started: its page is the New Batch form again.
    nm: the request's names snapshot (its job list)."""
    m = record_of(s, label)
    return bool(m.get('saved')) and not any(
        j['run'].startswith(f'batches/{label}/') and j['kind'] == 'batch-estimate'
        for j in (nm.jobs() if nm else jobs.all_jobs(s['jobs']))
    )


def _write_meta(s, label, meta):
    AON.write_json(meta_path(s, label), meta)


def start_saved(s, setup, label, plain):
    """ "Get the estimates" on a saved batch: its name (as the form has it now), then one estimate per PDF."""
    from . import names as NM

    with meta_lock(s, label):
        found = BL.checked(s, label)
        meta = found.record
        if not saved(s, label):
            raise ValueError('This batch has started already: its page shows where it is.')
        plain = NM.clean_name(plain)
        if not plain:
            raise ValueError('Enter a name for the batch.')
        bs = meta['books']
        if len(bs) < 2:
            raise ValueError(
                'A batch needs two or more PDFs. Add PDFs with a new batch, or start a new run for this one.'
            )
        for b in bs:
            p = found.paths[b['name']]
            b2 = dict(b, path=p, tagged=BK.read_meta(p).get('tagged') if os.path.isfile(p) else None)
            NR.check_untagged(s, setup, b2)
        made = estimate_jobs(s, label, [b['name'] for b in bs])
        NM.set_run_name(s, label, plain, kind='batches')
        meta['saved'] = False
        _write_meta(s, label, meta)
        return made


def save_name(s, label, plain):
    """ "Save batch for later" on a saved batch: its name only."""
    from . import names as NM

    record_for_work(s, label)
    if not saved(s, label):
        raise ValueError('This batch has started already: its page shows where it is.')
    if not NM.set_run_name(s, label, plain, kind='batches'):
        raise ValueError('Enter a name for the batch.')


def _listed_already(s, p):
    """Whether the upload list has this never-run PDF: a batch's copy (an older run needed the upload) is then removed, not given back, so the
    list never gets the same content twice."""
    sha = BK.hashes(s, [p]).get(p)
    return bool(sha) and any(b['key'] == sha for b in BK.listing(s))


def _remove_copy(p):
    os.remove(p)
    try:
        os.remove(p[:-4] + '.json')
    except OSError:
        pass


NOT_REMOVED = "The PDF couldn't be removed from the batch"
LEFT_IN_LIST = f', but its file is in the upload list already. {staffwords.REPORT}'


def remove_saved(s, label, name):
    """ "Remove from batch" while a saved batch hasn't started: the PDF goes back to the upload list (never run: nothing to
    keep), out of the batch's record and book list, and its empty folder goes. Refused for the same reasons as every other move
    (trash.why_busy)."""
    with meta_lock(s, label):
        return _remove_saved(s, label, name)


def _remove_saved(s, label, name):
    from . import runs as RN, trash as TR

    meta = BL.checked(s, label).record
    if not saved(s, label):
        raise ValueError("This batch has started: a PDF can't be taken out of it now.")
    b = next((x for x in meta.get('books') or [] if x['name'] == name), None)
    if not b:
        raise ValueError('There is no such PDF in this batch.')
    name = b['name']  # the record's own name, never the request's text (CodeQL py/path-injection)
    R = os.path.join(folder(s, label), name)
    p = RN.own_pdf(R)
    meta['books'] = [b for b in meta['books'] if b['name'] != name]
    given, left = [], []
    try:
        with BK._uploads_lock(s['uploads']):  # before the jobs' lock, as every move takes them
            listed = bool(p) and _listed_already(s, p)
            with TR._nothing_starts(s, lambda al, held: TR.why_busy(s, f'batches/{label}/{name}', R, al, held=held)):
                try:
                    if p:
                        given.append((p, {'path': None if listed else BK.take_back_locked(s, p)}))
                    with AON.kept(meta_path(s, label), list_path(s, label)):
                        _write_meta(s, label, meta)
                        _drop_lines(list_path(s, label), {name}, ' ')
                except OSError:
                    left = take_again(s, given)
                    raise
                gave_back(given)
                with contextlib.suppress(OSError):
                    os.rmdir(R)
    except TR.Refused as x:
        raise ValueError(str(x)) from x
    except OSError as x:
        then = LEFT_IN_LIST if left else f'. Nothing was changed. {plainerrors.again(x)}'
        plainerrors.note(NOT_REMOVED, x)
        raise ValueError(f'{NOT_REMOVED}{plainerrors.because(x)}{then}') from x
    return given[0][1]['path'] if given else None


def _lines(path):
    """The file's lines, as they are: one that isn't UTF-8 is kept too, so writing the others again never loses it."""
    with open(path, encoding='utf-8', errors='surrogateescape', newline='') as f:
        return f.readlines()


def _write_lines(path, lines):
    AON.write_text(path, ''.join(lines))


def _drop_lines(path, names, sep):
    """The file without the lines of these PDFs (before sep), if there is one."""
    if os.path.isfile(path):
        _write_lines(path, [l for l in _lines(path) if l.startswith('#') or l.split(sep, 1)[0] not in names])


def listed_already(s, label: str, base: str) -> set[str]:
    """The names of a saved batch's PDFs that the upload list has already (_listed_already), its folder being at base. It can read whole PDFs."""
    from . import runs as RN

    own = {b['name']: RN.own_pdf(os.path.join(base, b['name'])) for b in record_of(s, label).get('books') or []}
    return {name for name, p in own.items() if p and _listed_already(s, p)}


def give_back_all(s, label, base, given, listed):
    """A saved batch moved to the Trash (S7): its PDFs were never run, so they go back to the upload list, not the Trash. Under the uploads lock.
    base: where the batch folder is now, in the Trash: the PDFs are taken back from there, after the move (18-L1). listed: listed_already().
    given gets (where it was, {name, key, path}) for each: the second for the move log (#96), where the PDF went in the upload list
    (path None: the list had the same content already, so only that one is listed; this copy goes with gave_back()). After an
    error it has those given back so far, for take_again()."""
    from . import runs as RN

    for b in record_of(s, label).get('books') or []:
        p = RN.own_pdf(os.path.join(base, b['name']))
        if p:
            path = None if b['name'] in listed else BK.take_back_locked(s, p)
            given.append((p, {'name': b['name'], 'key': b.get('key'), 'path': path}))


def take_again(s, given):
    """give_back_all() undone: each PDF, and its note, out of the upload list again. Returns the file names of those that couldn't be."""
    left = []
    for p, x in reversed(given):
        if x['path']:
            try:
                os.rename(x['path'], p)
            except OSError:
                left.append(os.path.basename(x['path']))
                continue
            BK._seed(s, x['path'], p)
            with contextlib.suppress(OSError):
                os.rename(x['path'][:-4] + '.json', p[:-4] + '.json')
    return left


def gave_back(given):
    """After give_back_all(), once the move is logged: the copies that the upload list has already, and the empty folders."""
    for p, x in given:
        with contextlib.suppress(OSError):
            if x['path'] is None:
                _remove_copy(p)
        with contextlib.suppress(OSError):
            os.rmdir(os.path.dirname(p))


def estimate_jobs(s, label, names):
    """The free estimates of these PDFs of a batch, all or none: ASK_LANG=1 until a person gave a PDF's OCR language on its row (D4), then that
    language (English: unset, intake's default), kept in the batch's record (langs) and, for batch_api.sh, in ocr_langs.tsv."""
    with meta_lock(s, label):
        found = BL.checked(s, label, names)
        refuse_costs(s, label)
        books = [b for b in found.record['books'] if b['name'] in names]
        return jobs.create_estimates(s['jobs'], [estimate_of(s, label, b, found) for b in books])


def estimate_of(s, label, b, found):
    """The free estimate of one of its PDFs, as jobs.create_estimates() takes it. found: batchlist.checked()."""
    from . import lang as LG

    R, meta = os.path.join(folder(s, label), b['name']), found.record
    lang = (meta.get('langs') or {}).get(b['name'])
    keep = (meta.get('keep') or {}).get(b['name'])
    env = {
        **(
            LG.env_for(
                lang,
                reocr=bool((meta.get('reocr') or {}).get(b['name'])),
                pages=(meta.get('reocr_pages') or {}).get(b['name']),
            )
            if lang  # #227
            else {'ESTIMATE': '1', 'OCR_LANG': meta['ocr_lang']}
            if meta.get('ocr_lang')  # a batch made before D4
            else {'ESTIMATE': '1', 'ASK_LANG': '1'}
        ),
        'RUN_DIR': R,
        **({'KEEP_CJK_PAGES': ','.join(map(str, keep))} if keep else {}),
    }  # review 08 C6: pages kept at intake's CJK stop
    return {
        'kind': 'batch-estimate',
        'run': f'batches/{label}/{b["name"]}',
        'argv': ['bash', 'run_api.sh', found.paths[b['name']], b['name'], label],
        'env': config.child_env(s, env),
        'env_set': env,
        'R': R,
        'extra': {'what': 'Get the estimate', 'book_sha': b['key'], 'book_file': b['file']},
    }


# ------------------------------------------------------------------ the batch's state
def _book_status(s, label, b, R, jl, batch_job, rd=None, nm=None):
    """A book's status in the home page's words, from disk and the jobs (jl: every job, as the request read them)."""
    rd = rd or RM.load
    if HM.is_run(R):
        row = HM.row_of(s, f'batches/{label}/{b["name"]}', R, rd, nm)
        HM.over(s, [row], nm)
    else:
        row = {'status': 'Not Started', 'words': 'Not Started', 'finished': False}
    mine = [j for j in jl if j['run'] == f'batches/{label}/{b["name"]}']
    if mine and mine[-1]['status'] in jobs.ACTIVE:
        k = mine[-1]['kind']
        row['words'] = (
            jobs.queued_words(jobs.places(jl).get(mine[-1]['id']))
            if mine[-1]['status'] == 'queued'
            else 'Applying the Reviewed Decisions'
            if k == 'apply' or k == 'review' and row.get('active')
            else 'Ready to Review'
            if k == 'review'
            else 'Writing the Batch Summary'
            if k == 'summary'
            else 'Running'
            if k in ('ai-retry', 'rerun')
            else 'Estimating'
        )  # #151: "Ask the AI again" (its estimate: Estimating)
    elif batch_job and batch_job['status'] == 'running' and not row['finished']:
        lp = os.path.join(folder(s, label), f'{b["name"]}.log')
        try:
            st = logs.now_step('apply', logs.steps(open(lp, encoding='utf-8', errors='replace').read()))
        except OSError:
            st = None
        if st or os.path.exists(lp):
            row['words'] = 'Running' + (f': {st["words"][:1].upper()}{st["words"][1:]}' if st else '')
        elif row['status'] in ('Estimate Ready', 'Not Started'):
            row['words'] = 'Queued'  # its turn has not come: the batch runs a few at a time
    elif not row['finished'] and LG.question(s, R, mine, nm):  # D4: its language is asked on its row
        row['status'] = row['words'] = 'Waiting for a Language'
    elif (
        row['status'] != RM.UNAVAILABLE
        and mine
        and mine[-1]['status'] in ('failed', 'interrupted')
        and not row['finished']
        and mine[-1]['kind'] not in ('ai-retry', 'ai-retry-estimate')
    ):  # #151: the held card says why
        it = RM.intake(R, rd).get('status')
        row['words'] = 'Stopped: Needs a Person' if it == 'stopped' else 'Failed'
    return row


_DASH = {}


def dashboard(s, label, out, al):
    """The batch dashboard drawn in the batch page (P8): the result columns are report_html's own (summary_rows' fields, one
    source with summary.html), cached per book by its records' mtimes. A book not applied yet (waiting for review or a
    language, running, stopped) has no result columns: blank, never 0 or OK (Patrick, 2026-11-06). Each row's `edited`:
    its hand-edited copies, as the run page lists them (runs.hand_edits), so a copy waiting for its review links too,
    unlike summary.html's. It is read fresh each time and never cached, since a copy is added in hand_edits.json and
    changes state in its own folder, neither of them in key_of (#145). al: the jobs as state() read them, never read
    again here (#93)."""
    import report_html
    from lib import editlinks as EL, glance as G
    from . import runs as RN
    from . import trash as TR

    B = folder(s, label)
    rows = []
    trashed = TR.pdfs_in_trash(s)  # #203: "New run of this PDF" only when its PDF can be found
    for b in out:
        R = os.path.join(B, b['name'])
        r = None
        if b['finished']:
            k = (R, tuple(HM.key_of(R)))
            r = _DASH.get(k)
            if r is None:
                try:
                    rec = json.load(open(os.path.join(R, 'record.json'), encoding='utf-8'))
                    g = report_html.glance_of(R, rec)
                    vg = g['verapdf']  # #93: page labels only for an older record, read there
                    r = {
                        'needs': g['needs_person']['total'],
                        'ai': G.ai_count(g['ai_decisions']),  # as the PDF's report: no reviewer's additions
                        'safety': report_html.safety_state(g),
                        'vb': vg.get('before_rules'),
                        'va': vg.get('after_rules'),
                        'new': len(vg.get('newly_failing') or []),
                        'skipped': len(verarules.not_run((rec.get('verapdf') or {}).get('after'))),
                        'cost': b.get('cost') or 0,
                        'pages': RM.document(rec)['pages'],
                        'reviewed': bool(g['ship'][0]['ok']),
                    }
                except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
                    r = None
                _DASH[k] = r
        he = None
        if os.path.isfile(os.path.join(R, 'hand_edits.json')):  # most PDFs have no copy: one stat
            he = RN.hand_edits(s, R, {}, al=al)
        rows.append(
            {
                'name': b['name'],
                'book': b['book'],
                'file': b['file'],
                'status': b['status'],
                'tone': b.get('tone'),
                'pill': b.get('pill'),
                'href': b['href'],
                'result': r,
                'cost_unread': bool(b.get('cost_unread')),
                'long': b.get('long'),
                'new_run': HM.can_new_run(s, {'run': f'batches/{label}/{b["name"]}', 'sha': b.get('key')}, trashed),
                'edited': [
                    {
                        'label': c.get('shown') or c['label'],
                        'state': c['state'],
                        'words': EL.words(c['state'], inline=True),
                        'url': c['url'],
                    }
                    for c in (he or {}).get('children') or []
                ],
            }
        )  # #145: linked when finished or waiting for its review
    left = [(x['result'] or {}).get('skipped') for x in rows]
    for x, n in zip(
        rows, left
    ):  # the rules veraPDF could not run, on each row when the PDFs differ (_DASH's row is shared: a copy)
        if x['result']:
            x['result'] = {**x['result'], 'left': verarules.own_note(n, left)}
    rows.sort(key=lambda x: (x['result'] is None, -((x['result'] or {}).get('needs') or 0)))
    return rows


def titles_of(s, label, books, nm=None):
    """What the lines about one PDF call it, by its folder: its name on the page, never its folder's. books: books_of()."""
    from . import names as NM

    nm = nm or NM.snapshot(s)
    B = folder(s, label)
    return {
        os.path.join(B, b['name']): nm.book_name(b.get('key'), b.get('file') or '')
        if b.get('key')
        else b.get('book') or b['name']
        for b in books
    }


def under_way(label, jl):
    """The short names of the batch's PDFs that have a job waiting or running. jl: every job."""
    inside = f'batches/{label}/'
    return {j['run'][len(inside) :] for j in jl if j['run'].startswith(inside) and j['status'] in jobs.ACTIVE}


def fingerprint(total, listed):
    """What a person approves with "Start remediation": each PDF's estimate, and the list that batch_api.sh is given (its fingerprint)."""
    books = [[b['R'], (b['estimate'] or {}).get('fingerprint'), b['adds_usd']] for b in total['books']]
    return hashlib.sha256(json.dumps([books, listed], sort_keys=True).encode()).hexdigest()


def state(s, label, nm=None, with_dashboard=True):
    """The batch page's state. nm: the request's names snapshot (webapp/names.py); every job file, names file and run
    record is read once for the whole state (#93). with_dashboard=False (a book's page in the batch: its side list, and
    batch.js's ?nav=1 poll there, review 09 12a): 'dashboard' is None, never built; the side list shows only the books'
    statuses, and for an older batch the dashboard opens every finished PDF on its first build after the app starts."""
    from . import names as NM, runs as RN

    nm = nm or NM.snapshot(s)
    rd = HM.reader()
    bs = books_of(s, label, rd, nm)
    jl = nm.jobs()
    bj = [j for j in jl if j['run'] == f'batches/{label}' and j['kind'] == 'batch']
    batch_job = bj[-1] if bj else None
    B = folder(s, label)
    out, Rs, flagged, missing, est_active, reviewing, to_review, asking, held_n, held_back, fits = (
        [],
        [],
        [],
        [],
        False,
        [],
        [],
        [],
        0,
        [],
        [],
    )
    damaged = []  # the PDFs whose own details can't be used (webapp/runmeta.py): never sent, whatever else their folders say
    titles = titles_of(s, label, bs, nm)
    for b in bs:
        R = os.path.join(B, b['name'])
        row = _book_status(s, label, b, R, jl, batch_job, rd, nm)
        stopped = RM.intake(R, rd).get('status') == 'stopped'
        mine = [j for j in jl if j['run'] == f'batches/{label}/{b["name"]}']
        if mine and mine[-1]['status'] in jobs.ACTIVE and mine[-1]['kind'] == 'batch-estimate':
            est_active = True
        q = None if row['finished'] or (mine and mine[-1]['status'] in jobs.ACTIVE) else LG.question(s, R, mine, nm)
        if RM.damaged(R, rd):
            damaged.append((titles[R], RM.why(R) or damage.MISSING))
            flagged.append(b['name'])
        elif os.path.isfile(os.path.join(R, 'workorder.ai.json')) and not row['finished']:
            reviewing.append(b['name'])  # D2a: never sent again
            if not os.path.isfile(os.path.join(R, 'review.json')):  # its review isn't finished: a person's turn
                to_review.append(b['name'])
                if HM.held(R):
                    held_n += 1  # #151 (review 29 M3): missing AI suggestions
        elif q:
            asking.append(b['name'])  # D4: waits for its language
        elif stopped and not row['finished']:
            flagged.append(b['name'])
        elif not row['finished']:
            Rs.append(R)
            from . import runs as RN_

            hb_ = RN_.held_back_view(R)  # #159: word forms this PDF's estimate holds back
            if hb_:
                held_back.append(
                    {'name': titles[R], 'count': hb_['held_back_count'], 'which': hb_['held_back_which']}
                )  # review 31 L4: why
            fit_ = LG.reread_note(R, RM.intake(R, rd))
            if fit_:
                fits.append({'name': titles[R], 'words': fit_})  # #227
            if not costs.estimate(R) and not (
                os.path.isfile(os.path.join(R, 'workorder.json')) and os.path.isfile(os.path.join(R, 'response.json'))
            ):
                missing.append(b['name'])
        t = tone(row, R, rd)
        out.append(
            {
                'name': b['name'],
                'book': nm.book_name(b.get('key'), b.get('file') or '') if b.get('key') else b.get('book'),
                'file': BK.shown_file(b.get('file') or ''),
                'status': row['words'],
                'finished': row['finished'],
                'tone': t,
                'pill': pill(row, t),
                'language': q,
                'long': not row['finished']
                and (BK.cached_pages(s, b.get('key'), nm) or 0) > RN.LONG_BOOK,  # M6 (review 04)
                'href': HM.run_href(f'batches/{label}/{b["name"]}'),
                'cost': row.get('cost') or 0,
                'cost_unread': costs.unreadable(R, rd),  # cost is then only the part that could be read
                'key': b.get('key'),
            }
        )
    from . import spend as SP_

    total = costs.batch(
        Rs, limits=costs.limits_of(s), credit_read=SP_.credit_read(s), folder=B, rd=rd
    )  # U8: a fresh read counts; spent: the whole batch's
    spent = total['spent_usd']
    expected = total['expected']
    if expected and any((((x['estimate'] or {}).get('expected') or {}).get('earlier_model')) for x in total['books']):
        expected = {**expected, 'earlier_model': True}  # one PDF's figure borrowed: the sum says so
    # 240: the optional steps left out of a PDF's run, by the limit per PDF or their own, in its page's words
    left_out = [
        {'name': titles[x['R']], 'words': y['words'], 'why': y.get('why')}
        for x in total['books']
        for y in (x['estimate'] or {}).get('left_out') or []
    ]
    # the PDFs still to send that look like a dictionary or a catalog: a warning only, by the PDF's own estimate
    caution = [
        {'name': titles[x['R']], 'kind': x['estimate']['caution']}
        for x in total['books']
        if (x['estimate'] or {}).get('caution')
    ]
    # a part of the batch's costs can't be read: nothing more is sent for it. The PDFs that can be finished from their saved reply are named
    own = BL.refusal(s, label) if total.get('unreadable') or Rs else None  # the batch's own files can't be used
    lost, ready = SV.batch_costs(s, label, B, titles, under_way(label, jl)) if total.get('unreadable') else (None, [])
    held = jobs.held_message(s['jobs'], f'batches/{label}')  # a job that may still be running: nothing is started
    active = batch_job and batch_job['status'] in jobs.ACTIVE
    shown = (batch_job or {}).get(
        'shown'
    ) or {}  # what the click agreed to, frozen: finished books drop out of a live sum
    cost_words = costs.shown_words(B, shown, so_far=bool(active), rd=rd)
    needs = batch_job and batch_job['status'] == 'needs-spend'
    # estimates made since the last start, for every PDF it left unfinished: the batch can be approved again. The last one of a PDF may have failed
    sends = [os.path.basename(R) for R in Rs]
    newer = jobs.new_estimates(jl, label, sends, batch_job)
    ended = (
        batch_job
        and batch_job['status'] in ('failed', 'interrupted', 'done')
        and not (sends and len(newer) == len(sends))
    )
    missing += [n for n, j in newer.items() if j['status'] in ('failed', 'interrupted') and n not in missing]
    finished = sum(1 for x in out if x['finished'])
    summary = os.path.isfile(os.path.join(B, 'summary.html'))
    phase = (
        'estimating'
        if est_active
        else 'running'
        if active
        else 'needs-spend'
        if needs
        else 'language'
        if asking
        else 'finished'
        if finished == len(out) and out
        else 'review'
        if reviewing and finished + len(reviewing) + len(flagged) == len(out)
        else 'stopped'
        if ended
        else 'missing'
        if missing
        else 'ready'
        if Rs
        else 'stopped'
    )
    test = bool(s.get('test_batch_from'))
    spend = None
    if phase == 'ready':
        why = own or held or lost or (damage.batch_runs(damaged) if damaged else None)
        code, card = 'damaged' if why else None, why.card() if isinstance(why, damage.Message) else None
        why = why.text if isinstance(why, damage.Message) else why
        if not test and not why:
            if total['blocked']:
                why, code = total['blocked'][0][1]['words'], total['blocked'][0][1]['code']
            elif not total['fits']['batch']:
                why, code = costs.batch_over_words(total), 'limit'
            elif total['fits']['credit'] is False:
                why, code = (
                    f'This batch could cost up to ${costs.up(total["ceiling_usd"]):.2f}, more than the ${total["credit_usd"]:.2f} of credit left.',
                    'credit',
                )
            elif total['credit_usd'] is None and total['sends']:
                why, code = SP_.credit_words(s), 'no_credit'  # U8: why, and "Check credit again"
            elif beside := SP_.batch_held(s, label, B, total):  # a part of the credit is held for other runs
                why, code = beside['words'], beside['code']
        spend = {
            'ok': not why,
            'why': why,
            'code': code,
            **({'card': card} if card else {}),
            **({'advice': costs.batch_advice(total['fit_n'])} if code == 'limit' else {}),
        }
    meta = record_of(s, label)
    dash = dashboard(s, label, out, al=jl) if with_dashboard else None
    refused = not_started(s, label, batch_job, out) if phase == 'stopped' and not (lost or held) else None
    return {
        'label': label,
        'phase': phase,
        'books': out,
        'flagged': flagged,
        'damaged': [title for title, _ in damaged],
        'missing': [titles[os.path.join(B, n)] for n in missing],
        'test': test,
        'reviewing': reviewing,
        'to_review': to_review,
        'held': held_n,
        'asking': asking,
        'from_app': bool(meta),
        'ocr_name': meta.get('ocr_name'),  # a batch made before D4: its one OCR language
        'trashed': costs.trash_shown(B),
        'costs_refused': {**lost.card(), 'finish': len(ready)} if lost else None,
        'job_held': held.card() if held else None,
        'not_started': refused,
        'totals': {
            'ceiling_usd': total['ceiling_usd'],
            'limit_usd': total['limit_usd'],
            'credit_usd': total['credit_usd'],
            **costs.credit_note(total['credit_usd']),
            'spent_usd': spent,
            'cost_note': costs.NOT_ALL_READ if lost else None,  # said beside spent_usd, which is then only a part
            'not_known_usd': costs.up(total['not_known_usd']),
            'cost_words': cost_words,
            'books_to_send': len(Rs),
            'books_saved': sum(1 for x in total['books'] if x['estimate'] is None and x['adds_usd'] is not None),
            'finished': finished,
            'expected': expected,
            'requests': total['requests'],
            'estimated': sum(1 for x in total['books'] if x['adds_usd'] is not None),
            'to_estimate': len(Rs) + len(asking),  # R14
            'shown_ceiling_usd': shown.get('ceiling_usd'),
            'left_out': left_out,
            'reread_notes': fits,
            'caution': caution,
            'held_back': held_back,
        },
        'fingerprint': fingerprint(total, BL.fingerprint(s, label)),
        'spend': spend,
        'summary': summary,
        'dashboard': dash,
        'vera_note': verarules.batch_note(
            (r['result'] or {}).get('skipped') for r in dash or []
        ),  # #227: the rules veraPDF could not run
        'again': bool(meta)
        and not lost
        and not held
        and (
            not refused or failures.AGAIN in refused['todo']
        )  # the card names this button; with another file in its place, the start stays refused
        and phase in ('stopped', 'finished')
        and finished + len(reviewing) + len(damaged) < len(out),
        'job': ({k: batch_job.get(k) for k in ('id', 'status', 'exit', 'started', 'ended')} if batch_job else None),
    }


def not_started(s, label, job, books):
    """The card of a batch whose start was refused (failures.of_batch_job), or None. books: its rows, as state() has them."""

    def replaced():
        try:
            BL.checked(s, label, [b['name'] for b in books if not b['finished']])
        except damage.Refused as e:
            return e.message
        except ValueError:
            return None

    return failures.of_batch_job(s, job, replaced)


# ------------------------------------------------------------------ Spend, and again
def refuse_costs(s, label):
    """ValueError when a part of what the batch has cost can't be read: for whatever leads to sending any of its PDFs, before anything is written."""
    B = folder(s, label)
    if costs.batch_unreadable(B):
        titles = titles_of(s, label, books_of(s, label))
        raise damage.Refused(SV.batch_costs(s, label, B, titles, under_way(label, jobs.all_jobs(s['jobs'])))[0])


def spend(s, label, body):
    with meta_lock(s, label):  # review 10 F8: never between a PDF's answer and its record
        return _spend(s, label, body)


def _spend(s, label, body):
    from . import spend as SP

    BL.checked(s, label)
    jobs.refuse_held(s['jobs'], f'batches/{label}')
    refuse_costs(s, label)
    st = state(s, label)
    if st['phase'] != 'ready':
        raise ValueError("This batch isn't ready to send: reload the page.")
    if st['spend']['code'] == 'damaged':  # a PDF's own details, or a job that may still be running
        raise ValueError(st['spend']['why'])
    if str(body.get('fingerprint') or '') != st['fingerprint']:
        raise ValueError(SP.CHANGED)
    B = folder(s, label)
    Rs = [
        os.path.join(B, b['name'])
        for b in st['books']
        if not b['finished']
        and b['name'] not in st['flagged']
        and not os.path.isfile(
            os.path.join(B, b['name'], 'workorder.ai.json')
        )  # as in state(): it waits for its review
    ]
    total = costs.batch(Rs, limits=costs.limits_of(s), credit_read=SP.credit_read(s), folder=B)  # U8
    names = [os.path.basename(R) for R in Rs]
    found = BL.checked(s, label, names)  # read again: this list is the one the script gets
    meta = found.record
    if fingerprint(total, found.sha256) != st['fingerprint']:
        raise ValueError(SP.CHANGED)
    try:
        contents = BL.approved_contents(s, label, found, names)
        a = SP.authorize_batch(s, label, list_path(s, label), total, st['fingerprint'], found.sha256, contents)
    except SP.Refused as e:
        raise ValueError(str(e))
    env = dict(a['env_set'])
    if meta.get('ocr_lang'):
        env['OCR_LANG'] = meta['ocr_lang']  # a batch made before D4: one language for every PDF
    if any(b['finished'] for b in st['books']) or os.path.isfile(os.path.join(folder(s, label), 'summary.md')):
        env['RETRY'] = '1'
    extra = dict(a['extra'])
    return jobs.create(
        s['jobs'],
        'batch',
        f'batches/{label}',
        a['argv'],
        config.child_env(s, env),
        env_set=env,
        R=folder(s, label),
        paid=True,
        what='Run the batch' + (' (test: saved replies)' if extra['test'] else ''),
        **extra,
    )


def again(s, label):
    """ "Get new estimates for the unfinished PDFs": a new free estimate for every book without a result, all or none. One that waits for its
    review is never sent again (run_api.sh refuses it), so it gets none."""
    with meta_lock(s, label):
        meta, B = BL.checked(s, label).record, folder(s, label)
        jobs.refuse_held(s['jobs'], f'batches/{label}')
        refuse_costs(s, label)
        todo = [b['name'] for b in meta['books'] if not os.path.isfile(os.path.join(B, b['name'], 'record.json'))]
        if not todo:
            raise ValueError('Every book in this batch has finished.')
        todo = [n for n in todo if not os.path.isfile(os.path.join(B, n, 'workorder.ai.json'))]
        if not todo:
            raise ValueError(
                'The PDFs left in this batch are waiting for their reviews, so there is nothing to estimate.'
            )
        titles = titles_of(s, label, meta['books'])
        lost = [(titles[R], why) for R in (os.path.join(B, n) for n in todo) if RM.damaged(R) for why in [RM.why(R)]]
        todo = [n for n in todo if not RM.damaged(os.path.join(B, n))]
        if not todo:
            raise damage.Refused(damage.batch_runs(lost, others=False))
        return estimate_jobs(s, label, todo)


def forget_books(s, label, names, moved):
    """PDFs moved to the Trash from a batch (#45 D8, webapp/trash.py): out of the app's book list (so a later "Get new estimates for the
    unfinished PDFs" or RETRY never sends them: a paid call for a PDF in the Trash), the batch's record, its
    ocr_langs.tsv; into the batch folder's trashed.json with their AI cost (count_trashed()). summary_again() follows. Any
    estimate of the batch is stale from now on: its fingerprint covers the PDFs it was made for."""
    with meta_lock(s, label):  # the list, the record and the costs change together
        _forget_books(s, label, set(names), moved)


def record_files(s, label):
    """What forget_books() and restore_books() write (allornone.kept)."""
    B = folder(s, label)
    return list_path(s, label), meta_path(s, label), *(os.path.join(B, x) for x in ('ocr_langs.tsv', costs.TRASH_COSTS))


def _forget_books(s, label, gone, moved):
    _drop_lines(list_path(s, label), gone, ' ')
    mp = meta_path(s, label)
    if os.path.isfile(mp) and not SF.batch_damaged(mp):  # one that can't be used stays as it is
        meta = SF.batch(mp)
        meta['books'] = [b for b in meta.get('books') or [] if b.get('name') not in gone]
        meta['langs'] = {k: v for k, v in (meta.get('langs') or {}).items() if k not in gone}
        for f_ in STOP_ANSWERS:
            if f_ in meta:
                meta[f_] = {k: v for k, v in meta[f_].items() if k not in gone}
        _write_meta(s, label, meta)
    _drop_lines(os.path.join(folder(s, label), 'ocr_langs.tsv'), gone, '\t')
    count_trashed(s, label, moved)


def count_trashed(s, label, moved):
    """The cost of these PDFs into the batch's trashed.json. The move writes it before it moves anything: costs.still_trashed() leaves out an entry
    whose PDF is still in the batch, so nothing counts twice, and once the folder has gone its cost is there, whatever fails next."""
    B = folder(s, label)
    tp = os.path.join(B, costs.TRASH_COSTS)
    # a PDF put back and moved again: its earlier entry is replaced, or its cost would count twice
    again = {m['name'] for m in moved}
    SF.set_aside_trash_costs(B)
    d = (
        [x for x in RM.whole_list(RM.load(tp)) if not (isinstance(x, dict) and RM.text(x.get('name')) in again)]
        + [
            {
                'name': m['name'],
                'cost_usd': m['cost_usd'],
                **({'ino': m['ino']} if m.get('ino') else {}),  # the folder that moved (costs.still_trashed)
                **(
                    {'not_known_usd': m['not_known_usd']} if m.get('not_known_usd') else {}
                ),  # still counts toward the batch limit
                **(
                    {'cost_unreadable': True, 'cost_damage': m.get('cost_damage'), 'pdf': m.get('pdf')}
                    if m.get('cost_unreadable')
                    else {}
                ),  # cost_usd is then only the part that could be read; for the batch's message: what was wrong, and the PDF's name
                'moved': datetime.datetime.now().isoformat(timespec='seconds'),
            }
            for m in moved
        ]
    )
    AON.write_json(tp, d)


def summary_again(s, label):
    """summary.md and summary.html written again from the PDFs the batch holds now (batch_api.sh SUMMARY_ONLY=1, a job of
    its own), after PDFs left the batch or came back (#96). Only when the batch has a summary already."""
    B = folder(s, label)
    if os.path.isfile(os.path.join(B, 'summary.md')) or os.path.isfile(os.path.join(B, 'summary.html')):
        try:
            jobs.create(
                s['jobs'],
                'summary',
                f'batches/{label}',
                ['bash', 'batch_api.sh', label],
                config.child_env(s, {'SUMMARY_ONLY': '1'}),
                env_set={'SUMMARY_ONLY': '1'},
                counted=False,
                R=B,
                what='Write the batch summary again',
            )
        except (ValueError, OSError):  # a job was queued meanwhile (review 12 N3), or the disk is full: the files
            pass  # wait for the next batch run, book apply or move (the batch page
            # reads the folders live); everything above is already right


STOP_ANSWERS = (
    'reocr',
    'reocr_pages',
    'keep',
)  # answers at intake's CJK stop in the batch's record (review 08 C6, #227): the whole PDF, some pages, pages kept


def book_lines(s, label, names):
    """What forget_books takes out of the batch for each of these PDFs, read before it does, so Put Back (#96) can return
    it: {name: {list, list_at, meta, index, lang, has_lang, stop, ocr, ocr_at}}. stop: its answers at intake's CJK stop; list (list_at): its line in the book list (and
    the line's place); meta and index: its entry in the batch's record and its place there; lang (has_lang): its answered
    OCR language; ocr (ocr_at): its line in the batch folder's ocr_langs.tsv. A part the batch doesn't have is None."""
    want = list(dict.fromkeys(names))
    out = {
        n: {
            'list': None,
            'list_at': None,
            'meta': None,
            'index': None,
            'lang': None,
            'has_lang': False,
            'ocr': None,
            'ocr_at': None,
        }
        for n in want
    }
    lp = list_path(s, label)
    if os.path.isfile(lp):
        for i, l in enumerate(_lines(lp)):
            n = l.split(' ', 1)[0]
            if not l.startswith('#') and n in out and out[n]['list'] is None:
                out[n].update(list=l.rstrip('\n') + '\n', list_at=i)
    meta = record_of(s, label)
    for i, b in enumerate(meta.get('books') or []):
        if isinstance(b, dict) and b.get('name') in out and out[b['name']]['meta'] is None:
            out[b['name']].update(meta=b, index=i)
    for k, v in (meta.get('langs') or {}).items():
        if k in out:
            out[k].update(lang=v, has_lang=True)
    for n in out:
        out[n]['stop'] = {f_: meta[f_][n] for f_ in STOP_ANSWERS if n in (meta.get(f_) or {})}
    ol = os.path.join(folder(s, label), 'ocr_langs.tsv')
    if os.path.isfile(ol):
        for i, l in enumerate(_lines(ol)):
            n = l.split('\t', 1)[0]
            if not l.startswith('#') and n in out and out[n]['ocr'] is None:
                out[n].update(ocr=l.rstrip('\n') + '\n', ocr_at=i)
    return out


def _put_lines(p, rows, sep, head=None):
    """rows: [(line, its place before)] back into the file p at their places (in order of place; a place past the end is
    the end), each line only when its name (before sep) isn't there already. head: the first line of a new file."""
    keep = _lines(p) if os.path.isfile(p) else ([head] if head else [])
    if keep and not keep[-1].endswith('\n'):
        keep[-1] += '\n'
    have = {l.split(sep, 1)[0] for l in keep if not l.startswith('#')}
    for line, at in sorted((r for r in rows if r[0]), key=lambda r: r[1] if isinstance(r[1], int) else 10**9):
        if line.split(sep, 1)[0] in have:
            continue
        keep.insert(min(at, len(keep)) if isinstance(at, int) else len(keep), line)
        have.add(line.split(sep, 1)[0])
    _write_lines(p, keep)


def restore_books(s, label, saved):
    """Put Back (#96) of PDFs a partial move took out of this batch: what book_lines() read before the move comes back
    (the book list's line, the record's entry at its old place and its OCR language, the ocr_langs.tsv line), and each
    one's entry leaves trashed.json, so the batch's spend counts its folder again, once. saved: {name: book_lines entry}.
    A part already there is never written twice. summary_again() follows."""
    with meta_lock(s, label):
        _restore_books(s, label, saved)


def _restore_books(s, label, saved):
    BL.refuse_lines(s, label, saved)
    names = set(saved)
    rows = [(saved[n]['list'], saved[n].get('list_at')) for n in saved if saved[n].get('list')]
    if rows:
        _put_lines(list_path(s, label), rows, ' ')
    mp = meta_path(s, label)
    if os.path.isfile(mp) and not SF.batch_damaged(mp):
        meta = SF.batch(mp)
        books = [b for b in meta.get('books') or []]
        have = {b.get('name') for b in books if isinstance(b, dict)}
        for n in sorted(
            (n for n in saved if saved[n].get('meta') and n not in have), key=lambda n: saved[n].get('index') or 0
        ):
            i = saved[n].get('index')
            books.insert(min(i, len(books)) if isinstance(i, int) else len(books), saved[n]['meta'])
        meta['books'] = books
        langs = dict(meta.get('langs') or {})
        for n in saved:
            if saved[n].get('has_lang') and n not in langs:
                langs[n] = saved[n].get('lang')
        meta['langs'] = langs
        for n in saved:
            for f_, v in (saved[n].get('stop') or {}).items():
                meta.setdefault(f_, {}).setdefault(n, v)
        _write_meta(s, label, meta)
    B = folder(s, label)
    ol = os.path.join(B, 'ocr_langs.tsv')
    rows = [(saved[n]['ocr'], saved[n].get('ocr_at')) for n in saved if saved[n].get('ocr')]
    if rows:
        _put_lines(
            ol, rows, '\t', head='# <short name> <TAB> <OCR_LANG>: written by the app (Language of the Scanned Pages)\n'
        )
    tp = os.path.join(B, 'trashed.json')
    d = RM.load(tp)
    if isinstance(d, list):  # one that can't be read stays as it is
        d = [x for x in d if not (isinstance(x, dict) and RM.text(x.get('name')) in names)]
        if d:
            AON.write_json(tp, d)
        else:
            os.remove(tp)  # the move made it for these PDFs alone: the folder is as it was


def trashed(s, label):
    """[{name, cost_usd, moved}]: PDFs of this batch still in the Trash (the batch folder's trashed.json, without any put back)."""
    return costs.still_trashed(folder(s, label))


OCR_LANGS_HEAD = (
    '# <short name> <TAB> <OCR_LANG> <TAB> <REOCR: 1> <TAB> <KEEP_CJK_PAGES> <TAB> <REOCR_PAGES>, "-" for none: written by the app '
    '(Language of the Scanned Pages)\n'
)


def ocr_langs_rows(meta):
    """ocr_langs.tsv's rows from the batch's record: a PDF's own OCR language (not English), REOCR=1 when it was chosen at
    intake's CJK stop, the pages kept there (review 08 C6) and the pages chosen there to be read again (#227); "-" for an
    empty field (a tab-separated read collapses empty ones)."""
    langs, reocr, keep, some = (meta.get(k) or {} for k in ('langs', 'reocr', 'keep', 'reocr_pages'))
    names = sorted(
        {n for n, l in langs.items() if l != 'eng'} | {n for d in (reocr, keep, some) for n, v in d.items() if v}
    )

    def row(n):
        l = langs.get(n) if langs.get(n) and langs.get(n) != 'eng' else '-'
        nums = lambda d: ','.join(map(str, d.get(n) or [])) or '-'
        more = (
            f'\t{"1" if reocr.get(n) else "-"}\t{nums(keep)}' + (f'\t{nums(some)}' if some.get(n) else '')
            if reocr.get(n) or keep.get(n) or some.get(n)
            else ''
        )
        return f'{n}\t{l}{more}\n'  # a language alone: the two columns as before

    return ''.join(row(n) for n in names)


_held = threading.local()


@contextlib.contextmanager
def meta_lock(s, label):
    """The batch's record lock (fcntl, per open file: threads of the app wait for each other). Review 10 F8: held over a
    whole answer at a PDF's row (its _intake/ files, the record and ocr_langs.tsv), over the batch's spend start, and over whatever moves its
    PDFs or queues their estimates, so none reads another's change half written. Re-entrant in a thread. The jobs, names and uploads locks are
    taken inside it, never around it."""
    path = os.path.realpath(meta_path(s, label) + '.lock')
    mine = _held.__dict__.setdefault('paths', set())
    if path in mine:
        yield
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a') as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        mine.add(path)
        try:
            yield
        finally:
            mine.discard(path)


def answer_language(s, label, name, lang, by='', confirmed=False, body=None):
    """A PDF's "Language of the Scanned Pages" answered on the batch page (D4): kept in the batch's record and, when it is
    not English, in the batch folder's ocr_langs.tsv (batch_api.sh gives that PDF its own OCR_LANG); then its estimate again.
    At intake's CJK stop (review 08 C6) either answer requires dialog confirmation (by is optional): a language is read again
    (REOCR=1 for that PDF, or REOCR_PAGES with the pages in the request's body, #227), "Keep the existing OCR text" keeps the stop's pages (KEEP_CJK_PAGES for that PDF); both recorded in its folder."""
    from . import lang as LG

    with meta_lock(s, label):  # review 10 F8: the whole answer under the batch's lock
        meta = BL.checked(s, label, [name]).record
        refuse_costs(s, label)  # before the answer is written: no estimate could follow it
        b = next((x for x in meta['books'] if x['name'] == name), None)
        if not b:
            raise ValueError('There is no such PDF in this batch.')
        name = b['name']  # the record's own name, never the request's text (CodeQL py/path-injection)
        R = os.path.join(folder(s, label), name)
        RM.refuse(R)
        jobs.refuse_held(s['jobs'], f'batches/{label}/{name}')
        q = LG.question(s, R) or {}
        lname = LG.check(s, R, lang)
        if lang == LG.KEEP and not q.get('stopped'):
            raise ValueError('Choose a language from the list.')
        LG.check_stop(q, lang, confirmed)  # review 10 F6, F7
        if q.get('stopped'):
            had = {
                k: (meta.get(f_) or {}).get(name)
                for k, f_ in (('OCR_LANG', 'langs'), ('REOCR_PAGES', 'reocr_pages'), ('KEEP_CJK_PAGES', 'keep'))
            }
            env = LG.answer(
                s,
                R,
                q,
                lang,
                lname,
                body,
                by,
                {k: v if isinstance(v, str) else ','.join(map(str, v)) for k, v in had.items() if v},
            )['env']
            nums = lambda k: LG.reread.parse(env[k], 99999) if env.get(k) else None
            for f_, v in (
                ('keep', nums('KEEP_CJK_PAGES')),
                ('reocr', env.get('REOCR') == '1' or None),
                ('reocr_pages', nums('REOCR_PAGES')),
            ):
                if v:
                    meta.setdefault(f_, {})[name] = (
                        v  # the whole PDF, some pages, pages kept: exactly what this answer says
                    )
                elif f_ in meta:
                    meta[f_].pop(name, None)
        if lang != LG.KEEP:
            meta.setdefault('langs', {})[name] = lang
        _write_meta(s, label, meta)
        p = os.path.join(folder(s, label), 'ocr_langs.tsv')
        tmp = p + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(OCR_LANGS_HEAD + ocr_langs_rows(meta))
        os.replace(tmp, p)
        return estimate_jobs(s, label, [name])[0]


def answer_all(s, label, lang):
    """ "Use for all waiting PDFs" (R10, Patrick's test 2026-11-07): the language the person chose, for every PDF of the
    batch still waiting for one. A PDF whose question doesn't offer it (intake's CJK stop offers only Chinese, Japanese
    and Korean) keeps its question. Nothing is preselected for it: the person chose this language. Returns
    {'jobs': [...], 'left': [book names]}; raises ValueError when no PDF is waiting."""
    with meta_lock(s, label):
        BL.checked(s, label)  # before any PDF's answer is written
        refuse_costs(s, label)
        return _answer_all(s, label, lang)


def _answer_all(s, label, lang):
    st = state(s, label)
    waiting = [b for b in st['books'] if b.get('language')]
    if not waiting:
        raise ValueError('No PDF of this batch is waiting for a language.')
    out, left, unsure = [], [], []
    for b in waiting:
        if any(
            jobs.related(x['run'], f'batches/{label}/{b["name"]}') and x['status'] in jobs.ACTIVE
            for x in jobs.all_jobs(s['jobs'])
        ):
            continue  # being worked on (answered a moment ago): not asked now
        if lang not in [c[0] for c in b['language']['choices']] or b['language'].get('stopped'):
            left.append(b['book'])
            continue  # review 08 C6: a name each
        try:
            out.append(answer_language(s, label, b['name'], lang))
        except ValueError:
            left.append(b['book'])
            continue
        if LG.speaks_against(b['language'].get('unsure'), lang):
            unsure.append(b['book'])  # #227: its own row's note was not beside this choice
    if not out and left:
        raise ValueError(
            "The language chosen isn't one of the choices for the PDFs still waiting. Choose on each one's row."
        )
    return {'jobs': out, 'left': left, **({'unsure': unsure} if unsure else {})}


# ------------------------------------------------------------------ pages
def form_part(s, keys, saved=None):
    """New Batch's pop-up (T4, Patrick 2026-11-07): its heading, the PDFs and the form, for webapp/shared.js to put in a
    dialog on the home page; saved: a batch saved for later (S7), until its estimates start: the name editable, each PDF
    with "Remove from batch", "Get the estimates" and "Save batch for later"."""
    import html
    from . import names as NM

    E = html.escape
    head = '<h2 id="dlg-h">New Batch</h2>'
    if saved:
        bs = record_of(s, saved).get('books') or []
        name = NM.batch_name(s, saved) or saved
        items = ''.join(
            f'<li class="nb-item"><span class="nb-pdf">{HM.book_cell(NM.book_name(s, b.get("key"), b.get("file") or "") if b.get("key") else b.get("book"), BK.shown_file(b.get("file") or ""))}</span>'
            f'<button type="button" data-remove="{E(b["name"])}" data-label="{E(saved)}" aria-label="Remove from batch: {E(b.get("book") or b["name"])}">Remove from batch</button></li>'
            for b in bs
        )
        api, later, first = (
            f'/api/batch/{urllib.parse.quote(saved, safe="")}/start',
            f'/api/batch/{urllib.parse.quote(saved, safe="")}/save',
            '<p class="mc-help">This batch is saved: nothing has started. "Remove from batch" puts a PDF back in the upload list.</p>',
        )
    else:
        keys = [k for k in dict.fromkeys(keys) if isinstance(k, str)]
        bs = [b for b in (BK.by_key(s, k) for k in keys) if b]
        if len(bs) < 2:
            return (
                head
                + '<p>Select two or more PDFs first.</p><div class="pp-row"><button type="button" data-cancel>Close</button></div>'
            )
        name = ''
        items = ''.join(
            f'<li>{HM.book_cell(b["name"], b["file"])}<input type="hidden" name="books" value="{E(b["key"])}"></li>'
            for b in bs
        )
        api, later, first = '/api/batch/new', '/api/batch/new-later', ''
    return head + (
        f'<form class="hm-form" data-api="{E(api)}" novalidate>{first}<h3>PDFs ({len(bs)})</h3><ul class="hm-active">{items}</ul>'
        '<div class="mc-field"><label for="nb-name">Batch Name</label>'
        f'<input type="text" id="nb-name" name="label" maxlength="120" required value="{E(name)}" data-field="name" aria-describedby="nb-name-e">'
        '<p class="pp-warn-t pp-field-e" id="nb-name-e" hidden></p></div>'
        '<p class="mc-help">"Get the estimates" prepares every PDF and calculates the expected cost of the AI requests. It is free: nothing is sent to the AI '
        'until you select "Start remediation" on the batch page. "Save batch for later" keeps the batch and its PDFs, with nothing started.</p>'
        '<div class="pp-msg dlg-msg" tabindex="-1" hidden></div>'
        f'<div class="pp-row"><button type="submit" class="pp-primary">Get the estimates</button><button type="submit" data-api="{E(later)}">Save batch for later</button>'
        '<button type="button" data-cancel>Cancel</button></div></form>'
    )


def tone(row, R, rd=None):
    """A book's state in the side list's left border (P15, Patrick 2026-11-06), always with its status in words beside it:
    queued (steel, its pill's color), processing (gray, with a spinner), new (gray: its review not opened yet), review (the page's accent, blue:
    the review opened, choices saved or finished, up to Pending Evaluation), person (yellow: stopped for a person), done
    (green: Ready or Shipped), failed (red: the last job failed)."""
    st, w = row.get('status') or '', row.get('words') or ''
    if w.startswith('Queued'):
        return 'queued'
    if row.get('active') or w == 'Estimating' or w.startswith('Running') or w.startswith('Applying'):
        return 'processing'
    if st == 'Failed' or w == 'Failed':
        return 'failed'
    if st in ('Ready', 'Shipped', 'Cleared'):
        return 'done'
    if w.startswith('Stopped') or w.startswith('Waiting for a Language') or w in (HM.HELD_WORDS, RM.UNAVAILABLE):
        return 'person'  # #151: held for a person's choice
    opened = any(
        os.path.exists(os.path.join(R, *x))
        for x in (
            ('review.json',),
            ('review_decisions.json',),
            ('record.json',),
            ('reviews', 'review_decisions.json'),
            ('reviews', 'sessions'),
        )
    )
    if os.path.exists(os.path.join(R, 'record.json')):
        ship = RM.part((rd or RM.load)(os.path.join(R, 'record.json')), 'glance').get('ship')
        opened = bool(
            isinstance(ship, list) and ship and isinstance(ship[0], dict) and ship[0].get('ok')
        ) or os.path.isdir(os.path.join(R, 'reviews', 'sessions'))
    return 'review' if opened else 'new'


def pill(row, tone_):
    """A PDF's status in the dashboard, drawn as the home page's pills are: {'g': the group its colour comes from, 'w': the
    pill's words, 'more': the rest of the status, shown under it}. The words are the exact status ("Ready", with "2 issues
    noted" under it); a job that runs reads "Processing", with what it does under it."""
    w = row.get('words') or ''
    if tone_ == 'queued':
        return {'g': 'queued', 'w': w, 'more': ''}
    if tone_ == 'processing':
        return {
            'g': 'processing',
            'w': HM.GROUP_NAMES['processing'],
            'more': '' if w == 'Running' else w[9:] if w.startswith('Running: ') else w,
        }
    g = 'failed' if w == 'Failed' else 'in-progress' if w.startswith('Stopped') else HM.group_of(row)
    head, _, more = w.partition(' · ')
    if not more:
        head, _, more = w.partition(': ')
    return {'g': g, 'w': head, 'more': more[:1].upper() + more[1:]}


def body_class(page, closed):
    """The side list's layout written into the page's <body> (D7): bn-on, and bn-closed or bn-auto (no choice made yet)."""
    add = 'bn-on ' + ('bn-auto' if closed is None else 'bn-closed' if closed else 'bn-open')
    i = page.lower().find('<body')
    j = page.find('>', i) if i >= 0 else -1
    if j < 0:
        return page
    tag = page[i:j]
    m = re.search(r'class="([^"]*)"', tag)
    new = tag[: m.start(1)] + m.group(1) + ' ' + add + tag[m.end(1) :] if m else tag + f' class="{add}"'
    return page[:i] + new + page[j:]


def toggle(n, open_=True):
    """The side list's button, beside "Home page" in the app bar (P5; in the header from Patrick's test, 2026-11-07): three
    lines, the house's size; its words, with the number of PDFs, are spoken and shown on hover (batch.js keeps them)."""
    words = f'{"Hide" if open_ else "Show"} the PDF list ({n})'
    return (
        f'<button type="button" class="pp-btn hd-home bn-toggle" id="bn-toggle" aria-expanded="{"true" if open_ else "false"}" aria-controls="bn-list" '
        f'title="{words}" aria-label="{words}">{HM.LIST}<span class="vh">{words}</span></button>'
    )


def item(b, current):
    import html

    E = html.escape
    spin = '<span class="bn-spin" role="img" aria-label="Processing"></span>' if b.get('tone') == 'processing' else ''
    # without a file name when the batch's own details, which have it, are damaged
    file = f'<span class="hm-file">Source PDF: {E(b["file"])}</span>' if b['file'] else ''
    return (
        f'<li><a class="bn-t-{E(b.get("tone") or "new")}" href="{E(b["href"])}"'
        + (' aria-current="page"' if b['name'] == current else '')
        + f' data-book="{E(b["name"])}"><span class="bn-name">{E(b["book"])}</span>{file}'
        f'<span class="bn-st">{E(b["status"])}</span>{spin}</a></li>'
    )


def nav(s, label, current=None, st=None, closed=None, nm=None):
    """The side column (03 §7, 01 §3.2): the batch's PDFs, each with its status in words and its state in its left border
    (P15); the current one marked by its background and bold name. It is added at serve time; batch.js keeps the statuses
    current, and the button that hides it sits in the app bar (toggle())."""
    import html

    E = html.escape
    from . import names as NM

    nm = nm or NM.snapshot(s)
    st = st or state(s, label, nm)
    items = ''.join(item(b, current) for b in st['books'])
    n = len(st['books'])
    return (
        f'<nav class="bn{" closed" if closed else ""}" id="pp-bnav" aria-label="PDFs in This Batch" data-label="{E(label)}">'
        f'<div id="bn-list"><p class="bn-h"><a href="/batch/{E(urllib.parse.quote(label, safe=""))}/"'
        + (' aria-current="page"' if current is None else '')
        + f'>Batch: {E(nm.shown_run("batches/" + label))}</a> <span class="pp-note">({n} PDF{"" if n == 1 else "s"})</span></p><ul>{items}</ul></div></nav>'
    )


TRASHED_SHOWN = 3  # names given after "Move selected to Trash"; the rest counted


def trashed_line(names, more=None, said='Moved to the Trash'):
    """The batch page's and the home page's line after a move to the Trash (review 09 L1): the moved items' display
    names from the address (?trashed=, one per item: trash.js sends the first three) and how many more were moved
    (?trashed_more=, so a long list never makes the address too long), each name escaped and capped at 200 characters;
    three named, then "and N more". '1' alone (no name known): "Moved to the Trash." None: no line.
    said: "Recovered" for the line after "Recover" or the message's Undo (#96: ?restored=, ?restored_more=)."""
    import html

    ns = [n for n in (str(x).strip()[:200] for x in (names or [])[:1000]) if n]
    if not ns:
        return None
    m = str(more or '').strip()
    extra = int(m) if m.isdecimal() and m.isascii() and len(m) <= 6 else 0
    if ns == ['1'] and not extra:
        return 'Recovered from the Trash.' if said == 'Recovered' else f'{said}.'
    shown = [html.escape(n) for n in ns[:TRASHED_SHOWN]]
    total = len(ns) + extra
    if total > TRASHED_SHOWN or extra:
        words = ', '.join(shown) + f' and {total - len(shown)} more'
    elif len(ns) > 1:
        words = ', '.join(shown[:-1]) + ' and ' + shown[-1]
    else:
        words = shown[0]
    return f'{said}: {words}.'


def page(s, label, closed=None, trashed=None, trashed_more=None, undo=None, restored=None, restored_more=None):
    """The batch page. trashed / restored: the line after "Move selected to Trash" (with "Undo" while undo, the move's id,
    can still be put back: #96) or after that Undo."""
    import html
    from . import names as NM, trash as TR

    E = html.escape
    gone = trashed_line(trashed, trashed_more)
    u = undo if gone and TR.can_undo(s, undo) else None
    if not gone:
        gone = trashed_line(restored, restored_more, said='Recovered')
    nm = NM.snapshot(s)  # #93: one read of each names file and of the jobs for the page
    st = state(s, label, nm)
    return body_class(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>Batch: {E(nm.shown_run("batches/" + label))}</title><link rel="stylesheet" href="/app/palette.css"><link rel="stylesheet" href="/app/panel.css">'
        '<script src="/app/shared.js"></script><script src="/app/batch.js"></script></head>'  # 15: in the head; the calls below draw
        '<body class="pp-page hm-page" data-batch-page="1"><a class="skip" href="#main">Skip to the content</a>'
        + nav(s, label, st=st, closed=closed, nm=nm)
        + HM.call('batchNav')
        + HM.page_top(
            f'Batch: {E(nm.shown_run("batches/" + label))}',
            facts='',
            facts_id='bt-cost',  # batch.js facts(): progress and costs
            extra=toggle(len(st['books']), not closed),
        )
        + HM.call('batchNav')
        + f'<main id="main" tabindex="-1"><section class="pp" id="bt-panel" data-label="{E(label)}" aria-labelledby="bt-h">'
        '<h2 id="bt-h" tabindex="-1">This Batch</h2>'
        + ('<p id="bt-trashed" hidden' + (f' data-undo="{E(u)}"' if u else '') + f'>{gone}</p>' if gone else '')
        + '<div id="bt-body"></div><div id="pp-msg" class="pp-msg" tabindex="-1" hidden></div>'
        '<div id="pp-live" class="pp-sr" role="status" aria-live="polite" aria-atomic="true"></div></section>'
        '<section class="pp" id="bt-dash" aria-labelledby="bt-dash-h" hidden><h2 id="bt-dash-h">Batch Dashboard</h2><div id="bt-dash-body"></div></section></main>'
        + HM.first_answer('bt-first', st)
        + HM.call('batchPage')  # #93: the panel drawn from the page itself, no "Loading…"; 15: right here
        + '<script src="/app/trash.js" defer></script></body></html>',
        closed,
    )  # trash.js draws nothing until it is used


def with_nav(page, s, label, current, closed=None, nm=None):
    """A book's run page inside a batch: the side list's button beside "Home page" in the app bar (inside the run page's
    header: Patrick's test 2026-11-07, Q6), and the side column right after the skip link, laid out by the server (D7),
    with batch.js in the head and its call right after the column (15: the column is set before the first frame).
    nm: the page's names snapshot (the run page's header read through it too, #93)."""
    from . import server as W, names as NM

    nm = nm or NM.snapshot(s)
    st = state(s, label, nm, with_dashboard=False)  # the side list never shows the dashboard (review 09, 12a)
    bar = HM.appbar(extra=toggle(len(st['books']), not closed))
    side = nav(s, label, current, st=st, closed=closed, nm=nm) + HM.call('batchNav')
    page = body_class(page, closed)
    bl = page.find('<div class="pp-hd-batch">')
    if bl >= 0:  # Patrick (09): the run header's batch line takes the list's button;
        j = page.find('</div>', bl)  # the house stays on the title row
        page = page[:j] + toggle(len(st['books']), not closed) + HM.call('batchNav') + page[j:]
    elif W.APPBAR_MARK in page:
        a = page.rfind('<nav', 0, page.find(W.APPBAR_MARK))
        i = page.find('</nav>', a)
        page = page[:a] + bar + HM.call('batchNav') + page[i + 6 :]  # 15: again right after the list's button
    else:
        side = bar + side  # a page with no app bar of its own: the bar comes first
    if W.SKIP in page:
        page = page.replace(W.SKIP, W.SKIP + side, 1)
    else:
        page = W.after_body(page, side)
    return W.in_head(
        page, '<script src="/app/batch.js"></script>\n'
    )  # 15: read before the page can show; the call above draws
