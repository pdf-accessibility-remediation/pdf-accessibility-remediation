"""lib/booklist.py: a batch's list of PDFs, read the same way by batch_api.sh, which runs them, and by the app, which shows them first.

    <short name> <path/to/file.pdf> [| <result name>.pdf]      one PDF on each line; # starts a comment

    parse(data, where)      [(name, path, result name or '-')] from the file's bytes; a relative path counts from the folder of `where`
    digest(data)            the list's fingerprint: the app gives it to batch_api.sh with the list that a person approved
    read(path, approved)    parse() of the file, refused when it isn't the approved one. The bytes that are checked are the ones that are read

ValueError says, in words for the terminal, why a list can't be used.
"""

import hashlib
import os

CHANGED = 'the list of PDFs changed after it was approved: nothing was started. Look at the batch again and start it from its page'


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse(data: bytes, where: str) -> list[tuple[str, str, str]]:
    books = []
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise ValueError(f'{where}: not a text file in UTF-8') from None
    for line in text.replace('\r\n', '\n').split('\n'):
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        name, *rest = line.split(None, 1)
        if not rest:
            raise ValueError(f'{where}: no path after the short name: {name}')
        path, _, result = rest[0].partition('|')
        path, result = path.strip().strip('"'), result.strip().strip('"') or '-'
        if '/' in result:
            raise ValueError(f'{where}: the result name is a file name, not a path: {result}')
        if not os.path.isabs(path):
            path = os.path.normpath(os.path.join(os.path.dirname(where), path))
        books.append((name, path, result))
    return books


def read(path: str, approved: str | None = None) -> list[tuple[str, str, str]]:
    with open(path, 'rb') as file:
        data = file.read()
    if approved is not None and digest(data) != approved:
        raise ValueError(CHANGED)
    return parse(data, path)
