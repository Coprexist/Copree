# Markdown 下载为 Word（.docx）

> **单一来源**：Markdown 转 Word 的支持元素、限制、图片规则、接口语义与前端入口。
> 改动转换器或下载接口前读本文，并更新对应测试。

## 范围

预览或收到 Markdown 文件时，用户可以选择下载原 `.md`，也可以选择下载后端实时转换的 `.docx`。转换不依赖 LibreOffice、pandoc 或外部进程，使用 `python-docx` 生成，Docker、源码与桌面部署行为一致。

入口：

| 入口 | 位置 | 行为 |
| --- | --- | --- |
| 文件预览弹窗 | `FilePreviewModal.tsx` | 有 `fileId` 的 Markdown 文件下载按钮显示格式菜单：「下载 Markdown」「下载为 Word（.docx）」 |
| 聊天附件菜单 | `MessageBubble.tsx` | Markdown 附件的菜单在「下载」后增加「下载为 Word（.docx）」 |
| 知识库预览弹窗 | `KnowledgePanel.tsx` | `.md` / `.markdown` 条目的弹窗底部增加「下载为 Word（.docx）」 |
| 世界对话附件 | `WorldChatPanel.tsx` | 非图片的 Markdown 附件在文件名后增加「Word」下载链接 |

只有 `src`、没有 `fileId` 的文件预览（例如世界设计页编辑器）继续只下载原文件；世界设计页导出 Word 见「暂不做」。

## 转换核心

`backend/app/services/content/markdown_docx.py` 提供纯函数接口：

- `decode_markdown_bytes(data)`：检查 2 MB 字节上限并按 UTF-8 解码，非法字节替换为 `U+FFFD`。
- `markdown_bytes_to_docx(data, filename=..., title=..., image_resolver=...)`：调用 `decode_markdown_bytes` 后转换。
- `markdown_to_docx(markdown, ...)`：转换文本。返回 `DocxResult`，包含 `data`、`title`、`embedded_images`、`degraded_images`、`paragraphs`、`tables`。
- `markdown_export.py` 负责读取文件、按权限预取本地图片、生成文件名与 `Content-Disposition`。转换核心不接受数据库或用户对象；后续 AI 写 docx 工具直接复用转换核心。

### 支持的 Markdown 元素

| 元素 | 写法 | 输出 |
| --- | --- | --- |
| 标题 | `#` 到 `######`；Setext `===` / `---` | Word 内置 `Heading 1` 到 `Heading 6` |
| 段落 | 连续非空行 | 普通段落，保留段内换行 |
| 粗体 / 斜体 / 粗斜体 | `**文字**`、`__文字__`、`*文字*`、`_文字_`、`***文字***` | 对应字符格式 |
| 删除线 | `~~文字~~` | 删除线字符格式 |
| 行内代码 | 单反引号或多反引号包裹 | `Consolas` / `NSimSun` 等宽字体，浅灰底纹 |
| 代码块 | 三个反引号或三个波浪线围栏；四空格或 Tab 缩进 | 等宽字体，段落浅灰底纹，保留换行与空格 |
| 引用 | `>` 前缀，支持多段与嵌套 | Word 内置 `Quote` 样式，每层增加 0.35 英寸左缩进 |
| 无序列表 | `-`、`*`、`+`，支持缩进嵌套 | Word 内置 `List Bullet` 样式 |
| 有序列表 | `1.`、`1)`，支持缩进嵌套 | Word 内置 `List Number` 样式；每个列表独立编号，从 1 开始 |
| 表格 | GFM 管道表格（表头 + 分隔行），支持 `:---` / `---:` / `:---:` 对齐与 `\|` 转义 | Word 表格，`Table Grid` 边框，表头加粗并设置跨页重复 |
| 链接 | `[文字](地址)`、`<https://...>` | `http`、`https`、`mailto` 生成可点击超链接，蓝色带下划线；其他协议与相对地址只保留文字 |
| 图片 | `![说明](地址 "标题")` | 见「图片规则」 |
| 分隔线 | 独立行 `---`、`***`、`___` | 带浅灰下边框的空段落 |
| 行内换行 | 换行、行尾两空格、行尾反斜杠、`<br>` / `<br/>` / `<br />` | `w:br` 换行 |
| 转义 | 反斜杠加 Markdown 标点 | 输出字面字符 |
| 行内 HTML | `<br>` 类标签换行 | 其他标签按字面文本输出，不解析 HTML |
| 任务列表 | `- [ ]`、`- [x]` | 普通无序列表项，保留方括号与勾选字符 |
| YAML front matter | 首行 `---` 开始、前 200 行内以 `---` 或 `...` 闭合 | 不输出正文；`title` 用作文档属性标题 |

列表最多显示三级缩进样式；更深的层级继续使用第三级样式。表格中缺少表头分隔行的内容按段落输出。

### 文档格式

- 页面为 A4（210mm × 297mm），四边距 1 英寸。
- 正文样式 `Normal` 西文字体 `Calibri`，中文字体 `eastAsia` 为 `宋体`；`Heading 1` 到 `Heading 6` 中文字体 `eastAsia` 为 `黑体`，西文字体沿用默认模板样式；代码字体西文 `Consolas`，中文 `NSimSun`。每个文本 run 通过 `w:rFonts/@w:eastAsia` 显式设置中文字体；正文与代码 run 同时设置西文字体，标题 run 不覆盖西文字体。
- 使用 python-docx 默认模板的内置样式，不加载自定义模板。
- 文档属性 `title` 取参数标题、front matter 的 `title`、文件名去扩展名三者中第一个非空值；均空时为 `document`。`author` 为 `Copree`。
- 超链接字符使用颜色 `0563C1` 与单下划线。
- 图片最大宽度 6 英寸，保持宽高比；小图按原始尺寸嵌入，不放大；图片的 `docPr` 写入替代文字。

## 图片规则

图片地址分两类处理。

### 本地图片嵌入

同时满足以下条件时，图片字节嵌入 docx：

1. 地址不是 `http://`、`https://`、`//`、`data:`、`#` 开头，也不是绝对路径或其他协议；
2. 去掉查询串、锚点、`<...>` 包裹并做 URL 百分号解码后，规范化路径仍位于 Markdown 文件所在目录的子树内，不穿越上层目录；反斜杠按 `/` 处理；
3. 站内相对路径存在 `file_metadata` 行（同一路径取最新一行），且当前用户通过 `check_file_access(db, file_id, "human", user_id, "read")` 检查；
4. 物理路径的真实路径位于数据目录内，并位于源 Markdown 文件所在目录的真实路径内（拦截符号链接越界）；
5. 扩展名为 `.png`、`.jpg`、`.jpeg`、`.gif`、`.bmp`；
6. 单张文件不超过 5 MB；
7. 已嵌入图片少于 20 张，且已嵌入图片总字节不超过 20 MB。

接口层在读取图片字节前按出现顺序模拟转换器的嵌入预算：单张超过 5 MB、已出现 20 次引用或累计超过 20 MB 时跳过读取，由转换器降级。同一图片地址在正文出现多次时每次引用占用一份数量与字节预算，文件字节只读取一次。转换器在写入图片前再次检查单张大小、数量与总字节上限。

### 降级处理

外链、绝对路径、越界路径、缺失文件、无权限文件、格式不支持（包括 SVG、WebP）不读取文件字节，也不发起网络请求。超出单张大小、数量或总字节预算的图片在读取文件内容前按文件元数据大小跳过。转换器输出可见文本 `[图片说明](地址)`：说明取 alt，alt 为空时用「图片」；地址为 `http`、`https`、`mailto` 时生成可点击超链接，其他地址只输出文本。后续内容继续转换。

知识库转换不传图片解析器，正文中的全部图片按降级文本输出。

## 限制与错误

| 项目 | 上限 | 超限行为 |
| --- | --- | --- |
| Markdown 源文件 | 2 MB（2,097,152 字节） | 返回 `413`，不截断转换 |
| Markdown 正文字符 | 500,000 字符 | 返回 `413`，不截断转换 |
| 单张图片 | 5 MB | 图片降级为说明文字与链接 |
| 嵌入图片数量 | 20 张 | 超出图片降级 |
| 嵌入图片总字节 | 20 MB | 超出图片降级 |

- 源文件按 UTF-8 解码，非法字节替换为 `U+FFFD` 后继续转换。
- 知识库正文按字节读取，使用同一 UTF-8 替换规则后转换。
- 转换失败返回可读原因；接口不返回部分写入的文档字节，服务端日志记录异常堆栈。
- 转换不修改 `file_metadata` 与 `document_meta`，不写临时文件，不增加文件配额。

## 接口

### 文件下载

`GET /fs/download/{file_id}?format=docx`

| 条件 | 结果 |
| --- | --- |
| 不带 `format` 或 `format` 为空 | 保持原文件下载行为 |
| `format` 不是 `docx` | `400`，detail 为「不支持的下载格式」 |
| 文件元数据不存在或物理文件不存在 | `404` |
| 当前用户无读权限 | `403` |
| 文件不是 Markdown（`text/markdown` / `text/x-markdown`，或文件名后缀 `.md` / `.markdown`，不区分大小写） | `400` |
| 源文件或正文超限 | `413`，detail 写明上限与当前值 |
| 转换内部失败 | `500`，detail 为「转换 Markdown 为 Word 失败」 |
| 成功 | `200`，返回 `.docx` |

成功响应：

- `Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document`；
- `Content-Disposition: attachment; filename="<ASCII 回退名>"; filename*=UTF-8''<编码文件名>`；
- `Cache-Control: no-store`；
- 文件名为源文件名去掉 `.md` / `.markdown` / `.docx` 后加 `.docx`（如 `报告.md` → `报告.docx`）；路径分隔符、控制字符与 `\/:*?"<>|` 替换为 `-`，空名回退为 `document.docx`；
- 成功转换后调用 `track_file_reference(db, file_id, "human", user_id, "read")`。

### 知识库下载

`GET /agents/{agent_id}/knowledge/{knowledge_id}/download?format=docx`

- 权限复用 `_require_agent_access(agent_id, current_user, db)`；无权访问返回 `403`，AI 不存在返回 `404`。
- `format` 为空或 `docx` 时返回 `.docx`；其他值返回 `400`。
- 条目路径后缀为 `.md` / `.markdown`（不区分大小写）时允许下载；其他文本条目返回 `400`。
- 知识库条目或正文文件不存在返回 `404`。
- 文件名取条目标题去掉 `.md` / `.markdown` / `.docx` 后加 `.docx`；标题为空时用条目路径文件名。
- 正文超过 2 MB 或 500,000 字符返回 `413`；不修改知识库条目与文件空间记录。
- 正文按字节读取，非法 UTF-8 字节替换为 `U+FFFD` 后继续转换。

## 前端实现

- `frontend/src/utils/markdownExport.ts`：`wordFileName` 生成兜底文件名；`downloadMarkdownAsWord` 与 `downloadKnowledgeAsWord` 调 `api.download`；`wordDownloadErrorText` 从异常提取可读原因。
- `markdownWordUrl(fileId)` 基于现有 `fileDownloadUrl(fileId)` 拼接 `&format=docx`；世界对话附件链接使用它生成直链。
- `api.download` 仍负责鉴权、解析 `Content-Disposition` 文件名与 `saveBlob` 落盘；Word 下载复用同一条前端下载通道。
- 文件预览弹窗的转换失败显示在弹窗头部下方；聊天附件失败在气泡内显示 4 秒后自动清除；知识库预览弹窗失败在弹窗内显示错误条。
- 文案键在 `common` 命名空间：`downloadMarkdown`、`downloadAsWord`、`downloadAsWordFailed`、`word`，中文、英文、日文三语齐全。

## 安全边界

- 图片读取经过文件空间目录边界、真实路径与 `file_metadata` 权限校验；外链不发起请求，避免 SSRF。
- 超链接只对 `http`、`https`、`mailto` 创建 OOXML 关系；`javascript:`、`file:`、`data:` 等协议不生成链接。
- 响应文件名清理控制字符与路径分隔符，响应头使用 RFC 5987 编码。
- 转换过程只读源文件与可读图片；不写文件系统，不导入 LibreOffice 组件模块，不执行外部命令。

## 验证

后端定向测试：

```bash
docker exec -e TEST_DATABASE_URL="postgresql+asyncpg://<用户>:<密码>@postgres:5432/ai_group_chat_test" \
  -w /app ai_group_backend python -m pytest tests/test_markdown_docx.py tests/test_markdown_docx_api.py -q
```

`test_markdown_docx.py` 覆盖元素转换、字体、页面、属性、超链接、图片嵌入与降级、限制、非法 UTF-8 与 `extract_document` 读回；`test_markdown_docx_api.py` 覆盖文件与知识库接口的权限、类型、响应头、错误码、图片权限、图片预取数量与总字节预算、知识库非法 UTF-8 替换、引用记录与不落库。

前端检查：

```bash
cd frontend
./node_modules/.bin/tsc -p tsconfig.json --noEmit
for s in scripts/check-*.mjs; do node "$s" || exit 1; done
```

## 暂不做

以下事项不在本次范围，记录在 `docs/dev/TODO.md` 的「Markdown 下载为 Word（首版未做项）」：

- 世界设计页 Markdown 文件编辑器内导出 Word；
- 世界设计页接口文档 docx 导出从 pandoc 迁移到新的转换器（现有 `/kb/convert` 保持）；
- 世界会话与群聊/私信聊天记录导出增加 docx；
- AI 工具写 docx（`document_write`）；
- 自定义模板、占位符、封面、目录域、页眉页脚/页码、批注、修订、公式、图表、样式主题；
- 外链图片抓取；
- 大文档异步导出与进度通知；
- 移动端或 DSH 插件内的独立下载 UI。
