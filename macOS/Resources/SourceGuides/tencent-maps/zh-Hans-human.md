# 腾讯地图

腾讯位置服务官方 MCP、地点检索与正逆地理编码查询

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://lbs.qq.com/dev/console/application/mine

## 操作步骤

![腾讯地图 接入流程](../../GuideImages/tencent-maps/zh-Hans.svg)

![腾讯地图 官方页面实机截图](../../GuideImages/tencent-maps/portal.png)

![奇异点实机配置界面](../../GuideImages/tencent-maps/ui-zh.png)

1. 腾讯位置服务控制台 · 登录 https://lbs.qq.com/dev/console/application/mine 创建应用并生成 Key，务必勾选启用「WebServiceAPI」及官方 MCP 权限，并留意控制台的每日配额设置。也可双击工具包中的「一键配置腾讯地图Key.command」引导完成核对。

2. 奇异点绑定 · 打开腾讯地图详情页，粘贴腾讯位置服务 Key（若使用 Bearer 令牌可直接以 `Bearer ` 开头或在范围栏填写 `bearer`），密钥仅保存在本机钥匙串。

3. 验证连接 · 勾选下方第三方确认并点「连接并同步」，直连官方远程 MCP（https://mcp.map.qq.com/mcp）校验连通性并拉取只读工具清单。

4. 地点与编码查询 · 绑定后可在首页对话进行地点搜索、周边检索与地址/经纬度正逆地理编码（对应 `apis.map.qq.com` 官方 WebService 接口）。奇异点会清晰区分鉴权失败（110/111/120）、配额超限（121）与正常无匹配结果。

> 快捷操作提示：凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

- 接入方式：直连腾讯位置服务官方远程 MCP（https://mcp.map.qq.com/mcp）与官方 WebService 只读 API（https://apis.map.qq.com），全程 HTTPS 且无第三方中转。
- 隐私边界：仅按单次提问发送查询地点或坐标，绝不采集设备轨迹，也绝不推断你的家庭地址或个人行程。
- 额度与合规：调用配额与 IP/签名校验规则以腾讯位置服务控制台配置为准；触发 121 配额限制时会立即停止并提示检查额度。
- Key 仅保存在本机 macOS 钥匙串，摘要与错误中自动脱敏；可随时在详情页断开并在腾讯位置服务控制台重置或吊销 Key。
