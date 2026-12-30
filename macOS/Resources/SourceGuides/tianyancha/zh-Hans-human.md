# 天眼查

企业关系图谱、股权穿透、实控人与合规尽调

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2 次 · **官方入口**：https://open.tianyancha.com

## 操作步骤

![天眼查 接入流程](../../GuideImages/tianyancha/zh-Hans.svg)

![天眼查 官方页面实机截图](../../GuideImages/tianyancha/portal.png)

![奇异点实机配置界面](../../GuideImages/tianyancha/ui-zh.png)

1. 在天眼查开放平台获取凭证 · 登录天眼查开放平台（https://open.tianyancha.com）获取 OAuth Bearer Token 或静态 API Key，也可双击指南包中的 `一键配置天眼查MCP.command` 快速打开入口。

2. 选择 `/mcp` 或 `/v1` 预设并智能粘贴 · 打开「天眼查」详情页：使用 OAuth Bearer 时留空范围（或点 `OAuth (/mcp)` 预设，直连 `https://mcp.tianyancha.com/mcp`）；使用静态 API Key 时点 `API Key (/v1)` 预设（直连 `https://mcp.tianyancha.com/v1`）；然后点「智能粘贴」自动填入凭证（仅存本机钥匙串）。

3. 验证连接 · 勾选下方第三方确认并点「连接并同步」，检测连通性与企业图谱及尽调工具目录。

4. 首页股权穿透与尽调 · 在首页对话中输入企业全称或统一社会信用代码，实时查询工商概况、多层股权穿透、实控人/受益所有人、司法风险与合规线索。

## 隐私与安全

- 官方远程 MCP 通道：直连天眼查官方端点（OAuth Bearer 模式 `https://mcp.tianyancha.com/mcp` 或静态 API Key 模式 `https://mcp.tianyancha.com/v1`），强制 HTTPS 白名单与禁重定向。
- 纯只读与配额说明：不支持写入或修改平台数据；可用接口范围与调用额度以天眼查账号套餐及开放平台统计为准。
- 凭据安全：凭证仅保存于本机 macOS 钥匙串，查询仅发送你在对话中明确指定的目标企业；随时可断开并在 https://open.tianyancha.com 重置 Token。
