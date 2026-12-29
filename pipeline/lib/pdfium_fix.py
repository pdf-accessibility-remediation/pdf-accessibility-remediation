"""PDFium's pages and documents are closed as soon as nothing uses them, in the thread that used them (#227: a crash of the intake).

Every pypdfium2 object holds a reference to itself (`_obj`), so one that nobody closes waits for Python's garbage collector, and
the collector runs in whichever thread is active. PDFium allows one thread at a time: a page closed there while another thread
draws a page damages memory, and the program can end without a message.

Here an object that is its own `_obj` isn't stored: the name still gives the object, also when its closing is set up a second
time (PdfPage.remove_obj), but nothing keeps it alive. Its last user's end closes it. The order stays right, because a page's
closing holds its document. A bitmap's `_obj` is its memory, not itself, and is stored as before.

Import it wherever pypdfium2 is imported, and where a program with threads starts (tests/test_pdfium_fix.py checks both, and
fails with another pypdfium2 version than the one it was written for until that one has been looked at). Doing it twice changes
nothing."""

from pypdfium2.internal import bases

FOR = '5.7.1'


def _get(self):
    return self if self._other is None else self._other


def _set(self, obj):
    self._other = None if obj is self else obj


bases.AutoCloseable._other = None
bases.AutoCloseable._obj = property(_get, _set)
