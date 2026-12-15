"""活动状态：这个 AI 此刻在想什么、在输入什么。

平台里有两个产生者，共用这一份：

- **内置推理**：一轮开始写 `thinking`，工具执行中改 `typing`，`finally` 清掉。
- **外驻运行时**：它跑在平台外面，平台看不见它，只能等它自己报。因此外驻写进来的
  条目带**过期时刻**——外驻崩了不会有人替它走 `finally`，没有这层兜底，群里就
  永远转圈（见 docs/dev/agent_endpoint.md §4.4）。

存储是进程内内存：活动状态是「此刻」的事实，进程重启就该是空的，不需要持久化。
进会话时恢复指示器的两个接口（`GET /groups/{id}/activity`、`GET /dm/{sid}/activity`）
读的也是这一份——所以读写必须收敛在这里，各拼各的键会让「恢复出来的那条永远清不掉」。
"""
from __future__ import annotations

import time

# {conv_key: {user_id: {"name", "avatar_url", "state", "expires_at", "generation"}}}
# user_id 用 AI 的虚拟账号 id（不是 agent.id）：广播出去的是 user_id，前端按它认人
_thinking_state: dict[str, dict[int, dict]] = {}

STATE_THINKING = "thinking"
STATE_TYPING = "typing"
STATE_SPEAKING = "speaking"


def activity_key(conversation_type: str, *, group_id=None, session_id=None) -> str:
    """活动状态的会话键。所有读写它的地方都走这里，别各拼各的。"""
    return f"group:{group_id}" if conversation_type == "group" else f"dm:{session_id}"


def _now() -> float:
    """单调时钟：只用来算「还有多久过期」，不受系统时间调整影响。"""
    return time.monotonic()


def _alive(entry: dict) -> bool:
    expires_at = entry.get("expires_at")
    return expires_at is None or expires_at > _now()


def begin(
    conv_key: str,
    user_id: int,
    *,
    name: str,
    avatar_url: str | None = None,
    state: str = STATE_THINKING,
    ttl: float | None = None,
    generation: str | None = None,
) -> dict:
    """开一条活动状态（一轮开始）。

    `ttl` 为空表示「由自己负责收尾」（内置推理走 `finally`）；给了秒数就由时间兜底，
    到期没续报即视为结束（外驻）。
    """
    entry = {
        "name": name,
        "avatar_url": avatar_url,
        "state": state,
        "expires_at": (_now() + ttl) if ttl else None,
        "generation": generation,
    }
    _thinking_state.setdefault(conv_key, {})[int(user_id)] = entry
    return entry


def mark(conv_key: str, user_id: int, state: str) -> None:
    """改一个人此刻在干什么（输入中 / 录音中）。

    只改状态、不新增条目：能改就说明这一轮已经 begin 过了——凭空 mark 出一条
    没有 `expires_at` 的状态，正是「永远转圈」的另一条来路。
    """
    entry = _thinking_state.get(conv_key, {}).get(int(user_id))
    if entry is not None and _alive(entry):
        entry["state"] = state


def touch(conv_key: str, user_id: int, ttl: float) -> bool:
    """续租：把过期时刻往后推 `ttl` 秒，返回是否续上了。

    外驻的心跳走这里——报的还是一条已经存在的状态时，只延期、不重播。
    返回 False 表示「没有这条（或已经过期）」，调用方该重新 begin。
    """
    entry = _thinking_state.get(conv_key, {}).get(int(user_id))
    if entry is None or not _alive(entry):
        return False
    entry["expires_at"] = _now() + ttl
    return True


def clear(conv_key: str, user_id: int, *, generation: str | None = None) -> bool:
    """收掉一条活动状态（一轮结束）。幂等。

    generation 为空时无条件删除（旧的收尾口径）；给出 generation 时只删除仍属于该
    generation 的条目，返回是否删除。后者用于避免旧事件或旧轮次收尾时清掉新消息刚写入的状态。
    """
    bucket = _thinking_state.get(conv_key)
    if bucket is None:
        return False
    entry = bucket.get(int(user_id))
    if entry is None:
        return False
    if generation is not None and entry.get("generation") != generation:
        return False
    bucket.pop(int(user_id), None)
    if not bucket:
        _thinking_state.pop(conv_key, None)
    return True


# 对外可见的三个字段。过期时刻与 generation 是内部凭据：单调时钟的数值给前端没有
# 意义，generation 更不该被外部拿去当「这一轮」的 id
_PUBLIC_FIELDS = ("name", "avatar_url", "state")


def get(conv_key: str) -> dict[int, dict]:
    """这个会话里**仍然有效**的活动状态（进会话时恢复指示器用）。

    过期的只是**不返回**，不在这里删：删了就没人知道「该补一条结束广播」——
    定时任务要靠 generation 判断这条是不是自己负责的那条，条目先被读的人抹掉，
    它就只能默默退出，前端于是永远转圈。删除只归 `clear` 与 `expire`。

    返回的是**公开视图**：内部凭据（`expires_at`、`generation`）不出去。
    """
    bucket = _thinking_state.get(conv_key)
    if not bucket:
        return {}
    return {
        uid: {key: entry[key] for key in _PUBLIC_FIELDS if key in entry}
        for uid, entry in bucket.items() if _alive(entry)
    }


def remaining(conv_key: str, user_id: int, generation: str | None) -> float | None:
    """这条状态还要多久才过期（秒）。

    返回 None 表示「已经不是这一条了」（被收掉、或换成了新的一轮）——到期任务据此退出。
    返回 <= 0 表示已经到点，可以收。**心跳续期改的就是它**：任务不能只按「开始那刻
    算出来的 30 秒」睡一次就动手，否则续报多少次都没用，表现就是每 30 秒断一次。
    """
    entry = _thinking_state.get(conv_key, {}).get(int(user_id))
    if entry is None or entry.get("generation") != generation:
        return None
    expires = entry.get("expires_at")
    if expires is None:
        return None
    return expires - _now()


def expire(conv_key: str, user_id: int, generation: str | None) -> bool:
    """按凭据收掉一条状态：`generation` 对得上才删，返回是否删掉了。

    到期任务专门用它——这里**不再问「你还活着吗」**。到期任务来处理的正是「这条
    已经该走了」，再问一次活性判定，它会把自己要处理的对象判成不存在。
    """
    bucket = _thinking_state.get(conv_key)
    if not bucket:
        return False
    entry = bucket.get(int(user_id))
    if entry is None or entry.get("generation") != generation:
        return False
    bucket.pop(int(user_id), None)
    if not bucket:
        _thinking_state.pop(conv_key, None)
    return True


def entry_of(conv_key: str, user_id: int) -> dict | None:
    """某一个人的当前条目（过期即视为没有）。定时任务用它判「这次状态还是不是我写的」。"""
    entry = _thinking_state.get(conv_key, {}).get(int(user_id))
    if entry is None or not _alive(entry):
        return None
    return entry
