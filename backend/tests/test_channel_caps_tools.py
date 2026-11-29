"""通道能力 → 工具可见性、管理能力读数、能力变化通知

三层分开验，互不掺：

1. **纯逻辑（无库）**：声明了 requires 的工具在能力不满足时从名单里消失。这是
   「不给用户看见注定失败的入口」的唯一实现点；未知按没有处理。
2. **编排（有库）**：channel_caps 多通道取交集、读不到快照不算能力、站内群没有通道能力。
3. **通知（无库）**：能力得失生成【能力变化】账本条目；它不进 prefix，只靠 canonical 比较触发。
"""
import json
import shutil
import tempfile
from pathlib import Path

# 假插件目录：catalog.channel_plugin 只认 manifest 里的 channel 块（真插件会去连腾讯）
_MANIFEST = {
    "id": "qq-channel",
    "name": "QQ 通道",
    "category": "service",
    "version": "0.0.1",
    "default_enabled": True,
    "channel": {"kind": "qq", "label": "QQ", "pairing": True, "supports_group": True},
}


class _FakePluginDir:
    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="caps-tools-test-"))
        d = self.root / "qq-channel"
        d.mkdir(parents=True)
        (d / "plugin.json").write_text(json.dumps(_MANIFEST, ensure_ascii=False), encoding="utf-8")

    def __enter__(self):
        from app.services.plugin import catalog

        self._catalog = catalog
        self._old = (catalog.BUILTIN_PLUGIN_DIR, catalog.USER_PLUGIN_DIR)
        catalog.BUILTIN_PLUGIN_DIR = self.root
        catalog.USER_PLUGIN_DIR = self.root / "user"
        return self

    def __exit__(self, *exc):
        self._catalog.BUILTIN_PLUGIN_DIR, self._catalog.USER_PLUGIN_DIR = self._old
        shutil.rmtree(self.root, ignore_errors=True)
        return False


class _CapChannel:
    """顶替真插件实例：只回答「这个群我现在有什么能力」

    真实现里那份答案来自 bot_state 探测 + TTL 缓存（见 plugins/qq-channel/caps.py），
    这里直接给定，为的是把「平台怎么用能力」与「插件怎么探测」分开验。
    """

    def __init__(self, key: str, caps: dict | None) -> None:
        self.key = key
        self.name = "测试通道"
        self.caps = caps

    def capabilities_for_group(self, group_id: int) -> dict | None:
        return self.caps


async def _seed(db) -> int:
    """一个 AI + 一条通道插件声明；返回 agent_id"""
    from app.models.agent import Agent
    from app.models.plugin import Plugin
    from app.models.user import User
    from app.utils.auth import hash_password

    from db_reset import clear

    await clear(db, "external_identities", "plugin_configs", "plugin_service_states",
                "plugins", "agents", "users")
    owner = User(username="owner-caps", password_hash=hash_password("x" * 12),
                 email="caps@test.local", type="human")
    ai_user = User(username="小明", password_hash=hash_password("x" * 12),
                   email="ai-caps@test.local", type="ai")
    db.add_all([owner, ai_user])
    await db.flush()
    agent = Agent(owner_id=owner.id, user_id=ai_user.id, name="小明")
    db.add(agent)
    await db.flush()
    db.add(Plugin(id="qq-channel", name="QQ 通道", category="service", enabled=True, builtin=True))
    await db.commit()
    return int(agent.id)


# 落点直接写 PluginConfig 行，不走 config.set_config：那条路要求插件**已加载**才拿得到
# config_schema（见 services/plugin/config.py 的 get_schema），而这里要验的是平台编排，
# 不是插件声明的加载链路。
async def _land_on_group(db, instance: str, group_id: int) -> None:
    """把这条通道实例的落点设成某个群（幂等：同一用例里实例会被反复注册）"""
    from sqlalchemy import select

    from app.models.plugin import PluginConfig

    exists = (await db.execute(select(PluginConfig.id).where(
        PluginConfig.plugin_id == "qq-channel",
        PluginConfig.instance == instance,
        PluginConfig.key == "copree_group_id",
    ))).scalar_one_or_none()
    if exists is None:
        db.add(PluginConfig(plugin_id="qq-channel", instance=instance,
                            key="copree_group_id", value=str(group_id)))
        await db.flush()


async def _serve_live(db, agent_id: int, caps: dict | None,
                    instance_suffix: str = "", group_id: int = 7,
                    factory=_CapChannel):
    """把通道接到某个群、注册一个替身实例，并把替身交回来（_CapChannel 及子类）。

    返回 (registry key, 替身)。需要观察「平台到底让通道做了什么」的用例用这个；
    只验能力集合的用下面的 _serve。
    """
    from app.services.infrastructure.plugin_registry import PluginRegistry, registry_key
    from app.services.plugin import channel

    instance = channel.instance_of(agent_id) + instance_suffix
    await _land_on_group(db, instance, group_id)
    key = registry_key("qq-channel", instance)
    live = factory(key, caps)
    PluginRegistry.register(live)
    return key, live


async def _serve(db, agent_id: int, caps: dict | None,
                 instance_suffix: str = "", group_id: int = 7) -> str:
    """把通道接到某个群并注册一个替身实例；返回 registry key（调用方负责注销）"""
    key, _live = await _serve_live(db, agent_id, caps, instance_suffix, group_id)
    return key


# ── 1. 纯逻辑：能力闸门 ────────────────────────────────────────

async def test_tool_disappears_when_capability_missing():
    """未知能力时管理工具根本不出现；能力满足才出现；反查名单只认声明"""
    from app.services.plugin.channel import CAP_CHANNEL_MANAGE
    from app.tools.base import ToolPlugin, ToolRegistry

    class _ManageTool(ToolPlugin):
        name = "zz_caps_manage_tool"
        segment = "zz_caps_test"
        description = "测试用管理工具"
        requires = frozenset({CAP_CHANNEL_MANAGE})

    class _PlainTool(ToolPlugin):
        name = "zz_caps_plain_tool"
        segment = "zz_caps_test"
        description = "测试用普通工具"

    def names(**kwargs) -> set[str]:
        return {t["function"]["name"] for t in ToolRegistry.get_allowed_tools("active", **kwargs)}

    try:
        unknown = names()
        assert "zz_caps_plain_tool" in unknown, "没声明要求的工具不该被能力闸门误伤"
        assert "zz_caps_manage_tool" not in unknown, "能力未知时管理工具必须消失"

        granted = names(caps=frozenset({CAP_CHANNEL_MANAGE}))
        assert "zz_caps_manage_tool" in granted
        # 反查是全局的（真实工具也在里面），所以断言「包含」而不是「等于」
        assert "zz_caps_manage_tool" in ToolRegistry.names_requiring(CAP_CHANNEL_MANAGE)
        assert ToolRegistry.requires_of("zz_caps_plain_tool") == frozenset()
    finally:
        for name in ("zz_caps_manage_tool", "zz_caps_plain_tool"):
            ToolRegistry._plugins.pop(name, None)
        ToolRegistry._invalidate_cache()


# ── 2. 编排：能力集合怎么算 ─────────────────────────────────────

async def test_channel_caps_needs_a_positive_probe(migrated_db):
    """读不到快照不算能力；探测到不是管理员也不算；站内群根本没有通道能力"""
    from app.database import async_session
    from app.services.infrastructure.plugin_registry import PluginRegistry
    from app.services.plugin import channel
    from app.services.plugin.channel import CAP_CHANNEL_MANAGE

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)

            key = await _serve(db, agent_id, {"manage": True})
            try:
                assert await channel.channel_caps(db, 7) == frozenset({CAP_CHANNEL_MANAGE})
            finally:
                PluginRegistry.unregister(key)

            key = await _serve(db, agent_id, {"manage": False})
            try:
                assert await channel.channel_caps(db, 7) == frozenset()
            finally:
                PluginRegistry.unregister(key)

            key = await _serve(db, agent_id, None)      # 还没探测到 → 未知
            try:
                assert await channel.channel_caps(db, 7) == frozenset(), "未知不能算能力"
            finally:
                PluginRegistry.unregister(key)

            # 没接通道的群：连"通道能力"这个概念都不存在
            assert await channel.channel_caps(db, 999) == frozenset()


async def test_channel_caps_takes_the_intersection(migrated_db):
    """两��通道都做得到才算有：说错了 AI 会拿去承诺做不到的事"""
    from app.database import async_session
    from app.services.infrastructure.plugin_registry import PluginRegistry
    from app.services.plugin import catalog, channel
    from app.services.plugin.channel import CAP_CHANNEL_MANAGE

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)
            declared = catalog.channel_plugin("qq-channel")
            key_a = await _serve(db, agent_id, {"manage": True})
            key_b = await _serve(db, agent_id, {"manage": True}, instance_suffix="-b")
            try:
                instance_a = channel.instance_of(agent_id)
                instance_b = instance_a + "-b"
                served = [("qq-channel", instance_a, declared), ("qq-channel", instance_b, declared)]
                assert await channel.channel_caps(db, 7, served=served) == frozenset({CAP_CHANNEL_MANAGE})

                # 其中一条说不 → 整体不成立
                PluginRegistry.unregister(key_b)
                PluginRegistry.register(_CapChannel(key_b, {"manage": False}))
                assert await channel.channel_caps(db, 7, served=served) == frozenset()
            finally:
                PluginRegistry.unregister(key_a)
                PluginRegistry.unregister(key_b)


async def test_environment_snapshot_carries_caps_for_comparison(migrated_db):
    """能力进快照只为比较：它必须出现在键里，但不能被渲染进环境句"""
    from app.database import async_session
    from app.services.infrastructure.plugin_registry import PluginRegistry
    from app.services.plugin import channel, environment
    from app.utils.pure.plugin_env import ENV_CAPS_KEY, render_environment

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)
            key = await _serve(db, agent_id, {"manage": True})
            try:
                snap = await environment.environment_snapshot(db, 7)
                assert snap is not None
                assert snap.get(ENV_CAPS_KEY) == "manage"
                assert "manage" not in render_environment(snap), "能力不许渲染进环境句"
            finally:
                PluginRegistry.unregister(key)


# ── 3. 通知：能力得失怎么说 ────────────────────────────────────

async def test_caps_change_produces_a_notice():
    """能力得失落一条【能力变化】，并说清哪些工具随之可用"""
    from app.services.plugin import environment
    from app.utils.pure.plugin_env import ENV_CAPS_KEY

    gained = environment._change_text({}, {ENV_CAPS_KEY: "manage"})
    assert "【能力变化】" in gained and "获得了通道管理权限" in gained, gained

    lost = environment._change_text({ENV_CAPS_KEY: "manage"}, {ENV_CAPS_KEY: ""})
    assert "失去了通道管理权限" in lost, lost
    assert "2 分钟内" in lost, "失去权限后要保留「自己的消息仍可撤回」这条事实"

    # 能力没变就不该冒出通知
    same = environment._change_text({ENV_CAPS_KEY: "manage"}, {ENV_CAPS_KEY: "manage"})
    assert "【能力变化】" not in same

# ── 4. 成员身份标签 ────────────────────────────────────────────

async def test_member_badges_are_two_orthogonal_dimensions():
    """站内角色全员可判；通道管理身份只落在 AI 成员身上（人类拿不到别人的 QQ 角色）"""
    from app.services.member_badges import (
        BADGE_CHANNEL_ADMIN,
        BADGE_GROUP_ADMIN,
        BADGE_GROUP_OWNER,
        member_badges,
    )

    def kinds(**kwargs) -> list[str]:
        return [b["kind"] for b in member_badges(**kwargs)]

    assert kinds(role="owner", member_type="human") == [BADGE_GROUP_OWNER]
    assert kinds(role="admin", member_type="ai") == [BADGE_GROUP_ADMIN]
    assert kinds(role="member", member_type="human") == []
    # 两个维度同时成立：顺序稳定（站内角色在前）
    assert kinds(role="admin", member_type="ai", channel_manage=True) == [
        BADGE_GROUP_ADMIN, BADGE_CHANNEL_ADMIN]
    # 人类成员即便传了 channel_manage 也不标：那枚标签是通道的属性，通道属于 AI
    assert kinds(role="admin", member_type="human", channel_manage=True) == [BADGE_GROUP_ADMIN]


async def test_list_members_carries_badges(migrated_db):
    """成员列表把标签一并给出，前端只渲染不判断"""
    from app.chat import gm
    from app.database import async_session
    from app.models.agent import Agent
    from app.routers.groups import list_members
    from app.services.infrastructure.plugin_registry import PluginRegistry
    from app.services.member_badges import (
        BADGE_CHANNEL_ADMIN,
        BADGE_GROUP_ADMIN,
        BADGE_GROUP_OWNER,
    )

    def by_type(rows: list[dict]) -> dict[str, list[str]]:
        return {r["type"]: [b["kind"] for b in r["badges"]] for r in rows}

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)
            agent = await db.get(Agent, agent_id)
            group = await gm.create_group(
                db, name="标签测试群", owner_type="human", owner_id=int(agent.owner_id))
            await gm.add_member(db, group.id, "ai", agent_id, "admin")

            rows = by_type(await list_members(group_id=group.id, current_user={}, db=db))
            assert rows["human"] == [BADGE_GROUP_OWNER]
            assert rows["ai"] == [BADGE_GROUP_ADMIN], "还没接通道，不该冒出通道标签"

            key = await _serve(db, agent_id, {"manage": True}, group_id=group.id)
            try:
                rows = by_type(await list_members(group_id=group.id, current_user={}, db=db))
                assert rows["ai"] == [BADGE_GROUP_ADMIN, BADGE_CHANNEL_ADMIN]
                assert rows["human"] == [BADGE_GROUP_OWNER], "人类成员永远拿不到通道标签"
            finally:
                PluginRegistry.unregister(key)

# ── 5. 移出成员：通道在先、站内后 ──────────────────────────────

class _RemovingChannel(_CapChannel):
    """顶替真插件：记录「通道侧被要求移除谁」（真实现是 POST batch_remove_members）"""

    def __init__(self, key: str, caps: dict | None) -> None:
        super().__init__(key, caps)
        self.removed: list[tuple[int, str]] = []

    async def remove_member(self, group_id: int, member_openid: str) -> bool:
        self.removed.append((group_id, member_openid))
        return True


async def _group_with_victim(db, agent_id: int, *, ai_role: str = "admin"):
    """一个群：群主是人类、AI 是指定角色、另有一个待移除的人类成员"""
    from app.chat import gm
    from app.models.agent import Agent
    from app.models.user import User
    from app.utils.auth import hash_password

    agent = await db.get(Agent, agent_id)
    group = await gm.create_group(db, name="移除测试群", owner_type="human",
                                  owner_id=int(agent.owner_id))
    await gm.add_member(db, group.id, "ai", agent_id, ai_role)
    victim = User(username="victim", password_hash=hash_password("x" * 12),
                  email="victim@test.local", type="human")
    db.add(victim)
    await db.flush()
    await gm.add_member(db, group.id, "human", int(victim.id), "member")
    return group, agent, victim


async def _link_channel_identity(db, agent_id: int, member_id: int,
                                 origin: str = "openid-victim") -> None:
    """给成员挂上通道身份：这是「删人要先走通道」的唯一判据"""
    from app.models.external import ExternalIdentity
    from app.services.plugin import channel

    db.add(ExternalIdentity(kind="qq", owner_scope=channel.instance_of(agent_id),
                            origin=origin, user_id=int(member_id)))
    await db.flush()


async def test_remove_member_goes_channel_first(migrated_db):
    """有通道身份且通道能管：先在通道移除，成功后才删站内"""
    from app.chat import gm
    from app.database import async_session
    from app.services.infrastructure.plugin_registry import PluginRegistry

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)
            group, agent, victim = await _group_with_victim(db, agent_id)
            key, live = await _serve_live(db, agent_id, {"manage": True},
                                          group_id=group.id, factory=_RemovingChannel)
            try:
                await _link_channel_identity(db, agent_id, victim.id)
                await gm.remove_member(
                    db, group.id, operator_id=int(agent.user_id),
                    target_type="human", target_id=int(victim.id), operator_type="ai")
                assert live.removed == [(group.id, "openid-victim")], "没走通道就先删了站内"
                assert await gm._get_member(db, group.id, "human", int(victim.id)) is None
            finally:
                PluginRegistry.unregister(key)


async def test_remove_member_refuses_before_touching_site(migrated_db):
    """通道侧没权限：整体失败、通道不发请求、站内一动不动"""
    import pytest

    from app.chat import gm
    from app.database import async_session
    from app.services.infrastructure.plugin_registry import PluginRegistry

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)
            group, agent, victim = await _group_with_victim(db, agent_id)
            key, live = await _serve_live(db, agent_id, {"manage": False},
                                          group_id=group.id, factory=_RemovingChannel)
            try:
                await _link_channel_identity(db, agent_id, victim.id)
                with pytest.raises(ValueError, match="管理权限"):
                    await gm.remove_member(
                        db, group.id, operator_id=int(agent.user_id),
                        target_type="human", target_id=int(victim.id), operator_type="ai")
                assert live.removed == [], "没权限还在通道侧发了请求"
                assert await gm._get_member(db, group.id, "human", int(victim.id)) is not None, \
                    "通道拒绝了却把站内删了——两边会永久不一致"
            finally:
                PluginRegistry.unregister(key)


async def test_remove_member_of_site_only_member_skips_channel(migrated_db):
    """没有通道身份的成员：不碰通道，直接删站内"""
    from app.chat import gm
    from app.database import async_session
    from app.services.infrastructure.plugin_registry import PluginRegistry

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)
            group, agent, victim = await _group_with_victim(db, agent_id)
            key, live = await _serve_live(db, agent_id, {"manage": True},
                                          group_id=group.id, factory=_RemovingChannel)
            try:
                await gm.remove_member(
                    db, group.id, operator_id=int(agent.user_id),
                    target_type="human", target_id=int(victim.id), operator_type="ai")
                assert live.removed == [], "站内成员不该被送去通道移除"
                assert await gm._get_member(db, group.id, "human", int(victim.id)) is None
            finally:
                PluginRegistry.unregister(key)


async def test_remove_member_still_needs_site_role(migrated_db):
    """通道侧能管不等于站内有权：AI 不是站内管理员时照样拒绝"""
    import pytest

    from app.chat import gm
    from app.database import async_session
    from app.services.infrastructure.plugin_registry import PluginRegistry

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)
            group, agent, victim = await _group_with_victim(db, agent_id, ai_role="member")
            key, live = await _serve_live(db, agent_id, {"manage": True},
                                          group_id=group.id, factory=_RemovingChannel)
            try:
                await _link_channel_identity(db, agent_id, victim.id)
                with pytest.raises(ValueError, match="仅群主或管理员"):
                    await gm.remove_member(
                        db, group.id, operator_id=int(agent.user_id),
                        target_type="human", target_id=int(victim.id), operator_type="ai")
                assert live.removed == []
            finally:
                PluginRegistry.unregister(key)

async def test_first_turn_announces_existing_capability(migrated_db):
    """进群时就已经是管理员：基线也要告知一次，否则 AI 永远不知道自己能管"""
    from app.database import async_session
    from app.services.infrastructure.plugin_registry import PluginRegistry
    from app.services.plugin import environment

    with _FakePluginDir():
        async with async_session() as db:
            agent_id = await _seed(db)
            group, agent, _victim = await _group_with_victim(db, agent_id)
            key = await _serve(db, agent_id, {"manage": True}, group_id=group.id)
            try:
                _locked, notice = await environment.environment_turn(db, agent, group.id)
                assert notice is not None, "首见基线也要告诉它「你现在能管」"
                assert "获得了通道管理权限" in notice["content"], notice
                # 工具名按声明反查：P4 加了 remove_group_member，通知里就该出现它
                assert "remove_group_member" in notice["content"], notice

                # 「不重复投」由 _change_text 的等值判定保证（见上面那条纯函数用例）：
                # 这里不验第二轮，因为写回基线要求 agent 当前帧就是这段会话，而帧的生命周期
                # 由调用方负责——在测试里伪造帧只会把用例绑到状态栈的内部结构上。
            finally:
                PluginRegistry.unregister(key)
