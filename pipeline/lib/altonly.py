"""altonly.py: proof that two PDFs differ in nothing but the alt text of their figures, for a copy edited by hand.

    from lib import altonly
    altonly.prove_alt_only(parent_pdf, child_pdf)      # {'same': bool, 'reasons': [why not], 'checked': [what was compared]}

Both files are read side by side, from the catalog and the document information down, and every value met has to be the same
on both sides: page contents, tags, the tag index, role map, links and other annotations, bookmarks, page labels, form
fields, scripts, attachments, title. So a part of the PDF that nobody thought of here counts as a difference, not as the same.

Left out, and nothing else: /Alt on a tag that is a Figure on both sides, the dates and the file identity in the metadata, and
how the file is stored (object numbers, compression, how the page tree and the number and name trees are split).

Read-only. It never raises: a file that can't be read, or anything unexpected, is "not proven" (`same` is False).
"""
from collections import Counter
from typing import Any

import pikepdf

from lib import pikeloops  # noqa: F401  quick loops over pikepdf's lists

MOST_REASONS = 12
CHECKED = [
    'every page: its content, size, resources and tab order',
    'the whole tag tree: order, types, content, language, spoken text, titles and table scopes',
    'the tag index, the ID index and the role map',
    'links and all other annotations, and form fields',
    'bookmarks, page labels, named places, scripts, attachments and viewer settings',
    'the document title and its other metadata, but for the dates and the file identity',
]
INHERITED = ('/Resources', '/MediaBox', '/CropBox', '/Rotate')
STORAGE = {'/Length', '/Filter', '/DecodeParms', '/DL'}              # how a stream is packed, not what it holds
INFO_DATES = {'/CreationDate', '/ModDate'}
NUMBER_TREES = {'/ParentTree', '/PageLabels'}
NAME_TREE = '/IDTree'
MOST_NODES = 100_000                                                  # of one such tree
# Texts that a person reads or hears: the same text may be stored in another encoding. Every other string is compared byte by byte, since it is
# looked up by its bytes (the name of a place that a link leads to, an ID) or means something as they stand.
TEXT_KEYS = {'/ActualText', '/Alt', '/Author', '/Contents', '/Creator', '/E', '/Keywords', '/Lang', '/Producer', '/Subject', '/TU', '/Title'}
# An object with one of these keys or types is a thing of its own: which one another object points at matters, even when two
# of them hold the same values. Fonts, images and settings are only ever used for what they hold.
OWN_KEYS = {'/P', '/Parent', '/K', '/Kids', '/T', '/Title', '/Rect', '/StructParent', '/StructParents', '/Popup', '/IRT'}
OWN_TYPES = {'/StructElem', '/StructTreeRoot', '/Page', '/Annot', '/OCG', '/OCMD', '/Outlines'}
XMP_IDENTITY = '{http://ns.adobe.com/xap/1.0/mm/}'
XMP_DATES = {'{http://ns.adobe.com/xap/1.0/}' + name for name in ('CreateDate', 'ModifyDate', 'MetadataDate')}
RDF = '{http://www.w3.org/1999/02/22-rdf-syntax-ns#}'


class Unreadable(Exception):
    """The files can't be compared, and why."""


def prove_alt_only(parent_pdf: str, child_pdf: str) -> dict[str, Any]:
    """Whether child_pdf is parent_pdf with other alt text on its figures and no other change that a reader could meet."""
    try:
        with pikepdf.open(parent_pdf) as parent, pikepdf.open(child_pdf) as child:
            reasons = _Comparison(parent, child).run()
    except Unreadable as e:
        reasons = [str(e)]
    except Exception as e:                                             # fail safe: whatever went wrong, nothing is proven
        reasons = [f'the two PDFs could not be compared ({type(e).__name__})']
    return {'same': not reasons, 'reasons': reasons, 'checked': list(CHECKED)}


def _is_dict(x: Any) -> bool:
    return isinstance(x, (pikepdf.Dictionary, pikepdf.Stream))


def _tag_entries(tag: pikepdf.Object) -> dict[str, Any]:
    """A tag's entries. One kid is written alone or in a list of one, which says the same."""
    return {k: pikepdf.Array([v]) if k == '/K' and not isinstance(v, pikepdf.Array) else v for k, v in tag.items()}


def _is_figure(tag: pikepdf.Object, roles: dict[str, str]) -> bool:
    """A tag that the role map makes a Figure."""
    name, seen = str(tag.get('/S', '')), set()
    while name in roles and name not in seen:
        seen.add(name)
        name = roles[name]
    return name == '/Figure'


def _roles(pdf: pikepdf.Pdf) -> dict[str, str]:
    tree = pdf.Root.get('/StructTreeRoot')
    found = tree.get('/RoleMap') if _is_dict(tree) else None
    return {str(k): str(v) for k, v in found.items()} if _is_dict(found) else {}


def _flat(tree: pikepdf.Object, key: str) -> list[tuple[Any, Any]]:
    """The entries of a number tree (/Nums) or a name tree (/Names), however it is split into nodes. Its keys have to go up, and each node below the
    first has to say its own first and last key (/Limits): a reader looks an entry up by these, so a wrong one hides entries."""
    out = _node_entries(tree, key, set(), top=True)
    keys = [k for k, _ in out]
    if any(b <= a for a, b in zip(keys, keys[1:])):
        raise Unreadable('an index in the PDF is not in order')
    return out


def _node_entries(node: Any, key: str, seen: set, top: bool = False) -> list[tuple[Any, Any]]:
    """The entries of one node of _flat()'s tree and of those below it, in the order they are written."""
    if not _is_dict(node):
        raise Unreadable('an index in the PDF is damaged')
    if node.is_indirect:
        if node.objgen in seen:
            raise Unreadable('an index in the PDF runs in a circle')
        seen.add(node.objgen)
    if len(seen) > MOST_NODES or set(node.keys()) - {key, '/Kids', '/Limits', '/Type'}:
        raise Unreadable('an index in the PDF holds something unknown')
    pairs = list(node.get(key) or [])
    if len(pairs) % 2:
        raise Unreadable('an index in the PDF is damaged')
    out = [(_tree_key(k, key), v) for k, v in zip(pairs[::2], pairs[1::2])]
    for kid in list(node.get('/Kids') or []):
        out += _node_entries(kid, key, seen)
    limits = [_tree_key(k, key) for k in node.get('/Limits') or []]
    if (limits or not top) and out and limits != [out[0][0], out[-1][0]]:
        raise Unreadable('an index in the PDF names the wrong first or last entry')
    return out


def _tree_key(value: Any, key: str) -> int | bytes:
    return int(value) if key == '/Nums' else bytes(value)


def _inherited(page: pikepdf.Object) -> dict[str, Any]:
    """The page's entries, with those that it takes over from the page tree, without the way up."""
    out = {k: v for k, v in page.items() if k != '/Parent'}
    node, seen = page.get('/Parent'), set()
    while _is_dict(node) and node.objgen not in seen:
        seen.add(node.objgen)
        for k in INHERITED:
            if k in node and k not in out:
                out[k] = node[k]
        node = node.get('/Parent')
    return out


def _drawn(owner: Any) -> bytes:
    """A page's or a form's content as its operations, so that only the spelling of white space is left out."""
    return pikepdf.unparse_content_stream(pikepdf.parse_content_stream(owner))


def _page_bytes(page: pikepdf.Object) -> list[bytes]:
    held = page.get('/Contents')
    if held is None:
        return []
    return [s.read_bytes() for s in (held if isinstance(held, pikepdf.Array) else [held])]


def _xmp(stream: pikepdf.Object) -> Counter:
    """The metadata's properties, but for the dates and the file identity. A property is written as an attribute or as an element."""
    from lxml import etree
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    root = etree.fromstring(stream.read_bytes().strip(), parser)
    out = Counter()
    for block in root.iter(RDF + 'Description'):
        if any(up.tag == RDF + 'Description' for up in block.iterancestors()):
            continue                                                   # part of a property, which is read whole
        for name, value in block.attrib.items():
            if name not in (RDF + 'about', 'about'):
                out[(name, value)] += 1
        for el in block.iterchildren(etree.Element):
            plain = not len(el) and not el.attrib
            out[(el.tag, el.text or '' if plain else _xml(el))] += 1
    return Counter({k: n for k, n in out.items() if k[0] not in XMP_DATES and not k[0].startswith(XMP_IDENTITY)})


def _xml(el: Any) -> tuple:
    """An element with everything in it. The white space between elements is only how the file is laid out; in a text every space counts."""
    kids = tuple((_xml(kid), (kid.tail or '').strip()) for kid in el if isinstance(kid.tag, str))
    text = el.text or ''
    return el.tag, tuple(sorted(el.attrib.items())), text.strip() if kids else text, kids


class _Comparison:
    """One walk over both files. `todo` holds the pairs of values still to compare, each with where it was met."""

    def __init__(self, parent: pikepdf.Pdf, child: pikepdf.Pdf) -> None:
        self.files = (parent, child)
        self.roles = (_roles(parent), _roles(child))
        self.reasons: list[str] = []
        self.todo: list[tuple[Any, Any, str]] = []
        self.met: set[tuple] = set()                                   # pairs compared, or waiting to be
        self.there: dict[tuple, tuple] = {}                            # an object with an identity -> its counterpart
        self.back: dict[tuple, tuple] = {}
        self.pages: tuple[dict, dict] = ({}, {})

    def differ(self, where: str) -> None:
        text = f'{where} is not the same' if where else 'the files are not the same'
        if text not in self.reasons:
            self.reasons.append(text)

    def run(self) -> list[str]:
        a, b = self.files
        if a.is_encrypted or b.is_encrypted:
            raise Unreadable('one of the PDFs is protected, so it can\'t be compared')
        if a.pdf_version.split('.')[0] != b.pdf_version.split('.')[0]:
            self.differ('the PDF version')
        ours, theirs = [p.obj for p in a.pages], [p.obj for p in b.pages]
        if len(ours) != len(theirs):
            return [f'the number of pages is not the same ({len(ours)} and {len(theirs)})']
        for n, (x, y) in enumerate(zip(ours, theirs), 1):
            if x.objgen in self.pages[0] or y.objgen in self.pages[1]:
                raise Unreadable(f'page {n} stands in the PDF twice')
            self.pages[0][x.objgen], self.pages[1][y.objgen] = n, n
        self.entries(dict(a.Root.items()), dict(b.Root.items()), 'the catalog', {'/Pages', '/Metadata'})
        self.metadata(a.Root.get('/Metadata'), b.Root.get('/Metadata'))
        info = [dict(f.trailer.Info.items()) if _is_dict(f.trailer.get('/Info')) else {} for f in self.files]
        self.entries(*info, 'the document information', INFO_DATES)
        self.walk()
        for n, (x, y) in enumerate(zip(ours, theirs), 1):
            if len(self.reasons) >= MOST_REASONS:
                break
            self.entries(_inherited(x), _inherited(y), f'page {n}', {'/Contents'})
            if _page_bytes(x) != _page_bytes(y) and _drawn(x) != _drawn(y):
                self.differ(f'page {n}, its content')
            self.walk()
        return self.reasons[:MOST_REASONS]

    def metadata(self, x: Any, y: Any) -> None:
        if x is None and y is None:
            return
        if x is None or y is None or _xmp(x) != _xmp(y):
            self.differ('the document\'s metadata (title, language, standard)')

    def walk(self) -> None:
        while self.todo and len(self.reasons) < MOST_REASONS:
            self.pair(*self.todo.pop())

    def entries(self, x: dict, y: dict, where: str, skip: Any = ()) -> None:
        """Two dictionaries, key by key. A key that holds nothing is the same as no key."""
        for key in sorted(set(x) | set(y)):
            if key in skip:
                continue
            u, v = x.get(key), y.get(key)
            at = f'{where}, {key}'
            if u is None or v is None:
                if u is not v:
                    self.differ(at)
            elif key in NUMBER_TREES and _is_dict(u) and _is_dict(v):
                self.index(u, v, '/Nums', at)
            elif key == NAME_TREE and _is_dict(u) and _is_dict(v):
                self.index(u, v, '/Names', at)
            elif key == '/Names' and where == 'the catalog' and _is_dict(u) and _is_dict(v):
                self.name_trees(u, v, at)
            else:
                self.value(u, v, at, key in TEXT_KEYS)

    def name_trees(self, x: Any, y: Any, where: str) -> None:
        for key in sorted(set(x.keys()) | set(y.keys())):
            if key in x and key in y:
                self.index(x[key], y[key], '/Names', f'{where} {key}')
            else:
                self.differ(f'{where} {key}')

    def index(self, x: Any, y: Any, key: str, where: str) -> None:
        ours, theirs = _flat(x, key), _flat(y, key)
        if [k for k, _ in ours] != [k for k, _ in theirs]:
            self.differ(where)
            return
        for (k, u), (_, v) in zip(ours, theirs):
            self.value(u, v, f'{where}, entry {k}' if key == '/Nums' else where)

    def value(self, u: Any, v: Any, where: str, is_text: bool = False) -> None:
        """Two values: plain ones are compared here, the others wait their turn. is_text: a string under one of TEXT_KEYS."""
        if isinstance(u, (pikepdf.Array, pikepdf.Dictionary, pikepdf.Stream)):
            if type_of(u) != type_of(v):
                self.differ(where)
                return
            if u.is_indirect and v.is_indirect:
                pair = (u.objgen, v.objgen)
                if pair in self.met:
                    return
                self.met.add(pair)
            self.todo.append((u, v, where))
        elif not same_plain(u, v, is_text):
            self.differ(where)

    def pair(self, x: Any, y: Any, where: str) -> None:
        if isinstance(x, pikepdf.Array):
            if len(x) != len(y):
                self.differ(where)
                return
            for u, v in zip(list(x), list(y)):
                self.value(u, v, where)
            return
        page = (self.pages[0].get(x.objgen) if x.is_indirect else None, self.pages[1].get(y.objgen) if y.is_indirect else None)
        if page != (None, None):                                       # a place that names a page: its content has its own turn
            if page[0] != page[1]:
                self.differ(f'{where} (page {page[0]} and page {page[1]})')
            return
        if str(x.get('/Type')) == str(y.get('/Type')) == '/Pages':
            return                                                     # how the pages are grouped
        if not self.counterparts(x, y):
            self.differ(where)
            return
        skip = set()
        if isinstance(x, pikepdf.Stream):
            skip = STORAGE
            if not same_stream(x, y):
                self.differ(f'{where}, its data')
        is_tag = '/S' in x and '/S' in y and ('/P' in x or '/K' in x)
        if is_tag:
            where = tag_name(x, self.pages[0])
            if _is_figure(x, self.roles[0]) and _is_figure(y, self.roles[1]):
                skip = {'/Alt'}
        read = _tag_entries if is_tag else lambda held: dict(held.items())
        self.entries(read(x), read(y), where, skip)

    def counterparts(self, x: Any, y: Any) -> bool:
        """Whether the two can stand for each other: an object with an identity has one counterpart, wherever it is named."""
        if not (is_own(x) or is_own(y)):
            return True
        if x.is_indirect != y.is_indirect:
            return False
        if not x.is_indirect:
            return True
        a, b = x.objgen, y.objgen
        return self.there.setdefault(a, b) == b and self.back.setdefault(b, a) == a


def type_of(x: Any) -> str:
    for kind in (pikepdf.Stream, pikepdf.Array, pikepdf.Dictionary):
        if isinstance(x, kind):
            return kind.__name__
    return 'plain'


def is_own(x: Any) -> bool:
    return str(x.get('/Type')) in OWN_TYPES or not OWN_KEYS.isdisjoint(x.keys())


def same_plain(u: Any, v: Any, is_text: bool = False) -> bool:
    """Numbers, names, strings, true and false. A number may be stored with a point, and a text (is_text) in another encoding."""
    if isinstance(u, bool) or isinstance(v, bool):
        return u is v
    if isinstance(u, pikepdf.String) and isinstance(v, pikepdf.String):
        return bytes(u) == bytes(v) or is_text and str(u) == str(v)
    if isinstance(u, pikepdf.Object) != isinstance(v, pikepdf.Object):
        return False
    return u == v


def same_stream(x: pikepdf.Stream, y: pikepdf.Stream) -> bool:
    """The same data, however it is packed; a form's drawing operations, however they are spaced."""
    packed = [[str(s.get(k)) for k in ('/Filter', '/DecodeParms')] for s in (x, y)]
    if packed[0] == packed[1] and x.read_raw_bytes() == y.read_raw_bytes():
        return True
    try:
        a, b = x.read_bytes(), y.read_bytes()
    except pikepdf.PdfError:                                           # a picture format that is not unpacked: only its raw bytes can tell
        return False
    if a == b:
        return True
    return str(x.get('/Subtype')) == '/Form' and _drawn(x) == _drawn(y)


def tag_name(tag: Any, pages: dict) -> str:
    page = pages.get(tag.Pg.objgen) if '/Pg' in tag else None
    return f'a {str(tag.get("/S", ""))[1:]} tag' + (f' on page {page}' if page else '')
