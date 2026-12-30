<p align="center"><strong>简体中文</strong>　·　<a href="README-en.md">English</a></p>

# 奇异点 Oddot 开放连接器平台（Open Connector Platform）

欢迎来到 **Oddot Open Connector Platform** 开发者文档中心。

奇异点开放连接器平台让任何开发者、团队或社区贡献者都能用统一、安全、极简的方式，将外部 SaaS、本地服务、个人归档文件或现有 MCP Server 接入 Oddot，并通过开源社区注册表 [sheepyedu/Oddot-connectors](https://github.com/sheepyedu/Oddot-connectors) 发布到奇异点市场（`https://syhy.work/oddot-connectors/`），让全球用户 **1–2 次点击** 即可安全启用。

---

## 平台总览与核心架构

Oddot 开放连接器采用 **`oddot.connector.v2`** 标准，以单一自包含归档包 **`.oddotpkg`** 分发，同时原生兼容 **Anthropic `.mcpb` / `.dxt`**、**OpenAI Codex `plugin.json` & `mcp.json`**、**官方 MCP Registry `server.json`** 以及历史 **`oddot.connector.v1`**。

```mermaid
flowchart TB
    subgraph Ecosystem["外部生态与标准包"]
        PKG[".oddotpkg (oddot.connector.v2)"]
        MCPB["Anthropic .mcpb / .dxt"]
        CODEX["Codex plugin.json / mcp.json"]
        REG["MCP Registry server.json"]
        V1["Legacy oddot.connector.v1 JSON / .md"]
    end

    subgraph Import["奇异点导入与分发入口"]
        UI["导入连接器 (拖入 / 双击)"]
        LINK["Deep-Link: install (市场) / import (外链)"]
        MKT["奇异点市场 syhy.work/oddot-connectors"]
    end

    subgraph Host["Oddot Swift Host 安全宿主"]
        VERIFY["签名 / SHA-256 / ZIP-Slip / 25 MiB 上限校验"]
        FORM["原生 user_config 渲染引擎 (智能粘贴 / 端口探测 / 剪贴板)"]
        GATE["权限门禁、macOS TCC 与写工具强确认"]
        KC["macOS 钥匙串 Keychain 凭据隔离"]
    end

    subgraph Runtime["四大运行时沙箱"]
        RMCP["1. remote_mcp (streamable-http / sse)"]
        SMCP["2. stdio_mcp (本机子进程 JSON-RPC 2.0)"]
        DECL["3. declarative (零代码 HTTP / RSS / 文件 / 剪贴板)"]
        SYNC["4. sync_command (任意语言 JSONL 同步协议)"]
    end

    subgraph Storage["奇异点数据与智能体层"]
        SQL["原子写入 snapshot.sqlite3 (events.ts 毫秒) + PII 脱敏"]
        LIVE["LiveMCP 工具摘要防投毒注册表"]
        APP["Oddot 首页对话 · Dreaming 记忆 · Work 智能体"]
    end

    PKG --> UI
    MCPB --> UI
    CODEX --> UI
    REG --> UI
    V1 --> UI
    MKT --> LINK
    LINK --> VERIFY
    UI --> VERIFY

    VERIFY --> FORM
    FORM --> KC
    FORM --> GATE
    KC --> Runtime
    GATE --> Runtime

    RMCP --> LIVE
    SMCP --> LIVE
    RMCP --> SQL
    SMCP --> SQL
    DECL --> SQL
    SYNC --> SQL

    SQL --> APP
    LIVE --> APP
```

### 核心设计原则

1. **包即一切（`.oddotpkg`）**：清单、双主题图标、双语人机指南、目标 `< 6 KiB`（硬上限 `32 KiB`）极简离线快连 `guide.html`、示例数据与可选适配器全部打包在一个经过安全校验的 ZIP 文件中，离线可传、双击即装（社区 PR 策略 ≤ 10 MiB / 200 文件；macOS 宿主硬上限 25 MiB / 200 文件）。
2. **1–2 次点击极简接入**：通过 `estimated_clicks`、`quick_steps`、零 JS 静态 `guide.html` 以及声明式 `user_config` 原生控件（`smart_paste` 智能粘贴、`local_port_probe` 端口自动探测、`clipboard` 剪贴板一键接力、`portal_url` 直达官方控制台），消除繁琐配置。
3. **默认只读、最小权限、本机优先**：凭据仅存 macOS Keychain；所有同步数据先脱敏再原子写入 `snapshot.sqlite3`（`events.ts` 为 UTC Unix 毫秒时间戳）；所有写入、变更与支付工具默认阻断并强制原生弹窗确认。
4. **模块化热更新与 v1 增量兼容**：连接器独立于 Oddot 桌面端发版，通过签名 `index-v2.json` + **Permission Diff**（`oddot-connector diff-permissions`）实现无感热更新；存量 `oddot.connector.v1` 快照与精选连接器继续无缝运行，并可一键增量升级至 v2 且零数据/零凭据丢失。
5. **开放生态零门槛互通**：已有的 MCP Server、Claude Desktop Extension（`.mcpb`）或 Codex Plugin 无需重写代码，直接拖入 Oddot 即可使用，或通过 `oddot-connector convert` 一键升级为完整 `.oddotpkg`。

---

## 四种连接器形态对比

`manifest.json` 中的 `runtime.type` 定义了连接器的执行形态，覆盖从**零代码**到**任意语言全功能同步**的全部场景：

| 维度 | `remote_mcp`（远程 MCP） | `stdio_mcp`（本机 MCP 子进程） | `declarative`（零代码声明式） | `sync_command`（任意语言同步协议） |
| :--- | :--- | :--- | :--- | :--- |
| **代码量** | 零代码（仅 JSON 配置） | 复用现有 MCP Server | **零代码**（纯声明映射） | 极少量（任意语言读写 stdin/stdout） |
| **通信协议** | `streamable-http` / `sse` | JSON-RPC 2.0 over stdio | `http_json` / `rss_atom` / `local_file` / `clipboard` | 标准 Oddot JSONL 同步协议（`oddot.sync.v1`） |
| **数据形态** | 实时按需调用（LiveMCP）+ 快照工具目录 | 实时按需调用（本机工具）+ 快照工具目录 | 定时/手动拉取并写入 `snapshot.sqlite3` | 全量/增量游标同步并写入 `snapshot.sqlite3` |
| **鉴权方式** | `none` / `bearer` / `header` / `query` / `oauth2`（`secret_field` 注入） | 仅通过 `env` 中 `${secret.key}` 注入 | 无鉴权或 Header/Query `${secret.key}` 注入 | 通过 `stdin` `secrets` 对象安全注入 |
| **典型场景** | 官方云端 MCP（地图、票务、文档、天气、SaaS） | `python`/`node`/`npx`/`uvx`/`binary` 本地 MCP 工具 | 公开 RSS、个人导出 CSV/JSON、REST API、短信剪贴板 | 复杂格式解析（OFD 发票、多表账单、本地数据库、增量同步） |
| **安全沙箱** | 强制域名白名单、跨源重定向校验、禁 Sampling、工具摘要锁定 | 最小化环境变量、凭据不进 `command`/`args`、写工具强确认 | SSRF 防护、软链/XXE/大小拦截、内置 PII 脱敏 | 隔离进程执行、原子替换 `snapshot.sqlite3`、错误保留旧快照 |
| **用户接入点击** | 1–2 次（「智能粘贴」或官方控制台直达） | 1–2 次（自动检测或填写参数） | 1 次（选目录 / 剪贴板 / 填链接） | 1–2 次（拖入文件 / 填凭据 / 自动探测） |

---

## 与 Codex / MCPB / MCP Registry 生态的互通关系

Oddot 不造孤岛。无论你此前为哪一个 AI 客户端构建过插件，都可以平滑接入奇异点：

| 来源格式 | 原生直接导入 Oddot | CLI 一键转换命令 | 转换后自动增强能力 |
| :--- | :---: | :--- | :--- |
| **Oddot `.oddotpkg`** (`v2`) | 直接拖入 / 双击 / Deep-Link | —（原生格式） | 全特性支持（双主题图标、9 种原生控件、声明式权限与脱敏） |
| **Anthropic `.mcpb` / `.dxt`** | 直接拖入 / 双击 | `oddot-connector convert app.mcpb` | 自动映射 `user_config` 与 `stdio_mcp`，补齐双语指南与双主题图标 |
| **OpenAI Codex `plugin.json` / `mcp.json`** | 直接拖入 | `oddot-connector convert plugin.json` | 保留 `SKILL.md` 与 `mcpServers`，自动转为原生表单与安全权限声明 |
| **Official MCP Registry `server.json`** | 直接拖入 | `oddot-connector convert server.json` | 自动识别 `remotes`（`remote_mcp`）与 `packages`（`stdio_mcp`） |
| **Legacy `oddot.connector.v1` JSON / `.md`** | 完全向后兼容 | `oddot-connector upgrade-v1 legacy.json` | 升级为 `v2` 清单并写入 `upgrades_from`，解锁增量同步、Keychain 隔离与市场签名发布 |

详细迁移步骤与字段映射请参阅 [Codex / MCPB / MCP Registry 生态互通指南](CODEX_AND_MCPB_GUIDE.md)。

---

## `.oddotpkg` 标准包结构

`.oddotpkg` 是一个经过路径遍历与软链校验的确定性 ZIP 归档文件，`oddot-connector init` 生成的标准目录结构如下（图标与指南路径均可在 `manifest.json` 中自定义）：

```text
my-connector/
├── manifest.json            # [必填] oddot.connector.v2 核心清单
├── assets/
│   ├── icon-light.svg       # [推荐] 浅色主题图标 (SVG 或 512×512 PNG)
│   └── icon-dark.svg        # [推荐] 深色主题图标 (SVG 或 512×512 PNG)
├── README.md                # [必填] 中文用户图文接入指南 (guides.human_zh)
├── README-en.md             # [必填] 英文用户图文接入指南 (guides.human_en)
├── AGENT.md                 # [推荐] Agent 引导与排障指南 (guides.agent_zh / agent_en)
├── SKILL.md                 # [可选] 兼容 Codex / 智能体的 Skill 技能说明 (guides.skill)
├── guide.html               # [自动生成/推荐] 极简离线中文快连 HTML (guides.quick_html_zh，目标 <6 KiB / 硬上限 32 KiB，零 JS)
├── guide-en.html            # [自动生成/推荐] 极简离线英文快连 HTML (guides.quick_html_en，目标 <6 KiB / 硬上限 32 KiB，零 JS)
├── adapter/                 # [按需] stdio_mcp (server.py) 或 sync_command (sync.py) 适配器代码
└── samples/                 # [推荐] 脱敏后的离线样例数据，用于 test 与 CI 验收
```

---

## CLI SDK 速览（`oddot-connector`）

开放平台提供零第三方依赖的官方命令行工具 `connectors/open-platform/oddot-connector`（Python 3.9+ stdlib），覆盖从初始化到上架准备的全生命周期：

```bash
# 查看版本
oddot-connector --version

# 1. 初始化脚手架（--mode: remote_mcp | stdio_mcp | declarative | sync_command）
oddot-connector init my-notes --mode declarative [--dir ./out] [--force]

# 2. 校验目录或 .oddotpkg 清单、权限、图标、静态 HTML 安全与硬编码凭据扫描
oddot-connector validate ./my-notes [--json]

# 3. 本地沙箱试跑并检查生成的 SQLite events 与脱敏结果
oddot-connector test ./my-notes [--config '{}'] [--secrets '{}'] [--scope ./samples/sample-data.json] [--live] [--json]

# 4. 打包为确定性 .oddotpkg 归档（自动生成缺失的 guide.html / guide-en.html）
oddot-connector pack ./my-notes [-o my-notes.oddotpkg] [--no-auto-guide] [--json]

# 5. 从 Codex / MCPB / MCP Registry 自动转换，或从 v1 增量升级
oddot-connector convert ./mcp.json [-o ./my-v2] [--json]
oddot-connector upgrade-v1 ./legacy-v1.json [-o ./my-v2-connector] [--json]

# 6. 比对新旧版本权限增量（热更新自检）
oddot-connector diff-permissions ./old/manifest.json ./new/manifest.json

# 7. 运行校验/测试/打包并生成 PR 检查清单与提交产物（随后使用 git / gh pr create 提 PR）
oddot-connector submit ./my-notes [--registry-dir /path/to/Oddot-connectors]
```

### 模块化热更新（Hot-Update）与 v1 增量升级

- **独立于桌面端的热更新**：作者仅需提升 `manifest.json` 中的 `version`（SemVer）并合入 PR，`publish-catalog.yml` 会自动构建 `.oddotpkg`、签名 `packages/<id>.oddotpkg.sig` 并发布 `index-v2.json`。Oddot 客户端检测到更新后执行 **Permission Diff Check**：
  - **无新增权限** → 1-Click 无感热更新，完整保留 Keychain 凭据、配置、同步调度与 `snapshot.sqlite3`。
  - **权限扩张**（如新增域名、`local_network`、`filesystem`、TCC、`process_exec`、`write_tools` 或移除 `redaction`）→ 弹出显式权限变更确认卡，用户批准后再升级。
- **v1 → v2 无缝增量兼容**：既有 `oddot.connector.v1` JSON 快照、Markdown 指南与市场连接器继续稳定工作；升级到声明 `upgrades_from` 的 v2 包时，自动继承原有数据、凭据与定时调度。详见 [Manifest 完整规范](MANIFEST_SPEC.md#7-oddotconnectorv1-向后兼容与增量升级v1--v2)。

### Deep-Link 与奇异点市场一键安装

发布到社区市场后，你的连接器会自动获得全球 HTTPS 分发地址（`https://syhy.work/oddot-connectors/`）与一键唤端链接：

- **奇异点市场目录包**：
  ```text
  oddot://connector/install?id=<id>&market=oddot
  ```
- **外部 HTTPS 归档直链导入**（Oddot 会在下载前先弹窗让用户确认目标主机名）：
  ```text
  oddot://connector/import?url=<https-url>
  ```

用户点击链接或在 Finder 双击 `.oddotpkg` / `.mcpb`，Oddot 会自动打开安全预览弹窗，展示发布者签名、信任等级徽标、完整权限清单与指南，经用户明确确认后安装。

---

## 全部文档导航

| 文档 | 目标读者 | 核心内容 |
| :--- | :--- | :--- |
| **[README.md](README.md)**（本页） | 所有开发者 | 平台整体架构、4 种形态对比、生态互通全景与 CLI 速览 |
| **[README-en.md](README-en.md)** | English Developers | Complete English Developer Portal Overview & 5-Minute Quickstart |
| **[QUICKSTART.md](QUICKSTART.md)** | 首次上手开发者 | 5 分钟端到端实战：4 种形态极简可运行代码、`validate`/`test`/`pack`、拖入 Oddot 与提 PR |
| **[MANIFEST_SPEC.md](MANIFEST_SPEC.md)** | 连接器作者 / 工具链作者 | `oddot.connector.v2` 全字段规范、4 种 `runtime` 完整 JSON、9 种 `user_config` 控件、JSONL Sync 协议与 v1 兼容 |
| **[CODEX_AND_MCPB_GUIDE.md](CODEX_AND_MCPB_GUIDE.md)** | MCP / Codex / Claude 开发者 | `.mcpb`/`.dxt`、Codex `plugin.json`/`mcp.json`、`server.json` 直接导入、`convert` 自动转换、写工具确认与 OAuth 2.1 路线图 |
| **[PERMISSIONS_AND_SECURITY.md](PERMISSIONS_AND_SECURITY.md)** | 所有开发者 / 安全评审者 | 权限清单、macOS TCC 原理、Keychain 隔离、SSRF/软链/XXE/ZIP 滑移防护、写确认、PII 脱敏与三级信任徽标 |
| **[UI_AND_ICONS_GUIDE.md](UI_AND_ICONS_GUIDE.md)** | 开发者 / 设计师 | 青摺（Aizuri）& 流光（Flow）双主题色板与图标规范、`app_bundle_ids`、1–2 次点击 UX、图文 README 与 Agent 指南模板 |
| **[COMMUNITY_SUBMISSION.md](COMMUNITY_SUBMISSION.md)** | 社区贡献者 | `sheepyedu/Oddot-connectors` 目录结构、PR 流程、`validate-pr.yml` 实际检查项、`publish-catalog.yml` 签名发布与迭代响应 |

---

## 下一步

- 想立刻跑通第一个连接器？前往 **[5 分钟快速上手实战](QUICKSTART.md)**。
- 手头已有 MCP Server 或 Codex Plugin？直接看 **[Codex / MCPB 生态迁移指南](CODEX_AND_MCPB_GUIDE.md)**。
- 准备提交到奇异点市场？先对照 **[权限与安全红线手册](PERMISSIONS_AND_SECURITY.md)** 与 **[社区投稿指南](COMMUNITY_SUBMISSION.md)** 完成自查。

[媒体处理与增量同步开发指南](MEDIA_AND_SYNC.md)
