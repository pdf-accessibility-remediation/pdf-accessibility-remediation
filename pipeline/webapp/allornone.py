"""webapp/allornone.py: a change of several of the app's own files that happens whole or not at all, also when the disk is full (webapp/trash.py: an
item goes to the Trash together with its entry in the log, its cost and the batch's records).

    kept(*paths)        what is inside may write these files; when it fails, each is as it was
    write_text(path, text), write_json(path, data)      a whole new file in the old one's place, or an error and the old one
"""

import contextlib
import json
import os
import secrets
import shutil
from collections.abc import Iterator
from typing import Any


def _second_name(path: str, name: str) -> str | None:
    """The file under a second name beside it; None when there is no file."""
    if not os.path.lexists(path):
        return None
    try:
        os.link(path, name)
    except OSError:  # a disk without hard links
        shutil.copy2(path, name)
    return name


@contextlib.contextmanager
def kept(*paths: str) -> Iterator[None]:
    """Every writer of these files puts a whole new one in the old one's place, so a second name keeps the old one, and giving it its own name back
    needs no room on the disk. Hold the locks of the files: what someone else writes meanwhile would be undone too."""
    tag = f'.before-{os.getpid()}-{secrets.token_hex(3)}'
    names: dict[str, str | None] = {}
    try:
        for path in paths:
            names[path] = _second_name(path, path + tag)
        yield
    except BaseException:
        for path, name in names.items():
            with contextlib.suppress(OSError):
                if name is None:
                    os.remove(path)
                else:
                    os.replace(name, path)
        raise
    finally:
        for name in names.values():
            if name is not None:
                with contextlib.suppress(OSError):
                    os.remove(name)


def write_json(path: str, data: Any) -> None:
    write_text(path, json.dumps(data, indent=1, ensure_ascii=False))


def write_text(path: str, text: str) -> None:
    """The file is closed before it takes the old one's place: a full disk can show only then. Bytes that weren't UTF-8 when the text was read
    (surrogateescape) are written as they were."""
    tmp = f'{path}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8', errors='surrogateescape', newline='') as file:
            file.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
