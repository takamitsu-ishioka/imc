#!/usr/bin/env bash
# Fetch Teams messages, mask the names, and keep only the masked text for a human to check:
#   <dir>/pending.tsv. The text is never printed; only counts are. <dir>/map.tsv holds real names.
# An AI may run this, but must not read either file. It reads only approved_*.tsv.
set -euo pipefail

SCRIPT_NAME="$(basename "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  echo "$SCRIPT_NAME: $1" >&2
  echo "usage: $SCRIPT_NAME <since> <dir> < channels.tsv" >&2
  echo "example: $SCRIPT_NAME 2026-12-23 $SCRIPT_DIR/_var/mask < $SCRIPT_DIR/teams_channels.local.tsv" >&2
  awk 'NR==1{next} /^#/{sub(/^# ?/, ""); print; next} {exit}' "${BASH_SOURCE[0]}" >&2
}

[ "$#" -eq 2 ] || { usage "Wrong number of arguments"; exit 1; }
case "$1" in -*|"") usage "Invalid since: $1"; exit 1 ;; esac
[ ! -t 0 ] || { usage "The channel list must come on stdin"; exit 1; }
umask 077
mkdir -p "$2"
echo "Input:  Teams messages since $1" >&2
echo "Output: $2/pending.tsv (masked), $2/map.tsv (real names)" >&2
trap 'rm -f "$2/pending.tsv.new"' EXIT
messages="$("$SCRIPT_DIR/imc_teams_message_fetch.sh" "$1" json)"
"$SCRIPT_DIR/imc_message_mask.sh" "$2/map.tsv" <<< "$messages" > "$2/pending.tsv.new"
[ -s "$2/pending.tsv.new" ] || { echo "$SCRIPT_NAME: No messages. Next: try an earlier <since>." >&2; exit 2; }
mv "$2/pending.tsv.new" "$2/pending.tsv"
echo "$SCRIPT_NAME: Done. Next: a human checks it with imc_masked_web_review.sh" >&2
