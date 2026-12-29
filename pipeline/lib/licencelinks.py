"""licencelinks.py: the name of a Creative Commons licence, as the page prints it, for a link that says only the licence's address (227-deferrals-audit).

    name(uri, near, readings, others)    the printed name, or None: the link then stays as it is, for a person
    says(name, uri)                      this name is the licence at this address

Only printed words are used. The address must be the licence's own, letter for letter (no http, "legalcode", "deed", language or other variant), the
text around the link must print the licence's full name, its version and its short code together, and nothing on the page may name another licence.
Only version 4.0 is known here: earlier versions print their names in several ways.
"""

import re
from urllib.parse import unquote, urlparse

NAMES = {
    'by': 'Attribution',
    'by-sa': 'Attribution-ShareAlike',
    'by-nc': 'Attribution-NonCommercial',
    'by-nd': 'Attribution-NoDerivatives',
    'by-nc-sa': 'Attribution-NonCommercial-ShareAlike',
    'by-nc-nd': 'Attribution-NonCommercial-NoDerivatives',
}
ADDRESS = re.compile(r'https://creativecommons\.org/licenses/(' + '|'.join(NAMES) + r')/4\.0/')
HYPHEN = '[-\u2010\u2011]'


def _spread(text):
    """A pattern for these printed words: spaces can be missing or be line breaks, and a word can be divided at the end of a line."""
    out = []
    for c in text:
        out.append('' if c == ' ' else HYPHEN if c == '-' else re.escape(c))
    return r'(?:[-\u00ad\u2010]?\s+|\u00ad)?'.join(x for x in out if x)


def _full(code):
    """The whole name in print: "Creative Commons <name> 4.0 International (CC BY-… 4.0)"; "Creative Commons" and "License" only where they stand."""
    return re.compile(
        rf'(?<![A-Z])(?P<cc>{_spread("Creative Commons")}\s*)?(?<!-){_spread(NAMES[code] + " 4.0 International")}(?:\s*(?P<word>{_spread("License")}|{_spread("Licence")}))?'
        rf'\s*\(\s*{_spread("CC " + code.upper() + " 4.0")}\s*\)'
    )


# every way a page can name a licence of this kind: an address, a code or a name; what follows decides which one
ANY_ADDRESS = re.compile(r'creativecommons\.org/([a-z]+/[a-z0-9+.-]+(?:/[0-9.]+)?)', re.I)
ANY_CODE = re.compile(
    r'(?<![A-Z])CC[\s-]*((?:BY|NC|ND|SA)(?:[-\s\u2010\u2011]*(?:BY|NC|ND|SA)(?![a-z]))*|0|ZERO)(?![A-Za-z])\s*([0-9]\.[0-9])?'
)
ANY_NAME = re.compile(
    r'Attribution((?:\s*[-\u2010\u2011\u2013]?\s*(?:Non-?\s*Commercial|Share\s*-?\s*Alike|No\s*-?\s*Deriv(?:ative)?s?(?:\s*Works)?))*)(?:\s*([0-9]\.[0-9]))?',
    re.I,
)
OTHER = re.compile(
    r'public\s*domain\s*(?:dedication|mark)|GNU\s*Free|copyleft|open\s*(?:government|data\s*commons)\s*licen[cs]e', re.I
)


def _parts(name):
    low = re.sub(r'[^a-z]', '', name.lower())
    return '-'.join(
        ['by'] + [k for k, w in (('nc', 'noncommercial'), ('nd', 'noderiv'), ('sa', 'sharealike')) if w in low]
    )


def named(text):
    """Every licence this text names: {(code, version or None)}. A thing that is no licence of NAMES counts as one of its own."""
    text = text.replace('\u00ad', '')
    out = set()
    flat = re.sub(r'\s+', '', text)  # an address and a code can break across lines
    for m in ANY_ADDRESS.finditer(flat):
        ps = m[1].lower().rstrip('.').split('/')
        if len(ps) == 2 and ps[0] == 'licenses' and re.search(r'-$', ps[1]):
            continue
        out.add((ps[1], ps[2].rstrip('.') if len(ps) > 2 else None) if ps[0] == 'licenses' else (ps[0], None))
    for m in ANY_CODE.finditer(text):
        ps = re.findall('BY|NC|ND|SA', m[1])
        out.add(('-'.join(x.lower() for x in ps) if ps else 'zero', m[2]))
    for m in ANY_NAME.finditer(text):
        if m[1] or m[2]:
            out.add((_parts(m[1]), m[2]))
    if OTHER.search(text):
        out.add(('other', None))
    return out


def _licence_site(address):
    """This address is on creativecommons.org or one of its subdomains, or holds such an address (no "https://" before it, or another site's copy or
    redirect of it, encoded more than once too). One that can't be read counts too: the link then stays as it is."""
    text = str(address)
    for _ in range(5):
        was, text = text, unquote(text)
        if text == was:
            break
    else:
        return True  # still encoded after five rounds
    low = text.lower()
    try:
        host = urlparse(low).hostname or ''
    except ValueError:
        return True
    return any(
        h == 'creativecommons.org' or h.endswith('.creativecommons.org')
        for h in (x.strip('.') for x in [host, *re.split(r'[^a-z0-9.-]+', low)])
    )


def name(uri, near, readings, others=()):
    """uri: the link's address. near: the text of the paragraph the link stands in. readings: the page's whole text, in one or more readings (by
    line, in drawing order). others: every other link address on the page. Returns the name in the page's own words, or None."""
    m = ADDRESS.fullmatch(uri or '')
    if not m:
        return None
    code = m[1]
    full = _full(code)
    hits = {_said(x, code) for x in full.finditer(near or '')}
    if len(hits) != 1 or not any(full.search(t) for t in readings):
        return None
    if any(str(o) != uri and _licence_site(o) for o in others):
        return None
    if any(c != code or v not in (None, '4.0') for t in [near, *readings] for c, v in named(t)):
        return None
    return hits.pop()


def _said(m, code):
    word = re.sub(r'[^A-Za-z]', '', m['word'] or '')
    return (
        ('Creative Commons ' if m['cc'] else '')
        + f'{NAMES[code]} 4.0 International'
        + (f' {word}' if word else '')
        + f' (CC {code.upper()} 4.0)'
    )


def says(name_, uri):
    m = ADDRESS.fullmatch(uri or '')
    return bool(m) and bool((x := _full(m[1]).fullmatch(name_ or '')) and _said(x, m[1]) == name_)
