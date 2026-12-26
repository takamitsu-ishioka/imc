# imc — 各所に届く自分宛てメッセージの毎朝集約と要対応通知

## 1. 目的（誰のために何をするのか）

クライアントは**設計者本人（ただし朝の、まだコーヒーを飲んでいない状態の本人）**である。  
この人物は、メッセージを「読む気がない」のではない。**どこを見ればよいか分からない**のである。  

解決すべき具体的失敗:  

- 自前メールサーバー宛ての米国銀行ログイン通知を見逃し、口座が無効化されかける（複数回再発）
- Gmail は量が多く、重要なものが流れる
- Teams は「開かないと分からない」

成功条件:  

1. 要対応メッセージが、本人が見る場所（スマートフォン）へ毎朝**必ず**届く  
2. 要対応が0件の日も通知が届く。**届かない日があれば、それは仕組みの故障のサイン**である  
3. 銀行など重要な送信者は、LLMの気分ではなく**送信者ルール**で確実に拾う  
4. 生データは全件手元に残る。あとから「あのメールどこ？」が成立する

非目標（やらないこと）:  

- メールの送信・返信（閲覧クライアントに任せる）
- 既読管理の一元化（各サービス側の既読状態は追わない）
- リアルタイム通知（毎朝1回で足りる。足りないものは電話で来る）

## 2. 入力（SSoT は何か）

| SSoT | 実体 | 誰が書くか |
|------|------|-----------|
| メッセージ生データ | 各IMAPサーバー上のメール | 外部（送信者） |
| 認証情報 | `.env` | **ユーザーが手で書く** |
| 仕分けルール（公開可） | `tag_rules.tsv` | ユーザー（AI Agentは提案のみ） |
| 仕分けルール（個人を特定しうる） | `tag_rules.local.tsv` | ユーザー（AI Agentは提案のみ） |

`_var/maildir/` は IMAP の**複製**であって SSoT ではない。消しても mbsync で再生成できる。  
ただし「送信元サーバーが消したメール」は複製にしか残らないため、実質的なアーカイブとして機能する。  

## 3. 交換形式（サブシステム間のデータ形式）

全サブシステムは **1メッセージ=1レコード**の TSV / JSON で会話する。フィールド:  

| 列 | 意味 |
|----|------|
| `message_id` | notmuch の message-id（主キー） |
| `date_iso` | 受信日時（ローカルタイム, ISO8601） |
| `account` | 取得元アカウント名（`.env` の `IMC_ACCOUNTS` の要素） |
| `from_addr` | 差出人アドレス |
| `from_name` | 差出人表示名 |
| `subject` | 件名 |
| `to` | 宛先（`tag_rules.tsv` の `to` ルールが参照する） |
| `tags` | notmuch タグをカンマ連結 |
| `path` | Maildir 上のファイルパス（`_var/` からの相対） |

TSV の各フィールド中のタブ・改行は半角スペースへ置換する（1レコード1行を保証するため）。  

## 4. 出力（クライアントの入力SSoT）

クライアント（朝の本人）の入力 SSoT は**スマートフォンの通知**である。  
ntfy の専用トピック（Codex の作業完了通知とは**別トピック**）へ、差出人＋件名を送る。  

```
要対応 3件

- Bank of America: Sign-in from new device
- IRS: Notice CP2000
- selfhosted: cert expires in 7 days
```

0件の日は `要対応 0件 / 全体 142件` が届く。**この通知の不着が唯一の異常検知手段**である。  

ただし「不着」だけが異常ではない。同期に失敗したまま通知だけ届けば、  
**正常な静けさと故障が見分けられない**。そこで `imc_digest_notify.sh` は
第2引数に異常メモを取り、`imc_morning_run.sh` が同期・仕分けの失敗をそこへ渡す。  

```
⚠ 同期に失敗しました。下の一覧は古い可能性があります。

要対応 0件 / 全体 142件

一覧が正しいとは限りません。WSLで確認してください。
```

### 通知本文に件名を載せることの判断

KB-000002 では「通知本文には固定文だけを使う」と決めた（Codex の会話ペイロード漏洩防止）。  
本システムはこれを**意図的に緩める**。理由:  

- 差出人だけでは「今すぐ起きるべきか」が判断できず、目的（見逃し防止）を達成しない
- ntfy.sh 公開サーバーを使う場合、件名は第三者サーバーを経由する

トピック名が事実上の秘密鍵であるため漏洩リスクは低いが、**本文・添付・URLは決して載せない**。  
件名より先は、WSL 上の neomutt で読む。  

## 5. 構造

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

自作するのは**薄い3枚**（sync / tag_apply / digest_notify）だけである。  
取得も索引も閲覧も既製品に任せる。所有できない抽象は依存を最小化する（漆ノ型）。  

mbsyncはIMAP専用で、POP3を一切話せない。Asahi Netのように**IMAPを提供しない
（かつ管理者権限も無い）第三者ISP**が実在するため、POP3専用のgetmailを並行して
使う。両者とも`imc_mail_sync.sh`が`.env`の`PROTOCOL`で振り分け、どちらも
「サーバーから削除しない」ポリシーを守る（mbsyncの`Remove None`/getmailの
`delete = false`）。notmuch以降のパイプラインはプロトコルを一切意識しない。  

## 6. 毎朝のシーケンス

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

定期実行は WSL の cron ではなく Windows タスクスケジューラから叩く。  
WSL の cron は WSL が落ちていれば動かず、「動かなかったこと」に気づけないためである。  

## 7. ルール変更時の収束性検証（DJC）

`tag_rules.tsv` を変更したら、**過去分すべてに再適用して差分だけを見る**。  
正解を事前定義しない。旧ルール A(x) と新ルール B(x) の出力を比較する（弐ノ型）。  

```bash
imc_mail_list.sh '*' tsv > before.tsv
# tag_rules.tsv を編集
imc_mail_list.sh '*' json | imc_tag_apply.sh tag_rules.tsv --dry-run > plan.tsv
# plan.tsv が差分そのもの。見るべきはここだけ
imc_mail_list.sh '*' json | imc_tag_apply.sh tag_rules.tsv --confirm > /dev/null
imc_mail_list.sh '*' tsv > after.tsv
diff before.tsv after.tsv
```

差分が0なら、そのルール変更は**何も変えていない**。  
差分があれば、人間が見るのは差分集合だけでよい。全件をレビューする必要はない。  

`imc_tag_apply.sh` はルール由来タグを一度すべて剥がしてから付け直すため冪等である。  
手で付けたタグ（`tag:done` など）は剥がさない。両者は接頭辞で区別する:  

- ルール由来: `tag_rules.tsv` の `tag` 列に書かれたもの
- 人間由来: それ以外（`imc_tag_apply.sh` は触らない）

### 件名ルール優先、送信者ルールは非公開ファイルへ

実例（米国銀行からの実在のメール2件）で検証した結果、当初想定していた
「送信者ドメインで確実に拾う」方針は**粗すぎる**ことが分かった。

```
"Here's the security code you requested"   ← 要対応
"Your e-statement is ready."               ← 通常の通知、要対応ではない
```

両方とも同じ送信者（`notifications.usbank.com`）から届く。送信者だけで判定すると、
2通目のような定期通知まで`actionable`になり、「鳴き過ぎる狼」になってしまう。

件名ベースのルールは、この区別ができる上に**銀行名を特定しない**ため、
`tag_rules.tsv`（public）にそのまま書ける。結果的に、送信者ルールより
件名ルールの方が今回は本命になった。

それでも件名に手がかりが無い送信者がどうしても出てきたら、`tag_rules.local.tsv`
（`tag_rules.local.tsv.template`をコピーして作る。`.gitignore`対象）に書く。
`imc_tag_apply.sh`は複数のルールファイルを受け取れる:

```bash
imc_mail_list.sh '*' json | imc_tag_apply.sh tag_rules.tsv tag_rules.local.tsv --confirm
```

`imc_morning_run.sh`は`tag_rules.local.tsv`が存在する場合のみ自動で追加する。

### なりすまし判定は規則ファイルではなくヘッダーから（2026-10-19）

自前サーバーは`Authentication-Results`を付けないため、サーバーの判定は使えない。
`imc_suspicious_tag.sh`が生ヘッダーを読み、次のどれかに当たれば`tag:suspicious`を付ける。
このタグは同スクリプトの所有物で、全件に対し毎回再計算する（`imc_tag_apply.sh`と同じ冪等性）。

**いつ再計算するか**（2026-10-20 変更）: `imc_fetch.sh`が、どの経路を取得した後でも
`imc_suspicious_tag.sh`と`imc_tag_apply.sh`（規則ファイル）を、この順で全件へ実行する。
2026-12-04 から、`tag:suspicious`のメールには規則のタグ（`actionable`など）を付けない。
フィッシングは規則が拾う件名（【要対応】など）をそのまま真似るので、偽の「要対応」が要対応に並んでしまうため。
そのため`imc_suspicious_tag.sh`を先に実行する。
当初は`imc_morning_run.sh`の中だけで実行していたため、朝から翌朝までに届いたメール
（取得は外部の cron が数分毎に行う）にはタグが付かず、自ドメインを詐称したメールが
`NEW`に出てしまった。この再計算も`_var/fetch.lock`を取り、取得中の`notmuch new`と
索引への書き込みが重ならないようにしている。`imc_morning_run.sh`の再計算は、失敗を
通知へ書き添える役目があるので残す（冪等なので二重に実行しても害はない）。

- **hidden**: 差出人の表示名か件名に、不可視の書式文字（Unicodeカテゴリ`Cf`。ゼロ幅空白・双方向制御など）がある
- **unsigned**: 外部から届いた（`Received`がある）のに`DKIM-Signature`が1つも無い。自分の送信控えは`Received`を持たないので当たらない
- **nodate**: 外部から届いたのに`Date`ヘッダーが無い。`Date`は RFC 5322 の必須ヘッダーで、正規の送信者のメールソフトは必ず書く。2026-10-22 に追加。自前ドメインで DKIM 署名まで揃えたカード会社騙りの 7 件を捕まえた（unsigned では漏れていた。誤判定0）。notmuch はこういうメールの時刻を 0（1970年）とする。2026-12-01 までは一覧で`01-01 09:00`と表示され、先頭に並んだ。届いたばかりのテストメールを下端で探して見つけられなかったので、`imc_message_view.sh`は日付欄に`(no date)`と出し、ファイルの到着時刻で並べるようにした。同時に、今年以外の日付は年付きで出す（未来日付の偽装が目に付くように）
- **masquerade**: 差出人の表示名が 3 つ以上のドメインから届いていて、このメールのドメインがその名前で届いたのは 2 通以下で、しかもその名前で 3 通以上署名している署名ドメイン（DKIM `d=`）を持たない。2026-10-28 に追加。下の「残る難敵」への答えで、ブランドの一覧を持たず、届いたメール全体から帰納する。フィッシングは会社の名前を借り、自分で取った使い捨てのドメインから自分で署名して送るので、同じ名前が何十ものドメインから 1〜2 通ずつ届く。本物の会社は、使い続ける少数のドメインから送る。実メール 3719 件に当てると、他の信号が漏らした 163 件に当たり、すべてフィッシングか迷惑メールだった。誤判定は 1 件（本物の会社が、普段とは別の、めったに使わない自社ドメインから送ったもの）で、普段のメールと同じ署名ドメインを持つものを外す条件で消えた。漏れるのは、使い捨てのドメインを同じ名前で 3 回以上使い回したもの
- **tld**: 外部から届き、差出人アドレスのトップレベルドメインが`SPAM_TLDS`（`.asia` `.buzz` `.cfd` `.homes` `.pics` `.shop` `.site` `.world`）のどれか。2026-12-04 に追加。安い TLD では、フィッシング業者が手口ごとに新しいドメインを取り、DKIM 署名と`Date`まで揃えるので、unsigned と nodate では漏れる。全1741件に当てると、未判定だった`.asia` `.cfd` `.site` `.world` `.shop`の183件を捕まえた。すべてカード会社・証券会社・銀行の騙りか広告だった（誤判定0）。`.buzz` `.homes` `.pics`の98件は、ほかの信号ですでに全件捕まっていた。masquerade とは別々に入れたので重なりが大きく、masquerade と合わせると tld だけが捕まえるのは 16 件だった。TLD を一覧に足すのは、その TLD から正規のメールが1通も来ていないことを手元のメールで確かめてからにする

実メール181件（Teams除く）に当てた結果は34件で、すべて迷惑メールかフィッシングだった（誤判定0）。
`From`・`Return-Path`・DKIM `d=`のドメイン不一致も試したが採らなかった。
フィッシング業者は自分で取ったドメインで署名まで揃えるため一致してしまい、当たったのは誤判定1件だけだった。
同じ理由で、SPF/DKIMの検証もほとんど効かないと推測する（仕様書に記載なし。推測です）。

残る難敵は「表示名に有名ブランドを使い、自前ドメインから署名付きで送る」もので、
「表示名がブランドに一致し、ドメインが正規のものでない」という規則でしか捕まえられない、と当初は考えた。
これはどのブランドを使っているかを明かすので、書くなら`tag_rules.local.tsv`である、とも。
2026-10-28、規則ではなく比較で捕まえられると分かった（上の masquerade）。どのブランドかは書かない。
同じ日に「全メールで一度しか現れないドメイン」も試したが採らなかった。初めて届く本物（情報漏えいのお詫び、登録時の認証コードなど）にも当たり、それを`NEW`から隠すわけにはいかない。

masquerade は渡されたメール全体から学ぶので、`imc_fetch.sh`と`imc_morning_run.sh`は
削除済みも含めた`'*'`を渡す。消したフィッシングも、次のフィッシングの証人になる。
削除済みのメールも再計算の対象になるので、削除済みには古い判定が残り続けるという問題も同時に消えた。
規則の再適用（`imc_tag_apply.sh`）も同じく`'*'`で、削除済みにも当てる。

### 除外は notmuch-config ではなく各クエリに書く

`_var/notmuch-config`の`exclude_tags`は空にしている。
以前は`deleted;spam`で、`'*'`から削除済みが黙って落ちた。
2026-12-01、`imc_message_view.sh`のタグフィルターで`deleted`と`spam`だけ`[ ]`が「無いものだけ」として働くと分かった。
画面から見えない既定値が、`[+]`=有るものだけ・`[-]`=無いものだけ・`[ ]`=有無を問わず、という全タグ共通の意味を崩していた。
クエリは書いたとおりの意味を持つ。生きたメールだけが欲しい所は`not tag:deleted and not tag:spam`を自分で書く:
`NEW`、`t`の初期状態（現在のクエリが単純なタグフィルターでないとき`deleted`/`spam`を`[-]`）、
`imc_digest_notify.sh`の通知対象と総数。

`*`が全件を意味するのはクエリ全体が`*`のときだけである。式の中では全件にならない（`(*)`は0件、`(*) and (ghost)`は一部だけ、`* and ghost`は構文エラー）。
2026-12-01、閲覧画面の`/`検索を`'*'`の一覧で使うとテストメールが当たらず分かった。
そこで「クエリを括弧で包んで条件を足す」所（`/`検索、`imc_morning_run.sh`、`imc_digest_notify.sh`）は、クエリが`*`なら足す条件だけを使う。

`imc_morning_run.sh`は通知の検索を`(<query>) and not tag:suspicious`にする。
フィッシングの件名（「【要確認】」等）が`actionable`の件名ルールに当たっても通知されない。
`suspicious`を`exclude_tags`にしなかったのは、誤判定に気づける余地を残すためである（今は`exclude_tags`自体が空である。上記）。
`imc_message_view.sh 'tag:suspicious'`でいつでも見返せる。

### 不要不急（nonessential）はビューアーから登録する

`imc_message_view.sh`の`f`キーは、選んだメッセージの差出人を
`nonessential	from	(^| )<address>$`の1行として`tag_rules.local.tsv`へ追記し、
両方の規則ファイルを全件へ再適用する（`u`で取り消せる）。
送信者の一覧は利用サービスを明かすので、公開の`tag_rules.tsv`には書かない。
人間がキー操作と`y`の確認で決めるので、「規則ファイルの変更は人間の確認を得る」原則（`instructions_to_ai_agent.md`）に反しない。
`NEW`は`tag:unread and not tag:suspicious and not tag:nonessential and not tag:deleted and not tag:spam`である。
`nonessential`は毎朝の通知の検索条件からは外さない。誤って登録した送信者の要対応通知まで消えると、imc を作るきっかけになった見逃しが再発するためである。

## 8. 段階

| 段階 | 内容 | 状態 |
|------|------|------|
| 1 | 自前サーバー IMAP → Maildir → 全件一覧 | 実装済 |
| 2 | tag_rules.tsv による仕分け ＋ 毎朝通知 | 実装済 |
| 2.5 | POP3専用の第三者ISP（getmail） | 実装済 |
| 3 | Gmail（アプリパスワード） | `.env` 追記のみで可 |
| 4 | Outlook（Graph API, Mail.Read） | 保留（管理者の承認待ち） |
| 5 | Teams（Graph API, 自作） | 実装済 |

段階2.5は、IMAPを提供しない（かつ管理者権限も無い）第三者ISPのための分岐である。
mbsyncはIMAP専用でPOP3を一切話せないため、`.env`の`PROTOCOL`を`POP3`にすると
`initialize.sh`が代わりに`getmail`用の設定（`_var/getmail/getmailrc-<account>`）を
生成する。サーバー側には一切触らない。実例: Asahi Net（AWSの通知先として現役）。

段階3は `.env` にアカウントを足して `initialize.sh` を再実行するだけでよい。  
段階4は、当初 mbsync の `PassCmd` に OAuth2 アクセストークン取得スクリプトを噛ませる見込みだったが、
2026-10-20 に方針を変えた。段階5（Teams）で Graph API の認証（アプリ登録・デバイスコードフロー・トークン管理）が
揃ったので、同じアプリに委任権限 `Mail.Read` を足し、受信トレイの各メッセージを
`GET /me/messages/{id}/$value` で生の MIME のまま取得して `_var/maildir/outlook/` へ置く。
生の MIME なので、なりすまし判定やビューアーは他のメールと同じに働く。  
ところが、テナントの設定で `Mail.Read` には管理者の承認が必要だった（`ChannelMessage.Send` は利用者が自分で同意できた）。
IMAP 方式の `IMAP.AccessAsUser.All` も同様に承認が要る見込みである（仕様書に記載なし。推測です）。
そのため保留とし、Outlook は Web 版で見る。  
再開するときは、①アプリ登録の API のアクセス許可に `Mail.Read` を追加、②管理者に「管理者の同意を与える」を依頼、
③ `imc_teams_graph.py` の `SCOPES` に `Mail.Read` を足し、**直後に** `imc_teams_auth.sh login` する。
`SCOPES` はトークン更新のたびに要求されるので、同意前に足すと cron の Teams 取得が更新に失敗し続ける。
また、テナント内のメールは DKIM 署名が無いのが普通なので、`imc_suspicious_tag.sh` の unsigned が誤判定しないか実物で確かめる。  

## 9. ファイル配置

```
imc/
├── README.md / README.en.md      GitHub向けの入口（この文書への導線）
├── design.md / design.en.md      この文書（一次情報。原本は日本語）
├── instructions_to_ai_agent.md   AI Agentへの指示（一次情報・編集禁止）
│   └── .en.md                    その英語版
├── LICENSE                       MIT
├── initialize.sh                 冪等な初期化（これ1本で使える状態になる）
├── .env.template                 ユーザーが .env へコピーして手で書く
├── tag_rules.tsv                 仕分けルール（一次データ・public）
├── tag_rules.local.tsv.template  同上・個人を特定しうる送信者ルール用
│   └── tag_rules.local.tsv       （.gitignore対象。ユーザーが作る）
├── imc_secret_get.sh             .env から1値を取り出す（mbsync/getmail 共用）
├── imc_fetch.sh                  経路(mail|gmail|teams|all)ごとの取得 → 全件のタグ再計算
├── imc_mail_sync.sh              mbsync(IMAP) / getmail(POP3) → notmuch new
├── imc_tag_apply.sh/.py          ルールファイル(複数可)を全件へ再適用（stdin=全件JSON）
├── imc_mail_list.sh/.py          notmuch 検索 → tsv|json
├── imc_digest_format.py          一覧 → 通知本文
├── imc_digest_notify.sh          一覧 → 整形 → ntfy
├── imc_suspicious_tag.sh/.py     ヘッダーからなりすましを判定し tag:suspicious を全件へ再計算
├── imc_message_view.sh/.py       全経路を1画面で読む CUI（f で差出人を tag_rules.local.tsv へ登録）
├── imc_inbox_open.sh             imc_fetch.sh → imc_message_view.sh の順に呼ぶだけ（取り込み忘れ防止。束ねずに並べる）
├── imc_morning_run.sh            毎朝の一本道（タスクスケジューラが叩く）
├── teams_channels.local.tsv.template  Teams の取得対象チャネル一覧（team<TAB>channel）の雛形
│   └── teams_channels.local.tsv  （.gitignore対象。チーム名・チャネル名は勤め先を表すため）
├── imc_teams_auth.sh/.py         Microsoft Graph へのサインイン（デバイスコードフロー）と状態表示
├── imc_teams_graph.py            imc_teams_*.py が共用する最小の Graph クライアント（単独実行しない）
├── imc_teams_channel_list.sh/.py 所属するチームとチャネルの一覧（読むだけ）
├── imc_teams_channel_add.sh      Teams のチャネルを1つ teams_channels.local.tsv へ足す（先に取得し、1件以上保存できた時だけ足す。冪等）
├── imc_teams_message_list.sh/.py  1チャネルの <since> 以降の投稿を返信込みで取る（読むだけ）
├── imc_teams_message_fetch.sh/.py stdin のチャネル一覧ぶん <since> 以降の投稿を取る（読むだけ）
├── imc_teams_fetch.sh/.py        未取得の Teams 投稿を _var/maildir へ入れ notmuch で索引（段階5）
├── imc_teams_message_post.sh/.py stdin の本文を1チャネルへ自分として投稿（新規スレッドか返信）
├── imc_message_mask.sh/.py       Teams 投稿の固有名詞・連絡先を仮名（剛田、@goda など）に置き換える（AI は使わない。残す語は mask_keep.txt、仮名の元は mask_people.tsv）
├── imc_teams_masked_prepare.sh   取得 → 置き換え。伏せた文だけを _var/mask/pending.tsv に置く（文は表示しない）
├── imc_masked_web_review.sh/.py  家の LAN のスマホで、ヒトが伏せた文を読み、承認か破棄をする。終わるまで待つ
└── _var/                         二次情報。.gitignore 対象
    ├── maildir/                  IMAP/POP3両方の複製
    ├── notmuch/                  索引DB
    ├── getmail/                  POP3アカウント用設定(getmailrc-<account>)・状態
    ├── mbsyncrc                  .env から自動生成（IMAPアカウントのみ）
    ├── notmuch-config            .env から自動生成
    └── log/
```

`_var/` の中身は**すべて再生成可能**である。消して `initialize.sh` と `imc_mail_sync.sh` を  
実行すれば元に戻る。先頭の `_` は「一次情報ではない」ことを示す（大前提2）。  

## 10. 既知の設計上の割り切り

- **ntfy送信処理を `~/bin/ntfy/` と共有しない**。約25行の curl が重複する。
  共通化「できる」が、共通化「せざるを得ない」ものではない。トピックも用途も異なり、  
  本システムを単体で理解・移設できる利点のほうが大きい。  
- **`_var/mbsyncrc` に絶対パスが入る**。mbsync の `PassCmd` は作業ディレクトリが
  定まらないため避けられない。ただし生成物であり追跡対象外なので、原則違反の害は  
  リポジトリ外へ漏れない。  
- **パスワードは `.env` にのみ置く**。mbsync 設定ファイルには書かず、`PassCmd` 経由で
  都度読む。`.env` は 600 必須。スクリプトは mode を検査して拒否する。  
- **`imc_message_view.sh` のマウス選択は `clip.exe`（Windows 固有）でクリップボードへ送る**（2026-10-19）。
  端末どうしで標準的な OSC52 は、使用中の従来のコンソール（conhost）が対応していない。
  Windows Terminal へ移る案より、今の端末のまま使えることを優先した。  
  `clip.exe` には BOM なしの UTF-16LE・CRLF で渡す（BOM を付けると文字として貼り付けられる）。  
- **送ったメールは、受信箱とは別の送信箱に置く**（2026-12-15）。アドレス帳を別に持たず、
  メールそのもの（一次情報）から `imc_address_find.sh` で引く。送った相手も引けるよう、
  `IMC_ACCOUNT_<name>_SENT_FOLDER` を書いたアカウントだけ、送信済みフォルダーを
  `_var/outbox/` の別の Maildir と別の notmuch 索引（`notmuch-outbox-config`、タグ `sent`）に取る。  
  最初の案は、同じ索引に入れて `inbox` を外すことだった。付けてから外すまでの間に、送ったメールが
  受信箱に見える段差があり、受け取ったものと送ったものを 1 つの箱に札で束ねていた。
  山田の「inbox と outbox を分ければいいのでは？」で、分けて、引くときに組み合わせる形にした。
  受信箱の表示・毎朝の通知・タグの規則は送信箱を見ない。  
