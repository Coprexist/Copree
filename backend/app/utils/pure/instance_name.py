"""通道实例命名 —— `agent-<agentId>` 的唯一解析处。

实例名是平台与通道插件之间的契约（见 services/plugin/channel.py）：
- 一个 AI 一条通道，同一插件下天然不冲突；
- 归属直接由 id 解析，不给 plugin_configs 加"归属人"列；
- **生命周期也靠它**：所有者被删除后要清掉哪些实例，判据就是这段前缀。

所以解析只能有一份实现。它原先在两处各写一遍——channel.py 的 agent_id_of 与
config.py 的 is_owner_scoped（startswith 猜前缀）——两处口径一旦分叉，"该清的没清、
不该清的删了"这种事故就只会在线上出现，不在测试里。纯函数放这里，两个模块共用。
"""
from __future__ import annotations

INSTANCE_PREFIX = "agent-"


def instance_of_agent(agent_id: int) -> str:
    """AI → 它的通道实例名。"""
    return INSTANCE_PREFIX + str(int(agent_id))


def agent_id_of(instance: str) -> int | None:
    """通道实例名 → AI id；不是这种形状就 None（管理员实例、空串都不算）。"""
    name = str(instance or "")
    if not name.startswith(INSTANCE_PREFIX):
        return None
    tail = name[len(INSTANCE_PREFIX):]
    return int(tail) if tail.isdigit() else None


def is_agent_instance(instance: str) -> bool:
    """这个实例是不是挂在某个 AI 名下（即"归用户管"的那种）。

    解析走 int()，所以 "agent-007" 与 "agent-7" 都指向 AI 7。清理时按解析结果判断，
    而不是按字符串相等——名字拼错补零的那条也该跟着所有者一起清掉，不该留在库里空转。
    """
    return agent_id_of(instance) is not None
