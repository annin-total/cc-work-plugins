# マージ・反映・元ファイルの整理

PR を出した後の手順。`<name>` はプラグイン名、`<skill>` はプラグイン側のスキル名、`<market>` はマーケットプレイス名（marketplace.json の `name`）。
同梱スクリプトは `python3` → `python` → `py -3` の順に、`--version` が `Python 3.` を返したもので動かす。

## マージする

次をまとめて示し、承認を得てから `gh pr merge` でマージする。マージの方式は、対象リポジトリの直近の履歴と許可された方式に合わせる。

- PR の URL・差分の要点・CI の結果・確かめていないこと
- マージの後に**削除するものの一覧**（元のファイル、それを指すリンク、settings の hook 登録）と退避先

CI が落ちている、または終わっていない PR はマージしない。マージ済みかどうかは `gh pr view <番号> --json state,mergeCommit` で確かめる。

## この端末へ反映する

1. `claude plugin marketplace list --json` に `<market>` が無ければ、登録してよいか尋ねてから `claude plugin marketplace add <owner/repo>`。
2. `claude plugin marketplace update <market>`
3. 未導入なら `claude plugin install <name>@<market>`、導入済みなら `claude plugin update <name>@<market>`

自動更新が有効でも、この手順は省かない。自動更新は導入済みのプラグインだけが対象で、セッション開始後しばらく遅れて動くため。
外部のマーケットプレイスの自動更新は既定で無効。有効にするときは、利用者の承認を得て `~/.claude/settings.json` の `extraKnownMarketplaces.<market>` に `"autoUpdate": true` を足す（書き換える前にコピーを取る）。

## 動かして確かめる

次をすべて満たすまで、元のファイルには触らない。

- `claude plugin list --json` の `version` がマージした版で、`enabled` が `true`
- `installPath` の中身が、マージ後の既定ブランチの `plugins/<name>/` と一致する（Claude Code が作る `.in_use` は除く）
- **新しいセッション**で実際に動く。今のセッションには反映されていないので、一時ディレクトリで `claude -p` を起動する
  - スキル: `/<name>:<skill>` に小さな題材を渡し、成果物を見る。破壊的な機能は、使い捨てのリポジトリなど失ってよいものだけに向ける
  - hook: 発火する操作をさせ、出力や副作用を見る。元の登録が残っている間は二重に動くので、プラグイン側が動いた証拠を `--debug` などで確かめる
  - mod: `claude -p` では描画されない。読み込みまでを確かめ、画面の確認は利用者に頼む

## 元を退避して削除する

削除の対象が、承認された一覧と変わっていないか確かめる。元を指すリンクは `~/.claude/skills`・`~/.agents/skills` などを `find <dir> -maxdepth 1 -type l` で調べる。
元がリンクのときは、リンクだけを消し、実体（開発用リポジトリなど）は残る。

```text
python3 "${CLAUDE_SKILL_DIR}/scripts/retire.py" backup --source <元> --name <skill> [--link <リンク>]...
python3 "${CLAUDE_SKILL_DIR}/scripts/retire.py" remove --backup <backup の出力の場所> --plugin <name>@<market> --version <版>
```

- 退避先は `~/.local/share/pluginize/backups/<日時>/<skill>/`。フォルダ名と SKILL.md の `name` は新しい名前になる
- `remove` は、プラグインの導入・有効・版・スキルの有無と、退避の一致を確かめ、1 つでも欠けると何も消さずに止まる。止まったら原因を直す。`rm` で代わりに消さない
- hook は、先に settings の該当エントリだけを外す。書き換える前に settings を同じ退避先の日時フォルダへコピーし、書き換えた後に JSON として読めることを確かめる。続けてスクリプト本体を同じ手順で消す。ほかの設定から参照されているファイルは消さない

## 削除した後にもう一度確かめる

新しいセッションで、プラグイン側が動くことと、元の名前のスキルや hook が残っていないことを確かめる。
動かなければ戻し、原因を調べて報告する（settings はコピーから戻す）。

```text
python3 "${CLAUDE_SKILL_DIR}/scripts/retire.py" restore --backup <退避先>
```
