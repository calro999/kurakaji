# クラカジ botランキング手動反映フロー

bot（feature_updater.py）は data/special_features/<slug>.json だけを更新し、
data-template-zero="1" の記事HTMLは自動再生成しない。第2弾ハブの自動作成も
SPINOFF_AUTO_CREATE_ENABLED=False で無効化済み。記事への反映はこの手動フローで行う。

## 手順
1. 差分確認（書き込みなし）: `python3 scripts/ranking_diff.py`
2. 新規未反映商品がある場合、scripts/ranking_overrides/<slug>.json に
   itemCode ごとの個別原稿（catchphrase / review_heading / editorial_review /
   pros / cons / pros_heading / cons_heading）を書き下ろす。
   bot生成文は定型文検品で落ちるため、そのまま使わない。
   価格・レビュー・仕様はJSONの実データだけを使い、捏造しない。
3. 適用: `python3 scripts/ranking_diff.py --apply`
   検品NGの記事は丸ごとブロックされる。警告の「14選/TOP14」等、
   件数表記がタイトル・metaに残っていないか手動確認して直す。
4. 再度 `python3 scripts/ranking_diff.py` で差分ゼロを確認する。
5. `npm run build` 成功と全記事機械検品（定型文ゼロ・リンク・メタ切断・
   390/360px横はみ出し）を通してから、まとめて1回だけコミット＆pushする。
   途中のpush・デプロイはしない（Vercel上限対策）。

## 認証情報
楽天API・Gemini・Blueskyの認証情報は環境変数のみ（GitHubシークレット経由）。
スクリプト内にデフォルト値を書かない。未設定ならエラーで止まる。
OpenRouterは不使用（参照を除去済み）。GITHUB_TOKENは自動発行。
