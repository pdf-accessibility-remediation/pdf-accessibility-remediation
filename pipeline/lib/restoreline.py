"""restoreline.py (#227): lines that intake left hidden, read aloud again at the end of apply.py. Local, no model.

intake.py gives a line its tag back when the auto-tagger hid it by mistake, and lists the doubtful ones (lib/hiddenlines.py). Two kinds of listed line
get their tag back here, in the finished PDF:

  - by the rule: lines that intake would have given back itself, had it not used an earlier intake again whose PDF had to stay as it was ('reused');
  - by a person: a line near the edge of the page, or with words that are hidden on other pages too, that a person chose to have read aloud
    (the work order's `restore_hidden_lines`: [{'id', 'page', 'text', 'action': 'restore', 'role': 'P' or 'H2' to 'H6'}]).

    row_id(page, text)          the choice's id
    offerable(row)              whether a person can be asked about a row of intake.json's hidden_lines['left']; reason(row): why it is listed. The
                                review page takes these and the names below from here (review/restorelines.py)
    wanted(record, choices, …)  what to do, one row for each line, those that can't be done with their reason
    apply_restores(…)           does it, and returns the rows with what happened to each
    still_listed(record, log)   intake's record without the lines that are read aloud now, for the report

lib/restorecheck.py looks at the same lines once more in the finished PDF, for verify.py.

A line is the one that intake listed: the same words at the same place of the page. Everything is done and checked on copies first: the line has to be
found there once, be seen on the page, and come out with the reading order, the tag-tree index, the look of the page and all other text as they were.
Only then is the same written into the open PDF, whose object numbers stay as they are, and checked once more. A line that fails a check on the copy
stays hidden, and says why. When the open PDF itself fails (hiddenlines.HalfWritten), it can't be used any more: apply.py stops without a result.

A line that directly follows a paragraph becomes part of it, but not of a note, nor of a tag that is read by other words than its own (/ActualText,
/Alt): there it gets a tag of its own. So does every line that a person made a heading. Where such a tag has no clear place, the line stays hidden.
A page without any tag first gets an empty entry in the tag-tree index, but only when a line that a person chose on it passes the checks, and when
nothing on the page has a place in the tag tree already.
"""

import hashlib
import os
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from typing import Any

import pikepdf

from lib import plumb_fix  # noqa: F401  before pdfplumber reads a page: it patches pdfplumber
import pdfplumber

from lib import colorder, hiddenlines, pagework, pikeloops, tagfix, verifypages  # noqa: F401

KEY = 'restore_hidden_lines'  # in the work order: a person's choices
LOG = 'restored_hidden_lines'  # in apply.py's log: what became of each line
RESTORE, KEEP = 'restore', 'keep_hidden'  # a choice's `action`
ROLES = ('P', 'H2', 'H3', 'H4', 'H5', 'H6')
OFFERED = ('edge', 'words')  # hiddenlines.WHY: the reasons a person can decide about
SAID = {
    'near the edge, but not like a running head or page number': 'edge',
    **{hiddenlines.WHY[why]: why for why in OFFERED},
}  # the same reasons in words
WHY = {
    'no record': 'the hidden lines of this PDF were not listed by its intake',
    'not offered': 'it is not one of the lines a person can decide about',
    'twice': 'the page has more than one hidden line with these words',
    'kept': 'a person chose to keep it hidden',
    'rule': 'a hiding rule of the work order names this line',
    'gone': 'the line is not found hidden on its page any more',
    'role': 'no such role',
}
SAME_PLACE = 1.0  # pt between a line in intake's PDF and the same line in the finished one
SKIPS = 'a heading of this level would skip a level here, so it is read as a paragraph'


def row_id(page: int, text: str) -> str:
    return f'hl:{page}:{hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]}'


def reason(row: Any) -> str | None:
    """'edge' or 'words', the reasons a person can decide about, or None. A row of intake.json has the reason's key; its words are taken too."""
    why = row.get('why') if isinstance(row, dict) else None
    if not isinstance(why, str):
        return None
    return why if why in OFFERED else SAID.get(why)


def offerable(row: dict[str, Any]) -> bool:
    """Whether a person can choose to have this line read aloud."""
    return reason(row) is not None


def _place(row: dict) -> tuple[Any, Any]:
    return row.get('page'), row.get('text')


def _choices(value: Any) -> list[dict]:
    return [c for c in value if isinstance(c, dict)] if isinstance(value, list) else []


def wanted(record: dict | None, choices: Any, hidden_by_rule: Callable[[int, str], bool]) -> list[dict]:
    """The lines to give back: [{'id', 'page', 'text', 'by': 'rule' or 'person', 'role'}], with 'why' on one that can't be. record: intake.json's
    `hidden_lines`, None without one. hidden_by_rule(page, text): whether the work order itself hides the line, which wins over the rule here."""
    left = [
        x
        for x in (record or {}).get('left') or []
        if isinstance(x, dict) and isinstance(x.get('page'), int) and isinstance(x.get('text'), str)
    ]
    times, by_place = Counter(map(_place, left)), {_place(x): x for x in left}
    said = {_place(c): c for c in _choices(choices)}
    out = []
    for x in left:
        if x.get('why') != 'reused':
            continue
        choice = said.get(_place(x)) or {}
        if choice.get('action') == KEEP:
            why = 'kept'
        elif hidden_by_rule(x['page'], x['text']):
            why = 'rule'
        else:
            why = 'twice' if times[_place(x)] > 1 else ''
        out.append(
            {
                'id': row_id(x['page'], x['text']),
                'page': x['page'],
                'text': x['text'],
                'by': 'rule',
                'role': 'P',
                'why': why,
            }
        )
    for place, c in said.items():
        row = by_place.get(place)
        if c.get('action') != RESTORE or row is not None and row.get('why') == 'reused':
            continue
        page, text = place
        known = isinstance(page, int) and isinstance(text, str)
        role = c.get('role') or 'P'
        if record is None:
            why = 'no record'
        elif row is None or not offerable(row) or c.get('id') not in (None, row_id(page, text)):
            why = 'not offered'
        elif times[place] > 1:
            why = 'twice'
        else:
            why = '' if role in ROLES else 'role'
        out.append(
            {
                'id': row_id(page, text) if known else c.get('id'),
                'page': page,
                'text': text,
                'by': 'person',
                'role': role,
                'why': why,
                **{k: c[k] for k in ('reviewer', 'on') if c.get(k)},
            }
        )
    unique = {}
    for row in out:
        unique.setdefault(row['id'], row)
    return sorted(unique.values(), key=lambda r: (r['page'] if isinstance(r['page'], int) else 0, str(r['text'])))


def skips(before: int | None, level: int, after: int | None) -> bool:
    """Whether a heading of this level, between those two, skips a level where none was skipped until now."""
    was = before or 1
    return level > was + 1 or after is not None and after > level + 1 and after <= was + 1


@dataclass
class Restored:
    """One line that is read aloud now: its tag, the characters it takes, and the rows it answers."""

    tag: Any
    runs: list  # [(page, the form's index number or None, MCID)]
    form: Any  # the form that draws it, or None
    joined: bool
    chars: dict  # {spot() of each of its characters: its MCID}
    rows: list


def spot(c: dict) -> tuple[str, float, float]:
    """A character by what it is and where it stands, which nothing here changes."""
    return c['text'], round(c['x0'], 1), round(c['top'], 1)


def _characters(path: str, done: list[dict]) -> list[dict]:
    """For each line of restore(), {spot(): MCID} of its characters as path has them."""
    out = []
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as pl:
        for d in done:
            page = pl.pages[d['page'] - 1]
            runs = set(d['runs'])
            chars = [c for c in page.chars if c.get('mcid') is not None and c.get('tag') != 'Artifact']
            keys = {sk: hiddenlines._key(pdf, (d['page'], sk, 0))[1] for sk in {c.get('mcs') for c in chars}}
            out.append({spot(c): c['mcid'] for c in chars if (d['page'], keys[c.get('mcs')], c['mcid']) in runs})
    return out


def _beside(path: str, done: list[dict]) -> list[dict[str, list]]:
    """For each line of restore(), {'read_after' or 'read_before': [page, left, top] of a character of what is read just before or just after it}, or {}
    where that is no text."""
    out = []
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as pl:
        for d in done:
            side = 'after' if 'after' in d else 'before'
            page, stream, mcid = d[side]
            chars = [
                c
                for c in pl.pages[page - 1].chars
                if c.get('mcid') == mcid
                and c.get('tag') != 'Artifact'
                and c['text'].strip()
                and hiddenlines._key(pdf, (page, c.get('mcs'), mcid))[1] == stream
            ]
            out.append({f'read_{side}': [page, *spot(chars[0])[1:]]} if chars else {})
    return out


def _box(line: dict) -> list[float]:
    """Where a hidden line stands: [left, top, right, bottom], the heights from the top of the visible page."""
    return [round(v, 2) for v in (line['x0'], line['at'], line['x1'], line['at'] + line['bottom'] - line['top'])]


def same_place(a: Any, b: Any) -> bool:
    """Whether two boxes (_box()) are the place of one line."""
    return (
        isinstance(a, list)
        and isinstance(b, list)
        and len(a) == len(b) == 4
        and all(abs(x - y) <= SAME_PLACE for x, y in zip(a, b))
    )


def _identify(path: str, rows: list[dict]) -> None:
    """Gives each row the place (`box`) of its line in the PDF that intake listed it from. Two lines with the same words can't be told apart."""
    lines, _ = hiddenlines.hidden(path, sorted({r['page'] for r in rows}))
    for row in rows:
        same = [x for x in lines if _place(x) == _place(row)]
        if len(same) == 1:
            row['box'] = _box(same[0])
        else:
            row['why'] = 'twice' if same else 'gone'


def _found(path: str, rows: list[dict]) -> list[tuple[dict, dict]]:
    """[(row, its line as lib/hiddenlines.py reads it in path)], for the rows whose own line is hidden there and can be seen."""
    lines, _ = hiddenlines.hidden(path, sorted({r['page'] for r in rows}))
    out = []
    for row in rows:
        same = [x for x in lines if _place(x) == _place(row) and same_place(_box(x), row['box'])]
        if len(same) != 1:
            row['why'] = 'twice' if same else 'gone'
            continue
        out.append((row, {**same[0], 'why': '', 'apart': row['role'] != 'P'}))
    hiddenlines._look(path, [x for _, x in out])
    return [(row, x) for row, x in out if not _take_why(row, x)]


def _take_why(row: dict, line: dict) -> str:
    if line['why']:
        row['why'] = line['why']
    return line['why']


def _wrong(path: str, dst: str, done: list[dict], pages: Iterable[int]) -> str | None:
    """What is wrong in dst beside path, or None: lib/hiddenlines.py's checks, and the look of the pages."""
    said = hiddenlines.right(path, dst, done)
    if said:
        return said
    looks = pagework.each(verifypages.same_look, (path, dst), [n - 1 for n in sorted(set(pages))])
    return None if all(looks) else 'the page does not look the same'


def _passes(path: str, tried: str, pairs: list[tuple[dict, dict]]) -> bool:
    """Whether these lines can be given back together, tried on a copy of path. A line that can't be gets its reason."""
    lines = [dict(x) for _, x in pairs]
    try:
        done = hiddenlines.restore(path, tried, lines, plain_only=True)
        wrong = _wrong(path, tried, done, [d['page'] for d in done]) if done else None
    except Exception:
        return False
    for (row, _), line in zip(pairs, lines):
        if line['why']:
            row['why'] = line['why']
    return not wrong and not any(line['why'] for line in lines)


def _good(path: str, tried: str, pairs: list[tuple[dict, dict]]) -> list[tuple[dict, dict]]:
    """The lines that can be given back together: all of them, or, when that fails a check, those that pass it one after the other."""
    if _passes(path, tried, pairs):
        return pairs
    left = [(row, x) for row, x in pairs if not row['why']]
    if len(left) < len(pairs) and left and _passes(path, tried, left):
        return left
    good = []
    for row, x in left:
        if _passes(path, tried, [*good, (row, x)]):
            good.append((row, x))
        else:
            row['why'] = row['why'] or 'check'
    return good


def _add_entry(pdf: pikepdf.Pdf, value: Any) -> int:
    """Puts value into the tag-tree index under a new number, after every number in use, and returns the number."""
    root = pdf.Root.StructTreeRoot
    tree = pikepdf.NumberTree(root.ParentTree)
    key = max([int(root.get('/ParentTreeNextKey', 0))] + [int(k) + 1 for k in tree])
    tree[key] = value
    root.ParentTreeNextKey = key + 1
    return key


def _tagged_things(pdf: pikepdf.Pdf, page: Any) -> bool:
    """Whether an annotation or a drawing of the page names a place in the tag-tree index, although the page itself has none."""
    parts = [a for a in page.obj.get('/Annots') or [] if isinstance(a, pikepdf.Dictionary)]
    parts += [s.form for s in hiddenlines._streams(page, {}, {}) if s.form is not None]
    images = (tagfix.inherited(page, '/Resources') or {}).get('/XObject') or {}
    parts += [images[name] for name in images.keys()]
    return any(key in part for part in parts for key in ('/StructParents', '/StructParent'))


def untagged(pdf: pikepdf.Pdf, pages: Iterable[int]) -> list[int]:
    """Those of the pages on which nothing has a place in the tag tree: no entry in its index for the page, for an annotation or for a drawing on it,
    and no tag that names content of the page."""
    if '/StructTreeRoot' not in pdf.Root or '/ParentTree' not in pdf.Root.StructTreeRoot:
        return []
    bare = [n for n in sorted(set(pages)) if '/StructParents' not in pdf.pages[n - 1].obj]
    doc = colorder.document(pdf) if bare else None
    if doc is None:
        return []
    read = {w[0] for w in hiddenlines._walk(pdf, doc)}
    return [n for n in bare if n not in read and not _tagged_things(pdf, pdf.pages[n - 1])]


def _past_every_number(pdf: pikepdf.Pdf) -> None:
    """Moves the index's next number past every number that anything in the PDF names, also one whose entry is missing: a new entry must not become
    that thing's."""
    inline = [a for page in pdf.pages for a in page.obj.get('/Annots') or [] if not a.is_indirect]
    named = [
        int(o[key])
        for o in [*pdf.objects, *inline]
        if isinstance(o, (pikepdf.Dictionary, pikepdf.Stream))
        for key in ('/StructParents', '/StructParent')
        if key in o and isinstance(o[key], int)
    ]
    root = pdf.Root.StructTreeRoot
    if named and max(named) >= int(root.get('/ParentTreeNextKey', 0)):
        root.ParentTreeNextKey = max(named) + 1


def first_entries(pdf: pikepdf.Pdf, pages: Iterable[int], new_key: Callable[[Any], int]) -> list[int]:
    """Gives each untagged() one of the pages an empty entry in the tag-tree index, where the first tag of the page can be entered. Returns those pages."""
    given = untagged(pdf, pages)
    if given:
        _past_every_number(pdf)
    for n in given:
        pdf.pages[n - 1].obj.StructParents = new_key(pdf.make_indirect(pikepdf.Array()))
    return given


def _with_entries(path: str, pages: Iterable[int]) -> list[int]:
    """The same in the file at path."""
    with pikepdf.open(path, allow_overwriting_input=True) as copy:
        given = first_entries(copy, pages, partial(_add_entry, copy))
        if given:
            copy.save(path)
    return given


def _chosen(rows: Iterable[dict]) -> set[int]:
    """The pages of the lines that a person chose. By the rule alone no page gets its first tag: intake.py doesn't do that either."""
    return {r['page'] for r in rows if r['by'] == 'person'}


def _settled(pdf: pikepdf.Pdf, before: str, tried: str, rows: list[dict]) -> tuple[list[tuple[dict, dict]], set[int]]:
    """(the lines that pass every check together, the pages that get their first entry in the index for them), found on copies: the open PDF stays as it
    is. A page gets its entry for a line that a person chose and that passes. Without one, a line that intake's rule names there stays hidden too."""
    pages = _chosen(rows)
    while True:
        pdf.save(before)
        given = set(_with_entries(before, pages))
        good = _good(before, tried, _found(before, [r for r in rows if not r['why']]))
        granted = given & _chosen(row for row, _ in good)
        late = [row for row, _ in good if row['page'] in given - granted]
        if not late:
            return good, granted
        for row in late:
            row['why'] = 'no entry'
        pages = granted


def _give_back(
    pdf: pikepdf.Pdf,
    folder: str,
    good: list[tuple[dict, dict]],
    granted: set[int],
    set_key: Callable[[Any, str, Any], None],
    new_key: Callable[[Any], int],
) -> list[Restored]:
    """Gives the lines of _settled() back in the open PDF and checks the result once more. An error after the first change is a HalfWritten."""
    before, after = os.path.join(folder, 'before.pdf'), os.path.join(folder, 'after.pdf')
    try:
        first_entries(pdf, granted, new_key)
        pdf.save(before)  # the open PDF as it is now, also where a line was refused
        done = hiddenlines.restore_open(pdf, before, [x for _, x in good], set_key)
    except hiddenlines.HalfWritten:
        raise
    except Exception as e:
        if granted:
            raise hiddenlines.HalfWritten(
                f'a page got an entry in the tag-tree index, but its line was not given back ({e})'
            ) from e
        raise  # nothing was changed yet
    try:
        pdf.save(after)
        made = [d for d, *_ in done]
        wrong = _wrong(before, after, made, [d['page'] for d in made])
        if any(x['why'] for _, x in good):
            wrong = wrong or 'one of them is missing'
        chars, beside = _characters(after, made), _beside(after, made)
    except Exception as e:
        raise hiddenlines.HalfWritten(
            f'the result of giving hidden lines back could not be checked ({type(e).__name__}: {e})'
        ) from e
    if wrong:
        raise hiddenlines.HalfWritten(f'after hidden lines were given back: {wrong}')
    row_of = {id(x): row for row, x in good}
    out = []
    for (d, tag, form, lines), at, next_to in zip(done, chars, beside):
        rows = [row_of[id(x)] for x in lines]
        rows[0].update(next_to)
        out.append(Restored(tag, d['runs'], form, d['joined'], at, rows))
    return out


def apply_restores(
    pdf: pikepdf.Pdf,
    rows: list[dict],
    set_key: Callable[[Any, str, Any], None],
    new_key: Callable[[Any], int] | None = None,
    listed_from: str | None = None,
) -> list[Restored]:
    """Gives the lines of wanted() back in the open PDF. rows: each gets 'done' (True or False), 'joined', the line's place on the page ('box') and, when
    it stays hidden, 'why' (a key of WHY or of hiddenlines.WHY). set_key: writes a tag-tree key. new_key: puts a value into the tag-tree index and returns
    its number, for the first tag of a page that has none. listed_from: the PDF that intake listed the lines from; None: the open PDF is still that one.
    Raises hiddenlines.HalfWritten when the open PDF was changed and failed a check: it must not be saved as a result then."""
    out: list[Restored] = []
    with tempfile.TemporaryDirectory() as folder:
        before, tried = os.path.join(folder, 'before.pdf'), os.path.join(folder, 'tried.pdf')
        if any(not r['why'] for r in rows):
            if listed_from is None:
                pdf.save(before)
            _identify(listed_from or before, [r for r in rows if not r['why']])
        go = [r for r in rows if not r['why']]
        good, granted = _settled(pdf, before, tried, go) if go else ([], set())
        if good:
            out = _give_back(pdf, folder, good, granted, set_key, new_key or partial(_add_entry, pdf))
    for r in rows:
        r['done'] = not r['why']
    for line in out:
        for r in line.rows:
            r['joined'] = line.joined
    return out


def words(why: str) -> str:
    return WHY.get(why) or hiddenlines.WHY.get(why) or why or 'the step stopped with an error'


def still_listed(record: dict, log: dict | None) -> dict:
    """intake's `hidden_lines` without the lines that apply.py gave back (its log's LOG)."""
    back = {_place(r) for r in (log or {}).get(LOG) or [] if r.get('done')}
    if not back:
        return record
    out = {**record, 'given_back': len(back), 'left': [x for x in record.get('left') or [] if _place(x) not in back]}
    if isinstance(record.get('to_check'), dict):
        out['to_check'] = {
            **record['to_check'],
            'lines': [x for x in record['to_check'].get('lines') or [] if _place(x) not in back],
        }
    return out


GROUPS = (
    (
        'rule',
        True,
        'Read aloud again by the pipeline. The automatic tagging had hidden these lines like running heads. The PDF came from an '
        'earlier run whose file could not change then, so they got their tags back now',
    ),
    ('person', True, 'Read aloud again because a person chose it'),
    (None, False, 'Not changed. Compare each line with its page'),
)


def groups(rows: list[dict] | None) -> list[tuple[str, list[dict]]]:
    """[(what happened, its rows)] for review.md, without the empty ones."""
    out = []
    for by, done, said in GROUPS:
        mine = [r for r in rows or [] if bool(r.get('done')) == done and by in (None, r['by'])]
        if mine:
            out.append((said, mine))
    return out


def outcome(row: dict) -> str:
    """What became of one line, in words that follow the line itself."""
    if not row.get('done'):
        return f', not read aloud: {words(row.get("why") or "")}'
    if row.get('joined'):
        return ', as part of the paragraph above it'
    if row.get('heading_join'):
        return f', as the start of the level {row["heading_join"]["level"]} heading below it'
    said = f', as a level {row["role"][1]} heading' if row['role'] != 'P' else ', as a paragraph'
    return said + (f' ({row["note"]})' if row.get('note') else '')
