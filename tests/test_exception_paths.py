"""异常路径：坏 XML/签名失败/emit 断链/被动回复超时/关闭清理的留痕与软降级（离线桩）。"""

import asyncio
import hashlib
import logging
from typing import ClassVar

import pytest

from WechatMpAdapter import Core as mp_core
from WechatMpAdapter.Converter import WechatMpConverter
from WechatMpAdapter.Core import WechatMpAccountConfig, WechatMpAdapter

PLAIN_XML = (
    b"<xml><ToUserName><![CDATA[gh_offline]]></ToUserName>"
    b"<FromUserName><![CDATA[u1]]></FromUserName>"
    b"<CreateTime>1</CreateTime><MsgType><![CDATA[text]]></MsgType>"
    b"<Content><![CDATA[hi]]></Content><MsgId>1</MsgId></xml>"
)


class _OfflineAdapter(WechatMpAdapter):
    """离线桩：accounts 不经配置存储，直接返回注入的账户字典。"""

    @property
    def accounts(self):
        return self._offline_accounts


def _make_adapter(logger_name, verified=True):
    a = _OfflineAdapter.__new__(_OfflineAdapter)
    a.logger = logging.getLogger(logger_name)
    cfg = WechatMpAccountConfig(appid="wx_offline", appsecret="sec", token="tok")
    cfg.enabled = True
    cfg.verified = verified
    a._offline_accounts = {"default": cfg}
    a._accounts_data = a._offline_accounts
    a._bot_id_registry = {}
    a._converters = {}
    a._token_cache = {}
    a._token_locks = {}
    a._registered_routes = []
    a._running = True
    return a


def _signed_request(body=PLAIN_XML, token="tok"):
    timestamp, nonce = "1", "n1"
    sig = hashlib.sha1("".join(sorted([token, timestamp, nonce])).encode()).hexdigest()

    class _Request:
        query_params: ClassVar[dict] = {"signature": sig, "timestamp": timestamp, "nonce": nonce}

        async def body(self):
            return body

    return _Request()


def test_bad_xml_converter_returns_none_with_debug(caplog):
    """坏响应：非法事件 XML 返回 None 并 debug 留痕，不打印报文。"""
    conv = WechatMpConverter("wx_offline")
    with caplog.at_level(logging.DEBUG):
        assert conv._xml_to_dict("<xml><broken") is None
    assert any("XML 解析失败" in r.message for r in caplog.records)
    assert all("<broken" not in r.getMessage() for r in caplog.records)


def test_extract_encrypt_bad_xml_soft_degrade(caplog):
    """坏响应：加密字段提取遇非法 XML 返回 None（按明文模式处理），debug 留痕。"""
    with caplog.at_level(logging.DEBUG):
        assert WechatMpAdapter._extract_encrypt("not-xml{{{") is None
    assert any("按明文模式处理" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_bad_signature_returns_success_with_warning(caplog):
    """坏响应：签名失败的回调返回 success 并 warning 留痕，不崩溃不分发。"""
    a = _make_adapter("mp.test.badsig")
    handler = a._make_message_handler("default")

    class _BadRequest:
        query_params: ClassVar[dict] = {"signature": "wrong", "timestamp": "1", "nonce": "n"}

        async def body(self):
            return PLAIN_XML

    with caplog.at_level(logging.DEBUG):
        result = await handler(_BadRequest())
    assert result == "success"
    assert any(
        r.levelno == logging.WARNING and "签名验证失败" in r.message
        for r in caplog.records
    )


@pytest.mark.asyncio
async def test_emit_failure_logs_error_and_returns_success(monkeypatch, caplog):
    """断线：事件分发异常 error 留痕（带账户名），回调仍返回 success。"""
    a = _make_adapter("mp.test.emit")
    handler = a._make_message_handler("default")

    async def broken_emit(event):
        raise ConnectionError("stub emit broken")

    from ErisPulse.Core import adapter as adapter_mgr

    monkeypatch.setattr(adapter_mgr, "emit", broken_emit)
    with caplog.at_level(logging.DEBUG):
        result = await handler(_signed_request())
    assert result == "success"
    assert any(
        r.levelno == logging.ERROR and "emit事件失败" in r.message
        for r in caplog.records
    )


@pytest.mark.asyncio
async def test_passive_reply_timeout_warns(monkeypatch, caplog):
    """超时：未认证号被动回复等待超时 warning 留痕并返回 success。"""
    a = _make_adapter("mp.test.passive", verified=False)
    handler = a._make_message_handler("default")
    monkeypatch.setattr(mp_core, "_PASSIVE_REPLY_TIMEOUT", 0.01)

    async def noop_emit(event):
        return None

    from ErisPulse.Core import adapter as adapter_mgr

    monkeypatch.setattr(adapter_mgr, "emit", noop_emit)
    with caplog.at_level(logging.DEBUG):
        result = await asyncio.wait_for(handler(_signed_request()), timeout=2)
    assert result == "success"
    assert any(
        r.levelno == logging.WARNING and "被动回复超时" in r.message
        for r in caplog.records
    )


@pytest.mark.asyncio
async def test_shutdown_cleanup_failures_log_debug(monkeypatch, caplog):
    """清理路径：路由注销/disconnect/事件方法注销失败 debug 留痕，shutdown 不抛出。"""
    a = _make_adapter("mp.test.shutdown")
    a._registered_routes = [("mp", "/mp/default")]

    def broken_unregister(module_id, path):
        raise RuntimeError("stub route unregister broken")

    async def broken_meta(*args, **kwargs):
        raise RuntimeError("stub meta broken")

    def broken_methods(platform):
        raise RuntimeError("stub methods broken")

    monkeypatch.setattr(mp_core.router, "unregister_http_route", broken_unregister)
    a.emit_meta = broken_meta
    monkeypatch.setattr(mp_core, "unregister_platform_event_methods", broken_methods)
    with caplog.at_level(logging.DEBUG):
        await asyncio.wait_for(a.shutdown(), timeout=2)
    assert any("注销路由" in r.message for r in caplog.records)
    assert any("disconnect meta 失败" in r.message for r in caplog.records)
    assert any("平台事件方法注销失败" in r.message for r in caplog.records)
    assert a._running is False