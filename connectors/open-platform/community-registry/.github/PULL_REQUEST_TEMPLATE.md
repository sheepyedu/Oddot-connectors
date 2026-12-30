## 连接器提交说明 / Connector Submission

<!-- 请完整填写以下信息；CI 会自动运行 scripts/ci_audit.py 并在评论区贴出安全与规范审计报告。 -->

### 1. 基本信息 / Metadata

- **Connector ID** (`connectors/<id>/`): `<!-- e.g. notion-sync (^[a-z][a-z0-9-]{1,47}$) -->`
- **Version** (SemVer): `<!-- e.g. 1.0.0 -->`
- **Name / Name (EN)** (`name` / `name_en`): `<!-- 中文名称 / English Name -->`
- **Scope / Scope (EN)** (`scope` / `scope_en`): `<!-- 中文范围描述 / English scope -->`
- **Category** (`category`): `<!-- office | mapsTravel | commerceLife | socialMedia | financeBills | smartHealth -->`
- **Declared Tier** (`declared_tier`): `<!-- community | localOffline (official 仅限维护者) -->`
- **Author / Maintainer** (`author.name` / `author.github`): `<!-- GitHub handle or organization -->`
- **License** (SPDX): `<!-- e.g. MIT, Apache-2.0 -->`
- **Repository / Homepage** (optional HTTPS URL): `<!-- https://github.com/sheepyedu/Oddot-connectors -->`

### 2. 运行模式 / Runtime Type (`runtime.type` / `runtime.kind`)

请勾选此连接器使用的标准运行模式（单选）：

- [ ] `remote_mcp` — 远程 HTTPS MCP 服务（Streamable HTTP / SSE）
- [ ] `stdio_mcp` — 本机 Stdio MCP 进程（兼容 Codex `mcp.json`；必须声明 `permissions.process_exec: true`）
- [ ] `declarative` (`runtime.kind`: `http_json` | `rss_atom` | `local_file` | `clipboard`) — 零代码声明式适配器
- [ ] `sync_command` — 本机明文脚本增量同步（JSONL Sync Protocol；必须声明 `permissions.process_exec: true`）

### 3. 权限与网络范围说明 / Permissions Justification

| 权限项 / Permission | 声明范围 / Declared Scope | 必要性说明 / Why It Is Needed |
| --- | --- | --- |
| 网络域名 (`permissions.network_domains`) | `<!-- e.g. api.example.com / *.example.com 或 [] -->` | `<!-- 说明仅访问哪些只读端点 -->` |
| 本机/局域网 (`permissions.local_network`) | `<!-- false 或 true（仅用于 localhost / *.local / RFC1918） -->` | `<!-- 如为 true，说明本机服务端口 -->` |
| 文件系统 (`permissions.filesystem`) | `<!-- [] 或 ["user_selected"] / ["downloads"] / ["documents"] / ["desktop"] -->` | `<!-- 说明读取哪些用户自选文件或目录 -->` |
| 进程执行 (`permissions.process_exec`) | `<!-- true（stdio_mcp / sync_command 必需）或 false -->` | `<!-- 说明执行的本机命令与参数 -->` |
| 写工具 (`permissions.write_tools`) | `<!-- false（纯只读）或 true（含需逐次确认的写工具） -->` | `<!-- 说明写操作门控与副作用 -->` |
| 凭据与脱敏 (`user_config` / `permissions.redaction`) | `<!-- 占位符使用 ${secret.key}；脱敏规则 phone/pickup_code/plate/ticket/gps/secrets -->` | `<!-- 说明凭据申请、撤销与脱敏策略 -->` |

### 4. 安全、隐私与规范核对表 / Security & Quality Checklist

- [ ] **标准 Schema 对齐 (`oddot-connector-v2.schema.json`)**：已设置 `schema_version: 2`、`name` + `name_en`、`scope` + `scope_en`、`declared_tier`、`runtime.type`（及 `runtime.kind`）、完整 `permissions` 与 `${secret.key}` 点号占位符。
- [ ] **写操作门控与进程声明**：`stdio_mcp` / `sync_command` 已显式声明 `permissions.process_exec: true`；纯只读连接器 `permissions.write_tools: false`；涉及写操作的工具已要求逐次确认。
- [ ] **隐私与 PII 脱敏 (PII Redaction)**：测试样本均为合成假数据，不包含真实账号、令牌、手机号、身份证号、车牌号、取件码、GPS 经纬度或真实聊天/订单记录；已配置 `permissions.redaction`。
- [ ] **无二进制与软链接**：目录内全部为可审计明文源码与静态资源，不含闭源二进制、编译产物或任何软链接（symlink）。
- [ ] **SSRF 与传输安全**：远程端点仅使用 `https://` 且无嵌入凭据，匹配 `permissions.network_domains`；不访问 `169.254.0.0/16`、`100.64.0.0/10`、`fe80::/10`、`fd00:ec2::254`、云元数据域名或 `*.internal`。
- [ ] **双主题图标 (Dual-Theme Icons)**：已提供 `assets/icon-light.{svg,png}` 与 `assets/icon-dark.{svg,png}`（或 `icons/{light,dark}`），SVG 不含 `<script>`、事件属性或外部资源引用。
- [ ] **双语文档与静态 HTML 安全**：已提供 `README.md` 与 `README-en.md`，填写了 `estimated_clicks` 与 `quick_steps`；如附带 `guide.html` / `guide-en.html`，已通过严格 HTML 白名单校验（零脚本、零外链资源、零 `on*` 事件属性、零 CSS `url()`/`@import`）。
- [ ] **信任等级合规**：`manifest.json` 中 `declared_tier` 为 `"community"` 或 `"localOffline"`，未擅自声明 `"official"`。

### 5. 本地审计与干跑输出 / Local Audit & Dry-Run Output

请粘贴本地执行 `python3 scripts/ci_audit.py connectors/<id>` 的完整输出：

```text
<!-- 在此粘贴本地运行 python3 scripts/ci_audit.py connectors/<id> 的输出 -->
```
