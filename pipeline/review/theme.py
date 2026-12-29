"""review/theme.py: the app's light or dark look, as a person chose it with "Dark mode" on the Settings page.

    read(path)           'light', 'dark', or None: no choice, so every page follows the computer's own setting
    dress(page, theme)   an HTML page with the choice on its <html> (data-theme), which review/palette.css draws from

The choice is in one small file in the app's jobs folder (webapp/config.py theme_path; webapp/prefs.py writes it), read each
time a page is served: by the app (webapp/server.py) and by the review page's own server (review/server.py), which is told
where the file is by APP_THEME_FILE (config.child_env). The attribute is in the page as it is sent, so the first frame
already has the chosen colours, after a restart and at any address. A report opened from the disk has no attribute and
follows the computer.
"""

import json

THEMES = ('light', 'dark')
SCHEME = '<meta name="color-scheme" content="light dark">'


def read(path):
    """The saved choice, or None when there is none or the file can't be used (a look is never worth an error)."""
    if not path:
        return None
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    v = d.get('theme') if isinstance(d, dict) else None
    return v if isinstance(v, str) and v in THEMES else None


def dress(page, theme):
    """`page` in the chosen look; unchanged with no choice. The scheme line is narrowed too: the browser draws the page's
    canvas from it before any stylesheet is read."""
    if theme not in THEMES:
        return page
    top = page[:2000].lower()
    i = top.find('<html')
    if i >= 0:
        page = f'{page[: i + 5]} data-theme="{theme}"{page[i + 5 :]}'
    else:  # a page that leaves the tag out: it goes after the doctype, never before
        j = top.find('>') + 1 if top.lstrip().startswith('<!doctype') else 0
        page = f'{page[:j]}<html data-theme="{theme}">{page[j:]}'
    return page.replace(SCHEME, SCHEME.replace('light dark', theme), 1)
