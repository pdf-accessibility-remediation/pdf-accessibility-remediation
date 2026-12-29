"""handedit_case.py: a real book edited by hand and brought back for review (handedit.py import, #62). No model, no cost.

    python3 tools/handedit_case.py [--book hawaii3] [--out DIR] [--ai-check [--ask]]
    python3 tools/handedit_case.py --base original [--book hawaii3] [--out DIR]
    python3 tools/handedit_case.py --case reorder [--book hawaii3] [--out DIR] [--ai-check]
    python3 tools/handedit_case.py --case table [--edit header|scope] [--book migrant] [--out DIR] [--ai-check]

The unit tests bring back a one-page PDF; this brings back a real book's remediated result, so apply.py's automatic steps
(off-page text, the list rule, tab order, font maps, figure order) run a second time on a file that already holds them.
  1. A parent run of the book from its saved baseline reply (tests/baseline/<book>/reply.txt), as REPLY= does.
  2. export; then one figure's image in the copy is replaced by an image of another color (same size), as a person
     replacing a photo in Acrobat would.
  3. import --to review (no AI call); the work order is filled by hand with alt text for the gap's figure; run_api.sh
     applies it.
Checks, PASS or FAIL each:
  - import lists exactly that one figure and removes its alt in the working copy; the review gap names one figure;
  - the parent's PDF and the edited file are unchanged, and record.json `hand_edit` holds both sha256s;
  - verify.py's safety checks pass on the new result wherever they passed on the parent's;
  - the link descriptions are the parent's (apply.py redoes them on every run, from the carried `sections` and `links`);
  - apply.py failed nothing, and the new alt text is in the result while the other figures kept theirs;
  - what apply.py changed again on an already-remediated file (its `applied` counts), printed for a person to read.
--ai-check (#100) adds the AI's check of the hand edit with a saved reply, written here from the figure's own id, so it costs nothing
(handedit_check.py --reply): its draft must be the card's default, marked as the AI's; the person approves it as it is, and
review.md says so ("drafted by the AI, approved by …"); record.json holds the check and the run's total cost stays $0.
--ai-check --ask (#179): the first saved reply defers the figure (with its id), so its card has no draft and says why; then a request
(handedit_check.py --ask alt:<id> --hint …, a second saved reply, no cost) drafts it: the card's default is the second draft with the
AI's concern, the deferral is gone, the first check's answers stay, record.json holds the check and its one request, and the cost is $0.
--base original (#105): the ORIGINAL is exported and edited (one figure's image replaced, and its objects renumbered as an
editor's save does), then brought back with --base original. Checks: the earlier decisions came back by content (run.json `carry`: how many
were carried, how many not, and that the carried targets are not the earlier object numbers); the replaced figure's alt text is not
among them and the review gap names it; the carried alt texts of the unchanged figures are in the result; apply.py failed nothing.
With an untagged book (--book ilokano) the original has no figures: any large image is replaced, intake tags both files, and the
figure-specific checks are left out (28 of 29 carried on ilokano). No AI call; image case only, without --ai-check.
--insert-page start|middle|end (#195, with --base original): one page of text with no tags is also added to the edited copy. Checks: the added
page is in the import's page map and the carry's; the contents pages of the earlier work order moved with their pages; only the replaced figure
is listed as changed and none lost (the pages after the added one are not read as changed); everything carried by content still is.
--case reorder (#101): instead of an image, the copy's tag tree is edited as in Acrobat's Order panel: one section swapped
with the next one under its host (tools/reorder_case.py's shuffle; the pages do not change). Checks: import lists the
reading order changed on the swapped sections' pages and nothing else (no figure, text, table, heading or removed tag);
the review stop and the apply of the unchanged work order run; review.md has the CHECK line; nothing it came from changed.
--ai-check with --case reorder (#103) adds the AI's check of the reordered pages with a saved reply (handedit_check.py --reply, no
cost): the pages it sent are the listed ones, its verdicts are in the review page's data and never the work order, and
record.json holds the check at $0.
--case table (#103): the copy's first table with a header cell has that cell made a data cell, as in Acrobat's Tags panel. Checks:
import lists exactly that table (one header cell fewer) and nothing else; with --ai-check a saved reply's table verdict reaches the
review page's data and never the work order; the apply runs. --edit scope flips the first header cell's Scope (Column/Row)
instead: the table is listed with one scope changed and no header cell fewer. Use a book that has a table (migrant; hawaii3 has none).
The runs go to DIR, relative to the folder the tool is run in (default: a temporary folder, kept when a check fails). veraPDF is off. Exit 1 on any FAIL.
"""

import sys, os, json, shutil, argparse, subprocess, tempfile, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
ROOT = os.path.dirname(PIPE)
sys.path.insert(0, PIPE)
import pikepdf
from lib import handedit, glance as G
from review import core


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def sample(book):
    for d in sorted(os.listdir(os.path.join(ROOT, 'samples'))):
        p = os.path.join(ROOT, 'samples', d, f'{book}.pdf')
        if os.path.exists(p):
            return p
    sys.exit(f'no sample named {book}.pdf under samples/')


def env(**kw):
    e = dict(
        os.environ, VERAPDF='off', PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', ''), **kw
    )
    for k in ('INTAKE_REUSE', 'REVIEW', 'DECIDE', 'REPLY', 'ESTIMATE', 'RUN_DIR', 'OUT', 'KEEP'):
        if k not in kw:
            e.pop(k, None)
    return e


def run(args, **kw):
    r = subprocess.run(args, cwd=PIPE, env=env(**kw), capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-3000:], r.stderr[-3000:], sep='\n')
        sys.exit(f'failed: {" ".join(map(str, args[:3]))} …')
    return r


core_keys = ('alt', 'retype', 'actual_text', 'tables', 'flatten', 'keep_lists')


def swap_any(src, dst, renumber=False):
    """An untagged original has no figures: replace the first image of at least 100 x 100 pixels with a solid one of the same size,
    renumbering as swap_one does. Returns the page."""
    pdf = pikepdf.open(src)
    for n, pg in enumerate(pdf.pages, 1):
        for _, x in ((pg.obj.get('/Resources') or {}).get('/XObject') or {}).items():
            if str(x.get('/Subtype')) == '/Image' and int(x.Width) >= 100 and int(x.Height) >= 100:
                x.write(b'\x20\xa0\x60' * (int(x.Width) * int(x.Height)))
                for k in ('/Filter', '/DecodeParms', '/SMask', '/Mask', '/Decode'):
                    if k in x:
                        del x[k]
                x.ColorSpace = pikepdf.Name.DeviceRGB
                x.BitsPerComponent = 8
                if renumber:
                    pdf.Root.Fillers = pikepdf.Array(
                        [pdf.make_indirect(pikepdf.Dictionary(Filler=True)) for _ in range(5)]
                    )
                pdf.save(dst)
                return n
    sys.exit('no image of at least 100 x 100 pixels in this PDF')


def swap_one(src, dst, renumber=False):
    """Replace the first figure's image (one that has alt text and one image stream) with a solid image of the same size.
    renumber: filler objects in the catalog, so the save gives every object another number (as an editor's save does, #105).
    Returns (page, alt)."""
    figs = [f for f in handedit.figures(src) if f['alt'] and len(f['shas']) == 1 and f['shas'][0]]
    if not figs:
        sys.exit('no figure with alt text and one image in this book')
    f = figs[0]
    pdf = pikepdf.open(src)

    def walk(res, d=0):
        for _, x in ((res or {}).get('/XObject') or {}).items():
            if str(x.get('/Subtype')) == '/Image':
                try:
                    if hashlib.sha256(x.read_raw_bytes()).hexdigest() == f['shas'][0]:
                        return x
                except Exception:
                    pass
            elif str(x.get('/Subtype')) == '/Form' and d < 8:
                y = walk(x.get('/Resources'), d + 1)
                if y is not None:
                    return y

    im = walk(pdf.pages[f['page'] - 1].obj.get('/Resources'))
    if im is None:
        sys.exit(f'the image of figure {f["obj"]} was not found on PDF {f["page"]}')
    w, h = int(im.Width), int(im.Height)
    im.write(b'\x20\xa0\x60' * (w * h))  # a solid green, uncompressed
    for k in ('/Filter', '/DecodeParms', '/SMask', '/Mask', '/Decode'):
        if k in im:
            del im[k]
    im.ColorSpace = pikepdf.Name.DeviceRGB
    im.BitsPerComponent = 8
    if renumber:
        pdf.Root.Fillers = pikepdf.Array(
            [pdf.make_indirect(pikepdf.Dictionary(Filler=True)) for _ in range(5)]
        )  # keys are written in order: these come first
    pdf.save(dst)
    return f['page'], f['alt']


def insert_page(path, where):
    """Put one new page (a line of text drawn as decoration) into `path` at its start, middle or end, in place (#195). Returns its 0-based index."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        at = {'start': 0, 'middle': len(pdf.pages) // 2, 'end': len(pdf.pages)}[where]
        font = pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name.Helvetica,
            Encoding=pikepdf.Name.WinAnsiEncoding,
        )
        box = [float(x) for x in pdf.pages[0].MediaBox]
        pdf.pages.insert(
            at,
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Page,
                    MediaBox=box,
                    Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                    Contents=pikepdf.Stream(
                        pdf, b'/Artifact BMC BT /F1 14 Tf 72 500 Td (A page added by hand in the test.) Tj ET EMC'
                    ),
                )
            ),
        )  # decoration: no tag needed
        pdf.save(path)
    return at


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--book', default='hawaii3')
    ap.add_argument('--out')
    ap.add_argument('--ai-check', action='store_true')
    ap.add_argument('--ask', action='store_true')
    ap.add_argument('--base', choices=('output', 'original'), default='output')
    ap.add_argument(
        '--insert-page', choices=('start', 'middle', 'end'), help='also add one page to the edited copy (#195)'
    )
    ap.add_argument('--case', choices=('image', 'reorder', 'table'), default='image')
    ap.add_argument('--edit', choices=('header', 'scope'), default='header')
    a = ap.parse_args()
    if a.ask and not (a.ai_check and a.case == 'image'):
        ap.error('--ask goes with --ai-check, for the image case')
    if a.insert_page and (a.base != 'original' or a.case != 'image' or a.ai_check):
        ap.error('--insert-page goes with --base original, the image case, without --ai-check')
    if a.base == 'original' and (a.case != 'image' or a.ai_check):
        ap.error('--base original goes with the image case, without --ai-check')
    reply = os.path.join(PIPE, 'tests', 'baseline', a.book, 'reply.txt')
    if not os.path.exists(reply):
        sys.exit(f'no saved reply for {a.book} in tests/baseline/')
    out = (
        os.path.abspath(a.out) if a.out else tempfile.mkdtemp(prefix='handedit-case-')
    )  # every command below runs in pipeline/ (#144)
    runs = os.path.join(out, 'runs')
    os.makedirs(out, exist_ok=True)
    fails = []

    def check(ok, what):
        print(('PASS ' if ok else 'FAIL ') + what)
        ok or fails.append(what)

    print(f'▶ parent run of {a.book} from its saved reply (no cost)')
    run(['bash', 'run_api.sh', sample(a.book), a.book, 'parent'], RUNS_DIR=runs, REPLY=reply)
    P = os.path.join(runs, a.book, 'parent')
    prec = json.load(open(os.path.join(P, 'record.json'), encoding='utf-8'))
    res = os.path.join(P, prec['document']['output'])
    res_sha = sha(res)
    copy = os.path.join(out, 'copy.pdf')
    edited = os.path.join(out, 'edited.pdf')
    orig = a.base == 'original'
    run(
        [sys.executable, 'handedit.py', 'export', P, '--to', copy, '--by', 'handedit_case']
        + (['--original', '--pdf', sample(a.book)] if orig else [])
    )
    if a.case == 'table':
        return table(a, out, runs, P, prec, res, res_sha, copy, edited, check, fails)
    if a.case == 'reorder':
        return reorder(a, out, runs, P, prec, res, res_sha, copy, edited, check, fails)
    bare = orig and not handedit.figures(
        sample(a.book)
    )  # an untagged original: intake tags it, and no earlier figure holds the image
    page, old_alt = (swap_any(copy, edited, renumber=True), None) if bare else swap_one(copy, edited, renumber=orig)
    ins = insert_page(edited, a.insert_page) if a.insert_page else None
    if ins is not None and ins < page:
        page += 1  # the figure's page in the edited PDF
    ed_sha = sha(edited)
    print(f'▶ replaced the image of a figure on PDF {page}; import --to review' + (' --base original' if orig else ''))
    run(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'handedit_case',
            '--note',
            f'replaced the image on PDF {page}',
            '--label',
            'he',
        ]
        + (['--base', 'original', '--base-pdf', sample(a.book)] if orig else [])
    )
    C = os.path.join(runs, a.book, 'he')
    he = json.load(open(os.path.join(C, '_handedit', 'hand_edit.json'), encoding='utf-8'))
    if not bare:
        check(
            [f['page'] for f in he['figures_changed']] == [page] and he['input'] and not he['alt_not_removed'],
            f'import lists the one figure on PDF {page} and removed its alt ({len(he["figures_changed"])} listed)',
        )
    digest = json.load(open(os.path.join(C, '_audit', 'digest.json'), encoding='utf-8'))
    wo_p = os.path.join(C, 'workorder.json')
    wo = json.load(open(wo_p, encoding='utf-8'))
    gap = next((g for g in core.gaps(wo, digest) if g['id'] == 'figures_without_alt'), None)
    new_bare = [
        o
        for o in (gap or {}).get('objs', [])
        if (next((f for f in digest['figures'] if f['obj'] == o), {}) or {}).get('page') == page
    ]
    if not bare:
        check(
            len(new_bare) == 1,
            f'the review gap names the figure on PDF {page} ({len((gap or {}).get("objs", []))} figures without alt in all)',
        )
    else:
        print(
            f'  untagged original: intake tagged both files; the image on PDF {page} is in {len(he["outside_figures"])} new image(s) held by no figure'
        )
    carried_alt = []
    if orig:
        pwo = prec.get('workorder') or {}
        run_j = json.load(open(os.path.join(C, 'run.json'), encoding='utf-8'))
        cy = run_j.get('carry') or {}
        theirs = {k: {x.get('obj') for x in pwo.get(k) or []} for k in core_keys}
        mine = {k: {x.get('obj') for x in wo.get(k) or []} for k in core_keys}
        n_p, n_c = sum(len(v) for v in theirs.values()), sum(len(v) for v in mine.values())
        print(
            f'  carried {n_c} of {n_p} object-based decisions ({sum(len(v) for v in mine.values() if v)} cards); {len(cy.get("not_carried") or [])} listed as not carried'
        )
        for x in (cy.get('not_carried') or [])[:8]:
            print(f'    not carried: {x.get("key")} {x.get("label")} (PDF {x.get("page")}): {x.get("why")}')
        check(
            bool(cy) and not cy.get('why') and n_p > 0 and n_c > 0,
            'the earlier decisions were matched by content (run.json carry)',
        )
        check(
            any(mine[k] - theirs[k] for k in core_keys),
            "at least one carried decision now names another object number than the parent's",
        )
        check(
            n_c + sum(1 for x in cy.get('not_carried') or [] if x.get('obj')) >= n_p - 0,
            'every earlier decision is carried or listed with its reason',
        )
        check(
            all(x.get('alt') != old_alt for x in wo.get('alt') or []) or not old_alt,
            "the replaced figure's old alt text was not carried",
        )
        if ins is not None:  # #195: a page was added, and the page-based decisions moved with their pages
            check(
                he['page_map']['added'] == [ins + 1] and (cy.get('pages') or {}).get('added') == [ins + 1],
                f'the added page (PDF {ins + 1}) is in the page map of the import and of the carry',
            )
            sec, psec = wo.get('sections') or {}, pwo.get('sections') or {}
            if psec.get('toc_pages'):
                want = [p + 1 if p > ins else p for p in psec['toc_pages']]
                check(
                    sec.get('toc_pages') == want,
                    f'the contents pages moved with their pages: {psec["toc_pages"]} -> {sec.get("toc_pages")}',
                )
                quiet = 'sections' in (run_j.get('carried_from_parent') or [])
                print(
                    f'  sections: {"quiet (the page map is sure)" if quiet else "a card to check (" + str(cy.get("unsure_keys")) + ")"}'
                )
            check(
                bare or ([f['page'] for f in he['figures_changed']] == [page] and not he['figures_lost']),
                'only the replaced figure is listed as changed, none lost: the pages after the added one are not read as changed',
            )
        carried_alt = [x for x in wo.get('alt') or []]
    AI_ALT = 'A solid green rectangle (drafted by the AI in the test)'
    if new_bare and a.ai_check:
        rp = os.path.join(out, 'ai_reply.txt')
        defer = {
            'what': 'Cover description',
            'why': 'the picture may sit in another object',
            'pages': [page],
            **({'obj': new_bare[0]} if a.ask else {}),
        }
        open(rp, 'w', encoding='utf-8').write(
            '```json\n'
            + json.dumps({**({} if a.ask else {'alt': [{'obj': new_bare[0], 'alt': AI_ALT}]}), 'deferrals': [defer]})
            + '\n```\n'
        )
        run([sys.executable, 'handedit_check.py', C, '--reply', rp])
        items = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))
        card = next((x for x in items['addable']['alt'] if x['target'] == new_bare[0]), {})
        if a.ask:
            t = next((x for x in items['hand_edit']['targets'] if x['target'] == new_bare[0]), {})
            check(
                card.get('default') == '' and t.get('ai_deferral') == defer['why'],
                'the deferred figure has no draft, and its card says why the AI left it',
            )
            AI_ALT = 'A solid green rectangle, redone after a request (test)'
            rp2 = os.path.join(out, 'ai_ask_reply.txt')
            open(rp2, 'w', encoding='utf-8').write(
                '```json\n'
                + json.dumps(
                    {'alt': [{'obj': new_bare[0], 'alt': AI_ALT, 'concern': 'the caption names a red square'}]}
                )
                + '\n```\n'
            )
            run(
                [
                    sys.executable,
                    'handedit_check.py',
                    C,
                    '--ask',
                    f'alt:{new_bare[0]}',
                    '--hint',
                    'a plain green rectangle, under 20 words',
                    '--reply',
                    rp2,
                ]
            )
            items = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))
            card = next((x for x in items['addable']['alt'] if x['target'] == new_bare[0]), {})
            t = next((x for x in items['hand_edit']['targets'] if x['target'] == new_bare[0]), {})
            sv = json.load(open(os.path.join(C, '_handedit', 'ai_check.json'), encoding='utf-8'))
            check(
                card.get('default') == AI_ALT
                and (card.get('context') or {}).get('ai_concern') == 'the caption names a red square'
                and t.get('ai_asked') == 'alt',
                "the second draft is the card's default, with the AI's concern, marked as drafted after a request",
            )
            check(
                not items['hand_edit'].get('ai_deferrals') and 'ai_deferral' not in t,
                'the deferral is gone once the figure has a draft',
            )
            check(
                len(sv.get('asks') or []) == 1
                and sv['asks'][0]['outcome'] == 'done'
                and sv['asks'][0]['asks'][0].get('hint')
                and sv['outcome'] == 'done',
                'the request is one round of the saved check, with its hint; the check itself still stands',
            )
        check(
            card.get('default') == AI_ALT and (card.get('context') or {}).get('suggested_by_ai'),
            "the AI's draft is the card's default, marked as suggested by the AI",
        )
        check(
            not any(x.get('alt') for x in wo.get('alt') or []), 'nothing is in the work order before a person adds it'
        )
        if not a.ask:
            check(
                [d['what'] for d in items['hand_edit'].get('ai_deferrals') or []] == ['Cover description'],
                "what the AI left to a person is in the review page's data",
            )
        refused = core.add_entries(
            wo,
            [{'kind': 'alt', 'target': new_bare[0], 'value': card.get('default')}],
            items['addable'],
            'handedit_case',
        )
        check(
            not refused and (wo.get('alt') or [{}])[0].get('ai_draft') == 'approved',
            'the person adds the draft as it is: marked approved',
        )
        json.dump(wo, open(wo_p, 'w', encoding='utf-8'), indent=1)
    elif new_bare:
        wo['alt'] = (wo.get('alt') or []) + [
            {'obj': new_bare[0], 'alt': 'A solid green rectangle (test image)', 'why': 'handedit_case'}
        ]  # carried ones stay (#105)
        json.dump(wo, open(wo_p, 'w', encoding='utf-8'), indent=1)
    run(
        [
            sys.executable,
            'review_workorder.py',
            C,
            '--reviewer',
            'handedit_case',
            '--note',
            'handedit_case: only the new figure',
        ]
    )
    print('▶ apply the reviewed order')
    run(
        ['bash', 'run_api.sh', os.path.join(C, '_handedit', he['edited']['file']), a.book, 'he'],
        RUN_DIR=C,
        OUT=prec['document']['output'],
    )
    rec = json.load(open(os.path.join(C, 'record.json'), encoding='utf-8'))
    h = rec.get('hand_edit') or {}
    check(sha(res) == res_sha and sha(edited) == ed_sha, "the parent's result and the edited file are unchanged")
    check(
        h.get('base_sha256') == (sha(sample(a.book)) if orig else res_sha)
        and (h.get('edited') or {}).get('sha256') == ed_sha
        and rec['document']['sha256'] == ed_sha,
        'record.json hand_edit holds both sha256s; the edited file is the source',
    )
    ss = (rec.get('glance') or {}).get('safety') or []
    check(
        not (rec.get('apply') or {}).get('failed'),
        f'apply.py failed nothing ({len((rec.get("apply") or {}).get("rejected") or [])} rejected)',
    )
    worse = G.safety_worse(
        rec, prec
    )  # #223 A4: a "not met" check is not worse than the parent's "not met"; worse than an OK one
    check(
        bool(ss) and not worse,
        "verify.py's safety checks pass wherever the parent's did"
        + (
            f': now failing: {", ".join(worse)}'
            if worse
            else f' ({sum(1 for x in ss if not x.get("ok"))} already failing in the parent)'
        ),
    )

    def links(p):
        with pikepdf.open(p) as pdf:
            return [
                str(a.get('/Contents', ''))
                for g in pdf.pages
                for a in (g.obj.get('/Annots') or [])
                if a.get('/Subtype') == '/Link'
            ]

    la, lb = links(res), links(os.path.join(C, rec['document']['output']))
    diff = [(x, y) for x, y in zip(la, lb) if x != y]
    check(
        len(la) == len(lb) and not diff,
        f"link descriptions are the parent's ({len(diff)} of {len(la)} differ"
        + (f', e.g. "{diff[0][0]}" → "{diff[0][1]}"' if diff else '')
        + ')',
    )
    after = handedit.figures(os.path.join(C, rec['document']['output']))
    was = handedit.figures(res)
    want = AI_ALT if a.ai_check else 'A solid green rectangle (test image)'
    if not bare:
        check(any(f['alt'] == want for f in after), 'the new alt text is in the result')
    if a.ai_check:
        md = open(os.path.join(C, 'review.md'), encoding='utf-8').read()
        if a.ask:
            check(
                'Cover description' not in md, 'review.md lists no deferral for a figure the AI drafted after a request'
            )
        else:
            check(
                'The AI left this to a person: **Cover description**' in md,
                'review.md lists what the AI left to a person',
            )
        check(
            'drafted by the AI, approved by handedit_case' in md,
            'review.md says the alt text was drafted by the AI and approved by the reviewer',
        )
        ck = h.get('ai_check') or {}
        check(
            ck.get('outcome') == 'done' and rec.get('cost_total_usd') == 0 and 'None' not in md,
            'record.json holds the check (answered, $0) and review.md prints no None',
        )
    lost = sum(1 for f in was if f['alt']) - sum(1 for f in after if f['alt'])
    if orig:
        check(
            all(any(f['alt'] == x['alt'] for f in after) for x in carried_alt),
            f'the {len(carried_alt)} carried alt texts are in the result',
        )
    else:
        check(
            lost <= 0,
            f'no other figure lost its alt text ({sum(1 for f in after if f["alt"])} with alt after, {sum(1 for f in was if f["alt"])} before)',
        )
    print('\nWhat apply.py did again on the already-remediated file (read this):')
    ap_ = rec.get('apply') or {}
    for k, val in (ap_.get('applied') or {}).items():
        if val:
            print(f'  {k}: {val if not isinstance(val, (list, dict)) else len(val)}')
    for k in ('offpage', 'list_rule', 'font_maps', 'tabs_set', 'section_move'):
        if ap_.get(k):
            print(f'  {k}: {json.dumps(ap_[k])[:200]}')
    finish(a, out, fails)


def finish(a, out, fails):
    print(f'\n{len(fails)} FAIL' if fails else '\nall PASS', f'· runs in {out}')
    if not fails and not a.out:
        shutil.rmtree(out, ignore_errors=True)
    sys.exit(1 if fails else 0)


def first_header(src, dst, edit='header'):
    """Copy src to dst with the first TH of the first table that has one made a TD (RoleMap is left as it is), or, for
    edit='scope', that TH's Scope flipped between Column and Row. Returns that cell's page, or None when there is no such cell."""
    with pikepdf.open(src) as pdf:
        pidx = {g.obj.objgen: i + 1 for i, g in enumerate(pdf.pages)}
        st = pdf.Root.StructTreeRoot
        seen = set()
        found = []

        def kids(n):
            k = n.get('/K')
            return [] if k is None else list(k) if isinstance(k, pikepdf.Array) else [k]

        def walk(n, table, pg, d=0):
            if found or not isinstance(n, pikepdf.Dictionary) or d > 60:
                return
            if n.is_indirect:
                if n.objgen in seen:
                    return
                seen.add(n.objgen)
            sty = str(n.get('/S', ''))
            p = n.get('/Pg')
            pg = pidx.get(p.objgen, pg) if isinstance(p, pikepdf.Dictionary) else pg
            if sty == '/Table':
                table = True
            if table and sty == '/TH' and edit == 'header':
                n.S = pikepdf.Name('/TD')
                found.append(pg)
                return
            if table and sty == '/TH':
                a = n.get('/A')
                for d in list(a) if isinstance(a, pikepdf.Array) else [a] if a is not None else []:
                    if (
                        isinstance(d, pikepdf.Dictionary)
                        and str(d.get('/O')) == '/Table'
                        and str(d.get('/Scope')) in ('/Column', '/Row')
                    ):
                        d.Scope = pikepdf.Name('/Row' if str(d.Scope) == '/Column' else '/Column')
                        found.append(pg)
                        return
            for k in kids(n):
                walk(k, table, pg, d + 1)

        for k in kids(st):
            walk(k, False, None)
        if not found:
            return None
        pdf.save(dst)
        return found[0]


def table(a, out, runs, P, prec, res, res_sha, copy, edited, check, fails):
    """--case table: a header cell made a data cell in the copy's tag tree, brought back for review and applied."""
    page = first_header(copy, edited, a.edit)
    if page is None:
        sys.exit(
            f'{a.book} has no table with a header cell'
            + (' that has a Scope' if a.edit == 'scope' else '')
            + ': use --book migrant'
        )
    ed_sha = sha(edited)
    print(
        '▶ '
        + (
            f'made a header cell on PDF {page} a data cell'
            if a.edit == 'header'
            else f'flipped the Scope of a header cell on PDF {page}'
        )
        + ' in the tag tree; import --to review'
    )
    run(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'handedit_case',
            '--note',
            f'a table edit on PDF {page} ({a.edit})',
            '--label',
            'he',
        ]
    )
    C = os.path.join(runs, a.book, 'he')
    he = json.load(open(os.path.join(C, '_handedit', 'hand_edit.json'), encoding='utf-8'))
    t = he.get('tables') or []
    check(
        he.get('tags_compared') is True
        and len(t) == 1
        and t[0]['change'] == 'structure'
        and t[0]['page'] == page
        and (
            (t[0]['header_cells'][1] == t[0]['header_cells'][0] - 1 and t[0]['cells_changed'] == 1)
            if a.edit == 'header'
            else (
                t[0]['scope_changed'] == 1
                and not t[0]['cells_changed']
                and t[0]['header_cells'][0] == t[0]['header_cells'][1]
            )
        ),
        f'import lists the one table on PDF {page} with '
        + ('one header cell fewer' if a.edit == 'header' else 'one scope changed')
        + f' ({json.dumps(t)[:160]})',
    )
    others = {
        k: he.get(k)
        for k in (
            'figures_changed',
            'figures_lost',
            'text_pages',
            'order_pages',
            'headings',
            'tags_removed',
            'roles',
            'lists',
            'outside_figures',
        )
        if he.get(k)
    }
    check(
        not others and not he.get('tags_rebuilt'),
        'nothing else is listed' + (f': {", ".join(others)}' if others else ''),
    )
    if a.ai_check:
        rp = os.path.join(out, 'ai_reply.txt')
        open(rp, 'w', encoding='utf-8').write(
            '```json\n'
            + json.dumps(
                {
                    'table_checks': [
                        {
                            'page': page,
                            'verdict': 'headers_wrong',
                            'why': "a header cell was changed (the test's saved reply)",
                        }
                    ]
                }
            )
            + '\n```\n'
        )
        run([sys.executable, 'handedit_check.py', C, '--reply', rp])
        sent = (json.load(open(os.path.join(C, '_handedit', 'ai_check.json'), encoding='utf-8')).get('sent') or {}).get(
            'tables'
        ) or []
        items = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))
        check(sent == [page], f'the check sent the one table (PDF {", ".join(map(str, sent)) or "none"})')
        check(
            [x['verdict'] for x in items['hand_edit'].get('table_checks') or []] == ['headers_wrong'],
            "the verdict is in the review page's data",
        )
        check(
            not (json.load(open(os.path.join(C, 'workorder.json'), encoding='utf-8')) or {}).get('table_checks'),
            'no verdict is in the work order',
        )
    run(
        [
            sys.executable,
            'review_workorder.py',
            C,
            '--reviewer',
            'handedit_case',
            '--note',
            'handedit_case: a table edit, nothing to decide',
        ]
    )
    print('▶ apply the reviewed order')
    run(
        ['bash', 'run_api.sh', os.path.join(C, '_handedit', he['edited']['file']), a.book, 'he'],
        RUN_DIR=C,
        OUT=prec['document']['output'],
    )
    rec = json.load(open(os.path.join(C, 'record.json'), encoding='utf-8'))
    md = open(os.path.join(C, 'review.md'), encoding='utf-8').read()
    check(sha(res) == res_sha and sha(edited) == ed_sha, "the parent's result and the edited file are unchanged")
    check(not (rec.get('apply') or {}).get('failed'), 'apply.py failed nothing')
    check(
        (rec.get('hand_edit') or {}).get('tables') == he['tables'] and 'None' not in md,
        'record.json hand_edit keeps the table and review.md prints no None',
    )
    if a.ai_check:
        ck = (rec.get('hand_edit') or {}).get('ai_check') or {}
        check(
            ck.get('outcome') == 'done'
            and rec.get('cost_total_usd') == 0
            and (ck.get('sent') or {}).get('tables') == [page],
            'record.json holds the check (answered, the table sent, $0)',
        )
    finish(a, out, fails)


def reorder(a, out, runs, P, prec, res, res_sha, copy, edited, check, fails):
    """--case reorder: a section swapped with the next one in the copy's tag tree, brought back for review and applied."""
    sys.path.insert(0, HERE)
    from reorder_case import shuffle

    ((spec, _, _),) = shuffle(copy, edited, 1)
    ed_sha = sha(edited)
    a0, b0, nxt = spec['pages'][0], spec['pages'][1], spec['before_page']
    print(
        f'▶ swapped the section on PDF {a0}–{b0} with the next one (from PDF {nxt}) in the tag tree; import --to review'
    )
    t0 = __import__('time').time()
    run(
        [
            sys.executable,
            'handedit.py',
            'import',
            P,
            edited,
            '--by',
            'handedit_case',
            '--note',
            f'moved the section on PDF {a0}-{b0} after the next one',
            '--label',
            'he',
        ]
    )
    print(f'  (import took {__import__("time").time() - t0:.0f} s, the tag comparison included)')
    C = os.path.join(runs, a.book, 'he')
    he = json.load(open(os.path.join(C, '_handedit', 'hand_edit.json'), encoding='utf-8'))
    pages = sorted({x['page'] for x in he.get('order_pages') or []})
    with pikepdf.open(edited) as pdf:
        npages = len(pdf.pages)
    near = set(range(a0, b0 + 1)) | set(range(nxt, npages + 1))  # the swapped section, and the one read before it now
    check(
        he.get('tags_compared') is True and pages and set(pages) <= near,
        f"import lists the reading order changed on the swapped sections' pages (PDF {', '.join(map(str, pages)) or 'none listed'})",
    )
    others = {
        k: he.get(k)
        for k in (
            'figures_changed',
            'figures_lost',
            'text_pages',
            'tables',
            'headings',
            'tags_removed',
            'roles',
            'lists',
            'outside_figures',
        )
        if he.get(k)
    }
    check(
        not others and not he.get('tags_rebuilt'),
        'nothing else is listed' + (f': {", ".join(others)}' if others else ''),
    )
    items = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))
    check(items['hand_edit'].get('order_pages') == pages, "the review page's summary has the same pages")
    if a.ai_check:
        rp = os.path.join(out, 'ai_reply.txt')
        said = {
            'page': pages[0],
            'verdict': 'jumps',
            'why': "jumps from the swapped section into the next one (the test's saved reply)",
        }
        open(rp, 'w', encoding='utf-8').write(
            '```json\n'
            + json.dumps(
                {
                    'order_checks': [said]
                    + [{'page': x, 'verdict': 'print_order', 'why': 'reads as printed (test)'} for x in pages[1:]]
                }
            )
            + '\n```\n'
        )
        run([sys.executable, 'handedit_check.py', C, '--reply', rp])
        sent = (json.load(open(os.path.join(C, '_handedit', 'ai_check.json'), encoding='utf-8')).get('sent') or {}).get(
            'order_pages'
        ) or []
        items = json.load(open(os.path.join(C, 'review_items.json'), encoding='utf-8'))
        got = items['hand_edit'].get('order_checks') or []
        check(
            sent and set(sent) <= set(pages),
            f'the check sent only listed pages (PDF {", ".join(map(str, sent)) or "none"})',
        )
        check(
            [x['page'] for x in got] == sorted(sent) and any(x['verdict'] == 'jumps' for x in got),
            "the verdicts are in the review page's data, one for each page sent",
        )
        check(
            not (json.load(open(os.path.join(C, 'workorder.json'), encoding='utf-8')) or {}).get('order_checks'),
            'no verdict is in the work order',
        )
    run(
        [
            sys.executable,
            'review_workorder.py',
            C,
            '--reviewer',
            'handedit_case',
            '--note',
            'handedit_case: a reorder, nothing to decide',
        ]
    )
    print('▶ apply the reviewed order')
    run(
        ['bash', 'run_api.sh', os.path.join(C, '_handedit', he['edited']['file']), a.book, 'he'],
        RUN_DIR=C,
        OUT=prec['document']['output'],
    )
    rec = json.load(open(os.path.join(C, 'record.json'), encoding='utf-8'))
    md = open(os.path.join(C, 'review.md'), encoding='utf-8').read()
    check(sha(res) == res_sha and sha(edited) == ed_sha, "the parent's result and the edited file are unchanged")
    check(not (rec.get('apply') or {}).get('failed'), 'apply.py failed nothing')
    check(
        (rec.get('hand_edit') or {}).get('order_pages') == he['order_pages'],
        'record.json hand_edit keeps the order pages',
    )
    check(
        'CHECK: the reading order changed on PDF' in md and 'None' not in md,
        'review.md has the reading-order CHECK line and prints no None',
    )
    if a.ai_check:
        ck = (rec.get('hand_edit') or {}).get('ai_check') or {}
        check(
            ck.get('outcome') == 'done'
            and rec.get('cost_total_usd') == 0
            and (ck.get('sent') or {}).get('order_pages'),
            'record.json holds the check (answered, order pages sent, $0)',
        )
    finish(a, out, fails)


if __name__ == '__main__':
    main()
