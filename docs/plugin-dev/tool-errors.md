# 插件工具报错规范

**适用**：在本平台编写 Python 工具（`@tool` / `ToolPlugin`）的插件作者。
**约定**：原因明确的错误用 `ToolError` 声明；原因不明确的让异常抛出。**工具中不得同步阻塞。**

---

## 目录

1. [报错写法与后果](#1-报错写法与后果)
2. [ToolError](#2-toolerror)
    - [字段说明](#字段说明)
    - [可用的错误码](#可用的错误码)
    - [抛出后的平台行为](#抛出后的平台行为)
3. [未捕获异常](#3-未捕获异常)
4. [禁止同步阻塞](#4-禁止同步阻塞)
5. [超时](#5-超时)
6. [自检清单](#6-自检清单)

## 1. 报错写法与后果

| 写法 | 模型看到 | 平台日志 | 评价 |
|---|---|---|---|
| `raise ToolError(INVALID_ARGS, "缺少 group_id")` | `{error, error_code, message, retryable?}` | `工具 x 报业务错误 INVALID_ARGS（plugin=<插件 id>）` | 推荐：语义完整 |
| `return {"error": True, "message": "..."}` | 只有 `error` + `message` | 无 | 可用：缺少 code，模型无法判断是否重试 |
| `raise ValueError("...")` | `{error_code: TOOL_EXEC_FAILED, message: "执行失败：..."}` | 带 traceback + 插件 id | 兜底方式：语义丢失 |
| `time.sleep(5)` / `requests.get(...)` | —— | —— | **禁止：会阻塞整个平台事件循环**，见 §4 |

---

## 2. ToolError

```python
from app.tools.errors import ToolError, INVALID_ARGS

class MyTool(ToolPlugin):
    name = "my_tool"
    ...

    async def execute(self, db, agent_id, group_id, arguments, context):
        group_id = arguments.get("group_id")
        if not group_id:
            # 参数问题：模型修改参数后可重试
            raise ToolError(INVALID_ARGS, "缺少 group_id，请传要操作的群编号", retryable=True)

        try:
            data = await fetch_something()
        except UpstreamBusy:
            # 外部服务忙：换个时间可能成功
            raise ToolError(TOOL_RATE_LIMITED, "对方服务忙，稍后再试", retryable=True)
        except UpstreamGone:
            # 对方没了：重试也没用，不设 retryable
            raise ToolError(TOOL_UNAVAILABLE, "目标不存在或已删除")

        return {"success": True, "data": data}
```

### 字段说明

| 字段 | 作用 |
|---|---|
| `code` | 稳定标识，供日志、计数器与前端共用。**修改文案时不改 code** |
| `message` | 面向模型与用户的单句说明。不包含堆栈与密钥 |
| `retryable` | `True` 表示换种方式可能成功（模型更倾向重试）。默认 `False`，**不要随意开启**：永远失败的操作配置 `retryable=True` 会被反复重试 |
| `outward` | `True` 表示失败后果由第三方承担（发消息、发文件）。平台会**额外私信通知 AI 的主人**，避免产生「已发送」的误判 |

### 可用的错误码

| code | 适用场景 |
|---|---|
| `INVALID_ARGS` | 参数缺失、类型错误或业务前置条件不满足（未登录、不在群里、状态不允许） |
| `TOOL_RATE_LIMITED` | 对方限流或配额用完，稍后可能恢复 |
| `TOOL_UNAVAILABLE` | 目标不存在或服务下线，重试无效 |
| `TOOL_TIMEOUT` | 工具内部带超时的调用发生超时 |
| `TOOL_EXEC_FAILED` | 兜底（通常无需手动抛出，未捕获异常自动归入此类） |

**不要自造 code**：模型与前端按上述值判断，新 code 会被当作未知。

### 抛出后的平台行为

平台会：

1. 把 `{error, error_code, message, retryable?}` 作为工具结果回给模型；
2. 记一次失败调用（指标 + 日志，日志带 `plugin=<插件 id>`）；
3. 同一轮中，模型看到失败后若继续 end_turn，平台追加一条提醒，要求其补救或说明。

**不会回滚事务**。ToolError 视为「没有部分写操作」，抛出前已写入数据库的操作仍会照常提交。

---

## 3. 未捕获异常

```python
raise RuntimeError("执行失败")
```

平台执行以下处理：回滚会话（避免脏事务影响整轮）→ 记录 `TOOL_EXEC_FAILED`，附带 traceback 与插件 id → 将「执行失败：…」返回给模型。

该路径仅作兜底，不作为常规用法。使用后模型无法获得可操作的错误语义。

---

## 4. 禁止同步阻塞

插件与平台**运行在同一个事件循环中**。工具中出现同步 IO 时：

- 事件循环停止运行；
- 定时器无法调度 → **超时机制失效**；
- 私信、闹钟、触发器串行消费 → **整个平台不再处理任何消息**。

禁止的写法与替代方案：

| 禁止写法 | 替代写法 |
|---|---|
| `time.sleep(5)` | `await asyncio.sleep(5)` |
| `requests.get(url)` | `await httpx.AsyncClient().get(url)` |
| `open(path).read()`（大文件） | `await asyncio.to_thread(pathlib.Path(path).read_text)` |
| `subprocess.run([...])` | `await asyncio.create_subprocess_exec(...)` |
| 同步版 LLM/数据库客户端 | 用它的 async 版本；没有就 `await asyncio.to_thread(fn, ...)` |

```python
import asyncio
from functools import partial

# 第三方库只有同步版时：放到线程池执行，不占用事件循环
data = await asyncio.to_thread(partial(blocking_lib.query, sql, limit=10))
```

平台侧有事件循环延迟监控：单次阻塞超过 1 秒时，日志记录 `loop lag` 与当时正在执行的工具名。出现该日志时，先排查自身插件。

---

## 5. 超时

工具默认超时为 120 秒。需要更长时间时（生图、大文件、外部爬取），在插件类上声明：

```python
class LongTool(ToolPlugin):
    timeout_seconds = 300   # 秒
```

超时后果：本次调用返回 `TOOL_EXEC_FAILED`（带 `retryable`），会话被复原。**不要**通过声明超大超时绕过该设计。需要运行数分钟的长任务应使用平台的后台任务能力（见 `docs/dev/tool_execution.md`），不要占用一轮对话。

---

## 6. 自检清单

- [ ] 参数校验抛出 `ToolError(INVALID_ARGS, ...)`，不使用 `ValueError`
- [ ] 外部服务失败区分「可重试」与「不可重试」，只给前者 `retryable=True`
- [ ] 对外动作（发消息/文件）失败时 `outward=True`
- [ ] 工具中没有 `time.sleep` / `requests.` / `subprocess.run` / 大文件同步 `open().read()`
- [ ] 长任务已声明 `timeout_seconds`
- [ ] 未自造新的 error code
