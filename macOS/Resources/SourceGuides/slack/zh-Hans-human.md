# Slack

读取你授权的一个频道中的历史文字消息。

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://api.slack.com/apps

## 操作步骤

![Slack 接入流程](../../GuideImages/slack/zh-Hans.svg)

![奇异点实机配置界面](../../GuideImages/slack/ui-zh.png)

1. Slack · 打开 https://api.slack.com/apps 新建应用，选定工作区。

2. Slack · 在 OAuth & Permissions 里为公开频道添加 channels:history，私有频道用 groups:history，单聊或多人私聊分别用 im:history 或 mpim:history。只选需要的权限。

3. Slack · 安装到工作区，把应用加入目标频道，复制频道链接和 OAuth Token。

4. Oddot · 粘贴频道链接或 ID 和令牌。点连接，确认数量和时间。此接口只读取频道历史，未单独抓取每个讨论串。

5. Oddot · 如果提示限频，稍后再同步并适当延长间隔。缺少 scope 时重新安装应用并更换令牌。

> 快捷操作提示：凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

默认每 20 分钟在 Oddot 运行时更新。开启「用于 Oddot」后，相关记录可用于检索、整理和复盘，可能发送给所选模型。可在详情页暂停或断开。
