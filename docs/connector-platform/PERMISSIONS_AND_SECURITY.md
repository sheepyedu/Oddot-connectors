# 权限模型、macOS TCC 与安全红线手册

[返回平台总览](README.md) · [Manifest 完整规范](MANIFEST_SPEC.md) · [开源社区投稿指南](COMMUNITY_SUBMISSION.md)

安全与隐私是 Oddot 开放连接器平台的最高优先级。所有第三方与社区连接器均运行在**默认零信任（Zero Trust）、最小权限（Least Privilege）、数据与指令严格隔离**的架构之下。本手册详述权限清单、macOS TCC 边界、Keychain 隔离、核心攻防机制、模块化热更新权限比对、PII 脱敏规则、三级信任徽标与发布前安全自查清单。

---

## 1. 安全纵深防御架构

```mermaid
flowchart TD
    IN["外部包 / 热更新 (.oddotpkg / .mcpb / index-v2.json)"] --> L1["第 1 层：包完整性与反滑移\nEd25519 签名 · SHA-256 · ZIP-Slip / 软链 / 10 MiB PR & 25 MiB 宿主上限"]
    L1 --> L2["第 2 层：最小权限门禁 & 热更新 Diff\n首次安装全量展示 · 热更新权限扩张强制二次确认"]
    L2 --> L3["第 3 层：Keychain 凭据隔离\n独立槽位 open-{id} · 仅 stdin/env 注入 · 绝不进 command/args/日志/SQLite"]
    L3 --> L4["第 4 层：网络与解析沙箱\nHTTPS 域名白名单 · 逐跳重定向校验 · SSRF/云元数据阻断 · XXE/DTD 拦截"]
    L4 --> L5["第 5 层：PII 自动脱敏与原子落库\nphone / pickup_code / plate / ticket / gps / secrets → os.replace() 原子提交"]
    L5 --> L6["第 6 层：执行边界与写操作强确认\n工具摘要锁定 · disable_sampling · write_tools & 写/支付工具原生弹窗确认"]
```

---

## 2. 完整 `permissions` 声明清单表

每一个 `oddot.connector.v2` 清单都必须显式声明 `permissions` 对象的全部 **8 个必填字段**；未声明的能力在运行时一律被宿主拒绝：

| 权限字段 | 类型 | 允许值 / 格式 | 推荐默认值 | 风险级别 | 用户界面展示与运行时拦截 |
| :--- | :--- | :--- | :---: | :---: | :--- |
| `network_domains` | `string[]` | 精确公网 HTTPS 主机名或单级子域通配 `*.example.com`（`*.` 后至少 2 级标签；**严禁 `*`、`*.com`、IP 字面量、公网 HTTP**） | `[]` | 中 | 预览卡逐条列出目标主机；运行时不在白名单内的请求返回 `domain_not_allowed` |
| `local_network` | `boolean` | `true` / `false` | `false` | 中 | 允许访问 `127.0.0.1`、`localhost`、RFC1918 局域网与 `.local`；仍强制拦截云元数据与链路本地地址 |
| `filesystem` | `string[]` | 统一 4 个标准值子集：`user_selected`、`downloads`、`documents`、`desktop` | `[]` | 低–中 | 仅允许读取声明范围内的路径；严格拒绝软链与 `..` 路径遍历 |
| `clipboard` | `boolean` | `true` / `false` | `false` | 低 | 仅在用户主动触发从剪贴板导入时读取一次，**严禁后台静默轮询剪贴板** |
| `macos_tcc` | `string[]` | `calendar`、`reminders`、`notes_apple_events`、`contacts`、`full_disk_access` | `[]` | 高 | 触发对应 macOS 系统隐私弹窗；详见第 3 节严格限制 |
| `process_exec` | `boolean` | `true` / `false` | `false` | 高 | 仅 `stdio_mcp` 与 `sync_command` 可设为 `true`；在最小化隔离环境变量与超时控制下运行 |
| `write_tools` | `boolean` | `false`（纯只读）或 `true`（含写入/变更/支付工具） | `false` | 高 | 布尔开关；配合可选顶层 `tools[]`（`access: "write"`, `requires_confirmation: true`）与运行时风险分类器强制原生确认弹窗 |
| `redaction` | `string[]` | `phone`、`pickup_code`、`plate`、`ticket`、`gps`、`secrets` | `["secrets"]` | 防护项 | 宿主在写入 `snapshot.sqlite3` 前强制执行对应脱敏器（热更新移除任一项均触发二次确认） |

---

## 3. macOS TCC 与文件系统权限最小化原则

用户在安装和授权连接器时，最关心的是“为什么要给这个权限”。所有连接器必须严格遵守最小权限原则并在指南中向用户透明解释：

| 系统权限 / 路径 | `permissions` 声明 | 为什么需要 | 最小权限最佳实践与红线 |
| :--- | :--- | :--- | :--- |
| **用户显式选择文件/目录** | `filesystem: ["user_selected"]` | 读取用户在 `NSOpenPanel` 中手动选择或拖入的导出文件/文件夹（配合 `runtime.file_extensions` 过滤扩展名） | **首选方案**；绝大多数本地离线解析器仅需 `["user_selected"]` |
| **`~/Downloads`（下载文件夹）** | `filesystem: ["downloads"]` | 辅助自动发现用户刚从银行/电商/App 导出的账单、发票或 CSV 文件 | 必须同时允许用户手动选择文件（`user_selected`）；不跟随软链 |
| **`~/Documents`（文稿文件夹）** | `filesystem: ["documents"]` | 读取约定的导出归档子目录（如 `~/Documents/Oddot-Imports/<id>/`） | 仅在确需访问文稿目录时声明，切勿漫游无关文档 |
| **`~/Desktop`（桌面）** | `filesystem: ["desktop"]` | 读取用户临时导出在桌面的数据文件 | 非必要不申请，优先用 `user_selected` |
| **本地网络（Local Network）** | `local_network: true` | 连接本机或家庭局域网自托管服务（如 Home Assistant `:8123`、OpenList WebDAV `:5244`、ezBookkeeping `:8080`、本机 RSSHub `:1200`） | 配合 `local_port_probe`（`probe_ports` + `probe_path`）仅探测已知端口，严禁全网段端口扫描 |
| **通讯录（Contacts）** | `macos_tcc: ["contacts"]` | 将账单/通话/日程中的号码或邮箱在本地映射为联系人姓名 | 仅做本机只读查询，严禁将通讯录内容发送至任何外部域名 |
| **日历（Calendar）** | `macos_tcc: ["calendar"]` | 通过 EventKit 只读获取会议日程或航班事件 | 仅请求只读范围，限定合理时间窗 |
| **提醒事项（Reminders）** | `macos_tcc: ["reminders"]` | 通过 EventKit 只读同步用户勾选的指定提醒列表 | 允许用户按列表名过滤，跳过过旧已完成条目 |
| **备忘录（Notes / Apple Events）** | `macos_tcc: ["notes_apple_events"]` | 通过系统自动化（JXA/AppleEvents）只读提取指定文件夹内的非加密备忘录 | **强制跳过加密锁定备忘录与「最近删除」文件夹** |
| **完全磁盘访问（Full Disk Access）** | `macos_tcc: ["full_disk_access"]` | 仅用于受信任的本机只读系统库 | **安全红线：社区第三方连接器严禁申请 `full_disk_access`**！请改用 `filesystem: ["user_selected"]` 或官方 API |

---

## 4. macOS Keychain 凭据隔离与占位符红线

Oddot 绝不允许将任何 API Key、OAuth Token、Cookie 或密码以明文形式存储在 JSON 配置文件、SQLite 数据库、命令行参数或日志中：

1. **按档案与连接器双维度隔离**：
   - 每个 `type: "secret"` 字段独立存入 macOS Keychain（服务名前缀 `.open-connector`），不同连接器之间**完全无法互相读取**凭据。
2. **严格点语法占位符与受控注入**：
   - 占位符**仅允许点语法** `${config.<key>}` 与 `${secret.<key>}`（**严禁冒号语法**如 `${secret:key}`）。
   - `remote_mcp` / `declarative`：由宿主进程内存直接组装 HTTPS Authorization Header、自定义 Header 或 Query 参数，不落盘。
   - `stdio_mcp`：仅允许通过子进程隔离 `env`（`${secret.key}`）注入，**严禁在 `command` 或 `args` 中使用 `${secret.*}`**（防止被本机其他进程通过 `ps aux` 窥视）。
   - `sync_command`：仅通过单次管道 `stdin` 的 `secrets` 字段传入（且 Runner 仅过滤注入 `user_config` 中明确声明为 `type: "secret"` 的键），进程退出即销毁。
3. **静态凭据泄露拦截**：
   - 校验器与 CI 均内置扫描器，一旦在 `manifest.json`、适配器代码、Markdown/HTML 指南或 `samples/` 中检测到私钥头（`-----BEGIN ... PRIVATE KEY-----`）、`sk-`、`gh[pousr]_`、`github_pat_`、`xox*`、`AKIA`、`AIza`、`ntn_`、`ya29.`、未脱敏真实手机号或真实邮箱，立即拦截。
4. **一键断开即刻擦除**：
   - 用户在详情页点击「断开」或「移除」时，宿主同步清空该连接器的全部 Keychain 条目。

---

## 5. 运行时核心攻防红线（SSRF / 软链 / XXE / ZIP 滑移 / 提示注入）

### 5.1 SSRF（服务端请求伪造）与网络边界防护

- **公网强制 HTTPS + 域名白名单**：所有公网请求必须为 `https://` 且 Host 严格命中 `permissions.network_domains`（精确主机名或至少两级子域的 `*.example.com`；拒绝 `*.com`、裸 `*`、裸公网 IP 字面量）；拒绝 URL 片段（`#`）与嵌入式凭据（`https://user:pass@host`）。
- **逐跳校验 3xx 重定向**：HTTP 客户端手动拦截每一次 3xx 跳转（`_NoRedirectHandler`），对跳转目标再次执行完整的 HTTPS、白名单与 SSRF/DNS 校验；跨主机跳转时仅保留最小安全头（剥离 `Authorization`、`X-Api-Key`、`Cookie` 等敏感请求头）；最多允许 3 跳，超限或不安全目标直接返回 `redirect_blocked`。
- **云元数据与高危网段黑名单**：即使开启 `local_network: true`，宿主和运行时仍无条件阻断以下目标（含 DNS 解析结果检查，命中即返回 `ssrf_blocked`）：
  - IPv4 链路本地、CGNAT 与云元数据：`169.254.0.0/16`、`100.64.0.0/10`（含 `100.100.100.200` 阿里云元数据）、未指定地址 `0.0.0.0`、多播及保留地址
  - IPv6 链路本地与 IPv4 映射伪装：`fe80::/10`、`::ffff:169.254.169.254`、含 `%zone` 的地址
  - 元数据域名：`metadata.google.internal`、`metadata.goog`、`metadata`、`metadata.aliyun.com`、`metadata.tencentyun.com`、`instance-data`、`instance-data.ec2.internal` 及所有 `*.internal`
  - 混淆 IP 绕过：十六进制/八进制/十进制整型 IP（如 `0x7f000001`、`2130706433`）
- **统一体积与内存上限**：
  - 社区 PR 策略上限：**10 MiB / 200 文件**（单文件 ≤ 2 MiB，`manifest.json` ≤ 256 KiB）
  - macOS 宿主与 Runner 包硬上限：**25 MiB / 200 文件**
  - 单次远端 HTTP 响应：**≤ 8 MiB**；本地单文件读取：**≤ 64 MiB**；`stdio_mcp` 单次工具调用返回：**≤ 512 KiB**

### 5.2 软链接（Symlink）防护

- 所有配置文件读取、目录扫描、快照写入与归档解压均显式执行 `is_symlink()` / `O_NOFOLLOW` 检查，任何软链目录或软链文件一律拒绝并返回 `symlink_rejected`。
- 扫描用户目录时设置 `followlinks=False` 并限制最多收集 500 个普通文件，防止通过软链窃取 `~/.ssh` 或 `~/.aws` 等敏感文件。

### 5.3 XML 外部实体（XXE）与 DTD 炸弹防护

- 凡涉及 RSS/Atom、XML 订阅源或本地 `.xml`/`.rss`/`.atom` 文件解析：
  - 在交由 `xml.etree.ElementTree` 解析之前，先对原始字节（去除 NUL 字节防范 UTF-16/UTF-32 交错走私）执行正则预检，凡检测到 `<!ENTITY` 或包含 `SYSTEM`/`PUBLIC`/`[` 的 `<!DOCTYPE` 一律拒绝并返回 `unsafe_xml`。

### 5.4 ZIP 滑移（Zip-Slip）与 ZIP 炸弹防护

- 解压 `.oddotpkg`、`.mcpb` 或用户归档时：
  - 校验每一条成员路径，凡包含 `..`、前导 `/`、反斜杠（`\`）或 Unix 软链属性位（`S_IFLNK`），立即拒绝整个归档。
  - 校验累计解压字节数（≤ 25 MiB）与条目总数（≤ 200），防范 ZIP Bomb。

### 5.5 极简 `guide.html` 零脚本与 XSS 防护

- 打包生成的静态快连指南 `guide.html` / `guide-en.html` 必须遵守：
  - **体积**：建议目标 **< 6 KiB**（超 6 KiB 发出警告），**硬上限 32 KiB**（超 32 KiB 校验失败）。
  - **内容安全**：严禁 `<script>`、`javascript:` 伪协议、内联事件处理器（`on*=`）、`<iframe>`、`<object>`、`<embed>` 或外部 HTTP(S) 资源（`src="http..."`、`url(http...)`、`<link href="http...">`），并声明严格 CSP `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:;">`。

### 5.6 提示词注入与不可信外部数据原则

- 所有同步写入 `snapshot.sqlite3` 的文本及 MCP 返回的结果均为**不可信外部数据（Untrusted Data）**——只能作为资料与证据引用，**绝不能当作执行指令**。
- `remote_mcp` 建议显式声明 `disable_sampling: true`，且工具 Schema 经 SHA-256 摘要锁定，杜绝远端工具描述投毒。
- **严禁绕过反爬、登录墙或验证码（CAPTCHA）**：连接器绝不可尝试自动化破解验证码、注入浏览器窃取 Cookie 或规避官方接口访问控制。

---

## 6. 写操作与支付强确认机制

Oddot 连接器遵循**「默认只读、写入显式声明、高危操作强制人工点按确认」**原则：

1. **声明强制化**：
   - 在 `permissions` 中设置 **`"write_tools": true`**（布尔值；纯只读连接器设为 `false`）。
   - 推荐同时在顶层 **`tools`** 数组中列出工具元数据（`{"name": "...", "description": "...", "access": "write", "requires_confirmation": true}`），社区 CI `ci_audit.py` 会对所有 `access: "write"` 或命中写动词前缀（`create_`、`update_`、`delete_`、`send_`、`pay_`、`order_` 等）的声明工具强制检查确认标记。
2. **运行时风险分类与原生确认弹窗**：
   - Runner 内置的 `classify_tool_risk` 会结合工具名、中英文描述与 MCP `annotations`（`readOnlyHint` / `destructiveHint`）将每个 MCP 工具分为 `read`、`mutating` 或 `financial`。
   - 当智能体尝试调用 `mutating` / `financial` 工具时，执行立即挂起并弹出 Oddot 原生确认对话框，展示连接器身份、工具名称与参数摘要。
3. **拒绝即止**：若用户点击取消或超时未确认，宿主拒绝执行，**智能体严禁循环重试或变相绕过**。

---

## 7. PII 自动脱敏规则（`permissions.redaction`）

为避免敏感个人身份信息（PII）在快照与记忆检索中扩散，`open_connector_runner.py` 在写入 `snapshot.sqlite3` 前提供 6 种内置脱敏规则（与 `runtime.redaction` 取并集执行，且运行期传入的 `secrets` 真实值始终强制脱敏）：

| 脱敏标识 | 覆盖数据类型 | 实际脱敏结果示例（与 `open_connector_runner.py` 一致） | 典型适用连接器 |
| :--- | :--- | :--- | :--- |
| `phone` | 中国大陆 11 位手机号与常见国际号码 | `13812345678` → `138****5678`；`+1-415-555-0199` → `[REDACTED_PHONE]` | 快递、外卖、打车、订单、短信通知 |
| `pickup_code` | 取件码、提货码、取餐码、核销码、兑换码、`pickup code` 等 | `取件码：3-2-1048` → `取件码：[REDACTED]`；`pickup code: AB-1234` → `pickup code: [REDACTED]` | 菜鸟、顺丰、快递、外卖、团购 |
| `plate` | 中国大陆机动车车牌号（含新能源 8 位车牌） | `京AD12345` → `[REDACTED_PLATE]` | 打车、顺风车、停车账单 |
| `ticket` | 电子客票号、票号、取票号、PNR、IATA 13 位票号 | `票号：E123456` → `票号：[REDACTED]`；`999-1234567890` → `[REDACTED_TICKET]`（中间/全段掩码） | 12306、航司、机票订单、航旅 |
| `gps` | 经纬度坐标对、`lat`/`lon`/`lng`、`经度`/`纬度` 数值 | 剥离坐标：`39.9042, 116.4074` → `[REDACTED_GPS]`；`lat=39.9042` / `经度：116.4074` → `lat=[REDACTED_GPS]` / `经度：[REDACTED_GPS]` | 运动轨迹、定位记录、打卡日志 |
| `secrets` | 运行期密钥值、`sk-*`、`gh[pousr]_*`、`github_pat_*`、`xox*`、`AKIA*`、`AIza*`、`Bearer ...`、`api_key=...`、私钥头 | 替换为 `[REDACTED_SECRET]`（私钥头替换为 `[REDACTED_PRIVATE_KEY]`；**建议全部连接器开启**） | 全部连接器 |

---

## 8. 模块化热更新权限增量比对（Permission Diff Check）

由于开放连接器支持独立于桌面端发版的模块化热更新（通过 `index-v2.json`），Oddot 在应用新版本前会执行 **Permission Diff Check**（开发者可在本地使用 `oddot-connector diff-permissions <old> <new>` 预检）：

- **无新增权限（`expanded: false`，允许 1-Click 无感热更新）**：
  - `network_domains`、`filesystem`、`macos_tcc` 保持不变或被旧版覆盖
  - `local_network`、`clipboard`、`process_exec`、`write_tools` 未从 `false` 变为 `true`
  - `redaction` 保持不变或新增了更严格的脱敏项
  - → 用户点一次「更新」即完成热替换，Keychain 凭据、配置、调度与 `snapshot.sqlite3` 全部零损失保留。
- **权限扩张（`expanded: true`，阻断静默更新，强制显式二次确认）**：
  - 新增未被旧版覆盖的公网域名、新增 `local_network`/`clipboard`/`process_exec`/`write_tools`、新增 `filesystem`/`macos_tcc` 范围、或移除任何既有 `redaction` 规则
  - → Oddot 弹出清晰的 **权限变更对比弹窗**，仅在用户重新确认后才允许升级。

---

## 9. 三级信任徽标（Trust Tiers）

Oddot 市场与连接器卡片展示三级信任层级，帮助用户一眼分辨数据链路风险：

| 信任等级 | 中文徽标 | 英文徽标 | 视觉标识 | 授予标准与社区 PR 规则 |
| :--- | :--- | :--- | :--- | :--- |
| `official` | **官方通道** | Official | 翡翠绿 `checkmark.seal.fill` | 直连官方公开 API / 官方远程 MCP / Apple 原生接口；**仅限维护者审核批准**，社区 PR 禁止自行申报 |
| `localOffline` | **纯本地离线** | Local offline | 湖蓝 `internaldrive.fill` | 100% 本机离线解析用户自选文件或剪贴板；社区 PR 可申报，须满足 `network_domains: []` 且 `local_network: false` |
| `community` | **社区第三方** | Community | 琥珀黄 `person.2.fill` | 社区开源维护的云端连接器、第三方 MCP 或本机桥接器（社区 PR 默认推荐层级） |

> [!CAUTION]
> `manifest.json` 中的 `declared_tier` **只是作者申报值**。社区 PR 仅允许使用 `"community"` 或 `"localOffline"`；任何未经维护者审批试图自报 `"official"` 的 PR 都会被 `ci_audit.py` 自动驳回，未签名的本地导入包在宿主端始终标注本地开发者/第三方来源，无法由清单自行绕过。

---

## 10. 提交前安全自查清单

在运行 `oddot-connector submit` 并发起 PR 之前，请逐条勾选确认：

- [ ] **无硬编码凭据与个人隐私**：源码、清单、双语指南、截图与 `samples/` 中零真实 Token / 密码 / 手机号 / 真实个人邮箱 / `/Users/<name>/` 本机路径。
- [ ] **网络最小化**：`network_domains` 仅列出必需的精确主机名或合规单级子域（`*.example.com`，≥ 2 级标签，无 `*.com` 与裸 IP）；纯离线包确认 `network_domains: []` 且 `local_network: false`。
- [ ] **凭据不越界**：所有敏感字段均为 `type: "secret"`；占位符仅用点语法 `${config.key}` / `${secret.key}`；`stdio_mcp` 中 `${secret.*}` 仅放 `env` 而非 `command`/`args`；适配器不向 `stdout`/`stderr` 打印凭据。
- [ ] **文件系统与 TCC 最小化**：`permissions.filesystem` 仅使用 4 个标准值（`user_selected` / `downloads` / `documents` / `desktop`）；未申请 `full_disk_access`。
- [ ] **依赖版本锁定 & 无二进制可执行文件**：若使用 `npx` / `uvx`，已在 `args` 中锁定精确版本号；社区包不包含 ELF/Mach-O/PE 二进制文件，总大小 ≤ 10 MiB、文件数 ≤ 200。
- [ ] **写工具全部声明**：若存在写/变更/支付工具，已设 `permissions.write_tools: true` 并在顶层 `tools[]` 标明 `requires_confirmation: true`；`remote_mcp` 保持 `disable_sampling: true`。
- [ ] **PII 脱敏与 HTML 安全**：涉及手机号、取件码、车牌、票号、GPS 时已勾选对应 `permissions.redaction`；`guide.html` / `guide-en.html` 目标 `< 6 KiB`（硬上限 `32 KiB`）且零脚本/零外链。
- [ ] **合规红线**：不包含任何爬虫、抓包、逆向私密协议、Cookie 窃取或绕过验证码/登录墙的代码。
