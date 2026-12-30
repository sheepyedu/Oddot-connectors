# RollingGo 酒店

全球酒店实时查价、房型政策与筛选标签

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2 次 · **官方入口**：https://rollinggo.store/apply

## 操作步骤

![RollingGo 酒店 接入流程](../../GuideImages/rollinggo-hotel/zh-Hans.svg)

![RollingGo 酒店 官方页面实机截图](../../GuideImages/rollinggo-hotel/portal.png)

![奇异点实机配置界面](../../GuideImages/rollinggo-hotel/ui-zh.png)

1. 申请 RollingGo 免费 API Key · 前往 RollingGo 官方申请页（https://rollinggo.store/apply）注册并领取免费 API Key，也可双击指南包中的 `一键配置RollingGo酒店MCP.command` 快速打开申请页。

2. 选择服务节点并智能粘贴 · 打开「RollingGo 酒店」详情页，在上方分段控件选择服务节点——中国大陆节点（`https://mcp.rollinggo.cn/mcp`）或其他地区节点（`https://mcp.rollinggo.ai/mcp`），然后点「智能粘贴」粘贴整段配置或 API Key（仅存本机钥匙串）。

3. 验证连接 · 勾选下方第三方确认并点「连接并同步」，校验官方远程 MCP 连通性与酒店搜索工具目录。

4. 实时查价与确认预订 · 在首页对话中实时查询全球酒店价格、房型退改政策与设施标签（只读自动放行）；任何预订锁价或下单前均强制弹窗由你确认，付款需跳转支付宝完成。

## 隐私与安全

- 官方远程 MCP 通道：通过 https://rollinggo.store/apply 申请免费密钥，支持 `mcp.rollinggo.cn` 与 `mcp.rollinggo.ai` 两个官方 HTTPS 节点一键切换，禁止重定向。
- 预订资金门禁：酒店查价、房型政策与标签筛选为只读操作；任何预订或支付动作前均须经你显式弹窗确认，付款跳转支付宝完成，奇异点绝不自动扣款。
- 凭据安全：API Key 仅保存在本机 macOS 钥匙串；随时可在详情页暂停或点「断开」清除本机密钥，并在官方平台重置 Key。
