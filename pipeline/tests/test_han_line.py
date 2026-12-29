"""Review 19 M1 (#176 round 20): the Han-only line in review.md and "What Needs a Person" follows the language step. Not
run: a plain line that says so, with no instruction to use "Languages". Run: only runs whose word form is still
undecided, with "Languages" named; runs whose form a person decided are left out."""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import glance as G  # noqa: E402

HAN = [{'page': 3, 'mcid': 7}, {'page': 3, 'mcid': 8}, {'page': 9, 'mcid': 2}]


def wo(decided):
    return {
        'language_parts': {
            'version': 2,
            'forms': [
                {
                    'key': 'cjk|天魔',
                    'form': '天魔',
                    'group': 'cjk',
                    'tag': False,
                    'person': True,
                    **({'decided': 'untagged'} if decided else {}),
                },
                {'key': 'cjk|大悲', 'form': '大悲', 'group': 'cjk', 'tag': False, 'person': True},
            ],
            'parts': [[3, 7, 0, 1, 0], [3, 8, 0, 1, 1]],
        }
    }


def test_han_open_follows_the_language_step():
    assert G.han_open(HAN, {}) is None  # not run: no language forms
    assert G.han_open(HAN, wo(False)) == HAN  # nothing decided; a run no form holds counts too
    assert G.han_open(HAN, wo(True)) == [HAN[1], HAN[2]]  # the run whose form a person decided is left out


def test_the_lines_read_as_the_step_left_them():
    assert (
        G.han_need(1, False, md=True)
        == 'has no language tag: the language step, which names their language, was not run.'
    )
    assert (
        G.han_need(2, False, md=True)
        == 'have no language tag: the language step, which names their language, was not run.'
    )
    assert G.han_need(1, False) == 'has no language tag (the language step was not run)'
    assert G.han_need(2, False) == 'have no language tag (the language step was not run)'
    assert 'Languages' not in G.han_need(2, False) and 'Languages' not in G.han_need(1, False, md=True)
    assert (
        G.han_need(1, True, md=True)
        == 'has no language tag: choose Japanese or Chinese for it in the review page\'s "Languages" section.'
    )
    assert G.han_need(1, True) == 'needs Japanese or Chinese, in the review page\'s "Languages" section'
    assert G.han_need(2, True) == 'need Japanese or Chinese, in the review page\'s "Languages" section'


def _han_issues(ap):
    """The "What Needs a Person" items about Han-only runs, for a record with just these apply fields."""
    rec = {
        'apply': ap,
        'workorder': {},
        'verify': {},
        'sections': [
            {'title': '15. Deferred by the executor', 'anchor': '15-deferred-by-the-executor', 'level': 3, 'items': []}
        ],
    }
    return [
        x['text']
        for x in G.glance(rec, None, han_pages=[3], sections=rec['sections'])['issues']
        if 'Han characters' in x['text']
    ]


def test_what_needs_a_person_counts_only_the_open_runs():
    assert _han_issues({'han_only_runs': 5, 'han_only_open': None}) == [
        '5 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) have no language tag (the language step was not run)'
    ]
    assert _han_issues({'han_only_runs': 5, 'han_only_open': 2}) == [
        '2 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) need Japanese or Chinese, in the review page\'s "Languages" section'
    ]
    assert _han_issues({'han_only_runs': 5, 'han_only_open': 0}) == []  # every form decided: nothing asked
    assert _han_issues({'han_only_runs': 5}) == [
        '5 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) need Japanese or Chinese, in the review page\'s "Languages" section'
    ]  # a record before it
