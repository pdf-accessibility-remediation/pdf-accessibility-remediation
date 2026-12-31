"""c2groups.py (#227): "Suggested Groups", similar decisions of the AI that a person may look at and approve or reject together. Local code, no AI.

Every card stays on the review page. A group only shows the same decisions side by side, each with what is needed to judge it, and one press decides those
that were shown and stay selected. Nothing here changes the work order: each decision is the one that its own card would give.

    build(...)          the groups of a book, with the pictures they show: headings (lib/rankgroups.py), misread OCR words, running heads that repeat word
                        for word, hiding rules with nothing left to read in the finished PDF, one picture in many places, phonetic spellings
    kept(...)           the same, read once and kept in _audit until the PDF, the order or a rule here changes
    press(...)          one press, checked against the saved choices as a whole: every row of it is approved (or rejected), or none is (Refused)
    undo(...)           takes one press back, but for the rows a person decided by hand since
    held(...)           the presses that still stand behind a choice, for the next session
    verified_rows(...)  a draft's choices without a group mark that no press of the server stands behind
    records(...) / of(review)      for review.json, and for the report's "Approved in a Group" and "Rejected in a Group"

A press is believed for what a person saw (the rows shown in full, their pictures loaded, the rows selected by hand) and for nothing else: what a row
is, whether it belongs to the group and what it would change are read here again. The list of presses is the server's own; a page can't send one.
"""

import collections, contextlib, datetime, difflib, hashlib, json, os, re, secrets, shutil, subprocess, sys, types, unicodedata
from collections.abc import Callable
from typing import Any
from lib import autoclear, langtag, ocrwords, picidentity, plainerrors, rankgroups

VERSION = 5  # of the rules below: a new number reads every book again
FILE, FOLDER = 'suggested_groups.json', 'suggested'
MARK, KEY, PRESSES = (
    'suggested',
    'suggested_groups',
    'suggested_presses',
)  # a decision's `bulk`; review.json's list; the draft's list of presses
TEN = 10
HEADINGS, WORDS, RUNNING, PICTURE, SPELLING = 'headings', 'ocr_words', 'running_heads', 'picture', 'spellings'
CLEAN = 'clean_rules'
CLEAN_PAGES = 3  # a rule of such a group hides lines on this many pages or more
MOST_PLACES, LENGTH, ALIKE = (
    8,
    3,
    0.4,
)  # places of a word form that stands in a group; letters it may gain or lose; how alike the two must be
DOT, CAPTION, ELSEWHERE, UNSURE = (
    'Adds a Dot the Scan May Not Show',
    'A Caption May Belong to It',
    'Not a Decoration Everywhere',
    'Something to Check',
)
APART = 'decided on its own'  # another place of a picture, also a decoration to the AI: it has its own card
STALE = 'This list changed in another window, so nothing changed here. Check the rows again.'
NOT_SEEN = (
    'Nothing changed, because some rows have not been shown in full yet. Scroll through the list, then try again.'
)
NO_PICTURE = 'Nothing changed, because a picture in this list did not load. Reload the page, then check the rows again.'
BY_HAND = 'Nothing changed. Tick each row that has a note yourself, then try again.'
CONFIRM = 'Nothing changed. Confirm the notes above the list first.'
NONE = 'Select at least one row first.'
NO_NAME = 'Nothing changed. Enter your name as the reviewer first.'
PICK = 'Nothing changed. Select the rows to reject yourself, then try again.'
NO_REJECT = 'Nothing changed. Choose a language for these words, or decide each one in its own row under "Languages".'
APPROVE, REJECT = (
    'approve',
    'reject',
)  # what a press does with its rows; a press saved without an `action` approved them


def _unread(what: str, e: Exception) -> str:
    plainerrors.note(f'{what} could not be read', e)
    return 'could not be read'


def _l(x):
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []


def _sha(x):
    return hashlib.sha256(
        json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode()
    ).hexdigest()[:16]


def plain(d):
    return {k: v for k, v in (d or {}).items() if v not in (None, '')}


def token(g):
    return _sha([VERSION, g])


def _around(cs):
    return [min(c['x0'] for c in cs), min(c['top'] for c in cs), max(c['x1'] for c in cs), max(c['bottom'] for c in cs)]


# ------------------------------------------------------------------ misread OCR words
def adds_dot(ocr, reads):
    """The reading has ṇ or ṃ where the OCR read a plain n or m, however the two are written (one character, or a letter and U+0323)."""

    def letters(t):
        out = []
        for c in unicodedata.normalize('NFD', str(t or '')):
            if unicodedata.combining(c) and out:
                out[-1][1].add(c)
            else:
                out.append([c.lower(), set()])
        return out

    a, b = letters(ocr), letters(reads)
    return any(
        a[i + k][0] in 'nm' and '\u0323' in b[j + k][1] and '\u0323' not in a[i + k][1]
        for i, j, n in difflib.SequenceMatcher(
            None, [x[0] for x in a], [x[0] for x in b], autojunk=False
        ).get_matching_blocks()
        for k in range(n)
    )


def word_alone(it):
    """Why an OCR word stays a card of its own, before its places are looked for."""
    a, b, n = str(it.get('before') or ''), str(it.get('ai') or ''), (it.get('context') or {}).get('count')
    if not a or not b or a == b or type(n) is not int or n < 1:
        return 'nothing to compare'
    if n > MOST_PLACES:
        return 'in more than eight places'
    if any(c.isdigit() for c in a + b):
        return 'it holds a digit'
    if (
        len(b.split()) != 1
        or abs(len(a) - len(b)) > LENGTH
        or difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() < ALIKE
    ):
        return 'the two differ a lot'
    if not (it['context'].get('word')):
        return 'the scan has no picture of it'
    return None


JOINED = re.compile(
    r'(?:the|of|and)(?=\w{5})', re.I
)  # words the OCR runs together with the next one, which the correction then splits (apply.py GLUE)


def find_words(forms, pages, skip=()):
    """{form: [(page, box)]}, and the forms that also stand inside a longer word or on a page read or corrected as a whole, where the correction works
    differently. forms: as the OCR wrote them. pages: {page: lib/plpages.py's}."""
    forms = set(forms)
    at, more = collections.defaultdict(list), set()
    chars = lambda n: pages[n].chars
    for n in sorted(pages):
        for w in ocrwords.words(chars(n), chars):
            t = ''.join(c['text'] for c in w)
            c = ocrwords.core(t)
            if c in forms:
                ink = [x for x in w if x['text'].strip()]
                at[c].append((n, _on(pages[n], _around(ink))))
                if n in skip:
                    more.add(c)
                continue
            m = re.match(r'^(\W*)(.*?)(\W+\d+\W*)$', t, re.S) or re.match(r"^(\W*)(.*?)(['’]s\W*)$", t, re.S)
            for f in ([m.group(2)] if m else []) + [JOINED.sub('', c, count=1)] + re.split(r'\W+', c):
                more |= {f} & forms
    return at, more


def word_groups(items, at, more, why):
    its = [it for it in items if it.get('key') == 'ocr_words']
    twice = collections.Counter(str(it.get('before')) for it in its)
    rows = []
    single = {str(it.get('before')) for it in items if it.get('key') == 'ocr_places'}
    for it in its:
        f = str(it.get('before'))
        r = word_alone(it) or (
            'two readings name it'
            if twice[f] > 1
            else 'one of its places has a reading of its own'
            if f in single
            else 'it also stands inside a longer word, or on a page corrected as a whole'
            if f in more
            else 'its places in the PDF are not the ones counted'
            if len(at.get(f, ())) != it['context']['count']
            else None
        )
        if r:
            why[it['id']] = r
            continue
        rows.append(
            {
                'id': it['id'],
                'page': at[f][0][0],
                'ocr': f,
                'reads': it['ai'],
                'count': it['context']['count'],
                'note': DOT if adds_dot(f, it['ai']) else None,
                'places': [
                    {'page': p, 'shot': f'w{it["context"].get("word_id")}-{k}.png', 'box': b}
                    for k, (p, b) in enumerate(at[f])
                ],
            }
        )
    if len(rows) < 2:
        return []
    rows.sort(key=lambda r: (r['note'] is None, r['page'], r['ocr']))
    return [{'id': 'words', 'kind': WORDS, 'ten': True, 'notes': [], 'rows': rows}]


# ------------------------------------------------------------------ running heads
def template(t):
    """The words of a line without the page number at one of its ends."""
    return ' '.join(
        re.sub(
            r'^\W*(?:\d+|[ivxlc]+)\b\W*|\W*\b(?:\d+|[ivxlc]+)\W*$', '', ' '.join(str(t or '').split()), count=1
        ).split()
    )


def running_groups(items, trial, taken, why):
    """Hiding rules whose every line prints the same words, two rules or more to the group. What else a rule names, or leaves, is said on the group."""
    by = collections.defaultdict(list)
    trial = trial or {}
    odd = {
        (x.get('page'), x.get('edge'), ' '.join(str(x.get('text') or '').split())) for x in _l(trial.get('hidden_odd'))
    }
    for it in items:
        if it.get('key') != 'artifacts' or it['loc'][1] != 'text_rules' or it['id'] in taken:
            continue
        n = it['loc'][2] + 1
        lines = [x for x in _l(trial.get('hidden_lines')) if x.get('card') == n]
        words = {template(x.get('text')) for x in lines}
        if not lines:
            why[it['id']] = 'the trial run hides no line of its own by it'
        elif len(words) != 1 or not re.search(r'[^\W\d_]{2}', next(iter(words))):
            why[it['id']] = 'its lines do not all repeat the same words'
        elif any(x.get('as') != 'text' or any(x.get(k) for k in ('part', 'untagged', 'added', 'kept')) for x in lines):
            why[it['id']] = 'a line is hidden in part, or has no tag'
        else:
            by[next(iter(words))].append((it, lines))
    out = []
    for words, its in sorted(by.items()):
        if len(its) < 2:
            why.update({it['id']: 'no other rule hides the same words' for it, _ in its})
            continue
        rows = [
            {
                'id': it['id'],
                'page': lines[0]['page'],
                'band': it['ai'].get('band'),
                'note': UNSURE
                if it['context'].get('notes')
                or any((x.get('page'), x.get('edge'), ' '.join(str(x.get('text')).split())) in odd for x in lines)
                else None,
                'lines': [
                    {
                        'page': x['page'],
                        'text': x['text'],
                        'edge': x.get('edge'),
                        **(
                            {'odd': True}
                            if (x.get('page'), x.get('edge'), ' '.join(str(x.get('text')).split())) in odd
                            else {}
                        ),
                    }
                    for x in lines
                ],
            }
            for it, lines in its
        ]
        out.append(
            {'id': 'running:' + _sha(words), 'kind': RUNNING, 'ten': False, 'words': words, 'notes': [], 'rows': rows}
        )
    return out


# ------------------------------------------------------------------ hiding rules with nothing left to read
def rule_conflicts(log: dict[str, Any] | None) -> list[int]:
    """The numbers, from 1, of the hiding rules that apply.py's log says anything against: a line refused, kept, hidden in part or still read."""
    log = log if isinstance(log, dict) else {}
    out = set()
    for name, key in (
        ('text_rule_guard', 'index'),
        ('text_rules_refused', 'index'),
        ('rules_kept', 'rule'),
        ('rules_already_hidden', 'rule'),
        ('hidden_odd', 'rule'),
        ('deferred', 'rule'),
    ):
        out |= {x.get(key) for x in _l(log.get(name))}
    for x in _l(log.get('deferred')):
        out |= set(x.get('rules') or [])
    out |= {x.get('rule') for x in _l(log.get('band_rules')) if x.get('part') or x.get('left')}
    return sorted(n for n in out if type(n) is int)


def _rule_lines(it: dict[str, Any], trial: dict[str, Any]) -> list[dict[str, Any]]:
    """The lines that a rule hides in the trial run, or a ValueError with what is against them."""
    rule = it['ai'] if isinstance(it.get('ai'), dict) else {}
    lines = [x for x in _l(trial.get('hidden_lines')) if x.get('card') == it['loc'][2] + 1]
    if not lines:
        raise ValueError('the trial run hides no line of its own by it')
    if not isinstance(rule.get('regex'), str) or rule.get('orphans') or not rule.get('pages'):
        raise ValueError('it is no rule for whole lines')
    if (it.get('context') or {}).get('notes'):
        raise ValueError('there is something to check')
    if any(
        x.get('as') != 'text' or any(x.get(k) for k in ('part', 'untagged', 'added', 'kept', 'read')) for x in lines
    ):
        raise ValueError('a line is hidden in part, or has no tag')
    odd = {(x.get('page'), x.get('edge'), _spaced(x.get('text'))) for x in _l(trial.get('hidden_odd'))}
    if any((x.get('page'), x.get('edge'), _spaced(x.get('text'))) in odd for x in lines):
        raise ValueError('one of its lines may be part of the text')
    if len({x['page'] for x in lines}) < CLEAN_PAGES:
        raise ValueError('its lines stand on fewer than three pages')
    return lines


def _spaced(text: Any) -> str:
    return ' '.join(str(text or '').split())


def _solid(text: Any) -> str:
    return ''.join(str(text or '').split())


def _names_a_heading(patterns: list, pages: set[int], digest: dict[str, Any], lines: dict[str, Any] | None) -> bool:
    """Whether a rule's pattern takes a heading, or a line that may be one, on a page of the rule."""
    listed = [x for k in ('headings', 'heading_candidates') for x in _l((digest or {}).get(k))]
    texts = {str(x.get('text') or '') for x in [*listed, *_l((lines or {}).get('lines'))] if x.get('page') in pages}
    return any(
        p.fullmatch(t) for text in texts for t in {text.strip(), _spaced(text), _solid(text)} if t for p in patterns
    )


class _FinishedPage:
    """One page of the finished PDF for the rules that name it: what is hidden there, and every text that a screen reader still reads. Read once for all."""

    def __init__(self, chars: list[dict]) -> None:
        self.chars = chars
        self._gaps: dict[tuple[int, ...], str] = {}
        self._still: set[str] | None = None
        # letters that stand upright, too, without those turned along the margin, which can share the height of a line
        upright = [c for c in chars if c.get('upright', True)]
        self.views = [(cs, *self._lines(cs)) for cs in ([chars] if len(upright) == len(chars) else [chars, upright])]

    @staticmethod
    def _lines(chars: list[dict]) -> tuple[list[dict], list[dict]]:
        """(the lines that are read, the hidden ones)"""
        from lib import apply_bands

        page = types.SimpleNamespace(chars=chars)
        return apply_bands.band_lines_of(types.SimpleNamespace(PL=types.SimpleNamespace(pages=[page])), 1)

    def gap_text(self, stretch: list[dict]) -> str:
        from lib import gaptext

        key = tuple(map(id, stretch))
        if key not in self._gaps:
            self._gaps[key] = gaptext.gap_text(stretch, page_chars=lambda _: self.chars)
        return self._gaps[key]

    def still(self, patterns: list) -> bool:
        """rulemisses.still_read() for these patterns: it is asked once, with a pattern that takes nothing and notes each text it is shown."""
        from lib import rulemisses

        if self._still is None:
            self._still = set()
            notes = types.SimpleNamespace(fullmatch=self._still.add)
            for chars, visible, _ in self.views:
                rulemisses.still_read([notes], visible, chars, self.gap_text)
        return any(p.fullmatch(text) for text in self._still for p in patterns)

    def hidden(self, patterns: list, top_max: float) -> set[str]:
        """The hidden lines, without spaces, where the rule names one of them as a whole."""
        from lib import rulemisses

        out = set()
        for chars, _, lines in self.views:
            if rulemisses.hidden_whole(patterns, lines, chars, top_max, self.gap_text):
                out |= {_solid(''.join(c['text'] for c in sorted(x['chars'], key=lambda c: c['x0']))) for x in lines}
        return out


def _all_hidden(rule: dict, patterns: list, lines: list[dict], pages: set[int], read: dict[int, _FinishedPage]) -> bool:
    """Whether each of these lines is decoration in the finished PDF, and no page of the rule has a line left that a screen reader reads and the rule
    names. A line that isn't found there is not hidden."""
    want = collections.defaultdict(set)
    for x in lines:
        want[x['page']].add(_solid(x['text']))
    top_max = rule.get('top_max', 1e9)
    return all(texts <= read[n].hidden(patterns, top_max) for n, texts in want.items()) and not any(
        read[n].still(patterns) for n in sorted(pages)
    )


def clean_rule_groups(
    items: list[dict],
    trial: dict[str, Any] | None,
    digest: dict[str, Any],
    ai: dict[str, Any] | None,
    finished: dict[str, Any] | None,
    lines: dict[str, Any] | None,
    grouped: set[str],
    why: dict[str, str],
) -> list[dict[str, Any]]:
    """Hiding rules that did all they say: every line they name is hidden in the finished PDF itself, and nothing that a screen reader reads there fits
    them. finished: {path, sha256, rules, conflicts} of the result made with the AI's own rules, or None: then there is no such group. grouped: the
    rules that stand in another group. Any doubt leaves a rule a card of its own."""
    import pikepdf
    from lib import gaptext, workorder_check

    trial = trial or {}
    rules = ((ai or {}).get('artifacts') or {}).get('text_rules') or []
    if not finished or not rules or finished.get('rules') != rules:
        return []
    ready = []
    for it in items:
        if it.get('key') != 'artifacts' or it['loc'][1] != 'text_rules' or it['id'] in grouped:
            continue
        try:
            found = _rule_lines(it, trial)
            if it['loc'][2] + 1 in (finished.get('conflicts') or []):
                raise ValueError('the result has something against it')
            pages = set(workorder_check.pages_named(it['ai']['pages']))
            patterns = gaptext.rule_patterns(it['ai']['regex'])
            if not {x['page'] for x in found} <= pages:
                raise ValueError('it hides a line on a page that it does not name')
            if _names_a_heading(patterns, pages, digest, lines):
                raise ValueError('it names a line that may be a heading')
        except (ValueError, TypeError, re.error) as e:
            why[it['id']] = str(e) if type(e) is ValueError else 'its pattern or its pages could not be read'
            continue
        ready.append((it, found, pages, patterns))
    if len(ready) < 2:
        return []
    with pikepdf.open(finished['path']) as pdf:
        ready = [r for r in ready if min(r[2]) >= 1 and max(r[2]) <= len(pdf.pages)]
        got = autoclear._read(pdf, finished['path'], sorted(set().union(*(r[2] for r in ready)))) if ready else {}
        read = {n: _FinishedPage(p.chars) for n, p in got.items()}
    rows = []
    for it, found, pages, patterns in ready:
        if not _all_hidden(it['ai'], patterns, found, pages, read):
            why[it['id']] = 'the finished PDF still reads a line that it names, or a line was not found there'
            continue
        rows.append(
            {
                'id': it['id'],
                'page': found[0]['page'],
                'band': it['ai'].get('band'),
                'note': None,
                'lines': [{'page': x['page'], 'text': x['text'], 'edge': x.get('edge')} for x in found],
            }
        )
    if len(rows) < 2:
        why.update({r['id']: 'the only rule of this kind' for r in rows})
        return []
    for r in rows:
        why.pop(r['id'], None)
    return [{'id': CLEAN, 'kind': CLEAN, 'ten': False, 'notes': [], 'rows': rows}]


# ------------------------------------------------------------------ one picture in many places
def _on(pg, box, way=1):
    """A box as lib/plpages.py measures it, from the top left of the visible page (way -1: back)."""
    l, t = pg.vis[0] * way, pg.vis[1] * way
    return [box[0] - l, box[1] - t, box[2] - l, box[3] - t]


def _same(pics: picidentity.Pictures, x: Any, picture: str) -> bool:
    """Whether this is the same picture. One that can't be compared is another one."""
    try:
        return pics.key(x) == picture
    except ValueError:
        return False


def _captioned(x):
    return bool(x) and bool(
        re.search(r'caption|legend|figure', str(x.get('style') or ''), re.I)
        or re.match(
            r'\W*(fig(ure)?|table|map|plate|photo|chart|illustration)s?\b\.?\s*\d', str(x.get('text') or ''), re.I
        )
    )


def picture_groups(items, digest, ai, pdf, tags, pages_of, taken, named, why):
    """pages_of(numbers): {page: lib/plpages.py's}. A set takes the verdict of its weakest place."""
    import pikepdf
    from lib import pikeloops  # noqa: F401

    figs = {f.get('obj'): f for f in _l((digest or {}).get('figures'))}
    pics = picidentity.Pictures()
    mine = {}
    drawn = {}
    listed = {r.get('obj') for r in _l(((ai or {}).get('artifacts') or {}).get('elements'))} - {None}
    said = {r.get('obj') for k in ('alt', 'actual_text') for r in _l((ai or {}).get(k))} - {None}
    number = {p.obj.objgen: n for n, p in enumerate(pdf.pages, 1)}

    def draws(n):
        if n not in drawn:
            drawn[n] = picidentity.drawn(pdf.pages[n - 1])
        return drawn[n]

    def one(it):
        obj, p = it['ai'].get('obj'), it.get('page')
        if it['id'] in taken:
            raise ValueError('it is applied automatically')
        if obj in named:
            raise ValueError('another decision is about it')
        n = pdf.get_object(tuple(map(int, str(obj).split())))
        ks = n.get('/K')
        ks = [ks] if not isinstance(ks, pikepdf.Array) else list(ks)
        if (
            len(ks) != 1
            or not isinstance(ks[0], int)
            and not (
                isinstance(ks[0], pikepdf.Dictionary) and str(ks[0].get('/Type')) == '/MCR' and '/Stm' not in ks[0]
            )
        ):
            raise ValueError('its tag holds more than one part')
        mcid = int(ks[0]) if isinstance(ks[0], int) else int(ks[0].MCID)
        pg = n.get('/Pg') if isinstance(ks[0], int) or '/Pg' not in ks[0] else ks[0].Pg
        if pg is None or number.get(pg.objgen) != p:
            raise ValueError('it is on another page')
        got = [d for d in draws(p) if d.mark == (None, mcid)]
        if len(got) != 1:
            raise ValueError('its tag draws more than one picture, or none')
        if got[0].refused:
            raise ValueError(got[0].refused)
        same = _sha([pics.key(got[0].picture), it['ai'].get('type'), str(n.get('/S'))])
        return p, mcid, got[0].picture, same, got[0].look

    for it in items:
        if it.get('key') != 'artifacts' or it['loc'][1] != 'elements' or not isinstance(it.get('ai'), dict):
            continue
        try:
            mine[it['id']] = (it, *one(it))
        except Exception as e:
            why[it['id']] = str(e) if type(e) is ValueError else _unread(it['id'], e)
    sets, decided = collections.defaultdict(list), {(v[1], (None, v[2])) for v in mine.values()}
    for v in mine.values():
        firsts = [k for k in sets if k[0] == v[4] and picidentity.alike(sets[k][0][5], v[5])]
        sets[firsts[0] if firsts else (v[4], len(sets))].append(v)
    sets = {_sha([same, vs[0][5].kind, vs[0][0]['id']]): vs for (same, _), vs in sets.items()}
    # rows: the places that look the same and get the same decision. rest: every other place of the same picture, however it is drawn there
    out = []
    for key, vs in sorted(sets.items(), key=lambda s: (-len(s[1]), s[0])):
        if len(vs) < 2:
            why.update({v[0]['id']: 'the only place of this picture that looks like this' for v in vs})
            continue
        try:
            like, picture = pics.quick(vs[0][3]), pics.key(vs[0][3])
            at = [
                n
                for n, p in enumerate(pdf.pages, 1)
                if any(pics.quick(x) == like and _same(pics, x, picture) for x in picidentity.named(p))
            ]
            own = {(v[1], (None, v[2])): v[0] for v in vs}
            places = [
                (n, d.box, d.mark)
                for n in at
                for d in draws(n)
                if d.picture is not None and pics.quick(d.picture) == like and _same(pics, d.picture, picture)
            ]
            if set(own) - {(n, m) for n, _, m in places}:
                raise ValueError('a place was not found again')
            pages = pages_of(sorted({n for n, *_ in places}))
            for n, box, mark in places:
                letters = (_around([c]) for c in pages[n].chars if c['text'].strip())
                if (n, mark) in own and picidentity.covered(_on(pages[n], _seen(pdf.pages[n - 1], box), -1), letters):
                    why[own.pop((n, mark))['id']] = 'letters are printed on it'
            if len(own) < 2:
                why.update({it['id']: 'the only place of this picture that looks like this' for it in own.values()})
                continue
        except Exception as e:
            said = f'a page could not be read ({e})' if type(e) is ValueError else _unread('a repeated picture', e)
            why.update({v[0]['id']: said for v in vs})
            continue
        rows, rest, words = [], [], False
        for k, (n, box, mark) in enumerate(places):
            pg = pages[n]
            box = _seen(pdf.pages[n - 1], box)
            it = own.get((n, mark))
            stream, mcid = mark if isinstance(mark, tuple) else (None, None)
            f = figs.get(it['ai']['obj'], {}) if it else {}
            words = (
                words
                or bool(it)
                and any(c.get('mcid') == mcid and c.get('mcs') is None and c['text'].strip() for c in pg.chars)
            )
            near = _near_text(pg, box)
            before, after = (f.get(s) if isinstance(f.get(s), dict) else {} for s in ('prev', 'next'))
            row = {
                'page': n,
                'shot': f'p{key[:10]}-{k}.png',
                'box': box,
                'before': before.get('text'),
                'after': after.get('text'),
                'near': near,
                'caption': any(map(_captioned, (before, after, {'text': near}))),
            }
            if it:
                rows.append(
                    {
                        'id': it['id'],
                        'obj': it['ai']['obj'],
                        'label': it['ai'].get('label'),
                        'note': UNSURE if it['context'].get('notes') else None,
                        **row,
                    }
                )
            else:
                o = None
                with contextlib.suppress(Exception):
                    t = tags.tag(n, stream, mcid)
                    o = '%d %d' % t.objgen if t is not None else None
                rest.append(
                    {
                        **row,
                        'state': 'described'
                        if o in said
                        else APART
                        if o in listed or (n, mark) in decided
                        else 'hidden already'
                        if mcid is None
                        else 'left as it is',
                    }
                )
        if words:
            why.update({r['id']: 'its tag also holds text' for r in rows})
            continue
        notes = []
        n = sum(x['state'] not in ('hidden already', APART) for x in rest)
        c = sum(bool(x['caption']) for x in rows + rest)
        if n:
            notes.append(
                {
                    'key': 'elsewhere',
                    'title': ELSEWHERE,
                    'say': f'The same picture appears in {n} more {"place" if n == 1 else "places"} where the AI did not call it a decoration. {"It is" if n == 1 else "They are"} listed below and {"is" if n == 1 else "are"} not changed.',
                }
            )
        if c:
            notes.append(
                {
                    'key': 'caption',
                    'title': CAPTION,
                    'say': f'A line that looks like a caption stands beside it in {c} of {len(places)} places. A picture with a caption usually needs a description.',
                }
            )
        out.append(
            {'id': 'picture:' + key[:16], 'kind': PICTURE, 'ten': False, 'notes': notes, 'rows': rows, 'rest': rest}
        )
    return out


def _seen(page, box):
    """A box of the PDF's own coordinates, from the top left of the page as a person sees it."""
    from lib import plpages

    m, c = [list(map(float, b)) for b in (page.mediabox, page.cropbox)]
    return list(
        plpages.as_seen(
            box,
            (max(m[0], c[0]), max(m[1], c[1]), min(m[2], c[2]), min(m[3], c[3])),
            int(page.obj.get('/Rotate', 0)) % 360,
        )
    )


def _near_text(pg, box, by=30):
    """The words within 30 points of a picture, as printed, for a caption that no tag names as one."""
    box = _on(pg, box, -1)
    out = []
    for w in ocrwords.words(pg.chars, lambda n: pg.chars):  # whole words
        a = _around(w)
        if a[2] > box[0] - by and a[0] < box[2] + by and a[3] > box[1] - by and a[1] < box[3] + by:
            out.append(''.join(c['text'] for c in w).strip())
    return ' '.join(out)[:200].strip()


# ------------------------------------------------------------------ phonetic spellings
def _mixed(t):
    """A word of it is written with Latin letters and Greek or Cyrillic ones."""
    kind = lambda c: unicodedata.name(c, '').split(' ')[0]
    return any(
        'LATIN' in k and k & {'GREEK', 'CYRILLIC'}
        for w in str(t or '').split()
        for k in [{kind(c) for c in w if c.isalpha()}]
    )


def phonetic(it):
    c = it.get('context') or {}
    return (
        it.get('key') == 'language_parts'
        and it.get('ai') is None
        and not c.get('current')
        and c.get('why') == 'indeterminate'
        and c.get('confidence') == 'high'
        and _mixed(it.get('label'))
    )


def spelling_groups(items, contexts, why):
    """Both signs are needed: the AI's sure answer that no language can be named, and a word in two alphabets. Real words of a language that uses such
    letters carry the second sign only."""
    rows, left = [], []
    for it in items:
        c = it.get('context') or {}
        if (
            it.get('key') != 'language_parts'
            or it.get('ai') is not None
            or c.get('current')
            or c.get('why') != 'indeterminate'
        ):
            continue
        row = {
            'id': it['id'],
            'page': it.get('page'),
            'pages': c.get('page_list') or [],
            'form': it.get('label'),
            'places': c.get('places'),
            'evidence': c.get('evidence'),
            'sentence': (contexts or {}).get(c.get('form_key')),
        }
        if phonetic(it) and row['sentence'] and c.get('places'):
            rows.append({**row, 'note': None})
        else:
            r = (
                'the AI is not sure'
                if c.get('confidence') != 'high'
                else 'its words use one alphabet'
                if not _mixed(it.get('label'))
                else 'its place in the text was not found'
            )
            left.append({**{k: row[k] for k in ('id', 'form', 'page')}, 'why': r})
            why[it['id']] = r
    return (
        [{'id': 'spellings', 'kind': SPELLING, 'ten': False, 'notes': [], 'rows': rows, 'left': left}]
        if len(rows) >= rankgroups.LEAST
        else []
    )


# ------------------------------------------------------------------ the pictures of the rows
SCALE = {'w': 3.0, 'h': 2.0, 'p': 2.0}


@contextlib.contextmanager
def shots(path, folder, jobs):
    """For lib/pagework.py: a page's pictures, cut from the page as printed. jobs: {page: [(name, box from the top left of the visible page, or None)]}."""
    import pypdfium2 as pdfium
    from PIL import ImageDraw
    from lib import pdfium_fix  # noqa: F401

    doc = pdfium.PdfDocument(path)

    def one(n):
        page = doc[n - 1]
        done, whole = [], {}
        for name, box in jobs[n]:
            s = SCALE[name[0]]
            if s not in whole:
                whole[s] = page.render(scale=s).to_pil().convert('RGB')
            im = whole[s]
            if box is None:
                im = im.copy()
                im.thumbnail((900, 900))
                im.save(os.path.join(folder, name))
                done.append(name)
                continue
            x0, top, x1, bottom = box
            wide, high = {'w': (30, 5), 'h': (12, 6), 'p': (60, 45)}[name[0]]
            at = [
                max(0, (x0 - wide) * s),
                max(0, (top - high) * s),
                min(im.width, (x1 + wide) * s),
                min(im.height, (bottom + high) * s),
            ]
            if at[2] - at[0] < 4 or at[3] - at[1] < 4:
                continue  # no picture: the row stays a card
            cut = im.crop(tuple(map(int, at)))
            if name[0] in 'wp':
                ImageDraw.Draw(cut).rectangle(
                    [(x0 - 2) * s - at[0], (top - 1) * s - at[1], (x1 + 2) * s - at[0], (bottom + 1) * s - at[1]],
                    outline=(29, 78, 216),
                    width=2,
                )
            cut.save(os.path.join(folder, name))
            done.append(name)
        page.close()
        return done

    try:
        yield one
    finally:
        doc.close()


# ------------------------------------------------------------------ the groups of a book
def _runs(tree, obj):
    """[(page, stream, mcid)] of a tag's own content and that of the tags in it."""
    import pikepdf
    from lib import pikeloops  # noqa: F401

    out = []

    def walk(n, page, depth):
        if '/Pg' in n:
            page = tree.page_no.get(n.Pg.objgen[0], page)
        ks = n.get('/K')
        for k in [] if ks is None else ks if isinstance(ks, pikepdf.Array) else [ks]:
            if isinstance(k, int):
                out.append((page, None, k))
            elif not isinstance(k, pikepdf.Dictionary) or str(k.get('/Type')) == '/OBJR':
                continue
            elif str(k.get('/Type')) == '/MCR':
                out.append(
                    (
                        tree.page_no.get(k.Pg.objgen[0], page) if '/Pg' in k else page,
                        k.Stm.objgen[0] if '/Stm' in k else None,
                        int(k.MCID),
                    )
                )
            elif depth < 40:
                walk(k, page, depth + 1)

    walk(tree.pdf.get_object(tuple(map(int, obj.split()))), None, 0)
    return out


def named(ai):
    """The tags that any other part of the order names: a merge, a split of a heading from its text, a move, alt text, a table."""
    return {
        o
        for k, v in (ai or {}).items()
        if k not in ('retype', 'language_parts')
        for o in autoclear._objs(v if k != 'artifacts' else (v or {}).get('untagged'))
    }


def contents(ai, pages_of, scan):
    """{page: [(x0, text, look)]}: the printed lines of the pages that the order names as contents, for rankgroups.listed(). A scan's looks are guesses."""
    from lib import gaptext, headgroups

    ps = [p for p in (((ai or {}).get('sections') or {}).get('toc_pages') or []) if type(p) is int]
    read = pages_of(ps) if ps else {}
    return {
        p: [
            (
                min(c['x0'] for c in r),
                gaptext.gap_text(r, lambda n, p=p: read[p].chars),
                None if scan else rankgroups.look(r),
            )
            for r in headgroups.rows(read[p].chars)
            if any(c['text'].strip() for c in r)
        ]
        for p in ps
        if p in read
    }


def build(
    path, items, digest, ai, trial, folder, contexts=None, lines=None, addable=(), taken=(), why=None, finished=None
):
    """{'groups': [...], 'outline': [...]}. path: the PDF the decisions were made on. trial: apply.py's trial run. folder: where the pictures go. contexts:
    {word form: the words around it}. lines: the audit's headgroups.FILE. addable: the tags whose level a person may set. taken: the cards applied
    automatically. why: a dict that takes the reason for every card that stays alone. finished: the result of the AI's own order (clean_rule_groups())."""
    import pikepdf
    from lib import pikeloops  # noqa: F401
    from lib import flatgroups, pagework

    why = {} if why is None else why
    items = [it for it in items if it['id'] not in set(taken)]
    groups = []
    also = named(ai)
    whole = {r.get('page') for r in _l((ai or {}).get('page_readings')) + _l((ai or {}).get('ocr_corrections'))}
    rows = rankgroups.outline(lines, digest, ai)
    heads = any(it.get('key') == 'retype' for it in items)
    words = [str(it['before']) for it in items if it.get('key') == 'ocr_words' and not word_alone(it)]
    deco = any(it.get('key') == 'artifacts' and it['loc'][1] == 'elements' for it in items)
    with pikepdf.open(path) as pdf:
        N = len(pdf.pages)
        read = {}

        def pages_of(want):
            want = [n for n in want if type(n) is int and 1 <= n <= N and n not in read]
            if want:
                read.update(autoclear._read(pdf, path, want))
            return read

        class Pages:  # lib/flatgroups.py asks by place in the book
            def __getitem__(self, i):
                return pages_of([i + 1])[i + 1]

        tree = flatgroups.Tree(pdf, Pages(), {p.obj.objgen[0]: n for n, p in enumerate(pdf.pages, 1)})
        chars = {}
        if words:
            pages_of(range(1, N + 1))
        if heads:
            runs = {}
            for x in rows:
                with contextlib.suppress(Exception):
                    runs[x['obj']] = _runs(tree, x['obj'])
            if not rankgroups.scanned(digest):
                pages_of(sorted({p for rs in runs.values() for p, *_ in rs if p}))
            else:
                pages_of(sorted({it['page'] for it in items if it.get('key') == 'retype' and it.get('page')}))
            for o, rs in runs.items():
                chars[o] = [(p, [c for c in tree._chars(p, s, m)]) for p, s, m in rs if p in read]
            looks = {o: rankgroups.look([c for _, cs in ps for c in cs]) for o, ps in chars.items()}
            for g in rankgroups.groups(
                items,
                rows,
                looks,
                digest,
                ai,
                also,
                set(addable),
                why,
                rankgroups.listed(rows, contents(ai, pages_of, rankgroups.scanned(digest))),
            ):
                for r in g['rows'] + g['more']:
                    ink = [(p, c) for p, cs in chars.get(r['obj'], ()) for c in cs if c['text'].strip()]
                    own = [c for p, c in ink if p == r['page']]
                    r['shot'] = f'h{r["obj"].replace(" ", "-")}.png'
                    r['box'] = _on(read[r['page']], _around(own)) if own else None
                groups.append({**g, 'kind': HEADINGS})
        if words:
            groups += word_groups(items, *find_words(words, read, whole), why)
        groups += running_groups(items, trial, taken, why)
        beside = {r['id'] for g in groups if g['kind'] == RUNNING for r in g['rows']}
        try:
            groups += clean_rule_groups(items, trial, digest, ai, finished, lines, beside, why)
        except Exception as e:  # noqa: BLE001  a result that can't be read proves nothing: its rules stay cards
            why[CLEAN] = f'the finished PDF {_unread("the finished PDF", e)}'
        if deco:
            tags = None  # a PDF without the list from its runs to their tags: the other places are said to be left as they are
            with contextlib.suppress(Exception):
                tags = autoclear.Tags(pdf)
            groups += picture_groups(items, digest, ai, pdf, tags, pages_of, taken, also, why)
    groups += spelling_groups(items, contexts, why)
    jobs = collections.defaultdict(list)
    for g in groups:
        for r in [*g['rows'], *g.get('more', ()), *g.get('rest', ())]:
            for p in r['places'] if 'places' in r and isinstance(r['places'], list) else [r] if 'shot' in r else []:
                jobs[p['page']].append((p['shot'], p.pop('box', None)))
    done = set()
    if jobs:
        os.makedirs(folder, exist_ok=True)
        for names in pagework.each(shots, (path, folder, dict(jobs)), sorted(jobs)):
            done |= set(names)
    out = []
    for g in groups:  # a decision whose picture couldn't be made stays a card
        ok = lambda r: all(
            p['shot'] in done
            for p in (r['places'] if isinstance(r.get('places'), list) else [r] if 'shot' in r else [])
        )
        lost = [r for r in [*g['rows'], *g.get('more', ()), *g.get('rest', ())] if not ok(r)]
        if lost and g['kind'] == PICTURE:
            why.update({r['id']: 'a place could not be shown' for r in g['rows']})
            continue
        for r in lost:
            why.update({r['id']: 'it could not be shown'} if r.get('id') else {})
        if g.get('look'):
            g['left'] = sorted(
                [
                    *g['left'],
                    *(
                        {**{k: r[k] for k in ('id', 'obj', 'page', 'text', 'was', 'now')}, 'why': why[r['id']]}
                        for r in lost
                        if r.get('id')
                    ),
                ],
                key=lambda r: r['page'] or 0,
            )
        g = {
            **g,
            'rows': [r for r in g['rows'] if ok(r)],
            **({'more': [r for r in g['more'] if ok(r)]} if 'more' in g else {}),
        }
        if len(g['rows']) < 2:
            continue
        for r in [*g['rows'], *g.get('more', ())]:
            r['sig'] = _sha({k: v for k, v in r.items() if k != 'sig'})
        out.append(g)
    order = [HEADINGS, WORDS, PICTURE, RUNNING, CLEAN, SPELLING]
    out.sort(key=lambda g: order.index(g['kind']))
    return {
        'groups': [{**g, 'token': token(g)} for g in out],
        'outline': [{k: x[k] for k in ('obj', 'page', 'text', 'was', 'now')} for x in rows]
        if any(g['kind'] == HEADINGS for g in out)
        else [],
    }


def _still_there(finished: dict[str, Any] | None) -> dict[str, Any] | None:
    """The finished PDF that the record names, or None when the file is gone or is another one by now."""
    path = (finished or {}).get('path')
    if not path or not os.path.isfile(path) or autoclear._file(path) != finished.get('sha256'):
        return None
    return finished


def kept(folder, path, items, digest, ai, trial, contexts=None, lines=None, addable=(), taken=(), finished=None):
    """build(), made again only when something it read has changed. folder: the review's _audit."""
    at = os.path.join(folder, FILE)
    src = ((ai or {}).get('source') or {}).get('sha256')
    if not path or not os.path.isfile(path) or src and autoclear._file(path) != src:
        with contextlib.suppress(OSError):
            os.remove(at)  # made for another PDF
        return {'groups': [], 'outline': []}
    its = [
        {k: it.get(k) for k in ('id', 'before', 'ai', 'label')}
        | {
            'notes': (it.get('context') or {}).get('notes'),
            'words': (contexts or {}).get((it.get('context') or {}).get('form_key')),
        }
        for it in items
    ]
    finished = _still_there(finished)
    key = _sha(
        [
            VERSION,
            {k: v for k, v in (finished or {}).items() if k != 'path'},
            src or autoclear._file(path),
            ai,
            (trial or {}).get('hidden_lines'),
            (trial or {}).get('hidden_odd'),
            its,
            sorted(addable),
            sorted(taken),
            _sha((lines or {}).get('lines')),
        ]
    )
    try:
        old = json.load(open(at, encoding='utf-8'))
    except (OSError, ValueError):
        old = None
    if (
        isinstance(old, dict)
        and old.get('key') == key
        and all(os.path.isfile(os.path.join(folder, FOLDER, n)) for n in names(old))
    ):
        return old
    why = {}
    got = {
        'key': key,
        'version': VERSION,
        **build(
            path, items, digest, ai, trial, os.path.join(folder, FOLDER), contexts, lines, addable, taken, why, finished
        ),
        'left': why,
    }
    with open(at + '.part', 'w', encoding='utf-8') as f:
        json.dump(got, f, ensure_ascii=False, indent=1)
    os.replace(at + '.part', at)
    return got


def apart(job: str, folder: str, hold: Callable[[subprocess.Popen], None] | None = None) -> dict:
    """kept() in a process of its own: PDFium and the pages' text need no place in the review server's. job: the file of its arguments. hold(process): for a
    server that stops meanwhile."""
    nice = ['nice', '-n', '10'] if shutil.which('nice') else []
    p = subprocess.Popen(
        nice + [sys.executable, '-m', 'lib.c2groups', job],
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if hold is not None:
        hold(p)
    code = p.wait()
    if code:
        raise ValueError('it ended with an error')
    try:
        return json.load(open(os.path.join(folder, FILE), encoding='utf-8'))
    except FileNotFoundError:
        return {}


def counted(a, r):
    return type(a.get('pictures')) is int and a['pictures'] == len(pictures(r))  # True is no number of pictures


def pictures(r):
    return [p['shot'] for p in (r['places'] if isinstance(r.get('places'), list) else [r] if 'shot' in r else [])]


def names(got):
    return [
        n
        for g in (got or {}).get('groups') or []
        for r in [*g['rows'], *g.get('more', ()), *g.get('rest', ())]
        for n in pictures(r)
    ]


# ------------------------------------------------------------------ a press
class Refused(Exception):
    """Nothing was approved, and why. more: what the page needs to show it."""

    def __init__(self, say, code='check', **more):
        super().__init__(say)
        self.code, self.more = code, more


def _open(saved, keys):
    return any(o.get('key') in keys for o in _l((saved.get('two_windows') or {}).get('open')))


def _touches(i, obj=None):
    return {f'decision:{i}', f'note:{i}', f'auto:{i}', *({f'added:add:retype:{obj}'} if obj else ())}


def levels(outline, decisions, additions=()):
    """{obj: the level a heading has with the choices so far}."""
    out = {x['obj']: x['now'] for x in outline}
    was = {x['obj']: x['was'] for x in outline}
    for i, d in (decisions or {}).items():
        o = i[7:] if i.startswith('retype:') else None
        if o in out and isinstance(d, dict):
            out[o] = (
                was[o] if d.get('status') == 'rejected' else d.get('value') if d.get('status') == 'changed' else out[o]
            )
    for a in additions or []:
        if a.get('kind') == 'retype' and a.get('target') in out:
            out[a['target']] = a.get('value')
    return out


def notes_at(g, level=None):
    """The notes above a group: for headings of one look, those of the level that a person chose."""
    return (g.get('levels') or {}).get(level, g['notes']) if isinstance(level, str) else g['notes']


def own_note(g, r):
    """A row's note that isn't the whole group's: such a row is selected one by one."""
    return r.get('note') if r.get('note') not in {n['title'] for n in g['notes']} else None


def acting(req: dict[str, Any]) -> str:
    """The name of the person who presses a button in "Suggested Groups". A press without one is refused: the record says who decided."""
    name = ' '.join(str(req.get('reviewer') or '').split())
    if not name:
        raise Refused(NO_NAME, 'name')
    return name


def press(
    got: dict[str, Any], saved: dict[str, Any], req: dict[str, Any], now: str | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The saved choices with one press on them, or Refused: all of it or nothing. req also has `reviewer`, who pressed (acting()).
    got: kept(). saved: review_decisions.json as it is now. req: {action, group, token, batch, rows: [{id, sig, on, seen, pictures, by_hand, selected, was}], more: [the
    same, by obj], confirmed: [notes' keys], skips: [the headings that may skip a level], level, lang}. by_hand: ticked on its own. selected: with the others. `was`: the row's choice and note as the window knew them.
    action: 'approve' (or none), or 'reject'. A rejection takes only rows that a person selected, and no level, language or further lines."""
    by = acting(req)
    action = req.get('action', APPROVE)
    if action not in (APPROVE, REJECT):
        raise Refused(STALE, 'stale')
    g = next((g for g in got.get('groups') or [] if g['id'] == req.get('group')), None)
    if g is None or req.get('token') != g['token']:
        raise Refused(STALE, 'stale')
    decisions, additions = saved.get('decisions') or {}, _l(saved.get('additions'))
    asked = _l(req.get('rows'))
    want = {r['id']: r for r in g['rows']}
    ids = [r.get('id') for r in asked]
    if g['ten']:
        b = req.get('batch')
        if type(b) is not int or not 0 <= b * TEN < len(g['rows']):
            raise Refused(STALE, 'stale')
        page = [r['id'] for r in g['rows'][b * TEN : (b + 1) * TEN]]
    else:
        page = [r['id'] for r in g['rows']]
    if len(set(ids)) != len(ids) or any(i not in want for i in ids):
        raise Refused(STALE, 'stale')  # 1: unknown or twice
    free = [i for i in page if not (decisions.get(i) or {}).get('status')]
    if set(ids) != set(free):
        raise Refused(STALE, 'stale')  # 1: exactly the rows shown that nobody has decided
    for a in asked:
        i, r = a['id'], want[a['id']]
        if a.get('sig') != r['sig']:
            raise Refused(STALE, 'stale')  # 3: the same line, change and number of places
        if plain(decisions.get(i)) != plain(a.get('was') if isinstance(a.get('was'), dict) else {}) or _open(
            saved, _touches(i, r.get('obj'))
        ):
            raise Refused(STALE, 'stale')  # 5
        if a.get('seen') is not True:
            raise Refused(NOT_SEEN)  # 4
        if not counted(a, r):
            raise Refused(NO_PICTURE)
    on = [a for a in asked if a.get('on') is True]
    notes = notes_at(g, req.get('level'))
    if not on:
        raise Refused(NONE)
    for a in on:
        if (
            own_note(g, want[a['id']])
            and a.get('by_hand') is not True
            or notes
            and a.get('by_hand') is not True
            and a.get('selected') is not True
        ):
            raise Refused(BY_HAND)  # 2
    if action == REJECT:
        _may_reject(g, on, req)
    confirmed = {str(k) for k in req.get('confirmed') or []}
    if not g['ten'] and {n['key'] for n in notes} - confirmed:
        raise Refused(CONFIRM)
    if any(x.get('seen') is not True or not counted(x, x_) for x_, x in _pairs(g.get('rest'), req.get('rest'))):
        raise Refused(NOT_SEEN)
    pid = secrets.token_hex(6)
    value = None
    extra = []
    skipped = []
    if action == REJECT:
        if g['kind'] == HEADINGS:
            skipped = _skipped_without(got, saved, on, want, req)
    elif g['kind'] == HEADINGS:
        value = req.get('level')
        if (
            not (isinstance(value, str) and rankgroups.LEVEL.match(value))
            or value == 'H1'
            or g['ten']
            and value != g['level']
        ):
            raise Refused('Nothing changed. Choose a level from 2 to 6.')
        line = {x['obj']: x for x in g['more']}
        have = {a.get('target') for a in additions if a.get('kind') == 'retype'}
        chosen = _l(req.get('more'))
        if len({x.get('obj') for x in chosen}) != len(chosen):
            raise Refused(STALE, 'stale')
        for x in chosen:
            r = line.get(x.get('obj'))
            if (
                r is None
                or x.get('sig') != r['sig']
                or r['obj'] in have
                or r['was'] == value
                or _open(saved, _touches('', r['obj']))
                or ((saved.get('left_as_is') or {}).get(f'add:retype:{r["obj"]}'))
            ):
                raise Refused(STALE, 'stale')
            if x.get('seen') is not True:
                raise Refused(NOT_SEEN)
            if not counted(x, r):
                raise Refused(NO_PICTURE)
            if r.get('note') and x.get('by_hand') is not True:
                raise Refused(BY_HAND)
            extra.append({'kind': 'retype', 'target': r['obj'], 'value': value, 'bulk': MARK, 'press': pid})
        before = levels(got['outline'], decisions, additions)
        after = {**before, **{want[a['id']]['obj']: value for a in on}, **{a['target']: value for a in extra}}
        skipped = [
            x
            for x in got['outline']
            if x['obj'] in rankgroups.skips(got['outline'], after) - rankgroups.skips(got['outline'], before)
        ]
        if {x['obj'] for x in skipped} - set(map(str, req.get('skips') or [])):  # confirmed for these places only
            raise Refused(
                f'Nothing changed, because level {value[1]} would skip a heading level in {_places(skipped)}. Check the headings listed below, then confirm the skip or choose another level.',
                'skips',
                places=_skip_rows(skipped, after),
            )
    elif g['kind'] == SPELLING and req.get('lang'):
        value = str(req['lang']).strip()
        if not (langtag.valid_part(value) or langtag.custom(value)):
            raise Refused('Nothing changed. Choose a language from the list.')
        value = langtag.custom(value) or value
    new, rows = dict(decisions), []
    for a in on:
        r = want[a['id']]
        if action == REJECT:
            chosen = {'status': 'rejected'}
        elif value is None or value == r.get('now'):
            chosen = {'status': 'approved'}
        else:
            chosen = {'status': 'changed', 'value': value}
        note = {k: v for k, v in (decisions.get(a['id']) or {}).items() if k == 'note'}
        new[a['id']] = {**note, **chosen, 'bulk': MARK, 'press': pid}  # 6
        rows.append({'id': a['id'], **chosen})
    entry = {
        'id': pid,
        'group': g['id'],
        'kind': g['kind'],
        'by': by,
        'at': now
        or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z'),
        'rows': rows,
        **({'action': REJECT} if action == REJECT else {}),
        **({'more': [a['target'] for a in extra]} if extra else {}),
        **({'level': value} if g['kind'] == HEADINGS and value else {}),
        **({'lang': value} if g['kind'] == SPELLING and value else {}),
        **({'look': g['look']} if g.get('look') else {}),
        **({'words': g['words']} if g.get('words') else {}),
        'shown': len(asked),
        'left_out': [a['id'] for a in asked if a.get('on') is not True],
        'by_hand': [a['id'] for a in on if a.get('by_hand') is True],
        'selected': [a['id'] for a in on if a.get('selected') is True and a.get('by_hand') is not True],
        'confirmed': sorted({n['title'] for n in notes} | ({rankgroups.SKIPS} if skipped else set())),
    }
    return {**saved, 'decisions': new, 'additions': additions + extra, PRESSES: [*_l(saved.get(PRESSES)), entry]}, entry


def _may_reject(g: dict, on: list[dict], req: dict) -> None:
    """What only a rejection asks: the kind can be rejected together, each row was selected by a person, and nothing else is chosen for them."""
    if g['kind'] == SPELLING:
        raise Refused(NO_REJECT)
    if any(req.get(k) for k in ('level', 'lang', 'more')):
        raise Refused(STALE, 'stale')
    if any(a.get('by_hand') is not True and a.get('selected') is not True for a in on):
        raise Refused(PICK)


def _skipped_without(got: dict, saved: dict, on: list[dict], want: dict, req: dict) -> list[dict]:
    """The headings that skip a level once the rejected lines have their old level again. Refused until the person confirms these very places."""
    before = levels(got['outline'], saved.get('decisions'), _l(saved.get('additions')))
    after = {**before, **{want[a['id']]['obj']: want[a['id']]['was'] for a in on}}
    new = rankgroups.skips(got['outline'], after) - rankgroups.skips(got['outline'], before)
    skipped = [x for x in got['outline'] if x['obj'] in new]
    if new - set(map(str, req.get('skips') or [])):
        raise Refused(
            f'Nothing changed, because rejecting these lines would skip a heading level in {_places(skipped)}. '
            'Check the headings listed below, then confirm the skip or leave some lines out.',
            'skips',
            places=_skip_rows(skipped, after),
        )
    return skipped


def _places(xs: list) -> str:
    return f'{len(xs)} {"place" if len(xs) == 1 else "places"}'


def _skip_rows(skipped: list[dict], after: dict) -> list[dict]:
    return [{'obj': x['obj'], 'page': x['page'], 'text': x['text'], 'level': after[x['obj']]} for x in skipped]


def _pairs(xs, said):
    said = _l(said)
    xs = xs or []
    return list(zip(xs, said)) if len(xs) == len(said) else [(x, {}) for x in xs]


def _holds(d, e, r):
    return (
        isinstance(d, dict)
        and d.get('press') == e['id']
        and d.get('bulk') == MARK
        and d.get('status') == r['status']
        and (d.get('value') if r['status'] == 'changed' else None) == r.get('value')
    )


def undo(saved: dict[str, Any], pid: Any) -> tuple[dict[str, Any], list[str], int]:
    """The saved choices without one press, the rows taken back, and the number of rows that keep their choice (7): those that a person decided by hand
    since, and those with an open difference between two windows. The press goes on standing behind the latter, so they stay choices: waiting()."""
    e = next((e for e in _l(saved.get(PRESSES)) if e.get('id') == pid), None)
    if e is None:
        raise Refused('This was already undone. The list shows the choices as they are now.', 'stale')
    new = dict(saved.get('decisions') or {})
    gone, rows = [], []
    for r in e['rows']:
        d = new.get(r['id'])
        if not _holds(d, e, r):
            continue
        if _open(saved, _touches(r['id'])):
            rows.append(r)
            continue
        gone.append(r['id'])
        if d.get('note'):
            new[r['id']] = {'note': d['note']}
        else:
            del new[r['id']]
    additions, more = [], []
    for a in _l(saved.get('additions')):
        if not _added_by(a, e):
            additions.append(a)
        elif _open(saved, _touches('', a['target'])):
            additions.append(a)
            more.append(a['target'])
        else:
            gone.append(f'add:retype:{a["target"]}')
    presses = []
    for x in _l(saved.get(PRESSES)):
        if x.get('id') != pid:
            presses.append(x)
        elif rows or more:
            presses.append(_shrunk(x, rows, more))
    stay = len(e['rows']) + len(e.get('more') or ()) - len(gone)
    return {**saved, 'decisions': new, 'additions': additions, PRESSES: presses}, gone, stay


def waiting(saved: dict[str, Any], pid: Any) -> int:
    """How many rows a press still stands behind."""
    return count([e for e in _l(saved.get(PRESSES)) if e.get('id') == pid])


def _added_by(addition: dict[str, Any], press_: dict[str, Any]) -> bool:
    """Whether a press made this addition and it is still as the press left it."""
    return (
        addition.get('kind') == 'retype'
        and addition.get('press') == press_['id']
        and addition.get('target') in (press_.get('more') or ())
        and addition.get('value') == press_.get('level')
    )


def _shrunk(press_: dict[str, Any], rows: list[dict[str, Any]], more: list[str]) -> dict[str, Any]:
    """The press with these rows only."""
    return {
        **{key: value for key, value in press_.items() if key != 'more'},
        'rows': rows,
        **({'more': more} if more else {}),
    }


def verified_rows(decisions, additions, presses):
    """A page's choices, where a group's mark counts only with the server's own record of the press. A choice that was changed since is a person's own; one
    with a mark of an unknown press is no choice."""
    by = {
        e['id']: (e, {r['id']: r for r in e['rows']})
        for e in _l(presses)
        if e.get('id') and isinstance(e.get('rows'), list)
    }
    out = {}
    for i, d in (decisions or {}).items():
        if isinstance(d, dict) and (d.get('bulk') == MARK or d.get('press')):
            e, rows = by.get(d.get('press')) or (None, {})
            r = rows.get(i)
            if not (r and _holds(d, e, r)):
                d = {k: v for k, v in d.items() if k not in ('bulk', 'press') and (e and r or k == 'note')}
            if not d:
                continue
        out[i] = d
    adds = []
    for a in additions or []:
        if isinstance(a, dict) and (a.get('bulk') == MARK or a.get('press')):
            e = (by.get(a.get('press')) or [None])[0]
            if not (e and a.get('target') in (e.get('more') or ()) and a.get('value') == e.get('level')):
                a = {k: v for k, v in a.items() if k not in ('bulk', 'press')}
        adds.append(a)
    return out, adds


# ------------------------------------------------------------------ the record
NAMES = {
    HEADINGS: 'Heading Changes',
    WORDS: 'Misread OCR Words',
    RUNNING: 'Repeated Running Heads',
    CLEAN: 'Hiding Rules with Every Line Hidden',
    PICTURE: 'One Picture in Many Places',
    SPELLING: 'Phonetic Spellings',
}


def held(presses, decisions, additions=()):
    """The presses that still stand behind a choice, each with those rows only: what the next session starts with."""
    out = []
    for e in _l(presses):
        rows = [r for r in e.get('rows') or [] if _holds((decisions or {}).get(r['id']), e, r)]
        adds = [a['target'] for a in _l(additions) if a.get('press') == e['id'] and a.get('value') == e.get('level')]
        if rows or adds:
            out.append(_shrunk(e, rows, adds))
    return out


def records(presses, decisions, additions=()):
    """For review.json: the same, with the group's name and how many of its rows a person decided by hand since."""
    were = {e['id']: len(e.get('rows') or []) for e in _l(presses)}
    return [
        {**e, 'name': NAMES.get(e.get('kind'), 'Suggested Group'), 'by_hand_since': were[e['id']] - len(e['rows'])}
        for e in held(presses, decisions, additions)
    ]


def of(review):
    """review.json's list of the presses made in a suggested group, approvals and rejections, one entry for each press."""
    return _l((review or {}).get(KEY))


def rejects(entry: dict) -> bool:
    """Whether a press rejected its rows. An entry without an `action` is an approval."""
    return entry.get('action') == REJECT


def approved_of(review: dict | None) -> list[dict]:
    return [e for e in of(review) if not rejects(e)]


def rejected_of(review: dict | None) -> list[dict]:
    return [e for e in of(review) if rejects(e)]


def people(entries: list[dict[str, Any]], otherwise: str) -> list[str]:
    """Who made these presses, each name once. otherwise: the reviewer of the session, for a press that was saved before presses had a name."""
    return list(dict.fromkeys(str(e.get('by') or otherwise) for e in entries))


def count(entries: dict | list | None) -> int:
    """The decisions made by these presses: a list of them, or a whole review."""
    if not isinstance(entries, list):
        entries = of(entries)
    return sum(len(e.get('rows') or []) + len(e.get('more') or []) for e in entries)


if __name__ == '__main__':  # apart()
    job = json.load(open(sys.argv[1], encoding='utf-8'))
    kept(**job)
