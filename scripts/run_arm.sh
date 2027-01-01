#!/bin/bash
# Run tasks with paybench's own agent in one arm, and write Harbor's job folder to <out>.
#
#   scripts/run_arm.sh <tools-only|shell> <model id> <out> <track or folder> [more...]
#
# A track is `payment-plan`, `trap`, `tension` or `ledger`, looked up in tasks/INDEX.md; anything else is a
# folder name. PAYBENCH_TASKS picks another task directory (the held-out one), N the number run
# at once, ATTEMPTS the tries per task. The API key, and nothing else, is read from ~/.paybench.env for this process only.
set -euo pipefail
arm=$1 model=$2 out=$3
shift 3
root=$(cd "$(dirname "$0")/.." && pwd)
tasks=${PAYBENCH_TASKS:-$root/tasks}
include=()
for want in "$@"; do
  case $want in
    payment-plan|trap|ledger|tension)
      while read -r folder; do include+=(-i "$folder"); done \
        < <(grep -E "^\| \`t-[0-9a-f]{8}\` \| \`[^\`]+\` \| $want \|" "$tasks/INDEX.md" | sed -E 's/^\| `(t-[0-9a-f]{8})`.*/\1/') ;;
    *) include+=(-i "$want") ;;
  esac
done
# Only the API key goes to the run. The held-out salt is in the same file and stays out of it.
ANTHROPIC_API_KEY=$(set +x; source ~/.paybench.env; printf %s "$ANTHROPIC_API_KEY")
export ANTHROPIC_API_KEY
cd "$root/scripts"
PYTHONPATH=. uvx --with anthropic harbor run -p "$tasks" "${include[@]}" \
  --agent-import-path paybench_agent:PaybenchAgent --ak "arm=$arm" \
  -m "anthropic/$model" -n "${N:-4}" --n-attempts "${ATTEMPTS:-1}" -q -o "$out"
