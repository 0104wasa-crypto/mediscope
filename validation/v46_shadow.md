# V4.6 外部採用ページの追加探索

V4.5 の凍結済み200施設を開発用に再利用する。2026-12-12 の独立調査では陽性57、確認範囲で未発見129、判定不能14。最終集計の自動一致は30施設・55/125ページ。候補の確認済み適合率は55/62で、未判定300件が残る。旧URL診断は29施設・53ページで日本語パス2件の差がある。比較時は両版と参照のパスに含まれる非ASCII文字だけをUTF-8でエスケープする。

未捕捉27施設の内訳は探索待ち13、時間・保存容量各1、DNS失敗4、過去の停止4、robots転送2、規約外部リンク1、サイト転送1。外部入口観測11施設は上記と重複する。すべて回収した場合でも41/57。95%には55施設が必要。停止理由を除外して分母を減らさない。

## 手順

リポジトリ直下で PYTHONPATH=.:engine_v25 を設定する。GitHub Actions の v46-shadow.yml は手動専用。main かつ無料枠確認済みのときのみ動作し、online は既定で無効。V4.5実行 48888943701 の原本2個をハッシュ検証する。期限切れ時は保管済みの同一ハッシュのZIPを使用する。別コホートへの置換は禁止。

```sh
export PYTHONPATH=.:engine_v25
python3 -m unittest test_external_v46 test_integrated_v41 test_unified_v45 test_evaluate_v45
python3 external_v46.py --checkpoint cp --baseline baseline/v45_holdout --out plan
```

cp は v45-private-checkpoint の展開先、baseline は v45-blind-prediction の展開先。オフラインでは plan.json と migration_review.csv を確認する。移転候補は自動更新しない。旧データに転送先が残っていない場合は元URLと停止理由を記載する。

実探索時のみ --online を追加し別の出力先 shadow を指定する。V46_FREE_CONFIRMED=yes、既存Supabase環境、LinuxのPopplerが必要。DB書き込みは既存の拒否ホスト台帳に限定。資料と実行結果は非公開で扱う。公式トップから現行リンクをたどり、外部遷移は一段、HTTPS、リンク先パス配下に限定する。1施設あたり追加20リクエスト、圧縮2MiB、全体35分。クエリ、検索、応募、別テナント、規約不明は保留。外部の勤務先不明や複数ページPDFは audit.json に残す。取得した原文は raw/ に保存。停止・残時間による未実行は捕捉に算入しない。

## 独立評価

探索終了後にのみ独立調査を渡す。reference 配下のファイル名は independent_facilities.csv と independent_pages.csv。cohort.json は当時の v45-independent-input を使用する。

```sh
python3 compare_v46.py --cohort cohort --baseline baseline/v45_holdout --prediction shadow --reference reference --out comparison
```

V4.6で追加した外部候補は external_workplace_review として区別し、比較時に証拠のあるものだけ自動枠に加える。comparison.json に増減、未判定数、適合率の上下限と入力ハッシュを保存する。v45_* 列は元の値。実行時間と試行数は audit.json で確認する。新規独立標本での再検証と候補判定を終えるまで本番投入しない。
