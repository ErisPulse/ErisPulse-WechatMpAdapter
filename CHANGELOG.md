# 更新日志

所有版本更新遵循 [语义化版本控制](https://semver.org/lang/zh-CN/) 规范。同一版本内多次修改更新既有条目为最终形态，不追加过程记录。

---

## [4.3.6] - 2026-12-11

- 声明 `min_sdk_version = "2.7.1"`：ErisPulse 低于该版本时加载期报错并跳过本适配器。
- 清除静默吞异常：媒体扩展名探测、框架版本检测、回调 XML 解析、fastapi 响应回落、关闭期路由注销/disconnect 事件/事件方法注销等路径分级留痕（带账户上下文，不打印报文与文件字节），坏 XML 与探测失败软降级（行为不变）。

## [4.3.5] - 2026/12/11

### 变更

- 回调验证 `token` 改为必填：启用账户留空时 `start()` 抛出 `ValueError`（指明 `WechatMpAdapter.accounts.<name>.token`），不再静默跳过明文模式签名校验；运行期空 token 的明文消息与 GET 接入验证同样拒绝。

### 迁移说明

- 旧配置中 `token` 留空的账户升级后将拒绝启动：请在 `config.toml` 的 `[WechatMpAdapter.accounts.<name>]` 下设置与公众号后台一致的非空 `token`（首次运行自动生成的默认账户模板 `token = ""` 也需显式填写）。

## [4.3.4] - 2026/12/11

### 变更

- `upload_file` 支持图片/语音/视频/缩略图临时素材（`media/upload`，返回 `media_id` 作为 `file_id`）；`get_file` 经 `media/get` 下载字节或视频 `video_url`。分片动作与通用文件仍返回 `10002`。

## [4.3.3] - 2026/12/11

### 变更

- `call_api` 对 `upload_file` / `get_file` 及分片传输动作返回 `retcode=10002`（公众号 API 无对应资源登记与分片接口）；平台 errcode 失败仍透传 `34100` 并保留 `mp_raw`。

## [4.3.2] - 2026/11/10

### 变更

- 基线协议标准化对齐。

### 修复

- audio 段支持、修饰器消费与媒体引用识别。

## [4.3.1] - 2026/11/05

### 新增

- 合并转发 node 段纯文本降级。

> 更早历史见 git 提交记录与 GitHub Releases。
