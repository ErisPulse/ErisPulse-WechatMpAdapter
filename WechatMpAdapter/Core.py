import asyncio
import contextvars
import hashlib
import io
import logging
import os
import re
import struct
import time
import urllib.parse
import xml.etree.ElementTree as ET
from base64 import b64decode
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Union

from ErisPulse.Core import client, router
from ErisPulse.Core.Bases.adapter import BaseAdapter
from ErisPulse.Core.Bases import BotAccountConfig
from ErisPulse.Core.Event import register_event_mixin, unregister_platform_event_methods

__version__ = "4.3.7"

# 软依赖的框架最低版本（运行时检测，仅提示不强制）
MIN_FRAMEWORK_VERSION = (2, 7, 1)

# 被动回复上下文：webhook 请求中通过此透传到 call_api
_passive_reply_ctx: contextvars.ContextVar = contextvars.ContextVar(
    "mp_passive_reply", default=None
)
# 被动回复超时（微信要求 5 秒内响应）
_PASSIVE_REPLY_TIMEOUT = 4.5
# 被动回复文本最大长度（微信限制约 2048 字以内稳妥）
_PASSIVE_TEXT_MAX_LEN = 2000

from .Converter import WechatMpConverter  # noqa: E402

# 微信 API 基地址
MP_API_BASE = "https://api.weixin.qq.com/cgi-bin"

# OneBot12 标准动作名：公众号 API 无分片接口（调用时返回 retcode=10002）
UNSUPPORTED_STANDARD_ACTIONS = frozenset(
    {
        "upload_file_fragmented",
        "upload_file_fragmented_prepare",
        "upload_file_fragmented_transfer",
        "upload_file_fragmented_finish",
        "get_file_fragmented",
        "get_file_fragmented_prepare",
        "get_file_fragmented_transfer",
    }
)

# bytes 上传时按 media_type 兜底的默认文件名
_MP_DEFAULT_UPLOAD_NAMES = {"image": "image.jpeg", "voice": "voice.mp3", "video": "video.mp4"}


def _looks_like_base64(value: str) -> bool:
    """判断字符串是否具备裸 base64 特征（长字符串、合法字符集、长度为 4 的倍数）"""
    return (
        len(value) >= 256
        and len(value) % 4 == 0
        and bool(re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", value))
    )


def _detect_media_extension(file_bytes: bytes) -> Optional[str]:
    """用 filetype 库按魔数探测扩展名，未安装或无法识别时返回 None"""
    try:
        import filetype

        kind = filetype.guess(file_bytes)
        return kind.extension if kind else None
    except Exception as e:
        # filetype 不可用或探测失败时返回 None（软降级），不打印文件字节
        logging.getLogger(__name__).debug(f"媒体扩展名探测失败(返回 None): {e}")
        return None


def _forward_node_text(node: Dict) -> str:
    """提取合并转发节点 content 中全部 text 段文本（段间直接连接）"""
    data = node.get("data") or {}
    return "".join(
        str(seg.get("data", {}).get("text") or "")
        for seg in (data.get("content") or [])
        if isinstance(seg, dict) and seg.get("type") == "text"
    )


def _forward_nodes_plain(nodes, separator: str = "\n") -> str:
    """合并转发节点降级纯文本：每条「昵称: 正文」（公众号无合并转发能力）"""
    lines = []
    for node in nodes if isinstance(nodes, list) else [nodes]:
        if not isinstance(node, dict):
            continue
        data = node.get("data") or {}
        nickname = str(data.get("nickname") or "").strip()
        text = _forward_node_text(node).strip()
        if nickname and text:
            lines.append(f"{nickname}: {text}")
        elif text:
            lines.append(text)
    return separator.join(lines)


@dataclass
class WechatMpAccountConfig(BotAccountConfig):
    """微信公众号账户配置（每个账户对应一个公众号）"""

    appid: str = field(
        default="",
        metadata={
            "description": "公众号AppID",
            "required": True,
            "ui": {"widget": "text", "group": "basic", "order": 1},
        },
    )
    appsecret: str = field(
        default="",
        metadata={
            "description": "公众号AppSecret",
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 2},
        },
    )
    token: str = field(
        default="",
        metadata={
            "description": "回调验证Token（公众号后台设置的Token，必填，留空拒绝启动）",
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "callback", "order": 3},
        },
    )
    encoding_aes_key: str = field(
        default="",
        metadata={
            "description": "消息加解密密钥（安全模式/兼容模式，43位）",
            "secret": True,
            "ui": {"widget": "password", "group": "callback", "order": 4},
        },
    )
    callback_path: str = field(
        default="/mp/{account}",
        metadata={
            "description": "微信回调路径模板（{account}会被账户名替换）",
            "ui": {"widget": "text", "group": "callback", "order": 5},
        },
    )
    verified: bool = field(
        default=True,
        metadata={
            "description": "是否为认证服务号（认证号可用客服消息主动推送，未认证号只能被动回复）",
            "required": False,
            "ui": {"widget": "switch", "group": "basic", "order": 6},
        },
    )


class WechatMpEventMixin:
    """微信公众号事件扩展方法"""

    def get_openid(self) -> str:
        """获取发送者 OpenID（即 OneBot12 user_id）"""
        return self.get("user_id", "") or self.get("mp_from_user", "")

    def get_msg_type(self) -> str:
        """获取微信原始消息类型（text/image/voice/video/event 等）"""
        return self.get("mp_raw_type", "")

    def get_event(self) -> str:
        """获取事件类型（仅事件通知有效，如 subscribe/click/view 等）"""
        return self.get("mp_event", "")

    def get_content(self) -> str:
        """获取消息纯文本内容"""
        return self.get("alt_message", "") or ""

    def get_raw_xml(self) -> str:
        """获取原始 XML 数据"""
        return self.get("mp_raw", "")


register_event_mixin("mp", WechatMpEventMixin)


class WechatMpAdapter(BaseAdapter):
    """微信公众号适配器

    多账户适配器，每个账户对应一个公众号。通过被动回调（Webhook）接收用户消息，
    通过客服消息接口主动发送消息。
    """

    min_sdk_version = "2.7.1"

    AccountConfigClass = WechatMpAccountConfig

    class Send(BaseAdapter.Send):
        def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
            super().__init__(adapter, target_type, target_id, account_id)

        def Text(self, text: str):
            return self.Raw_ob12([{"type": "text", "data": {"text": text}}])

        def Image(self, file, caption: str = ""):
            return self.Raw_ob12(
                [{"type": "image", "data": {"file": file, "caption": caption}}]
            )

        def Voice(self, file):
            return self.Raw_ob12([{"type": "voice", "data": {"file": file}}])

        def Video(self, file, title: str = "", description: str = ""):
            return self.Raw_ob12(
                [
                    {
                        "type": "video",
                        "data": {
                            "file": file,
                            "title": title,
                            "description": description,
                        },
                    }
                ]
            )

        def Music(
            self,
            url: str,
            title: str = "",
            description: str = "",
            hq_url: str = "",
            thumb_media_id: str = "",
        ):
            return self.Raw_ob12(
                [
                    {
                        "type": "music",
                        "data": {
                            "url": url,
                            "hq_url": hq_url or url,
                            "title": title,
                            "description": description,
                            "thumb_media_id": thumb_media_id,
                        },
                    }
                ]
            )

        def News(self, articles: list):
            """发送图文消息

            :param articles: 图文列表，每项 {"title":..., "description":..., "url":..., "picurl":...}
            """
            return self.Raw_ob12([{"type": "news", "data": {"articles": articles}}])

        def Template(self, template_id: str, data: dict, url: str = ""):
            """发送模板消息

            :param template_id: 模板ID
            :param data: 模板数据（如 {"first": {"value": "..."}}）
            :param url: 点击跳转URL
            """
            return self.Raw_ob12(
                [
                    {
                        "type": "template",
                        "data": {
                            "template_id": template_id,
                            "data": data,
                            "url": url,
                        },
                    }
                ]
            )

        def Menu(self, head_content: str, list_: list, tail_content: str = ""):
            """发送菜单消息（客服菜单消息）

            :param head_content: 头部文本
            :param list_: 菜单项列表 [{"id":..., "content":...}]
            :param tail_content: 尾部文本
            """
            return self.Raw_ob12(
                [
                    {
                        "type": "mp_menu",
                        "data": {
                            "head_content": head_content,
                            "list": list_,
                            "tail_content": tail_content,
                        },
                    }
                ]
            )

        def Raw_ob12(self, message: list, **kwargs):
            if isinstance(message, dict):
                message = [message]

            # node 段降级为纯文本原文输出（内容不丢失）
            message = [
                {"type": "text", "data": {"text": _forward_nodes_plain(seg)}}
                if isinstance(seg, dict) and seg.get("type") == "node"
                else seg
                for seg in message
            ]

            async def _send():
                ctx = self.send_context
                account_id = ctx.get("account_id")
                target_id = ctx.get("target_id")

                segments = self._apply_modifiers(message)

                results = []
                for segment in segments:
                    seg_type = segment.get("type", "")
                    seg_data = segment.get("data", {})

                    call, fail_msg = await self._convert_ob12_to_mp(
                        seg_type, seg_data, target_id, account_id
                    )
                    if fail_msg:
                        self._reset_modifiers()
                        return self._adapter.make_error(retcode=10002, message=fail_msg)
                    if call is None:
                        continue
                    try:
                        result = await self._do_send(call, account_id)
                    except Exception as e:
                        self._adapter.logger.error(f"调用微信公众号API失败: {e}")
                        self._reset_modifiers()
                        return self._adapter.make_error(
                            retcode=33001, message=f"API调用失败: {e}"
                        )
                    results.append(result)

                self._reset_modifiers()
                if not results:
                    return self._adapter.make_error(
                        retcode=10002, message="没有可发送的消息内容"
                    )
                return results[-1]

            return asyncio.create_task(_send())

        async def _convert_ob12_to_mp(
            self, seg_type: str, seg_data: dict, touser: str, account_id: str
        ) -> tuple:
            """将单个 OneBot12 消息段转换为微信客服消息调用

            返回 (call, fail_msg)：fail_msg 非空表示发送失败；call 为 None 且
            fail_msg 为空表示跳过该段。
            """
            params: Dict[str, Any] = {"touser": touser}

            if seg_type == "text":
                params["msgtype"] = "text"
                params["text"] = {"content": seg_data.get("text", "")}
                return {
                    "endpoint": "message/custom/send",
                    "params": params,
                }, None

            if seg_type == "image":
                file_val = seg_data.get("file", "")
                media_id = await self._ensure_media_id(file_val, "image", account_id)
                if not media_id:
                    return None, "image 段 media_id 获取失败，无法发送"
                params["msgtype"] = "image"
                params["image"] = {"media_id": media_id}
                return {
                    "endpoint": "message/custom/send",
                    "params": params,
                }, None

            if seg_type in ("voice", "audio"):
                file_val = seg_data.get("file", "")
                media_id = await self._ensure_media_id(file_val, "voice", account_id)
                if not media_id:
                    return None, f"{seg_type} 段 media_id 获取失败，无法发送"
                params["msgtype"] = "voice"
                params["voice"] = {"media_id": media_id}
                return {
                    "endpoint": "message/custom/send",
                    "params": params,
                }, None

            if seg_type == "video":
                file_val = seg_data.get("file", "")
                media_id = await self._ensure_media_id(file_val, "video", account_id)
                if not media_id:
                    return None, "video 段 media_id 获取失败，无法发送"
                params["msgtype"] = "video"
                params["video"] = {
                    "media_id": media_id,
                    "title": seg_data.get("title", ""),
                    "description": seg_data.get("description", ""),
                }
                return {
                    "endpoint": "message/custom/send",
                    "params": params,
                }, None

            if seg_type == "music":
                params["msgtype"] = "music"
                params["music"] = {
                    "musicurl": seg_data.get("url", ""),
                    "hqmusicurl": seg_data.get("hq_url", seg_data.get("url", "")),
                    "title": seg_data.get("title", ""),
                    "description": seg_data.get("description", ""),
                    "thumb_media_id": seg_data.get("thumb_media_id", ""),
                }
                return {
                    "endpoint": "message/custom/send",
                    "params": params,
                }, None

            if seg_type == "news":
                params["msgtype"] = "news"
                params["news"] = {"articles": seg_data.get("articles", [])}
                return {
                    "endpoint": "message/custom/send",
                    "params": params,
                }, None

            if seg_type == "mp_news":
                params["msgtype"] = "mp_news"
                params["mp_news"] = {"media_id": seg_data.get("media_id", "")}
                return {
                    "endpoint": "message/custom/send",
                    "params": params,
                }, None

            if seg_type == "template":
                template_params: Dict[str, Any] = {
                    "touser": touser,
                    "template_id": seg_data.get("template_id", ""),
                    "data": seg_data.get("data", {}),
                }
                if seg_data.get("url"):
                    template_params["url"] = seg_data["url"]
                return {
                    "endpoint": "message/template/send",
                    "params": template_params,
                }, None

            if seg_type == "mp_menu":
                menu_params: Dict[str, Any] = {
                    "touser": touser,
                    "msgtype": "msgmenu",
                    "msgmenu": {
                        "head_content": seg_data.get("head_content", ""),
                        "list": seg_data.get("list", []),
                        "tail_content": seg_data.get("tail_content", ""),
                    },
                }
                return {
                    "endpoint": "message/custom/send",
                    "params": menu_params,
                }, None

            if seg_type == "file":
                return None, "不支持的消息类型: file（微信客服消息不支持文件）"

            # 不支持的消息段类型：跳过
            self._adapter.logger.warning(f"忽略不支持的消息段: {seg_type}")
            return None, None

        async def _do_send(self, call: Dict, account_id: str) -> Dict:
            endpoint = call["endpoint"]
            params = call["params"]
            return await self._adapter.call_api(
                endpoint=endpoint, _account_id=account_id, **params
            )

        async def _ensure_media_id(
            self, file_val: str, media_type: str, account_id: str
        ) -> str:
            """确保获得 media_id。

            - 若 file_val 已是 media_id（以 'media:' 前缀标记，或无 URL/file:/data:/裸 base64/路径特征）则直接使用
            - 否则上传文件获取 media_id
            """
            if not file_val:
                return ""

            # 显式标记的 media_id
            if isinstance(file_val, str) and file_val.startswith("media:"):
                return file_val[6:]

            # 形似 media_id 的字符串（非 URL/file:/data:/裸 base64 且非文件路径）直接使用
            if isinstance(file_val, str) and not file_val.startswith(
                ("http://", "https://", "file://", "file:", "data:")
            ):
                if not _looks_like_base64(file_val) and not any(
                    sep in file_val for sep in ("/", "\\")
                ):
                    return file_val

            # 需要上传
            media_id = await self._adapter._upload_media_for_send(
                file_val, media_type, account_id
            )
            return media_id or ""

        def _reset_modifiers(self):
            self._at_user_ids = []
            self._at_all = False
            self._reply_message_id = None

    # ==================== 适配器主类 ====================

    def __init__(self, sdk_ref=None):
        super().__init__(sdk_ref)
        self._converters: Dict[str, WechatMpConverter] = {}
        self._token_cache: Dict[str, Dict] = {}
        self._token_locks: Dict[str, asyncio.Lock] = {}
        self._running = False
        self._registered_routes: List[tuple] = []
        self._register_event_methods()
        self._check_framework_version()
        self._get_logger().info(f"WechatMpAdapter v{__version__} 已加载")

    @staticmethod
    def _parse_version(version_str: str) -> tuple:
        """解析版本号为可比较的三元组（忽略 dev/预发布后缀，如 2.8.0-dev.3 → (2, 8, 0)）"""
        parts = []
        for piece in str(version_str).split("."):
            digits = "".join(ch for ch in piece if ch.isdigit())
            parts.append(int(digits) if digits else 0)
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts[:3])

    def _check_framework_version(self):
        """软依赖检测：框架版本过低时打警告（不阻断加载）"""
        try:
            from importlib.metadata import version as _pkg_version

            raw = _pkg_version("ErisPulse")
        except Exception as e:
            # 框架版本不可读时跳过检测，不阻断加载
            self._get_logger().debug(f"框架版本检测跳过(版本不可读): {e}")
            return
        try:
            if self._parse_version(raw) < MIN_FRAMEWORK_VERSION:
                self._get_logger().warning(
                    f"当前 ErisPulse 版本 {raw} 过低：WechatMpAdapter v{__version__} 需要 >= "
                    f"{'.'.join(map(str, MIN_FRAMEWORK_VERSION))}，"
                    "部分功能可能不可用，建议升级框架"
                )
        except Exception as e:
            # 版本号解析失败跳过比较，不阻断加载
            self._get_logger().debug(f"框架版本检测跳过(解析失败): {raw!r}: {e}")

    # ==================== Api DSL（最小集） ====================

    class Api(BaseAdapter.Api):
        """微信公众号标准 API 动作实现（最小集）"""

        async def get_self_info(self) -> dict:
            account_name, account = self._adapter._resolve_account(self._account_id)
            return self._adapter.make_response(
                data={
                    "user_id": str(getattr(account, "appid", "")),
                    "user_name": f"wechatmp:{account_name}",
                    "user_displayname": f"wechatmp:{account_name}",
                    "verified": bool(getattr(account, "verified", False)),
                }
            )

        async def get_status(self) -> dict:
            ad = self._adapter
            bots = []
            for name, account in ad.accounts.items():
                bots.append({
                    "self": {"platform": ad.platform, "user_id": str(getattr(account, "appid", "")), "account_id": name},
                    "online": ad._running and name in ad._converters,
                })
            return ad.make_response(data={"good": any(b["online"] for b in bots), "bots": bots})

        async def get_version(self) -> dict:
            from . import __version__

            return self._adapter.make_response(
                data={"impl": "ErisPulse-WechatMpAdapter", "version": __version__, "onebot_version": "12"}
            )

        async def get_supported_actions(self) -> dict:
            actions = {"get_self_info", "get_status", "get_version", "get_supported_actions"}
            return self._adapter.make_response(data=sorted(actions))

    def _get_config_key(self) -> str:
        return "WechatMpAdapter"

    def _load_accounts(self) -> dict:
        from ErisPulse.Core.config import config as config_mgr
        from ErisPulse.runtime.config_schema import dict_to_dataclass

        key = "WechatMpAdapter.accounts"
        data = config_mgr.getConfig(key)

        if not data:
            old_config = config_mgr.getConfig("WechatMpAdapter")
            if old_config and "appid" in old_config:
                self._get_logger().warning("检测到旧格式配置，建议迁移到新格式")
                self._get_logger().warning(
                    "迁移方法：将现有配置移动到 WechatMpAdapter.accounts.default 下"
                )
                data = {
                    "default": {
                        "appid": old_config.get("appid", ""),
                        "appsecret": old_config.get("appsecret", ""),
                        "token": old_config.get("token", ""),
                        "encoding_aes_key": old_config.get("encoding_aes_key", ""),
                        "callback_path": old_config.get(
                            "callback_path", "/mp/{account}"
                        ),
                        "verified": True,
                        "enabled": True,
                    }
                }
                self._get_logger().warning("已临时加载旧配置为默认账户，请尽快迁移到新格式")
            else:
                self._get_logger().info("未找到配置文件，创建默认账户配置")
                data = {
                    "default": {
                        "appid": "",
                        "appsecret": "",
                        "token": "",
                        "encoding_aes_key": "",
                        "callback_path": "/mp/{account}",
                        "verified": True,
                        "enabled": True,
                    }
                }
                try:
                    config_mgr.setConfig(key, data)
                except Exception as e:
                    self._get_logger().error(f"保存默认账户配置失败: {str(e)}")

        accounts = {}
        for name, account_data in data.items():
            if not isinstance(account_data, dict):
                continue

            if "appid" not in account_data or not account_data["appid"]:
                self._get_logger().error(f"账户 {name} 缺少appid配置，已跳过")
                continue

            instance = dict_to_dataclass(WechatMpAccountConfig, account_data)
            instance.name = name

            if not instance.callback_path:
                instance.callback_path = "/mp/{account}"
            instance.callback_path = instance.callback_path.replace("{account}", name)

            accounts[name] = instance

        self._get_logger().info(f"微信公众号适配器初始化完成，共加载 {len(accounts)} 个账户")
        return accounts

    def _register_event_methods(self):
        try:
            pass
        except Exception as e:
            self.logger.warning(f"注册微信公众号事件扩展方法失败: {e}")

    # ==================== access_token 管理 ====================

    def _get_token_lock(self, account_name: str) -> asyncio.Lock:
        if account_name not in self._token_locks:
            self._token_locks[account_name] = asyncio.Lock()
        return self._token_locks[account_name]

    async def _get_access_token(self, account_name: str) -> Optional[str]:
        """获取指定账户的 access_token，自动缓存并提前刷新"""
        account = self.accounts.get(account_name)
        if not account:
            return None

        lock = self._get_token_lock(account_name)
        async with lock:
            cached = self._token_cache.get(account_name)
            now = time.time()
            # 提前 5 分钟刷新
            if cached and cached.get("expires_at", 0) - 300 > now:
                return cached.get("access_token")

            try:
                url = (
                    f"{MP_API_BASE}/token?grant_type=client_credential"
                    f"&appid={account.appid}&secret={account.appsecret}"
                )
                resp = await client.get(url)
                data = await resp.json()

                if "access_token" not in data:
                    errcode = data.get("errcode", "")
                    errmsg = data.get("errmsg", "unknown")
                    self.logger.error(
                        f"账户 {account_name} 获取access_token失败: "
                        f"[{errcode}] {errmsg}"
                    )
                    return None

                token = data["access_token"]
                expires_in = data.get("expires_in", 7200)
                self._token_cache[account_name] = {
                    "access_token": token,
                    "expires_at": now + expires_in,
                }
                self.logger.debug(
                    f"账户 {account_name} access_token 已刷新，有效期 {expires_in} 秒"
                )
                return token
            except Exception as e:
                self.logger.error(f"账户 {account_name} 获取access_token异常: {e}")
                return None

    # ==================== API 调用 ====================

    def _format_mp_response(self, raw_response: Any) -> Dict:
        """格式化微信 API 响应为标准响应"""
        if not isinstance(raw_response, dict):
            return self.make_error(
                retcode=34100,
                message=f"API 返回了意外格式: {type(raw_response)}",
                raw=raw_response,
            )

        errcode = raw_response.get("errcode", 0)
        errmsg = raw_response.get("errmsg", "")

        if errcode == 0:
            resp = self.make_response(
                status="ok",
                retcode=0,
                data=raw_response,
                message_id=str(raw_response.get("msg_id", "")),
                message="",
                raw=raw_response,
            )
        else:
            # 平台错误统一 34100，原始 errcode 保留在 mp_raw 中
            resp = self.make_error(
                retcode=34100,
                message=errmsg,
                raw=raw_response,
            )
            # message_id 始终存在
            resp["message_id"] = str(raw_response.get("msg_id", ""))

        resp["mp_raw"] = raw_response
        return resp

    async def call_api(
        self, endpoint: str, _account_id: Optional[str] = None, **params
    ):
        """调用微信 API，自动附加 access_token

        标准动作 `upload_file` 将图片/语音/视频/缩略图上传为临时素材，返回
        media_id 作为 file_id；`get_file` 经 media/get 下载字节（视频素材返回
        video_url）。分片动作返回 retcode=10002；公众号 API 真实失败透传
        retcode=34100（原始 errcode/errmsg 保留在 mp_raw）。

        :param endpoint: API 端点（如 message/custom/send）或标准动作名
        :param _account_id: 账户名
        :param params: API 参数（不含 access_token）
        :return: 标准响应字典（status / retcode / data / message_id / message）
        :raises ValueError: 无可用账户时由账户解析抛出
        """
        # 标准字段 account_id 与旧名 _account_id 双兼容（ApiDSL.Using 传标准名）
        account_id = params.pop("account_id", None) or _account_id
        account_name, account = self._resolve_account(account_id)
        echo = params.pop("echo", None)

        if endpoint == "upload_file":
            return await self._handle_upload_file(account_name, params, echo)
        if endpoint == "get_file":
            return await self._handle_get_file(account_name, params, echo)

        if endpoint in UNSUPPORTED_STANDARD_ACTIONS:
            error_resp = self.make_error(
                retcode=10002,
                message=f"微信公众号适配器不支持的标准动作: {endpoint}",
            )
            if echo:
                error_resp["echo"] = echo
            return error_resp

        # 非认证号：检查是否在被动回复上下文中
        if not account.verified and endpoint in (
            "message/custom/send",
            "message/template/send",
        ):
            passive_ctx = _passive_reply_ctx.get()
            if passive_ctx is not None:
                # 在 webhook 被动回复上下文中——拦截为被动回复
                passive_ctx["replied"] = True
                passive_ctx["params"] = params
                passive_ctx["done"].set()
                self.logger.debug(
                    f"账户 {account_name} 已截获为被动回复: "
                    f"msgtype={params.get('msgtype')}"
                )
                return {
                    "status": "ok",
                    "retcode": 0,
                    "data": {"passive_reply": True},
                    "message_id": "",
                    "message": "",
                }
            # 不在被动回复上下文中（如定时任务）→ 报错
            error_resp = self.make_error(
                retcode=10003,
                message=f"账户 {account_name} 未认证，无法使用客服消息主动推送，"
                f"请在配置中设置 verified=true（认证服务号）或改用被动回复",
                raw=None,
            )
            if echo:
                error_resp["echo"] = echo
            return error_resp

        access_token = await self._get_access_token(account_name)
        if not access_token:
            error_resp = self.make_error(
                retcode=34100,
                message=f"账户 {account_name} 无法获取access_token",
                raw=None,
            )
            if echo:
                error_resp["echo"] = echo
            return error_resp

        url = f"{MP_API_BASE}/{endpoint}?access_token={access_token}"

        try:
            self.logger.debug(f"微信公众号API请求: {endpoint}")
            resp = await client.post(url, json=params)
            raw_response = await resp.json()
            self.logger.debug(f"微信公众号API响应: {raw_response}")

            response = self._format_mp_response(raw_response)
            if echo:
                response["echo"] = echo
            return response

        except Exception as e:
            self.logger.error(f"调用微信公众号API失败: {e}")
            error_resp = self.make_error(
                retcode=33001,
                message=f"API调用失败: {e}",
                raw=None,
            )
            if echo:
                error_resp["echo"] = echo
            return error_resp

    @staticmethod
    def _infer_media_type(name: str, explicit: Optional[str]) -> Optional[str]:
        """判定临时素材类型：显式 media_type 优先，否则按扩展名推断

        :param name: 文件名
        :param explicit: 显式素材类型（image/voice/video/thumb）
        :return: image/voice/video/thumb；无法判定返回 None
        """
        if explicit:
            value = str(explicit).lower()
            return value if value in ("image", "voice", "video", "thumb") else None
        ext = os.path.splitext(str(name or ""))[1].lower()
        if ext in (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"):
            return "image"
        if ext in (".amr", ".mp3", ".wav", ".m4a", ".silk"):
            return "voice"
        if ext in (".mp4", ".mov", ".avi", ".mkv"):
            return "video"
        return None

    @staticmethod
    def _attachment_name(headers) -> str:
        """从 Content-Disposition 提取附件文件名（缺失返回空串）"""
        disposition = ""
        if headers is not None:
            disposition = headers.get("Content-Disposition", "") or ""
        match = re.search(r'filename="?([^";]+)"?', disposition)
        return match.group(1) if match else ""

    async def _handle_upload_file(
        self, account_name: str, params: Dict, echo: Optional[str]
    ) -> Dict:
        """标准 upload_file：图片/语音/视频/缩略图经 media/upload 登记临时素材

        客服消息无 file 素材类型，通用文件无法上传（返回 10002）；
        media_id 有效期 3 天。

        :param account_name: 账户名
        :param params: 动作参数（type/name/url/path/data/media_type）
        :param echo: 回显字段
        :return: 标准响应，成功时 data.file_id 为 media_id
        """
        source_type = str(params.get("type") or "")
        name = str(params.get("name") or "")
        file_val = {
            "url": params.get("url"),
            "path": params.get("path"),
            "data": params.get("data"),
        }.get(source_type)
        if source_type not in ("url", "path", "data") or not file_val:
            return self._with_echo(
                self.make_error(
                    retcode=10003,
                    message=f"upload_file 参数错误: type={source_type!r} 缺少对应来源",
                ),
                echo,
            )

        media_type = self._infer_media_type(name, params.get("media_type"))
        if not media_type:
            return self._with_echo(
                self.make_error(
                    retcode=10002,
                    message="公众号客服消息无通用文件素材类型，仅支持图片/语音/视频/缩略图",
                ),
                echo,
            )

        raw = await self._upload_media_for_send(
            file_val,
            media_type,
            account_name,
            filename=name or None,
            headers=params.get("headers"),
            return_raw=True,
        )
        if raw is None:
            return self._with_echo(
                self.make_error(retcode=34100, message="上传临时素材失败"), echo
            )
        errcode = raw.get("errcode", 0)
        if errcode not in (0, None):
            return self._with_echo(
                self.make_error(
                    retcode=34100,
                    message=raw.get("errmsg", "Unknown error"),
                    raw=raw,
                ),
                echo,
                raw=raw,
            )
        media_id = raw.get("media_id", "")
        if not media_id:
            return self._with_echo(
                self.make_error(retcode=34100, message="上传响应缺少 media_id", raw=raw),
                echo,
                raw=raw,
            )
        return self._with_echo(
            self.make_response(
                status="ok",
                retcode=0,
                data={
                    "file_id": media_id,
                    "type": raw.get("type", media_type),
                    "created_at": raw.get("created_at"),
                },
                message_id="",
                message="",
                raw=raw,
            ),
            echo,
            raw=raw,
        )

    async def _handle_get_file(
        self, account_name: str, params: Dict, echo: Optional[str]
    ) -> Dict:
        """标准 get_file：经 media/get 下载临时素材

        图片/语音返回二进制；视频返回 video_url（type=url 返回该地址，
        type=data 下载其内容）。二进制素材无法提供 URL，type=url 时返回 10004。

        :param account_name: 账户名
        :param params: 动作参数（file_id/type）
        :param echo: 回显字段
        :return: 标准响应（data.data 或 data.url）
        """
        file_id = str(params.get("file_id") or "")
        get_type = str(params.get("type") or "url").lower()
        if not file_id:
            return self._with_echo(
                self.make_error(retcode=10003, message="get_file 缺少 file_id"), echo
            )
        if get_type not in ("url", "data", "path"):
            return self._with_echo(
                self.make_error(retcode=10004, message=f"不支持的获取方式: {get_type}"),
                echo,
            )

        access_token = await self._get_access_token(account_name)
        if not access_token:
            return self._with_echo(
                self.make_error(
                    retcode=34100,
                    message=f"账户 {account_name} 无法获取access_token",
                ),
                echo,
            )

        url = (
            f"{MP_API_BASE}/media/get?access_token={access_token}"
            f"&media_id={urllib.parse.quote(file_id)}"
        )
        try:
            resp = await client.get(url)
            content_type = (
                resp.headers.get("Content-Type", "") or ""
            ).lower()
            if "json" in content_type or "text/plain" in content_type:
                raw = await resp.json()
                if raw.get("errcode"):
                    return self._with_echo(
                        self.make_error(
                            retcode=34100,
                            message=raw.get("errmsg", "Unknown error"),
                            raw=raw,
                        ),
                        echo,
                        raw=raw,
                    )
                video_url = raw.get("video_url", "")
                if not video_url:
                    return self._with_echo(
                        self.make_error(
                            retcode=34100, message="media/get 响应缺少媒体内容", raw=raw
                        ),
                        echo,
                        raw=raw,
                    )
                if get_type == "url":
                    return self._with_echo(
                        self.make_response(
                            status="ok",
                            retcode=0,
                            data={"url": video_url, "name": ""},
                            message_id="",
                            message="",
                            raw=raw,
                        ),
                        echo,
                        raw=raw,
                    )
                if get_type == "path":
                    return self._with_echo(
                        self.make_error(
                            retcode=10004,
                            message="视频素材仅支持 url/data 获取方式",
                        ),
                        echo,
                    )
                video_resp = await client.get(video_url)
                video_bytes = await video_resp.read()
                return self._with_echo(
                    self.make_response(
                        status="ok",
                        retcode=0,
                        data={"data": video_bytes, "name": ""},
                        message_id="",
                        message="",
                        raw=raw,
                    ),
                    echo,
                    raw=raw,
                )

            body = await resp.read()
            if get_type == "url":
                return self._with_echo(
                    self.make_error(
                        retcode=10004,
                        message="临时素材下载接口不返回 URL，请改用 data 获取",
                    ),
                    echo,
                )
            if get_type == "path":
                return self._with_echo(
                    self.make_error(
                        retcode=10004, message="远程临时素材不支持本地 path 获取"
                    ),
                    echo,
                )
            return self._with_echo(
                self.make_response(
                    status="ok",
                    retcode=0,
                    data={"data": body, "name": self._attachment_name(resp.headers)},
                    message_id="",
                    message="",
                    raw=None,
                ),
                echo,
            )
        except Exception as e:
            self.logger.error(f"下载临时素材失败: {e}")
            return self._with_echo(
                self.make_error(retcode=33001, message=f"下载临时素材失败: {e}"),
                echo,
            )

    def _with_echo(
        self, response: Dict, echo: Optional[str], raw: Optional[Dict] = None
    ) -> Dict:
        """为响应补充 echo 与 mp_raw（raw 为平台原始响应）"""
        if echo:
            response["echo"] = echo
        if raw is not None:
            response["mp_raw"] = raw
        return response

    async def _upload_media_for_send(
        self,
        file_val: Union[str, bytes],
        media_type: str,
        account_id: str,
        filename: Optional[str] = None,
        headers: Optional[Dict] = None,
        return_raw: bool = False,
    ) -> Union[str, Dict, None]:
        """上传临时素材

        :param file_val: URL / 本地路径 / data URI / 裸 base64 / bytes
        :param media_type: 素材类型（image/voice/video/thumb）
        :param account_id: 账户名
        :param filename: 显式文件名（缺省按 URL/路径/魔数推导）
        :param headers: 下载远程文件时附加的请求头
        :param return_raw: True 时返回平台原始 JSON 响应（含 errcode），失败返回 None
        :return: media_id；return_raw=True 时为原始 JSON 响应；失败 None
        """
        account_name, account = self._resolve_account(account_id)
        access_token = await self._get_access_token(account_name)
        if not access_token:
            return None

        # 读取文件内容
        file_bytes: Optional[bytes] = None
        if isinstance(file_val, bytes):
            file_bytes = file_val
        elif isinstance(file_val, str):
            ref = file_val
            if ref.startswith(("http://", "https://")):
                try:
                    resp = await client.get(ref, headers=headers or {})
                    file_bytes = await resp.read()
                    filename = filename or (
                        os.path.basename(ref.split("?", 1)[0].split("#", 1)[0]) or None
                    )
                except Exception as e:
                    self.logger.error(f"下载媒体文件失败: {e}")
                    return None
            else:
                if ref.startswith("file://"):
                    ref = ref[len("file://"):]
                elif ref.startswith("file:"):
                    ref = ref[len("file:"):]
                if os.path.isfile(ref):
                    try:
                        with open(ref, "rb") as f:
                            file_bytes = f.read()
                        filename = filename or (
                            ref.replace("\\", "/").rsplit("/", 1)[-1] or None
                        )
                    except Exception as e:
                        self.logger.error(f"读取本地媒体文件失败: {e}")
                        return None
                elif ref.startswith("data:"):
                    header, _, payload = ref.partition(",")
                    try:
                        if "base64" in header:
                            file_bytes = b64decode(payload)
                        else:
                            file_bytes = urllib.parse.unquote(payload).encode("utf-8")
                    except Exception as e:
                        self.logger.error(f"解码 data: URI 失败: {e}")
                        return None
                elif _looks_like_base64(ref):
                    try:
                        file_bytes = b64decode(ref, validate=True)
                    except Exception as e:
                        self.logger.error(f"解码 base64 媒体数据失败: {e}")
                        return None
                else:
                    self.logger.error(f"文件不存在或不是有效路径: {ref}")
                    return None
        else:
            return None

        if file_bytes is None:
            return None

        if not filename:
            detected_ext = _detect_media_extension(file_bytes)
            if detected_ext:
                filename = f"upload.{detected_ext}"
            else:
                filename = _MP_DEFAULT_UPLOAD_NAMES.get(
                    media_type, f"upload.{media_type}"
                )

        url = (
            f"{MP_API_BASE}/media/upload?access_token={access_token}&type={media_type}"
        )

        try:
            import aiohttp

            form = aiohttp.FormData()
            form.add_field(
                "media",
                io.BytesIO(file_bytes),
                filename=filename,
                content_type="application/octet-stream",
            )
            resp = await client.post(url, data=form)
            data = await resp.json()

            if return_raw:
                return data
            if data.get("media_id"):
                return data["media_id"]
            self.logger.error(
                f"上传媒体失败: [{data.get('errcode')}] {data.get('errmsg')}"
            )
            return None
        except Exception as e:
            self.logger.error(f"上传媒体异常: {e}")
            return None

    # ==================== 签名验证与加解密 ====================

    @staticmethod
    def _verify_signature(
        token: str, timestamp: str, nonce: str, signature: str, encrypt: str = ""
    ) -> bool:
        """验证微信回调签名

        明文/兼容模式：sha1(sort([token, timestamp, nonce]))
        安全模式：sha1(sort([token, timestamp, nonce, encrypt]))
        """
        parts = (
            sorted([token, timestamp, nonce, encrypt])
            if encrypt
            else sorted([token, timestamp, nonce])
        )
        raw = "".join(parts)
        expected = hashlib.sha1(raw.encode("utf-8")).hexdigest()
        return expected == signature

    @staticmethod
    def _decrypt_message(encoding_aes_key: str, encrypt: str) -> Optional[str]:
        """解密安全模式下的消息（AES-256-CBC）

        :param encoding_aes_key: 43位加解密密钥
        :param encrypt: Base64编码的密文
        :return: 解密后的 XML 字符串
        """
        try:
            from cryptography.hazmat.backends import default_backend
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        except ImportError:
            raise ImportError("解密消息需要 cryptography 库，请确保已安装 dependencies")

        try:
            key = b64decode(encoding_aes_key + "=")
            iv = key[:16]
            cipher_text = b64decode(encrypt)

            cipher = Cipher(
                algorithms.AES(key), modes.CBC(iv), backend=default_backend()
            )
            decryptor = cipher.decryptor()
            plain = decryptor.update(cipher_text) + decryptor.finalize()

            # 去除 PKCS#7 填充
            pad_len = plain[-1]
            content = plain[:-pad_len]

            # 内容结构：16字节随机串 + 4字节大端消息长度 + 消息体 + AppID
            msg_len = struct.unpack("!I", content[16:20])[0]
            msg = content[20 : 20 + msg_len]
            return msg.decode("utf-8")
        except Exception as e:
            raise ValueError(f"消息解密失败: {e}")

    @staticmethod
    def _extract_encrypt(xml_str: str) -> Optional[str]:
        """从加密的回调 XML 中提取 Encrypt 字段；XML 非法时返回 None"""
        try:
            root = ET.fromstring(xml_str)
            encrypt_node = root.find("Encrypt")
            if encrypt_node is not None and encrypt_node.text:
                return encrypt_node.text
        except ET.ParseError as e:
            # 非法 XML 按明文模式继续处理（软降级），不打印报文内容
            logging.getLogger(__name__).debug(f"回调 XML 解析失败(按明文模式处理): {e}")
        return None

    # ==================== Webhook 路由 ====================

    def _make_verify_handler(self, account_name: str):
        """创建 GET 验证处理器（URL 接入验证）"""

        async def verify_handler(request):
            account = self.accounts.get(account_name)
            if not account:
                try:
                    from fastapi.responses import PlainTextResponse

                    return PlainTextResponse("account not found", status_code=404)
                except Exception as e:
                    # fastapi 不可用时回落纯文本响应（软降级）
                    self.logger.debug(f"账户 {account_name} PlainTextResponse 不可用(回落纯文本): {e}")
                    return "account not found"

            signature = request.query_params.get("signature", "")
            timestamp = request.query_params.get("timestamp", "")
            nonce = request.query_params.get("nonce", "")
            echostr = request.query_params.get("echostr", "")

            if account.token and self._verify_signature(account.token, timestamp, nonce, signature):
                self.logger.info(f"账户 {account_name} 接入验证成功")
                try:
                    from fastapi.responses import PlainTextResponse

                    return PlainTextResponse(content=echostr)
                except Exception as e:
                    # fastapi 不可用时回落纯文本响应（软降级）
                    self.logger.debug(f"账户 {account_name} PlainTextResponse 不可用(回落纯文本): {e}")
                    return echostr

            self.logger.warning(f"账户 {account_name} 接入验证签名失败")
            try:
                from fastapi.responses import PlainTextResponse

                return PlainTextResponse("signature error", status_code=403)
            except Exception as e:
                # fastapi 不可用时回落纯文本响应（软降级）
                self.logger.debug(f"账户 {account_name} PlainTextResponse 不可用(回落纯文本): {e}")
                return "signature error"

        return verify_handler

    def _make_message_handler(self, account_name: str):
        """创建 POST 消息处理器（接收用户消息/事件）"""

        async def message_handler(request):
            account = self.accounts.get(account_name)
            if not account:
                return {"error": "account not found"}

            signature = request.query_params.get("signature", "")
            msg_signature = request.query_params.get("msg_signature", "")
            timestamp = request.query_params.get("timestamp", "")
            nonce = request.query_params.get("nonce", "")

            raw_body = await request.body()
            xml_str = raw_body.decode("utf-8", errors="ignore")

            # 检测是否为加密消息
            encrypt = self._extract_encrypt(xml_str)

            if encrypt:
                # 安全模式/兼容模式：需验证 msg_signature 并解密
                if not self._verify_signature(
                    account.token, timestamp, nonce, msg_signature, encrypt
                ):
                    self.logger.warning(
                        f"账户 {account_name} 消息签名验证失败(安全模式)"
                    )
                    return "success"
                if account.encoding_aes_key:
                    try:
                        xml_str = self._decrypt_message(
                            account.encoding_aes_key, encrypt
                        )
                    except Exception as e:
                        self.logger.error(f"账户 {account_name} 消息解密失败: {e}")
                        return "success"
                else:
                    self.logger.warning(
                        f"账户 {account_name} 收到加密消息但未配置encoding_aes_key"
                    )
                    return "success"
            else:
                # 明文模式：验证 signature（token 必填，空 token 在 start() 拒绝启动，运行期同样拒绝）
                if not account.token or not self._verify_signature(
                    account.token, timestamp, nonce, signature
                ):
                    self.logger.warning(
                        f"账户 {account_name} 消息签名验证失败(明文模式)"
                    )
                    return "success"

            # 转换并 emit 事件
            converter = self._get_converter(account_name)
            onebot_event = converter.convert(xml_str) if xml_str else None
            if onebot_event:
                self.logger.debug(
                    f"账户 {account_name} 收到事件: "
                    f"{onebot_event.get('type')}/{onebot_event.get('mp_raw_type')}"
                )
                try:
                    from ErisPulse.Core import adapter as adapter_mgr

                    if account.verified:
                        # 认证号：异步 emit，后续通过客服消息主动推送
                        await adapter_mgr.emit(onebot_event)
                    else:
                        # 未认证号：被动回复——emit 后等待模块回复，5 秒内返回 XML
                        passive_done = asyncio.Event()
                        passive_ctx: dict = {
                            "replied": False,
                            "params": None,
                            "done": passive_done,
                        }
                        token = _passive_reply_ctx.set(passive_ctx)
                        try:
                            await adapter_mgr.emit(onebot_event)
                            # 等待模块处理器完成（contextvar 已透传到子 Task）
                            await asyncio.wait_for(
                                passive_done.wait(),
                                timeout=_PASSIVE_REPLY_TIMEOUT,
                            )
                            if passive_ctx["replied"] and passive_ctx["params"]:
                                openid = onebot_event.get("user_id", "")
                                original_id = onebot_event.get(
                                    "mp_to_user", account.appid
                                )
                                xml = self._build_passive_reply_xml(
                                    to_user=openid,
                                    from_user=original_id,
                                    params=passive_ctx["params"],
                                )
                                try:
                                    from fastapi.responses import Response

                                    return Response(
                                        content=xml,
                                        media_type="application/xml",
                                    )
                                except Exception as e:
                                    # fastapi 不可用时回落 success 文本（软降级），被动回复 XML 不返回
                                    self.logger.debug(
                                        f"账户 {account_name} 被动回复 Response 不可用(回落 success): {e}"
                                    )
                                    return "success"
                        except asyncio.TimeoutError:
                            self.logger.warning(f"账户 {account_name} 被动回复超时")
                        finally:
                            _passive_reply_ctx.reset(token)
                except Exception as e:
                    self.logger.error(f"emit事件失败: {e}")

            # 无被动回复时返回 success
            return "success"

        return message_handler

    def _get_converter(self, account_name: str) -> WechatMpConverter:
        """获取指定账户的转换器（懒加载）"""
        if account_name not in self._converters:
            account = self.accounts.get(account_name)
            self_id = account.appid if account else ""
            self._converters[account_name] = WechatMpConverter(self_id)
        return self._converters[account_name]

    @staticmethod
    def _build_passive_reply_xml(to_user: str, from_user: str, params: dict) -> str:
        """将客服消息 params 转为被动回复 XML"""
        timestamp = int(time.time())
        msgtype = params.get("msgtype", "text")

        if msgtype == "text":
            content = params.get("text", {}).get("content", "")
            if len(content) > _PASSIVE_TEXT_MAX_LEN:
                content = content[:_PASSIVE_TEXT_MAX_LEN] + "\n\n...（内容已截断）"
            return f"""<xml>
<ToUserName><![CDATA[{to_user}]]></ToUserName>
<FromUserName><![CDATA[{from_user}]]></FromUserName>
<CreateTime>{timestamp}</CreateTime>
<MsgType><![CDATA[text]]></MsgType>
<Content><![CDATA[{content}]]></Content>
</xml>"""

        if msgtype == "image":
            media_id = params.get("image", {}).get("media_id", "")
            return f"""<xml>
<ToUserName><![CDATA[{to_user}]]></ToUserName>
<FromUserName><![CDATA[{from_user}]]></FromUserName>
<CreateTime>{timestamp}</CreateTime>
<MsgType><![CDATA[image]]></MsgType>
<Image><MediaId><![CDATA[{media_id}]]></MediaId></Image>
</xml>"""

        if msgtype == "voice":
            media_id = params.get("voice", {}).get("media_id", "")
            return f"""<xml>
<ToUserName><![CDATA[{to_user}]]></ToUserName>
<FromUserName><![CDATA[{from_user}]]></FromUserName>
<CreateTime>{timestamp}</CreateTime>
<MsgType><![CDATA[voice]]></MsgType>
<Voice><MediaId><![CDATA[{media_id}]]></MediaId></Voice>
</xml>"""

        if msgtype == "video":
            video = params.get("video", {})
            return f"""<xml>
<ToUserName><![CDATA[{to_user}]]></ToUserName>
<FromUserName><![CDATA[{from_user}]]></FromUserName>
<CreateTime>{timestamp}</CreateTime>
<MsgType><![CDATA[video]]></MsgType>
<Video>
<Title><![CDATA[{video.get("title", "")}]]></Title>
<Description><![CDATA[{video.get("description", "")}]]></Description>
<MediaId><![CDATA[{video.get("media_id", "")}]]></MediaId>
</Video>
</xml>"""

        if msgtype == "music":
            music = params.get("music", {})
            return f"""<xml>
<ToUserName><![CDATA[{to_user}]]></ToUserName>
<FromUserName><![CDATA[{from_user}]]></FromUserName>
<CreateTime>{timestamp}</CreateTime>
<MsgType><![CDATA[music]]></MsgType>
<Music>
<Title><![CDATA[{music.get("title", "")}]]></Title>
<Description><![CDATA[{music.get("description", "")}]]></Description>
<MusicUrl><![CDATA[{music.get("musicurl", "")}]]></MusicUrl>
<HQMusicUrl><![CDATA[{music.get("hqmusicurl", music.get("musicurl", ""))}]]></HQMusicUrl>
</Music>
</xml>"""

        # 兜底：纯文本提示
        return f"""<xml>
<ToUserName><![CDATA[{to_user}]]></ToUserName>
<FromUserName><![CDATA[{from_user}]]></FromUserName>
<CreateTime>{timestamp}</CreateTime>
<MsgType><![CDATA[text]]></MsgType>
<Content><![CDATA[[不支持的回复类型: {msgtype}]]]></Content>
</xml>"""

    async def register_routes(self):
        """为每个已启用账户注册微信回调路由"""
        enabled = self.enabled_accounts
        if not enabled:
            self.logger.warning("没有配置任何启用的账户，将不会注册回调路由")
            return

        for account_name, account in enabled.items():
            # 统一使用适配器名作为命名空间前缀，路径取账户级部分
            module_id = self._get_config_key()
            path = account.callback_path or f"/{account_name}"

            # GET 接入验证 + POST 接收消息（同一路径，不同方法）
            verify_handler = self._make_verify_handler(account_name)
            message_handler = self._make_message_handler(account_name)
            try:
                router.register_http_route(
                    module_id, path, verify_handler, methods=["GET"]
                )
                router.register_http_route(
                    module_id, path, message_handler, methods=["POST"]
                )
            except Exception as e:
                self.logger.error(
                    f"注册账户 {account_name} 回调路由 {path} 失败: {str(e)}"
                )
                continue
            self._registered_routes.append((module_id, path))

            self.logger.info(
                f"已注册账户 {account_name} 的回调路由: {path} (GET验证 + POST消息)"
            )

    # ==================== 生命周期 ====================

    async def start(self):
        """启动适配器：校验账户配置并注册回调路由

        :raises ValueError: 任一启用账户 token 为空（配置项
            ``WechatMpAdapter.accounts.<name>.token``）时拒绝启动
        """
        for account_name, account in self.enabled_accounts.items():
            if not account.token:
                raise ValueError(
                    f"账户 {account_name} 未配置回调验证 Token"
                    f"（WechatMpAdapter.accounts.{account_name}.token），"
                    f"拒绝启动；请设置非空 token"
                )

        self._running = True

        await self.register_routes()

        for account_name, account in self.enabled_accounts.items():
            try:
                await self.emit_meta(
                    "connect",
                    account.appid,
                    user_name=account.appid,
                    nickname=f"公众号:{account_name}",
                )
                self.logger.info(f"账户 {account_name} (appid: {account.appid}) 已启动")
            except Exception as e:
                self.logger.warning(f"账户 {account_name} emit connect 失败: {e}")

        self.logger.info(
            f"微信公众号适配器启动完成，共 {len(self.enabled_accounts)} 个账户"
        )

    async def shutdown(self):
        """关闭适配器：注销回调路由、下线各账户（清理失败 debug 留痕不阻塞）"""
        self._running = False

        for module_id, path in self._registered_routes:
            try:
                router.unregister_http_route(module_id, path)
            except Exception as e:
                # 关闭期路由注销属 best-effort 清理
                self.logger.debug(f"注销路由 {path} 失败(忽略): {e}")
        self._registered_routes.clear()

        for account_name, account in self.enabled_accounts.items():
            try:
                await self.emit_meta("disconnect", account.appid)
            except Exception as e:
                # 关闭期 disconnect meta 事件发送失败不阻塞清理
                self.logger.debug(f"账户 {account_name} 关闭时发送 disconnect meta 失败(忽略): {e}")

        try:
            unregister_platform_event_methods("mp")
        except Exception as e:
            # 平台事件方法注销属 best-effort 清理，失败不阻塞关闭
            self.logger.debug(f"平台事件方法注销失败(忽略): {e}")

        self.logger.info("微信公众号适配器已关闭")
