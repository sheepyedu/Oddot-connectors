# GitHub 官方远程 MCP

通过 GitHub 官方 Streamable HTTP MCP 端点（`https://api.githubcopilot.com/mcp/`），让 Oddot 安全检索你的仓库、Issue 与 PR 动态。

## 2 次点击快速接入

1. 点击配置栏旁的「创建 GitHub 令牌」，生成仅包含只读权限的 Fine-Grained PAT。
2. 将令牌粘贴到 Oddot（支持智能粘贴完整 `mcpServers` JSON），点击连接即可。

## 安全与隐私说明

- 仅允许访问精确白名单域名 `api.githubcopilot.com`，且强制 HTTPS。
- 令牌仅保存在 macOS 钥匙串，绝不写入快照数据库或日志。
- 默认禁用反向 Sampling（`disable_sampling: true`）且关闭写工具权限。
