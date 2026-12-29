"""apply_artifacts.py: what stands around the hiding step (lib/apply_hiding.py): what it starts from, the page numbers the book confirms, and
page pictures hidden in favour of the page's own text.

    prove_numbers(run)               the page numbers that the book confirms, before any step
    op_text_pages(run, spec)         a scanned page whose text a person asked for: its picture is hidden instead
"""

from lib import inputrole, morenumbers, pagenums, scantables, settings, textpages
from lib.apply_hiding import op_artifacts
from lib.apply_run import PG, ApplyRun, obj, reject
from lib.apply_tables import SRC_SHA, approval_why, refuse_offer
from lib.apply_tree import S, all_elems, is_elem, mapped, own_runs, reindex, skey


def setup(run: ApplyRun) -> None:
    run.KEPT_RUNS = set()  # the runs of the lines a person kept readable (_nl_kept)
    # tags of a number a person kept readable: a paragraph, whatever the work order makes of them
    run.KEPT_AS_TEXT = set()
    run.MORE_HEADS = settings.not_off('APPLY_MORE_HEADS')
    run.HEADS_AT = []  # how far from its page's top each hidden running head stands (fix_contents_heads)
    run.PROVEN = {}  # the page numbers that the book confirms, worked out on the PDF as it came in (prove_numbers)
    run.MORE_NUMBERS = settings.not_off('APPLY_MORE_NUMBERS')
    run.FIGPAGES = {}


def prove_numbers(run: ApplyRun):
    """#227 (271r): before any step has hidden a line, so that a rule of the AI's never confirms another. Not on a remediated PDF that a person
    edited: what is hidden there was hidden by the last run, and stays so."""
    if (
        not run.MORE_NUMBERS
        or run.ROLE == 'handedit'
        and morenumbers.KEY not in run.wo
        and not inputrole.edited_original(run.SRC)
    ):
        return
    seen = {}

    def chain_of(p, sk, m):
        if (p, sk, m) not in seen:
            n = (
                run.owner.get((p, m))
                if sk is None
                else next((el for el, f in run.fowner.get((p, m)) or () if skey(f) == sk), None)
            )
            out = []
            while n is not None and is_elem(run, n) and n.objgen != run.st.objgen and len(out) < 200:
                out.append(mapped(run, S(n)))
                n = run.parent_of.get(n.objgen)
            seen[p, sk, m] = out or None
        return seen[p, sk, m]

    given = {i: str(p.label) for i, p in enumerate(run.pdf.pages, 1)} if '/PageLabels' in run.pdf.Root else None
    pages_ = [pagenums.edge_lines(run.PL.pages[p - 1], p, chain_of) for p in range(1, len(run.PL.pages) + 1)]
    run.CITED.update(pagenums.disputed({pg['page']: pagenums.edge_numbers_of(pg) for pg in pages_}, given))
    if run.CITED:
        run.log['label_says'] = {str(p): t for p, t in sorted(run.CITED.items())}
    ask = []
    run.PROVEN.update(
        pages=pages_, labels=given, numbers=pagenums.proof(pages_, given, len(run.PL.pages), ask)[0], ask=ask
    )


def op_text_pages(run: ApplyRun, spec):
    """Page pictures a person treats as the text they show (lib/textpages.py): the Figure becomes decoration, and the page's own text is what is read.
    Its words are counted again here, after the steps that hide text: too few left, and the picture stays."""
    res = run.log['text_pages'] = {'as_text': [], 'refused': []}
    for it in spec:
        o = it.get('offer') if isinstance(it, dict) else None
        pno = o.get('page') if isinstance(o, dict) else None
        what = f'page treated as text, {PG(run, pno)}'

        why = approval_why(run, it, textpages.sha)
        if why:
            refuse_offer(run, res, what, pno, why)
            continue
        reindex(run)
        n = obj(run, o['obj'])
        if (
            it.get('obj') != o['obj']
            or not is_elem(run, n)
            or mapped(run, S(n)) != 'Figure'
            or run.eff_pg.get(n.objgen) != pno
        ):
            refuse_offer(run, res, what, pno, 'its picture is no longer in the tag tree')
            continue
        told = {
            (sk or 0, m)
            for e, _ in all_elems(run)
            if mapped(run, S(e)) != 'Figure'
            for p, sk, m in own_runs(run, e, run.eff_pg.get(e.objgen))
            if p == pno
        }
        why = textpages.still_text(
            textpages.reached(scantables.page_words(run.PL.pages[pno - 1].chars, run.PL.pages[pno - 1].vis), told)[0], o
        )
        if why:
            refuse_offer(run, res, what, pno, why.rstrip('.'))
            continue
        op_artifacts(
            run,
            {
                'elements': [
                    {
                        'obj': o['obj'],
                        'type': 'Layout',
                        'label': 'page picture treated as text by a person',
                        'why': 'approved in review',
                    }
                ]
            },
        )
        if n.objgen in run.parent_of:
            refuse_offer(run, res, what, pno, 'its picture could not be taken out')
            continue
        res['as_text'].append(
            {'page': pno, 'obj': o['obj'], **it['approved'], **({'restored': True} if o.get('restored') else {})}
        )
        if o.get('restored') and isinstance(run.wo.get('alt'), list):
            # no picture left to describe
            run.wo['alt'] = [x for x in run.wo['alt'] if not isinstance(x, dict) or x.get('obj') != o['obj']]


def restored_text_pages(run: ApplyRun):
    """#227, B1.1-6: the pages whose OCR text was put back and whose picture shows only that text, as entries of op_text_pages: the same step, the same second look."""
    out = []
    for pno, r in run.RESTORED_PAGES.items():
        if r.get('picture') != 'only_text':
            continue
        if not r['figure']:
            reject(
                run,
                f'page treated as text, {PG(run, pno)}',
                'its picture could not be told from other pictures on the page',
            )
            continue
        o = {'obj': r['figure'], 'page': pno, 'text_words': r['words'], 'source': SRC_SHA(run), 'restored': True}
        out.append(
            {
                'obj': r['figure'],
                'offer': o,
                'sha': textpages.sha(o),
                'approved': {'by': r.get('reviewer'), 'date': r.get('recorded'), 'session': r.get('session')},
            }
        )
    return out
