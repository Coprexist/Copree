"""令牌体系的共享积木：与进程时区无关的 epoch、管理接口对个人令牌关门。

这两件放在一起测，因为它们是第二步（个人令牌）之前就该立好的防线：
共用件写错了，后面每一把令牌都跟着错，而且错得安静——测试里不会红。
"""
import os
import time
from datetime import datetime, timedelta, timezone

import pytest


def test_to_epoch_matches_utc_unix_seconds():
    from app.utils.pure.timeutil import to_epoch

    assert to_epoch(datetime(1970, 1, 1)) == 0
    # 带时区的先归一到 UTC：+08:00 的 20:00 就是 UTC 12:00
    plus_eight = timezone(timedelta(hours=8))
    assert to_epoch(datetime(2026, 12, 5, 20, 0, 0, tzinfo=plus_eight)) == to_epoch(
        datetime(2026, 12, 5, 12, 0, 0)
    )
    assert to_epoch(None) is None


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="tzset 只在 Unix 上存在")
def test_to_epoch_does_not_depend_on_process_timezone():
    """容器恰好 TZ=UTC 时 .timestamp() 也是对的——所以必须改 TZ 才测得出这个坑。"""
    from app.utils.pure.timeutil import to_epoch

    moment = datetime(2026, 12, 5, 12, 0, 0)          # 无时区 UTC
    saved = os.environ.get("TZ")
    got: list[int] = []
    naive_wrong: list[float] = []
    try:
        for zone in ("UTC", "Asia/Shanghai", "America/New_York"):
            os.environ["TZ"] = zone
            time.tzset()
            got.append(to_epoch(moment))
            naive_wrong.append(moment.timestamp())
    finally:
        if saved is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = saved
        time.tzset()

    assert len(set(got)) == 1, f"to_epoch 随进程时区变了：{got}"
    # 反证：.timestamp() 自己确实会随 TZ 变——否则这个测试是在测一个不存在的问题
    assert len(set(naive_wrong)) > 1, naive_wrong


async def test_require_admin_rejects_personal_token_even_for_admin_user():
    """admin 本人拿个人令牌也不行：require_admin 走的是查库，不看 auth_type 就漏。"""
    from fastapi import HTTPException

    from app.utils.auth import require_admin

    with pytest.raises(HTTPException) as caught:
        await require_admin(
            current_user={"user_id": 1, "username": "主人", "role": "admin", "auth_type": "token"},
            db=None,        # 短路在前，不该碰数据库
        )
    assert caught.value.status_code == 403
