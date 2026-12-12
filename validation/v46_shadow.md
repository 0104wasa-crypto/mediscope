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

## V4.6.1 差分（上記の探索条件を一部更新）

現行の採用ページから直接リンクされた同一HTTPSホストの文書に限り、次の例外を追加した。リンク先を推定生成しない。robots、規約、拒否履歴、リクエスト上限、勤務先照合は継続する。

- 医師・診療科のリンクで job パラメータが1個だけの求人詳細。値は英数字、ハイフン、アンダースコアの1〜80文字。パスは従来の範囲内。
- 医師を明示するリンクの WordPress 年月別 uploads PDF。
- job-gear.net の施設パスから同名に 2 が付く一覧・詳細へ直接リンクがある場合。パスの一致だけで勤務先を確定しない。

manual_review.csv は停止・帰属不明・移転候補・自動経路なし等を含む確認用。no_verified_route は既存の医師優先候補も新規経路もない場合。外部経路の保留と自動候補は併存する。redirect_review.csv は今回の実行で記録できた別ホスト転送候補。どちらも自動書換えなし。制限停止先は再試行せず、公式名簿等で照合する。

2026-12-12 の凍結200施設で自動候補59施設、手動確認134施設（経路なし64施設を含む）。未一致27施設のうち11施設に自動経路。参照URLを仮に「医師募集」というラベルでリンクされたものとして判定する事後診断では、パス等が対象となり得る範囲は6施設14件から10施設24件。リンク実在、本文取得、帰属確認は未検証。参照URLを探索入力に渡さない。URL完全一致以外の候補は個別判定し、厳密一致の指標を維持する。
