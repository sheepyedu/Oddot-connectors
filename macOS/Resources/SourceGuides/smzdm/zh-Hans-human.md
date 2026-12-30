# 什么值得买 · 海纳比价

海纳官方 MCP/REST 比价检索与本地关注好价清单导入

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2 次 · **官方入口**：https://ai.zhidemai.com/skills

## 操作步骤

![什么值得买 · 海纳比价 接入流程](../../GuideImages/smzdm/zh-Hans.svg)

![什么值得买 · 海纳比价 官方页面实机截图](../../GuideImages/smzdm/portal.png)

![奇异点实机配置界面](../../GuideImages/smzdm/ui-zh.png)

1. 获取海纳官方 API Key 或准备本地好价清单 · 前往什么值得买海纳 Skills 平台（https://ai.zhidemai.com/skills）申请官方 `x-api-key`；暂未申请密钥时，也可双击指南包中的 `一键配置什么值得买海纳或导入清单.command` 将本地关注的 JSON/CSV 好价清单放入 `~/Documents/Oddot-Imports/smzdm/`（内含 `sample-smzdm.json`）。

2. 奇异点一键智能粘贴或自动检测目录 · 打开「什么值得买 · 海纳比价」详情页：官方 MCP 模式点「智能粘贴」粘贴整段配置、`curl` 或 `x-api-key`，留空范围即直连官方 Streamable HTTP MCP（`https://gw-openapi.zhidemai.com/ai-mcp/streamable/mcp`，自动附带 `x-api-key` 请求头）；本地模式打开窗口自动检测导入目录，也可直接拖拽文件。

3. 验证连接并加载比价工具 · 勾选下方第三方确认并点「连接并同步」，奇异点将校验官方 MCP 工具列表或离线解析关注商品，并分开保留标价、优惠券门槛与预估到手价。

4. 首页只读比价 · 开启「用于奇异点」后可在首页对话按关键词检索历史好价、核对满减/券额门槛与有效期，下单请自行点击官方跳转链接在对应商城核对结算价。

## 隐私与安全

- 官方通道说明：支持什么值得买海纳官方 Streamable HTTP MCP（`https://gw-openapi.zhidemai.com/ai-mcp/streamable/mcp`，`x-api-key` 鉴权）与本地个人好价清单离线导入，绝不抓取受反爬限制的网页或绕过登录校验。
- 价格透明与只读边界：严格只读比价、绝不代下单或自动领券；标价、优惠券使用条件与预估到手价严格分列展示，实际成交价以对应商城结算页为准。
- 凭据与文件安全：`x-api-key` 仅保存在本机 macOS 钥匙串，云端仅允许官方 HTTPS 白名单且禁止重定向；本地清单拒绝软链接与超过 64 MiB 的文件，随时可断开清理。
