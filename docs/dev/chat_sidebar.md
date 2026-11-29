# 聊天会话列表：形态与断点

> **单一来源**：`/chat` 左侧会话列表在什么宽度下长什么样、由谁决定、偏好存在哪。
> 实现：判定 `frontend/src/utils/chatSidebarMode.ts`（纯函数）、
> 偏好 `frontend/src/hooks/useChatSidebarLayout.ts`、渲染 `frontend/src/components/ChatArea.tsx`。
> 自测：`frontend/scripts/check-chat-sidebar-mode.mjs`。

## 〇、两个界面、两套判断

`/chat` 有两个界面，形态判定只适用于第二个：

| 界面 | 路由 | 列表 | 右侧 |
|---|---|---|---|
| **列表页 · 窄档**（<1024） | `/chat` | `full`：**铺满整屏** | 不渲染（列表就是页面主体） |
| **列表页 · 桌面**（≥1024） | `/chat` | 两栏：320 可拖 | 保留「选择一个会话」空态，与改动前一致 |
| **对话页** | `/chat/gm/:id`、`/chat/dm/:id` | 按下面的判定：rail / push / overlay / hidden | 聊天 |

这一节踩过两次，都是「两个判断源各算一遍」：

- 2026-11-29 第一次：列表页与对话页共用一个 `mode`，列表页被判成「列表展开着」，
  成了 320 宽的浮层（左边一条、右边一片空），也就是用户说的「没拉通」。
- 2026-11-29 第二次：容器按 `fillList` 铺满、内容仍按 `mode === 'rail'` 收起，
  平板进 `/chat` 得到「铺满的容器里一条居中的头像列」。

现在列表页窄档只有一种形态 `full`，它由 `resolveSidebarMode` 自己产出，
容器与内容读的是同一个值，错配在类型上就不成立（`full` 和 `rail` 互斥）。

## 一、三个判断，各管各的

这是这份文档存在的全部理由。以前它们被混成一个：

```mermaid
flowchart TD
    P{"列表页且 <1024 ？"} -- 是 --> Q["full：整页铺满"]
    P -- 否 --> A["宽度"]
    A --> B{"≥ 768px ？"}
    B -- 否 --> C["抽屉：开 / 关，没有收起成头像列"]
    B -- 是 --> D["有第二栏：默认收成 52px 头像列"]
    D --> E["展开时看偏好"]
    E --> F["跟随自动宽度：≥1024 推挤，更窄浮层"]
    E --> G["浮层覆盖 / 推挤挤压：无视宽度"]
```

| 判断 | 由什么决定 | 不变量 |
|---|---|---|
| **这一页是列表页还是对话页** | **路由**（有没有选中会话），再加宽度 | 列表页放不下两栏就是 `full`，秒杀下面两条 |
| **有没有第二栏** | **宽度**，门槛 **768px** | 只有 ≥768 才有「收起成头像列 / 展开」这回事 |
| **有第二栏后怎么展开** | **用户偏好** | 平板默认收起成头像列，展开不挤压；只有「跟随自动宽度」这一项才回头看宽度 |

把第二行交给宽度判，就会出现「平板一展开变成全屏盖住聊天、再也回不到两栏」——
2026-11-29 踩过，根因是写死了 `breakpoint === 'medium' → overlay`。

## 二、断点与数值

| 数 | 含义 | 代码位置 |
|---|---|---|
| **768** | 有没有第二栏的门槛（`min-width: 768px`） | `useChatSidebarLayout.ts` 的 `RESIDENT_QUERY` |
| **1024** | 够不够并排两栏（只在「跟随自动宽度」里用） | `useChatSidebarLayout.ts` 的 `ROOMY_QUERY` |
| **200 / 500** | 两栏时列表可拖的最小 / 最大宽度 | `useResizableSidebar.ts` 的 `SIDEBAR_MIN` / `SIDEBAR_MAX` |
| **320** | 列表默认宽度 | `useResizableSidebar.ts` 的 `SIDEBAR_DEFAULT` |
| **52** | 收起后头像列的宽度 | `useRailCollapsed.ts` 的 `RAIL_COLLAPSED_WIDTH` |

两个门槛各管一件事，别混：

- **768**：平板竖屏正好是这个宽度，放得下一条 52px 头像列，所以从这档起「有第二栏」。
- **1024**：768~1023 如果并排**完整列表**（320 + 聊天），聊天只剩约 380，两边都挤得没法看
  ——用户看到的就是「没拉通」+「两栏互相挤」。所以这一档默认只给头像列，展开时用浮层。

「跟随自动宽度」里的「自动」就是把 1024 这个判断写进偏好里，不是第二处硬编码。

## 三、五种形态

| 形态 | 渲染 | 出现条件 |
|---|---|---|
| `hidden` | 滑到屏幕外（保留 `translate`，返回时才有动画） | 抽屉关着 |
| `overlay` | `absolute inset-y-0 left-0` **一条左侧面板**（宽 200–500）+ 遮罩，不占布局 | 抽屉打开；或有第二栏 + 展开且形态是浮层 |
| `rail` | `relative`，宽 52px | 有第二栏且收起（**平板的默认**） |
| `push` | `relative`，宽 200–500（可拖） | 有第二栏、展开、且形态是推挤 |
| `full` | `relative w-full`，不设宽度 | 列表页且放不下两栏（`<1024`）——**先于下面所有判断** |

`full` 是**页面形态**，不是「展开方式」：`/chat` 没有选中会话时，列表就是这一页的主体，
收不收起、浮不浮层、「总是隐藏」都不适用（`never` 也照样显示，否则是空白屏）。

判定函数（纯函数、不读 window）：

```ts
resolveSidebarMode({ resident, roomy, visibility, expand, open, listPage })
```

- `listPage`：这一页是不是列表页（`/chat` 且没有选中会话）。为真且放不下两栏 → `full`
- `resident`：有没有第二栏（`min-width: 768px`）
- `roomy`：够不够并排（`min-width: 1024px`），**只在 `expand === 'auto'` 时用**
- `visibility`：`auto` / `always` / `never`
- `expand`：`auto`（跟随自动宽度）/ `overlay`（浮层）/ `push`（推挤），只在有第二栏时有意义
- `open`：用户此刻展开着没有

## 四、用户偏好

设置页 › 聊天样式 › 「会话列表」（设置页与聊天页共用同一份存法）：

| 偏好 | 值 | 存储键 | 默认 |
|---|---|---|---|
| 显示 | 跟随自动宽度 / 总是显示 / 总是隐藏 | `chat_sidebar_visibility` | `auto` |
| 展开方式 | 跟随自动宽度 / 浮层覆盖 / 推挤挤压 | `chat_sidebar_expand` | `auto` |
| 收起状态（桌面 ≥1024） | 展开 / 收成头像列 | `chat_sidebar_collapsed` | 展开 |
| 收起状态（有第二栏但不够宽） | 展开 / 收成头像列 | `chat_sidebar_collapsed_tablet` | **收起** |

收起状态**分两个键**：共用一份时，桌面展开过会把平板也带成「展开」，平板一进来列表就铺满
（2026-11-29 实测踩过两次）。平板没存过时默认收起成 52px 头像列。

- `auto`：≥768 有第二栏（默认收成头像列）；展开时 ≥1024 推挤、更窄浮层
- `always`：<1024 进入时也先打开列表，而不是直接进对话
- `never`：任何宽度都不占位，只用返回按钮唤出

偏好改动会派发 `chat-sidebar-prefs` 事件（同页）+ 监听 `storage`（跨标签页），
设置页改完聊天页立即生效，不用刷新。

**单栏与列表页都没有「收起成头像列」这个动作**：窄屏只有抽屉开/关，列表页整页就是列表，
所以收起按钮只在「有第二栏 **且** 对话页」时渲染
（`onCollapse={resident && !fillList ? toggleRail : undefined}`）。给小屏或列表页加收起是没意义的。

## 五、断点只写一处

以前断点散在三处，改一处忘了另两处就会出 bug：

| 位置 | 曾经的写法 | 结果 |
|---|---|---|
| `ChatArea` | `window.innerWidth < 768` | 渲染里读窗口值，跨断点不重渲 |
| `ChatSidebar` 根容器 | `md:flex` | 768 以上强制显示，单栏失效 |
| `ChatSidebar` 收起按钮 | `hidden md:inline-flex` | 把「有没有第二栏」又判了一遍，漏掉列表页 |
| `ChatHeader` 返回按钮 | `md:hidden` | 平板进了单栏却没有返回按钮 |

现在：宽度只由 `useResidentSidebar()` / `useRoomySidebar()`（`matchMedia`）读，
子组件一个断点都不写，按钮出不出由调用方传不传回调决定：

- 收起按钮：`onCollapse={resident && !fillList ? toggleRail : undefined}`
- 返回按钮：`onBack={roomy ? undefined : () => navigate('/chat')}`——
  非桌面（`<1024`）的对话页都给返回，桌面两栏并排、列表一直在，不需要

## 六、自测

```bash
cd frontend && node scripts/check-chat-sidebar-mode.mjs
```

20 条矩阵，重点钉四件事：

1. **窄屏永远没有 `rail`**（没有收起成头像列这回事）；
2. **有第二栏时收起就是 `rail`**——平板默认就该有这一条；
3. **`expand=auto` 按宽度选形态**（≥1024 推挤、更窄浮层），而选了 `overlay`/`push` 就无视宽度；
4. **列表页放不下两栏就是 `full`**——收起态、偏好、`never` 都不生效；
   桌面列表页仍走 2/3 两条（保持两栏空态）。

矩阵是纯输入输出，改判定函数先改矩阵——「1023 宽 + 总是隐藏」这种组合只能靠它兜住。
