# Hacker News RSS 订阅（声明式）

无需编写任何代码即可通过 `declarative`（`rss_atom`）同步 Hacker News 首页或导入本地 `.xml` 订阅导出文件。

## 安全与隐私保障

- 零进程执行（`process_exec: false`），仅允许访问精确白名单域名 `hnrss.org`。
- 严格拒绝 XML `<!ENTITY` 实体注入与符号链接文件。
- 写入本地 SQLite 前自动对手机号（`phone`）、取件码（`pickup_code`）、GPS 坐标（`gps`）和密钥（`secrets`）执行脱敏。
