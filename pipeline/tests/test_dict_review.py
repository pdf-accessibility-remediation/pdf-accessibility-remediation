"""Integration tests for #162: fail-closed dictionary_rule schema (H3, M4), langtrial skip (H5),
report.py Han-reading gate & no per-form dictionary bullets (H2, L1), glance.py 0-AI-form gate (H3),
review/core.py + sessions.py Review again round-trip (H3, M4), Decline rule copy (H4), and spend/costs (M1, L1)."""

import copy
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from lib import costs, glance, langfilter, langreq, langtrial, workorder_check
from review import core, sessions
from webapp import spend


def _make_dict_lp(confirmed=False, declined=False, overrides=0, extra_ai_forms=None):
    """Build a synthetic language_parts dict with rule='dictionary' forms + optional AI forms."""
    fs = [
        {
            'key': 'single|aloha',
            'form': 'aloha',
            'group': 'single',
            'class': ['marked'],
            'lang': 'haw',
            'confidence': 'high',
            'why': 'language',
            'rule': langfilter.RULE,
            'tag': bool(confirmed and not declined),
            'places': 2,
        },
        {
            'key': 'single|mahalo',
            'form': 'mahalo',
            'group': 'single',
            'class': ['marked'],
            'lang': 'haw',
            'confidence': 'high',
            'why': 'language',
            'rule': langfilter.RULE,
            'tag': bool(confirmed and not declined),
            'places': 1,
        },
    ]
    parts = [
        [1, 0, 0, 4, 0],
        [2, 0, 0, 4, 0],
        [1, 1, 0, 5, 1],
    ]
    for i, af in enumerate(extra_ai_forms or [], start=len(fs)):
        fs.append(af)
        parts.append([3, i, 0, 3, i])
    dr = {
        'lang': 'haw',
        'scope': 'entries',
        'confirmed': confirmed,
        'declined': declined,
        'forms': 2,
        'places': 3,
        'overrides': overrides,
    }
    return {'version': 2, 'forms': fs, 'parts': parts, 'dictionary_rule': dr}


# ------------------------------------------------------------------ H3: fail-closed langreq + glance + review/core


def test_langreq_fail_closed_for_unconfirmed_dictionary_rule():
    """H3: to_rows keeps tag: False on unconfirmed dictionary forms; expand() refuses them until confirmed."""
    fs = [
        {
            'id': 0,
            'form': 'aloha',
            'group': 'single',
            'class': ['marked'],
            'places': [{'page': 1, 'mcid': 0, 'first': 0, 'last': 4}],
        },
    ]
    dec = {0: {'lang': 'haw', 'confidence': 'high', 'why': 'language', 'rule': langfilter.RULE}}
    dr = {'lang': 'haw', 'scope': 'entries', 'confirmed': False, 'declined': False, 'forms': 1, 'places': 1}
    lp = langreq.to_rows(fs, dec, dict_rule=dr)
    assert lp['forms'][0]['tag'] is False
    assert lp['dictionary_rule']['confirmed'] is False
    assert langreq.to_decide(lp['forms']) == []
    # Fail closed even if someone mutated tag=True without confirming dictionary_rule
    tampered = copy.deepcopy(lp)
    tampered['forms'][0]['tag'] = True
    assert langreq.expand(tampered) == []

    # Confirmed: expands cleanly
    confirmed = copy.deepcopy(lp)
    confirmed['dictionary_rule']['confirmed'] = True
    confirmed['forms'][0]['tag'] = True
    exp = langreq.expand(confirmed)
    assert len(exp) == 1 and exp[0]['lang'] == 'haw'

    # Declined: stays empty even if confirmed were flipped
    declined = copy.deepcopy(confirmed)
    declined['dictionary_rule']['declined'] = True
    assert langreq.expand(declined) == []


def test_glance_zero_ai_form_dictionary_fails_closed():
    """H3: a 0-AI-form dictionary book (like DR-42) does NOT shortcut to Not Applicable;
    it stays Not Reviewed until confirmed or declined."""
    lp_unconf = _make_dict_lp(confirmed=False)
    rec = {
        'workorder': {'language_parts': lp_unconf},
        'apply': {'language_parts': {'applied': 0}},
        'language_review': {},
        'language_status': {'state': 'decided'},
    }
    ok, txt = glance._language_line(rec)
    assert ok is False and txt.startswith('Not Reviewed') and 'Dictionary Language Rule' in txt

    # Confirmed dictionary rule -> Approved
    lp_conf = _make_dict_lp(confirmed=True)
    lp_conf['dictionary_rule'].update(by='Pat', date='2026-12-05')
    rec_c = {
        'workorder': {'language_parts': lp_conf},
        'apply': {'language_parts': {'applied': 3}},
        'language_review': {
            'reviewer': 'Pat',
            'date': '2026-12-05',
            'not_reviewed': 0,
            'dictionary_rule': {'confirmed': True, 'declined': False, 'by': 'Pat', 'date': '2026-12-05'},
        },
        'language_status': {'state': 'decided'},
    }
    ok_c, txt_c = glance._language_line(rec_c)
    assert ok_c is True and txt_c.startswith('Approved')

    # Declined dictionary rule -> Approved
    lp_dec = _make_dict_lp(confirmed=False, declined=True)
    lp_dec['dictionary_rule'].update(by='Pat', date='2026-12-05')
    rec_d = {
        'workorder': {'language_parts': lp_dec},
        'apply': {'language_parts': {'applied': 0}},
        'language_review': {
            'reviewer': 'Pat',
            'date': '2026-12-05',
            'not_reviewed': 0,
            'dictionary_rule': {'confirmed': False, 'declined': True, 'by': 'Pat', 'date': '2026-12-05'},
        },
        'language_status': {'state': 'decided'},
    }
    ok_d, txt_d = glance._language_line(rec_d)
    assert ok_d is True and txt_d.startswith('Approved')


def test_review_core_zero_ai_forms_apply_and_finish(tmp_path):
    """H3: core.unreviewed() flags unconfirmed dictionary_rule; apply_dictionary_rule() sets tag/overrides;
    core.finish() writes review['language'] even when LANG_KIND items are empty."""
    ai_wo = {'document': {'title': 'Synthetic Dict', 'lang': 'en'}, 'language_parts': _make_dict_lp(confirmed=False)}
    items = []
    assert 'dictionary_rule' in core.unreviewed(items, {}, dict_state=None, ai_wo=ai_wo)
    assert 'dictionary_rule' not in core.unreviewed(
        items, {}, dict_state={'lang': 'haw', 'confirmed': True, 'declined': False, 'overrides': {}}, ai_wo=ai_wo
    )

    wo = copy.deepcopy(ai_wo)
    core.apply_dictionary_rule(
        wo,
        {'lang': 'haw', 'confirmed': True, 'declined': False, 'overrides': {'single|mahalo': {'action': 'untag'}}},
        reviewer='Pat',
        date='2026-12-05',
    )
    assert wo['language_parts']['dictionary_rule']['confirmed'] is True
    assert wo['language_parts']['dictionary_rule']['overrides'] == 1
    assert wo['language_parts']['forms'][0]['tag'] is True
    assert wo['language_parts']['forms'][1]['tag'] is False
    assert wo['language_parts']['forms'][1]['dict_override'] is True

    # core.finish() writes review['language'] even with 0 LANG_KIND rows
    audit = tmp_path / '_audit'
    audit.mkdir()
    (audit / 'digest.json').write_text(
        json.dumps(
            {
                'source': {'pages': 3, 'title': 'Synthetic Dict', 'lang': 'en'},
                'elements': [],
                'figures': [],
                'tables': [],
                'styles': {},
            }
        ),
        encoding='utf-8',
    )
    res = core.finish(
        str(tmp_path), ai_wo, wo, 'Pat', '2026-12-05', 'page', decisions={}, items=[], gap_default='synthetic'
    )
    assert 'language' in res
    assert res['language']['dictionary_rule']['status'] == 'confirmed'
    assert res['language']['dictionary_rule']['overrides'] == 1


# ------------------------------------------------------------------ H5: langtrial skips non-overridden dictionary forms


def test_langtrial_skips_non_overridden_dictionary_forms():
    """H5: langtrial.has_forms() and trial_workorder() skip non-overridden rule=='dictionary' forms."""
    wo_only_dict = {'language_parts': _make_dict_lp(confirmed=False)}
    assert not langtrial.has_forms(wo_only_dict)

    # With an AI form alongside dictionary forms: trial_workorder keeps dictionary forms untagged so expand() skips them
    ai_form = {
        'key': 'single|sensei',
        'form': 'sensei',
        'group': 'single',
        'class': ['italic'],
        'lang': 'ja-Latn',
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': 1,
    }
    wo_mixed = {'language_parts': _make_dict_lp(confirmed=False, extra_ai_forms=[ai_form])}
    assert langtrial.has_forms(wo_mixed)
    tw, _ = langtrial.trial_workorder(wo_mixed)
    exp = langreq.expand(tw['language_parts'])
    assert len(exp) == 1 and exp[0]['lang'] == 'ja-Latn'
    assert all(f['tag'] is False for f in tw['language_parts']['forms'] if f.get('rule') == 'dictionary')


# ------------------------------------------------------------------ M4: workorder_check + Review again (--reopen)


def test_workorder_check_validates_dictionary_rule_and_override():
    """M4: workorder_check rejects bad dictionary_rule fields and clamps tag:True on unconfirmed dictionary forms."""
    digest = {
        'source': {'pages': 5, 'title': 'Dict', 'lang': 'en'},
        'elements': [],
        'figures': [],
        'tables': [],
        'styles': {},
    }
    wo_bad = {'language_parts': _make_dict_lp(confirmed=False)}
    wo_bad['language_parts']['forms'][0]['tag'] = True  # violates fail-closed
    workorder_check.check(wo_bad, digest, set(), set())
    assert wo_bad['language_parts']['forms'][0]['tag'] is False

    wo_bad_scope = {'language_parts': _make_dict_lp(confirmed=True)}
    wo_bad_scope['language_parts']['dictionary_rule']['scope'] = 'bogus'
    dropped2 = workorder_check.check(wo_bad_scope, digest, set(), set())
    assert any('dictionary_rule' in d.get('where', '') for d in dropped2)

    wo_ok = {'language_parts': _make_dict_lp(confirmed=True)}
    wo_ok['language_parts']['forms'][1]['dict_override'] = True
    wo_ok['language_parts']['forms'][1]['tag'] = False
    dropped3 = workorder_check.check(wo_ok, digest, set(), set())
    assert not any('dictionary_rule' in d.get('where', '') or 'dict_override' in d.get('why', '') for d in dropped3)


def test_review_again_reopen_preserves_dictionary_rule(tmp_path):
    """M4: sessions.open_session(..., src='001') carries dictionary_rule into the new session's draft."""
    import pikepdf

    inp_pdf = tmp_path / 'book.pdf'
    p = pikepdf.new()
    p.add_blank_page(page_size=(612, 792))
    p.save(str(inp_pdf))
    p.close()

    rev = tmp_path / 'reviews'
    ra = rev / '_audit'
    ra.mkdir(parents=True)
    ai_wo = {'document': {'title': 'Synthetic Dict', 'lang': 'en'}, 'language_parts': _make_dict_lp(confirmed=False)}
    dg = {
        'source': {
            'file': 'book.pdf',
            'pages': 1,
            'title': 'Synthetic Dict',
            'lang': 'en',
            'sha256': sessions.sha_file(str(inp_pdf)),
        },
        'elements': [],
        'figures': [],
        'tables': [],
        'styles': {},
    }
    (ra / 'digest.json').write_text(json.dumps(dg), encoding='utf-8')
    (rev / 'workorder.ai.json').write_text(json.dumps(ai_wo), encoding='utf-8')
    (rev / 'basis.json').write_text(
        json.dumps(
            {
                'run_id': 'r1',
                'input': {'path': str(inp_pdf), 'sha256': sessions.sha_file(str(inp_pdf))},
                'digest_sha256': sessions.sha_file(str(ra / 'digest.json'))[:16],
                'ai_sha256': sessions.sha_file(str(rev / 'workorder.ai.json'))[:16],
            }
        ),
        encoding='utf-8',
    )
    dr_saved = {
        'lang': 'haw',
        'confirmed': True,
        'declined': False,
        'overrides': {'single|mahalo': {'action': 'untag'}},
    }
    sdir = rev / 'sessions'
    sdir.mkdir()
    (sdir / '001.json').write_text(
        json.dumps(
            {
                'id': '001',
                'status': 'applied',
                'reviewer': 'Pat',
                'date': '2026-12-05',
                'dictionary_rule': dr_saved,
            }
        ),
        encoding='utf-8',
    )
    (sdir / '001.decisions.json').write_text(
        json.dumps(
            {
                'decisions': {},
                'additions': [],
                'dictionary_rule': dr_saved,
            }
        ),
        encoding='utf-8',
    )
    (sdir / '001.workorder.json').write_text(
        json.dumps(
            {'document': {'title': 'Synthetic Dict', 'lang': 'en'}, 'language_parts': _make_dict_lp(confirmed=True)}
        ),
        encoding='utf-8',
    )
    rec = {
        'document': {'file': 'book.pdf', 'sha256': sessions.sha_file(str(inp_pdf)), 'input': str(inp_pdf)},
        'workorder': ai_wo,
    }
    ses = sessions.open_session(str(tmp_path), rec, src='001', pdf=str(inp_pdf))
    assert ses['id'] == '002'
    draft = json.loads((rev / 'review_decisions.json').read_text(encoding='utf-8'))
    assert draft['dictionary_rule']['confirmed'] is True
    assert draft['dictionary_rule']['overrides'] == {'single|mahalo': {'action': 'untag'}}


# ------------------------------------------------------------------ H2 & L1: report.py


def test_report_dictionary_summary_omits_bullets_and_does_not_mislabel_han_reading(tmp_path):
    """H2 + L1 + M4: report.py does not count rule=='dictionary' as Han printed-reading decisions,
    omits non-overridden dictionary forms from Tagged bullets, uses sentence-case bold lead-ins,
    and persists language_filter.json for Review again."""
    R = tmp_path / 'run'
    A = R / '_audit'
    A.mkdir(parents=True)
    (R / 'reviews').mkdir()
    pdf_path = R / 'book_remediated.pdf'
    import pikepdf

    p = pikepdf.new()
    p.add_blank_page(page_size=(612, 792))
    p.save(str(pdf_path))
    p.close()

    lp = _make_dict_lp(confirmed=True)
    lp['dictionary_rule']['by'] = 'Pat'
    lp['dictionary_rule']['date'] = '2026-12-05'
    lp['forms'].append(
        {
            'key': 'single|sensei',
            'form': 'sensei',
            'group': 'single',
            'class': ['italic'],
            'lang': 'ja-Latn',
            'confidence': 'high',
            'why': 'language',
            'tag': True,
            'places': 1,
        }
    )
    lp['parts'].append([1, 2, 0, 5, 2])
    wo = {'document': {'title': 'Synthetic Dict', 'lang': 'en'}, 'language_parts': lp}
    (R / 'workorder.json').write_text(json.dumps(wo), encoding='utf-8')
    (R / 'run.json').write_text(
        json.dumps({'model': 'anthropic/claude-sonnet-5.5', 'usage': {'cost_usd': 0.1}}), encoding='utf-8'
    )
    (A / 'digest.json').write_text(
        json.dumps(
            {
                'source': {'file': 'book.pdf', 'pages': 1, 'title': 'Synthetic Dict', 'lang': 'en', 'sha256': '0' * 64},
                'figures': [],
                'tables': [],
                'styles': {},
            }
        ),
        encoding='utf-8',
    )
    (R / 'book_remediated.pdf.log.json').write_text(
        json.dumps(
            {
                'output': 'book_remediated.pdf',
                'language_parts': {'applied': 4, 'by_lang': {'haw': 3, 'ja-Latn': 1}, 'refused_places': []},
            }
        ),
        encoding='utf-8',
    )
    (R / 'book_remediated.pdf.verify.json').write_text(
        json.dumps(
            {
                'passed': True,
                'pages': 1,
                'pixel_diff_pages': [],
                'text_diff_pages': [],
                'dangling_struct_parents': 0,
                'unreadable_fonts': 0,
                'findings': [],
            }
        ),
        encoding='utf-8',
    )
    (R / 'language_run.json').write_text(
        json.dumps(
            {
                'model': 'anthropic/claude-sonnet-5.5',
                'prompt': 'language_v4.md',
                'prompt_sha256': '1' * 16,
                'usage': {'cost_usd': 0.05},
                'excluded': {
                    'total': 5,
                    'by_kind': {'scientific': 3, 'fragments': 2},
                    'samples': {
                        'scientific': [{'form': 'Metrosideros polymorpha', 'pages': [1]}],
                        'fragments': [{'form': 'x3a', 'pages': [1]}],
                    },
                },
                'ocr_misreads': {
                    'count': 2,
                    'forms': [
                        {
                            'form': 'mounTain',
                            'why': 'mid-word capital',
                            'places': 1,
                            'pages': [1],
                            'context': 'high mounTain',
                        }
                    ],
                },
                'dictionary_rule': lp['dictionary_rule'],
            }
        ),
        encoding='utf-8',
    )
    (R / 'review.json').write_text(
        json.dumps(
            {
                'reviewer': 'Pat',
                'date': '2026-12-05',
                'via': 'page',
                'changes': [],
                'dropped_on_check': [],
                'language': {
                    'decided': 1,
                    'total': 1,
                    'dictionary_rule': {
                        'lang': 'haw',
                        'scope': 'entries',
                        'confirmed': True,
                        'declined': False,
                        'overrides': 0,
                    },
                },
            }
        ),
        encoding='utf-8',
    )

    res = subprocess.run(
        [sys.executable, 'report.py', str(R), str(A), '--pdf=book_remediated.pdf', f'--input={pdf_path}', '--keep'],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr + res.stdout
    txt = (R / 'review.md').read_text(encoding='utf-8')
    assert '**Dictionary language rule (' in txt
    assert '**Excluded before the AI request (' in txt
    assert '**Suspected OCR misreads (' in txt
    assert 'decided by the reading printed beside them' not in txt
    assert '"sensei"' in txt
    assert '"aloha"' not in txt
    assert '"mahalo"' not in txt
    lf = json.loads((R / 'reviews' / '_audit' / 'language_filter.json').read_text(encoding='utf-8'))
    assert lf['excluded']['total'] == 5
    assert lf['ocr_misreads']['count'] == 2


# ------------------------------------------------------------------ M1 & L1: spend.py + costs.py + UI copy


def test_spend_language_env_carries_dictionary_settings_and_costs_fingerprint(tmp_path):
    """M1: spend.language_env passes DICT_SCOPE/DICT_LANG/DICT_BRACKETS_AI on both paid and $0.00 local paths;
    costs.estimate fingerprint changes when dictionary_settings changes."""
    ds = {'scope': 'headwords', 'lang': 'haw', 'brackets_ai': True}
    est_local = {
        'language': None,
        'language_local': 150,
        'bounds': {'LANGUAGE_MAX_USD': None},
        'left_out': [],
        'dictionary_settings': ds,
    }
    env_local = spend.language_env(est_local)
    assert env_local == {
        'LANG_TAGS': 'on',
        'LANGUAGE_MAX_USD': '0.00',
        'DICT_SCOPE': 'headwords',
        'DICT_LANG': 'haw',
        'DICT_BRACKETS_AI': '1',
    }

    est_paid = {
        'language': {'model': 'anthropic/claude-sonnet-5.5'},
        'language_local': 150,
        'bounds': {'LANGUAGE_MAX_USD': 5.0},
        'left_out': [],
        'dictionary_settings': ds,
    }
    env_paid = spend.language_env(est_paid)
    assert env_paid['DICT_SCOPE'] == 'headwords'
    assert env_paid['DICT_LANG'] == 'haw'
    assert env_paid['DICT_BRACKETS_AI'] == '1'

    # Fingerprint changes when dictionary_settings changes in language_estimate.json
    (tmp_path / 'run.json').write_text(
        json.dumps(
            {
                'model': 'anthropic/claude-sonnet-5.5',
                'prompt_sha256': '0' * 16,
                'price_source': 'openrouter',
                'estimate': {
                    'worst_case_total_usd': 0.50,
                    'worst_case_usd': 0.50,
                    'per_call_ceiling_usd': 0.50,
                    'expected_usd': 0.25,
                    'requests': 1,
                    'max_tokens': 16000,
                    'credit_available_usd': 100.0,
                },
            }
        ),
        encoding='utf-8',
    )
    le1 = {
        'model': 'anthropic/claude-sonnet-5.5',
        'prompt_sha256': '1' * 16,
        'price_source': 'openrouter',
        'to_send': 10,
        'local': 50,
        'worst_case_usd': 0.20,
        'worst_case_total_usd': 0.20,
        'expected_usd': 0.10,
        'requests': 1,
        'per_call_max_usd': 0.20,
        'dictionary_settings': {'scope': 'entries', 'lang': 'haw', 'brackets_ai': False},
    }
    (tmp_path / 'language_estimate.json').write_text(json.dumps(le1), encoding='utf-8')
    e1 = costs.estimate(str(tmp_path), 'workorder', costs.DEFAULT_LIMITS, credit_read=100.0)
    le2 = dict(le1, dictionary_settings={'scope': 'headwords', 'lang': 'haw', 'brackets_ai': True})
    (tmp_path / 'language_estimate.json').write_text(json.dumps(le2), encoding='utf-8')
    e2 = costs.estimate(str(tmp_path), 'workorder', costs.DEFAULT_LIMITS, credit_read=100.0)
    assert e1 is not None and e2 is not None
    assert e1['fingerprint'] != e2['fingerprint']


def test_dict_estimate_validates_lang_and_uses_language_usd(tmp_path, monkeypatch):
    """H1 + H2: newrun.dict_estimate() validates target language tags ('pau', 'ryu-Latn', rejects invalid)
    and passes L['language_usd'] (not L['per_call_usd']) as LANGUAGE_MAX_USD."""
    import pytest
    from webapp import newrun

    R = tmp_path / 'runs' / 'book' / 'r1'
    (R / '_audit').mkdir(parents=True)
    (R / '_intake').mkdir(parents=True)
    (R / '_intake' / 'intake.pdf').write_bytes(b'%PDF-1.4\n')
    jobs_dir = tmp_path / 'jobs'
    jobs_dir.mkdir()
    s = {
        'runs': str(tmp_path / 'runs'),
        'jobs': str(jobs_dir),
        'settings': {},
        'tools': {'path_prepend': [], 'VERAPDF': ''},
    }

    calls = []

    class _FakeRes:
        returncode = 0
        stdout = ''
        stderr = ''

    def _fake_run(argv, **kw):
        calls.append((argv, kw.get('env') or {}))
        return _FakeRes()

    monkeypatch.setattr(subprocess, 'run', _fake_run)

    # Valid tags: 'pau' and 'ryu-Latn'
    assert newrun.dict_estimate(s, 'book/r1', str(R), {'scope': 'entries', 'lang': 'pau', 'brackets_ai': False}) is True
    assert (
        newrun.dict_estimate(s, 'book/r1', str(R), {'scope': 'headwords', 'lang': 'ryu-Latn', 'brackets_ai': True})
        is True
    )
    assert len(calls) == 2
    argv1, env1 = calls[0]
    argv2, env2 = calls[1]
    assert '--dict-lang' in argv1 and argv1[argv1.index('--dict-lang') + 1] == 'pau'
    assert '--dict-lang' in argv2 and argv2[argv2.index('--dict-lang') + 1] == 'ryu-Latn'
    want_lang_cap = f'{costs.DEFAULT_LIMITS["language_usd"]:.2f}'
    assert env1['LANGUAGE_MAX_USD'] == want_lang_cap
    assert env2['LANGUAGE_MAX_USD'] == want_lang_cap
    assert env2['DICT_LANG'] == 'ryu-Latn' and env2['DICT_BRACKETS_AI'] == '1'

    # Invalid tag raises ValueError instead of AttributeError
    with pytest.raises(ValueError, match='Choose a valid target language'):
        newrun.dict_estimate(s, 'book/r1', str(R), {'scope': 'entries', 'lang': 'not-a-tag-999', 'brackets_ai': False})


def test_ui_wording_h4_and_l1():
    """H3 + H4 + M1 + M2 + L1-L3 + Patrick wording tweaks."""
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as f:
        page = f.read()
    with open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8') as f:
        panel = f.read()
    with open(os.path.join(HERE, 'webapp', 'runs.py'), encoding='utf-8') as f:
        runs_py = f.read()
    assert 'Send all word forms to the AI' in page
    assert 'Add a word form' in page
    idx = page.index('Declining leaves dictionary-rule word forms untagged')
    assert 'Ask the AI again' not in page[idx : idx + 350]
    assert (
        '(not sent to the AI)' not in page and 'id="langAddExcl">Not sent to the AI' in page
    )  # #220: the excluded fold's summary is gone; "Add a word form"'s note
    assert '(for review)' in page
    # M1: deleting an inherited override must not re-merge base.overrides
    assert '(dr && dr.overrides) ? dr.overrides : (base.overrides || {})' in page
    # L1-L3 + Patrick blank-language helper in page.html
    assert 'English OCR misreading accents or macrons' in page
    assert 'misreads of common English words' not in page
    assert '<label for="dictSearchField">Word Form</label>' in page
    assert '((LANGS.ocr_misreads || {}).page)' not in page
    assert 'No target language was preselected. Choose one above before confirming the rule.' in page
    # H3 + L1 + Patrick wording tweaks in panel.js
    assert 'Send bracketed notes to the AI' in panel
    assert '([...])' not in panel
    assert 'Preview Sample (' in panel
    assert 'e.language_misreads.count' in panel
    assert (
        'This PDF looks like a dictionary or wordbook.' in panel
        and 'Some pages are laid out like a dictionary.' in panel
    )
    assert (
        ' Applying one target language to its entries avoids sending them to the AI; a sample is inspected and the rule is confirmed on the review page before anything is tagged.'
        in panel
    )
    assert (
        'No target language was preselected because the front matter names more than one language (or none). Choose one here or on the review page before confirming.'
        in panel
    )
    # M2: qaa excluded from dict_languages
    assert "if t != 'qaa'" in runs_py


# ------------------------------------------------------------------ Part A: review page fixes & live endpoint tests


def test_dictionary_sample_never_calls_search_occurrences_and_uses_candidates(tmp_path):
    """A.1: core.dictionary_sample pulls contexts from _audit/lang_candidates.json without calling search.occurrences()."""
    R = tmp_path / 'run'
    (R / '_audit').mkdir(parents=True)
    forms = [
        {
            'key': f'single|word{i:02d}',
            'form': f'word{i:02d}',
            'group': 'single',
            'class': ['marked'],
            'lang': 'haw',
            'confidence': 'high',
            'why': 'language',
            'rule': langfilter.RULE,
            'tag': False,
            'places': 1,
        }
        for i in range(40)
    ]
    parts = [[1, i, 0, 5, i] for i in range(40)]
    wo = {
        'language_parts': {
            'version': 2,
            'forms': forms,
            'parts': parts,
            'dictionary_rule': {
                'lang': 'haw',
                'scope': 'entries',
                'confirmed': False,
                'declined': False,
                'forms': 40,
                'places': 40,
            },
        }
    }
    words = {'1': ['Intro'] + [f'word{i:02d}' for i in range(40)]}
    places = [
        {'form': f'word{i:02d}', 'page': 1, 'mcid': i, 'w0': i + 1, 'w1': i + 1, 'group': 'single'} for i in range(40)
    ]
    (R / '_audit' / 'lang_candidates.json').write_text(json.dumps({'words': words, 'places': places}), encoding='utf-8')

    class _TrapSearch:
        def occurrences(self, *a, **kw):
            raise AssertionError('dictionary_sample must not call search.occurrences()')

    s1 = core.dictionary_sample(wo, str(R), seed=1, n=30, search=_TrapSearch())
    s2 = core.dictionary_sample(wo, str(R), seed=2, n=30, search=_TrapSearch())
    assert len(s1) == 30 and len(s2) == 30
    assert [x['form'] for x in s1] != [x['form'] for x in s2]
    assert all(x['context'] for x in s1)


def test_langfilter_saves_full_excluded_forms_and_costs_forwards_catalog_mode(tmp_path):
    """A.6 + A.8: langfilter.filter_forms stores full per-category 'forms' lists; costs.estimate forwards catalog_mode."""
    fs = []
    words = {'1': []}
    idx = 0
    for i in range(30):
        fm = f'x{i}9'
        words['1'].append({'text': fm, 'x0': 10 + i * 20, 'x1': 25 + i * 20, 'top': 10})
        fs.append(
            {
                'id': idx,
                'form': fm,
                'group': 'single',
                'class': ['marked'],
                'places': [{'form': fm, 'page': 1, 'mcid': idx, 'first': idx, 'last': idx}],
            }
        )
        idx += 1
    res = langfilter.filter_forms(fs, words, digest={'source': {'pages': 1}, 'elements': []}, dict_scope='off')
    assert res['excluded']['by_kind']['fragments'] == 30
    assert len(res['excluded']['samples']['fragments']) == 20
    assert len(res['excluded']['forms']['fragments']) == 30

    (tmp_path / 'run.json').write_text(
        json.dumps(
            {
                'model': 'anthropic/claude-sonnet-5.5',
                'prompt_sha256': '0' * 16,
                'price_source': 'openrouter',
                'estimate': {
                    'worst_case_total_usd': 0.50,
                    'worst_case_usd': 0.50,
                    'per_call_ceiling_usd': 0.50,
                    'expected_usd': 0.25,
                    'requests': 1,
                    'max_tokens': 16000,
                    'credit_available_usd': 100.0,
                },
            }
        ),
        encoding='utf-8',
    )
    (tmp_path / 'language_estimate.json').write_text(
        json.dumps(
            {
                'model': 'anthropic/claude-sonnet-5.5',
                'prompt_sha256': '1' * 16,
                'price_source': 'openrouter',
                'to_send': 10,
                'local': 50,
                'worst_case_usd': 0.20,
                'worst_case_total_usd': 0.20,
                'expected_usd': 0.10,
                'requests': 1,
                'per_call_max_usd': 0.20,
                'excluded': {'total': 30, 'by_kind': {'fragments': 30}, 'catalog_mode': True},
            }
        ),
        encoding='utf-8',
    )
    est = costs.estimate(str(tmp_path), 'workorder', costs.DEFAULT_LIMITS, credit_read=100.0)
    assert est['language_excluded']['catalog_mode'] is True


def test_review_server_dict_sample_misreads_excluded_and_custom_tag(tmp_path):
    """A.1–A.7 live HTTP test: /dict-sample, /ocr-misreads.json, /excluded.json, /dict-search, /lang-tag, /save."""
    import time, urllib.error, urllib.request
    import pikepdf
    from ports import serving
    from review import server

    R = tmp_path / 'run'
    rev = R / 'reviews'
    ra = rev / '_audit'
    ra.mkdir(parents=True)
    inp = tmp_path / 'book.pdf'
    p = pikepdf.new()
    p.add_blank_page(page_size=(612, 792))
    p.save(str(inp))
    p.close()

    dict_forms = [
        {
            'key': f'single|aloha{i:02d}',
            'form': f'aloha{i:02d}',
            'group': 'single',
            'class': ['marked'],
            'lang': 'haw',
            'confidence': 'high',
            'why': 'language',
            'rule': langfilter.RULE,
            'tag': False,
            'places': 1,
        }
        for i in range(35)
    ]
    ai_form = {
        'key': 'single|sensei',
        'form': 'sensei',
        'group': 'single',
        'class': ['italic'],
        'lang': 'ja-Latn',
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': 1,
    }
    all_forms = dict_forms + [ai_form]
    parts = [[1, i, 0, 5, i] for i in range(len(all_forms))]
    ai_wo = {
        'document': {'title': 'Synthetic Dict', 'lang': 'en'},
        'language_parts': {
            'version': 2,
            'forms': all_forms,
            'parts': parts,
            'dictionary_rule': {
                'lang': 'haw',
                'scope': 'entries',
                'confirmed': False,
                'declined': False,
                'forms': 35,
                'places': 35,
            },
        },
    }
    dg = {
        'source': {
            'file': 'book.pdf',
            'pages': 1,
            'title': 'Synthetic Dict',
            'lang': 'en',
            'sha256': sessions.sha_file(str(inp)),
        },
        'elements': [],
        'figures': [],
        'tables': [],
        'styles': {},
    }
    (ra / 'digest.json').write_text(json.dumps(dg), encoding='utf-8')
    (rev / 'workorder.ai.json').write_text(json.dumps(ai_wo), encoding='utf-8')
    (ra / 'fulltext.json').write_text(json.dumps({'1': ' '.join(f'aloha{i:02d}' for i in range(35))}), encoding='utf-8')
    misreads = [
        {
            'form': f'misR{i:02d}',
            'why': 'mid-word capital',
            'places': 1,
            'pages': [1],
            'context': f'word misR{i:02d} here',
        }
        for i in range(36)
    ]
    sci = [{'form': f'Genus{i:02d} sp', 'pages': [1]} for i in range(60)]
    frags = [{'form': f'fr{i:02d}9', 'pages': [1]} for i in range(30)]
    (ra / 'language_filter.json').write_text(
        json.dumps(
            {
                'excluded': {
                    'total': 90,
                    'by_kind': {'scientific': 60, 'fragments': 30},
                    'samples': {'scientific': sci[:20], 'fragments': frags[:20]},
                    'forms': {'scientific': sci, 'fragments': frags},
                },
                'ocr_misreads': {'count': 36, 'forms': misreads, 'ocr_book': True},
                'dictionary_rule': ai_wo['language_parts']['dictionary_rule'],
            }
        ),
        encoding='utf-8',
    )

    items = core.build_items(ai_wo, dg)
    (rev / 'review_items.json').write_text(
        json.dumps(
            {
                'book': 'book.pdf',
                'run': 'run',
                'pages': 1,
                'pdf': str(inp),
                'groups': core.GROUPS,
                'levels': core.LEVELS,
                'add_kinds': core.ADD_KINDS,
                'items': items,
                'addable': core.addable(ai_wo, dg),
            }
        ),
        encoding='utf-8',
    )
    (rev / 'review_decisions.json').write_text(
        json.dumps({'reviewer': '', 'decisions': {}, 'additions': []}), encoding='utf-8'
    )

    out = {}
    t = serving(lambda port: out.update(v=server.serve(str(rev), '2026-12-06', port, open_browser=False)))
    port = t.port
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{port}/').read()
            break
        except OSError:
            time.sleep(0.05)

    def get_json(path):
        with urllib.request.urlopen(f'http://127.0.0.1:{port}{path}') as r:
            return json.loads(r.read().decode('utf-8'))

    def post_json(path, body):
        req = urllib.request.Request(
            f'http://127.0.0.1:{port}{path}',
            data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
        )
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read().decode('utf-8'))

    try:
        s1 = get_json('/dict-sample?seed=1')
        s2 = get_json('/dict-sample?seed=2')
        assert len(s1['sample']) == 30 and len(s2['sample']) == 30
        assert [x['form'] for x in s1['sample']] != [x['form'] for x in s2['sample']]
        assert all(x['context'] for x in s1['sample'])

        m0 = get_json('/ocr-misreads.json?start=0')
        m1 = get_json('/ocr-misreads.json?start=25')
        assert m0['total'] == 36 and m0['listed'] == 36 and len(m0['rows']) == 25
        assert len(m1['rows']) == 11 and m1['rows'][0]['form'] == 'misR25'

        try:
            urllib.request.urlopen(f'http://127.0.0.1:{port}/excluded.json?kind=scientific&start=0', timeout=10)
            gone = False  # #220: the fold's list
        except urllib.error.HTTPError as e:
            gone = e.code == 404  #   is gone
        assert gone

        srch = get_json('/dict-search?q=aloha0')
        assert len(srch['rows']) == 10 and srch['rows'][0]['form'] == 'aloha00'

        ok_tag = post_json('/lang-tag', {'tag': 'fr'})
        assert ok_tag['tag'] == 'fr' and ok_tag['name'] == 'French'
        try:
            post_json('/lang-tag', {'tag': 'invalid!'})
            raise AssertionError('invalid tag should return 400')
        except urllib.error.HTTPError as he:
            assert he.code == 400

        sv = post_json(
            '/save',
            {
                'reviewer': 'Pat',
                'decisions': {'lang:single|sensei': {'status': 'approved'}},
                'additions': [],
                'dictionary_rule': {
                    'lang': 'haw',
                    'confirmed': True,
                    'declined': False,
                    'overrides': {'single|aloha00': {'action': 'untag'}},
                },
            },
        )
        assert sv['saved'] is True
    finally:
        post_json(
            '/finish',
            {
                'reviewer': 'Pat',
                'decisions': {'lang:single|sensei': {'status': 'approved'}},
                'additions': [],
                'dictionary_rule': {
                    'lang': 'haw',
                    'confirmed': True,
                    'declined': False,
                    'overrides': {'single|aloha00': {'action': 'untag'}},
                },
            },
        )
        t.join(5)


def test_part_a_ui_markup_and_filter_notes_guard():
    """A.4, A.5, A.6, A.7, A.8: Details popover, vertical unplaced list, stacked buttons, filterNotesBlock guard."""
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as f:
        page = f.read()
    with open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8') as f:
        panel = f.read()
    assert "infoPop('dict-rule-pop', 'About the Dictionary Language Rule', " in page  # #224: one pop-up for every "i"
    assert '<ul class="unplaced-list">' in page
    assert (
        '.dict-rule-sample li, .misread-list li {' in page
        and 'flex-direction: column; align-items: flex-start;' in page
    )
    assert (
        'data-excl-kind=' not in page and 'data-excl-page=' not in page and 'EXCL_LOADING' not in page
    )  # #220: no "Excluded Word Forms" fold
    assert 'DICT_SAMPLE_LOADING' in page and 'MISREAD_LOADING' in page
    # Visual pass item 1: pagination & Show another sample keep window.scrollY and never scrollIntoView
    ex_blk = page[
        page.index("const mp = e.target.closest('button[data-misread-page]')") : page.index(
            "const mt = e.target.closest('button[data-misread-tag]')"
        )
    ]
    part = page[page.index('function langRedrawPart(') : page.index('let dictSearches = 0;')]
    assert 'y = window.scrollY' in part and 'window.scrollTo(0, y)' in part and 'scrollIntoView' not in part
    assert (
        'langRedrawPart(' in ex_blk and 'renderLanguages()' not in ex_blk and 'scrollIntoView' not in ex_blk
    )  # #220: the misreads' pages (the excluded fold is gone)
    ms_blk = page[page.index("if (act === 'more-sample')") : page.index("if (act === 'search')")]
    assert 'langRedrawPart(' in ms_blk and 'renderLanguages()' not in ms_blk and 'scrollIntoView' not in ms_blk
    # Sidebar stability & badge spacing
    # #227 (347): no room is kept for the scroll bar, so the header's line reaches the window's edge. A pop-up that opens over the page keeps the bar's room instead
    assert 'html { background: var(--bg); }' in page and not re.search(r'\bhtml \{[^}]*scrollbar-gutter', page)
    assert 'html:has(dialog:modal) body { padding-right: var(--sb, 0px); }' in page and page.count('.showModal()') == 1
    opens = page[page.index('function openModal(dlg) {') : page.index('function dec(id)')]
    assert "setProperty('--sb'" in opens and '.showModal()' in opens and page.count('openModal(dlg)') == 5
    assert re.search(r'\.top > \.hdr-toggle \{[^}]*right: 8px;', page)
    assert (
        "position === 'sticky' ? header : document.querySelector('.navbar')).getBoundingClientRect().height" in page
        and '<div class="navbar"><button id="navToggle"' in page
    )  # a jump in a narrow window lands below the "Sections" bar
    assert 'main { display: flex; gap: 16px; padding: 16px 16px 0 12px; }' in page
    assert '.col { flex: 1; min-width: 0; padding-bottom: 16px; }' in page
    assert '.dict-badge { display: inline-block; margin-left: -2px;' in page
    # A.8: Estimate card hides filter notes on regular books
    idx = panel.index('function filterNotesBlock(e)')
    body = panel[idx : idx + 300]
    assert 'e.dictionary_hint' in body and 'catalog_mode' in body
