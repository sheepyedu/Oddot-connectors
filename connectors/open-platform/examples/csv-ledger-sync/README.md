# 本地 CSV 账单同步

通过 Oddot JSONL Sync Protocol（`oddot.sync.v1`）以零网络权限增量导入本地 CSV 账单记录，并由宿主在写入 SQLite 快照前统一执行手机号、车牌号与电子客票号脱敏。

## 增量同步与隐私特性

- 纯本地离线运行（`network_domains: []`、`local_network: false`）。
- 严格拒绝符号链接（`O_NOFOLLOW`）与超大文件。
- 支持基于 `tx_id` 游标的增量同步，重复导入不会重复读取旧记录。
