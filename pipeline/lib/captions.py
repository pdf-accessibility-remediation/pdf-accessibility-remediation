"""captions.py: the printed caption that follows a figure in the tags, as the audit gives it to the AI (#227; checklist 8.2, WCAG 1.1.1).

The digest used to cut the text after a figure at 80 characters, so the fact that names the picture ("using a rope to scrape earth off
the pole") was often lost. A caption is now given whole, up to CAPTION_MAX; any other text after a figure stays short, because it is only
there to show the place.

    is_caption(tag, text)     tagged as a caption, or it begins as one is printed ("Figure 3.9", "Plate IV", "Map 2")
    after(figure, siblings)   {'next': …, 'later_caption': …?} from the elements that follow the figure

siblings: [{'tag', 'style', 'text', 'page'}], the elements after the figure under the same parent, in order.
"""
import re

CAPTION_MAX = 600                 # characters: the longest caption in the 19 reference books fits; a cut one says so ("cut": true)
TEXT_MAX = 80                     # text that is no caption, as before
PARTS_MAX = 2                     # further elements a caption may run on into
FIGURES_MAX = 4                   # figures in a row that one caption may follow
START = re.compile(r'^\W{0,3}(?:fig(?:ure|ures|s)?|plates?|pl|maps?|photo(?:graph)?s?|illus(?:tration)?s?|charts?|diagrams?|graphs?)\b\.?\s*'
                   r'(?:[A-Z]?\d|[IVXLC]+\b)', re.I)
_one = lambda t: re.sub(r'\s+', ' ', t or '').strip()


def is_caption(tag, text): return bool(_one(text)) and (tag == 'Caption' or bool(START.match(_one(text))))


def _whole(sibs):
    """The caption that starts at sibs[0], with the elements it runs on into: the text before ends in the middle of a sentence and the next
    one, on the same page, goes on in lowercase."""
    text, parts = _one(sibs[0]['text']), 1
    for s in sibs[1:1 + PARTS_MAX]:
        t = _one(s['text'])
        if not t or s['tag'] == 'Figure' or s['page'] != sibs[0]['page'] or START.match(t) or re.search(r'[.!?…]["”’)\]]*$', text) or not t[0].islower(): break
        text += ' ' + t; parts += 1
    return text, parts


def _entry(sibs):
    text, parts = _whole(sibs); long = len(text) > CAPTION_MAX
    return {'style': sibs[0]['style'], 'text': text[:CAPTION_MAX - 1] + '…' if long else text, **({'cut': True} if long else {}), **({'parts': parts} if parts > 1 else {})}


def after(page, siblings):
    """later_caption: only when the next element is another figure. The caption further on may belong to any of them, so it says how many
    figures stand between and never takes the place of 'next'."""
    if not siblings: return {'next': None}
    n = siblings[0]
    if n['tag'] != 'Figure' and is_caption(n['tag'], n['text']): return {'next': _entry(siblings)}
    t = _one(n['text']); out = {'next': {'style': n['style'], 'text': t if len(t) <= TEXT_MAX else t[:TEXT_MAX - 1] + '…'}}
    k = 0
    while k < len(siblings) and siblings[k]['tag'] == 'Figure': k += 1
    if 0 < k <= FIGURES_MAX and k < len(siblings) and is_caption(siblings[k]['tag'], siblings[k]['text']) and siblings[k]['page'] is not None and siblings[k]['page'] == page:
        out['later_caption'] = {**_entry(siblings[k:]), 'figures_between': k}
    return out
