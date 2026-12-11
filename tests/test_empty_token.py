"""空 Token 拒启动回归测试（离线桩）：token 为空的启用账户不得静默跳过签名校验。"""

import asyncio
from types import SimpleNamespace

import pytest

from WechatMpAdapter import Core as mp_core
from WechatMpAdapter.Core import WechatMpAccountConfig, WechatMpAdapter

PLAIN_XML = (
    b"<xml><ToUserName><![CDATA[gh_offline]]></ToUserName>"
    b"<FromUserName><![CDATA[u1]]></FromUserName>"
    b"<CreateTime>1</CreateTime><MsgType><![CDATA[text]]></MsgType>"
    b"<Content><![CDATA[hi]]></Content><MsgId>1</MsgId></xml>"
)


class _CapturingLogger:
    def __init__(self):
        self.messages = []

    def _capture(self, *args, **kwargs):
        self.messages.append(" ".join(str(a) for a in args))

    debug = info = warning = error = _capture


class _OfflineAdapter(WechatMpAdapter):
    """离线桩：accounts 不经配置存储，直接返回注入的账户字典。"""

    @property
    def accounts(self):
        return self._offline_accounts


def _make_adapter(accounts):
    a = _OfflineAdapter.__new__(_OfflineAdapter)
    a.logger = _CapturingLogger()
    a._offline_accounts = accounts
    a._converters = {}
    a._token_cache = {}
    a._token_locks = {}
    a._registered_routes = []

    async def _emit_meta(*args, **kwargs):
        return None

    a.emit_meta = _emit_meta
    return a


def _account(token, enabled=True):
    cfg = WechatMpAccountConfig(appid="wx_offline", appsecret="sec", token=token)
    cfg.enabled = enabled
    cfg.verified = True
    return cfg


def test_start_raises_on_empty_token(monkeypatch):
    a = _make_adapter({"default": _account("")})
    registered = []
    monkeypatch.setattr(
        mp_core.router, "register_http_route",
        lambda *args, **kwargs: registered.append(args),
    )

    with pytest.raises(ValueError, match=r"WechatMpAdapter\.accounts\.default\.token"):
        asyncio.run(a.start())

    assert registered == []


def test_start_ok_with_nonempty_token(monkeypatch):
    a = _make_adapter({"default": _account("mp-token")})
    registered = []
    monkeypatch.setattr(
        mp_core.router, "register_http_route",
        lambda *args, **kwargs: registered.append(args),
    )

    asyncio.run(a.start())

    assert len(registered) == 2


def test_disabled_empty_token_account_does_not_block(monkeypatch):
    a = _make_adapter({"off": _account("", enabled=False)})
    monkeypatch.setattr(
        mp_core.router, "register_http_route", lambda *args, **kwargs: None
    )

    asyncio.run(a.start())


def test_plaintext_empty_token_runtime_no_emit(monkeypatch):
    a = _make_adapter({"default": _account("")})
    emitted = []

    async def fake_emit(event):
        emitted.append(event)

    monkeypatch.setattr("ErisPulse.Core.adapter.emit", fake_emit)
    handler = a._make_message_handler("default")
    request = SimpleNamespace(query_params={}, body=lambda: _async_bytes(PLAIN_XML))

    result = asyncio.run(handler(request))

    assert result == "success"
    assert emitted == []


def test_plaintext_wrong_signature_no_emit(monkeypatch):
    a = _make_adapter({"default": _account("mp-token")})
    emitted = []

    async def fake_emit(event):
        emitted.append(event)

    monkeypatch.setattr("ErisPulse.Core.adapter.emit", fake_emit)
    handler = a._make_message_handler("default")
    request = SimpleNamespace(
        query_params={"signature": "bad", "timestamp": "1", "nonce": "n"},
        body=lambda: _async_bytes(PLAIN_XML),
    )

    result = asyncio.run(handler(request))

    assert result == "success"
    assert emitted == []


async def _async_bytes(data):
    return data