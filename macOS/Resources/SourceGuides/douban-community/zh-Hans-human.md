# 豆瓣书影音（社区版）

本地书影音 CSV/JSON 归档与公开 RSS 增量合并（社区版）

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：社区第三方 · **预计点击**：约 2–3 次 · **开源参考**：https://github.com/cosformula/douban-sync-skill

## 操作步骤

![豆瓣书影音（社区版） 接入流程](../../GuideImages/douban-community/zh-Hans.svg)

![奇异点实机配置界面](../../GuideImages/douban-community/ui-zh.png)

1. 准备本地书影音归档 · 双击工具包里的「一键同步豆瓣书影音(社区版).command」，将你已有的豆瓣书影音 CSV / JSON / JSONL 导出文件（支持 `cosformula/douban-sync-skill` 等社区导出格式）整理到 `~/Documents/Oddot-Imports/douban-community/`，或按提示拉取你的公开 RSS。

2. 奇异点填写路径或合并规则 · 打开豆瓣书影音（社区版）详情页，选择本机文件或归档文件夹；如需自动合并最新公开动态，可在下方两个独立输入框分别指定「本地归档路径」（自动检测或拖拽）与「公开豆瓣 RSS 链接」（如 `https://www.douban.com/feed/people/<你的ID>/interests`，奇异点自动拼接）。

3. 无损去重与增量合并 · 点「连接并同步」，奇异点会统一映射书籍、影视、音乐、游戏的条目 ID、状态（想看/在看/看过/想读/读过等）、1–5 星评分、短评与标签；公开 RSS 仅增量新增或更新条目，绝不删除历史本地归档记录。

4. 核对与按需启用 · 确认同步条数和近期记录无误后，再按需开启「用于奇异点」，即可在首页对话按主题、评分或短评回忆你的历年书影音足迹。

> 快捷操作提示：打开窗口自动检测 `~/Documents/Oddot-Imports/douban-community/`；支持直接拖拽文件或目录到窗口；也可双击指南包中的 `一键同步豆瓣书影音(社区版).command` 一键整理。

## 隐私与安全

- 第三方 / 社区连接器声明：本连接器为第三方社区归档适配（参考开源项目 `cosformula/douban-sync-skill`），并非豆瓣官方 API。
- 本地归档模式完全离线：零账号登录、不采集也不保存任何 Cookie 或密码，零账号封禁风险；支持 UTF-8 / GB18030，拒绝符号链接并限制单文件不超过 64 MiB。
- 公开 RSS 严格白名单：联网模式仅允许 HTTPS 访问 `www.douban.com` 下的 `/feed/people/<uid>/interests` 路径，禁止跳转重定向且限制单次响应不超过 8 MiB。
- 合规与防绕过：绝不尝试绕过验证码、反爬校验或登录拦截；若公开 RSS 触发限频或校验墙，连接器会立即停止报错并保留上一次的本地缓存。
