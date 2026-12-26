#!/usr/bin/env bash
# Let a human check masked messages on a phone in the same LAN, then wait for the decision.
# Shows <dir>/pending.tsv (made by imc_teams_masked_prepare.sh) at a one-time secret URL.
# The human can mask more words, approve (-> <dir>/approved_<time>.tsv) or discard (deleted).
# Only addresses in <ip/prefix> are answered. It is plain http: use it at home only.
# An AI may start this, but must never open the URL or decide in the human's place.
# Exit code: 0 approved, 2 discarded, 3 no decision in time, 1 error.
set -euo pipefail

SCRIPT_NAME="$(basename "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  echo "$SCRIPT_NAME: $1" >&2
  echo "usage: $SCRIPT_NAME <ip/prefix> <port> <dir> <minutes>" >&2
  echo "example: $SCRIPT_NAME 192.168.0.10/24 8766 $SCRIPT_DIR/_var/mask 30" >&2
  awk 'NR==1{next} /^#/{sub(/^# ?/, ""); print; next} {exit}' "${BASH_SOURCE[0]}" >&2
}

[ "$#" -eq 4 ] || { usage "Wrong number of arguments"; exit 1; }
[[ "$1" =~ ^[0-9.]+/[0-9]+$ ]] || { usage "Invalid ip/prefix: $1"; exit 1; }
[[ "$2" =~ ^[0-9]{4,5}$ && "$4" =~ ^[1-9][0-9]{0,3}$ ]] || { usage "Invalid port or minutes"; exit 1; }
[ -s "$3/pending.tsv" ] || { echo "$SCRIPT_NAME: Nothing to review in $3. Next: imc_teams_masked_prepare.sh" >&2; exit 1; }
umask 077
exec python3 -I "$SCRIPT_DIR/imc_masked_web_review.py" "$1" "$2" "$3" "$4"
