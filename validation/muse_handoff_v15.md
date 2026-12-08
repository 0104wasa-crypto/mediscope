# Mediscope → Muse 独立検証 v1.5

## 目的と固定条件

2026-12-09に固定した一都三県24施設（各都県6、病院12・診療所12）を使用する。既知の検証施設ID260件およびその時点の同一ウェブホストを選定時に除外。過去のDB状態を層化抽出にだけ使用し、Muse・独立調査担当者に渡さない。各層8施設（既存の医師求人候補・要確認・範囲内根拠なし）。少数・層化標本であり、全施設の代表性は保証しない。選定後に施設を入れ替えない。

今回の検証は「Pythonによる原文取得」と「Museによる2段階の求人判定」と「Pythonによる照合」。Groq等のAI APIは使用しない。PDF・外部法人サイト・取得できなかったページ・許可されないページは手動確認に残す。捕捉できたHTMLの原文は構造化抽出済みで、完全なHTMLや完全なサイトの証明ではない。

## 出力ファイル

- muse_input.json：全施設の判定用原文。muse_packets/ 以下には施設別の同じ形式のファイルがある。負荷に応じて施設単位で処理する。
- muse_extract.txt：工程1（事実抽出）の指示文。
- muse_judge.txt：工程2（判定）の指示文。
- independent_review.csv：施設情報のみと空欄の正解ラベル。モデル結果や既存DB判定は含まない。
- observations.jsonl：取得日時、URL、解析した本文・区画、探索状況、未確認リンクの保存記録。独立調査との差分確認用。
- capture_manifest.json / summary.json：収集状況と欠落状況。

## 工程1：Museで事実抽出

Museに対象のJSONファイルと muse_extract.txt を渡す。アプリの対応機能に合わせてファイル添付または本文貼り付けを使う。以下を追記して、1区画ずつ独立して処理する。

「入力の bundles の各要素を別々に判定してください。ファイルの packet_digest と bundle_id を変更しないでください。原文IDをその区画内だけで使用してください。各区画に対して事実抽出JSONを answer に格納し、次の形式のJSONだけを出力してください。未処理区画を無理に作らないでください。外部検索は行わないでください。」

```json
{"packet_digest":"入力の値をそのままコピー","results":[{"bundle_id":"入力にあるID","answer":{"kind":"unknown","kind_ids":[],"jobs":[]}}]}
```

出力を facts.json として保存。各施設を個別に処理した場合は、その施設のpacket_digestを維持し、個別に以下の処理を行う。複数ファイルのIDやダイジェストを合成して推測しない。

## 工程2：原文と事実抽出結果から判定

ローカルのリポジトリで以下を実行する。AI APIは呼び出さない。抽出の根拠IDが誤っていても、実在する根拠だけを残し、警告付きで判定に進む。抽出エラー・未処理を「募集なし」に変換しない。

```sh
python3 muse_handoff_v15.py prepare-judge --packet muse_input.json --answers facts.json --out judge_input.json
```

Museに judge_input.json と muse_judge.txt を渡し、次を追記する。

「bundles の各 source を全て確認し、facts_hint は参考情報としてだけ利用してください。fact_issues があれば元の原文を最初から読み直してください。原文に存在する根拠だけで判定し、前工程の誤りを引き継がないでください。外部検索は行わないでください。各 source の bundle_id と入力の packet_digest を維持し、answer に工程2のJSONを入れた以下の形式だけを返してください。」

```json
{"packet_digest":"入力の値をそのままコピー","results":[{"bundle_id":"入力にあるID","answer":{"kind":"unknown","kind_ids":[],"jobs":[]}}]}
```

judgments.json として保存し、次のコマンドで照合する。

```sh
python3 muse_handoff_v15.py verify --packet muse_input.json --answers judgments.json --out verified.json
```

原文引用、状態・雇用形態、勤務先等を検証。勤務先が明示的に別施設なら別施設候補、確認できない場合はunknown。根拠が不足した区画は不明として残す。一律の第3段階AI監査は実施しない。必要な場合のみ人またはMuseで追加確認し、独立評価の最初の出力は固定して変更しない。

## 独立した正解データの作成（Museの判定を見ない別担当者）

independent_review.csv だけを渡し、各施設の公式サイト・運営法人の公式採用ページ・公式PDF等をアクセス可能な範囲で調査する。公式ページが変更された場合や確認不能な場合はその理由を残す。求人媒体の情報は根拠としない。採用終了・充足、研修医・専攻医のみ、歯科医師のみ、別施設の求人を区別する。求人探索に関する利用規約やアクセス制限を遵守する。

reference_status は以下のいずれか：
- target_open_wording：対象施設で一般医師の現時点の募集文言、または条件付き受付の明示を確認。実際の採用継続・雇用主への確認ではない。
- no_target_open_wording_in_checked_scope：公式サイト等の確認範囲では対象施設の現時点の募集文言を発見できなかった。募集がないことを証明するものではない。
- unknown：アクセス不可、対象施設帰属不明、日付不明、探索不足、情報変更などで判断できない。

evidence_urls, reviewed_at, scope_notes は既知ラベルで必須。target_open_wording では evidence_quotes（募集文の短い原文）と workplace_evidence（対象施設である根拠）も必須。可能な限り原文取得日に近い時点で調査し、時点差による変更が解消できなければunknownとする。24施設のIDは維持し、未知の施設・欠落・不一致を除外目的で入れ替えない。

正解ラベルを固定してから、モデル結果と比較する。

```sh
python3 muse_handoff_v15.py evaluate --report verified.json --reference independent_review.csv --out evaluation.json
```

指標は「対象施設の募集文言候補」の適合率・捕捉率、判定未確定率、評価可能な参照ラベル数。未知の参照は除外して件数を明示し、対象施設に募集文言があるのに候補を出せなかった場合は捕捉漏れ（未確定を含む）とする。真陰性は正候補を出さなかったという意味のみ。対象のサイト全体の求人不存在や雇用主確認済みの求人とは区別する。施設の結果が個別ファイルの場合、各verified.jsonのfacilitiesをID重複なしで統合してから全24施設を評価する。今回の小標本で全体精度を断定しない。
