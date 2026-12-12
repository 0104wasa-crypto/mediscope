# V4.6.2 保存原文の再判定

V4.6.1 の実行 48913310074 で保存した 200 施設を使った開発検証。新規標本での性能や現在の募集状況は未評価。参照データは比較工程だけで読む。実行結果は非公開で扱い、原文と参照データをリポジトリに入れない。

## 再現手順

v46-private-shadow.zip の SHA-256 が 4ab518de800be44aa0185afad6663723578e00329d653fbf7dfda8c509bdecbf であることを検証し、live461 に展開する。cohort と baseline は V4.5 実行 48888943701 の独立調査入力と予測原本。reference は凍結した独立調査結果。出力先には新しいディレクトリ名を使う。

```sh
export PYTHONPATH=.:engine_v25
python3 -m unittest test_external_v46 test_integrated_v41 test_unified_v45 test_evaluate_v45
python3 replay_v462.py --shadow live461/shadow --out replay462
python3 compare_v46.py --cohort cohort --baseline baseline/v45_holdout --prediction replay462 --reference reference --out paired462
```

再判定は保留された外部HTMLのうち、リンク元と対象原文のハッシュを確認できるUTF-8文書を対象とする。自己リンク、転送、制限停止、別施設の明示は追加対象外。旧候補を保持する加算方式。出力内の raw は元の shadow からの相対パス。証拠は replay.json に保存される。

比較時に任意で --reviews adjudicated.csv を指定できる。列は facility_id,review_url,candidate_status,evidence_quote,workplace_evidence,reviewed_at,notes。比較するいずれかの版に存在する候補だけを指定。relevant は原文と対象施設の確認が必要。supplemental は参照陽性で取得済みの自動候補に限り、施設ごとに一度だけ数える。URL一致の集計には影響しない。

## 開発検証の記録

| 指標 | V4.6.1 | V4.6.2 |
|---|---:|---:|
| 参照URL一致施設 | 31/57 | 33/57 |
| 一致ページ | 56/125 | 58/125 |
| 別URLの原文確認を含む施設 | 34/57 | 36/57 |

追加3件は施設名を明記した募集表、公式から直接到達した施設名入り医師採用サイト、検索フォームと実勤務地を区別できた求人一覧。最後の1件はカンマのURL表記差を維持し補助指標のみで数えた。別URLの確認は一部の候補を選んだ事後検証で、網羅的な適合率ではない。

上限13施設はすべて20リクエスト。公式からの医師関連の経路を優先し診療案内や問診票を後回しにした。本人確認停止18施設のうち保存本文では名称のみ15、住所のみ3。電話番号のマスタは保存されないため照合対象外。名称と都県省略住所が同一文書で一致し得る2件は次回再確認用。探索順変更と本人確認の効果はオンライン再取得まで加算しない。
