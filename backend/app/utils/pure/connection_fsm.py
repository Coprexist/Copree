"""长连接的重连状态机 —— 纯函数，副作用都在调用方。

为什么需要它：连不上时"每轮都记一条日志"会把真正该看见的东西埋掉。2026-12-12 线上
一条废弃通道空转 26 天，每 60 秒两条日志、累计四万多条，而"它已经 26 天没连上"这件事
反而从日志里看不出来。这里把两件事分开：

- **状态**只有三个：`connecting`（还没连上）/ `connected`（连接中）/ `degraded`（连续失败
  超过阈值，降频观察）。面板读状态，不读日志；
- **日志**只在状态迁移时记（第一次掉下来、转降级、恢复），中间的重试静默；
- 退避指数增长到上限后**保持不变**，不取消重试——网络恢复要能自己回来。

"降级"不等于"放弃"：它只是把重试间隔拉到上限、停止逐次告警。真正的"这条通道不要了"
由用户删除实例来表达（见 services/plugin/lifecycle.py），不由连接层猜。
"""
from __future__ import annotations

from dataclasses import dataclass

STATE_CONNECTING = "connecting"
STATE_CONNECTED = "connected"
STATE_DEGRADED = "degraded"

STATES = (STATE_CONNECTING, STATE_CONNECTED, STATE_DEGRADED)

# 第一次失败后等多久（之后每次翻倍，直到调用方给的上限）
INITIAL_BACKOFF = 1.0


@dataclass(frozen=True)
class Link:
    """一条长连接的当前处境。`backoff` 是**下一次**重试前该等多久。"""

    state: str = STATE_CONNECTING
    failures: int = 0
    backoff: float = INITIAL_BACKOFF
    last_success_at: float | None = None


def on_success(link: Link, now: float) -> Link:
    """连上了（且稳定过一段时间）。失败计数与退避一起归零。"""
    return Link(
        state=STATE_CONNECTED,
        failures=0,
        backoff=INITIAL_BACKOFF,
        last_success_at=now,
    )


def on_failure(link: Link, *, degrade_after: int, max_backoff: float) -> Link:
    """这次没连上（或连上后很快断了）。

    退避按"上次等待时长"翻倍，到了上限就固定在那里。`degrade_after` 是转降级的连续
    失败次数：到了就不再逐次告警，但重试照旧。
    """
    failures = link.failures + 1
    wait = link.backoff if failures == 1 else min(link.backoff * 2, max_backoff)
    return Link(
        state=STATE_DEGRADED if failures >= degrade_after else STATE_CONNECTING,
        failures=failures,
        backoff=wait,
        last_success_at=link.last_success_at,
    )


def should_log(old: Link, new: Link) -> bool:
    """这次变化值不值得记一条日志。

    值得记的只有三种：第一次掉下来、转降级、恢复（恢复由调用方在 on_success 时记）。
    其余重试一律静默——它们的信息量是零，量却是每次一条。
    """
    if new.failures == 1 and old.failures != 1:
        return True
    return old.state != new.state


def summary(link: Link) -> dict:
    """给面板/状态接口看的那几个数（epoch 秒，展示口径由前端定）。"""
    return {
        "channel_state": link.state,
        "consecutive_failures": link.failures,
        "last_success_at": link.last_success_at,
        "retry_in_seconds": round(link.backoff, 1),
    }
