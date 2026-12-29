"""pagefig.py: is a page with no tags a drawing, which may be wrapped whole as one Figure (a full-page map, plate or
cover), or a page of real text? (#223 (Report page: make the page cleaner and easier to read), A2; review 02 M1, L4)

One test, read by audit.py (which pages the AI is asked to describe, `page_figures`) and by apply.py (fix_page_figures,
which wraps them, and the leftover-text step, which leaves them to it): every visible character on the page lies inside the
box of an image or of a painted path, with SLACK points to spare (as untagged_rule's `in_figure` test allows). A painted
path whose box covers more than half the page is not counted as a drawing (a page background, a frame around the text
block): text inside it is still text. Images count whatever their size.

Whatever text still passes is read only through the Figure's alt text; review.md lists each such page with its count
(review 02 D2).

    out, printed = pagefig.text_outside(page)       # a pdfplumber page: the characters outside, and every visible one
"""

SLACK = 2.0
FRAME = 0.5  # a painted path covering more than this share of the page is not a drawing


def boxes(page):
    """(x0, top, x1, bottom) of each image, and of each painted path no larger than FRAME of the page."""
    area = float(page.width) * float(page.height)
    out = [(float(o['x0']), float(o['top']), float(o['x1']), float(o['bottom'])) for o in page.images]
    for o in page.rects + page.lines + page.curves:
        b = (float(o['x0']), float(o['top']), float(o['x1']), float(o['bottom']))
        if (b[2] - b[0]) * (b[3] - b[1]) <= FRAME * area:
            out.append(b)
    return out


def text_outside(page):
    """(the visible characters lying outside every drawing box, every visible character) of a pdfplumber page."""
    bx = boxes(page)
    printed = [c for c in page.chars if (c.get('text') or '').strip()]

    def inside(c):
        return any(
            b[0] - SLACK <= c['x0']
            and c['x1'] <= b[2] + SLACK
            and b[1] - SLACK <= c['top']
            and c['bottom'] <= b[3] + SLACK
            for b in bx
        )

    return [c for c in printed if not inside(c)], printed
