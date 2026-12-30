# 飞猪 FlyAI

机票、酒店与景点只读比价，支持官方 CLI 快照与远程 MCP

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://open.fly.ai

## 操作步骤

![飞猪 FlyAI 接入流程](../../GuideImages/fliggy/zh-Hans.svg)

![飞猪 FlyAI 官方页面实机截图](../../GuideImages/fliggy/portal.png)

![奇异点实机配置界面](../../GuideImages/fliggy/ui-zh.png)

1. 选择官方远程 MCP 或官方 CLI 快照 · 方式 A（官方远程 MCP）：前往飞猪 FlyAI 开放平台（https://open.fly.ai）获取官方 API Key。方式 B（官方 CLI 本地快照）：双击指南包中的 `一键安装并运行飞猪FlyAI.command`，通过官方 `flyai` CLI 执行单次按需查询并输出至 `~/Documents/Oddot-Imports/fliggy/`（内含 `sample-fliggy.json`）。

2. 奇异点一键智能粘贴或自动检测快照 · 打开「飞猪 FlyAI」详情页：远程模式点「智能粘贴」粘贴整段配置或 Key，留空范围（或点「FlyAI 官方 MCP」预设）即直连 `https://flyai.open.fliggy.com/mcp`；本地快照模式打开窗口即自动检测导入目录，也可直接拖拽 JSON/JSONL 文件。

3. 验证连接并解析比价字段 · 勾选下方第三方确认并点「连接并同步」，奇异点将结构化提取机票、酒店与景点的日期、参考价、币种、退改政策与经校验的飞猪官方跳转链接。

4. 比价后跳转官方预订 · 在首页对话中对比行程与退改规则；如需下单或支付，请点击官方跳转链接在飞猪官方页面完成。

## 隐私与安全

- 官方通道说明：门户入口 `https://open.fly.ai`，远程默认直连官方 MCP（`https://flyai.open.fliggy.com/mcp`，兼容备用节点 `https://mcp.fliggy.com/mcp`），并支持官方 `flyai` CLI 本地导出快照。
- HTTP 451 / 429 熔断保护：请仅人工按需单次查询，切勿脚本高频轮询；若服务端返回 HTTP 451 或 429，奇异点会立即熔断停止且不重试，并保留此前缓存。
- 只读比价与资金门禁：任何预订、下单、锁座或支付类工具均强制归类为交易确认门禁；仅放行 `fliggy.com`、`alitrip.com`、`taobao.com`、`tmall.com` 官方 HTTPS 跳转链接。
- 凭据与文件安全：API Key 仅存本机 macOS 钥匙串；本地读取拒绝软链接与超过 64 MiB 的文件，随时可断开清理。
