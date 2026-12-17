#!/usr/bin/env bash
# Find e-mail addresses in the mail itself: the inbox index (people who wrote
# to you) and, if there is one, the outbox index (people you wrote to; see
# IMC_ACCOUNT_<name>_SENT_FOLDER in .env.template). The two are searched
# separately and merged here; the mail is the address book, nothing else is stored.
# <query> is a notmuch query such as 'kobayasi' or 'from:example.com';
# a bare word matches a whole word of a name or an address; a bare Japanese
# word matches any part of a name (a family name finds the full name). <format> is tsv or json.
# Writes one record per address (name, address, count, sent) to stdout, most used first.
# sent: yes = the outbox index has mail you sent there; no = it has none (it may
# simply be older than the outbox sync); unknown = there is no outbox index.
# Senders choose their own display name, so a name alone proves nothing.
set -euo pipefail

SCRIPT_NAME="$(basename "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NOTMUCH_CONFIG_FILE="$SCRIPT_DIR/_var/notmuch-config"
NOTMUCH_OUTBOX_CONFIG_FILE="$SCRIPT_DIR/_var/notmuch-outbox-config"

usage() {
  echo "$SCRIPT_NAME: $1" >&2
  echo "usage: $SCRIPT_NAME <query> <tsv|json>" >&2
  echo "example: $SCRIPT_NAME kobayasi tsv" >&2
  echo "example: $SCRIPT_NAME 'from:dominosoft.co.jp' json" >&2
  awk 'NR==1{next} /^#/{sub(/^# ?/, ""); print; next} {exit}' "${BASH_SOURCE[0]}" >&2
  echo "Next: run $SCRIPT_DIR/initialize.sh if $NOTMUCH_CONFIG_FILE does not exist yet." >&2
}

for arg in "$@"; do
  case "$arg" in
    --*) usage "Unknown option: $arg"; exit 1 ;;
  esac
done
if [ "$#" -ne 2 ]; then
  usage "Wrong number of arguments"
  exit 1
fi
case "$2" in
  tsv|json) ;;
  *) usage "Unknown format: $2"; exit 1 ;;
esac
if [ ! -f "$NOTMUCH_CONFIG_FILE" ]; then
  usage "$NOTMUCH_CONFIG_FILE not found"
  exit 1
fi

query="$1"
case "$query" in
  *:*|*' '*) search="$query" ;;
  # notmuch indexes a run of Japanese characters as one term, so from:<family
  # name> misses a full name. Fetch every address and let python match parts.
  *[!\ -~]*) search="*" ;;
  *) search="from:$query or to:$query" ;;
esac
outbox=""
[ -f "$NOTMUCH_OUTBOX_CONFIG_FILE" ] && outbox="$NOTMUCH_OUTBOX_CONFIG_FILE"
python3 -I "$SCRIPT_DIR/imc_address_find.py" "$query" "$search" "$2" "$NOTMUCH_CONFIG_FILE" "$outbox"
echo "Next: paste the address into the To field, or narrow the query. If sent is not yes, check the address itself, not only the name." >&2
