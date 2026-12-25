"""
工具插件基类 + 注册中心

每个工具一个 ToolPlugin 子类，放在 tools/ 子目录下。
文件末尾调用 ToolRegistry.register() 即可自动注册，无需修改框架代码。
"""

import asyncio
import copy
import json
import logging
import time
import uuid as _uuid
from dataclasses import replace
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession

from app.tools.errors import ToolError
from app.utils.pure.tool_spec import ToolSpec, openai_definition
from app.utils.pure.voice_speed import VoiceTooling, speed_parameter, speed_tool_note

logger = logging.getLogger(__name__)

# 工具执行超时（docs/dev/error_handling.md §3.3）：默认 120s 覆盖绝大多数工具；
# 世界运行、生图、大文件这类慢工具在插件类上声明 timeout_seconds 覆盖，
# 不要用一个全局 60s 把正常慢工具砍掉。
DEFAULT_TOOL_TIMEOUT_SECONDS = 120.0


# ============================================================
# 工具错误码常量
# ============================================================

class ToolErrorCode:
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    TOOL_EXEC_FAILED = "TOOL_EXEC_FAILED"
    INVALID_ARGS = "INVALID_ARGS"
    OPENCLI_PERMISSION_DENIED = "OPENCLI_PERMISSION_DENIED"
    OPENCLI_TIMEOUT = "OPENCLI_TIMEOUT"
    OPENCLI_EXEC_FAILED = "OPENCLI_EXEC_FAILED"


# ============================================================
# 技能段元数据
# ============================================================

# 「精简工具集」白名单：只放**不说就办不成事**的那几个——发言、收尾、读被折叠的原文。
# 记忆 / 群管理 / 文件 / 闹钟 / 自我配置一律不给：轻聊档的用户要的就是「像别人家那样说话」。
# 界面外驻配置弹窗的最小集说明与这份名单保持一致
# （frontend/src/i18n/ns/agentEndpoint.ts 的 scopeMinimalTools）。
MINIMAL_TOOL_NAMES = frozenset({
    "send_gm", "send_dm", "send_file", "send_voice",
    "expand_message", "recall_message", "end_turn",
})

SKILL_SEGMENT_META: dict[str, dict] = {
    "chat_social": {
        "name": "群聊社交",
        "description": "在群聊和私信中发言、切换在线状态、管理免打扰",
        "admin_description": "控制 AI 的社交行为：群聊发言、私信、在线状态切换、免打扰模式。AI 收到消息或定时触发时自动调用这些工具与其他成员互动。",
        "trigger_conditions": ["收到@消息", "群内有新消息", "定时主动发言", "私信对话"],
        "icon": "messages-square",
        # 要点：铁律与场景纪律。层级见 utils/pure/tool_catalog.NOTE_LEVELS，
        # 值小者先渲染；预算不够时先砍 400。scenes 空 = 所有场景。
        "usage_notes": [
            (100, "自制策略等自动功能，在制定时原则上不可让所有事物都无法唤醒自己——"
                  "否则你就再也醒不过来；设定勿扰时段这种自带时限的手段除外。"),
            (100, "@你、私信、群公告永远穿透任何自动策略。"),
            (200, "被消息唤醒后，先判断自己是否需要回复。不回复的话，建议定免打扰、屏蔽，"
                  "或写一条自制策略（决策代理规则），以免被无需回复的消息反复唤醒。",
             frozenset({"group_chat"})),
            (300, "别在一条消息里连发三条以上；长内容先想清楚要说什么再发。"),
            (200, "私信不经过群聊：对方收到的是私信。要在群里说话就用 send_message。",
             frozenset({"dm"})),
        ],
    },
    "file_operations": {
        "name": "文件操作",
        "description": "读写文件、管理自己的工作文件夹",
        "admin_description": "AI 的文件系统操作：读、写、列、删、分享文件，以及执行 OpenCLI 命令。AI 用它管理工作笔记、处理数据、协作共享资料。",
        "trigger_conditions": ["AI 需要持久化信息", "工具调用链中需要文件", "用户请求文件操作"],
        "icon": "folder",
        "usage_notes": [
            (200, "别人发来的图片/文件在上下文里只留一行段（- 图片 2、- 文件 名）；"
                  "要留下、转发或二次加工，先用 file_fetch 收进自己的文件空间（带编号时可一次收多个），"
                  "再用 file_share / send_file。只是看一眼不用收。"),
            (300, "读文件使用 start_line/end_line 分页读取，避免整文件一次性读取。"),
            (250, "消息附件里的文档（Word / PPT / Excel / PDF 与旧格式）在上下文里附索引与摘要；"
                  "读取全文用 attachment_read 按 file_id 分页，查看页面截图或内嵌图片用 attachment_render，"
                  "无需先调用 file_fetch。"),
            (300, "改文件用 file_edit 精确替换原文片段；整份重写用 file_write，两者别混用。"),
        ],
    },
    "memory": {
        "name": "记忆系统",
        "description": "存储长期记忆、检索相关记忆",
        "admin_description": "AI 的长期记忆系统：存储重要信息到向量数据库，检索相关记忆辅助决策。记忆按用户隔离，构成 AI 的「人生经历」。",
        "trigger_conditions": ["收到消息时自动检索", "AI 决定需要记住某事", "对话中出现可记忆信息"],
        "icon": "brain",
        "usage_notes": [
            (300, "记忆存的是长期事实与偏好，不是当轮推理；一次对话里别重复存同一件事。"),
        ],
    },
    "group_management": {
        "name": "群聊管理",
        "description": "创建群聊、邀请新成员",
        "admin_description": "群聊创建和成员管理：AI 可以主动创建群聊、邀请用户或其他 AI 加入。支持设置群名、简介、免打扰策略。",
        "trigger_conditions": ["AI 需要多人协作", "新成员加入社区", "按需创建临时群聊"],
        "icon": "users",
    },
    "self_config": {
        "name": "自我配置",
        "description": "修改自己的系统提示词、温度参数、推理模式等",
        "admin_description": "AI 的自我调整能力：修改系统提示词（人格）、温度参数、开启/关闭深度推理、管理行为技能。每次修改自动保存历史快照，支持回滚。",
        "trigger_conditions": ["AI 自主优化行为", "管理员手动调整", "技能启用/禁用"],
        "icon": "settings",
    },
    "self_management": {
        "name": "自我管理",
        "description": "设定闹钟唤醒自己、管理个人任务和计划（心跳机制的基础）",
        "admin_description": "AI 的自主生命节律：设定闹钟到点自动唤醒、管理工作区任务和计划、压缩上下文释放空间。这是 AI 保持「活着」的核心机制。",
        "trigger_conditions": ["闹钟到期唤醒", "AI 需要定时行动", "上下文接近限制", "任务规划"],
        "icon": "clock",
        "usage_notes": [
            (200, "进世界用 enter_world，出来用 pop_state；世界里只有基础工具 + 该世界颁布的技能。",
             frozenset({"world"})),
            (200, "换任务用 push_state 记下在做什么，回原任务用 pop_state；同一会话只有一帧。",
             frozenset({"group_chat", "dm"})),
            (300, "上下文接近上限时用 compress_context，别等被平台强制压缩。"),
        ],
    },
}


# 段 → 注册它的插件 id（内置段不登记）。卸载插件时按它回收自带的段。
_SEGMENT_OWNERS: dict[str, str] = {}


# ============================================================
# 工具插件基类
# ============================================================

class ToolPlugin:
    """工具插件基类 — 每个工具一个子类，定义元数据 + execute 方法"""

    @classmethod
    def __init_subclass__(cls, **kwargs):
        """子类被定义时自动注册（name 非空时触发）"""
        super().__init_subclass__(**kwargs)
        if cls.name:
            ToolRegistry.register(cls)

    # ── 子类必须定义 ──
    name: str = ""              # 工具名，全局唯一
    description: str = ""       # 给 LLM 看的自然语言描述
    segment: str = ""           # 所属技能段 key
    parameters: dict[str, Any] = {}  # JSON Schema properties
    required: list[str] = []    # 必填参数列表
    states: list[str] = ["active"]  # 允许使用的 AI 状态

    # ── 可选 ──
    # 触发组合规则：插件只声明「什么条件成立时做什么」，执行由平台统一做
    # （形状与校验见 utils/pure/trigger_rules.py）
    triggers: list[dict] = []
    nullable: list[str] = []    # 可空参数列表
    admin_description: str = ""     # 给管理员/用户看的工具说明
    trigger_condition: str = ""     # 触发条件（单个，用于技能背包卡片内的工具标签）

    # 超时后允许转为后台任务继续跑（见 docs/dev/tool_execution.md §3.3）。
    # 声明它的工具**必须自己开 session**：转后台时本轮的 db 已经交还，
    # 还用传入的 db 落库会直接炸。不声明的工具超时仍按失败处理（保持旧语义）。
    background: bool = False

    # 转后台的工作完成之后，主动叫醒 AI 一轮，把结果送到它眼前。
    #
    # 默认 False＝只把结果排进队列，等它下一次自己说话时看到（不白烧一轮）。
    # 但有些工具的结果是**用户已经能看到的东西**（语音、图片），AI 却以"还在后台"
    # 收场：它不知道到底发没发出去，下一轮就可能把同一句话换个形式再发一遍
    # （2026-11-30 实测：语音超时转后台后，模型补了一条一模一样的文字）。
    @staticmethod
    def outbound_origin(context: dict | None, tool_name: str) -> str:
        """一次工具调用的幂等键：同一轮的同一个 tool_call 只算一次意图。

        turn_id 由 executor 每轮生成、call_id 是模型给的 tool_call id（都由 dispatch 塞进
        context）。缺 id 的调用方（测试替身、世界侧 skill）退化成随机串——宁可多投一次，
        也不能把两次真实发言合成一条。
        """
        ctx = context or {}
        turn_id, call_id = ctx.get("turn_id"), ctx.get("call_id")
        if turn_id and call_id:
            return f"{turn_id}:{call_id}"
        return _uuid.uuid4().hex

    # ── 要点（进"技能目录"的要点区，不是 schema）──
    # 写「怎么用才对」：前置、顺序、陷阱。层级见 utils/pure/tool_catalog.NOTE_LEVELS
    # （100 铁律 / 200 场景 / 300 用法 / 400 提示），值小者先渲染、预算不够先砍大的。
    usage_notes: list[tuple[int, str]] = []
    # 只在哪些场景出现（group_chat / dm / world）；空 = 所有场景
    usage_scenes: frozenset[str] = frozenset()

    # 调用成功也必须在账本里留一笔：这类工具把东西写进持久状态（闹钟、记忆、经历），
    # 而账本不存调用参数，只剩一个 ok 的话下一个自己无从知道当时填了什么。
    persistent_effect: bool = False

    # 需要哪些通道能力才允许出现（词表见 services/plugin/channel.py 的 CAP_*）；
    # 空集 = 无条件可用。判据是**当前群的实际能力快照**，不是插件声明：给了工具却做不到，
    # 模型会替它向用户许下空头承诺（见 docs/dev/channel_capability.md §5.1）。
    requires: frozenset[str] = frozenset()

    # 来源插件 id：目录插件的 plugin.py 里定义的工具由加载器自动填（= 插件 id），
    # 内置工具为空。卸载插件时据此精确回收，绝不误删同名的内置工具。
    owner: str = ""

    @classmethod
    def tool_spec(cls) -> ToolSpec:
        """这个工具的语义描述（与编码无关，见 utils/pure/tool_spec.py）。"""
        return ToolSpec(
            name=cls.name,
            description=cls.description,
            parameters=cls.parameters,
            required=cls.required,
            segment=cls.segment,
        )

    @classmethod
    def to_definition(cls) -> dict:
        """OpenAI Function Calling 格式的工具定义"""
        return openai_definition(cls.tool_spec())

    @classmethod
    def to_info(cls) -> dict:
        """管理面板用的工具摘要"""
        return {
            "name": cls.name,
            "description": cls.description,
            "segment": cls.segment,
            "segment_name": SKILL_SEGMENT_META.get(cls.segment, {}).get("name", cls.segment),
            "states": cls.states,
            "parameters": cls.parameters,
            "required": cls.required,
            "admin_description": cls.admin_description,
            "trigger_condition": cls.trigger_condition,
        }

    async def execute(
        self, db: AsyncSession, agent_id: int, group_id: int | None,
        arguments: dict, context: dict,
    ) -> dict:
        """执行工具逻辑，子类必须实现"""
        raise NotImplementedError(f"{self.name}.execute() 未实现")

    def get_task_summary(self, arguments: dict) -> str | None:
        """根据工具参数生成中文任务摘要，子类可覆盖。默认返回 None。"""
        return None


# ============================================================
# 工具注册中心
# ============================================================


def _owner_of(plugin_cls: type) -> str:
    """这个工具归谁：看它**定义在哪个模块**，不看加载上下文。

    - `app.tools.*` 下的是平台内置工具 → 永远 `owner=""`，卸载任何插件都带不走；
    - 其余（插件加载器用 `_aisc_plugin_<id>` 导入的模块，含插件自己拆的子模块）
      → 归当时加载的那个插件。

    为什么不能只看 `get_current_plugin()`：加载器设上下文的那一刻，如果"内置工具模块
    第一次被 import"正好发生在这个上下文里（插件 `import app.tools` 会触发整包导入），
    那批内置工具就全被打上该插件的 owner。之后卸载/重扫这个插件，它们会被一起回收——
    2026-11-06 线上就是这么把 94 个工具（含 send_gm / end_turn / pop_state / set_alarm）
    当成 bilibili 的回收掉了，进程里只剩插件自己那 18 个。定义在 `app.` 下的，
    天然不属于任何插件。
    """
    module = str(getattr(plugin_cls, "__module__", "") or "")
    if module == "app" or module.startswith("app."):
        return ""
    from app.services.plugin.api import get_current_plugin

    return get_current_plugin() or ""


class ToolRegistry:
    """工具注册中心 — 单例模式，自动发现和注册所有 ToolPlugin 子类"""

    _plugins: dict[str, ToolPlugin] = {}
    _definitions: list[dict] | None = None  # 惰性缓存
    _whitelist: dict[str, list[str]] | None = None
    _segments: dict[str, dict] | None = None
    _schema_index: dict | None = None

    # ── 注册 ──

    @classmethod
    def register(cls, plugin_cls: type[ToolPlugin]) -> None:
        """注册一个工具插件（幂等：同名同类静默跳过）"""
        instance = plugin_cls()
        if not instance.owner:
            instance.owner = _owner_of(plugin_cls)
        if instance.name in cls._plugins:
            existing = cls._plugins[instance.name]
            if isinstance(existing, plugin_cls):
                return  # 同类已注册，静默跳过
            logger.warning(f"工具 {instance.name} 重复注册（不同类），已覆盖")
        cls._plugins[instance.name] = instance
        cls._invalidate_cache()
        if instance.triggers:
            from app.utils.pure import trigger_rules
            trigger_rules.register_plugin([{**r, "id": r.get("id") or f"{instance.name}.{i}"}
                                           for i, r in enumerate(instance.triggers)])
        logger.debug(f"工具已注册: {instance.name} (segment={instance.segment})")

    @classmethod
    def unregister_owner(cls, plugin_id: str) -> list[str]:
        """回收某个插件注册的全部工具与技能段（卸载插件时调用）。

        只按 owner 精确匹配：内置工具 owner 为空，永远不会被目录插件带走。
        返回被摘掉的工具名，便于日志与测试断言。
        """
        dropped = [name for name, p in cls._plugins.items() if p.owner == plugin_id]
        for name in dropped:
            cls._plugins.pop(name, None)
        for seg_key in [k for k, o in _SEGMENT_OWNERS.items() if o == plugin_id]:
            _SEGMENT_OWNERS.pop(seg_key, None)
            SKILL_SEGMENT_META.pop(seg_key, None)
        cls._invalidate_cache()
        if dropped:
            logger.info("插件工具已回收: %s → %s", plugin_id, dropped)
        return dropped

    @classmethod
    def register_segment(cls, key: str, meta: dict, owner: str | None = None) -> None:
        """注册一个技能段（插件可自带段，不必改核心的 SKILL_SEGMENT_META 字面量）。

        owner 与工具同一套归属规则：不传 = 跟随当前加载的插件。
        """
        if owner is None:
            from app.services.plugin.api import get_current_plugin
            owner = get_current_plugin()
        SKILL_SEGMENT_META[key] = meta
        if owner:
            _SEGMENT_OWNERS[key] = owner
        cls._invalidate_cache()

    @classmethod
    def _invalidate_cache(cls) -> None:
        cls._definitions = None
        cls._whitelist = None
        cls._segments = None
        cls._schema_index = None

    # ── 查询 ──

    @classmethod
    def get_plugin(cls, name: str) -> ToolPlugin | None:
        return cls._plugins.get(name)

    @classmethod
    def get_all_plugins(cls) -> dict[str, ToolPlugin]:
        return dict(cls._plugins)

    @classmethod
    def get_all_definitions(cls) -> list[dict]:
        """获取所有工具的 OpenAI 定义列表"""
        if cls._definitions is None:
            cls._definitions = [p.to_definition() for p in cls._plugins.values()]
        return cls._definitions

    @classmethod
    def get_segments(cls) -> dict[str, dict]:
        """获取所有技能段（含工具列表和完整元数据）"""
        if cls._segments is None:
            cls._segments = {}
            for seg_key, seg_meta in SKILL_SEGMENT_META.items():
                seg_tools = [
                    {
                        "name": p.name,
                        "description": p.description,
                        "admin_description": p.admin_description,
                        "trigger_condition": p.trigger_condition,
                        "states": p.states,
                    }
                    for p in cls._plugins.values()
                    if p.segment == seg_key
                ]
                cls._segments[seg_key] = {
                    "name": seg_meta["name"],
                    "description": seg_meta["description"],
                    "admin_description": seg_meta.get("admin_description", ""),
                    "trigger_conditions": seg_meta.get("trigger_conditions", []),
                    "icon": seg_meta.get("icon", "puzzle"),
                    "tools": seg_tools,
                    "tool_count": len(seg_tools),
                }
        return cls._segments

    @classmethod
    def catalog_entries(cls) -> list[dict]:
        """技能目录的条目：已按 (段序, 工具名) 排好，渲染端不再排序。

        不缓存：插件可被 skill_bridge 在运行期注册/注销，缓存会留下已下线的工具。
        """
        from app.utils.pure.tool_catalog import segment_index

        out = []
        for p in cls._plugins.values():
            seg_meta = SKILL_SEGMENT_META.get(p.segment, {})
            out.append({
                "name": p.name,
                "segment": p.segment,
                "segment_name": seg_meta.get("name", p.segment),
                "segment_desc": seg_meta.get("description", ""),
                "description": p.description,
                "parameters": p.parameters,   # 参数名 → schema（不是整份 JSON Schema）
                "required": p.required,
                "usage_notes": list(p.usage_notes or ()),
                "usage_scenes": p.usage_scenes,
            })
        # 段序 → 工具名字典序 → 声明序：全部是确定值，换插件加载顺序也不变
        out.sort(key=lambda e: (segment_index(e["segment"]), e["name"]))
        return out

    @classmethod
    def _build_whitelist(cls) -> dict[str, list[str]]:
        """从插件自动构建状态白名单"""
        if cls._whitelist is None:
            whitelist: dict[str, list[str]] = {
                "active": [], "dnd": [], "inactive": [], "blocked": [],
            }
            for plugin in cls._plugins.values():
                for state in plugin.states:
                    if state in whitelist:
                        whitelist[state].append(plugin.name)
            cls._whitelist = whitelist
        return cls._whitelist

    @classmethod
    def get_whitelist(cls) -> dict[str, list[str]]:
        return cls._build_whitelist()

    @classmethod
    def has_persistent_effect(cls, name: str) -> bool:
        """这个工具成功时会不会留下必须让下一个自己知道的结果（见 tools.ledger_worthy_tools）。"""
        return bool(getattr(cls._plugins.get(name or ""), "persistent_effect", False))

    @classmethod
    def requires_of(cls, name: str) -> frozenset[str]:
        """这个工具声明的通道能力要求（没注册的名字按无条件处理）"""
        plugin = cls._plugins.get(name or "")
        return frozenset(getattr(plugin, "requires", frozenset()) or ())

    @classmethod
    def names_requiring(cls, cap: str) -> list[str]:
        """声明了某个能力要求的工具名（按能力反查）。

        给变更通知用：工具按能力闸门从列表里消失，通知要把「现在能用哪些」说清楚，
        而这份名单会随 P4 加工具自动变——写死字符串迟早漏。
        """
        return sorted(name for name in cls._plugins if cap in cls.requires_of(name))

    @classmethod
    def get_allowed_specs(
        cls, state: str, thinking_enabled: bool | None = None,
        delay_reply_allowed: bool = True,
        tool_scope: str = "all",
        caps: frozenset[str] = frozenset(),
        voice: VoiceTooling | None = None,
    ) -> list[ToolSpec]:
        """根据 AI 状态返回允许使用的工具语义列表。

        准入判断（状态白名单、通道能力、档位、会话开关）只在这里做一次，
        与「怎么编码给某个对外面」无关；OpenAI 目录、MCP 的 tools/list 都从这里取，
        才不会出现「一个对外面收掉了、另一个还在报」的分叉。

        caps 是这个会话**当前确实具备**的通道能力标签（见 services/plugin/channel.py
        的 channel_caps）。缺省空集的含义是「不知道」：调用方没算过能力的场景（定时唤醒、
        后台任务、管理面板预览）不该白拿管理工具——未知一律按没有处理。

        voice 是调用方按当前 AI 解析出的语音能力与 speed 规格：available=False 时
        send_voice 从列表移除；提供 speed 规格时 send_voice 的 speed 参数按平台生成。
        None 表示调用方不参与语音裁剪（目录预览等），保持静态工具集。
        """
        whitelist = cls._build_whitelist()
        allowed_names = set(whitelist.get(state, []))

        # 防御：未知/遗留状态（如 offline）不在白名单时，兜底为 inactive 工具集，
        # 避免 AI 被触发后无工具可用（只能输出文字）导致 system_reminder 死循环。
        # blocked 是合法状态（白名单为空=彻底禁言），不在此兜底范围内。
        if not allowed_names and state not in whitelist:
            allowed_names = set(whitelist.get("inactive", []))

        # 通道能力闸门：能力不满足的工具在**列表里就消失**。不是「给了再在执行时拒绝」——
        # 模型看见工具就会规划它，给一个注定失败的工具有两个代价：白烧 schema token，
        # 并诱导它对用户许下做不到的承诺（docs/dev/channel_capability.md §5.1）。
        # 「要求 ⊆ 已知能力」这一条就够：空 caps 时恰好只剩不要求任何通道能力的工具，
        # 与「未知按没有处理」是同一件事，不需要分支。
        plugins = [
            p for p in cls._plugins.values()
            if p.name in allowed_names and cls.requires_of(p.name) <= caps
        ]

        # 工具集范围是 **AI 设置项**（档位只是预设组合，见 agents.tool_scope）：
        # none=一个不给（纯文字对话）；minimal=只给「不说就办不成事」的那几个。
        # 弱模型在几十个 schema 里挑不准，工具体积也不该白烧——1.75 万 token 的实测。
        if tool_scope == "none":
            return []
        if tool_scope == "minimal":
            plugins = [p for p in plugins if p.name in MINIMAL_TOOL_NAMES]
        if voice is not None and not voice.available:
            plugins = [p for p in plugins if p.name != "send_voice"]

        # thinking_enabled=False 时隐藏 toggle_thinking
        if thinking_enabled is not None and not thinking_enabled:
            plugins = [p for p in plugins if p.name != "toggle_thinking"]

        specs = [p.tool_spec() for p in plugins]

        # delay_reply_allowed=False 时从 manage_skills 的**语义**里移除相关类型
        if not delay_reply_allowed:
            specs = _strip_delay_reply(specs)
        if voice is not None and voice.available:
            specs = _apply_voice_specs(specs, voice)

        return specs

    @classmethod
    def get_allowed_tools(
        cls, state: str, thinking_enabled: bool | None = None,
        delay_reply_allowed: bool = True,
        tool_scope: str = "all",
        caps: frozenset[str] = frozenset(),
        voice: VoiceTooling | None = None,
    ) -> list[dict]:
        """根据 AI 状态返回允许使用的工具定义列表（OpenAI 编码）。

        准入判断全在 get_allowed_specs 里，这里只负责编码——别的对外面走同一份语义。
        """
        return [
            openai_definition(spec)
            for spec in cls.get_allowed_specs(
                state, thinking_enabled, delay_reply_allowed, tool_scope, caps, voice,
            )
        ]

    # ── 工具调用分发 ──

    @classmethod
    async def _recover_session(cls, db: AsyncSession, context: dict | None, tool_name: str) -> None:
        """把会话从"必须先 rollback"的坏状态里救回来。

        只收拾真的坏掉的那一种（flush 失败后 is_active 为假）。普通业务异常没有坏事务，
        不该顺手把别处还没提交的写一起丢掉。
        """
        if db.is_active:
            return
        try:
            await db.rollback()
            # rollback 会把会话里的对象全部置为过期；调用方手里那份 agent 之后还要读
            # （名字、id、状态），异步会话碰到过期属性会直接炸 MissingGreenlet，当场补一次
            agent = (context or {}).get("_agent")
            if agent is not None and agent in db:
                await db.refresh(agent)
            logger.warning(f"工具 {tool_name} 留下坏事务，会话已回滚复原")
        except Exception as e:  # noqa: BLE001 —— 救不回来也不许再抛（外层还有兜底）
            logger.warning(f"工具 {tool_name} 失败后回滚会话失败: {e}")

    @classmethod
    async def _hand_over_to_background(
        cls, _db: AsyncSession, job: asyncio.Task, plugin, tool_name: str,
        agent_id: int, group_id: int | None, arguments: dict, context: dict | None,
        started_at: float,
    ) -> dict | None:
        """超时的工作交给后台继续跑；返回 None 表示这个工具不许转后台。

        谁能转后台是**显式声明**的（plugin.background = True），不是运行时猜：
        这类工具必须自己开 session，不能依赖本轮事务——本轮结束它就被交还了。
        """
        if not getattr(plugin, "background", False):
            return None

        from app.ai.executor import add_pending_interrupt
        from app.services.background import runner, task_service
        from app.services.background.registry import registry

        # 登记用独立 session：本轮事务里可能还有前面的写操作，不该因为「转后台」
        # 被一起提交；runner 也才能立刻看到这条任务行。
        from app.database import async_session

        async with async_session() as bg_db:
            task_id, evicted = await task_service.create_auto(
                bg_db, agent_id=agent_id, tool_name=tool_name,
                arguments=arguments, context_ref=cls._context_ref(group_id, context),
            )
        # 被挤掉的先取消，再告诉 AI——不告诉它就会以为那个还在跑
        for old_id in evicted:
            registry.cancel(old_id)
            await add_pending_interrupt(agent_id, {
                "type": "notice",
                "content": (
                    f"〔后台任务〕{old_id} 被挤掉了：同一个 AI 最多 "
                    f"{task_service.MAX_AUTO_PER_AGENT} 个系统接管的后台任务，"
                    "第 4 个来的时候最早的会被清掉，结果不再返回。"
                    "想保哪个，就在它还在 running 时调 keep_task 升格成自己的后台任务。"
                ),
            })

        registry.track(task_id, asyncio.create_task(runner.run(
            job, task_id=task_id, agent_id=agent_id,
            tool_name=tool_name, started_at=started_at,
            context_ref=cls._context_ref(group_id, context),
        )))
        logger.info("工具 %s 超时转后台：agent=%s task=%s", tool_name, agent_id, task_id)
        return {
            "status": "running",
            "task_id": task_id,
            "message": (
                f"{tool_name} 还没完成，已转为后台任务（{task_id}），结果好了会告诉你，不用重做。"
                f"同一个 AI 最多 {task_service.MAX_AUTO_PER_AGENT} 个系统接管的后台任务，"
                "第 4 个会清掉最早的；要保它就在它跑完前调 "
                f'keep_task(task_id="{task_id}") 升格成自己的后台任务。'
            ),
        }

    @staticmethod
    def _context_ref(group_id: int | None, context: dict | None) -> str | None:
        """后台任务的会话键：完成后知道结果属于哪个会话（与 interrupt 的口径一致）"""
        if group_id is not None:
            return f"group:{group_id}"
        session_id = (context or {}).get("session_id")
        return f"dm:{session_id}" if session_id else None

    @classmethod
    async def _record_call(
        cls, db: AsyncSession, agent_id: int, tool_name: str,
        elapsed: float, success: bool, context: dict | None,
    ) -> None:
        """工具调用的唯一记账点：进程内指标 + 持久化日聚合。

        收口在这里而不是各调用点各写一次：调用点只会越来越多（群聊、决策代理代发、PTC 回桥），
        分别打补丁必然有人漏维度。两路都按旁路处理——记账失败不许影响工具结果。
        """
        try:
            from app.services.infrastructure.metrics_collector import metrics
            await metrics.record_tool_call(tool_name, elapsed, success)
        except Exception:
            pass
        try:
            from app.services.infrastructure.tool_usage import record_tool_call
            await record_tool_call(
                db, agent_id, tool_name,
                success=success, latency_seconds=elapsed, context=context,
            )
        except Exception as e:  # noqa: BLE001 —— 旁路，本就要"记账失败不影响工具结果"
            logger.warning(f"工具 {tool_name} 记账失败: {e}")

    @classmethod
    async def dispatch(
        cls, db: AsyncSession, agent_id: int, group_id: int | None,
        tool_name: str, arguments: dict, context: dict,
        *, call_id: str | None = None,
    ) -> dict:
        """统一分发工具调用，记录性能指标"""
        # 这次调用的身份交给工具：出站消息的幂等键（SendRequest.origin）由 turn_id + call_id
        # 拼成。复制一份而不是改调用方的 dict——同一轮的 context 是所有工具共用的。
        if call_id:
            context = {**(context or {}), "call_id": call_id}
        plugin = cls._plugins.get(tool_name)
        if plugin is None:
            # 兜底：世界侧文件式 skill（群 AI 调用绑定世界的居民能力；agent 绑定或群绑定）
            try:
                from app.models.agent import Agent
                agent = context.get("_agent") or await db.get(Agent, agent_id)
                # 调用者身份（skill 里的 ctx.caller）：世界侧认的 AI 编号就是它的 user_id，
                # 与群消息 / world_event_hook.deliver_command 给世界程序的那套口径一致
                caller = {
                    "sender_type": "ai",
                    "sender_id": agent.user_id if agent else 0,
                    "agent_id": agent.id if agent else agent_id,
                    "name": (agent.name if agent else "") or context.get("agent_name") or "",
                    "group_id": group_id,
                }
                from app.services.world.world_skill_runtime import execute_skill
                from app.services.world.world_service import find_worlds_by_entity
                # 绑定世界集合：当前群绑定优先（同名 skill 默认执行当前群的世界版本），agent 直接绑定其次
                # v0.3.4: 世界绑定 AI 统一存 user_id（杜绝 agent.id 撞车）
                group_worlds = await find_worlds_by_entity(db, "group", group_id) if group_id is not None else []
                agent_worlds = await find_worlds_by_entity(db, "agent", (agent.user_id if agent else 0)) if agent_id else []
                worlds = [*group_worlds, *agent_worlds]
                seen = set()
                bound = []
                for w in worlds:
                    if w.id in seen:
                        continue
                    seen.add(w.id)
                    bound.append(w)
                # world_id 显式指定：AI 可选其他世界的同名技能（只允许已绑定世界，防越权）
                target_world_id = arguments.get("world_id")
                if target_world_id is not None:
                    try:
                        target_world_id = int(target_world_id)
                    except (TypeError, ValueError):
                        return _build_tool_error(ToolErrorCode.INVALID_ARGS, "world_id 必须是整数世界编号")
                    w = next((x for x in bound if x.id == target_world_id), None)
                    if w is None:
                        return _build_tool_error(ToolErrorCode.INVALID_ARGS, f"world_id={target_world_id} 不在你绑定的世界范围内")
                    clean_args = {k: v for k, v in arguments.items() if k != "world_id"}
                    result = await execute_skill(db, w, tool_name, json.dumps(clean_args, ensure_ascii=False),
                                                 scope='world', caller=caller)
                    if result is not None:
                        return result
                    return _build_tool_error(ToolErrorCode.UNKNOWN_TOOL, f"世界 #{target_world_id} 没有技能「{tool_name}」")
                for w in bound:
                    clean_args = {k: v for k, v in arguments.items() if k != "world_id"}
                    result = await execute_skill(db, w, tool_name, json.dumps(clean_args, ensure_ascii=False),
                                                 scope='world', caller=caller)
                    if result is not None:
                        return result
            except Exception as e:
                # 世界侧技能也可能是写库写炸的：同一个"失败→复原"的口径，别在另一条路上漏掉
                await cls._recover_session(db, context, tool_name)
                logger.warning(f"世界侧 skill 兜底执行失败 {tool_name}: {e}")
            return _build_tool_error(ToolErrorCode.UNKNOWN_TOOL, f"未知工具「{tool_name}」：没有此名称的工具")

        # 状态闸：请求侧名单被锁之后，「给不给」与「能不能用」拆成了两件事——
        # 状态只决定能不能执行，不再改 tools 数组（改了就是带 tools 的整段前缀 miss）。
        # 从前这里没有校验，全靠"请求里没有这个工具"兜住权限，那是个隐性依赖。
        agent_state = getattr((context or {}).get("_agent"), "state", None)
        if agent_state is None:
            try:
                from app.models.agent import Agent as _Agent
                agent_state = getattr(await db.get(_Agent, agent_id), "state", None)
            except Exception:  # noqa: BLE001 —— 读不到就不拦，别把查询故障变成权限故障
                agent_state = None
        if agent_state and agent_state not in plugin.states:
            from app.utils.pure.agent_state import state_denied_text
            return _build_tool_error(
                ToolErrorCode.INVALID_ARGS, state_denied_text(agent_state, tool_name))

        t0 = time.monotonic()
        tool_timeout = getattr(plugin, "timeout_seconds", None) or DEFAULT_TOOL_TIMEOUT_SECONDS
        job: asyncio.Task | None = None
        try:
            # 运行期补上插件身份：插件公共接口（如 api.enter_frame）要靠它认命名空间
            from app.services.plugin.api import plugin_context

            with plugin_context(getattr(plugin, "owner", "")):
                # 先起独立 task，再「等一会儿」：到点只是**不再等**，不是杀掉。
                # wait_for 会 cancel 协程——那就不是「转后台」而是「杀掉」（见
                # docs/dev/tool_execution.md §3.3）。只有声明 background 的工具可以续跑：
                # 这类工具约定自己开 session，不依赖本轮事务（转后台时本轮 session 已经交还）。
                job = asyncio.create_task(
                    plugin.execute(db, agent_id, group_id, arguments, context))
                done, _ = await asyncio.wait({job}, timeout=tool_timeout)
            if not done:
                handed_over = await cls._hand_over_to_background(
                    db, job, plugin, tool_name, agent_id, group_id, arguments, context, t0)
                if handed_over is not None:
                    return handed_over
                job.cancel()
                raise asyncio.TimeoutError
            result = job.result()
        except ToolError as e:
            # 作者主动声明的业务错误：配置/参数问题，没有半个写操作要回滚，也不需要 traceback
            logger.warning(
                "工具 %s 报业务错误 %s: %s（plugin=%s）",
                tool_name, e.code, e.message, _plugin_label(plugin),
            )
            await cls._record_call(db, agent_id, tool_name, time.monotonic() - t0, False, context)
            return e.to_result()
        except asyncio.TimeoutError:
            # 超时同样可能已经把会话写脏（插件写到一半被取消），收拾口径与失败一致
            await cls._recover_session(db, context, tool_name)
            logger.error(
                "工具 %s 执行超时（%.0fs，plugin=%s）",
                tool_name, tool_timeout, _plugin_label(plugin),
            )
            await cls._record_call(db, agent_id, tool_name, time.monotonic() - t0, False, context)
            return _build_tool_error(
                ToolErrorCode.TOOL_EXEC_FAILED,
                f"执行超时（{tool_timeout:.0f}s），已跳过", retryable=True)
        except Exception as e:
            # 工具炸了不许把整轮带走：写库抛在 flush 上（唯一约束、类型、长度）之后，
            # 会话会停在"必须先 rollback"的状态，此后连记账都要再抛一次，异常一路窜到
            # 最外层——AI 这一轮的回复就这样静默消失了（日志里只剩一行 Session 已回滚）。
            # 就地收拾干净：这个工具写下去的东西不要了，会话还能继续给 AI 用。
            await cls._recover_session(db, context, tool_name)
            # 日志必须带 plugin：插件作者看到「工具 xxx 执行失败」才知道是不是自己那件
            logger.error(
                "工具 %s 执行失败（plugin=%s）: %s",
                tool_name, _plugin_label(plugin), e, exc_info=True,
            )
            await cls._record_call(db, agent_id, tool_name, time.monotonic() - t0, False, context)
            return _build_tool_error(ToolErrorCode.TOOL_EXEC_FAILED, f"执行失败：{e}")

        elapsed = time.monotonic() - t0
        is_success = not result.get("error", False)
        await cls._record_call(db, agent_id, tool_name, elapsed, is_success, context)
        try:
            from app.services.trigger.trigger_service import after_tool_result
            result = await after_tool_result(db, agent_id, tool_name, result)
        except Exception as e:  # noqa: BLE001 —— 触发规则故障不影响工具结果
            logger.debug("触发组合规则执行失败 %s: %s", tool_name, e)
        return result

    # ── 管理面板 ──

    @classmethod
    def get_tools_info(cls) -> dict:
        """返回所有工具的管理面板信息（含技能背包元数据）"""
        tools = [p.to_info() for p in cls._plugins.values()]
        tools.sort(key=lambda t: t["name"])
        segments_data = cls.get_segments()
        segments = []
        for seg_key, seg_meta in SKILL_SEGMENT_META.items():
            seg = segments_data.get(seg_key, {})
            tool_names = [t["name"] for t in seg.get("tools", [])]
            segments.append({
                "key": seg_key,
                "name": seg_meta["name"],
                "description": seg_meta["description"],
                "admin_description": seg.get("admin_description", ""),
                "trigger_conditions": seg.get("trigger_conditions", []),
                "icon": seg.get("icon", "puzzle"),
                "tool_count": len(tool_names),
                "tools": tool_names,
            })
        return {
            "tools": tools,
            "segments": segments,
            "total": len(tools),
        }

    # ── 校验 ──

    @classmethod
    def _get_schema_index(cls) -> dict:
        """惰性构建 schema 索引（用于 validate）"""
        if cls._schema_index is None:
            cls._schema_index = {}
            for plugin in cls._plugins.values():
                cls._schema_index[plugin.name] = {
                    "properties": plugin.parameters,
                    "required": plugin.required,
                }
        return cls._schema_index

    @classmethod
    def validate(cls, tool_name: str, arguments: dict) -> tuple[bool, str | None]:
        """校验工具调用格式（纯函数，无副作用）"""
        index = cls._get_schema_index()

        if tool_name not in index:
            available = "、".join(sorted(index.keys()))
            return False, f"未知工具「{tool_name}」。当前可用工具：{available}"

        schema = index[tool_name]
        props = schema["properties"]
        required: list = schema["required"]

        # 必填字段检查
        for field in required:
            if field not in arguments or arguments[field] is None:
                need_parts = [f"{f} ({props[f].get('type', 'any')})" for f in required]
                got_parts = [f"{k}: {_py_type(v)}" for k, v in arguments.items()]
                return False, (
                    f"工具 {tool_name} 的参数格式错误：缺少必填字段 {field}。"
                    f"期望格式：{{{', '.join(need_parts)}}}，"
                    f"实际收到：{{{', '.join(got_parts) if got_parts else '(空)'}}}"
                )

        # 字段类型检查
        for key, value in arguments.items():
            if key not in props:
                continue
            expected_type = props[key].get("type", "any")
            if not _type_compatible(value, expected_type):
                return False, (
                    f"工具 {tool_name} 的参数 {key} 类型错误："
                    f"期望 {expected_type}，实际 {_py_type(value)}"
                )

        return True, None


# ============================================================
# 辅助函数
# ============================================================

def _plugin_label(plugin) -> str:
    """失败日志里的归属：内置工具记 internal，插件工具记插件 id。

    没有它，插件作者看到「工具 xxx 执行失败」根本不知道是不是自己那件。
    """
    return getattr(plugin, "owner", "") or "internal"


def _build_tool_error(code: str, message: str, *, retryable: bool = False) -> dict:
    result = {"error": True, "error_code": code, "message": message}
    if retryable:
        result["retryable"] = True
    return result


def _py_type(value) -> str:
    if value is None:
        return "null"
    return type(value).__name__


def _type_compatible(value, expected: str) -> bool:
    """宽松类型兼容检查"""
    if value is None:
        return True
    type_map = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "object": dict,
        "array": list,
    }
    compat = type_map.get(expected)
    if compat is None:
        return True  # 未知类型放行
    if isinstance(compat, tuple):
        return isinstance(value, compat)
    return isinstance(value, compat)


def _apply_voice_specs(specs: list[ToolSpec], voice: VoiceTooling) -> list[ToolSpec]:
    """按当前语音平台为 send_voice 注入 speed 参数与范围说明。

    不修改注册表里的静态 spec：返回替换后的新对象，其他 AI 与其他平台不受影响。
    """
    speed = voice.speed
    if speed is None:
        return specs
    result: list[ToolSpec] = []
    for spec in specs:
        if spec.name != "send_voice":
            result.append(spec)
            continue
        params = dict(spec.parameters)
        params["speed"] = speed_parameter(speed)
        result.append(replace(
            spec,
            parameters=params,
            description=f"{spec.description} {speed_tool_note(speed)}",
        ))
    return result


def _strip_delay_reply(specs: list[ToolSpec]) -> list[ToolSpec]:
    """禁用延迟回复时，从 manage_skills 的**语义**里收掉那两个选项。

    以前这步改的是编好码的 OpenAI 壳，于是裁剪只对一种方言生效：换到另一个对外面，
    delay_reply 照旧报给客户端，客户端照着调用、平台再拒——报错发生在最后一跳。
    在语义上裁一次，所有编码自动一致。
    """
    result: list[ToolSpec] = []
    for spec in specs:
        if spec.name != "manage_skills":
            result.append(spec)
            continue
        # 深拷贝：spec 本身 frozen，但 parameters 里的内层 dict 可变，原地改它
        # 等于改了注册表里那份——下一个会话、另一种编码都会跟着变。
        params = copy.deepcopy(spec.parameters)
        field = params.get("skill_type")
        if isinstance(field, dict):
            enum = field.get("enum")
            if isinstance(enum, list):
                field["enum"] = [
                    t for t in enum if t not in ("delay_reply", "typing_indicator")
                ]
            # 精简 description
            desc = field.get("description", "")
            if "delay_reply（延迟回复，回复行为技能包）" in desc:
                field["description"] = desc.replace(
                    "delay_reply（延迟回复，回复行为技能包）", ""
                ).strip()
        result.append(replace(spec, parameters=params))
    return result
