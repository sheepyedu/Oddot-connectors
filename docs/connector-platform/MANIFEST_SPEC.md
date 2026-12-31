# `oddot.connector.v2` 完整规范手册（Manifest Specification）

[返回平台总览](README.md) · [5 分钟快速上手](QUICKSTART.md) · [权限与安全红线](PERMISSIONS_AND_SECURITY.md)

本手册定义 Oddot 开放连接器 **`oddot.connector.v2`**（`.oddotpkg`）的权威 Schema（对应 `connectors/open-platform/schemas/oddot-connector-v2.schema.json`）、4 种运行时协议、9 种原生 `user_config` 控件、极简点击与静态 HTML 指南规范、标准 JSONL 同步协议（`oddot.sync.v1`）、模块化热更新元数据以及 `v1 → v2` 增量升级兼容性规范。

---

## 1. `.oddotpkg` 归档格式与硬性限制

`.oddotpkg` 是采用标准 DEFLATE 压缩的确定性 ZIP 归档文件，`oddot-connector init` 生成的标准目录布局如下（图标与指南路径均通过 `manifest.json` 相对路径声明）：

```text
<id>.oddotpkg (ZIP archive)
├── manifest.json            # [必填] 根目录唯一清单文件（UTF-8，无 BOM）
├── assets/
│   ├── icon-light.svg       # [推荐] 浅色主题图标（纯净静态 SVG 或 512×512 PNG）
│   └── icon-dark.svg        # [推荐] 深色主题图标（纯净静态 SVG 或 512×512 PNG）
├── README.md                # [必填] 中文人类阅读接入指南 (guides.human_zh)
├── README-en.md             # [必填] 英文人类阅读接入指南 (guides.human_en)
├── AGENT.md                 # [推荐] Agent 引导与排障指南 (guides.agent_zh / agent_en)
├── SKILL.md                 # [可选] 智能体 Skill 说明 (guides.skill)
├── guide.html               # [自动生成/推荐] 极简离线中文快连 HTML (guides.quick_html_zh)
├── guide-en.html            # [自动生成/推荐] 极简离线英文快连 HTML (guides.quick_html_en)
├── images/                  # [可选] 指南内相对路径引用的静态配图（SVG/PNG/WebP）
├── adapter/                 # [按需] stdio_mcp (server.py) 或 sync_command (sync.py) 适配器
└── samples/                 # [推荐] 脱敏离线样例数据（供 oddot-connector test 与 CI 验证）
```

### 包体积与安全边界

| 限制项 | 上限 / 规则 | 说明 |
| :--- | :--- | :--- |
| 社区 PR 策略上限（`ci_audit.py`） | **≤ 10 MiB / ≤ 200 文件**（单文件 ≤ 2 MiB，`manifest.json` ≤ 256 KiB） | 社区提交 PR 强制门禁，拒绝二进制可执行文件（ELF/Mach-O/PE） |
| macOS 宿主与 Runner 包上限 | **≤ 25 MiB / ≤ 200 文件**（解压后总字节数与条目上限一致） | 本地直接拖入/双击 `.oddotpkg` 及 Runner 解压校验硬天花板，防范 ZIP Bomb |
| 归档条目路径 | 禁止绝对路径（`/`）、父目录遍历（`..`）、反斜杠（`\`）与软链接条目 | 立即拒绝（ZIP-Slip 防护） |
| 极简静态 `guide.html` / `guide-en.html` | **目标 < 6 KiB**（超 6 KiB 发出警告），**硬上限 32 KiB**（超限报错） | 零 `<script>`、零内联事件、零 `<iframe>`/`<object>`/`<embed>`、零外链资源 |
| 硬编码凭据扫描 | 禁止私钥、`sk-`、`gh[pousr]_`、`github_pat_`、`xox*`、`AKIA`、`AIza` 等真实凭据 | 静态校验与 CI 直接拒绝 |

---

## 2. `manifest.json` 顶层字段全表

| 字段 | 类型 | Schema 必填 | 说明与校验规则 |
| :--- | :--- | :---: | :--- |
| `format` | `string` | 是 | 固定值 `"oddot.connector.v2"` |
| `schema_version` | `integer` | 是 | 固定整数 `2` |
| `id` | `string` | 是 | 唯一小写连接器 slug，必须匹配 `^[a-z][a-z0-9-]{1,47}$`，且不能使用保留名（`oddot`/`system`/`local`/`wechat`/`default`/`open`/`account`/`accounts`/`builtin`/`core`）或保留前缀（`open-`/`local-`/`account-`/`community-`）。宿主挂载后的运行时隔离 ID 为 **`open-<id>`** |
| `version` | `string` | 是 | 语义化版本号 SemVer（如 `"1.2.0"`、`"1.2.1-beta.1"`），用于 `index-v2.json` 模块化热更新比对 |
| `name` | `string` | 是 | 中文展示名称（1–60 字符） |
| `name_en` | `string` | 是 | 英文展示名称（1–60 字符） |
| `scope` | `string` | 是 | 中文数据/能力范围一句话摘要（1–90 字符） |
| `scope_en` | `string` | 是 | 英文数据/能力范围一句话摘要（1–90 字符） |
| `author` | `object` | 是 | 作者信息：`{ "name": string (必填, 1–80), "url"?: httpsUrl, "github"?: GitHub handle }` |
| `homepage` | `string` | 否 | 服务官网或项目主页 `https://` URL |
| `repository` | `string` | 否 | 开源仓库 `https://` URL（社区提交推荐填写） |
| `license` | `string` | 否 | SPDX 许可证标识（1–64 字符，如 `"MIT"`、`"Apache-2.0"`） |
| `category` | `string` | 是 | 六大领域枚举之一：`office` \| `mapsTravel` \| `commerceLife` \| `socialMedia` \| `financeBills` \| `smartHealth` |
| `declared_tier` | `string` | 是 | 信任层级申报：`official` \| `localOffline` \| `community`。**社区 PR 仅可使用 `"community"` 或 `"localOffline"`**（`"official"` 仅限官方维护者审批授予） |
| `keywords` | `string[]` | 否 | 中英文搜索关键词数组（最多 24 项，每项 1–40 字符，去重） |
| `icons` | `object` | 否（社区必填） | 图标配置（`light`、`dark`、`symbol`、`accent_hex`、`app_bundle_ids`） |
| `guides` | `object` | 否（社区必填） | 指南文件映射（`human_zh`、`human_en`、`agent_zh`、`agent_en`、`skill`、`quick_html_zh`、`quick_html_en`） |
| `estimated_clicks` | `integer` | 否（社区必填） | 预计完成接入所需点击次数（`1`–`10`，强烈推荐 **`1`–`2`**） |
| `quick_steps` | `object[]` | 否（社区必填） | `1`–`4` 条极简可视化快连步骤，供详情页顶栏卡片与 `pack` 生成 `guide.html` |
| `hot_update` | `object` | 否 | 热更新元数据：`{ "channel"?: "catalog" \| "custom", "min_app_version"?: "0.11.0" }` |
| `upgrades_from` | `string[]` | 否 | 增量升级兼容：声明可平滑接管的旧 `v1` 连接器 ID 列表（最多 16 项，匹配 `id` 正则） |
| `tools` | `object[]` | 否 | 可选顶层工具清单声明：`[{"name": string, "description"?: string, "access"?: "read" \| "write", "requires_confirmation"?: boolean}]` |
| `runtime` | `object` | 是 | 运行时执行定义，4 种 `runtime.type` 之一（`remote_mcp` \| `stdio_mcp` \| `declarative` \| `sync_command`） |
| `user_config` | `object[]` | 否 | 声明式原生 SwiftUI 表单字段列表（最多 32 项，9 种控件类型），默认 `[]` |
| `permissions` | `object` | 是 | 显式最小权限声明（8 个字段全部必填），同时作为热更新 Permission Diff 基准 |

### 2.1 `category` 六大领域枚举

| 枚举值 | 中文标签 | 英文标签 | 市场筛选 SF Symbol |
| :--- | :--- | :--- | :--- |
| `office` | 办公与笔记 | Work & Notes | `doc.text` |
| `mapsTravel` | 地图与出行 | Maps & Travel | `map` |
| `commerceLife` | 电商与生活 | Shopping & Life | `bag` |
| `socialMedia` | 内容与社交 | Social & Media | `sparkles` |
| `financeBills` | 财务与账单 | Finance & Bills | `yensign.circle` |
| `smartHealth` | 智能与健康 | Smart & Health | `house` |

### 2.2 `icons` 对象字段

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `light` | `string` | 包内相对路径（如 `"assets/icon-light.svg"`），用于浅色模式 |
| `dark` | `string` | 包内相对路径（如 `"assets/icon-dark.svg"`），用于深色模式 |
| `symbol` | `string` | macOS SF Symbols 名称（如 `"map.fill"`），作为缺省或极简回退图标 |
| `accent_hex` | `string` | 品牌主色 6 位 HEX（正则 `^#[0-9A-Fa-f]{6}$`，如 `"#2F5E5B"`） |
| `app_bundle_ids` | `string[]` | 关联本机 macOS 应用 Bundle ID 列表（最多 16 项，如 `["com.flomoapp.mac"]`） |

### 2.3 `guides` 对象与 `quick_steps` 极简快连规范

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `human_zh` | `string` | 中文用户图文接入指南相对路径（默认 `"README.md"`） |
| `human_en` | `string` | 英文用户图文接入指南相对路径（默认 `"README-en.md"`） |
| `agent_zh` | `string` | 中文 Agent 引导、工具契约与排障指南（默认 `"AGENT.md"`） |
| `agent_en` | `string` | 英文 Agent 引导、工具契约与排障指南（默认 `"AGENT.md"`） |
| `skill` | `string` | 兼容 Codex 与智能体工作流的 `SKILL.md` 相对路径 |
| `quick_html_zh` | `string` | 极简自包含中文快连页相对路径（默认 `"guide.html"`，目标 `< 6 KiB`，硬上限 `32 KiB`，零 JS） |
| `quick_html_en` | `string` | 极简自包含英文快连页相对路径（默认 `"guide-en.html"`，目标 `< 6 KiB`，硬上限 `32 KiB`，零 JS） |

`quick_steps` 每项必填 `title_zh`、`title_en`、`detail_zh`、`detail_en`，可选 `action_url`（`https://`）、`action_label_zh`、`action_label_en`（数组长度 `1`–`4`，推荐 `2`–`3` 步）：

```json
{
  "estimated_clicks": 2,
  "quick_steps": [
    {
      "title_zh": "打开官方控制台复制密钥",
      "title_en": "Copy key from official console",
      "detail_zh": "点击直达按钮，在控制台复制只读 API Key 或完整 mcpServers JSON。",
      "detail_en": "Click the portal link and copy your read-only API key or mcpServers JSON.",
      "action_url": "https://console.example.com/keys",
      "action_label_zh": "打开控制台",
      "action_label_en": "Open Console"
    },
    {
      "title_zh": "在 Oddot 一键智能粘贴并连接",
      "title_en": "Smart Paste & Connect in Oddot",
      "detail_zh": "点「智能粘贴」自动填入地址与凭据，再点「连接并同步」即完成。",
      "detail_en": "Click Smart Paste to auto-fill endpoint and token, then click Connect & Sync."
    }
  ]
}
```

### 2.4 占位符语法规则

所有允许插值的字符串字段**仅允许使用点语法**：
- `${config.<key>}`：引用 `user_config` 中的非敏感配置值
- `${secret.<key>}`：引用 macOS Keychain 中的敏感凭据值

> [!CAUTION]
> **严禁**使用冒号语法（如 `${secret:key}`），且**严禁**在 `runtime.command` 或 `runtime.args` 中使用 `${secret.*}`（`stdio_mcp` 请将 `${secret.key}` 放入 `runtime.env`，`sync_command` 通过 `stdin` 的 `secrets` 对象接收）。

### 2.5 可选顶层 `tools` 声明

当连接器暴露写入或敏感工具时，可在顶层声明 `tools` 数组（配合 `permissions.write_tools: true`）供社区 CI 静态审查写操作门禁：

```json
{
  "tools": [
    {
      "name": "list_issues",
      "description": "List repository issues (read-only)",
      "access": "read",
      "requires_confirmation": false
    },
    {
      "name": "create_issue",
      "description": "Create a new issue in a repository",
      "access": "write",
      "requires_confirmation": true
    }
  ]
}
```

---

## 3. `runtime` 四种运行形态完整规范与 JSON 示例

所有运行形态均通过 **`runtime.type`** 区分（`remote_mcp` | `stdio_mcp` | `declarative` | `sync_command`）。

### 3.1 `remote_mcp`（远程 Streamable HTTP / Legacy SSE MCP）

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `type` | `string` | 是 | 固定 `"remote_mcp"` |
| `url` | `string` | 是 | MCP 端点 URL（`https://...` 或 `${config.<key>}`）；公网必须 HTTPS 且命中 `permissions.network_domains`（本地地址需 `permissions.local_network: true`） |
| `transport` | `string` | 是 | `"streamable-http"`（连字符，MCP 2025-06-18 标准）或 `"sse"`（Legacy SSE） |
| `auth` | `object` | 是 | 鉴权对象，详见下方 `runtime.auth` 规范 |
| `disable_sampling` | `boolean` | 否 | 默认强制关闭服务端反向 Sampling，建议显式设为 `true` |
| `cache_ttl_s` | `integer` | 否 | 只读工具调用结果缓存秒数（`0`–`86400`） |
| `default_args` | `object` | 否 | 每次工具调用自动注入的默认参数对象（支持 `${config.key}` 插值） |

#### `runtime.auth` 对象规范

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `type` | `string` | 必填：`"none"` \| `"bearer"` \| `"header"` \| `"query"` \| `"oauth2"` |
| `secret_field` | `string` | 对应 `user_config` 中的 `secret` 字段 `key`（如 `"api_key"`）；宿主自动从 macOS Keychain 读取并注入 |
| `header_name` | `string` | 当 `type == "header"` 时**必填**（如 `"X-API-Key"`，正则 `^[A-Za-z0-9-]+$`） |
| `query_param` | `string` | 当 `type == "query"` 时**必填**（如 `"key"`，正则 `^[A-Za-z0-9_.-]+$`） |
| `oauth` | `object` | 当 `type == "oauth2"` 时**必填**：`{ "authorization_url": httpsUrl, "token_url": httpsUrl, "scopes": string[], "pkce"?: boolean }` |

`query` 鉴权示例：

```json
{
  "runtime": {
    "type": "remote_mcp",
    "transport": "streamable-http",
    "url": "https://mcp.example-maps.com/mcp",
    "auth": {
      "type": "query",
      "query_param": "key",
      "secret_field": "api_key"
    },
    "disable_sampling": true,
    "cache_ttl_s": 300,
    "default_args": {
      "city": "${config.default_city}"
    }
  }
}
```

`oauth2` 声明示例（**Roadmap 说明**：Schema 已完整定义 `runtime.auth.oauth`，当前运行期通过 `secret_field` 将钥匙串中已保存的访问令牌作为 `Bearer` 发出；交互式系统浏览器 **OAuth 2.1 PKCE 自动登录流程** 处于 **Roadmap 规划中**）：

```json
{
  "auth": {
    "type": "oauth2",
    "secret_field": "oauth_access_token",
    "oauth": {
      "authorization_url": "https://auth.example.com/oauth2/authorize",
      "token_url": "https://auth.example.com/oauth2/token",
      "scopes": ["read:issues", "read:projects"],
      "pkce": true
    }
  }
}
```

> [!IMPORTANT]
> 所有 `remote_mcp` 工具列表在握手时均会计算 **SHA-256 Tool Digest**（基于 `name`、`description` 与规范化 `inputSchema`）。若远端工具定义发生未预期漂移，宿主会拦截调用并提示重新核验，防范 MCP Tool Poisoning / Rug-Pull 攻击。

---

### 3.2 `stdio_mcp`（本机子进程 JSON-RPC 2.0 MCP）

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `type` | `string` | 是 | 固定 `"stdio_mcp"`（须同时声明 `permissions.process_exec: true`） |
| `command` | `string` | 是 | 固定命令名 `python3`、`node`、`npx`、`uvx`，或包内可执行文件的相对路径。禁止使用绝对路径或动态占位符 |
| `args` | `string[]` | 否 | 启动参数数组（最多 64 项）；允许 `${config.key}`，**严禁将 `${secret.key}` 放入 `command` 或 `args`** |
| `cwd` | `string` | 否 | 包内相对工作目录（默认连接器安装根目录，禁止 `..` 与软链） |
| `env` | `object` | 否 | 注入子进程的隔离环境变量键值表，支持 `${config.key}` 与 `${secret.key}` |
| `runtime_hint` | `string` | 否 | 运行时提示枚举：`"python"` \| `"node"` \| `"npx"` \| `"uvx"` \| `"binary"` |
| `cache_ttl_s` | `integer` | 否 | 工具缓存秒数（`0`–`86400`） |

完整 JSON 示例：

```json
{
  "runtime": {
    "type": "stdio_mcp",
    "runtime_hint": "uvx",
    "command": "uvx",
    "args": ["mcp-server-sqlite==0.6.2", "--db-path", "${config.db_file}"],
    "cwd": ".",
    "env": {
      "READ_ONLY": "true",
      "API_TOKEN": "${secret.api_token}"
    },
    "cache_ttl_s": 120
  }
}
```

> [!WARNING]
> 使用 `npx` 或 `uvx` 时，**务必固定精确版本号**（如 `@scope/pkg@1.4.2` 或 `pkg==0.6.2`），避免供应链漂移导致用户机器执行未审核的最新版本。

#### 子进程启动与消息分帧

`stdio_mcp` 和 `sync_command` 都直接启动子进程（`shell=False`）。`runtime_hint` 只说明运行环境，不会扩展命令白名单。执行 `python3 adapter/server.py` 这类包内脚本时，Runner 使用自己的 Python 解释器并启用 `-I -B`。请在隔离模式下验证依赖导入，避免依赖当前目录或用户的 `PYTHONPATH`。

`stdio_mcp` 的 `file` 和 `directory` 控件应传入现有、可读、类型匹配的绝对路径，目录还须可进入。必填项不能留空。即使能成功列出工具，也要用合成数据执行一次只读调用，确认服务端确实读取了所选文件或目录。

**服务端必须能逐行读取请求。** [公开 Runner](../../macOS/Resources/OddotID/open_connector_runner.py) 的 `StdioMCPClient` 按以下方式收发 JSON-RPC 2.0 消息。

| 方向 | 格式 |
| --- | --- |
| Runner → 服务端 stdin | 每个请求或通知是一行 UTF-8 JSON，以 `\n` 结束。Runner 不发送 `Content-Length` 头，服务端不能等到 EOF 才开始处理。 |
| 服务端 stdout → Runner | 推荐每个响应一行 JSON 并立即刷新缓冲区。也可使用 `Content-Length: N\r\n\r\n` 后接恰好 N 个 UTF-8 正文字节，长度不计头部。调试日志写到 stderr，避免输出大量日志或凭据。 |

#### 版本协商与工具调用

Runner 为每次工具发现或调用启动独立进程。服务端不能依赖前一次 `tools/list` 留下的内存状态。以下是一次列出工具的最小交互，依次为请求、响应、通知、请求、响应。实际通信按上表区分方向。

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"oddot-open-connector","version":"2.0.0"}}}
{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-06-18","capabilities":{"tools":{}},"serverInfo":{"name":"demo","version":"1.0.0"}}}
{"jsonrpc":"2.0","method":"notifications/initialized","params":{}}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":2,"result":{"tools":[{"name":"lookup","description":"Look up a note","inputSchema":{"type":"object"}}]}}
```

- Runner 在 `initialize` 提议 `2025-06-18`。支持该版本时，在 `result.protocolVersion` 返回相同值。当前 Runner 收到成功响应就发送 `notifications/initialized`，不会验证返回版本或改用其他版本重试。仅支持其他版本的服务端应先验证兼容性。客户端声明的能力为空，不要依赖客户端提供采样等回调。
- 通知没有 `id`，无需应答。请求必须回传原数字 `id`，字符串 `"1"` 无法匹配数字 `1`。出现协议错误时返回含同一 `id` 的 JSON-RPC `error` 对象。
- `tools/list` 首次参数为 `{}`。有后续页时返回 `result.nextCursor`，Runner 将它作为下一次请求的 `params.cursor`，最多请求 20 页。常规同步只列出工具并生成目录，CLI 试跑的 `verification: "tool_discovery_only"` 表示尚未执行工具。
- 调用工具时，初始化完成后直接发送 `tools/call`，例如 `{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"lookup","arguments":{}}}`。服务端可返回 `{"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"Found"}]}}`。
- 初始化的等待时间上限为 20 秒，若请求超时更短则用较短值。初始化和列出工具的单条响应上限为 8 MiB。调用工具时，整条响应及 Runner 重新序列化的 `result` 各限 512 KiB。

可参照 [SQLite 示例服务端](../../connectors/open-platform/examples/sqlite-mcp-stdio/adapter/server.py) 的握手与输出代码。示例的 `SQLITE_MCP_FORCE_LSP_FRAMING=1` 只影响响应分帧。

---

### 3.3 `declarative`（零代码声明式同步）

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `type` | `string` | 是 | 固定 `"declarative"` |
| `kind` | `string` | 是 | 数据源类型：`"http_json"` \| `"rss_atom"` \| `"local_file"` \| `"clipboard"` |
| `url` | `string` | 条件必填 | `http_json` 必填，`rss_atom` 可填远程 URL 或留空配合本地 XML；支持 `${config.key}` |
| `method` | `string` | 否 | HTTP 方法：`"GET"`（默认）或 `"POST"` |
| `headers` | `object` | 否 | HTTP 请求头，支持 `${config.key}` / `${secret.key}` |
| `query` | `object` | 否 | URL 查询参数，支持 `${config.key}` / `${secret.key}` |
| `items_path` | `string` | 否 | 点分路径（如 `"highlights"`、`"data.items"`，支持数组下标如 `"data.list[0]"`；**不要**加 `$.` 前缀） |
| `file_extensions` | `string[]` | 否 | `local_file` / 本地 `rss_atom` 允许的**带点前缀**扩展名白名单（如 `[".json", ".csv"]`，正则 `^\.[a-zA-Z0-9]{1,12}$`） |
| `mapping` | `object` | 是 | 字段映射（值均为字段路径字符串或 `{{field}}` 模板）：`id`（必填）、`title`（必填）、`body`（必填）、`time`（可选）、`mine`（可选，**字段名字符串**，如 `"is_mine"`，非布尔值） |
| `redaction` | `string[]` | 否 | 写入快照前自动执行的 PII 脱敏器列表（与 `permissions.redaction` 取并集） |

完整 JSON 示例（`http_json` 接入 NeoDB 风格只读 REST API）：

```json
{
  "runtime": {
    "type": "declarative",
    "kind": "http_json",
    "url": "https://neodb.social/api/me/shelf/complete",
    "method": "GET",
    "headers": {
      "Authorization": "Bearer ${secret.access_token}",
      "Accept": "application/json"
    },
    "query": {
      "page": "1"
    },
    "items_path": "data",
    "mapping": {
      "id": "item.uuid",
      "title": "item.display_title",
      "body": "comment_text",
      "time": "created_time",
      "mine": "is_mine"
    },
    "redaction": ["secrets"]
  }
}
```

---

### 3.4 `sync_command` 与标准 Oddot JSONL Sync Protocol（`oddot.sync.v1`）

当你需要解析复杂文件格式（如 OFD 发票、Excel 账单、ICS 日历、GPX 运动轨迹）、跨页抓取增量 API 或维护同步游标时，使用 `sync_command`。任何能读写标准输入/输出的语言（Python、Node.js、Go、Rust、Swift、Shell）都可以编写适配器。

`runtime` 字段表：

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `type` | `string` | 是 | 固定 `"sync_command"`（须同时声明 `permissions.process_exec: true`） |
| `command` | `string` | 是 | 固定命令名 `python3`、`node`、`npx`、`uvx`，或包内可执行文件的相对路径。禁止使用绝对路径或动态占位符 |
| `args` | `string[]` | 否 | 启动参数数组（最多 64 项；凭据通过 `stdin` 传递，严禁放进 `command` 或 `args`） |
| `runtime_hint` | `string` | 否 | 运行时提示枚举：`"python"` \| `"node"` \| `"shell"` \| `"binary"` |
| `timeout_s` | `integer` | 否 | 适配器子进程的执行秒数上限（`1`–`600`）。省略时沿用 Runner 请求的超时，默认 `60` 秒 |
| `redaction` | `string[]` | 否 | 写入快照前自动执行的 PII 脱敏规则列表 |

完整 `runtime` JSON 示例：

```json
{
  "runtime": {
    "type": "sync_command",
    "runtime_hint": "python",
    "command": "python3",
    "args": ["adapter/sync.py"],
    "timeout_s": 60,
    "redaction": ["phone", "secrets"]
  }
}
```

使用文件选择器时，在 `user_config` 声明 `type: "file"` 的字段，在 `permissions.filesystem` 声明 `user_selected`。适配器从 `config` 的对应键读取路径，自行检查扩展名、大小、路径组件和软链。`sync_command` 的 [Schema](../../connectors/open-platform/schemas/oddot-connector-v2.schema.json) 不接受 `runtime.file_extensions`、`runtime.cwd` 或 `runtime.env`。子进程具有本机执行能力，权限声明不能代替适配器中的访问检查。

#### 标准 Oddot JSONL Sync Protocol（`oddot.sync.v1`）交互时序

```mermaid
sequenceDiagram
    participant Host as Oddot Runner / Swift Host
    participant KC as macOS Keychain
    participant Adapter as sync_command 适配器
    participant DB as snapshot.sqlite3 (原子提交)

    Host->>KC: 读取 open-{id} 对应凭据（仅限 user_config 声明的 secret 键）
    Host->>Adapter: 向 stdin 写入 1 个 oddot.sync.v1 JSON 对象并关闭输入
    Adapter-->>Host: stdout 批次头 batch
    loop 每页零条或多条数据
        Adapter-->>Host: stdout: {"type":"record","id":...,"title":...,"body":...,"time":...,"mine":...}
    end
    opt 增量游标更新
        Adapter-->>Host: stdout: {"type":"cursor","value":"..."}
    end
    alt 结构化错误、非零退出、超时或校验失败
        Host->>Host: 放弃本页，保留上次成功的快照与游标
    else 进程以退出码 0 结束且整页校验通过
        Host->>Host: 执行 permissions.redaction ∪ runtime.redaction PII 脱敏
        Host->>DB: 将事件、变更和游标写入同一临时数据库，再原子替换
    end
```

#### 1) `stdin` 请求载荷（宿主 → 适配器，单条 UTF-8 JSON）

一次进程调用处理一页。读到 EOF 后解析单个对象（Python 可用 `json.load(sys.stdin)`）。输入末尾不保证有换行。Runner 收集子进程的全部输出后再解析，写出一行不代表该行已提交。

```json
{
  "protocol": "oddot.sync.v1",
  "connector_id": "my-connector",
  "scope": "/path/to/selected-input.csv",
  "config": {
    "input_csv": "/path/to/selected-input.csv",
    "include_archived": false
  },
  "secrets": {
    "api_key": "runtime-injected-from-keychain"
  },
  "cursor": "2026-12-28T12:00:00Z",
  "package_dir": "/path/to/installed-package/my-connector"
}
```

- `protocol`：固定 `"oddot.sync.v1"`。
- `connector_id`：连接器清单中的原始 `<slug>`（即 `manifest.id`，例如 `"my-connector"`；**不是** `open-my-connector`）。
- `scope`：范围字符串或用户选中的输入路径（无值时为 `""`）。
- `config`：用户在原生表单填写的非敏感配置键值对象。
- `secrets`：仅包含 `user_config` 中声明为 `type: "secret"` 的键所对应的运行期凭据（**严禁打印到 stdout/stderr 或写入磁盘**）。
- `cursor` 为上次成功提交的游标字符串。初次调用或无法沿用上次身份时为 `null`。适配器必须能从空游标重建数据，重试同一页也应保持相同记录 ID。
- `package_dir`：连接器安装目录绝对路径（便于适配器读取随包静态资源；适配器不得直接写入 `snapshot.sqlite3`，快照由宿主统一原子写入）。

#### 2) `stdout` 响应流（适配器 → 宿主，每行 1 个 UTF-8 JSON 对象）

**每次调用只输出一页，第一行声明一个 `batch`。** 下面一页更新一条记录、撤回另一条记录，并在成功后保存游标。每行独立编码为 JSON，正文里的换行使用 JSON 转义。调试信息只写到 `stderr`，各输出通道均不得泄露凭据。

```jsonl
{"type":"batch","mode":"delta"}
{"type":"record","id":"order-01","title":"咖啡消费小票","body":"美式咖啡 ¥18.00","time":"2026-12-30T08:15:00Z","mine":true}
{"type":"delete","id":"order-02"}
{"type":"cursor","value":"page-7"}
```

**按数据完整性选择模式。** 下面的行为以宿主提供同一来源的上次快照为前提。

| `batch.mode` | 合并与撤回 | 游标 |
| --- | --- | --- |
| `delta` | 按 ID 新增或完整覆盖。只有显式 `delete` 才撤回，空页保留原数据。适合分页。 | 整页成功后保存新值。 |
| `partial` | 只合并已确认的数据，保留其余记录，禁止 `delete`。 | 默认忽略本页新游标。仅在有可靠断点时用 `{"type":"batch","mode":"partial","checkpoint":true}`。 |
| `snapshot` | 全量对账，撤回本页未包含的旧记录，禁止 `delete`。只用于完整结果。 | 整页成功后保存新值。 |

当旧快照非空，且全量结果为空或少于旧记录数的一半时，Runner 要求批次头同时声明 `complete: true` 和准确的 `previous_count`。例如旧快照有 12 条、已确认本次全量结果只有 4 条时，发送 `{"type":"batch","mode":"snapshot","complete":true,"previous_count":12}`。输入对象不提供旧记录总数。无法确认旧总数时，请用 `delta` 同步已确认的变更，或报告错误。**不要用 `snapshot` 发送中间页。**

兼容旧适配器时，若未发送 `batch`，只要输入游标或本页最终游标有一个非 `null`，Runner 就按 `delta` 处理。两者均为 `null` 时按 `snapshot` 处理。新适配器应显式指定模式。

**消息字段和限制**

- `record` 的 `id` 必须是稳定的非空字符串，`title` 与 `body` 分别表示标题和正文。使用账号、来源和原生记录键确定身份。改期、编辑、补充附件时沿用原 ID 并重发完整内容。省略的标题或正文会变成空字符串。每页记录 ID 必须唯一，不能同时更新并删除同一 ID。
- `time` 可选，建议传带时区的 ISO-8601 业务时间。也接受 Unix 秒或毫秒、RFC-2822、`YYYY-MM-DD` 和 `20261230T081500Z` 形式的 ICS 时间。同时给出 `ts` 与 `time` 时优先取 `ts`。纯数字 `YYYYMMDD` 会被当成 Unix 秒。仅传 `YYYY-MM-DD` 时按 UTC 零点解析，在其他时区可能显示为上午或前一天。全天事件建议按事件日期所在时区传入带偏移的当地零点（如 `2027-01-06T00:00:00+08:00`），在标题标注「全天」并在正文保留原日期。当前时间线按时间戳展示，用户跨时区后可据正文确认原日期。无业务时间时可省略，原记录内容未变时会沿用旧时间。勿给每条记录填入本次同步时间。`mine` 可选，推荐布尔值，落库为 `1`、`0` 或 `NULL`。
- `delete` 使用与原记录完全相同的 `id`。撤回不存在的 ID 不产生变更。旧别名 `tombstone` 仍可读取。
- `cursor` 用 `value` 传字符串，按 UTF-8 编码最多 **8,192 字节**。不发送则沿用旧值，显式发送 `{"type":"cursor","value":null}` 可清空（仍受 `partial` 规则约束）。建议在页尾只发一次。旧别名 `state` 仍可读取。
- `media` 必须通过 `record_id` 关联本页的 `record`，详见[媒体与增量协议](MEDIA_AND_SYNC.md)。附件处理失败通常会产生警告，缺少同页父记录则整页失败。
- `warning` 用于非致命问题，例如 `{"type":"warning","message":"Skipped 2 malformed rows"}`。警告不会阻止提交。若遗漏行可能导致误删，请改用 `partial` 或终止本页。
- `tool` 可声明工具，例如 `{"type":"tool","name":"lookup_entry","description":"Lookup entry by ID","inputSchema":{"type":"object"}}`。此消息只提供工具元数据。
- `error` 会使整页失败，即便进程退出码为 0。例如 `{"type":"error","code":"invalid_input","message":"Incomplete export"}`。非零退出、超时、非法 JSONL 或校验失败也不会提交本页。

**容量预算。** 单次调用的 `stdout` 总计最多 **64 MiB**，包括媒体的 Base64、JSON 和换行。按照[增量指南](MEDIA_AND_SYNC.md)，每页最多涉及 5,000 个不同的记录 ID，最多包含 24 个 `media` 请求。当前 Runner 分别检查 `record` 数和删除 ID 数，各自上限为 5,000。需要分页时，按上次已提交的游标继续，失败后重试原页。

#### 3) Oddot 原子落库 SQLite Schema（`snapshot.sqlite3`）

Runner 对标题和正文应用 `permissions.redaction` 与 `runtime.redaction` 的并集。记录 ID、删除 ID、游标和工具定义中若检测到运行期凭据，Runner 会拒绝提交。校验通过后，Runner 将事件和断点写入同一临时数据库（权限 `0600`），再用 `os.replace()` 原子替换目标快照。适配器不直接读写这些表。

```sql
CREATE TABLE events(
  id    TEXT PRIMARY KEY,
  ts    INTEGER,          -- Unix epoch milliseconds (UTC)
  mine  INTEGER,          -- 0, 1, or NULL
  title TEXT,
  body  TEXT
);
CREATE INDEX event_time ON events(ts);
CREATE TABLE checkpoint(binding TEXT, cursor TEXT, mode TEXT);
CREATE TABLE changes(id TEXT PRIMARY KEY, kind TEXT NOT NULL);  -- 本页 insert / update / delete
CREATE TABLE tombstones(id TEXT PRIMARY KEY, removed_at INTEGER);  -- Unix 秒

-- 仅 remote_mcp / stdio_mcp 或输出 tool 事件的 sync_command 生成：
CREATE TABLE mcp_tools(
  name         TEXT PRIMARY KEY,
  description  TEXT,
  input_schema TEXT,
  annotations  TEXT,
  risk         TEXT,      -- 'read' | 'mutating' | 'financial'
  digest       TEXT       -- SHA-256 tool digest
);
```

**验证多轮同步。** `oddot-connector test` 的单次试跑可以检查本页事件和游标。若要验证合并与删除，可直接向[公开 Runner](../../macOS/Resources/OddotID/open_connector_runner.py) 的 stdin 发送 `action: "sync"` 请求。以下为第二轮示意，路径请替换为测试目录，`package_dir` 指向解包后的目录。

```json
{
  "action": "sync",
  "package_dir": "/path/to/test/package",
  "staging_dir": "/path/to/test/run-2",
  "previous": "/path/to/test/run-1/snapshot.sqlite3",
  "config": {"input_csv": "/path/to/test/data.csv"},
  "scope": "/path/to/test/data.csv"
}
```

第一轮省略 `previous`，使用独立输出目录。之后把上一次成功返回的 `snapshot_path` 作为 `previous`，检查 `count`（合并后总数）、`changes`（本页变更计数）和 `cursor`。只传游标无法恢复旧记录。快照绑定连接器 ID、`scope`、非敏感配置和网络域名列表。匹配时优先从快照读取游标。缺少绑定、绑定变化或携带凭据重新授权时，Runner 放弃旧快照并以空游标重建。测试同一来源的修改时应保持路径和配置不变。

#### 4) 标准与 Runner 错误码规范

适配器输出 `{"type":"error","code":"...","message":"..."}` 建议使用简洁机器可读错误码（`[a-z0-9_]`），Runner 本身也会返回以下结构化错误码：

| 错误码 | 含义 | Oddot 处理策略 |
| :--- | :--- | :--- |
| `auth` / `missing_config` | 凭据缺失、过期或必填配置未提供 | 提示用户补充/更新配置与令牌，不覆盖旧快照 |
| `rate` / `http_error` | 上游限频（HTTP 429）或 HTTP 错误 | 停止自动重试，保留既有快照 |
| `domain_not_allowed` / `https_required` / `ssrf_blocked` / `local_network_denied` | 目标地址越出域名白名单、非 HTTPS、触发 SSRF 或未声明 `local_network` | 立即阻断，禁止发出请求 |
| `redirect_blocked` | 超过 3 次重定向或重定向目标不安全 | 立即终止请求 |
| `symlink_rejected` / `path_traversal` | 检测到符号链接或 `..` 路径逃逸 | 拒绝读取或执行 |
| `unsafe_xml` / `invalid_xml` / `invalid_json` / `protocol_error` | XXE/DTD 拦截、格式损坏或 JSONL 语法非法 | 终止本次入库，保留旧快照 |
| `missing_file` / `invalid_source_path` | stdio MCP 缺少必填路径或路径不可用 | 选择现有且可读的普通文件或目录 |
| `batch_limit` | 本页记录数或媒体请求数超限 | 缩小分页并重试，游标不推进 |
| `snapshot_incomplete` | 全量结果大幅减少且未正确确认旧总数 | 核对全量范围和 `previous_count` |
| `invalid_checkpoint` | 提供的旧快照路径不存在或不可用 | 检查上次成功返回的 `snapshot_path` |
| `sensitive_metadata` | 标识、游标或工具元数据中检测到凭据 | 移除敏感内容后重试 |
| `file_too_large` / `response_too_large` | Runner 读取本地文件或同步脚本输出超 64 MiB、远端响应或 stdio 列表超 8 MiB、stdio 工具调用响应超 512 KiB | 缩小输入或分页 |
| `permission_denied` / `extension_not_allowed` | 缺少对应权限声明或文件扩展名不在白名单 | 拒绝执行并提示核对清单 |
| `mcp_error` / `adapter_failed` / `process_exited` | MCP 远端错误或子进程非零退出 | 脱敏 stderr 后报错，保留旧快照 |
| `certificate_error` / `tls_error` | HTTPS 证书验证或 TLS 握手失败 | 检查证书链、系统时间和来源直连状态，保持证书校验开启 |
| `timeout` / `network_error` | 超出 `timeout_s` 或网络不可达 | 清理临时文件，保留旧快照 |

---

## 4. `user_config` 声明式原生 UI 控件规范（9 种类型）

Oddot 会直接将 `user_config` 渲染为原生 macOS SwiftUI 表单，无需编写前端代码。合理组合 `smart_paste`、`probe_ports`/`probe_path`、`portal_url` 与 `clipboard`，可将用户接入步骤压到 **1–2 次点击**。

### 4.1 全部 9 种控件类型

| `type` | 渲染控件 | 存储位置 | 1–2 次点击加速能力 |
| :--- | :--- | :--- | :--- |
| `text` | 原生单行文本框 | 本地非敏感配置 | 支持 `smart_paste` |
| `secret` | 遮蔽密文输入框 | **仅存 macOS Keychain** | 支持 `smart_paste`（粘贴 `mcpServers` JSON / `curl` / URL 自动提取 Key）+ `portal_url` 直达控制台 |
| `url` | URL 校验输入框 | 本地非敏感配置 | 支持 `smart_paste` + `portal_url` |
| `directory` | 原生文件夹选择器（`NSOpenPanel`） | 本地非敏感配置 | 搭配 `permissions.filesystem` 声明目录范围 |
| `file` | 原生文件选择器（支持拖入） | 本地非敏感配置 | 仅 `declarative` 可声明 `runtime.file_extensions`（如 `[".csv", ".json"]`）。`sync_command` 应自行验证文件类型 |
| `select` | 原生下拉选择器（`Picker`） | 本地非敏感配置 | 搭配 `default_value` 与本地化 `options` |
| `toggle` | 原生开关（`Toggle`） | 本地非敏感配置 | 搭配布尔 `default_value` |
| `clipboard` | 剪贴板一键导入卡片 | 本次同步上下文 | 配合 Apple 通用剪贴板，手机复制 → Mac **1 次点击**导入 |
| `local_port_probe` | 本机端口自动发现芯片组 | 本地非敏感配置 | 快速探测 `127.0.0.1` 的整数端口列表 `probe_ports` 与路径 `probe_path`，**1 次点击**填入地址 |

### 4.2 `user_config` 字段属性表

| 属性 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `key` | `string` | 是 | 字段键名（正则 `^[A-Za-z][A-Za-z0-9_-]{0,47}$`），引用方式 `${config.<key>}` 或 `${secret.<key>}` |
| `type` | `string` | 是 | 上述 9 种控件类型之一 |
| `label_zh` / `label_en` | `string` | 是 | 中英文表单标签（1–80 字符） |
| `placeholder_zh` / `placeholder_en` | `string` | 否 | 中英文输入占位提示（≤ 160 字符） |
| `help_zh` / `help_en` | `string` | 否 | 中英文辅助说明文字（≤ 320 字符） |
| `required` | `boolean` | 否 | 是否必填（默认 `false`） |
| `default_value` | `string \| boolean \| number` | 否 | 默认值（`secret` 类型禁止设真实默认值） |
| `options` | `object[] \| string[]` | 仅 `select` | 推荐对象数组：`[{"value": "...", "label_zh": "中文", "label_en": "English"}]`（最多 64 项） |
| `probe_ports` | `integer[]` | 仅 `local_port_probe` | 要探测的本机端口整数数组（`1`–`65535`，最多 16 个，如 `[8123, 8086]`） |
| `probe_path` | `string` | 仅 `local_port_probe` | 端口探测 HTTP 路径（以 `/` 开头，如 `"/api/mcp"`，≤ 120 字符） |
| `portal_url` | `string` | 否 | 在输入框右侧渲染直达外链按钮（必须 `https://`） |
| `portal_label_zh` / `portal_label_en` | `string` | 否 | 直达按钮的中英文标签（≤ 80 字符） |
| `smart_paste` | `boolean \| object` | 否 | 开启一键「智能粘贴」；布尔值 `true`，或对象 `{"pattern"?: string, "strip_prefix"?: string}` |

### 4.3 `user_config` 综合示例

```json
{
  "user_config": [
    {
      "key": "endpoint",
      "type": "local_port_probe",
      "label_zh": "本机 Home Assistant 地址",
      "label_en": "Local Home Assistant URL",
      "placeholder_zh": "http://127.0.0.1:8123/api/mcp",
      "placeholder_en": "http://127.0.0.1:8123/api/mcp",
      "probe_ports": [8123, 8086],
      "probe_path": "/api/mcp",
      "smart_paste": true,
      "required": true
    },
    {
      "key": "long_lived_token",
      "type": "secret",
      "label_zh": "长期访问令牌",
      "label_en": "Long-Lived Access Token",
      "placeholder_zh": "粘贴 Token 或整段 mcpServers 配置",
      "placeholder_en": "Paste token or full mcpServers JSON",
      "help_zh": "在 Home Assistant 个人资料页生成，仅加密存储于 macOS 钥匙串。",
      "help_en": "Generated in your Home Assistant profile. Stored exclusively in macOS Keychain.",
      "smart_paste": true,
      "portal_url": "https://www.home-assistant.io/docs/authentication/#your-account-profile",
      "portal_label_zh": "查看令牌说明",
      "portal_label_en": "Token Docs",
      "required": true
    }
  ]
}
```

---

## 5. `permissions` 声明字段总览

详见 [权限模型、macOS TCC 与安全红线手册](PERMISSIONS_AND_SECURITY.md)。以下 **8 个字段在 Schema 中全部必填**：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `network_domains` | `string[]` | 允许访问的公网 HTTPS 域名白名单：精确主机名（如 `"api.githubcopilot.com"`）或通配子域 `*.example.com`（`*.` 后至少 2 级标签；**禁止** `*`、`*.com`、IP 字面量与元数据域名） |
| `local_network` | `boolean` | 是否允许访问 `127.0.0.1` / `localhost` / RFC1918 局域网 / `.local` |
| `filesystem` | `string[]` | 统一 4 个标准范围枚举子集：`"user_selected"` \| `"downloads"` \| `"documents"` \| `"desktop"` |
| `clipboard` | `boolean` | 是否允许用户主动触发从剪贴板导入（`declarative` `kind: "clipboard"` 必须设为 `true`） |
| `macos_tcc` | `string[]` | macOS TCC 权限子集：`calendar` \| `reminders` \| `notes_apple_events` \| `contacts` \| `full_disk_access`（社区包严禁申请 `full_disk_access`） |
| `process_exec` | `boolean` | 是否允许启动本机子进程（`stdio_mcp` 与 `sync_command` 必须显式设为 `true`） |
| `write_tools` | `boolean` | 是否包含写入、修改、删除或支付类工具（布尔值 `false` / `true`；具体工具清单与确认标记可声明在顶层 `tools[]` 中） |
| `redaction` | `string[]` | 自动 PII 脱敏规则子集：`phone` \| `pickup_code` \| `plate` \| `ticket` \| `gps` \| `secrets` |

---

## 6. 模块化热更新（Hot-Update）与权限增量比对

`oddot.connector.v2` 连接器完全独立于 Oddot 桌面端 App 版本迭代，通过 `version`（SemVer）、`hot_update` 与市场索引 `index-v2.json` 实现模块化热更新：

```json
{
  "hot_update": {
    "channel": "catalog",
    "min_app_version": "0.11.0"
  }
}
```

```mermaid
flowchart LR
    V["开发者提升 version (SemVer)"] --> PR["PR 合入 sheepyedu/Oddot-connectors"]
    PR --> IDX["publish-catalog.yml 生成 index-v2.json + .oddotpkg.sig"]
    IDX --> DET["Oddot 客户端轮询/刷新发现新版本"]
    DET --> DIFF{"Permission Diff\n权限增量比对"}
    DIFF -->|"无新增权限\n(不变或收缩)"| SEAMLESS["1-Click 无感热更新\n保留 Keychain / 配置 / SQLite / 调度"]
    DIFF -->|"新增权限\n(新域名/新 TCC/write_tools 扩权/移除脱敏)"| REAPPROVE["显式二次授权确认弹窗\n高亮展示新增权限 Diff"]
    REAPPROVE -->|用户同意| SEAMLESS
    REAPPROVE -->|用户拒绝| KEEP["保留当前已装版本不受影响"]
```

热更新保证的不变式：
1. **数据零丢失**：更新 `.oddotpkg` 仅原子替换包体代码与指南，**绝不清空**已有 `snapshot.sqlite3`、`receipt.json`、macOS Keychain 凭据、`user_config` 键值与定时同步规则。
2. **权限零静默扩张**：使用 `oddot-connector diff-permissions <old> <new>`（与宿主内置逻辑一致）逐项比对 `network_domains`、`local_network`、`filesystem`、`clipboard`、`macos_tcc`、`process_exec`、`write_tools` 及 `redaction` 收缩与否。只要引入任何新权限或移除既有 `redaction` 项，必须经用户显式二次确认。
3. **版本兼容守卫**：若新版声明了高于当前桌面的 `hot_update.min_app_version`，客户端会提示升级 Oddot 而不强行覆盖。

---

## 7. `oddot.connector.v1` 向后兼容与增量升级（`v1 → v2`）

Oddot 完整保留对所有既有 **`oddot.connector.v1`** 连接器（本地 JSON 快照、`local-*` 指南、Markdown 文件以及市场精选连接器）的无缝向后兼容：

### 7.1 `v1` 与 `v2` 字段对照表

| 特性 | `oddot.connector.v1`（旧版） | `oddot.connector.v2`（新版 `.oddotpkg`） |
| :--- | :--- | :--- |
| 文件形态 | 单个 `.json` 或 `.md` | 自包含 ZIP 归档 `.oddotpkg` |
| 运行时 ID | `local-<id>` / `local-hub-<id>` | `open-<id>`（声明 `upgrades_from` 可接管旧数据槽位） |
| `format` | `"oddot.connector.v1"` | `"oddot.connector.v2"` + `"schema_version": 2` |
| 指南与图标 | 仅 `guide` / `agent` 纯文本，无自定义图标 | 双语 Human/Agent/Skill + 静态 `guide.html` + 青摺/流光双主题图标 |
| 执行能力 | 静态只读 `records` 快照或宿主内置硬编码 Reader | 四大通用运行时（`remote_mcp` / `stdio_mcp` / `declarative` / `sync_command`） |
| 凭据与配置 | 固定单栏范围与密钥 | 9 种原生 `user_config` 控件 + Keychain 按键隔离 |
| 更新方式 | 随桌面端发版或手动重新导入 | 独立于桌面端的模块化热更新（`index-v2.json` + Permission Diff） |

### 7.2 增量升级路径（零数据、零凭据、零调度丢失）

无论是本地开发者维护的 v1 JSON，还是社区市场已上线的 v1 连接器，都支持无痛增量升级到 v2：

1. **CLI 一键升级脚手架**：
   ```bash
   # 将旧版 oddot.connector.v1 JSON 或指南目录自动转为 v2 源码目录
   oddot-connector upgrade-v1 ./legacy-connector.json -o ./my-connector-v2
   # 等价用法：
   oddot-connector convert ./legacy-connector.json -o ./my-connector-v2
   ```
   工具会自动保留原 `id`、`name`、`scope`、`guide`、`agent`，补齐 `schema_version: 2`、`upgrades_from`、`hot_update`、`declarative` 映射、双语文件与最小权限声明，并自动生成 `guide.html` 与 `guide-en.html`。

2. **客户端无感迁移（1-Click Upgrade）**：
   - 用户已有旧版 `v1` 连接器并拖入（或在市场点击升级）声明了 `"upgrades_from": ["<old-id>"]` 的 `v2` 包时，Oddot 会在权限确认后执行原子接管：
     - 自动迁移旧版已有的 `snapshot.sqlite3` / `records` 历史与 `receipt.json`
     - 自动沿用对应 macOS Keychain 凭据条目（无需用户重新申请 Token）
     - 自动继承原有定时同步开关与频率
   - 若用户暂不升级，原有 `v1` 连接器、JSON 快照与 `.md` 指南继续正常运行，永不强制下线。

[媒体处理与增量同步开发指南](MEDIA_AND_SYNC.md)
