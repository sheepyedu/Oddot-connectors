# 5 分钟快速上手实战（Quickstart）

[返回平台总览](README.md) · [English Portal](README-en.md) · [Manifest 完整规范](MANIFEST_SPEC.md)

本指南带你用官方 CLI SDK（`connectors/open-platform/oddot-connector`）在 5 分钟内走完 **初始化 → 编写 → 校验 → 沙箱测试 → 打包 `.oddotpkg` → 拖入 Oddot 实机验证 → 提 PR 上架** 的全流程，并提供 4 种连接器形态的极简可运行示例。

```mermaid
flowchart LR
    A["1. init 初始化"] --> B["2. 编写 manifest 与指南"]
    B --> C["3. validate 静态校验"]
    C --> D["4. test 沙箱试跑"]
    D --> E["5. pack 打包 .oddotpkg"]
    E --> F["6. 拖入 Oddot 实机验收"]
    F --> G["7. submit + PR 上架"]
```

---

## 环境准备

- **macOS** 并已安装最新 Oddot 桌面端
- **Python 3.9+**（推荐 3.12+；CLI SDK 与 Runner 均零第三方依赖，仅用标准库）
- 若使用 `stdio_mcp` 的 Node / uvx 工具，需提前安装对应运行时（`node`/`npx` 或 `uvx`）

将仓库内的 CLI 工具加入 `PATH` 或直接通过路径执行：

```bash
# 方式一：直接通过仓库路径执行
./connectors/open-platform/oddot-connector --help

# 方式二：当前终端加入 PATH（推荐）
export PATH="$PWD/connectors/open-platform:$PATH"
oddot-connector --version
```

---

## 第 1 步：初始化连接器脚手架

根据你的连接器形态选择 `--mode` 参数（`declarative` | `remote_mcp` | `stdio_mcp` | `sync_command`）：

```bash
oddot-connector init my-demo --mode declarative
cd my-demo
```

可选参数：`--dir <父目录>` 指定输出父目录，`--force` 覆盖已有非空目录。命令会生成规范的 `.oddotpkg` 源码目录：

```text
my-demo/
├── manifest.json         # 核心清单（oddot.connector.v2）
├── assets/
│   ├── icon-light.svg    # 浅色主题图标（SVG 或 512×512 PNG）
│   └── icon-dark.svg     # 深色主题图标（SVG 或 512×512 PNG）
├── README.md             # 中文用户指南 (guides.human_zh)
├── README-en.md          # 英文用户指南 (guides.human_en)
├── AGENT.md              # Agent 引导与排障 (guides.agent_zh / agent_en)
├── SKILL.md              # 可选：智能体技能定义 (guides.skill)
├── guide.html            # 极简离线中文快连 HTML (guides.quick_html_zh，目标 <6 KiB / 硬上限 32 KiB，零 JS)
├── guide-en.html         # 极简离线英文快连 HTML (guides.quick_html_en，目标 <6 KiB / 硬上限 32 KiB，零 JS)
├── adapter/              # 仅 stdio_mcp (server.py) / sync_command (sync.py) 模式生成
└── samples/
    └── sample-data.json  # 用于本地 test 与 CI 验收的脱敏样例
```

> [!TIP]
> 连接器 `id` 必须匹配 `^[a-z][a-z0-9-]{1,47}$`（仅小写字母、数字和连字符）。安装到 Oddot 后，宿主会为其分配全局隔离的运行时 ID `open-<id>`（例如 `open-my-demo`）；但在 `oddot.sync.v1` `stdin` 载荷中，`connector_id` 传递的是原始 `<id>`（slug）。

---

## 第 2 步：编写你的连接器（4 种形态极简可运行代码）

以下给出 4 种形态的最小完整实现（均通过 `oddot-connector validate` 零报错），按你的场景任选其一直接复制使用。

### 形态 A：`declarative`（零代码 — 适合本地文件 / RSS / REST JSON / 剪贴板）

无需写一行代码！下面示例通过声明式映射离线解析个人书摘 JSON 文件（纯本地离线，零网络请求）：

`manifest.json`：

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "reading-notes-demo",
  "version": "1.0.0",
  "name": "本地书摘示例",
  "name_en": "Local Reading Notes",
  "scope": "离线解析本地书摘 JSON / JSONL 文件",
  "scope_en": "Offline parser for local reading note JSON/JSONL files",
  "author": {
    "name": "Oddot Developer",
    "github": "your-handle"
  },
  "license": "MIT",
  "category": "socialMedia",
  "declared_tier": "localOffline",
  "keywords": ["阅读", "书摘", "笔记", "reading", "notes"],
  "estimated_clicks": 1,
  "quick_steps": [
    {
      "title_zh": "拖入书摘 JSON 文件",
      "title_en": "Drop your reading notes JSON file",
      "detail_zh": "点击「选择文件」或直接把 JSON 文件拖入详情页即可离线解析。",
      "detail_en": "Click Choose File or drop your JSON file into Oddot for offline parsing."
    },
    {
      "title_zh": "点击「连接并同步」完成归档",
      "title_en": "Click Connect & Sync",
      "detail_zh": "100% 本机离线解析并自动脱敏密钥片段，无需联网或账号。",
      "detail_en": "100% local offline parsing with secret redaction — no network or login required."
    }
  ],
  "hot_update": {
    "channel": "catalog",
    "min_app_version": "0.11.0"
  },
  "icons": {
    "light": "assets/icon-light.svg",
    "dark": "assets/icon-dark.svg",
    "symbol": "book.closed.fill",
    "accent_hex": "#2F5E5B"
  },
  "guides": {
    "human_zh": "README.md",
    "human_en": "README-en.md",
    "agent_zh": "AGENT.md",
    "agent_en": "AGENT.md",
    "skill": "SKILL.md",
    "quick_html_zh": "guide.html",
    "quick_html_en": "guide-en.html"
  },
  "runtime": {
    "type": "declarative",
    "kind": "local_file",
    "file_extensions": [".json", ".jsonl"],
    "items_path": "highlights",
    "mapping": {
      "id": "id",
      "title": "book_title",
      "body": "quote",
      "time": "created_at",
      "mine": "is_mine"
    },
    "redaction": ["secrets"]
  },
  "user_config": [
    {
      "key": "source_path",
      "type": "file",
      "label_zh": "书摘导出文件",
      "label_en": "Reading notes export file",
      "placeholder_zh": "选择包含 highlights 数组的 .json 或 .jsonl 文件",
      "placeholder_en": "Choose a .json or .jsonl file containing a highlights array",
      "help_zh": "选择或拖入导出的书摘文件，扩展名过滤由 runtime.file_extensions 声明。",
      "help_en": "Choose or drop an exported notes file; extension filtering uses runtime.file_extensions.",
      "required": true
    }
  ],
  "permissions": {
    "network_domains": [],
    "local_network": false,
    "filesystem": ["user_selected"],
    "clipboard": false,
    "macos_tcc": [],
    "process_exec": false,
    "write_tools": false,
    "redaction": ["secrets"]
  }
}
```

配套 `samples/sample-data.json`：

```json
{
  "highlights": [
    {
      "id": "hl-001",
      "book_title": "设计心理学",
      "quote": "好的设计不需要说明书，它通过可见性与反馈引导用户完成下一步。",
      "created_at": "2026-12-29T10:30:00Z",
      "is_mine": true
    }
  ]
}
```

---

### 形态 B：`remote_mcp`（零代码 — 接入远程 Streamable HTTP / SSE MCP）

适合已有公网 HTTPS MCP 服务的 SaaS 或自建只读网关，通过 `smart_paste: true` 实现 **1–2 次点击** 填好凭据：

`manifest.json`：

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "weather-mcp-demo",
  "version": "1.0.0",
  "name": "气象远程 MCP",
  "name_en": "Weather Remote MCP",
  "scope": "按需查询城市实时天气与未来 7 天预报",
  "scope_en": "On-demand city weather and 7-day forecast via remote MCP",
  "author": {
    "name": "Oddot Developer",
    "github": "your-handle"
  },
  "homepage": "https://weather.example.com",
  "license": "MIT",
  "category": "mapsTravel",
  "declared_tier": "community",
  "keywords": ["天气", "气象", "MCP", "weather"],
  "estimated_clicks": 2,
  "quick_steps": [
    {
      "title_zh": "获取只读 API Key",
      "title_en": "Get Read-Only API Key",
      "detail_zh": "在气象服务控制台创建只读密钥并复制。",
      "detail_en": "Create and copy a read-only key in the weather provider console.",
      "action_url": "https://weather.example.com/console/keys",
      "action_label_zh": "打开控制台",
      "action_label_en": "Open Console"
    },
    {
      "title_zh": "智能粘贴并一键连接",
      "title_en": "Smart Paste & Connect",
      "detail_zh": "粘贴密钥或 mcpServers JSON，凭据仅加密保存在 macOS 钥匙串。",
      "detail_en": "Paste your key or mcpServers JSON; secrets stay encrypted in macOS Keychain."
    }
  ],
  "hot_update": {
    "channel": "catalog",
    "min_app_version": "0.11.0"
  },
  "icons": {
    "light": "assets/icon-light.svg",
    "dark": "assets/icon-dark.svg",
    "symbol": "cloud.sun.fill",
    "accent_hex": "#295B79"
  },
  "guides": {
    "human_zh": "README.md",
    "human_en": "README-en.md",
    "agent_zh": "AGENT.md",
    "agent_en": "AGENT.md",
    "skill": "SKILL.md",
    "quick_html_zh": "guide.html",
    "quick_html_en": "guide-en.html"
  },
  "runtime": {
    "type": "remote_mcp",
    "transport": "streamable-http",
    "url": "https://mcp.weather.example.com/mcp",
    "auth": {
      "type": "bearer",
      "secret_field": "api_key"
    },
    "disable_sampling": true,
    "cache_ttl_s": 300,
    "default_args": {
      "units": "${config.units}"
    }
  },
  "user_config": [
    {
      "key": "api_key",
      "type": "secret",
      "label_zh": "API Key",
      "label_en": "API Key",
      "placeholder_zh": "粘贴密钥、mcpServers JSON 或 curl 命令",
      "placeholder_en": "Paste API key, mcpServers JSON, or curl snippet",
      "smart_paste": true,
      "portal_url": "https://weather.example.com/console/keys",
      "portal_label_zh": "获取 API Key",
      "portal_label_en": "Get API Key",
      "required": true
    },
    {
      "key": "units",
      "type": "select",
      "label_zh": "温度单位",
      "label_en": "Temperature units",
      "default_value": "metric",
      "options": [
        { "value": "metric", "label_zh": "摄氏度 (°C)", "label_en": "Celsius (°C)" },
        { "value": "imperial", "label_zh": "华氏度 (°F)", "label_en": "Fahrenheit (°F)" }
      ]
    }
  ],
  "permissions": {
    "network_domains": ["mcp.weather.example.com"],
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

---

### 形态 C：`stdio_mcp`（本机子进程 MCP — Python / Node / npx / uvx / Binary）

适合把本地 MCP Server 封装进 `.oddotpkg`，通过 `${config.key}` 与 `${secret.key}` 注入 `env` 环境变量（凭据**绝不可**放入 `command` 或 `args` 中）：

`manifest.json`：

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "markdown-wiki-mcp",
  "version": "1.0.0",
  "name": "本地知识库 MCP",
  "name_en": "Local Wiki MCP",
  "scope": "只读检索本机 Markdown 知识库目录",
  "scope_en": "Read-only search over a local Markdown knowledge folder",
  "author": {
    "name": "Oddot Developer",
    "github": "your-handle"
  },
  "license": "MIT",
  "category": "office",
  "declared_tier": "localOffline",
  "keywords": ["markdown", "wiki", "知识库", "mcp"],
  "estimated_clicks": 1,
  "quick_steps": [
    {
      "title_zh": "选择本地 Markdown 目录",
      "title_en": "Select Local Markdown Folder",
      "detail_zh": "指定你的知识库文件夹，全程本机只读检索。",
      "detail_en": "Choose your Markdown notes folder for offline read-only search."
    }
  ],
  "hot_update": {
    "channel": "catalog",
    "min_app_version": "0.11.0"
  },
  "icons": {
    "light": "assets/icon-light.svg",
    "dark": "assets/icon-dark.svg",
    "symbol": "doc.text.magnifyingglass",
    "accent_hex": "#315C70"
  },
  "guides": {
    "human_zh": "README.md",
    "human_en": "README-en.md",
    "agent_zh": "AGENT.md",
    "agent_en": "AGENT.md",
    "skill": "SKILL.md",
    "quick_html_zh": "guide.html",
    "quick_html_en": "guide-en.html"
  },
  "runtime": {
    "type": "stdio_mcp",
    "runtime_hint": "python",
    "command": "python3",
    "args": ["adapter/server.py"],
    "cwd": ".",
    "env": {
      "WIKI_ROOT": "${config.wiki_dir}"
    },
    "cache_ttl_s": 120
  },
  "user_config": [
    {
      "key": "wiki_dir",
      "type": "directory",
      "label_zh": "Markdown 知识库目录",
      "label_en": "Markdown wiki folder",
      "required": true
    }
  ],
  "permissions": {
    "network_domains": [],
    "local_network": false,
    "filesystem": ["user_selected"],
    "clipboard": false,
    "macos_tcc": [],
    "process_exec": true,
    "write_tools": false,
    "redaction": ["secrets"]
  }
}
```

在 `adapter/server.py` 中实现只读工具。Runner 发送逐行 JSON-RPC 请求，初始化后发出 `notifications/initialized` 通知。示例用 `tools/list` 声明工具，在 `tools/call` 时校验参数并打开目录。每次检索最多检查 200 个 Markdown 文件，返回前 5 篇匹配的文件及行号。请只选择愿意交给助手读取的 UTF-8 笔记目录。

```python
#!/usr/bin/env python3
"""Read-only Markdown search for macOS. One JSON-RPC message per line."""
import json
import os
import stat
import sys
from pathlib import Path

TOOL = {
    "name": "search_wiki",
    "description": "Search local Markdown notes by keyword (read-only).",
    "inputSchema": {
        "type": "object",
        "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 128}},
        "required": ["query"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "destructiveHint": False},
}


def search_notes(query):
    root = Path(os.environ.get("WIKI_ROOT", ""))
    # Check the selected path before following any link. Never fall back to cwd.
    if not root.is_absolute() or root == Path(root.anchor) or ".." in root.parts or root.is_symlink():
        raise ValueError
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        hits, scanned = [], 0
        needle = query.strip().casefold()
        for base, dirs, files, fd in os.fwalk(".", dir_fd=root_fd, follow_symlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                if name.startswith(".") or not name.lower().endswith(".md"):
                    continue
                if scanned >= 200:
                    return "\n\n".join(hits + ["Search stopped at 200 files."])
                scanned += 1
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    continue
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
                    if not os.path.samestat(info, os.fstat(stream.fileno())):
                        raise OSError
                    data = stream.read(2 * 1024 * 1024 + 1)
                if len(data) > 2 * 1024 * 1024:
                    continue
                for number, line in enumerate(data.decode("utf-8-sig").splitlines(), 1):
                    if needle in line.casefold() or (number == 1 and needle in name.casefold()):
                        hits.append(f"{Path(base) / name}:{number}  {line[:400]}")
                        break
                if len(hits) == 5:
                    return "\n\n".join(hits)
        return "\n\n".join(hits) or "No matching notes found."
    finally:
        os.close(root_fd)


def reply(req):
    method = req.get("method")
    if method == "initialize":
        return {"result": {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "markdown-wiki-mcp", "version": "1.0.0"},
        }}
    if method == "tools/list":
        return {"result": {"tools": [TOOL]}}
    if method != "tools/call":
        return {"error": {"code": -32601, "message": "Method not found"}}

    params = req.get("params")
    if not isinstance(params, dict) or params.get("name") != TOOL["name"]:
        return {"error": {"code": -32602, "message": "Expected search_wiki"}}
    args = params.get("arguments")
    query = args.get("query") if isinstance(args, dict) else None
    if not isinstance(query, str) or not query.strip() or len(query) > 128 or set(args) != {"query"}:
        return {"error": {"code": -32602, "message": "Expected one nonblank query (1-128 characters)"}}
    try:
        text, failed = search_notes(query), False
    except (OSError, ValueError):
        text, failed = "Select a readable wiki_dir without symlinks and check UTF-8 notes.", True
    return {"result": {"content": [{"type": "text", "text": text}], "isError": failed}}


for raw in sys.stdin:
    try:
        req = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}), flush=True)
        continue
    if isinstance(req, dict) and "id" in req:
        print(json.dumps({"jsonrpc": "2.0", "id": req["id"], **reply(req)}, ensure_ascii=False), flush=True)
```

---

### 形态 D：`sync_command`（任意语言 JSONL 同步协议 — 最灵活、可增量同步）

适合复杂格式解析或带游标（`cursor`）的增量拉取。你的适配器只需从 `stdin` 读 1 个 JSON 对象，向 `stdout` 逐行输出 JSONL，Oddot 宿主负责 PII 脱敏与原子落库 `snapshot.sqlite3`！

`manifest.json`：

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "parcel-notes-demo",
  "version": "1.0.0",
  "name": "快递短信本地归档",
  "name_en": "Parcel SMS Archive",
  "scope": "离线解析剪贴板或文本中的取件通知，自动脱敏手机号与取件码",
  "scope_en": "Offline parser for parcel SMS with phone and pickup-code redaction",
  "author": {
    "name": "Oddot Developer",
    "github": "your-handle"
  },
  "license": "MIT",
  "category": "commerceLife",
  "declared_tier": "localOffline",
  "keywords": ["快递", "取件码", "剪贴板", "parcel"],
  "estimated_clicks": 1,
  "quick_steps": [
    {
      "title_zh": "从剪贴板一键导入通知",
      "title_en": "Import Notice from Clipboard",
      "detail_zh": "复制快递取件短信后点「从剪贴板导入」，自动脱敏手机号与取件码。",
      "detail_en": "Copy a parcel SMS and click Import from Clipboard; phone and pickup codes are auto-redacted."
    }
  ],
  "hot_update": {
    "channel": "catalog",
    "min_app_version": "0.11.0"
  },
  "icons": {
    "light": "assets/icon-light.svg",
    "dark": "assets/icon-dark.svg",
    "symbol": "shippingbox.fill",
    "accent_hex": "#744E29"
  },
  "guides": {
    "human_zh": "README.md",
    "human_en": "README-en.md",
    "agent_zh": "AGENT.md",
    "agent_en": "AGENT.md",
    "skill": "SKILL.md",
    "quick_html_zh": "guide.html",
    "quick_html_en": "guide-en.html"
  },
  "runtime": {
    "type": "sync_command",
    "runtime_hint": "python",
    "command": "python3",
    "args": ["adapter/sync.py"],
    "timeout_s": 60,
    "redaction": ["phone", "pickup_code", "secrets"]
  },
  "user_config": [
    {
      "key": "notice_text",
      "type": "clipboard",
      "label_zh": "到件短信或通知文本",
      "label_en": "Parcel SMS or notice text",
      "help_zh": "在 iPhone 复制短信后，点击「从剪贴板导入」即可一键解析。",
      "help_en": "Copy the parcel SMS on iPhone, then click Import from Clipboard.",
      "required": true
    }
  ],
  "permissions": {
    "network_domains": [],
    "local_network": false,
    "filesystem": [],
    "clipboard": true,
    "macos_tcc": [],
    "process_exec": true,
    "write_tools": false,
    "redaction": ["phone", "pickup_code", "secrets"]
  }
}
```

极简 `adapter/sync.py`：

```python
#!/usr/bin/env python3
"""Minimal Oddot JSONL Sync Protocol (oddot.sync.v1) adapter."""
import hashlib
import json
import sys
from datetime import datetime, timezone


def emit(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main() -> int:
    payload = json.loads(sys.stdin.read() or "{}")
    if payload.get("protocol") != "oddot.sync.v1":
        emit({"type": "error", "code": "format", "message": "Unsupported sync protocol"})
        return 1

    text = str((payload.get("config") or {}).get("notice_text") or payload.get("scope") or "").strip()
    if not text:
        emit({"type": "error", "code": "empty", "message": "No notice text provided"})
        return 1

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for line in [ln.strip() for ln in text.splitlines() if ln.strip()]:
        rec_id = "parcel-" + hashlib.sha256(line.encode("utf-8")).hexdigest()[:16]
        emit({
            "type": "record",
            "id": rec_id,
            "title": "待取包裹通知",
            "body": line,
            "time": now,
            "mine": True,
        })

    emit({"type": "cursor", "value": now})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

---

## 第 3 步：静态校验（`validate`）

运行校验命令检查 `manifest.json` 规范、权限声明、引用文件完整性、静态 HTML 安全（零脚本、`< 32 KiB` 硬上限 / `< 6 KiB` 建议目标）与硬编码凭据扫描：

```bash
oddot-connector validate .
# 机器可读 JSON 输出：
oddot-connector validate . --json
```

预期输出示例：

```text
[PASS] .
```

> [!NOTE]
> `oddot-connector validate` 既支持源码目录，也支持打包后的 `.oddotpkg` 文件（如 `oddot-connector validate ./reading-notes-demo.oddotpkg`），打包后请再校验一次确保 ZIP 内部无软链或路径遍历。

---

## 第 4 步：本地沙箱试跑（`test`）

通过 `open_connector_runner.py` 在隔离临时目录中真实试跑你的连接器：

```bash
# declarative 和 sync_command 未指定 scope 或文件配置时可自动发现 samples/ 下的样例
oddot-connector test .

# 按需传入配置、密钥、scope 或对 remote_mcp 启用真实联网探测
oddot-connector test . \
  --config '{"notice_text": "菜鸟驿站：您的包裹已到，取件码：3-2-1048，联系 13812345678"}' \
  --secrets '{}' \
  --scope '' \
  --json
```

可用参数：
- `--config '<json>'`：传入 `user_config` 非敏感键值对 JSON
- `--secrets '<json>'`：传入敏感凭据 JSON（测试结束后不落盘）
- `--scope '<str>'`：指定 scope 字符串或样例文件路径
- `--live`：对 `remote_mcp` 执行真实联网握手。对于带 URL 的声明式订阅，跳过自动选择的包内样例。显式选择的本地文件仍优先。没有样例的 RSS 默认会联网。
- `--json`：输出结构化 JSON 测试报告

试跑会自动验证：
1. `declarative` / `sync_command` 产出的记录已写入原子 `snapshot.sqlite3` 的 `events(id, ts, mine, title, body)` 表（`ts` 为 UTC Unix **毫秒**时间戳）
2. 声明的 `permissions.redaction` 规则（如手机号 `138****5678`、取件码 `[REDACTED]`）已生效
3. 对 `stdio_mcp` 及使用 `--live` 的 `remote_mcp`，执行 `initialize` 和 `tools/list`，输出每个工具的风险分级与 SHA-256 摘要。

### 验证形态 C 的实际检索结果

**CLI 的 `test` 会检查 MCP 握手、工具发现和快照，不会调用 `tools/call`。** 当前 Runner 先校验必填路径。目录不存在时返回 `invalid_source_path`。工具发现成功仅表示目录可访问、服务可列出工具。请继续用实际查询验证笔记内容。

按「环境准备」将仓库的 `connectors/open-platform` 加入 `PATH`，在含有上述 `manifest.json` 和 `adapter/server.py` 的连接器源码目录运行下面的命令。它在临时目录写入一篇合成笔记，先运行 CLI 测试，再让同一仓库的 Runner 通过 `stdio_call` 发出真实的 `tools/call` 请求。

```bash
python3 - <<'PY'
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

cli = Path(shutil.which("oddot-connector")).resolve()
runner = cli.parents[2] / "macOS/Resources/OddotID/open_connector_runner.py"
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder).resolve()
    (root / "field.md").write_text("# 观测记录\n蓝桉小组周四在南堤会合。\n", encoding="utf-8")
    config = {"wiki_dir": str(root)}
    subprocess.run([cli, "test", ".", "--config", json.dumps(config), "--json"], check=True)
    request = {
        "action": "stdio_call", "package_dir": str(Path.cwd()), "config": config,
        "tool": "search_wiki", "arguments": {"query": "蓝桉"},
    }
    raw = subprocess.check_output([sys.executable, runner], input=json.dumps(request), text=True)
    response = json.loads(raw)
    print(raw)
    assert response["ok"] and not response["result"]["isError"]
    assert "field.md:2  蓝桉小组周四在南堤会合。" in response["result"]["content"][0]["text"]
PY
```

第一份报告应列出风险为 `read` 的 `search_wiki`。第二份报告应包含 `field.md:2` 和命中原文。Runner 返回 `ok: true` 仅表示调用流程完成，还要检查 `result.isError`。必填目录未设置会得到 `missing_file`，选错类型、不可读或所选目录本身为符号链接会得到 `invalid_source_path`。工具名错误、漏传检索词或只传空白时，服务端返回 JSON-RPC `-32602`，Runner 将其报告为 `mcp_error`。

---

## 第 5 步：打包为 `.oddotpkg`（`pack`）

```bash
oddot-connector pack . -o reading-notes-demo.oddotpkg
# 可选参数：
#   --no-auto-guide  不自动生成缺失的 guide.html / guide-en.html
#   --json           以 JSON 格式输出路径、sha256、文件数与字节数
```

`pack` 会自动完成以下工作：
1. 若 `guide.html` / `guide-en.html` 缺失（且未传 `--no-auto-guide`），根据 `manifest.json` 的 `estimated_clicks`、`quick_steps` 与权限声明自动生成极简离线快连页（目标 **< 6 KiB**、硬上限 **32 KiB**、**零 JavaScript / 零外链**）。
2. 自动过滤 `.DS_Store`、`__pycache__`、`.git`、`.venv`、`node_modules` 等目录，拒绝软链，使用固定时间戳打成可复现 ZIP 归档。
3. 输出最终 `.oddotpkg` 的 SHA-256 校验值。

> [!TIP]
> 社区市场 PR 策略上限为 **10 MiB / 200 文件**；macOS 宿主硬上限为 **25 MiB / 200 文件**。想进一步打磨 `quick_steps`、`guide.html` 与青摺/流光双主题图标？请参阅 [双主题图标与极简点击 UX 规范](UI_AND_ICONS_GUIDE.md)。

---

## 第 6 步：拖入 Oddot 实机验收

你可以通过任意一种方式在本机 Oddot 中安装并验收刚打好的包：

1. **拖入页面**：打开 Oddot → 左侧栏进入 **连接器** → 切换到 **导入连接器** 标签 → 直接把 `reading-notes-demo.oddotpkg` 拖入虚线框。
2. **双击安装**：在 Finder 中直接双击 `reading-notes-demo.oddotpkg`（`.mcpb` 同理）。
3. **市场 Deep-Link**（上架后）：打开 `oddot://connector/install?id=reading-notes-demo&market=oddot`。
4. **外链 HTTPS Deep-Link**：打开 `oddot://connector/import?url=<https-url>`（Oddot 会在下载前确认远程主机名）。

实机验收检查项：
- [ ] 导入预览卡中 **浅色 / 深色** 与 **青摺 / 流光** 两种主题下图标清晰无裁切
- [ ] 权限摘要准确列出你声明的域名 / 文件范围 / 脱敏策略
- [ ] 点击 **确认导入** 后，在详情页仅需 **1–2 次点击** 即可完成连接与首次同步
- [ ] 展开 **最近的本机记录** 可见到已脱敏条目，无报错提示
- [ ] 开启 **用于奇异点** 后，在 Oddot 首页提问可准确引用刚同步的记录或调用 MCP 工具

---

## 第 7 步：准备投稿并提 PR 上架奇异点市场（`submit`）

本地验收通过后，运行 `submit` 完成复检、打包并生成投稿检查清单：

```bash
# 可通过 --registry-dir 指定本地 clone 的 Oddot-connectors 仓库路径
oddot-connector submit . --registry-dir /path/to/Oddot-connectors
```

`submit` 会自动执行 `validate` + `test` + 确定性 `pack`，并在目标目录生成 `manifest.json`、`<id>-<version>.oddotpkg`、`checksums.json` 与 `PR_CHECKLIST.md`。接着将你的**连接器源码目录**复制到 Fork 仓库的 `connectors/<id>/` 下，使用 `git` 与 `gh pr create` 向 `https://github.com/sheepyedu/Oddot-connectors` 提交 PR。

CI（`validate-pr.yml`）运行 `scripts/ci_audit.py` 与试打包通过并合入 `main` 后，`publish-catalog.yml` 会自动打包、生成可选 Ed25519 签名 `packages/<id>.oddotpkg.sig` 并发布至 `https://syhy.work/oddot-connectors/`。

完整审核标准、权限比对（`oddot-connector diff-permissions`）与常见问题排查请参阅 **[开源社区投稿与发布指南](COMMUNITY_SUBMISSION.md)**。

---

## 已有旧版 `oddot.connector.v1`？1 分钟增量升级到 v2

所有存量 `oddot.connector.v1` JSON 快照、Markdown 指南与市场精选连接器在 Oddot 中**继续 100% 正常运行**。当你想为旧连接器升级双主题图标、1–2 次点击原生表单、静态 `guide.html` 或模块化热更新时，无需从零重写：

```bash
# 1. 一键将旧版 v1 JSON 或指南目录转换为标准 v2 工程（自动写入 upgrades_from 字段）
oddot-connector upgrade-v1 ./old-reading-log.json -o ./reading-log-v2
# 也可直接使用 convert 子命令：
# oddot-connector convert ./old-reading-log.json -o ./reading-log-v2

# 2. 补充双主题图标、quick_steps 与最小权限声明后校验、试跑并打包
oddot-connector validate ./reading-log-v2
oddot-connector test ./reading-log-v2
oddot-connector pack ./reading-log-v2 -o reading-log.oddotpkg
```

用户将新包拖入 Oddot（或在市场点击「升级到 v2」）时，宿主会展示权限变更对比并**自动保留原 `snapshot.sqlite3` / 历史记录、macOS Keychain 凭据与既有定时同步调度**，实现零数据丢失增量升级。详细字段对照请看 [Manifest 规范 · v1 增量升级](MANIFEST_SPEC.md#7-oddotconnectorv1-向后兼容与增量升级v1--v2)。

---

## 常见问题排查

| 现象 | 原因 | 解决方法 |
| :--- | :--- | :--- |
| `validate` 报凭据泄露 | 指南或样例中出现了疑似真实密钥（如 `sk-`、`ghp_`、`AKIA`、`BEGIN PRIVATE KEY`） | 替换为明显占位符（如 `REPLACE_WITH_YOUR_TOKEN`）或脱敏样例 |
| `validate` 报 `permissions` / `runtime` 不匹配 | `stdio_mcp`/`sync_command` 未设 `process_exec: true`，或公网 URL 未列入 `network_domains` | 对齐声明 `process_exec`、`network_domains`、`local_network` 或 `clipboard` |
| `sync_command` 报 `protocol_error` | 适配器向 `stdout` 打印了普通日志或调试信息 | 所有调试日志必须写到 `stderr`，`stdout` 只能输出合法 JSONL |
| `validate` 报 `guide.html` 超限或含不安全结构 | HTML 超出 32 KiB 硬上限（或超 6 KiB 警告），或含 `<script>` / 外链资源 | 删除脚本与外链，或交由 `oddot-connector pack` 自动生成 |

[媒体处理与增量同步开发指南](MEDIA_AND_SYNC.md)
