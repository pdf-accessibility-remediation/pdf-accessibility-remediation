"""Numbered endnotes read from their printed lines (#227). An auto-tagger has no tag for a note: it gives a scanned book's
notes as lists whose items cut across the printed notes, or as paragraphs. This module only reads: it says which printed
lines are one note, told by the run of the numbers (each note one more than the last, or 1 again under a new subheading)
and by where the numbers stand on the page. apply.py writes the tags, verify.py reads the result again with the same rules.
Nothing here changes or repairs text: a number OCR misread ("I." for 1, "2 1" for 21) is only recognised as the one expected."""
import collections, re, statistics
from lib import backmatter

STRICT = re.compile(r'^[\[(]?\s?(\d(?:\s?\d){0,2})\s?([.,)\]:-]?)(?=\s|$|[^\d\s.,:)\]–—-]|(?<=\.)1\s[a-z])')
LETTERED = re.compile(r'^(\d{1,3})\s?([a-d])\s?[.)]\s')   # "9a.": a note added after note 9
LOOSE = re.compile(r'^[\[(]?\s?([0-9IilL|!\]OoQSsBZzGgqbtTJA](?:\s?[0-9IilL|!\]OoQSsBZzGgqbtTJA]){0,2})\s?([.,)\]:])(?=\s|$|[^\d\s])')
AS_DIGIT = {**{c: '1' for c in 'IilL|!]tTJ'}, **{c: '0' for c in 'OoQ'}, **{c: '5' for c in 'Ss'}, 'B': '8', 'Z': '2', 'z': '2', 'G': '6', 'b': '6', 'g': '9', 'q': '9', 'A': '4'}
# a heading that names the notes with something beside them: "Notes and References", "References and Notes", "Chapter Notes"
_WITH = r'(?:references?|sources?|bibliography|citations?|abbreviations?|comments?|further\s+reading)'
_BEFORE = rf'(?:(?:chapter|source|reference|{_WITH}\s+(?:and|&))\s+)?'
_AFTER = rf'(?:\s+(?:and|&)\s+{_WITH})?'
_NOTES = rf'(?:{_BEFORE}|end\s?)notes?{_AFTER}(?:\s+(?:to|on|for)\b.{{0,60}})?'
HEADING = re.compile(rf'^(?:{_NOTES}|' r'(?:chapter|part|section|book)\s+(?:[\divxlc]+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|'
                     r'twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|[^\W\d_]{1,3}\s?[^\W\d_]{1,3})\b(?!\s?[;,)]).{0,80}|introduction|preface|prologue|epilogue|conclusions?|'
                     r'afterword|foreword|appendix(?:\s+\w{1,4})?)\W*$', re.I)
NOTES_HEAD = re.compile(rf'^{_NOTES}\W*$', re.I)
NOTES_LINE = re.compile(rf'^(?:{_BEFORE}|e\s?n\s?d\s?)n\s?o\s?t\s?e\s?s?{_AFTER}' r'(?:\s(?:to|on|for)\b.{0,60}|\s?[:.–—-].{0,60}|\W*)$', re.I)   # the same, its letters set apart ("N O T ES") or its chapter named ("NOTES: Welcome")
RUNNING = re.compile(r'^(?:\d{1,4}\s*)?[^\w]*(?:end\s?)?notes?\b.{0,60}$|^\d{1,4}$|^[ivxlc]{1,7}$', re.I)
PAGE_NO = re.compile(r'^\d{1,4}\s+(?=\D)|(?<=[^\d\s])\s+\d{1,4}$')      # the page number beside a running head
SENTENCE_END = re.compile(r'[.!?)\]"”’\'*\d]\s*$')
GAP_MAX = 3                                      # numbers in a row that may be unread; past this the sequence is broken
NOTES_MIN = 5                                    # fewer numbered notes than this: not told apart from an ordinary list
UNREAD_MAX = 0.10                                # more than this share of the notes not told apart refuses the section
NOTE_LINES_MAX = 150                             # a note read longer than this many lines: the numbers were misread
CARRIED_MAX = 12                                 # the last note's lines taken over a page end, where no number follows to close it
CENTRED = 30.0                                   # a numbered chapter title ("4. New Theories") stands this far in from the note numbers
INTRO_MAX = 12                                   # lines of introduction between the "Notes" heading and note 1
X_TOL = 7.0                                      # a note's number stands this close to the page's other note numbers (right-aligned ones shift)
TAIL_PAGES = 12                                  # pages read past the last notes page: where its last note ends, and whether more notes follow
NOT_READ = {'Figure', 'Formula', 'Table', 'TOC', 'TOCI', 'Caption', 'Form'}      # tags whose text is never a note's: neither side reads it
TAIL_NEXT = 2                                   # the next number closes the last note only this many pages past the range, or sooner

SAID = {'no_lines': 'no printed line could be read on them', 'has_note_tags': 'they already have note tags',
        'no_numbered_notes': 'no numbered notes were found', 'few_notes': f'fewer than {NOTES_MIN} numbered notes were found',
        'numbers_not_read': 'too many of the note numbers could not be read', 'starts_inside_text': 'other text stands before the first note',
        'other_text_between': 'too much of the text between the notes does not belong to one', 'spoken_text': 'a tag there has spoken text or alt text',
        'list_spoken_text': 'a list there has spoken text or alt text', 'list_shape': 'a list there holds tags that must stay whole',
        'list_languages': 'a list there is in two languages', 'list_items': 'a list there could not be taken apart',
        'list_outside_section': 'a list there also holds text of another page',
        'notes_cannot_move': 'too many of the notes share a piece of text with the note beside them', 'mixed_container': 'their tags stand in different parts of the document',
        'named_elsewhere': 'a bookmark, a link or another tag points at a tag there',
        'container_emptied': 'a part of the document would be left empty', 'containers_out_of_order': 'their tags do not follow the printed order',
        'stm_refusal': 'their text is drawn in a way that could not be moved safely'}

def number(t):
    """(value, sure, has punctuation) of the number a line opens with, or None. sure: digits only."""
    m = STRICT.match(t)
    if m: return int(re.sub(r'\s', '', m.group(1))), True, bool(m.group(2))
    m = LOOSE.match(t)
    if m:
        d = ''.join(AS_DIGIT.get(c, c) for c in re.sub(r'\s', '', m.group(1)))
        if d[0] != '0': return int(d), False, True
    return None

def _caps(t):
    """A numbered subheading in capitals ("4. REPORTS OF THE …"), not a note."""
    w = re.sub(r'^\W*\d+\W*', '', t)
    return len(t) <= 80 and sum(c.isalpha() for c in w) >= 8 and sum(c.isupper() for c in w) >= 0.9 * sum(c.isalpha() for c in w)

def _straight(ls):
    """Do the lines already stand on one or two left edges (the margin and an indent)? _slant alone takes a page with many
    indented lines and few on the margin for a slanted one, and moves its numbers apart."""
    xs = sorted(l['x'] for l in ls)
    def best(v): return max(([x for x in v if a <= x <= a + 2.0] for a in v), key=len, default=[])
    one = best(xs); two = best([x for x in xs if x not in one])
    return len(one) + len(two) >= 0.8 * len(xs)

def _xs(lines):
    """Each line's left edge, a slanted page column straightened."""
    out, cols = {}, collections.defaultdict(list)
    for l in lines: cols[l['pg'], l['col']].append(l)
    for ls in cols.values():
        b, t0 = 0.0 if _straight(ls) else backmatter._slant(ls), min(l['top'] for l in ls)
        for l in ls: out[id(l)] = l['x'] - b * (l['top'] - t0)
    return [out[id(l)] for l in lines]

def _running(lines, txt):
    """A page's running head or page number left as text: its first or last line, with "Notes" or a number alone."""
    out, by_pg = set(), collections.defaultdict(list)
    for i, l in enumerate(lines): by_pg[l['pg']].append(i)
    first = min(by_pg, default=None)
    for pg, ii in by_pg.items():
        if len(ii) < 3: continue
        for i in (min(ii, key=lambda i: lines[i]['top']), max(ii, key=lambda i: lines[i]['bottom'])):
            t = txt[i]
            if (RUNNING.match(t) and not (pg == first and NOTES_HEAD.match(t)) or backmatter.running_head(t) or PAGE_NO.search(t) and notes_head(t)) and len(t) <= 80: out.add(i)
    return out

def _next_letter(t, n):
    """The letter a note added after the note that opens with t would have: a, or the one after t's own ("9a." is followed by "9b.")."""
    m = LETTERED.match(t)
    return chr(ord(m.group(2)) + 1) if m and int(m.group(1)) == n else 'a'

def _chain(lines, txt, xs, head, skip, near=None):
    """[(line, number, unread before it, restart)]: the lines a note starts on. near(i): the number stands where the page's
    other note numbers stand (None on the first reading)."""
    num = [None if i in skip or i in head else number(t) for i, t in enumerate(txt)]
    N = len(lines); starts, caps, n, fresh = [], set(), None, True   # fresh: a heading since the last note
    def ok(i, sure): return (near is None or near(i)) and (sure or near is not None)
    def comes(i, want, stop):                    # the next number read after line i that is one of want, before one of stop
        for j in range(i + 1, min(N, i + 160)):
            v = num[j]
            if v is None or not ok(j, v[1]): continue
            if v[0] in want: return True
            if v[0] in stop and v[1]: return False
        return False
    for i in range(N):
        if i in head: fresh = True; continue
        v = num[i]
        if v is None: continue
        m = LETTERED.match(txt[i]) if n is not None and near is not None else None   # before the plain number: "9a." opens with a 9 too
        if m and int(m.group(1)) == n and m.group(2) == _next_letter(txt[starts[-1][0]], n) and near(i): starts.append((i, n, 0, False)); continue
        val, sure, _ = v
        if n is not None and val == n + 1 and _caps(txt[i]) and comes(i, {1}, {val + 1}): caps.add(i); fresh = True; continue
        if val == 1 and sure and near is not None and fresh and comes(i, {2}, {1}): starts.append((i, 1, 0, True)); n = 1; fresh = False; continue
        if n is not None and val == n + 1 and ok(i, sure): starts.append((i, val, 0, False)); n = val; fresh = False; continue
        named = sure and i > 0 and i - 1 not in skip and HEADING.match(txt[i - 1])   # right under a chapter's name: its only note, perhaps
        if val == 1 and ok(i, sure) and (comes(i, {2}, {1, (n or 0) + 1}) or (fresh and n is not None) or named):
            starts.append((i, 1, 0, True)); n = 1; fresh = False; continue
        base = 0 if fresh and val <= GAP_MAX + 1 and not (n is not None and val > n) else n
        if base is not None and sure and base + 1 < val <= base + 1 + GAP_MAX and ok(i, True) and comes(i, {val + 1}, {base + 1}):
            starts.append((i, val, val - base - 1, base == 0)); n = val; fresh = False
    return starts, caps

def read_notes(units, heads, text_of, last=None):
    """units: each run's characters (dicts with pg, x0, x1, top, bottom, text); heads: the indexes of units inside a heading's
    own tag, which stays as it is. last: the last page of the notes; units after it are read only to see where the last note
    ends and whether more notes follow. Returns {'groups': [{'kind', 'n', 'page', 'lines', 'paras': [[line, …], …]}],
    'of': {(unit, char): (group, para)}, 'why': None or the reason the section is refused (SAID), 'notes', 'unread',
    'headed': a "Notes" heading stands where they begin, 'z': the last note's group when it runs on past `last`,
    'after': the numbered notes that go on past `last`}. kind: 'note' one printed note; 'unsure' lines that hold a note whose
    number wasn't read (kept as paragraphs); 'head' a subheading; 'text' text before the first note or after the last;
    'running' a running head; 'beyond' what starts past `last`."""
    lines = backmatter.read_lines(units, visual={c['pg'] for cs in units for c in cs if c.get('pg')})
    txt = [backmatter.norm(text_of(backmatter.line_chars(l, units))) for l in lines]
    if last is None: last = max((l['pg'] for l in lines), default=0)
    def none(why): return {'groups': [], 'of': {}, 'why': why, 'notes': 0, 'unread': 0, 'headed': False, 'z': None, 'after': None}
    if not any(l['pg'] <= last for l in lines): return none('no_lines')
    tagged = {i for i, l in enumerate(lines) if sum(1 for u, _ in l['chars'] if u in heads) * 2 > len(l['chars'])}
    run = _running(lines, txt) - tagged
    stop = {i for i, t in enumerate(txt) if i not in run and backmatter.heading_kind(t)}   # "Bibliography", "Index": the notes end there
    N = next((i for i in sorted(stop) if lines[i]['pg'] > last), len(lines))   # nothing past such a heading is read
    lines, txt = lines[:N], txt[:N]
    tagged, run, stop = ({i for i in s if i < N} for s in (tagged, run, stop))
    past = [l['pg'] > last for l in lines]
    xs = _xs(lines)
    first, _ = _chain(lines, txt, xs, tagged | stop, run)
    by = collections.defaultdict(list)
    for i, *_ in first: by[(lines[i]['pg'], lines[i]['col'])].append(xs[i])
    rows = collections.defaultdict(list)
    for i in range(N):
        if i not in run and i not in tagged: rows[(lines[i]['pg'], lines[i]['col'])].append(i)
    marg = {k: min((x for x in v if sum(1 for y in v if abs(x - y) <= 2.5) >= 2), default=min(v)) for k, v in ((k, [xs[i] for i in ii]) for k, ii in rows.items())}
    mode = {k: statistics.median(v) for k, v in by.items()}
    offs = [mode[k] - marg[k] for k in mode if k[0] <= last and len(by[k]) >= 2 and len(rows[k]) > 1.3 * len(by[k])]
    usual = statistics.median(offs) if offs else None    # how far the numbers stand from the margin, where turnovers show it
    def near(i):
        k = (lines[i]['pg'], lines[i]['col'])
        if len(by.get(k, ())) >= 3: return abs(xs[i] - mode[k]) <= X_TOL
        if usual is None or k not in marg: return True
        return abs(xs[i] - marg[k] - usual) <= X_TOL or len(rows[k]) <= 1.3 * max(1, len(by.get(k, ())))
    starts, caps = _chain(lines, txt, xs, tagged | stop, run, near)
    at = {i: (v, gap, re_) for i, v, gap, re_ in starts}
    pitch = {}
    for k, ii in rows.items():
        d = [lines[b]['top'] - lines[a]['top'] for a, b in zip(ii, ii[1:]) if lines[b]['top'] > lines[a]['top']]
        pitch[k] = statistics.median(d) if d else 12.0
    right = {k: sorted(lines[i]['x1'] for i in ii)[int(0.9 * (len(ii) - 1))] for k, ii in rows.items()}
    def headlike(j, restart):
        k = (lines[j]['pg'], lines[j]['col']); t = txt[j]
        if HEADING.match(t): return True
        if not restart or len(t) > 90 or number(t) and t[:1].isdigit() and not _caps(t) and not (k in mode and xs[j] - mode[k] >= CENTRED) or SENTENCE_END.search(t) and not re.search(r'[a-z]{3}\d{0,2}$|\(.*\)$', t): return False
        wide = right[k] - marg[k]
        up = j - 1
        while up >= 0 and up in run: up -= 1
        apart = up < 0 or lines[up]['pg'] != lines[j]['pg'] or lines[j]['top'] - lines[up]['top'] >= 1.35 * pitch[k] or up in head
        return lines[j]['x1'] < right[k] - 0.08 * wide and (apart or xs[j] - marg[k] > 0.2 * wide)
    head = tagged | caps
    for i, v, gap, re_ in starts:
        j, got = i - 1, []
        while j >= 0 and j not in tagged and j not in at and len(got) < 3:
            if j in run: j -= 1; continue
            got.append(j); j -= 1
        for n_ in range(len(got), 0, -1):        # the longest block of lines right above the number, its top line set apart
            blk = got[:n_]
            top = blk[-1]
            up = top - 1
            while up >= 0 and up in run: up -= 1
            apart = up < 0 or up in head or lines[up]['pg'] != lines[top]['pg'] or lines[top]['top'] - lines[up]['top'] >= 1.35 * pitch[(lines[top]['pg'], lines[top]['col'])]
            if HEADING.match(txt[top]) and txt[top][:1].isupper() and (re_ or apart and SENTENCE_END.search(txt[up]) and not txt[top].endswith('.')) or (re_ and all(headlike(x, True) or x is not top for x in blk) and headlike(top, True)):
                if all(len(txt[x]) <= 90 and not (x != top and SENTENCE_END.search(txt[x]) and txt[x].endswith('.')) for x in blk):
                    head |= set(blk); break
    if not any(not past[i] for i in at): return none('no_numbered_notes')
    groups, cur = [], None
    def new(kind, i, n=None): groups.append({'kind': kind, 'n': n, 'page': lines[i]['pg'], 'paras': [[i]]}); return groups[-1]
    off = lambda i: xs[i] - marg.get((lines[i]['pg'], lines[i]['col']), xs[i])
    prev = None
    for i in range(N):
        if past[i] and prev is not None and not past[prev] and cur is not None and cur['kind'] == 'text': cur = None   # the range ends here
        if i in run: new('running', i); continue
        if i in stop: cur = new('text', i); prev = i; continue
        if i in tagged: new('heading', i); cur = None; prev = i; continue
        if i in head:
            if groups and groups[-1]['kind'] == 'head' and prev in head and past[prev] == past[i]: groups[-1]['paras'][0].append(i)
            else: new('head', i)
            cur = None; prev = i; continue
        if i in at:
            v, gap, _ = at[i]
            if past[i] and (cur is None or cur['page'] <= last): pass   # numbers not read past the range say nothing of the notes in it
            elif gap and cur is not None: cur['kind'] = 'unsure' if cur['kind'] == 'note' else cur['kind']; cur['gap'] = gap
            elif gap: groups.append({'kind': 'gap', 'n': None, 'page': lines[i]['pg'], 'paras': [], 'gap': gap})
            m = LETTERED.match(txt[i]); before = cur['n'] if cur is not None else None
            cur = new('note', i, v); prev = i
            if m and before == v: cur['letter'] = m.group(2)
            if gap: cur['after_gap'] = True
            continue
        if cur is None: cur = new('text', i); prev = i; continue
        if prev is not None and _opens(lines, xs, off, i, prev, cur, usual, txt): cur['paras'].append([i])
        else: cur['paras'][-1].append(i)
        prev = i
    for g_ in groups:
        g_['lines'] = sum(len(p) for p in g_['paras'])
        if g_['page'] > last: g_['was'], g_['kind'] = g_['kind'], 'beyond'
    notes = [g_ for g_ in groups if g_['kind'] in ('note', 'unsure')]
    z = notes[-1]; zi = next(k for k, g_ in enumerate(groups) if g_ is z)
    nx = next((g_ for g_ in groups[zi + 1:] if g_['kind'] not in ('running', 'heading', 'head') and g_.get('was') not in ('running', 'heading', 'head')), None)
    if not (nx is not None and nx.get('was') in ('note', 'unsure') and _follows(z, nx) and not nx.get('after_gap') and nx['page'] <= last + TAIL_NEXT): nx = None
    # when no next number closes it, nothing marks where the last note ends: it goes no further than its own page, or a wide
    # gap on it, and only to the end of a sentence
    if nx is None:
        ll = [i for p in z['paras'] for i in p]
        def parts_(a, b): return lines[a]['pg'] != lines[b]['pg'] or lines[a]['col'] == lines[b]['col'] and lines[b]['top'] - lines[a]['top'] >= 2.2 * pitch[(lines[b]['pg'], lines[b]['col'])]
        def next_cut(a): return next((k for k in range(a, len(ll)) if parts_(ll[k - 1], ll[k])), None)
        cut = next_cut(1)
        if cut and lines[ll[cut]]['pg'] == lines[ll[cut - 1]]['pg'] + 1 and not SENTENCE_END.search(txt[ll[cut - 1]]):
            e_ = next_cut(cut + 1) or len(ll)        # cut by the page in mid-sentence: its few lines at the top of the next page
            para = {i: k for k, p in enumerate(z['paras']) for i in p}
            if e_ - cut <= CARRIED_MAX and len({para[i] for i in ll[cut - 1:e_]}) == 1 and SENTENCE_END.search(txt[ll[e_ - 1]]):
                cut = e_ if e_ < len(ll) else None
        if cut and SENTENCE_END.search(txt[ll[cut - 1]]): _cut(groups, zi, z, ll[:cut], ll[cut:], lines, last)
        elif cut: z['kind'] = 'unsure'
    for g_ in notes:
        if g_['lines'] > NOTE_LINES_MAX: g_['kind'] = 'unsure'; g_['long'] = True
    for g_, fw in zip(notes, notes[1:] + [nx]):
        held = _numbers_inside([txt[i] for p in g_['paras'] for i in p][1:], g_['n'], fw is not None and _follows(g_, fw) and not g_.get('gap'))
        if held: g_['kind'] = 'unsure'; g_['gap'] = max(g_.get('gap', 0), held)
    # a later line that opens with the note's own number, where the numbers stand: the number above it may be a date or a page
    # ("31 March 1920" in note 30), and this line the note
    stand = collections.defaultdict(list)
    for i in at: stand[(lines[i]['pg'], lines[i]['col'])].append(xs[i])
    stand = {k: statistics.median(v) for k, v in stand.items()}
    def there(i):
        k = (lines[i]['pg'], lines[i]['col'])
        return abs(xs[i] - stand.get(k, marg.get(k, xs[i]) + (usual or 0.0))) <= X_TOL
    for q, g_ in zip([None] + notes, notes):
        ii = [i for p in g_['paras'] for i in p]
        again = next((v for i, v in ((i, number(txt[i])) for i in ii[1:] if i not in run) if v and v[0] == g_['n'] and v[1] and there(i)), None)
        if again is None: continue
        g_['kind'] = 'unsure'; g_['again'] = True
        if q is not None and not ((number(txt[ii[0]]) or (0, 0, False))[2] and not again[2]) and q['kind'] == 'note' and _follows(q, g_): q['kind'] = 'unsure'
    # a new count with no subheading above it: the note before it may hold the subheading's words
    for a, b in zip(groups, groups[1:]):
        if a['kind'] == 'note' and b['kind'] == 'note' and b['n'] == 1 and not b.get('letter') and not SENTENCE_END.search(txt[a['paras'][-1][-1]]): a['kind'] = 'unsure'
    ll = [i for p in z['paras'] for i in p]
    if z['kind'] == 'unsure' and past[ll[-1]]: _cut(groups, zi, z, [i for i in ll if not past[i]], [i for i in ll if past[i]], lines, last)   # it stays as it was
    sure = sum(1 for g_ in groups if g_['kind'] == 'note')
    bad = sum(1 + g_.get('gap', 0) for g_ in groups if g_['kind'] == 'unsure') + sum(g_.get('gap', 0) for g_ in groups if g_['kind'] in ('gap', 'text'))
    groups = [g_ for g_ in groups if g_['paras']]
    of = {}
    for gi, g_ in enumerate(groups):
        for pi, p in enumerate(g_['paras']):
            for i in p:
                for uk in lines[i]['chars']: of[uk] = (gi, pi)
    t0 = next(k for k, g_ in enumerate(groups) if g_['kind'] in ('note', 'unsure'))
    loose = sum(g_['lines'] for g_ in groups[t0:] if g_['kind'] == 'text')
    inside = sum(g_['lines'] for g_ in groups[t0:] if g_['kind'] in ('note', 'unsure'))
    into = t0 > 0 and next((g_['kind'] for g_ in reversed(groups[:t0]) if g_['kind'] != 'running'), '') == 'text' and not groups[t0 - 1].get('gap')
    if into:                                     # a few lines between the section's own "Notes" heading and note 1 are its introduction
        pre = [g_ for g_ in groups[:t0] if g_['kind'] != 'running']
        into = not (NOTES_HEAD.match(txt[pre[0]['paras'][0][0]]) and sum(g_['lines'] for g_ in pre if g_['kind'] == 'text') <= INTRO_MAX and groups[t0]['n'] == 1)
    why = 'few_notes' if sure < NOTES_MIN else 'numbers_not_read' if bad > UNREAD_MAX * (sure + bad) else \
        'starts_inside_text' if into else 'other_text_between' if loose > 0.25 * (loose + inside) else None
    i0 = groups[t0]['paras'][0][0]                   # a "Notes" heading or running head where the notes begin, its page number left out
    headed = any(notes_head(txt[i]) for i in range(N) if i <= i0 or i in run and lines[i]['pg'] == lines[i0]['pg'])
    ended = any(z['paras'][-1][-1] < i for i in stop)      # a bibliography or an index follows inside the range
    after = collections.Counter(g_['page'] for g_ in groups if g_.get('was') in ('note', 'unsure') and not ended)
    pgs = [] if not after or min(after) > last + TAIL_NEXT else [min(after)]
    while pgs and after.get(pgs[-1] + 1): pgs.append(pgs[-1] + 1)      # up to the first page where no note starts
    n_ = sum(after[p] for p in pgs)
    return {'groups': groups, 'of': of, 'why': why, 'notes': sure, 'unread': bad, 'lines': sum(1 for x in past if not x), 'loose': loose,
            'line_text': txt, 'read': lines, 'usual': usual, 'counts': sum(1 for g_ in groups if g_['kind'] != 'beyond' and g_['n'] == 1 and not g_.get('letter')),
            'headed': headed, 'z': next((k for k, g_ in enumerate(groups) if g_ is z), None) if any(past[i] for p in z['paras'] for i in p) else None,
            'after': {'notes': n_, 'pages': [pgs[0], pgs[-1]]} if n_ and (nx is not None or n_ >= NOTES_MIN) else None}

def notes_head(t):
    """Is t a "Notes" heading, or a running head that says so beside its page number ("Notes to Chapter 1", "212 NOTES")?"""
    return bool(NOTES_LINE.match(PAGE_NO.sub('', t)))

def _follows(a, b):
    """Note b is the one after note a: the next number, or a letter added to a's own."""
    return b['n'] == a['n'] + 1 or b['n'] == a['n'] and bool(b.get('letter'))

def _cut(groups, zi, z, keep, rest, lines, last):
    """The last note keeps the lines `keep`; what follows becomes text of its own, the part past the last page apart."""
    ks = set(keep)
    z['paras'] = [p for p in ([i for i in p if i in ks] for p in z['paras']) if p]; z['lines'] = len(keep)
    new = [{'kind': kind, 'n': None, 'page': lines[ii[0]]['pg'], 'paras': [ii], 'lines': len(ii)} for kind, ii in
           (('text', [i for i in rest if lines[i]['pg'] <= last]), ('beyond', [i for i in rest if lines[i]['pg'] > last])) if ii]
    groups[zi + 1:zi + 1] = new

def _numbers_inside(texts, n, follows):
    """How many other notes may be hidden in note n, wherever their numbers stand on the page: the lines that open with n + 1,
    n + 2, … ; or any count of three or more, unless note n + 1 follows (the count is then a list in the note itself).
    A guard on the reading, so that a run of notes is never taken for one."""
    vs = [v[0] for v in map(number, texts) if v and v[1] and v[2]]
    want = n + 1
    for v in vs:
        if v == want: want += 1
    best = run = 0
    for a, b in zip([None] + vs, vs): run = run + 1 if a is not None and b == a + 1 else 1; best = max(best, run)
    return max(want - n - 1, best if best >= 3 and not follows else 0)

def _opens(lines, xs, off, i, p, cur, usual, txt):
    """Line i opens a new paragraph of the note it stands in (its numbers' lines are set in from the margin): it is set in
    and the line above isn't, or it is back on the margin after a passage set in whole."""
    if usual is None or usual < backmatter.ALIGN_INDENT[0]: return False   # a hanging indent: every line under the number is set in
    a, b = off(i) >= backmatter.ALIGN_INDENT[0], off(p) >= backmatter.ALIGN_INDENT[0]
    if a and not b: return bool(SENTENCE_END.search(txt[p]) or txt[p].endswith(':'))
    if not a and b:
        last = cur['paras'][-1]
        return len(last) >= 2 and all(off(k) >= backmatter.ALIGN_INDENT[0] for k in last)
    return False
