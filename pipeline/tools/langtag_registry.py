"""Convert the IANA Language Subtag Registry (the text file at
https://www.iana.org/assignments/language-subtag-registry/language-subtag-registry) into lib/langtag_registry.json,
the subtags lib/langtag.py's custom() checks a person's "Custom tag" against (#176 round 08, review 07 M3 and item 5).

    python3 tools/langtag_registry.py <downloaded registry.txt> [lib/langtag_registry.json] [--changes-since 2024-05-16]

Kept, keys in lower case:
- language: {subtag: 0, or {"deprecated": true, "preferred": …, "suppress": …, "scope": …}} (Suppress-Script, Scope:
  macrolanguage, collection, special, private-use);
- script: [subtag, …];
- region: {subtag: 0, or {"deprecated": true, "preferred": …}} (a deprecated region's Preferred-Value, review 07 M3);
- variant: {subtag: [prefix, …]} (each variant's registered Prefix tags, in canonical case; [] when it has none);
- deprecated: {"variant": {subtag: its Preferred-Value or null}, "script": {…}} (round 10: a deprecated subtag with no
  replacement is refused, one with a replacement is replaced);
- source: the registry's File-Date and where it came from.
Ranges ("qaa..qtz", "Qaaa..Qabx", "QM..QZ", "XA..XZ": private use) are left out, so custom() refuses them. Extlang,
grandfathered and redundant records are left out (custom() never writes them). --changes-since lists the subtags added
or deprecated after a date (the registry's own Added and Deprecated fields), for the report. Free, local."""

import sys, json, argparse


def records(text):
    """The registry's records as dicts of field → [values] (a field may repeat: Description, Prefix), continuation lines
    (starting with a space) joined to the field before."""
    out, cur, last = [], {}, None
    for line in text.splitlines():
        if line == '%%':
            if cur:
                out.append(cur)
            cur, last = {}, None
            continue
        if line.startswith(' ') and last:
            cur[last][-1] += ' ' + line.strip()
            continue
        if ':' not in line:
            continue
        k, v = line.split(':', 1)
        last = k.strip()
        cur.setdefault(last, []).append(v.strip())
    if cur:
        out.append(cur)
    return out


def convert(text):
    recs = records(text)
    head = recs[0]
    reg = {
        'language': {},
        'region': {},
        'script': [],
        'variant': {},
        'deprecated': {'variant': {}, 'script': {}},
        'source': f'IANA Language Subtag Registry, File-Date {head.get("File-Date", ["?"])[0]} '
        f'(https://www.iana.org/assignments/language-subtag-registry)',
    }
    for r in recs[1:]:
        typ, sub = (r.get('Type') or [''])[0], (r.get('Subtag') or [''])[0]
        if not sub or '..' in sub:
            continue
        s = sub.lower()
        info = {}
        if r.get('Deprecated'):
            info['deprecated'] = True
        if r.get('Preferred-Value'):
            info['preferred'] = r['Preferred-Value'][0]
        if typ == 'language':
            if r.get('Suppress-Script'):
                info['suppress'] = r['Suppress-Script'][0]
            if r.get('Scope'):
                info['scope'] = r['Scope'][0]
            reg['language'][s] = info or 0
        elif typ == 'region':
            reg['region'][s] = info or 0
        elif typ == 'script':
            reg['script'].append(s)
            if r.get('Deprecated'):
                reg['deprecated']['script'][s] = (info.get('preferred') or '').lower() or None
        elif typ == 'variant':
            reg['variant'][s] = list(r.get('Prefix') or [])
            if r.get('Deprecated'):
                reg['deprecated']['variant'][s] = (info.get('preferred') or '').lower() or None
    return reg, recs


def changes(recs, since):
    """[(kind, type, subtag, date, description)] for subtags added or deprecated after `since` (YYYY-MM-DD)."""
    out = []
    for r in recs[1:]:
        typ, sub = (r.get('Type') or [''])[0], (r.get('Subtag') or r.get('Tag') or [''])[0]
        desc = '; '.join(r.get('Description') or [])
        for kind, field in (('added', 'Added'), ('deprecated', 'Deprecated')):
            d = (r.get(field) or [''])[0]
            if d and d > since:
                pv = (r.get('Preferred-Value') or [''])[0]
                out.append((kind, typ, sub, d, desc + (f' (preferred: {pv})' if kind == 'deprecated' and pv else '')))
    return sorted(out, key=lambda x: (x[0], x[3], x[1], x[2]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('registry')
    ap.add_argument('out', nargs='?', default='lib/langtag_registry.json')
    ap.add_argument('--changes-since')
    a = ap.parse_args()
    with open(a.registry, encoding='utf-8') as f:
        text = f.read()
    reg, recs = convert(text)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(reg, f, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    print(
        reg['source'],
        {k: len(v) for k, v in reg.items() if k not in ('source', 'deprecated')},
        {k: len(v) for k, v in reg['deprecated'].items()},
    )
    if a.changes_since:
        for c in changes(recs, a.changes_since):
            print('\t'.join(c))


if __name__ == '__main__':
    sys.exit(main())
