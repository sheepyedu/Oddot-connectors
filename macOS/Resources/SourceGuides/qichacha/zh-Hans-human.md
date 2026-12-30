# 企查查

企业工商档案、司法风险、知识产权与董监高查询

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2 次 · **官方入口**：https://agent.qcc.com

## 操作步骤

![企查查 接入流程](../../GuideImages/qichacha/zh-Hans.svg)

![企查查 官方页面实机截图](../../GuideImages/qichacha/portal.png)

![奇异点实机配置界面](../../GuideImages/qichacha/ui-zh.png)

1. 在企查查智能体平台获取 Token · 登录企查查官方 MCP 平台（https://agent.qcc.com）获取个人/企业 Token（个人账号即可使用 5 大基础库，覆盖工商、风险司法、经营、知产与董监高），也可双击指南包中的 `一键配置企查查MCP.command` 快速打开入口。

2. 奇异点选子端点并智能粘贴 · 打开「企查查」详情页：默认直连企业工商端点 `https://agent.qcc.com/mcp/company/stream`，也可点下方预设按钮一键切换 `/mcp/risk/stream`（风险司法）、`/mcp/ipr/stream`（知识产权）或 `/mcp/operation/stream`（经营信息），再点「智能粘贴」自动提取 Bearer Token（仅存钥匙串）。

3. 验证连接 · 勾选下方第三方确认并点「连接并同步」，校验所选子端点的官方只读工具目录。

4. 首页企业尽调 · 在首页对话中输入公司全称、简称或高管姓名，实时检索工商登记、司法涉诉与失信风险、商标专利、经营动态及董监高任职信息。

## 隐私与安全

- 官方远程 MCP 通道：直连 `https://agent.qcc.com` 官方子端点（`/mcp/company/stream`、`/mcp/risk/stream`、`/mcp/ipr/stream`、`/mcp/operation/stream`），HTTPS 白名单校验且禁止重定向。
- 个人权限与额度：个人账号默认可用 5 大基础库只读查询；更高阶档案与调用配额以企查查官方控制台账号权益为准。
- 纯只读与凭据保护：不修改平台记录，仅发送对话中明确指定的查询对象；Token 仅存 macOS 钥匙串，随时可断开并在 https://agent.qcc.com 重置或吊销。
