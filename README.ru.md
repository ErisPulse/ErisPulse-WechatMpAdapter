[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="ErisPulse-WechatMpAdapter" />

# ErisPulse-WechatMpAdapter

**Адаптер ErisPulse для официальных аккаунтов WeChat — webhook-callback + сервисные / шаблонные сообщения**

<p>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <img src="https://raw.githubusercontent.com/ErisPulse/.github/main/assets/badges/adapter.svg" alt="ErisPulse">
</p>

</div>

---

## Возможности

- **Поддержка нескольких аккаунтов**: каждый аккаунт соответствует одному официальному аккаунту, с независимой конфигурацией и путём callback
- **Шифрование/расшифровка сообщений**: автоматическая обработка трёх режимов — открытый / совместимый / защищённый, с расшифровкой AES-256-CBC
- **Проверка подписи**: и GET-проверка подключения, и POST-callback сообщений проверяют подпись
- **Управление access_token**: автоматическое получение и кэширование, обновление за 5 минут до истечения
- **Полный набор типов сообщений**: текст, изображения, голос, видео, новости, музыка, шаблоны, меню-сообщения
- **Стандарт OneBot12**: строгое следование спецификации преобразования событий; поля платформенных расширений единообразно используют префикс `mp_`

## Установка

```bash
epsdk install

# Выберите установку адаптера
# Установите WechatMp
```

Зависимость: `cryptography` (для шифрования/расшифровки сообщений).

## Быстрый старт

### 1. Конфигурация

Добавьте конфигурацию официального аккаунта в `config.toml` ErisPulse:

```toml
[WechatMpAdapter.accounts.default]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"              # Token из «Базовой конфигурации» в консоли официального аккаунта
encoding_aes_key = ""                      # Пусто для открытого режима; защищённый режим требует 43-символьный ключ
callback_path = "/mp/default"              # Путь callback
verified = true                              # Верифицированный ли сервисный аккаунт (влияет на стратегию отправки)
enable = true
```

Конфигурация нескольких аккаунтов:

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

> `token` обязателен: включённый аккаунт с пустым token запрещает запуск (ValueError).

### 2. Настройка консоли официального аккаунта

1. Войдите на платформу официальных аккаунтов WeChat → «Настройки и разработка» → «Базовая конфигурация»
2. Заполните **конфигурацию сервера**:
   - **URL**: `http://адрес вашего сервера:порт/<callback_path>` (например, `/mp/default`)
   - **Token**: должен совпадать с `token` в конфигурации
   - **EncodingAESKey**: обязателен в защищённом режиме; должен совпадать с `encoding_aes_key` в конфигурации
   - **Режим шифрования сообщений**: открытый / совместимый / защищённый (адаптер адаптируется автоматически)

### 3. Обработка сообщений

```python
from ErisPulse.Core import adapter

@adapter.on("message", platform="mp")
async def on_message(event):
    openid = event.get_openid()          # OpenID отправителя
    msg_type = event.get_msg_type()      # text/image/voice/...
    content = event.get_content()        # Простое текстовое содержимое

    if msg_type == "text" and content == "Привет":
        await event.reply(
            event.send.Text("Привет, добро пожаловать в официальный аккаунт!")
        )

@adapter.on("notice", platform="mp")
async def on_notice(event):
    mp_event = event.get_event()
    if mp_event == "subscribe":
        openid = event.get_openid()
        await event.send.Text("Спасибо за подписку!")
```

## Отправка сообщений

```python
# Получить дескриптор отправки (target_id = OpenID пользователя)
send = adapter.get_send(platform="mp", detail_type="private",
                        target_id="oABC123...", account_id="default")

# Текст
await send.Text("Hello World").send()

# Изображение (URL / локальный путь / bytes)
await send.Image("https://example.com/photo.jpg").send()

# Новостное сообщение
await send.News([
    {"title": "Заголовок", "description": "Описание",
     "url": "https://example.com", "picurl": "https://example.com/pic.jpg"},
]).send()

# Музыка
await send.Music(url="https://example.com/song.mp3",
                 title="Песня", description="Исполнитель").send()

# Шаблонное сообщение
await send.Template(
    template_id="TEMPLATE_ID",
    data={"first": {"value": "Уведомление"}, "keyword1": {"value": "Содержимое"}},
    url="https://example.com",
).send()

# Меню-сообщение
await send.Menu(
    head_content="Выберите:",
    list_=[{"id": "opt1", "content": "Вариант 1"},
           {"id": "opt2", "content": "Вариант 2"}],
    tail_content="",
).send()
```

> **Внимание**: сервисные сообщения можно отправлять только в течение 48 часов после взаимодействия пользователя с официальным аккаунтом. После этого окна используйте шаблонные сообщения.

## Важные ограничения

### 1. Верифицированный сервисный аккаунт vs неверифицированный аккаунт

Возможности отправки официального аккаунта WeChat зависят от того, **является ли он верифицированным сервисным аккаунтом**; это управляется полем `verified` в конфигурации аккаунта:

| Возможность | Верифицированный сервисный аккаунт (`verified=true`) | Неверифицированный аккаунт (`verified=false`) |
|------|---------------------------|---------------------------|
| Пассивный ответ (прямой ответ в callback) | Да | Да |
| Активная сервисная рассылка (`message/custom/send`) | Да | Нет: API не авторизован |
| Шаблонное сообщение (`message/template/send`) | Да | Нет: API не авторизован |
| Сообщений на один callback | Только 1 | Только 1 |

**Неверифицированные аккаунты могут использовать только пассивные ответы**: каждый раз, когда пользователь отправляет сообщение, адаптер возвращает один XML-ответ в течение 5 секунд. `event.reply()` в модулях автоматически перехватывается как пассивный ответ; ответы после истечения срока отбрасываются.

> Подсказка: если ваш официальный аккаунт не верифицирован, ошибка `errcode: 48001 api unauthorized` на платформе WeChat ожидаема — этот API не открыт для аккаунта.

### 2. Длина текста пассивного ответа

Ограничение WeChat на поле `Content` в XML пассивного ответа:

| Тип содержимого | Ограничение |
|---------|------|
| Только английские буквы/цифры/символы | ~2048 символов |
| Китайские иероглифы (3 байта на символ в UTF-8) | ~682 символа |
| Смешанный китайский/английский | Пропорциональный расчёт |

При превышении длины адаптер автоматически обрезает текст и добавляет литеральное уведомление `...（内容已截断）` (содержимое обрезано).

### 3. Сроки ответа

Пассивные ответы (все официальные аккаунты)
- WeChat требует XML-ответ **в течение 5 секунд**
- После таймаута WeChat повторяет запрос 3 раза
- Таймаут адаптера по умолчанию — 4.5 секунды; ответы после таймаута отбрасываются

Сервисные сообщения (только верифицированные сервисные аккаунты)
- Активная рассылка разрешена **в течение 48 часов** после сообщения пользователя
- После этого окна требуются шаблонные сообщения
- Подчиняются ограничениям частоты WeChat

### 4. Шифрование/расшифровка сообщений

Адаптер поддерживает три режима шифрования WeChat, задаваемых через `encoding_aes_key`:

| Режим | `encoding_aes_key` | Описание |
|------|-------------------|------|
| Открытый режим | Пусто | Тело сообщения передаётся открытым текстом; зависимость шифрования не нужна |
| Совместимый режим | 43-символьный ключ | Открытый текст + шифротекст отправляются вместе (адаптер предпочитает открытый текст) |
| Защищённый режим | 43-символьный ключ | Только шифротекст; требуется библиотека `cryptography` |

## Сопоставление типов сегментов сообщений

| Сегмент OneBot12 | Тип сообщения WeChat |
|----------------|------------|
| `text` | Текст / ссылка (преобразуется в текст) |
| `image` | Изображение (media_id загружается автоматически) |
| `voice` | Голос (media_id загружается автоматически) |
| `video` | Видео / короткое видео (media_id загружается автоматически) |
| `news` | Новостное сообщение |
| `music` | Музыкальное сообщение |
| `template` | Шаблонное сообщение |
| `mp_menu` | Меню-сообщение |

## Типы событий

У всех событий `platform` = `mp`, `detail_type` единообразно `private`.

- **message**: пользовательские сообщения (text/image/voice/video/shortvideo/location/link)
- **notice**: уведомления о событиях (subscribe/unsubscribe/scan/location_report/menu_click/menu_view/template_send_finish и т. д.)

Подробнее см. [platform-features.ru.md](platform-features.ru.md).

## Лицензия

MIT License