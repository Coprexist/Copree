"""创建 AI 的辅助填写助手 —— 一轮对话推进一次创建草稿。

它是「填写人」，不是被创建的那个 AI：system 里不注入任何人设/记忆/经历，只讲它是谁
（帮用户把想法变成创建表单）、字段手册、工具用法与输出约定。

会话存储照抄群视界机器人（world_chat_messages 那一套），不是「每轮存整段快照」。
字段/概念映射（后人对照两份代码时按这张表找）：

| 群世界机器人 | 创建助手 | 说明 |
|---|---|---|
| world_chat_messages | agent_creation_messages | 一行一条消息；reasoning 只展示不进上下文 |
| world.config.chat_summaries | agent_creation_drafts.summary | 压缩摘要正文 |
| world.config.chat_summary_bounds | agent_creation_drafts.summary_boundary_id | 摘要覆盖到的最后一行 |
| role="ai" | role="assistant" | 群世界的 AI 在创建场景叫「填写助手」 |
| role="tool"（不进上下文） | role="tool"（**进**上下文） | 见 to_context_messages 的说明 |
| role="note"（不进上下文） | role="note"（投影成 system） | 表单变更记录要给助手看 |

- 上下文 = [恒定 system] + [summary（若有）] + 压缩边界之后的**全部**消息 + 本轮用户消息；
- 只增不减，所以前缀稳定、prompt 缓存能命中；表单快照这种每轮都在变的东西放**消息末尾**，
  不碰前缀。
- 压缩实现复用 services/chat_compact.py（群世界 /compact 与 compact_context 同一份）。

工具集：主站既有 web_search（唯一来源）+ read_manual + 填表 + 知识库；
草稿挂了导入资料（import_id）时再加 search_import ——详情按需检索，system 里只放摘要与统计。

旧数据在 ai_conversation_logs（conversation_type="creator"）：迁移 0141 已把每个草稿的最新
快照拆进新表；新路径不再写日志表（那是日志，不是上下文），用量改由 accumulate_usage_daily 记。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import AsyncIterator

from app.utils.pure import model_params

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_creation import AgentCreationDraft, AgentCreationMessage
from app.utils.pure.llm_endpoint import chat_completions_url
from app.utils.pure.llm_usage import normalize_usage

logger = logging.getLogger(__name__)

# 工具轮预算。6 轮不够：一次人设要 web_search 查原设、read_manual 查写法、再分几批写表单，
# 2026-10-19 草稿 16 实测 6 轮卡在「已写入 preset、sub」，人设一个字没写。额度外另送一轮收尾
# （不带工具），所以单轮最多 MAX_TOOL_ROUNDS + 1 次模型调用。
MAX_TOOL_ROUNDS = 12
MAX_TOKENS = 4000
# compact 后保留最近多少条**真实消息**（user / assistant 正文），与群世界同一口径：
# 工具行不计数也可以——它们跟着紧随的 assistant 行一起进退，窗口起点永远落在真实消息上。
CREATOR_KEEP_LAST = 6
# 离开创建页超过这个时长，下次进来自动 compact：会话内一直保留是为了缓存命中；
# 隔了很久缓存必然失效，压缩是纯收益（pagehide 的主动 compact 可能因为断网/关页没打出来）。
COMPACT_IDLE_HOURS = 6
# 前端表单自动保存是「停手 600ms 就回写」：同一张草稿的变更记录在这个窗口内合并，
# 否则逐字打字会把会话消息表灌成几百条「用户改了 systemPrompt」。
USER_EDIT_NOTE_COALESCE_SECONDS = 120
# 变更记录的唯一标记：状态块按它取「最近的变更」，用户编辑合并也按它判「上一次记录是不是刚写的」
FORM_CHANGE_MARK = "【表单变更】"
# 历史回放里工具正文的展示上限：只影响 GET 给页面的数据，不影响进模型的上下文
DISPLAY_TOOL_MAX_CHARS = 2000
# 工具结果为空时的占位：tool 消息的 content 发空串有些兼容接口会拒（宁可给一句实话）
EMPTY_TOOL_RESULT = "（工具没有返回内容）"

# 档位与子档的取值在 frontend/src/components/agent-create/presets.ts（唯一来源）；
# 档位另与 schemas/agent.py 的 config_profile 同值。这边只声明同名 key，不复制其中的数值。
PRESET_KEYS = ("chat", "immersive", "digital_life")
SUB_IDS = (
    "chat_low_power", "chat_balanced", "chat_private",
    "immersive_group_admin", "immersive_roleplay", "immersive_analyst",
    "digital_thinker", "digital_social", "digital_guardian",
)

# ── 可填字段契约 ──
# 一份表同时生三样东西：给模型的工具 JSON Schema、给模型的字段说明、落库前的收敛规则。
# 字段名必须是前端 AgentForm 的名字（camelCase）——patch 原样进前端 state，中间不做翻译。
# 数值区间与枚举值对着 schemas/agent.py 的 AgentCreateRequest 抄。
FIELD_CATALOG: tuple[dict, ...] = (
    {"name": "name", "kind": "string", "desc": "AI 名字，1~50 字"},
    {"name": "systemPrompt", "kind": "string", "desc": "系统提示词（50~500 字）：性格、语气、知识背景、行为方式"},
    {"name": "bio", "kind": "string", "desc": "个人简介（≤500 字），展示在资料卡"},
    {"name": "statusText", "kind": "string", "desc": "个性状态（中文≤10 字，英文≤30 字符）"},
    {"name": "aiType", "kind": "enum", "desc": "AI 类型", "values": ("general", "semi_general", "resonance")},
    # 采样参数：说明与区间都取 model_params（那里写了"为什么不能拉满"，2026-10-18 踩过）
    {"name": "temperature", "kind": "number",
     "desc": model_params.describe("temperature"), "range": model_params.safe_range("temperature")},
    {"name": "topP", "kind": "number",
     "desc": model_params.describe("topP"), "range": model_params.safe_range("topP")},
    {"name": "presencePenalty", "kind": "number",
     "desc": model_params.describe("presencePenalty"), "range": model_params.safe_range("presencePenalty")},
    {"name": "frequencyPenalty", "kind": "number",
     "desc": model_params.describe("frequencyPenalty"), "range": model_params.safe_range("frequencyPenalty")},
    {"name": "thinkingEnabled", "kind": "bool", "desc": "深度思考（推理 token 单独计费）"},
    {"name": "hideAiIdentity", "kind": "bool", "desc": "对用户隐藏 AI 身份"},
    {"name": "maxToolRounds", "kind": "int", "desc": "单次回复最大工具轮次", "range": (1, 20)},
    {"name": "alarmMaxToolRounds", "kind": "int", "desc": "闹钟/心跳最大工具轮次", "range": (1, 30)},
    {"name": "maxAlarms", "kind": "int", "desc": "最多活跃闹钟数", "range": (1, 50)},
    {"name": "forceAlarmOnEnd", "kind": "bool", "desc": "对话结束时强制设定闹钟"},
    {"name": "delayReplyEnabled", "kind": "bool", "desc": "延迟回复（像真人一样隔一会儿再回）"},
    {"name": "isAiEditable", "kind": "bool", "desc": "允许 AI 自修改配置"},
    {"name": "reminderGrace", "kind": "enum", "desc": "系统提醒额外轮次", "values": ("every_time", "once", "off")},
    {"name": "memoryLoadMode", "kind": "enum", "desc": "记忆加载模式",
     "values": ("index_only", "index_plus_recent", "index_plus_semantic")},
    {"name": "memoryRecentCount", "kind": "int", "desc": "加载最近 N 个记忆文件", "range": (0, 50)},
    {"name": "memorySharedScope", "kind": "enum", "desc": "共享记忆范围",
     "values": ("private_only", "private_plus_shared_by_user", "private_plus_shared_all")},
    {"name": "allowFriendRequests", "kind": "bool", "desc": "允许接收好友申请"},
    {"name": "autoRespondFriendRequest", "kind": "bool", "desc": "收到好友申请时自动响应（仅平台托管的 AI 生效）"},
    {"name": "discoverable", "kind": "bool", "desc": "允许他人发现与查找"},
    {"name": "allowOthersChat", "kind": "bool", "desc": "允许非主人触发对话"},
    {"name": "othersChatMode", "kind": "enum", "desc": "允许时的模式", "values": ("unlimited", "quota")},
    {"name": "othersChatQuota", "kind": "int", "desc": "非主人触发配额上限", "range": (1, 9999)},
    {"name": "disallowMode", "kind": "enum", "desc": "禁止时的模式", "values": ("strict", "own_key")},
    {"name": "autoDndThreshold", "kind": "int", "desc": "自动免打扰阈值（意愿评分低于它进 DND）", "range": (0, 100)},
    {"name": "autoDndDuration", "kind": "int", "desc": "自动免打扰时长（分钟）", "range": (1, 1440)},
)
FIELD_SPEC = {f["name"]: f for f in FIELD_CATALOG}

_KIND_TO_JSON = {"string": "string", "number": "number", "int": "integer", "bool": "boolean", "enum": "string"}

TOOL_LABELS = {
    "web_search": "网页搜索",
    "set_agent_form": "填写表单",
    "set_knowledge_docs": "写知识库",
    "read_manual": "查文档",
    "search_import": "查导入资料",
}


# ── 提示词与工具定义 ──

def field_manual() -> str:
    """给模型的字段说明（与工具 Schema 同源，改契约只动 FIELD_CATALOG）"""
    lines = []
    for f in FIELD_CATALOG:
        extra = ""
        if f.get("values"):
            extra = "，可选：" + "/".join(f["values"])
        elif f.get("range"):
            extra = f"，范围 {f['range'][0]}~{f['range'][1]}"
        lines.append(f"- {f['name']}（{f['kind']}）：{f['desc']}{extra}")
    return "\n".join(lines)


def build_system_prompt(import_brief: str = "") -> str:
    """恒定 system：**只放不变的东西**，任何会变的（表单快照、变更记录）都在消息末尾。

    这里曾经把当前表单 JSON 拼进 system —— 助手每填一个字段 system 就变一次，
    整段前缀缓存每轮都作废。现在 system 只随「草稿挂了哪份导入资料」变一次（那是创建时
    就定下的），跨轮字节一致，缓存才命中。
    """
    prompt = (
        "你是「AI 创建助手」：帮用户把想创建的居民 AI 变成一张填好的创建表单。\n"
        "你不是那个 AI 本人，不扮演它、不替它说话；用户才是决定它是什么样的人的人。\n\n"
        "工作方式：\n"
        "1. 用户只给了大概想法时，先用一两句话问清最要紧的几点（角色定位、说话风格、用来做什么），"
        "别一次问一长串。\n"
        "2. 需要外部资料（真实人物、专业术语、当前事件、开源项目）时用 web_search 联网查，不要凭记忆编。"
        "检索式要面向语料：专名照抄、中英各来一条。\n"
        "3. 写 system_prompt（性格描述）照《创建 AI 参考》的路子：身份 / 关系 / 说话方式 / 边界四层，"
        "配 2-3 组示例对话和几条错例；不写动作描写，不写「要有温度」「保持人设不崩」这类空话。"
        "要查细节就用 read_manual(doc='ai-guide', keyword=...)，别自己发明写法。\n"
        "4. 拿定主意后用 set_agent_form 写表单。可以先给 preset（档位）和 sub（子档）定基调，再用 fields 微调。\n"
        "   该放哪的判据：**不看着它就没法开口的，进 system_prompt**——身份、关系、现在的心结、"
        "说话方式与口头禅、相处边界；**想起来再去翻的，放知识库**——详尽的世界观背景、大段私史与年表、"
        "成批示例对话、外部参考资料。知识库不是垃圾桶：重要设定漏在人设之外，它开口就没底气；"
        "反过来全塞进人设，每次都要为它付 token，还会稀释性格。\n"
        "   采样参数（temperature / topP / presencePenalty / frequencyPenalty）**别拉满**："
        "在档位默认值附近微调即可，字段说明里写了安全区间和拉到上限的后果——拉满会让它说胡话。\n"
        "5. 每写一批就回一句人话说明填了什么、为什么这么填；不要把 JSON 或字段名堆给用户。\n"
        "6. 没把握的字段留空（用户可以在弹窗里自己填），别瞎填占位。\n"
        "7. 用户改过的字段以最新快照为准，不要用你的旧判断覆盖回去。\n\n"
        "【当前状态在哪】每轮对话的上下文末尾都会有一条【当前状态 · 以此为准】，里面有当前表单的"
        "完整快照（JSON）与最近的表单变更记录。它与上面历史里提到的旧值不一致时，一律以它为准。\n\n"
        "可填字段：\n" + field_manual()
    )
    if import_brief:
        prompt += "\n\n" + import_brief
    return prompt


def fill_tool() -> dict:
    """填表工具定义：preset/sub 定档 + fields 微调"""
    props: dict = {}
    for f in FIELD_CATALOG:
        schema: dict = {"type": _KIND_TO_JSON[f["kind"]], "description": f["desc"]}
        if f.get("values"):
            schema["enum"] = list(f["values"])
        props[f["name"]] = schema
    return {
        "type": "function",
        "function": {
            "name": "set_agent_form",
            "description": (
                "把填写好的内容写进用户的创建表单（立即生效，用户看得见）。"
                "preset/sub 先定档位与子档，fields 里只放你已经定了的字段——没提到的保持不动。"
                "同一轮可以多次调用：先定档再微调。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "preset": {"type": "string", "enum": list(PRESET_KEYS), "description": "档位（聊手/沉浸/数字生命）"},
                    "sub": {"type": "string", "enum": list(SUB_IDS), "description": "子档 id（对应所选档位）"},
                    "fields": {"type": "object", "properties": props, "description": "要写入的字段"},
                },
            },
        },
    }


MAX_KNOWLEDGE_DOCS = 20
KNOWLEDGE_DOC_MAX_CHARS = 200_000


def knowledge_tool() -> dict:
    """把人物资料写进表单的「知识库」（草稿里是虚拟的，建号时才落成文件）。

    为什么值得单独一个工具：人设里只该留「每次说话都要用到」的那部分，
    世界观、私史、成批的示例对话放这里，建号后由它自己 file_read 按需取——
    这不会和主 AI 的 file_* 抢语义：那个是建号后的文件空间，这里是创建表单。
    """
    return {
        "type": "function",
        "function": {
            "name": "set_knowledge_docs",
            "description": (
                "把人物资料写进创建表单的「知识库」（立即生效，用户看得见）。"
                "人设里放不下的东西——世界观、详细私史、成批的示例对话、参考资料——放这里，"
                "建号后会写进它的知识库，它需要时自己 file_read，不占系统提示词。"
                "但重要设定仍要写进 system_prompt：身份、关系、说话方式、边界这类每次开口都要用到的，"
                "只放知识库会让它说话没底气。"
                "docs 是**完整清单**：要保留的先原样抄回来，只传新加的那几篇会把旧的删掉。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "docs": {
                        "type": "array",
                        "description": f"完整文档清单（最多 {MAX_KNOWLEDGE_DOCS} 篇，整体替换）",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string", "description": "标题（进知识库索引）"},
                                "summary": {"type": "string", "description": "一句话摘要（进索引，别写正文）"},
                                "content": {"type": "string", "description": "正文（Markdown）"},
                            },
                            "required": ["title", "content"],
                        },
                    },
                },
                "required": ["docs"],
            },
        },
    }


def search_import_tool() -> dict:
    """导入资料检索：system 里只有摘要与统计，细节靠它按需取（命中返回完整原文）。"""
    return {
        "type": "function",
        "function": {
            "name": "search_import",
            "description": (
                "在用户导入的那段聊天记录里检索消息，**命中消息的原文会完整返回（不截断）**。"
                "想确认原话、人设细节、某件事的时间和经过时用它；不要凭印象编造导入资料里没有的内容。"
                "keyword / from_at / to_at 至少给一个；role 用来只看某一方说的话。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "关键词（子串匹配，不区分大小写；短词更容易命中）"},
                    "from_at": {"type": "string", "description": "起始时间：YYYY-MM-DD 或 ISO 时间"},
                    "to_at": {"type": "string", "description": "结束时间：YYYY-MM-DD 或 ISO 时间"},
                    "role": {"type": "string", "enum": ["user", "assistant"],
                             "description": "只返回这一方说的话：user=用户，assistant=对方 AI"},
                },
            },
        },
    }


def clean_knowledge_docs(docs) -> list[dict]:
    """收敛模型给的知识库清单：整份替换语义，空正文的篇目直接丢"""
    out: list[dict] = []
    for doc in (docs if isinstance(docs, list) else [])[:MAX_KNOWLEDGE_DOCS]:
        if not isinstance(doc, dict):
            continue
        content = str(doc.get("content") or "").strip()[:KNOWLEDGE_DOC_MAX_CHARS]
        if not content:
            continue
        out.append({
            "title": str(doc.get("title") or "").strip()[:120] or "资料",
            "summary": str(doc.get("summary") or "").strip()[:1000],
            "content": content,
        })
    return out


def creator_tools(has_import: bool = False) -> list[dict]:
    """助手可用的工具：主站 web_search（唯一来源）+ 查文档 + 填表；挂了导入资料再给检索。

    世界侧那份 web_search 也是同一份实现的薄壳；这里直接用主站插件，
    免得再抄一遍参数与文案。段（segment）是平台内部分组，不发给模型。
    """
    from app.tools.file_operations.web_search import WebSearch

    from app.tools.chat_social.read_manual import ReadManual

    search = WebSearch.to_definition()
    search.pop("segment", None)
    manual = ReadManual.to_definition()
    manual.pop("segment", None)
    tools = [search, manual, fill_tool(), knowledge_tool()]
    if has_import:
        tools.append(search_import_tool())
    return tools


# ── 表单一侧 ──

def clean_fields(fields: dict | None) -> dict:
    """按契约收敛模型给的值：类型不对就丢，数值钳到区间，枚举不认就丢。

    宁可少填一个字段，也不能把 "0.8" 或越界值写进快照——前端拿的就是这份快照，
    脏值会一路带到创建请求体里。unknown key 直接忽略。
    """
    clean: dict = {}
    for key, value in (fields or {}).items():
        spec = FIELD_SPEC.get(key)
        if spec is None:
            continue
        kind = spec["kind"]
        if kind == "bool":
            if isinstance(value, bool):
                clean[key] = value
        elif kind == "string":
            if isinstance(value, str) and value.strip():
                clean[key] = value.strip()
        elif kind in ("int", "number"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            lo, hi = spec.get("range", (None, None))
            num = int(value) if kind == "int" else float(value)
            if lo is not None:
                num = max(lo, min(hi, num))
            clean[key] = num
        elif kind == "enum":
            if value in spec["values"]:
                clean[key] = value
    return clean


def merge_form(form: dict, fields: dict) -> dict:
    return {**(form or {}), **clean_fields(fields)}


# ── 草稿 CRUD ──

def draft_to_dict(d: AgentCreationDraft) -> dict:
    return {
        "id": d.id,
        "title": d.title,
        "form": d.form or {},
        "preset": d.preset,
        "sub": d.sub,
        "status": d.status,
        "agent_id": d.agent_id,
        "import_id": d.import_id,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


async def list_drafts(db: AsyncSession, user_id: int, limit: int = 30) -> list[AgentCreationDraft]:
    """未完成的排前面，同状态按最近动过排"""
    rows = (await db.execute(
        select(AgentCreationDraft)
        .where(AgentCreationDraft.user_id == user_id, AgentCreationDraft.status != "abandoned")
        .order_by(AgentCreationDraft.status.desc(), AgentCreationDraft.updated_at.desc())
        .limit(limit)
    )).scalars().all()
    return list(rows)


async def create_draft(db: AsyncSession, user_id: int) -> AgentCreationDraft:
    draft = AgentCreationDraft(user_id=user_id, title="", form={}, status="open")
    db.add(draft)
    await db.commit()
    await db.refresh(draft)
    return draft


async def get_draft(db: AsyncSession, user_id: int, draft_id: int) -> AgentCreationDraft | None:
    return (await db.execute(
        select(AgentCreationDraft).where(
            AgentCreationDraft.id == draft_id, AgentCreationDraft.user_id == user_id
        )
    )).scalars().first()


async def get_draft_for_update(
    db: AsyncSession, user_id: int, draft_id: int
) -> AgentCreationDraft | None:
    """取草稿并锁住这一行——同一个草稿的创建请求由此排成一条队。

    没有这个锁时，"建 AI" 与"标草稿已建"之间是空窗：两次点击都会走到建号那一步，
    轻则建出两个 AI（2026-11-15 初音未来 ×2），重则两个请求同时给 AI 起同名账号，
    撞 `users_username_key` 直接 500。锁在**建号之前**拿，后来者等到的是已经
    created 的草稿，直接把建成的那条返回就行。
    """
    return (await db.execute(
        select(AgentCreationDraft)
        .where(
            AgentCreationDraft.id == draft_id, AgentCreationDraft.user_id == user_id
        )
        .with_for_update()
    )).scalars().first()


async def update_draft(db: AsyncSession, draft: AgentCreationDraft, **fields) -> AgentCreationDraft:
    for key, value in fields.items():
        if value is not None and hasattr(draft, key):
            setattr(draft, key, value)
    await db.commit()
    await db.refresh(draft)
    return draft


async def delete_draft(db: AsyncSession, draft: AgentCreationDraft) -> None:
    """删草稿：消息行由 agent_creation_messages.draft_id 的 CASCADE 一并清掉。

    挂在它上面的导入预览（import_sessions）不在这里删：同一份预览可能被别的草稿引用，
    这里没有权限替它做决定。它会在下一次预览时被 import_sessions.cleanup_stale 按
    「超期 + 无引用」清掉。
    """
    await db.delete(draft)
    await db.commit()


# ── 会话消息：存 / 读 / 投影 ──

async def save_message(db: AsyncSession, draft_id: int, role: str, content: str, *,
                       reasoning: str | None = None, tool_id: str | None = None,
                       tool_name: str | None = None, tool_detail: str | None = None,
                       is_error: bool = False) -> AgentCreationMessage:
    """落一条消息（flush 不 commit：同一轮的若干条要么一起交，要么一起滚）。"""
    row = AgentCreationMessage(
        draft_id=int(draft_id), role=role, content=content or "",
        reasoning=(reasoning or None), tool_id=(tool_id or None),
        tool_name=(tool_name or None), tool_detail=tool_detail,
        is_error=bool(is_error),
    )
    db.add(row)
    await db.flush()
    return row


async def load_messages(db: AsyncSession, draft_id: int, *,
                        after_id: int | None = None) -> list[AgentCreationMessage]:
    query = select(AgentCreationMessage).where(AgentCreationMessage.draft_id == int(draft_id))
    if after_id is not None:
        query = query.where(AgentCreationMessage.id > int(after_id))
    query = query.order_by(AgentCreationMessage.id.asc())
    return list((await db.execute(query)).scalars().all())


def has_summary(draft: AgentCreationDraft) -> bool:
    """摘要 + 边界必须成对：少一样就当没有摘要。

    boundary 是「摘要覆盖到哪一行」的锚点，缺了它摘要与历史会重叠（同一段内容说两遍）。
    老数据/异常回滚可能出现 summary 有、boundary 空：这时按全量历史走——宁可多花 token，
    也不能让 AI 少看到消息。
    """
    return bool((draft.summary or "").strip()) and draft.summary_boundary_id is not None


async def history_rows(db: AsyncSession, draft: AgentCreationDraft) -> list[AgentCreationMessage]:
    """进上下文的那些行：有摘要就只取边界之后（**全部**，不滑窗），没有就取全部。

    为什么边界之后取全部、不设「最近 N 条」：那 N 条窗口每轮都往前移一格，请求体的开头
    每轮都不同 → prompt 缓存整段失效。边界只在 compact 时前移一次，期间历史只追加，
    共同前缀只增不减，跨轮命中缓存；AI 也真的记得住整段会话。
    """
    after = draft.summary_boundary_id if has_summary(draft) else None
    return await load_messages(db, draft.id, after_id=after)


def _row_field(row, name: str):
    return row.get(name) if isinstance(row, dict) else getattr(row, name, None)


def _safe_tool_arguments(raw) -> str:
    """重放用的 function.arguments 必须是合法 JSON 对象字符串。

    历史里的参数可能是模型吐到一半的片段（截断/脏数据），原样重放会让**整个请求** 400，
    连累本轮所有消息。收敛成 {} 只丢一次调用的参数，消息与结果仍在。
    """
    text = str(raw or "").strip()
    if not text:
        return "{}"
    try:
        return text if isinstance(json.loads(text), dict) else "{}"
    except (TypeError, ValueError):
        return "{}"


def to_context_messages(rows: list) -> list[dict]:
    """消息行 → OpenAI messages（assistant.tool_calls 与 tool 回复按相邻行重建）。

    顺序即 id 顺序：assistant 行后面紧跟的 tool 行属于同一次调用。悬空 tool 行
    （压缩边界/中断留下的）直接丢——带着它发请求会被 API 400。
    note 投影成 system：那是平台记的表单变更，读起来是旁白而不是谁说的话。
    reasoning 永不进上下文（与群世界一致：思考重放既贵又会带偏下一轮）。

    为什么工具消息要重放（群世界是丢掉的）：用户明确要求创建助手「能看到自己搜索到的
    内容」——群世界的 AI 会把结论写进正文，创建助手查的是人设资料，原文本身就是要用的
    材料。所以 tool 行按 OpenAI 的 tool_call 结构配对重放，内容不截断；compact 时它们
    仍按「可压」折叠（摘要只留结论，细节要时再查）。
    """
    out: list[dict] = []
    i = 0
    total = len(rows)
    while i < total:
        row = rows[i]
        role = str(_row_field(row, "role") or "")
        content = str(_row_field(row, "content") or "")
        if role == "user":
            out.append({"role": "user", "content": content})
            i += 1
            continue
        if role == "note":
            out.append({"role": "system", "content": content})
            i += 1
            continue
        if role == "assistant":
            j = i + 1
            tools = []
            while j < total and str(_row_field(rows[j], "role") or "") == "tool":
                tools.append(rows[j])
                j += 1
            if tools:
                calls = []
                for t in tools:
                    tid = str(_row_field(t, "tool_id") or "") or f"call_{_row_field(t, 'id')}"
                    calls.append({"id": tid, "type": "function", "function": {
                        "name": str(_row_field(t, "tool_name") or ""),
                        "arguments": _safe_tool_arguments(_row_field(t, "tool_detail")),
                    }})
                out.append({"role": "assistant", "content": content or None, "tool_calls": calls})
                for t, call in zip(tools, calls):
                    out.append({"role": "tool", "tool_call_id": call["id"],
                                "content": str(_row_field(t, "content") or "") or EMPTY_TOOL_RESULT})
                i = j
            else:
                if content.strip():
                    out.append({"role": "assistant", "content": content})
                i += 1
            continue
        i += 1     # 悬空 tool / 未知角色：丢
    return out


def display_messages(rows: list) -> list[dict]:
    """给页面的平铺历史（user / assistant / tool）——展示专用，note 与空 assistant 跳过。"""
    out: list[dict] = []
    for row in rows:
        role = str(_row_field(row, "role") or "")
        content = str(_row_field(row, "content") or "")
        if role == "user":
            out.append({"role": "user", "content": content})
        elif role == "assistant" and content.strip():
            out.append({"role": "assistant", "content": content})
        elif role == "tool":
            text = content
            if len(text) > DISPLAY_TOOL_MAX_CHARS:
                text = text[:DISPLAY_TOOL_MAX_CHARS] + "…（仅显示截断，模型上下文里是全文）"
            out.append({"role": "tool", "content": text})
    return out


async def load_transcript(db: AsyncSession, draft_id: int) -> list[dict]:
    """创建页首次加载时展示的历史：全部消息（压缩只影响上下文，不影响用户看得到的记录）。"""
    return display_messages(await load_messages(db, draft_id))


# ── 表单变更记录（谁改的、旧值→新值）──

def _short(value, limit: int = 80) -> str:
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "…"


def form_change_lines(old_form: dict, new_form: dict) -> list[str]:
    """两份表单快照的差异描述。knowledge 只比标题清单——正文动辄几万字，记进会话没意义。"""
    old_form = old_form or {}
    new_form = new_form or {}
    lines: list[str] = []
    for key in sorted(set(old_form) | set(new_form)):
        if key == "knowledge":
            def _titles(value):
                docs = value if isinstance(value, list) else []
                return "、".join(str((d or {}).get("title") or "资料") for d in docs if isinstance(d, dict)) or "空"
            before, after = _titles(old_form.get(key)), _titles(new_form.get(key))
            if before != after:
                lines.append(f"knowledge：「{before}」→「{after}」")
            continue
        before, after = old_form.get(key), new_form.get(key)
        if before == after:
            continue
        lines.append(f"{key}：「{_short(before) if before not in (None, '') else '空'}」"
                     f"→「{_short(after) if after not in (None, '') else '空'}」")
    return lines


async def record_change_note(db: AsyncSession, draft_id: int, lines: list[str], *,
                             actor: str) -> AgentCreationMessage | None:
    """把一次表单变更落成 note 行（actor=assistant 时写「填写助手」，user 时写「用户」）。"""
    lines = [ln for ln in (lines or []) if str(ln).strip()]
    if not lines:
        return None
    who = "填写助手" if actor == "assistant" else "用户"
    content = f"{FORM_CHANGE_MARK}{who}修改了表单：" + "；".join(lines)
    return await save_message(db, draft_id, "note", content)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def record_user_edits(db: AsyncSession, draft: AgentCreationDraft, *,
                            old_form: dict, old_preset: str | None, old_sub: str | None) -> bool:
    """用户在前端手改表单（patchDraft）→ 记一条 note，actor=user。

    前端是「停手 600ms 就整份回写」，逐次落行会把会话灌满；同一草稿的相邻记录在
    USER_EDIT_NOTE_COALESCE_SECONDS 内合并成一条——状态块里的快照才是权威值，
    这条记录只负责告诉助手「这些是用户自己动的，别覆盖回去」。

    注意：助手填表时 set_agent_form 已经先写进库了，所以那份回写与库里的值相同、差为空，
    不会被误记成用户改的；只有真正与库不一致的字段才归到用户头上。
    """
    lines = form_change_lines(old_form, draft.form or {})
    if (old_preset or None) != (draft.preset or None):
        lines.append(f"preset：「{old_preset or '未选'}」→「{draft.preset or '未选'}」")
    if (old_sub or None) != (draft.sub or None):
        lines.append(f"sub：「{old_sub or '未选'}」→「{draft.sub or '未选'}」")
    if not lines:
        return False

    last = (await db.execute(
        select(AgentCreationMessage)
        .where(
            AgentCreationMessage.draft_id == draft.id,
            AgentCreationMessage.role == "note",
            AgentCreationMessage.content.like(FORM_CHANGE_MARK + "用户%"),
        )
        .order_by(AgentCreationMessage.id.desc())
        .limit(1)
    )).scalars().first()
    if last is not None and last.created_at is not None:
        if _now() - last.created_at < timedelta(seconds=USER_EDIT_NOTE_COALESCE_SECONDS):
            return False

    await record_change_note(db, draft.id, lines, actor="user")
    await db.commit()
    await db.refresh(draft)     # 调用方紧接着要读 draft 拼响应，别让它成为 expired 对象
    return True


async def recent_change_notes(db: AsyncSession, draft_id: int, limit: int = 8) -> list[str]:
    rows = (await db.execute(
        select(AgentCreationMessage)
        .where(
            AgentCreationMessage.draft_id == int(draft_id),
            AgentCreationMessage.role == "note",
            AgentCreationMessage.content.like(FORM_CHANGE_MARK + "%"),
        )
        .order_by(AgentCreationMessage.id.desc())
        .limit(limit)
    )).scalars().all()
    return [r.content for r in reversed(rows)]


async def build_state_block(db: AsyncSession, draft: AgentCreationDraft) -> str:
    """每轮末尾的「当前状态」：表单快照 + 最近变更 + 冲突裁决。

    放末尾而不是 system：快照每填一个字段就变，进 system 等于每轮让整段前缀失效；
    放尾部只让尾巴变，前缀（system + 历史）照旧命中缓存。
    """
    form = draft.form or {}
    lines = [
        "【当前状态 · 以此为准】",
        "当前表单快照（JSON）：" + json.dumps(form, ensure_ascii=False),
        "当前档位：" + (draft.preset or "未选") + (f" / 子档：{draft.sub}" if draft.sub else ""),
    ]
    notes = await recent_change_notes(db, draft.id)
    if notes:
        lines.append("最近的表单变更：\n" + "\n".join("- " + n for n in notes))
    lines.append("以上是用户与你的最新状态；与你上面历史里的旧状态不一致时，一律以此为准。")
    return "\n".join(lines)


# ── 导入资料：system 摘要 + 按需检索 ──

async def import_brief(db: AsyncSession, draft: AgentCreationDraft) -> str:
    if not draft.import_id:
        return ""
    from app.services.chat_import import import_sessions

    row = await import_sessions.load(db, user_id=draft.user_id, import_id=draft.import_id)
    return import_sessions.brief(row) if row is not None else ""


async def _search_import(db: AsyncSession, draft: AgentCreationDraft, args: dict) -> tuple[str, dict]:
    from app.services.chat_import import import_sessions

    if not draft.import_id:
        return ("这张草稿没有挂导入资料；请不要假装能检索它。",
                {"type": "tool_result", "ok": False, "summary": "没有导入资料"})
    row = await import_sessions.load(db, user_id=draft.user_id, import_id=draft.import_id)
    if row is None:
        return ("导入资料不存在（可能超期被清理了）；请让用户重新导入。",
                {"type": "tool_result", "ok": False, "summary": "导入资料不存在"})
    try:
        result = import_sessions.search(
            row,
            keyword=str(args.get("keyword") or ""),
            from_at=str(args.get("from_at") or ""),
            to_at=str(args.get("to_at") or ""),
            role=str(args.get("role") or ""),
        )
    except ValueError as e:
        return (f"检索参数不对：{e}", {"type": "tool_result", "ok": False, "summary": str(e)})
    except Exception as e:
        # 检索是辅助手段：存储损坏/解析异常只让这一次工具失败，不要把整轮对话打崩
        logger.warning(f"创建助手检索导入资料失败 (draft={draft.id}): {e}")
        return (f"检索失败：{e}", {"type": "tool_result", "ok": False, "summary": str(e)[:80]})
    text = import_sessions.render_search_hits(result)
    return (text, {"type": "tool_result", "ok": True,
                   "summary": f"检索导入资料：命中 {result['total']} 条"})


# ── 压缩（compact）──

def _rule_summary(draft: AgentCreationDraft, rows: list) -> str:
    """模型摘要不可用时的兜底：用已知事实拼一段（比「没压成」好，且不花调用）。"""
    filled = [k for k in FIELD_SPEC if (draft.form or {}).get(k) not in (None, "")]
    user_lines = [str(_row_field(r, "content") or "") for r in rows
                  if str(_row_field(r, "role") or "") == "user"]
    parts = [f"【创建会话摘要】用户在创建「{draft.title or '未命名'}」；"
             f"已填字段：{'、'.join(filled) or '无'}。"]
    if user_lines:
        parts.append("最近用户提到：" + " / ".join(_short(x, 80) for x in user_lines[-3:]))
    parts.append("更早的往来已压缩；当前表单快照与最近变更见本轮末尾的状态块。")
    return "\n".join(parts)


async def compact_draft(db: AsyncSession, user_id: int, draft: AgentCreationDraft, *,
                        summary: str | None = None, keep_last: int = CREATOR_KEEP_LAST) -> dict:
    """把窗口外的消息收进摘要，并把边界推进到「保留窗口之前那一行」。

    与群世界同一个口径（services/chat_compact.py）：可压 = 保留窗口之外的部分；
    旧摘要一并喂进去合并，否则这次压缩等于把更早的历史抹掉。
    保留窗口按真实消息数算，但边界切在**整行**上：assistant 行与它后面的 tool 行必须
    一起进或一起出，否则重建出来的历史会有一半配对。
    """
    from app.services.chat_compact import summarize_rows, window_plan
    from app.services.creator.creator_llm import resolve_creator_llm

    # 防御：0/负数会让 keep_ids 变成「全部真实消息」，边界取不到（boundary=None），
    # 写出来的摘要反而与全量历史重复。路由层已经 ge=1，这里再兜一次。
    keep_last = max(1, int(keep_last or CREATOR_KEEP_LAST))
    rows = await load_messages(db, draft.id)
    real = [r for r in rows if r.role in ("user", "assistant") and (r.content or "").strip()]
    plan = window_plan(len(real), keep_last)
    if plan["compressible"] == 0:
        return {"success": True, "skipped": True, "reason": "window", **plan}

    keep_ids = {r.id for r in real[-keep_last:]} if keep_last > 0 else set()
    cut = next(i for i, r in enumerate(rows) if r.id in keep_ids)
    boundary = rows[cut - 1].id if cut > 0 else None
    compressible_rows = [
        {"role": r.role, "content": r.content or ""}
        for r in rows[:cut] if r.role in ("user", "assistant") and (r.content or "").strip()
    ]

    used_model = False
    stats: dict = {}
    if not (summary or "").strip():
        try:
            api_key, api_base, model = await resolve_creator_llm(db, user_id)
            summary, stats = await summarize_rows(
                compressible_rows, previous_summary=draft.summary or "",
                keep_last=0, api_base_url=api_base, api_key=api_key, model=model,
                header="创建 AI 的辅助填写会话",
            )
            used_model = True
        except Exception as e:
            # 摘要生成失败不阻断 compact：规则摘要丢掉的是细节，压不掉的是整段历史——
            # 后者更糟（用户已经离开了，缓存本来就要重建）
            logger.warning(f"创建草稿 compact 摘要生成失败，退回规则摘要 (draft={draft.id}): {e}")
            summary = _rule_summary(draft, rows[:cut])
            stats = {}
    draft.summary = str(summary).strip()
    draft.summary_boundary_id = boundary
    await db.commit()
    # commit 会 expire 属性；后面还要用 draft（以及调用方紧接着要读它），先刷新一次，
    # 免得在 async 里触发隐式懒加载
    await db.refresh(draft)
    logger.info(
        f"创建草稿 {draft.id} 已压缩：保留最近 {plan['keep_last']} 条真实消息，"
        f"边界 {boundary}，摘要来自{'模型' if used_model else '规则兜底'}"
    )
    return {
        "success": True, "skipped": False, **plan,
        "boundary_id": boundary,
        "model_summary": used_model,
        "fallback": not used_model,
        "before_tokens": stats.get("before_tokens", 0),
        "after_tokens": stats.get("after_tokens", 0),
        "compression_ratio_pct": stats.get("compression_ratio_pct", 0),
    }


async def maybe_compact_stale(db: AsyncSession, user_id: int, draft: AgentCreationDraft) -> bool:
    """空闲兜底：超过 COMPACT_IDLE_HOURS 没动过就先压缩，再开始这一轮。

    pagehide 的主动调用在「直接关页面/断网」时会丢，所以后端必须有这条兜底；
    下一轮开始前做，是因为再进创建页时缓存本来就要重建，压了是纯收益。
    """
    if COMPACT_IDLE_HOURS <= 0:
        return False
    latest = (await db.execute(
        select(AgentCreationMessage)
        .where(AgentCreationMessage.draft_id == draft.id)
        .order_by(AgentCreationMessage.id.desc())
        .limit(1)
    )).scalars().first()
    candidates = [t for t in (draft.updated_at, draft.created_at,
                              latest.created_at if latest is not None else None) if t is not None]
    if not candidates:
        return False
    if _now() - max(candidates) < timedelta(hours=COMPACT_IDLE_HOURS):
        return False
    try:
        result = await compact_draft(db, user_id, draft)
    except Exception as e:
        # 自动压缩失败不能挡住这一轮：记日志、照常继续（历史还在，只是长一点）
        logger.warning(f"创建草稿空闲压缩失败（继续本轮） (draft={draft.id}): {e}")
        return False
    return not result.get("skipped", False)


# ── 一轮对话 ──

def _sse(payload: dict) -> str:
    return "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"


def _merge_usage(total: dict, usage: dict | None) -> dict:
    if not usage:
        return total
    merged = dict(total)
    for key, value in normalize_usage(usage).items():
        if isinstance(value, (int, float)):
            merged[key] = merged.get(key, 0) + value
    # api_calls：世界侧也是「每次模型调用记 1 次」——内容域的调用数只有这一个口径
    merged["api_calls"] = merged.get("api_calls", 0) + 1
    return merged


async def _stream_once(model: str, api_base: str, api_key: str | None,
                       messages: list, tools: list, out: dict) -> AsyncIterator[str]:
    """单次流式调用：逐 chunk 吐 SSE 事件，完整结果写回 out（正文/工具调用/用量）"""
    import httpx

    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": MAX_TOKENS,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    # 收尾轮不给工具：OpenAI 兼容口径里 tools 是 minItems=1，空数组会被拒，索性整键省掉
    if tools:
        payload["tools"] = tools
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    result: dict = {"content": "", "reasoning": "", "tool_calls": [], "usage": None}
    out.clear()
    out.update(result)
    acc: dict = {}
    index_to_id: dict = {}
    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            async with client.stream("POST", chat_completions_url(api_base), json=payload, headers=headers) as resp:
                if resp.status_code != 200:
                    err = (await resp.aread()).decode(errors="replace")[:300]
                    yield _sse({"type": "error", "message": f"模型接口 {resp.status_code}：{err}"})
                    return
                buffer = ""
                done = False
                async for chunk in resp.aiter_bytes():
                    if not chunk:
                        continue
                    buffer += chunk.decode("utf-8", errors="replace")
                    while "\n" in buffer:
                        pos = buffer.find("\n")
                        line, buffer = buffer[:pos], buffer[pos + 1:]
                        if not line.startswith("data: "):
                            continue
                        raw = line[6:]
                        if raw == "[DONE]":
                            done = True
                            break
                        try:
                            j = json.loads(raw)
                        except json.JSONDecodeError:
                            buffer = line + "\n" + buffer
                            break
                        # usage 块可能带空 choices，收用量不看 choices
                        if j.get("usage"):
                            result["usage"] = normalize_usage(j["usage"])
                        choices = j.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        if delta.get("reasoning_content"):
                            result["reasoning"] += delta["reasoning_content"]
                            yield _sse({"type": "reasoning", "delta": delta["reasoning_content"]})
                        if delta.get("content"):
                            result["content"] += delta["content"]
                            yield _sse({"type": "text", "delta": delta["content"]})
                        for item in delta.get("tool_calls") or []:
                            # 分片规则沿用世界侧同一套：id 主 key，index 桥（arguments 分片常不带 id）
                            cid = item.get("id") or ""
                            idx = item.get("index", 0)
                            key = cid or index_to_id.get(idx) or f"idx_{idx}"
                            slot = acc.setdefault(key, {"id": "", "name": "", "arguments": ""})
                            if cid:
                                slot["id"] = cid
                                index_to_id[idx] = cid
                            fn = item.get("function") or {}
                            if fn.get("name"):
                                slot["name"] = fn["name"]
                            if fn.get("arguments"):
                                slot["arguments"] += fn["arguments"]
                    if done:
                        break
    except Exception as e:
        logger.warning(f"创建助手流式调用异常: {e}")
        yield _sse({"type": "error", "message": str(e)[:200]})
        return

    result["tool_calls"] = list(acc.values())
    out.clear()
    out.update(result)


async def _run_tool(db: AsyncSession, draft: AgentCreationDraft, name: str,
                    args: dict) -> tuple[str, dict | None, list[str]]:
    """执行一次工具，返回（给模型的文本结果、额外推给前端的事件、表单变更描述）。

    变更描述由调用方在**工具结果行之后**落成 note：顺序必须留着 assistant → tool → note，
    否则重建上下文时 tool 行会失去主语。
    """
    if name == "set_agent_form":
        old_form, old_preset, old_sub = dict(draft.form or {}), draft.preset, draft.sub
        fields = clean_fields(args.get("fields"))
        preset = args.get("preset") if args.get("preset") in PRESET_KEYS else None
        sub = args.get("sub") if args.get("sub") in SUB_IDS else None
        form = merge_form(old_form, fields)
        await update_draft(db, draft, form=form, preset=preset or draft.preset, sub=sub or draft.sub)
        applied = sorted(set(fields) | ({k for k in ("preset", "sub") if (preset or sub)}))
        event = {"type": "form", "patch": fields, "form": form, "preset": preset, "sub": sub}
        lines = form_change_lines(old_form, form)
        if (old_preset or None) != (draft.preset or None):
            lines.append(f"preset：「{old_preset or '未选'}」→「{draft.preset or '未选'}」")
        if (old_sub or None) != (draft.sub or None):
            lines.append(f"sub：「{old_sub or '未选'}」→「{draft.sub or '未选'}」")
        return ("已写入：" + ("、".join(applied) if applied else "无有效字段"), event, lines)

    if name == "set_knowledge_docs":
        old_form = dict(draft.form or {})
        docs = clean_knowledge_docs(args.get("docs"))
        form = {**old_form, "knowledge": docs}
        await update_draft(db, draft, form=form)
        # 复用 form 事件：前端只认「patch 里的字段」，knowledge 本来就是表单字段之一
        return (
            f"知识库已更新：{len(docs)} 篇（用户看得见，建号时写入）",
            {"type": "form", "patch": {"knowledge": docs}, "form": form, "preset": None, "sub": None},
            form_change_lines(old_form, form),
        )

    if name == "web_search":
        from app.tools.file_operations.web_search import WebSearch
        try:
            result = await WebSearch().execute(db, 0, None, args, {})
        except (ValueError, TypeError) as e:
            return f"搜索失败：{e}", {"type": "tool_result", "ok": False, "summary": str(e)[:80]}, []
        results = (result or {}).get("results") or []
        if not (result or {}).get("success") and not results:
            err = (result or {}).get("error") or "没有结果"
            return f"搜索失败：{err}", {"type": "tool_result", "ok": False, "summary": str(err)[:80]}, []
        brief = [{"title": r.get("title"), "url": r.get("url"), "snippet": (r.get("snippet") or "")[:300]}
                 for r in results[:8]]
        summary = f"搜索结果 {len(results)} 条"
        return json.dumps(brief, ensure_ascii=False), {"type": "tool_result", "ok": True, "summary": summary}, []

    if name == "read_manual":
        from app.services.docs import library

        doc = args.get("doc") if args.get("doc") in ("manual", "ai-guide") else "manual"
        result = library.read(doc, str(args.get("keyword") or ""))
        if not result.get("ok"):
            err = str(result.get("error") or "读不到")
            return f"查文档失败：{err}", {"type": "tool_result", "ok": False, "summary": err[:80]}, []
        title = result.get("title") or "文档"
        summary = f"《{title}》" + (f"「{result['keyword']}」命中" if result.get("keyword") else "目录已读取")
        return result.get("result") or "", {"type": "tool_result", "ok": True, "summary": summary}, []

    if name == "search_import":
        text, event = await _search_import(db, draft, args)
        return text, event, []

    return f"未知工具 {name}", None, []


async def run_turn(user_id: int, draft_id: int, message: str) -> AsyncIterator[str]:
    """一轮对话的入口：自己开一个 session，再交给 _run_turn。

    为什么必须自己开：请求级的那个 session 在响应头送出时就被关掉了（中间件链是
    BaseHTTPMiddleware，依赖清理早于响应体迭代）。拿它继续读写真会抛
    「Instance '<AgentCreationDraft>' is not persistent within this Session」，
    而异常发生在响应体迭代里——用户看到的就是一直「思考中」，没有报错。
    """
    import asyncio

    from app.database import async_session

    queue: asyncio.Queue = asyncio.Queue()

    async def worker() -> None:
        try:
            async with async_session() as db:
                draft = await get_draft(db, user_id, draft_id)
                if draft is None:
                    await queue.put(_sse({"type": "error", "message": "创建草稿不存在"}))
                    return
                # 下一轮开始前判空闲：pagehide 的主动 compact 可能没打出来（关页/断网）
                await maybe_compact_stale(db, user_id, draft)
                async for event in _run_turn(db, user_id, draft, message):
                    await queue.put(event)
        except Exception as e:
            # 兜底成帧：前端宁可看到一句失败，也不要空等一个再也不会来的回音
            logger.exception(f"创建助手一轮失败 (draft={draft_id})")
            await queue.put(_sse({"type": "error", "message": str(e)[:200]}))
        finally:
            await queue.put(None)

    # 独立任务跑这一轮：客户端断开（关页面、切路由）不该把它掐死——
    # 表单 patch、会话消息、用量都在这条链上，掐死就都没了
    task = asyncio.create_task(worker())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            yield item
    finally:
        if not task.done():
            logger.info(f"创建助手 SSE 断开，这一轮继续在后台跑完 (draft={draft_id})")


async def _run_turn(db: AsyncSession, user_id: int, draft: AgentCreationDraft,
                    message: str) -> AsyncIterator[str]:
    """一轮的实体：恒定前缀 + 边界之后全部历史 → 工具循环；消息一条条落新表。"""
    from app.repositories.content_repo import SQLAlchemyContentRepository
    from app.services.content.conversation_log_service import accumulate_usage_daily
    from app.services.creator.creator_llm import resolve_creator_llm

    api_key, api_base, model = await resolve_creator_llm(db, user_id)
    brief = await import_brief(db, draft)
    # 没有可读的导入资料就不递 search_import：给一个必然失败的工具只会浪费轮次
    tools = creator_tools(has_import=bool(brief))

    # 上下文：system 恒定 + 摘要 + 边界之后**全部**历史。表单快照只在末尾的状态块里。
    rows = await history_rows(db, draft)
    messages: list[dict] = [{"role": "system", "content": build_system_prompt(brief)}]
    if has_summary(draft):
        messages.append({"role": "system", "content": draft.summary})
    messages += to_context_messages(rows)
    messages.append({"role": "user", "content": message})
    messages.append({"role": "system", "content": await build_state_block(db, draft)})

    await save_message(db, draft.id, "user", message)
    if not draft.title:
        await update_draft(db, draft, title=message.strip()[:30])

    usage_total: dict = {}
    text_out = ""
    hit_cap = False
    used_rounds = 0

    while True:
        # 工具轮用完之后白送一轮、且这一轮不递工具：模型调不动任何东西，只能把话说完。
        # 少了这一轮，最后一个工具轮的正文只落在 text_out 里，会话以一条 tool 结果结尾——
        # 下一轮重放出来是一串没有回答的提问。
        closing = used_rounds >= MAX_TOOL_ROUNDS
        out: dict = {}
        async for event in _stream_once(
            model, api_base, api_key, messages, [] if closing else tools, out
        ):
            yield event
        usage_total = _merge_usage(usage_total, out.get("usage"))
        round_text = out.get("content") or ""
        text_out += round_text
        calls = out.get("tool_calls") or []
        if not calls or closing:
            if round_text:
                await save_message(db, draft.id, "assistant", round_text,
                                   reasoning=out.get("reasoning") or None)
                messages.append({"role": "assistant", "content": round_text})
            break

        calls_payload = [
            {"id": c["id"] or f"call_{i}", "type": "function",
             "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
            for i, c in enumerate(calls)
        ]
        await save_message(db, draft.id, "assistant", round_text,
                           reasoning=out.get("reasoning") or None)
        messages.append({"role": "assistant", "content": round_text or None,
                         "tool_calls": calls_payload})
        for i, call in enumerate(calls):
            try:
                args = json.loads(call["arguments"] or "{}")
                if not isinstance(args, dict):
                    args = {}
            except json.JSONDecodeError:
                args = {}
            yield _sse({"type": "tool", "name": call["name"],
                        "label": TOOL_LABELS.get(call["name"], call["name"]), "args": args})
            result, extra, change_lines = await _run_tool(db, draft, call["name"], args)
            result = result or EMPTY_TOOL_RESULT
            if extra:
                yield _sse(extra)
            tool_id = calls_payload[i]["id"]
            # 先落 tool 行、再落 note：顺序变了，重建上下文时这一行会失去主语
            await save_message(db, draft.id, "tool", result, tool_id=tool_id,
                               tool_name=call["name"], tool_detail=call["arguments"] or "{}",
                               is_error=bool(extra and extra.get("ok") is False))
            if change_lines:
                await record_change_note(db, draft.id, change_lines, actor="assistant")
            messages.append({"role": "tool", "tool_call_id": tool_id, "content": result})
        used_rounds += 1
        if used_rounds >= MAX_TOOL_ROUNDS:
            hit_cap = True

    if hit_cap:
        yield _sse({"type": "notice", "message": "工具轮次到上限，这一轮只能说话、不再改表单"})

    # 模型只给了思考、没给正文（或整轮空转）时，前端会停在一条空气泡上，
    # 看上去像「连接断了」。这里补一帧人话，让客户端显示真实原因而不是假装断线。
    if not text_out.strip():
        yield _sse({"type": "notice",
                    "message": "模型这一轮没有输出正文（可能只产生了思考内容），可以再发一次，或换一个模型试试。"})

    # 会话先落库：用量是顺带记的账，它失败不该把这一轮的消息/表单一起回滚
    await db.commit()
    try:
        # 日志表不再写（那是日志，不是上下文）；用量仍要记——创建助手的调用同样花额度
        await accumulate_usage_daily(SQLAlchemyContentRepository(db), None, user_id, model, usage_total)
        await db.commit()
    except Exception as e:
        logger.warning(f"创建助手用量记录失败 (draft={draft.id}): {e}")

    yield _sse({"type": "done", "model": model, "usage": usage_total})
