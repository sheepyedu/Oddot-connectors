# 百度网盘（官方只读 MCP）

官方只读 MCP 与指定目录 OpenAPI 检索，默认屏蔽一切上传分享删除

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://pan.baidu.com/union/doc/

## 操作步骤

![百度网盘（官方只读 MCP） 接入流程](../../GuideImages/baidu-netdisk/zh-Hans.svg)

![百度网盘（官方只读 MCP） 官方页面实机截图](../../GuideImages/baidu-netdisk/portal.png)

![奇异点实机配置界面](../../GuideImages/baidu-netdisk/ui-zh.png)

1. 准备只读目录与官方凭据 · 建议在百度网盘新建专用子目录（如 `/Oddot-ReadOnly`），避免授权整个根目录；前往百度网盘开放平台（https://pan.baidu.com/union/doc/）获取官方 MCP `access_token`，或双击指南包中的 `一键配置百度网盘官方MCP.command` 完成引导与本地清单整理（内含 `sample-baidu-netdisk.json`）。

2. 选择官方 SSE / 代理 / 目录或本地快照 · 打开「百度网盘（官方只读 MCP）」详情页：推荐点「智能粘贴」填入配置或 Token，点预设直连官方远程 SSE MCP（`https://mcp-pan.baidu.com/sse`）；也可填本机官方代理（`http://127.0.0.1:8080/mcp`）、填单个网盘子目录（如 `/Oddot-ReadOnly`）走 OpenAPI 只读列举，或自动检测/拖拽 `~/Documents/Oddot-Imports/baidu-netdisk/` 下的本地 JSON 清单。

3. 校验 9 个只读白名单工具 · 勾选下方第三方确认并点「连接并同步」。奇异点仅自动放行官方 9 个只读检索工具：`file_list`、`file_doc_list`、`file_image_list`、`file_video_list`、`file_meta`、`file_keyword_search`、`file_semantics_search`、`user_info`、`get_quota`。

4. 安全检索与写入强拦截 · 开启「用于奇异点」后可在首页安全查找文档、图片与视频元数据；凡涉及上传、新建、分享外链、移动、复制、重命名、转存或删除的工具一律被奇异点拦截并要求人工显式确认。

## 隐私与安全

- 官方只读通道：直连百度网盘官方远程 SSE MCP（`https://mcp-pan.baidu.com/sse`，非旧域名）、官方 OpenAPI 目录列举（`https://pan.baidu.com/rest/2.0/xpan/file`）、本机受限代理或本地 JSON 快照。
- 严格 9 工具只读白名单：仅 `file_list`、`file_doc_list`、`file_image_list`、`file_video_list`、`file_meta`、`file_keyword_search`、`file_semantics_search`、`user_info`、`get_quota` 自动放行；所有 `upload`、`create`、`mkdir`、`share`、`link`、`move`、`copy`、`rename`、`delete` 或未知工具均默认拒绝静默执行并强制写入确认。
- 零网盘破坏与最小权限：不会读取浏览器 Cookie 或下载敏感二进制大文件；Access Token 仅保存于本机 macOS 钥匙串且在日志和错误提示中自动脱敏。
- 文件与网络防护：本地清单拒绝软链接及超过 64 MiB 的文件；本机代理仅允许回环或私网局域网以防 SSRF。可随时断开并在百度网盘开放平台吊销令牌。
