#!/usr/bin/env bash
# Replace names in Teams messages with pseudonyms such as 〔剛田〕 (@hayama -> 〔@goda〕), so that a human can check
# the text before showing it to an AI outside this PC. No AI is used and nothing is sent.
# stdin : JSON from imc_teams_message_fetch.sh. stdout: TSV: number, time, reply to, who, text.
# Masked: senders and their name parts, proper nouns and unknown words (Sudachi), rare Latin
# words, URLs, mail addresses, hosts, paths, phone and ticket numbers. Teams ids and channel
# names are dropped. Words in mask_keep.txt stay.
# 〔〕 marks every replaced part; imc_masked_web_review.sh shows it as color and removes it.
# Pseudonyms come from mask_people.tsv. <map.tsv> (label<TAB>original) is created or extended. It holds the real names: never share it.
# It misses nicknames and in-house words that look ordinary. A human must read the output.
set -euo pipefail

SCRIPT_NAME="$(basename "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  echo "$SCRIPT_NAME: $1" >&2
  echo "usage: $SCRIPT_NAME <map.tsv> < messages.json" >&2
  echo "example: $SCRIPT_NAME $SCRIPT_DIR/_var/mask/map.tsv < messages.json" >&2
  awk 'NR==1{next} /^#/{sub(/^# ?/, ""); print; next} {exit}' "${BASH_SOURCE[0]}" >&2
}

[ "$#" -eq 1 ] || { usage "Wrong number of arguments"; exit 1; }
case "$1" in -*) usage "Unknown option: $1"; exit 1 ;; esac
[ ! -t 0 ] || { usage "The messages must come on stdin"; exit 1; }
exec python3 "$SCRIPT_DIR/imc_message_mask.py" "$1" "$SCRIPT_DIR/mask_keep.txt" "$SCRIPT_DIR/mask_people.tsv"
