"""The review page, its whole script run in node on a small document (page_dom.js), for tests of what a person does on it.

served(folder)          the page and its data as the server sends them for a small book
run(folder, page, data, steps)
                        the page with this data, then the steps: the body of an async function at the end of the page's script, so it can read
                        the page's own names (state, LADD, …) beside `page`, the test's hands. What it returns comes back.
"""

import hashlib
import json
import os
import re
import subprocess

import pytest
from review import core
from test_dates import js_runner
from test_review_draft import FINISH, call, start
from test_synthetic import figure_pdf
from test_synthetic import run as pipeline_step

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = re.compile(r'<script[^>]*>(.*?)</script[^>]*>', re.S | re.I)
DATA = re.compile(r'const DATA = (\{.*?\});\n', re.S)


def served(folder) -> tuple[str, dict]:
    run_dir = folder / 'run'
    run_dir.mkdir()
    pdf = figure_pdf(folder / 'book.pdf')
    pipeline_step('audit.py', pdf, run_dir / '_audit')
    sha = hashlib.sha256(open(pdf, 'rb').read()).hexdigest()
    core.save(
        str(run_dir / 'workorder.ai.json'),
        {'schema': 'workorder/0.1', 'source': {'sha256': sha}, 'alt': [{'obj': '16 0', 'alt': 'A box'}]},
    )
    core.prepare(str(run_dir), str(pdf))
    port, thread = start(run_dir)
    try:
        page = call(port, '/')[1].decode('utf-8')
    finally:
        call(port, '/finish', FINISH)
        thread.join(5)
    return page, json.loads(DATA.search(page).group(1))


def run(folder, page: str, data: dict, steps: str):
    engine = js_runner()
    if engine is None or not os.path.basename(engine[0]).startswith('node'):
        pytest.skip('node does not run here')
    code = max(SCRIPT.findall(page), key=len)
    said = DATA.search(code).group(1)
    code = code.replace(said, json.dumps(data), 1)
    end = code.rindex('}')
    html = SCRIPT.sub('', page)
    with open(os.path.join(HERE, 'page_dom.js'), encoding='utf-8') as f:
        dom = f.read()
    program = (
        f'{dom}\ndocument.append(...parse({json.dumps(html)}));\n{code[:end]}\n'
        f'(async () => {{ {steps} }})().then(out => {{ console.log("\\n" + JSON.stringify(out ?? null)); process.exit(0); }}, e => {{ console.error(e.stack); process.exit(1); }});\n'
        f'{code[end:]}\nbootReview();'
    )
    path = os.path.join(str(folder), 'page.js')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(program)
    out = subprocess.run([engine[0], path], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-1500:]
    return json.loads(out.stdout.strip().splitlines()[-1])
