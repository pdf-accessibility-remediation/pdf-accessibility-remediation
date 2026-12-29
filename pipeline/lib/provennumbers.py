"""provennumbers.py (#227): the page numbers that no rule of the AI hides and that the PDF itself proves, hidden without an individual review.

apply.py's trial run offers page numbers that no rule names, in groups (lib/morenumbers.py). Those that the book confirms (the group `sure`) and that
pass the test at the edge of the page (lib/autoclear.py, optional_numbers()) become an offer of their own, `proven`. It is applied automatically, listed
under "Applied Automatically" with its evidence, and becomes a group to decide on with "Decide this yourself". Every other number stays with a person,
and so do all numbers that nothing in the book confirms: they can be those of hymns, entries or plates.

    marked(trial, additions, path, digest, ai)   the trial run's log['page_numbers'] with `proven` on the numbers of that offer
    cards(offers)                                {the offer's id: its row for "Applied Automatically"} (lib/autoclear.py's rows)
"""

from collections.abc import Iterable
from typing import Any

from lib import autoclear, morenumbers, pagenums


def _rows(value: Any) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _place(row: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(row.get(key) for key in morenumbers.SPEC)


def _confirmed(said: dict[str, Any]) -> list[dict[str, Any]]:
    """The numbers of the group `sure`: the trial run offers them, no rule names them, and the book confirms them."""
    return [
        row
        for row in _rows(said.get('offered'))
        if row.get('group') == 'sure' and not row.get('rule') and not row.get('by')
    ]


def _decided(rows: list[dict[str, Any]], additions: Any) -> bool:
    """Whether a person already chose for these numbers as one group, in a review from before they were divided. That choice keeps its group."""
    try:
        whole = morenumbers.sha(sorted(rows, key=lambda row: (row['page'], row['edge'] == 'bottom')))
    except (KeyError, TypeError):
        return True  # a number without its place can't be compared: nothing is applied automatically
    values = [
        a.get('value') for a in _rows(additions) if a.get('kind') == morenumbers.KIND and a.get('target') == 'sure'
    ]
    return any(isinstance(value, dict) and value.get('sha') == whole for value in values)


def _page_labels(path: str) -> dict[int, str] | None:
    """{page: its label}, None for a PDF without any."""
    import pikepdf
    from lib import pikeloops  # noqa: F401

    with pikepdf.open(path) as pdf:
        if '/PageLabels' not in pdf.Root:
            return None
        return {number: str(page.label) for number, page in enumerate(pdf.pages, 1)}


def _evidence(rows: list[dict[str, Any]], labels: dict[int, str] | None) -> list[str]:
    labelled = [
        row for row in rows if pagenums.alone(str((labels or {}).get(row['page']))) == pagenums.alone(row['text'])
    ]
    others = len(rows) - len(labelled)
    said = [
        'Each line holds only a page number. It stands alone at the edge of its page, apart from the text.'
        if len(rows) > 1
        else 'The line holds only a page number. It stands alone at the edge of its page, apart from the text.'
    ]
    if labelled:
        said.append(
            'The page labels stored in the PDF show '
            + (
                'the same number.'
                if len(rows) == 1
                else 'the same numbers.'
                if not others
                else f'the same number for {len(labelled)} of them.'
            )
        )
    if others:
        said.append(
            (
                'It counts'
                if len(rows) == 1
                else 'They count'
                if not labelled
                else 'The others count'
                if others > 1
                else 'The other one counts'
            )
            + f' as the pages do, like the numbers in the same place on at least {autoclear.MANY} pages of the book.'
        )
    said.append(
        f'At least {autoclear.IN_A_ROW} other pages have their number in the same place and the same type size.'
    )
    return said


def marked(
    trial: dict[str, Any] | None, additions: Any, path: str | None, digest: dict | None, ai: dict | None
) -> dict[str, Any]:
    """trial: the saved trial run. additions: the choices already saved with the review. path: the PDF the decisions were made on. Nothing is marked for
    another PDF, or when it can't be read."""
    said = (trial or {}).get('page_numbers') or {}
    sure = _confirmed(said)
    if not sure or _decided(sure, additions) or not autoclear.source_fits(path, digest, ai):
        return said
    try:
        labels = _page_labels(path)
    except Exception:
        return said
    asked = {**trial, 'page_numbers': {**said, 'offered': sure}}
    got = {_place(row) for row in autoclear.optional_numbers(path, asked, digest or {}, labels, ai)['proven']}
    proven = [row for row in sure if _place(row) in got]
    if not proven:
        return said
    proof = {'version': autoclear.VERSION, 'evidence': _evidence(proven, labels)}
    offered = [{**row, 'proven': True} if any(row is p for p in proven) else row for row in said['offered']]
    return {**said, 'offered': offered, 'proof': proof}


def cards(offers: Iterable[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    """offers: lib/morenumbers.py's addable(). A person's own choice about the offer takes it back (`adds`, autoclear.current())."""
    out = {}
    for offer in offers or ():
        proof = offer.get('proof') or {}
        if offer.get('kind') != morenumbers.KIND or proof.get('version') != autoclear.VERSION:
            continue
        lines = [{key: number[key] for key in ('page', 'text', 'edge')} for number in offer['offer']['numbers']]
        out[offer['id']] = {
            'rule': autoclear.OPTIONAL,
            'version': proof['version'],
            'label': autoclear.NAMES[autoclear.OPTIONAL],
            'page': lines[0]['page'],
            'pages': sorted({line['page'] for line in lines}),
            'was': 'Read aloud',
            'now': 'Skipped by screen readers',
            'evidence': proof['evidence'],
            'lines': lines,
            'adds': [offer['id']],
        }
    return out
