"""#227: findings that say the same thing twice are counted once, in one place: PAIRS. Each names the finding that stays and the one that goes
into it, and the two are joined only when the cause and the pages match (`same`). The one that stays takes over the other's own words,
pages and link, so nothing it said is lost, and a pair with a test that fails keeps both. Read by lib/glance.py only: the page,
review.md's Overview and the section numbers are all drawn from its list. review.md's sections keep every line."""

import functools
import re

from lib import notapplied, plainwhy


def _set(x):
    return set(x.get('pages') or [])


def _n(x):
    m = re.search(r'(\d[\d,]*) (?:untagged object|read-aloud character|empty tag)', x['text'])
    return int(m.group(1).replace(',', '')) if m else None


def inside(keep, drop):
    return bool(_set(drop)) and _set(drop) <= _set(keep)


def same_pages(keep, drop):
    return bool(_set(drop)) and _set(drop) == _set(keep)


def always(keep, drop):
    return True


def same_empty(
    keep, drop
):  # one of the two rows often has no page: the number decides, and pages that disagree keep both
    k = re.search(r'(\d[\d,]*) (?:empty tags? )?kept', keep['text'])
    return (
        bool(k)
        and int(k.group(1).replace(',', '')) == _n(drop)
        and (not _set(keep) or not _set(drop) or _set(keep) == _set(drop))
    )


def same_count(
    keep, drop
):  # veraPDF names the pages of its first failed checks only: with more, the pages can't be compared
    return (
        same_pages(keep, drop)
        and drop.get('all_shown', True)
        and drop.get('failed') is not None
        and drop['failed'] == _n(keep)
    )


def same_fonts(
    keep, drop
):  # the characters without a text value are those of the fonts without a map; a font that is not embedded is other work
    return 'not embedded' not in _detail(keep) and same_pages(keep, drop) and drop.get('all_shown', True)


def title_only(keep, drop):
    return (
        bool(re.match(r'^(?:the )?(?:document|pdf) title is only a file ?name\b', drop['text'], re.I))
        and 'to confirm' in keep['text']
    )  # any other sentence on the title names other work


def predates(keep, drop):
    return (
        bool(drop.get('whys'))
        and all(str(w).startswith('the reply predates') for w in drop['whys'])
        and any(w in keep['text'] for w in ('the reply predates', plainwhy.OLD_LIST))
    )


def not_run(keep, drop):
    return 'not compared' in keep['text'] and 'not run' in drop['text']


def same_place(keep, drop):
    return same_pages(keep, drop) and bool(
        re.search(r'\bread (?:\w+ )?(?:after|before)\b', drop['text'])
    )  # any other sentence on the page names other work


def says_moved(keep, drop):
    return same_pages(keep, drop) and bool(re.search(r'\b(?:was|were) moved\b', drop['text']))


def same_rule(keep, drop, refused=None):
    """The hiding rule that left its line visible is the one whose tags the pipeline refused to hide, on each of those pages. refused: {the label of a
    rule: the pages of those tags}, by notapplied.hiding_refused."""
    named = notapplied.LEFT_VISIBLE.match(drop['src'].removeprefix('exec:'))
    pages = (refused or {}).get(notapplied.label_key(named[1])) if named else None
    return bool(pages) and inside(keep, drop) and _set(drop) <= pages


def _detail(d):
    return d['text'].split(': ', 1)[-1]


def _note(d):
    return d.get('note') or ''


def _dropped(d):
    return (
        f'{d["text"]}{d.get("only", "")}. {_note(d)}'.strip()
    )  # its headline first: the reason alone doesn't say which decision it is about


def _move(d):  # the row on late pages already says where they are read and what to do
    return f'{d["text"]}{d.get("only", "")}. ' + _note(d).replace(
        ', although these pages are read far after their place', ''
    ).replace(' Check the reading order there.', '')


def _ai(d):
    return f'The AI also names it: {d["text"]}' + ('' if d['text'].endswith(('.', '?', '!', '"')) else '.')


ADDS = {
    'check:OCR text added': lambda d: f'OCR text was added to {_detail(d)}.',
    'exec:': _note,
    'dropped:move_section': _move,
    'dropped:': _dropped,
    'ai:': _ai,
}  # what the row that stays says for the other; the rest repeat it and only leave their link

READER = re.compile(
    r' ?A person who reads [^.]+? compares (?:each|the) page with the scan(?: before the book ships)?\.'
)  # the row that stays says it in its own headline

PAIRS = (  # (the finding that stays, the one that goes into it, when they are the same): `src` as lib/glance.py gives it
    (r'^check:OCR text reviewed by a person$', r'^check:OCR text added where pages had none', always),
    (r'^check:CJK page readings: ', r'^exec:(?:\d+ CJK pages read by the AI|CJK OCR: needs a person)', inside),
    (r'^check:Page readings: a person who reads Hawaiian', r'^exec:\d+ pages read by the AI', inside),
    (r'^check:Empty tags removed when proven empty$', r'^check:No empty tags$', same_empty),
    (r'^check:All content tagged or marked as decoration$', r'^vera:7\.1-3$', same_count),
    (r'^check:Characters with no Unicode value', r'^vera:7\.21\.7-1$', same_count),
    (r'^check:Fonts: embedded and mapped to Unicode$', r'^vera:7\.21\.7-1$', same_fonts),
    (r'^check:Title and language set$', r'^ai:\d+$', title_only),
    (r'^check:OCR words: every printed', r'^dropped:ocr_words$', predates),
    (r'^exec:Structure to check: .*contents page', r'^dropped:toc$', inside),
    (r'^exec:caption$', r'^check:Every caption grouped with its figure$', same_pages),
    (r'^check:veraPDF: no rule newly failing', r'^check:veraPDF WCAG', not_run),
    (r'^wcag:1\.3\.2-sections-own$', r'^ai:\d+$', same_place),
    (r'^dropped:move_section$', r'^ai:\d+$', says_moved),  # before the next pair: both then go to the row on late pages
    (r'^wcag:1\.3\.2-late$', r'^dropped:move_section$', inside),
    (
        r'^check:(?:The pipeline|Executor) applied every decision$',
        r'^exec:(?:running (?:head|foot) )?".+" (?:\(rule \d+\) )?(?:left visible|could not be hidden) on ',
        same_rule,
    ),
)


def sources(x):
    """Where a finding comes from (its `kind`), the row that stays first, then each other source joined into it, once."""
    return x.get('sources') or [x['kind']]


def several_text(n):
    """Why the counts by source add up to more than the total, or None."""
    return (
        f'{n} finding{" has" if n == 1 else "s have"} more than one source and {"is" if n == 1 else "are"} counted under each'
        if n
        else None
    )


def join(issues, page_words=None, log=None):
    """The issues with each pair's second finding taken into its first, and [(the one that stays, the one that went)]. page_words(pages) names the
    pages of a decision not applied that is said on a row about more or other pages (`only`); log: the record's `apply`, with the refused decisions."""
    gone, pairs = set(), []
    of_rule = functools.partial(same_rule, refused=notapplied.hiding_refused(log, left=False))
    for a, b, test in PAIRS:
        same = of_rule if test is same_rule else test
        keeps = [x for x in issues if id(x) not in gone and re.search(a, x['src'])]
        for d in [x for x in issues if id(x) not in gone and re.search(b, x['src'])]:
            keep = next((k for k in keeps if k is not d and id(k) not in gone and same(k, d)), None)
            if keep is None:
                continue
            gone.add(id(d))
            pairs.append((keep, d))
            only = f' ({page_words(d["pages"])})' if page_words and _set(d) and _set(d) != _set(keep) else ''
            keep['pages'] = sorted(_set(keep) | _set(d))
            add = next((f({**d, 'only': only}) for k, f in ADDS.items() if d['src'].startswith(k)), '')
            if same is says_moved:
                add = (
                    f'The AI wrote: "{d["text"].rstrip(".")}." No section was moved.'  # its sentence, and what was done
                )
            if same is of_rule:
                add = _dropped(d)  # which rule it is and where, then why its line stayed
            if 'a person who reads' in keep['text']:
                add = READER.sub(
                    '' if 'against the scan' in keep['text'] else ' Compare each page with the scan.', add
                ).strip()  # who is said already; what to do, not always
            if add and add not in (keep.get('note') or ''):
                keep['note'] = ' '.join(x for x in (keep.get('note'), add) if x)
            keep.setdefault('also', []).append(
                {k: d[k] for k in ('text', 'pages', 'where', 'item', 'kind', 'note', 'src', 'failed') if d.get(k)}
            )
            keep['also'] += d.get('also') or []  # what had already gone into the one that goes now
            for k in sources(d):
                if k not in sources(keep):
                    keep['sources'] = [*sources(keep), k]
    into = {id(d): k for k, d in pairs}

    def last(k):
        return last(into[id(k)]) if id(k) in into else k

    return [x for x in issues if id(x) not in gone], [(last(k), d) for k, d in pairs]
