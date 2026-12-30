# 航班管家 DAST

实时航班动态、延误预测、准点率与机场气象只读查询

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2 次 · **官方入口**：https://dast.133.cn

## 操作步骤

![航班管家 DAST 接入流程](../../GuideImages/flight-master/zh-Hans.svg)

![航班管家 DAST 官方页面实机截图](../../GuideImages/flight-master/portal.png)

![奇异点实机配置界面](../../GuideImages/flight-master/ui-zh.png)

1. 在 DAST 控制台获取官方 API Key · 前往航班管家 DAST 开放平台控制台（https://dast.133.cn）申请并复制官方 API Key；如需本机代理或本地航班快照，也可双击指南包中的 `一键启动航班管家DAST-MCP.command` 完成探测或导入目录准备（内含 `sample-flight-master.json`）。

2. 奇异点一键智能粘贴直连官方 MCP · 打开「航班管家 DAST」详情页：推荐点「智能粘贴」粘贴整段配置或 Key，范围留空（或点「官方 DAST MCP」预设）即通过 Streamable HTTP MCP 直连 `https://fly.huoli.com/mcp/dast_mcp`；本机代理模式点预设填 `http://127.0.0.1:8080/mcp`；离线快照打开窗口自动检测 `~/Documents/Oddot-Imports/flight-master/` 或直接拖拽 JSON 文件。

3. 验证连接与工具目录 · 勾选下方第三方确认并点「连接并同步」，校验服务连通性并加载只读航班动态、延误预测与机场气象工具。

4. 首页查询航班动态与延误预测 · 在首页对话按航班号或起降机场查询实时动态、登机口、历史准点率、机场天气与延误预测（每条预测均强制附带观测时间戳与数据来源标识）。

## 隐私与安全

- 官方通道说明：控制台入口为 `https://dast.133.cn`，默认直连航班管家官方 Streamable HTTP MCP（`https://fly.huoli.com/mcp/dast_mcp`）；同时支持本机官方 `aviation-data-mcp` 代理（仅限回环/局域网防 SSRF）与离线 JSON 快照。
- 严格只读与预测溯源：仅提供只读航班信息查询，不支持订票、值机或改签（任何预订类工具均被强锁为交易确认门禁）；所有延误预测附带时间戳与来源，请以航司与机场实时广播为准。
- 凭据与文件安全：DAST API Key 仅存本机 macOS 钥匙串，不写入日志；本地快照拒绝软链接及超过 64 MiB 的文件。随时可断开并在 `dast.133.cn` 重置密钥。
