# Amazon Cognito 機能カタログ

出典は Amazon Cognito デベロッパーガイド（最終公開 2026-10-16）で、2026-10-19 に確認しました。13の機能軸の順に並べます。

## 0. 製品の構造

Cognito は独立した2つのコンポーネントからなります。片方だけでも使えます。

| コンポーネント | 答える問い | 出力 |
|---|---|---|
| user pool | このユーザーは誰か（認証） | ID・アクセス・リフレッシュの JWT |
| identity pool | このユーザーはどの AWS リソースに届くか（認可） | AWS STS の一時認証情報 |

user pool は3つの役割を同時に果たします。アプリに対する OIDC IdP、外部 IdP に対する SP／RP、そしてユーザーディレクトリです。

### 機能プラン（Lite / Essentials / Plus）

プランは user pool 単位で選びます。app client 単位では分けられません。新規作成時の既定は Essentials です。

| プラン | 追加される主な機能 |
|---|---|
| Lite | サインアップ・サインイン、グループ、外部 IdP、OAuth 2.0 認可サーバー、hosted UI（旧版）、M2M、リソースサーバー、ユーザーインポート、SMS/TOTP MFA、ID トークンのカスタマイズ |
| Essentials | managed login とブランディングエディタ、メール MFA、パスワードレス（OTP・パスキー）、choice-based 認証、アクセストークンのカスタマイズ、パスワード履歴、ステップアップ認証、マルチリージョンレプリケーション |
| Plus | 脅威対策（適応型認証、漏洩パスワード検知、ユーザー活動ログとそのエクスポート） |

`AdvancedSecurityMode` を `AUDIT` または `ENFORCED` にすると、プランは自動的に Plus になります。

## 1. ディレクトリ

### 標準属性

`name` `family_name` `given_name` `middle_name` `nickname` `preferred_username` `profile` `picture` `website` `gender` `birthdate` `zoneinfo` `locale` `updated_at` `address` `email` `phone_number` `sub` の18個です。既定の最大長は2048文字で、検証できるのは `email` と `phone_number` だけです。

`sub` だけが固定値で、ユーザーを識別する唯一の安定したキーです。**RFC の UUID 形式には従わないため、形式を厳密に検証してはいけません。**

### カスタム属性

- 上限は50個、最大2048文字です。
- 型は string・number・boolean・DateTime を指定できますが、**保存と送信はすべて文字列です。** API には `42` ではなく `"42"` を渡します。
- **追加後は削除も改名もできず、型・可変性・長さ制約も変えられません。**
- 必須にはできません。
- コード上では `custom:` 接頭辞が付きます。

### サインイン識別子

username 属性（email / phone_number をユーザー名そのものにする）と alias 属性（username に加えて別属性でもサインインできる）の二択で、**作成後は変更できません。**

| 要件 | alias | username |
|---|---|---|
| 複数の識別子でサインインする | できる | できない |
| 使用前に検証を必須にする | する | しない |
| 同じメールアドレスを複数ユーザーに持たせる | できる（検証済みの最後の1人だけがサインイン可） | できない |

### 属性の読み書き権限

app client ごとに属性の読み書きを設定します。`WriteAttributes` を指定しないと全属性が書き込み可能になります。**認可の判断に使う属性は、すべての app client から書き込み権限を外します。** 属性は user pool 内で共有され、1つの app client で書いた値が全 app client のトークンに現れるためです。`email_verified` と `phone_number_verified` には書き込み権限を与えられません。

## 2. サインイン方式

### 2つの入口

| 入口 | 実体 | 使える方式 |
|---|---|---|
| managed login | user pool ドメイン上のホスト型ページと認可サーバー | 外部 IdP、パスワード、OTP、パスキー、MFA |
| user pools API | AWS SDK から呼ぶ API | ローカル／リンク済みユーザーのみ。カスタム認証も可能 |

**外部 IdP のユーザーは `InitiateAuth` でサインインできません。** 必ず Authorize エンドポイントか Login エンドポイントを通します。

### API のフロー2系統

- **choice-based（`USER_AUTH`）**: ユーザー名だけを送り、選べる方式の一覧（`SELECT_CHALLENGE`）を受け取ってから選ばせます。`EMAIL_OTP` `SMS_OTP` `WEB_AUTHN` `PASSWORD` `PASSWORD_SRP` が対象で、パスワードレスとパスキーはこの系統でしか使えません。
- **client-based**: アプリ側が方式を先に宣言します。`USER_PASSWORD_AUTH` `ADMIN_USER_PASSWORD_AUTH` `USER_SRP_AUTH` `REFRESH_TOKEN_AUTH` `CUSTOM_AUTH` があり、リフレッシュとカスタム認証はこの系統でしか使えません。

app client の許可フローに `ALLOW_USER_AUTH` を足すと choice-based が有効になります。パスワードレスとパスキーには、これに加えてドメインと Essentials 以上のプランが必要です。

### ステップアップ認証（ACR / AMR）

| ACR レベル | 既定値 | 満たす要素の組み合わせ |
|---|---|---|
| 1 | `urn:cognito:loa:1` | パスワードのみ |
| 2 | `urn:cognito:loa:2` | SMS またはメールの OTP 単独（パスキーは含まない） |
| 3 | `urn:cognito:loa:3` | パスキー単独、またはパスワード＋SMS/メール OTP |
| 4 | `urn:cognito:loa:4` | パスワード＋TOTP |

AMR の値は `pwd` `otp` `sms` `email_otp` `swk`（プラットフォーム認証器）`hwk`（ローミング認証器）`mfa` `fed` です。**レベルを満たす要素の組み合わせは固定で、変えられるのは URI 名だけです。**

要求は managed login の `acr_values` / `max_age`、API の `TARGET_ACR_VALUES` / `MAX_AGE` で行います。挙動の要点は次の4点です。

- 全か無かです。途中の要素に失敗すると中間トークンを発行せず全体が失敗します。
- 提示したトークンが既に要求レベルを満たしている場合はエラーを返します。トークン更新の代用にさせないためです。
- ユーザーが要素を持っていない場合はエラーになります。設定を促しません。
- MFA は下限です。必須 MFA は `TARGET_ACR_VALUES` で抑止できません。
- **プラン不足時の挙動が入口で違います。** API は `FeatureUnavailableInTierException` を返し、managed login は `acr_values` を黙って無視します。

### ロックアウト

パスワードの失敗が5回を超えると、*2^(n-5)* 秒のロックアウトが始まり、最大およそ15分まで倍々に伸びます。解除は、ロックアウト明けの成功サインインか、15分間サインインを試みないことです。ロック中の試行は `Password attempts exceeded` を返し、次のロック時間には影響しません。

認証チャレンジのセッション文字列は既定3分で失効します（app client の `AuthSessionValidity`）。managed login は MFA が3分、初回の強制パスワード変更が8分で固定です。

## 3. 多要素認証

要素は SMS・メール・TOTP の3種です。メール MFA には Amazon SES 設定と Essentials 以上が必要です。**フェデレーテッドユーザーには MFA を提供しません。**

強制レベルは Required / Optional / Off です。Required のとき managed login は設定を促し、Optional のときは促しません。Optional の MFA をアプリで扱うには、設定を促す画面を自前で作ります。適応型認証を使う場合、MFA は Optional でなければなりません。

MFA コードの誤りが5回続くと、前述のロックアウトが始まります。

## 4. 外部 IdP 連携

対応するのは SAML 2.0、OIDC、そしてソーシャル4種（Google、Apple、Facebook、Login with Amazon）です。

連携時の挙動で押さえる点は次のとおりです。

- フェデレーテッドユーザーの `username` は「IdP 名＋固定識別子」の形で自動生成されます（例: `MyIDP_bob@example.com`）。別の形にしたい場合は `preferred_username` へマッピングします。
- IdP ごとにグループが自動作成されます（`[user pool ID]_[IdP 名]`）。リンク済みユーザーは自動では入りません。
- `identities` 属性に IdP と IdP 側 ID が記録され、直接変更できません。
- `UpdateIdentityProvider` の反映に最大1分かかります。
- IdP との間のリダイレクトは20回まで対応します。
- managed login のセッション cookie は1時間有効で、**同じ IdP で再サインインすると認証情報を聞かずに通します。** 別の IdP に切り替えたときだけ再認証します。

## 5. トークン

| 種別 | 内容 | 既定 |
|---|---|---|
| ID トークン | ユーザーの属性クレーム | app client で設定 |
| アクセストークン | `scope` クレームによる認可 | app client で設定 |
| リフレッシュトークン | 暗号化され、user pool だけが読める | 30日（60分〜10年で設定可能） |

ID とアクセストークンは base64url でデコードできます。リフレッシュトークンは不透明です。

### リフレッシュトークンのローテーション

app client で有効にすると、更新のたびに新しいリフレッシュトークンを発行し、元を無効化します。最大60秒の猶予期間を設定できます。

- **ローテーションは有効期間を延長しません。** 新しいトークンは元の `RefreshTokenValidity` の残り時間だけ有効です。30日設定なら、毎日ローテーションしても初回サインインから30日で切れます。
- **`REFRESH_TOKEN_AUTH` と併用できません。** `GetTokensFromRefreshToken` に切り替えます。
- 有効にすると `origin_jti` と `jti` クレームが増え、JWT のサイズが大きくなります。
- デバイス記憶が有効な場合、`GetTokensFromRefreshToken` にデバイスキーが必要です。

失効は `RevokeToken`（1セッション）、`GlobalSignOut`（アクセストークンで本人の全セッション）、`AdminUserGlobalSignOut`（AWS 資格情報で任意のユーザー）で行います。**managed login のセッション cookie は自動では消えないため、サインアウト後は Logout エンドポイントへリダイレクトします。**

## 6. 認可

### スコープ

| 種類 | 役割 |
|---|---|
| `aws.cognito.signin.user.admin` | 本人のプロフィール自己管理 API を許可 |
| OIDC（`openid` `profile` `email` `phone`） | userInfo が返す属性を決める |
| カスタムスコープ | 自前のリソースサーバーへのアクセスを許可 |

**`InitiateAuth` 系で得たアクセストークンの `scope` は `aws.cognito.signin.user.admin` だけです。** 他のスコープを載せるには認可サーバー経由にするか、pre token generation トリガーで足します。

`openid` を単独で要求すると全読み取り可能属性が返り、他のスコープを併せると返る属性がそれらに絞られます。

リソースサーバーからスコープを削除しても app client との関連付けは残り、非アクティブ扱いになります。app client に関連付けていないスコープを要求すると認証が失敗します。

### リソースバインディング（RFC 8707）

`/oauth2/authorize` に `resource` パラメータを渡すと、アクセストークンの `aud` が指定 URL になります。**ユーザーのトークンだけが対象で、client_credentials の M2M では使えません。** managed login 専用で、SDK 認証では使えません。

### グループ

`cognito:groups` と `cognito:roles` がアクセストークンと ID トークンに入ります。precedence（小さいほど優先、0が最上位）で IAM ロールを1つ選び、`cognito:preferred_role` に入れます。同じ precedence で異なるロール ARN の場合、`cognito:preferred_role` は設定されません。**グループは入れ子にできず、グループ内のユーザー検索もグループ名での検索もできません。**

### M2M

client_credentials グラント（トークンエンドポイント、ドメイン必須）と `GetClientToken` API（ドメイン不要、`ALLOW_CLIENT_TOKEN_AUTH` 専用）の2経路があります。どちらもカスタムスコープだけを許可し、ID トークンとリフレッシュトークンは発行しません。課金は MAU ではなく、アクティブな M2M app client 数とトークン要求数です。

## 7. 拡張ポイント（Lambda トリガー）

| 分類 | トリガー |
|---|---|
| サインアップ | pre sign-up、post confirmation、migrate user |
| 認証 | pre authentication、post authentication |
| カスタム認証 | define / create / verify auth challenge |
| フェデレーション | inbound federation |
| トークン | pre token generation |
| メッセージ | custom message、custom email sender、custom SMS sender |

運用上の制約は次のとおりです。

- **custom sender を除き同期呼び出しで、応答は5秒以内です。この値は変更できません。**
- 500〜599 を返した呼び出しはリトライしません。
- 関数バージョンは指定できません。エイリアス ARN を `LambdaArn` に設定することで固定します（コンソールでは不可）。
- 別アカウントの関数を使えますが、API / CloudFormation / CLI からのみ設定でき、リソースベースポリシーを手で足します。
- **関数がエラーを返すと認証が失敗し、そのエラー文がユーザーに見えます。** 機微な情報はログへ出します。
- フェデレーテッドサインインは、カスタム認証チャレンジ・migrate user・custom message・custom sender のいずれも呼びません。

`ClientMetadata` で任意の key-value をトリガーへ渡せます。M2M ではトークンエンドポイントの POST ボディに `aws_client_metadata`（URL エンコード）を入れます。

## 8. ログイン画面

managed login と hosted UI（旧版）は排他で、ドメイン単位に選びます。Lite プランでは hosted UI のみです。

| 項目 | 内容 |
|---|---|
| 提供範囲 | サインアップ、サインイン、MFA、パスワード管理、パスキー登録 |
| 提供しない | プロフィール編集、MFA 優先設定、管理者によるメール変更の確認 |
| 多言語 | 12言語（`lang` パラメータ。Essentials 以上かつ managed login ブランディング必須） |
| 規約表示 | 利用規約とプライバシーポリシーの両方を設定したときだけ表示 |

その他の制約です。

- セッション cookie は1時間で、再サインインしても延長されません。
- カスタム CORS ポリシーに対応しません。`Access-Control-Allow-Origin: *` を返します。
- managed login は prefix ドメインでもカスタムドメインでも TLS 1.2 以上を要求します（hosted UI はカスタムドメインで要求しません）。
- 5分以内に完了しない認証要求は打ち切られ、`Something went wrong` を表示します。
- CloudFormation や SDK で app client を作ると style が作られず、`CreateManagedLoginBranding` を別途呼ぶまで managed login が使えません。
- 反映にかかる時間は、prefix ドメイン60秒、カスタムドメイン5分、ブランディング版の切り替え4分です。
- **ブランディング版を切り替えるとユーザーのセッションは維持されません。**

## 9. 脅威対策（Plus プラン）

3つの機能からなります。

- **漏洩パスワード検知**: 平文パスワードを既知の漏洩リストと照合します。サインアップ・サインイン・パスワード変更が対象で、応答は Block か Allow です。**SRP とカスタム認証ではパスワードを取得できないため機能しません。**
- **適応型認証**: 位置とデバイスからリスクを評価します。応答は Allow / Optional MFA / Require MFA / Block / Notify で、高いリスクに緩い応答を割り当てられません。
- **ユーザー活動ログ**: S3・CloudWatch Logs・Data Firehose へエクスポートできます。

強制モードは No enforcement / Audit only / Full function で、標準認証とカスタム認証に別々に設定します。app client の設定が user pool の設定を上書きします。**本番投入前に2週間以上 Audit only で運用することが推奨されています。**

IP の常時許可・常時ブロックは CIDR で指定します。ブロックされた要求もレートクォータを消費し、トークン更新には影響せず、常時ブロックの IP でも外部 IdP 経由ならサインインできます。

**脅威対策はレート制限を行わず、M2M も対象外です。** 量的な攻撃には AWS WAF の Web ACL を使います。

## 10. テナント分離（B2B）

5つの方式があります。user pool ごと、app client ごと、グループごと、カスタム属性ごと、カスタムスコープごとです。

**クォータは AWS アカウントとリージョン単位で、全テナントが共有します。** テナント数が増える前提なら、クォータの購入かリージョン分割を設計に入れます。

**managed login のセッション cookie は同一 user pool の全 app client に効きます。** app client で分ける方式では、1つのテナントにサインインしたユーザーが別テナントの app client にもそのまま入れます。これを防ぐ方法は、テナントごとに user pool を分けるか、hosted UI を使わず API 認証にするかの2つだけです。

## 11. 移行

| 方法 | 引き継げるもの |
|---|---|
| migrate user Lambda トリガー | 既存パスワードのまま。初回サインイン時に移行 |
| CSV インポート | 属性。パスワードハッシュのインポートにも対応（2026-07-13 追加） |

**パスワードハッシュでインポートしたユーザーには、user pool のパスワードポリシーが適用されません。** 移行元でパスワード強度を検証します。CSV インポートは MAU に計上されません。パスワードレスが有効な場合、インポートしたユーザーはメールアドレスか電話番号があればパスワード再設定なしでサインインできます。

## 12. 運用

### クォータ

API のレート制限は操作ごとではなくカテゴリ単位（`UserAuthentication`、`UserCreation` など）で、アカウントとリージョンごとに適用されます。`RespondToAuthChallenge` 系だけは `UserAuthentication` の3倍の別枠を持ち、それを超えた分がカテゴリ枠に加算されます。

増枠は Service Quotas でアカウント上限を上げたうえで、`UpdateProvisionedLimit` で実際の値を設定する2段階です。**上限を上げただけでは反映されません。** リージョンごとに個別に申請します。

### マルチリージョンレプリケーション

Essentials 以上かつマルチリージョンの KMS カスタマーマネージドキーが必要です。

- セカンダリは**ユーザーを新規作成できず、パスワード再設定とプロフィール変更もできません。**
- セカンダリは1つだけです。
- **TOTP MFA はセカンダリで使えません。**
- ログイン失敗回数はリージョン間で同期されません。
- フェデレーテッドユーザーは、プライマリで一度サインインした実績がないとセカンダリで入れません。
- リージョンごとに独立して設定するのは、メール設定・SMS 設定・Lambda トリガー・タグ・ログエクスポート・WAF Web ACL の6つだけです。

### 認可モデル

user pools API の操作は4つの認可モデルに分かれます。IAM 認可の管理操作、IAM 認可のユーザー操作（`Admin*`）、未認証のユーザー操作（`SignUp` `InitiateAuth` など6つ）、トークン認可のユーザー操作です。**IAM ポリシーで権限を付けられるのは IAM 認可の2群だけです。** `InitiateAuth` に権限を書いても効果がありません。

**IAM の粒度は user pool と identity pool の2種類だけで、app client 単位の権限は設定できません。** テナント間で管理権限を分けたい場合、user pool を分けます。

## 13. 課金の単位

- 月間アクティブユーザー（MAU）。サインアップ、確認、サインイン、サインアウト、属性・グループの変更、`AdminGetUser` による詳細照会が計上対象です。`ListUsers` と CSV インポート、`AdminResetUserPassword` は対象外です。
- 外部 SAML / OIDC 由来の MAU は別枠（`EnterpriseMAU`）です。
- M2M は app client 数とトークン要求数です。
- アクセストークンのカスタマイズ（pre token generation の v2 以降）は追加課金です。
- プランを月中に変えた場合、各ユーザーは活動時点の最も高いプランで計上されます。
