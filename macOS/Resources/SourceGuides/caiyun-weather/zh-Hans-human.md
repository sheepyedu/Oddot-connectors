# 彩云天气

实时气象、空气质量、降水预报与灾害预警

来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。

> **接入方式**：官方通道 · **预计点击**：约 2–3 次 · **官方入口**：https://platform.caiyunapp.com

## 操作步骤

![彩云天气 接入流程](../../GuideImages/caiyun-weather/zh-Hans.svg)

![彩云天气 官方页面实机截图](../../GuideImages/caiyun-weather/portal.png)

![奇异点实机配置界面](../../GuideImages/caiyun-weather/ui-zh.png)

1. 彩云开放平台 · 登录 https://platform.caiyunapp.com，创建应用并获取个人 API Key。

2. 奇异点 · 打开彩云天气详情页，粘贴 API Key。奇异点直连彩云官方远程 MCP（https://mcp-weather.caiyunapp.com/mcp），密钥仅保存在本机钥匙串。

3. 验证连接 · 点「连接并同步」完成接口连通性校验。

4. 首页对话查询 · 在首页对话中按经纬度查询实时气象、空气质量（AQI）、降水预报与灾害预警；免费版支持 3 日预报，可配合高德地图的地理编码先转换地名再查天气。

> 快捷操作提示：凭证栏支持一键「智能粘贴」（直接粘贴整段 `mcpServers` JSON、`curl` 命令或含参数链接自动提取密钥）。

## 隐私与安全

- 纯只读气象查询，不读取或上传设备定位历史。
- API Key 仅保存在本机钥匙串；查询时仅向彩云官方接口发送目标经纬度。
- 可随时在详情页暂停或点「断开」清除本机密钥，并在彩云开放平台管理调用额度与密钥。
