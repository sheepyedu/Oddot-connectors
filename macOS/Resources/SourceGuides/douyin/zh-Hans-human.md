# 抖音（开放 CLI 与分享导入）

官方 douyin-open-cli 导出作品、字幕转写与分享链接整理

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://developer.open-douyin.com

## 操作步骤

![抖音（开放 CLI 与分享导入） 接入流程](../../GuideImages/douyin/zh-Hans.svg)

![抖音（开放 CLI 与分享导入） 官方页面实机截图](../../GuideImages/douyin/portal.png)

![奇异点实机配置界面](../../GuideImages/douyin/ui-zh.png)

1. 下载工具包 · 获取连接器配套脚本 `一键运行抖音CLI或整理分享链接.command` 与模板 `sample-douyin.json`，双击脚本即可在 `~/Documents/Oddot-Imports/douyin/` 自动创建标准导入目录。

2. 导出作品或整理分享链接 · 已开通抖音开放平台工具的用户可运行官方 `douyin-open-cli` 导出作品、收藏与字幕转写 JSON/JSONL/CSV；普通个人用户也可直接复制抖音分享口令或视频链接，交由脚本整理写入 `latest.json`。

3. 奇异点选择导入 · 打开抖音连接器详情页，选择 `~/Documents/Oddot-Imports/douyin/latest.json`（或直接粘贴多条分享链接），勾选第三方确认后点「连接并同步」。

4. 检索与复盘 · 奇异点按作品 `aweme_id` 自动去重合并标题、作者、标签与口播字幕；即便个别视频字幕接口返回异常，也会优雅保留基础元数据而不会中断整批导入。

> 快捷操作提示：打开窗口自动检测 `~/Documents/Oddot-Imports/douyin/`；支持直接拖拽文件或目录到窗口；支持一键「从剪贴板导入」；也可双击指南包中的 `一键运行抖音CLI或整理分享链接.command` 一键整理。凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

- 接入机制：采用「官方 CLI 本地导出（Official Local Export）」与「用户主动分享链接整理」双模式，不内置任何已归档的第三方爬虫或网页抓取器。
- 严格合规边界：不采集浏览器 Cookie 或账号密码，不尝试绕过登录校验、人机验证或平台反爬限制；如遇平台开放接口资质或频控限制，请改用本地分享链接导入模式。
- 凭证与数据均留在你的 Mac 本地；可随时在详情页暂停或点「断开」清除已导入的本地索引。
