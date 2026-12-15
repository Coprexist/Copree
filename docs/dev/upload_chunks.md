# 分片上传（平台标准）

> **单一来源**：上传通道的接口、阈值、校验与生命周期。任何需要「收下一个文件」的地方都用它，
> 不要另起一套。
>
> 实现：后端 `backend/app/routers/uploads.py` + `backend/app/services/upload_chunks.py`；
> 前端 `frontend/src/utils/upload.ts`。聊天导入是第一个使用者，见 [聊天记录导入](./chat_import.md)。

## 一、为什么需要

一次 HTTP 请求的请求体受三层约束，而这三层**随部署而变**：

| 层 | 典型上限 | 谁决定 |
|---|---|---|
| 浏览器 | 整读进内存，几百 MB 会直接崩标签页 | 用户设备 |
| 反向代理 / 网关 | 10 MB ~ 100 MB 不等，有的默认 1 MB | 部署方 |
| 后端进程 | 并发请求各占一份内存 | 运维 |

前端猜不准，所以**片大小由后端给**。前端照 `chunk_size` 切，后端按序号拼回原文件；
通道不认识业务，只保证「upload_id + 分片 → 完整字节」。

## 二、两种形态，按大小自适应

```mermaid
flowchart TD
    A["拿到一份 Blob"] --> B{"size ≤ 8MB ?"}
    B -- 是 --> C["POST /uploads/direct\n一次请求到齐"]
    B -- 否 --> D["POST /uploads\n拿到 upload_id 与 chunk_size"]
    D --> E["PUT 分片 0..n-1\n可乱序、可重传"]
    E --> F["POST /complete\n校验 + 聚合 + 算 sha256"]
    C --> G["业务方拿 upload_id 取走"]
    F --> G
    C -. "被 413 拒（后端阈值更小）" .-> D
```

- **直传**（≤ `DIRECT_MAX_BYTES`，默认 8 MB）：一次 POST 到齐，省两个往返。
- **分片**（> 阈值）：init → 逐片 PUT → complete，能续传、能报进度、能取消。
- **片大小 `CHUNK_SIZE` = 8 MiB**：这是事实标准——AWS CLI 默认 8 MB、GCS 推荐 8 MiB，
  S3 的下限是 5 MiB。片再小，每片的固定开销（请求头、鉴权、服务端元数据）占比就上来了；
  片再大，弱网下失败重传的代价就上来了。8 MiB 在 32 MB 上限下最多 4 片。
- **唯一会重传的路径**：后端把阈值调得比前端常量小时，直传被 413 拒，`uploadBlob` 自动退回
  分片。两个常量在本文档约定一致，正常情况下不会发生。

## 三、契约

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/uploads` | 开上传会话 → `{upload_id, chunk_size, max_bytes, direct_max_bytes}` |
| POST | `/uploads/direct?filename=&purpose=` | body 是原始字节，一次到齐 → `{upload_id, size, sha256}` |
| PUT | `/uploads/{id}/chunks/{index}` | 原始字节，一次一片；可乱序、可重传同一片 |
| POST | `/uploads/{id}/complete` | 校验并聚合成 `{upload_id}.bin` → `{upload_id, size, sha256}`（幂等） |
| DELETE | `/uploads/{id}` | 取消上传，删临时目录（已完成的一并作废） |

`purpose` 是业务标记（`chat_import` / `attachment` / `generic`），通道只把它记进 meta，
**不做分派**：complete 之后由业务方拿 `upload_id` 去自己的接口取走。

旧路径 `/imports/uploads` 是兼容别名（`include_in_schema=False`），下一个版本周期删掉。

## 四、后端校验（四道，缺一道都可能把坏文件交出去）

1. **片号连续**：`0..n-1` 一片不缺；
2. **片数正确**：等于按声明 `size` 与**开单时的** `chunk_size` 算出的片数
   （而不是当前常量——运维中途调大调小不能弄乱进行中的上传）；
3. **每片不超片大小**：否则「总长对得上」也可能是多传的字节凑出来的；
4. **总长等于声明值**，聚合后再核一次实际写入长度。

聚合过程中顺手算 **sha256** 存档，`complete` 返回给前端。客户端声明的 hash 不作数——
传输完整性由 TLS 保证，这里防的是**拼接错误**，所以由后端算。

## 五、落盘与生命周期

状态放文件系统、不建表：一次上传只活几分钟，加表等于多一处要同步的状态（尤其过期清理）。

```
data/uploads/chunks/{upload_id}/      # app/paths.py 的 UPLOAD_CHUNKS_DIR
├── meta.json                         # 归属、大小、进度、完成时间、sha256
├── 00000.part ...                    # 客户端可乱序、可重传
└── {upload_id}.bin                   # complete 后聚合出完整文件，等业务方取走
```

- `upload_id` 是 `uuid4().hex`，拼路径前按固定形状校验；
- meta 记 `user_id`，续传 / 完成 / 取消都只认本人（`403`）；
- 未完成 1 小时作废，已完成 1 小时没人取也清掉；**惰性清理**只在新建上传时扫一遍
  ——通道低频，不值得单开定时任务；
- 单文件上限 `CHUNK_UPLOAD_MAX_SIZE_MB`（默认 32），与附件的 `UPLOAD_MAX_SIZE_MB`
  是两个口径：导出包里单篇会话就可能几十 MB。

## 六、业务方怎么接

通道只会「把字节攒起来」，落盘入库是业务方的事。两种接法，按内容形态选。

### 6.1 认领（文件类业务）

业务端点提供一个认领接口，body 只有 `upload_id`：

| 端点 | 落盘位置 | 响应 |
|---|---|---|
| `POST /fs/claim-attachment` | `users/{uid}/chat` | 与 `/fs/upload-attachment` 逐字段一致 |
| `POST /fs/claim-upload` | `users/{uid}/files` | 与 `/fs/upload` 逐字段一致 |

认领方必须做三件事（`routers/files.py` 的 `_claim_payload` 是范例）：

1. `read_completed_bytes` 取字节，并按**本用途**的上限再校验一次
   （`upload_policy.max_bytes_by_purpose()[purpose]`）。通道上限是「平台能收多大」，
   业务上限是「这份东西允许多大」，两个口径必须各判一次；
2. 落盘入库；
3. `discard(upload_id)` 删掉临时聚合文件——同一个文件不留两份。

前端对应 `uploadFileAdaptive(path, file, fields, onProgress)`：小文件仍走一次 multipart，
大文件先分片、再调认领端点。它只切换「怎么传」，**上限仍由业务端点说了算**。
`onProgress(sent, total)` 按已发送字节回调：直传由 multipart 请求的 `XMLHttpRequest.upload`
事件上报（`total` 含表单开销），分片由每片 PUT 的 `upload` 事件上报（`total` 为文件字节数）；
分片回调按整数百分比去重，片尾字节保证回调。

### 6.2 解析（文本类业务）

`/chat-import/resolve-upload` 就是这种：`read_completed` 取 UTF-8 文本 → 解析 → 落库 → `discard`。
前端 `uploadBlob` 之后直接调业务解析接口。

**不要**把业务判断塞进通道（例如「这个 purpose 要解析成对话」）——通道一旦认识业务，
第二个使用方就得改它，它就又变成某个功能的私产。

## 七、部署要求

分片能穿过代理，前提是代理愿意收这么大一片：

```nginx
client_max_body_size 16m;      # ≥ CHUNK_SIZE（8 MiB），留一倍余量
client_body_timeout  120s;     # 弱网下 8 MiB 可能要几十秒
proxy_read_timeout   120s;
```

nginx 默认 `client_max_body_size 1m`——**不改这一行，8 MiB 的分片会先被网关拦掉**，
应用层根本收不到，报错还看不出是代理干的。

## 八、策略与配置：只有一个出口

所有「能传多大」都由 `services/upload_policy.py` 派生，**不存在需要人记住的配置关系**：

```
attachment 上限（管理台）┐
chat_import 上限（管理台）┴→ channel_max_bytes = max(两者, 16 MiB)
```

| 项 | 谁定 | 在哪改 |
|---|---|---|
| 附件/文件上限 | 管理员 | 管理台 › 通用设置 › 系统设置 |
| 导入上限 | 管理员 | 同上（与附件**分开**：压小附件不该让导入挂掉） |
| 通道上限 | **派生** | 不用改，自动 ≥ 任何业务上限且有 16 MiB 下限 |
| 片大小 / 直传阈值 | 部署契约 | 代码常量；反代 `client_max_body_size` 必须 ≥ 片大小 |

以前的坑：通道上限是个独立配置，管理员把附件调到 100MB 而通道还是 32MB，
大文件传到一半就失败，报错只说「上传失败」。现在通道上限是**算出来的**，
「通道装不下业务」这类错误没有机会被写出来。

前端也不写死：`GET /user/config/upload-limits` 下发 `chunk_size` / `direct_max_bytes` /
`channel_max_bytes` / `max_bytes_by_purpose`，前端缓存 5 分钟。缓存过期最多让前端慢一拍，
413 降级仍然在——**协商 + 兜底两层**，而不是只有兜底。

代码上：`services/upload_policy.py` 是唯一出口。`upload_chunks.py` 不再持有常量副本，
路由层也从策略模块取 `CHUNK_SIZE` / `DIRECT_MAX_BYTES`——「片多大」全仓只有一处定义，
改一处就全变。

## 九、失败面速查

| 现象 | 原因 | 处理 |
|---|---|---|
| 413 出现在直传 | 后端 `DIRECT_MAX_BYTES` 比前端常量小 | `uploadBlob` 自动退回分片 |
| 413 出现在 init | 文件超过总上限 | 前端在发请求前就拦（`CHUNK_UPLOAD_MAX_BYTES`） |
| 409「还缺 N 个分片」 | 网络中断 | 重传缺失的片，已传的不用重来 |
| 409「总长不一致」 | 分片被截断 | 重传该片 |
| 404 | upload_id 过期（1 小时） | 重新走一遍上传 |
| 403 | 别人的 upload_id | 不该发生；出现即说明前端串了会话 |
| 认领 413 | 超过**本业务**上限（`upload_max_size_mb`） | 切了片不等于绕过上限；临时文件已同时清掉 |
| 认领 409 | 分片还没 complete | 先 `complete` 再认领 |
