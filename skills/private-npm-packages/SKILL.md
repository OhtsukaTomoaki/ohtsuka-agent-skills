---
name: private-npm-packages
description: GitHub Packages の private npm パッケージ（`@<org>/*`）を公開する・各リポジトリへ取り込む手順。取得経路が3つ（ローカル・GitHub Actions・CodeBuild/Docker）で認証が別々なこと、`.npmrc` の2行が無いと何も送らず403になること、`read:packages` 不足は401になること、失効トークンが「その版は存在しない」と嘘をつくこと、lockfile に解決済みの版があるうちは落ちないこと、CI でトークンを step 単位に絞るときは yarn を叩く step すべてに渡すこと、publish 側の tsconfig と ESM の罠を扱う。「パッケージが取得できない」「401 / 403 で CI が落ちる」「公開したはずの版が無いと言われる」「別のサービスにも同じライブラリを入れたい」「packages: read を足しても直らない」「Failed to replace env in config」等でトリガー。
---

# GitHub Packages の private npm パッケージ

組織の private パッケージ（`@<org>/<package>`）を、複数のリポジトリへ取り込むときの手順です。同じ作業をリポジトリの数だけ繰り返すため、経路と失敗の読み分けをここにまとめます。

## 取得経路は3つあり、認証がそれぞれ別

| 経路 | 認証の出どころ | 1つ通っても他は通らない理由 |
|---|---|---|
| ローカル | 手元の `.npmrc` または `NPM_TOKEN` | 個人のトークンで、CI には渡らない |
| GitHub Actions | workflow の `GITHUB_TOKEN` または Secrets の PAT | 他リポジトリの `GITHUB_TOKEN` では private パッケージを読めない |
| デプロイ用ビルド（CodeBuild・Docker） | ビルド環境に渡す環境変数 | GitHub Actions とは別経路で、パッケージ側の Actions access 付与では救われない |

**「ローカルで取れたから CI でも取れる」とは言えません。** 取得可否を答える前に、3経路それぞれを確かめます。

## 他リポジトリの CI から読むには `packages: read` では直らない

workflow に `permissions: packages: read` を足しても、別リポジトリの `GITHUB_TOKEN` は private パッケージを読めません。対処は2つです。

| 案 | 内容 |
|---|---|
| A | `read:packages` を持つ PAT をリポジトリ Secrets に置き、`NPM_TOKEN` として渡す |
| B | パッケージ設定の「Manage Actions access」で、取り込む側のリポジトリに Read を付与する |

トークンを増やさずに済むので、まず案 B を考えます。

## `NPM_TOKEN` だけでは npm は何も送らない

環境変数に `NPM_TOKEN` を置いても、レジストリ設定（`.npmrc`）が無ければ npm はトークンを送りません。CI で実測した挙動です。

- **403**: レジストリ設定が無く、認証ヘッダが付いていない
- **401**: トークンは送っているが、`read:packages` スコープが足りないか期限切れ

**レジストリのメタデータ取得は `read:packages` を要求しますが、tarball の URL はリポジトリに紐づくため `repo` スコープだけでも通ることがあります。** そのため「ダウンロードは成功するのにメタデータで落ちる」形になります。公開直後の新しい版は lockfile に無く、必ずメタデータ取得が走るため、ここで初めて失敗します。

## `.npmrc` の2行はユーザーに渡す

`.npmrc` は認証情報を扱うファイルなので、フックや権限設定で編集が止められていることがあります。そのときは次の2行をユーザーに渡して書いてもらいます。

```
@<org>:registry=https://npm.pkg.github.com
//npm.pkg.github.com/:_authToken=${NPM_TOKEN}
```

新しいリポジトリへ導入するときは、この `.npmrc`・リポジトリ Secrets・ビルド環境（CodeBuild）の3点が揃わないと CI が落ちます。3点のどれが欠けているかは、上の 401 と 403 の読み分けで切り分けます。

## lockfile に解決済みの版があるうちは落ちない

認証が壊れていても、lockfile に解決済みの版が書かれている間は install が通ります。**新しい版を入れる瞬間に初めて 401 になります。** 「今まで動いていた」は認証が生きている根拠になりません。

## 失効トークンは「その版は存在しない」と嘘をつく

トークンが失効していると、`pnpm` と `npm` は認証エラーではなく「その版は存在しない」と答えます。`ERR_PNPM_NO_MATCHING_VERSION` が返り、公開済み版の一覧も古いまま返ります。

たとえば 0.1.0 を公開した直後に、失効トークンでは `0.1.0` が存在しない版に見え、`pnpm` は「公開されているのは `0.1.0-rc.1` の1件だけ」と答えます。有効なトークンで引き直すと両方の版が返り、公開そのものは成功しています。

**公開の失敗と判定する前にトークンを疑います。**

## CI でトークンを step 単位に絞るときは、`yarn` を叩く step すべてに渡す

`NPM_TOKEN` をワークフロー全体の `env` に置くと、`tj-actions/changed-files` や `actions/setup-node` からも読めます。使う step に限定するのが正しい形ですが、**`install` の step だけに付けると後続が落ちます。**

`yarn` は `install` 以外のコマンドでも `.npmrc` を読み、`${NPM_TOKEN}` が未定義だとその場で終了します。

```
error Error: Failed to replace env in config: ${NPM_TOKEN}
```

`yarn install` の step だけに移すと、`yarn vitest run` のような後続の step がこのエラーで落ちます。**`yarn` を叩く step を数えて、全部に付けます。**

`actions/setup-node` の `cache: 'yarn'` はリポジトリ直下から lockfile を探すため、トークン行を持つのがアプリ配下の `.npmrc` だけなら影響を受けません。

## 公開する側の罠

### tsconfig の `moduleResolution: "Bundler"` のまま publish しない

`moduleResolution: "Bundler"` のままで Node 向けに publish すると、バンドラ経由では解決でき Node の実行だけで落ちるパッケージができます。publish 前に tsconfig を確認し、`node -e "import('<package>')"` のように Node から直接読めることを確かめます。

### ESM 専用パッケージは jest の `transformIgnorePatterns` に通す

ESM でしか配られないパッケージを jest を使うリポジトリへ入れると、`transformIgnorePatterns` に通していないテストが `SyntaxError` で落ちます。利用側のテストが一度に大量に落ちるので、導入の PR で先に通します。
