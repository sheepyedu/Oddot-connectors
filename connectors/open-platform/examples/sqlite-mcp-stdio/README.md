# 本地 SQLite MCP 工具（Stdio）

零外部依赖的本地 Python 标准库 Stdio MCP 参考连接器。无需网络即可在 Oddot 中演示 `initialize` / `tools/list` / `tools/call` 全流程，以及只读（`read`）、变更（`mutating`）、资金（`financial`）三级风险自动分级与工具摘要校验。

## 暴露工具

- `list_tables`（`read`）：列出本地数据库表名
- `query_notes`（`read`）：按关键字检索本地笔记
- `delete_note`（`mutating`）：按 ID 删除笔记（受写工具强确认保护）
- `record_payment`（`financial`）：记录付款单据（受资金高风险强确认保护）
