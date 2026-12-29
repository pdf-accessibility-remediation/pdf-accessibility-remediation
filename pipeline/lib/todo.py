"""todo.py: #223 (Report page): the report page's "To-Do" steps, one for each requirement of "Ready to Ship?" still unmet.

    steps(g, record)  ->  [{'name', 'value', 'why', 'key', 'session'}]   # in the page's order: a failed safety check first

Worked out each time the page is built, from the glance as with_release() gives it, and never stored (review 02 M8: a
stored list would go stale as soon as an evaluation is recorded). Each step's key names the case its sentence is for;
report_html.py writes the sentence that works in the file on its own (STANDALONE), and the app's panel.js puts the one
that names the button it is showing in its place (data-step). A case with no key gets its requirement and its reason only,
never a guessed step."""

import re
from lib import glance as G

STANDALONE = {
    'wo:apply': 'To apply it, open this book\'s run page in the app and select "Apply Session {n}".',
    'wo:review': 'Review the AI\'s decisions from this book\'s run page, then select "Finish review".',
    'ocr:review': 'Compare the OCR text with the scan, then record a verdict in the review page\'s "OCR Text" section.',
    'ocr:reader': 'A person who reads the language records the verdict in the review page\'s "OCR Text" section.',
    # #227 (38c): the text is approved, or its choices are made, and the PDF still has to hold them
    'ocr:finish': 'To attach what was approved for {pages}, open the review from this book\'s run page, then select "Finish review".',
    'ocr:apply': 'To attach what was approved for {pages}, open this book\'s run page in the app and select "Apply Session {n}".',
    'ocr:leave': (
        'The approved AI reading of {pages} can\'t be attached, because {why}. In the review page\'s "OCR Text" section, choose '
        '"Leave it out" for {it}, then record "Approved".'
    ),
    'lang:review': 'Decide the word forms in the review page\'s "Languages" section.',
    'lang:notdone': 'This requires a new run with the language step turned on. Its word forms are then decided on the review page.',
    'lang:notdone-edit': (
        "The edited PDF changed language tags, or the earlier version's languages were not reviewed. This book requires "
        'a new full run from its original.'
    ),
    'eval:do': (
        "On the final version, record PAC 2026 and the screen-reader test on this book's evaluation page. Their results "
        'count only for the exact file that was checked.'
    ),
    # #223 A4 and review 02 M6 (Patrick's decided wording): the input's own untagged content, and the pipeline's damage
    'safety:untagged': (
        'Tag the listed {what}, or mark {it} as decoration, in Acrobat, then bring it back with "Bring back an edited PDF" '
        "on this book's run page."
    ),
    'safety:damage': 'Do not ship this result. {changed} Keep the record (ZIP): it holds the evidence for a fix.',
    'safety:notchecked': 'Run the book again to check it.',  # review 06 R5: the reason is the grey line's, the action the step's
}


def split(text):
    """ "Not Approved (65 decisions not reviewed; …)" -> ("Not Approved", "65 decisions not reviewed; …"): the value is the
    choice's name, the reason the words in its parentheses (with anything written after them), without the outer pair."""
    i = text.find(' (')
    if i < 0:
        return text, ''
    depth = 0
    for j in range(i + 1, len(text)):
        depth += {'(': 1, ')': -1}.get(text[j], 0)
        if depth == 0:
            rest = text[j + 1 :].lstrip('; ').strip()
            return text[:i], text[i + 2 : j] + (
                rest if rest.startswith('.') else '; ' + rest if rest else ''
            )  # a new sentence after them stays one
    return text[:i], text[i + 2 :]  # no closing parenthesis: the rest as written


def key_of(s, record):
    """(key, session) for one unmet requirement, from its recorded value; (None, None) for a case with no step yet."""
    name, value = G.ship_name(s), split(s['text'])[0]
    pend = (record.get('review') or {}).get('pending') or {}
    if name == 'Work Order Approval':
        if pend.get('status') == 'finished' and str(pend.get('session') or '').isdigit():
            return 'wo:apply', int(pend['session'])
        return 'wo:review', None
    if name == 'OCR Text Approval':
        if value == 'Waiting for a Language Reader':
            return 'ocr:reader', None
        key = ocr_missing(record)[0]
        if key == 'ocr:finish' and pend.get('status') == 'finished' and str(pend.get('session') or '').isdigit():
            return 'ocr:apply', int(pend['session'])
        return key or 'ocr:review', None
    if name == 'Language Tags':
        return {
            'Not Reviewed': 'lang:review',
            'Not Done': 'lang:notdone-edit' if record.get('hand_edit') else 'lang:notdone',
        }.get(value), None  # an edited copy never runs the language step
    if name == 'Accessibility Evaluation':
        return 'eval:do', None
    if name == 'Safety Checks':  # #223 A4: glance.safety_line's three values
        return {'Failed': 'safety:damage', 'Not Met': 'safety:untagged', 'Not Checked': 'safety:notchecked'}.get(
            value
        ), None
    return None, None


def ocr_missing(record, labels=None):
    """(key, the step's words) when the OCR text is approved and something a person chose is not in the PDF: an AI reading that can't be attached
    comes first (only a person can settle it), then what the next Finish attaches. (None, {}) when a verdict is needed first."""
    it = record.get('intake') or {}
    v = (it.get('review') or {}).get('ocr_text_approved')
    if not isinstance(v, dict) or v.get('verdict') != 'approved':
        return None, {}
    ds = G.draft_state(it, record)
    waiting, left_out = G.corrections_waiting(it, record)
    if (
        G.ocr_not_covered(it, record)
        or left_out
        or G.pages_left(it)
        or G.OP.no_text_words(it)
        or G.restore_waiting(it, record)[2]
    ):
        return None, {}
    if ds['stuck']:
        why = sorted(set(ds['stuck'].values()))[0]
        ps = [p for p, w in ds['stuck'].items() if w == why]
        return 'ocr:leave', {
            'pages': G.each_page(ps, labels),
            'why': why,
            'it': 'it' if len(ps) == 1 else 'each of them',
        }
    put, take, _ = G.restore_waiting(it, record)
    ps = sorted(
        set(ds['waiting']) | set(waiting) | set(put) | set(take)
    )  # B1.1: text put back, or taken out, by the next apply
    return ('ocr:finish', {'pages': G.each_page(ps, labels)}) if ps else (None, {})


def untagged_what(record):
    """What the input leaves untagged, for "Tag the listed …": "text", "image(s)", "content", or two of them."""
    ve = record.get('verify') or {}
    kinds = dict(((ve.get('untagged_objects') or {}).get('by_kind') or {}))
    text = bool(ve.get('untagged_chars') or kinds.pop('text', 0))
    kinds.pop('text', None)
    n = sum(v for v in kinds.values() if isinstance(v, int))
    other = '' if not n else ('image' if n == 1 else 'images') if set(kinds) == {'image'} else 'content'
    return ' and '.join(x for x in ['text' if text else '', other] if x) or 'content'


def damage(g, record, labels=None):
    """(sentence, pages) for "Do not ship this result. …": what each failed damage check changed, from the record (review
    02 M6). A check whose record carries no page (a font, an index entry with no page) is named without one."""
    ve = record.get('verify') or {}
    failed = {x['what'] for x in g.get('safety') or [] if not x.get('ok') and not x.get('state')}
    parts, pages, notes = [], set(), []

    def on(ps):
        ps = sorted({int(p) for p in ps if isinstance(p, int)})
        pages.update(ps)
        return f' on {G.pages_text(ps, labels)}' if ps else ''

    if 'pages look the same' in failed:
        parts.append('changed how the page looks' + on(ve.get('pixel_pages_differing') or []))
    if 'text unchanged' in failed:
        parts.append('changed the published text' + on(ve.get('text_pages_changed') or []))
    if G.UNTAGGED in failed:
        add, lang = ve.get('untagged_added') or {}, ve.get('language') or {}
        st, why = G.untagged_state(record)
        own = len(parts)
        if add.get('chars') or add.get('objects') or add.get('orphan_runs'):
            parts.append('left content untagged that its input had tagged' + on(add.get('pages') or []))
        if lang.get('not_in_tree'):
            n = lang['not_in_tree']
            parts.append(
                f'put {n:,} language tag{"" if n == 1 else "s"} outside the tag tree'
                + on(
                    [
                        x.get('page')
                        for x in lang.get('mismatch_examples') or []
                        if x.get('why') == 'not in the tag tree'
                    ]
                )
            )
        if len(parts) == own and st == 'failed':  # neither: the role, the file or the counts could not be trusted
            if "intake's own result" in (why or ''):
                parts.append(
                    'left text or objects untagged in the PDF it tagged itself'
                    + on([p for p, _ in (ve.get('untagged_objects') or {}).get('top_pages') or []])
                )
            else:
                notes.append(f'The check of untagged content could not be completed: {why}.')
    if 'tag-tree index points into the tree' in failed:
        ix = ve.get('index') or {}
        n = ix.get('dangling') or 0
        parts.append(
            f'left {n:,} tag-tree index entr{"y" if n == 1 else "ies"} pointing outside the tree'
            + on([x.get('page') for x in ix.get('dangling_examples') or []])
        )
    if 'every font readable' in failed:
        fonts = [str(f.get('font')) for f in (ve.get('fonts') or {}).get('unreadable') or [] if f.get('font')]
        parts.append(
            f'left the font program of {", ".join(fonts)} unreadable' if fonts else 'left a font program unreadable'
        )
    out = ('The pipeline ' + '; '.join(parts) + ', which it must never do.') if parts else ''
    if pages:
        out += (
            ' The page is marked under "Pages", and its details show what changed.'
            if len(pages) == 1
            else ' The pages are marked under "Pages", and their details show what changed.'
        )
    return ' '.join(x for x in [out] + notes if x), sorted(pages)


def steps(g, record, labels=None):
    out = []
    for s in g.get('ship') or []:
        if s.get('ok') is True:
            continue
        value, why = split(s['text'])
        key, n = key_of(s, record)
        step = {'name': G.ship_name(s), 'value': value, 'why': why, 'key': key, 'session': n, 'fill': {}}
        if key == 'safety:untagged':
            what = untagged_what(record)
            step['fill'] = {
                'what': what,
                'it': 'them' if what.endswith('images') or ' and ' in what else 'it',
            }  # review 06 R3
        elif key in ('ocr:finish', 'ocr:apply', 'ocr:leave'):
            step['fill'] = ocr_missing(record, labels)[1]
        elif key == 'safety:damage':
            changed, ps = damage(g, record, labels)
            step['fill'], step['pages'] = {'changed': changed}, ps
            failed = [x['what'] for x in g.get('safety') or [] if not x.get('ok') and not x.get('state')]
            step['why'] = (
                f'Failed check{"" if len(failed) == 1 else "s"}: {", ".join(failed)}'  # review 06 R1: as in the design
            )
            step['fold'] = True  # "The 5 Safety Checks" under the step
        if key in (
            'ocr:finish',
            'ocr:apply',
            'ocr:leave',
        ):  # blind QA #20: the text is approved: what is left is only its way into the PDF
            it = record.get('intake') or {}
            ds = G.draft_state(it, record)
            what = (
                'Correction'
                if key != 'ocr:leave' and G.corrections_waiting(it, record)[0]
                else 'AI Reading'
                if ds['stuck'] or ds['waiting']
                else 'Change'
            )  # a change: whatever else waits
            step['value'] = f'Approved, {what} Not in the PDF Yet'  # the name stays: report_html.py ties findings by it
        out.append(step)
    out.sort(key=lambda x: x['name'] != 'Safety Checks')  # a failed safety check first, as in the findings
    return out


def standalone(step):
    """The step's sentence for the file on its own (no app), or '' for a case with no key."""
    t = STANDALONE.get(step.get('key'))
    return re.sub(r'\s+', ' ', t.format(n=step.get('session'), **(step.get('fill') or {}))).strip() if t else ''
