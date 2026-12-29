"""test_language_parts.py: language tags on words and passages, through apply.py and verify.py (#118, language tagging).

    python -m pytest tests/test_language_parts.py -q

Synthetic pages only (tests/langpdf.py), veraPDF off, the tag-tree check mode on (conftest). Checks:
  - a place inside a run is split out and tagged; a place that is its whole run is tagged as a run;
  - the page looks the same and reads the same text (verify.py), and no index entry dangles;
  - the /Lang inside a run's marks is removed wherever a tag is added, for whole runs too (today's CJK tags), so the
    marks never override the tag (review 02, H1); verify.py's language section finds every Span it should;
  - the work-order check keeps valid parts and drops bad ones (review 02, L2); the audit's candidates line up with the runs.
"""

import os, re, sys, json, subprocess
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import plumb_fix, plpages, langcands, workorder_check  # noqa: F401,E402


def run(script, *args):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, script), *map(str, args)],
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    return r


def apply_verify(tmp_path, runs, parts, doc_lang='en'):
    src = langpdf.build(str(tmp_path / 'src.pdf'), runs, doc_lang)
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language_parts': {'parts': parts}}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    return src, out, json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))


def part(page, mcid, first, last, lang):
    return {'page': page, 'mcid': mcid, 'first': first, 'last': last, 'lang': lang}


def marks(path):
    pdf = pikepdf.open(path)
    return {
        int(x.operands[1].MCID): dict(x.operands[1])
        for x in pikepdf.parse_content_stream(pdf.pages[0])
        if str(x.operator) == 'BDC' and isinstance(x.operands[1], pikepdf.Dictionary) and '/MCID' in x.operands[1]
    }


def test_split_and_whole_runs_tagged(tmp_path):
    runs = [
        {'lang': 'en-US', 'text': 'The city of Heiankyo was the capital.'},  # a word inside a run
        {'lang': 'en-US', 'outside': True, 'text': 'He chanted namu amida butsu daily.'},  # a phrase, marks outside BT
        {'lang': 'en-US', 'font': 'F3', 'text': 'mappō'},  # a whole run
        {'lang': 'en-US', 'text': 'Plain English text stays as it is.'},
    ]
    parts = [part(1, 0, 12, 19, 'ja-Latn'), part(1, 1, 11, 26, 'ja-Latn'), part(1, 2, 0, 4, 'ja-Latn')]
    src, out, log, v = apply_verify(tmp_path, runs, parts)
    lp = log['language_parts']
    assert lp['split'] == 2 and lp['whole'] == 1 and not lp['refused'], lp
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert v['index']['dangling'] == 0
    lg = v['language']
    assert lg['spans_written'] == 3 and lg['all_match'], lg
    texts = sorted(s['text'] for s in lp['spans'])
    assert texts == ['Heiankyo', 'mappō', 'namu amida butsu']
    m = marks(out)
    for s in lp['spans']:
        assert '/Lang' not in m[s['mcid']]  # H1: the tagged marks name no language
    assert str(m[3]['/Lang']) == 'en-US'  # untouched runs keep theirs


def one_owner(path, mcids):
    """The fixture of review 10, H1: the first element (a P) owns the runs `mcids` of page 1; the others go."""
    pdf = pikepdf.open(path, allow_overwriting_input=True)
    st = pdf.Root.StructTreeRoot
    doc = st.K[0]
    els = list(doc.K)
    els[0].K = pikepdf.Array(mcids)
    doc.K = pikepdf.Array([els[0]] + els[len(mcids) :])
    nums = st.ParentTree.Nums[1]
    for m in mcids:
        nums[m] = els[0]
    pdf.save(path)


def test_two_split_runs_under_one_element(tmp_path):
    """review 10, H1: one P owns two runs of a page, and each has a part split out. Both Spans land in the P's /K, each
    MCID once, nothing outside the tree, and the tagging safety check's count (not_in_tree) is 0."""
    src = langpdf.build(
        str(tmp_path / 'src.pdf'),
        [
            {'lang': 'en-US', 'text': 'The city of Heiankyo was the capital.'},
            {'lang': 'en-US', 'text': 'He chanted namu amida butsu daily.'},
            {'lang': 'en-US', 'text': 'Plain English text stays as it is.'},
        ],
    )
    one_owner(src, [0, 1])
    wo = tmp_path / 'wo.json'
    wo.write_text(
        json.dumps({'language_parts': {'parts': [part(1, 0, 12, 19, 'ja-Latn'), part(1, 1, 11, 26, 'ja-Latn')]}})
    )
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    v = json.load(open(out + '.verify.json'))
    assert v['language']['all_match'] and v['language']['not_in_tree'] == 0 and v['index']['dangling'] == 0
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    P = pikepdf.open(out)
    k = list(P.Root.StructTreeRoot.K[0].K[0].K)
    mc = [int(x) for x in k if isinstance(x, int)] + [
        int(y) for x in k if isinstance(x, pikepdf.Dictionary) for y in x.K
    ]
    spans = [x for x in k if isinstance(x, pikepdf.Dictionary)]
    assert len(spans) == 2 and len(mc) == len(set(mc)) == 6


def test_a_page_that_fails_keeps_its_content_and_its_tree(tmp_path):
    """review 08, L1: a failure while a page's splits are planned leaves the page as it was, content and tag tree: no Span,
    no new marked content in an owner's /K, no tag-tree index entry for a run that is not drawn."""
    runs = [{'text': 'The city of Heiankyo was the capital.'}, {'text': 'Plain English text stays as it is.'}]
    src = langpdf.build(str(tmp_path / 'src.pdf'), runs)
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language_parts': {'parts': [part(1, 0, 12, 19, 'ja-Latn')]}}))
    out = str(tmp_path / 'out.pdf')
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), src, str(wo), out],
        env=dict(os.environ, VERAPDF='off', APPLY_FAIL_LANG_PAGE='1'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    run('verify.py', src, out)
    log, v = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert log['language_parts']['restored_pages'] == [1] and any(
        f['op'] == 'fix_language_parts page 1' for f in log['failed']
    )
    assert log['language_parts']['spans'] == [] and v['index']['dangling'] == 0
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    P = pikepdf.open(out)
    els = P.Root.StructTreeRoot.K[0].K
    assert [e.K if not isinstance(e.K, pikepdf.Array) else [int(k) for k in e.K] for e in els] in ([0, 1], [[0], [1]])
    # review 09 §2: a whole-run place and a split on the failing page. The whole run's Span is written (tag_run, before the
    # late pass) and its marks lose their /Lang, so the tag holds; the split is refused and counted; verify matches all.
    runs2 = [
        {'text': 'velunka', 'lang': 'en-US'},
        {'text': 'The city of Heiankyo was the capital.', 'lang': 'en-US'},
        {'text': 'Plain English text stays as it is.', 'lang': 'en-US'},
    ]
    src2 = langpdf.build(str(tmp_path / 'src2.pdf'), runs2)
    wo.write_text(json.dumps({'language_parts': {'parts': [part(1, 0, 0, 6, 'haw'), part(1, 1, 12, 19, 'ja-Latn')]}}))
    out2 = str(tmp_path / 'out2.pdf')
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), src2, str(wo), out2],
        env=dict(os.environ, VERAPDF='off', APPLY_FAIL_LANG_PAGE='1'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    run('verify.py', src2, out2)
    lp, v = json.load(open(out2 + '.log.json'))['language_parts'], json.load(open(out2 + '.verify.json'))
    assert [(x['mcid'], x['lang'], x['whole']) for x in lp['spans']] == [(0, 'haw', True)]
    assert lp['refused'] == {'the page could not be planned': 1}, lp['refused']
    m = marks(out2)
    assert (
        '/Lang' not in m[0] and str(m[1]['/Lang']) == 'en-US' and len(m) == 3
    )  # the whole run's tag holds; no split written
    assert (
        v['language']['all_match']
        and v['index']['dangling'] == 0
        and v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
    )


def test_a_page_that_still_looks_different_takes_its_whole_run_tags_back(tmp_path):
    """review 09, L3: when even the marks-only page looks different (a test hook), the page keeps its original content, and
    tag_run's whole-run Span on it is taken back out of the tree and listed as refused: no tag left over marks that say
    otherwise."""
    runs = [{'text': 'velunka', 'lang': 'en-US'}, {'text': 'The city of Heiankyo was the capital.', 'lang': 'en-US'}]
    src = langpdf.build(str(tmp_path / 'src.pdf'), runs)
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language_parts': {'parts': [part(1, 0, 0, 6, 'haw'), part(1, 1, 12, 19, 'ja-Latn')]}}))
    out = str(tmp_path / 'out.pdf')
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), src, str(wo), out],
        env=dict(os.environ, VERAPDF='off', APPLY_TEST_PIXEL_FAIL_PAGE='1'),
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    run('verify.py', src, out)
    lp, v = json.load(open(out + '.log.json'))['language_parts'], json.load(open(out + '.verify.json'))
    assert lp['spans'] == [] and lp['whole'] == 0 and lp['restored_pages'] == [1]
    assert sum(lp['refused'].values()) == 2 and set(lp['refused']) == {'the page would look different'}, lp['refused']
    m = marks(out)
    assert str(m[0]['/Lang']) == 'en-US' and str(m[1]['/Lang']) == 'en-US'
    P = pikepdf.open(out)
    els = P.Root.StructTreeRoot.K[0].K
    assert [e.K if not isinstance(e.K, pikepdf.Array) else [int(k) for k in e.K] for e in els] in ([0, 1], [[0], [1]])
    assert v['language']['all_match'] and v['index']['dangling'] == 0


@pytest.mark.parametrize('restored', [False, True])
def test_a_page_that_keeps_its_content_counts_no_language_tag(tmp_path, restored):
    """Three whole runs: one tagged by a new Span, one on its own Span, and one whose tag a person removed. When the page's content is kept, all
    three are taken back, so the log counts none of them."""
    runs = [
        {'text': 'velunka', 'lang': 'en-US'},
        {'text': 'Heiankyo', 'span_lang': 'fr'},
        {'text': 'oui', 'span_lang': 'fr'},
        {'text': 'And more plain text.'},
    ]
    src = langpdf.build(str(tmp_path / 'src.pdf'), runs)
    new = {'group': 'unknown', 'class': ['unknown'], 'confidence': 'high', 'why': 'language', 'tag': True, 'places': 1}
    forms = [
        {'key': 'unknown|velunka', 'form': 'velunka', 'lang': 'haw', **new},
        {'key': 'unknown|Heiankyo', 'form': 'Heiankyo', 'lang': 'ja-Latn', **new},
        {
            'key': 'existing|oui|fr',
            'form': 'oui',
            'group': 'existing',
            'class': ['existing'],
            'current': 'fr',
            'lang': None,
            'tag': False,
            'decided': 'remove',
            'places': 1,
        },
    ]
    order = tmp_path / 'wo.json'
    order.write_text(
        json.dumps(
            {
                'language_parts': {
                    'version': 2,
                    'forms': forms,
                    'parts': [[1, 0, 0, 6, 0], [1, 1, 0, 7, 1], [1, 2, 0, 2, 2]],
                }
            }
        )
    )
    out = str(tmp_path / 'out.pdf')
    env = dict(os.environ, VERAPDF='off', **({'APPLY_TEST_PIXEL_FAIL_PAGE': '1'} if restored else {}))
    process = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), src, str(order), out],
        env=env,
        capture_output=True,
        text=True,
        cwd=PIPE,
    )
    assert process.returncode == 0, process.stderr[-2000:]
    log = json.load(open(out + '.log.json'))
    counted = {line: n for line, n in log['applied'].items() if line.startswith('language: ')}
    written = {
        'language: haw Span': 1,
        'language: ja-Latn on existing Span': 1,
        'language: a tag in the PDF removed': 1,
    }
    assert not log['failed'] and counted == ({} if restored else written), log['language_parts']
    with pikepdf.open(out) as pdf:
        langs = sorted(
            str(o.Lang)
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/Span' and '/Lang' in o
        )
    assert langs == (['fr', 'fr'] if restored else ['haw', 'ja-Latn'])


def test_a_persons_decision_wins_over_an_explicit_run(tmp_path):
    """review 08, L2: a v10 work order's explicit run (language.runs) does not tag a run whose form a person decided to leave
    untagged on the review page."""
    src = langpdf.build(str(tmp_path / 'src.pdf'), [{'font': 'F3', 'text': 'mappō'}, {'text': 'Plain English text.'}])
    lp = {
        'version': 2,
        'forms': [
            {
                'key': 'marks|mappō',
                'form': 'mappō',
                'group': 'marks',
                'class': ['marks'],
                'lang': 'ja-Latn',
                'tag': False,
                'decided': 'untagged',
                'places': 1,
            }
        ],
        'parts': [[1, 0, 0, 4, 0]],
    }
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language': {'runs': [{'page': 1, 'mcid': 0, 'lang': 'ja-Latn'}]}, 'language_parts': lp}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)

    def tagged(o):
        return [
            (s_['mcid'], s_['lang'])
            for s_ in (json.load(open(o + '.log.json')).get('language_parts') or {}).get('spans', [])
        ]

    assert tagged(out) == [] and json.load(open(out + '.log.json'))['language_parts']['explicit_overridden'] == 1
    wo.write_text(
        json.dumps({'language': {'runs': [{'page': 1, 'mcid': 0, 'lang': 'ja-Latn'}]}})
    )  # no decision: the run is tagged as before
    out2 = str(tmp_path / 'out2.pdf')
    run('apply.py', src, wo, out2)
    assert tagged(out2) == [(0, 'ja-Latn')]


def test_today_cjk_tags_lose_the_marks_lang(tmp_path):
    """review 02, H1, on today's rule: a kana run is tagged ja as before, and the en-US inside its marks is removed."""
    runs = [{'lang': 'en-US', 'font': 'F2', 'text': 'Plain text.'}, {'lang': 'en-US', 'text': 'more'}]
    src = langpdf.build(str(tmp_path / 'k.pdf'), runs)
    # make run 1 a kana run: redraw it with the two-byte font's codes for a kana character is not possible (the font has
    # none), so the whole-run path is exercised through an explicit work-order run instead
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language': {'runs': [{'page': 1, 'mcid': 1, 'lang': 'ja'}]}}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    assert '/Lang' not in marks(out)[1] and str(marks(out)[0]['/Lang']) == 'en-US'
    v = json.load(open(out + '.verify.json'))
    assert v['language']['all_match'] and v['language']['spans_written'] == 1
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []


def test_publisher_tag_over_english_marks_is_listed(tmp_path):
    """globalasias's case: the publisher's Span says ja, its marks say en-US. Listed, not counted as apply.py's."""
    runs = [{'lang': 'en-US', 'span_lang': 'ja', 'text': 'shiritori'}]
    src = langpdf.build(str(tmp_path / 'p.pdf'), runs)
    wo = tmp_path / 'wo.json'
    wo.write_text('{}')
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    lg = json.load(open(out + '.verify.json'))['language']
    assert lg['publisher_conflicts'] == 1 and lg['all_match'] and lg['spans_written'] == 0


def test_refused_under_actual_text(tmp_path):
    runs = [{'text': 'The city of Heiankyo was the capital.', 'actual_text': 'The city of Heian-kyo was the capital.'}]
    src, out, log, v = apply_verify(tmp_path, runs, [part(1, 0, 12, 19, 'ja-Latn')])
    assert log['language_parts']['refused'] == {'under an element with its own spoken or alt text': 1}
    assert v['language']['spans_written'] == 0


def test_differences_font_split(tmp_path):
    runs = [{'font': 'F3', 'lang': 'en-US', 'text': 'Ryōgen wrote of mappō then.'}]
    src, out, log, v = apply_verify(tmp_path, runs, [part(1, 0, 16, 20, 'ja-Latn')])
    assert log['language_parts']['split'] == 1, log['language_parts']
    assert v['language']['all_match'] and v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert log['language_parts']['spans'][0]['text'] == 'mappō'


def test_two_places_in_one_run(tmp_path):
    runs = [{'text': 'Both mappo and shingon here.'}]
    src, out, log, v = apply_verify(tmp_path, runs, [part(1, 0, 5, 9, 'ja-Latn'), part(1, 0, 15, 21, 'ja-Latn')])
    assert log['language_parts']['split'] == 2 and v['language']['all_match']
    assert sorted(s['text'] for s in log['language_parts']['spans']) == ['mappo', 'shingon']


def test_check_language_parts():
    wo = {
        'language_parts': {
            'parts': [
                part(1, 0, 0, 3, 'ja-Latn'),
                part(1, 0, 2, 5, 'ja'),
                part(1, 1, 0, 1, 'jp'),
                part(1, 2, 0, 1, 'eng'),
                part(9, 0, 0, 1, 'ja'),
                part(1, 3, 4, 2, 'ja'),
                part(1, 4, 0, 1, 'iw'),
                {**part(1, 5, 0, 1, 'ja'), 'extra': 1},
                part(1, 6, 0, 1, 'qaa'),
            ]
        }
    }
    dropped = workorder_check.check_language_parts(wo, 2)
    whys = [d['why'] for d in dropped]
    assert [p['mcid'] for p in wo['language_parts']['parts']] == [0, 6]
    assert (
        any('overlaps' in w for w in whys)
        and any("'jp'" in w for w in whys)
        and any('shortest form: en' in w for w in whys)
    )
    assert any('page not in the book' in w for w in whys) and any('not in order' in w for w in whys)
    assert any("'iw'" in w for w in whys) and any('unknown keys' in w for w in whys)


def test_no_answer_reasons_are_checked():
    """#137 (review 02, L2): a version-2 form's `no_answer` passes only with a reason the review page can word."""
    forms = [
        {'key': 'marks|a', 'form': 'a', 'lang': None, 'no_answer': 'echo'},
        {'key': 'marks|b', 'form': 'b', 'lang': None, 'no_answer': 'because'},
    ]
    wo = {'language_parts': {'version': 2, 'forms': forms, 'parts': [[1, 0, 0, 1, 0], [1, 1, 0, 1, 1]]}}
    dropped = workorder_check.check_language_parts(wo, 2)
    assert [f.get('no_answer') for f in wo['language_parts']['forms']] == ['echo', None]
    assert [d['why'] for d in dropped] == ["not a no-answer reason: 'because'"]


def test_both_halves_of_a_broken_word_are_tagged(tmp_path):
    """#140 (hyphen at a line end), review 02 H2: the finder gives a romanized word broken across two runs two places of one
    form; the executor tags each on its own characters (the second half's Span holds "yin", nothing else)."""
    runs = [{'text': 'The sutra qianyan guanshi-'}, {'text': 'yin pusa here.'}]
    src = langpdf.build(str(tmp_path / 'b.pdf'), runs)
    places, _ = langcands.page_places(1, plpages.Pages(src).pages[0].chars)
    mine = [p for p in places if p['form'] == 'qianyan guanshiyin']
    assert [p['text'] for p in mine] == ['qianyan guanshi', 'yin']
    _, _, log, v = apply_verify(tmp_path, runs, [part(1, p['mcid'], p['first'], p['last'], 'zh-Latn') for p in mine])
    assert (
        sorted(s['text'] for s in log['language_parts']['spans']) == ['qianyan guanshi', 'yin']
        and v['language']['all_match']
    )


def test_candidates_line_up_with_runs(tmp_path):
    """The audit's places are character indexes that apply.py's split uses as they are."""
    runs = [
        {'lang': 'en-US', 'font': 'F3', 'text': 'The city of Heiankyo saw ryōgen begin.'},
        {'font': 'F6', 'lang': 'en-US', 'text': 'kokua'},
        {'text': 'He wrote E iho ana o luna here.'},
    ]
    src = langpdf.build(str(tmp_path / 'c.pdf'), runs)
    PL = plpages.Pages(src)
    places, words = langcands.page_places(1, PL.pages[0].chars)
    got = {(p['mcid'], p['text']): p for p in places}
    assert (0, 'ryōgen') in got and 'marks' in got[(0, 'ryōgen')]['class']
    assert got[(1, 'kokua')]['italic'] and got[(1, 'kokua')]['whole']
    assert (2, 'E iho ana o luna') in got and 'hawaiian' in got[(2, 'E iho ana o luna')]['class']
    parts = [{'page': 1, 'mcid': p['mcid'], 'first': p['first'], 'last': p['last'], 'lang': 'qaa'} for p in places]
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language_parts': {'parts': parts}}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    v = json.load(open(out + '.verify.json'))
    log = json.load(open(out + '.log.json'))
    assert (
        not log['language_parts']['refused']
        and v['language']['all_match']
        and v['language']['spans_written'] == len(places)
    )
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == [] and v['index']['dangling'] == 0


def test_form_mcid_that_shares_a_number_is_never_tagged(tmp_path):
    """pdfplumber lists text drawn in a form XObject under the form's own MCIDs; one may share its number with a page run
    (#118 stress run, sojourners). A place on it is refused, and the page run with that number is left alone."""
    src = langpdf.build(str(tmp_path / 'f.pdf'), [{'lang': 'en-US', 'text': 'Plain page text.'}])
    pdf = pikepdf.open(src)
    page = pdf.pages[0]
    form = pdf.make_stream(
        b'/P <</MCID 0>> BDC BT /F1 11 Tf 72 600 Td (kalo) Tj ET EMC',
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Form,
        BBox=[0, 0, 612, 792],
        Resources=pikepdf.Dictionary(Font=page.obj.Resources.Font),
    )
    page.obj.Resources.XObject = pikepdf.Dictionary(Fm1=form)
    page.obj.Contents = pdf.make_stream(page.obj.Contents.read_bytes() + b'\nq /Fm1 Do Q')
    src2 = str(tmp_path / 'f2.pdf')
    pdf.save(src2)
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language_parts': {'parts': [part(1, 0, 0, 3, 'haw')]}}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src2, wo, out)
    log = json.load(open(out + '.log.json'))
    assert log['language_parts']['spans'] == [] and sum(log['language_parts']['refused'].values()) == 1
    assert str(marks(out)[0]['/Lang']) == 'en-US'


def test_cjk_rule_never_tags_a_form_run_under_a_page_runs_number(tmp_path):
    """op_language's CJK rule (and a work order's explicit runs) check the run the same way: text drawn in a form
    XObject under MCID 0 must not get a page run 0 tagged (#118, 04 §6 item 1)."""
    src = langpdf.build(str(tmp_path / 'f.pdf'), [{'lang': 'en-US', 'text': 'Plain page text.'}])
    pdf = pikepdf.open(src)
    page = pdf.pages[0]
    form = pdf.make_stream(
        b'/P <</MCID 0>> BDC BT /F1 11 Tf 72 600 Td (kana) Tj ET EMC',
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Form,
        BBox=[0, 0, 612, 792],
        Resources=pikepdf.Dictionary(Font=page.obj.Resources.Font),
    )
    page.obj.Resources.XObject = pikepdf.Dictionary(Fm1=form)
    page.obj.Contents = pdf.make_stream(page.obj.Contents.read_bytes() + b'\nq /Fm1 Do Q')
    src2 = str(tmp_path / 'f2.pdf')
    pdf.save(src2)
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language': {'runs': [{'page': 1, 'mcid': 0, 'lang': 'ja'}]}}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src2, wo, out)
    log = json.load(open(out + '.log.json'))
    assert log['language_parts']['spans'] == [] and log['language_parts']['refused'] == {
        'the characters do not line up with the text': 1
    }
    assert str(marks(out)[0]['/Lang']) == 'en-US'
    res = pikepdf.open(out)
    assert not any(str(k.get('/S')) == '/Span' for k in res.Root.StructTreeRoot.K[0].K)


# ---- review 06, H1: the local rule comes first on runs the language step touches
def lang_of_span_over(out, text):
    """The /Lang of the Span whose marked content holds exactly `text` (pdfplumber), or None."""
    from lib import plumb_fix, plpages  # noqa: F401

    by = {}
    for c in plpages.Pages(out).pages[0].chars:
        if c.get('mcid') is not None:
            by.setdefault(c['mcid'], []).append(c['text'])
    pdf = pikepdf.open(out)
    st = pdf.Root.StructTreeRoot
    arr = st.ParentTree.Nums[1]
    for m, t in by.items():
        el = arr[m] if m < len(arr) else None
        while el is not None and isinstance(el, pikepdf.Dictionary) and '/Lang' not in el:
            el = el.get('/P')
        if ''.join(t) == text and el is not None and '/Lang' in el:
            return str(el.Lang)
    return None


def test_a_kana_run_keeps_its_ja_when_the_ai_tags_part_of_it(tmp_path):
    runs = [{'font': 'F2', 'lang': 'en-US', 'text': '地獄と極楽'}]
    src, out, log, v = apply_verify(tmp_path, runs, [part(1, 0, 0, 1, 'ja')])  # 地獄: the same language as the run's
    lp = log['language_parts']
    assert lp['whole'] == 1 and lp['split'] == 0 and lp['dropped_by_local_rule'] == 1
    assert v['language']['all_match'] and v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert '/Lang' not in marks(out)[0]


def test_a_part_in_another_language_is_split_under_the_runs_span(tmp_path):
    runs = [{'font': 'F2', 'lang': 'en-US', 'text': '地獄と極楽'}]
    src, out, log, v = apply_verify(tmp_path, runs, [part(1, 0, 3, 4, 'zh')])  # 極楽 said to be Chinese
    lp = log['language_parts']
    assert lp['whole'] == 1 and lp['split'] == 1
    whole = next(s for s in lp['spans'] if s['whole'])
    assert whole['lang'] == 'ja' and len(whole['mcids']) == 2 and whole['text'] == '地獄と極楽'
    assert v['language']['all_match'] and v['language']['spans_written'] == 2, v['language']
    assert lang_of_span_over(out, '極楽') == 'zh' and lang_of_span_over(out, '地獄と') == 'ja'
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == [] and v['index']['dangling'] == 0


def test_han_the_ai_left_untagged_goes_back_on_the_deferred_list(tmp_path):
    runs = [{'font': 'F2', 'lang': 'en-US', 'text': '地獄 極楽 中文'}]
    src, out, log, v = apply_verify(tmp_path, runs, [part(1, 0, 0, 1, 'ja')])  # only 地獄 tagged
    assert [h['mcid'] for h in log['han_only']] == [0]
    (tmp_path / 'b').mkdir()
    src2, out2, log2, v2 = apply_verify(
        tmp_path / 'b', runs, [part(1, 0, 0, 1, 'ja'), part(1, 0, 3, 4, 'ja'), part(1, 0, 6, 7, 'zh')]
    )
    assert log2['han_only'] == []  # every Han place tagged: nothing left


def test_a_path_inside_the_run_does_not_open_the_form_mcid_guard(tmp_path):
    """review 06, M1: the page's run 0 draws a rule inside its marks (the split would refuse it for that), and a form on
    the page draws kana under its own MCID 0. The count check still sees the page run's own characters only, so the CJK
    tag (here an explicit run) is refused instead of landing on the English run."""
    src = langpdf.build(
        str(tmp_path / 'p.pdf'),
        [
            {
                'lang': 'en-US',
                'body': ['(Plain page text.) Tj', 'ET', '72 700 m 300 700 l S', 'BT /F1 11 Tf 72 690 Td', '(more) Tj'],
                'outside': True,
            }
        ],
    )
    pdf = pikepdf.open(src)
    page = pdf.pages[0]
    form = pdf.make_stream(
        b'/P <</MCID 0>> BDC BT /F1 11 Tf 72 600 Td (kana) Tj ET EMC',
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Form,
        BBox=[0, 0, 612, 792],
        Resources=pikepdf.Dictionary(Font=page.obj.Resources.Font),
    )
    page.obj.Resources.XObject = pikepdf.Dictionary(Fm1=form)
    page.obj.Contents = pdf.make_stream(page.obj.Contents.read_bytes() + b'\nq /Fm1 Do Q')
    src2 = str(tmp_path / 'p2.pdf')
    pdf.save(src2)
    wo = tmp_path / 'wo.json'
    wo.write_text(json.dumps({'language': {'runs': [{'page': 1, 'mcid': 0, 'lang': 'ja'}]}}))
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src2, wo, out)
    log = json.load(open(out + '.log.json'))
    assert log['language_parts']['spans'] == [] and log['language_parts']['refused'] == {
        'the characters do not line up with the text': 1
    }


def test_a_run_whose_entry_moved_keeps_the_page_whole(tmp_path, monkeypatch):
    """review 06, M6: when a run's tag entry can't be found at the late pass, its page keeps its content (only the marks
    edits are written), its places are refused with a reason, and the other pages go on."""
    monkeypatch.setenv('APPLY_TEST_LOSE_ENTRY', '1')
    runs = [{'lang': 'en-US', 'text': 'The city of Heiankyo was the capital.'}]
    src, out, log, v = apply_verify(tmp_path, runs, [part(1, 0, 12, 19, 'ja-Latn')])
    lp = log['language_parts']
    assert lp['split'] == 0 and lp['refused'] == {"the text's tag entry moved before the split was written": 1}
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == [] and v['index']['dangling'] == 0
    assert not any(f['op'].startswith('fix_language_parts') for f in log['failed'])


def test_hawaiian_lines_on_page_read_pages_are_tagged_whole(tmp_path):
    """L6 of 03: on a page read whole (page readings), an element whose words are mostly Hawaiian-shape gets /Lang haw on
    itself; an English line, and a page not read, stay as they are."""
    src = langpdf.build(
        str(tmp_path / 'h.pdf'),
        [{'text': 'Ua hele mai ka wahine i ka hale'}, {'text': 'The house stood on the hill above the bay'}],
    )
    w = tmp_path / 'wo.json'
    w.write_text(
        json.dumps(
            {
                'page_readings': [
                    {'page': 1, 'text': 'Ua hele mai ka wahine i ka hale The house stood on the hill above the bay'}
                ]
            }
        )
    )
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, w, out)
    run('verify.py', src, out)
    P = pikepdf.open(out)
    els = P.Root.StructTreeRoot.K[0].K
    assert str(els[0].get('/Lang')) == 'haw' and '/Lang' not in els[1]
    v = json.load(open(out + '.verify.json'))
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert v['language']['haw_elements'] == 1 and v['language']['all_match']  # review 08, H2: verify counts them
    el = json.load(open(out + '.log.json'))['haw_elements']['elements']
    assert (
        len(el) == 1 and el[0]['page'] == 1 and el[0]['text'].startswith('Ua hele mai')
    )  # listed for the Hawaiian reader
    w.write_text(json.dumps({}))
    out2 = str(tmp_path / 'out2.pdf')
    run('apply.py', src, w, out2)
    P2 = pikepdf.open(out2)
    assert '/Lang' not in P2.Root.StructTreeRoot.K[0].K[0]


def test_the_letter_guard_keeps_other_pacific_languages_untagged(tmp_path):
    """review 08, H2: a line with a word outside the English list that uses a letter Hawaiian lacks (te, whare, fiefia) is
    not Hawaiian, though most of its words have Hawaiian shape; a word the page reading corrected (an OCR misreading with
    rn for m) is read as the reading has it. Sentences written for the test (the reviewer's), not from any book."""
    lines = [
        {'text': 'He maunga he awa he moana. Ko te whare nui o te iwi.'},  # Māori
        {'text': 'Malo e lelei. Oku ou fiefia ke u alu ki he fale.'},  # Tongan (marks left out: Helvetica)
        {'text': 'He mea rnaikai loa ia no ka poe o ka aina.'},
    ]  # Hawaiian, with an OCR misreading
    src = langpdf.build(str(tmp_path / 'g.pdf'), lines)
    w = tmp_path / 'wo.json'
    w.write_text(
        json.dumps(
            {'page_readings': [{'page': 1, 'text': ' '.join(l['text'] for l in lines).replace('rnaikai', 'maikaʻi')}]}
        )
    )
    out = str(tmp_path / 'out.pdf')
    run('apply.py', src, w, out)
    P = pikepdf.open(out)
    els = P.Root.StructTreeRoot.K[0].K
    assert [str(e.get('/Lang', '')) for e in els] == ['', '', 'haw']
    log = json.load(open(out + '.log.json'))['haw_elements']
    assert log['tagged'] == 1 and log['ruled_out'] == 2


def test_the_letter_guard_on_words_and_pages():
    from lib import ocrwords, pagereads

    assert [
        ocrwords.not_hawaiian_letters(x)
        for x in ('te', 'whare', 'fiefia', 'ngangi', 'hale', 'kākou', 'kakoü', 'Häwaii', 'the', 'sulphates')
    ] == [True, True, True, True, False, False, False, False, False, True]
    assert [ocrwords.not_hawaiian_letters(x) for x in ('ʻāina’s', 'ʻāina-based', 'mī-gusui', 'Nyéléni')] == [
        False,
        False,
        True,
        True,
    ]
    haw = 'Aloha mai kākou. E hele ana au i ka hale kūʻai. He mea maikaʻi loa ia no ka poʻe o ka ʻāina.'.split() * 6
    mao = 'Kei te pēhea koe? Kia ora koe e hoa. He maunga, he awa, he moana. Ko te whare nui o te iwi.'.split() * 6
    assert pagereads.hawaiian_page(haw)[1] == 0 and pagereads.hawaiian_page(mao)[1] >= pagereads.FOREIGN_MAX
    assert pagereads.hawaiian_page(mao)[0] >= pagereads.SHARE_MIN  # the shape test alone would select it


def _lang_spans(e, par=None):
    if isinstance(e, pikepdf.Dictionary):
        if e.get('/S') == '/Span' and e.get('/Lang') is not None:
            yield e, par
        k = e.get('/K')
        for x in k if isinstance(k, pikepdf.Array) else [k] if isinstance(k, pikepdf.Dictionary) else []:
            yield from _lang_spans(x, e)


def test_a_tag_outside_the_tree_fails_all_content_tagged_alone(tmp_path):
    """review 12, L2 (Patrick's rule, review 10): a language Span its owner's /K no longer lists, its index entry pointing at
    the owner (the stale-index fault's shape), fails "All content tagged" and so the safety checks, the other four OK; a
    verify file written before `not_in_tree` existed reads OK."""
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    src = langpdf.build(
        str(tmp_path / 'src.pdf'),
        [
            {'lang': 'en-US', 'text': 'The city of Heiankyo was the capital.'},
            {'lang': 'en-US', 'text': 'Plain English text stays as it is.'},
        ],
    )
    wo = R / 'workorder.json'
    wo.write_text(json.dumps({'language_parts': {'parts': [part(1, 0, 12, 19, 'ja-Latn')]}}))
    out = str(R / 'book.pdf')
    run('apply.py', src, wo, out)
    pdf = pikepdf.open(out, allow_overwriting_input=True)
    sp, par = next(_lang_spans(pdf.Root.StructTreeRoot))
    par.K = pikepdf.Array([x for x in par.K if not (isinstance(x, pikepdf.Dictionary) and x.objgen == sp.objgen)])
    nums = pdf.Root.StructTreeRoot.ParentTree.Nums
    for j in range(1, len(nums), 2):
        if isinstance(nums[j], pikepdf.Array):
            nums[j] = pikepdf.Array(
                [par if isinstance(x, pikepdf.Dictionary) and x.objgen == sp.objgen else x for x in nums[j]]
            )
    pdf.save(out)
    run('verify.py', src, out)
    run('report.py', R, A, '--keep')
    assert json.load(open(out + '.verify.json'))['language']['not_in_tree'] == 1
    g = json.load(open(R / 'record.json'))['glance']
    assert [s['what'] for s in g['safety'] if not s['ok']] == ['all content tagged or decoration'] and g[
        'safety_ok'
    ] is False
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert any(
        l.startswith('| All content tagged') and '1 language tag not in the tag tree' in l for l in md.splitlines()
    )
    v = json.load(open(out + '.verify.json'))
    del v['language']['not_in_tree']
    json.dump(v, open(out + '.verify.json', 'w'))
    run('report.py', R, A, '--keep')
    g = json.load(open(R / 'record.json'))['glance']
    assert all(s['ok'] for s in g['safety']) and g['safety_ok'] is True


def _refused_report(tmp_path, places, refused=None):
    """A finished run whose log says the executor refused these language-tag places; review.md and review.html rebuilt."""
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    src = langpdf.build(
        str(tmp_path / 'src.pdf'), [{'lang': 'en-US', 'text': 'The idea of mono no aware and the koan text.'}]
    )
    wo = R / 'workorder.json'
    wo.write_text(json.dumps({'language_parts': {'parts': [part(1, 0, 11, 20, 'ja-Latn')]}}))
    out = str(R / 'book.pdf')
    run('apply.py', src, wo, out)
    run('verify.py', src, out)
    lg = json.load(open(out + '.log.json'))
    lp = lg.setdefault('language_parts', {})
    lp['refused'] = refused or {'the page would look different': len(places)}
    lp['refused_places'] = places
    json.dump(lg, open(out + '.log.json', 'w'))
    run('report.py', R, A, '--keep')
    return (R / 'review.md').read_text(encoding='utf-8'), (R / 'review.html').read_text(encoding='utf-8')


def test_refused_places_listed_under_their_reason(tmp_path):
    """review.md names each place the executor could not tag (its words, language and page) under the reason's count
    line, worded as the review page words the reason (#223); review.html shows them too, each marked as needing a person."""
    why = 'the page would look different'
    md, html = _refused_report(
        tmp_path,
        [
            {'page': 1, 'mcid': 0, 'why': why, 'text': 'mono no aware', 'lang': 'ja-Latn'},
            {'page': 1, 'mcid': 0, 'why': why, 'text': 'kōan', 'lang': 'ja-Latn'},
        ],
    )
    lines = md.splitlines()
    i = lines.index('- A tag here would change how the page looks: 2')
    assert f'- {why}: 2' not in lines  # apply.py's own words stay in the record only
    assert lines[i + 1 : i + 3] == [
        '  - "mono no aware" (Japanese (Romanized)) · PDF 1',
        '  - "kōan" (Japanese (Romanized)) · PDF 1',
    ]
    assert '**Not placed by the pipeline (2):**' in md and 'more, in' not in md
    dot = r'<span class="dot" aria-hidden="true"></span><span class="vh">Needs a person: </span>'
    assert re.search(
        r'<li[^>]*>A tag here would change how the page looks: 2<ul><li[^>]*class="need"[^>]*>'
        + dot
        + r'"mono no aware" \(Japanese \(Romanized\)\) · <a [^>]*>PDF&nbsp;1</a></li>'
        r'<li[^>]*class="need"[^>]*>'
        + dot
        + r'"kōan" \(Japanese \(Romanized\)\) · <a [^>]*>PDF&nbsp;1</a></li></ul></li>',
        html,
    ), 'a nested list in review.html'
    assert (
        '**Needs a person:** ' in md and ' deferred by the pipeline, including 2 language tags not placed · ' in md
    )  # counted in the Overview


def test_refused_places_past_twenty_point_to_the_record(tmp_path):
    why = 'the page would look different'
    md, _ = _refused_report(
        tmp_path, [{'page': 1, 'mcid': 0, 'why': why, 'text': f'word{i}', 'lang': 'ja-Latn'} for i in range(25)]
    )
    shown = [l for l in md.splitlines() if l.startswith('  - "word')]
    assert (
        len(shown) == 20 and "  - and 5 more, listed in the run's record" in md
    )  # round 18: no file names in review.md
    (tmp_path / 'b').mkdir()
    md, _ = _refused_report(tmp_path / 'b', [{'page': 1, 'mcid': 0, 'why': why}], refused={why: 230})
    assert '  - a run whose words were not recorded · PDF 1' in md
    assert "  - and 229 more (the run's record keeps only the first 200 places)" in md


def test_refused_whole_run_records_its_words(tmp_path):
    """A whole-run tag refused (here: under an element with its own spoken text) keeps the run's words and language for
    review.md, as a refused part does."""
    t = 'The city of Heiankyo was the capital.'
    src, out, log, v = apply_verify(
        tmp_path,
        [{'text': t, 'actual_text': t.replace('Heiankyo', 'Heian-kyo')}],
        [part(1, 0, 0, len(t) - 1, 'ja-Latn')],
    )
    assert log['language_parts']['refused_places'] == [
        {
            'page': 1,
            'mcid': 0,
            'why': 'under an element with its own spoken or alt text',
            'text': t,
            'lang': 'ja-Latn',
            'source': 'other',
        }
    ]  # review 25 C: a v1 part names no word form


def test_the_new_language_tags_are_written_and_checked(tmp_path):
    """#137, round 11: tags added to the table (Central Bikol, Balinese, Javanese in Latin script) go through the work-order
    check, apply.py writes them and verify.py finds each where it was put; the review page names them (no code alone)."""
    from lib import langtag

    runs = [
        {'lang': 'en-US', 'text': 'The word maray means good.'},
        {'lang': 'en-US', 'text': 'They sang kidung and tembang.'},
    ]
    parts = [part(1, 0, 9, 14, 'bcl'), part(1, 1, 9, 15, 'ban'), part(1, 1, 20, 27, 'jv-Latn')]
    tmp = {'language_parts': {'parts': parts}}
    dropped = workorder_check.check_language_parts(tmp, 10)
    assert dropped == [] and len(tmp['language_parts']['parts']) == 3
    src, out, log, v = apply_verify(tmp_path, runs, parts)
    lp = log['language_parts']
    lg = v['language']
    assert not lp['refused'] and sorted(s['lang'] for s in lp['spans']) == ['ban', 'bcl', 'jv-Latn'], lp
    assert lg['spans_written'] == 3 and lg['all_match'], lg
    assert [langtag.name(t) for t in ('bcl', 'ban', 'jv-Latn')] == [
        'Central Bikol',
        'Balinese',
        'Javanese (Latin script)',
    ]


def test_a_one_byte_curly_quote_before_the_split_counts_as_one_character(tmp_path):
    """Review 19 §5 (cadaverous PDF 260): a single-byte font whose code 0x93 draws one glyph that reads as one character
    ("“", WinAnsi), before the split points. The code count matches the characters (split_run's expect_n accepted), both
    places are tagged, and verify matches them. (PDF 260's two refusals came from pdfium placing one glyph on another
    sub-pixel once a Tj is cut into several, at verify's scale: not from the count, and not testable with a stock font.)"""
    runs = [{'body': ['(Yamamoto, \\223Kokawadera engi emaki\\224 to ky\\363setsu, 480.) Tj']}]
    text = 'Yamamoto, “Kokawadera engi emaki” to kyósetsu, 480.'
    a, b = text.index('engi emaki'), text.index('kyósetsu')
    parts = [part(1, 0, a, a + len('engi emaki') - 1, 'ja-Latn'), part(1, 0, b, b + len('kyósetsu') - 1, 'ja-Latn')]
    src, out, log, v = apply_verify(tmp_path, runs, parts)
    lp = log['language_parts']
    assert lp['split'] == 2 and not lp['refused'], lp
    assert sorted(s['text'] for s in lp['spans']) == ['engi emaki', 'kyósetsu']
    assert v['language']['all_match'] and v['language']['spans_written'] == 2
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
