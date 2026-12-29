# ohtsuka-agent-skills

どのリポジトリでも使える、個人用の Claude Code スキル集です。会社・製品・顧客に固有の事実（リポジトリ名、環境名、チケット番号、社内 URL、人名）は入れていません。固有の事実は各リポジトリの `CLAUDE.md` や規約スキルに置き、ここのスキルからは「リポジトリの決まりを調べる」手順で指します。

## スキル一覧

### 文章を書く

| スキル | 中身 | 使うとき |
|---|---|---|
| `readable-tech-writing` | 読み手基準の執筆ルールと、公開前の推敲の手順 | 設計書・レポート・記事を書く、推敲する |
| `design-doc` | 設計書・調査レポートの章立て、色とステータスの意味、図と表の規約 | 設計書を書く・更新する |
| `confluence-ops` | Confluence を壊さずに更新する技術ノウハウとスニペット | Confluence のページを作る・更新する |
| `pr-writing` | PR 本文・レビューの総評・行コメント・返信の文面 | PR に文面を書く |
| `chat-message` | Slack などに送る文面（依頼・結果・質問・報告・自動通知） | チャットに投稿する |

### PR とレビュー

| スキル | 中身 | 使うとき |
|---|---|---|
| `pr` | 検証 → PR 作成 → 監視 → 振り返りの順序と、必ず止まる点 | 「PR 作って」「実装終わった」 |
| `pr-operations` | PR の作成・更新の手順、スタック PR、ロックファイル、レビュー依頼の条件 | `gh pr create` の前、ラベル・スタックを扱うとき |
| `pr-watch` | CI とレビューコメントの監視、直すものと返すものの境界 | PR を出したあと |
| `pr-reflect` | PR のレビュー指摘から判断基準を取り出して残す | PR がマージされた、レビューが一巡した |
| `review-desk` | レビューに関する自分の手番を集めて仕分け、順に片付ける（集計スクリプトつき） | 「レビュー溜まってる」「レビューして」 |

### 計画

| スキル | 中身 | 使うとき |
|---|---|---|
| `ticket-planning` | チケットの起票・分割・見積もり・スプリントへの割り付けの判断基準 | 起票、見積もり、計画の引き直し |

### 認証とセキュリティ

| スキル | 中身 | 使うとき |
|---|---|---|
| `security-response` | 脆弱性対応を、診断から修正のリリースまで進める手順（依頼文・チケット・レビュー観点の型つき） | 脆弱性診断、脆弱性の修正 PR のレビュー |
| `redirect-url-validation` | 戻り先 URL の検証の穴と、実装・テストケースの型 | `return_to` を受け取る実装、オープンリダイレクトのレビュー |
| `idaas-capability-model` | 認証基盤の機能を13軸に分けた見取り図と、Cognito・Auth0 の対応 | 認証基盤の選定・設計・移行の検討 |
| `private-npm-packages` | GitHub Packages の private npm パッケージの公開と取り込み、401・403 の読み分け | パッケージが取得できない、別リポジトリへ導入する |

### スキルを作る

| スキル | 中身 | 使うとき |
|---|---|---|
| `skill-authoring` | スキルにするかの判定、切り方、description、書かないもの、置き場（プロジェクトの入口スキルのひな形つき） | スキルを作る・直す・消す |

## 入れ方

### シンボリックリンクで入れる（個人のスキルとして）

```bash
git clone <このリポジトリの URL> ~/src/ohtsuka-agent-skills
```

```bash
~/src/ohtsuka-agent-skills/install.sh
```

`~/.claude/skills/<名前>` にリンクが張られ、`git pull` するだけで更新されます。一部だけ入れるときは名前を渡します。

```bash
~/src/ohtsuka-agent-skills/install.sh pr-writing chat-message
```

外すときは `--uninstall` を付けます（このリポジトリを指すリンクだけを外します）。

**同じ名前のスキルを持つリポジトリでは、個人のスキルのほうが優先されます。** チームのリポジトリに同名のスキル（`pr-writing` など）があり、そちらを使いたいときは、その名前を入れないか、次の plugin として入れます（名前に接頭辞が付くので衝突しません）。

### plugin として入れる

Claude Code の中で、次の2つを実行します。

```
/plugin marketplace add <GitHub の owner>/ohtsuka-agent-skills
```

```
/plugin install ohtsuka-agent-skills@ohtsuka-agent-skills
```

スキルは `ohtsuka-agent-skills:pr-writing` のように接頭辞つきで入ります。private リポジトリでも、手元の git が読める認証を持っていれば追加できます。

### Claude Code 以外のエージェントで使う

各スキルは `SKILL.md`（frontmatter に `name` と `description`）と、`references/`・`scripts/` だけでできています。Agent Skills の形式を読めるエージェントなら、`skills/` をそのスキル置き場にリンクすれば使えます。

## 前提にしている道具

| スキル | 要るもの |
|---|---|
| `pr*`・`review-desk` | GitHub CLI（`gh`）。スタック PR を使うなら `gh stack` 拡張 |
| `review-desk` | Python 3（標準ライブラリだけ）。Slack・Confluence の分を集めるなら、それぞれの MCP |
| `confluence-ops`・`design-doc` | Atlassian の MCP。REST で更新するなら API トークン（環境変数で渡す） |
| `security-response` | 起票に Jira を使うなら Atlassian の MCP |

`review-desk` の集計スクリプトの設定（AI レビューの bot のアカウント名など）は、`skills/review-desk/references/queue.md` の「スクリプトの設定」にあります。

## 直すとき

`skill-authoring` に従います。要点は次の3つです。

- 会社・製品・顧客に固有の事実を書かない。日付つきの事例や進捗も書かない
- スキルを足す・名前を変える・消すときは、この README の一覧と、ほかのスキルからの参照を一緒に直す
- `SKILL.md` は500行未満。詳しい内容は `references/` に分ける

固有の語が混ざっていないかは、コミットの前に検索して確かめます。

```bash
grep -rnE '[a-z0-9-]+\.atlassian\.net|slack\.com/archives/|[A-Z]{3,6}-[0-9]{3,}' skills
```
