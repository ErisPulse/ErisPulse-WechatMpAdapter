[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="ErisPulse-WechatMpAdapter" />

# ErisPulse-WechatMpAdapter

**ErisPulse adapter for WeChat Official Accounts — webhook callback + customer service / template messages**

<p>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <img src="https://raw.githubusercontent.com/ErisPulse/.github/main/assets/badges/adapter.svg" alt="ErisPulse">
</p>

</div>

---

## Features

- **Multi-account support**: each account maps to one Official Account, with independent configuration and callback path
- **Message encryption/decryption**: automatically handles plaintext / compatible / secure modes, with AES-256-CBC decryption
- **Signature verification**: both the GET access verification and POST message callbacks verify signatures
- **access_token management**: obtained and cached automatically, refreshed 5 minutes before expiry
- **Complete message types**: text, image, voice, video, news, music, template, menu messages
- **OneBot12 standard**: strictly follows the event conversion specification; platform extension fields uniformly use the `mp_` prefix

## Installation

```bash
epsdk install

# Choose to install an adapter
# Install WechatMp
```

Dependency: `cryptography` (for message encryption/decryption).

## Quick start

### 1. Configuration

Add the Official Account configuration to ErisPulse's `config.toml`:

```toml
[WechatMpAdapter.accounts.default]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"              # Token from "Basic Configuration" in the Official Account console
encoding_aes_key = ""                      # Empty for plaintext mode; secure mode requires the 43-char key
callback_path = "/mp/default"              # Callback path
verified = true                              # Whether this is a verified service account (affects send strategy)
enable = true
```

Multi-account configuration:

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

> `token` is required: an enabled account with an empty token refuses startup (ValueError).

### 2. Official Account console configuration

1. Log in to the WeChat Official Accounts platform → "Settings & Development" → "Basic Configuration"
2. Fill in the **server configuration**:
   - **URL**: `http://your server address:port/<callback_path>` (e.g. `/mp/default`)
   - **Token**: must match `token` in the configuration
   - **EncodingAESKey**: required in secure mode; must match `encoding_aes_key` in the configuration
   - **Message encryption mode**: plaintext / compatible / secure (the adapter adapts automatically)

### 3. Handling messages

```python
from ErisPulse.Core import adapter

@adapter.on("message", platform="mp")
async def on_message(event):
    openid = event.get_openid()          # Sender OpenID
    msg_type = event.get_msg_type()      # text/image/voice/...
    content = event.get_content()        # Plain text content

    if msg_type == "text" and content == "Hello":
        await event.reply(
            event.send.Text("Hello, welcome to the Official Account!")
        )

@adapter.on("notice", platform="mp")
async def on_notice(event):
    mp_event = event.get_event()
    if mp_event == "subscribe":
        openid = event.get_openid()
        await event.send.Text("Thanks for following!")
```

## Sending messages

```python
# Get a send handle (target_id = user OpenID)
send = adapter.get_send(platform="mp", detail_type="private",
                        target_id="oABC123...", account_id="default")

# Text
await send.Text("Hello World").send()

# Image (URL / local path / bytes)
await send.Image("https://example.com/photo.jpg").send()

# News message
await send.News([
    {"title": "Title", "description": "Description",
     "url": "https://example.com", "picurl": "https://example.com/pic.jpg"},
]).send()

# Music
await send.Music(url="https://example.com/song.mp3",
                 title="Song", description="Artist").send()

# Template message
await send.Template(
    template_id="TEMPLATE_ID",
    data={"first": {"value": "Notice"}, "keyword1": {"value": "Content"}},
    url="https://example.com",
).send()

# Menu message
await send.Menu(
    head_content="Please choose:",
    list_=[{"id": "opt1", "content": "Option 1"},
           {"id": "opt2", "content": "Option 2"}],
    tail_content="",
).send()
```

> **Note**: customer service messages can only be sent within 48 hours after the user interacts with the Official Account. Beyond that window, use template messages.

## Important Limitations

### 1. Verified service account vs unverified account

The sending capabilities of a WeChat Official Account depend on **whether it is a verified service account**, controlled by the `verified` field in the account configuration:

| Capability | Verified service account (`verified=true`) | Unverified account (`verified=false`) |
|------|---------------------------|---------------------------|
| Passive reply (respond directly in the callback) | Yes | Yes |
| Proactive customer service push (`message/custom/send`) | Yes | No: API not authorized |
| Template message (`message/template/send`) | Yes | No: API not authorized |
| Messages sendable per callback | Only 1 | Only 1 |

**Unverified accounts can only use passive replies**: each time a user sends a message, the adapter returns one XML response within 5 seconds. `event.reply()` in modules is automatically intercepted as a passive reply; replies beyond the time limit are discarded.

> Tip: if your Official Account is unverified, seeing `errcode: 48001 api unauthorized` on the WeChat platform is expected — that API is not enabled for the account.

### 2. Passive reply text length

WeChat's limit on the `Content` field in passive reply XML:

| Content type | Limit |
|---------|------|
| Pure English/digits/symbols | ~2048 characters |
| Chinese characters (3 bytes per char in UTF-8) | ~682 characters |
| Mixed Chinese/English | Proportional calculation |

When the length is exceeded, the adapter truncates automatically and appends the literal notice `...（内容已截断）` (content truncated).

### 3. Reply timeliness

Passive replies (all Official Accounts)
- WeChat requires the XML response **within 5 seconds**
- After a timeout, WeChat retries 3 times
- The adapter's default timeout is 4.5 seconds; replies after the timeout are discarded

Customer service messages (verified service accounts only)
- Proactive push is allowed **within 48 hours** after the user sends a message
- Beyond that window, template messages are required
- Subject to WeChat rate limits

### 4. Message encryption/decryption

The adapter supports three WeChat encryption modes, configured via `encoding_aes_key`:

| Mode | `encoding_aes_key` | Description |
|------|-------------------|------|
| Plaintext mode | Empty | Message body transmitted in plaintext; no encryption dependency needed |
| Compatible mode | 43-char key | Plaintext + ciphertext sent together (the adapter prefers plaintext) |
| Secure mode | 43-char key | Ciphertext only; requires the `cryptography` library |

## Message Segment Type Mapping

| OneBot12 segment | WeChat message type |
|----------------|------------|
| `text` | Text / link (converted to text) |
| `image` | Image (media_id uploaded automatically) |
| `voice` | Voice (media_id uploaded automatically) |
| `video` | Video / short video (media_id uploaded automatically) |
| `news` | News message |
| `music` | Music message |
| `template` | Template message |
| `mp_menu` | Menu message |

## Event Types

All events have `platform` = `mp` and `detail_type` uniformly `private`.

- **message**: user messages (text/image/voice/video/shortvideo/location/link)
- **notice**: event notifications (subscribe/unsubscribe/scan/location_report/menu_click/menu_view/template_send_finish, etc.)

See [platform-features.en.md](platform-features.en.md) for details.

## License

MIT License