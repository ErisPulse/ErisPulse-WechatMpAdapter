# 更新日志

所有版本更新遵循 [语义化版本控制](https://semver.org/lang/zh-CN/) 规范。同一版本内多次修改更新既有条目为最终形态，不追加过程记录。

---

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
