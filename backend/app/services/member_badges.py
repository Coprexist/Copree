"""群成员身份标签的唯一派生。

两个**正交**维度，不是一个枚举：

- 站内角色（group_members.role）：库里的事实，全员可判；
- 通道身份（QQ 侧是不是群主/管理员）：只有**服务这个群的通道所服务的 AI** 拿得到。
  群成员列表/成员信息是内邀白名单（11253），别人的 QQ 身份不可知——所以这枚标签
  只标在那几个 AI 成员身上，其余成员永远拿不到。

前端只做 kind → 文案/颜色的映射，任何地方都不许再写 role === 'owner' 这种判断；
散着写的后果是「这页标了群主、那页没标」。
"""
from __future__ import annotations

# 标签种类：前端按它查文案（i18n 三语要同步），新增一种就加一行
BADGE_GROUP_OWNER = "group_owner"
BADGE_GROUP_ADMIN = "group_admin"
BADGE_CHANNEL_ADMIN = "channel_admin"

# 全部合法种类（测试与前端映射的对账基准）
BADGE_KINDS: frozenset[str] = frozenset({BADGE_GROUP_OWNER, BADGE_GROUP_ADMIN, BADGE_CHANNEL_ADMIN})


def member_badges(
    *, role: str | None, member_type: str, channel_manage: bool = False,
) -> list[dict[str, str]]:
    """一个成员的标签列表（有序：站内角色在前，通道身份在后）。

    channel_manage 只对 AI 成员有意义：「这条通道在那边是群主/管理员」是通道的属性，
    而通道属于某个 AI，不属于人类成员——人类成员即便在 QQ 群里是管理员，我们也拿不到，
    所以这里不猜。
    """
    badges: list[dict[str, str]] = []
    if role == "owner":
        badges.append({"kind": BADGE_GROUP_OWNER})
    elif role == "admin":
        badges.append({"kind": BADGE_GROUP_ADMIN})
    if member_type == "ai" and channel_manage:
        badges.append({"kind": BADGE_CHANNEL_ADMIN})
    return badges
