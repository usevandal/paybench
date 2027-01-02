#!/bin/bash
# Run tasks with paybench's own agent in one arm, and write Harbor's job folder to <out>.
#
#   scripts/run_arm.sh <tools-only|shell> <model id> <out> <track or folder> [more...]
#
# The model id may name its provider, as in `openai/gpt-6.3-astra`; with none it is Anthropic's.
#
# A track is `payment-plan`, `trap`, `tension` or `ledger`, looked up in tasks/INDEX.md; anything else is a
# folder name. PAYBENCH_TASKS picks another task directory (the held-out one), N the number run
# at once, ATTEMPTS the tries per task. That provider's API key, and nothing else, is read from
# ~/.paybench.env for this process only.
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
case $model in
  */*) provider=${model%%/*} ;;
  *) provider=anthropic model=anthropic/$model ;;
esac
case $provider in
  anthropic) key=ANTHROPIC_API_KEY ;;
  openai) key=OPENAI_API_KEY ;;
  *) echo "no provider called $provider: use anthropic or openai" >&2; exit 2 ;;
esac
# Only that provider's API key goes to the run. The held-out salt and any other key in the same
# file stay out of it. The value is never printed.
value=$(set +x; source ~/.paybench.env; printf %s "${!key:-}")
if [ -z "$value" ]; then echo "$key is not set in ~/.paybench.env" >&2; exit 2; fi
export "$key=$value"
unset value
cd "$root/scripts"
PYTHONPATH=. uvx --with "$provider" harbor run -p "$tasks" "${include[@]}" \
  --agent-import-path paybench_agent:PaybenchAgent --ak "arm=$arm" \
  -m "$model" -n "${N:-4}" --n-attempts "${ATTEMPTS:-1}" -q -o "$out"
