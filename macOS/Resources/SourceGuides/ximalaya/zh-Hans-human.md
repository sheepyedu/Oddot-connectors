# 喜马拉雅（小雅开放密钥）

小雅开放密钥同步订阅与收听历史，或离线导入播客单集清单

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://www.ximalaya.com/xiaoya-skill/index.html

## 操作步骤

![喜马拉雅（小雅开放密钥） 接入流程](../../GuideImages/ximalaya/zh-Hans.svg)

![喜马拉雅（小雅开放密钥） 官方页面实机截图](../../GuideImages/ximalaya/portal.png)

![奇异点实机配置界面](../../GuideImages/ximalaya/ui-zh.png)

1. 申请官方密钥或准备清单 · 双击工具包中的 `一键配置喜马拉雅小雅密钥.command` 打开喜马拉雅小雅技能页（`https://www.ximalaya.com/xiaoya-skill/index.html`）获取个人只读 API Key；暂未申请密钥时，也可将播客订阅与单集整理为 JSON/CSV/OPML 放入 `~/Documents/Oddot-Imports/ximalaya/`。

2. 奇异点填入密钥或选择文件 · 打开喜马拉雅详情页，将小雅 API Key 粘贴到奇异点凭证栏（仅保存在 macOS 钥匙串，切勿写入纯文本文件）；离线模式则直接选择本地导入目录或文件。

3. 连接并同步 · 勾选第三方确认后点「连接并同步」，奇异点将通过官方只读接口或本地导出文件拉取专辑订阅与近期收听历史。

4. 精准回顾收听记录 · 系统按 `album_id + track_id` 自动去重，仅原样记录接口或文件真实返回的播放进度，绝不虚构或补填缺失的收听进度。

> 快捷操作提示：打开窗口自动检测 `~/Documents/Oddot-Imports/ximalaya/`；支持直接拖拽文件或目录到窗口；也可双击指南包中的 `一键配置喜马拉雅小雅密钥.command` 一键整理。凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

- 接入机制：优先使用喜马拉雅「官方小雅技能只读 API（Official API）」，并同时提供「官方/个人本地导出（Official Local Export，JSON/CSV/OPML）」降级模式。
- 数据保真与合规：仅连接白名单 HTTPS 官方域名（`api.ximalaya.com` / `www.ximalaya.com`），不保存手机号、密码或网页 Cookie，不下载受版权保护的音频源文件，且严格不伪造播放进度。
- API Key 仅存本机钥匙串；可随时暂停或点「断开」移除本机凭证与同步缓存，并在喜马拉雅小雅页面撤销密钥。
