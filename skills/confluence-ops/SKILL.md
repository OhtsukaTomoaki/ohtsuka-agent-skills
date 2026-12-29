---
name: confluence-ops
description: Confluence のページを作成/更新するときの技術ノウハウと storage XHTML スニペット集。インラインコメントを消さないための REST 部分編集方式、MCP の Markdown コンバータ由来の落とし穴（CDATA が壊れる・パネルマクロは1行）、update は全置換なので直前に必ず get する、画像添付は REST API で行う、といった回避策とコピペ用スニペット（status / info / warning / note / expand・表・色付き span）を収録。Confluence ページを書く・更新する・壊れた表示を直す作業では必ず適用する。設計書としての章立て・色の意味論・工数表の規約は design-doc 側。
---

# Confluence 更新オペレーション

> **使う MCP は Atlassian 公式リモート MCP（`https://mcp.atlassian.com/v2/mcp`）**。サーバーの登録名は環境で違う（`atlassian-v2`・`atlassian`・`claude_ai_Atlassian` など）ので、ツール名の接頭辞は自分の環境のものに読み替える。v1 のエンドポイントではツール名が違う（`getConfluencePage`・`updateConfluencePage`・`createConfluencePage`・`searchConfluenceUsingCql`）。sooperset/mcp-atlassian は CVSS 10.0 の脆弱性が出たため使わない。4章の落とし穴は sooperset 版の Markdown→storage コンバータで確かめたもので、**Confluence 自体の仕様ではない**。公式 MCP は HTML+ 形式を受け取るので再現しないものもある。**初めて使う書き方は先にスモークテスト（4-3）を通す**。

## 0. ツール名の対応

本文の「MCP 方式」は公式リモート MCP のツールを指す。旧版の名前が残っている箇所は次の表で読み替える。

| 操作 | 公式リモート MCP（`mcp__atlassian-v2__*`） | 旧: sooperset/mcp-atlassian（使わない） |
|---|---|---|
| 取得 | `getConfluenceContent` | `confluence_get_page` |
| 更新 | `updateConfluenceContent` | `confluence_update_page` |
| 作成 | `createConfluenceContent` | `confluence_create_page` |
| 検索 | `searchConfluence`（CQL） | `confluence_search` |
| 上記以外 | `discover` で探して `executeRead` / `executeWrite` で呼ぶ | — |

節単位の更新（旧 `confluence_update_page_section`）に当たるツールは公式 MCP に無い。一部だけ直すときは 3章の REST 方式を使う。

更新本文（`content` / `body`）は Markdown 扱いだが、**Confluence storage 形式の raw XHTML（マクロ・表・色付き span）はそのまま通る**。ただし以下の落とし穴がある。

## 1. 🚨 まず更新方式を選ぶ

Confluence の更新には2つの経路がある。**インラインコメントが付いているページを MCP 方式で更新すると、他人のコメントを機能的に破壊する**（2章・3章）。着手前に必ず選ぶ。

| | MCP 方式（`updateConfluenceContent`） | REST 方式（API v2 + storage） |
|---|---|---|
| 中身 | Markdown を渡す → サーバーが storage に変換 → **全置換** | 取得した storage を文字列編集 → **storage のまま PUT** |
| インラインコメント | **消える（アンカーが外れる）** | **保持される** |
| macro-id | 毎回再生成（履歴が全書き換えに見える） | 保持（差分が最小） |
| コンバータの落とし穴 | CDATA・パネル改行の制約あり（4章） | **無関係（変換されないため）** |
| 手間 | 小（ツール1回） | 中（スクリプト＋トークン取得） |

**判断基準**:

- インラインコメントが1つでも付いている → **REST 方式（必須）**
- 既存ページの一部だけ直す → REST 方式（差分が小さく、事故りにくい）
- 新規ページ作成、コメントゼロのページの全面改稿 → MCP 方式でよい

## 2. 更新の直前チェック（毎回・省略不可）

update は**全置換**であり、設計書はチームメンバーや別ツールからも編集される。**更新の直前に必ず**次の3点を確認する。

1. **バージョン番号**が自分の把握している番号と連続しているか。飛んでいたら中間バージョンの編集内容を確認し、自分の変更にマージする（取得せず更新して他人の編集を消した事故が実際にある）
2. **インラインコメントのマーカー数**（`inline-comment-marker` の出現数）。1つ以上あれば MCP 方式は使えない
3. **コメントのアンカー文字列**（`inline-original-selection`）。編集しようとしている箇所にコメントが付いていないか

<details>
<summary>チェック用スクリプト</summary>

```python
import base64, json, os, re, urllib.request
BASE = "https://<your-site>.atlassian.net/wiki"; USER = "<your-email>"; PAGE_ID = "<page-id>"
tok = os.environ["CONFLUENCE_API_TOKEN"]  # 値はスクリプトに書かず、環境変数で渡す
auth = base64.b64encode(f"{USER}:{tok}".encode()).decode()

def get(url):
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {auth}"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)

page = get(f"{BASE}/api/v2/pages/{PAGE_ID}?body-format=storage")
body = page["body"]["storage"]["value"]
print("version:", page["version"]["number"], "| markers:", body.count("inline-comment-marker"))
for c in get(f"{BASE}/api/v2/pages/{PAGE_ID}/inline-comments?limit=50").get("results", []):
    props = c.get("properties") or {}
    print(c["id"], c.get("resolutionStatus"), "|", props.get("inline-original-selection"))
```
</details>

## 3. 🚨 REST 方式: インラインコメントを壊さない更新

### なぜ壊れるか

インラインコメントを付けると、Confluence は**本文にマーカーを埋め込む**（このときページのバージョンも上がる）。

```html
<h1><ac:inline-comment-marker ac:ref="71e7c8a4-...">結論サマリー</ac:inline-comment-marker></h1>
```

MCP 方式で本文を渡し直すと、このマーカーが消える。するとコメントは残るがアンカーを失い、UI 上で **「このコンテンツは削除されました」** と表示されて議論が追えなくなる。**コメント本文は消えないが、どこへの指摘か分からなくなるため実質破壊**（2026-08 に5件のコメントを一度に壊した実事故）。

### 手順

1. storage を取得（2章のスクリプト）
2. **取得した storage を土台に、変更したい箇所だけ文字列置換する**。全文を書き直さない ← これが本質
3. `PUT /api/v2/pages/{id}` に `representation: "storage"` で送る。`version.number` は取得値 +1
4. 更新後に再取得し、マーカー数が減っていないことを確認（5章）

```python
# 続き: 部分置換して PUT
new_body = body.replace("<旧テキスト>", "<新テキスト>")   # 必要な数だけ replace
assert new_body != body, "置換対象が見つからない（storage の実際の表記を確認する）"
assert new_body.count("inline-comment-marker") == body.count("inline-comment-marker")

payload = json.dumps({
    "id": PAGE_ID, "status": "current", "title": page["title"],
    "body": {"representation": "storage", "value": new_body},
    "version": {"number": page["version"]["number"] + 1, "message": "<変更内容>"},
}).encode()
req = urllib.request.Request(f"{BASE}/api/v2/pages/{PAGE_ID}", data=payload, method="PUT",
    headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"})
with urllib.request.urlopen(req) as r:
    print("updated to v", json.load(r)["version"]["number"])
```

### 🚨 置換対象の文字列は REST で取得した storage から切り出す

**MCP と REST v2 は同じページでもマクロの属性順が違う**。MCP は `ac:macro-id` が先、REST v2 は `ac:name` → `ac:schema-version` → `ac:macro-id` の順で返す。

```html
<!-- 旧 sooperset 版 MCP（confluence_get_page + convert_to_markdown: false） -->
<ac:structured-macro ac:macro-id="d78ab425-..." ac:name="status" ac:schema-version="1">
<!-- REST（GET /api/v2/pages/{id}?body-format=storage） -->
<ac:structured-macro ac:name="status" ac:schema-version="1" ac:macro-id="d78ab425-...">
```

MCP の出力を見て書いた置換文字列は REST の storage に一致せず 0 件になる（2026-09 に遭遇）。**PUT に使う本文と同じ経路で取得した文字列から置換対象を切り出す**。マクロを目印にするなら、属性順に依存しない `macro-id` の値だけを検索する。

置換は `assert new.count(old) == 1` のように**件数で検証する**。`!= body` だけだと想定外の多重一致に気づけない。

章ごと差し替える/消すときは全文を書き直さず、開始と終了の目印を `index()` で探して splice する。見出しの anchor マクロの macro-id が安定した目印になる。

```python
i = new.index('ac:macro-id="<4章見出しのmacro-id>"')   # 差し替える範囲の先頭
j = new.index('ac:macro-id="<5章見出しのmacro-id>"')   # 次の章の先頭
i, j = new.rindex("<h1>", 0, i), new.rindex("<h1>", 0, j)  # 見出しタグの頭まで戻す
new = new[:i] + "<h1>4. ...（差し替え後）</h1><p>...</p>" + new[j:]
```

### PUT 後に一致しない差分は2種類だけ正常

送った文字列と保存後の storage は完全一致しない。以下はサーバー側の正規化なので問題なし。それ以外の差分があれば壊れているので調べる。

- `→` などの非ASCII記号が文字実体参照（`&rarr;`）に変換される
- `ac:macro-id` を書かなかったマクロに id が付与される

### アンカー文字列そのものを直したいとき

マーカーの**内側のテキスト**を変えるとアンカーは壊れる。次のいずれかを選ぶ。

- マーカータグを維持したまま内側だけ書き換える（アンカーは生き残るが、コメントと本文の対応がずれる可能性を承知の上で）
- 該当コメントに返信して「この記述はこう直した」と経緯を残し、解決をユーザーに依頼してから編集する（**推奨**。議論の履歴が残る）
- 削除する記述にコメントが付いている場合は、勝手に消さずユーザーへ確認する

### 既存ページの表に幅と列幅を後から付ける

列の多い表が狭くて読めないページを直すときも、全文を書き直さず、**表の開始タグと `<colgroup>` だけを差し替える**。列数ごとの開始タグと幅の決め方は 10章「表」。

1. storage を取得（2章のスクリプト）
2. `<table …>…</table>` ごとに先頭行の `<th>`・`<td>` を数え、4列以上の表だけ開始タグを書き換えて `<colgroup>` を差し込む
3. マーカー数と `<colgroup>` の数を assert してから PUT（上の「手順」と同じ payload）
4. 再取得して属性が残っているか確認（5章）

```python
# 続き: 表ごとに列数を数え、開始タグと colgroup を差し替える
import html

def px(s):                       # 半角 8.3px・全角 14.5px 換算
    return sum(8.3 if ord(c) < 0x2E80 else 14.5 for c in s)

def col_widths(rows, total):
    n = len(rows[0])
    floor, weight = [], []
    for i in range(n):
        col = [r[i] for r in rows if len(r) == n]            # 結合セルのある行は数えない
        runs = [len(m) for c in col for m in re.findall(r"[!-~]+", c)]  # 折り返せない英数字の並び
        floor.append(min(max(max(runs, default=0) * 8.3, px(col[0])) + 34, 380))
        text = col[1:] or col
        weight.append((sum(px(c) for c in text) / len(text) + 1) ** 0.8)
    rest = total - sum(floor)
    assert rest >= 0, "下限の合計が表の幅を超える（表を分けるか列を減らす）"
    w = [round(f + rest * x / sum(weight), 1) for f, x in zip(floor, weight)]
    w[-1] = round(total - sum(w[:-1]), 1)                    # 合計を表の幅に合わせる
    return w

def widen(m):
    table = m.group(0)
    assert table.count("<table") == 1, "入れ子の表は対象外"
    rows = [[html.unescape(re.sub(r"<[^>]+>", "", c))
             for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)]
            for r in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)]
    n = len(rows[0])                                         # 先頭行のセル数 = 列数
    if n <= 3:
        return table
    total = 1280 if n <= 5 else 1800
    cols = "".join(f'<col style="width: {w}px;"/>' for w in col_widths(rows, total))
    table = re.sub(r"<colgroup>.*?</colgroup>", "", table, count=1, flags=re.S)
    attrs = re.sub(r'\s(?:data-layout|data-table-width)="[^"]*"', "",
                   re.match(r"<table([^>]*)>", table).group(1))   # ほかの属性は残す
    return re.sub(r"<table[^>]*>",
                  f'<table data-table-width="{total}" data-layout="center"{attrs}><colgroup>{cols}</colgroup>',
                  table, count=1)

TABLE = re.compile(r"<table[^>]*>.*?</table>", re.S)
new_body = TABLE.sub(widen, body)
wide = sum(len(re.findall(r"<t[hd][\s>]", re.search(r"<tr.*?</tr>", t, re.S).group(0))) >= 4
           for t in TABLE.findall(body))
assert new_body.count("<colgroup>") == wide
assert new_body.count("inline-comment-marker") == body.count("inline-comment-marker")
```

- 列数は先頭行のセル数で数える。**先頭行に `colspan` がある表と入れ子の表はこのスクリプトでは扱えない**ので、その表だけ手で `<colgroup>` を書く
- `assert rest >= 0` で止まった表は、幅を広げても収まらない。表を分けるか列を減らす（`design-doc` 1-4）
- 保存後は `<col style="width: 133.0px;" />`（`/` の前に空白）に正規化される。上の「PUT 後に一致しない差分」と同じく正常
- 2026-11 に7列の表を含むページへこの方式で適用し、再取得で属性が残ることを確認した。**確認したのは storage 上の保存まで**で、ブラウザでの見た目は適用後に目で確かめる

## 4. MCP 方式を使うときの落とし穴（Markdown コンバータ由来）

REST 方式では発生しない。MCP 方式を選んだときだけ関係する。

### 4-1. 🚨 CDATA は書かない

`<ac:plain-text-body><![CDATA[...]]></ac:plain-text-body>` を content に直接書くと、コンバータが CDATA を破壊し、コード本文が通常段落になって `]]>` が残骸として表示される（行頭の一部が消失することもある）。

**コードブロックは Markdown のフェンス記法で書く**。前後に空行を入れること。コンバータが正しい code マクロ + CDATA に変換してくれる。

````
<h2>3-2. 全体シーケンス</h2>
<p>説明文...</p>

```text
（シーケンス図）
```

<h2>3-3. 実装イメージ</h2>
````

### 4-2. 🚨 パネルマクロは1行に詰めて書く

info / note / warning など `<ac:rich-text-body>` を持つパネルマクロを**複数行に分けて書くと、create/update_page が詳細なしの「Error calling tool」で失敗する**（content が Markdown として行単位で解釈されるため、マクロタグ途中の改行で raw XHTML ブロックが壊れる。2026-08 に二分探索で特定した実事故パターン）。

- パネルマクロは開始タグから `</ac:structured-macro>` まで**改行を入れず1行で書く**。本文が複数 `<p>` あっても同様に連結する
- パネル内で箇条書きが必要な場合も `<ul>/<ol>` は使えない（別の既知エラー）ので、`<p>` を並べて書く
- `<table>` は複数行で書いても問題ない（空行を挟まなければ1ブロックとして扱われる）
- 原因不明のエラーが出たら、内容を半分ずつ削って再試行する二分探索で壊れている要素を特定する

### 4-3. 新しいサーバーでの最初の1回: スモークテスト

本番ページを触る前に、検証用ページを1枚作って以下4要素を含む最小内容を投げ、raw で取得して壊れていないか確認する。壊れる要素が分かれば、以降はその回避策だけ考えればよい。

1. Markdown フェンスのコードブロック（→ code マクロ + CDATA になるか）
2. 1行に詰めた info パネル
3. ステータスマクロ入りの表
4. 色付き span

### 4-4. 日本語が別文字に化ける事故に注意

長文を MCP 方式で投げると、まれに漢字が別言語の文字に置き換わる（「循環」→ キリル文字混入など）。**更新後の返却内容または raw を必ず目視確認し、化けていたら該当箇所だけ直して再更新する**。2026-08 に複数回発生。

## 5. 更新後は必ず raw で検証する

更新後に raw（API v2 の `body-format=storage`）で取得し、以下を確認する:

- **`inline-comment-marker` の数が更新前と同じか**（減っていたらコメントを壊している）
- code マクロに `<ac:plain-text-body><![CDATA[` が入っていてスペースが保持されているか
- status / info / warning / note マクロが残っているか
- 4列以上の表に `data-table-width` と `<colgroup>` が残っているか（`<col>` の数が列数と一致するか）
- 区分の色を付けたセルに `data-highlight-colour` が、目次を置いたページに `toc` マクロが残っているか
- `]]>` の残骸・本文の欠落・文字化けがないか

崩れていた場合は、REST 方式なら該当箇所だけ再置換、MCP 方式なら全文を組み直して再更新する。

## 6. 大きなページはローカルにファイルとして組んでから流す

XHTML 全文をチャット上で組み立てず、いったんローカルのファイルに書いてから送る。利点は3つ。

- 二分探索デバッグのとき、削る/戻すを差分で管理できる
- 直前に get した raw と diff を取れるので、他人の編集を消していないか目視確認できる
- 失敗して再試行するときに全文を打ち直さずに済む

## 7. 新規ページ作成時

- **親ページとタイトルは勝手に決めず、ユーザーに確認する**。既存の兄弟ページの命名に合わせるのが原則
- 大きなページをいきなり `create_page` すると失敗しやすい。**最小内容（`<p>` 1つ）で create → 全文反映**の2段階にすると、切り分けも安全もしやすい
- 初めて触る既存ページは get して内容を確認する（誤上書き防止）。実質空でない場合は上書き前にユーザーへ確認

## 8. 画像添付は REST API で行う（MCP からは不可）

MCP には添付アップロード機能がないが、REST API なら可能。図は SVG を HTML に包んで Chrome headless で PNG 化するのが手軽（日本語フォントも綺麗に出る）。

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu \
  --force-device-scale-factor=2 --default-background-color=FFFFFFFF \
  --window-size=1160,790 --screenshot=out.png "file://$PWD/diagram.html"
```

- 新規追加: `POST /rest/api/content/{pageId}/child/attachment`（multipart、ヘッダ `X-Atlassian-Token: nocheck`）
- **複数ファイルを1リクエストにまとめると 400 になる。1ファイルずつ POST する**
- 同名ファイルの差し替え: `POST /rest/api/content/{pageId}/child/attachment/{attachmentId}/data`（新規 POST は「同名あり」で 400）
- 本文からの参照: `<ac:image ac:align="center" ac:layout="center" ac:width="900"><ri:attachment ri:filename="out.png"/></ac:image>`
- 認証情報は `.claude/mcp.env` の `CONFLUENCE_USERNAME` / `CONFLUENCE_API_TOKEN` を、`.claude/scripts/mcp-env.sh python3 script.py …` で起動して環境変数として受け取る（`.claude/mcp.env` の Read はフックで拒否される）。**トークンをコマンド行に直書きせず、スクリプト内で読む**（curl 直書きは権限で拒否されることがあるので Python スクリプト化が確実）

## 9. その他の挙動

- 見出しには自動で anchor マクロが挿入されるが、表示に影響しないので気にしない
- ページタイトルは既存のものを維持する（update 時に title 必須のため、先に get で確認）
- インラインコメントの解決（resolve）は MCP からできない。対応後はユーザーに Confluence 上での解決を依頼する

## 10. storage XHTML スニペット集

そのままコピーして使う。`ac:macro-id` は書かなくてよい（サーバー側で付与される）。各要素をどういう意味で使うかは `design-doc` の意味論に従う。

### 凡例（設計書ページの冒頭に必須）

```html
<p><strong>凡例:</strong>　<strong><span style="color: rgb(222,53,11);">赤太字 = リスク・必須対応・判断の核心</span></strong>　/　<strong><span style="color: rgb(0,102,68);">緑 = 安全側・後方互換（挙動が変わらないこと）</span></strong>　/　<ac:structured-macro ac:name="status" ac:schema-version="1"><ac:parameter ac:name="title">採用</ac:parameter><ac:parameter ac:name="colour">Green</ac:parameter></ac:structured-macro> <ac:structured-macro ac:name="status" ac:schema-version="1"><ac:parameter ac:name="title">不採用</ac:parameter><ac:parameter ac:name="colour">Red</ac:parameter></ac:structured-macro> = 検討案の採否</p>
```

### ステータスマクロ

```html
<ac:structured-macro ac:name="status" ac:schema-version="1"><ac:parameter ac:name="title">採用</ac:parameter><ac:parameter ac:name="colour">Green</ac:parameter></ac:structured-macro>
<!-- colour: Green / Red / Yellow, title: 採用 / 不採用 / 確認中 / 後続検討 / 要PDM合意 など -->
```

### パネル（info / warning / note）

```html
<ac:structured-macro ac:name="info" ac:schema-version="1"><ac:parameter ac:name="title">タイトル（省略可）</ac:parameter><ac:rich-text-body><p>本文</p></ac:rich-text-body></ac:structured-macro>
<!-- ac:name を warning / note に変えると黄色/灰色パネルになる -->
<!-- 🚨 MCP 方式では必ず1行で書く（改行を入れるとエラー。4-2 参照） -->
```

### 表（比較表・工数表）

```html
<table data-layout="default" data-table-width="960"><tbody>
<tr><th><p>列1</p></th><th><p>列2</p></th></tr>
<tr><td><p>セル内は必ず p で包む</p></td><td><p>セル内にステータスマクロや色付き span を置ける</p></td></tr>
</tbody></table>
```

上は3列以下の表の形。**4列以上は開始タグを変えて表を広げ、`<colgroup>` で列ごとの幅を指定する**（いつ広げるかの規約は `design-doc` 1-4）。

| 列数 | 開始タグ | `<colgroup>` |
|---|---|---|
| 3列以下 | 上のスニペットのまま（`data-layout="default"`） | 書かない |
| 4〜5列 | `<table data-table-width="1280" data-layout="center">` | 書く |
| 6列以上 | `<table data-table-width="1800" data-layout="center">`（全幅） | 書く |

```html
<table data-table-width="1280" data-layout="center"><colgroup><col style="width: 80.0px;"/><col style="width: 300.0px;"/><col style="width: 700.0px;"/><col style="width: 200.0px;"/></colgroup><tbody>
<tr><th><p>#</p></th><th><p>ホスト名</p></th><th><p>説明</p></th><th><p>状態</p></th></tr>
<tr><td><p>1</p></td><td><p><code>auth.example.co.jp</code></p></td><td><p>説明文の列がいちばん広い</p></td><td><p>採用</p></td></tr>
</tbody></table>
```

- `<colgroup>` は `<table …>` の直後、`<tbody>` の前に置く。`<col>` は列の数だけ並べ、**幅の合計を `data-table-width` の値に合わせる**
- 全幅（1800）の表は、画面の幅に合わせて列の比率を保ったまま縮む

列ごとの幅は次の手順で決める（計算するスクリプトは 3章「既存ページの表に幅と列幅を後から付ける」の `col_widths`）。

1. 下限を出す。その列でいちばん長い「折り返せない英数字の並び」（ホスト名・パラメータ名・`<code>` の中身）の文字数 × 8.3px ＋ 余白 34px。見出しセルの文字が収まる幅のほうが大きければそちらを採る。上限は 380px
2. 残りの幅（表の幅 − 下限の合計）を、各列の本文の平均の長さ（半角 8.3px・全角 14.5px 換算）の 0.8 乗に比例して配る
3. 日本語の文章はどこでも折り返せるので下限に含めない。結果として、番号・状態の列は狭く、説明文の列は広くなる

**確認できている範囲**:

- REST 方式（API v2 の storage を PUT）で、`data-table-width`・`data-layout="center"`・`<colgroup>` が保存後も残ることを確認した（2026-11）
- Atlassian 公式リモート MCP（HTML+ 形式）でも指定できる。**ただし属性名が storage と違う**（下の「HTML+ 形式で書くとき」。2026-11 に検証用ページで確認）

#### HTML+ 形式で書くとき（Atlassian 公式リモート MCP）

表の幅は `data-width`、列ごとの幅は**各セルの `data-colwidth`** で書く。保存後の storage は REST 方式と同じ形（`data-table-width` と `<colgroup>`）になる。

```html
<table data-layout="center" data-width="1280"><tbody>
<tr><th data-colwidth="80"><p>#</p></th><th data-colwidth="300"><p>ホスト名</p></th><th data-colwidth="700"><p>説明</p></th><th data-colwidth="200"><p>状態</p></th></tr>
<tr><td data-colwidth="80"><p>1</p></td><td data-colwidth="300"><p><code>auth.example.co.jp</code></p></td><td data-colwidth="700"><p>説明文の列がいちばん広い</p></td><td data-colwidth="200"><p>採用</p></td></tr>
</tbody></table>
```

| HTML+ に書いたもの | 結果 |
|---|---|
| `<table data-layout="center" data-width="1280">` | 保存される。storage では `data-table-width="1280" data-layout="center"` |
| 各セルの `data-colwidth="80"` | 保存される。storage では `<colgroup><col style="width: 80.0px;" />…` |
| `<colgroup><col style="width: …"/>` | **エラーにならず、黙って捨てられる**（列幅が付かない） |
| `<table data-table-width="1280">` | **`Unsupported attribute` で create が失敗する** |

- `data-colwidth` は**すべての行のすべてのセル**に同じ値を書く。数値は単位なし（`"80px"` は不可）
- 列数ごとの幅（1280 / 1800）と列幅の決め方は storage と同じ
- storage 用のスニペットを HTML+ にそのまま貼ると、`<colgroup>` が黙って消える。**書き込みの応答に含まれる storage で `<colgroup>` が付いたかを確かめる**
- 既存の表を HTML+ で編集するときは、取得した `data-colwidth` をそのまま残す。落とすと列幅が均等に戻る

#### セルの背景色（変更の区分）

区分（新設・変更・撤去予定）を示すセルに背景色を付ける。いつ使うか・色の意味は `design-doc` 1-6 と 2章。

```html
<td data-highlight-colour="#e3fcef"><p>新設</p></td>      <!-- 緑 -->
<td data-highlight-colour="#fffae6"><p>変更</p></td>      <!-- 黄 -->
<td data-highlight-colour="#f4f5f7"><p>撤去予定</p></td>  <!-- 灰 -->
```

- 色を付けるのは区分を示すセルだけ（「区分」の列、または区分ごとに分けた表の 1 列目）。行全体には付けない
- 図の枠の色も同じ系統にする（SVG 側で緑・黄・灰を使う）

**確認できている範囲**:

- REST 方式（storage を PUT）で、`<td>` の `data-highlight-colour` が保存後も残ることを確認した（2026-11）
- ブラウザでの見た目は未確認。特にダークモードで文字が読めるかは、適用後に目で確かめる
- MCP 方式・HTML+ 形式での書き方は未確認。使うなら検証用ページで試し、保存後の storage に属性が残ったかを確かめる

### 目次マクロ

凡例の直下に置く（いつ置くかは `design-doc` 1-1）。

```html
<ac:structured-macro ac:name="toc" ac:schema-version="1"><ac:parameter ac:name="minLevel">1</ac:parameter><ac:parameter ac:name="maxLevel">2</ac:parameter></ac:structured-macro>
```

- `minLevel` 〜 `maxLevel` は載せる見出しの深さ。h1〜h2 にすると、章と節までが並ぶ
- REST 方式（storage を PUT）で保存後も残ることを確認した（2026-11）。MCP 方式・HTML+ 形式では未確認

### 色付きテキスト

```html
<strong><span style="color: rgb(222,53,11);">リスク・核心（赤太字）</span></strong>
<strong><span style="color: rgb(0,102,68);">安全側・改修不要（緑）</span></strong>
```

### 画像

```html
<ac:image ac:align="center" ac:layout="center" ac:width="900"><ri:attachment ri:filename="diagram.png"/></ac:image>
```

### 折りたたみ（長い補足に）

```html
<ac:structured-macro ac:name="expand" ac:schema-version="1"><ac:parameter ac:name="title">テキスト版（同内容）</ac:parameter><ac:rich-text-body><p>...</p></ac:rich-text-body></ac:structured-macro>
```
