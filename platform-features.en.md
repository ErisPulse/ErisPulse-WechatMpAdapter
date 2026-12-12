[English](platform-features.en.md) | [简体中文](platform-features.md) | [繁體中文](platform-features.zh-TW.md) | [日本語](platform-features.ja.md) | [Русский](platform-features.ru.md)

# WeChat Official Account (WechatMp) Adapter - Platform Features

## Basic Info
- Module name: `ErisPulse-WechatMpAdapter`
- Platform identifier: `mp` (alias: `wechat_mp`)
- Module version: 4.3.4
- Maintainer: ErisPulse
- Last updated: 2026-12-11
- Dependency: `cryptography`

## v5 Paradigm Update (4.2.0)

- **BaseConverter inheritance**: common converter fields are built by the framework's build_base_event
- **Minimal Api DSL set**: get_self_info (appid) / get_status / get_version / get_supported_actions
- **Framework soft dependency**: runtime detection of ErisPulse>=2.7.1 with a notice; version log printed at startup

## Standardization Alignment (4.3.2)

Response structures and error codes follow the API response specification.

### Message events now carry message_id

Message events now include the standard top-level `message_id` field (taken from the WeChat MsgId, with an empty-string fallback when missing); modules no longer need to read `mp_msg_id`.

### Standard responses

All `call_api` / Send calls return standard responses: `status` / `retcode` / `data` / `message_id` / `message` + top-level `mp_raw`. **On a successful passive reply, `message` is an empty string** (`data.passive_reply=true` marks interception as a passive reply).

### Error code specification

| retcode | Meaning | Description |
|---------|------|------|
| 0 | Success | — |
| 34100 | Platform failure | WeChat API returned errcode != 0; **the original errcode is kept in `mp_raw`**. Token acquisition failures also use this code |
| 10003 | Parameter error / unverified | An unverified account (`verified=false`) calls customer service messages outside a passive reply context |
| 10004 | Unsupported retrieval form | The form requested by `get_file` is unavailable (binary media cannot provide `url`; video media cannot provide `path`) |
| 10002 | Unsupported action | `upload_file_fragmented` / `get_file_fragmented` (including stage methods); the Official Account API has no fragmented interface, the framework falls back to the `sdk.file` local backend. `upload_file` also returns this code when a generic file has no corresponding media type |

### Standard file actions (upload_file / get_file)

- `upload_file`: previously unimplemented in the adapter; now supports image/voice/video/thumb media, registering temporary media via `media/upload` and returning `media_id` as `file_id`; the media type is inferred from the `name` extension and can be specified explicitly with the platform extension parameter `media_type` (`image`/`voice`/`video`/`thumb`). Customer service messages have no generic file media type; generic files return `10002`. Temporary media is valid for 3 days.
- `get_file`: `file_id` is a `media_id`, downloaded via `media/get`; `type=data` returns bytes (for video media, its `video_url` is fetched first and then downloaded); `type=url` is only available for video media (returns `video_url`); requesting `url` for binary media or `path` for any media returns `10004`.

### Accounts and multi-account

- `call_api` supports dual-compatible account fields: `account_id` (standard name) / `_account_id` (legacy name); the framework ApiDSL (`Api.Using(...)`) adapts automatically
- `Send` reads `send_context` (event account fallback)
- `get_self_info` now includes standard fields: `user_id` (Official Account AppID) / `user_name` / `user_displayname` (`wechatmp:{account name}`)

---


### Integrated Platform Capabilities

- **Receive**: Official Account callback messages and follow/unfollow events (plaintext/secure modes), with signature verification
- **Send**: customer service messages (Text/Image, etc., via the Send DSL)
- **API**: account info (appid) and running status (minimal set)

---

## Supported Send Message Types

| Method | Description | WeChat API |
|------|------|---------|
| `Text(text)` | Send text | Customer service message `message/custom/send` |
| `Image(file)` | Send an image (uploaded automatically to obtain media_id) | Customer service message + `media/upload` |
| `Voice(file)` | Send voice (uploaded automatically to obtain media_id) | Customer service message + `media/upload` |
| `Video(file, title, description)` | Send video (uploaded automatically to obtain media_id) | Customer service message + `media/upload` |
| `Music(url, title, description, ...)` | Send music | Customer service message |
| `News(articles)` | Send a news message | Customer service message |
| `Template(template_id, data, url)` | Send a template message | `message/template/send` |
| `Menu(head_content, list, tail_content)` | Send a menu message | Customer service message `msgmenu` |
| `Raw_ob12(message)` | Send OneBot12 standard message segments | - |

### Media file notes
- Three parameter types are supported:
  - `str` URL (starting with `http://` / `https://`): downloaded automatically, then uploaded
  - `str` local file path: read automatically, then uploaded
  - `bytes` binary data: uploaded directly
  - `str` media_id: with the `media:` prefix, an already-uploaded media_id can be reused directly
- After upload, a temporary media `media_id` is obtained, valid for 3 days

### Important limitations
- Customer service messages can only be sent proactively **within 48 hours** after the user interacts with the Official Account
- Beyond 48 hours, template messages are required (scenarios requiring user authorization)
- Unverified service accounts (`verified=false`) cannot send proactively and can only reply passively (see "Verified service accounts and passive replies" above)

## Event Types

### Message events (message)
All user messages have `detail_type: private` (Official Account 1v1 scenario).

| WeChat MsgType | Segment type | Description |
|-------------|-----------|------|
| `text` | `text` | Text message |
| `image` | `image` | Image message |
| `voice` | `voice` | Voice message (includes speech recognition result) |
| `video` | `video` | Video message |
| `shortvideo` | `video` | Short video (marked `mp_shortvideo`) |
| `location` | `location` | Geographic location message |
| `link` | `text` | Link message (converted to text) |

### Notice events (notice)
Events are distinguished by the `mp_event` field.

| WeChat Event | `mp_event` | Description |
|-----------|-----------|------|
| `subscribe` | `subscribe` | Follow the Official Account |
| `unsubscribe` | `unsubscribe` | Unfollow |
| `SCAN` | `scan` | Scan a parameterized QR code |
| `LOCATION` | `location_report` | Report geographic location |
| `CLICK` | `menu_click` | Custom menu click |
| `VIEW` | `menu_view` | Menu link jump |
| `TEMPLATESENDJOBFINISH` | `template_send_finish` | Template message send result |
| `MASSSENDJOBFINISH` | `mass_send_finish` | Mass message send result |

## Platform Extension Fields

WeChat-specific fields in event objects (`mp_` prefix):

| Field | Type | Description |
|------|------|------|
| `mp_raw` | str | Original XML data |
| `mp_raw_type` | str | Original message/event type |
| `mp_msg_id` | str | WeChat message ID |
| `mp_event` | str | Event type (notice events only) |
| `mp_event_key` | str | Event Key (menu click / scan, etc.) |
| `mp_to_user` | str | Recipient WeChat ID (Official Account original ID) |
| `mp_from_user` | str | Sender OpenID |
| `mp_data` | dict | Parsed XML dict data |

## Event Extension Methods

Registered via `register_event_mixin("mp", ...)`; callable directly on event objects:

| Method | Return value | Description |
|------|--------|------|
| `get_openid()` | str | Sender OpenID |
| `get_msg_type()` | str | WeChat original message type |
| `get_event()` | str | Event type (notice events only) |
| `get_content()` | str | Plain text content of the message |
| `get_raw_xml()` | str | Original XML data |

## Configuration Options

### Multi-account configuration

Each account maps to one Official Account:

```toml
[WechatMpAdapter.accounts.main]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"
encoding_aes_key = ""                    # Only needed for secure/compatible mode (43 chars)
callback_path = "/mp/main"               # Callback path
verified = true                          # Whether this is a verified service account (affects proactive sending)
enable = true

[WechatMpAdapter.accounts.secondary]
appid = "wx0987654321fedcba"
appsecret = "another_app_secret"
token = "another_callback_token"
callback_path = "/mp/secondary"
enable = true
```

### Configuration field description

| Field | Required | Description |
|------|------|------|
| `appid` | Yes | Official Account AppID |
| `appsecret` | Yes | Official Account AppSecret (secret) |
| `token` | Yes | Callback verification Token (required; enabled accounts with an empty token refuse startup) |
| `encoding_aes_key` | No | Message encryption key (43 chars, required in secure mode) |
| `callback_path` | No | Callback path template, default `/mp/{account}`; `{account}` is replaced with the account name |
| `verified` | No | Whether this is a **verified service account**, default `true` (see below) |
| `enable` | No | Whether enabled, default true |

### Verified service accounts and passive replies (verified)

- `verified = true` (default, verified service account): **customer service messages** can be pushed proactively at any time (within the 48-hour window), along with template messages
- `verified = false` (unverified subscription account):
  - Customer service / template messages **can only be sent in the webhook passive reply context** (within 15 seconds of receiving a user message, one reply) — the adapter automatically intercepts sends as passive replies
  - Proactive pushes (e.g. scheduled tasks) return the error `retcode=10003` (unverified)

## Encryption Mode Notes

WeChat Official Accounts provide three message encryption modes:

| Mode | Description | encoding_aes_key | Verification field |
|------|------|-----------------|---------|
| Plaintext mode | XML transmitted in plaintext | Not needed | `signature` |
| Compatible mode | Plaintext + ciphertext coexist | Optional | `signature` / `msg_signature` |
| Secure mode | Fully encrypted | Required | `msg_signature` |

This adapter handles automatically:
- Plaintext mode: verifies `signature` and parses the XML directly
- Secure/compatible mode: detects the `Encrypt` field, verifies `msg_signature`, and decrypts with AES-256-CBC
- Decryption depends on the `cryptography` library (already declared in dependencies)

## Callback Routes

The adapter registers two routes (GET + POST) for each enabled account:

- **GET**: WeChat server access verification; returns `echostr` after verifying the signature
- **POST**: receives user messages and events; verify signature → decrypt (if needed) → convert → emit

The actual access path automatically gets a module prefix; for example, with registered path `/mp/main`,
the actual access paths are `/mp_{account}_verify/mp/main` and `/mp_{account}_message/mp/main`.

## API Responses

All `call_api` calls return standardized responses:

- Success: `status: "ok"`, `retcode: 0`
- Failure: `status: "failed"`, `retcode: 34100` (platform failure; **the original errcode is kept in `mp_raw`**) or `10003` (parameter error / unverified)
- Always includes `mp_raw` (original response) and a top-level `message_id` (empty string when missing)