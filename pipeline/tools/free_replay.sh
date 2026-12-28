#!/bin/bash
# free_replay.sh [SETTING=value …] run_api.sh|batch_api.sh <their arguments>: a run from saved answers, which can't cost anything.
#
#   bash tools/free_replay.sh REPLY=../runs/teika/r1.reply.txt RUN_DIR=/tmp/teika run_api.sh ../samples/tagged/teika.pdf teika again
#   bash tools/free_replay.sh DECIDE=none run_api.sh book.pdf book empty
#   bash tools/free_replay.sh FROM=v17-tagged JOBS=6 batch_api.sh after ../samples/tagged
#
# - The key is always "none", whatever the environment or a .env file says, and requests to other computers are blocked, so no AI request can
#   be paid for and no page text leaves this computer. A step that has no saved answer is not done, and the report says so.
# - It stops unless the run has saved answers or asks for none: run_api.sh needs REPLY= or DECIDE=none, batch_api.sh FROM= or DECIDE=none.
#   (run_api.sh doesn't read FROM, and batch_api.sh doesn't read REPLY.)
# - The settings before the script's name are those of docs/options.md; only the ones listed below are taken. They may also stand in the environment.
# - No question is asked (AUTO=1). The exit code is the run's own, or 64 when it refused to start.
refuse() { echo "free_replay.sh: $1. Nothing was run." >&2; exit 64; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd) || exit 64

while [[ ${1:-} == *=* ]]; do
  case ${1%%=*} in
    FROM|REPLY|DECIDE|LANG_REPLY|PAGES_REPLY|REPLAY_MODE|RUN_DIR|RUNS_DIR|OUT|COST_HISTORY|INTAKE|INTAKE_REUSE|OCR|OCR_LANG|FORCE_OCR|KEEP_CJK_PAGES|\
    LANG_TAGS|LANG_GROW|LANG_GROUP|PAGE_READS|REVIEW|REVIEW_DRYRUN|KEEP|JOBS|RETRY|SUMMARY_ONLY|MODEL|FIGURE_PASSES|WORKORDER_PROMPT|APPLY_TREE_CHECK) export "$1" ;;
    *) refuse "the setting ${1%%=*} can't be given here" ;;
  esac
  shift
done

case ${1:-} in
  run_api.sh)   [[ -n ${REPLY:-} || ${DECIDE:-} == none ]] || refuse 'run_api.sh needs REPLY=<a saved reply> or DECIDE=none' ;;
  batch_api.sh) [[ -n ${FROM:-} || ${DECIDE:-} == none ]] || refuse 'batch_api.sh needs FROM=<the label of a finished batch> or DECIDE=none' ;;
  *)            refuse 'name run_api.sh or batch_api.sh after the settings' ;;
esac
script=$here/$1; shift

export OPENROUTER_API_KEY=none AUTO=1
export HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 http_proxy=http://127.0.0.1:9      # nothing answers there
unset NO_PROXY no_proxy ALL_PROXY all_proxy
[[ ! -x $here/.venv/bin/python3 ]] || export PATH="$here/.venv/bin:$PATH"
[[ ! -d /opt/homebrew/opt/openjdk@21/bin ]] || export PATH="/opt/homebrew/opt/openjdk@21/bin:$PATH"
[[ -n ${VERAPDF:-} || ! -x $HOME/verapdf/verapdf ]] || export VERAPDF=$HOME/verapdf/verapdf
exec bash "$script" "$@"
