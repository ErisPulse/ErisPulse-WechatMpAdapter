[English](platform-features.en.md) | [简体中文](platform-features.md) | [繁體中文](platform-features.zh-TW.md) | [日本語](platform-features.ja.md) | [Русский](platform-features.ru.md)

# 微信公式アカウント（WechatMp）アダプター - プラットフォーム機能ドキュメント

## 基本情報
- モジュール名: `ErisPulse-WechatMpAdapter`
- プラットフォーム識別子: `mp`（別名: `wechat_mp`）
- モジュールバージョン: 4.3.4
- メンテナー: ErisPulse
- 最終更新: 2026-12-11
- 依存: `cryptography`

## v5 パラダイム更新（4.2.0）

- **BaseConverter 継承**：コンバーターの共通フィールドはフレームワークの build_base_event が構築
- **Api DSL 最小セット**：get_self_info（appid）/get_status/get_version/get_supported_actions
- **フレームワークソフト依存**：実行時に ErisPulse>=2.7.1 を検出して通知。起動時にバージョンログを出力

## 標準化アラインメント（4.3.2）

レスポンス構造とエラーコードは API レスポンス仕様に準拠する。

### メッセージイベントに message_id を補完

メッセージイベントのトップレベルに標準 `message_id` フィールドを補完（微信の MsgId を採用、欠落時は空文字フォールバック）。モジュールは `mp_msg_id` から読み取る必要がなくなった。

### 標準レスポンス

すべての `call_api` / Send 呼び出しは標準レスポンスを返す：`status` / `retcode` / `data` / `message_id` / `message` + トップレベル `mp_raw`。**パッシブ返信成功時、`message` は空文字**（`data.passive_reply=true` がパッシブ返信としてのインターセプトを示す）。

### エラーコード仕様

| retcode | 意味 | 説明 |
|---------|------|------|
| 0 | 成功 | — |
| 34100 | プラットフォーム失敗 | 微信 API が errcode != 0 を返した。**元の errcode は `mp_raw` に保持**。token 取得失敗もこのコード |
| 10003 | パラメーターエラー / 未認証 | 未認証アカウント（`verified=false`）がパッシブ返信以外のコンテキストでカスタマーサービスメッセージを呼び出した |
| 10004 | 非対応の取得形式 | `get_file` が要求した形式は取得不可（バイナリ素材は `url` を提供できず、動画素材は `path` を提供できない） |
| 10002 | 非対応のアクション | `upload_file_fragmented` / `get_file_fragmented`（段階メソッドを含む）。公式アカウント API に分割インターフェースはなく、フレームワークは `sdk.file` ローカルバックエンドにフォールバック。汎用ファイルに対応する素材タイプがない場合も `upload_file` はこのコードを返す |

### 標準ファイルアクション（upload_file / get_file）

- `upload_file`： 以前はアダプター未実装だったが、現在は画像/音声/動画/サムネイル素材に対応。`media/upload` で一時素材を登録し、`media_id` を `file_id` として返す。素材タイプは `name` の拡張子から推定され、プラットフォーム拡張パラメーター `media_type`（`image`/`voice`/`video`/`thumb`）で明示指定も可能。カスタマーサービスメッセージに汎用ファイル素材タイプはなく、汎用ファイルは `10002` を返す。一時素材の有効期間は 3 日間。
- `get_file`：`file_id` は `media_id` で、`media/get` 経由でダウンロード。`type=data` はバイト列を返す（動画素材は先に `video_url` を取得してからダウンロード）。`type=url` は動画素材のみ利用可能（`video_url` を返す）。バイナリ素材の `url` 要求、または任意素材の `path` 要求は `10004` を返す。

### アカウントとマルチアカウント

- `call_api` はアカウントフィールドの二重互換に対応：`account_id`（標準名）/ `_account_id`（旧名）。フレームワーク ApiDSL（`Api.Using(...)`）が自動適応
- `Send` は `send_context` を読み取る（イベントアカウントのフォールバック）
- `get_self_info` に標準フィールドを補完：`user_id`（公式アカウント AppID）/ `user_name` / `user_displayname`（`wechatmp:{アカウント名}`）

---


### 接続済みプラットフォーム能力

- **受信**：公式アカウントのコールバックメッセージとフォロー/解除などのイベント（平文/セキュアモード）、署名検証
- **送信**：カスタマーサービスメッセージ（Text/Image など、Send DSL 経由）
- **API**：アカウント情報（appid）と実行状態（最小セット）

---

## 対応する送信メッセージタイプ

| メソッド | 説明 | 微信 API |
|------|------|---------|
| `Text(text)` | テキスト送信 | カスタマーサービスメッセージ `message/custom/send` |
| `Image(file)` | 画像送信（自動アップロードで media_id 取得） | カスタマーサービスメッセージ + `media/upload` |
| `Voice(file)` | 音声送信（自動アップロードで media_id 取得） | カスタマーサービスメッセージ + `media/upload` |
| `Video(file, title, description)` | 動画送信（自動アップロードで media_id 取得） | カスタマーサービスメッセージ + `media/upload` |
| `Music(url, title, description, ...)` | 音楽送信 | カスタマーサービスメッセージ |
| `News(articles)` | ニュース（記事）メッセージ送信 | カスタマーサービスメッセージ |
| `Template(template_id, data, url)` | テンプレートメッセージ送信 | `message/template/send` |
| `Menu(head_content, list, tail_content)` | メニューメッセージ送信 | カスタマーサービスメッセージ `msgmenu` |
| `Raw_ob12(message)` | OneBot12 標準メッセージセグメント送信 | - |

### メディアファイルの説明
- 3 種類のパラメーター型に対応：
  - `str` URL（`http://` / `https://` で始まる）：自動ダウンロード後にアップロード
  - `str` ローカルファイルパス：自動読み込み後にアップロード
  - `bytes` バイナリデータ：直接アップロード
  - `str` media_id：`media:` プレフィックスでアップロード済み media_id を直接再利用可能
- アップロード後に一時素材 `media_id` を取得。有効期間 3 日間

### 重要な制限
- カスタマーサービスメッセージは、ユーザーが公式アカウントとやり取りしてから **48 時間以内**のみ能動送信可能
- 48 時間超過時はテンプレートメッセージが必要（ユーザー認可が必要なシナリオ）
- 未認証サービスアカウント（`verified=false`）は能動送信できず、パッシブ返信のみ（上記「認証済みサービスアカウントとパッシブ返信」を参照）

## イベントタイプ

### メッセージイベント (message)
すべてのユーザーメッセージは `detail_type: private`（公式アカウントの 1v1 シナリオ）。

| 微信 MsgType | セグメントタイプ | 説明 |
|-------------|-----------|------|
| `text` | `text` | テキストメッセージ |
| `image` | `image` | 画像メッセージ |
| `voice` | `voice` | 音声メッセージ（音声認識結果を含む） |
| `video` | `video` | 動画メッセージ |
| `shortvideo` | `video` | ショート動画（`mp_shortvideo` でマーク） |
| `location` | `location` | 位置情報メッセージ |
| `link` | `text` | リンクメッセージ（テキストに変換） |

### 通知イベント (notice)
イベントは `mp_event` フィールドで具体タイプを区別する。

| 微信 Event | `mp_event` | 説明 |
|-----------|-----------|------|
| `subscribe` | `subscribe` | 公式アカウントをフォロー |
| `unsubscribe` | `unsubscribe` | フォロー解除 |
| `SCAN` | `scan` | パラメータ付き QR コードのスキャン |
| `LOCATION` | `location_report` | 位置情報の報告 |
| `CLICK` | `menu_click` | カスタムメニューのクリック |
| `VIEW` | `menu_view` | メニューのリンクジャンプ |
| `TEMPLATESENDJOBFINISH` | `template_send_finish` | テンプレートメッセージ送信結果 |
| `MASSSENDJOBFINISH` | `mass_send_finish` | 一斉送信メッセージの送信結果 |

## プラットフォーム拡張フィールド

イベントオブジェクト内の微信固有フィールド（`mp_` プレフィックス）：

| フィールド | 型 | 説明 |
|------|------|------|
| `mp_raw` | str | 元の XML データ |
| `mp_raw_type` | str | 元のメッセージ/イベントタイプ |
| `mp_msg_id` | str | 微信メッセージ ID |
| `mp_event` | str | イベントタイプ（通知イベントのみ） |
| `mp_event_key` | str | イベント Key（メニュークリック/スキャンなど） |
| `mp_to_user` | str | 受信側微信 ID（公式アカウントの元 ID） |
| `mp_from_user` | str | 送信側 OpenID |
| `mp_data` | dict | パース済み XML 辞書データ |

## イベント拡張メソッド

`register_event_mixin("mp", ...)` で登録され、イベントオブジェクト上で直接呼び出し可能：

| メソッド | 戻り値 | 説明 |
|------|--------|------|
| `get_openid()` | str | 送信者 OpenID |
| `get_msg_type()` | str | 微信の元メッセージタイプ |
| `get_event()` | str | イベントタイプ（通知イベントのみ） |
| `get_content()` | str | メッセージのプレーンテキスト内容 |
| `get_raw_xml()` | str | 元の XML データ |

## 設定オプション

### マルチアカウント設定

各アカウントは 1 つの公式アカウントに対応：

```toml
[WechatMpAdapter.accounts.main]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"
encoding_aes_key = ""                    # セキュア/互換モードのみ必要（43 文字）
callback_path = "/mp/main"               # コールバックパス
verified = true                          # 認証済みサービスアカウントか（能動送信能力に影響）
enable = true

[WechatMpAdapter.accounts.secondary]
appid = "wx0987654321fedcba"
appsecret = "another_app_secret"
token = "another_callback_token"
callback_path = "/mp/secondary"
enable = true
```

### 設定フィールドの説明

| フィールド | 必須 | 説明 |
|------|------|------|
| `appid` | はい | 公式アカウント AppID |
| `appsecret` | はい | 公式アカウント AppSecret（secret） |
| `token` | はい | コールバック検証 Token（必須。空の有効アカウントは起動を拒否） |
| `encoding_aes_key` | いいえ | メッセージ暗号化キー（43 文字、セキュアモードで必須） |
| `callback_path` | いいえ | コールバックパステンプレート。デフォルト `/mp/{account}`、`{account}` はアカウント名に置換 |
| `verified` | いいえ | **認証済みサービスアカウント**かどうか。デフォルト `true`（下記参照） |
| `enable` | いいえ | 有効にするか。デフォルト true |

### 認証済みサービスアカウントとパッシブ返信（verified）

- `verified = true`（デフォルト、認証済みサービスアカウント）：**カスタマーサービスメッセージ**の能動プッシュ（48 時間ウィンドウ内）とテンプレートメッセージを随時利用可能
- `verified = false`（未認証サブスクリプションアカウント）：
  - カスタマーサービス / テンプレートメッセージは **webhook パッシブ返信コンテキスト内でのみ送信可能**（ユーザーメッセージ受信後 15 秒以内、1 回の返信）——アダプターが送信を自動的にパッシブ返信としてインターセプト
  - 能動プッシュ（定時タスクなど）は `retcode=10003` エラーを返す（未認証）

## 暗号化モードの説明

微信公式アカウントは 3 つのメッセージ暗号化モードを提供：

| モード | 説明 | encoding_aes_key | 検証フィールド |
|------|------|-----------------|---------|
| 平文モード | XML 平文転送 | 不要 | `signature` |
| 互換モード | 平文 + 暗号文が同時存在 | 任意 | `signature` / `msg_signature` |
| セキュアモード | 全面暗号化 | 必須 | `msg_signature` |

本アダプターの自動処理：
- 平文モード：`signature` を検証し、XML を直接パース
- セキュア/互換モード：`Encrypt` フィールドを検出し、`msg_signature` を検証し、AES-256-CBC で復号
- 復号は `cryptography` ライブラリに依存（dependencies に宣言済み）

## コールバックルート

アダプターは有効なアカウントごとに 2 つのルート（GET + POST）を登録：

- **GET**：微信サーバーのアクセス検証。署名検証後に `echostr` を返す
- **POST**：ユーザーメッセージとイベントを受信。署名検証 → 復号（必要時）→ 変換 → emit

実際のアクセスパスにはモジュールプレフィックスが自動付与される。例えば登録パス `/mp/main` の場合、
実際のアクセスパスは `/mp_{account}_verify/mp/main` と `/mp_{account}_message/mp/main`。

## API レスポンス

すべての `call_api` 呼び出しは標準化レスポンスを返す：

- 成功：`status: "ok"`, `retcode: 0`
- 失敗：`status: "failed"`, `retcode: 34100`（プラットフォーム失敗。**元の errcode は `mp_raw` に保持**）または `10003`（パラメーターエラー / 未認証）
- 常に `mp_raw`（元レスポンス）とトップレベル `message_id`（欠落時は空文字）を含む