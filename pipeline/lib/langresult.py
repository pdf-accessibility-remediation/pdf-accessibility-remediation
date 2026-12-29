"""Review 25 (Patrick's rule): what the executor actually tagged, per word form, read from its own record, so that every
number and list the review page and review.md show about language tags matches the current result.

apply.py records every refused place with its word form's key and place id (`refused_places`: key, pid, why), every
place a fixed-rule run tag already covers (`local_rule_places`: key, pid, the rule's language), and each Span's source
(`rule`, with its script, for kana and hangul runs). A word form's tagged places are its places in the work order (a
person's chosen places only) less the refused ones and those inside a fixed-rule run (tagged there, in the rule's
language, and counted with the rule's runs). Nothing is guessed: a record written before these fields (no `key` on any
refusal) gives `exact` False, and the readers then say nothing they can't back."""

import collections

from lib import langreq

# The executor's reasons (apply.py's `why`), as a person reads them beside a place that can't be tagged (review 25 N1).
WHY_WORDS = {
    langreq.SPOKEN_WHY: 'In text with its own spoken text',
    'inside a Figure': 'Inside a figure, which is read by its alt text',
    'inside a Formula': 'Inside a formula, which is read by its alt text',
    'the page would look different': 'A tag here would change how the page looks',
    'page text rewritten from OCR: whole pieces of text only': 'On a page whose text is rewritten from OCR',
    'text rewritten from OCR: whole pieces of text only': 'Part of a word whose text is rewritten from OCR',  # #215: that word only
    'rotated or vertical text: whole pieces of text only': 'In rotated or vertical text',
    'this text is not in the tag tree': 'This text is not tagged in the PDF',
    'the tag tree names this text twice': "The PDF's tags name this text twice",
    'the characters do not line up with the text': "The PDF's characters do not line up with the text",
    'page not in the book': 'The page is not in the PDF',
    'text inside it is tagged by a fixed rule': 'Part of a run the fixed rule tags',
    'its words sit in different content streams': 'Its letters are stored in separate places in the PDF',
    'its words sit under different tags': 'Its words sit under different tags',
    'its pieces of text are not next to each other in the tag tree': "Its pieces are not next to each other in the PDF's tags",
    'other text sits between its pieces': 'Other text sits between its pieces',
    "the text's number is used twice on the page": "The PDF uses this text's number twice on the page",
    'the child tag holds more than this word': 'It shares a tag with other words',
    'the child tag holds more than letters': 'It shares a tag with other text',
    "the child tag's text has its own spoken text": 'In text with its own spoken text',
    'the page could not be planned': 'The page could not be changed safely',
    'inside a link': 'Inside a link',
    langreq.HIDDEN_WHY: 'Hidden from screen readers (a running head, page number or other decoration), so no tag is needed',
    langreq.CODE_WHY: "Waiting for a person to check the language: the AI's explanations name another one",
}
HEADING_WHY = 'In a heading with its own spoken text'
RULE_WHY = 'Part of a run of {script} tagged {lang} by a fixed rule'


def why_words(why, heading=False):
    """A refusal reason in plain words, without the trailing "left untagged" the page adds."""
    if why == langreq.SPOKEN_WHY and heading:
        return HEADING_WHY
    return WHY_WORDS.get(why) or (str(why)[:1].upper() + str(why)[1:] if why else 'It could not be tagged')


def read(lp, lang_log):
    """{'exact': bool, 'forms': {key: {'places': [pid, …], 'refused': {pid: why}, 'rule': {pid: lang}, 'tagged': [pid, …],
    'pages': {pid: page}, 'part': {pid: {'tagged': k, 'of': n, 'why'}}, 'joined': {pid: the pid it is one word with}}},
    'rule_spans': {lang: {script: n}}, 'other_refused': n}. lp: the work order's language_parts as applied; lang_log:
    apply.py's language_parts log (or the record's copy). Review 27: a place #172 split into pieces counts once, as
    tagged when any piece is (in `part` when others were refused); a word broken at a line end whose halves are two places
    and one pair Span counts once (the first half's place; `joined` names the other).
    Reconciling with apply.py's spans: the table counts places, the spans are counted per place (a place's pieces once).
    """
    lp = lp if isinstance(lp, dict) else {}
    lang_log = lang_log if isinstance(lang_log, dict) else {}
    ref = [x for x in lang_log.get('refused_places') or [] if isinstance(x, dict)]
    exact = lang_log.get('record') == 2  # apply.py's mark: refusals carry their word form, and none is dropped
    forms = lp.get('forms') or []
    out = collections.OrderedDict()
    for pg, segs, fi in langreq.rows(lp):
        f = forms[fi]
        if not (f.get('tag') and f.get('lang')) or not langreq.picked_ok(f, pg, segs):
            continue
        k = f.get('key') or f'form{fi}'
        e = out.setdefault(k, {'places': [], 'refused': {}, 'rule': {}, 'tagged': [], 'pages': {}})
        pid = langreq.row_id(pg, segs)
        if pid not in e['pages']:
            e['places'].append(pid)
            e['pages'][pid] = pg
    for e in out.values():
        e.update(part={}, joined={})
    other = 0
    pieces = collections.defaultdict(
        lambda: {'n': 0, 'refused': {}, 'rule': {}}
    )  # review 27 A: (key, pid) -> #172's pieces
    for x in ref:
        e = out.get(x.get('key')) if x.get('key') else None
        if e is not None and x.get('pid') in e['pages']:
            if x.get('pieces'):
                q = pieces[(x['key'], x['pid'])]
                q['n'] = x['pieces']
                q['refused'].setdefault(x.get('piece'), x.get('why'))
            else:
                e['refused'].setdefault(x['pid'], x.get('why'))
        elif not x.get('key'):
            other += 1
    for x in lang_log.get('local_rule_places') or []:
        e = out.get(x.get('key')) if isinstance(x, dict) else None
        if e is None or x.get('pid') not in e['pages'] or x['pid'] in e['refused']:
            continue
        if x.get('pieces'):
            q = pieces[(x['key'], x['pid'])]
            q['n'] = x['pieces']
            q['rule'][x.get('piece')] = x.get('lang')
        else:
            e['rule'][x['pid']] = x.get('lang')
    for (k, pid), q in pieces.items():  # a place tagged in part counts once, as tagged; with no piece tagged it is
        e = out[k]  # refused (or, every piece the fixed rule's, counted with the rule's runs)
        if pid in e['refused']:
            continue
        t = q['n'] - len(q['refused']) - len(q['rule'])
        if t > 0:
            if q['refused']:
                e['part'][pid] = {'tagged': t, 'of': q['n'], 'why': next(iter(q['refused'].values()))}
        elif q['refused']:
            e['refused'][pid] = next(iter(q['refused'].values()))
        else:
            e['rule'][pid] = next(iter(q['rule'].values()))
    for x in (
        lang_log.get('spans') if isinstance(lang_log.get('spans'), list) else []
    ):  # review 27 B: a word broken at a line end,
        e = (
            out.get(x.get('key')) if isinstance(x, dict) and x.get('hyphen') else None
        )  # one pair Span for its per-half places
        ps = [p for p in (x.get('pids') or []) if e is not None and p in e['pages']]
        for p in ps[1:]:
            e['joined'][p] = ps[0]
    for x in lang_log.get('hyphen_joined') or []:  # the record's copy (report.py keeps it when the spans are counted)
        e = out.get(x.get('key')) if isinstance(x, dict) else None
        ps = [p for p in (x.get('pids') or []) if e is not None and p in e['pages']]
        for p in ps[1:]:
            e['joined'][p] = ps[0]
    for e in out.values():
        e['tagged'] = [p for p in e['places'] if p not in e['refused'] and p not in e['rule'] and p not in e['joined']]
    rs = (
        lang_log.get('rule_spans')
        if isinstance(lang_log.get('rule_spans'), dict)
        else rule_spans(lang_log.get('spans') if isinstance(lang_log.get('spans'), list) else [])
    )
    return {'exact': bool(exact), 'forms': out, 'rule_spans': rs, 'other_refused': other}


def rule_spans(spans):
    """{lang: {script: n}} of the Spans a fixed rule wrote (apply.py's log, `source` 'rule'), for the record."""
    out = collections.defaultdict(collections.Counter)
    for x in spans or []:
        if isinstance(x, dict) and x.get('source') == 'rule':
            out[x.get('lang')][x.get('script') or 'other'] += 1
    return {k: dict(v) for k, v in out.items()}
