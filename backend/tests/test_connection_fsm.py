"""长连接重连状态机：把"每轮一条日志"收敛成"只在状态迁移时记一条"。

对应 2026-12-12 线上：一条废弃通道空转 26 天，每 60 秒两条日志、累计四万多条，
而"它已经 26 天没连上"反而看不出来。
"""
import pytest

pytestmark = pytest.mark.anyio

MAX = 60.0
AFTER = 10


def _fail(link, times: int):
    from app.utils.pure.connection_fsm import on_failure

    for _ in range(times):
        link = on_failure(link, degrade_after=AFTER, max_backoff=MAX)
    return link


def test_initial_state():
    from app.utils.pure.connection_fsm import INITIAL_BACKOFF, Link, STATE_CONNECTING

    link = Link()
    assert link.state == STATE_CONNECTING
    assert link.failures == 0
    assert link.backoff == INITIAL_BACKOFF
    assert link.last_success_at is None


def test_first_failure_is_worth_logging():
    from app.utils.pure.connection_fsm import Link, on_failure, should_log

    old = Link()
    new = on_failure(old, degrade_after=AFTER, max_backoff=MAX)
    assert new.failures == 1 and new.backoff == 1.0
    assert new.state == "connecting"
    assert should_log(old, new) is True


def test_retries_between_transitions_are_silent():
    """第 2~9 次失败一条日志都不该记，但退避要一路翻倍。"""
    from app.utils.pure.connection_fsm import Link, on_failure, should_log

    link = on_failure(Link(), degrade_after=AFTER, max_backoff=MAX)
    waits = [link.backoff]
    for _ in range(2, AFTER):
        previous = link
        link = on_failure(previous, degrade_after=AFTER, max_backoff=MAX)
        assert should_log(previous, link) is False, f"第 {link.failures} 次不该记日志"
        waits.append(link.backoff)
    assert waits == [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0, 60.0]


def test_degrade_at_threshold_is_logged_once():
    from app.utils.pure.connection_fsm import Link, on_failure, should_log, STATE_DEGRADED

    link = _fail(Link(), AFTER - 1)
    assert link.state == "connecting"
    previous = link
    link = on_failure(previous, degrade_after=AFTER, max_backoff=MAX)
    assert link.state == STATE_DEGRADED and link.failures == AFTER
    assert should_log(previous, link) is True

    # 降频之后继续失败：状态不变，就一直静默
    for _ in range(20):
        previous = link
        link = on_failure(previous, degrade_after=AFTER, max_backoff=MAX)
        assert should_log(previous, link) is False
    assert link.backoff == MAX


def test_success_resets_everything():
    from app.utils.pure.connection_fsm import (
        Link, on_failure, on_success, STATE_CONNECTED,
    )

    broken = _fail(Link(), 5)
    link = on_success(broken, 1700000000.0)
    assert link.state == STATE_CONNECTED
    assert link.failures == 0
    assert link.backoff == 1.0
    assert link.last_success_at == 1700000000.0


def test_failure_after_recovery_is_logged_again():
    from app.utils.pure.connection_fsm import Link, on_failure, on_success, should_log

    recovered = on_success(_fail(Link(), 30), 1700000000.0)
    again = on_failure(recovered, degrade_after=AFTER, max_backoff=MAX)
    assert should_log(recovered, again) is True


def test_summary_exposes_what_the_panel_needs():
    from app.utils.pure.connection_fsm import Link, on_failure, on_success, summary

    link = on_success(on_failure(Link(), degrade_after=AFTER, max_backoff=MAX), 1700000000.0)
    data = summary(link)
    assert data["channel_state"] == "connected"
    assert data["consecutive_failures"] == 0
    assert data["last_success_at"] == 1700000000.0
    assert data["retry_in_seconds"] == 1.0
