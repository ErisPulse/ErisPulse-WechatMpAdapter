[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="ErisPulse-WechatMpAdapter" />

# ErisPulse-WechatMpAdapter

**ErisPulse 微信公眾號適配器 — Webhook 回呼 + 客服 / 範本訊息**

<p>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <img src="https://raw.githubusercontent.com/ErisPulse/.github/main/assets/badges/adapter.svg" alt="ErisPulse">
</p>

</div>

---

## 特性

- **多帳戶支援**：每個帳戶對應一個公眾號，獨立配置與回呼路徑
- **訊息加解密**：自動處理明文/相容/安全三種模式，支援 AES-256-CBC 解密
- **簽名驗證**：GET 接入驗證與 POST 訊息回呼均校驗簽名
- **access_token 管理**：自動獲取、快取並提前 5 分鐘刷新
- **完整訊息類型**：文本、圖片、語音、視訊、圖文、音樂、範本、菜單訊息
- **OneBot12 標準**：嚴格遵循事件轉換規範，平台擴展欄位統一使用 `mp_` 前綴

## 安裝

```bash
epsdk install

# 选择安装适配器
# 安装 WechatMp
```

依賴：`cryptography`（用於訊息加解密）。

## 快速開始

### 1. 配置

在 ErisPulse 的 `config.toml` 中添加公眾號帳戶配置：

```toml
[WechatMpAdapter.accounts.default]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"              # 公众号后台「基本配置」中的Token
encoding_aes_key = ""                      # 明文模式留空；安全模式需填写43位密钥
callback_path = "/mp/default"              # 回调路径
verified = true                              # 是否为认证服务号（影响消息发送策略）
enable = true
```

多帳戶配置：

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

> `token` 為必填項：啟用帳戶留空時適配器拒絕啟動（ValueError）。

### 2. 公眾號後臺配置

1. 登入微信公眾平台 → 「設定與開發」→「基本配置」
2. 填寫 **伺服器配置**：
   - **URL**：`http://你的伺服器位址:端口/<callback_path>`（例如 `/mp/default`）
   - **Token**：與配置中的 `token` 一致
   - **EncodingAESKey**：安全模式必填，與配置中的 `encoding_aes_key` 一致
   - **訊息加解密方式**：明文 / 相容 / 安全（適配器自動適配）

### 3. 處理訊息

```python
from ErisPulse.Core import adapter

@adapter.on("message", platform="mp")
async def on_message(event):
    openid = event.get_openid()          # 发送者 OpenID
    msg_type = event.get_msg_type()      # text/image/voice/...
    content = event.get_content()        # 纯文本内容

    if msg_type == "text" and content == "你好":
        await event.reply(
            event.send.Text("你好，欢迎使用公众号！")
        )

@adapter.on("notice", platform="mp")
async def on_notice(event):
    mp_event = event.get_event()
    if mp_event == "subscribe":
        openid = event.get_openid()
        await event.send.Text("感谢关注！")
```

## 發送訊息

```python
# 获取发送句柄（target_id = 用户 OpenID）
send = adapter.get_send(platform="mp", detail_type="private",
                        target_id="oABC123...", account_id="default")

# 文本
await send.Text("Hello World").send()

# 图片（URL / 本地路径 / bytes）
await send.Image("https://example.com/photo.jpg").send()

# 图文消息
await send.News([
    {"title": "标题", "description": "描述",
     "url": "https://example.com", "picurl": "https://example.com/pic.jpg"},
]).send()

# 音乐
await send.Music(url="https://example.com/song.mp3",
                 title="歌曲", description="歌手").send()

# 模板消息
await send.Template(
    template_id="TEMPLATE_ID",
    data={"first": {"value": "通知"}, "keyword1": {"value": "内容"}},
    url="https://example.com",
).send()

# 菜单消息
await send.Menu(
    head_content="请选择：",
    list_=[{"id": "opt1", "content": "选项一"},
           {"id": "opt2", "content": "选项二"}],
    tail_content="",
).send()
```

> **注意**：客服訊息只能在用戶與公眾號交互後 48 小時內發送。超出時限請使用範本訊息。

## 重要限制

### 1. 認證服務號 vs 未認證號

微信公眾號的訊息發送能力取決於**是否認證服務號**，在帳戶配置中透過 `verified` 欄位控制：

| 能力 | 認證服務號 (`verified=true`) | 未認證號 (`verified=false`) |
|------|---------------------------|---------------------------|
| 被動回覆（回呼中直接響應） | 支援 | 支援 |
| 客服訊息主動推送 (`message/custom/send`) | 支援 | 不支援：介面無權限 |
| 範本訊息 (`message/template/send`) | 支援 | 不支援：介面無權限 |
| 單次回呼可發送訊息數 | 僅 1 條 | 僅 1 條 |

**未認證號只能使用被動回覆**，即每次用戶發訊息時，適配器在 5 秒內返回一條 XML 響應。模組中的 `event.reply()` 會被自動攔截為被動回覆，超出時長的回覆將被丟棄。

> 提示：如果你的公眾號未認證，在微信公眾平台看到的 `errcode: 48001 api unauthorized` 報錯是正常的——該介面未開

### 2. 被動回覆文本長度

微信對被動回覆 XML 中 `Content` 欄位的限制：

| 內容類型 | 限制 |
|---------|------|
| 純英文/數字/符號 | ~2048 字符 |
| 中文字符（UTF-8 每字 3 字節） | ~682 字 |
| 中英混合 | 折中計算 |

超過長度時適配器會自動截斷並追加 `...（内容已截断）` 提示。

### 3. 回覆時效性

被動回覆（所有公眾號）
- 微信要求 **5 秒內**返回 XML 響應
- 超時後微信會重試 3 次
- 適配器預設超時設為 4.5 秒，超時後回覆丟棄

客服訊息（僅認證服務號）
- 用戶發送訊息後 **48 小時內**可主動推送
- 超出時限需使用範本訊息
- 受微信頻率限制控制

### 4. 訊息加解密

適配器支援三種微信加密模式，透過 `encoding_aes_key` 配置：

| 模式 | `encoding_aes_key` | 說明 |
|------|-------------------|------|
| 明文模式 | 留空 | 訊息體明文傳輸，無需加解密依賴 |
| 相容模式 | 填寫 43 位金鑰 | 明文 + 密文同時發送（適配器優先使用明文） |
| 安全模式 | 填寫 43 位金鑰 | 僅密文傳輸，需 `cryptography` 庫 |

## 訊息段類型映射

| OneBot12 訊息段 | 微信訊息類型 |
|----------------|------------|
| `text` | 文本 / 連結（轉文本） |
| `image` | 圖片（自動上傳 media_id） |
| `voice` | 語音（自動上傳 media_id） |
| `video` | 視訊/小視訊（自動上傳 media_id） |
| `news` | 圖文訊息 |
| `music` | 音樂訊息 |
| `template` | 範本訊息 |
| `mp_menu` | 菜單訊息 |

## 事件類型

所有事件 `platform` 為 `mp`，`detail_type` 統一為 `private`。

- **message**：用戶訊息（text/image/voice/video/shortvideo/location/link）
- **notice**：事件通知（subscribe/unsubscribe/scan/location_report/menu_click/menu_view/template_send_finish 等）

詳見 [platform-features.md](platform-features.md)。

## 許可證

MIT License
