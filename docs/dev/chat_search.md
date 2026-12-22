# 聊天内消息搜索

> 相关：[ui_system.md](./ui_system.md)（聊天列表与交互底座）、[read_state.md](./read_state.md)（已读口径）、[conversation_history.md](./conversation_history.md)（AI 上下文历史，与用户侧消息搜索无关）。

## 1. 范围与口径

搜索在**当前会话的全部历史消息**中进行，群聊与私信共用同一套匹配与分页规则。

- **匹配字段**：消息正文与附件文件名。关键词按字面匹配，SQL 中转义 `%`、`_` 与反斜杠，不按通配符解释。
- **排除撤回**：`revoked_at` 非空的消息不进入结果。
- **命中位置**：正文命中时 `snippet` 为命中词前后各 24 个字符的片段，总长不超过 120 个字符；正文未命中而附件文件名命中时，`snippet` 为 `[附件] <文件名>`，`matched_in` 为 `attachment`。
- **附件名精确校验**：SQL 先按附件快照粗筛候选，再在 Python 中按附件文件名过滤，JSON 字段名（如 `file_id`、`mime_type`）不会命中。正文命中由 SQL 分页与计数；附件名命中按 id 归并后与正文命中一起分页。
- **排序与分页**：按消息 id 倒序（最新在前）。`limit` 默认 20，最大 50；`before_id` 取更旧的命中；`has_more` 由多取一条判断。`total` 为正文命中数与附件名命中数之和，不受 `before_id` 影响。
- **发送者身份**：群聊名字走 `sender_names`（AI 取 `agents.name`、群助手取 `group_assistants.name`），头像与在线状态与消息列表同源；私信名字走 `display_names`，系统身份 `sender_id=0` 显示为「系统」。两条路径复用 `app/chat/gm.py` 的 `gm_messages_to_dicts` 与 `app/chat/dm.py` 的 `dm_messages_to_dicts`/`dm_sender_info`。
- **不包含**：图片内文字、语音转写正文（除非转写文本已写入消息内容）、跨会话搜索与分词/全文索引。搜索耗时随会话消息量线性增长。

## 2. 接口

| 方法与路径 | 用途 | 权限 |
| --- | --- | --- |
| `GET /gm/{group_id}/messages/search` | 搜索群聊全部历史 | 群成员（`require_group_member`），非成员 403 |
| `GET /dm/{session_id}/messages/search` | 搜索私信全部历史 | 会话双方之一，其他人 400 |
| `GET /gm/{group_id}/messages/around` | 取目标消息及前后连续一页 | 群成员，非成员 403 |
| `GET /dm/{session_id}/messages/around` | 取目标消息及前后连续一页 | 会话双方之一，其他人 400 |

搜索参数：`q`（必填，1–100 字符；去掉首尾空白后为空返回 400）、`limit`（默认 20，1–50）、`before_id`（可选）。定位参数：`message_id`（必填）；`limit` 默认 40，范围 3–80，目标之前取 `(limit - 1) // 2` 条、之后取剩余条数。

搜索响应：

```json
{
  "query": "进度",
  "total": 3,
  "has_more": false,
  "results": [
    {
      "id": 6,
      "created_at": "2026-12-22T11:40:23.846777+00:00",
      "sender_type": "human",
      "sender_id": 1,
      "sender_name": "甲",
      "sender_avatar_url": null,
      "snippet": "进度更新",
      "matched_in": "content",
      "attachments": []
    }
  ]
}
```

定位响应：`{"messages": [...], "has_more_before": true, "has_more_after": true}`。`messages` 与消息列表接口同形（包含撤回占位、引用摘要与发送者信息）。目标消息不存在或不属于当前会话时返回 404。

实现位于 `backend/app/chat/message_search.py`。AI 工具 `search_messages` 复用同一份片段与匹配函数（`match_snippet`、`snippet_of`、`match_condition`）；工具仍按最近天数跨会话搜索并返回给模型，用户侧搜索固定查当前会话全部历史。

## 3. 前端交互

- **入口**：聊天头部操作区的放大镜按钮派发 `chat:search:open` 事件；`ChatView` 监听后打开搜索，并在聊天页监听 `Ctrl+F` / `⌘+F`（阻止浏览器默认查找）。`Esc` 关闭搜索并清除命中高亮；关闭后保持当前滚动位置，不自动回到最新。
- **搜索栏**：覆盖聊天头部，与头部同高（`h-14` 加顶部安全区）。包含关闭按钮、输入框、清除按钮、总数或 `当前位置/总数` 计数与上一条/下一条按钮。输入防抖 280 毫秒；清空输入立即清空结果、关闭结果面板并清除高亮。
- **结果面板**：输入非空时显示，浮在消息区上方，底部留出输入区高度。每页 20 条；显示发送者、相对时间、两行命中片段（关键词用 `mark` 高亮），附件名命中显示「附件」标记。面板包含加载中、无结果、失败重试、加载更多与点击外部收起；点击输入框重新展开。
- **跳转定位**：
  - 上一条/下一条按搜索结果顺序步进：结果按消息 id 倒序（最新在前），上箭头取较新的命中（聊天位置更靠下），下箭头取较旧的命中（聊天位置更靠上）；到达已加载末尾且 `has_more` 为真时先加载下一页再跳转；未定位时下一条跳到第一条。箭头与目标的对应关系不变。
  - 目标已在当前消息窗口：调用 `MessageList.scrollToMessage(id, true, true)`。定位位置由 `utils/scrollLocate.ts` 的 `resolveLocatePosition` 计算：可见区从容器顶部头部让位（`paddingTop`）到容器底部扣除悬浮输入区（`composerH`）；短消息居中于可见区，目标高度超过可见区 72% 时改为顶部对齐并留 8px，结果夹在 `[0, scrollHeight - containerHeight]`。位置用目标 DOM 的实测矩形计算，然后直接 `scrollTo({ top, behavior: 'smooth' })` 从当前滚动位置平滑到目标，不先设置估算的 `scrollTop`，切换方向随目标位置。
  - 目标不在窗口：请求 `.../messages/around?message_id=<id>&limit=40`，用返回的连续窗口替换消息列表，按 `has_more_before`/`has_more_after` 设置上下分页游标；窗口替换后在 `ChatView` 的 `useLayoutEffect` 中直接落到目标位置（`smooth=false`），不播放平滑滚动。失败时清高亮并显示「无法显示这条消息」。
  - 虚拟化窗口（消息超过 200 条）目标不在渲染窗口时，`scrollToMessage` 先按累计高度把窗口移到估算位置，随后只做一次即时精确对齐，不播放先跳后滑的二次动画；目标在渲染窗口内时走平滑滚动。非虚拟化窗口缺少目标 DOM 时只等待挂载，不移动视口。
  - 连续切换：`ChatView` 的 `searchLocateSeqRef` 只采用最后一次 `around` 请求的响应；`MessageList` 的 `locateRunRef` 在发起新定位时取消旧的重试并忽略旧目标，平滑滚动由浏览器从当前位置续到新目标。
  - 高亮切换时机：高亮在定位到达后才切换，移动期间保留上一条命中的高亮。`MessageList.scrollToMessage` 接受 `onArrived` 回调，在定位结束（到达目标、滚动停住或超时）时调用；被新定位取代时不调用。到达后新高亮加上（`.chat-search-hit::before` 淡入 0.32 秒），旧高亮在同一状态更新中移除；窗口替换后在 `useLayoutEffect` 中即时落位并同帧切换高亮。到达判定由 `isLocateSettled` 计算：目标距离不超过 2px、启动宽限 180 毫秒之后滚动静止达到 180 毫秒，或总时长达到 1500 毫秒。清空输入、关闭搜索与会话切换立即清除高亮；定位失败保留当前高亮并提示「无法显示这条消息」；连续切换只在最后一次定位到达时切换高亮。
  - 自动滚动期间虚拟窗口跟随：滚动回调在自动滚动标记期间仍按 `visibleRange` 更新渲染窗口，只跳过贴底状态结算；自动滚动结束的定时器同步窗口并重新计算 `atBottom`，平滑滚动经过的区域不会空白。
- **历史窗口模式**：`hasMoreAfter` 为真表示当前窗口下方还有未加载消息。
  - 实时消息不直接插入列表，先暂存在 `pendingLiveRef`；窗口向下加载到最新（`has_more_after` 变为假）后，只追加 id 大于窗口最新的暂存消息，并为未看到的消息补记实时未看。
  - 窗口期间不进入贴底跟随（`reading` 为假），已读游标不按窗口内最新一条推进；未读线与未读提示不显示。入场未读已自动标读时清空入场未读快照，离开会话不恢复未读。
  - 「回到底部」按钮与发送消息前都调用 `returnToLatest`：窗口下方还有未加载历史时直接请求最新一页并滚动到底；否则沿用滚动到底。
  - 断线重连在历史窗口期间不执行 `catchUpFrom`，缺口由向下滚动或回到底部分页加载。
- **高亮样式**：`[data-message-id].chat-search-hit::before` 在消息内容外绘制整条圆角高亮框，不改变消息高度测量。左右各扩展 8px（视口宽度达到 768px 后为 12px），上下各扩展 4px；底色为 `accent-400` 10% 透明度、描边 1px 且 24% 透明度，出现时淡入 0.32 秒，系统开启减少动态效果时不播放动画。切换结果或关闭搜索时移除。
- **纯逻辑**：`frontend/src/utils/messageSearch.ts` 提供 `highlightRanges`、`splitHighlights`、`mergeSearchHits`、`searchStepTarget` 与 `normalizeSearchResponse`；`frontend/src/utils/scrollLocate.ts` 提供 `resolveLocatePosition`（消息可见区、居中/长消息顶部对齐与夹紧）与 `isLocateSettled`（定位到达判定）；`frontend/src/components/chat/ChatSearch.tsx` 负责请求、面板与步进；`ChatView` 负责打开状态、定位窗口与实时消息协作；`MessageList.scrollToMessage` 负责定位滚动。
- **文案**：`chat` 命名空间新增 `searchMessages`、`searchPlaceholder`、`searchClose`、`searchClear`、`searchEmpty`、`searchFailed`、`searchRetry`、`searchLoading`、`searchResultCount`、`searchPrevious`、`searchNext`、`searchLoadMore`、`searchAttachment`、`searchJumpFailed`，中英日三语同步。文案按 official-copy 规范使用陈述句与短句。

## 4. 检查与测试

- 后端：`backend/tests/test_chat_search.py` 覆盖字面匹配（`%` 与 `_` 不按通配符）、撤回排除、附件名命中与 JSON 键不误命中、分页与 `before_id`、群成员与私信参与者鉴权、定位窗口边界与跨会话拒绝。
- 前端：`frontend/scripts/check-chat-search.mjs` 断言高亮区间、片段切分、分页去重合并、命中步进与响应归一化；`frontend/scripts/check-scroll-locate.mjs` 断言消息可见区、短消息居中、长消息 72% 阈值顶部对齐、top 模式、滚动位置夹紧与定位到达判定；`./node_modules/.bin/tsc -p tsconfig.json --noEmit`、`node scripts/check-ui.mjs` 与 i18n 四条闸门随改动运行。
