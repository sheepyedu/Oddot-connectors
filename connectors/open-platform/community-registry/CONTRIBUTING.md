# 贡献指南 · Contributing to Oddot Community Connectors

欢迎向 **奇异点（Oddot）社区连接器注册表**（`https://github.com/sheepyedu/Oddot-connectors`）贡献开源连接器！本文档依据标准 Schema（`oddot-connector-v2.schema.json`）详细说明从创建目录、编写 `manifest.json`、本地审计与干跑测试到提交 Pull Request 的完整步骤。

Welcome to the **Oddot Community Connectors Registry** (`https://github.com/sheepyedu/Oddot-connectors`)! This guide walks you through creating, validating, testing, and submitting a canonical `oddot.connector.v2` community connector via Pull Request.

---

## 1. 环境要求 / Prerequisites

- **Python 3.9+**（`scripts/ci_audit.py` 与 `scripts/build_registry.py` 仅依赖 Python 标准库，无需安装第三方 pip 包）
- **Git**
- 可选：Oddot 开源连接器 SDK（`oddot_connector.py`），若存在将自动协同校验；离线/独立仓库下 `ci_audit.py` 自包含全部校验规则。

---

## 2. 目录结构规范 / Directory Layout

每个连接器必须位于 `connectors/<connector-id>/` 下：

- `<connector-id>` 必须满足正则 `^[a-z][a-z0-9-]{1,47}$`（小写字母开头，仅含小写字母、数字和连字符，长度 2–48）。
- 禁止使用保留前缀或名称：`community-*`、`oddot`、`system`、`local`、`wechat`、`default`、`builtin`、`core`。
- 目录内 **严禁** 包含任何软链接（symlink）、编译后的二进制可执行文件（Mach-O / ELF / PE）、隐藏敏感文件（`.env` / `.DS_Store`）或超限文件（单文件 ≤ 2 MB，整包 ≤ 10 MB，最多 200 个文件）。

```text
connectors/<connector-id>/
├── manifest.json                # 必需：标准 oddot.connector.v2 清单（schema_version: 2）
├── README.md                    # 必需：中文说明（含首次接入、权限与撤销步骤）
├── README-en.md                 # 必需：English guide (setup, permissions, revocation)
├── AGENT.md                     # 推荐：Agent 只读与防注入指引
├── SKILL.md                     # 推荐：Agent Skill 描述文件
├── guide.html                   # 可选：独立静态极简 3 步 HTML 指南（仅允许安全白名单标签）
├── guide-en.html                # 可选：English ultra-minimal static HTML quick guide
├── assets/
│   ├── icon-light.svg           # 必需：浅色模式图标（SVG 或 PNG）
│   └── icon-dark.svg            # 必需：深色模式图标（SVG 或 PNG）
├── samples/                     # 必需（声明式/本地模式）：纯合成测试样本（禁止真实 PII 与密钥）
│   └── sample-input.json
└── adapter/                     # 可选：明文适配器脚本（stdio_mcp / sync_command）
```

---

## 3. 编写 `manifest.json`（标准 `oddot-connector-v2.schema.json` 规范）

所有字段严格遵循 `oddot-connector-v2.schema.json`：

- **必填顶层字段**：`format` (`"oddot.connector.v2"`)、`schema_version` (`2`)、`id`、`version` (SemVer)、`name` (中文)、`name_en` (English)、`scope` (中文, 1–90 字符)、`scope_en` (English, 1–90 字符)、`author` (`{"name": "...", "github": "..."}`)、`category`、`declared_tier`、`runtime`、`permissions`。
- **标准 6 大分类 (`category`)**：`office` | `mapsTravel` | `commerceLife` | `socialMedia` | `financeBills` | `smartHealth`。
- **通道分级 (`declared_tier`)**：社区投稿仅允许 `"community"` 或 `"localOffline"`（禁止自行声明 `"official"`）。
- **权限声明 (`permissions`)**：必须显式包含 `network_domains`、`local_network`、`filesystem`（数组，允许范围：`user_selected` | `downloads` | `documents` | `desktop`）、`clipboard`、`macos_tcc`、`process_exec`（`stdio_mcp` / `sync_command` 必须为 `true`）、`write_tools`（布尔值）、`redaction`（`phone` | `pickup_code` | `plate` | `ticket` | `gps` | `secrets`）。
- **密钥与配置占位符**：统一使用点号语法 `${secret.key}` 与 `${config.key}`（禁止 `${secret:key}` 冒号写法）。
- **极简上手体验**：填写 `estimated_clicks`（1–10 整数）、`quick_steps`（1–4 条含 `title_zh` / `title_en` / `detail_zh` / `detail_en` 的步骤对象）与 `hot_update.min_app_version`。

### 示例 A：远程 MCP 连接器 (`runtime.type = "remote_mcp"`)

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "example-notes",
  "version": "1.0.0",
  "name": "示例笔记 MCP",
  "name_en": "Example Notes MCP",
  "scope": "通过官方远程 MCP 只读检索个人笔记与标签",
  "scope_en": "Read-only search of personal notes and tags via remote MCP",
  "author": {
    "name": "Example Maintainer",
    "github": "example-dev"
  },
  "repository": "https://github.com/sheepyedu/Oddot-connectors",
  "license": "MIT",
  "category": "office",
  "declared_tier": "community",
  "estimated_clicks": 2,
  "hot_update": {
    "channel": "catalog",
    "min_app_version": "0.11.0"
  },
  "icons": {
    "light": "assets/icon-light.svg",
    "dark": "assets/icon-dark.svg",
    "symbol": "note.text",
    "accent_hex": "#1F4E79"
  },
  "guides": {
    "human_zh": "README.md",
    "human_en": "README-en.md",
    "quick_html_zh": "guide.html",
    "quick_html_en": "guide-en.html"
  },
  "quick_steps": [
    {
      "title_zh": "生成只读访问令牌",
      "title_en": "Create Read-Only Access Token",
      "detail_zh": "在示例笔记后台创建仅含只读权限的个人令牌。",
      "detail_en": "Generate a minimal read-only personal access token.",
      "action_url": "https://mcp.example.com/settings/tokens",
      "action_label_zh": "前往控制台",
      "action_label_en": "Open Console"
    },
    {
      "title_zh": "一键安装并粘贴令牌",
      "title_en": "One-Click Install & Paste Token",
      "detail_zh": "在奇异点核对权限后粘贴令牌（仅存于 macOS 钥匙串）并点击同步。",
      "detail_en": "Review permissions in Oddot, paste the token into macOS Keychain, and sync."
    }
  ],
  "runtime": {
    "type": "remote_mcp",
    "transport": "streamable-http",
    "url": "https://mcp.example.com/v1/mcp",
    "auth": {
      "type": "bearer",
      "secret_field": "api_token"
    },
    "disable_sampling": true,
    "cache_ttl_s": 300
  },
  "user_config": [
    {
      "key": "api_token",
      "type": "secret",
      "label_zh": "只读访问令牌",
      "label_en": "Read-Only Token",
      "required": true,
      "portal_url": "https://mcp.example.com/settings/tokens",
      "smart_paste": true
    }
  ],
  "permissions": {
    "network_domains": ["mcp.example.com"],
    "local_network": false,
    "filesystem": [],
    "clipboard": false,
    "macos_tcc": [],
    "process_exec": false,
    "write_tools": false,
    "redaction": ["secrets"]
  }
}
```

### 示例 B：本机 Stdio MCP 连接器 (`runtime.type = "stdio_mcp"`，兼容 Codex `mcp.json`)

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "example-local-mcp",
  "version": "1.0.0",
  "name": "示例本地 MCP 工具",
  "name_en": "Example Local MCP",
  "scope": "通过本机 Stdio MCP 只读检索项目任务",
  "scope_en": "Read-only project task lookup via local stdio MCP",
  "author": {
    "name": "Example Maintainer",
    "github": "example-dev"
  },
  "license": "MIT",
  "category": "office",
  "declared_tier": "community",
  "estimated_clicks": 2,
  "quick_steps": [
    {
      "title_zh": "填入只读凭据并启动",
      "title_en": "Add Read-Only Token & Start",
      "detail_zh": "凭据通过 ${secret.api_key} 注入本机子进程环境变量。",
      "detail_en": "Credentials are injected via ${secret.api_key} into the local subprocess."
    }
  ],
  "runtime": {
    "type": "stdio_mcp",
    "command": "uvx",
    "args": ["example-mcp-server", "--read-only"],
    "runtime_hint": "uvx",
    "env": {
      "EXAMPLE_API_KEY": "${secret.api_key}"
    }
  },
  "user_config": [
    {
      "key": "api_key",
      "type": "secret",
      "label_zh": "API 密钥",
      "label_en": "API Key",
      "required": true
    }
  ],
  "permissions": {
    "network_domains": ["api.example.com"],
    "local_network": false,
    "filesystem": [],
    "clipboard": false,
    "macos_tcc": [],
    "process_exec": true,
    "write_tools": false,
    "redaction": ["secrets"]
  }
}
```

### 示例 C：声明式本地离线 / HTTP 适配器 (`runtime.type = "declarative"`)

`runtime.kind` 支持 `local_file`、`http_json`、`rss_atom`、`clipboard`：

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "example-export-parser",
  "version": "1.0.0",
  "name": "示例离线导出解析",
  "name_en": "Example Offline Export Parser",
  "scope": "纯本地离线解析用户自选导出的 JSON 书摘快照",
  "scope_en": "Offline parser for user-selected JSON reading highlight exports",
  "author": {
    "name": "Example Maintainer",
    "github": "example-dev"
  },
  "license": "MIT",
  "category": "socialMedia",
  "declared_tier": "localOffline",
  "estimated_clicks": 1,
  "quick_steps": [
    {
      "title_zh": "选择本地 JSON 导出文件",
      "title_en": "Select Local JSON Export",
      "detail_zh": "零联网全本地解析，自动脱敏手机号与凭据。",
      "detail_en": "Parsed 100% locally with zero network access and automatic redaction."
    }
  ],
  "runtime": {
    "type": "declarative",
    "kind": "local_file",
    "items_path": "items",
    "file_extensions": [".json", ".jsonl"],
    "mapping": {
      "id": "id",
      "title": "title",
      "body": "body",
      "time": "created_at"
    },
    "redaction": ["phone", "secrets"]
  },
  "permissions": {
    "network_domains": [],
    "local_network": false,
    "filesystem": ["user_selected"],
    "clipboard": false,
    "macos_tcc": [],
    "process_exec": false,
    "write_tools": false,
    "redaction": ["phone", "secrets"]
  }
}
```

### 示例 D：本地增量脚本桥接 (`runtime.type = "sync_command"`)

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "example-csv-sync",
  "version": "1.0.0",
  "name": "示例本地 CSV 增量同步",
  "name_en": "Example Local CSV Sync",
  "scope": "通过明文 Python 脚本增量解析用户自选 CSV 账单",
  "scope_en": "Incremental local CSV ledger sync via auditable Python adapter",
  "author": {
    "name": "Example Maintainer",
    "github": "example-dev"
  },
  "license": "MIT",
  "category": "financeBills",
  "declared_tier": "localOffline",
  "estimated_clicks": 1,
  "quick_steps": [
    {
      "title_zh": "选择 CSV 文件一键同步",
      "title_en": "Select CSV File to Sync",
      "detail_zh": "全部明文脚本在本机执行，不连接任何外网服务器。",
      "detail_en": "Auditable script runs locally with zero external network access."
    }
  ],
  "runtime": {
    "type": "sync_command",
    "command": "python3",
    "args": ["adapter/sync.py"],
    "runtime_hint": "python",
    "timeout_s": 30,
    "redaction": ["phone", "secrets"]
  },
  "permissions": {
    "network_domains": [],
    "local_network": false,
    "filesystem": ["user_selected"],
    "clipboard": false,
    "macos_tcc": [],
    "process_exec": true,
    "write_tools": false,
    "redaction": ["phone", "secrets"]
  }
}
```

---

## 4. 安全红线 / Security Rules Enforced by CI

`scripts/ci_audit.py` 会自动拦截以下违规项：

1. **禁止硬编码密钥与隐私数据**：私钥（`BEGIN ... PRIVATE KEY`）、常见 API Token（`sk-` / `ghp_` / `xoxb-` / `ya29.` / `ntn_` / `AKIA...`）、内联 `password=`/`token=`/`api_key=`、本机真实路径（`/Users/...` 或 `/home/...`）、真实邮箱与未脱敏 11 位手机号。请统一使用 `${secret.key}` / `${config.key}` 占位符。
2. **严格 SSRF 与通配符防护**：
   - 远程 URL 必须使用 `https://`（且禁止嵌入 `user:pass@` 凭据），其主机名必须匹配 `permissions.network_domains`（允许单级通配符如 `*.example.com`，至少 2 级后缀；禁止 `*` 与 `*.com`）。
   - 若 `runtime.url` 使用 `${config.*}` 占位符，必须同时声明非空 `permissions.network_domains` 或 `permissions.local_network: true`。
   - **无条件禁止**（即使开启 `local_network: true` 也拦截）：`169.254.0.0/16`、`100.64.0.0/10`（CGNAT，含 `100.100.100.200`）、`0.0.0.0/8`、`fe80::/10`、`fd00:ec2::254`、`metadata.tencentyun.com`、`metadata.aliyun.com`、`metadata.azure.com`、`metadata.azure.internal`、`metadata.google.internal` 及任意 `*.internal` 域名。
   - **局域网/本机白名单**：RFC1918 内网 IP（`10.0.0.0/8`、`172.16.0.0/12`、`192.168.0.0/16`）、`127.0.0.0/8`、`localhost`、`*.local` 仅允许在显式声明 `permissions.local_network: true` 时使用。
   - `declarative` + `kind: "local_file"` 模式必须声明 `permissions.network_domains: []`。
3. **进程执行与写操作门控**：
   - `runtime.type` 为 `stdio_mcp` 或 `sync_command` 时，必须显式声明 `permissions.process_exec: true`。
   - 写工具必须将 `permissions.write_tools` 设为 `true`，且运行时对所有写/支付操作强制弹窗确认。
4. **双主题图标安全 (Dual-Theme Icons)**：
   - 必须提供 `assets/icon-light.{svg,png}` 与 `assets/icon-dark.{svg,png}`（或 `icons/{light,dark}.{svg,png}`）。
   - SVG 必须能被标准 XML 解析，且不得包含 `<script>`、`on*` 事件属性、`javascript:` 或外链资源引用。
5. **信任等级防篡改**：
   - 社区 PR 仅允许 `declared_tier: "community"` 或 `"localOffline"`，严禁自行声明 `"official"`。
6. **严格静态 HTML 白名单校验**：
   - `guide.html` / `guide-en.html` 经标准库 `HTMLParser` 白名单校验，严禁 `<script>`、`<svg>`、`<math>`、`<form>`、`<base>`、`<meta http-equiv="refresh">`、`<iframe>`、`<object>`、`<embed>`、`<link>`、任意 `on*` 属性、`javascript:`/`vbscript:`/`data:text/html`、`srcset`、非 `data:image/` 外部 `src`、非 `<a>` 的 `href`、非 `https://` 外链以及 CSS 中的 `url(...)` / `@import` / `expression(`。

---

## 5. 本地校验、干跑与打包测试 / Local Validation & Packaging

在提交 PR 前，请先在仓库根目录运行：

```bash
# 1. 运行完整审计并查看结果
python3 scripts/ci_audit.py connectors/<your-id>

# 2. 生成与 GitHub PR 评论一致的 Markdown 报告预览
python3 scripts/ci_audit.py --format markdown connectors/<your-id>

# 3. 测试确定性 .oddotpkg 打包与 index-v2.json 生成（与 oddot_connector.py pack 比特级一致）
python3 scripts/build_registry.py \
  --connectors-dir connectors \
  --output /tmp/oddot-registry-test \
  --only <your-id>

# 4. 查看生成的产物与校验和
ls -la /tmp/oddot-registry-test /tmp/oddot-registry-test/packages
cat /tmp/oddot-registry-test/SHA256SUMS.txt
```

也可以先将 `manifest.json` 粘贴到 **`https://syhy.work/oddot-connectors/#validator`** 的客户端零上传在线校验器中预览权限卡片！

---

## 6. 提交 Pull Request / Opening a Pull Request

1. Fork `https://github.com/sheepyedu/Oddot-connectors` 并推送分支创建 Pull Request。
2. 按照 `.github/PULL_REQUEST_TEMPLATE.md` 完整填写权限理由与核对项。
3. 等待 `Validate Connector PR` 工作流完成并阅读自动生成的审计评论：
   - 若存在 ❌ Error，请根据提示修复后重新推送，评论会自动更新。
   - 全部通过 ✅ 后，维护者将在人工复核后合并。
4. 合并进 `main` 分支后，`Publish Connector Catalog` 会自动打包 `.oddotpkg`、签名并发布到线上目录。

---

## 7. 版本更新与安全响应 / Versioning & Security

- 每次更新功能或修复 Bug 时，请按 [SemVer](https://semver.org/) 递增 `manifest.json` 中的 `version`。
- 如发现已上线连接器存在安全漏洞或供应链风险，请直接通过 `https://github.com/sheepyedu/Oddot-connectors` 的 Security Advisory 私密上报，维护者会立即下架受影响的 `.oddotpkg` 并撤销目录条目。
