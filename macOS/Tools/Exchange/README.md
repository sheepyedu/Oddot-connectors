# Connector directory · 连接器目录

This optional service and its web UI are separate from the macOS build. Stage the public JSON definitions from the reviewed bilingual guides. Supply hosted ZIPs, deployment configuration and signing credentials separately. Keep all private keys outside the service directory.

The public submission handler accepts a template name, a scope description and setup instructions. Submissions await review. The deployed catalog can also list separately maintained definitions. A community template uses the local file reader and cannot register an executable adapter.

## 市场迁移与本地兼容

「连接器 → 导入连接器」统一使用奇异点市场。旧市场已下线，原有本地定义仍按原签名和格式校验。切换到新版不会重置已连接账号或同步设置。

- 奇异点市场按条目 ID 和 SHA-256 校验下载结果。新版内置来源接受客户端固定摘要或发布者签名。旧版内置来源要求同一发布者对原始 JSON 签发的有效 Ed25519 签名。请保留原文件和签名，改名或重新排版后须重新签名。
- 社区模板只可保存本地指南，不能附带数据、授予服务访问权限或注册可执行读取器。仅在目录明确标注 `hasKit: true` 时显示完整包直链，定义签名不覆盖额外的 ZIP。
- 请为奇异点市场配置独立的端口和状态目录。需要迁移旧投稿时，先备份，再逐条审核。

## 部署奇异点连接器目录

在仓库根目录执行以下命令。目标目录须尚不存在。脚本从双语指南生成 40 份公开定义，核对客户端内置摘要，仅复制网页和服务端程序。

```sh
python3 -B macOS/Tools/Exchange/build.py --stage .build/oddot-catalog
```

1. 将生成的目录部署到服务器。在服务账户下设置可写的独立 `STATE_DIRECTORY`，默认值为 `/var/lib/oddot-connectors`。运行 `python3 server.py`。源码默认监听 `127.0.0.1:18764`。独立部署的 Oddot 服务使用 `127.0.0.1:18765`，请核对反代与服务端口一致。
2. 在 `https://syhy.work/oddot-connectors/` 反向代理到该服务，去掉路径前缀。核对 `index.json` 返回 40 项，逐一检查 `packages/<id>.json` 的格式为 `oddot.connector.v1`，并在客户端验证下载与导入。网站和目录列表只列出服务器上实际存在的完整 ZIP 包。
3. 完整工具包由发布者另行审核，放在 `server.py` 同级并命名为 `<id>.zip`。其中的 `connector.json` 须与线上定义字节一致。单独发布修订时，使用与 `SourceDigests.swift` 公钥匹配的 Ed25519 私钥对原始 JSON 字节签名，将 Base64 签名保存为 `<id>.sig`，完整包内附 `connector.sig`。私钥留在离线发布机。
4. 修改指南时，审阅改动后运行 `python3 -B macOS/Tools/Exchange/build.py --update-pins`，重新生成服务目录并重新构建客户端。旧版投稿及部署凭据不在源码中，迁移前单独备份，按新版格式重新审核。

社区投稿包含模板名称、读取范围说明和接入指南。审核后的社区模板使用本地文件读取器，不能注册可执行的适配器。目录也可列出单独维护的服务定义。

[Client · 客户端](../../Oddot/ConnectorExchange.swift) · [Snapshot format · 快照格式](../../Oddot/LocalConnector.swift) · [Setup guides · 接入指南](../../../connectors/CONNECTORS.md)
