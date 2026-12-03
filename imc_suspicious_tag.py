"""Tag forged mail "suspicious" from what its raw header says, not from rules.

Called only through imc_suspicious_tag.sh, which validates the arguments.
Arguments: <notmuch_config> <mail_root> <apply|dry-run>
Stdin: the JSON output of imc_mail_list.sh (every message, deleted ones
included: '*', since notmuch-config excludes nothing)
Stdout: the change plan as TSV (message_id, operation, tag, reason)

The tag is owned by this script: it is recomputed for every message given,
so a message that no longer matches loses it. Teams messages are skipped
(imc writes their header itself).

Signals (tried on real mail on 2026-10-19: 34 of 181 messages, all of them
spam or phishing, no false positive):
  hidden    the From display name or the Subject contains an invisible
            format character (Unicode category Cf: zero width space, bidi
            override, ...). Legitimate senders have no reason to hide
            characters; phishing uses them to dodge filters and to reverse
            text ("【 庁税国 】").
  unsigned  the message came in from outside (it has a Received header) and
            carries no DKIM-Signature at all. Every real company sender in the
            sample signs; the unsigned ones were spam, including mail that
            forged the receiving domain itself. A copy of your own sent mail
            has no Received header and is not caught.
  nodate    the message came in from outside and has no Date header. RFC
            5322 requires Date, and a real sender's mail program always
            writes it (tried on 2026-10-22: 7 hits, all phishing posing as
            card companies and signed with their own domains, which unsigned
            misses; no false positive). notmuch gives such mail timestamp 0,
            so imc_message_view.sh shows "(no date)" and sorts it by arrival.

  masquerade
            the From display name has come from 3 or more different domains,
            this message's domain has carried that name at most twice, and
            none of its DKIM signing domains has signed that name 3 or more
            times. Phishing borrows a company's name ("<card company>") and
            sends from a throwaway domain it registered and signs itself, so
            the same name turns up from dozens of domains used once or twice
            each; the real company sends from a few domains it keeps using.
            This is learned from the messages given, not from a list of
            brands, so pass every message, deleted ones included: a deleted
            phish still testifies against the next one (tried on 2026-10-28
            on 3719 messages: 163 hits that the other signals missed, all
            phishing or spam; the one false positive, a real sender using a
            rarely seen domain of its own, went away once the signing domain
            it shares with its usual mail was taken into account).

  tld       the From address ends in a top level domain that, in this mail
            store, only spam and phishing ever came from (SPAM_TLDS). Cheap
            TLDs let phishers register a fresh domain per campaign and sign
            it properly, so unsigned and nodate miss them (tried on
            2026-12-04: of 1741 messages, 183 .asia/.cfd/.site/.world/.shop
            ones were not yet tagged, every one a fake card company,
            brokerage, bank or ad; .buzz/.homes/.pics were already caught by
            the other signals, 98 of 98; with masquerade, tld alone adds 16).
            A TLD goes on the list only after the mail store shows nothing
            legitimate from it.

Tried and dropped: From / Return-Path / DKIM d= domain mismatch. Phishing
senders sign with domains they registered themselves, so the domains agree;
the only hit was a false positive. A domain seen only once in all the mail
(2026-10-28): it also fires on the first mail from any real sender (data
breach notices, sign-up codes), which must not be hidden.
"""
import collections
import email
import email.header
import email.parser
import email.utils
import json
import os
import subprocess
import sys
import time
import unicodedata

TAG = "suspicious"
# masquerade: a name borrowed by this many domains is a target of phishing,
# a domain that carried the name at most RARE times is not the company's own,
# and a signing domain that signed the name ESTABLISHED times is.
NAME_DOMAINS = 3
RARE = 2
ESTABLISHED = 3
# tld: top level domains that only spam has come from in this mail store.
SPAM_TLDS = ("asia", "buzz", "cfd", "homes", "pics", "shop", "site", "world")
# Labels under which a country code registry hands out names ("co" in
# example.co.jp); a shortcut for the Public Suffix List.
SECOND_LEVEL = {"co", "ne", "or", "ac", "go", "gr", "ed", "lg", "com", "net", "org"}


def stderr(message):
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print("%s %s" % (stamp, message), file=sys.stderr)


def decoded(value):
    try:
        return str(email.header.make_header(email.header.decode_header(value or "")))
    except (email.errors.HeaderParseError, LookupError, UnicodeDecodeError):
        return value or ""


def has_hidden(text):
    return any(unicodedata.category(c) == "Cf" for c in text)


def site_of(domain):
    """Return the registered part of a domain: mail.example.co.jp -> example.co.jp."""
    labels = domain.lower().rstrip(".").split(".")
    if len(labels) >= 3 and labels[-2] in SECOND_LEVEL:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def name_key(name):
    """Fold a display name so that 「ＡＢＣ カード」 and ABCｶｰﾄﾞ compare equal."""
    name = unicodedata.normalize("NFKC", name)
    return "".join(c for c in name if unicodedata.category(c)[0] in "LN").casefold()


def header_of(path):
    """Read the fields the signals need from the message file at path."""
    with open(path, "rb") as handle:
        message = email.parser.BytesHeaderParser().parse(handle)
    name, address = email.utils.parseaddr(decoded(message.get("From", "")))
    signers = set()
    for signature in message.get_all("DKIM-Signature") or []:
        for tag in str(signature).split(";"):
            key, _, value = tag.strip().partition("=")
            if key == "d" and value.strip():
                signers.add(site_of(value.strip()))
    return {
        "name": name,
        "site": site_of(address.rpartition("@")[2]),
        "tld": address.rpartition("@")[2].lower().rstrip(".").rpartition(".")[2] if "@" in address else "",
        "subject": decoded(message.get("Subject", "")),
        "outside": bool(message.get_all("Received")),
        "signed": bool(message.get_all("DKIM-Signature")),
        "dated": bool(message.get_all("Date")),
        "signers": signers,
    }


def own_reasons(header):
    """Return the signals that the message's header shows on its own."""
    reasons = []
    if has_hidden(header["name"]) or has_hidden(header["subject"]):
        reasons.append("hidden")
    if header["outside"] and not header["signed"]:
        reasons.append("unsigned")
    if header["outside"] and not header["dated"]:
        reasons.append("nodate")
    if header["outside"] and header["tld"] in SPAM_TLDS:
        reasons.append("tld")
    return reasons


def masqueraders(headers):
    """Return the indexes of the headers that borrow a name (see masquerade)."""
    sites = collections.defaultdict(collections.Counter)
    signed = collections.defaultdict(collections.Counter)
    for header in headers:
        key = name_key(header["name"])
        if header["outside"] and key:
            sites[key][header["site"]] += 1
            signed[key].update(header["signers"])
    found = set()
    for index, header in enumerate(headers):
        key = name_key(header["name"])
        if not header["outside"] or not key:
            continue
        if len(sites[key]) < NAME_DOMAINS or sites[key][header["site"]] > RARE:
            continue
        if any(signed[key][signer] >= ESTABLISHED for signer in header["signers"]):
            continue
        found.add(index)
    return found


def quote_message_id(message_id):
    return '"%s"' % message_id.replace('"', '""')


def main(argv):
    config_path, mail_root, mode = argv[1], argv[2], argv[3]
    try:
        records = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        stderr("Stdin is not the JSON output of imc_mail_list.sh: %s" % error)
        stderr("Next: pipe \"imc_mail_list.sh 'tag:deleted or not tag:deleted' json\" into this script.")
        return 1

    examined = []
    total = len(records)
    unreadable = 0
    for index, record in enumerate(records, start=1):
        if total >= 500 and index % 500 == 0:
            stderr("%d/%d messages examined" % (index, total))
        message_id = record.get("message_id", "")
        if not message_id or record.get("account", "").startswith("teams-"):
            continue
        try:
            header = header_of(os.path.join(mail_root, record.get("path", "")))
        except OSError as error:
            unreadable += 1
            stderr("Skipped %s: %s" % (message_id, error))
            continue
        tagged = TAG in record.get("tags", "").split(",")
        examined.append((message_id, tagged, header))

    borrowed = masqueraders([header for _, _, header in examined])
    plan = []
    for index, (message_id, tagged, header) in enumerate(examined):
        reasons = own_reasons(header)
        if index in borrowed:
            reasons.append("masquerade")
        if reasons and not tagged:
            plan.append((message_id, "+", ",".join(reasons)))
        elif not reasons and tagged:
            plan.append((message_id, "-", ""))

    print("message_id\toperation\ttag\treason")
    for message_id, operation, reason in plan:
        print("%s\t%s\t%s\t%s" % (message_id, operation, TAG, reason))

    added = sum(1 for p in plan if p[1] == "+")
    stderr("%d messages examined, %d to tag %s, %d to untag, %d unreadable."
           % (total, added, TAG, len(plan) - added, unreadable))

    if mode == "dry-run":
        stderr("Dry run: the notmuch index was not changed.")
        stderr("Next: rerun without --dry-run to apply this plan.")
        return 0
    if not plan:
        stderr("Nothing to change; the index already matches.")
        stderr("Next: imc_mail_list.sh 'tag:%s' tsv to see what is tagged." % TAG)
        return 0

    batch = "".join("%s%s -- id:%s\n" % (operation, TAG, quote_message_id(message_id))
                    for message_id, operation, _ in plan)
    env = dict(os.environ)
    env["NOTMUCH_CONFIG"] = config_path
    completed = subprocess.run(["notmuch", "tag", "--batch"], env=env,
                               input=batch.encode("utf-8"), stderr=subprocess.PIPE)
    if completed.returncode != 0:
        sys.stderr.write(completed.stderr.decode("utf-8", "replace"))
        stderr("notmuch tag --batch failed with exit code %d." % completed.returncode)
        stderr("Next: rerun with --dry-run and inspect the plan on stdout.")
        return completed.returncode

    stderr("Applied %d tag operations." % len(plan))
    stderr("Next: imc_mail_list.sh 'tag:%s' tsv to see what is tagged." % TAG)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
