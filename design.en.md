# imc — Daily Morning Aggregation of Messages Addressed to Me from Various Places, and Action-Required Notifications

## 1. Purpose (Who Is This For, and What Does It Do?)

The client is **the designer themselves (specifically, themselves in the morning, before their coffee)**.  
This person is not "unwilling to read" messages. They **don't know where to look**.  

Concrete failures to be solved:  

- A US bank login notification sent to a self-hosted mail server was missed, nearly causing the account to be deactivated (recurred multiple times)
- Gmail has a high volume, so important messages get buried
- Teams is "impossible to know about without opening it"

Success conditions:  

1. Action-required messages **always** reach the place the person looks (their smartphone) every morning  
2. A notification arrives even on days with 0 action-required items. **A day on which nothing arrives is a sign that the system is broken**  
3. Important senders such as banks are reliably caught by **sender rules**, not by the whims of an LLM  
4. All raw data remains locally. Afterwards, "where was that email?" can be answered  

Non-goals (what we won't do):  

- Sending or replying to email (left to viewing clients)  
- Centralized read-state management (we don't track read state on each service)  
- Real-time notification (once every morning is enough. Anything that isn't enough will arrive by phone call)  

## 2. Input (What Is the SSoT?)

| SSoT | Substance | Who Writes It |
|------|-----------|---------------|
| Raw message data | Emails on each IMAP server | External (senders) |
| Credentials | `.env` | **The user writes it by hand** |
| Sorting rules (publishable) | `tag_rules.tsv` | User (AI Agent only proposes) |
| Sorting rules (potentially personally identifying) | `tag_rules.local.tsv` | User (AI Agent only proposes) |

`_var/maildir/` is a **replica** of IMAP, not an SSoT. If deleted, it can be regenerated with mbsync.  
However, emails "deleted by the sending server" remain only in the replica, so it effectively functions as an archive.  

## 3. Interchange Format (Data Format Between Subsystems)

All subsystems communicate via TSV / JSON with **one message = one record**. Fields:  

| Column | Meaning |
|--------|---------|
| `message_id` | notmuch message-id (primary key) |
| `date_iso` | Received date and time (local time, ISO8601) |
| `account` | Name of the account fetched from (an element of `IMC_ACCOUNTS` in `.env`) |
| `from_addr` | Sender address |
| `from_name` | Sender display name |
| `subject` | Subject |
| `to` | Recipient (referenced by the `to` rule in `tag_rules.tsv`) |
| `tags` | notmuch tags, comma-joined |
| `path` | File path in Maildir (relative to `_var/`) |

Tabs and newlines within each TSV field are replaced with a single-byte space (to guarantee one record per line).  

## 4. Output (The Client's Input SSoT)

The client's (the morning self's) input SSoT is the **smartphone notification**.  
The sender + subject are sent to a dedicated ntfy topic (a **separate topic** from the Codex task-completion notifications).  

```
要対応 3件

- Bank of America: Sign-in from new device
- IRS: Notice CP2000
- selfhosted: cert expires in 7 days
```

On days with 0 items, `要対応 0件 / 全体 142件` arrives. **The non-arrival of this notification is the only means of anomaly detection.**  

However, "non-arrival" is not the only anomaly. If sync fails but the notification still arrives,  
**normal silence and a malfunction cannot be told apart**. So `imc_digest_notify.sh` takes
an anomaly note as its second argument, and `imc_morning_run.sh` passes sync and sorting failures to it.  

```
⚠ 同期に失敗しました。下の一覧は古い可能性があります。

要対応 0件 / 全体 142件

一覧が正しいとは限りません。WSLで確認してください。
```

### The Decision to Include Subjects in the Notification Body

KB-000002 decided that "only fixed text is used in the notification body" (to prevent leakage of Codex's conversation payload). This system **intentionally relaxes** that. Reasons:  

- With the sender alone, one cannot judge "whether I need to get up right now," so the purpose (preventing missed items) is not achieved
- If the public ntfy.sh server is used, subjects pass through a third-party server

Since the topic name is effectively a secret key, the leakage risk is low, but **never include the body, attachments, or URLs**.  
Beyond the subject, read in neomutt on WSL.  

## 5. Structure

```mermaid
flowchart LR
  subgraph External["外部（SSoT）"]
    S1[自前IMAP<br/>starship.jp]
    S5[Asahi Net<br/>POP3のみ]
    S2[Gmail IMAP]
    S3[Outlook IMAP<br/>OAuth2]
    S4[Teams<br/>Graph API]
  end

  subgraph Fetch["取得"]
    MB[mbsync<br/>既製品・IMAP専用]
    GM[getmail<br/>既製品・POP3専用]
    TG[imc_teams_fetch.sh<br/>自作]
  end

  MD[("_var/maildir/<br/>生データ全件")]

  subgraph Index["索引・仕分け"]
    NM[notmuch new]
    TA[imc_tag_apply.sh<br/>tag_rules.tsv (+.local)]
  end

  DB[("_var/notmuch/<br/>索引＋タグ")]

  subgraph Out["出力"]
    LS[imc_mail_list.sh<br/>tsv/json]
    NT[imc_digest_notify.sh]
    MU[neomutt<br/>既製品]
  end

  S1 --> MB
  S5 --> GM
  S2 --> MB
  S3 -.未実装.-> MB
  S4 --> TG
  MB --> MD
  GM --> MD
  TG --> MD
  MD --> NM --> DB
  DB --> TA --> DB
  DB --> LS
  DB --> MU
  LS --> NT --> P([スマートフォン])
```

Only **three thin pieces** are built in-house (sync / tag_apply / digest_notify).  
Fetching, indexing, and viewing are all left to off-the-shelf tools. For abstractions we cannot own, dependencies are minimized (Urushi no Kata).  

mbsync is IMAP-only and cannot speak POP3 at all. Because there are real **third-party ISPs that don't offer IMAP
(and where we have no administrator privileges)**, such as Asahi Net, getmail, which is POP3-only, is used
in parallel. Both are dispatched by `imc_mail_sync.sh` based on `PROTOCOL` in `.env`, and both follow the
"do not delete from the server" policy (mbsync's `Remove None` / getmail's
`delete = false`). The pipeline from notmuch onward is entirely unaware of the protocol.  

## 6. The Morning Sequence

```mermaid
sequenceDiagram
  autonumber
  participant TS as Windowsタスクスケジューラ
  participant WSL as wsl.exe
  participant SY as imc_mail_sync.sh
  participant TA as imc_tag_apply.sh
  participant ST as imc_suspicious_tag.sh
  participant DG as imc_digest_notify.sh
  participant N as ntfy
  participant P as スマートフォン

  TS->>WSL: 毎朝 07:00 起動
  WSL->>SY: 全アカウント同期
  SY->>SY: mbsync → notmuch new
  WSL->>TA: 全件JSON | tag_rules.tsv を再適用
  WSL->>ST: 全件JSON | なりすまし判定（tag:suspicious）
  WSL->>DG: (query) and not tag:suspicious + 異常メモ
  DG->>N: 差出人＋件名（0件でも送る）
  N->>P: 通知
  Note over P: 届かない日 = 仕組みの故障

  Note over SY,DG: 同期や仕分けが失敗しても通知は送る。<br/>「⚠ 同期に失敗しました」付きで届く。<br/>静かに古い0件を送るのが最悪だからである。
```

Periodic execution is triggered from the Windows Task Scheduler, not WSL's cron.  
This is because WSL's cron doesn't run if WSL is down, and we would be unable to notice that "it didn't run."  

## 7. Convergence Verification on Rule Changes (DJC)

When `tag_rules.tsv` is changed, **reapply it to all past messages and look only at the diff**.  
No correct answer is defined in advance. We compare the output of the old rule A(x) and the new rule B(x) (Ni no Kata).  

```bash
imc_mail_list.sh '*' tsv > before.tsv
# tag_rules.tsv を編集
imc_mail_list.sh '*' json | imc_tag_apply.sh tag_rules.tsv --dry-run > plan.tsv
# plan.tsv が差分そのもの。見るべきはここだけ
imc_mail_list.sh '*' json | imc_tag_apply.sh tag_rules.tsv --confirm > /dev/null
imc_mail_list.sh '*' tsv > after.tsv
diff before.tsv after.tsv
```

If the diff is 0, that rule change **changed nothing**.  
If there is a diff, the human only needs to look at the diff set. There is no need to review everything.  

`imc_tag_apply.sh` is idempotent because it strips all rule-derived tags once and then reapplies them. Manually applied tags (such as `tag:done`) are not stripped. The two are distinguished by prefix:  

- Rule-derived: those written in the `tag` column of `tag_rules.tsv`
- Human-derived: everything else (`imc_tag_apply.sh` does not touch them)

### Subject Rules Take Priority; Sender Rules Go to a Non-Public File

Verification against real examples (two actual emails from a US bank) showed that the originally envisioned
policy of "reliably catching by sender domain" is **too coarse**.

```
"Here's the security code you requested"   ← 要対応
"Your e-statement is ready."               ← 通常の通知、要対応ではない
```

Both arrive from the same sender (`notifications.usbank.com`). Judging by sender alone
would mark even routine notifications like the second one as `actionable`, creating a "boy who cried wolf" situation.

Subject-based rules can make this distinction, and since they **don't identify the bank name**,
they can be written as-is in `tag_rules.tsv` (public). As a result, subject
rules turned out to be the main approach this time, rather than sender rules.

If senders still emerge for which the subject offers no clue, write them in `tag_rules.local.tsv`
(created by copying `tag_rules.local.tsv.template`; subject to `.gitignore`).
`imc_tag_apply.sh` accepts multiple rule files:

```bash
imc_mail_list.sh '*' json | imc_tag_apply.sh tag_rules.tsv tag_rules.local.tsv --confirm
```

`imc_morning_run.sh` automatically adds `tag_rules.local.tsv` only if it exists.

### Forgery Is Judged from the Header, Not from a Rules File (2026-10-19)

The self-hosted server adds no `Authentication-Results`, so there is no server verdict to rely on.
`imc_suspicious_tag.sh` reads the raw header and tags the message `tag:suspicious` if any of the following fires.
The tag is owned by that script and is recomputed for every message on every run (the same idempotence as `imc_tag_apply.sh`).

**When it is recomputed** (changed 2026-10-20): `imc_fetch.sh`, after fetching any route,
runs `imc_suspicious_tag.sh` and then `imc_tag_apply.sh` (the rules files) on every message.
Since 2026-12-04, mail tagged `tag:suspicious` gets none of the rule tags (`actionable` and so on).
Phishing copies the very subjects the rules look for (【要対応】, for example), so a forged "action required" would otherwise be listed as one.
That is why `imc_suspicious_tag.sh` runs first.
At first they ran only inside `imc_morning_run.sh`, so mail that arrived between two mornings
(fetching is done every few minutes by an external cron) went untagged, and mail forging the
receiving domain showed up in `NEW`. This recomputation also holds `_var/fetch.lock`, so it never
writes the index while a fetch is running `notmuch new`. The recomputation in `imc_morning_run.sh`
stays, because it also reports failures in the notification (it is idempotent, so running twice is harmless).

- **hidden**: the sender's display name or the subject contains an invisible format character (Unicode category `Cf`: zero width space, bidi controls, etc.)
- **unsigned**: the message came from outside (it has `Received`) but has no `DKIM-Signature` at all. A copy of your own sent mail has no `Received`, so it does not fire
- **nodate**: the message came from outside but has no `Date` header. RFC 5322 requires `Date`, and a real sender's mail program always writes it. Added on 2026-10-22: it caught 7 messages posing as card companies and DKIM-signed with their own domains, which unsigned missed (no false positive). notmuch gives such mail timestamp 0 (1970). Until 2026-12-01 the list showed it as `01-01 09:00` and put it at the top. A test mail that had just arrived was searched for at the bottom and not found, so `imc_message_view.sh` now shows `(no date)` in the date column and sorts such mail by when its file arrived. At the same time, dates outside this year are shown with their year, so that a forged future date stands out
- **masquerade**: the sender's display name has come from 3 or more domains, this message's domain has carried that name at most twice, and it has no signing domain (DKIM `d=`) that has signed that name 3 or more times. Added on 2026-10-28. It answers the "remaining hard case" below, with no list of brands: it is induced from all the mail received. Phishing borrows a company's name and sends from a throwaway domain it registered and signs itself, so the same name arrives from dozens of domains, one or two messages each. The real company sends from a few domains it keeps using. On 3719 real messages it hit 163 that the other signals missed, all of them phishing or spam. The one false positive (a real company sending from a rarely used domain of its own, not its usual one) went away with the condition that drops messages sharing a signing domain with the usual mail. What gets through is a throwaway domain reused 3 or more times under the same name
- **tld**: the message came from outside and the sender address ends in a top level domain in `SPAM_TLDS` (`.asia` `.buzz` `.cfd` `.homes` `.pics` `.shop` `.site` `.world`). Added on 2026-12-04. Under cheap TLDs, phishers register a new domain per campaign and get the DKIM signature and the `Date` right, so unsigned and nodate miss them. Applied to all 1741 messages, it caught 183 untagged ones under `.asia` `.cfd` `.site` `.world` `.shop`, every one posing as a card company, brokerage or bank, or an ad (no false positive). The 98 under `.buzz` `.homes` `.pics` were already all caught by the other signals. It overlaps heavily with masquerade, which was added separately: together with masquerade, tld alone catches 16. A TLD goes on the list only after your own mail shows nothing legitimate from it

Applied to 181 real messages (excluding Teams), it tagged 34, all of them spam or phishing (no false positive).
A mismatch between the `From`, `Return-Path` and DKIM `d=` domains was also tried and rejected.
Phishing senders sign with domains they registered themselves, so the domains agree; its only hit was a false positive.
For the same reason, verifying SPF/DKIM would hardly help (not in the specification; this is a guess).

The remaining hard case is mail that uses a well-known brand as the display name and is sent, signed, from the sender's own domain.
At first it seemed that only a rule of the form "the display name matches a brand and the domain is not the brand's" could catch it.
Such a rule reveals which brands you use, so it would belong in `tag_rules.local.tsv`.
On 2026-10-28 it turned out it can be caught by comparison instead of rules (masquerade above). It names no brand.
The same day, "a domain that appears only once in all the mail" was also tried and rejected. It also fires on the first mail from a real sender (data breach notices, sign-up codes), which must not be hidden from `NEW`.

masquerade learns from all the mail it is given, so `imc_fetch.sh` and `imc_morning_run.sh` pass
`'*'`, deleted mail included. A phish you deleted still testifies against the next one.
Deleted mail is now recomputed too, so the old problem of stale verdicts left on deleted mail is gone as well.
Re-applying the rules (`imc_tag_apply.sh`) likewise takes `'*'`, deleted mail included.

### Exclusions Are Written in Each Query, Not in notmuch-config

`exclude_tags` in `_var/notmuch-config` is empty.
It used to be `deleted;spam`, which silently dropped deleted mail from `'*'`.
On 2026-12-01 it turned out that in the tag filter of `imc_message_view.sh`, `[ ]` acted as "only without it" for `deleted` and `spam` alone.
A default that the screen does not show broke the meaning shared by every tag: `[+]` = only with it, `[-]` = only without it, `[ ]` = either.
A query means what it says. Wherever only live mail is wanted, the query says `not tag:deleted and not tag:spam` itself:
`NEW`, the starting state of `t` (`deleted`/`spam` at `[-]` when the current query is not a plain tag filter),
and the notification targets and total of `imc_digest_notify.sh`.

`*` means every message only when it is the whole query. Inside an expression it does not (`(*)` matches nothing, `(*) and (ghost)` only some, and `* and ghost` is a syntax error).
This turned up on 2026-12-01, when the viewer's `/` search on a `'*'` list missed a test mail.
So wherever a query is wrapped in parentheses and narrowed (the `/` search, `imc_morning_run.sh`, `imc_digest_notify.sh`), a query of `*` is replaced by the added condition alone.

`imc_morning_run.sh` turns the notification query into `(<query>) and not tag:suspicious`.
A phishing subject (such as "【要確認】") that matches an `actionable` subject rule is therefore not notified.
`suspicious` was deliberately not made an `exclude_tags` entry, to leave room for noticing a false positive (`exclude_tags` is now empty altogether; see above).
`imc_message_view.sh 'tag:suspicious'` shows them at any time.

### Nonessential Senders Are Registered from the Viewer

The `f` key of `imc_message_view.sh` appends the sender of the selected messages to `tag_rules.local.tsv`
as one line, `nonessential	from	(^| )<address>$`, and re-applies both rules files to every message (`u` undoes it).
A list of senders reveals which services you use, so it never goes into the public `tag_rules.tsv`.
A human decides by a key press and a `y` confirmation, so this does not break the rule that rules-file changes need human confirmation (`instructions_to_ai_agent.md`).
`NEW` is `tag:unread and not tag:suspicious and not tag:nonessential and not tag:deleted and not tag:spam`.
`nonessential` is not removed from the morning notification query: if a sender registered by mistake also lost its action-required notifications, the very miss that imc was built to prevent would recur.

## 8. Stages

| Stage | Content | Status |
|-------|---------|--------|
| 1 | Self-hosted server IMAP → Maildir → full listing | Implemented |
| 2 | Sorting via tag_rules.tsv + morning notification | Implemented |
| 2.5 | POP3-only third-party ISP (getmail) | Implemented |
| 3 | Gmail (app password) | Possible by only appending to `.env` |
| 4 | Outlook (Graph API, Mail.Read) | On hold (awaiting admin consent) |
| 5 | Teams (Graph API, self-built) | Implemented |

Stage 2.5 is a branch for third-party ISPs that don't offer IMAP (and where we have no administrator privileges).
Because mbsync is IMAP-only and cannot speak POP3 at all, setting `PROTOCOL` in `.env` to `POP3` makes
`initialize.sh` generate configuration for `getmail` instead (`_var/getmail/getmailrc-<account>`). The server side is never touched.
Real example: Asahi Net (still active as a notification destination for AWS).

Stage 3 only requires adding an account to `.env` and rerunning `initialize.sh`.  
Stage 4 was first expected to hook an OAuth2 access-token retrieval script into mbsync's `PassCmd`,
but the plan changed on 2026-10-20. Stage 5 (Teams) already provides the Graph API authentication (app registration,
device code flow, token handling), so the same app gets the delegated permission `Mail.Read`, and every message in the
Inbox is fetched as raw MIME with `GET /me/messages/{id}/$value` and stored in `_var/maildir/outlook/`.
Because it is raw MIME, forgery detection and the viewer work as for any other mail.  
However, the tenant requires admin consent for `Mail.Read` (`ChannelMessage.Send` could be consented to by the user).
The IMAP route's `IMAP.AccessAsUser.All` is expected to need consent as well (not stated in the specification. This is conjecture).
Stage 4 is therefore on hold, and Outlook is read on the web.  
To resume: (1) add `Mail.Read` to the app registration's API permissions, (2) ask an admin to "Grant admin consent",
(3) add `Mail.Read` to `SCOPES` in `imc_teams_graph.py` and run `imc_teams_auth.sh login` **right after**.
`SCOPES` is requested on every token refresh, so adding it before consent makes the cron Teams fetch fail to refresh.
Also, mail inside the tenant usually has no DKIM signature, so check on real mail that `imc_suspicious_tag.sh`'s unsigned does not misfire.  

## 9. File Layout

```
imc/
├── README.md / README.en.md      Entry point for GitHub (leads to this document)
├── design.md / design.en.md      This document (primary source. The original is in Japanese)
├── instructions_to_ai_agent.md   Instructions to the AI Agent (primary source, do not edit)
│   └── .en.md                    Its English version
├── LICENSE                       MIT
├── initialize.sh                 Idempotent initialization (this one script alone makes it ready to use)
├── .env.template                 The user copies it to .env and fills it in by hand
├── tag_rules.tsv                 Sorting rules (primary data, public)
├── tag_rules.local.tsv.template  Same, for sender rules that could identify individuals
│   └── tag_rules.local.tsv       (Covered by .gitignore. Created by the user)
├── imc_secret_get.sh             Extracts one value from .env (shared by mbsync/getmail)
├── imc_fetch.sh                  Fetch per route (mail|gmail|teams|all) → recompute tags for all messages
├── imc_mail_sync.sh              mbsync(IMAP) / getmail(POP3) → notmuch new
├── imc_tag_apply.sh/.py          Re-applies the rule files (multiple allowed) to all messages (stdin=JSON of all messages)
├── imc_mail_list.sh/.py          notmuch search → tsv|json
├── imc_digest_format.py          List → notification body
├── imc_digest_notify.sh          List → formatting → ntfy
├── imc_suspicious_tag.sh/.py     Detects spoofing from headers and recomputes tag:suspicious for all messages
├── imc_message_view.sh/.py       CUI for reading every route on one screen (f registers the sender in tag_rules.local.tsv)
├── imc_inbox_open.sh             Just calls imc_fetch.sh → imc_message_view.sh in order (prevents forgetting to fetch. Runs them in sequence without bundling them)
├── imc_morning_run.sh            The single path run every morning (triggered by Task Scheduler)
├── teams_channels.local.tsv.template  Template for the list of Teams channels to fetch (team<TAB>channel)
│   └── teams_channels.local.tsv  (Covered by .gitignore, because team and channel names reveal the employer)
├── imc_teams_auth.sh/.py         Sign-in to Microsoft Graph (device code flow) and status display
├── imc_teams_graph.py            Minimal Graph client shared by imc_teams_*.py (not run on its own)
├── imc_teams_channel_list.sh/.py List of the teams and channels you belong to (read only)
├── imc_teams_channel_add.sh      Adds one Teams channel to teams_channels.local.tsv (fetches first, and adds it only if at least one post was saved. Idempotent)
├── imc_teams_message_list.sh/.py  Gets one channel's posts since <since>, including replies (read only)
├── imc_teams_message_fetch.sh/.py Gets posts since <since> for the channel list on stdin (read only)
├── imc_teams_fetch.sh/.py        Puts not-yet-fetched Teams posts into _var/maildir and indexes them with notmuch (stage 5)
├── imc_teams_message_post.sh/.py Posts the body on stdin to one channel as yourself (new thread or reply)
├── imc_message_mask.sh/.py       Replace names and contact details in Teams posts with pseudonyms such as 剛田 or @goda (no AI; words to leave are in mask_keep.txt, pseudonyms in mask_people.tsv)
├── imc_teams_masked_prepare.sh   Fetch -> mask. Only the masked text goes to _var/mask/pending.tsv (never printed)
├── imc_masked_web_review.sh/.py  A human reads the masked text on a phone in the home LAN and approves or discards it; waits until then
└── _var/                         Secondary data. Covered by .gitignore
    ├── maildir/                  Copies from both IMAP and POP3
    ├── notmuch/                  Index DB
    ├── getmail/                  Config for POP3 accounts (getmailrc-<account>) and state
    ├── mbsyncrc                  Auto-generated from .env (IMAP accounts only)
    ├── notmuch-config            Auto-generated from .env
    └── log/
```

**Everything** inside `_var/` is regenerable. Delete it and run `initialize.sh` and `imc_mail_sync.sh`,  
and it returns to its original state. The leading `_` indicates "not primary information" (Fundamental Premise 2).  

## 10. Known Design Compromises

- **The ntfy sending logic is not shared with `~/bin/ntfy/`**. About 25 lines of curl are duplicated.
  Sharing "could" be done, but it is not something we are "forced" to do. The topics and purposes differ,  
  and the benefit of being able to understand and relocate this system as a standalone unit is greater.  
- **`_var/mbsyncrc` contains absolute paths**. This is unavoidable because the working directory of
  mbsync's `PassCmd` is not fixed. However, since it is a generated file and not tracked, the harm of the principle violation  
  does not leak outside the repository.  
- **Passwords are placed only in `.env`**. They are not written in the mbsync configuration file; they are read
  each time via `PassCmd`. `.env` must be mode 600. Scripts check the mode and refuse to run otherwise.
- **Mouse selection in `imc_message_view.sh` copies to the clipboard with `clip.exe` (Windows-specific)** (2026-10-19).
  OSC52, the portable way between terminals, is not supported by the legacy console (conhost) in use.
  Working in the current terminal was preferred over moving to Windows Terminal.  
  `clip.exe` is given UTF-16LE without a BOM and CRLF line ends (a BOM would be pasted as a character).  
- **Mail you sent goes into an outbox kept apart from the inbox** (2026-12-15). There is no separate
  address book: `imc_address_find.sh` looks addresses up in the mail itself (the primary information).
  So that the people you wrote to are found too, only accounts with `IMC_ACCOUNT_<name>_SENT_FOLDER`
  fetch their sent folder, into a separate Maildir under `_var/outbox/` with its own notmuch index
  (`notmuch-outbox-config`, tag `sent`).  
  The first idea was to index it together with the inbox and remove the `inbox` tag. That left a step
  where sent mail showed up in the inbox between tagging and untagging, and it bundled what you received
  and what you sent into one box, told apart by a tag. Yamada's "why not separate the inbox and the
  outbox?" led to keeping them apart and combining them only at lookup time. The inbox views, the
  morning notification and the tag rules never see the outbox.  
