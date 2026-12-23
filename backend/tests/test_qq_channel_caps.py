"""通道能力快照：探测、缓存、保守合并、额度派生

这些断言钉的是「一句话说错就会被 AI 当事实用」的地方：
- 身份决定能不能发管理请求，也决定一条消息能回几次（官方 2026-11-17 条件式放宽）；
- 探测不到时必须按最保守算（宁少一句，别撞平台拒绝）；
- 事件到了要作废快照（腾讯不推权限变更，但会推通知开关的开关）。
"""
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parents[1] / "plugins" / "qq-channel"


def _caps():
    """按生产同样的方式导入插件包，再取它的子模块（相对导入才认得）"""
    import importlib

    from app.services.plugin import api, packages

    api.set_current_plugin("qq-channel")
    try:
        packages.load("qq-channel", PLUGIN_DIR)
    finally:
        api.set_current_plugin(None)
    return importlib.import_module("copree_plugins.qq-channel.caps")


def test_member_role_drives_group_reply_cap():
    caps = _caps()
    admin = caps.from_bot_state({"member_role": "admin"}, now=0.0)
    owner = caps.from_bot_state({"member_role": "owner"}, now=0.0)
    member = caps.from_bot_state({"member_role": "member"}, now=0.0)

    assert admin.can_manage and owner.can_manage
    assert not member.can_manage
    assert admin.reply_max("group") == 50 and owner.reply_max("group") == 50
    assert member.reply_max("group") == 5


def test_reply_window_is_60_minutes_both_kinds():
    caps = _caps()
    snap = caps.from_bot_state({"member_role": "member"}, now=0.0)
    assert snap.reply_window("group") == 3600
    assert snap.reply_window("dm") == 3600


def test_dm_limit_ignores_role():
    """单聊是 4 次：那条 50 次只适用于「用群的 msg_id 回私聊」，混用会把额度放大 12 倍"""
    caps = _caps()
    snap = caps.from_bot_state({"member_role": "owner"}, now=0.0)
    assert snap.reply_max("dm") == 4


def test_unknown_role_is_conservative():
    caps = _caps()
    snap = caps.from_bot_state({}, now=1.0)
    assert snap.source == "unknown"
    assert snap.member_role == caps.ROLE_UNKNOWN
    assert not snap.can_manage
    assert snap.reply_max("group") == 5


def test_recv_full_is_three_state():
    caps = _caps()
    assert caps.from_bot_state({"recv_msg_setting": "all"}, now=0.0).recv_full is True
    assert caps.from_bot_state({"recv_msg_setting": "only_mention"}, now=0.0).recv_full is False
    assert caps.from_bot_state({}, now=0.0).recv_full is None


def test_combine_takes_most_conservative():
    """两条通道并存时取最保守：说错了 AI 会拿它当事实去跟人对话"""
    caps = _caps()
    admin = caps.from_bot_state({"member_role": "admin"}, now=0.0)
    member = caps.from_bot_state({"member_role": "member"}, now=0.0)
    unknown = caps.unknown_caps(now=0.0)

    assert not caps.combine_caps([admin, member]).can_manage
    assert not caps.combine_caps([admin, unknown]).can_manage
    assert caps.combine_caps([admin, admin]).can_manage
    assert caps.combine_caps([]) is None


class _FakeClient:
    def __init__(self, role: str = "admin", fail: bool = False):
        self.role = role
        self.fail = fail
        self.calls = 0

    async def bot_state(self, group_openid: str) -> dict:
        self.calls += 1
        if self.fail:
            raise RuntimeError("11253 应用无接口访问权限")
        return {"member_role": self.role, "recv_msg_setting": "all"}


async def test_caps_are_cached_and_invalidated():
    import importlib

    plugin_mod = importlib.import_module("copree_plugins.qq-channel.plugin")
    inst = plugin_mod.QqChannelPlugin.__new__(plugin_mod.QqChannelPlugin)
    inst._caps = {}
    inst._client = _FakeClient(role="admin")

    snap = await inst._caps_of("GROUP-A")
    assert snap.can_manage
    assert inst._client.calls == 1, "第一次要探测"

    await inst._caps_of("GROUP-A")
    assert inst._client.calls == 1, "TTL 内命中缓存，不能再问一次"

    inst.invalidate_caps("GROUP-A")
    await inst._caps_of("GROUP-A")
    assert inst._client.calls == 2, "作废后要重新探"


async def test_probe_failure_is_cached_too():
    """没有权限时每条消息都去撞 11253 是白跑：失败也要缓存一小会儿"""
    import importlib

    plugin_mod = importlib.import_module("copree_plugins.qq-channel.plugin")
    inst = plugin_mod.QqChannelPlugin.__new__(plugin_mod.QqChannelPlugin)
    inst._caps = {}
    inst._client = _FakeClient(fail=True)

    snap = await inst._caps_of("GROUP-B")
    assert snap.source == "unknown" and not snap.can_manage
    await inst._caps_of("GROUP-B")
    assert inst._client.calls == 1, "失败结果在 CAPS_FAIL_TTL 内也要复用"


def test_proactive_daily_quota_window():
    """每群 24 小时 1000 条的滑动窗口：同群互斥、不同群隔离、过窗释放。"""
    import importlib

    common = importlib.import_module("copree_plugins.qq-channel.common")
    quota = common.SlidingWindowQuota(2, 60.0)
    assert quota.take("group-a", now=0.0)
    assert quota.take("group-a", now=30.0)
    assert not quota.take("group-a", now=59.0)
    assert quota.take("group-b", now=59.0), "不同群各自计数"
    assert quota.take("group-a", now=61.0), "窗口外的记录不再占额度"
    assert quota.count("group-a", now=61.0) == 2


def test_proactive_error_codes_are_classified():
    """主动消息被平台拒的两类错误码：40034105 无权限、40034100 频控。"""
    import importlib

    fmt = importlib.import_module("copree_plugins.qq-channel.format")
    denied = RuntimeError("发 QQ 消息失败（HTTP 400）：{'code': 40034105, 'message': '无权限'}")
    limited = RuntimeError("发 QQ 消息失败（HTTP 400）：{'code': 40034100, 'message': '频控'}")
    assert fmt._is_proactive_denied_error(denied)
    assert not fmt._is_proactive_denied_error(limited)
    assert fmt._is_proactive_rate_limit_error(limited)
    assert not fmt._is_proactive_rate_limit_error(denied)
