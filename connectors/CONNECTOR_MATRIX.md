# Oddot 全量连接器总清单与实现方式矩阵（113 个连接器）

> 本文档完整记录 Oddot 全部 **113 个连接器**（21 个核心内置 + 1 个可选微信包 + 7 个原生扩展来源 + 84 个市场可下载连接器）的实现方式分类、官方 vs 社区双版本对照、GitHub 标杆与上游状态共识、一键辅助脚本、实机图文截图覆盖、操作点击数优化以及多智能体审计结果。

## 总览与分类统计

| 维度 | 数量 | 说明 |
| --- | ---: | --- |
| **核心内置连接器（含可选 `wechat`）** | **22** | 21 个核心内置（Codex 20 项 / DeepSeek 17 项）+ 1 个独立签名 `wechat` 包，100% 保持旧配置/钥匙串/SQLite 向后兼容 |
| **原生扩展来源 (`ExtraSource.native`)** | **7** | `wecom`、`weread`、`dida365`、`tencent-docs`、`apple-reminders`、`apple-notes`、`apple-weather` |
| **市场可下载连接器 (`ExtraSource.downloads`)** | **84** | 既有 40 个全面升级 + 新增 44 个全量补齐，覆盖调研清单全部 63 款国内应用 |
| **总计** | **113** | 双版本清单：`editions/codex.json` 含 20 内置 + 89 扩展；`editions/deepseek.json` 含 17 内置 + 87 扩展 |

### 按实现方式与信任层级区分（91 项扩展来源）

- **官方通道（51 项：7 原生 + 44 市场）**：直连服务商官方 API / 官方远程 Streamable HTTP MCP / 官方 Legacy SSE MCP / 官方 CLI 导出 / macOS 系统原生 API（EventKit / JXA）。
- **纯本地离线（28 项）**：零联网、零账号登录、零平台风控；离线解析用户自主导出的账单、发票、订单、行程单、小票、运单、GPX 与笔记，全面脱敏手机号、核销码、取件码、车牌、票号与 GPS 坐标。
- **社区 / 自托管（12 项）**：基于开源社区自托管服务（Home Assistant、ezBookkeeping、Mirobody、OpenList WebDAV、FinanceMCP/AKShare）或社区/第三方导出桥接（WeFlow、qq-music-cli、12306-mcp、douban-sync-skill、xiaohongshu-mcp、ai-news-mcp、bilibili/toy），并在 UI 与指南中以橙色「社区第三方」徽标与风险声明明确标识。

### 官方版 vs 社区/增强版 双版本对照（9 组）

| 场景 | 官方版 / 基础版 | 伴生增强版 / 社区版 | 区别与协同方式 |
| --- | --- | --- | --- |
| 飞书 | `feishu`（内置 IM 会话） | `feishu-workspace`（市场官方） | 分别负责 IM 消息与日历/文档/任务，独立存储互不冲突 |
| 腾讯会议 | `tencent-meeting`（内置本地录制） | `tencent-meeting-mcp`（市场官方） | 本地录屏转写 + 官方远程 MCP 日程/纪要查询，预约变更强确认 |
| QQ 音乐 | `qq-music`（官方技能 `a.y.qq.com`） | `qq-music-community`（社区 `qq-music-cli`） | 官方只提供听歌统计与推荐；社区版支持个人完整歌单离线只读导入 |
| 12306 铁路 | `rail-12306`（匿名零登录查余票与票价） | `rail-12306-trips`（邮件/电子客票 + `12306-mcp`） | 查余票零账号风险 + 个人购票/退改行程离线解析 |
| 携程 | `ctrip-wendao`（官方携程问道攻略/机酒检索） | `ctrip-trips`（个人确认单离线归档） | 公开只读行程检索 + 私人机酒确认单本地退改合并 |
| 知乎 | `zhihu-open`（轻量开放平台 REST 热榜/检索） | `zhihu-mcp`（官方 SSE MCP + 公开收藏夹核验） | 轻量热榜检索 vs 完整 MCP 与收藏夹分页核验 |
| B 站 | `bilibili-shelf`（`BiliShelf` 收藏夹备份） | `bilibili-community`（分享链接分P时间戳 + `bilibili/toy`） | 收藏夹批量导出 vs 随手分享观看清单与创作者导出 |
| 豆瓣 / 小红书 / 京东 | `social-snapshots`（综合旧档案归档） | `douban-community` / `xiaohongshu-community` / `jd-orders` | 综合快照 vs 专属深度解析（14-sheet XLSX、拆单保修、剪贴板分享、可选社区 MCP 写锁） |
| 微信 | `wechat`（DeepSeek 版独立签名安装包） | `wechat-export`（WeFlow / ChatLab v0.0.2 / 本地桥接） | 两种独立合规形态，清晰区分标题徽标，互不覆盖 |

### 双主题 UI 图标实机对照

![青摺主题 Aizuri 图标](../macOS/Resources/GuideImages/theme-aizuri-icons.png)

![流光主题 Flow 图标](../macOS/Resources/GuideImages/theme-flow-icons.png)

---

## 一、核心内置连接器（21 核心 + 1 可选微信包）

| # | ID | 名称 | 信任分级 | 实现方式 | 预计点击 | 二阶段真实加固与向后兼容要点 |
| ---: | --- | --- | --- | --- | --- | --- |
| 1 | `gmail` | Gmail | 官方通道 | 官方 Google API / App Password IMAP | 4 次（应用专用密码） | 单封 404 跳过、OAuth 7 天测试态提示 |
| 2 | `notion` | Notion | 官方通道 | 官方 Notion API (`2026-03-11`, `markdown_version=v2`) | 4 次 | 空 `last_edited_by` 防护、单页 403/404 跳过 |
| 3 | `github` | GitHub | 官方通道 | 官方 REST/GraphQL API / `gh` CLI | 5 次 | `/usr/local/bin/gh`、`Retry-After`、细粒度 PAT Discussions 回退 |
| 4 | `calendar` | 日历 (Calendar) | 官方通道 | macOS 原生 EventKit | 5 次 | 多日历选择、系统只读授权 |
| 5 | `zoom` | Zoom | 官方通道 | 官方 OAuth + 本地录制 | 本地 3 / 云端 5 | 修复 `UsageSource` ISO 时间戳 `TypeError`、`401` 刷新、`EADDRINUSE`、`.txt` 字幕 |
| 6 | `whatsapp` | WhatsApp | 官方本地 | macOS 本地只读数据库 | 5 次 | `O_NOFOLLOW` WAL 临时副本拷贝、清洁 `whatsapp_busy` 映射 |
| 7 | `messages` | 信息 (Messages) | 官方本地 | macOS 原生 `chat.db` 只读 | 5 次 | 兼容 Sonoma 14（`schedule_state` 可选）、`O_NOFOLLOW` WAL 临时副本 |
| 8 | `x` | X (Twitter) | 纯本地离线 | 官方 X 数据存档 ZIP 离线导入 | 4 次 | 忽略 `__MACOSX`、支持 `likes.js` 与 `note-tweet.js` |
| 9 | `oddot-pulse` | Oddot Pulse | 官方原生 | iCloud / Apple Watch 语音与待办同步 | 4 次 | 双版本隔离、断点续转 |
| 10 | `just-press-record` | Just Press Record | 官方原生 | iCloud 录音转写同步 | 4–5 次 | 断点续转、并发锁保护 |
| 11 | `browser` | 浏览器历史 | 官方本地 | macOS 本地只读（Safari/Chrome/Edge/Brave/Arc/Comet/Dia/Vivaldi） | 4 次 | 活跃 WAL 临时副本拷贝（无需退出浏览器）、新增 4 款主流浏览器 |
| 12 | `usage` | 屏幕使用活动 | 官方本地 | macOS `knowledgeC.db` 只读 | 3 次 | 完全磁盘访问权限提示与只读聚合 |
| 13 | `codex` | Codex | 官方本地 | 本地会话索引（SQLite + JSONL/ZST 回退） | 3 次 | 补齐纯 CLI 环境 JSONL/ZST rollout 回退读取 |
| 14 | `codex-remote` | Codex Remote | 官方远程 | SSH 远程会话索引 | 4 次 | 分块传输、身份锁、回滚保护 |
| 15 | `claude` | Claude Code | 官方本地 | 本地 Claude 会话 JSONL 索引 | 3 次 | 修复 `Z` 时间戳、从 JSONL `cwd` 提取项目路径 |
| 16 | `antigravity` | Antigravity | 官方本地 | 本地 Antigravity 会话索引 | 3 次 | 补充 `transcript*.jsonl` 扫描与 UTF-8 容错 |
| 17 | `orca` | Orca | 官方本地 | 本地 Orca 会话索引 | 3–5 次 | 工作区边界隔离与契约校验 |
| 18 | `imap` | 其他邮箱 (IMAP) | 官方通道 | 标准 TLS 993 IMAP（QQ / 163 / 126 / iCloud / 通用） | 4 次 | 补齐 RFC 2971 `IMAP ID`（解决网易 163/126 拒登）、16MB `_MAXLINE`、GB18030 防乱码 |
| 19 | `eml` | 本地邮件 (EML) | 纯本地离线 | 纯本地 `.eml` 邮件导入 | 3 次 | 大小写 `.EML` 兼容、断链跳过、中文 GB18030 严格解码 |
| 20 | `feishu` | 飞书 (IM) | 官方通道 | 官方飞书 CLI（默认） / OAuth PKCE / OpenAPI | 授权、选择范围并确认 | 401/`99991663` 自动 `force_refresh`、429 退避、SQLite WAL 并发锁消除 |
| 21 | `tencent-meeting` | 腾讯会议 (本地录制) | 官方本地 | macOS 本地录制目录与参会报表 | 3 次 | 支持 `.m4a`、单文件损坏跳过、VooV 英文报表与多端参会合并 |
| 22 | `wechat` | 微信 (可选安装包) | 社区可选包 | 独立签名安装包只读导入 | 6 次 | ChatLab v0.0.2 `members[]` 发送者解析、独立隔离（向后兼容旧版包锚） |

---

## 二、全部 91 个扩展来源（7 原生 + 84 市场可下载）

| # | ID | 名称 | 位置 | 信任分级 | 实现方式与上游端点 | 预计点击 | 上游实测状态 | 辅助脚本 (`.command`) | 图文资产 |
| ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `wecom` | 企业微信 | 原生扩展 | 官方通道 | 官方 `wecom-cli` 扫码（支持 850003/853004 续期识别） | 2 次（扫码→同步） | 官方 LIVE | 原生直连（免脚本） | SVG · UI实机图 · Agent文档 |
| 2 | `weread` | 微信读书 | 原生扩展 | 官方通道 | 官方 Agent Gateway (`i.weread.qq.com/api/agent/gateway`, `wrk-`) | 2 次（领码→智能粘贴） | 官方 LIVE | 原生直连（免脚本） | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 3 | `dida365` | 滴答清单 | 原生扩展 | 官方通道 | 官方 OpenAPI v1 (`dida365.com`/`ticktick.com`, 固定回调 `:18765`, `tasks:read` 或个人 Token) | 2–3 次 | 官方 LIVE | 原生直连（免脚本） | SVG · UI实机图 · Agent文档 |
| 4 | `tencent-docs` | 腾讯文档 | 原生扩展 | 官方通道 | 官方远程 Streamable HTTP MCP (`docs.qq.com/openapi/mcp`) | 2 次（领码→智能粘贴） | 官方 LIVE | 原生直连（免脚本） | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 5 | `apple-reminders` | 提醒事项 | 原生扩展 | 官方通道 | macOS 原生 EventKit（多列表逗号过滤 + 90 天已完成上限） | 1 次（授权即同步） | 系统原生 LIVE | 原生直连（免脚本） | SVG · UI实机图 · Agent文档 |
| 6 | `apple-notes` | 备忘录 | 原生扩展 | 官方通道 | macOS 原生 JXA 批量投影（50x 提速 + 跳过最近删除） | 1 次（授权即同步） | 系统原生 LIVE | 原生直连（免脚本） | SVG · UI实机图 · Agent文档 |
| 7 | `apple-weather` | 天气 | 原生扩展 | 官方通道 | Open-Meteo 实时天气（CJK 城市排名修正 + 快捷指令双模式） | 1 次（点预设城市） | 免登录 LIVE | 原生直连（免脚本） | SVG · UI实机图 · Agent文档 |
| 8 | `google-workspace` | Google Workspace | 市场下载 | 官方通道 | 官方 Google OAuth PKCE / Drive·Gmail·Calendar REST | 2–3 次 | 官方 LIVE | `一键配置GoogleWorkspace授权.command` | SVG · UI实机图 · Agent文档 |
| 9 | `ms-teams` | Microsoft Teams | 市场下载 | 官方通道 | 官方 Microsoft Graph v1.0（默认最小权限 `Chat.Read`） | 2–3 次 | 官方 LIVE | `一键配置MicrosoftTeams授权.command` | SVG · UI实机图 · Agent文档 |
| 10 | `linear` | Linear | 市场下载 | 官方通道 | 官方 Linear GraphQL API（含 `RATELIMITED`/`AUTH` 解析） | 2 次（智能粘贴） | 官方 LIVE | `一键配置Linear密钥.command` | SVG · UI实机图 · Agent文档 |
| 11 | `slack` | Slack | 市场下载 | 官方通道 | 官方 Slack Web API（支持 `app.slack.com` URL 与 429 退避） | 2 次 | 官方 LIVE（注：非上架应用限频） | `一键配置Slack频道与密钥.command` | SVG · UI实机图 · Agent文档 |
| 12 | `wechat-export` | 微信（导出与桥接） | 市场下载 | 社区 / 自托管 | 社区 WeFlow / ChatLab v0.0.2 / PyWxDump / MemoTrace 本地导入或桥接 | 1–2 次（自动检测/桥接） | 离线安全 LIVE | `一键准备微信导出与本地桥接.command` | SVG · UI实机图 · Agent文档 |
| 13 | `amap-maps` | 高德地图 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.amap.com/mcp?key=`, 10003/10004/10009 精确映射) | 2 次（智能粘贴） | 官方 LIVE | `一键配置高德地图MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 14 | `caiyun-weather` | 彩云天气 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp-weather.caiyunapp.com/mcp`) | 2 次（智能粘贴） | 官方 LIVE | `一键配置彩云天气MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 15 | `mcdonalds` | 麦当劳 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.mcd.cn/mcp-servers/mcd-mcp`, 下单/领券强确认) | 2 次（智能粘贴） | 官方 LIVE | `一键配置麦当劳MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 16 | `variflight` | 飞常准 | 市场下载 | 官方通道 | 官方远程 MCP (`ai.variflight.com/servers/aviation/mcp`, 裸 JWT 兼容) | 2 次（智能粘贴） | 官方 LIVE | `一键配置飞常准MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 17 | `rollinggo-hotel` | RollingGo 酒店 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.rollinggo.cn` / `mcp.rollinggo.ai`, `rollinggo.store/apply`) | 2 次（智能粘贴） | 官方 LIVE | `一键配置RollingGo酒店MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 18 | `cn-bills` | 账单与订阅体检 | 市场下载 | 纯本地离线 | 纯离线微信 `.xlsx`（含部分退款扣减）与支付宝 `.csv`（含退款成功）账单体检 | 1–2 次（自动检测/扫下载） | 离线安全 LIVE | `一键导入微信与支付宝账单.command` | SVG · UI实机图 · Agent文档 |
| 19 | `rail-12306` | 12306 高铁余票 | 市场下载 | 官方通道 | 匿名只读 12306 实时余票 + `/otn/leftTicket/init` 预热 + `yp_info_new` 票价解码 | 1 次（零登录零密钥） | 实机 LIVE | `一键配置12306高铁常用路线.command` | SVG · UI实机图 · Agent文档 |
| 20 | `didi-ride` | 滴滴打车 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.didichuxing.com/mcp-servers`, 叫车/取消强确认) | 2 次（智能粘贴） | 官方 LIVE | `一键配置滴滴打车MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 21 | `luckin-coffee` | 瑞幸咖啡 | 市场下载 | 官方通道 | 官方远程 MCP (`gwmcp.lkcoffee.com/order/user/mcp`, 禁用 sampling, 25 天续期提醒) | 2 次（智能粘贴） | 官方 LIVE | `一键配置瑞幸咖啡MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 22 | `kuaidi100` | 快递 100 | 市场下载 | 官方通道 | 官方远程 MCP (`api.kuaidi100.com/mcp/streamable`) + 本地快递短信解析 | 2 次（智能粘贴） | 官方 LIVE | `一键配置快递100MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 23 | `eastmoney` | 东方财富妙想 | 市场下载 | 官方通道 | 官方远程 MCP (`mxapi.eastmoney.com/mxds/mcp`, `em_api_key`) | 2 次（智能粘贴） | 官方 LIVE | `一键配置东方财富妙想MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 24 | `futu-cloud` | 富途云端 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.futunn.com/mcp`, 交易/资金工具强确认) | 2 次（智能粘贴） | 官方 LIVE | `一键配置富途云端MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 25 | `qichacha` | 企查查 | 市场下载 | 官方通道 | 官方远程 MCP (`agent.qcc.com/mcp/{company,risk,ipr,operation}/stream`) | 2 次（智能粘贴） | 官方 LIVE（需境内 IP） | `一键配置企查查MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 26 | `tianyancha` | 天眼查 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.tianyancha.com/v1` 静态 Key / `/mcp` OAuth Bearer) | 2 次（智能粘贴） | 官方 LIVE（需境内 IP） | `一键配置天眼查MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 27 | `aqara-home` | 绿米 Aqara | 市场下载 | 官方通道 | 官方远程 MCP (`ai-echo.aqara.cn` / `agent.aqara.com`, 门锁/安防强确认) | 2 次（选区+粘贴） | 官方 LIVE | `一键配置绿米AqaraMCP.command` | SVG · UI实机图 · Agent文档 |
| 28 | `hellobike-hitch` | 哈啰顺风车 | 市场下载 | 官方通道 | 官方远程 MCP (`hellohitchapi.hellobike.com/ai-openplatform/mcp`, 约车强确认) | 2 次（智能粘贴） | 官方 LIVE | `一键配置哈啰顺风车MCP.command` | SVG · UI实机图 · Agent文档 |
| 29 | `ctrip-wendao` | 携程问道 | 市场下载 | 官方通道 | 官方携程问道 API (`externalcallback.ctrip.com` / `wendao-skill-prod.ctrip.com`) | 2 次（智能粘贴） | 官方 LIVE | `一键配置携程问道授权码.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 30 | `qweather` | 和风天气 | 市场下载 | 官方通道 | 官方专属 Host (`*.qweatherapi.com`) + API Key 或 App 内一键生成 Ed25519 JWT | 2 次（双框+一键生成密钥） | 官方 LIVE | `一键配置和风天气专属Host.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 31 | `zhihu-open` | 知乎开放平台 | 市场下载 | 官方通道 | 官方知乎开放平台 REST (`openapi.zhihu.com`, Bearer / HMAC-SHA256) | 2 次（智能粘贴） | 官方 LIVE | `一键配置知乎开放平台.command` | SVG · UI实机图 · Agent文档 |
| 32 | `yuque` | 语雀 | 市场下载 | 官方通道 | 官方语雀 OpenAPI v2 (`www.yuque.com/api/v2`, 分页+429退避) | 2 次（智能粘贴） | 官方 LIVE（付费/企业） | `一键配置语雀开放API.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 33 | `cubox` | Cubox | 市场下载 | 官方通道 | 官方 Cubox Save API (`cubox.pro`/`cubox.cc`) + 本地 JSON/HTML/MD 离线导入 | 1–2 次（自动检测或粘贴） | 官方+离线 LIVE | `一键导入Cubox收藏或配置API.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 34 | `neodb` | NeoDB | 市场下载 | 官方通道 | 官方 NeoDB REST API（含 `dropped` 搁置与自建 HTTPS 实例支持） | 2 次（智能粘贴） | 官方 LIVE | `一键配置NeoDB个人令牌.command` | SVG · UI实机图 · Agent文档 |
| 35 | `dingtalk` | 钉钉 | 市场下载 | 官方通道 | 官方组织 OpenAPI（待办/日程）+ 本地导出 + 本机 MCP 桥接三模式 | 2 次 | 官方+离线 LIVE | `一键导入钉钉快照或配置开放API.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 36 | `wps365` | WPS 365 | 市场下载 | 官方通道 | 官方 WPS v7 Drive (`/v7/drives/{id}/files/0/children`, KSO-1) + 本地 `wps365-cli` | 2 次 | 官方+离线 LIVE | `一键导入WPS365快照或配置开放API.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 37 | `home-assistant` | Home Assistant 全屋智能 | 市场下载 | 社区 / 自托管 | 自托管 HA Core (`/api/mcp`, 兼容 `/mcp_server/sse` 重写) / `ha-mcp` (`:8086/mcp`) | 1–2 次（本机端口自动发现） | 自托管 LIVE | `一键检测HomeAssistant本地桥接.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 38 | `ezbookkeeping` | 个人记账中枢 | 市场下载 | 社区 / 自托管 | 自托管 `mayswind/ezbookkeeping` (`/mcp` + REST, MCP Token 401 自动降级 `query_transactions`) | 1–2 次（本机端口自动发现） | 自托管 LIVE | `一键检测ezBookkeeping本地账本.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 39 | `health-phr` | 健康与体检 PHR | 市场下载 | 社区 / 自托管 | 自托管 Mirobody/Garmin MCP + Apple Health `export.zip`/`.xml` O(1) 流式解析 + iOS16 WorkoutStatistics | 1–2 次（自动检测/扫下载） | 离线+自托管 LIVE | `一键导入健康档案或检测Mirobody本地桥接.command` | SVG · UI实机图 · Agent文档 |
| 40 | `webdav-drives` | 多网盘只读挂载 | 市场下载 | 社区 / 自托管 | 自托管 `OpenListTeam/OpenList` / 夸克 WebDAV 严格只读 PROPFIND/GET（中文路径编码） | 1–2 次（本机端口自动发现） | 自托管 LIVE | `一键检测OpenList本地WebDAV只读桥接.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 41 | `cn-invoices` | 数电与 OFD 发票归档 | 市场下载 | 纯本地离线 | 纯离线三层 OFD（优先 `Doc_0/Attachs/original_invoice.xml`）+ 数电 XML + 20 位票号防重 | 1–2 次（自动检测/扫下载） | 离线安全 LIVE | `一键导入数电与OFD电子发票.command` | SVG · UI实机图 · Agent文档 |
| 42 | `bilibili-shelf` | B 站收藏快照 | 市场下载 | 纯本地离线 | 纯离线 `TLRKFXE/BiliShelf` JSON/CSV/MD 导入（修复顶层 `folders`+`items`） | 1–2 次（自动检测/拖拽） | 离线安全 LIVE | `一键导入B站BiliShelf收藏快照.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 43 | `xiaoyuzhou-podcast` | 小宇宙播客笔记 | 市场下载 | 纯本地离线 | 免登录 `__NEXT_DATA__` + `og:audio` 单集/节目页/OPML/分享文案解析 | 1 次（剪贴板/空范围即用） | 免登录 LIVE | `一键整理小宇宙播客单集笔记.command` | SVG · UI实机图 · Agent文档 |
| 44 | `social-snapshots` | 社交购物与旧笔记快照 | 市场下载 | 纯本地离线 | 纯离线豆瓣 `doufen` 14-sheet XLSX、小红书、京东、Evernote `.enex`、有道汇总导入 | 1–2 次（自动检测/拖拽） | 离线安全 LIVE | `一键导入社交购物与旧笔记快照.command` | SVG · UI实机图 · Agent文档 |
| 45 | `rss-feeds` | 通用 RSS / Atom 订阅 | 市场下载 | 纯本地离线 | 标准 RSS/Atom/RDF 1.0 + OPML/`.txt` + 安全 301/302 重定向 + 私有 RSSHub `?code=md5` | 1–2 次（粘贴/导入 OPML） | 实机 LIVE | `一键整理RSS订阅源与OPML清单.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 46 | `finance-local` | 本地多源行情 | 市场下载 | 社区 / 自托管 | 自托管 `FinanceMCP :3000/mcp` / `AKShare-One :8081/mcp` / `akshare-mcp :8000/mcp` | 1–2 次（本机端口自动发现） | 自托管 LIVE | `一键检测本地合规行情MCP.command` | SVG · UI实机图 · Agent文档 |
| 47 | `state-grid` | 国网电费 | 市场下载 | 纯本地离线 | 纯离线网上国网 `.xlsx`/`.csv`/`.json`（尖峰平谷）+ `sgcc_electricity_new` 只读 SQLite | 1–2 次（自动检测/扫下载） | 离线安全 LIVE | `一键导入国网电费账单快照.command` | SVG · UI实机图 · Agent文档 |
| 48 | `flomo` | flomo 浮墨笔记 | 市场下载 | 官方通道 | 官方免费 HTML/ZIP 导出导入 + 官方远程 MCP (`flomoapp.com/mcp`, 写操作强确认) | 1–2 次（自动检测/扫下载） | 官方 LIVE | `一键导入flomo导出文件.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 49 | `tencent-meeting-mcp` | 腾讯会议官方 MCP | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.meeting.tencent.com/mcp`, `X-Tencent-Meeting-Token`) + 本地代理/快照 | 2 次（智能粘贴） | 官方 LIVE | `一键配置腾讯会议官方MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 50 | `feishu-workspace` | 飞书日历文档与任务 | 市场下载 | 官方通道 | 官方 OpenAPI (`open.feishu.cn` / `open.larksuite.com`) + 官方 `lark-cli` 导出 | 2 次（自动检测或粘贴） | 官方 LIVE | `一键同步飞书日历文档任务.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 51 | `zhihu-mcp` | 知乎 MCP 与公开收藏夹 | 市场下载 | 官方通道 | 官方知乎 Legacy HTTP+SSE MCP (`developer.zhihu.com/api/mcp/global_search/v1/sse`) + 收藏夹核验 | 2 次（智能粘贴） | 官方 LIVE | `一键准备知乎MCP与收藏夹.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 52 | `baidu-maps` | 百度地图 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.map.baidu.com/mcp?ak=`) + Place v2 REST 回退 | 2 次（智能粘贴） | 官方 LIVE | `一键配置百度地图MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 53 | `tencent-maps` | 腾讯地图 | 市场下载 | 官方通道 | 官方远程 MCP (`mcp.map.qq.com/mcp?key=&format=0`) + WebService 回退 | 2 次（智能粘贴） | 官方 LIVE | `一键配置腾讯地图Key.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 54 | `fliggy` | 飞猪 FlyAI | 市场下载 | 官方通道 | 官方 FlyAI MCP (`flyai.open.fliggy.com/mcp`, 451/429 熔断) + 官方 `flyai` CLI 本地导出 | 1–2 次（自动检测或粘贴） | 官方 LIVE | `一键安装并运行飞猪FlyAI.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 55 | `flight-master` | 航班管家 DAST | 市场下载 | 官方通道 | 官方 DAST MCP (`fly.huoli.com/mcp/dast_mcp`) + 本地 `aviation-data-mcp` 代理/快照 | 2 次（智能粘贴） | 官方 LIVE | `一键启动航班管家DAST-MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 56 | `weibo` | 微博 | 市场下载 | 官方通道 | 官方 `open.weibo.com/cli` 本地导出（JSON/JSONL/CSV）+ 官方 OpenAPI 只读时间线 | 1–2 次（脚本导出→自动检测） | 官方 CLI LIVE | `一键登录微博CLI并导出.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 57 | `qq-music` | QQ 音乐 | 市场下载 | 官方通道 | 官方 `tencentmusic/qqmusic-skills` (`a.y.qq.com`, `comm`/`params`) + 本地技能导出 | 2 次（领码→智能粘贴） | 官方 LIVE | `一键获取QQ音乐官方密钥指引.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 58 | `qq-music-community` | QQ 音乐歌单（社区版） | 市场下载 | 社区 / 自托管 | 第三方社区 `jinhuang712/qq-music-cli` 离线歌单 JSON/CSV/M3U8 导入 | 2 次（脚本导出→自动检测） | 社区离线 LIVE | `一键导出QQ音乐歌单(社区版).command` | SVG · UI实机图 · Agent文档 |
| 59 | `douyin` | 抖音（开放 CLI 与分享导入） | 市场下载 | 官方通道 | 官方 `douyin-open-cli` 作品/字幕导出 + 分享文案/链接离线整理（支持剪贴板一键导入） | 1 次（从剪贴板导入） | 官方 CLI + 离线 LIVE | `一键运行抖音CLI或整理分享链接.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 60 | `ximalaya` | 喜马拉雅（小雅开放密钥） | 市场下载 | 官方通道 | 官方小雅开放密钥 / `aigc.ximalaya.com/audiobooklm/mcp` + 本地 OPML/JSON/CSV 离线导入 | 1–2 次 | 官方+离线 LIVE | `一键配置喜马拉雅小雅密钥.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 61 | `baidu-netdisk` | 百度网盘（官方只读 MCP） | 市场下载 | 官方通道 | 官方只读 MCP (`mcp-pan.baidu.com/sse?access_token=`, 9 项白名单只读工具) + 目录 OpenAPI | 2 次（智能粘贴/本地代理） | 官方 LIVE | `一键配置百度网盘官方MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 62 | `netease-music` | 网易云音乐（官方 CLI 与歌单导入） | 市场下载 | 官方通道 | 官方 `NetEase/skills` (`@music163/ncm-cli`) 导出 + CSV/JSON/M3U8 歌单只读导入 | 1–2 次（脚本导出→自动检测） | 官方 CLI + 离线 LIVE | `一键导出网易云音乐歌单.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 63 | `smzdm` | 什么值得买 · 海纳比价 | 市场下载 | 官方通道 | 官方海纳 Streamable HTTP MCP (`gw-openapi.zhidemai.com/ai-mcp/streamable/mcp`, `x-api-key`) + 本地好价单 | 2 次（智能粘贴） | 官方 LIVE | `一键配置什么值得买海纳或导入清单.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 64 | `huawei-health` | 华为运动健康 | 市场下载 | 官方通道 | 华为隐私中心加密 ZIP 导出解析（支持填密码解压、米/毫秒换算）+ 官方 HMS 只读步数 | 1–2 次（自动检测/扫下载） | 离线+合作 API LIVE | `一键导入华为运动健康导出包.command` | SVG · UI实机图 · Agent文档 |
| 65 | `rail-12306-trips` | 12306 我的铁路行程 | 市场下载 | 社区 / 自托管 | 12306 通知邮件 `.eml`（含附件与 `.ofd`/`.xml` 铁路电子客票、退改优先合并）+ 社区 `Joooook/12306-mcp` | 1–2 次（拖拽/自动检测） | 离线+社区桥 LIVE | `一键导入12306通知邮件或启动社区MCP.command` | SVG · UI实机图 · Agent文档 · 官网实机图 |
| 66 | `ctrip-trips` | 携程我的行程与确认单 | 市场下载 | 纯本地离线 | 纯离线携程多程确认单 `.eml`（含附件）/HTML/JSON/CSV 退改状态单调合并与单号脱敏 | 1–2 次（拖拽/自动检测） | 离线安全 LIVE | `一键导入携程确认单.command` | SVG · UI实机图 · Agent文档 |
| 67 | `douban-community` | 豆瓣书影音（社区版） | 市场下载 | 社区 / 自托管 | 社区 `cosformula/douban-sync-skill` / `doufen` 14-sheet XLSX 离线归档 + 公开 RSS 增量合并 | 1–2 次（自动检测/双框） | 社区离线 LIVE（RSS 受 WAF 限） | `一键同步豆瓣书影音(社区版).command` | SVG · UI实机图 · Agent文档 |
| 68 | `xiaohongshu-community` | 小红书收藏（安全导入 / 社区桥） | 市场下载 | 社区 / 自托管 | 默认零风控离线分享文案（剪贴板一键导入）+ 可选社区 `xpzouying/xiaohongshu-mcp` 严格写锁 | 1 次（从剪贴板导入） | 离线零风控 / MCP 需慎用 | `一键整理小红书收藏(安全导入或社区桥接).command` | SVG · UI实机图 · Agent文档 |
| 69 | `taobao` | 淘宝 / 天猫订单 | 市场下载 | 纯本地离线 | 纯离线 `FaustDream/Reflow` / `taobao-buyer-order-exporter` 多表 XLSX/CSV/JSON（按 `platform` 分流） | 1–2 次（自动检测/扫下载） | 离线安全 LIVE | `一键导入淘宝订单(含Reflow引导).command` | SVG · UI实机图 · Agent文档 |
| 70 | `jd-orders` | 京东订单与保修 | 市场下载 | 纯本地离线 | 纯离线 `bwjoke/jd-order-exporter-extension`（父子拆单/发票/保修）+ `Reflow` 导入 | 1–2 次（自动检测/扫下载） | 离线安全 LIVE | `一键导入京东订单与保修.command` | SVG · UI实机图 · Agent文档 |
| 71 | `pinduoduo` | 拼多多订单 | 市场下载 | 纯本地离线 | 纯离线 `pdd-order-export` / `Reflow` 订单与退款导入（金额冲突保留待核对） | 1–2 次（自动检测/扫下载） | 离线安全 LIVE | `一键导入拼多多订单.command` | SVG · UI实机图 · Agent文档 |
| 72 | `xianyu` | 闲鱼本地记录 | 市场下载 | 纯本地离线 | 纯离线个人挂单/询价/成交记录与本地比价（零爬虫，严格合规，自动手机号脱敏） | 1–2 次（自动检测/拖拽） | 离线合规 LIVE | `一键整理闲鱼本地记录.command` | SVG · UI实机图 · Agent文档 |
| 73 | `vipshop` | 唯品会订单 | 市场下载 | 纯本地离线 | 纯离线唯品会订单、整单退款与部分退货多表 XLSX/CSV/JSON 导入 | 1–2 次（自动检测/拖拽） | 离线安全 LIVE | `一键导入唯品会订单.command` | SVG · UI实机图 · Agent文档 |
| 74 | `meituan` | 美团外卖与团购 | 市场下载 | 纯本地离线 | 纯离线美团外卖/团购小票与 `.ofd`/`.xml`/`.eml` 电子发票导入（核销码全量脱敏） | 1 次（剪贴板/自动检测） | 离线安全 LIVE | `一键导入美团小票与团购.command` | SVG · UI实机图 · Agent文档 |
| 75 | `eleme` | 饿了么与淘宝闪购 | 市场下载 | 纯本地离线 | 纯离线饿了么与淘宝闪购订单及 `.ofd`/`.xml`/`.eml` 发票导入（跨渠道疑似重复告警） | 1–2 次（自动检测/拖拽） | 离线安全 LIVE | `一键导入饿了么与淘宝闪购.command` | SVG · UI实机图 · Agent文档 |
| 76 | `dianping` | 大众点评探店收藏 | 市场下载 | 纯本地离线 | 纯离线探店分享链接/门店/个人笔记整理（支持剪贴板一键导入与手机号脱敏） | 1 次（从剪贴板导入） | 离线安全 LIVE | `一键整理大众点评探店收藏.command` | SVG · UI实机图 · Agent文档 |
| 77 | `dewu` | 得物订单与鉴别 | 市场下载 | 纯本地离线 | 纯离线得物订单与原版鉴别证书多表导入（按货号+尺码关联、原样引用证书结论） | 1–2 次（自动检测/拖拽） | 离线安全 LIVE | `一键导入得物订单与鉴别.command` | SVG · UI实机图 · Agent文档 |
| 78 | `freshippo` | 盒马电子小票 | 市场下载 | 纯本地离线 | 纯离线盒马电子小票导入（克/斤/毫升/升自动换算元/500g 与元/L 单价） | 1–2 次（自动检测/拖拽） | 离线安全 LIVE | `一键导入盒马电子小票.command` | SVG · UI实机图 · Agent文档 |
| 79 | `suning` | 苏宁家电与保修单 | 市场下载 | 纯本地离线 | 纯离线苏宁家电订单/发票/保修单归档（明确标记缺失保修项） | 1–2 次（自动检测/拖拽） | 离线安全 LIVE | `一键导入苏宁家电保修单.command` | SVG · UI实机图 · Agent文档 |
| 80 | `sf-express` | 顺丰速运 | 市场下载 | 纯本地离线 | 纯离线顺丰运单（SF+12位旧单+丰巢码）与短信解析、手机号脱敏、官网查件链接（支持剪贴板/按需） | 1 次（从剪贴板导入） | 离线安全 LIVE | `一键导入顺丰运单与通知.command` | SVG · UI实机图 · Agent文档 |
| 81 | `cainiao` | 菜鸟裹裹 / 菜鸟驿站 | 市场下载 | 纯本地离线 | 纯离线菜鸟到件通知、两段货架码识别、默认隐藏且已取件自动彻底清除取件码（支持剪贴板/按需） | 1 次（从剪贴板导入） | 离线安全 LIVE | `一键导入菜鸟到件通知.command` | SVG · UI实机图 · Agent文档 |
| 82 | `qunar` | 去哪儿旅行确认单 | 市场下载 | 纯本地离线 | 纯离线去哪儿多程机酒确认单 `.eml`（含附件）/HTML/JSON/CSV 取消优先合并 | 1–2 次（自动检测/拖拽） | 离线安全 LIVE | `一键导入去哪儿确认单.command` | SVG · UI实机图 · Agent文档 |
| 83 | `tongcheng` | 同程旅行与商旅 | 市场下载 | 官方通道 | 双模隔离：个人确认单离线导入（支持 `.eml` 附件）+ 企业同程商旅 MCP（`X-TMC-Tenant-Id`） | 1–2 次 | 个人离线 LIVE / 商旅企业级 | `一键导入同程行程或配置商旅MCP.command` | SVG · UI实机图 · Agent文档 |
| 84 | `umetrip` | 航旅纵横日历行程 | 市场下载 | 纯本地离线 | 1 键扫描 Apple 日历（EventKit）航旅纵横航班 + RFC 5545 `.ics`（VTIMEZONE/DST）离线解析 | 1 次（扫描 Apple 日历） | 系统日历+离线 LIVE | `一键导入航旅纵横日历ICS.command` | SVG · UI实机图 · Agent文档 |
| 85 | `dida-chuxing` | 嘀嗒出行行程归档 | 市场下载 | 纯本地离线 | 纯离线嘀嗒行程与 `.ofd`/`.xml`/`.eml` 发票归档（车牌号与手机号强脱敏） | 1 次（剪贴板/自动检测） | 离线安全 LIVE | `一键导入嘀嗒出行行程.command` | SVG · UI实机图 · Agent文档 |
| 86 | `air-china` | 中国国航电子行程单 | 市场下载 | 纯本地离线 | 纯离线国航三层 OFD（`original_invoice.xml`）+ SAT/CAAC XML + `.eml` 附件解析、999 票号脱敏 | 1–2 次（扫下载/拖拽） | 离线安全 LIVE | `一键导入国航电子行程单.command` | SVG · UI实机图 · Agent文档 |
| 87 | `china-southern` | 南方航空电子行程单 | 市场下载 | 纯本地离线 | 纯离线南航三层 OFD（`original_invoice.xml`）+ SAT/CAAC XML + `.eml` 附件解析、784 票号脱敏 | 1–2 次（扫下载/拖拽） | 离线安全 LIVE | `一键导入南航电子行程单.command` | SVG · UI实机图 · Agent文档 |
| 88 | `kuaishou` | 快手（分享收藏与创作者导出） | 市场下载 | 纯本地离线 | 纯离线快手分享链接（含 `m.chenzhongtech.com`）与获批创作者导出（剪贴板一键导入） | 1 次（从剪贴板导入） | 离线安全 LIVE | `一键整理快手分享收藏.command` | SVG · UI实机图 · Agent文档 |
| 89 | `toutiao` | 今日头条（收藏备注与热榜桥） | 市场下载 | 社区 / 自托管 | 个人分享文章/视频链接（剪贴板一键导入）+ 可选本机只读 `xiedeming/ai-news-mcp` 热榜桥 | 1 次（从剪贴板导入） | 离线+社区桥 LIVE | `一键导入今日头条收藏与热榜.command` | SVG · UI实机图 · Agent文档 |
| 90 | `keep-fitness` | Keep 运动（去坐标 GPX 与摘要） | 市场下载 | 纯本地离线 | 纯离线 Keep GPX 1.1（本地时区校准、过滤飘点、全剥离经纬度）+ `running_page` JSON 摘要 | 1–2 次（自动检测/扫下载） | 离线安全 LIVE | `一键导入Keep运动GPX与摘要.command` | SVG · UI实机图 · Agent文档 |
| 91 | `bilibili-community` | B 站观看清单（分享与创作者版） | 市场下载 | 社区 / 自托管 | B 站分享链接（含 `?p=&t=` 与 `b23.tv` 去追踪参数，剪贴板导入）+ `bilibili/toy` 导出 | 1 次（从剪贴板导入） | 社区离线 LIVE | `一键整理B站观看清单(分享与创作者版).command` | SVG · UI实机图 · Agent文档 |

---

## 三、全量验证与多智能体复审成绩单

| 检查维度 | 结果 | 详情 |
| --- | --- | --- |
| `./check python` 全仓测试 | **PASS** | **1,345 项 Python 测试通过（0 失败）** + `guides`（84 签名锚 + 88 内置指南）+ `oddot-remote` + `mobile relay`（34/34） |
| `LiveMCPChecks.swift` | **PASS** | **15/15 套件通过**（42 个 LiveMCP Provider、P0 安全写锁、Legacy SSE、1 跳同源重定向、浮点/标量哈希一致） |
| `check-editions.sh` | **PASS** | `codex`（20 内置 + 89 扩展）与 `deepseek`（17 内置 + 87 扩展）双版隔离与 84 项签名校验锚全绿、0 禁词 |
| `check-connectors.sh` / `check-styles.sh` / `check-dual-isolation.sh` / `check-connector-walkthrough.sh` | **PASS** | 全部 Swift 连接器、青摺/流光双主题 Metal 渲染、20 命名空间双版隔离与 44 组图文引导实测通过 |
| 84 份 `.command` macOS Bash 3.2.57 沙盒实测 | **PASS** | **84/84 `rc=0`**、0 未定义变量、0 干净 Mac `/usr/bin/python3` 弹窗、84/84 `-L` 软链拦截、3/3 交互式 PTY 暂停验证 |
| 联合安全与合规复审 (`Gemini Neon XHigh`) | **PASS** | **0 P0、0 P1**（一阶段 12/12 问题闭环；10 处 XML `<!ENTITY` 18/18 拦截；7/7 写门禁零漏放） |
| 跨层契约与真实导入 QA (`Gemini Neon XHigh`) | **PASS** | `SERVICES == ExtraSource.all == 91`、`CLOUD == tokenBacked == 55`、55/55 真实样例端到端写入 SQLite、84/84 ZIP 完好 |
| 人类直觉 UX 模拟 (`Gemini Neon XHigh`) | **4.5+ / 5.0** | 从 3.1 跃升至 4.5+（并已补齐复审末尾全部 P0/P1 细节：去冗余「第三方」标、免空格同义词搜索、可点击外链图标、钉钉云端校验） |
