# Oddot 0.11 媒体处理与增量同步

[开发指南](README.md) · [清单](MANIFEST_SPEC.md) · [可运行示例](../../connectors/open-platform/examples/csv-ledger-sync/adapter/sync.py)

## 让宿主接手附件

在应用的「连接器 → 媒体处理」中按需点「下载并检查」。两个应用分别保存选择。下载内容是带版本、格式和大小限制的声明文件，应用校验内置摘要。执行代码随应用签名交付。文字识别和视频处理使用本机框架，语音识别按需从 Apple 获取语言资源。普通消息文字、已有字幕和附件说明始终可同步。

连接器继续负责登录、选择会话、检查下载权限和撤回。只有在用户授权的范围内确实读到了内容，才能提交给处理器。宿主不接收外部路径、网址、脚本或 OAuth 令牌来替开发者下载文件。同步脚本本身有本机执行能力，安装前必须审核。

| operation | 输入 | 返回 |
| --- | --- | --- |
| ocr | PNG、JPEG、HEIC 等系统支持的图片 | 识别文字，可含本机视觉标签 |
| frames | 系统能解码的 MP4、MOV | 5%、50%、90% 位置的关键帧时间。开启 ocr 后附加图片文字。需要原图时用时间在授权原片定位 |
| transcribe | 音频或含音轨的视频 | 当前语言资源识别的语音。一次最长两分钟，长音频由适配器分段 |
| document | 可见的结构化正文、文本、PDF、DOCX、PPTX、XLSX | 可读取的文字。PDF 最多 24 页，锁定或无文本层的文件可能无结果 |

### 方式一，发出 JSONL

在已有 `oddot.sync.v1` 的 sync_command 输出中，给原消息追加一个或多个 `type=media` 请求。每行一个 JSON 对象。宿主在子进程成功退出后翻译请求，将文字追加到同批次同 ID 的记录，重新执行字段脱敏。一条消息对应一个检索结果和一个整理引用。附件完成不会触发独立整理。

```jsonl
{"type":"batch","mode":"delta"}
{"type":"record","id":"msg-7","time":"2026-12-30T09:00:00+08:00","title":"项目周会","body":"收到议程"}
{"type":"media","protocol":"oddot.media.v1","request_id":"part-7","record_id":"msg-7","operation":"document","input":{"content":{"title":"议程","content":[{"tag":"text","text":"周五确认交付日期"}]}}}
{"type":"cursor","value":"page-7"}
```

图片可在脚本中这样发出。只传本次获得授权的字节。视频如需两项结果，对同一条记录分别发出 frames 和 transcribe。

```python
import base64, hashlib, json
def attach_image(record_id, png):
    print(json.dumps({
        "type": "media", "protocol": "oddot.media.v1",
        "request_id": "cover-01", "record_id": record_id, "operation": "ocr",
        "input": {"mime": "image/png", "digest": hashlib.sha256(png).hexdigest(),
                  "data_base64": base64.b64encode(png).decode("ascii")}
    }))
```

同一页最多 24 个请求。单个附件上限 16 MiB，整页还受同步脚本输出大小限制。超限前切页。请求标识使用 1 至 128 个英文字母、数字、点、冒号、下划线或连字符。缺少父记录会拒收该页。未安装、无文字和识别异常只返回警告码，原记录保留。要重试时用同一记录 ID 和原业务时间重发完整正文与附件。不要把请求正文、下载链接、临时签名、令牌或错误响应写进可搜索文本。

### 方式二，内置适配器或本地调试

```python
from oddot_connectors import media
caps = media.installed()
request = {"protocol":"oddot.media.v1", "request_id":"part-7", "operation":"ocr",
           "input":{"handle":"cover", "mime":"image/png"}}
result = media.process(request, assets={"cover": png})
texts = [part["text"] for part in result["segments"]]
```

handle 仅在当前进程的本次请求中有效。普通同步脚本无法自行创建宿主句柄。可用 `media.handle([request], assets=...)` 批处理，也可在 connectors 目录执行 `python -m oddot_connectors.media`，从标准输入逐行传入单个请求或数组。输出逐行对应。缺少授权时适配器不发请求，撤回时发送删除事件。

```json
{"protocol":"oddot.media.v1","request_id":"part-7","status":"ok","segments":[{"method":"ocr","text":"周五确认"}],"missing":[]}
```

状态包括 ok、empty、not_installed、denied、invalid、limit、unavailable 和 unsupported。单个失败不会取消批次中的其他附件。只将成功的可见内容附在原记录下。缺内容不能推断用户已完成任务，OCR 和转写结果需要结合原文核对。

### 飞书与微信

- 飞书聊天保留原消息和附件名。无法下载时继续同步其他消息，临时故障和超过单轮预算的项目在仍有权限时接续。撤回或取消会话授权后不可继续取附件。
- 飞书工作台的 docs 默认只列文档元数据。需要额外正文时启用 document 并使用 `tenant=default|docs,bodies`。单独指定 `docx=文档ID` 或 `wiki=节点ID` 可按已有权限读取指定对象。图片增强还要显式指定 images 并开启 ocr。无权访问时不得换账号、尝试非官方接口或拿旧缓存冒充成功。
- 微信仅使用已授权的导出或本机快照。先筛选允许的会话，再读取包内附件。缺少文件、格式不支持或语音解码组件不可用时保留文字，禁止把消息中的本机路径直接交给处理器。

## 一页同步的语义

第一行声明 `{"type":"batch","mode":"delta"}`。一页至多 5,000 个不同的记录 ID，内容使用真实业务时间，禁止把同步时间当作每条消息的更新时间。游标随查询快照一起提交，发送失败的页必须可以重试。

| mode | 新增或更新 | 删除与空页 | 游标 |
| --- | --- | --- | --- |
| delta | 按 id 覆盖该条完整内容 | 仅显式 `{"type":"delete","id":"msg-7"}` 撤回。空页保持原数据 | 仅在成功提交后推进 |
| partial | 合并本次可靠的内容 | 未返回的记录保留，不接受 delete | 默认保留旧游标。仅有可靠的分页断点时声明 checkpoint 为 true |
| snapshot | 全量对账 | 空集合或记录数不足旧版一半时，需同时声明 complete 为 true 和准确的 previous_count，否则拒绝替换 | 权威全量完成后更新 |

老式脚本只有游标时按增量处理。没有游标的传统全量脚本按快照处理。实时 MCP 的工具目录不会被当成批量消息。分批导入时每页使用 delta，切勿把中间页声明为全量。

同一账号、同一范围重连时使用「继续同步」。断开后本地快照退出可查询路径，移除连接器会删除保留的快照。身份变化、换文件、配置改变或新凭据不能证明原身份时，宿主从授权来源重新对账。适配器应将租户、账号和稳定原生 ID 组合为记录键，确保相同业务事件可去重，账号之间不能串读。附件补全只改变原记录的内容版本。增量、历史补充与首次整理各自保留已提交进度。
