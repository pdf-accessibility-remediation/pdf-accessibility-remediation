"""handedit_check.py: the AI's check of a PDF edited by hand (issue #100). PAID, once, and only when you say yes.

    python handedit_check.py RUN_DIR [--dry-run] [--reply FILE] [--model ID] [--max-usd N] [--book-max-usd N] [--yes]
    python handedit_check.py RUN_DIR --ask alt:<obj> [--hint TEXT] [--ask alt_long:<obj> …] [--ask reread:<page> …] [--asks FILE]

RUN_DIR is a run made by `handedit.py import … --to review` that waits for its first review. One request goes to the AI with
only what the import found (lib/hecheck.py): the figures that hold a new image or lost their tag (the ones with a card in the
review page's Edited by Hand section), the pages whose text reads differently, with their old and new wording and a picture
of the page, and (#103) the pages whose reading order changed and the tables whose tags changed, with the new tag order or grid
and a picture. The answers are suggestions for those cards, marked as the AI's; a person approves or changes each one, and nothing
is applied without that review.

    RUN_DIR/_handedit/ai_check.json            the request's answer, its cost and what was sent (a later run with the same
                                               figures, pages, model and instructions reuses it at no cost)
    RUN_DIR/_handedit/ai_check_estimate.json   the estimate (what the app's Spend shows, lib/costs.py)

After a finished check, --ask sends the reviewer's own requests (#179), and only those: `alt:<obj>` (alt text for that figure; `page N` names a
whole-page figure), `alt_long:<obj>` (alt text that ends with "Long description: …") and `reread:<page>` (that page's text read again from a sharper
picture). `--hint TEXT` belongs to the --ask before it: one line, at most 300 characters, sent as the reviewer's words. --asks FILE reads
[{"kind", "target", "hint"}] (the app's Spend writes it). The answers are merged into ai_check.json (other answers stay; a figure's deferral goes);
a request whose answer is missing, or an alt_long answer with no "Long description:", is listed as unanswered and nothing is applied for it. The estimate
is saved to RUN_DIR/_handedit/ai_ask_estimate.json. A request that fails or is cut off leaves the earlier answers as they were, and every charge counts.

--dry-run prints and saves the estimate and stops (ESTIMATE=1 does the same). The step refuses before any request when its worst
case passes --max-usd (default MAX_USD, else the per-request limit of lib/costs.py DEFAULT_LIMITS), when the PDF's spending so
far plus it passes --book-max-usd (default BOOK_MAX_USD, else the per-PDF limit there), or when the credit is lower. It asks y/N unless AUTO=1 or --yes (the app's Spend sets AUTO=1).
A request that fails or comes back unreadable is sent once more, as the other AI steps' requests are (lib/aisend.py), when the limits
have room; every charge counts toward the PDF's limit, an earlier check's included, and a charge that is not known counts at its worst
case. --reply FILE uses a saved answer instead of a request (no cost, no network; the tests and tools/handedit_case.py). Relative paths
are taken from the folder the command runs in. The API key comes from OPENROUTER_API_KEY or the nearest .env, as for decide.py.
--pdf-sha256, --asks-sha256 and --plan are what a person approved the cost for: the edited copy, the --asks file and the estimate's `fingerprint`
(the app gives them). Another one is refused, at the start and again right before the request; without them, the copy is compared with the one
that was there at the start. Exit 1: refused or failed, with the reason.
"""

import sys, os, re, json, argparse, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import hecheck, costread, costs, aisend, booklist, sendcheck


def load_env():
    d = HERE
    while True:
        p = os.path.join(d, '.env')
        if os.path.isfile(p):
            for line in open(p, encoding='utf-8'):
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, v = line.split('=', 1)
                    k = k.strip().removeprefix('export ').strip()
                    if not os.environ.get(k):
                        os.environ[k] = v.strip().strip('"').strip("'")
            return
        if os.path.dirname(d) == d:
            return
        d = os.path.dirname(d)


def get(url, key=None):
    h = {'User-Agent': 'pdfremproto1', **({'Authorization': f'Bearer {key}'} if key else {})}
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return json.load(r)


def refresh(R):
    """The saved answers into the review page's data (review_items.json), so the page and a later apply read the same defaults."""
    try:
        from review import core

        core.refresh_ai_check(R)
    except Exception as e:
        print(
            f"note: the review page's data was not updated ({type(e).__name__}: {e}); it reads the answers when it opens"
        )


def say_unanswered(out):
    """The requests of the latest round that got no usable answer, in words (nothing is applied for them)."""
    for u in (out.get('asks') or [{}])[-1].get('unanswered') or []:
        print(f'unanswered: {u["kind"]} {u["target"]}: {u["why"]}')


def num(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        sys.exit(f'refused: {name} must be a number: {os.environ.get(name)}')


class AskAction(argparse.Action):
    """--ask KIND:TARGET, kept in order, so a --hint after it belongs to it."""

    def __call__(self, parser, ns, value, option_string=None):
        kind, _, target = value.partition(':')
        if not target:
            parser.error(f'--ask takes KIND:TARGET, for example alt:12 0 or reread:3 (got {value!r})')
        ns.ask_list.append({'kind': kind.strip(), 'target': target.strip()})


class HintAction(argparse.Action):
    def __call__(self, parser, ns, value, option_string=None):
        if not ns.ask_list:
            parser.error('--hint goes after the --ask it belongs to')
        ns.ask_list[-1]['hint'] = value


def read_asks(args):
    """The requests of --ask and --asks FILE, uncleaned ([] when there are none); exits 1 when the file can't be read."""
    raw = list(args.ask_list)
    if args.asks:
        try:
            with open(os.path.abspath(args.asks), encoding='utf-8') as f:
                more = json.load(f)
        except (OSError, ValueError) as e:
            sys.exit(f'refused: the requests in {args.asks} cannot be read ({e})')
        if not isinstance(more, list):
            sys.exit(f'refused: {args.asks} must hold a list of requests')
        raw += more
    return raw


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('run_dir')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--reply', default=None)
    ap.add_argument('--model', default=None)
    ap.add_argument('--yes', action='store_true')
    ap.add_argument('--max-usd', type=float, default=None)
    ap.add_argument('--book-max-usd', type=float, default=None)
    ap.add_argument('--ask', action=AskAction, metavar='KIND:TARGET')
    ap.add_argument('--hint', action=HintAction)
    ap.add_argument('--asks', default=None, metavar='FILE')
    ap.add_argument('--pdf-sha256', default=None)
    ap.add_argument('--asks-sha256', default=None)
    ap.add_argument('--plan', default=None)
    ap.set_defaults(ask_list=[])
    args = ap.parse_args(argv)
    R = costread.for_step(
        os.path.abspath(args.run_dir)
    )  # from the folder the command runs in, as run_api.sh's paths are (#144)
    copy = hecheck.edited_copy(R)
    approved = args.pdf_sha256 or (booklist.content(copy) if os.path.isfile(copy) else None)
    if args.pdf_sha256 and (why := sendcheck.hand_edit(R, approved, args.asks_sha256)):
        sys.exit(f'refused before any AI request: {why}')
    reply_file = os.path.abspath(args.reply) if args.reply else None
    dry = args.dry_run or bool(os.environ.get('ESTIMATE'))
    max_usd = args.max_usd if args.max_usd is not None else num('MAX_USD', costs.DEFAULT_LIMITS['per_call_usd'])
    book_max = (
        args.book_max_usd
        if args.book_max_usd is not None
        else num('BOOK_MAX_USD', costs.DEFAULT_LIMITS['per_book_usd'])
    )
    prompt_file = hecheck.prompt_path(HERE)
    if not prompt_file:
        sys.exit(f'refused: no prompt file {hecheck.PROMPT_FILE} in pipeline/prompts/ or prompts/')
    prompt = open(prompt_file, encoding='utf-8').read()
    model = (
        args.model
        or os.environ.get('MODEL')
        or re.search(
            r"^DEFAULT_MODEL = '([^']+)'", open(os.path.join(HERE, 'decide.py'), encoding='utf-8').read(), re.M
        ).group(1)
    )
    if model.startswith('auto:'):
        sys.exit(
            f"refused: {model} is a choice of the work order's step, not a model: name one (--model or MODEL=, for example anthropic/claude-sonnet-5.6)"
        )
    raw = read_asks(args)
    asks = None
    if raw or args.asks:
        try:
            asks, refused = hecheck.clean_asks(raw, hecheck.saved(R))
        except hecheck.Stop as e:
            sys.exit(f'refused: {e}')
        for r in refused:
            print(f'not sent: {r["kind"] or "request"} {r["target"] if r["target"] is not None else ""}: {r["why"]}')
        if not asks:
            sys.exit('refused: no request is left to send')
    try:
        p = hecheck.plan(R, prompt, os.path.basename(prompt_file), model, asks=asks)
    except hecheck.Stop as e:
        sys.exit(f'refused: {e}')
    if args.plan and args.plan != p['fingerprint']:
        sys.exit(f'refused before any AI request: the content of the request {sendcheck.OTHER_REQUEST}')
    what = 'AI requests for the hand edit' if asks else 'AI check of the hand edit'
    print(
        f'{what}: {len(p["items"])} figure(s), {len(p["texts"])} page(s) of changed text'
        + ('' if asks else f', {len(p["orders"])} page(s) of changed reading order, {len(p["tabs"])} changed table(s)')
        + f' · {model}'
    )
    if p.get('note'):
        print('note: ' + p['note'])
    s = hecheck.saved(R)
    if not asks and hecheck.reusable(s, p) and not reply_file:
        print(
            f'AI check of the hand edit: already made with the same figures, pages, model and instructions: no cost (${s.get("cost_usd") or 0:.4f} was paid before)'
        )
        refresh(R)
        return 0
    if reply_file:
        try:
            text = open(reply_file, encoding='utf-8').read()
        except OSError as e:
            sys.exit(f'refused: the saved reply {reply_file} cannot be read ({e})')
        try:
            out = hecheck.from_reply(R, p, text)
        except hecheck.Stop as e:
            sys.exit(f'failed: {e}')
        print(f'{what}: saved reply used, no cost ({hecheck.words(out)})')
        say_unanswered(out)
        refresh(R)
        return 0 if not asks or out['asks'][-1]['outcome'] == 'done' else 1
    load_env()
    key = os.environ.get('OPENROUTER_API_KEY')
    try:
        m = next((x for x in get('https://openrouter.ai/api/v1/models')['data'] if x['id'] == model), None)
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        sys.exit(f'refused: could not reach OpenRouter to look up the model: {e}')
    if m is None:
        sys.exit(f'refused: model "{model}" is not on OpenRouter')
    if 'image' not in ((m.get('architecture') or {}).get('input_modalities') or []):
        sys.exit(f'refused: {model} cannot take images')
    pin, pout = float(m['pricing']['prompt']), float(m['pricing']['completion'])
    est = hecheck.estimate(p, pin, pout, max_usd)
    worst = est['worst_case_usd']
    credit = aisend.credit_left(get, key) if key else None  # what the key's limit and the account's balance leave
    if credit is not None:
        est['credit_available_usd'] = round(credit, 4)
    est_path = os.path.join(R, hecheck.ASK_ESTIMATE if asks else hecheck.ESTIMATE)
    with open(est_path, 'w', encoding='utf-8') as f:
        json.dump(est, f, indent=1)
    spent = costs.book_spent(R)
    print(f'{what}: Max Estimated Cost: ${worst:.2f} · Limit: ${max_usd:.2f}')
    if worst > max_usd:
        sys.exit(
            f'refused before any AI request: the check could cost up to ${worst:.2f}, more than the limit of ${max_usd:.2f}. '
            f'To run it, raise the limit for this run: MAX_USD={int(worst) + 1}'
        )
    if not dry and spent + worst > book_max:
        sys.exit(
            f'refused before any AI request: this PDF has spent ${spent:.2f} and the check could add ${worst:.2f}, more than the limit of '
            f'${book_max:.2f} per PDF. To run it, raise the limit for this run: BOOK_MAX_USD={int(spent + worst) + 1}'
        )
    if dry:
        print('dry run: nothing sent')
        refresh(R)
        return 0  # the page shows the estimate
    if not key:
        sys.exit(
            'refused: no OPENROUTER_API_KEY: put it in a .env file in pipeline/ or a folder above it, or export it'
        )
    if credit is not None and credit < worst:
        sys.exit(f'refused: the check could cost up to ${worst:.2f}, more than the ${credit:.2f} of credit left')
    if not (os.environ.get('AUTO') or args.yes):
        try:
            ok = input(f'Send this to the AI now (up to ${worst:.2f})? [y/N] ')
        except EOFError:
            ok = 'n'
        if not ok.strip().lower().startswith('y'):
            print('not sent')
            return 0
    files = (copy, os.path.join(R, hecheck.ASKS_FILE)) if args.asks_sha256 else (copy,)
    changed = lambda: sendcheck.hand_edit(R, approved, args.asks_sha256) if approved else None
    sendcheck.arm(sendcheck.Gate(R, changed, files))  # the request and its second try ask it first
    send = aisend.openrouter(
        key, 600
    )  # the other AI steps' sender: its one retry rule, a timeout counted at its worst case
    try:
        limits = {'check': (max_usd, 0.0), 'per-PDF': (book_max, spent), 'credit': (credit, 0.0)}
        out = hecheck.execute(R, p, send, worst=worst, limits=limits)
    except hecheck.Stop as e:
        sys.exit(f'failed: {e}')
    if asks:
        r = out['asks'][-1]
        print(
            f'{what}: ${(r.get("cost_usd") or 0) + (r.get("worst_usd") or 0):.4f} · the reply was {"answered" if r["outcome"] == "done" else {"cut_off": "cut off", "unreadable": "unreadable", "failed": "a failure"}[r["outcome"]] + ", so the earlier answers stay as they were"}'
        )
        say_unanswered(out)
        refresh(R)
        return 0 if r['outcome'] == 'done' else 1
    print(f'{what}: ${out.get("cost_usd") or 0:.4f} · {hecheck.words(out)}')
    refresh(R)
    return 0 if out['outcome'] == 'done' else 1


if __name__ == '__main__':
    sys.exit(main())
