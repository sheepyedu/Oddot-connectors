# 知乎 MCP 与公开收藏夹

官方统一 MCP 检索、公开收藏夹分页核验与本地快照导入

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://developer.zhihu.com/profile

## 操作步骤

![知乎 MCP 与公开收藏夹 接入流程](../../GuideImages/zhihu-mcp/zh-Hans.svg)

![知乎 MCP 与公开收藏夹 官方页面实机截图](../../GuideImages/zhihu-mcp/portal.png)

![奇异点实机配置界面](../../GuideImages/zhihu-mcp/ui-zh.png)

1. 获取知乎官方 MCP Token 或准备收藏快照 · 前往知乎开发者中心（https://developer.zhihu.com/profile）申请并复制官方远程 MCP Bearer Token；也可双击指南包中的 `一键准备知乎MCP与收藏夹.command` 整理公开收藏夹/回答 JSON/JSONL 到 `~/Documents/Oddot-Imports/zhihu-mcp/`（内含 `sample-zhihu-mcp.json`）。注：本连接器提供完整官方远程 SSE MCP、公开收藏夹分页核验与本地快照，区别于轻量 REST 版「知乎开放平台（`zhihu-open`）」。

2. 奇异点智能粘贴或选择模式 · 打开「知乎 MCP 与公开收藏夹」详情页：远程 MCP 模式直接点「智能粘贴」粘贴整段配置或 Bearer Token，范围留空即通过 Legacy SSE + Bearer 直连 `https://developer.zhihu.com/api/mcp/global_search/v1/sse`；公开收藏夹模式在范围栏填 `collections` 或 `collection:收藏夹ID`；本地快照打开面板即自动检测导入目录，也支持直接拖拽文件。

3. 连接并核验分页完整性 · 勾选下方第三方确认并点「连接并同步」。公开收藏夹模式会自动比对接口声明总数与实际拉取条数，若分页截断会保留已拉取条目并清晰标注分页未完整提示。

4. 首页只读检索 · 开启「用于奇异点」后可在首页通过官方知乎 MCP 只读检索全站问答、文章与已同步的公开收藏内容；任何发帖、评论、点赞或关注类写工具均强制人工确认。

## 隐私与安全

- 官方通道与定位区分：使用知乎官方远程 Legacy SSE MCP（`https://developer.zhihu.com/api/mcp/global_search/v1/sse`，Bearer 鉴权）、知乎开放平台公开收藏夹只读接口（`https://openapi.zhihu.com`）与本地快照导入；若只需轻量 REST 热榜与搜索，可选用「知乎开放平台（`zhihu-open`）」。
- 私密收藏夹边界：未显式授权的私密收藏夹默认不在公开接口返回范围，奇异点绝不模拟登录、不提取 Cookie、不绕过验证码或反爬墙。
- 凭据与分页安全：Bearer Token 仅存本机 macOS 钥匙串；分页 `next` 链接严格校验官方 HTTPS 域名白名单并禁止重定向；本地文件拒绝软链接与超过 64 MiB 的文件。
- 配额与断开：频次与接口权限以 `developer.zhihu.com` 官方条款为准；可随时在详情页暂停或点「断开」清除本机凭证与缓存。
