# 网易云音乐（官方 CLI 与歌单导入）

官方 ncm-cli 歌单与日推导出，或标准 CSV/JSON/M3U8 歌单只读导入

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://github.com/NetEase/skills

## 操作步骤

![网易云音乐（官方 CLI 与歌单导入） 接入流程](../../GuideImages/netease-music/zh-Hans.svg)

![网易云音乐（官方 CLI 与歌单导入） 官方页面实机截图](../../GuideImages/netease-music/portal.png)

![奇异点实机配置界面](../../GuideImages/netease-music/ui-zh.png)

1. 运行配套导出助手 · 双击工具包中的 `一键导出网易云音乐歌单.command`，自动创建导入目录 `~/Documents/Oddot-Imports/netease-music/` 并提供 `sample-netease-music.json` 参考模板。

2. 官方 CLI 导出或歌单降级导入 · 若已具备官方合作伙伴 `NetEase/skills`（`ncm-cli`）资质，可直接导出所选歌单、每日推荐与听歌偏好摘要为 JSON/JSONL；若尚未申请开放平台合作伙伴凭证，可直接将标准歌单 CSV、JSON 或 M3U8 文件复制到导入目录。

3. 奇异点离线索引 · 打开网易云音乐详情页，选择导出的文件或 `~/Documents/Oddot-Imports/netease-music/` 目录，勾选第三方确认后点「连接并同步」。

4. 回顾音乐口味与歌单 · 奇异点按 `playlist_id + track_id` 去重生成歌单索引、曲目元数据与偏好摘要，便于在对话中整理听歌记忆与主题歌单。

> 快捷操作提示：打开窗口自动检测 `~/Documents/Oddot-Imports/netease-music/`；支持直接拖拽文件或目录到窗口；也可双击指南包中的 `一键导出网易云音乐歌单.command` 一键整理。凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

- 接入机制：优先支持官方合作伙伴仓库 `NetEase/skills`（`ncm-cli`）的「官方 CLI 本地导出（Official Local Export）」，同时提供无需伙伴凭证的标准歌单文件（CSV/JSON/M3U8）降级导入。
- 严格只读边界：仅导入歌单名称、曲目、歌手、专辑与推荐理由等只读元数据；彻底禁用音频播放控制、收藏/取消收藏、评论或歌单修改等写入能力，且不采集浏览器 Cookie 或明文密码。
- 数据全部保存在本机；可随时在详情页暂停或点「断开」清除本地音乐索引。
