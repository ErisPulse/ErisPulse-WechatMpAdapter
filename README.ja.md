[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="ErisPulse-WechatMpAdapter" />

# ErisPulse-WechatMpAdapter

**ErisPulse 微信公式アカウント（WeChat Official Account）アダプター — Webhook コールバック + カスタマーサービス / テンプレートメッセージ**

<p>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <img src="https://raw.githubusercontent.com/ErisPulse/.github/main/assets/badges/adapter.svg" alt="ErisPulse">
</p>

</div>

---

## 特徴

- **マルチアカウント対応**：各アカウントは 1 つの公式アカウントに対応し、設定とコールバックパスは独立
- **メッセージ暗号化・復号**：平文 / 互換 / セキュアの 3 モードを自動処理し、AES-256-CBC 復号に対応
- **署名検証**：GET アクセス検証と POST メッセージコールバックの両方で署名を検証
- **access_token 管理**：自動取得・キャッシュし、期限の 5 分前に更新
- **完全なメッセージタイプ**：テキスト、画像、音声、動画、ニュース（記事）、音楽、テンプレート、メニューメッセージ
- **OneBot12 標準**：イベント変換仕様に厳格に準拠。プラットフォーム拡張フィールドは一律 `mp_` プレフィックスを使用

## インストール

```bash
epsdk install

# アダプターのインストールを選択
# WechatMp をインストール
```

依存：`cryptography`（メッセージ暗号化・復号用）。

## クイックスタート

### 1. 設定

ErisPulse の `config.toml` に公式アカウントの設定を追加する：

```toml
[WechatMpAdapter.accounts.default]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"              # 公式アカウント管理画面「基本設定」の Token
encoding_aes_key = ""                      # 平文モードは空。セキュアモードは 43 文字のキーが必要
callback_path = "/mp/default"              # コールバックパス
verified = true                              # 認証済みサービスアカウントか（送信戦略に影響）
enable = true
```

マルチアカウント設定：

```toml
[WechatMpAdapter.accounts.main]
appid = "wxaaaaaaaaaaaaaaaa"
appsecret = "secret1"
token = "token1"
callback_path = "/mp/main"
enable = true

[WechatMpAdapter.accounts.shop]
appid = "wxbbbbbbbbbbbbbbbb"
appsecret = "secret2"
token = "token2"
callback_path = "/mp/shop"
enable = true
```

> `token` は必須：有効アカウントで空の場合、アダプターは起動を拒否する（ValueError）。

### 2. 公式アカウント管理画面の設定

1. 微信公众平台にログイン → 「設定と開発」→「基本設定」
2. **サーバー設定**を入力する：
   - **URL**：`http://あなたのサーバーアドレス:ポート/<callback_path>`（例：`/mp/default`）
   - **Token**：設定の `token` と一致させる
   - **EncodingAESKey**：セキュアモードでは必須。設定の `encoding_aes_key` と一致させる
   - **メッセージ暗号化方式**：平文 / 互換 / セキュア（アダプターが自動適応）

### 3. メッセージ処理

```python
from ErisPulse.Core import adapter

@adapter.on("message", platform="mp")
async def on_message(event):
    openid = event.get_openid()          # 送信者 OpenID
    msg_type = event.get_msg_type()      # text/image/voice/...
    content = event.get_content()        # プレーンテキスト内容

    if msg_type == "text" and content == "こんにちは":
        await event.reply(
            event.send.Text("こんにちは、公式アカウントへようこそ！")
        )

@adapter.on("notice", platform="mp")
async def on_notice(event):
    mp_event = event.get_event()
    if mp_event == "subscribe":
        openid = event.get_openid()
        await event.send.Text("フォローありがとうございます！")
```

## メッセージ送信

```python
# 送信ハンドルを取得（target_id = ユーザー OpenID）
send = adapter.get_send(platform="mp", detail_type="private",
                        target_id="oABC123...", account_id="default")

# テキスト
await send.Text("Hello World").send()

# 画像（URL / ローカルパス / bytes）
await send.Image("https://example.com/photo.jpg").send()

# ニュース（記事）メッセージ
await send.News([
    {"title": "タイトル", "description": "説明",
     "url": "https://example.com", "picurl": "https://example.com/pic.jpg"},
]).send()

# 音楽
await send.Music(url="https://example.com/song.mp3",
                 title="楽曲", description="アーティスト").send()

# テンプレートメッセージ
await send.Template(
    template_id="TEMPLATE_ID",
    data={"first": {"value": "通知"}, "keyword1": {"value": "内容"}},
    url="https://example.com",
).send()

# メニューメッセージ
await send.Menu(
    head_content="選択してください：",
    list_=[{"id": "opt1", "content": "選択肢 1"},
           {"id": "opt2", "content": "選択肢 2"}],
    tail_content="",
).send()
```

> **注意**：カスタマーサービスメッセージは、ユーザーが公式アカウントとやり取りしてから 48 時間以内のみ送信可能。期限超過時はテンプレートメッセージを使用する。

## 重要な制限

### 1. 認証済みサービスアカウント vs 未認証アカウント

微信公式アカウントの送信能力は**認証済みサービスアカウントかどうか**に依存し、アカウント設定の `verified` フィールドで制御する：

| 能力 | 認証済みサービスアカウント（`verified=true`） | 未認証アカウント（`verified=false`） |
|------|---------------------------|---------------------------|
| パッシブ返信（コールバック内で直接応答） | 対応 | 対応 |
| カスタマーサービスメッセージの能動プッシュ（`message/custom/send`） | 対応 | 非対応：API 権限なし |
| テンプレートメッセージ（`message/template/send`） | 対応 | 非対応：API 権限なし |
| 1 回のコールバックで送信できるメッセージ数 | 1 通のみ | 1 通のみ |

**未認証アカウントはパッシブ返信のみ利用可能**。つまりユーザーがメッセージを送るたびに、アダプターは 5 秒以内に XML レスポンスを 1 通返す。モジュール内の `event.reply()` は自動的にパッシブ返信としてインターセプトされ、時間超過の返信は破棄される。

> ヒント：公式アカウントが未認証の場合、微信公众平台で `errcode: 48001 api unauthorized` が表示されるのは正常である——当該 API はそのアカウントに開放されていない。

### 2. パッシブ返信のテキスト長

微信のパッシブ返信 XML の `Content` フィールドの制限：

| 内容タイプ | 制限 |
|---------|------|
| 英数字・記号のみ | 約 2048 文字 |
| 中国語文字（UTF-8 で 1 文字 3 バイト） | 約 682 文字 |
| 中英混在 | 按分計算 |

超過時、アダプターは自動で切り詰め、リテラル通知 `...（内容已截断）`（内容は切り詰められました）を追記する。

### 3. 返信の期限

パッシブ返信（全公式アカウント）
- 微信は **5 秒以内**の XML レスポンスを要求
- タイムアウト後、微信は 3 回リトライする
- アダプターのデフォルトタイムアウトは 4.5 秒。超過後の返信は破棄

カスタマーサービスメッセージ（認証済みサービスアカウントのみ）
- ユーザーのメッセージ送信後 **48 時間以内**は能動プッシュ可能
- 期限超過時はテンプレートメッセージが必要
- 微信のレート制限に従う

### 4. メッセージ暗号化・復号

アダプターは微信の 3 つの暗号化モードに対応し、`encoding_aes_key` で設定する：

| モード | `encoding_aes_key` | 説明 |
|------|-------------------|------|
| 平文モード | 空 | メッセージ本体は平文転送。暗号化依存は不要 |
| 互換モード | 43 文字のキー | 平文 + 暗号文を同時送信（アダプターは平文を優先使用） |
| セキュアモード | 43 文字のキー | 暗号文のみ転送。`cryptography` ライブラリが必要 |

## メッセージセグメントタイプマッピング

| OneBot12 セグメント | 微信メッセージタイプ |
|----------------|------------|
| `text` | テキスト / リンク（テキストに変換） |
| `image` | 画像（media_id 自動アップロード） |
| `voice` | 音声（media_id 自動アップロード） |
| `video` | 動画 / ショート動画（media_id 自動アップロード） |
| `news` | ニュース（記事）メッセージ |
| `music` | 音楽メッセージ |
| `template` | テンプレートメッセージ |
| `mp_menu` | メニューメッセージ |

## イベントタイプ

すべてのイベントの `platform` は `mp`、`detail_type` は一律 `private`。

- **message**：ユーザーメッセージ（text/image/voice/video/shortvideo/location/link）
- **notice**：イベント通知（subscribe/unsubscribe/scan/location_report/menu_click/menu_view/template_send_finish など）

詳細は [platform-features.ja.md](platform-features.ja.md) を参照。

## ライセンス

MIT License