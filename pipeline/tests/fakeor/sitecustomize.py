"""A fake OpenRouter for run_api.sh's subprocesses (#151 tests): on PYTHONPATH with FAKE_OR=<config.json>, every Python
process replaces urllib.request.urlopen (and time.sleep). Config: {"log": path (one line per chat call), "fail_language":
[1, 2] and "fail_page": [1] (which calls answer HTTP 500, or "fail_code", counted by kind across processes),"refuse_language", "cut_language",
"stop_language", "break_language" and "kill_language": [1] (which language calls answer with a tag that isn't one, are cut off after half their
word forms or "cut_after" of them, are interrupted as by Ctrl-C, get an answer that breaks off, or end the process at once), "language": "ja-Latn",
"page_text": a page reading, "doc_lang": the work order's document language (default en), "more_models": [ids listed
beside the two Claude ones], "price_mult": all prices times this, "prices": {a model id: its own}, "gets": path (one line per request that is no chat call:
its address, the key and the proxy of that process), "meanwhile": {"kind": "page", "n": 1, "write": path, "text": …} (that file is written while
this call is out)}. The work order request gets a minimal work order; a language request gets every item answered. No network, no key."""

import os

if os.environ.get('FAKE_OR'):
    import http.client, json, io, time, urllib.request, urllib.error

    _cfg = json.load(open(os.environ['FAKE_OR'], encoding='utf-8'))
    MODELS = [
        'anthropic/claude-sonnet-5.5',
        'anthropic/claude-sonnet-5.6',
        *(_cfg.get('more_models') or []),
    ]  # the steps don't all use the same default (#227)

    class _Resp(io.BytesIO):
        def __init__(self, d):
            super().__init__(json.dumps(d).encode())
            self.status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def getcode(self):
            return 200

        @property
        def headers(self):
            return {}

    def _urlopen(req, timeout=None, *a, **k):
        url = req.full_url if hasattr(req, 'full_url') else req
        if _cfg.get('gets') and getattr(req, 'data', None) is None:
            key = 'none' if os.environ.get('OPENROUTER_API_KEY') == 'none' else 'a-key'  # never the key itself
            with open(_cfg['gets'], 'a', encoding='utf-8') as f:
                f.write(f'{url} {key} {os.environ.get("https_proxy")}\n')
        if url.endswith('/models'):
            m_ = {
                i: float((_cfg.get('prices') or {}).get(i, _cfg.get('price_mult', 1))) for i in MODELS
            }  # review 29 M2: prices that rose since the run
            return _Resp(
                {
                    'data': [
                        {
                            'id': i,
                            'pricing': {'prompt': str(0.000002 * m_[i]), 'completion': str(0.00001 * m_[i])},
                            'architecture': {'input_modalities': ['text', 'image']},
                            'context_length': 1000000,
                            'top_provider': {'max_completion_tokens': 128000},
                            'supported_parameters': ['max_tokens'],
                        }
                        for i in MODELS
                    ]
                }
            )
        if url.endswith('/key'):
            return _Resp({'data': {'limit_remaining': 100}})
        if url.endswith('/credits'):
            return _Resp({'data': {'total_credits': 100, 'total_usage': 0}})
        body = json.loads(req.data)
        try:
            items = (
                json.loads(body['messages'][-1]['content']).get('items')
                if isinstance(body['messages'][-1]['content'], str)
                else None
            )
        except (ValueError, AttributeError):
            items = None
        content = body['messages'][-1]['content']
        page = (
            len(body['messages']) == 1
            and isinstance(content, list)
            and sum(1 for c in content if c.get('type') == 'image_url') == 1
            and body.get('max_tokens') == 8000
        )  # read_pages.py: one page image and its prompt
        kind = 'language' if items else 'page' if page else 'workorder'
        with open(_cfg['log'], 'a', encoding='utf-8') as f:
            f.write(json.dumps({'kind': kind, 'ids': [it['id'] for it in items or []], 'model': body['model']}) + '\n')
        n = sum(1 for l in open(_cfg['log'], encoding='utf-8') if f'"{kind}"' in l)
        meanwhile = _cfg.get('meanwhile') or {}
        if meanwhile.get('kind') == kind and meanwhile['n'] == n:
            with open(meanwhile['write'], 'w', encoding='utf-8') as f:
                f.write(meanwhile['text'])
        if (kind == 'language' and n in (_cfg.get('fail_language') or [])) or (
            kind == 'page' and n in (_cfg.get('fail_page') or [])
        ):
            code = _cfg.get('fail_code') or 500
            raise urllib.error.HTTPError(
                url, code, 'server error', {}, io.BytesIO(json.dumps({'error': {'message': f'fake {code}'}}).encode())
            )
        if kind == 'language':
            if n in (_cfg.get('break_language') or []):
                raise http.client.IncompleteRead(b'{"choices": [')
            if n in (_cfg.get('stop_language') or []):
                raise KeyboardInterrupt
            if n in (_cfg.get('kill_language') or []):
                os._exit(137)
            cut = n in (_cfg.get('cut_language') or [])
            tag = 'not a tag' if n in (_cfg.get('refuse_language') or []) else _cfg.get('language', 'ja-Latn')
            dec = [
                {'id': it['id'], 'lang': tag, 'confidence': 'high', 'why': 'language', 'evidence': 'x'} for it in items
            ]
            text = json.dumps({'decisions': dec})
            if cut:
                text = (
                    json.dumps({'decisions': dec[: _cfg.get('cut_after') or len(dec) // 2]})[:-2] + ', {"id": '
                )  # in the middle of the next answer
        elif kind == 'page':
            text = _cfg.get('page_text', 'Ua hele mai ka wahine i ka hale')  # a whole-page reading
        else:
            text = json.dumps(
                {
                    'schema': 'workorder/0.2',
                    'document': {'lang': _cfg.get('doc_lang', 'en'), 'title': 'Synthetic retry test'},
                }
            )  # doc_lang: review 33 F1
        return _Resp(
            {
                'model': body['model'],
                'choices': [
                    {'message': {'content': text}, 'finish_reason': 'length' if kind == 'language' and cut else 'stop'}
                ],
                'usage': {'prompt_tokens': 900, 'completion_tokens': 100, 'cost': _cfg.get('cost', 0.004)},
            }
        )

    urllib.request.urlopen = _urlopen
    time.sleep = lambda s: None
