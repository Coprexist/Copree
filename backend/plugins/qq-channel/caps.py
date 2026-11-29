"""通道能力快照 —— 一次探测，四类派生

QQ 侧的「我们在这个群能做什么」是一组**会变、但变化不通知**的事实：机器人是不是管理员、
能不能主动推、是不是收全量。官方事件只有 7 个，**没有「被设为管理员」这一条**；
群成员列表/成员信息又是内邀白名单（11253）。所以唯一可行的模型是：

    主动探测一次（GET /v2/groups/{openid}/bot_state）
      → 存进这里的快照（带 TTL）
      → 四类派生都从它算：能不能管理、能回几句、成员 badge、删人放行

为什么单开一个文件：这些推导必须**只有一份**。散在 outbound / inbound / 平台层各写一遍
的结果，就是「群里显示能管理、实际发请求 40103012」这种自相矛盾。
"""
from __future__ import annotations

from dataclasses import dataclass

# 官方 bot_state.member_role 的取值
ROLE_OWNER = "owner"
ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"
ROLE_UNKNOWN = "unknown"

# 官方被动回复规则（changelog 20261117）：
#   有效期 5 分钟 → 60 分钟（无附加条件）
#   次数 5 → 50，条件是「机器人开发者（机器人账号的管理员）为群主或管理员」
GROUP_REPLY_WINDOW = 3600          # 秒；无条件放宽
GROUP_REPLY_MAX = 5                # 普通成员的上限（官方下限）
GROUP_REPLY_MAX_ADMIN = 50         # 群主/管理员身份时的上限
# 单聊会话自己的上限是 60 分钟 / 4 次（实测），与上面那条「用群的 msg_id 回私聊」是两件事，
# 不能跟着放宽：混用会把私聊额度放大 12 倍，直接撞平台频控。
DM_REPLY_WINDOW = 3600
DM_REPLY_MAX = 4

# 快照 TTL：探测一次管 10 分钟。事件能作废（见 invalidate_reasons），所以不必太短；
# 太长会让「群主刚给了管理员、机器人还不知道」持续太久。
CAPS_TTL = 600.0
# 探测失败也缓存一小会儿：bot_state 若没有权限（11253），每条消息都撞一次是白跑。
CAPS_FAIL_TTL = 120.0
# 记住多少个群的能力：按「这个机器人进过几个群」增长，50 够用（与 GROUP_FACTS_MAX 同级）
CAPS_MAX = 50

# 会让快照作废的事件。官方只在这些变化上会推东西给我们：
#   GROUP_MSG_RECEIVE / GROUP_MSG_REJECT —— 群管理员在机器人资料页开/关通知
#   GROUP_ADD_ROBOT / GROUP_DEL_ROBOT   —— 机器人进出群，身份一切从头算
INVALIDATE_EVENTS = frozenset({
    "GROUP_MSG_RECEIVE", "GROUP_MSG_REJECT", "GROUP_ADD_ROBOT", "GROUP_DEL_ROBOT",
})


@dataclass(frozen=True)
class ChannelCaps:
    """某个 QQ 群里的能力快照；**只由探测结果构造**，不要手工拼。"""

    member_role: str = ROLE_UNKNOWN
    allow_proactive_msg: bool | None = None
    recv_msg_setting: str | None = None
    observed_at: float = 0.0
    source: str = "unknown"          # probe（探测成功）| unknown（没探到）

    # ── 派生 ──────────────────────────────────────────
    @property
    def can_manage(self) -> bool:
        """能不能在这个群做管理动作（撤回别人的消息、删人、禁言、入群审批）"""
        return self.member_role in (ROLE_OWNER, ROLE_ADMIN)

    @property
    def recv_full(self) -> bool | None:
        """是不是收群内全部消息；不知道就 None——不猜，猜错了 AI 会当事实用"""
        if self.recv_msg_setting is None:
            return None
        return self.recv_msg_setting == "all"

    def reply_window(self, kind: str) -> int:
        return GROUP_REPLY_WINDOW if kind == "group" else DM_REPLY_WINDOW

    def reply_max(self, kind: str) -> int:
        """一条消息最多能回几次

        群聊按身份分档（官方条件式放宽）；单聊恒定 4，不受群身份影响——那里没有管理员概念。
        探测失败（source=unknown）按普通成员算：宁可少发一句，别撞平台拒绝。
        """
        if kind != "group":
            return DM_REPLY_MAX
        return GROUP_REPLY_MAX_ADMIN if self.can_manage else GROUP_REPLY_MAX

    def describe(self) -> str:
        """给日志与界面看的一句话（不要进 AI 上下文：那是 channel_rules 的活）"""
        if self.source != "probe":
            return "未知（未探测到）"
        role = {ROLE_OWNER: "群主", ROLE_ADMIN: "管理员", ROLE_MEMBER: "普通成员"}.get(
            self.member_role, self.member_role)
        return f"{role}，每条消息最多回 {self.reply_max('group')} 次"


def from_bot_state(payload: dict | None, *, now: float) -> ChannelCaps:
    """把 bot_state 的原始响应折成快照。字段缺失一律当未知，不补默认值。"""
    data = payload or {}
    role = str(data.get("member_role") or "").strip().lower()
    if role not in (ROLE_OWNER, ROLE_ADMIN, ROLE_MEMBER):
        role = ROLE_UNKNOWN
    setting = data.get("recv_msg_setting")
    proactive = data.get("allow_proactive_msg")
    return ChannelCaps(
        member_role=role,
        allow_proactive_msg=bool(proactive) if proactive is not None else None,
        recv_msg_setting=str(setting) if setting else None,
        observed_at=now,
        source="probe" if role != ROLE_UNKNOWN else "unknown",
    )


def unknown_caps(*, now: float) -> ChannelCaps:
    """探测失败时的快照：能力一律按最小算，但**记住探过**（避免每条消息都重撞）"""
    return ChannelCaps(observed_at=now, source="unknown")


def combine_caps(items: list[ChannelCaps]) -> ChannelCaps | None:
    """多通道合并：取最保守的那一份

    同一个群可能同时接两条机器人通道。说错了 AI 会拿它当事实去跟人对话，
    所以任一条说不能管理，就当不能管理；任一环不知道，也按不知道传播。
    """
    if not items:
        return None
    if len(items) == 1:
        return items[0]
    probe = [c for c in items if c.source == "probe"]
    if len(probe) != len(items):
        # 有一条没探到：能管理的结论不成立，但保留已知的那份数值供参考
        base = probe[0] if probe else items[0]
        return ChannelCaps(
            member_role=ROLE_UNKNOWN,
            allow_proactive_msg=base.allow_proactive_msg,
            recv_msg_setting=base.recv_msg_setting if all(
                c.recv_msg_setting == base.recv_msg_setting for c in items) else None,
            observed_at=max(c.observed_at for c in items),
            source="unknown",
        )
    roles = {c.member_role for c in probe}
    setting = probe[0].recv_msg_setting
    return ChannelCaps(
        member_role=next(iter(roles)) if len(roles) == 1 else ROLE_MEMBER,
        allow_proactive_msg=all(c.allow_proactive_msg for c in probe),
        recv_msg_setting=setting if all(c.recv_msg_setting == setting for c in probe) else None,
        observed_at=max(c.observed_at for c in probe),
        source="probe",
    )
