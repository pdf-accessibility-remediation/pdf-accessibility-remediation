"""The numbered sheets of OCR word crops that the work-order call gets (audit.py writes them): columns of crops, each with its number to the left."""
import os
from collections.abc import Sequence
from typing import Any, NamedTuple

from PIL import Image, ImageDraw

FOLDER = 'ocr_words'


class Size(NamedTuple):
    """In pixels: a sheet's width and height, and the width of one column."""
    width: int
    height: int
    column: int


def _columns(crops: dict[int, Image.Image], ids: Sequence[int], size: Size) -> list[list[tuple[int, int, int, int]]]:
    """The place of each crop: a list for each sheet, with (id, x, y, height of its row)."""
    sheets, x, y = [], 0, 0
    for i in ids:
        h = max(crops[i].height, 30) + 10
        if sheets and y + h > size.height:                         # next column, or a new sheet
            x, y = x + size.column, 0
        if not sheets or x >= size.width:
            sheets.append([])
            x = y = 0
        sheets[-1].append((i, x, y, h))
        y += h
    return sheets


def draw(crops: dict[int, Image.Image], ids: Sequence[int], out: str, font: Any, size: Size, before: int = 0) -> list[dict[str, Any]]:
    """Writes the crops of ids as out/ocr_words/sheet_NN.png, numbered on from `before` sheets -> [{'image', 'ids', 'cells'}]. ids: the first and
    the last id of the sheet; cells: id -> [x, y, w, h] of its crop there, for the review page (never sent to the model)."""
    done = []
    for number, rows in enumerate(_columns(crops, ids, size), before + 1):
        sheet = Image.new('L', (size.width, size.height), 255)
        pen = ImageDraw.Draw(sheet)
        cells = {}
        for i, x, y, h in rows:
            pen.text((x + 4, y + (h - 24) // 2), str(i), fill=0, font=font)
            sheet.paste(crops[i], (x + 66, y + 5))
            pen.line((x, y + h - 1, x + size.column - 10, y + h - 1), fill=200)
            cells[str(i)] = [x + 60, y, size.column - 70, h - 1]
        name = f'{FOLDER}/sheet_{number:02d}.png'
        sheet.save(os.path.join(out, name), optimize=True)
        done.append({'image': name, 'ids': [rows[0][0], rows[-1][0]], 'cells': cells})
    return done
