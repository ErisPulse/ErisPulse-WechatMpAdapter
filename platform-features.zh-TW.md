[English](platform-features.en.md) | [简体中文](platform-features.md) | [繁體中文](platform-features.zh-TW.md) | [日本語](platform-features.ja.md) | [Русский](platform-features.ru.md)

# 微信公眾號（WechatMp）適配器 - 平台特性文件

## 基本資訊
- 模組名稱: `ErisPulse-WechatMpAdapter`
- 平台標識: `mp`（別名: `wechat_mp`）
- 模組版本: 4.3.4
- 維護者: ErisPulse
- 最後更新: 2026-12-11
- 依賴: `cryptography`

## v5 範式更新（4.2.0）

- **BaseConverter 繼承**：轉換器公共欄位由框架 build_base_event 構建
- **Api DSL 最小集**：get_self_info（appid）/get_status/get_version/get_supported_actions
- **框架軟依賴**：執行時檢測 ErisPulse>=2.7.1 並提示；啟動輸出版本日誌

## 標準化對齊（4.3.2）

響應結構與錯誤碼遵循 API 響應規範。

### 訊息事件補齊 message_id

訊息事件頂層補齊標準 `message_id` 欄位（取微信 MsgId，缺失時空串兜底），模組無需再從 `mp_msg_id` 讀取。

### 標準響應

所有 `call_api` / Send 呼叫返回標準響應：`status` / `retcode` / `data` / `message_id` / `message` + 頂層 `mp_raw`。**被動回覆成功時 `message` 為空串**（`data.passive_reply=true` 標識攔截為被動回覆）。

### 錯誤碼規範

| retcode | 含義 | 說明 |
|---------|------|------|
| 0 | 成功 | — |
| 34100 | 平台失敗 | 微信 API 返回 errcode != 0；**原始 errcode 保留在 `mp_raw`**。token 獲取失敗同屬此碼 |
| 10003 | 參數錯誤 / 未認證 | 未認證帳戶（`verified=false`）在非被動回覆上下文呼叫客服訊息 |
| 10004 | 不支援的獲取方式 | `get_file` 請求的形態不可得（二進制素材無法提供 `url`、視訊素材無法提供 `path`） |
| 10002 | 不支援的動作 | `upload_file_fragmented` / `get_file_fragmented`（含階段方法）；公眾號 API 無分片介面，框架回退 `sdk.file` 本地後端。通用文件無對應素材類型時 `upload_file` 同樣返回此碼 |

### 標準文件動作（upload_file / get_file）

- `upload_file`：適配器此前未實現，現支援圖片/語音/視訊/縮略圖素材，經 `media/upload` 登記臨時素材並返回 `media_id` 作為 `file_id`；素材類型按 `name` 擴展名推斷，可用平台擴展參數 `media_type`（`image`/`voice`/`video`/`thumb`）顯式指定。客服訊息無通用文件素材類型，通用文件返回 `10002`。臨時素材有效期 3 天。
- `get_file`：`file_id` 為 `media_id`，經 `media/get` 下載；`type=data` 返回字節（視訊素材先取其 `video_url` 再下載），`type=url` 僅視訊素材可用（返回 `video_url`），二進制素材請求 `url` 或任意素材請求 `path` 返回 `10004`。

### 帳戶與多帳戶

- `call_api` 支援雙相容帳戶欄位：`account_id`（標準名）/ `_account_id`（舊名），框架 ApiDSL（`Api.Using(...)`）自動適配
- `Send` 讀取 `send_context`（事件帳戶兜底）
- `get_self_info` 補齊標準欄位：`user_id`（公眾號 AppID）/ `user_name` / `user_displayname`（`wechatmp:{帳戶名}`）

---


### 已對接平台能力

- **接收**：公眾號回呼訊息與關注/取關等事件（明文/安全模式），簽名校驗
- **發送**：客服訊息（Text/Image 等，經 Send DSL）
- **API**：帳戶資訊（appid）與執行狀態（最小集）

---

## 支援的訊息發送類型

| 方法 | 說明 | 微信 API |
|------|------|---------|
| `Text(text)` | 發送文本 | 客服訊息 `message/custom/send` |
| `Image(file)` | 發送圖片（自動上傳獲取 media_id） | 客服訊息 + `media/upload` |
| `Voice(file)` | 發送語音（自動上傳獲取 media_id） | 客服訊息 + `media/upload` |
| `Video(file, title, description)` | 發送視訊（自動上傳獲取 media_id） | 客服訊息 + `media/upload` |
| `Music(url, title, description, ...)` | 發送音樂 | 客服訊息 |
| `News(articles)` | 發送圖文訊息 | 客服訊息 |
| `Template(template_id, data, url)` | 發送範本訊息 | `message/template/send` |
| `Menu(head_content, list, tail_content)` | 發送菜單訊息 | 客服訊息 `msgmenu` |
| `Raw_ob12(message)` | 發送 OneBot12 標準訊息段 | - |

### 媒體文件說明
- 支援三種參數類型：
  - `str` URL（`http://` / `https://` 開頭）：自動下載後上傳
  - `str` 本地文件路徑：自動讀取後上傳
  - `bytes` 二進制資料：直接上傳
  - `str` media_id：以 `media:` 前綴可直接複用已上傳的 media_id
- 上傳後獲得臨時素材 `media_id`，有效期 3 天

### 重要限制
- 客服訊息只能在用戶與公眾號交互後 **48 小時內** 主動發送
- 超過 48 小時需使用範本訊息（需用戶授權場景）
- 未認證服務號（`verified=false`）無法主動發送，只能被動回覆（見上方「認證服務號與被動回覆」）

## 事件類型

### 訊息事件 (message)
所有用戶訊息均為 `detail_type: private`（公眾號 1v1 場景）。

| 微信 MsgType | 訊息段類型 | 說明 |
|-------------|-----------|------|
| `text` | `text` | 文本訊息 |
| `image` | `image` | 圖片訊息 |
| `voice` | `voice` | 語音訊息（含語音識別結果） |
| `video` | `video` | 視訊訊息 |
| `shortvideo` | `video` | 小視訊（標記 `mp_shortvideo`） |
| `location` | `location` | 地理位置訊息 |
| `link` | `text` | 連結訊息（轉為文本） |

### 通知事件 (notice)
事件透過 `mp_event` 欄位區分具體類型。

| 微信 Event | `mp_event` | 說明 |
|-----------|-----------|------|
| `subscribe` | `subscribe` | 關注公眾號 |
| `unsubscribe` | `unsubscribe` | 取消關注 |
| `SCAN` | `scan` | 掃描帶參數二維碼 |
| `LOCATION` | `location_report` | 上報地理位置 |
| `CLICK` | `menu_click` | 自定義菜單點擊 |
| `VIEW` | `menu_view` | 菜單跳轉連結 |
| `TEMPLATESENDJOBFINISH` | `template_send_finish` | 範本訊息發送結果 |
| `MASSSENDJOBFINISH` | `mass_send_finish` | 群發訊息發送結果 |

## 平台擴展欄位

事件對象中的微信特有欄位（`mp_` 前綴）：

| 欄位 | 類型 | 說明 |
|------|------|------|
| `mp_raw` | str | 原始 XML 資料 |
| `mp_raw_type` | str | 原始訊息/事件類型 |
| `mp_msg_id` | str | 微信訊息 ID |
| `mp_event` | str | 事件類型（僅事件通知） |
| `mp_event_key` | str | 事件 Key（菜單點擊/掃碼等） |
| `mp_to_user` | str | 接收方微信號（公眾號原始ID） |
| `mp_from_user` | str | 發送方 OpenID |
| `mp_data` | dict | 解析後的 XML 字典資料 |

## 事件擴展方法

透過 `register_event_mixin("mp", ...)` 註冊，在事件對象上可直接呼叫：

| 方法 | 返回值 | 說明 |
|------|--------|------|
| `get_openid()` | str | 發送者 OpenID |
| `get_msg_type()` | str | 微信原始訊息類型 |
| `get_event()` | str | 事件類型（僅事件通知） |
| `get_content()` | str | 訊息純文本內容 |
| `get_raw_xml()` | str | 原始 XML 資料 |

## 配置選項

### 多帳戶配置

每個帳戶對應一個公眾號：

```toml
[WechatMpAdapter.accounts.main]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"
encoding_aes_key = ""                    # 安全模式/兼容模式才需要（43位）
callback_path = "/mp/main"               # 回调路径
verified = true                          # 是否为认证服务号（影响主动发送能力）
enable = true

[WechatMpAdapter.accounts.secondary]
appid = "wx0987654321fedcba"
appsecret = "another_app_secret"
token = "another_callback_token"
callback_path = "/mp/secondary"
enable = true
```

### 配置欄位說明

| 欄位 | 必填 | 說明 |
|------|------|------|
| `appid` | 是 | 公眾號 AppID |
| `appsecret` | 是 | 公眾號 AppSecret（secret） |
| `token` | 是 | 回呼驗證 Token（必填，留空的啟用帳戶拒絕啟動） |
| `encoding_aes_key` | 否 | 訊息加解密金鑰（43位，安全模式必需） |
| `callback_path` | 否 | 回呼路徑範本，預設 `/mp/{account}`，`{account}` 會被帳戶名替換 |
| `verified` | 否 | 是否為**認證服務號**，預設 `true`（見下方說明） |
| `enable` | 否 | 是否啟用，預設 true |

### 認證服務號與被動回覆（verified）

- `verified = true`（預設，認證服務號）：可隨時使用**客服訊息**主動推送（48 小時窗口內）與範本訊息
- `verified = false`（未認證訂閱號）：
  - 客服訊息 / 範本訊息**只能在 webhook 被動回覆上下文中發送**（收到用戶訊息後 15 秒內、一次回覆）——適配器會自動將發送截獲為被動回覆
  - 主動推送（如定時任務）返回 `retcode=10003` 錯誤（未認證）

## 加密模式說明

微信公眾號提供三種訊息加解密模式：

| 模式 | 說明 | encoding_aes_key | 驗證欄位 |
|------|------|-----------------|---------|
| 明文模式 | XML 明文傳輸 | 不需要 | `signature` |
| 相容模式 | 明文+密文同時存在 | 可選 | `signature` / `msg_signature` |
| 安全模式 | 全部加密 | 必需 | `msg_signature` |

本適配器自動處理：
- 明文模式：驗證 `signature`，直接解析 XML
- 安全/相容模式：檢測 `Encrypt` 欄位，驗證 `msg_signature`，使用 AES-256-CBC 解密
- 解密依賴 `cryptography` 庫（已聲明在 dependencies 中）

## 回呼路由

適配器為每個已啟用帳戶註冊兩個路由（GET + POST）：

- **GET**：微信伺服器接入驗證，驗證簽名後返回 `echostr`
- **POST**：接收用戶訊息和事件，驗證簽名→解密（如需）→轉換→emit

實際存取路徑會自動添加模組前綴，例如註冊路徑 `/mp/main`，
實際存取路徑為 `/mp_{account}_verify/mp/main` 和 `/mp_{account}_message/mp/main`。

## API 響應

所有 `call_api` 呼叫返回標準化響應：

- 成功：`status: "ok"`, `retcode: 0`
- 失敗：`status: "failed"`, `retcode: 34100`（平台失敗；**原始 errcode 保留在 `mp_raw`**）或 `10003`（參數錯誤 / 未認證）
- 始終包含 `mp_raw`（原始響應）與頂層 `message_id`（缺失時空串）
