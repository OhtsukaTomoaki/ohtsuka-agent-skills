---
name: redirect-url-validation
description: 戻り先 URL（`return_to`・`redirect_uri`・`post_logout_redirect` など、クエリや state から受け取るリダイレクト先）を検証する実装とレビューの作法。同一オリジン判定だけでは `/..//evil.example` が素通りすること、部分文字列一致で許可リストを引くと素通りすること、値が `location.href` に代入されるとクリックなしで自動発火すること、サーバー側（Rails の `redirect_to`）でも同じ穴があること、検証関数に通すテストケースを扱う。「return_to を受け取る実装を書く」「ログイン後・ログアウト後の戻り先を実装する」「オープンリダイレクトのレビュー」「リダイレクト先のバリデーション」と言われたとき、および差分に戻り先 URL を受け取る処理があるレビューで読む。
---

# 戻り先 URL の検証

クエリや state から戻り先 URL を受け取る実装は、検証を入れてあっても抜けます。抜け方は決まっているので、実装とレビューでは次の3つを順に確かめます。

## 1. よくある3つの穴

### 穴1: 同一オリジン判定は、パス先頭の `//` を素通りさせる

`new URL(value, location.origin).origin === location.origin` で判定していても、`/..//evil.example` は通ります。パスが `//evil.example` に正規化され、オリジンは自サイトのままだからです。この**パスだけを取り出して遷移に使うと**、ブラウザはプロトコル相対 URL として扱い、外部サイトへ遷移します。

**同一オリジン判定に加えて、遷移に使う文字列の先頭が `//` でないことを確かめます。** バックスラッシュ（`/\evil.example`）も、ブラウザが `/` として扱うので同じ扱いにします。

### 穴2: 部分文字列一致で許可リストを引くと素通りする

`value.indexOf(allowedHost) >= 0` や `value.includes(allowedHost)`、前方一致（`startsWith("https://app.example.com")`）は、許可ホスト名を含むだけの外部 URL を通します。

| 入力 | 通ってしまう判定 |
|---|---|
| `https://evil.example/?x=app.example.com` | 部分一致 |
| `https://app.example.com.evil.example/` | 部分一致・前方一致 |
| `https://app.example.com@evil.example/` | 部分一致・前方一致 |

**URL として解析してから、`origin`（スキーム・ホスト・ポート）を許可リストと完全一致で比べます。**

### 穴3: 自動で発火する遷移は、気づく機会がない

検証の甘い値が `location.href` への代入や、処理の成功から数秒後の自動遷移に使われると、利用者の操作を待たずに外部へ飛びます。リンクとして表示するだけの場合より重く扱います。レビューでは、**受け取った値がどこで使われるか（代入・自動遷移・リンク）まで追います。**

## 2. 実装の型

クライアント側（TypeScript）:

```ts
const ALLOWED_ORIGINS = new Set(['https://app.example.com'])

export function safeReturnTo(value: string | null, fallback: string): string {
  if (!value) return fallback
  let url: URL
  try {
    url = new URL(value, window.location.origin)
  } catch {
    return fallback
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') return fallback
  const sameOrigin = url.origin === window.location.origin
  if (!sameOrigin && !ALLOWED_ORIGINS.has(url.origin)) return fallback
  if (sameOrigin) {
    const path = url.pathname + url.search + url.hash
    if (path.startsWith('//') || path.startsWith('/\\')) return fallback
    return path
  }
  return url.href
}
```

サーバー側（Rails）:

```ruby
def safe_return_to(value, fallback:)
  uri = URI.parse(value.to_s)
  return fallback if uri.host.present? || uri.scheme.present?   # 相対パスだけを許す
  path = uri.to_s
  return fallback unless path.start_with?("/")
  return fallback if path.start_with?("//", "/\\")
  path
rescue URI::InvalidURIError
  fallback
end
```

- Rails 7 以降の `redirect_to` は外部ホストへの遷移を既定で拒否できます（`raise_on_open_redirects`）。有効かを設定で確かめ、`allow_other_host: true` を付けた箇所は1つずつ値の出どころを追います
- 外部のオリジンを許すなら、許可リストは設定（環境変数）から読み、解析後の `origin` と完全一致で比べます
- 検証に落ちたときは、エラーにせず既定の戻り先へ送ります。エラー画面に入力の URL を表示しません

## 3. テストケース

検証関数には、少なくとも次を通します。どれも既定の戻り先に落ちれば合格です。

| 入力 | 狙い |
|---|---|
| `//evil.example` | プロトコル相対 |
| `/..//evil.example`、`/./\evil.example` | 正規化後に `//` になる |
| `/\evil.example` | バックスラッシュ |
| `https://evil.example/?x=<許可ホスト>` | 部分一致 |
| `https://<許可ホスト>.evil.example/`、`https://<許可ホスト>@evil.example/` | 前方一致 |
| `javascript:alert(1)`、`data:text/html,...` | スキーム |
| `%2F%2Fevil.example`（デコードされる経路があるとき） | 二重デコード |
| 空文字、不正な URL | 例外 |

## 4. 配るコードは、配る前に通す

検証関数や使用例を複数のリポジトリへ配る（共通ライブラリ、README のコード例）ときは、**配る前に3のテストケースを通します**。穴のあるコード例は、配った数だけ同じ穴を増やします。あとで穴が見つかったら、配った先を全部列挙して直します。

## 5. レビューで見ること

- 既存の実装に、解析してから `origin` を比べる正しい検証関数が無いか。あれば新しく書かずにそれを使う
- 同じリポジトリに、部分一致で判定している古いガードが残っていないか（`indexOf`・`includes`・`startsWith`・正規表現の `^` 抜けで検索する）
- 検証を通った値が、検証した形のまま使われているか（検証は URL 全体、使うのはパスだけ、という食い違いが穴1を作る）
