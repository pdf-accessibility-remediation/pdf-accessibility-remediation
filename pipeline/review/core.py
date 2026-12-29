"""review/core.py: the review step's logic, with no web server and no HTML (a later front end can call it directly).

    ro    = reading_order(digest, fulltext, wo)      # the original's reading order, for the page's reading-order list
    items = build_items(wo, digest, ro['entries'], ro)   # every decision in the work order, with its context and priority group,
                                                      # and the reading order's findings no decision answers (seen only)
    adds  = addable(wo, digest)                       # what a person can add that the AI did not decide (an H1, an alt, …)
    wo2   = apply_decisions(ai_wo, items, decisions)  # a person's approve / change / reject applied to a copy of the AI's order
    refused = add_entries(wo2, additions, adds, reviewer)   # the person's own decisions added to it
    dropped, gaps = preview(R, wo2)                   # what the check would drop, and what is still missing (no H1, figures without alt)
    probs, gaps = problems(R, ai_wo, items, decisions, additions, adds)   # the same check, each problem on the card it belongs to
    changes = diff(ai_wo, wo2)                        # what the person changed, item by item
    finish(R, ai_wo, wo2, reviewer, date, method, …)  # checks the order again, writes review.json and the reviewed workorder.json
    draft_pdf(R, pdf, ai_wo, wo2, out, …)            # the same check, then apply.py into out (a draft: nothing in R is written)

The formats a front end needs (also in docs/review-page.md):
  item:      {id, key, kind, label, page, page_label, pages, before, ai, edit, options, context, priority, images}
  addable:   {kind: [{id, kind, target, label, page, page_label, before, default, edit, options, context, images}]}
  decisions: {id: {status: approved | changed | rejected | seen, value?, note?}}
  additions: [{kind, target, value, note?, by?}]
  reading order: {entries: [lib/readorder.py entries], flagged: [{i, first, last, prev, next, hidden_by?, hidden_by_rules?}],
                 late: [{i, first, last, after, hidden_by?, hidden_by_rules?}],
                 flat, detail, page_jumps, read_across}
"""

import os, re, sys, copy, json, time, shutil, datetime, tempfile, subprocess, threading, unicodedata, collections
from typing import Any

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import (
    auditrows,
    figuresleft,
    headfilter,
    intakerows,
    workorder_check,
    readorder,
    gaptext,
    langtag,
    langreq,
    keptscans,
    pagemap,
    tagdiff,
    spokenwords,
    ocrfix,
    ocrwords,
    ruleheads,
    headlist,
    headgroups,
    keeplines,
    latetext,
    morenumbers,
    provennumbers,
    prepinput,
    tablegroups,
    plainwhy,
    autoclear,
    blankpics,
    c2groups,
    handedit,
)  # noqa: E402

from lib import captionlevels  # noqa: E402  #227: a caption's level that the pipeline set, until a person approves or changes it
from lib import captionplaces  # noqa: E402  #227: the page of a caption that the digest names only with its table or list
from review import approvals, leftasis, restorelines  # noqa: E402  #227

LEVELS = sorted(workorder_check.ALLOWED - {'Figure'}, key=lambda t: (not t.startswith('H'), t))
HEADING = {'H1', 'H2', 'H3', 'H4', 'H5', 'H6'}
GROUPS = {
    1: 'H1 and title',
    2: 'Style-wide mappings',
    3: 'Heading-level changes',
    4: 'Screen reader exclusions',
    5: 'Reading order',
    6: 'Page-Specific Notes',
    7: 'Book-Wide Notes',
    8: 'Misread OCR words',
}
MOST_FIRST = (2, 8)  # groups ordered by how much of the book a card changes (page.html has the same)
READING = ('move_section', 'move_to_document_start', 'adopt_orphans')  # decisions that change the reading order
MOVES_CONTENT = ('captions',)  # other keys that move content (a caption into its figure's Div): group 5 too
SEEN_ONLY = {
    'deferrals',
    'notes_for_reviewer',
    'reading_order',
}  # not applied by apply.py: a person marks them seen, with a note
LATE_LISTED = 12  # sections named on the "read late" card (the panel lists them all)
PAGE_REF = re.compile(r'PDF (\d+)(?:\s*[–-]\s*(\d+))?')
PAGE_PNG = re.compile(r'(\d+)\.png$')
ADD_KINDS = {
    'retype': 'Heading or tag change',
    'alt': 'Alt text',
    'actual_text': 'Spoken text (glyph in text)',
    'decoration': 'Mark as decoration',
    'page_figures': 'Alt text',
    'tables': 'Table rows and headers',
    'rolemap': 'Style mapping',
    'document': 'Document',
    'ocr_words': 'OCR words',
    'move_section': 'Section move',
    'scan_table': 'Table on a scan',
    'text_page': 'Page treated as text',  # #227: these two have sections of their own (review/approvals.py)
    'rule_heading': 'Heading set by a rule',  # and this one too (lib/ruleheads.py)
    'page_numbers': 'Additional page numbers',  # #227: on the card of the rule that hides them (lib/morenumbers.py)
    'keep_line': 'Line that a hiding rule hides',  # #227: on the rule's card, or in a place of its own (lib/keeplines.py)
    'heading_group': 'Lines made headings',  # and this one (lib/headgroups.py)
    'move_text': 'Text read late',
}  # and this one (lib/latetext.py)
MAPPABLE = workorder_check.ALLOWED - {'Figure'} | {'H'}  # a style mapped to one of these can be given a new level


def save(path, obj):
    """Through a temp file and os.replace, so a stop mid-write never leaves a cut-short JSON file. The temp file is this
    process and thread's own, so two writers never share one."""
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(json.dumps(obj, ensure_ascii=False, indent=1))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def load(path, default=None):
    return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else default


# ------------------------------------------------------------------ session names and notes (plain text a person types)
NAME_MAX, NOTES_MAX = 80, 4000  # in code points; the page's maxlength (UTF-16 units) is the stricter
BIDI = re.compile(
    f'[{chr(0x202A)}-{chr(0x202E)}{chr(0x2066)}-{chr(0x2069)}]'
)  # direction overrides (U+202A–202E, U+2066–2069):
# they can make a name read differently elsewhere


def clean_text(s, one_line=False):
    """A person's text as kept: CRLF as LF, no control characters but newline and tab, no direction overrides (ZWJ and
    ZWNJ stay: some scripts need them); one_line: every run of white space as one space."""
    s = BIDI.sub('', str(s or '').replace('\r\n', '\n').replace('\r', '\n'))
    s = ''.join(c for c in s if c in '\n\t' or unicodedata.category(c) != 'Cc')
    return ' '.join(s.split()) if one_line else s.strip()


def session_fields(body, sid):
    """(name, notes) from the page's session_name / session_notes, cleaned; a name that is only "Session N" (up to case and
    spacing) or empty is no name. Raises ValueError over the limits."""
    name = clean_text(body.get('session_name'), one_line=True)
    notes = clean_text(body.get('session_notes'))
    if len(name) > NAME_MAX:
        raise ValueError(f'The session name is {len(name)} characters long; at most {NAME_MAX}.')
    if len(notes) > NOTES_MAX:
        raise ValueError(f'The session notes are {len(notes):,} characters long; at most {NOTES_MAX:,}.')
    if name.lower() in ('', f'session {int(sid)}' if str(sid).isdigit() else ''):
        name = ''
    return name or None, notes or None


# ------------------------------------------------------------------ items
def _index(digest):
    """The digest's lists by object, style, page and word id: what the items and the addable targets are looked up in."""
    labels = {}
    for row in digest.get('page_map') or []:
        p, lab = (str(row).split('|') + ['', ''])[:2]
        if p.isdigit():
            labels[int(p)] = lab
    by_obj = {}
    for k in (
        'elements',
        'heading_candidates',
        'headings',
        'figures',
        'lists',
        'tables',
        'tables_not_shown',
        'not_shown_lines',
    ):  # the last: named by an answer from an earlier digest
        for x in digest.get(k) or []:
            by_obj.setdefault(x['obj'], {**x, '_from': k})
    for k in captionplaces.GROUPS:
        for x in digest.get(k) or []:
            if x.get(
                'caption'
            ):  # its own page and style where captionplaces.with_places() put them, else those of its table or list
                by_obj.setdefault(
                    x['caption']['obj'],
                    {'style': 'Caption', 'page': x.get('page'), **x['caption'], '_from': 'captions'},
                )
    sheet_of = {}  # word id -> (sheet image, its cell on the sheet, when the audit recorded it)
    for sh in [
        *(digest.get('ocr_word_sheets') or []),
        *(digest.get('ocr_place_sheets') or []),
    ]:  # a place's id is no form's
        for i in range(sh['ids'][0], sh['ids'][1] + 1):
            sheet_of[i] = (sh['image'], (sh.get('cells') or {}).get(str(i)))
    return (
        labels,
        by_obj,
        {s['style']: s for s in digest.get('styles') or []},
        {f['obj']: f for f in digest.get('figures') or []},
        {pf['page']: pf for pf in digest.get('page_figures') or []},
        {w['id']: w for w in digest.get('ocr_words') or []},
        sheet_of,
    )


def label_says(R, run_dir=None):
    """{page: the number it prints, or ''} where the PDF's page label says another (lib/pagenums.py disputed()), from this session's trial run or the
    run's record. For the words on the page only: the labels in _index(), which the rules and the automatic decisions read, stay the PDF's own."""
    from lib import pagenums

    got = pagenums.says(load(os.path.join(R, '_audit', 'dryrun.json')) or {})
    return got or pagenums.says((load(os.path.join(run_dir or R, 'record.json')) or {}).get('verify'))


def block_names(digest):
    """#227: {object: its name for a person}, "Table 13: PDF 128, 4 rows" and "List 5: PDF 12, 6 entries", numbered in the order of the pages."""

    def name(what, i, x, n, one, many):
        return f'{what} {i:,}' + (
            ': ' + ', '.join(said)
            if (
                said := ([f'PDF {x["page"]}'] if x.get('page') else [])
                + ([f'{n:,} {one if n == 1 else many}'] if n else [])
            )
            else ''
        )

    def book(xs):
        return enumerate(sorted(xs, key=lambda x: x.get('page') or 10**9), 1)

    return {
        **{
            x['obj']: name('List', i, x, x.get('items'), 'entry', 'entries') for i, x in book(digest.get('lists') or [])
        },
        **{
            x['obj']: name('Table', i, x, x.get('rows'), 'row', 'rows') for i, x in book(tablegroups.all_tables(digest))
        },
    }


def low_ppi(digest):
    """{figure obj: ppi} of the figures the audit found drawn at a low resolution (issue #97, lib/lowres.py): their
    cards show it, so the reviewer knows which images a person should replace by hand."""
    return {x['obj']: x['ppi'] for x in digest.get('low_resolution') or [] if isinstance(x, dict) and x.get('obj')}


def figure_notes(f):
    """#227: what the audit noticed about a figure, as sentences for its card (lib/auditrows.py has the report's lines)."""
    out = [auditrows.photo_words(f['photographs'])] if f.get('photographs') else []
    if f.get('looks_like_text'):
        out.append(auditrows.TEXT_PAGE)
    c = f.get('later_caption') or {}
    if c.get('text'):
        n = c.get('figures_between') or 0
        out.append(
            f'A caption follows {n} figure{"" if n == 1 else "s"} further on and may belong to any of them: "{c["text"]}"'
        )
    return out


ALT_QUOTES_NOTE = (
    'This alt text quotes words printed on the page (marked above), such as a caption, a name or a title: {n} characters, spaces not '
    'counted. A screen reader may read them twice. Check that the alt text describes the picture and does not copy lines of the page.'
)
ALT_QUOTES_START = 'This alt text quotes words printed on the page'


def alt_quote_notes(R, items, digest):
    """102c: the cards of the AI's alt texts on kept page scans that quote words of the page's printed text get a note to
    check (keptscans.alt_verdict 'check', as apply.py logs it), with how many characters. The page's text is fulltext.json's kept_page_text.
    #227: such a card, and that of a refused text, also gets the copied words' places and the share (context.quote), and every one of these
    cards is known as such (context.kept_scan). Run again on the same items, it changes nothing."""
    kt = (load(os.path.join(R, '_audit', 'fulltext.json')) or {}).get('kept_page_text') or {}
    if not kt:
        return
    kf = {f['obj']: f for f in digest.get('figures') or [] if f.get('kept_by_picture_test')}
    for it in items:
        f = kf.get(it.get('context', {}).get('obj')) if it.get('key') == 'alt' else None
        t = kt.get(str(f.get('page')), '') if f and isinstance(it.get('ai'), str) else ''
        if t:
            it['context']['kept_scan'] = True
        q = keptscans.quote(it['ai'], t) if t else None
        if not q:
            continue
        c = it['context']
        c['quote'] = {**q, 'spans': [list(x) for x in q['spans']]}
        if q['kind'] == 'check':  # first of its notes: it is what an approval here is about
            c['notes'] = [ALT_QUOTES_NOTE.format(n=q['copied'])] + [
                n for n in c.get('notes') or [] if not str(n).startswith(ALT_QUOTES_START)
            ]


def alt_quote_choice(it, d):
    """#227: 'kept' for a choice made with "Keep this text as my choice" (the AI's own words, on a card that offers it), 'approved' for
    the AI's quoting alt text approved on its own card, else None. A group approval, or no decision, is neither."""
    d = d or {}
    q = (it.get('context') or {}).get('quote') if it.get('key') == 'alt' else None
    if not q or d.get('bulk'):
        return None
    if d.get('status') == 'changed' and d.get('kept') is True and d.get('value') == it['ai']:
        return 'kept' if q.get('keep') is True else None
    return 'approved' if q.get('kind') == 'check' and _status(it, d) == 'approved' else None


def still_earlier(session, decisions):
    """#227: {card id: {by, session, on}} of the choices a reopened review still holds as an earlier session made them, a note added since or not
    (sessions.finish_session's test), so a choice that is only carried on keeps the name of the person who made it ('' when that session's
    record can't be read), the session and its date. session: the page's session block."""
    s = session or {}
    start = s.get('start') or {}
    out = {}
    for k, v in (s.get('set_in') or {}).items():
        if k not in start or not same_choice(start[k], decisions.get(k) or {}, note=False):
            continue
        sid = str(start[k].get('by_in') or v)
        out[k] = {
            'by': press_name(start[k]) or (s.get('set_by') or {}).get(sid) or '',
            'session': sid,
            'on': (s.get('set_on') or {}).get(sid) or '',
        }
    return out


def press_name(d):
    """The name stored with the press of a choice on an alt text's card (#227, `by`), '' without one."""
    by = (d or {}).get('by')
    return by.strip() if isinstance(by, str) else ''


QUOTE_SHOWN = '2026-12-20'  # #227: from this day the card of an alt text names the words it copies


def quote_seen(was):
    """Whether an approval was made with the copied words named on its card: not one of an earlier session (was: still_earlier()'s entry) from
    before that day, or whose date can't be read. Such an alt text stays one to check."""
    return not was or was['on'][:10] >= QUOTE_SHOWN


def quotes_unseen(items, session):
    """The ids of the cards whose approval, carried on from an earlier session, counts for nothing yet (quote_seen()), for a line on the card."""
    start = (session or {}).get('start') or {}
    was = still_earlier(session, start)
    return [
        it['id']
        for it in items
        if it['id'] in was and alt_quote_choice(it, start[it['id']]) == 'approved' and not quote_seen(was[it['id']])
    ]


MISSING = object()


def same_choice(a, b, note=True):
    """The same choice: status, value, note (unless left out), a word form's ticked places, whether the AI's text was kept, which figures stay, and who made it in which session
    (the review page's sameChoice). A new press without a name is not the press of someone who can't be named, so a missing name differs from an empty one."""
    return all(
        a.get(x) == b.get(x)
        for x in ('status', 'value', 'places', 'kept', 'stay', CARRIED) + (('note',) if note else ())
    ) and all(a.get(x, MISSING) == b.get(x, MISSING) for x in ('by', 'by_in'))


def unreadable_scans(pdf, digest):
    """#227 (231b): {figure obj: 'sideways', 'upside_down' or 'pieces'} of the page scans apply.py doesn't hide on the AI's decision alone: the page's text can't
    stand in for them (keptscans.unreadable, from the intake record beside the run's input PDF)."""
    ps = keptscans.unreadable(pdf)
    return {
        f['obj']: ps[f['page']]
        for f in digest.get('figures') or []
        if f.get('page') in ps and (f.get('area_pct') or 0) >= 100 * keptscans.PAGE_SCAN_AREA
    }


ONLY_COPY = 'so this picture may be the only usable copy of the page. Look at the page before hiding it.'


def unreadable_note(kind, then):
    w = keptscans.UNREADABLE_WHY[kind]
    return f'{w[0].upper()}{w[1:]}, {then}'


def unreadable_scan_notes(items, scans):
    """The AI's cards on those figures: what to look at, and the mark that problems() warns from (its decoration cards)."""
    for it in items:
        c = it.setdefault('context', {})
        o = c.get('obj') or str(it.get('id')).partition(':')[2]
        if o not in scans or not (it.get('key') == 'alt' or str(it.get('id')).startswith('artifacts.elements:')):
            continue
        if it['key'] == 'alt':
            note = unreadable_note(
                scans[o],
                "so this alt text can't be compared with it. Check that it describes the picture and does not copy lines of the page.",
            )
        else:
            c['unreadable'] = scans[o]
            note = unreadable_note(scans[o], ONLY_COPY)
        if note not in (c.get('notes') or []):
            c['notes'] = list(c.get('notes') or []) + [note]


def unreadable_scans_again(data, ai, digest):
    """#227 (234r F1): the same for a review prepared before these notes existed, when its saved items are loaded: the notes, the mark and the offered
    "Mark as decoration" it lacks. No id, AI value or saved answer changes. A PDF or record that can't be read adds nothing (apply.py's own guard stays)."""
    try:
        scans = unreadable_scans(data.get('pdf') or '', digest)
    except Exception:
        return
    if not scans:
        return
    unreadable_scan_notes(data['items'], scans)
    adds = data.setdefault('addable', {})
    have = {t['id'] for t in adds.get('decoration') or []}
    new = [t for t in addable(ai, digest, scans=scans).get('decoration') or [] if t['id'] not in have]
    if new:
        adds['decoration'] = (adds.get('decoration') or []) + new
        data['add_kinds'] = ADD_KINDS


def heading_notes(x, to=''):
    """#227: a heading that repeats a line printed at the top of nearby pages, or a line the audit takes for something else (lib/headfilter.py)."""
    if x.get('unlikely') in headfilter.REASONS and str(to or '').startswith('H'):
        kind = headfilter.REASONS[x['unlikely']][0]
        return [
            f'This looks like {"an" if kind[0] in "aeiou" else "a"} {kind}, so it may not be a heading. Compare it with the page.'
        ]
    return {
        'likely': [
            'The same line comes back at the top of nearby pages, so this is likely a running head and not a heading. Compare it with the page.'
        ],
        'unclear': [
            'The same line comes back at the top of nearby pages. This may be the real heading that the running head repeats, or the running head itself. Compare it with the page.'
        ],
    }.get(x.get('running_head')) or []


def alike_notes(wo, digest, labels):
    """#227: {obj: a sentence} for every table of a group that looks alike and wasn't treated alike (lib/tablegroups.py): the report lists the same groups."""
    out = {}
    for g in tablegroups.uneven(tablegroups.all_tables(digest), wo):
        ts = [t for x in g.values() for t in x]
        how = '; '.join(
            f'{len(x):,} {auditrows.headers_say(k)} ({intakerows.spell([t.get("page") for t in x], labels)})'
            for k, x in sorted(g.items(), key=lambda kx: -len(kx[1]))
        )
        for t in ts:
            out[t['obj']] = (
                f"{len(ts):,} tables of this book have this first row and as many columns, and the AI didn't treat them the same way: {how}. Either can be appropriate. Compare them with the pages."
            )
    return out


def table_notes(x, it, by_obj, labels, alike=None):
    """#227: a table that looks like others the AI treated in another way, that may carry on the one before it, or that the AI read as printing no
    column names."""
    m = x.get('may_continue') or {}
    b = by_obj.get(m.get('obj')) or {}
    out = [alike[x['obj']]] if x.get('obj') in (alike or {}) else []
    if it.get('no_headers') is True:
        out.append('The AI found no column names in this table, so every cell is read as data.')
    if m:
        lab = labels.get(b.get('page'))
        where = (
            f' on PDF {b["page"]}' + (f' (printed {lab})' if lab and str(lab) != str(b['page']) else '')
            if b.get('page')
            else ''
        )
        out.append(
            f'It starts where the table{where} ends, with as many columns, and does not print the column names again. If it carries on that table, '
            'its cells have to be linked to those headers by hand.'
        )
    return out


def build_items(wo, digest, order=None, ro=None, contexts=None, printed=None):
    """order: the reading order's entries, for the move preview. ro: the whole reading order (reading_order()); with it,
    each finding no decision answers becomes a card (seen only), and each text rule's card lists what it hides.
    printed: label_says(), for the sentences that name another page; the page itself words the rest (page.html printedNo())."""
    N = digest['source']['pages']
    labels, by_obj, styles, figs, pfigs, words, sheet_of = _index(digest)
    cited = {**labels, **(printed or {})}
    doc = digest.get('document') or {}
    low = low_ppi(digest)
    names = block_names(digest)
    items = []

    def add(
        id_,
        key,
        kind,
        loc,
        ai,
        label,
        page=None,
        before=None,
        edit=None,
        field=None,
        options=None,
        pages=None,
        **context,
    ):
        if context.get('confidence') is None and isinstance(ai, dict):
            context['confidence'] = ai.get('confidence')  # any kind of decision can carry one
        context = {k: v for k, v in context.items() if v not in (None, '', [])}
        items.append(
            {
                'id': id_,
                'key': key,
                'kind': kind,
                'loc': loc,
                'field': field,
                'ai': ai,
                'before': before,
                'label': label,
                'page': page,
                'page_label': labels.get(page) if page else None,
                'pages': pages,
                'edit': edit,
                'options': options,
                'context': context,
                'priority': None,
                'images': [],
            }
        )

    def level_of(obj):
        x = by_obj.get(obj) or {}
        return x.get('level') or x.get('style')

    for i, it in enumerate(wo.get('retype') or []):
        x = by_obj.get(it.get('obj')) or {}
        add(
            f'retype:{it.get("obj")}',
            'retype',
            'Heading or tag change',
            ['retype', i],
            it.get('type'),
            x.get('text') or it.get('obj'),
            page=x.get('page'),
            before=level_of(it.get('obj')),
            edit='level',
            field='type',
            options=sorted(workorder_check.ALLOWED, key=lambda t: (not t.startswith('H'), t)),
            why=it.get('why'),
            confidence=it.get('confidence'),
            obj=it.get('obj'),
            notes=heading_notes(x, it.get('type')),
        )
    heads = collections.defaultdict(list)
    alike = alike_notes(wo, digest, cited)  # #227
    for h in digest.get('headings') or []:
        if h.get('running_head'):
            heads[h.get('style')].append(h.get('page'))
    for s, t in (wo.get('rolemap') or {}).items():
        st = styles.get(s) or {}
        pr = st.get('pages') or [None, None]
        add(
            f'rolemap:{s}',
            'rolemap',
            'Style mapping',
            ['rolemap', s],
            t,
            f'Every "{s}" element',
            page=pr[0],
            pages=pr,
            before=st.get('maps_to'),
            edit='level',
            options=LEVELS,
            count=st.get('count'),
            samples=(st.get('samples') or [])[:4],
            style=s,
            notes=[
                f'{len(heads[s]):,} of these {"looks like a running head" if len(heads[s]) == 1 else "look like running heads"} ({intakerows.spell(heads[s], labels)}).'
            ]
            if s in heads
            else [],
        )
    for i, it in enumerate(wo.get('actual_text') or []):
        x = by_obj.get(it.get('obj')) or {}
        add(
            f'actual_text:{it.get("obj")}',
            'actual_text',
            'Spoken text',
            ['actual_text', i],
            it.get('text'),
            x.get('text') or it.get('obj'),
            page=x.get('page'),
            before=x.get('text'),
            edit='text',
            field='text',
            why=it.get('why'),
            obj=it.get('obj'),
        )
    for i, it in enumerate(wo.get('merges') or []):
        add(
            f'merges:{i}',
            'merges',
            'Heading merge',
            ['merges', i],
            it,
            f'Merge "{it.get("style")}" into the {it.get("direction")} {"/".join(it.get("with") or [])}',
            why=it.get('why'),
        )
    for i, it in enumerate(wo.get('join') or []):
        line, head = by_obj.get(it.get('obj')) or {}, by_obj.get(it.get('into')) or {}
        add(
            f'join:{it.get("obj")}',
            'join',
            'Heading merge',
            ['join', i],
            it,
            line.get('text') or it.get('obj'),
            page=line.get('page') or head.get('page'),
            before=level_of(it.get('obj')),
            why=it.get('why'),
            confidence=it.get('confidence'),
            obj=it.get('obj'),
            into=head.get('text') or it.get('into'),
        )
    d = wo.get('document') or {}
    for k, v in d.items():
        add(
            f'document.{k}',
            'document',
            'Document',
            ['document', k],
            v,
            {
                'title': 'Title',
                'lang': 'Language',
                'display_doc_title': 'Title shown in the window',
                'remove_empty_acroform': 'Empty form definition',
            }.get(k, k),
            before=doc.get(k),
            edit={'title': 'text', 'lang': 'lang'}.get(k),
        )
    for i, it in enumerate(wo.get('alt') or []):
        f = figs.get(it.get('obj')) or {}
        add(
            f'alt:{it.get("obj")}',
            'alt',
            'Alt text',
            ['alt', i],
            it.get('alt'),
            f'Figure {it.get("obj")}',
            page=f.get('page'),
            before=f.get('alt'),
            edit='text',
            field='alt',
            figure=f.get('image'),
            area_pct=f.get('area_pct'),
            why=it.get('why'),
            confidence=it.get('confidence'),
            obj=it.get('obj'),
            low_ppi=low.get(it.get('obj')),
            notes=figure_notes(f),
        )
    for i, it in enumerate(wo.get('page_figures') or []):
        pf = pfigs.get(it.get('page')) or {}
        add(
            f'page_figures:{it.get("page")}',
            'page_figures',
            'Alt text',
            ['page_figures', i],
            it.get('alt'),
            f'Whole page {it.get("page")} as one figure',
            page=it.get('page'),
            edit='text',
            field='alt',
            figure=pf.get('image'),
            why=it.get('why'),
        )
    for i, it in enumerate(wo.get('tables') or []):
        x = by_obj.get(it.get('obj')) or {}
        add(
            f'tables:{it.get("obj")}',
            'tables',
            'Table rows and headers',
            ['tables', i],
            table_value(it),
            names.get(it.get('obj')) or f'Table {it.get("obj")}',
            page=x.get('page'),
            before={'header_cells': x.get('header_cells')},
            edit='table',
            first_rows=x.get('first_rows'),
            rows=x.get('rows'),
            cols=x.get('cols'),
            row_shapes=x.get('row_shapes'),
            notes=table_notes(x, it, by_obj, cited, alike),
            row_reading={k: it[k] for k in ('title_rows', 'note_rows', 'group_rows', 'repeat_rows') if it.get(k)},
            why=it.get('why'),
            obj=it.get('obj'),
        )
    for key in ('flatten', 'keep_lists'):
        for i, it in enumerate(wo.get(key) or []):
            x = by_obj.get(it.get('obj')) or {}
            add(
                f'{key}:{it.get("obj")}',
                key,
                'Lists and tables',
                [key, i],
                it,
                names.get(it.get('obj')) or f'{x.get("_from", "elements")[:-1].capitalize()} {it.get("obj")}',
                page=x.get('page'),
                first=x.get('first_items') or x.get('first_rows'),
                why=it.get('why'),
                notes=[alike[it['obj']]] if it.get('obj') in alike else [],
            )
    a = wo.get('artifacts') or {}
    for i, it in enumerate(a.get('elements') or []):
        f = figs.get(it.get('obj')) or {}
        add(
            f'artifacts.elements:{it.get("obj")}',
            'artifacts',
            'Decoration',
            ['artifacts', 'elements', i],
            it,
            f'Figure {it.get("obj")} as decoration' + (f' ({it["label"]})' if it.get('label') else ''),
            page=f.get('page'),
            figure=f.get('image'),
            notes=[*figure_notes(f), *([blankpics.NOTE] if it.get(blankpics.FOUND_BY) == blankpics.PIPELINE else [])],
        )
    for sub in ('text_rules', 'untagged'):
        for i, it in enumerate(a.get(sub) or []):
            pr = it.get('pages') or [None, None]
            add(
                f'artifacts.{sub}:{i}',
                'artifacts',
                'Decoration',
                ['artifacts', sub, i],
                it,
                it.get('label') or ('Text rule' if sub == 'text_rules' else 'Untagged content'),
                page=pr[0],
                pages=pr,
                regex=it.get('regex'),
                band=it.get('band'),
                where=it.get('where'),
                type=it.get('type'),
            )
    for i, it in enumerate(wo.get('ocr_words') or []):
        w = words.get(it.get('id')) or {}
        sheet, cell = sheet_of.get(it.get('id'), (None, None))
        add(
            f'ocr_words:{it.get("id")}',
            'ocr_words',
            'OCR words',
            ['ocr_words', i],
            it.get('reads'),
            f'OCR read "{it.get("text")}"',
            page=(w.get('pages') or [None])[0],
            before=it.get('text'),
            edit='text',
            field='reads',
            count=it.get('count') or w.get('count'),
            word=f'word/{it.get("id")}.png' if cell else None,
            sheet=None if cell else sheet,
            word_id=it.get('id'),
        )
    form_reads = {it.get('id'): it.get('reads') for it in wo.get('ocr_words') or []}
    for i, it in enumerate(
        wo.get('ocr_places') or []
    ):  # one place of a form, read otherwise than the form or not read at all
        if ocrwords.as_its_form(it, form_reads):  # the form's card decides it (follow_forms)
            continue
        sheet, cell = sheet_of.get(it['id'], (None, None))
        add(
            f'ocr_places:{it["id"]}',
            'ocr_places',
            'OCR words',
            ['ocr_places', i],
            it.get('reads'),
            f'OCR read "{it["text"]}" in this place',
            page=it['page'],
            before=it['text'],
            edit='text',
            field='reads',
            form_reads=form_reads.get(it['of']),
            unread=it.get('unread'),
            word=f'word/{it["id"]}.png' if cell else None,
            sheet=None if cell else sheet,
            word_id=it['id'],
        )
    for i, it in enumerate(wo.get('page_readings') or []):  # read_pages.py (#49): a whole page transcribed by the AI
        pg_ = it.get('page') if isinstance(it, dict) else None
        add(
            f'page_readings:{i}',
            'page_readings',
            'Page readings',
            ['page_readings', i],
            (it or {}).get('text'),
            f'AI reading of page {labels.get(pg_) or pg_}',
            page=pg_ if isinstance(pg_, int) else None,
            edit='text',
            field='text',
        )
    for i, it in enumerate(wo.get('deferrals') or []):
        ps = (
            [p for p in it.get('pages') or [] if isinstance(p, int) and not isinstance(p, bool)]
            if isinstance(it, dict)
            else []
        )
        pr = it.get('page_range') if isinstance(it, dict) else None
        if (
            isinstance(pr, list)
            and len(pr) == 2
            and all(isinstance(p, int) and not isinstance(p, bool) for p in pr)
            and pr[0] <= pr[1]
        ):
            ps = ps + pr
        add(
            f'deferrals:{i}',
            'deferrals',
            'Deferred by the AI',
            ['deferrals', i],
            it,
            (it or {}).get('what') or 'Deferral',
            page=min(ps) if ps else None,
            pages=[min(ps), max(ps)] if ps else None,
            why=(it or {}).get('why'),
        )
    mss = [
        (i, m) for i, m in enumerate(readorder.moves(wo)) if isinstance(m.get('pages'), list) and len(m['pages']) == 2
    ]
    pvs = chain_previews(order, [(m['pages'], m.get('before_page')) for _, m in mss], (ro or {}).get('removed_by'))
    dr = (ro or {}).get('dryrun') or {}
    trials = dr.get('section_moves') or ([dr['section_move']] if dr.get('section_move') else [])
    for k, ((i, ms), pv) in enumerate(zip(mss, pvs)):  # card ids: move_section, then move_section:1, :2
        (a, b), c = ms['pages'], ms.get('before_page')
        add(
            'move_section' if k == 0 else f'move_section:{k}',
            'move_section',
            'Reading order',
            ['move_section'] if isinstance(wo.get('move_section'), dict) else ['move_section', i],
            ms,
            f'Section on PDF {a}–{b} read before PDF {c}',
            page=a if isinstance(a, int) else None,
            pages=[a, b] if all(isinstance(x, int) for x in (a, b)) else None,
            edit='move',
            before_page=c,
            why=ms.get('why'),
            trial=trials[k] if k < len(trials) else None,
            move_number=k + 1 if len(mss) > 1 else None,
            **pv,
        )
    for i, o in enumerate(wo.get('move_to_document_start') or []):
        f = figs.get(o) or {}
        add(
            f'move_to_document_start:{i}',
            'move_to_document_start',
            'Reading order',
            ['move_to_document_start', i],
            o,
            f'{"Figure" if f else "Element"} {o} read first',
            page=f.get('page') or 1,
            figure=f.get('image'),
            area_pct=f.get('area_pct'),
        )
    for i, r in enumerate(wo.get('adopt_orphans') or []):
        ps = r.get('pages') if isinstance(r, dict) else None
        ps = ps if isinstance(ps, list) and len(ps) == 2 and all(isinstance(p, int) for p in ps) else None
        runs = [
            {
                'page': u['page'],
                'runs': [
                    x['text']
                    for x in u.get('runs') or []
                    if x.get('kind') == 'orphan' and (x.get('text') or '').strip()
                ],
                'count': u.get('orphan_runs'),
            }
            for u in (digest.get('unowned_content') or []) + (digest.get('unowned_not_shown') or [])
            if ps and ps[0] <= u.get('page', 0) <= ps[1] and u.get('orphan_runs')
        ]
        add(
            f'adopt_orphans:{i}',
            'adopt_orphans',
            'Reading order',
            ['adopt_orphans', i],
            r,
            (r or {}).get('label') or 'Orphan text',
            page=ps[0] if ps else None,
            pages=ps,
            orphans=runs[:6],
        )
    lp = wo.get('language_parts') or {}
    if langreq.has_forms(lp):  # #118: one row per word form a person decides (review 06, stage D)
        pages_of = collections.defaultdict(set)
        for pg_, _segs, fi_ in langreq.rows(lp):
            pages_of[fi_].add(pg_)
        clash = {
            i: c for c in langtag.code_conflicts(lp.get('forms')) for i in c['forms']
        }  # #227: codes their explanations contradict
        wrong = publisher_tags(lp.get('forms'))  # #227: English words the publisher tagged as another language
        rows = set(
            langreq.to_decide(lp.get('forms'))
        )  # Latin-script names and English words left untagged: listed, not decided,
        left = langtag.pidgin_left(
            lp.get('forms'), contexts, rows
        )  # unless the AI tagged nothing at all (then every form is a row)
        for i in sorted(rows) + sorted(
            left, key=lambda i: (not left[i]['clear'], i)
        ):  # #227 (291): then the optional Pidgin fold's, the clear ones first
            f = lp['forms'][i]
            ps = sorted(pages_of.get(i) or [])
            han_only = 'cjk:han_only' in (f.get('class') or [])
            bulk = bool(
                f.get('tag')
                and f.get('confidence') == 'high'
                and not han_only
                and f.get('group') != 'existing'
                and f.get('why') != 'varies'
                and i not in clash  # #227: never approved unseen with a page of others
                and not (str(f.get('lang')).split('-')[0] == 'hwc' and ocrwords.hawaiian_marks(f.get('form')))
            )  # 274: nor a word with Hawaiian marks as Pidgin
            rd = f.get('reading') if isinstance(f.get('reading'), dict) else None
            reading_bulk = (
                reading_match(f, rd) if han_only else False
            )  # #124: the printed reading names the row's language
            rule_bulk = rule_match(f)  # #132: the row the reading rule decided
            add(
                f'language:{f.get("key") or i}',
                'language_parts',
                'Languages',
                ['language_parts', 'forms', i],
                f.get('lang') if f.get('tag') else None,
                f.get('form') or '',
                page=ps[0] if ps else None,
                pages=[ps[0], ps[-1]] if ps else None,
                edit='lang',
                field='lang',
                lang_name=langtag.name(f.get('lang')) if f.get('tag') and f.get('lang') else None,
                group=f.get('group'),
                why=f.get('why'),
                evidence=f.get('evidence'),
                current=f.get('current'),
                carried=f.get('carried'),
                places=f.get('places'),
                page_list=ps[:30],
                form_key=f.get('key'),
                bulk=bulk or None,
                needs_person=bool(f.get('person')) or None,
                confidence=f.get('confidence'),
                guess=f.get('lang')
                if not f.get('tag') and f.get('lang')
                else None,  # an untagged answer's language (review 14, 2)
                rule=f.get('rule'),
                reading=rd,
                reading_bulk=reading_bulk or None,
                rule_bulk=rule_bulk or None,  # #123, #124, #132
                no_answer=f.get('no_answer'),  # #137: why there is no AI answer
                latin_list=f.get('latin_list') or None,
                latin_phrase=f.get('latin_phrase') or None,  # proposal 14: the dictionary marks
                code_conflict={k: clash[i][k] for k in ('lang', 'name', 'says', 'says_name', 'named', 'of')}
                if i in clash
                else None,  # #227
                publisher_tag=wrong.get(i),
                found_in=f.get('found_in'),
                corrected_pages=f.get('corrected_pages'),  # #215: only a correction holds it,
                snippet=f.get('snippet') if f.get('found_in') else None,  #   and the corrected words around it
                **(
                    {
                        'suggest': 'hwc',
                        'suggest_name': langtag.name('hwc'),
                        'pidgin_bulk': left[i]['clear'] or None,  # #227 (291): the AI's words,
                        'pidgin_why': langtag.PIDGIN_WHY.get(left[i]['why']),
                    }
                    if i in left
                    else {}
                ),
            )  #   a person's tag
    if wo.get('notes_for_reviewer'):
        refs = sorted(
            {int(m.group(1)) for m in PAGE_REF.finditer(wo['notes_for_reviewer']) if 1 <= int(m.group(1)) <= N}
        )
        add(
            'notes_for_reviewer',
            'notes_for_reviewer',
            'Deferred by the AI',
            ['notes_for_reviewer'],
            wo['notes_for_reviewer'],
            'Note to the reviewer from the AI',
            page=refs[0] if refs else None,
            page_refs=refs,
        )
    listed = {
        'retype',
        'headings_kept',
        'rolemap',
        'actual_text',
        'merges',
        'join',
        'document',
        'alt',
        'page_figures',
        'tables',
        'flatten',
        'keep_lists',
        'artifacts',
        'ocr_words',
        'ocr_places',
        'page_readings',
        'deferrals',
        'notes_for_reviewer',
        'schema',
        keeplines.KEY,
        morenumbers.KEY,
        latetext.KEY,
        *READING,
    } | workorder_check.META
    if langreq.has_forms(lp):
        listed.add('language_parts')
    if figures_card(ro):
        listed.add('fix_figure_order')  # the "Figures and Tables Moved" card is that decision
    for k, v in wo.items():
        if k not in listed:
            add(f'key:{k}', k, 'Reading order' if k in MOVES_CONTENT else 'Other decisions', [k], v, k)
    if ro:
        _order_findings(ro, add, items, wo)

    # priority groups: fixed rules, no model
    for it in items:
        k, b, ai = it['key'], it['before'], it['ai']
        if k == 'document' and it['id'] == 'document.title':
            it['priority'] = 1
        elif k in ('retype', 'rolemap') and ('H1' in (b, ai)) and b != ai:
            it['priority'] = 1
        elif k == 'rolemap':
            it['priority'] = 2
        elif k == 'join':
            it['priority'] = 3
        elif k == 'retype' and b != ai and (b in HEADING or ai in HEADING):
            it['priority'] = 3
        elif k == 'artifacts' and it['loc'][1] in ('text_rules', 'untagged'):
            it['priority'] = 4
        elif k in READING or k in MOVES_CONTENT or k == 'reading_order':
            it['priority'] = 5
        elif k == 'deferrals':
            p = it['pages']
            it['priority'] = 6 if p and (p[1] - p[0] + 1) <= N / 2 else 7
        elif k == 'notes_for_reviewer':
            it['priority'] = 6 if it['context'].get('page_refs') else 7
        elif k in ('ocr_words', 'ocr_places'):  # #224: each changes the spoken text everywhere the word is printed
            it['priority'] = 8
    return items


def order(items):
    """Priority items by group, then page (style mappings: most elements first; misread words: the most frequent first)."""

    def key(it):
        g = it['priority']
        return (
            g,
            -(it['context'].get('count') or 0) if g in MOST_FIRST else 0,
            it['page'] if it['page'] is not None else 10**9,
        )

    return sorted([it for it in items if it['priority']], key=key)


def page_images(it, N):
    """Page images to show beside an item or an addable target: its page, and the pages either side of a heading decision."""
    ps = [it['page']] if it['page'] else []
    if it['page'] and (it.get('priority') in (1, 3) or it['key'] == 'retype'):
        ps = [it['page'] - 1, it['page'], it['page'] + 1]
    if it['key'] == 'notes_for_reviewer':
        ps = it['context'].get('page_refs', [])[:6]
    if it['key'] == 'reading_order':
        ps = it['context'].get('show_pages', [])[:6]
    if it['key'] in READING and it.get('pages'):
        c = it['context'].get('before_page')
        ps = sorted(set(it['pages'] + ([c - 1, c] if it['key'] == 'move_section' and isinstance(c, int) else [])))[:6]
    return [f'review_pages/page_{p:03d}.png' for p in ps if 1 <= p <= N]


# ------------------------------------------------------------------ reading order
def reading_order(digest, fulltext=None, wo=None):
    """The original's reading order for the page's list: {entries, flagged, flat, detail}. From fulltext.json when the audit
    wrote it there (every container, with what move_section needs), else from the digest's lines (runs audited before
    that: sections only, and no move preview). flat: fewer than two containers, so there is no order to show. page_jumps:
    the original's pages whose text jumps back up a column (the 1.3.2 page check; None for older runs). read_across: its
    pages in columns that are read across them (the same; None for older runs). late: small entries
    read well after their page (readorder.read_late). The work order takes care of some flagged and late entries:
      - every run matched by one of its text rules (one rule, or several together, as a running head's page number and
        its title): hidden_by_rules ([{id, label}]: those rules, by card id), run_rules (each run's rule ids, so the page
        can tell which rejections bring the entry back) and hidden_by (the first rule's label);
      - else made only of its captions style (and figures): captions tie it to its figure, so it is read with the figure
        (tied_by: {id: the captions card, label}). Needs the entry's kid_styles, from audits since they were recorded;
      - else flagged only because of siblings the text rules remove (a stray block read after the book's last section):
        once those are gone it is read in its place (cleared_by: each removed sibling's run_rules).
    removed: the indexes of the entries the text rules remove whole (any entry, flagged or not); removed_by: the same, as
    {entry id: [rule labels]}, for the move preview."""
    es = (fulltext or {}).get('reading_order')
    detail = es is not None
    if es is None:
        es = readorder.parse_lines(digest.get('reading_order'))
    fl = readorder.out_of_order(es)
    late = readorder.read_late(es, [x['i'] for x in fl])
    trs = ((wo or {}).get('artifacts') or {}).get('text_rules') or []
    labels = {
        f'artifacts.text_rules:{i}': (r.get('label') if isinstance(r, dict) else None) or 'text rule'
        for i, r in enumerate(trs)
    }
    cap = ((wo or {}).get('captions') or {}).get('style') if isinstance((wo or {}).get('captions'), dict) else None
    per = {i: run_rules(e, wo) for i, e in enumerate(es) if wo}
    removed = {i for i, p in per.items() if whole(p)}
    still = {
        x['i'] for x in readorder.out_of_order([dict(e, skip=True) if i in removed else e for i, e in enumerate(es)])
    }
    for x in fl + late:
        e = es[x['i']]
        if x['i'] in removed:
            ids = list(dict.fromkeys(i for p in per[x['i']] for i in p))
            x.update(
                run_rules=per[x['i']],
                hidden_by_rules=[{'id': i, 'label': labels[i]} for i in ids],
                hidden_by=labels[ids[0]],
            )
        elif cap and e.get('kid_styles') and set(e['kid_styles']) <= {cap, 'Figure'}:
            x['tied_by'] = {'id': 'key:captions', 'label': f'captions (style “{cap}”) tied to their figures'}
        elif x in fl and x['i'] not in still:  # the removed siblings that put it out of place: read before it but
            i, f0 = x['i'], e['first']  # printed after it, or read after it but printed before it
            x['cleared_by'] = [
                per[j]
                for j in sorted(removed)
                if es[j].get('parent') == e.get('parent')
                and es[j].get('first') is not None
                and ((j < i and es[j]['first'] > f0) or (j > i and es[j]['first'] < f0))
            ]
    removed_by = {es[i]['id']: list(dict.fromkeys(labels[r] for p in per[i] for r in p)) for i in sorted(removed)}
    return {
        'entries': es,
        'flagged': fl,
        'late': late,
        'removed': sorted(removed),
        'removed_by': removed_by,
        'flat': len(es) < 2,
        'detail': detail,
        'page_jumps': (fulltext or {}).get('page_jumps'),
        'read_across': (fulltext or {}).get('read_across'),
    }


def reading_order_for(audit_dir, digest, wo):
    """reading_order() from an audit folder's fulltext.json (when there is one), with the review's trial run of the
    executor (dryrun.json, when there is one) as dryrun, without the key it was saved with (the page has no use for it)."""
    ro = reading_order(digest, load(os.path.join(audit_dir, 'fulltext.json')), wo)
    dr = load(os.path.join(audit_dir, 'dryrun.json'))
    ro['dryrun'] = (
        {k: v for k, v in dr.items() if k not in ('key', 'made', 'page_readings')} if isinstance(dr, dict) else dr
    )  # page_readings: the OCR Text section has it
    return ro


TREE_STALE_MARK = (
    'TREE INDEX STALE:'  # apply.py's check mode (APPLY_TREE_CHECK=1) prints it when its kept tag-tree index is wrong
)


class TreeIndexStale(RuntimeError):
    """apply.py stopped in its check mode (#93 Part 3, C2). Not an OSError, ValueError or SubprocessError, so dry_run() and
    the draft don't turn it into a soft "the trial run stopped": in tests it fails loudly (review 12 M3). One place does
    catch it: the draft's build thread in review/server.py (its `except Exception`, about line 427) reports a stop there as a
    failed draft ("The draft could not be built (TreeIndexStale)."). The stop is still written to APPLY_TREE_STALE_LOG, and
    tests/conftest.py fails the test and, at the end, the whole session on any line in it: that log is the backstop
    (review 14 L3)."""


def run_apply(pdf, wo, out, timeout=1800, env=None, low=False, on_start=None, trial=None, role=None):
    """apply.py on pdf with the work order wo (a dict, written beside out), into out. Returns (exit code, out's log, or
    None when it wrote none). low: at a lower priority (nice 10, where there is nice), so the review page stays quick
    while it runs. on_start(process): the caller keeps the process, to stop it. A run past timeout is killed, and
    subprocess.TimeoutExpired raised. trial: 'moves' or 'lang' (#220, dry_run() only): apply.py stops once the trial's
    result is final, writes its log and no PDF. role: what pdf is to its run (lib/inputrole.py, #223 H2): the trial run and
    the draft pass it as the run's own apply does, so the leftover-text step runs in them exactly when it runs there."""
    path = os.path.join(os.path.dirname(out), 'workorder.json')
    save(path, wo)
    cmd = (
        [sys.executable, os.path.join(HERE, 'apply.py'), pdf, path, out]
        + ([f'--trial={trial}'] if trial else [])
        + ([f'--role={role}'] if role else [])
    )
    if low and shutil.which('nice'):
        cmd = ['nice', '-n', '10'] + cmd
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    if on_start:
        on_start(p)
    try:
        so, se = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        raise
    if (env if env is not None else os.environ).get('APPLY_TREE_CHECK') == '1' and TREE_STALE_MARK in (so or '') + (
        se or ''
    ):
        raise TreeIndexStale(next(l for l in ((so or '') + '\n' + (se or '')).splitlines() if TREE_STALE_MARK in l))
    return p.returncode, load(out + '.log.json')


TREE_CHECK_ENV = (
    'APPLY_TREE_CHECK',
    'APPLY_TREE_STALE_LOG',
    'APPLY_TEST_LOSE_ENTRY',
    'APPLY_FAIL_LANG_PAGE',
    'APPLY_TEST_PIXEL_FAIL_RUN',
    'APPLY_TEST_PIXEL_FAIL_PAGE',
    'APPLY_TEST_CUT_FAIL',
    'APPLY_TEST_TEXT_FAIL_RUN',
    'APPLY_TEST_PAIR_FAIL',
    'APPLY_TEST_HYPHEN_FAIL_PAGE',
    'APPLY_TEST_PAIR_WITH_LANG',
)  # set by the tests only, never in production (#93 C2; #118 review 06 M6, review 08 L1; #150 H3)
DRYRUN_ENV = (
    'APPLY_DRAFT',
    'APPLY_CJK_CHECKED',
    'APPLY_OCR_CORRECTIONS',
    'ALLOW_PDF20',
    'LANG_FINDER_RULES',
    'APPLY_HYPHENS',
    'APPLY_SPLITWORDS',
    'APPLY_BACKMATTER',
    'APPLY_BACKMATTER_REBUILD',
    'APPLY_CONTENTS',
    'APPLY_CONTENTS_HEADS',
    'APPLY_MORE_HEADS',
    'APPLY_MORE_NUMBERS',
    'APPLY_NOTE_LINES',
    'APPLY_CHAPTER_NOTES',
    'APPLY_NOTES_REACH',
) + TREE_CHECK_ENV  # every variable apply.py and lib/ read (a test keeps this list whole)
DRYRUN_PKGS = ('pikepdf', 'pdfplumber', 'pypdfium2', 'pillow', 'fonttools')  # as apply.py's _versions()


def dryrun_code():
    """The files whose code makes the trial run's result: apply.py, every lib/*.py, and this module's dry_run,
    section_moves, trial_order and trial_result. More than strictly needed, on purpose: too much costs a trial run, too little a wrong preview."""
    return [os.path.join(HERE, 'apply.py')] + sorted(
        os.path.join(HERE, 'lib', n) for n in os.listdir(os.path.join(HERE, 'lib')) if n.endswith('.py')
    )


def dryrun_key(pdf, wo):
    """What a trial run's result depends on: the PDF, the order given to apply.py, the code, the Python and packages it runs
    with, Tesseract (apply.py's digit check), the variables it reads, and the scanned pages whose OCR text a person asked for: apply.py puts it back before it
    reads the PDF (lib/prepinput.py), and takes the decisions from the intake.json beside it, as here. Only what it uses: a page kept as a picture, or the
    name and the day of a decision, change nothing there. A saved result is reused only while all match."""
    import hashlib, inspect
    from importlib.metadata import version

    h = hashlib.sha256()
    for f in dryrun_code():
        h.update(os.path.basename(f).encode() + b'\0')
        h.update(open(f, 'rb').read())
        h.update(b'\0')
    for f in (dry_run, section_moves, trial_order, trial_result):
        h.update(inspect.getsource(f).encode())  # #93: the result's builders
    vs = {
        'python': sys.version.split()[0],
        'executable': os.path.realpath(sys.executable),
    }  # round 36: the interpreter itself, so
    # .venv/bin/python and .venv/bin/python3 (one interpreter, two names) match and a kept result is reused either way
    for pkg in DRYRUN_PKGS:
        try:
            vs[pkg] = version(pkg)
        except Exception:
            vs[pkg] = 'not installed'
    try:
        r = subprocess.run(['tesseract', '--version'], capture_output=True, text=True, timeout=30)
        vs['tesseract'] = ((r.stdout or r.stderr).splitlines() or ['no version given'])[0]
    except (OSError, subprocess.SubprocessError):
        vs['tesseract'] = 'not installed'
    asked = {
        str(p): [d.get('picture'), d.get('heading')]
        for p, d in sorted(prepinput.chosen(keptscans._record(pdf)).items())
    }
    return {
        'pdf_sha256': sha256_file(pdf),
        'workorder_sha256': sha_json(wo),
        'no_text_pages': asked,
        'code_sha256': h.hexdigest(),
        'versions': vs,
        'env': {k: os.environ.get(k) for k in DRYRUN_ENV},
    }


def sha_json(obj):
    import hashlib

    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def dry_run(R, pdf):
    """A trial run of apply.py with the AI's order (R/workorder.ai.json) on a temporary copy, for what the executor does on
    its own: the figures fix_figure_order moves back to their page (worked out with it on, even when the AI turned it off,
    so the card can show what turning it on or off changes); and what became of each of the AI's section moves
    (section_moves: [{made: where apply.py put it} or {refused: why}], in order; section_move: the first, or None when
    there is none). No model, nothing kept but the result: {figure_moves: [{page, label, was_after_page, now_after_page}],
    section_moves, section_move, seconds, key, made}, or {figure_moves: None, why}.
    The result saved in R/_audit/dryrun.json is returned as it is when its key (dryrun_key) still matches: nothing it
    depends on has changed. It is a trial run's, or (#93) the run's own apply's, kept by keep_trial(). A result that failed or was skipped has no key, so it is never reused (issue #52).
    REVIEW_DRYRUN=off skips it; REVIEW_DRYRUN=fresh runs it even when a saved result matches."""
    if os.environ.get('REVIEW_DRYRUN') == 'off':
        return {'figure_moves': None, 'why': 'skipped: REVIEW_DRYRUN=off'}
    from lib import langtrial

    t, tmp = time.time(), None
    try:
        ai = load(os.path.join(R, 'workorder.ai.json'))
        wo = trial_order(ai)
        has_result = any(
            os.path.isfile(os.path.join(d, 'record.json'))
            for d in (R, os.path.dirname(os.path.normpath(R)), os.path.dirname(os.path.dirname(os.path.normpath(R))))
        )
        need_lang = langtrial.has_forms(ai) and not has_result
        try:
            key = dryrun_key(pdf, wo)
        except OSError:
            key = None  # e.g. the PDF is gone: run as before (apply.py says why), keep no key
        try:
            old = load(os.path.join(R, '_audit', 'dryrun.json'))
        except ValueError:
            old = None  # a cut-short or hand-edited file: run it again
        if (
            key
            and os.environ.get('REVIEW_DRYRUN') != 'fresh'
            and isinstance(old, dict)
            and old.get('key') == key
            and isinstance(old.get('figure_moves'), list)
            and (not need_lang or langtrial.valid(R, pdf, ai))
        ):
            print(
                f'  figure moves and section moves: the apply.py result made {old.get("made") or "earlier"} is reused '
                '(nothing it depends on has changed)',
                flush=True,
            )
            return old
        print(
            '  working out the figure moves and the section move: a trial run of apply.py on a copy (no model)…',
            flush=True,
        )
        tmp = tempfile.mkdtemp(prefix='dryrun-')
        run_wo, trial_lp = langtrial.trial_workorder(ai, wo) if need_lang else (wo, None)
        # #220: apply.py stops once what this result reads is final: after the figure step, or, with the language trial,
        # once the language step's entry is final (before fix_backmatter). A failure past that point shows at "Finish
        # review" (docs/options.md). The choice stays here, in a function dryrun_key() hashes.
        from lib import inputrole

        role = inputrole.of_run(R, pdf)  # #223: as the run's own apply has it; the key's pdf sha fixes it
        code, log = run_apply(
            pdf, run_wo, os.path.join(tmp, 'out.pdf'), trial='lang' if trial_lp is not None else 'moves', role=role
        )
        if code != 0 or log is None:
            return {'figure_moves': None, 'why': f'the trial run of apply.py stopped (exit {code})'}
        res = trial_result(log, round(time.time() - t, 1), key)
        if trial_lp is not None:
            langtrial.save_trial(R, pdf, ai, trial_lp, log, res['seconds'])
        print(f'  figure moves: {len(res["figure_moves"])} ({res["seconds"]}s)', flush=True)
        return res
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {'figure_moves': None, 'why': f'the trial run of apply.py could not run ({type(e).__name__})'}
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def trial_order(ai):
    """The order the trial run gives apply.py: the AI's own, with the figure step on even when the AI turned it off (the
    card shows what turning it on or off changes). Its source is part of dryrun_key()."""
    return {k: v for k, v in (ai or {}).items() if not (k == 'fix_figure_order' and v is False)}


def trial_result(log, seconds, key):
    """The saved result of a trial run, from an apply.py log: one builder for dry_run() and keep_trial() (review 02 M2), so a
    kept result has exactly a trial run's form. Its source is part of dryrun_key()."""
    sm = section_moves(log)
    return {
        'figure_moves': log.get('figure_moves') or [],
        'figures_named': True,  # #227: this trial names every figure it moves (figure_review)
        'seconds': seconds,
        'section_moves': sm,
        'section_move': sm[0] if sm else None,
        # #227: the OCR words the AI's page readings replace, for the review page's list before an approval (review/ocr.py replaced_list)
        'page_readings': [x for x in log.get('page_readings') or [] if isinstance(x, dict) and x.get('kind') == 'cjk'],
        'hidden_odd': log.get('hidden_odd')
        or [],  # #227: hidden lines that may be part of the text, for lib/keeplines.py
        'hidden_lines': log.get(
            'hidden_lines'
        ),  # #227 (296): every line that a rule hides, None when the run didn't get that far
        'page_numbers': log.get('page_numbers')
        or {},  # #227: the page numbers a rule missed and the book confirms, for lib/morenumbers.py
        latetext.LOG: log.get(latetext.LOG)
        or [],  # #227: text read far after its page, with the places a person can choose, for lib/latetext.py
        **(
            {'label_says': log['label_says']} if log.get('label_says') else {}
        ),  # pages whose label isn't the number they print, for the review page's words
        **(
            {'key': key, 'made': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}
            if key
            else {}
        ),
    }


def save_key(pdf, wo_path, out):
    """run_api.sh, just before its apply (#93): the trial-run key of the order it is about to apply, for keep_trial() to
    check after the apply. Never fails the run: any error prints one plain line, and nothing is kept for that run."""
    try:
        if os.path.exists(out):
            os.remove(out)
        save(out, dryrun_key(pdf, trial_order(load(wo_path))))
    except Exception as e:
        print(
            f'note: the figure moves of this apply will not be kept for a later review ({type(e).__name__})', flush=True
        )


KEEP_WORDS = 'figure moves and section moves'


def keep_trial(R, A, pdf_name, inp, from_record=False):
    """#93 Part 2: a run that applied the AI's own order keeps its apply's figure and section moves as the trial run's
    result (A/dryrun.json, in dry_run()'s form, under the key run_api.sh worked out before the apply), so the first
    "Review again" reuses them through dry_run()'s check instead of running apply.py again. The apply and the trial run are
    the same apply.py on the same PDF and order, so they find the same moves. Nothing is kept, and the line says why, when
    any of these holds: A is not the run's own _audit (a re-apply's report runs with reviews/_audit: review 02 M3); a
    reviewed run or a re-apply (another order was applied); the AI turned the figure step off (the key leaves that out on
    purpose: the trial run has it on); no key from before the apply, or no apply log; anything the key covers changed
    during the run; the order Review again will rebuild from the record is not the one applied. Returns the job log's line
    (never "refused: " or "done: ", which the app reads as a job's outcome)."""
    no = lambda why: f'{KEEP_WORDS} not kept for a later review: {why}'
    if os.path.abspath(A) != os.path.abspath(os.path.join(R, '_audit')):
        return no("not the run's own audit folder")
    if from_record or os.path.exists(os.path.join(R, 'review_session.json')):
        return no('a re-apply')
    if os.path.exists(os.path.join(R, 'review.json')):
        return no('the order applied was reviewed')
    kp = os.path.join(A, 'dryrun.key.json')
    try:
        before, wo, log = (
            load(kp),
            load(os.path.join(R, 'workorder.json')),
            load(os.path.join(R, pdf_name + '.log.json')),
        )
        rec = load(os.path.join(R, 'record.json'))
    except ValueError:
        return no('a file could not be read')
    if not isinstance(before, dict):
        return no('no key from before the apply')
    if not isinstance(wo, dict) or not isinstance(log, dict) or not isinstance(rec, dict):
        return no('no work order, apply log or record')
    if wo.get('fix_figure_order') is False or log.get('figure_order_off'):
        return no('the AI turned the figure step off for this book')
    if log.get('figure_moves') is not None and not isinstance(log.get('figure_moves'), list):
        return no('the apply log has no figure moves')
    key = dryrun_key(inp, trial_order(wo))
    if key != before:
        return no('something the trial run depends on changed during the run')
    from review import sessions as RS

    ai = RS.ai_order(rec)
    if ai is None or sha_json(trial_order(ai)) != key['workorder_sha256']:
        return no("the record's order is not the one applied")
    t = load(os.path.join(R, 'timing.json')) or {}
    res = trial_result(log, t.get('4/5 apply (no model)'), key)
    save(os.path.join(A, 'dryrun.json'), res)
    n, m = len(res['figure_moves']), len(res['section_moves'])
    return f'{KEEP_WORDS} kept for a later review ({n} figure move{"" if n == 1 else "s"}, {m} section move{"" if m == 1 else "s"})'


def section_moves(log):
    """What became of each section move in an apply.py log, in order: [{made: where it went} or {refused: why, in plain words}]."""
    whys = [x.get('why') for x in log.get('rejected') or [] if isinstance(x, dict) and x.get('op') == 'move_section']
    return [
        {'made': m} if m else {'refused': plainwhy.refused(whys.pop(0) if whys else None)}
        for m in log.get('section_moves') or []
    ]


def sha256_file(path):
    import hashlib

    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def draft_pdf(
    R: str,
    pdf: str | None,
    ai_wo: dict[str, Any],
    wo: dict[str, Any],
    out: str,
    items: list | None = None,
    decisions: dict | None = None,
    additions: dict | None = None,
    on_start: Any = None,
    corrections: str | None = None,
    checked: Any = (),
    figures: dict | None = None,
    restored: list[dict] | None = None,
) -> dict[str, Any]:
    """The review page's Build a draft PDF: wo (the draft's order, as /save builds it) through the same check Finish uses,
    then apply.py into out, marked as a draft (APPLY_DRAFT=1). Nothing in R is written. Returns {dropped (how many entries
    the check left out: the page lists them from problems(), worded as on the cards), moves ([{card, made | refused}], in
    the executor's order), rejected (apply.py's other refusals), failed, corrections ([{page, reason}]: the corrections of the
    OCR text it could not attach, #224), held ({page: fingerprint} of those in it), whole (the pages whose approved whole-page reading is in it),
    seconds, bytes}. Raises ValueError, in the page's words, when it cannot be built; out is then removed.
    corrections: the run's _intake/intake.json, whose corrections of the OCR text (#210) the draft carries as Finish would.
    checked: the approved AI readings of draft pages (review/ocr.py cjk_checked), likewise (#227). figures: figure_review()'s answer.
    restored: the choices for the lines that intake left hidden (restorelines.draft())."""
    t = time.time()
    want = (ai_wo.get('source') or {}).get('sha256')
    if not os.path.isfile(pdf or ''):
        raise ValueError("The book's PDF is no longer where the review started, so a draft cannot be built.")
    if want and sha256_file(pdf) != want:
        raise ValueError("The book's PDF has changed since the review started, so a draft cannot be built.")
    wo = copy.deepcopy(wo)
    dropped = check(R, wo)
    if figures:
        wo['figure_review'] = figures
    if restored:
        wo[restorelines.KEY] = restored
    for f in (out, out + '.log.json'):
        if os.path.exists(f):
            os.remove(f)
    try:
        from lib import inputrole

        code, log = run_apply(
            pdf,
            wo,
            out,
            role=inputrole.of_run(R, pdf),
            env={
                **os.environ,
                'APPLY_DRAFT': '1',
                'APPLY_CJK_CHECKED': ','.join(checked),
                **({'APPLY_OCR_CORRECTIONS': corrections} if corrections else {}),
            },
            low=True,
            on_start=on_start,
        )
    except (OSError, subprocess.SubprocessError) as e:
        code, log = None, None
        err = type(e).__name__
    else:
        err = None
    if code != 0 or log is None or not os.path.isfile(out):
        for f in (out, out + '.log.json'):
            if os.path.exists(f):
                os.remove(f)
        if code is not None and code < 0:
            raise ValueError('The draft was stopped before it was built.')
        raise ValueError(
            'The draft could not be built' + (f' ({err}).' if err else f' (the pipeline stopped, exit {code}).')
        )
    # each move apply.py was given, back to its card: the reviewed moves in the executor's order, as the check left them
    specs = move_specs(items, decisions or {}, additions)
    moves = []
    for m, r in zip(readorder.moves(wo), section_moves(log)):
        key = ([_int(p) for p in m.get('pages') or []], _int(m.get('before_page')))
        hit = next((x for x in specs if (x[1], x[2]) == key), None)
        if hit:
            specs.remove(hit)
        moves.append({'card': hit[0] if hit else None, **r})
    rejected = [x for x in log.get('rejected') or [] if isinstance(x, dict) and x.get('op') != 'move_section']
    left = [
        {'page': x.get('page'), 'reason': x.get('reason'), 'word': x.get('word')}
        for x in (log.get('ocr_corrections') or {}).get('pages') or []
        if not x.get('attached')
    ]
    whole = [x.get('page') for x in log.get('page_readings') or [] if isinstance(x, dict) and x.get('checked_draft')]
    return {
        'dropped': len(dropped),
        'moves': moves,
        'rejected': rejected,
        'failed': log.get('failed') or [],
        'corrections': left,
        'held': {
            x['page']: x.get('text_sha256')
            for x in (log.get('ocr_corrections') or {}).get('pages') or []
            if x.get('attached')
        },
        'whole': whole,
        'seconds': round(time.time() - t, 1),
        'bytes': os.path.getsize(out),
    }


def run_rules(e, wo):
    """For each run of this one-page entry, the text rules that would mark it as decoration, as apply.py matches it (the
    whole run, the pattern as written or with its spaces optional): [[card id, …], …]. [] when the audit kept no runs."""
    runs = [t.strip() for t in e.get('runs') or [] if t.strip()]
    if not runs:
        return []
    rules = []
    for i, r in enumerate(((wo or {}).get('artifacts') or {}).get('text_rules') or []):
        ps = r.get('pages') if isinstance(r, dict) else None
        if not (isinstance(ps, list) and len(ps) > 1 and e['first'] in workorder_check.pages_named(ps)):
            continue
        try:
            rules.append(
                (f'artifacts.text_rules:{i}', gaptext.rule_patterns(r.get('regex', '.*')), r.get('regex', '.*'))
            )
        except re.error:
            continue
    hits = [
        [rid for rid, rx, _ in rules if any(x.fullmatch(t) or x.fullmatch(re.sub(r'\s+', ' ', t)) for x in rx)]
        for t in runs
    ]
    for (
        rid,
        _,
        rx,
    ) in rules:  # a title in several runs that the rule's exclusion leaves out as a whole (apply.py left_out())
        own = [t for t, ids in zip(runs, hits) if rid in ids]
        if len(own) > 1 and gaptext.excluded(rx, [' '.join(own)]):
            hits = [[i for i in ids if i != rid] for ids in hits]
    return hits


def whole(p):
    """True when the text rules match every run of an entry (run_rules' result): apply.py removes it whole."""
    return bool(p) and all(p)


def removed_ids(entries, wo):
    """The entries the work order's text rules remove whole, as apply.py's artifacts step does before the section move:
    {entry id: [rule labels]}."""
    trs = ((wo or {}).get('artifacts') or {}).get('text_rules') or []
    labels = {
        f'artifacts.text_rules:{i}': (r.get('label') if isinstance(r, dict) else None) or 'text rule'
        for i, r in enumerate(trs)
    }
    out = {}
    for e in entries or []:
        p = run_rules(e, wo) if trs else []
        if whole(p):
            out[e['id']] = list(dict.fromkeys(labels[i] for ids in p for i in ids))
    return out


def after_rules(order, removed):
    """A copy of the order as the section move finds it in apply.py: each entry the text rules remove (and everything
    under it) holds no pages, and is no longer a first page of its parent's. Marked removed."""
    out, dead = [], set()
    for e in order:
        if e['id'] in removed or e.get('parent') in dead:
            dead.add(e['id'])
    gone = {}
    for e in order:
        if e['id'] in dead and e.get('parent') not in dead and e.get('first') is not None:
            gone.setdefault(e.get('parent'), []).append(e['first'])
    for e in order:
        if e['id'] in dead:
            out.append(dict(e, first=None, last=None, skip=True, removed=True, firsts=[]))
            continue
        fs = list(e.get('firsts') or [])
        for p in gone.get(e['id'], []):
            if p in fs:
                fs.remove(p)
        out.append(dict(e, firsts=fs) if e['id'] in gone else e)
    return out


def _order_findings(ro, add, items, wo=None):
    """The reading order's findings as cards (seen only, with a note: nothing is applied), for what no decision answers: a
    section read away from its printed place that the work order does not take care of, each page whose text jumps back up
    a column, and one card for the small sections read late. Findings the work order takes care of are listed on the
    cards that do it instead: each text rule's (hides) and the captions decision's (ties)."""
    es = ro.get('entries') or []

    def short(e):
        return str(e.get('text') or '').strip()[:60] or None

    def settled(x):
        return x.get('hidden_by_rules') or x.get('tied_by') or x.get('cleared_by')

    by = {}
    for kind, xs in (('away', ro.get('flagged') or []), ('late', ro.get('late') or [])):
        for x in xs:
            row = {'page': x['first'], 'text': short(es[x['i']]), 'late': kind == 'late'}
            for r in x.get('hidden_by_rules') or []:
                by.setdefault(r['id'], []).append(row)
            for r in {i for p in x.get('cleared_by') or [] for ids in p for i in ids}:
                by.setdefault(r, []).append(dict(row, cleared=True))
            if x.get('tied_by'):
                by.setdefault(x['tied_by']['id'], []).append(row)
    for it in items:
        if it['id'] in by:
            it['context']['ties' if it['key'] == 'captions' else 'hides'] = by[it['id']]
    for x in ro.get('flagged') or []:
        if settled(x):
            continue
        e = es[x['i']]
        add(
            f'reading_order:away:{e["id"]}',
            'reading_order',
            'Reading order check',
            None,
            {
                'finding': 'away',
                'entry': e['id'],
                'pages': [x['first'], x['last']],
                'prev': x.get('prev'),
                'next': x.get('next'),
                **({'after': x['after']} if 'after' in x else {}),
            },
            f'{e.get("style") or "Section"} on PDF {x["first"]}' + (f': “{short(e)}”' if short(e) else ''),
            page=x['first'],
            pages=[x['first'], x['last']],
            style=e.get('style'),
            text=short(e),
            prev=x.get('prev'),
            next=x.get('next'),
            show_pages=sorted({x['first'], x.get('prev'), x.get('after')} - {None}),
        )
    for j in ro.get('page_jumps') or []:
        add(
            f'reading_order:jump:{j["page"]}',
            'reading_order',
            'Reading order check',
            None,
            {'finding': 'jump', 'page': j['page'], 'jumps_up': j['jumps_up']},
            f'Text on PDF {j["page"]} jumps back up the page',
            page=j['page'],
            jumps_up=j['jumps_up'],
            show_pages=[j['page']],
        )
    ps = sorted(
        x['page'] for x in ro.get('read_across') or []
    )  # one card for all: the finding and the answer are the same on each
    if ps:
        add(
            'reading_order:across',
            'reading_order',
            'Reading order check',
            None,
            {'finding': 'across', 'count': len(ps), 'pages': ps},
            f'{len(ps)} page{"" if len(ps) == 1 else "s"} read across the columns',
            page=ps[0],
            pages=[ps[0], ps[-1]],
            show_pages=ps[:3],
        )
    if figures_card(ro):  # the figures fix_figure_order moves: also its decision
        dr = ro['dryrun']
        fm = dr.get('figure_moves')
        if figure_rows(fm):
            fm = sorted(
                fm, key=lambda m: m['page']
            )  # a caption or note is moved after the figures: beside its figure here
        ps = sorted({m['page'] for m in fm or [] if isinstance(m.get('page'), int)})
        add(
            'reading_order:figures',
            'reading_order',
            'Reading order check',
            None,
            {'finding': 'figures', 'count': len(fm) if fm is not None else None, 'pages': ps},
            'Figures and Tables Moved' + (' (not worked out)' if fm is None else ''),
            page=ps[0] if ps else None,
            pages=[ps[0], ps[-1]] if ps else None,
            count_moves=len(fm) if fm is not None else None,
            moves=fm or [],
            not_worked_out=dr.get('why'),
            show_pages=[] if figure_rows(fm) else ps[:3],  # each row has its own picture
            ai_off=(wo or {}).get('fix_figure_order') is False,
        )
    alls = ro.get('late') or []
    late = [x for x in alls if not settled(x)]
    if late:
        add(
            'reading_order:late',
            'reading_order',
            'Reading order check',
            None,
            {'finding': 'late', 'count': len(late), 'pages': [x['first'] for x in late]},
            f'{len(late)} small section{"" if len(late) == 1 else "s"} read late',
            page=late[0]['first'],
            pages=[min(x['first'] for x in late), max(x['first'] for x in late)],
            count_late=len(late),
            removed=sum(1 for x in alls if x.get('hidden_by_rules')),
            tied=sum(1 for x in alls if x.get('tied_by')),
            late=[{'page': x['first'], 'after': x['after'], 'text': short(es[x['i']])} for x in late[:LATE_LISTED]],
        )


def figure_rows(moves):
    """#227: whether each figure on the card can be chosen on its own: every move names its tag (a trial run before 2026-12 names none)."""
    return bool(moves) and all(isinstance(m, dict) and m.get('obj') for m in moves)


def figures_that_stay(it, d):
    """#227: the figures and tables (rows of context.moves) a choice on the "Figures and Tables Moved" card leaves where they are read now
    (`stay`: their tags); None for a choice about all of them at once, as every choice was before each had a row."""
    ms = it['context'].get('moves') or []
    st = (d or {}).get('stay')
    if not isinstance(st, list) or (d or {}).get('status') not in ('approved', 'rejected') or not figure_rows(ms):
        return None
    return [m for m in ms if m['obj'] in st]


def decide_figures(wo, it, d, by, session):
    """The card's choice in the work order: fix_figure_order (on unless false) and figures_stay, the ones a person leaves with that person's name."""
    c = it['context']
    stay = figures_that_stay(it, d)
    if stay is None:  # reject flips the AI's choice for the whole step
        if (d or {}).get('status') == 'rejected':
            if c.get('ai_off'):
                wo.pop('fix_figure_order', None)
            else:
                wo['fix_figure_order'] = False
        return
    if len(stay) == len(c['moves']):
        wo['fix_figure_order'] = False
    elif c.get('ai_off'):
        wo.pop('fix_figure_order', None)
    if stay:
        wo['figures_stay'] = [
            {
                'obj': m['obj'],
                'page': m['page'],
                **({'name': m['name']} if m.get('name') else {}),
                'by': by,
                **({'session': session} if session else {}),
            }
            for m in stay
        ]


def figure_review(data, decisions, additions, by):
    """#227: what this review showed and decided of the late figures and tables, for apply.py (work order key figure_review, lib/latefig.py
    review()): `shown`, the moves on the "Figures and Tables Moved" card, when the trial run names them; `refused`, the pages of the AI's
    section moves a person rejected, with that person's name; `placed`, the moves whose place a person chose. The trial run is made with
    the AI's order, so without it a table whose move was rejected would be moved by the figure step, and no card would have said so."""
    dr = (data.get('reading_order') or {}).get('dryrun') or {}
    fm = dr.get('figure_moves')
    was = still_earlier(data.get('session'), decisions)
    out = {}
    if figure_rows(fm) or fm == [] and dr.get('figures_named'):
        out['shown'] = [{'obj': m['obj'], 'page': m['page']} for m in fm]
    ai = {it['id']: it for it in data.get('items') or [] if it.get('key') == 'move_section'}
    row = (
        lambda i, ps: {'pages': ps, 'by': was[i]['by'], 'session': was[i]['session']}
        if i in was
        else {'pages': ps, 'by': by}
    )
    whole = lambda ps: len(ps) == 2 and all(isinstance(p, int) for p in ps)
    no = [
        row(i, it['ai']['pages'])
        for i, it in ai.items()
        if (decisions.get(i) or {}).get('status') == 'rejected' and whole((it.get('ai') or {}).get('pages') or [])
    ]
    first = {
        f'add:move_section:{t.get("target")}': t.get('default') or {}
        for t in (data.get('addable') or {}).get('move_section') or []
    }

    def chosen(i, ps, b):  # "Change" with the AI's own page left in the box is a choice of that page too
        if i in ai:
            return (decisions.get(i) or {}).get('status') == 'changed'
        return (ps, b) != (
            [_int(p) for p in (first.get(i) or {}).get('pages') or []],
            _int((first.get(i) or {}).get('before_page')),
        )

    yes = [
        {'pages': ps, 'before_page': b}
        for i, ps, b in move_specs(ai.values(), decisions, additions)
        if whole(ps) and isinstance(b, int) and chosen(i, ps, b)
    ]
    return {**out, **({'refused': no} if no else {}), **({'placed': yes} if yes else {})}


def figures_card(ro):
    """True when the review has a "Figures and Tables Moved" card: a trial run that found figures to move, or could not run (an
    older run has no trial run, and so no card)."""
    dr = (ro or {}).get('dryrun')
    return dr is not None and dr.get('figure_moves') != []


def _under(order, by, e, host):
    """True when entry e lies inside the container host (following each entry's nearest container above it)."""
    p, seen = e.get('parent'), set()
    while p is not None and p not in seen:
        if p == host:
            return True
        seen.add(p)
        p = (by.get(p) or {}).get('parent')
    return False


def move_specs(items, decisions, additions):
    """The section moves as reviewed, in the order apply.py makes them: [(card id, pages, before_page)]. The AI's moves
    (as changed, unless rejected), then the ones the reviewer added."""
    out = []
    for it in items or []:
        if it.get('key') != 'move_section':
            continue
        d = decisions.get(it['id']) or {}
        if d.get('status') == 'rejected':
            continue
        v = d.get('value') if d.get('status') == 'changed' and isinstance(d.get('value'), dict) else it.get('ai') or {}
        out.append((it['id'], [_int(p) for p in v.get('pages') or []], _int(v.get('before_page'))))
    for a in additions or []:
        v = (
            a.get('value')
            if isinstance(a, dict) and a.get('kind') == 'move_section' and isinstance(a.get('value'), dict)
            else None
        )
        if v:
            out.append(
                (
                    f'add:move_section:{a.get("target")}',
                    [_int(p) for p in v.get('pages') or []],
                    _int(v.get('before_page')),
                )
            )
    return out


def move_previews(data, decisions, additions, wo):
    """For /save: each reviewed section move's preview, worked out in the order apply.py makes them (each on the order
    the earlier ones leave) and with the reviewed text rules (wo): rejecting a rule brings back the blocks it removed.
    {card id: {pages, before_page, …move_preview}}."""
    specs = move_specs(data.get('items'), decisions, additions)
    es = (data.get('reading_order') or {}).get('entries')
    pvs = chain_previews(es, [(ps, b) for _, ps, b in specs], removed_ids(es, wo))
    return {i: {'pages': ps, 'before_page': b, **pv} for (i, ps, b), pv in zip(specs, pvs)}


def move_preview(order, a, b, before, removed=None):
    """What move_section would do, worked out on the original's tags with the executor's own match (lib/readorder.py):
    {candidates, host_found, moved, moved_pages, host, host_pages, lands_before, siblings_before, siblings_after, flags_before,
    flags_after}. removed ({entry id: [rule labels]}, removed_ids()): the entries the text rules remove first, as apply.py
    does; when they alone make the executor refuse the move, refused_by_rules names those rules. apply.py
    matches again on the tree it edits, which earlier steps may have changed, so this is a preview. Empty when the order
    has no detail (an older run) or the pages are not numbers."""
    return chain_previews(order, [([a, b], before)], removed)[0]


def chain_previews(order, specs, removed=None):
    """move_preview for several moves [(pages, before_page)], in the order apply.py makes them: each is worked out on the
    order the earlier ones leave (a refused move leaves it as it was); after_moves says how many came before it."""
    if not order or not any('group' in e for e in order):
        return [{} for _ in specs]
    cur = after_rules(order, removed) if removed else order  # the order apply.py finds: with the rules' blocks gone
    raw, out = order, []  # and without, to tell when the rules alone refuse a move
    for k, (ps, before) in enumerate(specs):
        a, b = (list(ps) + [None, None])[:2] if isinstance(ps, list) else (None, None)
        if not all(isinstance(x, int) for x in (a, b, before)):
            out.append({})
            continue
        pv, after = _preview(cur, a, b, before)
        if removed and after is None:
            rpv, _ = _preview(raw, a, b, before)
            if rpv.get('candidates') == 1 and rpv.get('host_found'):
                by = {e['id']: e for e in raw}
                at = (
                    (lambda p: a <= p <= b) if pv.get('candidates') != 1 else (lambda p: p == before)
                )  # the section, or where it lands
                near = [i for i in removed if i in by and by[i].get('first') is not None and at(by[i]['first'])]
                pv['refused_by_rules'] = list(dict.fromkeys(l for i in (near or removed) for l in removed[i]))
        if k:
            pv['after_moves'] = k
        if after is not None:
            cur = after
            if removed:
                raw = _preview(raw, a, b, before)[1] or raw
        out.append(pv)
    return out


def _preview(order, a, b, before):
    """One move on the order: (the preview, the order after it, or None when the executor would refuse it)."""
    by = {e['id']: e for e in order}
    groups = {}
    for e in order:
        if e.get('group'):
            groups.setdefault(None if e.get('top') else e.get('under'), []).append(e['id'])
    cand, host = readorder.section_move(
        None,
        lambda n: groups.get(n, []),
        lambda n: by[n].get('firsts') or [],
        lambda n: (by[n]['first'], by[n]['last']) if by[n].get('first') is not None else None,
        a,
        b,
        before,
    )
    out = {'candidates': len(cand), 'host_found': host is not None, 'flags_before': len(readorder.out_of_order(order))}
    if len(cand) != 1 or host is None:
        return out, None
    s = cand[0][0]
    out.update(
        moved_pages=[by[s]['first'], by[s]['last']],
        host=by[host]['style'],
        host_pages=[by[host]['first'], by[host]['last']],
    )
    block = [e for e in order if e['id'] == s or _under(order, by, e, s)]
    ids = {e['id'] for e in block}
    rest = [e for e in order if e['id'] not in ids]
    hi = next(i for i, e in enumerate(rest) if e['id'] == host)
    inside = [i for i in range(hi + 1, len(rest)) if _under(rest, by, rest[i], host)]
    j = next(
        (i for i in inside if rest[i].get('parent') == host and (rest[i].get('first') or 0) >= before),
        (inside[-1] + 1) if inside else hi + 1,
    )
    shift = by[host]['depth'] + 1 - by[s]['depth']
    moved = [
        {**e, 'depth': e['depth'] + shift, **({'parent': host, 'under': host, 'top': False} if e['id'] == s else {})}
        for e in block
    ]
    old = (
        None if by[s].get('top') else by[s].get('under')
    )  # the section it leaves, and the one it joins: their first pages

    def firsts(e):
        fs = list(e.get('firsts') or [])
        if e['id'] == old and by[s].get('first') in fs:
            fs.remove(by[s]['first'])
        if e['id'] == host and by[s].get('first') is not None:
            fs.append(by[s]['first'])
        return dict(e, firsts=fs) if e['id'] in (old, host) else e

    def pages(e):  # the section it joins, and those around that, now hold its pages (#227)
        return (
            dict(e, ranges=readorder.joined(e['ranges'], by[s].get('ranges')))
            if e.get('ranges') and (e['id'] == host or _under(order, by, by[host], e['id']))
            else e
        )

    after = [pages(firsts(e)) for e in rest[:j] + moved + rest[j:]]

    def kids_of(es):
        return [
            {k: e.get(k) for k in ('id', 'style', 'first', 'last', 'text')}
            for e in es
            if e.get('parent') == host and not e.get('removed')
        ]

    return {
        **out,
        'moved': s,
        'lands_before': rest[j]['id'] if j < len(rest) else None,
        'siblings_before': kids_of(order),
        'siblings_after': kids_of(after),
        'flags_after': len(readorder.out_of_order(after)),
    }, after


def pages_to_render(items, N):
    """Sets every item's page images; returns the priority items' pages, in review order.
    They are not rendered here: the review server renders each page the first time the browser asks for it."""
    for it in items:
        it['images'] = page_images(it, N)
    want = []
    for it in order(items):
        want += [p for p in (int(PAGE_PNG.search(x).group(1)) for x in it['images']) if p not in want]
    return want


# ------------------------------------------------------------------ addable
def addable(wo, digest, ro=None, scans=None, printed=None):
    """What a person can add that the AI did not decide, by kind: targets from the digest lists only, so the checks
    apply to an addition as they do to the AI's decisions. A target the AI already decided is changed on its card instead.
    ro (the reading order): a section move for each section read out of place that the work order does not take care
    of and no move of the AI's covers, while the work order holds fewer than readorder.MAX_MOVES; its preview comes
    after the AI's moves, as apply.py makes them.
    scans (unreadable_scans): the page scans only a person's own decision can hide. printed: as for build_items()."""
    N = digest['source']['pages']
    labels, by_obj, styles, figs, pfigs, words, sheet_of = _index(digest)
    cited = {**labels, **(printed or {})}
    doc = digest.get('document') or {}
    low = low_ppi(digest)
    out = {k: [] for k in ADD_KINDS}

    def add(kind, target, label, page=None, before=None, default=None, edit=None, options=None, **context):
        it = {
            'id': f'add:{kind}:{target}',
            'kind': kind,
            'key': kind,
            'target': target,
            'label': label,
            'page': page,
            'page_label': labels.get(page) if page else None,
            'before': before,
            'default': default,
            'edit': edit,
            'options': options,
            'context': {k: v for k, v in context.items() if v not in (None, '', [])},
        }
        it['images'] = page_images(it, N)
        out[kind].append(it)

    decided = {it.get('obj') for it in wo.get('retype') or [] if isinstance(it, dict)}
    levels = sorted(workorder_check.ALLOWED, key=lambda t: (not t.startswith('H'), t))
    for k in ('headings', 'heading_candidates', 'elements'):
        for x in digest.get(k) or []:
            if x['obj'] in decided:
                continue
            decided.add(x['obj'])
            lv = x.get('level') or (styles.get(x.get('style')) or {}).get('maps_to') or x.get('style')
            add(
                'retype',
                x['obj'],
                x.get('text') or x['obj'],
                page=x.get('page'),
                before=lv,
                default=lv if lv in workorder_check.ALLOWED else 'P',
                edit='level',
                options=levels,
                style=x.get('style'),
                size=x.get('size'),
                next=x.get('next'),
                notes=heading_notes(x),
            )
    has_alt = {it.get('obj') for it in wo.get('alt') or [] if isinstance(it, dict)}
    has_at = {it.get('obj') for it in wo.get('actual_text') or [] if isinstance(it, dict)}
    decoration = {it.get('obj') for it in (wo.get('artifacts') or {}).get('elements') or [] if isinstance(it, dict)}
    for o, f in figs.items():
        if f.get(
            'glyph_in_text'
        ):  # #125 (M3): tiny inline glyph images get ActualText (or decoration override for ornaments)
            if o not in has_at:
                add(
                    'actual_text',
                    o,
                    f'Figure {o} (glyph in text)',
                    page=f.get('page'),
                    before=f.get('actual_text'),
                    default=f.get('actual_text') or '',
                    edit='text',
                    figure=f.get('image'),
                    area_pct=f.get('area_pct'),
                    next=(f.get('next') or {}).get('text'),
                    decoration=f'artifacts.elements:{o}' if o in decoration else None,
                    glyph_in_text=True,
                )
            add(
                'decoration',
                o,
                f'Figure {o} (inline ornament)',
                page=f.get('page'),
                before=f.get('actual_text') or f.get('alt'),
                default='ornament',
                edit='text',
                figure=f.get('image'),
                area_pct=f.get('area_pct'),
                next=(f.get('next') or {}).get('text'),
                decoration=f'artifacts.elements:{o}' if o in decoration else None,
                glyph_in_text=True,
            )
        kind = (scans or {}).get(o)
        if kind:  # #227 (231b): the AI's hide is refused, so a person can confirm it here
            add(
                'decoration',
                o,
                f'Figure {o} (page scan)',
                page=f.get('page'),
                before=f.get('alt'),
                default='page scan',
                edit='text',
                figure=f.get('image'),
                area_pct=f.get('area_pct'),
                decoration=f'artifacts.elements:{o}' if o in decoration else None,
                unreadable=kind,
                notes=[unreadable_note(kind, ONLY_COPY)],
            )
        if o in has_alt:
            continue
        add(
            'alt',
            o,
            f'Figure {o}',
            page=f.get('page'),
            before=f.get('alt'),
            default='',
            edit='text',
            figure=f.get('image'),
            area_pct=f.get('area_pct'),
            next=(f.get('next') or {}).get('text'),
            decoration=f'artifacts.elements:{o}' if o in decoration else None,
            low_ppi=low.get(o),
            notes=figure_notes(f),
            glyph_in_text=True if f.get('glyph_in_text') else None,
        )  # the AI hid it: reject that first
    done = {it.get('page') for it in wo.get('page_figures') or [] if isinstance(it, dict)}
    for p, pf in pfigs.items():
        if p not in done:
            add(
                'page_figures',
                p,
                f'Whole page {p} as one figure',
                page=p,
                default='',
                edit='text',
                figure=pf.get('image'),
            )
    done = {it.get('obj') for k in ('tables', 'flatten') for it in wo.get(k) or [] if isinstance(it, dict)}
    alike = alike_notes(wo, digest, cited)
    names = block_names(digest)
    for x in tablegroups.all_tables(digest):
        if x['obj'] not in done:
            add(
                'tables',
                x['obj'],
                names[x['obj']],
                page=x.get('page'),
                before={'header_cells': x.get('header_cells')},
                default=table_value({'header_rows': 1}),
                edit='table',
                first_rows=x.get('first_rows'),
                rows=x.get('rows'),
                cols=x.get('cols'),
                row_shapes=x.get('row_shapes'),
                notes=table_notes(x, {}, by_obj, cited, alike),
            )
    rm = wo.get('rolemap') or {}
    for s, st in styles.items():
        if s in rm or (st.get('maps_to') or s) not in MAPPABLE:
            continue
        pr = st.get('pages') or [None, None]
        add(
            'rolemap',
            s,
            f'Every "{s}" element',
            page=pr[0],
            before=st.get('maps_to'),
            default=st.get('maps_to') if st.get('maps_to') in LEVELS else 'P',
            edit='level',
            options=LEVELS,
            count=st.get('count'),
            samples=(st.get('samples') or [])[:4],
            style=s,
        )
    d = wo.get('document') or {}
    for k, label, edit in (('title', 'Title', 'text'), ('lang', 'Language', 'lang')):
        if k not in d:
            add('document', k, label, before=doc.get(k), default=doc.get(k) or '', edit=edit)
    done = {it.get('id') for it in wo.get('ocr_words') or [] if isinstance(it, dict)}
    for i, w in words.items():
        if i in done:
            continue
        sheet, cell = sheet_of.get(i, (None, None))
        add(
            'ocr_words',
            i,
            f'OCR read "{w.get("text")}"',
            page=(w.get('pages') or [None])[0],
            before=w.get('text'),
            default=w.get('text'),
            edit='text',
            count=w.get('count'),
            word=f'word/{i}.png' if cell else None,
            sheet=None if cell else sheet,
            word_id=i,
        )
    es = (ro or {}).get('entries') or []
    have = [
        (m['pages'], m.get('before_page'))
        for m in readorder.moves(wo)
        if isinstance(m.get('pages'), list) and len(m['pages']) == 2
    ]
    if es and len(have) < readorder.MAX_MOVES:
        flagged = {x['i'] for x in ro.get('flagged') or []} | set(
            ro.get('removed') or []
        )  # never before a block the rules remove
        for x in ro.get('flagged') or []:
            if x.get('hidden_by_rules') or x.get('tied_by') or x.get('cleared_by'):
                continue
            if any(isinstance(p[0], int) and isinstance(p[1], int) and p[0] <= x['first'] <= p[1] for p, _ in have):
                continue  # the AI moves it
            e, b = (
                es[x['i']],
                x['next'] if 'after' in x else suggest_before(es, x['i'], flagged),
            )  # #227: printed inside pages another section skips, so before that one goes on
            pv = chain_previews(es, have + [([x['first'], x['last']], b)], ro.get('removed_by'))[-1]
            if pv.get('candidates') != 1 or not pv.get('host_found'):
                continue  # the executor would refuse it: not offered
            add(
                'move_section',
                e['id'],
                f'{e.get("style") or "Section"} on PDF {x["first"]}'
                + (f': “{str(e.get("text")).strip()[:60]}”' if (e.get('text') or '').strip() else ''),
                page=x['first'],
                before=readorder.where(x),
                default={'pages': [x['first'], x['last']], 'before_page': b},
                edit='move',
                **pv,
            )
    return {k: v for k, v in out.items() if v}


def suggest_before(es, i, flagged=()):
    """The page to read entry i before, to put it back in its printed place: the first page of the earliest sibling that
    reads in page order and starts after it (None when it belongs at the end). flagged: indexes to pass over (siblings
    out of place, and those the text rules remove)."""
    e = es[i]
    later = [
        x['first']
        for j, x in enumerate(es)
        if j != i
        and j not in flagged
        and x.get('parent') == e.get('parent')
        and not x.get('skip')
        and x.get('first') is not None
        and x['first'] > e['first']
    ]
    return min(later) if later else None


def render_pages(pdf, pages, out_dir, scale=1.0, name='page', longest=None):
    """longest: the most pixels a side may have, so a very large page is drawn at a smaller scale."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    os.makedirs(out_dir, exist_ok=True)
    doc = pdfium.PdfDocument(pdf)
    try:
        for p in pages:
            path = os.path.join(out_dir, f'{name}_{p:03d}.png')
            if os.path.exists(path):
                continue
            pg = doc[p - 1]
            bm = pg.render(
                scale=min(scale, longest / max(pg.get_size())) if longest else scale
            )  # final round: closed here, not by the garbage collector in
            try:
                bm.to_pil().save(path)  # another thread beside the review server's other pdfium use
            finally:
                bm.close()
                pg.close()
    finally:
        doc.close()


def hand_edit_raw(R):
    """hand_edit.json of a PDF edited by hand and brought back (handedit.py import): the run's _handedit/ at the review stop,
    else record.json's copy when reviewing again (R is then the run's reviews/). None for every other run."""
    he = load(os.path.join(R, '_handedit', 'hand_edit.json'))
    if he is None and os.path.basename(os.path.normpath(R)) == 'reviews':
        he = (load(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json')) or {}).get('hand_edit')
    return he if isinstance(he, dict) else None


def hand_edit(R, he=None):
    """For the page's banner and its Edited by Hand section (see hand_edit_raw). None for every other run."""
    he = hand_edit_raw(R) if he is None else he
    if not isinstance(he, dict):
        return None
    fc = he.get('figures_changed') or []
    pg = he.get('pages') or [None, None]
    return {
        'by': he.get('by'),
        'when': he.get('when'),
        'note': he.get('note'),
        'base': he.get('base'),
        'changed': [{'page': f.get('page'), 'alt': f.get('alt')} for f in fc],
        'parent_pages_same': pg[0] == pg[1],
        'figure_pages': sorted({f['page'] for f in fc if f.get('page')}),
        'alt_removed': sum(1 for f in fc if f.get('alt')),
        'outside_pages': sorted({x['page'] for x in he.get('outside_figures') or [] if x.get('page')}),
        'lost': [{'page': f.get('page'), 'alt': f.get('alt')} for f in he.get('figures_lost') or []],
        'text_differs': sorted(x['page'] for x in he.get('text_pages') or [] if not x.get('heard_same')),
        'text_same': sum(1 for x in he.get('text_pages') or [] if x.get('heard_same')),
        'alt_edits': handedit.alt_rows(he),
        'alt_only': alt_only(he) if _as_applied(R, he) else None,
        **hand_edit_tags(he),
    }


def _as_applied(R: str, he: dict) -> bool:
    """Whether R is the first review of an edited PDF with the work order that review/altapplied.py applied. "Review again" is about a later result."""
    if not he.get(ALT_APPLIED) or os.path.basename(os.path.normpath(R)) == 'reviews':
        return False
    order = os.path.join(R, 'workorder.ai.json')
    return os.path.isfile(order) and he[ALT_APPLIED].get('workorder_sha256') == sha256_file(order)


ALT_APPLIED = 'alt_only_applied'  # hand_edit.json: the same comparison with the result of applying the work order (review/altapplied.py)


def alt_only(he: dict) -> dict | None:
    """{checked, rows: [{obj, page, before, after}]} when an edited PDF needs only its changed alt texts looked at: lib/altonly.py proved that nothing
    else differs from the PDF it was made from, both in the edited file and after the pipeline's own steps ran on it (review/altapplied.py), and each
    changed text belongs to one known figure. None for every other edit: the full review."""
    rows, applied = handedit.known_alt_rows(he), he.get(ALT_APPLIED)
    if rows is None or not isinstance(applied, dict) or applied.get('same') is not True:
        return None
    if applied.get('input_sha256') != he['edited']['sha256'] or applied.get('parent_sha256') != he['base_sha256']:
        return None
    return {'checked': [str(x) for x in he['alt_only_proof'].get('checked') or [] if str(x).strip()], 'rows': rows}


def hand_edit_tags(he):
    """The tag changes (lib/tagdiff.py, #101) as the page shows them: pages, and counts (the full count when a list was
    cut). tags_compared is None for a hand edit imported before tags were compared, so the page says nothing about them."""

    def pages(k):
        return sorted({x['page'] for x in he.get(k) or [] if isinstance(x, dict) and x.get('page')})

    def total(k):
        return he.get(f'{k}_total') or len(he.get(k) or [])

    hd = [x for x in he.get('headings') or [] if isinstance(x, dict)]
    return {
        'tags_compared': he.get('tags_compared'),
        'tags_why': he.get('tags_why'),
        'tags_rebuilt': bool(he.get('tags_rebuilt')),
        'order_pages': pages('order_pages'),
        'tables': total('tables'),
        'table_pages': pages('tables'),
        'headings': total('headings'),
        'heading_pages': pages('headings'),
        'heading_levels': [
            {'page': x.get('page'), 'text': x.get('text'), 'before': x.get('before'), 'after': x.get('after')}
            for x in hd
            if x.get('change') == 'level'
        ],
        'tags_removed': total('tags_removed'),
        'removed_pages': pages('tags_removed'),
        'roles': total('roles'),
        'role_pages': pages('roles'),
        'role_changes': [
            {
                'page': x.get('page'),
                'text': x.get('text'),
                'before': tagdiff.role_words(x.get('before')),
                'after': tagdiff.role_words(x.get('after')),
            }
            for x in he.get('roles') or []
            if isinstance(x, dict)
        ][:5],
        'lists': total('lists'),
        'list_pages': pages('lists'),
    }


CARRY_HOW = {
    'image': 'the same picture',
    'text': 'the same text',
    'position': 'the same place on the page',
    'page': 'its page, found again in the edited PDF',
    'page_place': 'a page in the same place, whose text or pictures were edited',
}
CARRIED = 'carried'  # on a choice: the approval of an earlier run that still holds (approved_before())


def approved_before(it):
    """{title, reviewer, date, session, run} when this is the title card of a PDF edited by hand and lib/carryover.py title_part() proved that the title a
    person approved for the earlier version is still the only one in the file (run.json carry.title); else None. Read from the run's own record, never
    from what a page sends."""
    b = (it.get('context') or {}).get('approved_before') if it.get('id') == 'document.title' else None
    return (
        b if isinstance(b, dict) and b.get('title') == it.get('ai') and str(b.get('reviewer') or '').strip() else None
    )


def is_carried(it, d):
    return (
        bool(approved_before(it))
        and (d or {}).get(CARRIED) is True
        and d.get('status') == 'approved'
        and d.get('value') in (None, it.get('ai'))
    )


def carried_start(items):
    """The choices a first review of such a PDF starts with: the approval that is still good."""
    return {it['id']: {'status': 'approved', CARRIED: True} for it in items if approved_before(it)}


def carried_verified(decisions, items):
    """A page's choices, where the mark of a carried approval counts only on the card it was proved for."""
    by = {it['id']: it for it in items if approved_before(it)}
    return {
        k: {x: v for x, v in d.items() if x != CARRIED}
        if isinstance(d, dict) and CARRIED in d and not (k in by and is_carried(by[k], d))
        else d
        for k, d in decisions.items()
    }


def carried_approvals(items, decisions):
    """For review.json: the approvals kept from the earlier version, with the name and the day of the person who gave them."""
    return [
        {'id': it['id'], 'label': it.get('label'), **approved_before(it)}
        for it in items or []
        if is_carried(it, (decisions or {}).get(it['id']))
    ]


def carry_marks(items, he, carry):
    """A PDF edited from the original (#105): the earlier decisions decide.py matched by content (run.json `carry`) are ordinary
    cards, marked `carried_from_parent` and put in Check First, since a match is no longer certain; what matched nothing is
    listed in the summary (he['not_carried']) with its reason, and a person decides it."""
    if not isinstance(carry, dict):
        return
    marks, keys = carry.get('items') or {}, set(carry.get('keys') or [])
    t = carry.get('title')
    for it in items:  # the title a person approved for the earlier version, by lib/carryover.py title_part()
        if (
            it['id'] == 'document.title'
            and isinstance(t, dict)
            and t.get('title') == it['ai']
            and str(t.get('reviewer') or '').strip()
            and (t.get('source') or {}).get('output_sha256')
        ):
            it['context']['approved_before'] = {
                'title': t['title'],
                'reviewer': t['reviewer'],
                'date': t.get('date'),
                'session': t.get('session'),
                'run': t['source'].get('run'),
            }
    n = 0
    for it in items:
        m = marks.get(it['id'])
        if m is None and it['id'].split(':')[0] not in keys:
            continue
        m = m or {}
        it['context']['carried_from_parent'] = {
            'how': CARRY_HOW.get(m.get('how')),
            'page_before': m.get('page_before'),
            'page': m.get('page'),
        }
        it['priority'] = 1
        n += 1
    he['carried_cards'] = n
    he['not_carried'] = [
        {
            'label': x.get('label') or 'a decision',
            'page': x.get('page'),
            'why': x.get('why') or 'no reason was recorded',
        }
        for x in carry.get('not_carried') or []
    ]
    if carry.get('why'):
        he['carry_why'] = carry['why']
    he['carry_pages'] = pagemap.words(carry.get('pages')) or None  # #195: pages the edit added or removed, in words


def carried_words(key, v):
    """A carried decision in plain words, for the Edited by Hand summary: "contents pages (PDF 6–11)"."""

    def span(ps):
        ps = sorted(p for p in ps or [] if isinstance(p, int))
        return '' if not ps else f' (PDF {ps[0]})' if ps[0] == ps[-1] else f' (PDF {ps[0]}–{ps[-1]})'

    if key == 'sections' and isinstance(v, dict):
        out = []
        if v.get('toc_pages'):
            out.append('contents pages' + span(v['toc_pages']))
        if v.get('notes_pages'):
            out.append('notes pages' + span(v['notes_pages']))
        if v.get('index_from'):
            out.append(f'the index (from PDF {v["index_from"]})')
        return ', '.join(out) or 'which pages are contents, notes and index'
    if key == 'links':
        return "fixes to the contents links' text"
    if key == keeplines.KEY:
        return 'choices for hidden lines'
    if key == morenumbers.KEY:
        return 'choices for additional page numbers'
    if key == latetext.KEY:
        return 'places chosen for text read late'
    return key


def hand_edit_targets(he, adds):
    """The banner's "Add alt text" links for a PDF edited by hand: [{kind, target, page, suggest}] from addable()'s items
    (adds), so a figure the work order already decides is left to its card. A figure holding a new image (its page in
    he['figure_pages'], no alt left) gets no suggestion: its old alt described the old image. A figure that lost its tag
    (he['lost']) suggests the alt it had, since it is usually the same picture: as a whole-page figure when its page has no
    tags left (page_figures), else as a figure on that page with no alt."""
    out, seen = [], set()

    def take(it, why, old, suggest=None):
        if it['id'] in seen:
            return
        seen.add(it['id'])
        out.append(
            {
                'kind': it['kind'],
                'target': it['target'],
                'page': it.get('page'),
                'why': why,
                'old_alt': old or None,
                'suggest': suggest or None,
            }
        )

    bare = [
        it
        for it in adds.get('alt') or []
        if not str(it.get('before') or '').strip() and not (it.get('context') or {}).get('decoration')
    ]
    for f in he.get('lost') or []:
        whole = [it for it in adds.get('page_figures') or [] if it['target'] == f.get('page')]
        for it in whole or [it for it in bare if it.get('page') == f.get('page')]:
            take(it, 'lost_tag', f.get('alt'), f.get('alt'))
    old = {}
    for f in he.get('changed') or []:
        old.setdefault(f.get('page'), f.get('alt'))  # the old image's alt: shown, never suggested
    for p in he.get('figure_pages') or []:
        for it in bare:
            if it.get('page') == p:
                take(it, 'new_image', old.get(p))
    return sorted(out, key=lambda t: (t['page'] or 0, t['kind']))


def _ai_saved(R):
    """The AI's check of the hand edit (#100) for run folder R: _handedit/ai_check.json, else, when R is the run's reviews/
    folder (reviewing again), the summary record.json keeps in hand_edit.ai_check. None when there is none."""
    from lib import hecheck

    s = hecheck.saved(R)
    if s is None and os.path.basename(os.path.normpath(R)) == 'reviews':
        s = (
            (load(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json')) or {}).get('hand_edit') or {}
        ).get('ai_check')
    return s if isinstance(s, dict) else None


def hand_edit_ai(R, data):
    """Put the AI's check of a PDF edited by hand into the page data (in place; the same again changes nothing): each answer is
    the default of its figure's addition, marked context.suggested_by_ai, so a person still adds (approves) or edits it; nothing
    here is a decision. Also he['ai_check'] (what was asked, when, the cost), he['ai_estimate'] (an estimate made and not yet
    spent), he['text_checks'] (the AI's reading of each changed page), he['order_checks'] and he['table_checks'] (of each reading-order page and table), he['ai_deferrals'] (what it left to a person) and, on a target, `ai` and `ai_decoration`.
    Returns whether the data changed."""
    from lib import hecheck

    he = data.get('hand_edit')
    if not isinstance(he, dict):
        return False
    s = _ai_saved(R)
    if not s:
        est = load(os.path.join(R, hecheck.ESTIMATE))
        if (
            isinstance(est, dict)
            and isinstance(est.get('worst_case_usd'), (int, float))
            and he.get('ai_estimate') != est['worst_case_usd']
        ):
            he['ai_estimate'] = est['worst_case_usd']
            return True
        return False
    ans = hecheck.answers(s)
    by_id = {it['id']: it for its in (data.get('addable') or {}).values() for it in its}
    for t in he.get('targets') or []:
        it = by_id.get(f'add:{t["kind"]}:{t["target"]}')
        if not it:
            continue
        name = t['target'] if t['kind'] == 'alt' else f'page {t["target"]}'
        for k in ('ai_concern', 'ai_asked', 'ai_deferral'):
            t.pop(k, None)  # a request may have changed these since the last refresh (#179)
        txt = (ans['alt'] if t['kind'] == 'alt' else ans['page_figures']).get(t['target'])
        if txt:
            t['ai'] = True
            t['suggest'] = txt
            it['default'] = txt
            it['context'].pop('suggested_from_before_edit', None)
            it['context']['suggested_by_ai'] = True
            if ans['concern'].get(name):
                t['ai_concern'] = it['context']['ai_concern'] = ans['concern'][name]  # one line from the AI
            else:
                it['context'].pop('ai_concern', None)
            if name in ans['asked']:
                t['ai_asked'] = ans['asked'][name]  # drafted after a request of the reviewer
        elif t['kind'] == 'alt' and t['target'] in ans['decoration']:
            t['ai_decoration'] = it['context']['ai_decoration'] = ans['decoration'][t['target']] or 'it says nothing'
        elif ans['why_deferred'].get(name):
            t['ai_deferral'] = ans['why_deferred'][name]  # said why; the run page's Ask the AI for More asks again
    he.pop('ai_estimate', None)
    he['ai_check'] = {
        'model': s.get('model'),
        'cost_usd': hecheck.total(s),
        'date': s.get('date'),
        'outcome': s.get('outcome'),
        'words': hecheck.words(s),
    }
    he['text_checks'] = [{'page': p, **v} for p, v in sorted(ans['text'].items())]
    he['order_checks'] = [
        {'page': p, **v} for p, v in sorted(ans['order'].items())
    ]  # #103: the AI's reading of each reading-order page
    he['table_checks'] = sorted(ans['tables'], key=lambda t: t['page'])  # ... and of each changed table
    he['ai_deferrals'] = ans['deferrals']  # what the AI left to a person: shown in the summary, never applied
    he['ai_unanswered'] = ans[
        'unanswered'
    ]  # #179: requests of the reviewer with no usable answer: listed, nothing applied for them
    he['ai_reads_as'] = {
        str(pg): v['reads_as'] for pg, v in sorted(ans['text'].items()) if v.get('reads_as')
    }  # what a page read again shows
    return True


def refresh_ai_check(R):
    """After handedit_check.py saved its answers: put them into review_items.json, so the review page and a later apply read the
    same defaults. Returns whether the file changed."""
    p = os.path.join(R, 'review_items.json')
    data = load(p)
    if not isinstance(data, dict) or not hand_edit_ai(R, data):
        return False
    save(p, data)
    return True


EARLIER_STATUS = {
    'approved': 'approved',
    'changed': 'changed by the reviewer',
    'rejected': 'rejected (not applied)',
    'seen': 'seen',
    'accepted_unreviewed': 'accepted without review',
}


def _short(v, n=160):
    t = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) if v is not None else ''
    t = re.sub(r'\s+', ' ', t).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + '…'


def earlier_review(he_raw):
    """The decisions of the run a PDF edited by hand came from, for the page's read-only Earlier Review section: they are
    already in the edited file, so they are shown for reference only. {reviewed_by, reviewed_on, items: [{id, kind, label,
    page, page_label, value, status, note}]}, or None when the parent's record or kept digest is gone. Items: the parent's
    applied work order labelled by build_items (its kept digest), with each card's status and note from the record's
    review.decisions; a decision with no item (a reading-order check, a rejected decision) is listed from that row."""
    P = ((he_raw or {}).get('parent') or {}).get('run')
    if not P:
        return None
    rec, digest = load(os.path.join(P, 'record.json')), load(os.path.join(P, 'reviews', '_audit', 'digest.json'))
    if not isinstance(rec, dict) or not isinstance(digest, dict):
        return None
    digest = with_caption_places(os.path.join(P, 'reviews'), digest)
    try:
        items = build_items(rec.get('workorder') or {}, digest)
    except Exception:
        items = []  # a digest older than today's build_items: the decisions list alone
    rv = rec.get('review') or {}
    dec = {d['id']: d for d in rv.get('decisions') or [] if isinstance(d, dict) and d.get('id')}
    default = 'added by the reviewer' if rv else 'applied as the AI wrote it'
    out = []

    def row(id_, kind, label, page, page_label, value, d):
        out.append(
            {
                'id': id_,
                'kind': kind,
                'label': _short(label, 100),
                'page': page,
                'page_label': page_label,
                'value': _short(value) or None,
                'status': keptscans.kept_row(d)  # #227
                or EARLIER_STATUS.get(d.get('status'), default if not d else d.get('status')),
                'note': d.get('note') or None,
            }
        )

    for it in items:
        if it.get('key') == 'reading_order':
            continue  # only the cards the parent's review recorded (below)
        if (it.get('context') or {}).get('suggest') and it['id'] not in dec:
            continue  # #227 (291): a suggestion nobody decided
        row(
            it['id'], it['kind'], it['label'], it.get('page'), it.get('page_label'), it.get('ai'), dec.pop(it['id'], {})
        )
    for d in dec.values():
        row(d['id'], d.get('kind'), d.get('label'), d.get('page'), d.get('page_label'), None, d)
    wr = rv.get('workorder') or {}
    return {
        'reviewed_by': wr.get('reviewer') or None,
        'reviewed_on': wr.get('date') or None,
        'items': sorted(out, key=lambda x: (str(x['kind']), x['page'] if isinstance(x['page'], int) else 10**9)),
    }


LANG_KIND = 'Languages'
LANG_UNTAGGED, LANG_EXISTING = 'Left Untagged by the AI', 'Existing Language Tags'
LANG_PIDGIN = 'Described as Pidgin but Left Untagged'  # #227 (291): optional, a decision only once a person makes one
LANG_CORRECTED = (
    'Found in OCR Corrections'  # #215: words only a person's correction of the OCR text holds (no AI answer)
)
LANG_PAGE = 25  # rows the review page asks for at a time (Patrick, round 12: 25)

# ---- #124: group approval. Three buttons per language fold: "Approve all on this page" (`bulk`: one language, high confidence,
#      not Han characters alone, not a publisher's tag, not tagged differently in different places), "Approve
#      forms with matching readings" (`reading_bulk`: rows the AI decided whose printed reading agrees) and, #132
#      (reading-rule follow-up), "Approve forms decided by their printed reading" (`rule_bulk`: rows the reading rule decided,
#      with no AI answer behind them). The page marks each decision it makes with its button (`bulk`: one of GROUP_BUTTONS;
#      true in a draft saved before #124 is 'all_shown'); the server counts it only when the row qualifies for that button,
#      so no group approval reaches a row the rules leave out, and any other value is refused (review 02, L4).
#      #227: 'code_conflict' decides a group whose code its explanations contradict (langtag.code_conflicts): the language
#      they name ("changed" to it), or the AI's code kept ("approved"). The only group button that can change a language.
#      #227 (291): 'pidgin' (`pidgin_bulk`) approves the words of the optional fold that the AI's explanation plainly calls Pidgin.
GROUP_BUTTONS = ('all_shown', 'readings', 'printed_reading')
GROUP_KEYS = {
    'all_shown': 'bulk',
    'readings': 'reading_bulk',
    'printed_reading': 'rule_bulk',
    'code_conflict': 'code_conflict',
    'pidgin': 'pidgin_bulk',
    'publisher_tag': 'publisher_tag',
}  # each button's row flag; a press in "Suggested Groups" (c2groups.MARK) is checked by the server as it is made
TAG_MIN = 5  # word forms with one wrong publisher's tag that make a group


def publisher_tags(forms):
    """#227: {index: {lang, name, of}} of the English words that carry one and the same publisher's tag for another language, each found with high
    confidence. A box decides the group: every tag removed ("rejected") or kept ("approved"). An answer of medium confidence stays a decision of its own."""
    by = collections.defaultdict(list)
    for i, f in enumerate(forms or []):
        if (
            isinstance(f, dict)
            and isinstance(f.get('current'), str)
            and f['current']
            and not f.get('tag')
            and f.get('why') == 'english'
            and f.get('confidence') == 'high'
            and f['current'].split('-')[0].lower() != 'en'
        ):
            by[f['current']].append(i)
    return {
        i: {'lang': c, 'name': langtag.name(c) or c, 'of': len(ix)}
        for c, ix in by.items()
        if len(ix) >= TAG_MIN
        for i in ix
    }


def reading_match(f, rd):
    """#124: a row written only in Chinese characters qualifies for "Approve forms with matching readings" when its
    tag (high or medium confidence, one language, never a publisher's tag) has the language the reading printed beside
    the characters names (lib/hanreading.py: computed from the text, never from the AI's evidence; bibliography entries
    are not evidence), and no reading names another language."""
    if not (isinstance(rd, dict) and f.get('tag') and f.get('lang') and f.get('confidence') in ('high', 'medium')):
        return False
    if f.get('rule'):
        return False  # #132: the rule's language is the reading itself: compared with itself
    if f.get('group') == 'existing' or f.get('current') or f.get('why') == 'varies':
        return False
    if not rd.get('lang') or list(rd.get('langs') or []) != [rd['lang']]:
        return False  # none, or mixed
    from lib import scripts

    return scripts.primary(rd['lang']) == scripts.primary(f['lang'])


def rule_match(f):
    """#132 (reading-rule follow-up): a row the reading rule decided (`rule`: reading) with a tag, never a publisher's tag
    or a mixed answer, qualifies for "Approve forms decided by their printed reading": only the printed reading stands
    behind it, and the button says so."""
    return bool(
        f.get('rule') == 'reading'
        and f.get('tag')
        and f.get('lang')
        and f.get('group') != 'existing'
        and not f.get('current')
        and f.get('why') != 'varies'
    )


def group_button(d):
    """The group-approval button a decision came from: one of GROUP_BUTTONS, 'all_shown' for true (a draft saved before
    #124), the value as given for anything else (group_ok refuses it), or None (a single decision)."""
    b = (d or {}).get('bulk')
    if b is True:
        return 'all_shown'
    return b if b else None


def group_ok(it, d):
    """True when the decision is not a group approval, or the row qualifies for the button it came from (each button
    mapped to its own row flag, review 02 L4; an unknown button qualifies nothing). #227 (291): a suggested tag is approved
    only by name, so an approval that doesn't say which language counts for nothing."""
    sug = (it.get('context') or {}).get('suggest')
    if sug and (d or {}).get('status') == 'approved' and d.get('value') != sug:
        return False
    b = group_button(d)
    if b is None:
        return True
    if b == c2groups.MARK:
        return bool(
            d.get('press')
        )  # the server keeps the mark only with its own record of the press (c2groups.verified_rows)
    flag = (it.get('context') or {}).get(GROUP_KEYS.get(b))
    if d.get('status') == 'changed' and (b != 'code_conflict' or not flag or d.get('value') != flag['says']):
        return False  # #227
    return b in GROUP_KEYS and bool(flag)


def group_evidence(f, button):
    """What a group approval rested on, as recorded on its form (#124): the reading printed beside the characters, or the
    AI's answer at high confidence."""
    if button in ('readings', 'printed_reading'):
        rd = f.get('reading') or {}
        if not rd.get('text') and button == 'printed_reading':
            return str(f.get('evidence') or 'the reading printed beside it')[:160]
        return f'the reading printed beside it: {rd.get("text") or ""}'.strip()[:160]
    if button == 'pidgin':
        return ("the AI's explanation" + (f': {f["evidence"]}' if f.get('evidence') else ''))[:160]
    return ('the AI at high confidence' + (f': {f["evidence"]}' if f.get('evidence') else ''))[:160]


def lang_group(it):
    """The fold a language row sits in on the review page: its language's name, or one of the two folds for rows the AI
    left untagged and for the PDF's own tags."""
    c = it.get('context') or {}
    if c.get('current') is not None or c.get('group') == 'existing':
        return LANG_EXISTING
    if c.get('found_in') == FOUND_IN:
        return LANG_CORRECTED
    if c.get('suggest'):
        return LANG_PIDGIN
    if it.get('ai') is None:
        return LANG_UNTAGGED
    return langtag.name(it['ai']) or 'Another Language'


def lang_written(it):
    """The value a row writes into the PDF as it stands (review 12, C; Patrick, 2026-11-13: shown in the "Languages" section
    only): the AI's tag as checked (langtag.valid_part keeps it in its shortest form); for the PDF's own tag kept, what
    apply.py leaves: on an element, fix_lang_values's tidied value (langtag.kept_value, worked out on the word form's text),
    in the marks alone, the value as written; both values when its places differ. None when nothing is written."""
    c = it.get('context') or {}
    cur = c.get('current')
    if not cur:
        return it.get('ai') or c.get('suggest')
    el, raw = langtag.kept_value(cur, it.get('label') or ''), str(cur)
    vals = {'marks': [raw], 'mixed': [el, raw]}.get(
        c.get('carried'), [el]
    )  # no `carried` (made before it): on an element
    return ', '.join(dict.fromkeys(vals))


def language_summary(items, older=()):
    """The Languages section's folds, for the page's first load (the rows themselves come by language_rows). `code`: the
    one value the fold's rows write, when they all write the same (review 12, C), else None. `reading_ids`: the fold's
    rows that "Approve forms with matching readings" may approve (#124), whether their rows are loaded or not. `ids`:
    every row of the fold, in the order the pages show them, so the fold's "not reviewed" count covers the whole language
    while one page of LANG_PAGE rows is loaded (review 31, Patrick's pages). `page`: LANG_PAGE. #227 (291): `optional` marks
    the fold of words described as Pidgin, which stands where Pidgin's own fold does and is in no count of what is left to
    review (`total`); `pidgin_ids`: its rows the group button may approve."""
    g = collections.OrderedDict()
    codes = collections.defaultdict(set)
    for it in items:
        if it.get('kind') != LANG_KIND:
            continue
        k = lang_group(it)
        x = g.setdefault(
            k,
            {
                'group': k,
                'count': 0,
                'bulk': 0,
                'places': 0,
                'ids': [],
                'reading_ids': [],
                'rule_ids': [],
                'pidgin_ids': [],
                'tally': [],
            },
        )
        c = it.get('context') or {}
        x['count'] += 1
        x['bulk'] += bool(c.get('bulk'))
        x['places'] += c.get('places') or 0
        x['tally'].append(
            c.get('ptag', c.get('places') or 0)
        )  # round 43, review 27 N1: each row's places a tag can reach, for the fixed heading
        x['ids'].append(it['id'])  # review 31 (pages): the fold counts the whole language
        if c.get('reading_bulk'):
            x['reading_ids'].append(it['id'])  # #124: every qualifying row of the fold, loaded or not
        if c.get('rule_bulk'):
            x['rule_ids'].append(it['id'])  # #132: the rows the reading rule decided
        if c.get('pidgin_bulk'):
            x['pidgin_ids'].append(it['id'])  # #227 (291)
        if c.get('suggest'):
            x['optional'] = True
        codes[k].add(lang_written(it))
    for k, x in g.items():
        x['code'] = next(iter(codes[k])) if len(codes[k]) == 1 and k != LANG_UNTAGGED else None
    order = sorted(
        g.values(),
        key=lambda x: (
            x['group'] in (LANG_UNTAGGED, LANG_EXISTING, LANG_CORRECTED),
            langtag.name('hwc') + '\uffff' if x['group'] == LANG_PIDGIN else x['group'],
        ),
    )
    names = sorted({(code, name) for code, name in langtag.NAMES.items() if code != 'qaa'}, key=lambda x: x[1])
    return {
        'groups': order,
        'total': sum(x['count'] for x in order if not x.get('optional')),
        'names': [{'code': c, 'name': n} for c, n in names],
        'page': LANG_PAGE,
        'code_conflicts': code_conflicts(items, older),
        'publisher_tags': code_conflicts(items, older, 'publisher_tag'),
    }


def add_suggested(data, ai, digest, contexts):
    """#227 (291): a review prepared before the optional Pidgin fold existed gets its rows when it is opened. True when any was added."""
    lp = (ai or {}).get('language_parts')
    if not langreq.has_forms(lp):
        return False
    have = {it['id'] for it in data['items']}
    new = [
        it
        for it in build_items({'language_parts': lp}, digest, contexts=contexts)
        if (it.get('context') or {}).get('suggest') and it['id'] not in have
    ]
    data['items'].extend(new)
    return bool(new)


def code_conflicts(items, older=(), key='code_conflict'):
    """#227: the groups of word forms whose language code their explanations contradict, for the box above the folds: every
    form with its pages and explanation, none left out. older: language_older's form keys. key 'publisher_tag': the groups of publisher_tags()."""
    g = collections.OrderedDict()
    for it in items:
        c = it.get('context') or {}
        if it.get('kind') != LANG_KIND or not c.get(key):
            continue
        x = g.setdefault(c[key]['lang'], {**c[key], 'rows': []})
        x['rows'].append(
            {
                'id': it['id'],
                'form': it['label'],
                'pages': c.get('page_list') or [],
                'places': c.get('places'),
                'evidence': c.get('evidence'),
                **({'older': True} if c.get('form_key') in older else {}),
            }
        )
    return list(g.values())


def language_contexts(R):
    """{form key: the words around its first place}: the language step's own file while the run waits for review, else the
    copy report.py keeps beside the digest. {} when neither is there (the rows then show no sentence)."""
    for p in (os.path.join(R, 'language_run.json'), os.path.join(R, 'reviews', '_audit', 'language_contexts.json')):
        x = load(p)
        if isinstance(x, dict):
            return x.get('contexts') if p.endswith('language_run.json') else x
    return {}


NEAR = 200  # characters on each side of a place: at 100 a word in a list of another people's forms was missed, at 300 whole word lists fell under one mention


def pidgin_contexts(R, pdf, lp):
    """#227 (291r): language_contexts() with the words around every place of the words the optional Pidgin fold calls clear. That file holds the first
    place only, and a later one may speak of another people's pidgin. A page that can't be read adds nothing."""
    ctx = language_contexts(R) or language_contexts(os.path.dirname(os.path.normpath(R)))
    forms = (lp or {}).get('forms') if langreq.has_forms(lp) else None
    clear = (
        {i for i, x in langtag.pidgin_left(forms, ctx, set(langreq.to_decide(forms))).items() if x['clear']}
        if forms
        else ()
    )
    if not clear or not pdf or not os.path.isfile(pdf):
        return ctx
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    pages = collections.defaultdict(set)
    out = dict(ctx)
    for page, _, i in langreq.rows(lp):
        if i in clear:
            pages[page].add(i)
    doc = pdfium.PdfDocument(pdf)
    try:
        for page, some in sorted(pages.items()):
            try:
                t = re.sub(r'\s+', ' ', doc[page - 1].get_textpage().get_text_range())
            except Exception:
                continue
            for i in sorted(some):
                f = forms[i]
                near = [
                    t[max(0, m.start() - NEAR) : m.end() + NEAR]
                    for m in re.finditer(r'(?<!\w)' + re.escape(f['form']) + r'(?!\w)', t)
                ]
                if near:
                    out[f['key']] = ' … '.join([out.get(f['key']) or '', *near])
    finally:
        doc.close()
    return out


def language_refused(R):
    """{form key: the language tag the AI answered that is not in the pipeline's list, or names a group} (Patrick, 6f), from the language
    step's own record of dropped answers (code 'tag'). {} when there is none."""
    x = load(os.path.join(R, 'language_run.json'))
    out = {}
    for e in (x.get('dropped') if isinstance(x, dict) else None) or []:
        if isinstance(e, dict) and e.get('code') == 'tag' and e.get('key') and isinstance(e.get('lang'), str):
            out.setdefault(e['key'], e['lang'])
    return out


def language_older(R):
    """The form keys that keep an earlier try's answer, the last request having brought none (#227): from the language step's own
    record while the run waits for review, else from record.json."""
    from lib import aistatus

    return set(
        aistatus.older_used(
            load(os.path.join(R, 'language_run.json'))
            or (load(os.path.join(R, 'record.json')) or {}).get('language_run')
        )
    )


def form_italics(lp, key, search):
    """Round 30 (Patrick): {'all': every place of the word form printed in italics, 'first': its first place is}, read from
    the PDF by the review server's search (row_italic: the finder's rule on the characters' fonts); None when no place can
    be read. Visual only: the page sets the row's title and its context line's pill in italics accordingly."""
    if search is None or not langreq.has_forms(lp):
        return None
    forms = lp.get('forms') or []
    fi = next((i for i, f in enumerate(forms) if isinstance(f, dict) and (f.get('key') or f'form{i}') == key), None)
    if fi is None:
        return None
    v = [x for x in (search.row_italic(pg, segs) for pg, segs, i in langreq.rows(lp) if i == fi) if x is not None]
    if not v:
        return None
    first = v[0]
    return {'all': first if all(x == first for x in v) else False, 'first': first}


def language_rows(items, group, start=0, n=LANG_PAGE, contexts=None, refused=None, italic_of=None, older=()):
    """One page of a fold's rows: what the review page shows per word form. italic_of(form key) -> form_italics' answer
    (round 30), or None. older: language_older's form keys (#227)."""
    rows = [it for it in items if it.get('kind') == LANG_KIND and lang_group(it) == group]
    out = []
    for it in rows[start : start + n]:
        c = it.get('context') or {}
        ital = (italic_of(c.get('form_key')) if italic_of and c.get('form_key') else None) or {}
        rd = c.get('reading') if isinstance(c.get('reading'), dict) else None
        out.append(
            {
                'id': it['id'],
                'form': it['label'],
                'ai': it['ai'],
                'lang_name': c.get('lang_name'),
                'confidence': c.get('confidence'),
                'evidence': c.get('evidence'),
                'why': c.get('why'),
                'current': c.get('current'),
                'places': c.get('places'),
                'pages': c.get('page_list'),
                'form_key': c.get('form_key'),
                **({'untag': c['untag']} if c.get('untag') else {}),
                'ptag': c.get('ptag', c.get('places')),  # review 25
                **({'joined': c['joined']} if c.get('joined') else {}),
                **({'part': c['part']} if c.get('part') else {}),  # review 27
                **(
                    {
                        'refused_lang': (refused or {})[c.get('form_key')],
                        'refused_name': langtag.name((refused or {})[c.get('form_key')]),
                    }
                    if c.get('no_answer') == 'tag' and c.get('form_key') in (refused or {})
                    else {}
                ),
                'snippet': c.get('snippet') or (contexts or {}).get(c.get('form_key')),
                **({'italic_all': ital['all']} if ital.get('all') else {}),
                **({'italic_first': ital['first']} if ital.get('first') else {}),
                'bulk': bool(c.get('bulk')),
                'needs_person': bool(c.get('needs_person')),
                'written': lang_written(it),
                'guess': c.get('guess'),
                'guess_name': langtag.name(c['guess']) if c.get('guess') else None,
                'rule': c.get('rule'),
                'reading_bulk': bool(c.get('reading_bulk')),
                'rule_bulk': bool(c.get('rule_bulk')),
                'no_answer': c.get('no_answer'),
                'latin_list': bool(c.get('latin_list')),
                'latin_phrase': c.get('latin_phrase'),  # proposal 14: shown, never decided
                **({k: c[k] for k in ('code_conflict', 'publisher_tag') if c.get(k)}),  # #227
                **(
                    {k: c[k] for k in ('suggest', 'suggest_name', 'pidgin_why', 'pidgin_bulk') if c.get(k)}
                ),  # #227 (291)
                **({'older': True} if c.get('form_key') in older else {}),  # #227
                **(
                    {'found_in': c['found_in'], 'corrected_pages': c.get('corrected_pages') or []}
                    if c.get('found_in')
                    else {}
                ),  # #215
                **(
                    {
                        'reading': {
                            'text': rd.get('text'),
                            'lang': rd.get('lang'),
                            'langs': rd.get('langs') or [],
                            'names': [langtag.name(x) or x for x in rd.get('langs') or []],
                            'with': rd.get('with'),
                            'places': rd.get('places'),
                        }
                    }
                    if rd
                    else {}
                ),
                **current_words(c.get('current')),
            }
        )
    return {'group': group, 'start': start, 'total': len(rows), 'rows': out}


def current_words(cur):
    """A publisher's /Lang value as staff read it (review 08, L4, M4): the language's name; the value as written too when it
    is a name rather than a code ("Hawaii"); a value that is neither is marked so. {} when there is none."""
    if not cur:
        return {}
    from lib import langtag

    code = langtag.norm(cur)
    if code:
        return {
            'current_name': langtag.name(langtag.shortest(code)) or langtag.name(code) or cur,
            'current_written': None,
        }
    code = langtag.from_name(cur)
    if code:
        return {'current_name': langtag.name(code) or code, 'current_written': str(cur).strip()}
    return {'current_name': None, 'current_written': str(cur).strip()}


def group_lines(R):
    """The lines the audit kept for "Lines That Look Like Headings" (lib/headgroups.py), or None: a run finished before they were kept."""
    return load(os.path.join(R, '_audit', headgroups.FILE))


def group_basis(ai, digest, rec=None, was=None):
    """What lib/headgroups.py reads the lines' levels from: the AI's decisions with those of the session a review starts from (was, its order) in
    their place, the finished result's log and the pages' labels. A line of a group chosen there shows the level it had before that choice."""
    mine = headgroups.retypes(was)
    wo = (
        ai
        if not was
        else {
            **was,
            'retype': [
                *(was.get('retype') or []),
                *(r for r in (ai or {}).get('retype') or [] if isinstance(r, dict) and r.get('obj') in mine),
            ],
        }
    )
    return {'wo': wo, 'ap': (rec or {}).get('apply'), 'labels': _index(digest or {})[0]}


def group_lines_file(R, pdf, want, folder, on_start=None):
    """The audit's file of lines for a run that was finished before the audit kept it: audit.py writes only this file, into folder, and it then joins
    _audit. want: the sha256 of the PDF the decisions were made on. Returns whether it is there; nothing else in the run changes."""
    if not os.path.isfile(pdf or '') or want and sha256_file(pdf) != want:
        return False
    cmd = [sys.executable, os.path.join(HERE, 'audit.py'), pdf, folder]
    if shutil.which('nice'):
        cmd = ['nice', '-n', '10'] + cmd
    p = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, 'AUDIT_ONLY': 'lines', 'AUDIT_AGAIN': '1', 'VERAPDF': 'off'},
    )
    if on_start:
        on_start(p)
    made = os.path.join(folder, headgroups.FILE)
    if p.wait() != 0 or load(made) is None:
        return False
    at = os.path.join(R, '_audit', headgroups.FILE)
    shutil.copyfile(made, at + '.part')
    os.replace(at + '.part', at)
    return True


def number_offers(
    trial: dict, ai: dict, digest: dict, pdf: str | None, additions: Any = (), edited: bool = False
) -> list[dict]:
    """The page numbers that no rule hides, or that a rule missed (lib/morenumbers.py), in groups. Those that the PDF itself proves are an offer of their
    own, which is applied automatically (lib/provennumbers.py); in a PDF edited by hand a person decides about each. additions: the choices saved so far."""
    said = trial.get('page_numbers') if edited else provennumbers.marked(trial, additions, pdf, digest, ai)
    return morenumbers.addable(said, ai, _index(digest)[0])


def with_caption_places(R: str, digest: dict) -> dict:
    """The digest with each caption's own page, for the cards (lib/captionplaces.py). An older audit didn't keep it: then the finished run's record has it."""
    fulltext = load(os.path.join(R, '_audit', 'fulltext.json')) or {}
    record = (
        None
        if captionplaces.KEY in fulltext
        else load(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json'))
    )
    return captionplaces.with_places(digest, fulltext, (record or {}).get('apply'))


def prepare(R, pdf):
    """Write review_items.json, and render the pages of the first group so the page opens with them. Runs when run_api.sh
    stops for review. Every other page image is rendered by the server as the reviewer scrolls to it."""
    ai = load(os.path.join(R, 'workorder.ai.json'))
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    if ai is None or digest is None:
        sys.exit(f'{R} has no workorder.ai.json or _audit/digest.json: run run_api.sh with REVIEW=1 first')
    digest = with_caption_places(R, digest)
    save(os.path.join(R, '_audit', 'dryrun.json'), dry_run(R, pdf))
    ro = reading_order_for(os.path.join(R, '_audit'), digest, ai)
    says = label_says(R)  # from the trial run just saved
    items = build_items(
        ai, digest, ro['entries'], ro, contexts=pidgin_contexts(R, pdf, ai.get('language_parts')), printed=says
    )
    alt_quote_notes(R, items, digest)  # 102c: AI alt text that quotes the page's printed text, to check
    scans = unreadable_scans(pdf, digest)
    unreadable_scan_notes(items, scans)  # #227
    run = (
        load(os.path.join(R, 'run.json'))
        or (load(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json')) or {}).get('run')
        or {}
    )
    carry_marks(
        items, {}, run.get('carry')
    )  # #105: cards carried onto an edited original are Check First, so their pages are rendered up front
    pages_to_render(items, digest['source']['pages'])
    first = sorted({int(PAGE_PNG.search(x).group(1)) for it in items if it['priority'] == 1 for x in it['images']})
    render_pages(pdf, first, os.path.join(R, 'review_pages'))
    found = approvals.load(R)  # #227: tables on scans and text pages a person may approve
    data = {
        'book': digest['source'].get('file'),
        'run': os.path.basename(os.path.normpath(R)),
        'pages': digest['source']['pages'],
        'pdf': os.path.abspath(pdf),
        'groups': GROUPS,
        'levels': LEVELS,
        'add_kinds': ADD_KINDS,
        'items': items,
        'addable': {
            **addable(ai, digest, ro, scans, says),
            **approvals.addable(found),
            headgroups.KIND: headgroups.addable(group_lines(R), ai, labels=_index(digest)[0]),
        },
        'reading_order': ro,
        'not_offered': {'tables': found['by_hand'], 'text_pages': found['kept']},
    }  # #227
    trial = (ro or {}).get('dryrun') or {}
    data['hidden_lines'] = isinstance(
        trial.get('hidden_lines'), list
    )  # #227: whether every line that a rule hides is known
    data['addable'][keeplines.KIND] = keeplines.addable(
        keeplines.offers([trial.get('hidden_odd')], ai, trial.get('hidden_lines')), _index(digest)[0], ai
    )  # the lines that the hiding rules hide in the trial run, and those they name
    raw = hand_edit_raw(R)
    saved = load(os.path.join(R, 'review_decisions.json')) or {}
    data['addable'][morenumbers.KIND] = number_offers(trial, ai, digest, pdf, saved.get('additions'), bool(raw))
    data['addable'][latetext.KIND] = latetext.addable(
        latetext.rows(trial)
    )  # #227: text read far after the page it is printed on
    he = hand_edit(R, raw)
    if he:  # a PDF edited by hand: one-click alt text for what the edit touched
        he['targets'] = hand_edit_targets(he, data['addable'])
        # the earlier run's page-based decisions carried only so apply.py keeps its link descriptions (decide.py --no-model):
        # no card and nothing to review; they stay in the order and are applied as written
        carried = [k for k in run.get('carried_from_parent') or [] if k in ai]
        he['carried'] = [{'key': k, 'what': carried_words(k, ai[k])} for k in carried]
        items[:] = [it for it in items if it['id'] not in {f'key:{k}' for k in carried}]
        carry_marks(items, he, run.get('carry'))  # #105: decisions matched by content onto an edited original, as cards
        figuresleft.add_note(items, raw, digest, pdf)
        he['earlier'] = earlier_review(raw)  # the decisions it came from, for reference only
        if (
            he['earlier'] and he['parent_pages_same']
        ):  # a check card that comes back shows the note it had (it is still marked anew)
            prev = {x['id']: x for x in he['earlier']['items'] if x.get('note')}
            for it in items:
                x = prev.get(it['id'])
                if x and it.get('key') == 'reading_order':
                    it['context']['earlier_note'] = x['note']
                    it['context']['earlier_status'] = x['status']
        by_id = {it['id']: it for its in data['addable'].values() for it in its}
        for t in he['targets']:
            it = by_id.get(f'add:{t["kind"]}:{t["target"]}')
            if t['suggest'] and it:
                it['default'] = t['suggest']
                it['context']['suggested_from_before_edit'] = True
        data['hand_edit'] = he
        hand_edit_ai(R, data)  # the AI's check, when it was made (#100)
    save(os.path.join(R, 'review_items.json'), data)
    if not os.path.isfile(
        os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json')
    ):  # read now, so that the page opens at once; sessions.open_session() does it for a finished run
        from review import ahead

        auto_rows(R, data, ai, digest)
        ahead.ready(R)
    return data


# ------------------------------------------------------------------ decisions
def _ws(x):
    """Text with its white space collapsed (review 11 L3): an added space or line break leaves the AI's alt text the AI's."""
    return ' '.join(x.split()) if isinstance(x, str) else x


def apply_decisions(ai_wo, items, decisions, reviewer='', earlier=None):
    """A copy of the AI's work order with a person's decisions applied. Unreviewed and approved items stay as the AI wrote them.
    #227: the alt text of a kept page scan that a person kept, approved on its own card or wrote carries that decision and the person's name
    (keptscans.decided): the one stored with the press, else the reviewer; an earlier session's with that session (earlier: still_earlier()).
    Without a name it stays undecided, and so does an approval made before the card named the copied words."""
    wo = copy.deepcopy(ai_wo)
    for x in wo.get('alt') or []:
        if isinstance(x, dict):
            x.pop('quote_decision', None)  # this review's own, never one from before
    lp = wo.get('language_parts')
    for x in (lp.get('forms') if isinstance(lp, dict) else None) or []:
        if isinstance(x, dict):
            x.pop('suggested', None)  # #227 (291): a person's press only, never the AI's word
    drop = []
    for it in items:
        d = decisions.get(it['id']) or {}
        st = d.get('status')
        was = (earlier or {}).get(it['id'])
        by, in_ = (was['by'], was['session']) if was else (press_name(d) or str(reviewer or '').strip(), None)
        if it['id'] == 'reading_order:figures':
            decide_figures(wo, it, d, by, in_)
            continue  # this card is the fix_figure_order decision
        if it['key'] == 'fix_figure_order' and st == 'rejected':
            wo['fix_figure_order'] = False
            continue  # on unless false
        if it['key'] == 'language_parts':  # a form's tag, for all its places at once: never removed from the list
            f = wo['language_parts']['forms'][it['loc'][2]]
            if not group_ok(it, d):
                continue  # #124: a group approval the row doesn't qualify for decides nothing
            sug = (it.get('context') or {}).get('suggest')
            if sug and st:  # #227 (291): the tag comes from the AI's explanation and this person's approval
                was = (earlier or {}).get(it['id'])
                by = was['by'] if was else str(reviewer or '').strip()
                f['suggested'] = {'lang': sug, 'from': 'explanation', **({'by': by} if by else {})}
                if st == 'approved':
                    f['lang'] = sug
                    f['tag'] = True
            if st == 'approved' and group_button(d) not in (None, 'code_conflict', c2groups.MARK) and f.get('tag'):
                f['group_approval'] = {
                    'button': group_button(d),
                    'lang': f.get('lang'),
                    'evidence': group_evidence(f, group_button(d)),
                }
            if group_button(d) == 'code_conflict' and st in (
                'approved',
                'changed',
            ):  # #227: which way the group was decided, and the AI's own code
                cc = it['context']['code_conflict']
                f['group_approval'] = {
                    'button': 'code_conflict',
                    'lang': cc['says'] if st == 'changed' else f.get('lang'),
                    'from': f.get('lang'),
                    'evidence': f'{cc["named"]} of {cc["of"]} explanations name {cc["says_name"]}',
                }
            if st == 'rejected':
                f['tag'] = False
                f['decided'] = 'remove' if f.get('current') else 'untagged'  # the PDF's own tag: removed
            elif st == 'changed' and d.get('value'):
                f['lang'] = str(d['value']).strip()
                f['tag'] = True
                f['decided'] = 'changed'
                if (
                    f.get('why') == 'varies' and not sug and not f.get('current') and isinstance(d.get('places'), list)
                ):  # round 18: the places a person
                    # ticked, only; never on the PDF's own tag, changed per word form only (review 21 L1)
                    mine = {
                        langreq.row_id(pg_, sg_)
                        for pg_, sg_, fi_ in langreq.rows(wo['language_parts'])
                        if fi_ == it['loc'][2]
                    }
                    f['picked'] = sorted(
                        {y for x in d['places'] if isinstance(x, str) for y in x.split(';')} & mine
                    )  # an occurrence's rows together (review 19 L2)
                    if not f['picked']:
                        f['tag'] = False
                        f['decided'] = 'untagged'
                        f.pop('picked')  # none ticked: left untagged
                if not langtag.valid_part(f['lang']):
                    f['lang'] = langtag.custom(f['lang']) or f['lang']  # review 07 M3: a saved
                    # custom value in canonical form, so the check below never drops it untagged
                if not langtag.valid_part(f['lang']) and langtag.registered(f['lang']):
                    f['custom'] = True  # Patrick (6g): a person's own tag
                else:
                    f.pop('custom', None)
            elif st in ('approved', 'changed'):
                f['decided'] = (
                    'tagged' if f.get('tag') else 'kept' if f.get('current') else 'untagged'
                )  # "Keep the tag" (review 08, M5)
            if (
                st in ('approved', 'changed')
                and (sug or f.get('why') != 'varies')
                and not f.get('current')
                and f.get('tag')
                and isinstance(d.get('places'), list)
            ):  # round 21 (Patrick): any row's "Places" fold, a place unticked
                mine = {
                    langreq.row_id(pg_, sg_)
                    for pg_, sg_, fi_ in langreq.rows(wo['language_parts'])
                    if fi_ == it['loc'][2]
                }
                pk = {
                    y for x in d['places'] if isinstance(x, str) for y in x.split(';')
                } & mine  # an occurrence's rows together
                if pk < mine:  # all ticked: nothing recorded, the form tagged everywhere as before
                    if pk:
                        f['picked'] = sorted(pk)
                    else:
                        f['tag'] = False
                        f['decided'] = 'untagged'  # none ticked: left untagged
            continue
        if it['loc'] is None:
            continue  # a reading-order finding: not in the work order
        how = alt_quote_choice(it, d)
        if how:  # #227: the words stay the AI's, so no changed_by
            e = wo['alt'][it['loc'][1]]
            if (by or in_) and (how == 'kept' or quote_seen(was)):
                e['quote_decision'] = keptscans.decided(how, by, e['alt'], in_)
            continue
        if it.get('key') == 'alt' and (d or {}).get('kept') is True and d.get('value') == it['ai']:
            continue  # a text that can't be kept: the AI's still
        if it['key'] == 'ocr_places' and st in ('approved', 'changed'):
            wo['ocr_places'][it['loc'][1]].pop('unread', None)  # now a person has read this place
        if it['key'] == 'retype' and st in ('approved', 'changed'):
            wo['retype'][it['loc'][1]].pop(
                captionlevels.AI_LEVEL, None
            )  # a person's level now: apply.py never takes it back
        if st == 'rejected' and it['key'] not in SEEN_ONLY:
            drop.append(it['loc'])
        elif st == 'changed' and it['edit']:
            v = d.get('value')
            parent = wo
            for k in it['loc'][:-1]:
                parent = parent[k]
            last = it['loc'][-1]
            if it['edit'] == 'table':
                v = v or {}
                cur = parent[last]
                for f in (
                    'header_rows',
                    'header_cols',
                    'title_rows',
                    'note_rows',
                ):  # #82: a count the AI left out stays out while it is 0
                    try:
                        n = int(v.get(f, cur.get(f, 0)))
                    except (TypeError, ValueError):
                        n = v.get(f)
                    if n == 0 and f not in cur and f not in ('header_rows', 'header_cols'):
                        continue
                    cur[f] = n
                if cur.get('no_headers') is True and (cur.get('header_rows') or cur.get('header_cols')):
                    del cur['no_headers']  # #227: the person named some
                for f in ('group_rows', 'repeat_rows'):
                    if f in v and (v[f] or f in cur):
                        cur[f] = _rows(v[f])
            elif it['edit'] == 'move':  # {pages: [a, b], before_page}: whole numbers, else left for the check to refuse
                v = v or {}

                def num(x):
                    try:
                        return int(x)
                    except (TypeError, ValueError):
                        return x

                ps = v.get('pages') if isinstance(v.get('pages'), list) else parent[last].get('pages')
                parent[last] = {
                    **parent[last],
                    'pages': [num(x) for x in ps],
                    'before_page': num(v.get('before_page', parent[last].get('before_page'))),
                }
            elif it['field']:
                parent[last][it['field']] = v
                if (
                    it['key'] == 'alt'
                    and it['field'] == 'alt'
                    and isinstance(parent[last], dict)
                    and _ws(v) != _ws(it.get('ai'))
                ):  # review 11 L3
                    parent[last]['changed_by'] = (
                        'person'  # review 08, decision 2: a person's alt text; apply.py's alt-text guard
                    )
                    #   (lib/keptscans.py) refuses the AI's, never a person's
                    if (
                        it['context'].get('kept_scan') and isinstance(v, str) and (by or in_)
                    ):  # #227: whose words they are now, should they still copy the page
                        parent[last]['quote_decision'] = keptscans.decided(keptscans.whose(it['ai'], v), by, v, in_)
            else:
                parent[last] = v
    for loc in sorted(drop, key=lambda l: [str(x) if not isinstance(x, int) else f'{x:09d}' for x in l], reverse=True):
        parent = wo
        for k in loc[:-1]:
            parent = parent[k]
        if isinstance(parent, list):
            del parent[loc[-1]]
        else:
            parent.pop(loc[-1], None)
    ocrwords.follow_forms(ai_wo, wo)
    for k in (
        'retype',
        'alt',
        'page_figures',
        'tables',
        'actual_text',
        'merges',
        'join',
        'headings_kept',
        'flatten',
        'keep_lists',
        'ocr_words',
        'ocr_places',
        'page_readings',
        'document',
        'rolemap',
        'adopt_orphans',
        'move_to_document_start',
        'move_section',
    ):
        if k in wo and wo[k] in ([], {}) and ai_wo.get(k):
            del wo[k]  # a key with every item rejected is left out, as the AI would
    return wo


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v  # left as it is: the check refuses it with its reason


def _rows(v):
    """A table card's Group Rows or Repeated Header Rows (#82): what the reviewer typed ("2, 5", counted from 1, as the card's
    row list counts) as the work order's row numbers (from 0). A list is already that. Anything that isn't a whole number
    from 1 up is kept as it is, so the check refuses it with its reason (as the move card does for its pages)."""
    if isinstance(v, list):
        return v
    out = []
    for t in re.split(r'[,\s]+', str(v or '').strip()):
        if t:
            out.append(int(t) - 1 if re.fullmatch(r'\d+', t) else t)
    return out


def table_value(it):
    """The six fields of a table card from a work-order item: the counts as they are, the row lists as the work order has them (from 0)."""
    it = it if isinstance(it, dict) else {}
    return {
        'header_rows': it.get('header_rows', 0),
        'header_cols': it.get('header_cols', 0),
        'title_rows': it.get('title_rows', 0),
        'note_rows': it.get('note_rows', 0),
        'group_rows': list(it.get('group_rows') or []),
        'repeat_rows': list(it.get('repeat_rows') or []),
    }


def ai_mark(t, v):
    """{'ai_draft': 'approved'} for an alt text the person added as the AI drafted it (the card's default, #100), 'changed' when
    they edited it, {} for an addition that was never the AI's: report.py says "drafted by the AI, approved by …" from it."""
    d = ((t.get('context') or {}).get('suggested_by_ai') and t.get('default')) or ''
    return {'ai_draft': 'approved' if str(v).strip() == str(d).strip() else 'changed'} if str(d).strip() else {}


def add_entries(wo, additions, adds, reviewer='', mark=False, forms=None):
    """The person's own decisions added to wo (in place), each in the shape the AI writes. Returns what was refused:
    [{id, why}]. Only targets listed by addable() are taken, and never one that wo already decides. mark: each added
    entry carries _card (its add: id), for problems() to name the card a dropped entry came from. forms: the review
    server's "Add a word form" search (review/addform.Search), which every language_form addition is checked against
    (#176 round 08, item 13); without it such an addition is refused."""
    by_id = {it['id']: it for v in (adds or {}).values() for it in v}
    why = f'added by {reviewer.strip()} in review' if (reviewer or '').strip() else 'added in review'
    refused, seen, taken = [], set(), collections.defaultdict(list)
    for a in additions or []:
        a = a if isinstance(a, dict) else {}
        aid = f'add:{a.get("kind")}:{a.get("target")}'
        t, v = by_id.get(aid), a.get('value')

        def no(reason):
            refused.append({'id': aid, 'why': reason})

        if a.get('kind') == 'language_form':  # "Add a word form": no addable target, the search is the list
            if aid in seen:
                no('added twice')
                continue
            seen.add(aid)
            w_ = add_form(wo, a, forms, press_name(a) or reviewer, {'_card': aid} if mark else {}, taken)
            if w_:
                no(w_)
            continue
        if t is None:
            no('not something the review can add (a decision the AI made is changed on its card)')
            continue
        if aid in seen:
            no('added twice')
            continue
        seen.add(aid)
        k, target = t['kind'], t['target']
        tag = {'_card': aid} if mark else {}
        if k in approvals.KINDS:  # #227: for what was shown, under the name stored with the press
            w_ = approvals.add(wo, t, v, reviewer, tag, press_name(a))
            if w_:
                no(w_)
            continue
        if k == ruleheads.KIND:  # #227: a heading the rules added or changed after the AI's decisions
            w_ = ruleheads.add(wo, t, v, reviewer, tag, press_name(a))
            if w_:
                no(w_)
            continue
        if (
            k == keeplines.KIND
        ):  # #227: a line that a hiding rule names, read by screen readers after all or hidden again
            w_ = keeplines.add(wo, t, {**v, 'by': press_name(v)} if isinstance(v, dict) else v, reviewer, tag)
            if w_:
                no(w_)
            continue
        if (
            k == morenumbers.KIND
        ):  # #227: the page numbers that a rule missed, hidden with it or still read by screen readers
            w_ = morenumbers.add(wo, t, {**v, 'by': press_name(v)} if isinstance(v, dict) else v, reviewer, tag)
            if w_:
                no(w_)
            continue
        if k == latetext.KIND:  # #227: text read far after its page, read at the place a person chose
            w_ = latetext.choose(wo, t, v, reviewer, tag, press_name(a))
            if w_:
                no(w_)
            continue
        if k == headgroups.KIND:  # #227: lines that look alike, made headings in one step
            w_ = headgroups.add(wo, t, v, reviewer, tag, press_name(a), a.get('names'))
            if w_:
                no(w_)
            continue
        if k == 'retype':
            if any(it.get('obj') == target for it in wo.get('retype') or []):
                no('already decided: change it on its card')
                continue
            wo.setdefault('retype', []).append({'obj': target, 'type': v, 'why': why, **tag})
        elif k == 'alt':
            if any(it.get('obj') == target for it in (wo.get('artifacts') or {}).get('elements') or []):
                no('the AI marked this figure as decoration: reject that decision first')
                continue
            if any(it.get('obj') == target for it in wo.get('alt') or []):
                no('already decided: change it on its card')
                continue
            wo.setdefault('alt', []).append({'obj': target, 'alt': v, 'why': why, **ai_mark(t, v), **tag})
        elif k == 'actual_text':
            if any(it.get('obj') == target for it in (wo.get('artifacts') or {}).get('elements') or []):
                no('the AI marked this figure as decoration: reject that decision first')
                continue
            if any(it.get('obj') == target for it in wo.get('actual_text') or []):
                no('already decided: change it on its card')
                continue
            wo.setdefault('actual_text', []).append({'obj': target, 'text': v, 'why': why, **tag})
        elif k == 'decoration':
            if any(it.get('obj') == target for it in (wo.get('artifacts') or {}).get('elements') or []):
                no('the AI marked this figure as decoration: reject that decision first')
                continue
            wo.setdefault('artifacts', {}).setdefault('elements', []).append(
                {'obj': target, 'type': 'Layout', 'label': str(v or '').strip() or 'ornament', 'why': why, **tag}
            )
        elif k == 'page_figures':
            wo.setdefault('page_figures', []).append({'page': target, 'alt': v, 'why': why, **ai_mark(t, v), **tag})
        elif k == 'tables':
            v = v if isinstance(v, dict) else {}
            wo.setdefault('tables', []).append(
                {
                    'obj': target,
                    'header_rows': _int(v.get('header_rows', 0)),
                    'header_cols': _int(v.get('header_cols', 0)),
                    **{
                        f: _int(v[f]) for f in ('title_rows', 'note_rows') if f in v
                    },  # #82: all six reach the work order
                    **{f: _rows(v[f]) for f in ('group_rows', 'repeat_rows') if f in v},
                    'why': why,
                    **tag,
                }
            )
        elif k == 'rolemap':
            wo.setdefault('rolemap', {})[target] = v
        elif k == 'document':
            wo.setdefault('document', {})[target] = v
        elif k == 'ocr_words':
            wo.setdefault('ocr_words', []).append({'id': target, 'reads': v, **tag})
        elif k == 'move_section':  # after the AI's moves; the check refuses overlaps with its reason
            have = readorder.moves(wo)
            if len(have) >= readorder.MAX_MOVES:
                no(
                    f'a work order holds at most {readorder.MAX_MOVES} section moves: change or reject one on its card first'
                )
                continue
            v = v if isinstance(v, dict) else {}
            wo['move_section'] = have + [
                {
                    'pages': [_int(p) for p in (v.get('pages') or [])],
                    'before_page': _int(v.get('before_page')),
                    'why': why,
                    **tag,
                }
            ]
    approvals.settle(wo, additions, refused)
    ruleheads.settle(wo, refused)
    headgroups.settle(wo, refused)
    return refused


def add_form(wo, a, search, reviewer, tag, taken):
    """One "Add a word form" addition into wo's language_parts (#176 round 08, item 13): a form of group "added", tagged
    with the person's language, its rows the places the search gives and the person chose. Returns why it is refused, or
    None. taken: (page, run) -> character ranges of the additions before it, which a later one may not overlap."""
    from review import addform

    v = a.get('value') if isinstance(a.get('value'), dict) else {}
    if search is None:
        return "the PDF's text can't be searched here"
    lang = str(v.get('lang') or '').strip()
    custom = False
    if not langtag.valid_part(lang):
        c = langtag.custom(lang)
        if not c:
            return 'not a language tag the PDF can take'
        lang, custom = c, not langtag.valid_part(c)
    form = addform.norm(a.get('target'))
    res = search.find(form)
    lp0 = wo.get('language_parts') or {}
    released = (
        {
            f.get('key')
            for f in (lp0.get('forms') or [])
            if isinstance(f, dict) and f.get('key') and not f.get('tag') and not f.get('current')
        }
        if langreq.has_forms(lp0)
        else set()
    )  # review 11 L3: forms left untagged as decided block nothing
    rows, why = addform.chosen(res, v, taken=taken, released=released)
    if why:
        return why
    segs = [(r[0], m, x, y) for r in rows for m, x, y in ([[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1])]
    if any(x <= y_ and x_ <= y for pg_, m, x, y in segs for x_, y_ in taken[(pg_, m)]):
        return 'overlaps another added word form'
    lp = wo.get('language_parts')
    if langreq.has_forms(lp):  # review 09 M1: against the work order as decided, so a form a person
        fs_ = lp.get('forms') or []  # tagged after the search ("Change Language") still blocks it
        for pg_, sg_, fi_ in langreq.rows(lp):
            f_ = fs_[fi_] if 0 <= fi_ < len(fs_) else {}
            if not f_.get('tag') or f_.get('decided') == 'added':
                continue
            if any(pg_ == p2 and m == m2 and x <= b2 and a2 <= y for p2, m, x, y in segs for m2, a2, b2 in sg_):
                return f'overlaps the word form "{f_.get("form")}", which ' + (
                    'you tagged' if f_.get('decided') == 'changed' else 'is tagged'
                )
    if lp is None:
        lp = wo['language_parts'] = {'version': 2, 'forms': [], 'parts': []}
    elif not langreq.has_forms(lp):
        return "this run's language tags are in an older form"
    for pg_, m, x, y in segs:
        taken[(pg_, m)].append((x, y))
    fi = len(lp['forms'])
    lp['forms'].append(
        {
            'key': f'added|{form}',
            'form': form,
            'group': 'added',
            'class': ['added'],
            'lang': lang,
            'tag': True,
            'places': len(rows),
            'decided': 'added',
            'added': {'by': (reviewer or '').strip() or None, 'on': v.get('added_on')},
            **({'custom': True} if custom else {}),
            **({'note': a['note']} if a.get('note') else {}),
            **tag,
        }
    )
    for r in rows:
        if isinstance(r[1], int):
            lp['parts'].append([r[0], r[1], r[2], r[3], fi])
        else:
            lp['parts'].append([r[0], r[1], fi] + ([r[2]] if len(r) > 2 else []))
            lp['version'] = 3
    return None


# #215 part 2: words only a person's correction of the OCR text holds, as rows of the "Languages" section. They are found
# when the correction is saved (and when the review page opens), by the finder on that page with the correction
# (lib/langcands.corrected_words: the pairing apply.py writes), never from the review's OCR text, which can't hold them.
# They are not saved anywhere of their own: the corrections are (the intake), and the rows are found from them again.
FOUND_IN = 'correction'


def correction_forms(pdf, corrections, lp, doc_lang=None):
    """The word forms that only a correction holds: [{key, form, group, class, places, pages}], the places in the finder's
    shape, on the OCR characters (a corrected word is its whole run; a word the OCR missed is a phrase on the word before
    it, the run it is written into). A form is new when the finder does not find it on that page without the correction
    and its key (the language step's: group|form) is not already in lp, the work order's language_parts (those keep
    their decisions). A stale correction (lib/ocrfix.stale) holds none: apply.py leaves it out. [] when lp has no forms
    (the language step did not run) or there are no corrections."""
    if not langreq.has_forms(lp) or not corrections or not pdf or not os.path.isfile(pdf):
        return []
    from lib import pikeloops, plumb_fix, plpages, langcands  # noqa: F401  plumb_fix before pdfplumber reads a page
    import pikepdf

    have = {k for f in lp.get('forms') or [] if isinstance(f, dict) for k in [f.get('key'), *(f.get('trimmed') or [])]}
    out = collections.OrderedDict()
    PL = plpages.Lazy(pdf)
    try:
        with pikepdf.open(pdf) as pk:
            for c in corrections:
                p = c.get('page')
                if (
                    not isinstance(p, int)
                    or isinstance(p, bool)
                    or not 1 <= p <= len(PL.pages)
                    or not str(c.get('text') or '').strip()
                ):
                    continue
                before = langcands.book(PL, pages={p}, doc_lang=doc_lang, pdf=pk)
                after = langcands.book(
                    PL, pages={p}, doc_lang=doc_lang, pdf=pk, spoken={'corrected': {p: ocrfix.texts(c)}}
                )
                old = {f'{f["group"]}|{f["form"]}' for f in langreq.forms(before['places'])}
                for f in langreq.forms(after['places']):
                    k = f'{f["group"]}|{f["form"]}'
                    if f['group'] == 'existing' or k in old or k in have:
                        continue
                    e = out.setdefault(
                        k,
                        {
                            'key': k,
                            'form': f['form'],
                            'group': f['group'],
                            'class': f['class'],
                            'places': [],
                            'pages': [],
                        },
                    )
                    if (
                        'snippet' not in e
                    ):  # the words around its first place, the corrected words (as the step's contexts)
                        q = next((x for x in f['places'] if x.get('w0') is not None), None)
                        if q is not None:
                            e['snippet'] = langreq.place_text(q, after['words'])[:2000]
                    e['places'] += f['places']
                    if p not in e['pages']:
                        e['pages'].append(p)
    finally:
        PL.close()
    return list(out.values())


def add_correction_rows(ai_wo, found):
    """Each form correction_forms found, appended to ai_wo's language_parts as a form a person decides (`person`, no AI
    language, `found_in`: correction, `corrected_pages`), its places as rows in the shape the language step writes
    (langreq.to_rows). Undecided, it is not tagged; "Change Language" tags it at Finish like any other row."""
    lp = ai_wo.get('language_parts')
    if not langreq.has_forms(lp):
        return
    for e in found:
        i = len(lp['forms'])
        lp['forms'].append(
            {
                'key': e['key'],
                'form': e['form'],
                'group': e['group'],
                'class': e['class'],
                'lang': None,
                'confidence': None,
                'why': None,
                'tag': False,
                'person': True,
                'places': len(e['places']),
                'found_in': FOUND_IN,
                'corrected_pages': sorted(e['pages']),
                **({'snippet': e['snippet']} if e.get('snippet') else {}),
            }
        )
        for p in e['places']:
            if p.get('segments'):
                lp['parts'].append(
                    [p['page'], [list(x) for x in p['segments']], i] + ([list(p['breaks'])] if p.get('breaks') else [])
                )
                lp['version'] = 3
            else:
                lp['parts'].append([p['page'], p['mcid'], p['first'], p['last'], i])


def drop_correction_rows(ai_wo):
    """Takes the rows add_correction_rows added out of ai_wo's language_parts again (they come last), so they can be found
    anew after a correction is saved, edited or removed."""
    lp = ai_wo.get('language_parts')
    if not langreq.has_forms(lp):
        return
    keep = [i for i, f in enumerate(lp['forms']) if not (isinstance(f, dict) and f.get('found_in') == FOUND_IN)]
    if len(keep) == len(lp['forms']):
        return
    new = {o: n for n, o in enumerate(keep)}
    parts = []
    for r in lp['parts']:
        page, segs, *fi = langreq.parse_row(r)
        if page is None or not fi:
            parts.append(r)
            continue
        if fi[0] not in new:
            continue
        r = list(r)
        if len(r) == 5:
            r[4] = new[fi[0]]
        else:
            r[2] = new[fi[0]]
        parts.append(r)
    lp['forms'] = [lp['forms'][i] for i in keep]
    lp['parts'] = parts


def correction_items(ai_wo, digest):
    """The review page's rows for the forms add_correction_rows added (build_items' own rows, those only)."""
    return [
        it
        for it in build_items(ai_wo, digest)
        if it.get('kind') == LANG_KIND and (it.get('context') or {}).get('found_in') == FOUND_IN
    ]


def rewritten_pages(ai_wo, digest):
    """The pages apply.py rewrites from OCR (page readings, and the pages of OCR words given a reading): no language tag
    on part of a word there (#215: apply.py refuses part of a rewritten word only; the review predicts it page-wide)."""
    words = {w.get('id'): w for w in (digest or {}).get('ocr_words') or [] if isinstance(w, dict)}
    out = {
        r.get('page')
        for r in (ai_wo or {}).get('page_readings') or []
        if isinstance(r, dict) and isinstance(r.get('page'), int)
    }
    for w in (ai_wo or {}).get('ocr_words') or []:
        if isinstance(w, dict) and w.get('reading'):
            pg = (words.get(w.get('id')) or {}).get('page')
            if isinstance(pg, int):
                out.add(pg)
    return out


def lang_untaggable(
    R: str,
    run_dir: str | None,
    data: dict[str, Any],
    ai_wo: dict[str, Any],
    digest: dict[str, Any],
    items: list | None,
    trouble: list | None = None,
) -> dict[str, Any]:
    """Review 25 A, E (Patrick's rule): the places of each language row that a tag can't reach, and the runs the search
    greys. With a result (Review again): the executor's own refusals and the places its fixed rule's runs hold, exact, for
    the word forms it tagged (lib/langresult.py); for the others (a form the AI left untagged that a person may tag) the
    result's tag tree, walked once (spoken text, Figure, Formula). Before a result: predicted from the review's PDF (its own
    spoken text, Figure, Formula) and the pages rewritten from OCR; where a tag would change how the page looks, and where
    the work order's spoken text keeps a whole element (#180), are known only after the PDF is processed. → {'result', 'exact', 'runs': {(page, MCID): words},
    'rows': {form key: [{'id': place id, 'page', 'why': words, 'heading'?, 'rule'?}]}}.
    trouble: a list that gets a word for each thing that could not be read (review/ahead.py keeps no such answer)."""
    from lib import langboxes, langresult, langtrial

    trouble = [] if trouble is None else trouble
    rec = load(os.path.join(run_dir, 'record.json')) if run_dir and run_dir != R else None
    out_pdf = ((rec or {}).get('document') or {}).get('output') if isinstance(rec, dict) else None
    res, walk, local_rules, result = None, {}, {}, bool(out_pdf and os.path.isfile(os.path.join(run_dir, out_pdf)))
    try:
        if result:
            walk = langboxes.untaggable_runs(os.path.join(run_dir, out_pdf))
            res = langresult.read(
                (rec.get('workorder') or {}).get('language_parts'), (rec.get('apply') or {}).get('language_parts')
            )
        else:  # #180, review 02 H3 (Patrick): the work order's spoken text no longer covers a
            walk = langboxes.untaggable_runs(
                data.get('pdf')
            )  # whole element, and where it falls back is known only after the
            # PDF is processed (merges and links aren't applied to the review's PDF); #187
            res = langtrial.read_trial(R, data.get('pdf'), ai_wo)
            if res is None:
                local_rules = langtrial.predict_local_rules(data.get('pdf'), ai_wo)
    except Exception as e:
        walk = walk or {}
        trouble.append(type(e).__name__)
    rewritten = rewritten_pages(ai_wo, digest)
    words = lambda why, hd=False: langresult.why_words(why, hd)
    _pc = {}

    def part_on(pg, m, a, b):
        """Part of its run, read from the review's PDF (only for rows on a page rewritten from OCR)."""
        from . import addform

        if pg not in _pc:
            try:
                from lib import plpages

                if 'pl' not in _pc:
                    _pc['pl'] = plpages.Pages(data.get('pdf'))
                _pc[pg] = _pc['pl'].pages[pg - 1].chars
            except Exception as e:
                _pc[pg] = None
                trouble.append(type(e).__name__)
        return True if _pc[pg] is None else addform.part_of_run(_pc[pg], m, a, b)

    lp = (ai_wo or {}).get('language_parts') or {}
    forms = lp.get('forms') or []
    rows_of = collections.defaultdict(list)
    for pg, segs, fi in langreq.rows(lp):
        rows_of[fi].append((pg, segs))
    exact = bool(res and res['exact'])
    out, joined, part = {}, {}, {}
    for it in items or []:
        if it.get('kind') != LANG_KIND:
            continue
        c = it.get('context') or {}
        key = c.get('form_key')
        fi = (it.get('loc') or [None, None, None])[2]
        if not key or not isinstance(fi, int) or c.get('current'):
            continue
        lst = []
        e = res['forms'].get(key) if exact else None
        for pg, segs in rows_of.get(fi, []):
            pid = langreq.row_id(pg, segs)
            w = walk.get((pg, segs[0][0]))
            if e is not None and pid in e['pages']:
                if pid in e['joined']:
                    joined.setdefault(key, []).append(pid)  # review 27 B: one word with another half
                if pid in e['part']:
                    part.setdefault(key, []).append(
                        {'id': pid, 'page': pg, **e['part'][pid], 'why': words(e['part'][pid]['why'])}
                    )
                if pid in e['refused']:
                    why = e['refused'][pid]
                    hd = bool(w and w[1]) if why == langreq.SPOKEN_WHY else False
                    lst.append({'id': pid, 'page': pg, 'why': words(why, hd), **({'heading': True} if hd else {})})
                elif pid in e['rule']:
                    lg = e['rule'][pid]
                    lst.append(
                        {
                            'id': pid,
                            'page': pg,
                            'why': langresult.RULE_WHY.format(
                                script='Hangul' if str(lg).startswith('ko') else 'kana', lang=langtag.name(lg) or lg
                            ),
                            'rule': lg,
                        }
                    )
                continue
            hit = next((walk[(pg, sg[0])] for sg in segs if (pg, sg[0]) in walk), None)
            if hit:
                lst.append(
                    {'id': pid, 'page': pg, 'why': words(hit[0], hit[1]), **({'heading': True} if hit[1] else {})}
                )
            elif pg in rewritten and any(
                part_on(pg, m, a, b) for m, a, b in segs
            ):  # #215: whole words are tagged there
                lst.append({'id': pid, 'page': pg, 'why': words('text rewritten from OCR: whole pieces of text only')})
            else:
                rlg = next((local_rules[(pg, sg[0])] for sg in segs if (pg, sg[0]) in local_rules), None)
                if rlg:
                    lst.append(
                        {
                            'id': pid,
                            'page': pg,
                            'why': langresult.RULE_WHY.format(
                                script='Hangul' if str(rlg).startswith('ko') else 'kana', lang=langtag.name(rlg) or rlg
                            ),
                            'rule': rlg,
                        }
                    )
        if lst:
            out[key] = lst
    added, added_more = {}, {}  # review 25 C9: earlier additions ("Added by a Person"), from the result
    for k, e in res['forms'].items() if exact else ():
        if not str(k).startswith('added|'):
            continue
        lst = []
        jn = list(e['joined'])  # review 29 N1: a broken word's second half, and places tagged in part
        pt = [{'id': pid, 'page': e['pages'][pid], **v, 'why': words(v['why'])} for pid, v in e['part'].items()]
        if jn or pt:
            added_more[str(k).split('|', 1)[1]] = {'joined': len(jn), 'part': pt}
        for pid in e['places']:
            pg = e['pages'][pid]
            try:
                w = walk.get((pg, int(pid.split(':', 1)[1].split('.', 1)[0])))
            except (ValueError, IndexError):
                w = None
            if pid in e['refused']:
                why = e['refused'][pid]
                hd = bool(w and w[1]) if why == langreq.SPOKEN_WHY else False
                lst.append({'id': pid, 'page': pg, 'why': words(why, hd), **({'heading': True} if hd else {})})
            elif pid in e['rule']:
                lg = e['rule'][pid]
                lst.append(
                    {
                        'id': pid,
                        'page': pg,
                        'why': langresult.RULE_WHY.format(
                            script='Hangul' if str(lg).startswith('ko') else 'kana', lang=langtag.name(lg) or lg
                        ),
                        'rule': lg,
                    }
                )
        if lst:
            added[str(k).split('|', 1)[1]] = lst
    return {
        'result': result,
        'exact': exact,
        'runs': {k: words(v[0], v[1]) for k, v in walk.items()},
        'rows': out,
        'added': added,
        'added_more': added_more,
        'joined': joined,
        'part': part,
    }


def mark_spoken(items, R, run_dir):
    """#180, review 02 L5: with a result, each "Spoken text" row's context gets `placed`, where the executor put that spoken
    text (on the corrected words only, not needed, or the whole element and why), from the result's record. #224: each OCR
    word's, how many of its places have the printed spelling and which pages are left."""
    rec = load(os.path.join(run_dir, 'record.json')) if run_dir and run_dir != R else None
    atc = ((rec or {}).get('apply') or {}).get('actual_text_checked') or {} if isinstance(rec, dict) else {}
    sp = ((rec or {}).get('apply') or {}).get('spoken_text') or {} if isinstance(rec, dict) else {}
    by = {
        x.get('obj'): x for x in (sp.get('items') or []) + (atc.get('accepted_different') or []) if isinstance(x, dict)
    }
    ow = ((rec or {}).get('apply') or {}).get('ocr_words') or {} if isinstance(rec, dict) else {}
    forms = {x.get('text'): x for x in ow.get('by_form') or [] if isinstance(x, dict)}
    single = {x['id']: x['outcome'] for x in ow.get('by_place') or []}
    for it in items or []:
        if it.get('key') == 'ocr_places':
            says = ocrwords.PLACE_SAYS.get(single.get(it['context'].get('word_id')))
            if says:
                it['context']['placed'] = says
            else:
                it['context'].pop('placed', None)
            continue
        if it.get('key') not in ('actual_text', 'ocr_words'):
            continue
        c = it.setdefault('context', {})
        word = it['key'] == 'ocr_words'
        x = forms.get(it.get('before')) if word else by.get(c.get('obj'))
        if rec is not None and x is not None:
            c['placed'] = (ocrwords if word else spokenwords).placed_words(x)
        else:
            c.pop('placed', None)


def mark_untaggable(items, ut):
    """Review 25: each language row's context gets `untag` (lang_untaggable's list for its form) and `ptag`, its places a
    tag can reach (the rows it has, less those)."""
    for it in items or []:
        c = it.get('context') or {}
        if it.get('kind') != LANG_KIND:
            continue
        lst = (ut or {}).get('rows', {}).get(c.get('form_key')) or []
        if lst:
            c['untag'] = lst
        else:
            c.pop('untag', None)
        jn = (ut or {}).get('joined', {}).get(
            c.get('form_key')
        ) or []  # review 27: a broken word's second half is not a place of its own
        pt = (ut or {}).get('part', {}).get(c.get('form_key')) or []  # ... and a place tagged in part is tagged
        for k_, v_ in (('joined', jn), ('part', pt)):
            if v_:
                c[k_] = v_
            else:
                c.pop(k_, None)
        c['ptag'] = max((c.get('places') or 0) - len(lst) - len(jn), 0)


def mark_correction_untaggable(items, ai_wo, ut):
    """#215: mark newly added "Found in OCR Corrections" rows against ut['runs'] (no extra tag-tree walk), updating
    ut['rows'] for their form keys and calling mark_untaggable."""
    runs = (ut or {}).get('runs') or {}
    rows_map = ut.setdefault('rows', {}) if isinstance(ut, dict) else {}
    lp = (ai_wo or {}).get('language_parts') or {}
    rows_of = collections.defaultdict(list)
    for pg, segs, fi in langreq.rows(lp):
        rows_of[fi].append((pg, segs))
    for it in items or []:
        if it.get('kind') != LANG_KIND:
            continue
        c = it.get('context') or {}
        key = c.get('form_key')
        fi = (it.get('loc') or [None, None, None])[2]
        if not key or not isinstance(fi, int):
            continue
        lst = []
        for pg, segs in rows_of.get(fi, []):
            hit = next((runs[(pg, sg[0])] for sg in segs if (pg, sg[0]) in runs), None)
            if hit:
                lst.append({'id': langreq.row_id(pg, segs), 'page': pg, 'why': hit})
        if lst:
            rows_map[key] = lst
        else:
            rows_map.pop(key, None)
    mark_untaggable(items, ut)


def corrections_now(run_dir):
    """#215: the run's corrections of the OCR text as {page: {text, base, start}} (run_dir/_intake/intake.json, review/ocr.py),
    the ones apply.py attaches at Finish."""
    from review import ocr as O

    return {
        c['page']: ocrfix.texts(c)
        for c in O.corrections(load(os.path.join(run_dir, '_intake', 'intake.json')) or {})
        if c['text'].strip()
    }


def word_form_search(R, run_dir, data, ai_wo, digest, items, untag=None):
    """The review server's "Add a word form" search (review/addform.Search) for this review: the PDF the decisions are made
    on, the AI's language_parts (forms already listed, rows not to overlap), the page labels, the word forms held back
    (the language step's list, and every candidate the audit found that the list lacks), the pages apply.py rewrites
    from OCR (page readings, and the pages of OCR words given a reading), the document's language, and where each row
    sits on the page (its fold and its place there)."""
    from review import addform

    labels = _index(digest)[0]
    lp = ai_wo.get('language_parts') or {}
    have = (
        {addform.key(f.get('form')) for f in (lp.get('forms') or []) if isinstance(f, dict)}
        if langreq.has_forms(lp)
        else set()
    )
    held = [h for h in (held_back_info(R, run_dir) or {}).get('forms') or [] if isinstance(h, str)]
    lfi = language_filter_info(R, run_dir) or {}
    filtered_keys = {
        addform.key(x.get('form'))
        for x in ((lfi.get('ocr_misreads') or {}).get('forms') or [])
        if isinstance(x, dict) and x.get('form')
    }
    for smp in ((lfi.get('excluded') or {}).get('samples') or {}).values():
        if isinstance(smp, list):
            for s in smp:
                if isinstance(s, dict) and s.get('form'):
                    filtered_keys.add(addform.key(s['form']))
                elif isinstance(s, str):
                    filtered_keys.add(addform.key(s))
    lc = load(os.path.join(R, '_audit', 'lang_candidates.json')) or load(
        os.path.join(run_dir or R, '_audit', 'lang_candidates.json')
    )
    if isinstance(lc, dict) and not lfi:
        held += [f['form'] for f in langreq.forms(lc.get('places') or []) if addform.key(f['form']) not in have]
    elif isinstance(lc, dict) and lfi:
        held_keys = {addform.key(h) for h in held}
        held += [
            f['form']
            for f in langreq.forms(lc.get('places') or [])
            if addform.key(f['form']) not in have
            and addform.key(f['form']) not in filtered_keys
            and addform.key(f['form']) in held_keys
        ]
    words = {w.get('id'): w for w in digest.get('ocr_words') or [] if isinstance(w, dict)}
    rewritten = {
        r.get('page')
        for r in ai_wo.get('page_readings') or []
        if isinstance(r, dict) and isinstance(r.get('page'), int)
    }
    rewritten |= {w['page'] for w in ai_wo.get('ocr_places') or []}
    for w in ai_wo.get('ocr_words') or []:
        if isinstance(w, dict):
            rewritten |= {p for p in (words.get(w.get('id')) or {}).get('pages') or [] if isinstance(p, int)}
    where = {}
    for g in language_summary(items)['groups']:
        for n_, i in enumerate(g['ids']):
            where[i] = {'id': i, 'group': g['group'], 'index': n_}
    forms = lp.get('forms') or []

    def row_of(f):
        i = next((k for k, x in enumerate(forms) if x is f), None)
        return where.get(f'language:{f.get("key") or i}')

    return addform.Search(
        data.get('pdf'),
        lp,
        labels=labels,
        held=held,
        rewritten=rewritten,
        doc_lang=(ai_wo.get('document') or {}).get('lang'),
        row_of=row_of,
        untag=(untag or {}).get('runs'),  # review 25 E: the server's one walk (N2)
        corrected=corrections_now(run_dir or R),
    )  # #215: words only a correction holds are found too


BULK_ACTS = (
    'bulk',
    'readings',
    'printed_reading',
    'pidgin',
)  # the review page's group-approval buttons (round 34: one Undo each)


def bulk_undo_record(x):
    """Round 34 (Patrick): the review page's record of each group approval's last use, {language: {button: [row ids]}},
    kept in the session's draft so its "Undo (N)" survives a reload. Only what has that shape is kept (the four buttons,
    row ids as text, sizes bounded); anything else is dropped, so a draft without it loads with no Undo."""
    if not isinstance(x, dict):
        return None
    out = {}
    for g, acts in list(x.items())[:200]:
        if not isinstance(g, str) or len(g) > 200 or not isinstance(acts, dict):
            continue
        a = {
            k: [i for i in v if isinstance(i, str) and len(i) <= 400][:50000]
            for k, v in acts.items()
            if k in BULK_ACTS and isinstance(v, list)
        }
        a = {k: v for k, v in a.items() if v}
        if a:
            out[g] = a
    return out or None


def two_windows_record(x):
    """The open differences between two windows of one review, {'open': [{key, now}]}, kept with the draft so that every window shows them and
    "Finish review" waits for them: key, the piece of the review that was decided differently (review/page.html twParts); now, the choice that is not saved
    (None: taken away). None when none is open; a draft from before this was added has none."""
    rows = x.get('open') if isinstance(x, dict) else None
    out = (
        [
            {'key': o['key'], 'now': o.get('now')}
            for o in rows
            if isinstance(o, dict) and isinstance(o.get('key'), str) and o['key']
        ]
        if isinstance(rows, list)
        else []
    )
    return {'open': out} if out else None


def released_keys(items, decisions):
    """The keys of the word forms a reviewer has decided to leave untagged ("Leave untagged" on a form the AI tagged, or
    approving a form the AI left untagged), which no longer block an addition's place (review 11 L3). A form the PDF
    already tags, or one not decided yet, stays as it is."""
    out = []
    for it in items or []:
        if it.get('kind') != LANG_KIND:
            continue
        c = it.get('context') or {}
        d = (decisions or {}).get(it['id']) or {}
        st = d.get('status')
        if c.get('current') or not c.get('form_key'):
            continue
        if st == 'rejected' or (st == 'approved' and not it.get('ai') and not c.get('suggest')):
            out.append(c['form_key'])
    return out


VARIES_LINE = (
    'The AI was unsure: this word form is a name in some places and a word in others. Select the places to tag.'
)


def varies_places(lp, it, search):
    """Round 18 (Patrick): a row the AI answered "varies" lists its own places for a person to choose: [{id, page, label,
    context}] in the form's order, each with the words around it when the search finds it (context ['before', 'form',
    'after'] as "Add a word form" shows it), else '' (the page still names it). Round 21 (Patrick): every other row's
    "Places" fold lists them the same way (all ticked there), without the "varies" line."""
    fi = (it.get('loc') or [None, None, None])[2]
    forms = (lp or {}).get('forms') or []
    if not isinstance(fi, int) or not 0 <= fi < len(forms):
        return {'places': [], 'total': 0}
    f = forms[fi]
    try:
        res = search.occurrences(f.get('form') or '') if search is not None else {}
    except Exception:
        res = {}
    found = {p['id']: p for p in res.get('places') or []} if res.get('state') == 'found' else {}
    labels = getattr(search, 'labels', {}) or {}
    mine = [(pg, segs) for pg, segs, fi_ in langreq.rows(lp) if fi_ == fi]
    ids = {langreq.row_id(pg, segs) for pg, segs in mine}
    # review 19 L2: one occurrence the search reads as several rows (a word broken at a line end: its two halves) is one
    # entry, its id the rows' ids joined by ";", so its halves are ticked together, never half a word
    occ_of = {}
    for sp in found.values():
        rids = [
            langreq.row_id(r[0], [[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1]) for r in sp.get('rows') or []
        ]
        if len(rids) > 1 and set(rids) <= ids:
            for x in rids:
                occ_of[x] = (';'.join(rids), sp)
    out, seen = [], set()
    for pg, segs in mine:
        pid = langreq.row_id(pg, segs)
        oid, sp = occ_of.get(pid) or (pid, found.get(pid) or {})
        if oid in seen:
            continue
        seen.add(oid)
        ut = {u['id']: u for u in (it.get('context') or {}).get('untag') or []}
        spk = next((ut[x] for x in oid.split(';') if x in ut), None)  # review 25: either half of a broken word
        out.append(
            {
                'id': oid,
                'page': pg,
                'label': sp.get('label') or labels.get(pg) or labels.get(str(pg)),
                'context': sp.get('context') or '',
                **(
                    {'italic': sp['italic']} if 'italic' in sp else {}
                ),  # round 30 (+ mixed italics): bool or [[chunk, bool], ...]
                **(
                    {
                        'untag': {
                            'why': spk['why'],
                            **({'heading': True} if spk.get('heading') else {}),
                            **({'rule': spk['rule']} if spk.get('rule') else {}),
                        }
                    }
                    if spk
                    else {}
                ),
            }
        )  # review 25: no box, why
    return {
        'places': out,
        'total': len(out),
        **({'line': VARIES_LINE} if f.get('why') == 'varies' and not (it.get('context') or {}).get('suggest') else {}),
    }


def word_form_view(res, others=(), search=None, released=()):
    """A search's answer for the page: the first addform.SHOWN places (no rows: the page names places by id), with how
    many more there are. others: the reviewer's other additions ({target, value}); a place inside one of theirs can't be
    ticked (round 08b)."""
    from review import addform

    res = addform.release(res, released)
    if others and search is not None:
        k = addform.key(res.get('form'))
        taken = []
        for a in others:
            if addform.key(a.get('target')) == k:
                continue
            rows, why = addform.chosen(
                search.find(a['target']), a.get('value') if isinstance(a.get('value'), dict) else {}
            )
            if not why:
                taken.append((addform.norm(a['target']), rows))
        res = addform.mark_taken(res, taken)
    r = dict(res)
    if r.get('places') is not None:
        r['more'] = max(0, len(r['places']) - addform.SHOWN)
        r['places'] = [{k: v for k, v in p.items() if k != 'rows'} for p in r['places'][: addform.SHOWN]]
    return r


def added_totals(saved, items, search, base_more=None):
    """UI Fix 3 (review 02 L2): copy base_more (untag['added_more']) without mutating nested dicts, and fill 'total'
    taggable places via addform.Search for any older saved 'language_form' addition lacking a positive value.total.
    search may be a Search instance or a zero-arg factory, called lazily only when an older addition needs it."""
    out = {k: dict(v) for k, v in (base_more or {}).items() if isinstance(v, dict)}
    adds = (
        [
            a
            for a in (saved.get('additions') or [])
            if isinstance(a, dict)
            and a.get('kind') == 'language_form'
            and isinstance(a.get('target'), str)
            and a['target'].strip()
        ]
        if isinstance(saved, dict)
        else []
    )

    def has_total(a):
        t_ = (a.get('value') or {}).get('total') if isinstance(a.get('value'), dict) else None
        return not isinstance(t_, bool) and isinstance(t_, (int, float)) and t_ > 0

    need = [a for a in adds if not has_total(a)]
    if not need:
        return out
    s = search() if callable(search) else search
    if s is None:
        return out
    decs = saved.get('decisions') if isinstance(saved.get('decisions'), dict) else {}
    released = released_keys(items, decs)
    for a in need:
        t = a['target']
        others = [x for x in adds if x is not a and x.get('target') != t]
        try:
            res = word_form_view(s.find(t), others, s, released)
            if res.get('state') == 'found' and isinstance(res.get('ok'), int) and res['ok'] > 0:
                out.setdefault(t, {})['total'] = res['ok']
        except Exception:
            pass
    return out


def auto_rows(R, data, ai, digest, run_dir=None):
    """The cards that the PDF itself proves (lib/autoclear.py evidence()), {card: row}, kept in R/_audit; {} for a PDF edited by hand, whose cards a person
    looks at one by one. run_dir: the finished run a review starts from again."""
    if (data or {}).get('hand_edit'):
        return {}
    adds = [
        t
        for k, ts in (data.get('addable') or {}).items()
        if k not in (headgroups.KIND, ruleheads.KIND)
        for t in ts or []
    ]
    last = (
        load(os.path.join(run_dir, 'record.json'))
        if run_dir and os.path.realpath(run_dir) != os.path.realpath(R)
        else None
    )
    try:
        rows = autoclear.kept(
            os.path.join(R, '_audit'),
            [it for it in data['items'] if it.get('kind') != LANG_KIND],
            digest,
            ai,
            (data.get('reading_order') or {}).get('dryrun') or {},
            data.get('pdf'),
            adds,
            _index(digest)[0],
            last,
        )
        numbers = provennumbers.cards(adds)
        if numbers and not autoclear.source_fits(
            data.get('pdf'), digest, ai
        ):  # the offer was marked for the PDF that lay here then
            numbers = {}
        return {**rows, **numbers}
    except Exception:  # nothing is proven: every card waits for a person
        return {}


def suggested_job(R, data, ai, digest, auto=()):
    """What lib/c2groups.py kept() needs for "Suggested Groups". auto: the cards that are applied automatically, which stand in no group."""
    return {
        'folder': os.path.join(R, '_audit'),
        'path': data.get('pdf'),
        'items': [it for it in data['items'] if not (it.get('context') or {}).get('suggest')],
        'digest': digest,
        'ai': ai,
        'trial': (data.get('reading_order') or {}).get('dryrun') or {},
        'contexts': language_contexts(R) or language_contexts(os.path.dirname(os.path.normpath(R))),
        'lines': group_lines(R),
        'addable': [t['target'] for t in (data.get('addable') or {}).get('retype') or []],
        'taken': sorted(auto),
    }


def unreviewed(items, decisions, dict_state=None, ai_wo=None, auto=()):
    """auto: the cards applied automatically (autoclear.current()), which nobody has to decide."""
    out = [
        it['id']
        for it in items
        if it['id'] not in auto
        and not (it.get('context') or {}).get('suggest')  # #227 (291): the optional fold holds nothing back
        and (
            not (decisions.get(it['id']) or {}).get('status')
            or (it.get('kind') == LANG_KIND and not group_ok(it, decisions.get(it['id'])))
        )
    ]  # #124: a group approval it doesn't qualify for
    dr = ((ai_wo or {}).get('language_parts') or {}).get('dictionary_rule') if isinstance(ai_wo, dict) else None
    if isinstance(dr, dict):
        ds = dict_state if isinstance(dict_state, dict) else {}
        if not (ds.get('confirmed') or ds.get('declined')):
            out.append('dictionary_rule')
    return out


# ------------------------------------------------------------------ #162 dictionary rule, excluded forms, OCR misreads
def language_filter_info(R, run_dir=None):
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


def candidate_contexts(R, run_dir=None):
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


def dict_rule_record(x):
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


def dictionary_sample(ai_wo, R, run_dir=None, seed=0, n=30, search=None, contexts=None, flt_info=None):
    """Stratified sample of up to n dictionary-rule word forms for review-page inspection (#162).
    Never calls search.occurrences() synchronously: pulls context snippets from language_contexts,
    saved dictionary_sample, _audit/lang_candidates.json, or reviews/_audit/fulltext.json."""
    import random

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
    ctxs = contexts if isinstance(contexts, dict) else language_contexts(run_dir or R)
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


def dictionary_search(ai_wo, query, limit=30):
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


def dictionary_rule_info(ai_wo, R, run_dir=None, saved=None):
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


def apply_dictionary_rule(wo, dict_state, reviewer=None, date=None):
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


def ocr_misreads_page(R, run_dir=None, start=0, n=LANG_PAGE, flt_info=None):
    """Paginated slice of Suspected OCR Misreads (c5) for the review page's informational fold (#162)."""
    fi = flt_info if isinstance(flt_info, dict) else language_filter_info(R, run_dir)
    mis = fi.get('ocr_misreads')
    if not mis or not mis.get('count'):
        return {'total': 0, 'listed': 0, 'start': 0, 'rows': []}
    rows = mis.get('forms') or []
    return {'total': int(mis['count']), 'listed': len(rows), 'start': start, 'rows': rows[start : start + n]}


def excluded_forms_all(R, run_dir=None, flt_info=None):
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


def excluded_index(forms_map):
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


# ------------------------------------------------------------------ gaps
def _level(style, wo, styles):
    st = styles.get(style) or {}
    return (wo.get('rolemap') or {}).get(style) or st.get('maps_to') or style


def heads_of(R, wo, digest):
    """#227 (283): the current result's headings in reading order with wo's choices put in (lib/headlist.py). None in a first review, and for a result
    from before that list was written: then the levels are judged from the digest and the order alone, unless a person made a group of lines headings.
    The audit's file of those lines holds every heading of the PDF, so the list is made from it."""
    _labels, by_obj, styles, *_rest = _index(digest)
    b = load(os.path.join(R, headlist.FILE))
    need = {*headgroups.retypes(wo), *(b or {}).get('types', ())} - {None}
    if any((by_obj.get(o) or {}).get('_from') == 'captions' for o in need):
        by_obj = _index(with_caption_places(R, digest))[
            1
        ]  # a caption that a choice makes a heading goes where it stands
    if headgroups.KEY in wo or need - by_obj.keys():
        rows = (group_lines(R) or {}).get('lines') or []
        rank = {x['obj']: i for i, x in enumerate(rows)}
        split = {
            r.get('obj')
            for it in wo.get(headgroups.KEY) or []
            if isinstance(it, dict)
            for r in it.get('lines') or []
            if isinstance(r, dict) and r.get('cut')
        }
        by_obj = {
            **{x['obj']: x for x in rows if x['obj'] in need},
            **by_obj,
            **{x['obj']: x for x in rows if x['obj'] in split},
        }  # a heading separated from its text is a new tag: its own words, never the whole paragraph's
        if not b and rows:
            b = {
                'rows': [
                    headlist.entry(x['page'], x['text'], x.get('style'), x['level'], x['obj'])
                    for x in rows
                    if x.get('level')
                ],
                'types': {},
                'roles': {},
                'offers': {},
            }
        if b and need & rank.keys() - (b.get('place') or {}).keys():
            b = {**b, 'place': rank}
    return headlist.after(b, wo, by_obj, styles)


H1_RULE = 'A book should have a single H1 heading for its title.'


def _place(key, say, text='', **at):
    return {'key': key, 'say': say, 'text': text, **{k: v for k, v in at.items() if v is not None}}


def _quoted(text):
    return f'"{text}"' if str(text or '').strip() else '(no text)'


def _head_place(h):
    """A heading of the result: its card, or the Add form for one that no choice decides"""
    return {
        'say': _quoted(h['text']),
        **headlist.link(h),
        **({'add': {'kind': 'retype', 'target': h['obj']}} if h.get('obj') and not h.get('card') else {}),
    }


def _skip_links(skips):
    """Two places for each skipped level, the heading before and the one after, with one key: the one after's, so the place
    stays the same (and open) when another heading comes to stand before it. skips: [(key, [(level, place), (level, place)])]"""
    out = []
    for key, ((a, one), (b, two)) in skips:
        no = [f'H{n}' for n in range(a + 1, b)]
        out += [
            {**one, 'key': key, 'level': a},
            {
                **two,
                'key': key,
                'level': b,
                'mid': f'then, with no {", ".join(no[:-1]) + " or " if no[1:] else ""}{no[-1]} between them:',
            },
        ]
    return out


def gaps(wo, digest, ai=None, heads=None):
    """What is still missing once the order is applied: [{id, what, title, rule, links, add?}]. A warning, not a block: the reviewer can
    add what is missing, or finish and say why. add is {kind, target} for the add form. ai: the AI's own order, for what
    a person rejected. heads: heads_of(), which knows the headings that a rule made too.
    `what` is a sentence, which names the first few places. links has every place: {key (the same from one check to the next), say (its row), text (its
    words in `what`, or ''), card?, page?, level?, add?}. A skipped level has two, with one key; the second has `mid`, the words between them."""
    labels, by_obj, styles, figs, pfigs, words, sheet_of = _index(digest)
    out, key = [], headlist.keys(heads or [])
    # H1s: every element of a style at H1, then the retypes moving single elements on or off H1
    h1 = {s: st.get('count') or 0 for s, st in styles.items() if _level(s, wo, styles) == 'H1'}
    n, moved = sum(h1.values()), []
    for it in wo.get('retype') or []:
        x = by_obj.get(it.get('obj')) or {}
        was = _level(x.get('style'), wo, styles) if x.get('style') else None
        if was == 'H1' and it.get('type') != 'H1':
            n -= 1
        if was != 'H1' and it.get('type') == 'H1':
            t = str(x.get('text') or it.get('obj'))
            n += 1
            moved.append(
                _place(
                    it.get('obj'),
                    _quoted(t),
                    f'"{t[:60]}" (PDF p. {x.get("page")})',
                    page=x.get('page'),
                    card=it.get('_card') or f'retype:{it.get("obj")}',
                )
            )
    where = [
        _place(
            f'style:{s}',
            f'Every "{s}" element ({c})',
            f'every "{s}" element ({c})',
            card=f'rolemap:{s}' if s in (wo.get('rolemap') or {}) else None,
        )
        for s, c in h1.items()
        if c
    ] + moved
    ones = headlist.second(heads or [])
    one = {'id': 'h1', 'title': 'H1 Headings', 'rule': H1_RULE}
    if heads is not None:
        n = len(ones)
    if n > 1 and ones:
        out.append(
            {
                **one,
                'what': f'{n} H1s: '
                + '; '.join(headlist.say(h) for h in ones[:6])
                + (f'; and {n - 6} more' if n > 6 else '')
                + f'. {H1_RULE}',
                'links': [{'key': key[id(h)], **_head_place(h)} for h in ones],
            }
        )
    elif n < 1:
        out.append(
            {
                **one,
                'what': 'No H1: once this review is applied, no element is a level-1 heading (the book title). '
                'Add one under Heading or tag change.',
                'add': {'kind': 'retype'},
                'links': [_place('none', 'No heading is an H1 yet', add={'kind': 'retype'})],
            }
        )
    elif n > 1:
        out.append(
            {**one, 'what': f'About {n} H1s: ' + '; '.join(x['text'] for x in where) + f'. {H1_RULE}', 'links': where}
        )
    # figures that end up with no alt or ActualText and are not marked as decoration (#125 M3)
    alt = {it.get('obj') for it in wo.get('alt') or [] if str(it.get('alt') or '').strip()}
    at_objs = {it.get('obj') for it in wo.get('actual_text') or [] if str(it.get('text') or '').strip()}
    deco = {it.get('obj') for it in (wo.get('artifacts') or {}).get('elements') or []} | {
        it.get('obj') for it in wo.get('text_pages') or []
    }  # #227: no picture left to describe
    bare_all = [
        o
        for o, f in figs.items()
        if not str(f.get('alt') or '').strip()
        and not str(f.get('actual_text') or '').strip()
        and o not in alt
        and o not in at_objs
        and o not in deco
    ]
    bare_glyphs = [o for o in bare_all if figs[o].get('glyph_in_text')]
    bare = [o for o in bare_all if not figs[o].get('glyph_in_text')]
    if bare_glyphs:
        pages = sorted({figs[o].get('page') for o in bare_glyphs if isinstance(figs[o].get('page'), int)})
        on = (
            (
                ', on PDF '
                + ', '.join(map(str, pages[:12]))
                + (f' and {len(pages) - 12} more pages' if len(pages) > 12 else '')
            )
            if pages
            else ''
        )
        out.append(
            {
                'id': 'glyphs_without_text',
                'what': f'{len(bare_glyphs)} tiny glyph image{"s" if len(bare_glyphs) != 1 else ""} inside running text '
                'with no spoken text (ActualText)' + on,
                'add': {'kind': 'actual_text', 'target': bare_glyphs[0]},
                'objs': bare_glyphs,
                'title': 'Symbols Without Spoken Text',
                'rule': 'A small picture of a character inside the text requires the words that a screen reader says for it.',
                'links': [
                    _place(o, 'No spoken text', page=figs[o].get('page'), add={'kind': 'actual_text', 'target': o})
                    for o in bare_glyphs
                ],
            }
        )
    if bare:
        # pages, not object numbers (round 24): a person finds a figure by its page; the objects stay in 'objs' for the add form
        pages = sorted({figs[o].get('page') for o in bare if isinstance(figs[o].get('page'), int)})
        on = (
            (
                ', on PDF '
                + ', '.join(map(str, pages[:12]))
                + (f' and {len(pages) - 12} more pages' if len(pages) > 12 else '')
            )
            if pages
            else ''
        )
        out.append(
            {
                'id': 'figures_without_alt',
                'what': f'{len(bare)} figure{"s" if len(bare) != 1 else ""} with no alt text '
                'and not marked as decoration' + on,
                'add': {'kind': 'alt', 'target': bare[0]},
                'objs': bare,
                'title': 'Figures Without Alt Text',
                'rule': 'A figure requires alt text, unless it is only decoration.',
                'links': [
                    _place(o, 'No alt text', page=figs[o].get('page'), add={'kind': 'alt', 'target': o}) for o in bare
                ],
            }
        )
    done = {it.get('page') for it in wo.get('page_figures') or [] if str(it.get('alt') or '').strip()}
    left = [p for p in pfigs if p not in done]
    if left:
        out.append(
            {
                'id': 'page_figures_without_alt',
                'what': f'{len(left)} whole-page figure{"s" if len(left) != 1 else ""} '
                'with no alt text, on PDF '
                + ', '.join(map(str, left[:12]))
                + (f' and {len(left) - 12} more pages' if len(left) > 12 else ''),
                'add': {'kind': 'page_figures', 'target': left[0]},
                'title': 'Whole-Page Figures Without Alt Text',
                'rule': 'A page that is one picture requires alt text.',
                'links': [_place(p, 'No alt text', page=p, add={'kind': 'page_figures', 'target': p}) for p in left],
            }
        )
    out += _gaps_59(wo, digest, by_obj, styles, figs, ai, heads)
    return out


# #59: warnings, not refusals (the review can finish with a reason; the report lists them)
ALT_LONG = 300  # a longer alt text is right as often as not (a map, a diagram): its card says how long it is, and nothing waits for it (wave C2, A2; review/page.html ALT_LONG)
PLACEHOLDER_ALT = re.compile(
    r'(?i)^(an? |the )?(image|figure|fig\.?|picture|pic|photo(graph)?|graphic|illustration|img|placeholder|alt( text)?)( ?\d+)?\.?$'
)
FILE_NAME_ALT = re.compile(r'(?i)^\S+\.(png|jpe?g|gif|tiff?|bmp|svg|webp|eps|psd)$|^(img|dsc|dscn|scan)[_-]?\d+$')


def _norm_words(t):
    return ' '.join(re.sub(r'[^\w]+', ' ', str(t or '').lower()).split())


def alt_problem(alt, near=''):
    """Why alt text says nothing a reader can use, or None: a placeholder word, a file name, the nearby caption repeated
    word for word. Its length is no such reason: a long one can still be used."""
    a = str(alt or '').strip()
    if not a:
        return None
    if PLACEHOLDER_ALT.match(a):
        return 'a placeholder ("' + a[:40] + '")'
    if FILE_NAME_ALT.match(a):
        return 'a file name ("' + a[:40] + '")'
    if len(_norm_words(near)) >= 8 and _norm_words(a) == _norm_words(near):
        return 'only the caption beside it, repeated'
    return None


def _gaps_59(wo, digest, by_obj, styles, figs, ai=None, heads=None):
    out = []
    doc = digest.get('document') or {}
    own = str(doc.get('title') or doc.get('xmp_title') or '').strip()
    t = (wo.get('document') or {}).get('title') if isinstance(wo.get('document'), dict) else None
    title, on_card = (
        {
            'title': 'Document Title',
            'rule': 'A screen reader says the title when the PDF is opened. It should be the one on the title page.',
        },
        {'card': 'document.title'},
    )
    add = {'add': {'kind': 'document', 'target': 'title'}}
    if not (str(t or '').strip() or own):
        out.append(
            {
                'id': 'no_title',
                'what': 'No document title: once this review is applied, the PDF has no title for a screen reader to '
                'announce (WCAG 2.4.2). Add one under Document.',
                **({} if t is not None else add),
                **title,
                'links': [_place('title', 'No title', **(add if t is None else on_card))],
            }
        )
    elif auditrows.title_kept(wo, ai, own):  # #227: it may be right, but no one has said so
        ais = 'title' in (
            (ai or {}).get('document') or {}
        )  # rejected: the title is set on the AI's own card, not added
        out.append(
            {
                'id': 'title_kept',
                'what': ("The AI's title was rejected" if ais else 'The AI set no title')
                + f', so the PDF keeps its own: “{own}”. '
                'Compare it with the title page. To confirm or change it, set the title under Document.',
                **({} if ais else add),
                **title,
                'links': [
                    _place(
                        'title',
                        f'The PDF keeps its own title: “{own}”',
                        'set the title under Document' if ais else '',
                        **(on_card if ais else add),
                    )
                ],
            }
        )
    bad = []  # alt text that says nothing a reader can use
    for it in wo.get('alt') or []:
        if not isinstance(it, dict):
            continue
        f = figs.get(it.get('obj')) or {}
        why = alt_problem(
            it.get('alt'), ((f.get('next') or {}).get('text') if isinstance(f.get('next'), dict) else '') or ''
        )
        if why:
            bad.append((f.get('page'), why, f'alt:{it.get("obj")}'))
    for it in wo.get('page_figures') or []:
        if isinstance(it, dict):
            why = alt_problem(it.get('alt'))
            if why:
                bad.append((it.get('page'), why, f'page_figures:{it.get("page")}'))
    if bad:  # each part links to its card on the page (Patrick, 6l)
        txt = [f'PDF {p}: {w}' if p else w for p, w, _c in bad]
        out.append(
            {
                'id': 'weak_alt',
                'what': f"{len(bad)} alt text{'s' if len(bad) != 1 else ''} a reader can't use: "
                + '; '.join(txt[:6])
                + (f'; and {len(bad) - 6} more' if len(bad) > 6 else '')
                + '. Say what the figure shows.',
                'title': "Alt Texts a Reader Can't Use",
                'rule': 'An alt text should say what the figure shows, not "image", a file name or the caption again. '
                'Fixing it with "Change" or choosing "Reject" closes the gap; "Approve" leaves it open. A rejected figure still requires a new alt text, unless it is only decoration.',
                'links': [
                    _place(c, w[0].upper() + w[1:], t, page=p, card=c, still='still needs change')
                    for t, (p, w, c) in zip(txt, bad)
                ],
            }
        )  # still: said beside an approved one, which stays open
    # heading levels that skip (an H2 followed by an H4), in page order, once the order's retypes and style mappings apply
    retype = {it.get('obj'): it.get('type') for it in wo.get('retype') or [] if isinstance(it, dict)}
    hs, seen = [], set()
    for k in ('headings', 'heading_candidates', 'not_shown_lines', 'elements'):
        for i, x in enumerate(digest.get(k) or []):
            o = x.get('obj')
            if o in seen or (k == 'elements' and o not in retype):
                continue
            lv = retype.get(o) or (
                _level(x.get('style'), wo, styles)
                if k not in ('heading_candidates', 'not_shown_lines')
                else (wo.get('rolemap') or {}).get(x.get('style'))
            )
            if (
                k == 'headings'
                and o not in retype
                and x.get('level')
                and not (wo.get('rolemap') or {}).get(x.get('style'))
            ):
                lv = x['level']
            if isinstance(lv, str) and re.fullmatch(r'H[1-6]', lv) and isinstance(x.get('page'), int):
                seen.add(o)
                hs.append((x['page'], k != 'headings', i, int(lv[1]), x))
    hs.sort(key=lambda h: h[:3])
    skips = [(a, b) for a, b in zip(hs, hs[1:]) if b[3] > a[3] + 1]
    skip = {
        'id': 'heading_skips',
        'title': 'Heading Levels Skipped',
        'rule': 'A screen reader user moves by level, so a skipped level reads as a missing section.',
    }
    if heads is not None:  # #227: from the result's own list. A place that a choice touched comes first
        skips = headlist.skipped(heads)
        near = skips[: headlist.NAMED]
        key = headlist.keys(heads)
        if skips:
            out.append(
                {
                    **skip,
                    'what': f'{len(skips)} heading level{"s" if len(skips) != 1 else ""} skipped: '
                    + '; '.join(f'{headlist.say(a)} then {headlist.say(b)}' for a, b, _t in near)
                    + (f'; and {len(skips) - len(near)} more' if len(skips) > len(near) else '')
                    + '. '
                    + skip['rule'],
                    'links': _skip_links(
                        [(key[id(b)], [(h['level'], _head_place(h)) for h in (a, b)]) for a, b, _t in skips]
                    ),
                }
            )
    elif skips:
        say = lambda h: f'H{h[3]} "{str(h[4].get("text") or "")[:50]}" (PDF {h[0]})'
        place = lambda h: (
            h[3],
            {
                'say': _quoted(h[4].get('text')),
                'text': say(h),
                'page': h[0],
                **({'card': f'retype:{h[4].get("obj")}'} if h[4].get('obj') in retype else {}),
            },
        )
        out.append(
            {
                **skip,
                'what': f'{len(skips)} heading level{"s" if len(skips) != 1 else ""} skipped: '
                + '; '.join(f'{say(a)} then {say(b)}' for a, b in skips[:4])
                + (f'; and {len(skips) - 4} more' if len(skips) > 4 else '')
                + '. '
                + skip['rule'],
                'links': _skip_links([(b[4].get('obj'), [place(a), place(b)]) for a, b in skips]),
            }
        )
    # header columns the executor will refuse (lib/tablegrid.py: a data row with that many cells or fewer)
    tabs = {x['obj']: x for x in tablegroups.all_tables(digest)}
    refuse = []
    for it in wo.get('tables') or []:
        if not isinstance(it, dict) or not isinstance(it.get('header_cols'), int) or it['header_cols'] <= 0:
            continue
        x = tabs.get(it.get('obj')) or {}
        hc = it['header_cols']
        first = (
            int(it.get('title_rows') or 0) + int(it.get('header_rows') or 0)
            if all(isinstance(it.get(k, 0), int) for k in ('title_rows', 'header_rows'))
            else 0
        )
        rows = [
            r for r in (x.get('first_rows') or [])[first:] if isinstance(r, str) and not r.endswith('…')
        ]  # a row the audit clipped (audit.py clip, 100 characters) may hide cells
        if (isinstance(x.get('cols'), int) and x['cols'] <= hc) or any(len(r.split(' | ')) <= hc for r in rows):
            refuse.append(
                (
                    f'PDF {x.get("page")}' if x.get('page') else str(it.get('obj')),
                    f'tables:{it.get("obj")}',
                    x.get('page'),
                    hc,
                )
            )
    if refuse:
        out.append(
            {
                'id': 'header_cols_refused',
                'what': f'{len(refuse)} table{"s" if len(refuse) != 1 else ""} with more header columns '
                'than a row has cells, so the pipeline will refuse the reading: '
                + ', '.join(r[0] for r in refuse[:8])
                + '. Lower the header columns.',
                'title': 'Header Columns',
                'rule': "A table can't have more header columns than a row has cells. Lower the header columns.",
                'links': [
                    _place(c, f'{n} header column{"s" if n != 1 else ""}', t, page=p, card=c) for t, c, p, n in refuse
                ],
            }
        )
    return out


# ------------------------------------------------------------------ diff
def _ident(x):
    if isinstance(x, dict):
        for k in ('obj', 'id', 'page', 'label', 'style', 'what'):
            if x.get(k) is not None:
                return f'{k} {x[k]}'
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def diff(ai, final, where=''):
    """What changed from the AI's order to the reviewed one: [{where, id, change: changed|removed|added, ai, person}]. The
    language step's word forms are left out: the "Languages" section's decisions are counted in language_review, and a
    form's decision would otherwise count as one removed and one added (review 12, M2)."""
    out = []
    if isinstance(ai, dict) and isinstance(final, dict):
        for k in list(ai) + [k for k in final if k not in ai]:
            if not where and (k in workorder_check.META or k in ('language_parts', 'figure_review', restorelines.KEY)):
                continue  # figure_review: what the page showed, no change of its own
            w = f'{where}.{k}' if where else k
            if not where and k in approvals.KEYS:
                out += [
                    {'where': k, 'change': 'added', 'person': approvals.short(k, x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue  # #227: without the book's words
            if not where and k == ruleheads.KEY:
                out += [{'where': k, 'change': 'added', 'person': ruleheads.short(x)} for x in final.get(k) or []]
                continue
            if (
                not where and k == 'figures_stay'
            ):  # #227: one row for each figure a person leaves; none when the whole step is off
                if final.get('fix_figure_order') is not False:
                    out += [
                        {'where': k, 'change': 'added', 'person': {f: x[f] for f in ('page', 'name') if x.get(f)}}
                        for x in final[k]
                    ]
                continue
            if not where and k == keeplines.KEY:
                out += [
                    {'where': k, 'change': 'added', 'person': keeplines.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue
            if (
                not where and k == morenumbers.KEY
            ):  # those applied automatically are nobody's change: review.json lists them under autoclear.KEY
                out += [
                    {'where': k, 'change': 'added', 'person': morenumbers.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or []) and not morenumbers.automatic(x)
                ]
                continue
            if not where and k == latetext.KEY:
                out += [
                    {'where': k, 'change': 'added', 'person': latetext.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue
            if not where and k == headgroups.KEY:
                out += [
                    {'where': k, 'change': 'added', 'person': headgroups.short(x)}
                    for x in final.get(k) or []
                    if x not in (ai.get(k) or [])
                ]
                continue
            if k not in final:
                out.append({'where': w, 'change': 'removed', 'ai': ai[k]})
            elif k not in ai:
                out.append({'where': w, 'change': 'added', 'person': final[k]})
            elif ai[k] != final[k]:
                if isinstance(ai[k], (dict, list)) and type(ai[k]) is type(final[k]):
                    out += diff(ai[k], final[k], w)
                else:
                    out.append({'where': w, 'change': 'changed', 'ai': ai[k], 'person': final[k]})
        return out
    if isinstance(ai, list) and isinstance(final, list):
        said = []
        if (
            where == 'alt'
        ):  # #227: a kept text is the AI's own words, so nobody is said to have written them; an approval changes nothing
            was = {_ident(x): x for x in ai}
            said = [
                {
                    'where': where,
                    'id': _ident(x),
                    'change': 'kept',
                    'ai': {'alt': x.get('alt')},
                    'person': "the AI's text, "
                    + keptscans.signed('kept', x['quote_decision'].get('by'), x['quote_decision'].get('session')),
                }
                for x in final
                if isinstance(x, dict)
                and (x.get('quote_decision') or {}).get('how') == 'kept'
                and (was.get(_ident(x)) or {}).get('alt') == x.get('alt')
            ]
            final = [{k: v for k, v in x.items() if k != 'quote_decision'} if isinstance(x, dict) else x for x in final]
        if said:
            return diff(ai, final, where) + said
        if where == 'retype':  # an approval takes only the pipeline's mark off, which is no change of the decision
            ai, final = (
                [captionlevels.without_mark(x) if isinstance(x, dict) else x for x in rows] for rows in (ai, final)
            )
        ia, ib = [_ident(x) for x in ai], [_ident(x) for x in final]
        if len(set(ia)) != len(ia) or len(set(ib)) != len(ib):  # no usable identity: compare whole items
            ia = [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in ai]
            ib = [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in final]
        A, B = dict(zip(ia, ai)), dict(zip(ib, final))
        for i in ia:
            if i not in B:
                out.append({'where': where, 'id': i, 'change': 'removed', 'ai': A[i]})
            elif A[i] != B[i]:
                fields = (
                    [k for k in set(A[i]) | set(B[i]) if A[i].get(k) != B[i].get(k)]
                    if isinstance(A[i], dict) and isinstance(B[i], dict)
                    else None
                )
                out.append(
                    {
                        'where': where,
                        'id': i,
                        'change': 'changed',
                        'ai': {k: A[i].get(k) for k in fields} if fields else A[i],
                        'person': {k: B[i].get(k) for k in fields} if fields else B[i],
                    }
                )
        out += [{'where': where, 'id': i, 'change': 'added', 'person': B[i]} for i in ib if i not in A]
        return out
    return [] if ai == final else [{'where': where, 'change': 'changed', 'ai': ai, 'person': final}]


# ------------------------------------------------------------------ check and finish
def check(R, wo):
    """The decide.py checks on a reviewed order. The rules about images the model never saw (alt text for a figure
    over --max-images, a reading of an OCR word whose sheet was not sent) are for the model, not for a person, who
    sees the page: they are off here. The AI's own unseen decisions were already dropped by decide.py."""
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    ft = load(os.path.join(R, '_audit', 'fulltext.json')) or {}

    def person(w, drop):  # #227: what only a person decides, against what this review offered
        if w.keys() & approvals.KEYS.keys():
            approvals.check_orders(w, approvals.load(R), drop)
        if ruleheads.KEY in w:
            ruleheads.check_orders(
                w, ((load(os.path.join(R, 'review_items.json')) or {}).get('addable') or {}).get(ruleheads.KIND), drop
            )
        if keeplines.KEY in w:
            keeplines.check_orders(
                w, ((load(os.path.join(R, 'review_items.json')) or {}).get('addable') or {}).get(keeplines.KIND), drop
            )
        if morenumbers.KEY in w:
            morenumbers.check_orders(
                w, ((load(os.path.join(R, 'review_items.json')) or {}).get('addable') or {}).get(morenumbers.KIND), drop
            )
        if latetext.KEY in w:
            latetext.check_orders(
                w,
                [
                    t.get('offer')
                    for t in ((load(os.path.join(R, 'review_items.json')) or {}).get('addable') or {}).get(
                        latetext.KIND
                    )
                    or []
                ],
                drop,
            )
        if headgroups.KEY in w:
            headgroups.check_orders(w, group_lines(R), drop)

    return workorder_check.check(
        wo,
        digest,
        set(),
        {w['id'] for key in ('ocr_words', 'ocr_places') for w in digest.get(key) or []},
        ft.get('reading_order'),
        ft.get('table_layout'),
        person=person,
        as_typed=True,
    )  # the order the page's findings use; each table's cells (#82)


def card_of(items, entry):
    """The id of the card a dropped entry ({where, item, why}) came from, or None: the items under the same key (and field),
    then the one whose target is named in the dropped entry."""
    parts = str(entry.get('where') or '').split('.')
    same = [
        it
        for it in items
        if it['loc']
        and it['loc'][0] == parts[0]
        and (len(parts) < 2 or len(it['loc']) < 2 or str(it['loc'][1]) == parts[1])
    ]
    if len(same) == 1:
        return same[0]['id']
    text = json.dumps(entry.get('item'), ensure_ascii=False)
    hits = [
        it
        for it in same
        if it['id'].partition(':')[2]
        and (
            json.dumps(it['id'].partition(':')[2], ensure_ascii=False) in text
            or json.dumps(it.get('ai'), ensure_ascii=False) == text
        )
    ]
    return hits[0]['id'] if len(hits) == 1 else None


def preview(R, wo):
    """What the check would drop from wo, and the gaps left after it, without changing wo."""
    wo = copy.deepcopy(wo)
    dropped = check(R, wo)
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    return dropped, gaps(wo, digest, heads=heads_of(R, wo, digest))


# ------------------------------------------------------------------ problems: the check's verdict, card by card
# What to do about each reason the check (lib/workorder_check.py) or add_entries gives, for the page: sentence case, no
# file names. Keyed by the reason with its numbers as N (_key); {pages} is the book's page count, {moves} the most
# section moves a work order may hold. A reason with no entry is shown as it is (test_review_core pins that none is missing).
# review 11 M2 (Patrick's wording): one text per finding, each opening with what was found; shown without the generic
# "This is the AI's choice" tail ('tail': False), which repeated its last sentence
ALT_KEEP = 'Keep this text as my choice'  # #227: the button under such a message (review/page.html)


def alt_copies_fix(q):
    """#227: the message on the card of an alt text refused for its copied words (q: keptscans.quote): what was found, the way around
    it, then keeping it where that is offered."""
    pct = keptscans.share_words(q['share'])
    if q['by'] == 'share':
        t = f'{"More than half" if round(100 * q["share"]) > 51 else "About half"} of this alt text ({pct}) repeats words printed on the page (marked above), '
    else:
        t = f'This alt text repeats a passage of {q["run"]} characters printed on the page (marked above, spaces not counted), '
    t += "so it is not written into the PDF. A screen reader may read the marked words twice: here, and in the page's text. "
    if q['keep'] is True:
        t += (
            'To avoid this, select "Change" and take out the marked words. '
            f'If the description needs its quoted words, select "{ALT_KEEP}". '
        )
    elif q['keep'] == 'characters':
        t += (
            "It also holds Chinese, Japanese or Korean characters that the page's OCR text lacks, so it can't be kept as it is. "
            'Select "Change" and describe the picture without them. '
        )
    else:
        t += 'Too much of it is copied for it to be kept as it is. Select "Change" and describe the picture. '
    return t + 'Select "Reject" when the image is only printed text.'


def alt_repeats(share, run, added=False):
    """#227: the line on the card of a person's alt text that still copies as much of the page as a refused one (keptscans.still_copies)."""
    n = (
        f'a passage of {run} characters printed on the page (spaces not counted)'
        if run >= keptscans.ALT_COPY_RUN and share < keptscans.ALT_COPY_SHARE
        else f'words printed on the page ({keptscans.share_words(share)})'
    )
    return f'This text {"" if added else "still "}repeats {n}. It is written into the PDF as it is and listed in the report. A screen reader may read those words twice.'


ALT_CJK_FIX = (
    "This alt text holds Chinese, Japanese or Korean characters that the page's OCR text lacks. The AI must not write "
    'the book\'s text, so the alt text can\'t carry them. Select "Change" and describe the picture, or select "Reject" '
    'when the image is only printed text.'
)
FIX = {
    'unknown key': 'The pipeline does not know this decision, so it cannot be applied. Reject it.',
    approvals.AGAIN: 'What is shown has changed since this was approved. Compare it with the page again, then decide.',
    approvals.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who approved this.',
    approvals.ALT_TOO: 'You added a description for this page. Remove it under "Added by You", or keep the page as a picture.',
    approvals.ALT_CARD: 'This page is treated as text, so it has no picture left to describe. Reject the other card, or keep the page as a picture.',
    ruleheads.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    ruleheads.UNKNOWN: 'This heading is no longer among those listed. Select "Clear choice".',
    keeplines.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    keeplines.UNTAGGED: 'This line is not fully tagged, so this choice can\'t be applied. Select "Clear choice". If the line belongs to the text, add a tag for it in the PDF by hand.',
    keeplines.UNKNOWN: 'This line is no longer among those listed. Select "Clear choice".',
    morenumbers.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    morenumbers.AGAIN: 'The list of additional page numbers has changed since it was approved. Compare it with the pages again, then decide.',
    morenumbers.UNKNOWN: 'These page numbers are no longer among those offered. Take this choice back, then decide again.',
    latetext.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose this.',
    latetext.AGAIN: 'This text, or the places to choose from, changed since this was chosen. Compare it with the page again, then choose again.',
    latetext.UNKNOWN: 'This place is no longer among those listed. Select "Clear choice", then choose again.',
    ruleheads.ELSEWHERE: 'Another card already decides the level of this heading. Remove that decision, or select "Clear choice" here.',
    headgroups.NOBODY: 'Enter your name as the reviewer at the top of the page: the record says who chose these lines.',
    headgroups.UNKNOWN: 'A line of this group is no longer among those listed. Select "Undo this choice …" on this group.',
    headgroups.ELSEWHERE: 'Another card already decides the level of one of these lines. Remove that decision, or deselect the line here.',
    headgroups.TWICE: 'One line is selected in two groups. Deselect it in one of them.',
    'unknown obj': 'This points at something the audit did not find in the book. Reject it.',
    'not a single-run figure listed in the digest': 'Only a figure drawn as one image can be hidden as decoration. Reject this choice.',
    'bad regex': 'The text pattern is not valid, so the rule cannot be applied. Reject it.',
    'band must be top, bottom or any': 'The rule must say top, bottom or anywhere on the page. Reject it.',
    'bad page range': 'The pages must be two page numbers from 1 to {pages}, first and last. A rule for running heads may also list three or more pages in rising order. Reject this choice.',
    'needs regex or where: in_figure': 'The rule says neither what text it hides nor that the text is inside a figure. Reject it.',
    'unknown style': 'The book has no such style. Reject this choice.',
    'target not allowed': 'Choose one of the tags in the list.',
    'type not allowed': 'Choose one of the tags in the list.',
    'not a figure or empty alt': 'Write alt text that says what the figure shows. If it needs none, reject this choice instead.',
    'its image was not sent (over --max-images), so the alt was written unseen': 'The AI wrote this without seeing the figure. Look at it and write the alt text.',
    'a blank picture whose image was not sent, so the alt was written unseen': 'Every pixel of this picture is white, so the AI was not sent it and wrote this without seeing it. '
    'Reject this choice, or write the alt text yourself if the page shows something.',
    workorder_check.HEADING_ELSEWHERE: 'The AI left a heading to a person but named another page for it. Look at the level of the heading itself.',
    ocrwords.TOO_MANY: 'The scan may print this word with an ʻokina in one place and without in another, and the AI saw only one place. '
    'Compare the places with the scan. Add a reading only when all of them are printed alike.',
    'not PDF page numbers in range': 'Use page numbers from 1 to {pages}.',
    'not one of the topics': 'The AI did not choose one of the ten topics, so this deferral is listed under "Other".',
    'not a page listed in page_figures': 'The audit did not find this page as a whole-page figure. Reject this choice.',
    'empty alt': 'Write alt text that says what the page shows. If it needs none, reject this choice instead.',
    'its page image was not sent (over --max-images), so the alt was written unseen': 'The AI wrote this without seeing the page. Look at it and write the alt text.',
    'unknown id': 'The audit found no such word. Reject this choice.',
    'its word sheet was not sent': 'The AI did not see this word. Look at the image and type what it says.',
    'empty': 'Type the word as it is printed, or reject this choice to keep the OCR text.',
    'not one word': 'Type one word, with no spaces, of at most 80 characters.',
    'same as the OCR text': 'This is what the OCR already reads. Type the corrected word, or reject this choice.',
    'adds a punctuation mark the OCR text does not have': 'This adds a punctuation mark that the OCR text does not have. Remove the mark. If the page image shows it, use "Correct the text" on that page under "OCR Text".',  # #224
    'too different from the OCR text to be a misreading of it': 'This is too different from what the OCR read to be a misreading of it. Check the word in the image.',
    'not a list or table listed in the digest': 'The audit found no such list or table. Reject this choice.',
    'not a table listed in the digest': 'The audit found no such table. Reject this choice.',
    'also flattened': 'This table is also set to be flattened. Keep one of the two choices and reject the other.',
    'header_rows and header_cols must be whole numbers 0-3': 'Choose 0 to 3 header rows and 0 to 3 header columns.',
    'title_rows and note_rows must be whole numbers 0-3': 'Choose 0 to 3 title rows and 0 to 3 note rows.',
    'group_rows and repeat_rows must list row numbers in the table': 'Group Rows and Repeated Header Rows must list row numbers that are in the table, as shown in the row list, separated by commas.',
    'no header rows or columns': 'Choose at least one header row or column. If the table has no headers, reject this choice.',
    'the same table twice': 'This table is decided twice. Keep one choice and reject or remove the other.',
    'passages must be a list, each with its text': 'The reading does not say which passage of the page it is for, so it cannot be applied. Reject it: the page keeps its OCR text.',  # #227
    'the same page twice': 'This page has two readings. Keep one and reject the other.',
    'kind is haw (Hawaiian) or cjk (Chinese, Japanese, Korean: #119)': 'Reject this reading: its page kind is not one the pipeline reads.',
    'not a BCP 47 language tag': 'Choose a language from the list, or choose Other and type a language tag such as en-US or haw.',
    workorder_check.LIST_FLATTENED: 'One choice keeps this list as a list, and another turns it into paragraphs. Keep one of the two choices and reject the other.',
    'not a list the one-item rule would flatten': 'Nothing would flatten this list, so there is nothing to keep. Reject this choice.',
    'unknown style or direction': 'The book has no such style. Reject this choice.',
    'no such style': 'The book has no such style. Reject this choice.',
    'unknown styles': 'Some styles named here are not in the book. Reject this choice.',
    'not a contents entry': 'The choice does not say which entries make up the table of contents, so it cannot be applied. Reject it.',  # #227
    'standard tag style in toc requires a pages range': 'The choice does not say which pages hold the table of contents, so it could change the whole book. Reject it.',
    'bad page': 'Use a page number from 1 to {pages}.',
    'bad pages': 'Use page numbers from 1 to {pages}: the first and last pages of the section, and the page it is read before.',
    'the audit finds no section read out of place in these pages or where it lands': 'Nothing is read out of place in these pages, or where the section would land. Check the page numbers.',
    'more than N section moves': 'At most {moves} sections can be moved. Reject one of the moves.',
    'its pages overlap another section move': 'These pages overlap another section move. Change the pages of one, or reject one.',
    'it lands inside the pages of another section move': 'This would be read in the middle of another moved section. Change where one of them is read, or reject one.',
    'not something the review can add (a decision the AI made is changed on its card)': 'This can no longer be added. Remove it, and change the choice on its card instead.',
    'added twice': 'This is added twice. Remove one.',
    'already decided: change it on its card': "The AI already decided this. Remove this addition and change the AI's choice on its card.",
    'the AI marked this figure as decoration: reject that decision first': 'The AI marked this figure as decoration. Reject that choice first, or remove this alt text.',
    'a work order holds at most N section moves: change or reject one on its card first': 'At most {moves} sections can be moved. Change or reject one of the other moves first.',
    'empty title': "Type the book's title. An empty title is worse than none: screen readers announce nothing for the document.",  # #59
    'empty spoken text': 'Type what a screen reader should say for this passage, or reject this choice to keep the printed text.',
    'the first page is after the last': 'The first page comes after the last. Put the lower page number first.',
    'it lands inside its own pages': 'The section would be read before itself. Choose a page outside its own pages, or reject the move.',
    'the same order marks this figure as decoration': 'This figure is also marked as decoration. Keep the alt text or the decoration choice, and reject the other.',
    # "Add a word form" (#176 round 08, item 13): review/core.add_form and review/addform.chosen
    "the PDF's text can't be searched here": "This word form can't be checked here. Remove it, and add it again on the review page.",
    'not a language tag the PDF can take': 'Choose a language from the list, or a valid tag under "Custom tag".',
    'already listed': 'This word form is already listed. Remove this addition and decide the word form in its row.',
    'not in the PDF': "This word form is no longer found in the PDF's text. Remove it.",
    'no places chosen': 'Select at least one place, or remove this word form.',
    'a place is no longer in the PDF': "A place chosen for this word form is no longer in the PDF's text. Remove the word form and add it again.",
    "a place can't take a language tag": "A place chosen for this word form can't take a language tag. Remove the word form and add it again.",
    'overlaps another added word form': 'A place of this word form is also a place of another added word form. Remove one of the two.',
    'overlaps the word form "X", which you tagged': 'A place of this word form overlaps a word form you tagged. Remove this addition, or change its places to leave that word form out.',
    'overlaps the word form "X", which is tagged': 'A place of this word form overlaps a word form that is tagged. Remove this addition, or change its places to leave that word form out.',
    "this run's language tags are in an older form": "This run's language tags were made by an older version of the pipeline, so no word form can be added. Remove it.",
}
# #82: a table reading that doesn't fit the table, by the code lib/tablegrid.py gives (every code in tablegrid.CODES needs one:
# test_review_problems pins it). {row} is the row counted from 1, as the reviewer counts it (the work order counts from 0).
TABLE_FIX = {
    'row_not_in_table': 'Row {row} is named in Group Rows or Repeated Header Rows but is not in the table. Change it, or reject this choice.',
    'no_data_rows': 'The title, header and note rows leave no data rows in this table. Choose fewer title, header or note rows, or reject this choice.',
    'not_one_thing': 'Row {row} is read as a title, note or group row but holds more than one thing. Change Title Rows, Note Rows or Group Rows, or reject this choice.',
    'outside_data_rows': 'Row {row} is read as a group or repeated header row but is not among the data rows. Change Group Rows or Repeated Header Rows, or reject this choice.',
    'empty_group_row': 'Row {row} is read as a group row but is empty. Take it out of Group Rows, or reject this choice.',
    'group_and_repeat': 'Row {row} is in both Group Rows and Repeated Header Rows. Keep it in one of them.',
    'removed_row_spans_down': "A cell in row {row} reaches down into the next row, so that row can't be taken out of the table as a title or note. Lower Title Rows or Note Rows, or reject this choice.",
    'header_spans_into_data': 'A header cell in row {row} reaches down into the data rows. Change the number of header rows so the cell stays inside them, or reject this choice.',
    'too_few_columns': 'Row {row} has no more cells than there are header columns, so it would have no data cells. Choose fewer header columns, or reject this choice.',
    'span_across_header_cols': 'A cell in row {row} reaches across the edge of the header columns. Change the number of header columns, or reject this choice.',
    'span_into_removed_row': "A cell in row {row} reaches into a title or note row, so that row can't be taken out of the table. Lower Title Rows or Note Rows, or reject this choice.",
    'not_only_cells': "Row {row} is read as a title or note row but holds something other than cells, so it can't be taken out of the table. Lower Title Rows or Note Rows, or reject this choice.",
    'link_in_removed_row': "Row {row} is read as a title or note row but holds a link, so it can't be taken out of the table. Lower Title Rows or Note Rows, or reject this choice.",
    'has_caption': "The table already has a caption, so its title rows can't become one. Set Title Rows to 0, or reject this choice.",
    'no_page_in_removed_row': "The text of row {row}, read as a title or note, has no page in the tag tree, so it can't be taken out of the table. Lower Title Rows or Note Rows, or reject this choice.",
}
CONFLICT = {
    'also flattened',
    workorder_check.LIST_FLATTENED,
    'the same table twice',
    'more than N section moves',
    'its pages overlap another section move',
    'it lands inside the pages of another section move',
    'added twice',
    'already decided: change it on its card',
    'the AI marked this figure as decoration: reject that decision first',
    'a work order holds at most N section moves: change or reject one on its card first',
    'the same order marks this figure as decoration',
    ruleheads.ELSEWHERE,
    headgroups.ELSEWHERE,
    headgroups.TWICE,
}  # choices that clash, not one bad value


def _key(why):
    return re.sub(
        r'the word form ".*?", which', 'the word form "X", which', re.sub(r'(more than|at most) \d+', r'\1 N', str(why))
    )  # review 11 L4


def fix(why, pages, code=None, row=None):
    """What to do about a reason, for the page. A table reading that doesn't fit comes with its code and row (from 0)."""
    if code in TABLE_FIX:
        return TABLE_FIX[code].format(row=row + 1 if isinstance(row, int) else '')
    t = FIX.get(_key(why))
    return t.format(pages=pages, moves=readorder.MAX_MOVES) if t else str(why)[:1].upper() + str(why)[1:] + '.'


def languages():
    """The language list for the page's Language field: [[tag, name], …] by name, from lib/langtag.py's names, with
    English (US) and (UK) beside English. A tag not in it is typed under Other."""
    from lib import langtag

    named = {**langtag.NAMES, 'en-US': 'English (US)', 'en-GB': 'English (UK)'}
    return sorted(([t, n] for t, n in named.items()), key=lambda x: x[1])


def problems(
    R, ai_wo, items, decisions, additions, adds, reviewer='', set_in=None, forms=None, dict_state=None, earlier=None
):
    """The check's verdict on the reviewed order, card by card, and the gaps left after it: ({fields, conflicts, unplaced}, gaps).
    The order is built as for Finish (apply_decisions, add_entries), each entry marked with its card first, then checked.
      fields:    [{card, why, fix, origin, parts?}]  a card whose own value fails a rule (parts: which of a move's page boxes)
      conflicts: [{cards, why, fix, origin}]         choices that clash (two moves overlap, an addition the AI already decided)
      unplaced:  [{where, why, fix}]                 what the check drops that no card holds: left out, as before; never blocks Finish
      heads:     {card: [{say, links}]}  (only for a result that lists its headings) a skipped level, a second H1, or smaller headings left behind, beside the choice (#227)
      repeats:   [{card, say}]  (only when there are any) a person's alt text that still copies the page's words: a line, never a problem (#227)
    origin: review (changed or added in this review), earlier (set in an earlier session: set_in), ai (the AI's choice, untouched)."""
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    N = digest['source']['pages']
    marked = copy.deepcopy(ai_wo)
    for it in items:
        x = marked
        try:
            for k in it['loc'] or [None]:
                x = x[k]
        except (KeyError, IndexError, TypeError):
            x = None
        if isinstance(x, dict):
            x['_card'] = it['id']
    wo = apply_decisions(marked, items, decisions, reviewer, earlier)
    if dict_state is not None or ((ai_wo.get('language_parts') or {}).get('dictionary_rule') is not None):
        apply_dictionary_rule(wo, dict_state, reviewer=reviewer)
    refused = add_entries(wo, additions, adds, reviewer, mark=True, forms=forms)
    ids = {it['id'] for it in items} | {
        f'add:{a.get("kind")}:{a.get("target")}' for a in additions or [] if isinstance(a, dict)
    }
    moves, tables = list(readorder.moves(wo)), list(wo.get('tables') or [])
    for a in (wo.get('alt') or []) + (wo.get('page_figures') or []):  # "." says nothing: the same as an empty text
        if isinstance(a, dict) and isinstance(a.get('alt'), str) and not re.search(r'\w', a['alt']):
            a['alt'] = ''
    dropped = check(R, wo)

    def card(d):
        it, w = d.get('item'), str(d.get('where') or '')
        if isinstance(it, dict) and it.get('_card'):
            return it['_card']
        if w.startswith('document.'):
            return next((c for c in (w, f'add:document:{w[9:]}') if c in ids), None)
        if w == 'rolemap' and isinstance(it, dict) and len(it) == 1:
            s = next(iter(it))
            return next((c for c in (f'rolemap:{s}', f'add:rolemap:{s}') if c in ids), None)
        return card_of(items, d)

    def origin(c):
        if c.startswith('add:'):
            return 'review'
        if (decisions.get(c) or {}).get('status') == 'changed':
            return 'earlier' if c in (set_in or {}) else 'review'
        return 'ai'

    def page_ok(p):
        return isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= N

    def pages(m):
        ps = m.get('pages') if isinstance(m, dict) else None
        return (
            ps
            if isinstance(ps, list) and len(ps) == 2 and all(page_ok(p) for p in ps) and page_ok(m.get('before_page'))
            else None
        )

    def others(why, it):
        """The other cards a clash names."""
        if why in ('its pages overlap another section move', 'it lands inside the pages of another section move'):
            (a, b), c = it['pages'], it['before_page']
            return [
                m.get('_card')
                for m in moves
                if m is not it
                and pages(m)
                and (
                    (a <= m['pages'][1] and m['pages'][0] <= b)
                    if why.startswith('its')
                    else (m['pages'][0] <= c <= m['pages'][1] or a <= m['before_page'] <= b)
                )
            ]
        if why.startswith('more than'):
            return [m.get('_card') for m in moves if m is not it]
        if why == 'the same table twice':
            return [t.get('_card') for t in tables if t is not it and t.get('obj') == it.get('obj')]
        if why in ('also flattened', workorder_check.LIST_FLATTENED):
            return [f'flatten:{it.get("obj")}']
        if why == 'the same order marks this figure as decoration':
            return [f'artifacts.elements:{it.get("obj")}']  # #59
        return []

    out = {'fields': [], 'conflicts': [], 'unplaced': []}
    for d in dropped:
        why, c = d['why'], card(d)
        if c is None or c not in ids:
            out['unplaced'].append(
                {'where': d.get('where'), 'why': why, 'fix': fix(why, N, d.get('code'), d.get('row'))}
            )
            continue
        if _key(why) in CONFLICT:
            cs = list(dict.fromkeys([x for x in others(why, d['item']) if x in ids] + [c]))
            out['conflicts'].append({'cards': cs, 'why': why, 'fix': fix(why, N), 'origin': origin(c)})
            continue
        p = {'card': c, 'why': why, 'fix': fix(why, N, d.get('code'), d.get('row')), 'origin': origin(c)}
        if why == 'bad pages' and isinstance(d['item'], dict):  # which of the move's boxes is wrong
            ps = (
                d['item'].get('pages')
                if isinstance(d['item'].get('pages'), list) and len(d['item']['pages']) == 2
                else None
            )
            p['parts'] = ([f for f, v in zip(('a', 'b'), ps) if not page_ok(v)] if ps else ['a', 'b']) + (
                [] if page_ok(d['item'].get('before_page')) else ['before_page']
            )
        out['fields'].append(p)
    kt = (load(os.path.join(R, '_audit', 'fulltext.json')) or {}).get('kept_page_text') or {}
    if kt:  # review 09 M-B: apply.py's alt-text guard, shown on the card before "Finish review"
        kf = {f['obj']: f for f in digest.get('figures') or [] if f.get('kept_by_picture_test')}
        for a in wo.get('alt') or []:
            f, c = (
                kf.get(a.get('obj')) if isinstance(a, dict) else None,
                a.get('_card') if isinstance(a, dict) else None,
            )
            if not f or not c or c not in ids:
                continue
            t_ = kt.get(str(f.get('page')), '')
            if a.get('changed_by') or str(a.get('why') or '').startswith(
                ('added by ', 'added in review')
            ):  # a person's words are written, with a line that says so
                still = keptscans.still_copies(a.get('alt'), t_) if isinstance(a.get('alt'), str) else None
                if still:
                    out.setdefault('repeats', []).append(
                        {'card': c, 'say': alt_repeats(*still, added=c.startswith('add:'))}
                    )
                continue
            if keptscans.decision(a, t_):
                continue  # #227: kept as it is, by a person
            k_, w_ = keptscans.alt_verdict(a.get('alt'), t_)
            if (
                k_ == 'refused'
            ):  # 102c: a short quoted phrase is no problem here; its card says to check it (alt_quote_notes)
                rep = w_.startswith('it repeats')
                q = keptscans.quote(a['alt'], t_) if rep else None
                out['fields'].append(
                    {
                        'card': c,
                        'origin': origin(c),
                        'tail': False,
                        'fix': alt_copies_fix(q) if rep else ALT_CJK_FIX,
                        **({'keep': True} if rep and q['keep'] is True else {}),  # the button under the message
                        'why': (
                            "this alt text repeats the page's own printed text"
                            if rep
                            else "this alt text holds Chinese, Japanese or Korean characters that the page's OCR text lacks"
                        ),
                    }
                )
    gf = {f['obj']: f for f in digest.get('figures') or [] if f.get('glyph_in_text')}
    if gf:  # #125 (M3): warn on AI decoration of inline glyph images
        from lib import glyphtext

        for el in (wo.get('artifacts') or {}).get('elements') or []:
            f = gf.get(el.get('obj')) if isinstance(el, dict) else None
            c = el.get('_card') if isinstance(el, dict) else None
            if not f or not c or c not in ids or el.get('changed_by') or glyphtext.is_person_why(el.get('why')):
                continue
            out['fields'].append(
                {
                    'card': c,
                    'origin': origin(c),
                    'tail': False,
                    'fix': 'Reject this card, then add spoken text or mark it as decoration under "Add a decision".',
                    'why': 'this is a tiny glyph image inside running text; the executor refuses AI decoration of it',
                }
            )
    us = {it['id'] for it in items if (it.get('context') or {}).get('unreadable')}
    for el in (
        (wo.get('artifacts') or {}).get('elements') or [] if us else []
    ):  # #227 (231b): the same for a page scan whose page has no usable text
        if (
            not isinstance(el, dict)
            or el.get('_card') not in us
            or el.get('changed_by')
            or str(el.get('why') or '').startswith(('added by ', 'added in review'))
        ):
            continue
        out['fields'].append(
            {
                'card': el['_card'],
                'origin': origin(el['_card']),
                'tail': False,
                'fix': 'Reject this card, then describe the figure or mark it as decoration under "Add a decision".',
                'why': "the text of this page may not be usable, so the picture of the page is not hidden on the AI's decision alone",
            }
        )
    for c, aid in approvals.clashes(items, decisions, additions):
        out['conflicts'].append(
            {'cards': [c, aid], 'why': approvals.ALT_CARD, 'fix': fix(approvals.ALT_CARD, N), 'origin': 'review'}
        )
    for r in refused:
        aid, why = r['id'], r['why']
        kind, _, target = aid[4:].partition(':')
        if why in (headgroups.ELSEWHERE, headgroups.TWICE):  # #227: a line of a group, and the card that decides it too
            on_ = set(r.get('lines') or [])
            rule_ = [
                t['id'] for t in (adds or {}).get(ruleheads.KIND) or [] if (t.get('offer') or {}).get('obj') in on_
            ]
            twin_ = [
                a_['_card']
                for a_ in wo.get(headgroups.KEY) or []
                if a_.get('_card') and on_ & {x['obj'] for x in a_['lines']}
            ]
            other = [x for o in sorted(on_) for x in (f'retype:{o}', f'add:retype:{o}')] + rule_ + twin_
            out['conflicts'].append(
                {
                    'cards': list(dict.fromkeys([x for x in other if x in ids] + [aid])),
                    'why': why,
                    'fix': fix(why, N),
                    'origin': 'review',
                }
            )
        elif _key(why) in CONFLICT:
            at_ = (
                next(
                    (
                        (t.get('offer') or {}).get('obj')
                        for t in (adds or {}).get(ruleheads.KIND) or []
                        if t['id'] == aid
                    ),
                    None,
                )
                if why == ruleheads.ELSEWHERE
                else None
            )
            other = (
                [f'retype:{at_}', f'add:retype:{at_}']
                if why == ruleheads.ELSEWHERE
                else [f'{kind}:{target}']
                if why.startswith('already decided')
                else [f'artifacts.elements:{target}']
                if 'decoration' in why
                else [m.get('_card') for m in moves]
                if why.startswith('a work order')
                else []
            )
            out['conflicts'].append(
                {
                    'cards': list(dict.fromkeys([x for x in other if x in ids] + [aid])),
                    'why': why,
                    'fix': fix(why, N),
                    'origin': 'review',
                }
            )
        else:
            out['fields'].append({'card': aid, 'why': why, 'fix': fix(why, N), 'origin': 'review'})
    heads = heads_of(R, wo, digest)
    for h in heads or []:  # a level that the reviewer added to a style has its own card
        if h.get('card') not in ids and f'add:{h.get("card")}' in ids:
            h['card'] = f'add:{h["card"]}'
    if heads is not None:
        out['heads'] = headlist.notes(heads)
        ones = headlist.second(heads)
        if len(ones) == 1:
            out['h1'] = headlist.keys(heads)[
                id(ones[0])
            ]  # the only H1: "What the Check Finds" says so where it was one of several
    return out, gaps(wo, digest, ai_wo, heads)


def held_back_info(R, run_dir=None):
    """#159: the word forms the language step held back, for the review page: from language_run.json while the run waits for
    its first review, else from record.json's language_status (a "Review again": the tidy removed language_run.json;
    review 29 L5). {count, sha, why, limit, by_kind: [[plain kind, n]], forms: [[plain kind, [forms]]], sentence, accepted}
    or None. `accepted` is the earlier session's acceptance when it names the same forms (count and hash, review 29 L2)."""
    from lib import aistatus as AS, langreq as LQ, glance as G

    run_dir = run_dir or R
    lr = load(os.path.join(R, 'language_run.json')) or load(os.path.join(run_dir, 'language_run.json'))
    rec = load(os.path.join(run_dir, 'record.json')) or {}
    if isinstance(lr, dict) and lr.get('held_back_count'):
        hb = {
            'count': lr['held_back_count'],
            'sha': lr.get('held_back_sha'),
            'why': lr.get('held_back_why') or 'forms',
            'limit': lr.get('held_back_limit'),
            'by_kind': lr.get('held_back_by_kind') or {},
            'forms': list(lr.get('held_back') or [])[:200],
            'total': int(((lr.get('estimate') or {}).get('forms')) or 0)
            - int(((lr.get('estimate') or {}).get('local')) or 0),
        }
    else:
        hb = (
            ((rec.get('language_status') or {}).get('held_back'))
            if isinstance(rec.get('language_status'), dict)
            else None
        )
        if not hb:
            return None
        hb = dict(hb)
    est = {
        'held_back': hb['count'],
        'forms': hb.get('total') or 0,
        'held_back_why': hb.get('why'),
        'held_back_limit': hb.get('limit') or {},
    }
    kinds = list((hb.get('by_kind') or {}).items())
    acc = ((rec.get('language_review') or {}).get('held_back_accepted')) or {}
    return {
        'count': hb['count'],
        'sha': hb.get('sha'),
        'why': hb.get('why'),
        'limit': hb.get('limit'),
        'by_kind': [
            [(lambda w: w[:1].upper() + w[1:])(str(LQ.KIND_WORDS.get(k, k))), n] for k, n in kinds
        ],  # review 31 L3: lines of their own, in sentence case
        'forms': hb.get('forms') or [],
        'sentence': AS.held_back_words(est, after=True) or '',
        'reason': G.held_back_reason(hb),  # review 31 L3: after the run, in the past tense
        'accepted': acc
        if acc.get('by') and acc.get('count') == hb['count'] and acc.get('sha') == hb.get('sha')
        else None,
    }


def symbols_info(R, run_dir=None):
    """#227: the symbols drawn inside words with no text in the file, grouped by drawing (lib/auditrows.py), for the page's "Symbols Inside
    Words"; None when there are none, or when the run was audited before the audit kept them."""
    for d in (
        os.path.join(R, '_audit'),
        os.path.join(R, 'reviews', '_audit'),
        os.path.join(run_dir or R, 'reviews', '_audit'),
    ):
        dg, full = load(os.path.join(d, 'digest.json')), load(os.path.join(d, 'fulltext.json'))
        if dg and full:
            return auditrows.symbols(full, dg) or None
    return None


def no_reading_info(R, run_dir=None):
    """#227: the word forms lost because the AI gave no usable reading of an OCR word (language_run.json while the run waits
    for its first review, else record.json language_status.no_reading), every one, for the review page's list, with 'said',
    what happened in words; or None."""
    run_dir = run_dir or R
    lr = load(os.path.join(R, 'language_run.json')) or load(os.path.join(run_dir, 'language_run.json')) or {}
    nr = lr.get('no_reading')
    if not nr:
        st = (load(os.path.join(run_dir, 'record.json')) or {}).get('language_status')
        nr = st.get('no_reading') if isinstance(st, dict) else None
    from lib import langfilter

    return {**nr, 'said': langfilter.no_reading_said(nr)} if isinstance(nr, dict) and nr.get('count') else None


def language_review(items, decisions):
    """The Languages section's decisions, counted for the record (record language_review; lib/glance.py's Language Tags
    line reads it): every word form a person had to decide, how many were tagged, left untagged or changed, how many in a
    group approval (and by which button, #124), how many the reading rule had decided (#123), and how many were left
    without a decision. None when the work order has no language rows. #227 (291): `pidgin` counts the optional fold's
    decisions on their own, once there are any."""
    ls = [it for it in items if it.get('kind') == LANG_KIND and not (it.get('context') or {}).get('suggest')]
    if not ls:
        return None
    pid = collections.Counter(
        _status(it, decisions.get(it['id']))
        for it in items
        if it.get('kind') == LANG_KIND and (it.get('context') or {}).get('suggest')
    )
    pid = {k: pid[k] for k in ('approved', 'changed', 'rejected') if pid[k]}
    c = collections.Counter(_status(it, decisions.get(it['id'])) for it in ls)
    grp = collections.Counter(
        group_button(decisions.get(it['id']))
        for it in ls
        if group_button(decisions.get(it['id'])) and _status(it, decisions.get(it['id'])) == 'approved'
    )
    cc = collections.Counter(
        _status(it, d) for it in ls for d in [decisions.get(it['id'])] if group_button(d) == 'code_conflict'
    )  # #227
    pt = collections.Counter(
        _status(it, d) for it in ls for d in [decisions.get(it['id'])] if group_button(d) == 'publisher_tag'
    )
    return {
        'forms': len(ls),
        'approved': c['approved'],
        'changed': c['changed'],
        'rejected': c['rejected'],
        **(
            {'code_conflict': {'changed': cc['changed'], 'kept': cc['approved']}}
            if cc['changed'] or cc['approved']
            else {}
        ),
        **(
            {'publisher_tag': {'removed': pt['rejected'], 'kept': pt['approved']}}
            if pt['rejected'] or pt['approved']
            else {}
        ),
        'not_reviewed': c['accepted_unreviewed'] + c['seen'],
        'bulk': sum(grp.values()),
        'bulk_by': {b: grp[b] for b in GROUP_BUTTONS},
        'local': sum(1 for it in ls if (it.get('context') or {}).get('rule')),
        **({'pidgin': pid} if pid else {}),
    }


def _status(it, d, auto=()):
    """auto: the cards applied automatically: a status of their own, never an approval and never "accepted without review"."""
    if it.get('id') in auto and not (d or {}).get('status'):
        return autoclear.COUNT
    st = (d or {}).get('status') or 'accepted_unreviewed'
    if it.get('kind') == LANG_KIND and not group_ok(it, d):
        return 'accepted_unreviewed'  # #124: a group approval the row doesn't qualify for
    if st == 'changed' and it.get('key') == 'alt' and d.get('kept') is True:
        return 'changed'  # #227: "Keep this text as my choice"
    if st == 'changed' and (d.get('value') == it['ai'] or not it['edit']):
        return 'approved'  # "changed" to the AI's own value
    return st


def finish(
    R,
    ai_wo,
    wo,
    reviewer,
    date,
    method,
    decisions=None,
    items=None,
    note=None,
    additions=None,
    gaps_ack=None,
    gap_default=None,
    held_back=None,
    accept_held_back=False,
    figures=None,
    left=None,
    auto=None,
    groups=None,
    restored: list[dict] | None = None,
):
    """gaps_ack: {gap id: the reviewer's reason for leaving it open}; gap_default: the reason for any gap not in it. figures: figure_review()'s answer (#227).
    left: what the person chose to leave as it is (leftasis.record()): for the record and the report, never in the work order.
    auto: the decisions applied automatically (autoclear.records()): counted and listed on their own, beside those of the person.
    groups: the presses in "Suggested Groups" (c2groups.records()): each of their rows is a choice of its own in `counts`, and `approved_in_group`, `changed_in_group`,
    `rejected_in_group` and `added_in_group` say how many of those counts came from there.
    restored: what the person chose for the lines that intake left hidden (restorelines.draft()): for the record, and for apply.py in the work order."""
    if not (reviewer or '').strip():
        raise ValueError('a reviewer name is needed')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date or ''):
        raise ValueError('the date must be YYYY-MM-DD')
    if (wo.get('source') or {}).get('sha256') != (ai_wo.get('source') or {}).get('sha256'):
        raise ValueError('source.sha256 differs from the AI\'s work order: leave "source" as it was')
    dropped = check(R, wo)
    open_gaps = []
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    for g in gaps(wo, digest, ai_wo, heads_of(R, wo, digest)):
        reason = str((gaps_ack or {}).get(g['id']) or gap_default or '').strip()
        if not reason:
            raise ValueError(f'say why this is left open, or add what is missing: {g["what"]}')
        open_gaps.append({'id': g['id'], 'what': g['what'], 'reason': reason})
    decisions = decisions or {}
    # the work order's own cards only: the Languages section's word forms are counted in language_review, and the Language
    # Tags line owns them (review 08, M2)
    mine = {x['id'] for x in auto or []}
    counted = [it for it in items or [] if it.get('kind') != LANG_KIND]
    statuses = [_status(it, decisions.get(it['id']), mine) for it in counted]
    counts = (
        {s: statuses.count(s) for s in ('approved', 'changed', 'rejected', 'seen', 'accepted_unreviewed')}
        if items
        else None
    )
    if counts is not None and mine:  # with the page numbers that no rule names: they have no card
        counts[autoclear.COUNT] = statuses.count(autoclear.COUNT) + len(mine - {it['id'] for it in counted})
    if counts is not None and additions:
        counts['added'] = len(additions)
    if counts is not None and groups:
        pressed = {r['id'] for e in groups for r in e.get('rows') or []}
        got = collections.Counter(s for it, s in zip(counted, statuses) if it['id'] in pressed)
        got['added'] = sum(len(e.get('more') or []) for e in groups)
        counts.update({f'{k}_in_group': got[k] for k in ('approved', 'changed', 'rejected', 'added') if got[k]})
    notes = {k: d['note'] for k, d in decisions.items() if (d or {}).get('note')}
    notes.update({f'add:{a["kind"]}:{a["target"]}': a['note'] for a in additions or [] if a.get('note')})
    changes = diff(ai_wo, wo)
    appr = approvals.record(wo, approvals.load(R), left)  # #227: the tables and pages offered, approved and left alone
    lang = language_review(items, decisions) if items else None
    added_forms = sum(1 for a in additions or [] if isinstance(a, dict) and a.get('kind') == 'language_form')
    if added_forms:  # "Add a word form" (#176 round 08, item 13): decided by the person who added it
        lang = {
            **(lang or {'forms': 0, 'approved': 0, 'changed': 0, 'rejected': 0, 'not_reviewed': 0}),
            'added': added_forms,
        }
    if held_back:  # #159: word forms not sent; accepted now by this reviewer, or earlier for the same forms
        acc = (
            {'by': reviewer.strip(), 'date': date, 'count': held_back['count'], 'sha': held_back.get('sha')}
            if accept_held_back
            else held_back.get('accepted')
        )
        if acc:
            lang = {
                **(lang or {'forms': 0, 'approved': 0, 'changed': 0, 'rejected': 0, 'not_reviewed': 0}),
                'held_back_accepted': acc,
            }
    dr_ = (
        ((wo.get('language_parts') or {}).get('dictionary_rule'))
        if isinstance(wo.get('language_parts'), dict)
        else None
    )
    if isinstance(dr_, dict):  # #162 (H3): always write review['language'] even when 0 AI rows (e.g., DR-42)
        dr_rec = {
            'status': 'confirmed' if dr_.get('confirmed') else 'declined' if dr_.get('declined') else 'unconfirmed',
            'lang': dr_.get('lang'),
            'scope': dr_.get('scope'),
            'forms': dr_.get('forms', 0),
            'places': dr_.get('places', 0),
            'overrides': dr_.get('overrides', 0),
            'sample_shown': dr_.get('sample_shown'),
            'by': dr_.get('by') or reviewer.strip(),
            'date': dr_.get('date') or date,
        }
        lang = {
            **(lang or {'forms': 0, 'approved': 0, 'changed': 0, 'rejected': 0, 'not_reviewed': 0}),
            'dictionary_rule': dr_rec,
        }
    v = {
        'reviewer': reviewer.strip(),
        'date': date,
        'recorded': datetime.datetime.now().isoformat(timespec='seconds'),
        'method': method,
        **({'language': {**lang, 'reviewer': reviewer.strip(), 'date': date}} if lang else {}),
        'changes': changes,
        'dropped_on_check': dropped,
        **({'approvals': appr} if appr else {}),
        **({leftasis.KEY: left} if left else {}),
        **({autoclear.KEY: auto} if auto else {}),
        **({c2groups.KEY: groups} if groups else {}),
        **({restorelines.KEY: restored} if restored else {}),
        **({'carried_approvals': kept_} if (kept_ := carried_approvals(items, decisions)) else {}),
        **({'counts': counts} if counts else {}),
        **({'gaps': open_gaps} if open_gaps else {}),
        **({'notes': notes} if notes else {}),
        **({'note': note} if note else {}),
    }
    ov = load(
        os.path.join(R, 'ai_override.json')
    )  # #151 (review 23 L3): "Review without the missing suggestions", kept in every session
    if isinstance(ov, dict) and ov.get('by'):
        v['ai_override'] = ov
    old = load(os.path.join(R, 'review.json'))
    if old:
        v['history'] = old.pop('history', []) + [old]
    if figures:
        wo['figure_review'] = figures
    if restored:  # after check(): these come from a person, never from the AI
        wo[restorelines.KEY] = restorelines.ordered(restored, v['reviewer'], v.get('date'))
    wo['reviewed_by'] = f'{v["reviewer"]} on {date}'
    save(os.path.join(R, 'workorder.json'), wo)
    save(os.path.join(R, 'review.json'), v)
    return v
