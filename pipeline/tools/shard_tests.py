"""shard_tests.py: the unit test files of one part of the suite, for CI, which runs the suite in parts at the same time.

    python3 tools/shard_tests.py 1/2          the files of part 1 of 2, one per line, relative to pipeline/

The parts are worked out from the files in tests/ each time, so a new test file is in exactly one part without being named
anywhere. SECONDS only balances the parts: a file that isn't in it counts as OTHER seconds. The longest files come first, so that
none of them is left for the end (tools/repotests.sh keeps this order). No AI request, no cost."""

import glob, os, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
OTHER = 6  # seconds: the average of the files not named here
# Seconds per file in CI on one worker (the average of Python 3.13 and 3.14, 2026-12-26), from 20 seconds on.
SECONDS = {
    'ai_retry': 331,
    'add_word_form': 244,
    'handedit': 145,
    'ocr_choices': 138,
    'backmatter': 121,
    'ocr_correction_start': 112,
    'notelines': 108,
    'chapter_notes': 100,
    'contents_lines': 95,
    'handedit_ocr': 92,
    'ocr_approval_evidence': 83,
    'ocr_approval_text': 77,
    'cjk_page_readings': 71,
    'old_spoken_text': 66,
    'latefig': 63,
    'ocr_lang_suggest': 59,
    'ocr_lost_evidence': 59,
    'ocr_older_approvals': 59,
    'ocr_hidden_font': 51,
    'synthetic': 47,
    'hanreading': 45,
    'costs': 43,
    'ocr_corrections': 42,
    'language_parts': 41,
    'pagereads': 40,
    'approvals': 37,
    'ocrwords': 37,
    'webapp_home': 37,
    'ocr_partial_approval': 34,
    'webapp_held': 33,
    'headgroups': 32,
    'contrast': 31,
    'idle_ids_and_claims': 31,
    'language_phrases': 31,
    'ruleheads': 31,
    'ocr_word_pieces': 30,
    'review_problems': 30,
    'webapp_panel': 30,
    'ocr_missing': 29,
    'replay_passages': 29,
    'ocrcheck': 28,
    'ocr_partial_pages': 27,
    'ocr_reading_gone': 26,
    'replay_forms': 26,
    'review_languages': 25,
    'carryover': 24,
    'language_parallel': 24,
    'band_release': 23,
    'dropcaps': 23,
    'heading_filter': 23,
    'hiddenlines': 23,
    'one_item_lists': 23,
    'review_dryrun': 23,
    'audit_rows': 22,
    'ocr_correction_reset': 22,
    'ocr_words_since': 22,
    'support': 22,
    'table_kids': 22,
    'contents_in_lists': 21,
    'hecheck': 21,
    'check_gaps': 20,
    'structrows': 20,
}


def seconds(path):
    return SECONDS.get(os.path.basename(path)[len('test_') : -len('.py')], OTHER)


def files(root=HERE):
    return sorted(os.path.relpath(p, root) for p in glob.glob(os.path.join(root, 'tests', 'test_*.py')))


def shards(paths, n):
    """The files in n parts of about the same time: the longest first, each to the part with the least so far."""
    parts = [[] for _ in range(n)]
    total = [0] * n
    for p in sorted(paths, key=lambda p: (-seconds(p), p)):
        k = total.index(min(total))
        parts[k].append(p)
        total[k] += seconds(p)
    return parts


def main(argv):
    try:
        k, n = map(int, argv[0].split('/'))
        ok = len(argv) == 1 and 1 <= k <= n
    except (IndexError, ValueError):
        ok = False
    if not ok:
        sys.exit('usage: shard_tests.py <part>/<parts>, for example 1/2')
    part = shards(files(), n)[k - 1]
    if not part:
        sys.exit(f'part {k} of {n} has no test file')
    print('\n'.join(part))


if __name__ == '__main__':
    main(sys.argv[1:])
