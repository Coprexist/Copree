# 文档读取（Word / PowerPoint / Excel / PDF）

> 实现：`backend/app/services/content/document_text.py`（抽取与缓存）、
> `backend/app/services/content/attachment_content.py`（上下文正文块与附件正文读取）、
> `backend/app/services/content/attachment_read.py`（附件读取工具的共享逻辑）、
> `backend/app/utils/pure/pagination.py`（按行分页纯函数）。
> 迁移：`backend/alembic/versions/0164_file_document_text.py`。

## 1. 范围

Copree 的 AI 读取消息附件与自身文件空间中以下格式的正文：

| 格式 | 抽取器 | 输出结构 |
|---|---|---|
| `.docx` | python-docx | 标题、段落、表格（Markdown 风格文本） |
| `.pptx` | python-pptx | 按幻灯片输出形状文本、表格与讲者备注 |
| `.xlsx` | openpyxl | 按工作表输出单元格（Markdown 表格），每表最多 500 行、50 列并注明总行列数 |
| `.pdf` | pypdf | 按页输出文字层文本，标注总页数 |

不在范围：旧格式 `.doc` / `.ppt` / `.xls`（返回另存为新格式的提示）；OCR（无文字层 PDF 返回「未提取到文本（可能是扫描件）」）；页面渲染、格式转换、公式重算；文档正文进入知识库索引。

## 2. 抽取与缓存

```mermaid
flowchart TD
    A[消息附件或 file_read 请求] --> B{格式判断}
    B -->|docx / pptx / xlsx / pdf| C[document_text_for]
    C --> D{file_metadata 缓存有效}
    D -->|是| E[返回缓存正文]
    D -->|否| F[安全检查：大小与 zip]
    F -->|失败| G[写入失败缓存并返回原因]
    F -->|通过| H[抽取器转为文本]
    H --> I[写入 document_text / document_meta]
    I --> J[返回正文]
    B -->|纯文本| K[直接读取文件]
    B -->|旧格式| L[返回另存提示]
```

- `file_metadata.document_text`（Text）保存抽取正文。
- `file_metadata.document_meta`（JSON）记录 `status`（`ok` / `failed` / `unsupported`）、`format`、`chars`、`pages` / `slides` / `sheets`、`error`、`extractor_version`、`extracted_at`。
- 懒解析：文件首次被内联或工具读取时抽取并写入缓存；失败与不支持结果同样缓存，避免重复解析同一份文件。
- `EXTRACTOR_VERSION` 变更后旧缓存自动失效并重新抽取。
- 文件字节被覆盖写入时，`clear_document_cache` 清空两列；`_claim_bytes` 同步清空同路径旧行缓存；`_adopt_into`（`file_fetch`、收进我的文件等）复制两列。
- 写缓存只执行 `flush`，随调用方事务提交。

## 3. 限制与降级

| 限制 | 常量 | 处置 |
|---|---|---|
| 原文件大小 | `MAX_SOURCE_BYTES = 20 MB` | 返回具体原因 |
| 抽取正文长度 | `MAX_TEXT_CHARS = 2,000,000` | 返回具体原因，不截断 |
| Office 包成员数 | `MAX_ZIP_ENTRIES = 2000` | 返回具体原因 |
| Office 包解压总大小 | `MAX_ZIP_UNCOMPRESSED_BYTES = 200 MB` | 返回具体原因 |
| xlsx 每表输出 | 500 行 × 50 列 | 注明总行列数与显示范围 |

损坏、加密 PDF、旧格式、空文档与扫描件均返回可读原因，不抛异常中断对话。抽取在线程中执行，不阻塞事件循环。抽取器不执行宏，不访问网络。

## 4. 上下文注入

- 主站群聊与私信：本轮所有带附件的消息进入附件处理，不受群视觉注入开关影响；图片仍按开关与字数预算注入。只有本轮最新一条带可读附件的消息内联正文：文本类与文档均截取前 3000 字。文档块写明格式、页数/张数/工作表数、全文总字数，并带 `attachment_read(file_id=N, start_line=…, end_line=…)` 分页提示。解析失败、旧格式或超限时内联具体原因。本轮较早的附件消息与历史消息只保留文件段（`- 文件 名字（大小）〔file_id=N〕`）。
- 群视界世界对话：当前消息补齐文件段并内联最新一条带可读附件的正文；历史消息只保留文件段。
- 历史账本（`chat/entry.py`）只写入文件段，不写入正文，渲染字节不变。

## 5. 工具面

| 工具 | 归属 | 说明 |
|---|---|---|
| `attachment_read` | 主站 `file_operations` 段 | 按 `file_id` 或 `message_id + indexes` 读取当前会话可见消息附件的正文；`start_line` / `end_line` 分页；单次最多返回 12000 字符并给出续读 `start_line`；跨会话与撤回消息的附件拒绝读取 |
| `attachment_read` | 世界 `file` 段 | 读取当前世界会话（由本轮 `session_id` 限定）消息附件的正文；缺少 `session_id` 时拒绝 |
| `file_read` | 主站 `file_operations` 段 | 读取 AI 自己文件空间中的文档时走同一抽取服务；`start_line` / `end_line` 分页，不按字符数截断 |
| `expand_message` | 主站 `chat_social` 段 | 展开消息时文本与文档附件附前 1500 字正文，失败返回原因 |

会话归属：主站 `attachment_in_conversation` 在 Postgres 上对群聊 `messages.attachments` 使用 JSONB 包含匹配（`@>`），私信与非 Postgres 环境逐条解析；两者均过滤 `revoked_at IS NOT NULL` 的消息。世界工具按 `world_id` 与当前会话 `session_id`（NULL 表示默认会话）过滤 `world_chat_messages`。

## 6. 缓存命中约束

- 文档正文只进入当前轮次尾部的用户消息，不进入 system 前缀，也不写入历史账本。
- 抽取结果对同一份字节与同一 `EXTRACTOR_VERSION` 保持相同文本与元信息。
- 解析状态不写入历史；历史消息渲染只取附件快照中的文件名、大小与 `file_id`。
- 世界对话历史每轮由附件快照现算，附件段文本只由快照字段决定。

## 7. 扩展方式

1. 在 `document_text.py` 编写抽取函数 `(physical_path) -> (text, extra_meta)`；
2. 调用 `register_extractor(fmt, fn)` 注册；
3. 在 `detect_document_format` 的扩展名与 MIME 映射加入新格式；
4. 修改既有抽取规则时递增 `EXTRACTOR_VERSION`；
5. 在 `backend/tests/test_document_text.py` 增加正常、损坏、超限与确定性用例。

## 8. 验证

- 解析器与缓存：`backend/tests/test_document_text.py`
- 主站上下文内联与触发范围：`backend/tests/test_attachments_in_context.py`、`backend/tests/test_group_document_context.py`
- 按需读取工具与 `file_read` / `expand_message`：`backend/tests/test_attachment_read.py`
- 世界对话与工具：`backend/tests/test_world_attachments.py`
- 测试样例构造器：`backend/tests/_document_fixtures.py`（docx / pptx / xlsx / pdf 最小样例）
