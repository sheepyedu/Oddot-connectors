# 绿米 Aqara

家庭智能设备状态、场景执行、自动化与能耗查询

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2 次 · **官方入口**：https://developer.aqara.com

## 操作步骤

![绿米 Aqara 接入流程](../../GuideImages/aqara-home/zh-Hans.svg)

![奇异点实机配置界面](../../GuideImages/aqara-home/ui-zh.png)

1. 核对账号所属区域并获取 Token · 根据你的 Aqara 账号注册区域登录官方开放平台（中国节点 `https://developer.aqara.com`，其他地区节点 `https://agent.aqara.com/login`）生成个人 MCP Token，也可双击指南包中的 `一键配置绿米AqaraMCP.command` 快速打开入口。

2. 选择对应服务节点并智能粘贴 · 打开「绿米 Aqara」详情页，在「服务节点」分段控件选择与你账号一致的节点——**中国节点（`ai-echo.aqara.cn`）**直连 `https://ai-echo.aqara.cn/echo/mcp`，**其他地区节点（`agent.aqara.com`）**直连 `https://agent.aqara.com/open/mcp`——再点「智能粘贴」填入 Token（仅存本机钥匙串）。

3. 验证连接 · 勾选下方第三方确认并点「连接并同步」；若出现 401 鉴权失败，请优先核对所选服务节点是否与 Aqara 账号注册区域一致。

4. 只读查状态与强确认控家 · 首页对话查询房间设备状态、温湿度传感器读数与能耗数据自动放行；涉及开关电器、调节空调、触发家庭场景或修改自动化前，奇异点强制弹窗由你核对确认后再执行。

## 隐私与安全

- 官方双节点 MCP 通道：直连 Aqara 官方远程 MCP（中国节点 `https://ai-echo.aqara.cn/echo/mcp` 与其他地区节点 `https://agent.aqara.com/open/mcp`），强制 HTTPS 白名单且禁止重定向。
- 物理设备安全门禁：状态与能耗查询为只读操作；任何设备控制、场景执行与自动化变更均强制人工弹窗确认，建议不要将门锁或安防撤防加入可一键触发的场景。
- 凭据安全：绝不保存 Aqara 账号密码，Token 仅存本机 macOS 钥匙串；随时可断开并前往 Aqara 官方页面吊销旧 Token。
