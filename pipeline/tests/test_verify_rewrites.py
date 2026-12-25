"""verify.py's check of logged OCR rewrites (#49, #173, #215), on characters made by hand: review 10's F3 and F10 cases."""
import ast, collections, difflib, os

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'verify.py')

def _check():
    tree = ast.parse(open(SRC, encoding='utf-8').read())
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and (n.name.startswith('_rewritten') or n.name == '_as_fixed')]
    g = {'collections': collections, 'difflib': difflib, 'FONTMAP': {}, 'REWRITE_AT': {}}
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

def test_a_pair_is_made_at_its_logged_run_only():                  # review 10 F10: "MEE x MEE" -> "MEE x 博"
    c = _check(); a = [(None, 0, 'MEE '), (None, 1, 'x '), (None, 2, 'MEE '), (None, None, '1')]
    b = [(0, 'MEE '), (1, 'x '), (5, '博 '), (None, '1')]
    assert c(a, b, [['MEE ', '博 ']], at=[[None, 2]])                # apply wrote the second MEE: passes
    assert not c(a, b, [['MEE ', '博 ']], at=[[None, 0]])            # the log says the first: the second changed unlogged
    assert c(a, b, [['MEE ', '博 ']])                                # an old log (no places): matched by text only, as before

def test_a_pair_is_used_once():
    assert not _check()([(0, 'MEE '), (2, 'MEE '), (None, '1')], [(0, '博 '), (5, '博 '), (None, '1')], [['MEE ', '博 ']])

def test_a_form_run_and_a_page_run_with_the_same_mcid_are_told_apart():
    c = _check(); a = [(None, 0, 'Hana '), (12, 0, 'Hana ')]; b = [(None, 0, 'Hana '), (12, 0, 'Hāna ')]
    assert c(a, b, [['Hana ', 'Hāna ']], at=[[12, 0]]) and not c(a, b, [['Hana ', 'Hāna ']], at=[[None, 0]])

def _fn(path, name, g):
    tree = ast.parse(open(path, encoding='utf-8').read())
    exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.Assign)) and (getattr(n, 'name', None) == name or
                 any(getattr(t, 'id', None) == 'FORM_GEN' for t in getattr(n, 'targets', [])))], type_ignores=[]), path, 'exec'), g)
    return g[name]

def test_apply_and_verify_key_a_form_as_plumb_fix_does():
    """review 10 F11: apply.py's skey, verify.py's _skey and lib/plumb_fix's `mcs` give one key for each form (a direct stream, plumb_fix's DIRECT, can't arise through pikepdf)."""
    import pikepdf
    from lib import plumb_fix
    root = os.path.dirname(SRC)
    skey = _fn(os.path.join(root, 'apply.py'), 'skey', {})
    vkey = _fn(SRC, '_skey', {'pikepdf': pikepdf, 'plumb_fix': plumb_fix})
    pdf = pikepdf.new(); form = pikepdf.Stream(pdf, b'')
    assert form.objgen[0] > 0                         # pikepdf numbers every stream (PDF has no direct streams): never DIRECT here
    assert skey(form) == vkey(form) == form.objgen[0] and vkey(None) is None and vkey(pikepdf.Dictionary()) is None

def test_an_old_log_with_pairs_out_of_drawing_order_passes_run_by_run():
    """A log with no places (before ocr_text_rewritten_at), its pairs logged out of drawing order by two steps on one page
    (Sample T38's old outputs): with the runs unchanged, each run is matched by itself, every space kept."""
    c = _check(); a = [(0, 'Tnag '), (1, 'x '), (2, 'MEE '), (None, '12')]
    b = [(0, 'Tang '), (1, 'x '), (2, '博 '), (None, '12')]
    assert c(a, b, [['MEE ', '博 '], ['Tnag ', 'Tang ']])                     # out of order: passes run by run
    assert not c(a, [(0, 'Tang'), (1, 'x '), (2, '博 '), (None, '12')], [['MEE ', '博 '], ['Tnag ', 'Tang ']])   # a space lost
    assert not c(a, [(0, 'Tang '), (1, 'x '), (2, 'MEE '), (None, '12')], [['MEE ', '博 '], ['Tnag ', 'Tang '], ['x ', 'y ']][:1])
    long_ = 'word ' * 600                                                       # a whole paragraph in one run: no recursion limit
    assert c([(0, long_ + 'Tnag ')], [(0, long_ + 'Tang ')], [['Tnag ', 'Tang ']])

def test_an_old_log_whose_runs_take_a_shorter_pair_first_passes():  # Sample T38 page 224: "鎮" pairs and one "鎮西" pair
    c = _check(); a = [(0, '鎮'), (1, '鎮西'), (2, '鎮')]; b = [(0, '鎭'), (1, '鎭西'), (2, '鎭')]
    assert c(a, b, [['鎮', '鎭'], ['鎮西', '鎭西'], ['鎮', '鎭']])
    assert not c(a, b, [['鎮', '鎭'], ['鎮西', '鎭西']])            # one "鎮" changed with no pair left for it

def test_same_run_reverse_log_order_and_word_edge_guard():
    """review 12 §0b (inorder.py): two pairs logged out of drawing order inside the same run pass when placed there;
    a pair whose old text appears only inside a longer Latin word ('the' inside 'therapist') fails on both placed and
    unplaced paths, while touching CJK/OCR runs without spaces still pass."""
    c = _check()
    # same run, reverse log order (two steps rewriting two operators of one run)
    assert c([(0, 'MEE XY '), (None, '1')], [(0, '博 物 '), (None, '1')], [['XY', '物'], ['MEE', '博']], at=[[None, 0], [None, 0]])
    # different runs, reverse log order with places (same and renumbered MCIDs)
    assert c([(0, 'MEE '), (1, 'XY '), (None, '1')], [(0, '博 '), (1, '物 '), (None, '1')], [['XY', '物'], ['MEE', '博']], at=[[None, 1], [None, 0]])
    assert c([(0, 'MEE '), (1, 'XY '), (None, '1')], [(5, '博 '), (6, '物 '), (None, '1')], [['XY', '物'], ['MEE', '博']], at=[[None, 1], [None, 0]])
    # place naming a run the original lacks fails
    assert not c([(0, 'MEE '), (None, '1')], [(0, '博 '), (None, '1')], [['MEE', '博']], at=[[None, 9]])
    # longer-word guard: "the" -> "thé" must not match inside "therapist" (placed or unplaced)
    assert not c([(0, 'therapist '), (1, 'x'), (None, '1')], [(5, 'thérapist '), (6, 'x'), (None, '1')], [['the', 'thé']])
    assert not c([(0, 'therapist '), (1, 'x'), (None, '1')], [(0, 'thérapist '), (1, 'x'), (None, '1')], [['the', 'thé']], at=[[None, 0]])
    # #224: a word the OCR drew in pieces inside one run: apply.py notes that the pair is part of a longer word, and only then
    assert c([(0, 'the qnick fox ')], [(0, 'the quick fox ')], [['qn', 'qu']], at=[[None, 0, True]])
    assert not c([(0, 'the qnick fox ')], [(0, 'the quick fox ')], [['qn', 'qu']], at=[[None, 0]])
    assert not c([(0, 'the qnick fox ')], [(0, 'thé quick fox ')], [['qn', 'qu']], at=[[None, 0, True]])
    # touching OCR runs with no space between them still match at run boundaries
    assert c([(0, 'MEE'), (1, 'XY'), (None, '1')], [(5, '博'), (6, '物'), (None, '1')], [['MEE', '博'], ['XY', '物']])
    # artifact or unmarked text changed still fails
    assert not c(A, [(0, 'Tang '), (1, '博物館 '), (2, 'the '), (None, 'therapist '), (None, '13')], RW)
    assert not c(A, [(0, 'Tang '), (1, '博物館 '), (2, 'the '), (None, 'therapists '), (None, '12')], RW)
