"""外驻眼里的「我是谁」：读得到什么、改得了什么。

两条约束主导这个模块：

1. **展示字段 + 人设，别的都不出。** 人设（`current_system_prompt`）随默认分组给：
   宿主不给它，里面的模型就不知道自己是谁。模型名、API Key、权限位仍然一概不出这个门——
   那是隔离面，人设不是（人设是"这只 AI 自己的人格"）。
2. **写只有一条路。** 改名 / 改状态不在这里自己 setattr，而是转交
   `agent_service.update_agent_config`（`operator_id = agent.id`，走它内部的「AI 自修改」
   分支）。名字与 `users.username` 必须同步改、`is_ai_editable` 必须生效、联邦要对账，
   这三条不变量在那一处已经写好了；复制一遍就是复制一份将来的分歧。

字段按**分组**选（`?fields=identity,avatar,groups,endpoint`）而不是逐个字段：外驻要的
是「一屏能显示的整套」，逐字段选择只会让两边版本各自漂。
"""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.agent import Agent
from app.services.agent_endpoint.service import scope_groups

logger = logging.getLogger(__name__)

# 可独立索取的组；「全量获取」是常态，裁剪是优化。
# persona 在默认集合里（2026-12-13 定）：宿主拿不到人设，模型就只能从名字和群名猜
# 自己是谁；它和其余几组一样，只在这条外驻令牌背后可见——能读这个接口，就能看这只
# AI 的人设，这是"给它自己的资料"，不是对外展示。
GROUPS: tuple[str, ...] = ("identity", "avatar", "groups", "endpoint", "persona")

# 外驻能改的字段。**不含 avatar_url**：头像只能经上传通道落成一个真实文件，
# 允许协议侧直接写 URL 等于给它一个「指向任意地址」的口子（javascript: / 外站追踪像素）。
WRITABLE: frozenset[str] = frozenset({"name", "status_text", "status_color", "bio"})


class ProfileFieldError(ValueError):
    """fields 里出现了不认识的分组，或要改的字段不在白名单里。"""


def parse_fields(raw: str | None) -> tuple[str, ...]:
    """`?fields=identity,groups` → 分组元组。空值 / all 都当全量。"""
    if not raw or not raw.strip():
        return GROUPS
    wanted: list[str] = []
    for part in raw.split(","):
        name = part.strip().lower()
        if not name:
            continue
        if name == "all":
            return GROUPS
        if name not in GROUPS:
            raise ProfileFieldError(
                f"不认识的分组：{name}。可选：{'、'.join(GROUPS)}（或 all 取全部）。")
        if name not in wanted:
            wanted.append(name)
    return tuple(wanted) or GROUPS


def avatar_ref(agent: Agent) -> dict:
    """头像的引用（不读字节）：URL、缩略图 URL、以及一个「变了就换」的指纹。"""
    url = agent.avatar_url or None
    # 文件名里带一次性 uuid，换头像必换 URL，所以 URL 本身就是版本号
    etag = hashlib.sha1((url or "").encode("utf-8")).hexdigest()[:16]
    return {
        "url": url,
        "thumb_url": f"{url}?thumb=1" if url else None,
        "etag": etag,
    }


# 「我是谁」的全部可变字段：名字、简介、状态、头像、人设。
# 事件流也用它算版本——前端改完人设，外驻不必等下一次资料轮询。
PROFILE_FIELDS: tuple[str, ...] = (
    "name", "bio", "status_text", "status_color", "avatar_url", "current_system_prompt",
)


def profile_etag(agent: Agent) -> str:
    """整份资料的版本号：任一字段变了它就变。

    外驻拿它做「要不要重新拉资料」的判断——比轮询省，也比"改完立刻推一条事件"轻：
    版本挂在每条事件上，有事件时顺带就知道自己过时了。
    """
    raw = "\x00".join(str(getattr(agent, field, None) or "") for field in PROFILE_FIELDS)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def avatar_path(agent: Agent) -> Path | None:
    """头像文件在磁盘上的位置；没有头像或文件已丢就是 None。

    文件名只取最后一段并校验没有路径分隔符：这个值来自库里的 avatar_url，而库里的值
    是我们自己写的 —— 但这层防御不该省，它挡住的是「将来某处写进一个带 ../ 的值」。
    """
    if not agent.avatar_url:
        return None
    name = agent.avatar_url.rsplit("/", 1)[-1]
    if not name or name != os.path.basename(name) or name in (".", ".."):
        return None
    path = Path(settings.avatars_dir) / name
    return path if path.is_file() else None


async def _agent_of(db: AsyncSession, endpoint) -> Agent:
    agent = await db.get(Agent, endpoint.agent_id)
    if agent is None:
        raise LookupError("这个外驻关联的 AI 已不存在")
    return agent


async def view(db: AsyncSession, endpoint, fields: tuple[str, ...] = GROUPS) -> dict:
    """按分组组装这个外驻的资料视图。"""
    agent = await _agent_of(db, endpoint)
    # 整份资料的版本号。事件流的批次字段用同一个名字（profile_etag）与同一个函数，
    # 宿主据此判断手里那份是否过时：前端改完人设，下一条事件就能发现。
    out: dict = {"profile_etag": profile_etag(agent)}
    for field in fields:
        if field == "identity":
            out["identity"] = {
                "id": agent.id,
                "user_id": agent.user_id,
                "name": agent.name,
                "bio": agent.bio,
                "status_text": agent.status_text,
                "status_color": agent.status_color,
                "state": agent.state or "active",
                "ai_type": agent.ai_type,
            }
        elif field == "avatar":
            out["avatar"] = avatar_ref(agent)
        elif field == "groups":
            out["groups"] = await scope_groups(db, agent)
        elif field == "persona":
            out["persona"] = {
                # 现役人设原文：宿主拿它当"我是谁"注入，不拿它当展示文案
                "system_prompt": agent.current_system_prompt or "",
                "etag": hashlib.sha1(
                    (agent.current_system_prompt or "").encode("utf-8")
                ).hexdigest()[:16],
            }
        elif field == "endpoint":
            out["endpoint"] = {
                "id": endpoint.id,
                "name": endpoint.name,
                "tool_scope": endpoint.tool_scope,
                "scope_group_id": endpoint.scope_group_id,
            }
    return out


async def update(
    db: AsyncSession, endpoint, changes: dict, *, ip_address: str | None = None,
) -> dict:
    """改这个 AI 的展示字段，返回改动后的资料视图。

    权限不在这里判：`update_agent_config` 拿 operator_id == agent.id 认出「AI 在改自己」，
    因此受 `is_ai_editable` 开关约束 —— 用户想让外驻不能改自己，关那个开关就够了，
    不需要协议侧再发明一个权限位。
    """
    # 显式传 null 与没传等价：请求体里多一个 null 不该被算成「改成了空」
    changes = {key: value for key, value in changes.items() if value is not None}
    unknown = set(changes) - WRITABLE
    if unknown:
        raise ProfileFieldError(
            f"这些字段不能由外驻修改：{'、'.join(sorted(unknown))}。"
            f"可改：{'、'.join(sorted(WRITABLE))}。头像请走上传通道。")
    if not changes:
        raise ValueError("没有要改的字段")

    agent = await _agent_of(db, endpoint)
    before = {key: getattr(agent, key, None) for key in changes}

    from app.services.agent.agent_service import update_agent_config

    # operator_id 用 agent.id 而不是 user_id：那一处用 `operator_id == agent_id` 认「自修改」，
    # 而外驻令牌代表的就是这只 AI 本身（两套 id 的区别见 models/agent.py 模块注释）
    agent = await update_agent_config(
        db, agent_id=agent.id, operator_id=agent.id,
        updates=changes, is_admin=False,
    )
    after = {key: getattr(agent, key, None) for key in changes}

    await _audit(db, endpoint, agent, before, after, ip_address)
    return await view(db, endpoint)


async def _audit(db, endpoint, agent: Agent, before: dict, after: dict,
                 ip_address: str | None) -> None:
    """记一条审计：外驻改的是「这个 AI 自己」，但动手的是运行时，事后要能分辨。

    审计写失败不回滚资料变更：改已经生效了，把一次成功操作报成失败更难查。
    """
    try:
        from app.repositories.audit_repo import SQLAlchemyAuditRepository
        from app.services.audit_service import create_audit_log

        await create_audit_log(
            SQLAlchemyAuditRepository(db), log_type="agent_profile_update",
            operator_type="ai", operator_id=agent.id,
            target_type="agent", target_id=agent.id,
            old_value=before, new_value=after,
            details={"source": "agent_endpoint", "endpoint_id": endpoint.id},
            ip_address=ip_address,
        )
    except Exception as exc:
        logger.warning("外驻改资料写审计失败 agent=%s: %s", agent.id, exc)
