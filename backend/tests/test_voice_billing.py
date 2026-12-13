"""按秒结算：通话与文字是两种成本，只共用「从哪个口袋扣」。

守五件事：

1. 按秒记一条账：billing_unit=second、tokens_used=0、billed_seconds 落库；
2. 平台供 Key 才扣额度，自有 Key 只记录（与文字同一条规则）；
3. 不足下限按 3 秒计（对齐 Qwen 的 3 秒下限）；
4. 费率设 0 = 只记录不扣，便于先观察；
5. 结算记录带配置档与费率，事后能解释这笔钱怎么来的。

额度列已改成 NUMERIC(10,2)（迁移 0158）：扣 0.5 就真的少 0.5，
不会被整型列四舍五入成 1。
"""
from decimal import Decimal

from sqlalchemy import select, text


async def _seed() -> None:
    from app.database import async_session

    async with async_session() as db:
        await db.execute(text(
            "INSERT INTO users (id, username, password_hash, role, is_active, "
            " api_credit, platform_gifted_credit) VALUES "
            "(1, '主人', 'x', 'user', true, 10, 5) "
            "ON CONFLICT (id) DO UPDATE SET api_credit = 10, platform_gifted_credit = 5"
        ))
        await db.execute(text("DELETE FROM api_usage_log WHERE user_id = 1"))
        await db.commit()


async def _wallet(user_id: int = 1) -> tuple[float, float]:
    from app.database import async_session

    async with async_session() as db:
        row = (await db.execute(text(
            "SELECT api_credit, platform_gifted_credit FROM users WHERE id = :uid"
        ), {"uid": user_id})).first()
    return float(row[0]), float(row[1])


async def _last_log():
    from app.database import async_session
    from app.models.api_usage_log import ApiUsageLog

    async with async_session() as db:
        rows = (await db.execute(
            select(ApiUsageLog).where(ApiUsageLog.user_id == 1)
            .order_by(ApiUsageLog.id.desc()).limit(1)
        )).scalars().all()
    return rows[0]


async def test_platform_key_is_charged_by_the_second():
    from app.database import async_session
    from app.services.infrastructure.quota_service import charge_voice_seconds

    await _seed()
    async with async_session() as db:
        billed, charged = await charge_voice_seconds(
            db, user_id=1, seconds=30, source="pool_key",
            agent_id=None, model="qwen-audio-4.0-realtime-preview", profile_id=None,
        )
        await db.commit()

    assert billed == 30.0
    # 默认 1 credit / 分钟：30 秒 = 0.5 credit，先扣平台赠送
    assert charged == 0.5
    api_credit, gifted = await _wallet()
    assert (api_credit, gifted) == (10.0, 4.5)

    log = await _last_log()
    assert log.billing_unit == "second"
    assert log.tokens_used == 0
    assert float(log.billed_seconds) == 30.0
    assert float(log.rate_per_minute) == 1.0
    assert log.source == "pool_key"


async def test_own_key_is_recorded_but_not_charged():
    from app.database import async_session
    from app.services.infrastructure.quota_service import charge_voice_seconds

    await _seed()
    async with async_session() as db:
        billed, charged = await charge_voice_seconds(
            db, user_id=1, seconds=12.5, source="user_key",
        )
        await db.commit()

    assert (billed, charged) == (12.5, 0.0)
    api_credit, gifted = await _wallet()
    assert (api_credit, gifted) == (10.0, 5.0)

    log = await _last_log()
    assert log.billing_unit == "second"
    assert float(log.credit_spent) == 0.0
    assert float(log.billed_seconds) == Decimal("12.5")


async def test_short_call_is_billed_at_the_minimum():
    from app.database import async_session
    from app.services.infrastructure.quota_service import charge_voice_seconds

    await _seed()
    async with async_session() as db:
        billed, _ = await charge_voice_seconds(db, user_id=1, seconds=0.4, source="pool_key")
        await db.commit()

    assert billed == 3.0
    assert float((await _last_log()).billed_seconds) == 3.0


async def test_zero_rate_only_records_duration(monkeypatch):
    from app.config import settings
    from app.database import async_session
    from app.services.infrastructure.quota_service import charge_voice_seconds

    await _seed()
    monkeypatch.setattr(settings, "realtime_credit_per_minute", 0.0)
    async with async_session() as db:
        billed, charged = await charge_voice_seconds(db, user_id=1, seconds=60, source="pool_key")
        await db.commit()

    assert billed == 60.0
    assert charged == 0.0
    assert (await _wallet()) == (10.0, 5.0)
    log = await _last_log()
    assert log.rate_per_minute is None, "费率为 0 时不写费率，避免报表把它算成一次正常计费"


async def test_zero_seconds_writes_nothing():
    from app.database import async_session
    from app.services.infrastructure.quota_service import charge_voice_seconds

    await _seed()
    async with async_session() as db:
        billed, charged = await charge_voice_seconds(db, user_id=1, seconds=0, source="pool_key")
        await db.commit()

    assert (billed, charged) == (0.0, 0.0)
    from app.models.api_usage_log import ApiUsageLog
    async with async_session() as db:
        rows = (await db.execute(select(ApiUsageLog).where(ApiUsageLog.user_id == 1))).scalars().all()
    assert rows == []


async def test_token_billing_keeps_its_cents():
    """回归：文字按 token 的扣费同样受本次精度修正影响——0.01 不再被吃掉。"""
    from app.database import async_session
    from app.services.infrastructure.quota_service import deduct_credit

    await _seed()
    async with async_session() as db:
        charged = await deduct_credit(db, user_id=1, tokens_used=20000, source="pool_key")
        await db.commit()

    assert charged == 2.0
    assert (await _wallet()) == (10.0, 3.0)
    log = await _last_log()
    assert log.billing_unit == "token"
    assert log.tokens_used == 20000
    assert log.billed_seconds is None


async def test_small_token_charge_is_not_rounded_away():
    """100 tokens = 0.01 credit；整数列时代这一笔实际扣 0。"""
    from app.database import async_session
    from app.services.infrastructure.quota_service import deduct_credit

    await _seed()
    async with async_session() as db:
        charged = await deduct_credit(db, user_id=1, tokens_used=100, source="pool_key")
        await db.commit()

    assert charged == 0.01
    assert (await _wallet()) == (10.0, 4.99)
