# Linear

读取你有权限查看的议题、状态、描述和更新日期。

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://linear.app/settings/api

## 操作步骤

![Linear 接入流程](../../GuideImages/linear/zh-Hans.svg)

![奇异点实机配置界面](../../GuideImages/linear/ui-zh.png)

1. Linear · 登录 https://linear.app/settings/api 打开 Security & access。

2. Linear · 创建个人 API key，仅给读取权限并限定团队。复制后妥善保管，组织禁用时联系管理员。

3. Oddot · 进入 Linear，粘贴个人 API key 或已授权的 OAuth 访问令牌。接口地址已固定。

4. Oddot · 点连接并核对议题数。按最后更新排序，最多读取 1000 条。失效时在 Linear 撤销旧密钥并重新绑定。

> 快捷操作提示：凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

默认每 20 分钟在 Oddot 运行时更新。开启「用于 Oddot」后，相关记录可用于检索、整理和复盘，可能发送给所选模型。可在详情页暂停或断开。
