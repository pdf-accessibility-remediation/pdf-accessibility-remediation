"""lib/booklist.py: a batch's list of PDFs, read the same way by batch_api.sh, which runs them, and by the app, which shows them first.

    <short name> <path/to/file.pdf> [| <result name>.pdf]      one PDF on each line; # starts a comment

    parse(data, where)      [(name, path, result name or '-')] from the file's bytes; a relative path counts from the folder of `where`
    digest(data)            the list's fingerprint: the app gives it to batch_api.sh with the list that a person approved
    read(path, approved)    parse() of the file, refused when it isn't the approved one. The bytes that are checked are the ones that are read
    usable(books)           Unusable (a ValueError) when a name or path of theirs has a tab, a line break or another invisible character. Every
                            route that makes, restores or starts a batch asks this before it writes anything
    ocr_languages(path)     ValueError when a row of the batch's ocr_langs.tsv would be read in the wrong columns
    content(path)           the SHA-256 of a file's bytes
    content_fingerprint(path)   the fingerprint of the listed PDFs themselves: SHA-256 over one line for each, "<name>\t<SHA-256 of its bytes>\n",
                                in the list's order. The app gives this one too, so that a PDF replaced after the approval is never sent

ValueError says, in words for the terminal, why a list can't be used.
"""

import hashlib
import os
import re
import unicodedata
from collections.abc import Iterable

from lib.staffwords import PERSISTS

CHANGED = 'refused: the list of PDFs changed after it was approved. Nothing was started. Look at the batch again and start it from its page'


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Unusable(ValueError):
    """A name or path with a character that no list or table of the batch can carry."""


def invisible(text: str) -> bool:
    """Whether it has a tab, a line break or another control character. The batch's own lists separate names and paths with them, so such a name would
    be read as another file's."""
    return any(unicodedata.category(char) in ('Cc', 'Zl', 'Zp') for char in text)


def shown(text: str) -> str:
    return ''.join(f'[U+{ord(char):04X}]' if invisible(char) else char for char in text)


def usable(books: Iterable[tuple[str, str, str]]) -> None:
    """Unusable when a name, path or result name of [(name, path, result name)] can't be carried."""
    if bad := [shown(next(x for x in book if invisible(x))) for book in books if any(map(invisible, book))]:
        raise Unusable(
            f"refused: a batch can't use a file name, folder name or short name with a tab, a line break or another invisible character: "
            f'{"; ".join(bad)}. Nothing was started. To continue, rename it, then start again. {PERSISTS}'
        )


def _book(line: str, where: str) -> tuple[str, str, str]:
    """One line without its comment. White space at its ends belongs to no name, as beside the marks."""
    line = line.strip('\t ')
    if invisible(
        line.replace('\t', ' ')
    ):  # before anything is cut off: "book.pdf" and "book.pdf" with a line break after it are two files
        usable([(line, '', '')])
    name, *rest = line.split(None, 1)
    if not rest:
        raise ValueError(f'{where}: no path after the short name: {name}')
    path, bar, result = rest[0].partition('|')
    if bar:  # a tab before or after the mark is white space, like one before the path
        path, result = path.strip(), result.lstrip()
    usable([(name, path, result)])
    path, result = path.strip().strip('"'), result.strip().strip('"') or '-'
    if '/' in result:
        raise ValueError(f'{where}: the result name is a file name, not a path: {result}')
    if not os.path.isabs(path):
        path = os.path.normpath(os.path.join(os.path.dirname(where), path))
    return name, path, result


def parse(data: bytes, where: str) -> list[tuple[str, str, str]]:
    books = []
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise ValueError(f'{where}: not a text file in UTF-8') from None
    for whole in text.replace('\r\n', '\n').split('\n'):
        line, comment, _ = whole.partition('#')
        if line.strip():
            books.append(_book(line.rstrip() if comment else line, where))
    return books


def ocr_languages(path: str) -> None:
    """ValueError when a row of a batch's ocr_langs.tsv can't be read as batch_api.sh reads it: "-" stands for an empty field, because bash takes two
    tabs for one and every later field would move into the wrong column."""
    with open(path, encoding='utf-8', newline='') as file:
        rows = file.read().split('\n')
    for number, row in enumerate(rows, 1):
        if not row or row.startswith('#'):
            continue
        name, *fields = row.split('\t')
        kinds = (r'-|[\w+/-]+', r'-|1', r'-|[\d, -]+', r'-|[\d, -]+')  # OCR_LANG, REOCR, KEEP_CJK_PAGES, REOCR_PAGES
        whole = name and 1 <= len(fields) <= len(kinds) and all(re.fullmatch(k, f, re.A) for k, f in zip(kinds, fields))
        if not whole or invisible(name):
            raise ValueError(
                f'stopped: ocr_langs.tsv, line {number}: a row is <short name>, OCR_LANG, REOCR, KEEP_CJK_PAGES and REOCR_PAGES with a tab between them '
                f'and "-" for an empty one: {shown(row)}'
            )


def read(path: str, approved: str | None = None) -> list[tuple[str, str, str]]:
    with open(path, 'rb') as file:
        data = file.read()
    if approved is not None and digest(data) != approved:
        raise ValueError(CHANGED)
    return parse(data, path)


def content(path: str) -> str:
    with open(path, 'rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def fingerprint_of(names: Iterable[str], shas: Iterable[str]) -> str:
    return digest(''.join(f'{name}\t{sha}\n' for name, sha in zip(names, shas, strict=True)).encode())


def content_fingerprint(list_path: str) -> str:
    books = read(list_path)
    shas = []
    for _, path, _ in books:
        try:
            shas.append(content(path))
        except OSError:
            raise ValueError(f'no such PDF: {path}') from None
    return fingerprint_of((name for name, _, _ in books), shas)
