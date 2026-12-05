"""verify.py's check of logged OCR rewrites (#49, #173, #215), on characters made by hand: review 10's F3 cases."""
import ast, collections, difflib, os

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'verify.py')

def _check():
    tree = ast.parse(open(SRC, encoding='utf-8').read())
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('_rewritten', '_rewritten_in_order', '_as_fixed')]
    g = {'collections': collections, 'difflib': difflib, 'FONTMAP': {}}
    exec(compile(ast.Module(body=fns, type_ignores=[]), 'verify', 'exec'), g)
    def check(a, b, pairs, at=None):
        g['REWRITES'] = {1: pairs}; g['REWRITE_AT'] = {1: at} if at is not None else {}
        return g['_rewritten'](1, chars(a), chars(b))
    return check

def chars(runs):
    """runs: [(MCID or None, text)] or [(stream, MCID, text)]: one character each."""
    out = []
    for r in runs:
        s, m, t = r if len(r) == 3 else (None,) + tuple(r)
        out += [{'mcid': m, 'mcs': s, 'text': ch} for ch in t]
    return out

A = [(0, 'Tang '), (1, 'MEE '), (2, 'the '), (3, 'therapist '), (None, '12')]
RW = [['MEE ', '博物館 ']]

def test_a_logged_rewrite_with_a_run_made_an_artifact_passes():
    assert _check()(A, [(0, 'Tang '), (1, '博物館 '), (2, 'the '), (None, 'therapist '), (None, '12')], RW)

def test_a_logged_rewrite_with_its_run_split_by_a_language_tag_passes():
    assert _check()(A, [(0, 'Tang '), (7, '博物'), (8, '館 '), (2, 'the '), (3, 'therapist '), (None, '12')], RW)

def test_a_space_added_inside_a_run_fails():                       # review 10 F3: "therapist" -> "the rapist"
    assert not _check()(A, [(0, 'Tang '), (1, '博物館 '), (2, 'the '), (9, 'the rapist '), (None, '12')], RW)

def test_two_runs_joined_without_their_space_fails():              # F3: "the " + "therapist " -> "thetherapist "
    assert not _check()(A, [(0, 'Tang '), (1, '博物館 '), (9, 'thetherapist '), (None, '12')], RW)

def test_a_space_taken_out_with_no_pair_fails():                   # F3: "a b" -> "ab", MCIDs changed and unchanged
    c = _check()
    assert not c([(0, 'a b'), (1, 'c')], [(0, 'ab'), (2, 'c')], [['zz', 'yy']])
    assert not c([(0, 'a b'), (1, 'c')], [(0, 'ab'), (1, 'c')], [['zz', 'yy']])

def test_runs_put_in_another_order_fail():
    assert not _check()(A, [(0, 'Tang '), (1, '博物館 '), (7, 'therapist '), (6, 'the '), (None, '12')], RW)

def test_a_pair_is_used_once():
    assert not _check()([(0, 'MEE '), (2, 'MEE '), (None, '1')], [(0, '博 '), (5, '博 '), (None, '1')], [['MEE ', '博 ']])
