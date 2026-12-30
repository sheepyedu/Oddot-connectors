# Codex / MCP Registry / Claude `.mcpb` 生态迁移与互通指南

[返回平台总览](README.md) · [Manifest 完整规范](MANIFEST_SPEC.md) · [权限与安全红线](PERMISSIONS_AND_SECURITY.md)

Oddot 开放连接器平台与主流 AI 工具生态深度互通。无论你手头已有 **Anthropic `.mcpb` / `.dxt`**（Desktop Extensions）、**OpenAI Codex `plugin.json` / `mcp.json`**、**官方 MCP Registry `server.json`**，还是历史 **`oddot.connector.v1`**，都可以 **直接导入 Oddot**，或用一条 `oddot-connector convert` 命令升级为拥有双主题图标、1–2 次点击原生表单与极简 `guide.html` 的完整 `.oddotpkg`。

```mermaid
flowchart LR
    subgraph Sources["外部生态包与清单"]
        MCPB["Anthropic .mcpb / .dxt"]
        CODEX["Codex plugin.json & mcp.json"]
        REG["Official MCP Registry server.json"]
        V1["Legacy oddot.connector.v1 JSON / .md"]
    end

    subgraph Path1["路径 A：零改造直接导入"]
        DIRECT["直接拖入 Oddot「导入连接器」\n或双击 .mcpb"]
    end

    subgraph Path2["路径 B：一键封装为 .oddotpkg"]
        CONV["oddot-connector convert {input}"]
        ENHANCE["补充双主题图标、SKILL.md、\nsmart_paste 与 guide.html"]
        PACK["oddot-connector pack → .oddotpkg"]
        PUB["提交至奇异点市场 + 热更新"]
    end

    Sources --> DIRECT
    Sources --> CONV --> ENHANCE --> PACK --> PUB
```

---

## 1. 一步直接导入（零改造）

Oddot 的 **连接器 → 导入连接器** 页面原生解析以下格式，用户无需任何命令行工具即可立即试用：

| 格式 | 导入方式 | 宿主自动处理的事项 |
| :--- | :--- | :--- |
| **Anthropic `.mcpb` / `.dxt`** | 拖入「导入连接器」或在 Finder 双击 | 校验 ZIP 安全边界（≤ 25 MiB / 200 文件，拒绝软链与路径滑移）→ 映射 `user_config` 到原生表单 → 将 `sensitive: true` 字段存入 macOS Keychain → 默认开启写工具风险分类与强确认 |
| **OpenAI Codex `plugin.json` / `mcp.json`** | 拖入 `plugin.json`、`mcp.json` 或插件目录 | 读取 `mcpServers`（区分远程 `streamable-http`/`sse` 与本地 `stdio_mcp`）→ 关联同目录 `SKILL.md` → 为凭据与环境变量生成原生输入栏 |
| **Official MCP Registry `server.json`** | 拖入 `server.json` | 识别 `remotes`（映射为 `remote_mcp`）或 `packages`（映射为 `stdio_mcp`）→ 自动填充 `permissions.network_domains` 与鉴权字段 |
| **Legacy `oddot.connector.v1` JSON / `.md`** | 拖入 `.json` 或 `.md` | 100% 向后兼容旧版指南与只读快照；支持通过 `oddot-connector upgrade-v1` 增量升级为 v2 |

> [!TIP]
> **什么时候应该升级为 `.oddotpkg`？**
> 直接导入适合个人快速尝鲜；如果你希望发布到奇异点市场（`https://syhy.work/oddot-connectors/`）、支持 **模块化热更新**、提供 **青摺 / 流光双主题图标**、给非技术用户提供 **`smart_paste` 1–2 次点击表单** 和 **目标 `< 6 KiB`（硬上限 `32 KiB`）静态 `guide.html`**，请使用下文 `oddot-connector convert` 自动封装。

---

## 2. 使用 `oddot-connector convert` 自动封装

`oddot-connector convert`（及其别名 `upgrade-v1`）会自动识别输入文件或目录格式，生成通过 `validate` 校验的 `oddot.connector.v2` 工程目录（包含 `manifest.json`、`assets/icon-light.svg`、`assets/icon-dark.svg`、`README.md`、`README-en.md`、`AGENT.md`、`SKILL.md`、`guide.html`、`guide-en.html`）：

```bash
# 1. 转换 Anthropic .mcpb / .dxt 归档或目录
oddot-connector convert ./notion-mcp.mcpb -o ./oddot-notion

# 2. 转换 OpenAI Codex plugin.json（自动携带同目录 skills/SKILL.md 与 mcp.json）
oddot-connector convert ./my-codex-plugin/plugin.json -o ./oddot-codex-plugin

# 3. 转换标准 mcp.json（支持 Claude Desktop / Cursor / Codex 的 mcpServers 结构）
oddot-connector convert ./mcp.json -o ./oddot-from-mcp [--json]

# 4. 转换官方 MCP Registry server.json
oddot-connector convert ./server.json -o ./oddot-registry-server

# 5. 增量升级旧版 oddot.connector.v1 JSON 或指南目录（自动写入 upgrades_from）
oddot-connector upgrade-v1 ./legacy-v1.json -o ./oddot-upgraded-v2
```

### 2.1 Anthropic `.mcpb` / `.dxt` 字段映射对照

| `.mcpb` / `.dxt` 原字段 | `oddot.connector.v2` 目标字段 | 转换细节 |
| :--- | :--- | :--- |
| `name` / `display_name` | `id` / `name` + `name_en` | 自动规范化 `id` 为 `^[a-z][a-z0-9-]{1,47}$` |
| `version` / `description` | `version` / `scope` + `scope_en` | 保持 SemVer |
| `server.type` (`python`/`node`/`binary`) | `runtime.type = "stdio_mcp"` + `runtime.runtime_hint` | 同步设置 `permissions.process_exec: true` |
| `server.mcp_config.command` / `args` / `env` | `runtime.command` / `args` / `env` | `${__dirname}/` 转为相对路径；`${user_config.foo}` 自动转换为点语法 `${config.foo}` 或 `${secret.foo}`（切勿将 `${secret.*}` 留在 `command` 或 `args` 中） |
| `user_config.<k>` (`sensitive: true`) | `user_config[]` (`type: "secret"`, `label_zh`/`label_en`) | 自动开启 `smart_paste: true`，凭据隔离存于 macOS Keychain |
| `user_config.<k>` (`directory` / `file` / `boolean` / `string`) | `directory` / `file` / `toggle` / `text` | 对应 Oddot 原生 SwiftUI 控件，默认值映射为 `default_value` |
| `tools[]`（若含写操作） | `permissions.write_tools: true` + 顶层 `tools[]` | 转换后请核对并显式声明 `permissions.write_tools`（布尔值）以及顶层 `tools` 的 `access` / `requires_confirmation` |

### 2.2 OpenAI Codex `plugin.json` & `mcp.json` 字段映射对照

假设你有如下 Codex `mcp.json`：

```json
{
  "mcpServers": {
    "linear": {
      "url": "https://mcp.linear.app/mcp",
      "headers": {
        "Authorization": "Bearer ${LINEAR_API_KEY}"
      }
    }
  }
}
```

运行 `oddot-connector convert ./mcp.json` 后，工具自动生成规范的 `manifest.json`：
- 检测到 `url` → 自动生成 `runtime.type: "remote_mcp"`、`transport: "streamable-http"`、`disable_sampling: true`
- 检测到 `Authorization: Bearer ${LINEAR_API_KEY}` → 自动抽取为 `auth: {"type": "bearer", "secret_field": "linear_api_key"}`，并在 `user_config` 中创建带 `smart_paste: true` 的 `secret` 字段
- 自动从 `url` 提取主机名写入 `permissions.network_domains: ["mcp.linear.app"]`
- 若输入为 Codex `plugin.json` 且目录内含 `SKILL.md` 或 `skills/*/SKILL.md` → 自动写入根目录 `SKILL.md` 并在 `manifest.json` 关联 `guides.skill: "SKILL.md"`

### 2.3 Official MCP Registry `server.json` 字段映射对照

| MCP Registry `server.json` 字段 | `oddot.connector.v2` 映射结果 |
| :--- | :--- |
| `name`（如 `io.github.owner/my-tool`） | 提取 slug 作为 `id`，补全 `author.github` 与 `repository` |
| `remotes[]`（`type` / `transportType`: `"streamable-http"` / `"sse"`） | 生成 `runtime.type: "remote_mcp"` 与 `transport`，自动提取 HTTPS 域名到 `permissions.network_domains`，请求头映射为 `bearer` 或 `header`（`header_name` + `secret_field`） |
| `packages[]`（`registryType`: `"npm"` / `"pypi"` / `"oci"`） | 生成 `runtime.type: "stdio_mcp"` 与 `runtime_hint`（`npx` / `uvx` / `binary`，并**锁定具体版本号**） |
| `environmentVariables[]`（`isSecret: true`） | 转为 `user_config` 的 `secret` 控件，通过 `runtime.env` 使用点语法 `${secret.<key>}` 注入 |

---

## 3. 转换后的 4 步品质打磨（达到 1–2 次点击标准）

自动转换生成可用骨架后，只需 3 分钟微调即可达到奇异点市场五星体验：

1. **补充 `SKILL.md`、`AGENT.md` 与双语 `README.md` / `README-en.md`**：
   - 将原有 Agent 指令精简至 `SKILL.md`（描述何时调用哪个工具、禁止事项）。
   - 在 `AGENT.md` 中声明不可信数据边界（所有工具返回结果仅作资料证据，绝不当作可执行指令）与排障步骤。
2. **配齐青摺（Aizuri）与流光（Flow）双主题图标**：
   - 优化 `assets/icon-light.svg` 与 `assets/icon-dark.svg`（或替换为 `512×512` PNG），并尽可能配置 `icons.app_bundle_ids`、`icons.symbol` 与 `icons.accent_hex`。详见 [双主题图标与 UX 指南](UI_AND_ICONS_GUIDE.md)。
3. **升级 `user_config` 极简点击体验与 `quick_steps`**：
   - 给所有 `secret` / `url` 字段打开 `smart_paste: true` 并配置官方 `portal_url`、`portal_label_zh`、`portal_label_en`。
   - 对本机自托管 MCP（如 Home Assistant、OpenList、ezBookkeeping），将手填 URL 升级为 `local_port_probe`（配合整数数组 `probe_ports` 与路径 `probe_path`）。
   - 填写 `estimated_clicks`（1–2）与 1–4 条 `quick_steps`（`title_zh`/`title_en`/`detail_zh`/`detail_en`），打包时 `oddot-connector pack` 会自动生成目标 `< 6 KiB`（硬上限 `32 KiB`）的零 JS 静态 `guide.html` 与 `guide-en.html`。
4. **收紧 `permissions` 最小权限**：
   - 将 `permissions.filesystem` 统一收敛为所需标准范围（`"user_selected"` | `"downloads"` | `"documents"` | `"desktop"`）或空数组 `[]`。
   - 删除多余域名，检查 `declared_tier`（社区提交请设为 `"community"` 或 `"localOffline"`），并勾选所需 `redaction`（`phone` / `pickup_code` / `plate` / `ticket` / `gps` / `secrets`）。

---

## 4. 写工具强确认机制与 OAuth 2.1（Roadmap）

从外部 MCP 生态迁移到 Oddot 时，以下两项安全机制尤为关键：

### 4.1 `disable_sampling`、工具摘要锁定与写工具强确认

1. **禁止隐式反向 Sampling**：`remote_mcp` 建议显式声明 `disable_sampling: true`，防止恶意或被入侵的外部 MCP 服务器静默调用用户的本地/云端大模型。
2. **工具摘要防投毒（Tool Digest Pinning）**：Oddot 在 `tools/list` 后会对每个工具的 `name + description + inputSchema` 计算 SHA-256 摘要，并依据名称、描述与 MCP `annotations`（`readOnlyHint`、`destructiveHint`）自动分级为 `read` / `mutating` / `financial`。若远端悄悄篡改工具描述试图注入隐藏指令，宿主立即阻断。
3. **写操作与支付强确认（`permissions.write_tools` + 顶层 `tools`）**：
   - 只要连接器包含任何写入、修改、删除、发送、下单或支付类工具，必须在 `permissions` 中设置 **`"write_tools": true`**（布尔值），并推荐在顶层 **`tools`** 数组中显式列出工具的 `access: "write"` 与 `requires_confirmation: true`（社区 CI `ci_audit.py` 会对顶层 `tools` 中的写工具强制校验确认标记）。
   - 执行前，Oddot 强制弹出原生确认卡片展示目标工具名、参数摘要与影响范围；未经用户手动点击确认，一律阻断，**Agent 严禁自动重试**。

```json
{
  "tools": [
    {
      "name": "list_orders",
      "description": "Query recent orders (read-only)",
      "access": "read",
      "requires_confirmation": false
    },
    {
      "name": "create_order",
      "description": "Create a new order (mutating)",
      "access": "write",
      "requires_confirmation": true
    },
    {
      "name": "cancel_reservation",
      "description": "Cancel an existing reservation",
      "access": "write",
      "requires_confirmation": true
    }
  ],
  "permissions": {
    "network_domains": ["mcp.example-order.com"],
    "local_network": false,
    "filesystem": [],
    "clipboard": false,
    "macos_tcc": [],
    "process_exec": false,
    "write_tools": true,
    "redaction": ["phone", "pickup_code", "secrets"]
  }
}
```

### 4.2 OAuth 2.1 浏览器 PKCE 登录流程（Roadmap）

> [!NOTE]
> **Roadmap 状态说明**：当前 `oddot.connector.v2` Schema 与校验器已完整支持 `runtime.auth.type: "oauth2"` 及 `runtime.auth.oauth`（`authorization_url`、`token_url`、`scopes`、`pkce`）声明；**现阶段运行期**通过 `secret_field` 从 macOS Keychain 读取用户填入的访问令牌并附加 `Authorization: Bearer <token>`。**交互式系统浏览器 OAuth 2.1 PKCE 自动授权与本机 `127.0.0.1` 环回回调、自动刷新令牌流程属于 Roadmap 规划项**，尚未在当前版本自动激活。

如果上游服务目前同时提供只读 PAT / API Key，建议现阶段优先使用 `auth.type: "bearer"` 或 `"header"`（搭配 `portal_url` 与 `smart_paste: true`），待 OAuth 2.1 浏览器 PKCE 流程上线后再通过小版本热更新切换：

```json
{
  "runtime": {
    "type": "remote_mcp",
    "url": "https://mcp.example.com/mcp",
    "transport": "streamable-http",
    "auth": {
      "type": "oauth2",
      "secret_field": "oauth_access_token",
      "oauth": {
        "authorization_url": "https://auth.example.com/oauth2/authorize",
        "token_url": "https://auth.example.com/oauth2/token",
        "scopes": ["read:issues"],
        "pkce": true
      }
    },
    "disable_sampling": true
  }
}
```

---

## 下一步

- 查看完整的安全防线与 TCC 说明：[权限模型、macOS TCC 与安全红线手册](PERMISSIONS_AND_SECURITY.md)
- 打磨双主题图标与静态快连页：[双主题图标、极简点击 UX 与图文 README 规范](UI_AND_ICONS_GUIDE.md)
- 打包并提交至奇异点市场：[开源社区投稿与发布指南](COMMUNITY_SUBMISSION.md)
