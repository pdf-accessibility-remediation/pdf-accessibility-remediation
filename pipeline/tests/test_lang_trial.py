"""Tests for #187 + H2: unified pre-review language trial pass inside review/core.py::dry_run()
and standalone kana/Hangul fallback prediction when trial_lang.json is absent."""

import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import langtrial, langresult
from review import core
import tests.langpdf as langpdf


def _make_sample(tmp_path):
    pdf = str(tmp_path / 'book.pdf')
    langpdf.build(
        pdf,
        [
            {'font': 'F2', 'text': '地獄と極楽'},  # MCID 0: pure kana+kanji run -> fixed kana rule (ja)
            {'font': 'F2', 'text': 'The term kami appears'},  # MCID 1: normal Latin run (taggable)
            {'font': 'F2', 'text': 'Heading with spoken', 'actual_text': 'Heading with spoken'},  # MCID 2: spoken text
        ],
        doc_lang='en',
    )
    lp = {
        'version': 3,
        'forms': [
            {'key': 'cjk|地獄と極楽', 'form': '地獄と極楽', 'tag': True, 'lang': 'ja'},
            {'key': 'unk|kami', 'form': 'kami', 'tag': False, 'lang': None, 'picked': []},
            {'key': 'unk|spoken', 'form': 'spoken', 'tag': False, 'lang': 'en'},
        ],
        'parts': [
            [1, 0, 0, 4, 0],
            [1, 1, 9, 12, 1],
            [1, 2, 13, 18, 2],
        ],
    }
    ai_wo = {'document': {'lang': 'en'}, 'language_parts': lp}
    R = str(tmp_path / 'run')
    os.makedirs(os.path.join(R, '_audit'), exist_ok=True)
    core.save(os.path.join(R, 'workorder.ai.json'), ai_wo)
    core.save(os.path.join(R, '_audit', 'digest.json'), {'source': {'file': 'book.pdf', 'pages': 1}})
    return R, pdf, ai_wo


def test_trial_workorder_enables_all_forms_with_non_doc_placeholder():
    ai = {
        'document': {'lang': 'fr'},
        'language_parts': {
            'version': 3,
            'forms': [
                {'key': 'a', 'form': 'foo', 'tag': False, 'lang': None, 'picked': ['1:0.0-2']},
                {'key': 'b', 'form': 'bar', 'tag': False, 'lang': 'fr-CA'},
                {'key': 'c', 'form': 'baz', 'tag': True, 'lang': 'ja-Latn'},
            ],
            'rows': [[1, [[0, 0, 2]], 0]],
        },
    }
    wo, lp = langtrial.trial_workorder(ai)
    assert [f['tag'] for f in lp['forms']] == [True, True, True]
    assert 'picked' not in lp['forms'][0]
    assert lp['forms'][0]['lang'] == 'de' and lp['forms'][1]['lang'] == 'de' and lp['forms'][2]['lang'] == 'ja-Latn'
    # Original ai must not be mutated
    assert ai['language_parts']['forms'][0]['tag'] is False


def test_dry_run_writes_trial_lang_once_and_caches_and_refreshes_on_ai_change(tmp_path, monkeypatch):
    R, pdf, ai_wo = _make_sample(tmp_path)
    calls = []
    real_run_apply = core.run_apply

    def counted_apply(p, wo, out, **kw):
        calls.append(wo)
        return real_run_apply(p, wo, out, **kw)

    monkeypatch.setattr(core, 'run_apply', counted_apply)
    monkeypatch.delenv('REVIEW_DRYRUN', raising=False)
    monkeypatch.setenv('APPLY_TEST_PIXEL_FAIL_RUN', '1:1')  # force pixel-diff refusal on MCID 1 ('kami')

    # First dry_run runs apply.py once and writes trial_lang.json
    res1 = core.dry_run(R, pdf)
    core.save(os.path.join(R, '_audit', 'dryrun.json'), res1)
    assert len(calls) == 1
    assert isinstance(res1.get('figure_moves'), list)
    assert os.path.isfile(os.path.join(R, langtrial.TRIAL_FILE))
    assert langtrial.valid(R, pdf, ai_wo)

    # Second dry_run hits cache (apply.py NOT run again)
    res2 = core.dry_run(R, pdf)
    assert len(calls) == 1 and res2 == res1

    # lang_untaggable reads trial_lang.json: sees kana rule (MCID 0), pixel-diff refusal (MCID 1), spoken text (MCID 2)
    items = [
        {
            'id': 'lang:0',
            'kind': core.LANG_KIND,
            'loc': ['language_parts', 'forms', 0],
            'context': {'form_key': 'cjk|地獄と極楽'},
        },
        {
            'id': 'lang:1',
            'kind': core.LANG_KIND,
            'loc': ['language_parts', 'forms', 1],
            'context': {'form_key': 'unk|kami'},
        },
        {
            'id': 'lang:2',
            'kind': core.LANG_KIND,
            'loc': ['language_parts', 'forms', 2],
            'context': {'form_key': 'unk|spoken'},
        },
    ]
    ut = core.lang_untaggable(R, R, {'pdf': pdf}, ai_wo, {}, items)
    assert ut['exact'] is True and ut['result'] is False
    assert ut['rows']['cjk|地獄と極楽'][0]['rule'] == 'ja'
    assert 'how the page looks' in ut['rows']['unk|kami'][0]['why']
    assert 'spoken text' in ut['rows']['unk|spoken'][0]['why'].lower()

    # Deleting trial_lang.json invalidates dry_run cache and regenerates it
    os.remove(os.path.join(R, langtrial.TRIAL_FILE))
    core.dry_run(R, pdf)
    assert len(calls) == 2 and os.path.isfile(os.path.join(R, langtrial.TRIAL_FILE))

    # Updating workorder.ai.json (as AI_RETRY=1 does) invalidates both caches and refreshes trial_lang.json
    ai_wo2 = json.loads(json.dumps(ai_wo))
    ai_wo2['document']['title'] = 'Retried Title'
    core.save(os.path.join(R, 'workorder.ai.json'), ai_wo2)
    assert not langtrial.valid(R, pdf, ai_wo2)
    core.dry_run(R, pdf)
    assert len(calls) == 3 and langtrial.valid(R, pdf, ai_wo2)


def test_review_dryrun_off_and_kana_fallback_prediction(tmp_path, monkeypatch):
    R, pdf, ai_wo = _make_sample(tmp_path)
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    res = core.dry_run(R, pdf)
    assert res['figure_moves'] is None and 'REVIEW_DRYRUN=off' in res['why']
    assert not os.path.exists(os.path.join(R, langtrial.TRIAL_FILE))

    # Without trial_lang.json, lang_untaggable still predicts the fixed kana rule on MCID 0 and spoken text on MCID 2
    items = [
        {
            'id': 'lang:0',
            'kind': core.LANG_KIND,
            'loc': ['language_parts', 'forms', 0],
            'context': {'form_key': 'cjk|地獄と極楽'},
        },
        {
            'id': 'lang:1',
            'kind': core.LANG_KIND,
            'loc': ['language_parts', 'forms', 1],
            'context': {'form_key': 'unk|kami'},
        },
        {
            'id': 'lang:2',
            'kind': core.LANG_KIND,
            'loc': ['language_parts', 'forms', 2],
            'context': {'form_key': 'unk|spoken'},
        },
    ]
    ut = core.lang_untaggable(R, R, {'pdf': pdf}, ai_wo, {}, items)
    assert ut['exact'] is False
    assert ut['rows']['cjk|地獄と極楽'][0]['rule'] == 'ja'
    assert 'unk|kami' not in ut['rows']
    assert 'spoken text' in ut['rows']['unk|spoken'][0]['why'].lower()
