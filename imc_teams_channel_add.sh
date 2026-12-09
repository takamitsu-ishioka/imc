#!/usr/bin/env bash
# Add one Teams channel to teams_channels.local.tsv, the list imc_fetch.sh
# reads. First fetches the messages since <since>, then adds the line only if
# the channel now has a stored message, because imc_teams_fetch.sh LAST
# continues from the newest stored message and fails without one.
# <team> and <channel> are display names exactly as imc_teams_channel_list.sh
# prints them. <since> is ISO 8601 (JST when no zone).
# Idempotent: a channel already in the list is fetched but not listed twice,
# which also repairs a line that was added by hand without a first fetch.
# With --dry-run, nothing is stored and the list is not changed.
# Needs a prior imc_teams_auth.sh login.
set -euo pipefail

SCRIPT_NAME="$(basename "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHANNELS_FILE="$SCRIPT_DIR/teams_channels.local.tsv"

usage() {
  echo "$SCRIPT_NAME: $1" >&2
  echo "usage: $SCRIPT_NAME <team> <channel> <since> [--dry-run] [--confirm]" >&2
  echo "example: $SCRIPT_NAME 'My Team' 'General' 2026-10-01" >&2
  awk 'NR==1{next} /^#/{sub(/^# ?/, ""); print; next} {exit}' "${BASH_SOURCE[0]}" >&2
  echo "Next: run $SCRIPT_DIR/imc_teams_channel_list.sh tsv to see the exact names." >&2
}

dry_run=false
confirm=false
args=()
for arg in "$@"; do
  case "$arg" in
    --dry-run) dry_run=true ;;
    --confirm) confirm=true ;;
    --*) usage "Unknown option: $arg"; exit 1 ;;
    *) args+=("$arg") ;;
  esac
done
if [ "${#args[@]}" -ne 3 ]; then
  usage "Wrong number of arguments"
  exit 1
fi
team="${args[0]}"
channel="${args[1]}"
since="${args[2]}"
if [ -z "$team" ] || [ -z "$channel" ] || [ -z "$since" ]; then
  usage "Arguments must not be empty"
  exit 1
fi
case "$team$channel" in
  *$'\t'*|*$'\n'*) usage "Names must not contain a tab or a line break"; exit 1 ;;
esac
case "$team" in
  \#*) usage "A line starting with # is a comment in the list, so such a team cannot be added"; exit 1 ;;
esac
if [ "$since" = "LAST" ]; then
  usage "<since> must be a date: LAST needs a message stored earlier"
  exit 1
fi

line="$team"$'\t'"$channel"
{
  echo "=== $SCRIPT_NAME ==="
  echo "input   : Teams $team / $channel, messages since $since"
  echo "output  : $SCRIPT_DIR/_var/maildir (messages), $CHANNELS_FILE (one line)"
  echo "dry-run : $dry_run"
} >&2
if "$confirm"; then
  read -r -p "Proceed? [y/N] " answer < /dev/tty
  case "$answer" in
    y|Y) ;;
    *) echo "$SCRIPT_NAME: cancelled; nothing changed." >&2; exit 1 ;;
  esac
fi

fetch_args=("$since")
"$dry_run" && fetch_args+=(--dry-run)
if ! printf '%s\n' "$line" | "$SCRIPT_DIR/imc_teams_fetch.sh" "${fetch_args[@]}"; then
  echo "$SCRIPT_NAME: the fetch failed; the list is unchanged." >&2
  echo "Next: read the messages above, fix the cause and rerun." >&2
  exit 1
fi
if "$dry_run"; then
  echo "$SCRIPT_NAME: dry run; nothing stored, the list is unchanged." >&2
  echo "Next: rerun without --dry-run. It needs at least one message since $since." >&2
  exit 0
fi

# Ask LAST itself whether it can start from here, instead of guessing.
if ! printf '%s\n' "$line" | "$SCRIPT_DIR/imc_teams_fetch.sh" LAST --dry-run; then
  echo "$SCRIPT_NAME: LAST does not work for $team / $channel yet; the list is unchanged." >&2
  echo "Next: if nothing is stored yet, rerun with an older <since>, or after the first message is posted." >&2
  exit 1
fi

if [ -f "$CHANNELS_FILE" ] && grep -qxF -- "$line" "$CHANNELS_FILE"; then
  echo "$SCRIPT_NAME: $team / $channel is already in the list; not added again." >&2
else
  # Do not join the new line to a last line that lacks its line break.
  if [ -s "$CHANNELS_FILE" ] && [ -n "$(tail -c 1 "$CHANNELS_FILE")" ]; then
    echo >> "$CHANNELS_FILE"
  fi
  printf '%s\n' "$line" >> "$CHANNELS_FILE"
  echo "$SCRIPT_NAME: added $team / $channel to $CHANNELS_FILE" >&2
fi
echo "Next: nothing to do; $SCRIPT_DIR/imc_fetch.sh teams now fetches this channel." >&2
