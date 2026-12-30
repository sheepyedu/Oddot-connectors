# 腾讯会议官方 MCP

官方本地/远程 MCP 与会议纪要快照，预约变更强制确认

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://meeting.tencent.com/ai-skill/

## 操作步骤

![腾讯会议官方 MCP 接入流程](../../GuideImages/tencent-meeting-mcp/zh-Hans.svg)

![腾讯会议官方 MCP 官方页面实机截图](../../GuideImages/tencent-meeting-mcp/portal.png)

![奇异点实机配置界面](../../GuideImages/tencent-meeting-mcp/ui-zh.png)

1. 获取腾讯会议官方 MCP 凭据或本地快照 · 前往腾讯会议 AI Skill 官方平台（https://meeting.tencent.com/ai-skill/）生成个人/企业 MCP Token（请求头 `X-Tencent-Meeting-Token`，也兼容 `Bearer`），或双击指南包中的 `一键配置腾讯会议官方MCP.command` 检测本机官方代理 / 整理会议 JSON/JSONL 快照到 `~/Documents/Oddot-Imports/tencent-meeting-mcp/`（内含 `sample-tencent-meeting-mcp.json` 预览样例）。

2. 奇异点一键智能粘贴或选择本地模式 · 打开「腾讯会议官方 MCP」详情页：远程直连推荐点「智能粘贴」直接粘贴整段 `mcpServers` JSON 或 `curl` 命令（自动提取 Token 与端点，默认直连 `https://mcp.meeting.tencent.com/mcp`，支持切换 `wemeet-open/v1` 预设）；本地代理点预设填入 `http://127.0.0.1:8080/mcp`；离线快照打开窗口即自动检测导入目录，也可直接拖拽文件。

3. 验证工具目录与风险分级 · 勾选下方第三方确认并点「连接并同步」。奇异点将会议日程、录制与纪要查询识别为只读工具，并将预约、创建、排期、修改、取消、邀请、结束或删除会议严格标为写入确认门禁。

4. 与内置本地录屏互补 · 本连接器与内置本地「腾讯会议」互补：快照按「会议 ID + 子场次 ID / 开始时间」区分周期会议，保留主持人角色与纪要访问权限标记；首页查询日程与纪要自动放行，任何会议预约或变更均强制弹窗由你确认。

## 隐私与安全

- 官方通道说明：支持腾讯会议官方远程 MCP（`https://mcp.meeting.tencent.com/mcp` 及 `wemeet-open/v1`，鉴权头 `X-Tencent-Meeting-Token` 或 Bearer）、本机官方代理及官方导出的本地会议快照，不破解客户端、不绕过企业权限。
- 写操作强确认门禁：所有 `book`、`create`、`schedule`、`modify`、`update`、`cancel`、`delete`、`end`、`invite`、`reschedule` 类变更工具均强制分类为高风险写入操作，未经人工明确点击确认绝不执行。
- 凭据与敏感字段保护：Token 仅保存在本机 macOS 钥匙串；快照解析自动忽略会议密码/入会口令，拒绝软链接与超限文件；本地代理严格拦截公网非可信地址与云元数据 IP。
- 权限与断开：企业会议纪要与录制访问遵循组织及主持人授权策略；可随时在详情页暂停或点「断开」清除本机凭证与缓存，并在 `meeting.tencent.com/ai-skill/` 吊销旧 Token。
