"""lib/settings.py: the environment variables the pipeline reads, each through one small function.

    settings.not_off('APPLY_HYPHENS')       a step that runs unless the variable is "off"
    settings.is_one('APPLY_DRAFT')          a mode that is on only when the variable is "1"
    settings.text('APPLY_CJK_CHECKED')      its text, '' when it isn't set

- Nothing is read when this file is imported, and nothing is kept: each call reads the environment as it is then, or the
  mapping given as `environ` (an empty one too).
- "Not set" and "set to nothing" stay apart: a default stands in only for a variable that isn't set, never for ''. For a default
  in both cases, write `settings.text(NAME) or default`.
- is_one(), not_off() and not_zero() treat other values ('', 'no', 'OFF') differently, so keep the one each variable has.
- Write the name out at the call: test_review_dryrun.py reads the code to check that every variable apply.py reads is listed below.

It imports nothing from the pipeline.
"""

import os
from collections.abc import Mapping

# What a run may set and apply.py's result depends on
APPLY_OUTPUT: tuple[str, ...] = (
    'APPLY_DRAFT',
    'APPLY_CJK_CHECKED',
    'APPLY_OCR_CORRECTIONS',
    'ALLOW_PDF20',
    'LANG_FINDER_RULES',
    'APPLY_HYPHENS',
    'APPLY_SPLITWORDS',
    'APPLY_BACKMATTER',
    'APPLY_BACKMATTER_REBUILD',
    'APPLY_CONTENTS',
    'APPLY_CONTENTS_HEADS',
    'APPLY_MORE_HEADS',
    'APPLY_MORE_NUMBERS',
    'APPLY_NOTE_LINES',
    'APPLY_CHAPTER_NOTES',
    'APPLY_NOTES_REACH',
)

# The check mode of apply.py's tag-tree index, and the failures that tests ask for
APPLY_TEST_ONLY: tuple[str, ...] = (
    'APPLY_TREE_CHECK',
    'APPLY_TREE_STALE_LOG',
    'APPLY_TEST_LOSE_ENTRY',
    'APPLY_FAIL_LANG_PAGE',
    'APPLY_TEST_PIXEL_FAIL_RUN',
    'APPLY_TEST_PIXEL_FAIL_PAGE',
    'APPLY_TEST_CUT_FAIL',
    'APPLY_TEST_TEXT_FAIL_RUN',
    'APPLY_TEST_PAIR_FAIL',
    'APPLY_TEST_HYPHEN_FAIL_PAGE',
    'APPLY_TEST_PAIR_WITH_LANG',
)

# Every variable a trial run of apply.py depends on, in the order its saved key lists them
DRYRUN_ENV: tuple[str, ...] = APPLY_OUTPUT + APPLY_TEST_ONLY


def get(name: str, default: str | None = None, environ: Mapping[str, str] | None = None) -> str | None:
    """The variable as it stands: '' when it is set to nothing, `default` only when it isn't set."""
    return (os.environ if environ is None else environ).get(name, default)


def text(name: str, default: str = '', environ: Mapping[str, str] | None = None) -> str:
    """get() for a caller that needs text. A variable set to '' gives '', not `default`."""
    value = get(name, default, environ)
    return default if value is None else value


def is_one(name: str, environ: Mapping[str, str] | None = None) -> bool:
    """On only when it is exactly "1"."""
    return get(name, '', environ) == '1'


def not_off(name: str, environ: Mapping[str, str] | None = None) -> bool:
    """On unless it is exactly "off"."""
    return get(name, '', environ) != 'off'


def not_zero(name: str, environ: Mapping[str, str] | None = None) -> bool:
    """On unless it is exactly "0"."""
    return get(name, '', environ) != '0'


def numbers(name: str, environ: Mapping[str, str] | None = None) -> list[int]:
    """The whole numbers of a list with commas ("3, 7"), in its order, repeats kept; any other part is left out."""
    return [int(x) for x in text(name, '', environ).split(',') if x.strip().isdigit()]


def api_key(environ: Mapping[str, str] | None = None) -> str:
    """The OpenRouter key without the spaces around it, or ''. Never print, log or save it."""
    return (get('OPENROUTER_API_KEY', '', environ) or '').strip()
