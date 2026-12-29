"""test_webapp_theme.py: the light or dark look (review/theme.py, webapp/theme.js) and "Dark mode" on the Settings
page (webapp/prefs.py, settings.js): the switch at the end of the title's row and on no other page; the choice saved, read back by a new start
of the app at another port, and already in every page as it is sent; no choice follows the computer; "Reset to defaults"
leaves it alone; the review page's own server; both dark blocks of every stylesheet the same. No book, no model, no paid
call.

    python -m pytest tests/test_webapp_theme.py -q
"""

import os, re, sys, json, subprocess
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from review import theme as TH, server as RS  # noqa: E402
from webapp import config, prefs as PF, home as HM, server as W  # noqa: E402
from test_webapp import setup, settings, app, get, unver  # noqa: E402,F401
from test_webapp_onestep import PAGES  # noqa: E402
from test_dates import js_file_cmd  # noqa: E402
from test_review_draft import R, start, call  # noqa: E402,F401

JS = {'Content-Type': 'application/json'}
read = lambda *p: open(os.path.join(HERE, *p), encoding='utf-8').read()


def choose(port, v):
    return get(port, '/api/settings/theme', method='POST', headers=JS, body=json.dumps({'theme': v}))


def html_tag(b):
    return re.search(r'<html[^>]*>', unver(b)).group(0)


# ------------------------------------------------------------------ the choice
def test_the_choice_is_saved_and_a_new_start_reads_it(setup):
    s = settings(setup)
    p = config.theme_path(s)
    assert TH.read(p) is None and not os.path.exists(p)  # never used: as the computer is set
    for v in ('dark', 'light'):
        assert PF.set_theme(s, v) == (v, None)
        assert TH.read(config.theme_path(config.load(str(setup / 'app.json'), environ={}))) == v
    assert PF.set_theme(s, None) == (None, None) and not os.path.exists(p)
    assert PF.set_theme(s, None) == (None, None)  # nothing to clear: no error


def test_the_choice_is_no_setting_of_a_run_and_never_in_the_log(setup):
    """The saved settings, the app's fingerprint and "Changes Made Here" know nothing of it, so an older version of the app
    still reads every saved setting, and a switch never pushes a changed limit off the page."""
    s = settings(setup)
    PF.change(s, 'limits.per_book_usd', 80)
    saved = read(config.chosen_path(s))
    sha = s['sha']
    PF.set_theme(s, 'dark')
    assert read(config.chosen_path(s)) == saved and len(PF.read_log(s)) == 1
    s2 = config.load(str(setup / 'app.json'), environ={})
    assert s2['sha'] == sha and s2['chosen_problem'] is None and config.get(s2, 'limits.per_book_usd') == 80


@pytest.mark.parametrize('v', ['Dark', '', 'auto', 1, True, ['dark'], {'theme': 'dark'}, 'dark" onload="x'])
def test_any_other_value_is_refused_and_nothing_is_written(setup, v):
    s = settings(setup)
    kept, why = PF.set_theme(s, v)
    assert kept is None and why == 'Dark mode can only be on or off.' and not os.path.exists(config.theme_path(s))


@pytest.mark.parametrize(
    'text', ['', '{', '[]', '"dark"', '{"theme": "blue"}', '{"theme": ["dark"]}', '{"theme": "dark\\" x=\\""}', '{}']
)
def test_a_file_that_cannot_be_used_is_no_choice(tmp_path, text):
    p = tmp_path / 't.json'
    p.write_text(text)
    assert TH.read(str(p)) is None
    p.write_bytes(b'\xff\xfe')
    assert TH.read(str(p)) is None
    assert TH.read(None) is None and TH.read('') is None and TH.read(str(tmp_path)) is None


def test_a_page_is_dressed_once_and_only_with_a_choice():
    page = f'<!doctype html><html lang="en"><head>{TH.SCHEME}</head><body>&lt;html</body></html>'
    assert TH.dress(page, None) == page and TH.dress(page, 'blue') == page
    d = TH.dress(page, 'dark')
    assert (
        d.startswith('<!doctype html><html data-theme="dark" lang="en"><head><meta name="color-scheme" content="dark">')
        and d.count('data-theme') == 1
    )
    assert (
        TH.dress('<!DOCTYPE html>\n<title>x</title>', 'light')
        == '<!DOCTYPE html><html data-theme="light">\n<title>x</title>'
    )
    assert TH.dress('<p>x</p>', 'light') == '<html data-theme="light"><p>x</p>'


# ------------------------------------------------------------------ the switch
def test_the_switch_is_on_the_settings_page_and_nowhere_else(app):
    """Patrick, 2026-12-24: moved from the home page, which keeps "Settings" alone at its right."""
    st, b, h = get(app['port'], '/settings')
    page = unver(b)
    bar = page[page.index('<header') : page.index('</header>')]
    b = bar[bar.index('</h1>') + 5 :]  # after the house and the title
    assert bar.index('href="/"') < bar.index('<h1>Settings</h1>')
    assert b.startswith(
        '<button type="button" class="pp-btn hd-home st-theme" id="st-theme" role="switch" aria-checked="false" title="Switch to dark mode">'
    )
    assert b.count('<svg') == 2 and b.count('aria-hidden="true"') == 2 and b.count('<button') == 1
    assert (
        '<span class="vh">Dark mode</span></button>' + HM.call('theme') in b
    )  # its name never changes; its state is set before the first frame
    assert 'id="st-theme-err" hidden' in page and page.count('id="st-theme"') == 1
    assert (
        page.index('src="/app/settings.js"') < page.index('</head>')
        and W._sha('Pdfrem.theme()') in h['Content-Security-Policy']
    )
    assert {'/', '/?view=batches'} <= set(PAGES)
    for p in PAGES + ('/run/book/r1/checks',):
        if p != '/settings':
            assert 'st-theme' not in unver(get(app['port'], p)[1]), p
    assert 'function theme(' not in read('webapp', 'home.js')


def test_the_switch_shows_the_saved_choice(setup):
    s = settings(setup)
    PF.set_theme(s, 'dark')
    assert 'role="switch" aria-checked="true" title="Switch to light mode"' in PF.page(s)
    PF.set_theme(s, 'light')
    assert 'role="switch" aria-checked="false" title="Switch to dark mode"' in PF.page(s)


def test_every_icon_is_a_whole_picture():
    """The browser says nothing about a broken icon: it just isn't there."""
    import xml.etree.ElementTree as ET

    icons = {n: v for n, v in vars(HM).items() if isinstance(v, str) and v.startswith('<svg')}
    assert {'SUN', 'MOON', 'TRASH', 'GEAR'} <= set(icons)
    for n, v in icons.items():
        e = ET.fromstring(v)
        assert e.tag == 'svg' and e.get('viewBox') and len(e) and e.get('aria-hidden') == 'true', n


# ------------------------------------------------------------------ every page
def test_every_page_has_the_choice_as_it_is_sent(app):
    port = app['port']
    pages = PAGES + ('/settings', '/run/book/r1/checks')
    accept = {'Accept': 'text/html'}
    for p in pages + ('/no/such/page',):
        b = get(port, p, headers=accept)[1]
        page = unver(b)
        assert 'data-theme' not in page and TH.SCHEME in page, p  # never used: the computer's setting
        assert page.split('</head>')[0].count('<script src="/app/theme.js"></script>') == 1, p
    for v in ('dark', 'light'):
        st, b, _ = choose(port, v)
        assert (st, json.loads(b)) == (200, {'theme': v})
        for p in pages + ('/no/such/page',):
            page = unver(get(port, p, headers=accept)[1])
            assert f'data-theme="{v}"' in html_tag(page) and page.count('data-theme=') == 1, p
            assert f'<meta name="color-scheme" content="{v}">' in page.split('</head>')[0], p
            assert page.index('<html') < page.index('<head') if '<head' in page else True, p
    assert open(app['R'] / 'review.html').read().count('data-theme') == 0  # the run's own files are never changed
    assert json.loads(choose(port, None)[1]) == {'theme': None} and 'data-theme' not in unver(get(port, '/')[1])
    st, b, _ = choose(port, 'blue')
    assert st == 400 and json.loads(b)['error'] == 'Dark mode can only be on or off.'


def test_the_choice_needs_the_apps_own_page(app):
    st, _, _ = get(
        app['port'],
        '/api/settings/theme',
        method='POST',
        headers={**JS, 'Origin': 'http://example.org'},
        body='{"theme": "dark"}',
    )
    assert st == 403 and 'data-theme' not in unver(get(app['port'], '/')[1])


def test_reset_to_defaults_leaves_the_look_alone(app):
    """Patrick, 2026-12-22: only the switch changes the look. The reset neither changes nor mentions it."""
    port = app['port']
    reset = lambda: json.loads(get(port, '/api/settings/reset', method='POST', headers=JS, body='{}')[1])
    for v in ('dark', 'light'):
        choose(port, v)
        d = reset()
        assert d['changed'] == 0 and 'theme_reset' not in d
        assert f'data-theme="{v}"' in html_tag(get(port, '/')[1])
        page = unver(get(port, '/settings')[1])
        assert f'aria-checked="{"true" if v == "dark" else "false"}"' in page
    main = page[page.index('<main') :]
    assert 'ark mode' not in main.lower() and 'Every change to a box is recorded' in main
    js = read('webapp', 'settings.js')
    reset_js = js[js.index("reset.addEventListener('click'") : js.index('// "Dark mode"')]
    assert 'theme' not in reset_js.lower() and 'look' not in reset_js


# ------------------------------------------------------------------ the review page's own server
def test_the_review_page_has_the_choice_too(tmp_path, monkeypatch):
    p = tmp_path / 'settings-theme.json'
    page = read('review', 'page.html')
    monkeypatch.delenv('APP_THEME_FILE', raising=False)
    assert RS.in_look(page) == page  # started by hand: the computer's setting
    monkeypatch.setenv('APP_THEME_FILE', str(p))
    assert RS.in_look(page) == page and RS.in_look(b'x') == b'x'
    p.write_text('{"theme": "dark"}')
    d = RS.in_look(page)
    assert (
        '<html data-theme="dark" lang="en">' in d
        and '<meta name="color-scheme" content="dark">' in d
        and d.count('<style>') == page.count('<style>')
    )
    old = RS.in_look(
        b'<!doctype html><html lang="en"><head><style>:root{--bg:#fff}</style></head><body>x</body></html>'
    )  # a report made before
    assert (
        old.index('--bg:#fff') < old.index(':root[data-theme="dark"]') < old.index('</head>')
        and '<html data-theme="dark"' in old
    )


def test_the_review_server_reads_it_at_every_request(R, tmp_path, monkeypatch):
    p = tmp_path / 'settings-theme.json'
    monkeypatch.setenv('APP_THEME_FILE', str(p))
    port, t = start(R)
    first = lambda: call(port, '/')[1].decode()[:200]
    assert 'data-theme' not in first()
    p.write_text('{"theme": "light"}')
    assert '<html data-theme="light"' in first()
    p.write_text('{"theme": "dark"}')
    assert '<html data-theme="dark"' in first()


def test_an_open_review_page_asks_for_the_present_look(R, tmp_path, monkeypatch):
    p = tmp_path / 'settings-theme.json'
    monkeypatch.setenv('APP_THEME_FILE', str(p))
    port, t = start(R)
    look = lambda: json.loads(call(port, '/look')[1])
    assert look() == {'theme': None}
    p.write_text('{"theme": "dark"}')
    assert look() == {'theme': 'dark'}
    monkeypatch.delenv('APP_THEME_FILE')
    assert look() == {'theme': None}  # started by hand: the computer's setting


def test_a_review_page_already_open_changes_when_a_person_comes_back(tmp_path):
    page = read('review', 'page.html')
    js = page[page.index('// ---- look') : page.index('// ---- end of look')]
    code = (
        """
const attrs = {}, meta = {}, on = {}; let answer = {theme: 'dark'}, ok = true, down = false, asked = 0;
globalThis.document = {visibilityState: 'visible', addEventListener: (k, f) => { on[k] = f; }, querySelector: () => ({setAttribute: (k, v) => { meta[k] = v; }}),
  documentElement: {setAttribute: (k, v) => { attrs[k] = v; }, removeAttribute: k => { delete attrs[k]; }}};
globalThis.addEventListener = (k, f) => { on[k] = f; };
globalThis.fetch = async p => { asked++; if (down) throw new Error('down'); return {ok, json: async () => answer}; };
const out = [], note = () => out.push([attrs['data-theme'] || null, meta.content || null, asked]);
"""
        + js
        + """
(async () => {
  note();
  on.focus(); await on.visibilitychange(); await new Promise(r => setTimeout(r, 5)); note();
  document.visibilityState = 'hidden'; answer = {theme: 'light'}; await on.visibilitychange(); note();
  document.visibilityState = 'visible'; await on.visibilitychange(); note();
  answer = {theme: null}; await on.focus(); note();
  answer = {theme: 'dark'}; await on.focus(); ok = false; answer = {error: 'x'}; await on.focus(); down = true; await on.focus(); note();
  (typeof console !== "undefined" && typeof print === "undefined" ? console.log : print)(JSON.stringify(out));
})();
"""
    )
    cmd = js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and r.stdout.strip(), r.stderr + r.stdout
    assert json.loads(r.stdout.strip().splitlines()[-1]) == [
        [None, None, 0],
        ['dark', 'dark', 1],  # back to the page: asked once, though the window and the tab both tell it
        ['dark', 'dark', 1],
        ['light', 'light', 2],  # nothing while it is hidden
        [None, 'light dark', 3],
        ['dark', 'dark', 6],
    ]  # no choice: the computer's; an error or a closed server changes nothing


# ------------------------------------------------------------------ the stylesheets
def test_both_dark_blocks_have_the_same_values():
    """A page is dark by the computer's setting or by "Dark mode": the same declarations for the same things, so the two can't
    drift apart; and no stylesheet has a dark rule the light choice wouldn't turn off."""
    norm = lambda t: re.sub(r'\s+', ' ', re.sub(r'/\*.*?\*/', '', t, flags=re.S)).strip()

    def inside(css, start):  # the text of each @media block opened by `start`
        out, i = [], css.find(start)
        while i >= 0:
            j = k = css.index('{', i) + 1
            depth = 1
            while depth:
                depth += {'{': 1, '}': -1}.get(css[k], 0)
                k += 1
            out.append(css[j : k - 1])
            i = css.find(start, k)
        return out

    seen = 0
    for f in [
        os.path.join('review', n) for n in os.listdir(os.path.join(HERE, 'review')) if n.endswith(('.css', '.html'))
    ] + [os.path.join('webapp', n) for n in os.listdir(os.path.join(HERE, 'webapp')) if n.endswith('.css')]:
        css = read(f)
        css = css[: css.index('</style>')] if f.endswith('.html') else css
        system = [norm(b) for b in inside(css, '@media (prefers-color-scheme: dark)')]
        chosen = [norm(b) for b in inside(css, '@media screen {') if '[data-theme="dark"]' in b]
        assert [b.replace(':root:not([data-theme="light"])', ':root[data-theme="dark"]') for b in system] == [
            b.replace('color-scheme: dark; ', '') for b in chosen
        ], f
        for b in system:
            assert b.count('{') == b.count(':root:not([data-theme="light"])'), f  # every rule in it
        seen += len(system)
    assert seen == 6  # palette.css, page.html's copy and its own, evaluation.css, panel.css's two


# ------------------------------------------------------------------ the scripts, run
PAGE = r"""
const listeners = {}, store = STORE, attrs = START ? {'data-theme': START} : {}, meta = {content: 'light dark'}, said = [], posts = [];
const el = id => { const a = {}, on = {}; return { id, a, on, hidden: true, textContent: '', title: '', setAttribute: (k, v) => { a[k] = v; }, getAttribute: k => a[k], addEventListener: (k, f) => { on[k] = f; } }; };
const els = {'st-theme': el('st-theme'), 'st-theme-err': el('st-theme-err'), 'st-live': el('st-live')};
const system = {matches: SYSTEM, addEventListener: (k, f) => { system.changed = f; }};
globalThis.localStorage = {getItem: k => k in store ? store[k] : null, setItem: (k, v) => { if (BLOCKED) throw new Error('blocked'); store[k] = v; }, removeItem: k => { if (BLOCKED) throw new Error('blocked'); delete store[k]; }};
globalThis.document = { documentElement: {getAttribute: k => k in attrs ? attrs[k] : null, setAttribute: (k, v) => { attrs[k] = v; }, removeAttribute: k => { delete attrs[k]; }},
  querySelector: () => ({setAttribute: (k, v) => { meta[k] = v; }}), querySelectorAll: () => [], getElementById: id => els[id] || null };
globalThis.window = globalThis;
globalThis.matchMedia = () => system;
globalThis.addEventListener = (k, f) => { listeners[k] = f; };
globalThis.fetch = async (path, o) => { posts.push([path, JSON.parse(o.body).theme]); if (DOWN_) throw new Error('down'); return {status: 200, json: async () => ({theme: JSON.parse(o.body).theme})}; };
const b = els['st-theme'], err = els['st-theme-err'];
const now = () => ({theme: attrs['data-theme'] || null, on: b.a['aria-checked'], title: b.title, meta: meta.content, kept: store['pdfrem-theme'] || null, posts: posts.length, err: err.hidden ? '' : err.textContent});
const out = [], note = () => out.push(now()), later = f => new Promise(r => setTimeout(() => { f && f(); r(); }, 5));
"""


def run_js(tmp_path, steps, start=None, system=False, store=None, blocked=False, down=False):
    code = (
        PAGE.replace('STORE', json.dumps(store or {}))
        .replace('START', json.dumps(start))
        .replace('SYSTEM', json.dumps(system))
        .replace('BLOCKED', json.dumps(blocked))
        .replace('DOWN_', json.dumps(down))
    )
    js = read('webapp', 'settings.js')
    code += (
        read('webapp', 'theme.js')
        + '\nconst P = window.Pdfrem, $ = id => document.getElementById(id), live = t => said.push(t), '
        "DOWN = 'The app is not running.';\n"
        + js[js.index('async function api(') : js.index('function labelOf(')]
        + js[js.index('function theme() {') : js.index('const P = window.Pdfrem')]
        + '\ntheme(); note();\n(async () => {'
        + steps
        + '\n(typeof console !== "undefined" && typeof print === "undefined" ? console.log : print)(JSON.stringify(out)); })();\n'
    )
    cmd = js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and r.stdout.strip(), r.stderr + r.stdout
    return json.loads(r.stdout.strip().splitlines()[-1])


CLICK = 'b.on.click(); note(); await later(); note();'


def test_a_click_changes_the_page_at_once_and_saves(tmp_path):
    a, b, c, d, e = run_js(tmp_path, CLICK + CLICK)
    assert a == {
        'theme': None,
        'on': 'false',
        'title': 'Switch to dark mode',
        'meta': 'light dark',
        'kept': None,
        'posts': 0,
        'err': '',
    }
    assert (
        b['theme'] == b['meta'] == 'dark'
        and b['on'] == 'true'
        and b['title'] == 'Switch to light mode'
        and b['kept'] is None
    )  # before any answer
    assert c['kept'] == 'dark' and c['posts'] == 1
    assert d['theme'] == 'light' and d['on'] == 'false' and e['kept'] == 'light' and e['posts'] == 2


def test_never_used_the_switch_follows_the_computer(tmp_path):
    a, b, c = run_js(
        tmp_path,
        'system.matches = false; system.changed(); note(); b.on.click(); system.matches = true; system.changed(); await later(); note();',
        system=True,
        store={'pdfrem-theme': 'light'},
    )
    assert (
        a['on'] == 'true' and a['theme'] is None and a['kept'] is None
    )  # an old copy in the browser never wins over the app's answer
    assert b['on'] == 'false' and b['theme'] is None
    assert c['theme'] == 'dark' and c['kept'] == 'dark'


def test_the_saved_choice_beats_the_computer(tmp_path):
    a, b = run_js(tmp_path, 'system.matches = true; system.changed(); note();', start='light', system=True)
    assert a['on'] == b['on'] == 'false' and b['theme'] == 'light' and a['kept'] == 'light'


def test_quick_clicks_end_with_the_last_one_saved(tmp_path):
    out = run_js(tmp_path, 'b.on.click(); b.on.click(); b.on.click(); await later(); await later(); note();')
    assert out[-1]['theme'] == out[-1]['kept'] == 'dark' and out[-1]['on'] == 'true' and out[-1]['posts'] <= 3


def test_a_choice_that_could_not_be_saved_is_taken_back_with_the_reason(tmp_path):
    out = run_js(tmp_path, CLICK, start='light', down=True)
    assert (
        out[1]['theme'] == 'dark'
        and out[-1]['theme'] == 'light'
        and out[-1]['on'] == 'false'
        and out[-1]['kept'] == 'light'
    )
    assert out[-1]['err'].startswith('The light or dark choice was not saved. The app is not running.')


def test_other_tabs_and_blocked_storage(tmp_path):
    a, b, c = run_js(
        tmp_path,
        "listeners.storage({key: 'other', newValue: 'dark'}); note(); listeners.storage({key: 'pdfrem-theme', newValue: 'dark'}); note();",
        start='light',
    )
    assert b['theme'] == 'light' and c['theme'] == 'dark' and c['on'] == 'true' and c['posts'] == 0
    out = run_js(tmp_path, CLICK, blocked=True)
    assert out[-1]['theme'] == 'dark' and out[-1]['posts'] == 1 and out[-1]['err'] == ''
