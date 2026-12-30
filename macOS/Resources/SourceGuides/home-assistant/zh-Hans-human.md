# Home Assistant 全屋智能

经本机或局域网 HA 统一查询与控制米家、涂鸦、美的、海尔与 Matter 设备

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：社区第三方 · **预计点击**：约 2–3 次 · **开源参考**：https://www.home-assistant.io/integrations/mcp_server/

## 操作步骤

![Home Assistant 全屋智能 接入流程](../../GuideImages/home-assistant/zh-Hans.svg)

![Home Assistant 全屋智能 项目文档页面实机截图](../../GuideImages/home-assistant/portal.png)

![奇异点实机配置界面](../../GuideImages/home-assistant/ui-zh.png)

1. 自建本机或局域网 HA · 由你在自家 Mac、NAS 或迷你主机上自行安装 Home Assistant，并按需在 HA 中集成米家、涂鸦、美的、海尔、Matter 或 Zigbee2MQTT 设备。

2. 配置本地 `ha-mcp` 与令牌 · 在你的 Home Assistant 个人资料页生成长期访问令牌（Long-Lived Access Token）；若通过本地 `ha-mcp` 桥接接入，强烈建议开启 `redact_secrets=true` 以自动脱敏密钥、坐标与隐私属性。

3. 奇异点绑定 · 打开 Home Assistant 详情页，填写本机或局域网地址（如 `http://127.0.0.1` 或内网 IP）与访问令牌。所有凭证仅保存在本机钥匙串，不向云端上传。

4. 查询状态与确认控制 · 点「连接并同步」核对设备与实体列表；随后可在首页对话查询温湿度、能耗或设备状态，触发灯光、空调或场景联动。

> 快捷操作提示：打开窗口自动探测本机运行端口（`127.0.0.1:8123/api/mcp / 127.0.0.1:8086/mcp`）并显示一键填入按钮。凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

- 全程经你自家本机或局域网 Home Assistant 通信，奇异点绝不要求输入米家、涂鸦、美的或海尔的厂商云账号密码。
- 强烈建议在 `ha-mcp` 启用 `redact_secrets=true` 并仅暴露需要联动的实体；所有设备写操作均需确认，涉及门锁、安防撤防、报警器或车库门等高风险操作必须经过强确认后才执行。
- 可随时在详情页暂停或点「断开」清除本机配置与令牌，并到 Home Assistant 个人资料页吊销对应的长期访问令牌。
