> 0.11 的投稿目录位于 [connectors/open-platform/community-registry](https://github.com/sheepyedu/Oddot-connectors/tree/main/connectors/open-platform/community-registry)。以下命令和目录树以该目录为起点。CI 只验证投稿，正式目录需要发布者签名并单独部署。用户本机凭据、数据缓存与导出不得提交。

# 开源社区投稿、自动化 CI 审核与发布指南

[返回平台总览](README.md) · [权限与安全红线](PERMISSIONS_AND_SECURITY.md) · [Manifest 完整规范](MANIFEST_SPEC.md)

奇异点市场（`https://syhy.work/oddot-connectors/`）完全开源透明，由 GitHub 仓库 **[sheepyedu/Oddot-connectors](https://github.com/sheepyedu/Oddot-connectors)** 驱动。开发者发起 Pull Request 经自动化 CI（`validate-pr.yml`）与维护者安全复核合入 `main` 分支后，发布流水线（`publish-catalog.yml`）便会自动构建确定性 `.oddotpkg`、生成可选 Ed25519 签名 `packages/<id>.oddotpkg.sig` 与 `index-v2.json`，几分钟内即可在全球上线一键安装与模块化热更新！

```mermaid
flowchart LR
    DEV["本地开发\nvalidate → test → pack → submit"] --> PR["Fork & PR 到\nsheepyedu/Oddot-connectors"]
    PR --> CI["自动化 CI\nvalidate-pr.yml\n(ci_audit.py + 试打包)"]
    CI -->|失败| FIX["按 PR 审核评论修复并重新 push"]
    FIX --> CI
    CI -->|全绿| REVIEW["维护者安全与 UX 复核"]
    REVIEW -->|合入 main| PUB["自动打包签名发布\npublish-catalog.yml\n.oddotpkg + .oddotpkg.sig + index-v2.json"]
    PUB --> LIVE["上线 syhy.work/oddot-connectors/\n支持 Deep-Link 一键安装 & 热更新"]
```

---

## 1. `sheepyedu/Oddot-connectors` 仓库目录结构

每个社区连接器在仓库的 `connectors/open-platform/community-registry/connectors/<id>/` 目录下拥有独立源码子目录，互不干扰：

```text
Oddot-connectors/
├── .github/
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
│       ├── validate-pr.yml        # PR 自动化审计（ci_audit.py）与确定性 .oddotpkg 试打包
│       └── publish-catalog.yml    # 合入 main 后全量审计、构建 .oddotpkg / .oddotpkg.sig / index-v2.json 并部署
├── scripts/
│   ├── ci_audit.py                # 零依赖安全、Schema、图标、静态 HTML、AST 与样例审计器
│   └── build_registry.py          # 确定性 .oddotpkg 打包器、Ed25519 签名器与 index-v2.json 生成器
├── connectors/
│   └── <id>/                      # 目录名必须与 manifest.json 中的 id 完全一致
│       ├── manifest.json          # [必填] oddot.connector.v2 清单
│       ├── assets/
│       │   ├── icon-light.svg     # [必填] 浅色主题图标（纯净静态 SVG 或 PNG）
│       │   └── icon-dark.svg      # [必填] 深色主题图标（纯净静态 SVG 或 PNG）
│       ├── README.md              # [必填] 中文用户指南 (guides.human_zh)
│       ├── README-en.md           # [必填] 英文用户指南 (guides.human_en)
│       ├── AGENT.md               # [推荐] Agent 排障指南 (guides.agent_zh / agent_en)
│       ├── SKILL.md               # [可选] Skill 技能说明 (guides.skill)
│       ├── guide.html             # [推荐] 目标 <6 KiB（硬上限 32 KiB）零 JS 中文快连页
│       ├── guide-en.html          # [推荐] 目标 <6 KiB（硬上限 32 KiB）零 JS 英文快连页
│       ├── adapter/               # [按需] sync_command / stdio_mcp 源码（开源审查）
│       └── samples/               # [推荐/本地模式必填] 脱敏离线样例，供测试与 CI 校验
├── CODEOWNERS
├── CONTRIBUTING.md
└── README.md
```

> [!IMPORTANT]
> - **每个 PR 仅允许修改你所提交的 `connectors/open-platform/community-registry/connectors/<id>/` 目录**，禁止修改 `.github/`、`scripts/` 或其他作者的连接器目录。
> - **社区 PR 策略体量上限**：单个连接器目录 **≤ 10 MiB / ≤ 200 文件**（单文件 ≤ 2 MiB，`manifest.json` ≤ 256 KiB），严禁提交编译后的二进制可执行文件（ELF / Mach-O / PE）。（macOS 宿主本地导入硬上限为 **25 MiB / 200 文件**。）
> - **社区 PR 信任层级**：`declared_tier` 仅可使用 `"community"` 或 `"localOffline"`；`"official"` 仅限维护者审批授予，社区 PR 自报会被 `ci_audit.py` 直接拒绝。

---

## 2. 完整投稿与 Fork / PR 流程

### 第 1 步：用 `oddot-connector submit` 生成校验报告与 PR 自查清单

```bash
# 1. 本地先完成完整校验、沙箱试跑与打包验收
oddot-connector validate ./my-connector
oddot-connector test ./my-connector
oddot-connector pack ./my-connector -o my-connector.oddotpkg

# 若为版本更新 PR，先运行权限增量比对并附在 PR 描述中：
oddot-connector diff-permissions ./prev-version/manifest.json ./my-connector/manifest.json

# 2. 运行 submit：执行 validate + test + 确定性 pack，并生成 checksums.json 与 PR_CHECKLIST.md
oddot-connector submit ./my-connector [--registry-dir /path/to/Oddot-connectors]
```

> [!NOTE]
> `oddot-connector submit` 负责本地终检与确定性打包：指定 `--registry-dir <repo>` 时，会自动将干净的连接器源码树复制到 `<repo>/connectors/open-platform/community-registry/connectors/<id>/`（自动跳过 `.git`、`__pycache__` 与打包成品），并把 `<id>-<version>.oddotpkg`、`checksums.json` 和 `PR_CHECKLIST.md` 分离输出到 `<repo>/dist/<id>/`；未指定时输出到同级 `submission-<id>/`。它**不会**自动执行 `git push` 或 `gh pr create`，你只需核对清单后执行 `git` 与 `gh pr create` 提交 `connectors/open-platform/community-registry/connectors/<id>/` 源码目录即可。

### 第 2 步：Fork 仓库并提交 Pull Request（`git` + `gh pr create`）

```bash
# 1. Fork 并克隆官方社区仓库
gh repo fork sheepyedu/Oddot-connectors --clone
cd Oddot-connectors

# 2. 创建独立分支（命名建议：feat/<id> 或 fix/<id>-v1.0.1）
git checkout -b feat/my-connector

# 3. 将你的连接器源码目录复制到 connectors/open-platform/community-registry/connectors/<id>/
cp -R /path/to/my-connector ./connectors/my-connector

# 4. 本地直接运行社区仓库同款审计脚本预检
python3 scripts/ci_audit.py ./connectors/my-connector

# 5. 提交并创建 Pull Request
git add connectors/my-connector
git commit -m "feat(connector): add my-connector v1.0.0"
git push -u origin feat/my-connector
gh pr create --title "Add connector: my-connector (v1.0.0)" --fill
```

### PR 描述必备自查信息

请在 PR 正文中粘贴 `PR_CHECKLIST.md` 并简要补充：
- **连接器简介与形态**：`remote_mcp` / `stdio_mcp` / `declarative` / `sync_command`，数据范围与预计点击次数（`estimated_clicks`）。
- **版本变更与权限 Diff**（更新类 PR 必填）：粘贴 `oddot-connector diff-permissions <old> <new>` 的 JSON 结果，明确说明属于「无新增权限无感热更新」还是「权限扩张需二次确认」。
- **v1 兼容升级说明**（如适用）：若声明了 `upgrades_from`，附带本地从 v1 迁移至 v2 后历史数据/凭据零丢失的验收结果。
- **测试证据**：贴上本地 `oddot-connector validate`、`oddot-connector test` 与 `python3 scripts/ci_audit.py` 通过输出。

---

## 3. 自动化 CI 实际检查项明细（`validate-pr.yml`）

每次推送 PR，GitHub Actions 会自动在 `ubuntu-latest`（Python 3.12）执行 `.github/workflows/validate-pr.yml`，核心包含 **变更检测 → `scripts/ci_audit.py` 审计 → `scripts/build_registry.py --only <id>` 试打包 → 自动发表/更新 PR 审核评论**：

| 检查项 | `ci_audit.py` / `validate-pr.yml` 实际校验内容 | 失败结果 |
| :--- | :--- | :---: |
| **1. 目录与 ID 校验** | 通过 `git diff` 定位变更的 `connectors/open-platform/community-registry/connectors/<id>/`；校验 `<id>` 匹配 `^[a-z][a-z0-9-]{1,47}$`、非保留名（`oddot`/`system`/`local`/`wechat`/`default`/`open`/`account`/`accounts`/`builtin`/`core`）、不使用保留前缀（`open-`/`local-`/`account-`/`community-`），且与 `manifest.json` 的 `id` 完全一致 | 阻断 |
| **2. 文件树、体积与二进制拦截** | 拒绝软链目录/文件、路径逃逸、`.DS_Store`、`.env` / `.env.*` 与二进制可执行文件（ELF / Mach-O / PE）；强制上限 **≤ 10 MiB / ≤ 200 文件 / 单文件 ≤ 2 MiB / `manifest.json` ≤ 256 KiB** | 阻断 |
| **3. Manifest v2 与 UX 元数据** | 校验 `format == "oddot.connector.v2"`、SemVer `version`、中英文 `name`/`scope`、合法 `category`、`author`、SPDX `license`、`estimated_clicks`（1–10）、`quick_steps`（1–5 步）以及全部 URL 均为 `https://`（不含内嵌凭据） | 阻断 |
| **4. 信任层级校验** | 禁止社区 PR 自报 `declared_tier: "official"`（仅允许 `"community"` 或 `"localOffline"`） | 阻断 |
| **5. 权限、SSRF 与命令白名单** | 校验 `permissions.network_domains`（精确主机名或 `*.example.com`，拒绝 `*.com`、裸 `*`、私网/保留 IP 与云元数据主机）、`local_network`、`filesystem` 安全路径、本地模式零外网域名；校验 `stdio_mcp`/`sync_command` 命令属于允许列表（`uvx`/`uv`/`npx`/`node`/`python3`/`python`/`deno`/`bun` 或包内 `./script`）且不含危险 Shell 模式（`curl \| sh`、`sudo`、`rm -rf /`、`chmod 777` 等） | 阻断 |
| **6. 写工具门禁校验** | 若顶层声明了 `tools[]`，所有 `access: "write"`、`mutating: true` 或命中写动词前缀（`create_`、`update_`、`delete_`、`pay_`、`order_` 等）的工具**必须**显式声明 `requires_confirmation: true` | 阻断 |
| **7. 双语 README 与双主题图标** | 校验存在中英文 README（`README.md` + `README-en.md` 或 `guides.human_*`，以 `# ` 开头且 ≥ 60 字符）；校验 `light`/`dark` 双主题图标（`assets/icon-{light,dark}.{svg,png}` 或 `icons/{light,dark}.{svg,png}`），对 SVG 做 XML 与脚本/外链审计，对 PNG 做文件头校验 | 阻断 |
| **8. 凭据/PII/禁词/静态 HTML/代码 AST 扫描** | 扫描文本文件拦截私钥、`sk-`、`gh[pousr]_`、`xox*`、`lin_api_`、`ya29.`、`AIza`、`ntn_`、`AKIA`、硬编码 Bearer、`/Users/<name>/` 个人路径、非样例邮箱、未脱敏真实手机号与禁止版本标签；对 `.html`/`.htm` 做零脚本/零 iframe/零外链 XSS 审计；对 `.py` 做 AST 安全检查（禁止 `eval`/`exec`/`pickle.load(s)`/`os.system`/`shell=True`）；对 `.sh`/`.command` 做 `bash -n` 语法检查 | 阻断 |
| **9. 脱敏样例与声明式试解析** | 校验 `samples/` 或 `tests/` 下 JSON/JSONL/XML/CSV 样例合法性（`local_file` 与 `declarative` HTTP 模式必填样例）；若存在 `sample-response.json` 则执行声明式映射 dry-run | 阻断 |
| **10. 确定性 `.oddotpkg` 试打包与评论** | 审计通过后运行 `scripts/build_registry.py --only <id>` 试打确定性 `.oddotpkg`，将 `SHA256SUMS.txt` 与权限/步骤摘要一并发表或更新到 PR 评论（`<!-- oddot-connector-audit -->`） | 阻断 |

---

## 4. 自动签名发布与模块化热更新（`publish-catalog.yml`）

PR 合入 `main` 分支后，GitHub Actions 自动触发 `.github/workflows/publish-catalog.yml`：

1. **全量安全审计**：对 `connectors/` 下所有社区连接器运行 `python3 scripts/ci_audit.py --all --connectors-dir connectors`。
2. **构建确定性 `.oddotpkg` 与 Ed25519 签名**：运行 `scripts/build_registry.py`，按固定时间戳打包规范化 ZIP 归档；当仓库配置了 `ODDOT_REGISTRY_SIGNING_KEY` 时，自动生成 Base64 Ed25519 签名并写入索引 `signature` 字段与旁路签名文件 **`packages/<id>.oddotpkg.sig`**。
3. **发布至 `https://syhy.work/oddot-connectors/`**：
   - 更新全局目录索引 `https://syhy.work/oddot-connectors/index-v2.json` 与 `SHA256SUMS.txt`
   - 发布归档与签名侧文件 `packages/<id>.oddotpkg`、`packages/<id>.oddotpkg.sig` 及可选静态快连页 `packages/<id>.guide.html`
4. **客户端模块化热更新**：
   - 已安装该连接器的 Oddot 用户无需等待 Oddot App 发版，客户端检测到 `index-v2.json` 中的新 `version` 后自动执行 **Permission Diff Check**：
     - **权限未扩张** → 1-Click 无感热更新，原子替换包体并保留 Keychain 凭据、配置、调度与 `snapshot.sqlite3`。
     - **权限有扩张** → 弹出权限 Diff 对比卡，需用户重新确认后方可升级。

### 在你自己的项目 README 放置一键安装按钮

- **奇异点市场目录包 Deep-Link**（推荐）：
  ```markdown
  [![Install in Oddot](https://img.shields.io/badge/Install%20in-Oddot-1D3657?style=for-the-badge)](oddot://connector/install?id=<id>&market=oddot)
  ```
- **外部 HTTPS 直链导入 Deep-Link**（适合尚未上架市场或自托管 `.oddotpkg` 分发；Oddot 会在下载前弹窗请用户确认远程主机名）：
  ```text
  oddot://connector/import?url=https%3A%2F%2Fexample.com%2Fpackages%2Fmy-connector.oddotpkg
  ```

---

## 5. 常见打回原因排查表

| CI / 审核打回原因 | 根因说明 | 快速修复方法 |
| :--- | :--- | :--- |
| 目录名 / `manifest.id` 不合规 | ID 含大写/下划线、使用保留名，或目录名与 `manifest.id` 不一致 | 改为 `^[a-z][a-z0-9-]{1,47}$` 并保证 `connectors/open-platform/community-registry/connectors/<id>/` 与 `manifest.id` 一致 |
| 社区 PR 自报 `declared_tier: "official"` | 非维护者 PR 不允许自声明 `official` | 改为 `"community"` 或 `"localOffline"`（离线零外网包） |
| 体积超限或包含二进制文件 | 目录超 `10 MiB` / `200` 文件、单文件超 `2 MiB`，或包含 ELF/Mach-O/PE 二进制 | 清理无用资产，改用开源脚本或标准运行时启动器（`python3`/`node`/`npx`/`uvx`） |
| `guide.html` 体积超限或含不安全结构 | 超过 `32 KiB` 硬上限（或超 `6 KiB` 建议目标），或含 `<script>` / `on*=` / 外链资源 | 删除脚本与外链，交由 `oddot-connector pack` 自动生成极简静态 HTML |
| 凭据 / PII / 个人路径泄露 | 样例、代码或指南中残留真实 Token、个人邮箱、真实手机号或 `/Users/<name>/` | 替换为占位符（如 `REPLACE_WITH_YOUR_TOKEN`、`user@example.com`）与合成测试数据 |
| Python AST 安全检查失败 | `.py` 适配器中使用了 `eval()`、`exec()`、`pickle.load(s)`、`os.system()` 或 `shell=True` | 改用安全的 `json` / `subprocess.run(..., shell=False)` 列表参数调用 |
| 写工具缺少确认声明 | 顶层 `tools[]` 中写操作工具未设 `requires_confirmation: true` | 在对应工具中补上 `"requires_confirmation": true` 并设 `permissions.write_tools: true` |
| `${secret.*}` 出现在 `command`/`args` 或使用冒号语法 | 违反凭据注入与占位符规范 | 改为点语法 `${secret.key}`，且仅放于 `runtime.env` / `headers` / `query` 或经 `stdin` 传递 |
| `npx` / `uvx` 未锁定版本号 | 未固定依赖版本存在供应链漂移风险 | 在 `args` 中固定精确版本（如 `@scope/pkg@1.2.3` 或 `pkg==0.6.2`） |

---

## 6. 版本迭代、弃用与安全响应流程

### 6.1 SemVer 版本迭代规范

- **补丁升级（`PATCH`，如 `1.0.0 → 1.0.1`）**：修复解析 Bug、更新指南文案或图标、**不新增权限、不改 `user_config` 必填项** → 用户享 1-Click 无感热更新。
- **功能升级（`MINOR`，如 `1.0.1 → 1.1.0`）**：新增可选配置项或新只读能力；若未扩张权限依然无感热更新，若新增域名或写工具将触发客户端 Permission Diff 二次确认。
- **破坏性变更（`MAJOR`，如 `1.1.0 → 2.0.0`）**：修改必填配置结构或更换底层协议，必须在 PR 与指南顶部写明迁移步骤。

### 6.2 弃用与下架

若上游服务停止维护或连接器不再可用，作者可提交 PR 说明弃用或申请从市场下架；已安装用户本机的历史只读快照不会被强制删除，仍可在本地查阅。

### 6.3 安全漏洞应急响应

- **发现漏洞**：若在任何已上架连接器中发现凭据泄露、SSRF 绕过、依赖投毒或恶意工具描述，请**不要公开提 Issue**，请直接通过 [sheepyedu/Oddot-connectors](https://github.com/sheepyedu/Oddot-connectors) 的 GitHub Private Vulnerability Reporting（Security Advisories）私密上报。
- **当前处理流程**：维护团队确认高危事件后，立即通过紧急维护者 PR 下架或修复受影响连接器，并由 `publish-catalog.yml` 重新生成与部署 `index-v2.json`；常规安全修复走绿色通道合入并通过热更新推送。
- **自动化 `revoked.json` 吊销订阅源（Roadmap）**：在客户端自动拉取签名吊销清单 `revoked.json` 并一键停用受影响历史版本的机制处于 **Roadmap 规划中**，目前以目录紧急移除与安全公告响应为主。
