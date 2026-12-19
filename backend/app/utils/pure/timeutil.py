"""
时间基准纯函数 — 无 IO、无 DB 依赖。

全库的时间戳列都是 timestamp without time zone，值一律按 UTC 存。两件事因此必须收口：

- 落库：aware 值会被 asyncpg 直接拒绝（invalid input for query argument），
  所以写库前一律走 utc_now() / to_db()，产出无时区 UTC；
- 运算：库里读出来的是无时区值，而 select now()、别的来源可能给带时区的，
  两者相减会 TypeError，所以比较前一律走 as_utc() 规范化。

数据库时区固定为 UTC（见迁移里的 ALTER DATABASE）：否则 func.now() 写进去的
就不是 UTC，那些无时区值会被按错误的时区解释。
"""
from __future__ import annotations

import logging
from calendar import timegm
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

# 时区库读不到时退到的固定偏移：展示时区就是 Asia/Shanghai，中国不实行夏令时，
# 固定 +08:00 与它在任何日期都一致，最多差一个时区名。
_FALLBACK_OFFSET = timedelta(hours=8)


def get_zoneinfo(name: str) -> tzinfo:
    """按名字取时区，取不到就退到 UTC+8。

    Windows 没有系统时区库，zoneinfo 只能从 tzdata 包读（见 requirements.txt 与
    Copree.spec）；Linux/macOS 走 /usr/share/zoneinfo。安装包若漏打包 tzdata，
    ZoneInfo(name) 会抛 ZoneInfoNotFoundError——这只是一次时间格式化，不该让整条
    回复崩掉，所以降级并留日志，把打包问题留给发布流程去修。
    """
    try:
        return ZoneInfo(name)
    except Exception:
        logger.warning("时区 %s 不可用（缺 tzdata？），本轮按 UTC+8 处理", name)
        return timezone(_FALLBACK_OFFSET)


def local_time_text(tz_name: str, now: datetime | None = None) -> str:
    """人读的当前时间：「2026-10-30 14:51 Asia/Shanghai（周五）」。

    模型的"现在几点"只有一个来源：提示词里这一行。各处自己拼（fmt 各写一遍、有的带星期有的不带）
    迟早漂：线上出现过半夜给自己排的「夜里的心跳」在第二天下午 14:51 触发，那一轮提示词里
    根本没有"现在"，模型只能拿账本里历史消息的时间戳当线索，于是照着任务里的"夜里"两个字回话。
    """
    tz = get_zoneinfo(tz_name)
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:            # 库里读出来的无时区值一律按 UTC 解释
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(tz)
    name = getattr(tz, "key", None) or tz_name
    return f"{local.strftime('%Y-%m-%d %H:%M')} {name}（{_WEEKDAYS[local.weekday()]}）"


def written_at_text(created_at: datetime | None, tz_name: str) -> str:
    """某个时刻的本地读数，并附带「大约多久之前」（纯函数，零 IO）。

    为什么带相对时间：模型判断「这是刚发生的，还是三小时前的事」要拿它跟「现在」比。
    只有绝对时刻时，停摆后一批取回十条旧事件，它会把前几天的旧事当成刚来的回。
    「现在」由本函数自己取，调用方不必再单独给一行「现在几点」——两处各取一次，「现在」
    就会在两者之间漂。

    为什么超过 240 小时就不再报相对读数：十天前的「约 240.0 小时前」既不精确也没有判断
    价值，只留绝对时刻。读不到时刻返回空串，调用方据此省略这一行。
    """
    if created_at is None:
        return ""
    created = as_utc(created_at)
    if created is None:
        return ""
    hours = (datetime.now(timezone.utc) - created).total_seconds() / 3600
    text = local_time_text(tz_name, created)
    return f"{text}，约 {hours:.1f} 小时前" if 0 <= hours < 240 else text


def utc_now() -> datetime:
    """当前时刻，无时区 UTC——落库的唯一入口。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def as_utc(dt: datetime | None) -> datetime | None:
    """把任意来源的时刻规范成带 UTC 时区——运算的唯一入口（无时区的按 UTC 解释）。"""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_iso(dt: datetime | None) -> str | None:
    """对外 JSON 的时间格式：标准 ISO 8601（UTC，带 +00:00）——序列化的唯一出口。

    为什么不用 str(datetime)：它给的是「空格 + 偏移」（2026-11-28 16:37:39.9+00:00），
    那不是 ISO——Safari 解析成 Invalid Date，线上表现就是「最近在线」后面一片空白。
    为什么统一 UTC：库里无时区列存的就是 UTC（见模块说明），显式带偏移，
    比让每个客户端猜一遍时区可靠；前端 parseServerDate 也因此只有一条分支要认。
    """
    moment = as_utc(dt)
    return moment.isoformat() if moment else None


def active_until(dt: datetime | None) -> datetime | None:
    """仍在有效期内的截止时间；为空或已过期返回 None。

    列表与详情接口用它输出免打扰这类「到点自动失效」的字段：库里取消时写的是
    2000-01-01 这类哨兵值，直接序列化会被前端当成仍然生效。
    """
    if dt is None:
        return None
    return dt if as_utc(dt) > as_utc(utc_now()) else None


def to_db(dt: datetime | None = None) -> datetime:
    """落库用的值：无时区 UTC。不传则取当下。"""
    return utc_now() if dt is None else as_utc(dt).replace(tzinfo=None)


def to_epoch(dt: datetime | None) -> int | None:
    """时刻 → Unix 秒（UTC 基准）——签名、比较，凡是要一个整数的地方都走这里。

    为什么不用 dt.timestamp()：它对**无时区** datetime 按本地时区解释。库里存的
    是无时区 UTC，进程 TZ 一旦不是 UTC，同一个时刻就会算出不同的整数——而且不报错，
    只是签名对不上。更麻烦的是本仓库跑在 TZ=UTC 的容器里，这种错在测试里永远
    是绿的，换一台机器才炸。

    timegm 明确按 UTC 解释，与进程时区无关。这也是「运算前一律 as_utc()」的延续：
    先把值规范成 UTC，再取秒数。
    """
    moment = as_utc(dt)
    return None if moment is None else timegm(moment.utctimetuple())


_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def local_time_fields(tz_name: str, now: datetime | None = None) -> dict[str, Any]:
    """判定时刻的读数（now / today / weekday / hour）—— 条件与脚本读的"现在几点"。

    为什么是本地时间：AI 跟人说话用的是展示时区（settings.display_timezone），
    条件里写"晚上 8 点后"必须是它眼前的钟，给 UTC 只会算错。
    时区名由调用方传入：纯函数不读配置，测试也能钉住时刻。
    """
    local = (now or datetime.now(timezone.utc)).astimezone(get_zoneinfo(tz_name))
    return {
        "now": local.strftime("%H:%M"),
        "today": local.strftime("%Y-%m-%d"),
        "weekday": _WEEKDAYS[local.weekday()],
        "hour": local.hour,
    }
