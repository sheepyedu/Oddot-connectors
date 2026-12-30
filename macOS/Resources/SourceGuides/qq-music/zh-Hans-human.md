# QQ 音乐

官方技能 API Key 听歌统计、个性化推荐与歌单元数据

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2 次 · **官方入口**：https://y.qq.com/n/ryqq_v2/qqmusic_skills

## 操作步骤

![QQ 音乐 接入流程](../../GuideImages/qq-music/zh-Hans.svg)

![QQ 音乐 官方页面实机截图](../../GuideImages/qq-music/portal.png)

![奇异点实机配置界面](../../GuideImages/qq-music/ui-zh.png)

1. 获取腾讯音乐官方技能密钥 · 前往 QQ 音乐官方技能页面（https://y.qq.com/n/ryqq_v2/qqmusic_skills）生成个人 API Key，或双击指南包中的 `一键获取QQ音乐官方密钥指引.command` 快速打开入口（内含 `sample-qq-music.json` 样例）。

2. 奇异点智能粘贴或选择本地技能导出 · 打开「QQ 音乐」详情页，点「智能粘贴」填入官方 API Key（仅存本机钥匙串）；如需同步指定歌单元数据，可在范围栏填写一个或多个歌单 ID（逗号分隔），或自动检测/拖拽 `~/Documents/Oddot-Imports/qq-music/` 中的官方技能 JSON/JSONL 文件。

3. 验证并同步官方网关 · 勾选下方第三方确认并点「连接并同步」，奇异点将直连腾讯音乐官方接口域名（`https://a.y.qq.com` / `https://y.qq.com`）拉取日/周/月聚合听歌统计、个性化推荐与指定歌单元数据。

4. 区分官方版与社区版 · 本连接器为腾讯音乐官方技能通道，官方接口仅返回聚合听歌统计、推荐与公开歌单元数据，不提供逐首完整播放流水；如需离线导入自己完整收藏歌单，请另选「QQ 音乐歌单（社区版）（`qq-music-community`）」配合开源 `qq-music-cli` 本地导出。

## 隐私与安全

- 官方通道说明：基于腾讯音乐官方 `qqmusic-skills` 接口（`https://y.qq.com/n/ryqq_v2/qqmusic_skills`，接口域名 `https://a.y.qq.com` / `https://y.qq.com`）或官方技能本地导出，严格只读，不修改歌单、不控制播放。
- 数据边界透明：聚合听歌统计、个性化推荐与歌单元数据三类记录严格隔离标注，奇异点绝不将推荐曲目混作已听历史，也不编造逐首播放记录。
- 凭据与合规安全：API Key 仅存本机 macOS 钥匙串；如遇密钥失效、限频或网关版本升级提示（`qq_music_upgrade`），奇异点会保留旧快照并给出清晰指引，随时可在官方页面吊销密钥。
