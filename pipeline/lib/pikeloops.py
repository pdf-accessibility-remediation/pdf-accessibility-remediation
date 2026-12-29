"""The two loops that pikepdf 10.5.1 ends with a hidden C++ exception, done without one (#227: the time per book).

`for x in operands` (and in an array: its loop runs over a list copied from it) and `args, op = instruction` give the same
items, in the same order, as the same types, but each of them raised and caught an exception inside pikepdf at its end:
about 75 microseconds on this Mac against 2, and a book has millions of them. A list is still read item by item, so a loop
that stops early reads no more than before. Every list pikepdf hands out is a copy, so nothing here can change under a loop.

Import it wherever pikepdf is imported (tests/test_pikeloops.py checks that every file does, by itself or through another
file). It changes only the pikepdf version it was written for: with any other one pikepdf's own loops stay, and that test
fails until the new version has been looked at."""

import pikepdf
from pikepdf import _core

FOR = '10.5.1'


def _items(self):
    return map(self.__getitem__, range(len(self)))


def _pair(self):
    return iter((self.operands, self.operator))


if pikepdf.__version__ == FOR:
    _core._ObjectList.__iter__ = _items
    pikepdf.ContentStreamInstruction.__iter__ = pikepdf.ContentStreamInlineImage.__iter__ = _pair
