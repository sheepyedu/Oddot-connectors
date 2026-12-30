# 滴答清单

项目清单、收集箱、任务、子任务与截止时间

> **接入方式**：官方通道（原生内置） · **预计点击**：约 2–3 次 · **官方入口**：https://developer.dida365.com/manage

## 操作步骤

![滴答清单 接入流程](../../GuideImages/dida365/zh-Hans.svg)

![奇异点实机配置界面](../../GuideImages/dida365/ui-zh.png)

1. 选择服务域名与快捷方式 · 打开「滴答清单」详情页，在顶部选择你的账号域名（`dida365.com` 或 `ticktick.com`）。最快方式：切换为「手动粘贴访问令牌」，直接登录网页端滴答清单 / TickTick，进入「设置 → 账号 → API Token」复制个人令牌，无需新建开发者应用。

2. 或使用浏览器一键 OAuth 授权 · 若使用「浏览器一键授权（推荐）」，前往对应开发者后台（`developer.dida365.com/manage` 或 `developer.ticktick.com/manage`）创建应用，点奇异点界面中的「复制」按钮将回调地址设为 `http://127.0.0.1:18765/callback`（奇异点仅申请最小只读权限 `tasks:read`），填入 Client ID 与 Client Secret 后点「在浏览器授权」。

3. 粘贴令牌或确认授权 · 手动令牌模式支持点「智能粘贴」填入；所有授权凭证仅保存在本机 macOS 钥匙串，奇异点直连官方 OpenAPI v1。

4. 连接并同步 · 点「连接并同步」，自动读取收集箱（Inbox）与各项目清单中的任务、子任务与截止时间，核对条数和更新时间即可。

## 隐私与安全

- 官方 OpenAPI v1 通道：仅申请最小只读权限 `tasks:read`，直连 `api.dida365.com/open/v1` 或 `api.ticktick.com/open/v1`，回调地址锁定回环 `http://127.0.0.1:18765/callback`。
- 本地钥匙串存储：访问令牌与 OAuth 凭证仅保存在本机 macOS 钥匙串，不经过任何第三方服务器。
- 同步与断开：默认在奇异点运行时每 20 分钟刷新；开启「用于奇异点」后任务可用于检索与复盘。可随时暂停或点「断开」清除本机凭证与缓存，并在滴答清单 / TickTick 网页端撤销授权。
