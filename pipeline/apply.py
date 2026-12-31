"""apply.py — the executor.  No model calls, no decisions of its own.

    python apply.py ORIGINAL.pdf WORKORDER.json OUT.pdf

Reads the original PDF and a work order (the decisions), applies every decision with
pikepdf in ONE pass, and writes OUT.pdf plus OUT.log.json. The original is opened
read-only and never saved over. Element references in the work order are object numbers
in the ORIGINAL file ("1234 0"), which stay valid because everything happens in memory
before a single save.

Safety: every operation is guarded. An operation that fails, or whose target does not
look the way the work order assumes, is skipped and logged under "rejected" — it never
stops the run and never half-applies.

This file is the order of the steps and the save. The steps stand in lib/apply_*.py, each with the run
(lib/apply_run.py) as its first argument: whatever one book changes is kept on the run.

APPLY_DRAFT=1 (set by the review page's Build a draft PDF, review/core.py draft_pdf): the output also gets a
/RemediationDraft entry in its document information, which says it is not final. Screen readers never read it (the
title and the tags are the same as without it); Acrobat shows it under Properties > Custom. The same mark is in the
XMP metadata (pdfx:RemediationDraft), so a copy saved by a program that drops one of the two is still known as a draft
(lib/support.py draft()). A finished PDF has neither.
"""

import io, json, os, sys
from collections.abc import Callable
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plumb_fix  # noqa: F401  first: it patches pdfplumber
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)
from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them
from lib import (
    apply_artifacts,
    apply_back,
    apply_backmatter,
    apply_captions,
    apply_contents,
    apply_figures,
    apply_finish,
    apply_fonts,
    apply_forms,
    apply_headings,
    apply_hiding,
    apply_index,
    apply_joinspace,
    apply_langpass,
    apply_language,
    apply_links,
    apply_lists,
    apply_moves,
    apply_notes,
    apply_ocr,
    apply_ocrwords,
    apply_outline,
    apply_parts,
    apply_paths,
    apply_run,
    apply_scanhyphens,
    apply_scantables,
    apply_speech,
    apply_spoken,
    apply_tables,
    apply_text,
    apply_tree,
    apply_untagged,
    apply_wholelines,
    captionlevels,
    headlist,
    hiddenlines,
    settings,
)
from lib.apply_tree import S, all_elems, is_elem, kids, mapped, same
import fontTools.cffLib, fontTools.ttLib, fontTools.fontBuilder  # noqa: F401  required: reads font programs (no silent skip)


# ================================================================== the run, and what each module's steps start from
# The arguments and the work order checked, the PDF open, the tag tree repaired and indexed
run = apply_run.start(sys.argv[1:])
# what the two lowest modules need from ones above them
run.provide(pages_of=run.bind(apply_text.pages_of), run_text_now=run.bind(apply_ocr.run_text_now))
apply_tree.setup(run)
# in this order: the log lists their entries so
for module in (
    apply_forms,
    apply_text,
    apply_parts,
    apply_wholelines,
    apply_tables,
    apply_figures,
    apply_headings,
    apply_speech,
    apply_language,
    apply_links,
    apply_lists,
    apply_moves,
    apply_artifacts,
    apply_outline,
    apply_ocr,
    apply_fonts,
    apply_spoken,
    apply_back,
    apply_notes,
    apply_joinspace,
    apply_captions,
):
    module.setup(run)

wo, log = run.wo, run.log


def failed(op: str, e: Exception) -> None:
    log['failed'].append({'op': op, 'error': f'{type(e).__name__}: {e}'[:300]})


def attempt(op: str, step: Callable[..., Any], *args: Any) -> bool:
    """Runs a step. What it raises is logged as a failure of `op`, and the run goes on. Whether it raised nothing. A step that left its change half made
    ends the run."""
    try:
        step(run, *args)
    except hiddenlines.HalfWritten as e:
        # the open PDF holds a change that is not whole or failed its check: nothing may be published from it
        sys.exit(f'apply.py stopped, and no PDF was written: {e}')
    except Exception as e:
        failed(op, e)
        return False
    return True


def trial_stop(mode: str) -> None:
    """#220: the trial run's stop (TRIAL == mode): the log written as at the end (the moves and the language entry are
    final here: nothing after this point writes them), no PDF, exit 0. In check mode (APPLY_TREE_CHECK=1, the tests) the
    later steps still run, each checked as before, then a save into memory that is thrown away; the log on disk stays the
    one written here."""
    if run.TRIAL != mode:
        return
    log['trial'] = mode
    with open(run.OUT + '.log.json', 'w') as lf_:
        json.dump({**log, 'applied': dict(log['applied'])}, lf_, ensure_ascii=False, indent=1)
    if not run.TREE_CHECK:
        print(f"trial ({mode}): stopped once the review page's result was final; no PDF written", flush=True)
        sys.exit(0)
    print(f'trial ({mode}): log written; check mode runs the later steps (no PDF written)', flush=True)


def mark_draft() -> None:
    """APPLY_DRAFT=1: the two marks that say the PDF is not final."""
    run.pdf.docinfo['/RemediationDraft'] = (
        'Not final: built during review, not verified, no review record. Finish makes the real result.'
    )
    try:
        with run.pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
            meta['{http://ns.adobe.com/pdfx/1.3/}RemediationDraft'] = 'Not final'
    except Exception as e:
        failed('draft_mark', e)  # the entry above still says it


def nothing_about_languages() -> bool:
    """Whether the language step tagged, refused and converted nothing (fix_lang_values, M4 of 08), and didn't fail."""
    said = (
        'spans',
        'refused',
        'existing_removed',
        'existing_kept',
        'names_converted',
        'names_not_converted',
        'restored_pages',
        'explicit_overridden',
        'fallback',
    )
    return not any(run.LANG.get(k) for k in said) and not any(
        f['op'].startswith('fix_language_parts') for f in log['failed']
    )


# ================================================================== the work order's steps, in a fixed order
STEPS = [
    ('leftover_text', apply_untagged.op_leftover_text),
    ('artifacts', apply_hiding.op_artifacts),
    ('offpage', apply_untagged.fix_offpage_text),
    ('document', apply_finish.op_document),
    ('adopt_orphans', apply_untagged.op_adopt_orphans),
    ('rolemap', apply_headings.op_rolemap),
    ('merges', apply_headings.op_merges),
    ('unhidden_heads', apply_headings.op_unhidden_heads),
    ('join', apply_headings.op_join),
    ('ocr_corrections', apply_ocr.op_ocr_corrections),
    ('actual_text', apply_speech.op_actual_text),
    ('page_readings', apply_ocr.op_page_readings),
    ('ocr_words', apply_ocrwords.op_ocr_words),
    ('tables_from_scans', apply_scantables.op_tables_from_scans),
    ('text_pages', apply_artifacts.op_text_pages),
    ('rolemap', apply_headings.op_rolemap_standard),
    ('retype', apply_headings.op_retype),
    ('heading_groups', apply_headings.op_heading_groups),
    ('missed_h1', apply_headings.op_missed_h1),
    ('list_rule', apply_lists.op_list_rule),
    ('flatten', apply_lists.op_flatten),
    ('tables', apply_tables.op_tables),
    ('alt', apply_figures.op_alt),
    ('move_to_document_start', apply_moves.op_move_to_document_start),
    ('captions', apply_figures.op_captions),
    ('lists', apply_lists.op_lists),
    ('toc', apply_lists.op_toc),
    ('notes', apply_lists.op_notes),
    ('drop_caps', apply_headings.op_drop_caps),
    ('link_text', apply_links.op_link_text),
    ('language', apply_language.op_language),
    ('hyphens', apply_spoken.op_hyphens),
    ('split_words', apply_spoken.op_split_words),
    ('links', apply_links.op_links),
    ('spoken_words', apply_spoken.op_spoken_words),
    ('join_spaces', apply_joinspace.op_join_spaces),
    ('move_section', apply_moves.op_move_section),
    ('move_text', apply_moves.op_move_text),
    ('fix_figure_order', apply_moves.op_fix_figure_order),
    ('toc', apply_lists.op_toc_finalize),
    ('remove_empty_containers', apply_finish.op_remove_empty_containers),
]
# mechanical: run whether or not the work order asks (#176: hyphens; #210: a person's corrections, from APPLY_OCR_CORRECTIONS)
ALWAYS = {
    'leftover_text',
    'offpage',
    'unhidden_heads',
    'missed_h1',
    'list_rule',
    'drop_caps',
    'link_text',
    'language',
    'hyphens',
    'spoken_words',
    'join_spaces',
    'split_words',
    'ocr_corrections',
    'move_text',
}
# runs unless the work order turns it off for this book (false)
ON_UNLESS_FALSE = {'fix_figure_order'}


def wanted(key: str) -> bool:
    """Whether the step runs for this book."""
    if key in ALWAYS or (key in ON_UNLESS_FALSE and wo.get(key) is not False):
        return True
    if key in wo and wo[key] not in (None, False):
        return True
    return key == 'artifacts' and wo.get(key) is None and bool(run.PROVEN.get('numbers') or run.PROVEN.get('ask'))


wo.setdefault('links', {})  # links are always tied to their text and described
if wo.get('ocr_places'):
    wo.setdefault('ocr_words', [])  # one step writes the readings of forms and of single places
if run.RESTORED_PAGES and (_rtp := apply_artifacts.restored_text_pages(run)):
    wo['text_pages'] = [*(wo.get('text_pages') or []), *_rtp]
# as audit.py read them: a step may hide a picture before op_list_rule asks
run.PICTURE_PAGES = {run.eff_pg.get(el.objgen) for el, _ in all_elems(run) if mapped(run, S(el)) == 'Figure'} - {None}
# before any step changes a type (settle_tables, drop_figure_speech)
apply_tables.tables_as_they_were(run)
apply_figures.figures_as_they_were(run)
attempt('captions_as_they_were', apply_captions.captions_as_they_were)
if not attempt('links_as_they_were', apply_links.links_as_they_were):
    run.ALT_GOES.clear()
attempt('fix_root', apply_finish.fix_root)
attempt('fix_flags', apply_finish.fix_flags)
attempt('prove_numbers', apply_artifacts.prove_numbers)
if wo.get('fix_figure_order') is False:
    log['figure_order_off'] = True

for key, step in STEPS:
    if wanted(key):
        before = {e.objgen for e, _ in all_elems(run)} if key == 'artifacts' else None
        only_numbers = key == 'artifacts' and wo.get(key) is None
        attempt(key, step, {} if only_numbers else wo.get(key))
        if only_numbers:
            run.HEADS_AT.clear()  # #227: only page numbers were asked for: nothing else changes
        if before is not None:
            run.HIDDEN_GONE.update(before - {e.objgen for e, _ in all_elems(run)})  # 137b: tags hiding removed
    if key == 'fix_figure_order':
        attempt('move_text', apply_moves._check_text_moves)
        trial_stop('moves')

# ================================================================== what every book gets, whatever the work order says
attempt('fix_page_figures', apply_figures.fix_page_figures)
attempt('fix_notes', apply_lists.fix_notes)
attempt('fix_empty_tags', apply_finish.fix_empty_tags)
# what the role map says of a standard tag is carried out before anything reads the finished headings: their levels, the bookmarks
attempt('fix_rolemap_cycles', apply_finish.fix_rolemap_cycles)
attempt('fix_standard_remaps', apply_finish.fix_standard_remaps)
attempt('settle_caption_levels', apply_headings.settle_caption_levels)
attempt('fix_outline', apply_outline.fix_outline)
attempt('fix_paths', apply_paths.fix_paths)
# #227: before the language step splits marked content too
attempt('drop_late_figure_speech', apply_figures.drop_late_figure_speech)
# #227: the last step before the language step writes: which of the links' alt texts go is final from here. What it didn't get to
# goes by the first answer, as every step before did
attempt('settle_link_alts', apply_links.settle_link_alts)
# after every step that reads text by MCID from PL (the source): review 02, Notes
attempt('fix_language_parts', apply_langpass.fix_language_parts)
# the missing spaces of joined headings: before spoken_finish, which says where each heading's words are now
attempt('join_spaces', apply_joinspace.settle_join_spaces)
# #180: narrowed items whose groups were not all written keep their whole spoken text
attempt('spoken_finish', apply_spoken.spoken_finish)
# veraPDF rules the executor fixes by itself
attempt('fix_th_scope', apply_tables.fix_th_scope)
attempt('fix_lang_values', apply_language.fix_lang_values)
if nothing_about_languages():
    log.pop('language_parts')
trial_stop('lang')
# #227: before the back matter, so that its step finds the contents pages' tags as they stay
attempt('fix_contents', apply_contents.fix_contents)
# #227: right after the entries it reads, and before the steps that look for headings
attempt('fix_contents_heads', apply_contents.fix_contents_heads)
# #227: a person's choices for the headings that the rules made
attempt('rule_headings', apply_back.fix_rule_headings)
# #227: after the contents pages, which it leaves out, and before the bibliography and the index
attempt('fix_note_lines', apply_notes.fix_note_lines)
# #209: after every Span is written (review 02 H1), before the tag-tree index is rebuilt
attempt('fix_backmatter', apply_backmatter.fix_backmatter)
# #227: after the last step that changes a tag's type, and the last that reads or changes lists
attempt('fix_table_kids', apply_finish.fix_table_kids)
attempt('fix_list_kids', apply_finish.fix_list_kids)
attempt('restore_hidden_lines', apply_finish.restore_hidden_lines)
# before the bookmarks and the index: a Span more in the tag tree
attempt('join_spaces', apply_joinspace.spaces_of_late_labels)
# after the last step that moves or retypes a tag, and before the captions' levels and the index are settled
attempt('decorative_captions', apply_captions.demote_captions)
attempt('settle_caption_levels', apply_headings.settle_caption_levels)
attempt('finish_outline', apply_outline.finish_outline)
attempt('drop_link_alts', apply_links.drop_link_alts)
attempt('name_links', apply_links.name_links)
attempt('name_contents_links', apply_links.name_contents_links)
attempt('drop_late_end_nuls', apply_finish.drop_late_end_nuls)
# #220: what the check compared, for the tests and regression.py (stderr, check mode only)
if run.TREE_CHECK and run.BM_KEPT:
    kept = ', '.join(f'{k} {v}' for k, v in sorted(run.BM_KEPT.items()))
    print('tree check: back-matter kept answers compared: ' + kept, file=sys.stderr, flush=True)
attempt('fix_parenttree', apply_index.fix_parenttree)
attempt('fix_index', apply_index.fix_index)
# after the index is rebuilt: an entry that named a tag no longer there is empty by now
attempt('fix_form_keys', apply_index.fix_form_keys)
attempt('fix_ocr_fonts', apply_fonts.fix_ocr_fonts)
attempt('fix_tabs', apply_index.fix_tabs)
attempt('fix_font_maps', apply_fonts.fix_font_maps)
# the last step that writes a page's content: it reads the pages as every other step left them
attempt('scan_hyphens', apply_scanhyphens.mark_scan_hyphens)
left = [S(k) for k in kids(run, run.st) if is_elem(run, k) and not same(k, run.DOC)]
if left:
    log['deferred'].append({'what': 'elements still outside the Document', 'count': len(left)})
if settings.is_one('APPLY_DRAFT'):
    mark_draft()

# ================================================================== the save
if run.TRIAL:  # check mode only (production stopped at trial_stop): the save runs, into memory
    run.pdf.save(io.BytesIO())
    print(
        f'trial ({run.TRIAL}): check mode ran the later steps and the save; the log is the one written at the stop',
        flush=True,
    )
    sys.exit(0)
attempt('decorative_captions', apply_captions.settle_captions)
try:
    log[headlist.KEY] = apply_back.heading_list(run)
except Exception as e:
    failed('heading_list', e)
try:
    if changed_later := apply_headings.other_types(run):
        log[captionlevels.OTHER_TYPES] = changed_later
except Exception as e:
    failed('other_types', e)
attempt('join_spaces', apply_joinspace.drop_handled)
# #220: /ID's second part from the file's content, not the clock: the same input gives the same bytes
run.pdf.save(run.OUT, deterministic_id=True)
log['applied'] = dict(log['applied'])
json.dump(log, open(run.OUT + '.log.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps(log['applied'], indent=1, ensure_ascii=False))
print(
    'rejected:',
    len(log['rejected']),
    '| failed:',
    len(log['failed']),
    '| deferred:',
    [d.get('what') for d in log['deferred']][:6],
)
