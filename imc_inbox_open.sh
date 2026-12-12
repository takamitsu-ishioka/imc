#!/usr/bin/env bash
# Fetch new messages on one route, then open the full-screen viewer on them:
# imc_fetch.sh <route> followed by imc_message_view.sh <query>. Nothing more;
# the two stay separate programs, and this file only puts them in order so
# that the fetch is not forgotten before viewing.
# <route> is passed to imc_fetch.sh (mail, gmail, teams or all).
# <query> is passed to imc_message_view.sh (NEW, LAST or a notmuch query).
# If the fetch fails, the viewer still opens on the mail already fetched,
# after a warning: old mail is better than none.
set -euo pipefail

SCRIPT_NAME="$(basename "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  echo "$SCRIPT_NAME: $1" >&2
  echo "usage: $SCRIPT_NAME <mail|gmail|teams|all> <NEW|LAST|query>" >&2
  echo "example: $SCRIPT_NAME mail NEW" >&2
  echo "example: $SCRIPT_NAME all LAST" >&2
  awk 'NR==1{next} /^#/{sub(/^# ?/, ""); print; next} {exit}' "${BASH_SOURCE[0]}" >&2
}

if [ "$#" -ne 2 ] || [ -z "$2" ]; then
  usage "Wrong number of arguments"
  exit 1
fi
case "$1" in
  mail|gmail|teams|all) ;;
  *) usage "Unknown route: $1"; exit 1 ;;
esac
route="$1"
query="$2"

echo "$(date '+%Y-%m-%dT%H:%M:%S%z') Fetching route $route before opening the viewer" >&2
if ! "$SCRIPT_DIR/imc_fetch.sh" "$route"; then
  echo "$SCRIPT_NAME: WARNING: fetch of route $route failed; the viewer shows the mail fetched before." >&2
  echo "Next: read the messages above, fix the cause, then run $SCRIPT_DIR/imc_fetch.sh $route again." >&2
  read -r -p "Press Enter to open the viewer anyway (Ctrl+C to stop): " _
fi

exec "$SCRIPT_DIR/imc_message_view.sh" "$query"
