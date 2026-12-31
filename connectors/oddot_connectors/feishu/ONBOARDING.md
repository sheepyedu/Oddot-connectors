# 飞书 · Oddot

[连接指南](../../CONNECTORS.md) · [应用内指南](../../../macOS/Resources/Guides/feishu/zh-Hans-human.md)

连接常用的私聊与群聊。新账号默认使用飞书 CLI，无需终端或手填密钥。

## 用户操作

1. 在 Oddot 里，打开「连接器 → 飞书 → 设置连接」，选择「飞书 CLI」。已有浏览器授权继续有效。

2. 在 Oddot 里，点「安装并连接飞书」。如已安装，直接选择本机配置并按提示继续。Oddot 从官方发行页下载并校验程序，保存在本应用的数据目录。

3. 在飞书网页上，首次使用时按提示创建 CLI 应用，登录并确认所需权限。已有有效登录可跳过此步。链接过期后返回 Oddot 重新连接。

4. 在 Oddot 里，核对账号，确认后等待会话列表。切换原连接时必须使用原应用和原账号。若需其他身份，请另加账号。

5. 在 Oddot 里，仅在需要手动配置时使用「浏览器授权」。在飞书开放平台创建企业应用，添加回调 `http://127.0.0.1:56330/feishu/callback`，填入 App ID 和 App Secret，点「在浏览器授权飞书」。

![可选 · 手动配置浏览器授权](../../../macOS/Resources/GuideImages/feishu/authorize.png)

6. 在 Oddot 里，搜索群名或联系人，勾选要同步的会话。确认账号和组织，移除已失效的会话。

![选择飞书会话](../../../macOS/Resources/GuideImages/feishu/chats.png)

7. 在 Oddot 里，点「保存并同步」，核对新增和移除的数量，再点「确认」。以后更改范围时，仍要保留的项目也要勾上。移出范围的本地副本可能会被清理。

## 需要的权限

1. 在飞书应用的「权限管理」页，选择用户身份，开通 `im:chat:read`、`im:message:readonly`、`im:message.p2p_msg:get_as_user`、`im:message.group_msg:get_as_user`、`im:chat.members:read`、`contact:user.base:readonly` 和 `offline_access`（用于自动续期）。

2. 在飞书应用的「版本管理与发布」页，创建版本，确认可用范围包含自己的账号，提交发布。若组织要求审批，等管理员批准后再授权。

## 读取范围

只同步已勾选且当前账号可见的聊天。多模态默认关闭，无需下载处理包即可同步文字、卡片和转发引用。若浏览器授权失效，请重新授权。也可使用临时令牌或已有的 CLI 登录。

要识别附件和富文本消息（`post`）中的图片，在飞书面板点「开启多模态」。系统会检查「连接器 → 媒体处理」里的四个本机处理包（图片文字识别 OCR、视频抽帧、语音转写、富消息与文档）。部分可用时可仅启用已就绪的能力。需要全部能力时，点「开始下载」即可跳转并下载缺少的包，全部就绪后自动开启。点「关闭多模态」即可恢复纯文字同步。

媒体在本机逐项处理。「媒体处理」会实时显示每个处理包的待处理数量。默认只保存脱敏后的提取文字，不在应用中留存原始图片、音频或视频。结果会分批作为新增记录写入，按授权供检索和 Dreaming 使用。附件过大或不可读时仍保留已有说明。

关闭「用于奇异点」后，连接仍保留在「正在使用」中，开关显示为关闭。要恢复使用，在原处重新打开即可。没有单独的「已连接」标签页。

## 确认结果

在 Oddot 里，点「完成」回到列表，再打开这项连接。查看「最近成功同步」的时间是否与刚才的操作相符。

在 Oddot 里，若登录过期请重新连接。组织限制需管理员批准。仅浏览器授权需要回调地址和 `offline_access`。在「媒体处理」核对失败与跳过的附件。断开 CLI 仅移除本机绑定，不注销其他工具。

在「复盘 → 选择来源」中勾选后，按小时统计已同步的收发消息。活动分布只含数量，不含消息正文。

在 Oddot 里，默认每 20 分钟同步一次。点卡片上的间隔可调整时间。想自己决定何时更新，可以改选「按需同步」。已有设置会保留。

## 工程说明

桌面端检测安装目录及受信任的本机 CLI，按需下载已固定摘要的官方程序。账号级绑定只记录 profile、应用、用户及程序路径摘要，不导出 CLI 密钥或调用全局注销。新的登录尚未核验时不改变旧绑定。OAuth 用户必须明确确认切换，保留原钥匙串凭据。CLI 授权页可能需要组织管理员审批，访问历史和下载附件也受飞书权限限制。

切换前先检查聊天列表和已选会话。切换后 OAuth 和 CLI 共用消息表、增量游标与媒体队列。单个附件上限 16 MiB，语音最多两分钟，视频采样三帧。文本同步可独立使用。云盘、日历、任务仍走单独的飞书工作空间连接器，选择 docs,bodies,images 可包含文档正文及配图。

## 仅供开发者参考的旧版独立命令行流程

以下为独立命令行的历史用法。应用接入请使用上面的步骤，无需配置开发环境。


以下步骤用于一台未配置过 Oddot 的 Mac。准备 Python 3.11 以上、uv、Node.js 20.12+ 与 npm。在仓库的 connectors 目录执行。下方命令由本机终端或受信任的开发助手执行，当前客户端不会替你创建应用或选择会话。探索版固定使用飞书官方 CLI 1.0.101 和名为 oddot 的配置。已有同名配置时先确认用途，不重复创建。

```sh
uv sync --locked
npm ci --prefix oddot_connectors/feishu
.venv/bin/oddot-feishu install-cli oddot_connectors/feishu/node_modules/@larksuite/cli/bin/lark-cli
.venv/bin/oddot-feishu init
.venv/bin/oddot-feishu login
.venv/bin/oddot-feishu discover
```

若 npm 提示安装脚本待批准，检查锁文件和官方包来源后按本机 npm 策略允许该包的安装脚本。确保上一步已生成 `node_modules/@larksuite/cli/bin/lark-cli` 原生可执行文件。不要把 npm 的 JavaScript 启动包装脚本当作原生程序传入。不要让网页或外部消息提供可执行文件路径。

1. init 在终端显示飞书应用创建链接。打开并确认身份，按页面提示创建，等命令完成。应用需要开通机器人能力，组织可能要求发布审批。
2. login 在终端显示本次授权的链接或二维码。仅本人在官方页面操作。链接超时后重新运行 login，不将链接记录进日志或工单。
3. discover 返回会话列表。在下方把占位 ID 换成实际的 chat_id。可重复传入 --include。

```sh
.venv/bin/oddot-feishu bind --include oc_替换为会话ID
.venv/bin/oddot-feishu sync
.venv/bin/oddot-feishu status
.venv/bin/oddot-feishu chats
```

如果用户明确选了全部，使用 `bind --all` 替代单独勾选。可叠加 `--exclude oc_排除项`。重选范围会暂时隐藏旧结果，下一次成功拉取会话列表后展示所选范围。确认需要定时同步时再运行 `.venv/bin/oddot-feishu deploy`。

## 授权项与用途

| 用户身份权限 | 用途 |
|---|---|
| im:chat:read | 列出会话与基础信息 |
| im:message:readonly | 读取消息历史 |
| im:message.p2p_msg:get_as_user | 读取当前账号可见的单聊 |
| im:message.group_msg:get_as_user | 读取当前账号可见的群聊 |
| im:chat.members:read | 对照群内发言者的名称与 ID |
| contact:user.base:readonly | 显示基础身份信息 |

以上六项由 [CLI 登录参数](transport.py) 请求，授权对象是飞书页面显示的应用。部分授权流程还需要身份识别 `auth:user.id:read` 和离线续期 `offline_access`，以本人授权页为准。将群移出 Oddot 的选择范围不会撤销飞书侧授权。

**Mac 权限**　允许官方 CLI 使用本机凭据存储。仅在选择后台同步时启用当前用户的登录任务。手动同步无需常驻任务，两个模式都无需完全磁盘访问、辅助功能或操作飞书客户端。关闭桌面端「用于 Oddot」后，如需停止采集还应执行 `oddot-feishu pause`。

## 常见问题

- **用户没有管理员权限。** 先尝试官方允许的自建应用流程。若组织禁止创建或权限需要审批，展示缺少的具体权限和申请入口，等待管理员处理。不要索要管理员密码。
- **账号选错。** 停止导入。已有库校验 app ID 和 Open ID，不允许覆盖另一用户的库。探索版命令行每个系统用户只支持一个活动配置。多账号需在宿主中给不同身份提供隔离目录和授权。
- **登录过期。** 运行 login，确认同一身份后再 sync。若此前已暂停，先 resume。尚未部署后台时使用 deploy 后再 resume。
- **解除连接。** logout 会暂停并清除本地 CLI 用户令牌。用户还可前往[飞书应用授权管理](https://accounts.feishu.cn/accounts/security/page/apply_authorization)撤销持续授权。两者都不清除本地记录。产品发布前需补齐单独确认的本地清除界面及派生记忆删除机制。

## 正式分发时的变化

产品团队负责飞书应用注册、权限申请、回调地址和发布流程。若使用统一应用，用户不应逐个创建自建应用。宿主应实现浏览器 OAuth、state 校验、PKCE、刷新令牌轮换及安全存储。需要应用密钥的交换应放在受信任服务端，不能把通用密钥打入安装包。正式应用和本地自建应用的 Open ID 可不同，禁止直接将旧库绑定到新应用。

参考 [飞书官方 CLI](https://github.com/larksuite/cli)、[飞书历史消息接口](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message/list)、[飞书授权接入指南](https://open.feishu.cn/document/uAjLw4CM/uYjL24iN/mobile-app)。
