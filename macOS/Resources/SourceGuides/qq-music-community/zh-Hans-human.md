# QQ 音乐歌单（社区版）

离线导入社区 qq-music-cli 导出的个人歌单与收藏（只读）

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：社区第三方 · **预计点击**：约 2–3 次 · **开源项目**：https://github.com/jinhuang712/qq-music-cli

## 操作步骤

![QQ 音乐歌单（社区版） 接入流程](../../GuideImages/qq-music-community/zh-Hans.svg)

![奇异点实机配置界面](../../GuideImages/qq-music-community/ui-zh.png)

1. 区分官方版与社区版 · 本连接器为第三方社区版，用于离线导入你在奇异点外通过开源工具 `qq-music-cli`（https://github.com/jinhuang712/qq-music-cli）导出的个人歌单/收藏，或标准 JSON/CSV/M3U8 歌单文件。若你希望用官方密钥获取听歌统计与推荐，请改用官方「QQ 音乐（`qq-music`）」连接器。

2. 运行社区一键导出助手 · 双击指南包中的 `一键导出QQ音乐歌单(社区版).command`，按提示导出到 `~/Documents/Oddot-Imports/qq-music-community/`（内含 `sample-qq-music-community.json` 可离线试看）。

3. 奇异点自动检测或拖拽导入 · 打开「QQ 音乐歌单（社区版）」详情页：导入目录内的歌单文件会自动检测，也可直接拖拽 JSON/CSV/M3U8 文件到窗口或点「选择文件/目录」。奇异点绝不索取 QQ 音乐密码或 Cookie。

4. 本地离线去重索引 · 勾选第三方确认并点「连接并同步」，奇异点按「歌曲 MID/ID + 歌单 ID」自动去重，索引歌名、歌手、专辑、歌单与时长。

## 隐私与安全

- 社区第三方声明：本连接器导入外部开源工具 `jinhuang712/qq-music-cli` 生成的本地文件，并非腾讯音乐官方 API；社区工具依赖非官方接口，可能随时变更或受平台条款约束。
- 纯本地离线只读：奇异点本身对本连接器零联网、不存密码或 Cookie、不控制播放也不修改歌单；若外部导出过程触发登录验证，脚本会干净退出并保留旧文件。
- 文件防护：拒绝软链接及超过 64 MiB 的文件，兼容 UTF-8 与 GB18030 编码；随时可断开清空本机歌单索引。
