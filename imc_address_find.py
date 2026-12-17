"""Look up addresses in one or more notmuch indexes for imc_address_find.sh.

Called only through imc_address_find.sh, which validates the arguments.
Arguments: <query> <notmuch_search> <tsv|json> <inbox_config> <outbox_config or "">
Stdout: one record per address (name, address, count, sent), most used first

Each index (inbox, outbox) is searched on its own and the counts are added.
notmuch address returns every address of every matching message (the other
recipients too), so only the addresses whose name or address contains a word
of the query are kept.
"""
import json
import os
import re
import subprocess
import sys


def stderr(message):
    print(message, file=sys.stderr)


def lookup(config, search, outputs=("sender", "recipients")):
    env = dict(os.environ, NOTMUCH_CONFIG=config)
    done = subprocess.run(
        ["notmuch", "address", "--format=json", *("--output=" + o for o in outputs),
         "--output=count", "--deduplicate=mailbox",
         "--", search],
        env=env, capture_output=True, text=True)
    if done.returncode != 0:
        stderr("notmuch address failed for %s: %s" % (config, done.stderr.strip()))
        sys.exit(1)
    return json.loads(done.stdout or "[]")


def main():
    query, search, fmt, inbox, outbox = sys.argv[1:]
    configs = [inbox] + ([outbox] if outbox else [])
    sent_to = {(e.get("address") or "").lower()
               for e in (lookup(outbox, "*", ("recipients",)) if outbox else [])}
    words = [w.lower() for w in re.findall(r"[^\s():\"]+", query)
             if w.lower() not in ("from", "to", "and", "or", "not")]
    merged = {}
    for config in configs:
        for entry in lookup(config, search):
            name = entry.get("name") or ""
            address = entry.get("address") or ""
            row = merged.setdefault(address.lower(), {"address": address, "count": 0, "names": {}})
            row["count"] += entry.get("count", 0)
            row["names"][name] = row["names"].get(name, 0) + entry.get("count", 0)
    rows = []
    for row in merged.values():
        # One address can appear under several names: match any, show the matching one.
        hits = [n for n in row["names"] if not words
                or any(w in (n + " " + row["address"]).lower() for w in words)]
        if hits:
            name = max(hits, key=lambda n: (n != "", row["names"][n]))
            rows.append({"name": name, "address": row["address"], "count": row["count"],
                         "sent": ("yes" if row["address"].lower() in sent_to else "no") if outbox else "unknown"})
    rows.sort(key=lambda r: (-r["count"], r["address"]))
    if fmt == "json":
        json.dump(rows, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    else:
        print("name\taddress\tcount\tsent")
        for r in rows:
            print("%s\t%s\t%d\t%s" % (r["name"].replace("\t", " "), r["address"], r["count"], r["sent"]))
    stderr("%d addresses from %d index(es)" % (len(rows), len(configs)))


if __name__ == "__main__":
    main()
