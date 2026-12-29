"""Tests for #189: growth and cross-run joins never pull plain English neighbours into romanized word forms,
and review/page.html pillKey matches punctuation stripped from form while guarding against empty keys."""

import os, sys, shutil, subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pikepdf
from lib import plpages, langcands
import tests.langpdf as langpdf


def test_next_run_does_not_join_roman_candidate_into_italic_candidate(tmp_path):
    """#189: PDF 59 ('worshipping tengu') and PDF 278 ('moxibustion-leaning Mingtang') must stay separate forms."""
    p = str(tmp_path / 'roman_it.pdf')
    langpdf.build_lines(
        p,
        [
            [
                {'font': 'F1', 'text': 'The monks were later exposed as worshipping ', 'parent': 'P0'},
                {'font': 'F6', 'text': 'tengu', 'parent': 'P0'},
                {'font': 'F1', 'text': ' in the mountain temple records.', 'parent': 'P0'},
            ],
            [
                {'font': 'F1', 'text': 'Several charts depict the moxibustion-leaning ', 'parent': 'P1'},
                {'font': 'F6', 'text': 'Mingtang', 'parent': 'P1'},
                {'font': 'F1', 'text': ' diagram in early editions.', 'parent': 'P1'},
            ],
            [
                {'font': 'F1', 'text': 'This edition cites the complete ', 'parent': 'P2'},
                {'font': 'F7', 'text': 'Taishō Shinshū ', 'parent': 'P2'},
                {'font': 'F7', 'text': 'Daizōkyō', 'parent': 'P2'},
                {'font': 'F1', 'text': ' volume.', 'parent': 'P2'},
            ],  # italic-to-italic still joins
        ],
    )
    with pikepdf.open(p) as pdf:
        res = langcands.book(plpages.Pages(p), pdf=pdf, rules=set(langcands.DEFAULT_RULES) | {'grow'})
    forms = {x['form'] for x in res['places']}
    assert 'tengu' in forms and 'worshipping tengu' not in forms
    assert 'Mingtang' in forms and 'moxibustion-leaning Mingtang' not in forms
    assert 'Taishō Shinshū Daizōkyō' in forms


def test_cross_does_not_merge_runs_across_opening_bracket(tmp_path):
    """#189: PDF 168 ('images of Fudō Myōō (Fudō zō hyakutai kuyō') must not merge across '('."""
    p = str(tmp_path / 'paren_cross.pdf')
    langpdf.build_lines(
        p,
        [
            [
                {'font': 'F3', 'text': 'The chapter records images of Fudō Myōō (', 'parent': 'P0'},
                {'font': 'F7', 'text': 'Fudō zō hyakutai kuyō', 'parent': 'P0'},
                {'font': 'F1', 'text': ') in great detail.', 'parent': 'P0'},
            ],
        ],
    )
    with pikepdf.open(p) as pdf:
        res = langcands.book(plpages.Pages(p), pdf=pdf, rules=set(langcands.DEFAULT_RULES) | {'grow'})
    forms = {x['form'] for x in res['places']}
    assert 'Fudō zō hyakutai kuyō' in forms
    assert all('images of' not in f for f in forms)


def test_pill_key_matches_punctuation_and_guards_empty_key():
    """#189 + M4: boldIn renders pill when context holds '(' or quotes, and never matches punctuation-only brackets."""
    page_html = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'review', 'page.html'),
        encoding='utf-8',
    ).read()
    assert (
        "const pillKey = t => String(t || '').normalize('NFC').toLowerCase().replace(/[\\s\\-\\u00ad\\u2010–—/()\\[\\]{}“”\"‘’'«»„‚,.;:!?]+/g, '');"
        in page_html
    )
    assert "const t = String(text || ''), f = String(form || ''), fk = pillKey(f);" in page_html
    assert 'for (const m of t.matchAll(/\\[([^\\[\\]]+)\\]/g)) if (fk && pillKey(m[1]) === fk)' in page_html
    if shutil.which('osascript'):
        i0 = page_html.index('function formPill(')
        i1 = page_html.index('// Round 18 (Patrick):', i0)
        snippet = page_html[i0:i1]
        js = f"""
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]);
{snippet}
const a = boldIn('see [images of Fudō Myōō (Fudō zō hyakutai kuyō] here', 'images of Fudō Myōō Fudō zō hyakutai kuyō', false);
if (!a.includes('<span class="form-pill">images of Fudō Myōō (Fudō zō hyakutai kuyō</span>')) throw new Error('missing pill: ' + a);
if (a.includes('[')) throw new Error('raw bracket left: ' + a);
const b = boldIn('see [?!] here', '---', false);
if (b.includes('form-pill')) throw new Error('empty pillKey should not match unrelated punctuation bracket: ' + b);
const c = boldIn('see [“kuyō,”] end', 'kuyō', true);
if (!c.includes('<span class="form-pill it">kuyō</span>')) throw new Error('quote pill failed: ' + c);
'OK';
"""
        r = subprocess.run(['osascript', '-l', 'JavaScript', '-e', js], capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.strip() == 'OK', r.stderr + r.stdout
