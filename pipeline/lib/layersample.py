"""lib/layersample.py: which pages of an existing OCR layer are looked at for Chinese, Japanese or Korean text that the layer lacks.

The layer check reads a few pages spread over the PDF. A glossary or a bibliography with such text stands at the end of a book, after the last
of them, so three more pages are read there. Text that stands on a few pages elsewhere can still be missed: this is a sample.
"""

from collections.abc import Collection, Sequence

# Where back matter usually stands, as parts of the PDF's length. The last pages are often blank or advertisements
TAIL_AT = (0.90, 0.92, 0.94)


def spread(pages: Sequence[int], most: int) -> list[int]:
    """Up to `most` of the pages, at equal steps from the first one."""
    return list(pages[:: max(1, len(pages) // most)][:most])


def tail(layer: Collection[int], length: int) -> list[int]:
    """The pages with an OCR layer that stand nearest to each part of TAIL_AT, each once. length: how many pages the PDF has, those without a
    layer included. Of two pages at the same distance, the later one."""
    if not layer or length < 1:
        return []
    return list(dict.fromkeys(min(layer, key=lambda page: (abs(page - part * length), -page)) for part in TAIL_AT))


def sample(pick: Sequence[int], most: int, layer: Collection[int], length: int, keep: Collection[int]) -> list[int]:
    """The pages to look at: those spread over `pick`, then those near the end, each once. A page in `keep` (a person kept it) is left out and no
    other page takes its place: the check would otherwise stop again at the page beside it, however often a person keeps what it found."""
    return [page for page in dict.fromkeys([*spread(pick, most), *tail(layer, length)]) if page not in keep]
