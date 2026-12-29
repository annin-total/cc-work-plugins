# pluginize

手元で作ったスキル・hook・mod を、マーケットプレイスの規約に合わせて調整し、プラグインとして追加・更新する。PR の作成からマージ、手元への反映、動作検証、元ファイルの退避と削除までを行う。調整するのは主に次の 3 点。

- Windows・macOS の両方で動く書き方にする
- 絶対パス・ユーザー名・ホームの場所・社内の名前など、端末固有の値を設定か自動検出に置き換える
- マーケットプレイスの構成（マニフェスト・README・登録・テスト・version）に合わせる

既定の取り込み先はこのマーケットプレイス（annin-total/cc-work-plugins）。別のマーケットプレイスも指定できる。

## 導入

```text
/plugin marketplace add annin-total/cc-work-plugins
/plugin install pluginize@cc-work-plugins
```

マーケットプレイスを追加済みなら 1 行目は要らない。次に起動したセッションから使える。
このリポジトリを clone して Claude Code で開き、フォルダを信頼した場合は、導入しなくても有効になる。

## 前提

- Python 3.9 以上（元ファイルの退避と削除に使う）
- `git` と、PR を作るための `gh`（GitHub CLI、ログイン済み）
- 取り込み先のリポジトリに push できること（fork からの PR は想定していない）

## 使い方

```text
/pluginize:pluginize <取り込むスキル・hook・mod の場所>
```

「この hook をプラグインにして」と頼んでもよい。取り込み先・調整の案・プラグイン名は選択式で確認してから書き込む。

- 収録済みのプラグインがあれば、手元で加えた変更だけを移して `version` を上げる
- トークンなどの秘密の値は取り込まず、見つけた場所を知らせる
- 取り込み先の既定ブランチから作業ブランチを切り、PR を作る。CI の合格後、承認を得てからマージする
- 作業ツリーに未コミットの変更があれば、触らずに止めて扱いを尋ねる

## 元ファイルの退避と削除

元のファイルは、プラグイン側が新しいセッションで動くことを確かめるまで変更しない。確かめた後、`~/.local/share/pluginize/backups/<日時>/<新しい名前>/` に退避し、元とそれを指すリンク・hook の登録を消す（残すと、似たスキルが並んだり hook が二重に動いたりする）。
プラグインが未導入・無効・別の版のとき、または退避の後に元が変わったときは、何も消さずに止まる。

退避は自動では消えない。戻すときは「pluginize の退避から戻して」と頼む。元のファイルに秘密の値があれば、退避にも残る。

## 自動更新

外部のマーケットプレイスの自動更新は既定で無効。`/plugin` の Marketplaces 画面か、`~/.claude/settings.json` の `extraKnownMarketplaces.cc-work-plugins` の `"autoUpdate": true` で有効にできる。導入済みのプラグインだけが対象で、新しいプラグインは導入の操作が要る。

## 動作確認の状況

macOS で次を確認した。

- 架空の hook を使った、取り込みから PR 作成の直前までの試走
- 隔離した設定と git 型のマーケットプレイスを使った、導入・更新・退避・削除・復元と、未導入・無効・版違いのときに削除を拒むこと

Windows 実機では未確認（スクリプトのテストは CI の Windows で実行する）。

## 詳細

手順は [SKILL.md](skills/pluginize/SKILL.md)、調整の要点は [references/conventions.md](skills/pluginize/references/conventions.md)、マージ後の手順は [references/migration.md](skills/pluginize/references/migration.md) にある。
