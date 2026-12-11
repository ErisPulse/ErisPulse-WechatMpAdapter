"""标准文件动作的真实能力与失败透传回归测试（离线桩）。"""

import asyncio
from types import SimpleNamespace

import pytest

from WechatMpAdapter import Core as mp_core
from WechatMpAdapter.Core import WechatMpAdapter


class _StubResponse:
    def __init__(self, payload=None, body=None, headers=None):
        self._payload = payload
        self._body = body
        self.headers = headers or {}

    async def json(self):
        return self._payload

    async def read(self):
        return self._body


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


def _fake_token(monkeypatch, adapter):
    async def fake_token(account_name):
        return "token"

    monkeypatch.setattr(adapter, "_get_access_token", fake_token)


@pytest.mark.parametrize(
    "endpoint, params",
    [
        ("upload_file_fragmented", {"stage": "prepare", "name": "a.bin", "total_size": 1}),
        ("upload_file_fragmented_prepare", {"name": "a.bin", "total_size": 1}),
        ("upload_file_fragmented_transfer", {"file_id": "f1", "offset": 0, "data": b"x"}),
        ("upload_file_fragmented_finish", {"file_id": "f1", "sha256": "0"}),
        ("get_file_fragmented", {"stage": "prepare", "file_id": "f1"}),
        ("get_file_fragmented_prepare", {"file_id": "f1"}),
        ("get_file_fragmented_transfer", {"file_id": "f1", "offset": 0, "size": 1}),
    ],
)
def test_unsupported_fragmented_actions_return_10002(monkeypatch, endpoint, params):
    a = _make_adapter()

    async def forbidden_token(account_name):
        raise AssertionError("不支持的标准动作不得获取 access_token")

    def forbidden_network(*args, **kwargs):
        raise AssertionError("不支持的标准动作不得发起平台请求")

    monkeypatch.setattr(a, "_get_access_token", forbidden_token)
    monkeypatch.setattr(mp_core.client, "post", forbidden_network)
    monkeypatch.setattr(mp_core.client, "get", forbidden_network)

    resp = asyncio.run(a.call_api(endpoint, **params))

    assert resp["status"] == "failed"
    assert resp["retcode"] == 10002


def test_upload_file_image_returns_media_id(monkeypatch):
    a = _make_adapter()
    _fake_token(monkeypatch, a)
    seen = {}

    async def fake_post(url, **kwargs):
        seen["url"] = url
        return _StubResponse({"errcode": 0, "type": "image", "media_id": "MID", "created_at": 1})

    monkeypatch.setattr(mp_core.client, "post", fake_post)

    resp = asyncio.run(
        a.call_api("upload_file", type="data", name="a.png", data=b"\x89PNG")
    )

    assert resp["status"] == "ok"
    assert resp["data"]["file_id"] == "MID"
    assert resp["data"]["type"] == "image"
    assert "media/upload" in seen["url"] and "type=image" in seen["url"]


def test_upload_file_explicit_thumb_type(monkeypatch):
    a = _make_adapter()
    _fake_token(monkeypatch, a)
    seen = {}

    async def fake_post(url, **kwargs):
        seen["url"] = url
        return _StubResponse({"errcode": 0, "type": "thumb", "media_id": "TH"})

    monkeypatch.setattr(mp_core.client, "post", fake_post)

    resp = asyncio.run(
        a.call_api("upload_file", type="data", name="a.bin", data=b"x", media_type="thumb")
    )

    assert resp["status"] == "ok"
    assert resp["data"]["file_id"] == "TH"
    assert "type=thumb" in seen["url"]


def test_upload_file_generic_file_still_unsupported(monkeypatch):
    a = _make_adapter()

    async def forbidden_token(account_name):
        raise AssertionError("通用文件不应发起平台请求")

    monkeypatch.setattr(a, "_get_access_token", forbidden_token)

    resp = asyncio.run(a.call_api("upload_file", type="data", name="a.bin", data=b"x"))

    assert resp["status"] == "failed"
    assert resp["retcode"] == 10002


def test_upload_file_platform_error_passthrough(monkeypatch):
    a = _make_adapter()
    _fake_token(monkeypatch, a)

    async def fake_post(url, **kwargs):
        return _StubResponse({"errcode": 40004, "errmsg": "invalid media type"})

    monkeypatch.setattr(mp_core.client, "post", fake_post)

    resp = asyncio.run(
        a.call_api("upload_file", type="data", name="a.png", data=b"x")
    )

    assert resp["status"] == "failed"
    assert resp["retcode"] == 34100
    assert resp["message"] == "invalid media type"
    assert resp["mp_raw"]["errcode"] == 40004


def test_get_file_data_returns_bytes(monkeypatch):
    a = _make_adapter()
    _fake_token(monkeypatch, a)

    async def fake_get(url):
        assert "media/get" in url and "media_id=F1" in url
        return _StubResponse(
            body=b"\x89PNG",
            headers={
                "Content-Type": "image/jpeg",
                "Content-Disposition": 'attachment; filename="a.jpg"',
            },
        )

    monkeypatch.setattr(mp_core.client, "get", fake_get)

    resp = asyncio.run(a.call_api("get_file", file_id="F1", type="data"))

    assert resp["status"] == "ok"
    assert resp["data"]["data"] == b"\x89PNG"
    assert resp["data"]["name"] == "a.jpg"


def test_get_file_binary_url_request_returns_10004(monkeypatch):
    a = _make_adapter()
    _fake_token(monkeypatch, a)

    async def fake_get(url):
        return _StubResponse(body=b"bin", headers={"Content-Type": "application/octet-stream"})

    monkeypatch.setattr(mp_core.client, "get", fake_get)

    resp = asyncio.run(a.call_api("get_file", file_id="F1", type="url"))

    assert resp["status"] == "failed"
    assert resp["retcode"] == 10004


def test_get_file_video_url(monkeypatch):
    a = _make_adapter()
    _fake_token(monkeypatch, a)

    async def fake_get(url):
        if "media/get" in url:
            return _StubResponse(
                {"video_url": "https://video.example/v.mp4"},
                headers={"Content-Type": "application/json"},
            )
        raise AssertionError("type=url 不应下载视频内容")

    monkeypatch.setattr(mp_core.client, "get", fake_get)

    resp = asyncio.run(a.call_api("get_file", file_id="V1", type="url"))

    assert resp["status"] == "ok"
    assert resp["data"]["url"] == "https://video.example/v.mp4"


def test_get_file_video_data_downloads_bytes(monkeypatch):
    a = _make_adapter()
    _fake_token(monkeypatch, a)

    async def fake_get(url):
        if "media/get" in url:
            return _StubResponse(
                {"video_url": "https://video.example/v.mp4"},
                headers={"Content-Type": "application/json"},
            )
        assert url == "https://video.example/v.mp4"
        return _StubResponse(body=b"MP4")

    monkeypatch.setattr(mp_core.client, "get", fake_get)

    resp = asyncio.run(a.call_api("get_file", file_id="V1", type="data"))

    assert resp["status"] == "ok"
    assert resp["data"]["data"] == b"MP4"


def test_get_file_platform_error_passthrough(monkeypatch):
    a = _make_adapter()
    _fake_token(monkeypatch, a)

    async def fake_get(url):
        return _StubResponse(
            {"errcode": 40007, "errmsg": "invalid media_id"},
            headers={"Content-Type": "application/json"},
        )

    monkeypatch.setattr(mp_core.client, "get", fake_get)

    resp = asyncio.run(a.call_api("get_file", file_id="bad", type="data"))

    assert resp["status"] == "failed"
    assert resp["retcode"] == 34100
    assert resp["mp_raw"]["errcode"] == 40007
