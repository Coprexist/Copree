# 文档读取（Word / PowerPoint / Excel / PDF 与旧格式）

> 实现：`backend/app/services/content/document_text.py`（抽取、元数据与缓存）、
> `backend/app/services/content/attachment_detail.py`（账本与工具用的索引摘要）、
> `backend/app/utils/pure/document_index.py`（索引摘要文本渲染）、
> `backend/app/services/content/attachment_read.py`（按行读取）、
> `backend/app/services/content/document_render.py`（页图与内嵌图片）、
> `backend/app/services/content/office_engine.py`（LibreOffice 探测与转换）、
> `backend/app/services/content/office_component.py`（可选组件清单与装卸）。
> 迁移：`backend/alembic/versions/0164_file_document_text.py`。

## 1. 范围

Copree 的 AI 读取消息附件与自身文件空间中以下格式的正文、结构索引与图片：

| 格式 | 抽取方式 | 输出结构 |
|---|---|---|
| `.docx` | python-docx | 标题、段落、表格；大纲、标题行号、表格数、图表数、内嵌图片清单 |
| `.pptx` | python-pptx | 按幻灯片输出文本、表格与备注；每张标题、首行、图片/表格/图表数 |
| `.xlsx` | openpyxl | 按工作表输出单元格；每张表的行列数、表头、合并单元格、图片与图表数 |
| `.pdf` | pypdf + PyMuPDF | 按页输出文字层；每页首行、字数、图片数；无文字层标记为扫描件 |
| `.doc` / `.ppt` / `.xls` | LibreOffice 转换为新格式后按上表处理 | 组件不可用时状态为 `needs_component`，提示安装 |

不在范围：OCR 与手写识别；LLM 生成的摘要；页数重算（Office 文档页数以渲染出的 PDF 为准）。

## 2. 抽取、元数据与缓存

```mermaid
flowchart TD
    A[消息附件或 file_read 请求] --> B{格式判断}
    B -->|docx / pptx / xlsx / pdf| C[document_text_for]
    B -->|doc / ppt / xls| D{组件可用?}
    D -->|是| E[LibreOffice 转换]
    E --> C
    D -->|否| F[needs_component + 安装提示]
    C --> G{file_metadata 缓存有效}
    G -->|是| H[返回缓存正文与元数据]
    G -->|否| I[安全检查：大小与 zip]
    I --> J[抽取器输出文本与元数据]
    J --> K[写入 document_text / document_meta]
    K --> H
```

- `file_metadata.document_text`（Text）保存抽取正文。
- `file_metadata.document_meta`（JSON）保存：
  - 通用字段：`status`（`ok` / `failed` / `unsupported` / `needs_component`）、`format`、`chars`、
    `extractor_version`、`error`、`summary`、`outline`；
  - 分类型字段：`pages`、`slides`、`sheets`、`paged`（每页/每张的标题、首行、字数、图片/表格/图表数）、
    `sheet_index`（工作表名、行列数、表头、合并单元格、图片与图表数）、`charts`、`tables`；
  - 图片字段：`images`（`id` 为 `img_1`、`img_2`……，带页号/工作表、宽高、MIME 与提取位置）、
    `image_count`、`images_truncated`；
  - 扫描件：`scanned` 为真，正文为空，索引摘要提示用 `attachment_render` 查看页面。
- `EXTRACTOR_VERSION = 3`；版本变更后旧缓存自动失效并重新抽取。
- `needs_component` 在组件安装后可再次读取：`document_text_for` 检测到组件已可用时忽略该缓存并重抽。
- 文件字节被覆盖写入时，`clear_document_cache` 清空两列并删除派生渲染缓存；`claim_file_bytes`
  同步清空同一 `(owner_type, owner_id, path)` 下旧行的物理键与文档缓存；`_adopt_into` 复制两列。
  写缓存只执行 `flush`，随调用方事务提交。

## 3. 限制与降级

| 限制 | 常量 | 处置 |
|---|---|---|
| 原文件大小 | `MAX_SOURCE_BYTES = 20 MB` | 返回具体原因 |
| 抽取正文长度 | `MAX_TEXT_CHARS = 2,000,000` | 返回具体原因，不截断 |
| Office 包成员数 | `MAX_ZIP_ENTRIES = 2000` | 返回具体原因 |
| Office 包解压总大小 | `MAX_ZIP_UNCOMPRESSED_BYTES = 200 MB` | 返回具体原因 |
| xlsx 每表输出 | 500 行 × 50 列 | 注明总行列数与显示范围 |
| 元数据登记 | 图片 500 张、分页 300 条、标题 200 条 | 超出部分不登记，摘要注明总数 |
| 页图长边 | `MAX_PAGE_EDGE_PX = 1600` | 按页尺寸等比缩放 |
| 单次返回图片 | `MAX_RENDER_IMAGES = 4` | 超出时要求分批指定 |
| 转换超时 | 90 秒 | 终止进程组并返回超时原因 |

损坏、加密 PDF、空文档、扫描件与组件缺失都返回可读原因，不中断对话。抽取与转换在线程或
独立子进程中执行，不阻塞事件循环。

## 4. 账本与上下文

- `RENDER_VERSION = 4`。消息进入账本时，文件段下方写入「索引 + 摘要」：
  - 文档：格式、页/张/表数量、字数、表格/图表/图片数量、结构列表（标题与行号、分页标题、
    工作表名与表头）、图片 id 清单与读取提示；
  - 文本：2000 字以内且不超过 64 KB 时全文；超过时前 300 字摘要与 `attachment_read` 提示。
- 索引摘要按固定规则生成，同一元数据得到相同字节；单份详情上限 1500 字，读取提示保留在末尾。
- 本轮用户消息与历史消息都只带索引摘要，不再临时内联文档全文。
- 旧账本条目保持原字节；`compact` 重写时保留的消息按 v4 重渲染，摘要条目末尾附
  「【本会话文件索引】」，被压缩掉的旧文档仍可按 `file_id` 读取。
- 群视界世界对话的历史消息带 `〔msg_id=N〕`，图片与文件附件段都带 `〔file_id=N〕`，带文档的消息
  附索引摘要；世界 compact 摘要同样附会话文件索引。

## 5. 工具面

| 工具 | 归属 | 说明 |
|---|---|---|
| `attachment_read` | 主站 `file_operations` 段 | 按 `file_id` 或 `message_id + indexes` 读取当前会话可见消息附件的正文；按行分页，单次最多 12000 字符并给出续读位置；跨会话与撤回消息的附件拒绝读取 |
| `attachment_read` | 世界 `file` 段 | 读取当前世界会话（由本轮 `session_id` 限定）消息附件的正文；缺少 `session_id` 时拒绝 |
| `attachment_render` | 主站 `file_operations` 段 | 定位方式同 `attachment_read`；`pages`（如 `"1-3"`）返回整页截图，`images`（如 `["img_1"]`）返回内嵌图片，两者都不传时返回页数与图片清单；一次最多 4 张；结果带 `page_N` / `img_N` 标签，图片作为附图注入模型 |
| `attachment_render` | 世界 `file` 段 | 同上，按当前世界会话范围校验；工具图片在整批工具消息之后注入，工具消息 JSON 不含图片字节 |
| `file_read` | 主站 `file_operations` 段 | 读取 AI 自己文件空间中的文档时走同一抽取服务；`start_line` / `end_line` 分页，不按字符数截断 |
| `expand_message` | 主站 `chat_social` 段 | 展开消息时返回附件索引与摘要，不内联全文 |
| `search_messages` | 主站 `chat_social` 段 | 结果带 `conversation`、`message_id` / `msg_id` 与附件清单；关键词匹配正文与附件文件名 |
| `get_group_messages` | 世界 `group` 段 | 结果带消息 `id` / `msg_id` 与附件清单 |

会话归属：主站 `attachment_in_conversation` 在 Postgres 上对群聊 `messages.attachments` 使用 JSONB
包含匹配（`@>`），私信与非 Postgres 环境逐条解析；两者均过滤 `revoked_at IS NOT NULL` 的消息。
世界工具按 `world_id` 与当前会话 `session_id`（NULL 表示默认会话）过滤 `world_chat_messages`。

模型不支持图片时，主站按 API 错误降级为纯文本重试；世界工具轮在收到不支持图片的错误后移除
工具附图、追加说明并重试一次；工具返回的 `image_ids` 仍在文字结果中。

## 6. LibreOffice 可选组件

LibreOffice 为可选组件，用于旧格式转换与 Office 文档页图导出。

探测顺序：

1. `LIBREOFFICE_PATH` 指向的可执行文件或目录；
2. `$DATA_DIR/components/libreoffice/` 的数据目录组件；
3. 系统安装或镜像内置路径（可被 `$DATA_DIR/components/.libreoffice-system.disabled` 停用）。

部署形态：

| 形态 | 来源与操作 |
|---|---|
| Docker | 镜像预装 `libreoffice-writer/calc/impress` 与中文字体，默认可用；设置页可停用/启用 |
| 源码部署 | 探测系统安装；设置页可下载官方 deb 包解包到数据目录 |
| Windows 桌面 | 不内嵌；设置页下载官方 MSI，`msiexec /a` 管理安装到数据目录，可卸载 |
| macOS 桌面 | 不内嵌；设置页下载官方 dmg，复制 `LibreOffice.app` 到数据目录，可卸载 |
| Linux 桌面 | 不内嵌；设置页下载官方 deb 合集，纯 Python 解包到数据目录，可卸载 |
| Tauri / Android 客户端 | 只连接实例，不安装组件 |

组件清单固定版本（`25.8.7`）与各平台 SHA-256（`office_component.py`）。下载写入临时文件并校验，
校验通过后解压到临时目录；找到 soffice 可执行文件后才原子替换现有组件目录，失败保留现有组件。
管理接口位于 `/admin/office/component`（状态、安装、卸载、停用/启用），管理控制台「设置 → 文档处理」
提供操作界面。组件不可用时，旧格式与 Office 页图返回安装提示；docx/pptx/xlsx/pdf 文本与 PDF 页图
不受影响。

## 7. 页图缓存与清理

- Office 文档导出的 PDF 与缓存元数据位于 `$DATA_DIR/derived/office/{file_id}/`，按源文件大小、
  mtime 与缓存版本失效；转换并发上限为 2。
- 文件被覆盖写入、删除或回收时调用 `clear_render_cache` 清理派生目录。
- PDF 页图与内嵌图片由 PyMuPDF 直接处理，不依赖 LibreOffice；Office 内嵌图片按元数据从源格式
  提取，格式不在视觉接口支持范围时经 Pillow 转为 PNG。

## 8. 扩展方式

1. 在 `document_text.py` 编写抽取函数 `(physical_path) -> (text, extra_meta)`，附加字段遵循第 2 节结构；
2. 调用 `register_extractor(fmt, fn)` 注册；
3. 在 `detect_document_format` 的扩展名与 MIME 映射加入新格式；
4. 修改既有抽取规则时递增 `EXTRACTOR_VERSION`；
5. 在 `backend/tests/test_document_meta.py` 与 `test_document_text.py` 增加正常、损坏、超限与确定性用例。

## 9. 验证

- 抽取与元数据：`backend/tests/test_document_meta.py`、`test_document_text.py`
- 账本持久化与 compact：`backend/tests/test_ledger_document_index.py`、`test_attachments_in_context.py`、`test_group_document_context.py`
- 读取与渲染工具：`backend/tests/test_attachment_read.py`、`test_document_render.py`
- 世界对话与检索：`backend/tests/test_world_attachments.py`、`test_world_chat_images.py`、`test_search_messages.py`
- 组件探测、安装与卸载：`backend/tests/test_office_component.py`
- 样例构造器：`backend/tests/_document_fixtures.py`
