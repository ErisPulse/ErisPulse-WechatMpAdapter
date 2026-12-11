"""标准文件动作的 10002 信号与平台失败透传回归测试（离线桩）。"""

import asyncio
from types import SimpleNamespace

import pytest

from WechatMpAdapter import Core as mp_core
from WechatMpAdapter.Core import WechatMpAdapter


class _StubResponse:
    def __init__(self, payload):
        self._payload = payload

    async def json(self):
        return self._payload


def _make_adapter(verified=True):
    a = WechatMpAdapter.__new__(WechatMpAdapter)
    a._platform = None
    a._accounts_data = {
        "main": SimpleNamespace(enabled=True, appid="wx_test", secret="s", verified=verified)
    }
    a.logger = SimpleNamespace(
        debug=lambda *args, **kwargs: None,
        info=lambda *args, **kwargs: None,
        warning=lambda *args, **kwargs: None,
        error=lambda *args, **kwargs: None,
    )
    return a


@pytest.mark.parametrize(
    "endpoint, params",
    [
        ("upload_file", {"type": "data", "name": "a.png", "data": b"x"}),
        ("get_file", {"file_id": "f1"}),
        ("upload_file_fragmented", {"stage": "prepare", "name": "a.bin", "total_size": 1}),
        ("upload_file_fragmented_prepare", {"name": "a.bin", "total_size": 1}),
        ("upload_file_fragmented_transfer", {"file_id": "f1", "offset": 0, "data": b"x"}),
        ("upload_file_fragmented_finish", {"file_id": "f1", "sha256": "0"}),
        ("get_file_fragmented", {"stage": "prepare", "file_id": "f1"}),
        ("get_file_fragmented_prepare", {"file_id": "f1"}),
        ("get_file_fragmented_transfer", {"file_id": "f1", "offset": 0, "size": 1}),
    ],
)
def test_unsupported_file_actions_return_10002(monkeypatch, endpoint, params):
    a = _make_adapter()

    async def forbidden_token(account_name):
        raise AssertionError("不支持的标准动作不得获取 access_token")

    def forbidden_network(*args, **kwargs):
        raise AssertionError("不支持的标准动作不得发起平台请求")

    monkeypatch.setattr(a, "_get_access_token", forbidden_token)
    monkeypatch.setattr(mp_core.client, "post", forbidden_network)

    resp = asyncio.run(a.call_api(endpoint, **params))

    assert resp["status"] == "failed"
    assert resp["retcode"] == 10002


def test_platform_failure_passthrough(monkeypatch):
    a = _make_adapter()

    async def fake_token(account_name):
        return "token"

    async def fake_post(url, **kwargs):
        return _StubResponse({"errcode": 40001, "errmsg": "invalid credential"})

    monkeypatch.setattr(a, "_get_access_token", fake_token)
    monkeypatch.setattr(mp_core.client, "post", fake_post)

    resp = asyncio.run(a.call_api("message/custom/send", touser="u1", msgtype="text"))

    assert resp["status"] == "failed"
    assert resp["retcode"] == 34100
    assert resp["message"] == "invalid credential"
    assert resp["mp_raw"]["errcode"] == 40001
