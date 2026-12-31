# Oddot Connectors

[连接器清单](SOURCES.csv) · [开发指南](docs/connector-platform/README.md) · [Quick start](docs/connector-platform/README-en.md) · [媒体与增量协议](docs/connector-platform/MEDIA_AND_SYNC.md)

这个仓库收录 Oddot 和奇异点的 113 个来源，以及图片识别、视频抽帧、语音转写、富消息与文档处理四项可选本机能力。

- [适配器和测试](connectors)包括核心读取器、微信导出、飞书和授权迁移用例。签名原生组件、权限弹窗和应用内调度随 [Oddot](https://github.com/sheepyedu/Oddot) 发布。
- [0.11 目录](catalog/0.11-7/index.json)列出 84 项可下载定义。按版本固定摘要。应用保留内置来源和两套独立凭据。
- [开发套件](connectors/open-platform)提供 CLI、示例、媒体包和规范。[社区投稿](connectors/open-platform/community-registry)要经过独立审核及签名。
- [市场源码](macOS/Tools/Exchange)与 [指南](macOS/Resources/SourceGuides) 用于复现定义和工具包。不要直接修改生成文件或上传个人数据、密钥、账号及导出。

## 本地验证

```bash
python3 macOS/Tools/Exchange/sync_staged_adapters.py --check
python3 macOS/Tools/Exchange/build.py
python3 validate.py
```

如需修改应用内适配器，在本仓库完成修改和校验，再由主应用固定审核过的提交并同步源码。构建期间不从远端动态执行代码。新的目录、发布签名和应用安装包分别验证。
