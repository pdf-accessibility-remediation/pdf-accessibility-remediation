"""apply_speech.py: the spoken text the work order gives a tag (#180), first part: which items need none, which are narrowed to the words
that differ from the print, and which stay on the whole tag. lib/apply_spoken.py plans the narrowed ones.
"""

import collections, difflib, re, unicodedata

import pikepdf

from lib import glyphtext, spokenwords
from lib.apply_forms import elem_of, rewritten_pages, run_at, stream_key
from lib.apply_ocr import run_text_now
from lib.apply_parts import set_attr
from lib.apply_run import ApplyRun, obj, ok, reject
from lib.apply_text import GT, desc_runs, elem_chars, glyph_in_text_figure, run_chars, spoken_matches_print
from lib.apply_tree import S, is_elem, is_objr, kids, mapped, norm_ws, run_of, same
from lib.sections import excerpt

SP_WHY = {
    'link': 'the words sit inside a link',
    'picture': 'it holds a picture or a link description',
    'pages': 'its words run across pages',
    'ocr': 'its page text was rewritten from OCR',
    'untagged': 'part of it is not tagged',
    'rotated': 'its text is rotated or vertical',
    'separate': 'the text could not be separated',
    'match': 'the spoken text could not be matched to the words',
    'look': 'the page would look different',
    'read': 'the page would read differently',
    'other': 'the words could not be changed safely',
}
SP_ROLE = {
    'H': 'heading',
    'P': 'paragraph',
    'TOCI': 'contents entry',
    'TOC': 'contents',
    'LI': 'list item',
    'Lbl': 'label',
    'TD': 'table cell',
    'TH': 'table cell',
    'Caption': 'caption',
    'Span': 'text',
}


def setup(run: ApplyRun) -> None:
    # #180 (Executor: spoken text on a whole heading hides the language of words inside it): the work order's spoken text goes
    # on the words that differ from the print (lib/spokenwords), not on the whole element, so the element's other words keep
    # their own text and the language step can tag them. Phase 1 (op_actual_text) decides per item: "not needed" (the
    # characters already read as the spoken text), "narrowed" (each group planned in phase 2, op_spoken_words, and written in
    # fix_language_parts' late pass as a Span with its own spoken text), or "whole" (today's spoken text on the element, with
    # the reason). Every refusal of a narrowed item, at any stage and for any reason, falls back to "whole" and takes back
    # what was placed under the element (spoken_whole; review 02 H1, H2), so nothing heard gets worse than today.
    run.SPOKEN = run.log['spoken_text'] = {
        'items': [],
        'written': [],
        'narrowed': 0,
        'not_needed': 0,
        'whole': collections.Counter(),
        'groups': 0,
        'case_a': 0,
        'case_b': 0,
        'planned': 0,
        'language_refused': 0,
    }
    run._SP_PENDING = {}  # element objgen -> {'el', 'spoken', 'item', 'hids'}: narrowed items not yet written or fallen back
    run._SP_EL = {}  # item obj -> its element (the runs verify finds it by)
    run.SPOKEN_OF = {}  # element objgen -> the accepted spoken text (bookmark titles, review 02 L4: all three outcomes)


def sp_role(run: ApplyRun, o):
    """The element's role in plain words, through the file's role map as it stands now (the work order's rolemap changes it)."""
    rm = run.st.get('/RoleMap') or {}
    t, seen = S(o), set()
    while ('/' + t) in rm and t not in seen and not re.fullmatch(r'H\d?|P|TOCI?|LI|Lbl|TD|TH|Caption|Span', t):
        seen.add(t)
        t = str(rm['/' + t]).lstrip('/')
    return 'heading' if re.fullmatch(r'H\d?', t) else SP_ROLE.get(t, 'element')


def _sp_why(why):
    """A refusal reason as review.md and the review page show it (plain words)."""
    w = str(why or '')
    for k, v in (('look different', 'look'), ('read differently', 'read'), ('link', 'link'), ('Link', 'link')):
        if k in w:
            return SP_WHY[v]
    return w if w in SP_WHY.values() else SP_WHY['separate'] if w else SP_WHY['other']


def spoken_phase1(run: ApplyRun, o, spoken, cs):
    """('whole', why) | ('not_needed', None) | ('narrow', None) for the element o with the accepted spoken text: the checks
    that don't depend on the language step (review 02 M2: a picture or anything with its own alt text inside keeps the
    whole spoken text, so nothing heard changes; P1, Patrick: text under a link keeps it too, on this branch)."""
    if spoken_link_whole(run, o):
        return 'whole', SP_WHY['link']
    stack = [k for k in kids(run, o) if is_elem(run, k)]
    while stack:
        e = stack.pop()
        # a publisher's line-break or soft-hyphen Span
        blank_at = '/ActualText' in e and str(e.ActualText).replace('\xad', '').strip() == ''
        if mapped(run, S(e)) in ('Figure', 'Formula') or '/Alt' in e or ('/ActualText' in e and not blank_at):
            return 'whole', SP_WHY['picture']
        stack += [k for k in kids(run, e) if is_elem(run, k)]
    runs = desc_runs(run, o, run.eff_pg.get(o.objgen))
    if not runs:
        return 'whole', SP_WHY['untagged']
    if len({p_ for p_, _sk, _m in runs}) != 1:
        return 'whole', SP_WHY['pages']
    pno = runs[0][0]
    if pno in rewritten_pages(run) or any((p_, m) in run.CORR_RUNS for p_, _sk, m in runs):
        return 'whole', SP_WHY['ocr']  # #215
    if any(c.get('mcid') is None for c in cs):
        return 'whole', SP_WHY['untagged']
    if any(c.get('upright') is False for c in cs):
        return 'whole', SP_WHY['rotated']
    fs = set()
    for _p, sk, m in runs:
        o_, f_, why = run_at(run, pno, m, len(run_chars(run, pno, m)))
        if o_ is None or why:
            return 'whole', SP_WHY['separate']
        fs.add(stream_key(f_))
    if len(fs) != 1:
        return 'whole', SP_WHY['separate']
    an = spokenwords.analyse(cs, spoken, lambda pg: run.PL.pages[pg - 1].chars)
    if an is None:
        return 'whole', SP_WHY['match']
    if not an['differ'] and not an['missing']:
        return 'not_needed', None
    return 'narrow', None


def spoken_link_whole(run: ApplyRun, o):
    """Step 6 (review 04 §5.2; Patrick, 2026-12-01): the links that keep an element's whole spoken text. A Link inside it
    that holds its words is narrowed like any other text (the Span goes inside the Link, its annotation stays there). It
    stays whole when it sits under a Link, holds a link's annotation directly, or holds a Link with no words of its own
    (an empty link: today's spoken text hides it, and narrowing would let a reader announce it)."""
    n = run.parent_of.get(o.objgen)
    for _ in range(200):
        if n is None or not is_elem(run, n):
            break
        if mapped(run, S(n)) == 'Link':
            return True
        n = run.parent_of.get(n.objgen)
    if any(is_objr(run, k) for k in kids(run, o)):
        return True
    stack = [k for k in kids(run, o) if is_elem(run, k)]
    while stack:
        e = stack.pop()
        if mapped(run, S(e)) == 'Link' and not desc_runs(run, e, run.eff_pg.get(e.objgen)):
            return True
        stack += [k for k in kids(run, e) if is_elem(run, k)]
    return False


def spoken_owner_moved(run: ApplyRun, P):
    """The pre-late-pass check: a planned group whose runs no longer sit under the element it was planned in (a section
    move, figure order), or an element that now sits in or holds a link that keeps it whole."""
    el = P['el']
    if el.objgen not in run.parent_of:
        return SP_WHY['other']
    if spoken_link_whole(run, el):
        return SP_WHY['link']
    for h in P['hids']:
        ph = run._HY_BY.get(h)
        if ph is None:
            continue
        for m, _a, _b, _w in ph['segs']:
            e_ = elem_of(run, ph['page'], m)
            if e_ is None or not (same(e_, ph['owner']) or same(run.parent_of.get(e_.objgen), ph['owner'])):
                return SP_WHY['other']
    return None


def elem_run_chars(run: ApplyRun, el, depth=0):
    """[(page, MCID, its characters)] of the element's runs, in content order (elem_chars, run by run)."""
    if depth > 30:
        return []
    pg = run.eff_pg.get(el.objgen)
    out = []
    for k in kids(run, el):
        if is_elem(run, k):
            out += elem_run_chars(run, k, depth + 1)
            continue
        r = run_of(run, k, pg)
        if r and r[0]:
            out.append((r[0], r[2], run.RI.chars_at(*r)))
    return out


def _fold_spoken(t):
    """Text as rule 1 compares it: ligatures as their letters (NFKC); case, white space and hyphens left out."""
    return re.sub(r'[\s\-\u00ad\u2010\u2011]+', '', unicodedata.normalize('NFKC', str(t or ''))).casefold()


def corrected_spoken(run: ApplyRun, o, spoken):
    """#215: an element's accepted spoken text (rule 1: the printed words, differing only in spacing, letter case and
    line-end hyphens) over words a person's correction changed (CORR_RUNS). -> (the spoken text with each changed run's
    words put in place of the OCR's, or None, why). Each changed run's characters are found in the spoken text by
    lining up their letters (case, spaces and hyphens aside); its words replace them, in capitals where the spoken text
    had capitals for lower-case print. Unchanged: (spoken, None)."""
    runs = elem_run_chars(run, o)
    if not any((p_, m) in run.CORR_RUNS for p_, m, _cs in runs):
        return spoken, None
    P, owner_ = [], []  # the printed letters (spaces and hyphens aside) and the run of each
    for k, (p_, m, cs) in enumerate(runs):
        for c in cs:
            for ch in unicodedata.normalize('NFKC', c['text']):  # rule 1 reads a ligature as its letters
                if not re.fullmatch(r'[\s\-\u00ad\u2010\u2011]', ch):
                    P.append(ch.casefold())
                    owner_.append(k)
    S_ = [(j, ch) for j, ch in enumerate(spoken) if not re.fullmatch(r'[\s\-\u00ad\u2010\u2011]', ch)]
    sm = difflib.SequenceMatcher(
        None, P, [unicodedata.normalize('NFKC', ch).casefold() for _j, ch in S_], autojunk=False
    )
    pos = {}  # printed letter index -> spoken letter index, where they agree
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for d in range(i2 - i1):
                pos[i1 + d] = j1 + d
    subs = []
    for k, (p_, m, cs) in enumerate(runs):
        if (p_, m) not in run.CORR_RUNS:
            continue
        idx = [i for i, w in enumerate(owner_) if w == k]
        new = ' '.join(run_text_now(run, p_, m, ''.join(c['text'] for c in cs)).split())
        if not idx:
            return None, 'the corrected words could not be found in the spoken text'
        if idx != list(range(idx[0], idx[-1] + 1)) or idx[0] not in pos or idx[-1] not in pos:
            return None, 'the corrected words could not be found in the spoken text'
        a, b = S_[pos[idx[0]]][0], S_[pos[idx[-1]]][0] + 1
        was = spoken[a:b]
        printed = ''.join(c['text'] for c in cs).strip()
        if unicodedata.normalize('NFKC', was) == was:
            new = unicodedata.normalize('NFKC', new)  # spelled-out ligatures stay so
        if was.isupper() and not printed.isupper():
            new = new.upper()
        subs.append((a, b, new))
    out = spoken
    for a, b, new in sorted(subs, reverse=True):
        out = out[:a] + new + out[b:]
    words_now = ''.join(run_text_now(run, p_, m, ''.join(c['text'] for c in cs)) for p_, m, cs in runs)
    if _fold_spoken(out) != _fold_spoken(words_now):
        return None, 'the spoken text could not be matched to the corrected words'
    return out, None


def op_actual_text(run: ApplyRun, spec):
    res = run.log.setdefault('actual_text_checked', {'accepted_different': [], 'rejected': []})
    for it in spec:
        try:
            o = obj(run, it['obj'])
        except Exception:
            reject(run, f'actual_text {it.get("obj")}', 'not an object in the file')
            continue
        cs = elem_chars(run, o) if o.objgen in run.parent_of else []
        printed = ''.join(c['text'] for c in cs)
        spoken = str(it.get('text', ''))
        shown = GT(run, cs)  # for people: a space where the print breaks onto a new line
        page = run.eff_pg.get(o.objgen)
        if not cs:
            # #125 (H1/M3): person-entered ActualText on a glyph-in-text Figure
            if S(o) == 'Figure' and page and glyph_in_text_figure(run, o, page):
                if glyphtext.is_person_decision(run.SIGNED, it):
                    set_attr(run, it, '/ActualText', pikepdf.String(spoken))
                    ok(run, 'figure: ActualText (glyph in text)')
                    run.SPOKEN_OF[o.objgen] = spoken
                    continue
                reject(
                    run,
                    f'actual_text {it["obj"]}',
                    'ActualText on a tiny glyph image requires a person in review (sponsor rule 1)',
                )
                res['rejected'].append({'obj': it['obj'], 'page': page, 'printed': '', 'spoken': spoken})
                continue
            reject(
                run,
                f'actual_text {it["obj"]}',
                'no printed text found under this element to compare with (sponsor rule 1)',
            )
            res['rejected'].append({'obj': it['obj'], 'page': page, 'printed': '', 'spoken': spoken})
            continue
        if not spoken_matches_print(spoken, cs):
            reject(
                run,
                f'actual_text {it["obj"]}',
                f'the spoken text adds or changes words or punctuation (sponsor rule 1): the text '
                f'in the PDF reads "{excerpt(shown)}", the spoken text "{spoken}"',
            )
            res['rejected'].append({'obj': it['obj'], 'page': page, 'printed': shown, 'raw': printed, 'spoken': spoken})
            continue
        if run.CORR_RUNS:  # #215: the words beneath were corrected by a person
            fixed, why_ = corrected_spoken(run, o, spoken)
            if fixed is None:
                item = {
                    'obj': it['obj'],
                    'page': page,
                    'role': sp_role(run, o),
                    'printed': shown,
                    'spoken': spoken,
                    'outcome': 'removed',
                    'why': f'a person corrected its words, and {why_}',
                }
                run.SPOKEN['items'].append(item)
                run.SPOKEN['removed'] = run.SPOKEN.get('removed', 0) + 1
                ok(run, 'heading: spoken text left out (its words were corrected by a person)')
                continue
            if fixed != spoken:
                res.setdefault('corrected', []).append({'obj': it['obj'], 'page': page, 'spoken': spoken, 'now': fixed})
                spoken = fixed
                ok(run, "heading: spoken text carries a person's correction")
        run.SPOKEN_OF[o.objgen] = spoken
        run._SP_EL[it['obj']] = o
        how, why = spoken_phase1(run, o, spoken, cs)
        older = (
            str(o.ActualText) if '/ActualText' in o else None
        )  # the tag's own from before, when it says something else
        if older is not None and spokenwords.reads_as(older) == spokenwords.reads_as(spoken):
            older = None
        if how != 'whole' and older is not None:
            del o['/ActualText']  # it would still be read instead of the words beneath
        item = {
            'obj': it['obj'],
            'page': page,
            'role': sp_role(run, o),
            'printed': shown,
            'spoken': spoken,
            'outcome': how if how != 'narrow' else 'narrowed',
            **({'removed_text': older} if older is not None else {}),  # report.py lists it for a person
        }
        if how == 'whole':
            set_attr(run, it, '/ActualText', pikepdf.String(spoken))
            ok(run, 'heading: ActualText')
            item['why'] = why
            run.SPOKEN['whole'][why] += 1
        elif how == 'not_needed':
            run.SPOKEN['not_needed'] += 1
            ok(run, 'heading: spoken text not needed')
        else:
            run._SP_PENDING[o.objgen] = {'el': o, 'spoken': spoken, 'item': item, 'hids': []}
        run.SPOKEN['items'].append(item)
        if norm_ws(spoken) != norm_ws(printed):
            res['accepted_different'].append(
                {'obj': it['obj'], 'page': page, 'printed': shown, 'raw': printed, 'spoken': spoken}
            )
