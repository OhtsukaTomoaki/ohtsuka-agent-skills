# Cognito と Auth0 の機能対応

Cognito の13軸に Auth0 を突き合わせた表です。Auth0 側は auth0.com/docs の該当ページ（2026-10-19 確認）を一次情報とし、**確認できなかった項目は「未確認」と明記します。** 製品の仕様は変わるので、設計判断に使う前に確認日を見て、古ければ公式ドキュメントで引き直します。

## 軸ごとの対応

### 1. ディレクトリ

| 項目 | Cognito | Auth0 |
|---|---|---|
| ユーザーストア | user pool | テナントのユーザーストア、または外部ストア（custom database connection） |
| 外部ストアの直接参照 | できない（インポートか移行が必要） | できる（external authentication） |

Auth0 は外部のユーザーストアを認証元としてそのまま使えます。初回ログイン後に Auth0 側へユーザーを作りますが、パスワードハッシュは保存せず、Auth0 のユーザーストアを参照しません。Cognito にこの構成はなく、インポートか移行トリガーで Cognito 側へ寄せます。

### 2. サインイン方式

Auth0 はユーザー名・メールアドレス・電話番号とパスワード、ソーシャルアカウント、メールと SMS のワンタイムコードに対応します。パスキーの第一要素としての扱いは、参照したページには記載がなく未確認です。

### 3. 多要素認証

Auth0 の要素はプッシュ通知、SMS、音声通話、ワンタイムパスワード、セキュリティキーによる WebAuthn、デバイス生体認証による WebAuthn、メール、Cisco Duo、リカバリコードの9種です。一部は Professional または Enterprise プランが必要です。

**Auth0 のほうが要素の種類が多く、音声通話・プッシュ・Duo・リカバリコードは Cognito にありません。**

要素は独立要素と従属要素に分かれ、**独立要素を1つ以上有効にしないと従属要素を有効にできません**（2026-10-19 に `secure/multi-factor-authentication/enable-mfa` で確認）。

| 区分 | 要素 |
|---|---|
| 独立要素 | WebAuthn（セキュリティキー）、OTP、Guardian のプッシュ通知、電話メッセージ、Cisco Duo |
| 従属要素 | WebAuthn（デバイス生体認証）、メール、リカバリーコード |

テナントの MFA ポリシーは Dashboard の **Security > Multi-factor Auth** で3つから選びます。

| ポリシー | 挙動 |
|---|---|
| Never | すべてのログインで MFA は不要 |
| Use Adaptive MFA | Auth0 のリスク判定に基づいて要求する |
| Always | すべてのログインで要求する |

Never または Always を選ぶと **MFA Risk Assessors** 節が現れ、`Enable Adaptive MFA Risk Assessment`（既定は無効）を有効にすると、MFA を要求しないまま全ログインのリスクを評価してテナントログに記録します。登録時に要素を選ばせるか自動で最も安全な要素を提示するかは `Show Multi-factor Authentication options` で切り替えます。`Customize MFA Factors using Actions` を有効にすると、`post-login` Actions で要素の指定や条件付き要求を実装できます。

### 4. 外部 IdP 連携

どちらも SAML、OIDC、ソーシャルに対応します。Auth0 は SSO とエンタープライズディレクトリとのフェデレーションを主要ユースケースとして掲げています。属性マッピングの詳細は未確認です。

### 5. トークン

| 項目 | Cognito | Auth0 |
|---|---|---|
| トークン種別 | ID / アクセス / リフレッシュ | ID / アクセス / リフレッシュ / IdP アクセストークン / Management API トークン |
| アクセストークンの形式 | JWT | **JWT とは限らない。アプリは不透明な文字列として扱う** |
| ローテーション | app client 単位で有効化 | 対応。SPA で推奨 |
| 失効 | RevokeToken、GlobalSignOut | DenyList |

Auth0 のリフレッシュトークンには、**1ユーザー1アプリあたり200本のアクティブ上限があり、超えると最古のトークンが失効・削除されます。** Cognito に同種の上限の記載はありません。

Auth0 のトークン有効期間は次のとおりです（2026-10-19 に auth0.com/docs 日本語版の本文で確認）。

| トークン | 既定 | 最小 | 最大 |
|---|---|---|---|
| アクセストークン（API 単位） | 86,400 秒（24時間） | — | 2,592,000 秒（30日） |
| ID トークン（アプリ単位） | 36,000 秒（10時間） | — | — |
| リフレッシュトークン・非アクティブ（Idle） | 2,592,000 秒（30日） | 1 秒 | 31,557,600 秒（1年） |
| リフレッシュトークン・絶対（Maximum） | 既定で無効 | 1 秒 | 31,557,600 秒（1年） |

**`{yourAuth0Domain}/mfa` を audience に持つアクセストークンだけは 600 秒（10分）に固定され、変更できません。** 1年はうるう年を考慮して 365.25 日として計算され、Idle は Maximum を超えられません。

Cognito 側で明確な差は、**ローテーションしても有効期間が延びない**点です（初回サインインからの固定窓）。Auth0 は Idle 方式のため、トークンを交換するたびに非アクティブ期限が更新されます。絶対期限は既定で無効なので、**明示的に設定しない限り、使い続けているリフレッシュトークンは期限切れになりません。**

再利用検知の挙動は、参照したページに記載がなく未確認です。

### 6. 認可

| 項目 | Cognito | Auth0 |
|---|---|---|
| ロールベース | グループ＋IAM ロール（identity pool 経由） | RBAC |
| 関係ベース | なし | Auth0 FGA |
| 外部ポリシーエンジン | Amazon Verified Permissions | Auth0 FGA |
| AWS 一時認証情報 | identity pool | **相当機能なし** |

### 7. 拡張ポイント

Auth0 の Actions は11のトリガーを持ちます（2026-10-19 に `actions/reference/` 配下のリファレンスページを数えて確認）。

| フロー | トリガー | 発火点 |
|---|---|---|
| Signup and Login | `pre-user-registration` | ユーザー作成前。ソーシャル接続では実行されない |
| Signup and Login | `post-user-registration` | ユーザー作成後（非同期）。ソーシャル接続では実行されない |
| Signup and Login | `post-login` | 認証後、トークン発行前 |
| MFA Notifications | `send-phone-message` | 独自プロバイダーが登録・チャレンジのメッセージを送るとき |
| Password Reset | `password-reset-post-challenge` | 最初のチャレンジ完了後、パスワード再設定前 |
| Password Reset | `post-change-password` | パスワード変更後。ソーシャル接続では実行されない |
| Machine to Machine | `credentials-exchange` | アクセストークン返却前 |
| Custom Token Exchange | `custom-token-exchange` | トランザクションの最初（`post-login` より前） |
| Event Stream | `event-stream` | イベントストリームの配信時 |
| Custom Email Provider | `custom-email-provider` | 独自プロバイダーがメールを送るとき |
| Custom Phone Provider | `custom-phone-provider` | 独自プロバイダーが電話メッセージを送るとき |

1つのトリガーに複数の Action を登録して順に実行できます。Custom Token Exchange を除き、同期（ブロッキング）と非同期（ノンブロッキング）を選べます。

実行時の制限は次のとおりです（`customize/actions/limitations` で確認）。

| 対象 | 制限 |
|---|---|
| 実行時間 | **トリガーごとに20秒。超えるとエラーで終了する** |
| Action のサイズ | 100 kB（`require` する npm モジュールは含まない） |
| `console.log` の保存 | 256文字。実行ログの保持は10日 |
| キャッシュ | 24時間・トリガーごと20件・キー64バイト／値4 kB・合計8 kB |
| user/app メタデータ | セッションごとに各32 kB |
| トランザクションメタデータ | キー64文字・値8 kB・合計16 kB。`post-login` 専用で、認証トリガー完了後は保持されない |
| シークレット | キー128文字・値4,096文字 |
| SAML 属性 | 100個まで。アサーション全体で10 kB |
| 言語 | **TypeScript は非対応。デプロイ前に JavaScript へ変換する** |

**Actions Modules には独自のランタイムがなく、呼び出した Action のランタイムで実行されます。** ビルドは builder ランタイムで行われるため、Node.js 22 で非推奨の API を使ったモジュールは、Node.js 18 の Action では動き、Node.js 22 の Action では失敗します。

Cognito との差は次の2点です。**Cognito の Lambda トリガーは custom sender を除いて同期固定・5秒固定で、非同期を選べません。** 一方 Cognito には `custom message`・`custom email sender`・`custom SMS sender`・`migrate user`・カスタム認証チャレンジ3種という、Auth0 の Actions に直接対応しないトリガーがあります。Auth0 ではこれらの役割を database action scripts（Node.js）と Actions が分担します。

Auth0 には拡張機能の同時実行数の上限があります（Public Cloud でテナントあたり250、Private Cloud は100〜1200）。

### 8. ログイン画面

どちらもホスト型のログイン画面を提供します。Auth0 の Organizations では組織ごとにブランディングを設定できます。Cognito の managed login は app client ごとに style を割り当てますが、ドメイン単位でブランディング版（managed login / hosted UI）を固定します。

### 9. 脅威対策

| Auth0 の機能 | 検知対象 | Cognito の対応物 |
|---|---|---|
| Bot Detection | IP レピュテーション | なし（AWS WAF で代替） |
| Suspicious IP Throttling | 1つの IP から多数のアカウントへの高速ログイン | なし（AWS WAF で代替） |
| Brute-Force Protection | 1つの IP から特定アカウントへの高速ログイン | ロックアウト（指数バックオフ、設定不可） |
| Breached Password Detection | 漏洩パスワードリストとの照合 | 漏洩パスワード検知（Plus） |

**Auth0 は CAPTCHA を応答に持ちます（Bot Detection）。Cognito の脅威対策に CAPTCHA はなく、AWS WAF の Web ACL で実現します。** 逆に Cognito の適応型認証は、位置とデバイスからのリスク評価に基づいて MFA を要求する応答を持ちます。Auth0 の同等機能は未確認です。

Auth0 の通知は、ユーザーへは1時間に最大1通、管理者へはトラフィックブロック中1時間に1通です。ブロックされたアカウントのパスワード再設定リンクは5日間有効です。

### 10. テナント分離（B2B）

**Auth0 には Organizations という専用機能があります。** 組織ごとにメンバー、接続（connection）、ブランディング、ロールを持ちます。メンバーはメール招待、直接割り当て、有効化した接続経由のログイン時に自動で参加する Just-in-Time メンバーシップのいずれかで追加します。M2M クライアントを組織に紐づけ、組織スコープのアクセストークンを発行できます。検証済みドメインによる組織の自動選択、Identifier First Authentication、アプリごとのログイン可否の制限にも対応します。組織数やロール数の上限は、参照した概要ページに記載がなく未確認です。

Cognito には専用機能がなく、5つの既存リソースのいずれかを転用します。

### 11. 移行

| 方法 | Cognito | Auth0 |
|---|---|---|
| 遅延移行 | migrate user Lambda トリガー | custom database connection の incremental（lazy）migration |
| 一括 | CSV インポート（パスワードハッシュ対応） | 未確認 |

Auth0 の遅延移行は、Auth0 のユーザーストアを先に探し、無ければ外部ストアを試し、成功したら同じ ID とパスワードで Auth0 側に作る、という順序です。

### 12. 運用

| 項目 | Cognito | Auth0 |
|---|---|---|
| レート制限の単位 | API 操作カテゴリ × アカウント × リージョン | テナント API 全体 → エンドポイント個別の2段 |
| 増枠 | Service Quotas で上限申請後、`UpdateProvisionedLimit` で設定 | サブスクリプションと Performance Burst アドオン |
| 可用性 | マルチリージョンレプリケーション（Essentials 以上） | 未確認 |

Auth0 の制限はプラン（Free / Essential / Professional / Enterprise）とテナント種別（本番かどうか）で変わります。Enterprise Public Cloud の Authentication API は既定 100 RPS で、Performance Burst は2〜4倍を月48時間まで使えます。データベースログインは同一 IP から同一ユーザーへ毎分20回、その後は毎分10回です。MFA の SMS は1デバイスあたり1時間10通を超えるとブロックされます。

**Auth0 のレート制限をレスポンスヘッダーから読む方法は、参照したページに記載がなく未確認です。** Cognito は CloudWatch の `CallCount` と `ThrottleCount` で把握します。

### 13. 課金の単位

Cognito は MAU（SAML/OIDC 由来は別枠）、M2M の app client 数とトークン要求数、アクセストークンのカスタマイズです。Auth0 の課金単位は参照したページに記載がなく未確認です。

## 13軸に収まらない Auth0 固有の機能

2026-10-19 の全文読み込みで確認した、Cognito に対応物がない機能です。軸を立てて比較する対象ではなく、Auth0 を選ぶ理由になりうる機能として扱います。

| 機能 | 何をするか |
|---|---|
| Forms / Flows | サインアップの追加ステップや同意フォームをノーコードで作る。背後の Flows が HTTP・JWT・SendGrid・Twilio・WhatsApp・Telegram・Mailjet への連携と、資格情報を置く Vault を持つ |
| Events | user / organization / connection / group の作成・更新・削除を AWS EventBridge・Webhook・Server-Sent Events へ流す。配信失敗の監視と再配信 API がある |
| Token Vault | ユーザーに代わってサードパーティ API を呼ぶためのトークンを預かる。ユーザーを Auth0 へ移行せずに使える |
| Agent as Principal | AI エージェントを第一級のアイデンティティとして登録し、トークンに `agent_id` を載せ、テナントログで追跡する |
| Auth for MCP / Cross App Access | MCP サーバーの認可、CIMD と動的クライアント登録、アプリ間のアクセス委譲 |
| Universal Components | My Account API・My Organization API を使う画面部品を Web / iOS / Android 向けに配る |
| Highly Regulated Identity | FAPI 準拠、Customer Managed Keys（BYOK）、トランザクション認可 |

**Organizations には対応できない要件があります。** 組織ごとのカスタムドメインは持てず、Resource Owner Password・Device Authorization Flow・WS-Fed（Auth0 を IdP とする場合）と併用できず、Universal Login 専用です。組織ごとに別のログインドメインが要るなら、複数テナントに分けます。

## 選定時に効く差（まとめ）

| 要件 | 満たす製品 |
|---|---|
| AWS リソースへの一時認証情報を発行する | Cognito のみ（identity pool） |
| B2B の組織を一級の概念として扱う | Auth0 のみ（Organizations） |
| 組織ごとに別のログインドメインを使う | どちらも不可。Auth0 は複数テナントに分ける |
| 外部ユーザーストアを認証元のまま使い続ける | Auth0 のみ（custom database connection） |
| 拡張コードを非同期で走らせる | Auth0 のみ（Cognito は同期5秒固定） |
| CAPTCHA をログイン画面に差し込む | Auth0 は標準機能、Cognito は AWS WAF |
| プッシュ通知・音声通話・リカバリコードを MFA に使う | Auth0 のみ |
| 認証基盤の外でポリシーを集中管理する | Cognito は Verified Permissions、Auth0 は FGA |
| アイデンティティの変更イベントを外部へ流す | Auth0 のみ（Events） |
| AI エージェントに固有のアイデンティティを与える | Auth0 のみ（Agent as Principal） |
