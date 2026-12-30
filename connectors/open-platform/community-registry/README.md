# Oddot Community Connectors · 奇异点开源连接器社区注册表

> Official open-source community registry (`https://github.com/sheepyedu/Oddot-connectors`) & CI/CD pipeline for the **Oddot Open Connector Platform**.
>
> **奇异点（Oddot）开源连接器开放平台**的社区注册表仓库与自动化审核发布流水线。

---

## 目录 / Overview

- **中文说明**
  - 用户如何在 Oddot 中一键安装连接器
  - 开发者如何 Fork 仓库并提交连接器 PR
  - 支持的标准运行模式（`oddot-connector-v2.schema.json`）
  - 自动化安全审计与发布流水线
- **English Guide**
  - Installing connectors via `oddot://` deep links or `.oddotpkg`
  - Forking and submitting a Pull Request
  - Supported runtime types & security guarantees

---

## 一、用户如何浏览与安装（中文）

1. 打开公开连接器目录网站：**`https://syhy.work/oddot-connectors/`**。
2. 按通道类型（官方通道 / 纯本地离线 / 社区扩展）、6 大场景分类或运行模式检索需要的连接器。
3. 在任意卡片上点击 **「在奇异点中一键安装 ⚡」**：
   - 统一唤起标准协议链接：`oddot://connector/install?id=<id>&market=oddot`
4. Oddot 客户端会自动拉取包文件、校验 SHA-256（及可选发布者 Ed25519 签名），展示完整的 **权限与风险预览卡片**，经你确认后才会启用。
5. 如需离线审阅，也可直接下载 `<id>.oddotpkg`（标准 ZIP 格式），解压检查全部明文文件后再在奇异点的「导入连接器」中手动导入。

> **安全提醒**：社区连接器来自第三方开源贡献者。安装前请核对作者、源代码仓库、声明的网络域名与读写权限，切勿在公开页面输入任何个人密钥或令牌。

---

## 二、开发者如何 Fork 并通过 PR 投稿

详细步骤请参阅 [CONTRIBUTING.md](./CONTRIBUTING.md)。核心流程只需 4 步：

```bash
# 1. Fork https://github.com/sheepyedu/Oddot-connectors 并克隆到本地，创建功能分支
git checkout -b feat/connector-my-service

# 2. 在 connectors/<id>/ 下编写 manifest.json、双语 README、双主题图标与合成测试样本
mkdir -p connectors/my-service/{assets,samples}

# 3. 本地运行零依赖安全与规范审计（与 GitHub PR CI 完全一致）
python3 scripts/ci_audit.py connectors/my-service

# 4. 本地模拟打包为确定性 .oddotpkg 与 index-v2.json
python3 scripts/build_registry.py --connectors-dir connectors --output /tmp/oddot-dist --only my-service
```

提交 Pull Request 后：

1. **自动审计 (`validate-pr.yml`)**：严格校验变更目录名（`^[a-z][a-z0-9-]{1,47}$`），执行标准 Schema 校验、密钥/PII 泄露扫描、软链接与二进制拦截、SSRF 与域名合规检查、写操作门控检查、双主题图标与严格 HTML 白名单安全校验、样本干跑校验，并在 PR 评论区自动发布结构化审计报告。
2. **人工复核**：由 `CODEOWNERS` 指定的维护者复核权限必要性与代码逻辑。
3. **自动签名发布 (`publish-catalog.yml`)**：合并到 `main` 后，自动打包确定性 `.oddotpkg`、计算 `SHA256SUMS.txt`、使用离线/CI 签名密钥（`ODDOT_REGISTRY_SIGNING_KEY`）生成可选 Ed25519 签名、刷新 `index-v2.json` 并同步到 `syhy.work/oddot-connectors/`。

---

## 三、支持的连接器运行模式 / Supported Runtime Types

| `runtime.type` (`runtime.kind`) | 适用场景 / Use Case | 权限基线 / Security Baseline |
| --- | --- | --- |
| `remote_mcp` | 官方或社区托管的远程 HTTPS MCP 服务（Streamable HTTP / SSE） | 仅允许 `permissions.network_domains` 声明的 HTTPS 域名，严禁内网/元数据 SSRF |
| `stdio_mcp` | 本机 Stdio MCP 进程（兼容 Codex `mcp.json`、`uvx`、`npx`） | 必须声明 `permissions.process_exec: true`，显式命令白名单，禁止拼接 Shell 管道 |
| `declarative` (`http_json` / `rss_atom`) | 零代码声明式 HTTPS REST / JSON / RSS 数据源 | 声明式只读请求与字段映射，零可执行脚本 |
| `declarative` (`local_file` / `clipboard`) | 纯本地离线文件/导出快照解析（CSV/JSON/XML/ICS/Markdown） | `permissions.network_domains` 必须为空 `[]`，文件范围仅限 `user_selected`/`downloads`/`documents`/`desktop` |
| `sync_command` | 本机明文 Python/Node/Shell 增量同步脚本（JSONL Sync Protocol） | 必须声明 `permissions.process_exec: true`，全明文可审阅，禁止二进制与软链接 |

---

## 四、仓库结构 / Repository Structure

```text
Oddot-connectors/
├── .github/
│   ├── PULL_REQUEST_TEMPLATE.md     # 结构化 PR 审核清单
│   └── workflows/
│       ├── validate-pr.yml          # PR 自动安全审计与评论报告
│       └── publish-catalog.yml      # 合并后确定性打包、签名与发布
├── connectors/
│   └── <connector-id>/
│       ├── manifest.json            # format: "oddot.connector.v2", schema_version: 2
│       ├── README.md                # 中文使用与权限说明
│       ├── README-en.md             # English setup & permissions guide
│       ├── guide.html               # 可选：静态极简 3 步 HTML 指南
│       ├── assets/
│       │   ├── icon-light.svg       # 浅色主题图标（或 .png）
│       │   └── icon-dark.svg        # 深色主题图标（或 .png）
│       └── samples/
│           └── sample-input.json    # 合成样本数据（零真实 PII/密钥）
├── scripts/
│   ├── ci_audit.py                  # Python 3.9+ 零依赖安全审计脚本
│   └── build_registry.py            # 确定性 .oddotpkg 打包与 index-v2.json 生成器
├── CODEOWNERS
├── CONTRIBUTING.md
├── LICENSE                          # MIT
└── README.md
```

---

## English Quick Start

### For Users

1. Browse **`https://syhy.work/oddot-connectors/`** to search curated and community connectors by trust tier, category, or runtime mode.
2. Click **One-Click Install in Oddot** (`oddot://connector/install?id=<id>&market=oddot`).
3. Review the permission preview inside Oddot before approving. Oddot verifies the SHA-256 digest (and Ed25519 publisher signature when present) before installing.

### For Developers

1. Fork **`https://github.com/sheepyedu/Oddot-connectors`** and add your connector under `connectors/<your-id>/` with canonical `manifest.json` (`format: "oddot.connector.v2"`, `schema_version: 2`), bilingual docs (`README.md` + `README-en.md`), dual-theme icons (`assets/icon-light.svg` + `assets/icon-dark.svg`), and synthetic fixtures under `samples/`.
2. Run the zero-dependency audit locally:
   ```bash
   python3 scripts/ci_audit.py connectors/<your-id>
   ```
3. Verify deterministic `.oddotpkg` packaging locally:
   ```bash
   python3 scripts/build_registry.py --connectors-dir connectors --output /tmp/dist --only <your-id>
   ```
4. Open a Pull Request and complete the checklist. Once CI passes and a maintainer approves and merges, `publish-catalog.yml` automatically packs, hashes, signs, and publishes your connector to `index-v2.json`.

See [CONTRIBUTING.md](./CONTRIBUTING.md) for the full manifest schema and security rules.
