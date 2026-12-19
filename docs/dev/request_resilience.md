# 请求超时、缓存与加载失败约定

网络抖动、请求被拦截或挂起、接口返回重定向时，页面显示明确的失败态与重试入口，不出现无限加载，也不把加载失败显示成空态。超时与缓存策略各有一处来源，页面按统一约定接入。

## 前端请求层

- 超时策略在 `frontend/src/api/requestPolicy.ts`：GET 与 HEAD 默认 15 秒超时；POST、PUT、PATCH、DELETE 可能承载导入、生成、导出等长耗时操作，默认不设上限。`api.get(path, { timeoutMs })` 可显式覆盖；`0` 关闭超时；显式传入的 `signal` 优先于默认超时。
- 超时由 `api/client.ts` 的 `request` 用 `AbortController` 中止，错误文本为「请求超时」，不上报服务不可达；连接中断、降级与恢复仍由 `frontend/src/utils/serviceStatus.ts` 统一判定。
- 所有经过 `request` 的请求使用 `cache: 'no-store'`，接口数据不读取浏览器 HTTP 缓存。
- 直接使用 fetch 或 XHR 的通道（`downloadFile`、`uploadFile`、分片上传、SSE、WebSocket）不经过 `request`，除连接状态外不受上述规则约束；新增通道需确认是否需要同样的超时与缓存策略。
- 断言表：`frontend/scripts/check-request-policy.mjs`。

## 页面加载三态

首屏或资源加载必须区分加载中、加载失败、空数据三种状态：加载失败使用 `frontend/src/components/ui/LoadFailure.tsx`（标题「加载失败」与「重试」按钮，文案走 i18n 的 `common:loadFailed` / `common:retry`），不得用空态代替失败，也不得只写 `console.error` 后保留加载态。

- 私信会话元数据（`DMChatView`）：失败时标题显示「加载失败」、隐藏对方状态，消息区展示 `LoadFailure`，重试会重新加载会话与消息。
- 消息首屏（`ChatView`，群聊与私信共用）：失败时展示 `LoadFailure`；群成员加载失败只降级 @ 名称，不阻断消息加载。
- 会话列表（`hooks/useChatLists.ts`）：失败按 1、3、9 秒退避重试，并提供手动重试。
- 其余页面：截至 2026-12-16，`api.get` 与 `api.safe.get` 共 197 处、分布在 75 个文件。这些调用已统一受 GET 超时与 `no-store` 保护；失败态 UI 尚未逐个迁移；新增或改动首屏加载时须接入 `LoadFailure`。审计命令：

```bash
grep -rln 'api\.get\|api\.safe\.get' frontend/src --include='*.tsx' --include='*.ts'
```

## 后端响应缓存策略

- 规则实现在 `backend/app/utils/pure/cache_headers.py::apply_default_cache_policy`，由 `backend/app/middleware.py` 的 `request_logging_middleware` 对所有响应统一调用：
  - 3xx 重定向一律写入 `Cache-Control: no-store`，并移除响应上已有的缓存头；
  - 其它状态码未显式声明 `Cache-Control` 时补 `no-store`；
  - 显式声明的缓存保持原样，例如头像与缩略图的 `public, max-age=604800`。
- 接口约定保持不变：服务不可达返回 503 + `code=SERVICE_UNAVAILABLE` + `retry_after`；后端可达但依赖未就绪返回 503 + `code=DEGRADED` + `Retry-After`。前端按 `code` 分流，不根据状态码猜测。
- 公网入口 `aischat.datongai.top` 的反向代理不在本仓库内；它自己产生的 3xx 不受后端中间件约束，入口层也需要禁止缓存重定向。浏览器缓存旧 301 会表现为 `ERR_TOO_MANY_REDIRECTS`。
- 单元测试：`backend/tests/test_cache_policy.py`。

## 已知未确认

- 2026-12-16 `/chat/dm/1_253` 的浏览器侧请求为何未到达 Nginx（扩展拦截、旧缓存或入口策略）尚未确认；无痕模式与其他电脑正常，浏览器控制台当时有 8 个错误，内容未知。
- 头像 `agent_73_dfb576e9.jpg?thumb=1` 的 `ERR_TOO_MANY_REDIRECTS` 在本地与公网直连均返回 200，重定向发生在请求到达 Nginx 之前，需要复发时保留浏览器 Network 的响应头（含 `Location`）。
- 处理方式：复发时保留 Network 与 Console 现场，并在失败态出现时记录请求 URL、耗时与错误文本，再决定是否扩展到入口层配置。

## 参考

- MDN：`AbortSignal.timeout()`（fetch 超时与中止）：https://developer.mozilla.org/en-US/docs/Web/API/AbortSignal/timeout_static
- MDN：`Cache-Control`：https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cache-Control
- RFC 9205（HTTP 缓存语义）：https://www.rfc-editor.org/info/rfc9205
