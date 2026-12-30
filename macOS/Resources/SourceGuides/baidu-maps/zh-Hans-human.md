# 百度地图

实时路线规划、周边 POI 检索、地理编码与位置出行查询

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://lbsyun.baidu.com/apiconsole/key

## 操作步骤

![百度地图 接入流程](../../GuideImages/baidu-maps/zh-Hans.svg)

![百度地图 官方页面实机截图](../../GuideImages/baidu-maps/portal.png)

![奇异点实机配置界面](../../GuideImages/baidu-maps/ui-zh.png)

1. 百度地图开放平台 · 登录 https://lbsyun.baidu.com/apiconsole/key 创建「服务端」类型应用获取 Server AK，或在百度地图 Map Agent Plan 控制台申请官方远程 MCP Token。也可双击工具包中的「一键配置百度地图MCP.command」快速打开入口并离线核对格式。

2. 奇异点绑定 · 打开百度地图详情页，粘贴 Map Agent Plan Token（自动走 Bearer 鉴权）或 32 位服务端 AK（自动走官方远程 MCP 服务端鉴权；若使用非标准长度服务端 AK，可在可选范围栏填写 `ak`）。

3. 验证连接 · 勾选下方第三方确认并点「连接并同步」，校验官方远程 MCP（https://mcp.map.baidu.com/mcp）连通性与可用只读工具列表。

4. 首页对话查询 · 绑定后即可在首页对话实时查询路线规划、周边地点检索、地理编码与出行参考，并支持官方 Place v2 REST 只读兜底查询。

> 快捷操作提示：凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

- 接入方式：使用百度地图官方远程 Streamable HTTP MCP（https://mcp.map.baidu.com/mcp）与官方 Place v2 只读 REST 接口（https://api.map.baidu.com）。
- 地址隐私保护：奇异点仅将当前提问涉及的地点或路线条件发送至官方接口，绝不读取本机历史定位，也绝不根据单次查询推断你的家庭或公司常驻地址。
- 凭证保护：Token 或 AK 仅保存在本机 macOS 钥匙串中，所有查询参数在错误提示与本地摘要中均自动脱敏，不会写入明文日志。
- 可随时在详情页暂停或点「断开」清除本机密钥，并在百度地图开放平台控制台停用或重置 AK / Token。
