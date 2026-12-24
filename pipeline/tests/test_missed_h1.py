"""apply.py's op_missed_h1 (212b L3): an auto-tagged heading left as a second H1 takes the level the AI gave to headings of the same kind
on its page. Made-up books: page 1 holds the title, page 2 chapter headings the auto-tagger made H1 too."""
import json

import pikepdf

from test_backmatter import book
from test_contents_lines import doc, walk
from test_hyphens import run

HEADS = [('First Harbor', 14), ('Second Harbor', 14), ('Third Harbor', 14)]


def case(tmp_path, heads=HEADS, retype=None, ai=None, role='intake', wo=None, page=2):
    """(how many H1, H2 and H3 the result has, {text: level given by the rule}, the verify file). heads: (text, size) of the H1s on page 2 (the last one on `page`); retype and ai:
    {text: level} in the work order, and in the AI's own order kept beside a reviewed one."""
    src, out, w = str(tmp_path / 'b.pdf'), str(tmp_path / 'out.pdf'), tmp_path / 'workorder.json'
    blocks = [{'S': 'H1', 'text': 'The Harbor Book', 'page': 1}, {'S': 'P', 'text': 'Body text of page 1', 'page': 1}]
    for i, (t, _s) in enumerate(heads):
        p = page if i == len(heads) - 1 else 2
        blocks += [{'S': 'H1', 'text': t, 'page': p}, {'S': 'P', 'text': f'Body text under heading {i + 1}', 'page': p}]
    book(src, 3, blocks)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        for t, s in heads:
            for p in pdf.pages:
                c = p.Contents.read_bytes(); line = b'(' + t.encode() + b') Tj'
                if line in c: p.Contents.write(c.replace(line, b'/F1 %d Tf ' % s + line + b' /F1 10 Tf'))
        pdf.save(src)
    with pikepdf.open(src) as pdf:
        at = dict(zip(['The Harbor Book'] + [t for t, _s in heads], (f'{e.objgen[0]} {e.objgen[1]}' for e in walk(doc(pdf)) if e.S == '/H1')))
    def order(x): return {'retype': [{'obj': at[t], 'type': k} for t, k in x.items()]}
    w.write_text(json.dumps({**order(retype or {}), **(wo or {}), **({'reviewed_by': 'Kim'} if ai is not None else {})}))
    if ai: (tmp_path / 'workorder.ai.json').write_text(json.dumps(order(ai)))
    args = [f'--role={role}'] if role else []
    run('apply.py', src, w, out, *args); run('verify.py', src, out, *args)
    log, ver = json.load(open(out + '.log.json')), json.load(open(out + '.verify.json'))
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and not log['failed']
    said = {x['text']: x['to'] for x in log.get('missed_h1') or []}
    return [ver['headings']['counts'].get(f'H{i}', 0) for i in (1, 2, 3)], said, ver


def test_a_missed_heading_takes_the_level_of_its_kind(tmp_path):
    n, said, ver = case(tmp_path, retype={'First Harbor': 'H2', 'Second Harbor': 'H2'})
    assert n == [1, 3, 0] and said == {'Third Harbor': 'H2'} and ver['headings']['h1_pages'] == [1]


def test_left_alone_without_a_sure_neighbor(tmp_path):
    two = {'First Harbor': 'H2', 'Second Harbor': 'H2'}
    for i, kw in enumerate((dict(heads=HEADS[:2] + [('Third Harbor', 18)], retype=two),               # another size
                            dict(retype=two, page=3),                                                 # another page
                            dict(retype={'First Harbor': 'H2', 'Second Harbor': 'H3'}),               # two levels
                            dict(retype=two, role=None))):                                            # a publisher's own tags
        d = tmp_path / str(i); d.mkdir(); n, said, ver = case(d, **kw)
        assert n[0] == 2 and not said and len(ver['headings']['h1_pages']) == 2, kw


def test_a_decided_heading_stays(tmp_path):
    two = {'First Harbor': 'H2', 'Second Harbor': 'H2'}
    for i, kw in enumerate((dict(retype={**two, 'Third Harbor': 'H1'}),                               # the AI named it H1
                            dict(retype=two, ai={**two, 'Third Harbor': 'H2'}),                       # a person turned the AI's change down
                            dict(retype=two, ai={}))):                                                # reviewed, and the AI's own order isn't kept
        d = tmp_path / str(i); d.mkdir(); n, said, _v = case(d, **kw)
        assert n == [2, 2, 0] and not said, kw
    d = tmp_path / 'reviewed'; d.mkdir(); n, said, _v = case(d, retype=two, ai=two)                   # reviewed, and no one had named it
    assert n == [1, 3, 0] and said == {'Third Harbor': 'H2'}
