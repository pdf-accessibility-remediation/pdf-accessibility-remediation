"""apply_langpass.py: the late work of the language step: the pass that splits the runs, checks each page and writes the tags
(lib/apply_langsplit.py), and the second one for the places and pairs that wait for it (#172).

    fix_language_parts(run)
"""

from lib.apply_joinspace import drop_moved
from lib.apply_language import lang_refuse, queue_fallback, run_fallbacks
from lib.apply_langsplit import _fix_language_pass
from lib.apply_run import ApplyRun
from lib.apply_speech import spoken_owner_moved
from lib.apply_spoken import plan_pair, spoken_whole
from lib.apply_tree import kids_kept, reindex


def fix_language_parts(run: ApplyRun):
    """The content edits of the language step, in two phases (review 02, M9.1). First, on every page with work: remove the
    /Lang inside the marks of each run tagged whole (H1), and split each run that holds a tagged place (lib/mcsplit.py).
    Then each such page is drawn before and after at verify.py's scale. A page that differs by one pixel is tried again
    unit by unit: the marks edits (which draw nothing) and every unit that leaves the page the same on its own are kept,
    the others are listed as not tagged; if the page still differs, it gets its original content back. Only then is the
    structure written, for what passed: a Span with the language per place, and the run's new pieces in the owner's /K
    and the tag-tree index.
    A unit is a run with splits, or a phrase group (#150, #161, review 02 H3): the runs a place across several runs touches,
    closed over places that share a run. A group is kept or refused whole, at every check (a split refused, the pixel
    retry, a lost tag entry, the planning step): a refused group takes back only its own marks edits (the /Lang in its
    whole runs' and blank runs' marks, review 04 H3b), never tag_run's or remove_existing's, and leaves no Span. Its Span,
    its pieces in the tree and the tag-tree index are written only in the last step, after the group passed (H3a).
    #176: a line-end pair (op_hyphens) is a phrase of its own kind in these groups. Before a group that holds a pair is
    refused at any check, it is tried again with its pairs taken out (review 03 H1): a pair never costs a language tag.
    Then #172's second pass, for the places it retries, and for the pairs that wait for it."""
    with kids_kept(run):
        reindex(run)
        # #180: a narrowed item whose groups' runs moved since planning keeps its whole spoken text (step 6:
        # links are planned for, op_spoken_words runs after op_links)
        for og, P in list(run._SP_PENDING.items()):
            why = spoken_owner_moved(run, P)
            if why:
                spoken_whole(run, og, why)
        drop_moved(run)  # the spaces of joined headings: a heading that changed since is left as it is printed
        _fix_language_parts(run)


def _fix_language_parts(run: ApplyRun):
    _fix_language_pass(run)
    for ph in run._HY_PHRASES:  # this pass's pairs: written, waiting, or refused with their reason
        h = ph['hyphen']
        if ph.get('kind') == 'heading':
            continue  # #180: a heading's group is settled in spoken_finish (written, or the whole element)
        if ph.get('kind') == 'split':  # #177: a word split inside a line, written or left as printed with its reason
            if h not in run.HY_DONE:
                run.SPLITR['refused'][run.HY_OFF.get(h) or 'not written'] += 1
            continue
        if h in run.HY_DONE or (h in run.HY_WAIT and not run.FB['second']):
            continue
        run.HYR['refused'][run.HY_OFF.get(h) or 'not written'] += 1
        if len(run.HYR.setdefault('refused_examples', [])) < 200:
            run.HYR['refused_examples'].append(
                {'page': ph['page'], 'word': ph['text'], 'why': run.HY_OFF.get(h) or 'not written'}
            )
    # #172: the late refusals' groups, in one more, smaller pass, whether or not this pass edited a page (review 05 H1: main lost
    # them unlisted)
    if (run.FB['late'] or run.HY_WAIT) and not run.FB['second'] and run.FB['ctx'] is not None:
        late, run.FB['late'], run.FB['second'] = run.FB['late'], [], True
        waiting = list(dict.fromkeys(run.HY_WAIT))
        run.HY_WAIT.clear()
        run._LANG_WHOLE.clear()
        run._LANG_DROP.clear()
        run._LANG_SPLITS.clear()
        run._LANG_PHRASES.clear()
        run._HY_PHRASES.clear()
        for p, why in late:
            if not queue_fallback(run, p, why, 'late check'):
                lang_refuse(
                    run,
                    p['page'],
                    p['segments'][0][0],
                    why,
                    {'text': p.get('form'), 'lang': p.get('lang'), 'key': p.get('key'), 'pid': p.get('pid')},
                )
        run_fallbacks(run)
        run.HYR['waited'] += len(waiting)
        for h in waiting:  # planned again against the second pass's own places (review 03 H1.3)
            pno_, r_ = run.HY_CAND[h]
            plan_pair(run, pno_, r_, again=True)
        _fix_language_parts(run)
