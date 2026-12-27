# Permission Assist Local RAG

このリポジトリでは、`data` 配下の `pdf` / `md` をRAG対象にして、ローカルLLMで照会できるようにします。

## ブラウザで業務に質問する・書類を審査する

下記の事前準備を済ませ、Ollama を起動してから、プロジェクト直下で次を実行します。追加の Web 用パッケージは不要です。

```powershell
.\.venv\Scripts\python.exe scripts\web_rag.py
```

この PC のブラウザで [業務支援画面](http://127.0.0.1:8765/) を開きます。サーバーの停止は実行した画面で Ctrl+C を押します。

更新時は Web サーバーを停止してから起動し直し、ブラウザを再読み込みしてください。画面だけを更新すると、古いサーバーが「内容を確認」などの新機能を受け付けないことがあります。

* **業務に質問** では自然文を入力して「質問する」を押します。業務は複数選択でき、未選択なら全資料を検索します。
* **書類を審査** では業務、審査指示書、申請書類を各1件以上選び「審査を実行」を押します。例えば業務に `kinzoku`、指示書に `start_notice_instructions.txt`、申請書に `start_notice_sample.txt` を選びます。選択した業務の書類だけが種類別に表示されます。業務の選択を外すと、その業務の一覧で選んだ書類も解除されます。
* 業務の候補は既定で `data/rag_sources/業務名/` 以下に PDF または Markdown があるフォルダです。別の資料フォルダで索引を構築した場合は、その索引の設定に従います。実行時に索引を差分更新します。
* `data/rag_sources/` と同じ業務名で、審査指示書は `checks/業務名/instructions/`、申請書・届出書・添付資料は `checks/業務名/submissions/` に保存します。PC から直接選ぶこともできます。UTF-8 の `.txt` と `.md` に対応します。ブラウザから送るデータは JSON 全体で 8 MB までです。業務や書類を追加したらページを再読み込みしてください。
* **内容を確認** は選択した書類ごとに表示されます。押すと TXT・Markdown の原文が開き、「閉じる」または Esc で選択を保ったまま戻れます。端末で選んだファイルのプレビューはブラウザ内で完結します。登録済みの書類は確認時と審査時にそれぞれ読み込むため、更新した場合は再度確認してください。
* 「実行設定」でモデル、検索件数（1～50）、キーワード検索のみの指定ができます。モデル候補は Ollama から取得します。実行前に画面上部の接続先とモデルを確認してください。質問・書類と検索資料は設定先の Ollama に送信されます。機密資料にはローカルの接続先とローカルモデルを使用してください。
* 審査結果の **検索で抽出した文書** には、検索で見つかりモデルに渡された資料が文書ごとに表示されます。回答中の Source 番号を一覧で開くと、該当箇所を読めます。「全文を確認」で Markdown の原文または PDF から抽出したテキストを表示します。PDF の画像やレイアウトは含みません。サーバーは直近500件の文書参照を保持します。再起動や文書の変更で全文を開けなくなった場合は再度審査してください。
* 業務に質問した場合は回答下の Source を開くと検索した該当箇所を確認できます。モードごとに直近の結果が残ります。ページを再読み込みすると消えるので、必要な回答は「結果をコピー」で保存してください。Web 画面では選択した書類や回答を自動保存しません。

## 同じ LAN の PC・スマートフォンから利用する

引数なしでは従来どおりこの PC 専用です。LAN モードは信頼できる小規模なネットワークで、全業務・書類の閲覧権限が同じ人だけで使ってください。認証は共通で、利用者別の権限や履歴はありません。処理は同時に1件までです。インターネットには公開せず、ルーターのポート転送や Ollama の 11434 番の受信許可は設定しません。

### 1. サーバーを起動する

PowerShell でプロジェクト直下から実行します。初回のみ `requirements-lan.txt` をインストールします。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-lan.txt
Get-NetConnectionProfile
Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias,IPAddress,PrefixLength
ollama list
```

信頼できるプライベートネットワークで、実際の IPv4、プレフィックス長、導入済みのローカル生成モデルを指定します。下記は例です。クラウドモデルは指定しないでください。モデルは LAN 画面から変更できません。

```powershell
$env:RAG_OLLAMA_MODEL = "gemma4:12b"
.\.venv\Scripts\python.exe scripts\web_rag.py --lan 192.168.11.23/24
```

この例では 192.168.11.23 のみで待ち受け、192.168.11.0/24 の端末から受け付けます。端末を限定するには起動コマンドの末尾に `--allow 192.168.11.30 --allow 192.168.11.31` のように端末の IPv4 を追加します。この場合はサーバー自身からもアクセスするならその IP も追加してください。サーバーの IP が変わると証明書も変わるため、DHCP 予約が便利です。

### 2. 端末に証明書を登録する

初回起動時にユーザーのホームの `.permission-assist/サーバーIP/` に専用証明書を作ります。発行用の秘密鍵は保存しません。**起動画面に表示される ca.cer だけ**を管理者が信頼できる経路で端末に渡します。server.key は厳重に管理し、フォルダーごと共有しないでください。組織管理の端末では管理者の手順に従います。

* Windows は ca.cer を開き「証明書のインストール」から「現在のユーザー」の「信頼されたルート証明機関」に登録します。
* [iPhone・iPad](https://support.apple.com/ja-jp/102390) はプロファイルをインストールした後、「設定」→「一般」→「情報」→「証明書信頼設定」で今回の証明書を有効にします。
* [Android](https://support.google.com/pixelphone/answer/2844832?hl=ja) は設定で「証明書のインストール」を検索し、CA 証明書として登録します。機種やブラウザによってはユーザー証明書を利用できません。

証明書は180日間有効です。更新時は停止後に対象 IP のフォルダーを別名に変更し、再起動して新しい ca.cer を登録します。古い証明書や利用を終了した端末の証明書は信頼設定から削除します。

### 3. Windows の受信設定と接続

必要な場合だけ、管理者 PowerShell で [受信規則](https://learn.microsoft.com/powershell/module/netsecurity/new-netfirewallrule) を作成します。IP と範囲は実際の LAN に合わせてください。パブリックネットワークには許可しません。Windows のネットワーク種別が Public の場合、管理者に信頼できる LAN か確認してからプライベート設定を検討してください。

```powershell
New-NetFirewallRule -Name PermissionAssistLAN -DisplayName "Permission Assist LAN" -Direction Inbound -Action Allow -Profile Private -Protocol TCP -LocalAddress 192.168.11.23 -LocalPort 8765 -RemoteAddress 192.168.11.0/24
```

同じ LAN のブラウザで起動画面の URL（例 `https://192.168.11.23:8765/`）を開き、ユーザー名 `rag` と起動時に表示されたパスワードを入力します。証明書の警告が出たら先に進まず、IP・端末の時刻・証明書を確認します。接続できない場合は端末間通信の禁止設定、ゲスト Wi-Fi、受信規則、許可 IP も確認します。

共有端末ではプライベートブラウズを使い、終了後はそのウィンドウをすべて閉じます。Ctrl+C でサーバーを停止し、再起動するとパスワードが変わります。受信規則が不要になったら管理者 PowerShell で `Remove-NetFirewallRule -Name PermissionAssistLAN` を実行します。

## e-Gov の法令を Markdown で保存する

仮想環境を有効にし、プロジェクトのルートで実行します。

```sh
python -m pip install -r requirements.txt
python scripts/egov_to_markdown.py "https://laws.e-gov.go.jp/law/507AC0000000075" -o data/rag_sources/egov/metal.md
```

`-o` を省くと、現在のフォルダーに `507AC0000000075.md` のような法令ID名で保存します。
同名のファイルは上書きします。条文へのリンク（`#` 以降）を渡しても法令全体が対象です。
時点指定などのクエリ付きURLには対応していません。図や様式など、元のレイアウトは再現されません。

## 推奨ベースLLM

### 第一候補

- `gemma3:4b`
  - 米国産（Google DeepMind）
  - 軽くて扱いやすく、日本語も比較的安定
  - 手元Macでの応答速度を優先しやすい

### 第二候補

- `llama3.1:8b`
  - 米国産（Meta）
  - `gemma3:4b` より回答品質を上げやすい
  - そのぶんメモリ負荷と初回ロードは重め

### 日本語重視の候補

- `sbintuitions/sarashina2.2-3b-instruct-v0.1`
  - 日本産（SB Intuitions）
  - 日本語特化の方向性は魅力
  - ただしこのリポジトリの初期実装は Ollama 前提なので、すぐ使うならまずは `gemma3:4b` を推奨

## この構成でのおすすめ

まずは `gemma3:4b` をベースに始めるのが無難です。

- 体感速度を優先しやすい
- 日本語の要約・説明・根拠提示に十分実用的
- `data` 配下の法令・届出様式系RAGとの相性がよい

品質をもう一段上げたくなったら、同じRAGスクリプトのまま `llama3.1:8b` に差し替える運用が簡単です。

## 事前準備

### 1. 仮想環境を作成

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

このリポジトリの現時点のスクリプトは標準ライブラリ中心なので、追加のPython依存は必須ではありません。

### 2. Ollama をインストール

公式:

- <https://docs.ollama.com/macos>

### 3. モデルを取得

```bash
ollama pull gemma3:4b
```

必要に応じて:

```bash
ollama pull llama3.1:8b
```

### 4. Ollama を起動

```bash
ollama serve
```

アプリ版を入れた場合は起動済みなら不要です。

## Google Colab で使う場合

1. マイドライブに `permission-assist` を作り、手元の `checks` と `data` をフォルダ構成ごとコピーします。`data/rag_index.sqlite3` とその `-shm`、`-wal` は不要です。Colab と Drive で利用を許可された資料を使ってください。
2. [Google Colab](https://colab.research.google.com/) に [local_rag.ipynb](colab/local_rag.ipynb) をアップロードし、手順 1〜9 を順に実行します。手順 1 で Drive への接続を許可します。フォルダがない場合は自動で作成されるので、手順 4 までに下記の場所へ資料を配置します。
3. 手順 9 の「業務に質問」で質問文を入力します。業務は複数選択でき、未選択なら全資料を検索します。「書類を審査」では対象業務、審査指示書、申請書類を選択します。例として `kinzoku` の `start_notice_instructions.txt` と `start_notice_sample.txt` を使えます。端末から追加した審査書類は Drive に保存されません。
4. モデル、検索件数（1〜50）、キーワード検索のみ、取得本文の全文表示を設定し、「質問する」または「審査する」を押します。初回は Ollama と回答モデル、ハイブリッド検索ではさらに `bge-m3` を取得します。数 GB の通信が必要です。GPU ランタイムを推奨します。

```text
マイドライブ/permission-assist/
├── data/rag_sources/kinzoku/   参考資料（Markdown・PDF、サブフォルダ可）
└── checks/kinzoku/
    ├── instructions/           審査指示書（UTF-8 の TXT・Markdown）
    └── submissions/            申請書・届出書・添付資料（同上）
```

業務を追加するときは、両方の `kinzoku` にあたる名前をそろえます。旧 Colab 版を使っていた場合は `permission-assist/rag_sources` を `data` 内に移し、`checks` 直下の書類を上記の用途別フォルダに振り分けます。

同じ画面から設定を変えて繰り返し実行できます。資料の変更は実行時に反映されます。業務や書類の選択肢を更新するには手順 9 を再実行します。索引はランタイム内に作るため、ランタイムが変わった場合は手順 1 から実行してください。共有前に入力と出力を確認してください。

プロジェクト直下で `python scripts/build_colab.py` を実行すると、ノートブックと従来の Markdown 資料 ZIP を再生成できます。配布前に ZIP 内の資料を確認してください。

## RAGインデックス作成

ローカル版の `ask` は実行時に資料を確認し、検索前に索引を自動更新します。常駐監視は行いません。初回は依存パッケージをインストールして Ollama を起動し、埋め込みモデルを取得します。

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
ollama pull bge-m3
python scripts/local_rag.py update
```

生成先:

- `data/rag_index.sqlite3`

### 資料の更新と確認

| コマンド | 動作 |
|---|---|
| `python scripts/local_rag.py status` | 更新前の差分、本文のない資料、現在の登録数、ベクトル数、検索できる業務名を表示。索引は更新しません。 |
| `python scripts/local_rag.py update` | 初回作成または差分更新。削除された資料を索引から除外します。 |
| `python scripts/local_rag.py ask "質問"` | 差分更新してから検索し、回答を生成します。 |
| `python scripts/local_rag.py ask "質問" --no-auto-update` | 現在の索引を使います。削除済みの資料も次の更新までは残ります。 |
| `python scripts/local_rag.py build` | 全件を読み直して再構築します。PDF抽出方法を変えた場合などに使います。 |

既定の対象は `data` 以下の Markdown と PDF です。毎回ファイル内容の SHA-256 を比較し、追加・変更された資料を分割します。同一ファイル内で本文が変わらないチャンクはベクトルを再利用します。旧索引は初回に全資料を照合します。変更前のファイルや元の資料をプログラムが削除することはありません。読み込みに失敗した場合は資料の更新を取り消します。ベクトル作成に失敗した場合は全文索引で検索し、次のハイブリッド更新で不足分を再試行します。

別の資料フォルダを使う場合は、初回の `update` に `--data-dir 資料フォルダ --db 別の索引.sqlite3` を指定します。次回からは `--db` だけで同じ資料フォルダと分割設定を使えます。登録先フォルダ自体を変更するには `build --data-dir ...` を実行してください。

### 業務別に検索する

`data/rag_sources/kinzoku/` のように業務単位でフォルダを作ります。業務フォルダ内はさらに分類できます。独自の資料フォルダに `rag_sources` がない場合は直下のフォルダ名が業務名です。

```powershell
python scripts/local_rag.py ask --instruction-files checks/kinzoku/instructions/start_notice_instructions.txt --notice-files checks/kinzoku/submissions/start_notice_sample.txt --business kinzoku --model gemma4:12b --show-context
```

`--business` を省略すると全資料を検索します。共通資料も使う場合は `--business kinzoku --business common` のように繰り返します。指定されたフォルダのいずれかに属する資料に絞ってから、全文検索・部分一致検索・ベクトル検索の候補を選びます。業務指定は検索範囲にのみ適用され、差分更新は索引全体が対象です。自動更新時には他業務の新規・変更チャンクも埋め込み先の Ollama に送信されます。

### 埋め込みモデルと検索方式

既存の全文索引にベクトルを追加する場合や、モデルを変更してベクトルだけを更新する場合は、`build` の代わりに次を実行します。

```bash
python scripts/local_rag.py embed
python scripts/local_rag.py ask "事業をやめる場合の手続は？" --show-context
```

- `build` と `ask` は `--search-mode hybrid` が既定です。従来の検索だけを使う場合は `--search-mode keyword` を指定します。ベクトルがない場合や埋め込み API が利用できない場合は警告を出してキーワード検索に切り替えます。`embed` の失敗時は更新前の索引が残ります。
- 埋め込み用の `--embed-model`（環境変数 `RAG_EMBED_MODEL`、既定 `bge-m3`）は索引作成時と質問時で揃えます。回答用の `--model` とは独立しています。モデルの中身を更新した場合も `embed` を再実行してください。
- `--host`（環境変数 `OLLAMA_HOST`、既定 `http://localhost:11434`）の Ollama に、索引作成時はチャンク本文、検索時は質問全文（指定した審査ファイルの内容を含む）を送ります。キーワード検索を選んだ場合も、回答生成には Ollama を使用します。
- `--show-context` で各候補のキーワード順位とベクトル順位を確認できます。`-` はその検索の候補外です。

ローカル版では、e-Gov 形式の Markdown に `## 第一条` などの見出しがあれば、条ごとに1チャンクを作ります。長い条文も項・号を含めてまとめ、隣の条文とは重複させません。前文は直後の条に含め、条番号のない附則は附則ごとにまとめます。

法令名・法令番号・施行日・出典URL は SQLite の `documents` に、区分（本則・附則）と章名は `chunks` に、本文と別の列で保存します。メタデータは全文検索や採点には使いません。検索後、各条文に対応する情報をモデル入力と `--show-context` の保存ファイルに付けます。施行日は原資料の記載値で、日付による絞り込みは行いません。

法令以外の Markdown は、先頭の `#` を資料名、冒頭の `- Source:` を出典URL として読み取り、見出しごとに本文をまとめます。`##` から `######` までの階層を保持し、本文がない親見出しは子に引き継ぎます。冒頭の説明文は独立したチャンクになります。

資料名と出典URL は `documents.document_title`、`documents.source_url` に、見出しの階層は `chunks.heading_path` に保存します。検索後に各 Source に「資料名」「出典URL」「見出し」を付けます。見出しだけに含まれる語は本文検索の対象外です。

見出しのない Markdown と PDF は従来どおり段落と文字数で分割します。`--chunk-size`（既定値 1200）と `--chunk-overlap`（既定値 150）はこの場合にのみ適用されます。

## 質問する

### `ask` の実行オプション早見表

**通常は資料を追加・変更・削除した後、そのまま `ask` を実行できます。** 一般質問でもファイル審査でも、検索前に索引を自動更新します。初回は索引を作成するため、事前に `build` や `update` を実行する必要はありません。

| 目的 | 指定例 | 省略時の動作・注意点 |
|---|---|---|
| 質問文を直接渡す | `ask "必要な添付書類は？"` | ファイル審査と併用できません。 |
| 審査指示書を渡す | `--instruction-files 共通指示.txt 個別指示.txt` | ファイル審査では1件以上必須です。 |
| 申請書と別紙を渡す | `--notice-files 申請書.txt 別紙.txt` | ファイル審査では1件以上必須です。全ファイルをまとめて審査します。 |
| 検索する業務を絞る | `--business kinzoku --business common` | 省略時は全資料を検索します。複数業務はオプションを繰り返します。 |
| 現在の索引をそのまま使う | `--no-auto-update` | 省略時は索引全体を差分更新します。`--business` は検索範囲だけに適用されます。 |
| 検索方式を選ぶ | `--search-mode keyword` | 既定は `hybrid` です。`keyword` では全文索引を更新し、ベクトルの作成を省略します。 |
| 根拠資料の件数と内容を確認する | `--top-k 4 --show-context` | 既定は上位8件です。`--show-context` で抜粋を表示し、取得した全文を保存します。 |
| モデルを選ぶ | `--model gemma4:12b --embed-model bge-m3` | 回答生成用と埋め込み用を別々に指定できます。 |
| 資料と索引の保存先を選ぶ | `--data-dir data/rag_sources --db outputs/example.sqlite3` | 初回の既定は `data` と `data/rag_index.sqlite3` です。既存の索引では登録済みの資料フォルダを使います。 |

**更新前に差分を確認したい場合**は `python scripts/local_rag.py status` を実行します。次の例では自動更新を止めるため、追加した資料はまだ検索されず、削除した資料も索引に残っていれば検索対象になります。

```powershell
python scripts/local_rag.py status
python scripts/local_rag.py ask "必要な添付書類は？" --business kinzoku --no-auto-update --model gemma4:12b
```

全オプションは `python scripts/local_rag.py ask --help` で確認できます。

### 既定モデルで実行

```bash
source .venv/bin/activate
python scripts/local_rag.py ask "特定金属くず買受業の開始届出に必要な要件を教えてください"
```

### モデルを明示して実行

```bash
source .venv/bin/activate
python scripts/local_rag.py ask "営業廃止届出書のポイントは何ですか" --model gemma3:4b
```

### 取得したRAGコンテキストも表示

```bash
source .venv/bin/activate
python scripts/local_rag.py ask "本人確認記録の保存期間は何年ですか" --show-context
```

`--show-context` を付けると、各 Source のパス、種類、チャンク番号と、改行や連続する空白をまとめた本文の先頭25文字を表示します。続きがある場合は末尾に「…」を付けます。

取得した全チャンクの全文は、実行ごとにプロジェクト直下の `outputs/retrieved_context_日時.txt` に UTF-8 で保存し、保存先をコンソールに表示します。モデルには全文を渡します。`--show-context` を省略した場合はファイルを作成しません。

### 審査指示書と申請内容を別々に指定する

仮想環境を有効にして、プロジェクトのルートで実行します。Windows PowerShell、macOS、Linux で同じコマンドを使えます。

```bash
python scripts/local_rag.py ask --instruction-files checks/kinzoku/instructions/start_notice_instructions.txt --notice-files checks/kinzoku/submissions/start_notice_sample.txt --top-k 8 --model gemma3:4b --show-context
```

申請や届出の種類、見出し、項目名に制限はありません。審査指示書には確認項目、判断基準、回答形式を記載します。申請書には審査対象の内容を記載し、添付資料も指定できます。各ファイルは UTF-8（BOM 付き可）のテキストで用意してください。PDF や Word の申請書はあらかじめテキストに変換してください。

- `--instruction-files` と `--notice-files` にはそれぞれ1件以上を指定します。従来の `--instructions-file` と `--notice-file` も使えます。
- 複数のパスは空白区切りで並べるか、オプションを繰り返します。全ファイルを一度の審査で扱い、種類・番号・ファイル名と本文をモデルに渡します。案件ごとに独立させたい場合は別々に実行してください。
- 質問文の直接指定は一般質問として扱います。ファイル指定とは併用できません。
- 根拠資料は対象業務のフォルダに格納してください。審査指示書・申請書は索引の対象外のフォルダに置いてください。キーワード検索で該当資料がない場合もファイル審査を続け、検索資料による裏付けがない旨をモデルに伝えます。

### 複数の指示書・申請書と業務を組み合わせる

次の PowerShell 例では、指示書2件と申請書・別紙の計4ファイルを一つの案件として審査します。検索対象は `data/rag_sources/kinzoku/` と `data/rag_sources/common/` の両方です。ファイル名と業務名は手元の構成に合わせて置き換えてください。

```powershell
python scripts/local_rag.py ask `
  --instruction-files checks/kinzoku/instructions/common.txt checks/kinzoku/instructions/criteria.txt `
  --notice-files checks/kinzoku/submissions/application.txt checks/kinzoku/submissions/attachment.txt `
  --business kinzoku --business common `
  --model gemma4:12b --show-context
```

ファイルは空白区切りで並べます。パス自体に空白がある場合は `"checks/kinzoku/submissions/申請書 別紙.txt"` のようにパスごとに引用符で囲みます。業務名は `--business` の後に1件ずつ指定します。

### 検索件数を設定する

Colab 版の「検索件数」 に相当する設定は `--top-k` です。検索で取得するチャンク数の上限を1以上の整数で指定します。同じ PowerShell セッションで設定を使い回すには、次のように環境変数を設定し、コマンドから `--top-k` を省略します。

```powershell
$env:RAG_TOP_K = "4"
python scripts/local_rag.py ask --instruction-files checks/kinzoku/instructions/start_notice_instructions.txt --notice-files checks/kinzoku/submissions/start_notice_sample.txt --show-context
```

優先順位は `--top-k`、環境変数 `RAG_TOP_K`、既定値の8件の順です。

質問文として審査内容を直接渡すこともできます。`{{...}}` が未置換のまま残っていると検索前に停止します。

### PowerShellでコンテキスト表示が文字化けする場合

質問の検索には成功していても、`--show-context` の表示が文字化けする場合は、実行前にコンソールとPythonの出力をUTF-8に設定します。

```powershell
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [Console]::OutputEncoding
$env:PYTHONUTF8 = "1"
```

設定後、上記の審査コマンドを再実行してください。

### 届出審査で指定モデルを使用する

審査は LLM に一本化しました。`--review-engine` は省略できます。既存の `--review-engine llm` も使えます。`--search-mode` は根拠資料の検索方法を指定します。

審査指示書に記載した観点に沿って、申請書と検索資料をモデルが照合します。出力はモデルが生成した審査支援情報です。固定ルールによる判定や引用の自動照合は行わないため、指摘と引用は原資料で確認してください。

Ollamaに登録されているモデル名は、次のコマンドで確認できます。

```powershell
ollama list
```

`gemma4:12b` を使用する例:

```powershell
python scripts/local_rag.py ask --instruction-files checks/kinzoku/instructions/start_notice_instructions.txt --notice-files checks/kinzoku/submissions/start_notice_sample.txt --model gemma4:12b --show-context
```

審査では、長時間の内部推論を避けるため、Ollamaのthinking機能を既定で無効にしています。また、最大1200生成トークン、1回のOllama呼び出しにつき300秒のタイムアウトを設定しています。モデル呼び出しを開始すると、モデル名、thinkingの状態、タイムアウトを標準エラー出力へ表示します。

応答時間をさらに短くしたい場合は、取得チャンク数と最大生成トークンを減らします。

```powershell
python scripts/local_rag.py ask --instruction-files checks/kinzoku/instructions/start_notice_instructions.txt --notice-files checks/kinzoku/submissions/start_notice_sample.txt --model gemma4:12b --top-k 4 --max-output-tokens 800 --timeout-seconds 180
```

- `--timeout-seconds`: Ollamaの応答を待つ最大秒数です。既定値は300秒です。
- `--max-output-tokens`: モデルが生成する最大トークン数です。既定値は1200です。
- `--top-k`: RAGコンテキストへ含める取得チャンク数の上限です。省略時は環境変数 `RAG_TOP_K`、未設定なら8件です。小さくすると高速化できますが、必要な根拠を取得できない可能性があります。
- `--think`: モデルのthinking機能を明示的に有効にします。処理時間が大幅に長くなる場合があるため、通常の審査では指定しないでください。

審査には Ollama の起動が必要です。モデル名が誤っている場合やモデルが利用できない場合は、Ollamaから返されたエラー内容を表示します。

モデルによる結果は法的な確定判断ではありません。重要な申請・届出では、回答に示された根拠を原典で確認してください。

## 実装の方針

- 検索対象: `data` 配下の `pdf` / `md`
- PDF抽出: `pdftotext -layout` がなければ `pypdf` を使います。画像だけのPDFには別途OCRが必要です。
- インデックス: SQLite FTS5 と同じデータベースの `embeddings` テーブル
- 推論: Ollama の `http://localhost:11434/api/chat`

ローカル版では BM25 と部分一致によるキーワード順位、全チャンクとのコサイン類似度によるベクトル順位をそれぞれ最大 `max(2 × top_k, 8)` 件取得します。パスとチャンク番号で重複をまとめ、各順位の `1 / (60 + 順位)` を合計する RRF で統合します。ファイル審査では指示書と申請書の本文ごとに検索し、同じ本文は一度だけ使います。検索方式ごとに各ファイルの順位を RRF で統合し、ハイブリッド検索ではさらにキーワード順位とベクトル順位を統合します。最終的に全体で上位 `top_k` 件を返します。
