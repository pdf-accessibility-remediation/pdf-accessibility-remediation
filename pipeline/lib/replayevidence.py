"""What the saved AI decisions were made on, item by item (checklist 9.2, 11.5).

A run's record keeps these short hashes, never the book's text. A replay compares them with today's audit, so it can say
which figure, page, heading or list changed instead of only that something did (lib/replay.py decides what that means).

    audit(folder)          the hashes of an audit folder: its digest item by item, its images, language candidates, full text
    diff(old, new)         {part: {changed, gone, new}}: what differs between two of them
    images(old, new)       {image key: {status, why}}: which pictures are the same picture

Both compare pictures pixel by pixel with by_pixels, which only a seal of today's PIXEL_VERSION allows, else byte for byte.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from lib import captionplaces

GROUPS = ('figures', 'page_figures', 'ocr_word_sheets', 'ocr_place_sheets')
PIXEL_VERSION = 2  # which pixels() a seal was made with. The first left out a PNG's transparent color and palette and was not recorded


def short(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def load(path):
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}


def pixels(path: str | Path) -> str:
    """The picture itself, so the same picture saved by another zlib or Pillow still counts as the same. A palette or a transparent
    color stands outside the pixel data, so such a picture is hashed as it looks: in RGBA."""
    from PIL import Image

    with Image.open(path) as im:
        if im.mode in ('P', 'PA') or 'transparency' in im.info:
            im = im.convert('RGBA')
        return hashlib.sha256(repr((im.mode, im.size)).encode() + im.tobytes()).hexdigest()[:16]


def file_hashes(path: Path) -> tuple[str | None, str | None]:
    """(hash of the file, hash of its pixels), or two Nones when the audit names a picture that isn't there."""
    if not path.is_file():
        return None, None
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16], pixels(path)


def key_of(item, n):
    if isinstance(item, dict):
        if item.get('obj'):
            return str(item['obj'])
        if item.get('ids'):
            return 'words ' + '-'.join(map(str, item['ids']))
        for name in ('id', 'rule', 'style', 'pattern'):
            if item.get(name) is not None:
                return f'{name} {item[name]}'
        if item.get('page') is not None:
            return f'page {item["page"]}'
    if isinstance(item, str) and item.split('|', 1)[0].isdigit():
        return 'page ' + item.split('|', 1)[0]
    return f'item {n + 1}'


def keyed(items):
    out = {}
    for n, item in enumerate(items):
        key = base = key_of(item, n)
        k = 2
        while key in out:
            key, k = f'{base} #{k}', k + 1
        out[key] = short(item)
    return out


def digest_parts(digest):
    """Left out: the file's name and the validator's own version, which change without the evidence changing."""
    out = {}
    for name, value in digest.items():
        if name == 'heading_siblings':  # never shown to the AI: it only checks the answer (lib/headcover.py)
            continue
        if name == 'source':
            value = {'pages': value.get('pages')}
        if name == 'pdfua_check' and isinstance(value, dict):
            out['pdfua_check'] = keyed(sorted(value.get('rules') or [], key=lambda r: str(r.get('rule'))))
            continue
        out[name] = keyed(value) if isinstance(value, list) else short(value)
    return out


def audit(folder):
    folder = Path(folder)
    digest = load(folder / 'digest.json')
    candidates, text = load(folder / 'lang_candidates.json'), load(folder / 'fulltext.json')
    if isinstance(
        text.get('reading_order'), list
    ):  # #227: the pages a section skips are recorded since, and never shown to the AI
        text['reading_order'] = [
            {k: v for k, v in e.items() if k != 'ranges'} if isinstance(e, dict) else e for e in text['reading_order']
        ]
    text.pop(
        captionplaces.KEY, None
    )  # #227: recorded since, for the review page and review.md, and never shown to the AI
    pictures = []
    for group in GROUPS:
        for n, item in enumerate(digest.get(group) or []):
            if isinstance(item, dict) and item.get('image'):
                pictures.append([group, key_of(item, n), item.get('page'), *file_hashes(folder / item['image'])])
    return {
        'digest': digest_parts(digest),
        'images': pictures,
        'candidates': short({k: v for k, v in candidates.items() if k != 'stats'}),
        'fulltext': short(text),
    }


def picture_hash(row: list[Any], by_pixels: bool) -> str | None:
    """What one of audit()'s pictures is compared by: its pixels, or its file's bytes when the seal's pixel hashes can't be trusted."""
    return row[4] if by_pixels else row[3]


def diff(old: dict[str, Any], new: dict[str, Any], by_pixels: bool = False) -> dict[str, Any]:
    """Empty when nothing differs. Order counts: the same items in another order are listed as `order`. Pictures are compared by page
    and pixels (by_pixels: the seal has today's PIXEL_VERSION), since another computer writes the same picture in other bytes, or else
    by the file's bytes. A missing picture is always a change, also when it was missing then: nothing shows what it was."""
    out = {}

    def part(name, a, b):
        if a == b and (not isinstance(a, dict) or list(a) == list(b)):
            return
        if not (isinstance(a, dict) and isinstance(b, dict)):
            out[name] = {'changed': ['all']}
            return
        both = [k for k in a if k in b]
        row = {
            'changed': [k for k in both if a[k] != b[k]],
            'gone': [k for k in a if k not in b],
            'new': [k for k in b if k not in a],
        }
        if both != [k for k in b if k in a]:
            row['order'] = True
        out[name] = {k: v for k, v in row.items() if v}

    for name in dict.fromkeys([*old['digest'], *new['digest']]):
        part(name, old['digest'].get(name, {}), new['digest'].get(name, {}))
    part(
        'images',
        {f'{row[0]} {row[1]}': [row[2], picture_hash(row, by_pixels) or 'missing then'] for row in old['images']},
        {f'{row[0]} {row[1]}': [row[2], picture_hash(row, by_pixels) or 'missing now'] for row in new['images']},
    )
    part('language candidates', old['candidates'], new['candidates'])
    part('full text', old['fulltext'], new['fulltext'])
    return out


def images(old: dict[str, Any], new: dict[str, Any], by_pixels: bool = False) -> dict[str, dict[str, Any]]:
    """Each picture of either audit: same, skipped (another picture stands there now, or its file is missing), unmatched (gone) or
    uncovered (new). by_pixels: as in diff()."""
    a = {(row[0], row[1]): (row[2], picture_hash(row, by_pixels)) for row in old['images']}
    b = {(row[0], row[1]): (row[2], picture_hash(row, by_pixels)) for row in new['images']}
    out = {}
    for group, key in dict.fromkeys([*a, *b]):
        x, y = a.get((group, key)), b.get((group, key))
        status = (
            {'status': 'unmatched', 'why': 'no longer in the audit'}
            if y is None
            else {'status': 'uncovered', 'why': 'not shown to the AI when its answers were saved'}
            if x is None
            else {'status': 'skipped', 'why': 'the picture is missing'}
            if not (x[1] and y[1])
            else {'status': 'same'}
            if x == y
            else {'status': 'skipped', 'why': 'on another page' if x[0] != y[0] else 'the picture changed'}
        )
        out[key] = {'group': group, **status}
    return out


def brief(changes, limit=4):
    """One line for a message: each part that differs, with how many items, or which when there are few."""
    out = []
    for name, row in changes.items():
        bits = []
        for how in ('changed', 'gone', 'new'):
            items = row.get(how) or []
            if items == ['all']:
                bits.append('changed')
            elif items:
                bits.append(f'{len(items)} {how}' + (f' ({", ".join(items)})' if len(items) <= limit else ''))
        if row.get('order'):
            bits.append('in another order')
        out.append(f'{name.replace("_", " ")}: {", ".join(bits)}')
    return '; '.join(out)
