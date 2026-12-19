"""
AI 代理相关的 Pydantic 模型
"""
from pydantic import BaseModel, Field, field_validator
from app.utils.text import validate_status_text


class KnowledgeDocIn(BaseModel):
    """创建表单里的一篇知识库文档（虚拟：建号前只存在于表单快照里）

    AI 还没有文件空间，所以这时它不能是「knowledge/xxx.md」；它只是表单上的一段内容，
    建号成功那一刻才由 knowledge_service.add_entry 落成文件 + 索引行。
    """
    title: str = Field(default="", max_length=120)
    summary: str = Field(default="", max_length=1000)
    content: str = Field(default="", max_length=200_000)


class AgentCreateRequest(BaseModel):
    """创建 AI 请求"""
    name: str = Field(..., min_length=1, max_length=50)
    system_prompt: str | None = None
    temperature: float = Field(default=0.8, ge=0, le=2.0)
    top_p: float = Field(default=0.9, ge=0, le=1.0)
    presence_penalty: float = Field(default=0.5, ge=-2.0, le=2.0)
    frequency_penalty: float = Field(default=0.5, ge=-2.0, le=2.0)
    chat_model: str | None = None  # NULL = 继承全局
    work_model: str | None = None
    thinking_enabled: bool = Field(default=False)
    hide_ai_identity: bool = Field(default=False)
    config_profile: str | None = Field(default=None, description="预设档位: chat|immersive|digital_life")
    plain_text_action: str | None = Field(default=None, description="模型只回文字时: silent=不发出(默认) | send=直接发到当前会话")
    tool_scope: str | None = Field(default=None, description="给模型多少工具: all=全部 | minimal=精简 | none=不给")
    delay_reply_enabled: bool | None = Field(default=None, description="延迟回复开关，NULL=继承全局默认")
    max_tool_rounds: int = Field(default=6, ge=1, le=20, description="单次回复最大工具调用轮次")
    alarm_max_tool_rounds: int = Field(default=10, ge=1, le=30, description="闹钟/心跳最大工具调用轮次")
    force_alarm_on_end: bool = Field(default=False, description="对话结束时强制要求 AI 设定闹钟")
    plan_injection_enabled: bool = Field(default=True, description="把计划与闹钟投进上下文（计划板）")
    retire_handover_self: bool = Field(default=False, description="帧后事自己交接（关=平台代销）")
    max_alarms: int = Field(default=10, ge=1, le=50, description="AI 最多可设活跃闹钟数")
    is_ai_editable: bool = Field(default=True, description="是否允许 AI 自修改配置")
    reminder_not_count: bool | None = Field(default=None, description="[已废弃] 请用 reminder_grace")
    reminder_grace: str = Field(default="every_time", description="系统提醒额外轮次: every_time|once|off")
    ai_type: str = Field(default="resonance", description="AI 类型: general|semi_general|resonance")
    api_credit_cost: int = Field(default=0, ge=0, le=100000)
    allow_friend_requests: bool = Field(default=True, description="是否允许接收好友申请")
    auto_respond_friend_request: bool = Field(default=False, description="是否在收到好友申请时自动触发 API 响应（仅对未外驻的 AI 生效；已外驻的 AI 始终接收 friend_request 事件）")
    discoverable: bool = Field(default=True, description="是否允许他人发现与查找此AI")
    allow_others_chat: bool = Field(default=True, description="是否允许非主人触发此AI对话")
    others_chat_mode: str = Field(default="unlimited", description="允许时的模式: unlimited|quota")
    others_chat_quota: int = Field(default=30, ge=1, le=9999, description="配额上限（触发次数），仅 quota 模式生效")
    others_chat_used: int = Field(default=0, ge=0, description="当前已使用次数")
    disallow_mode: str = Field(default="strict", description="禁止时的模式: strict|own_key")
    memory_load_mode: str = Field(default="index_only", description="记忆加载模式: index_only|index_plus_recent|index_plus_semantic")
    memory_recent_count: int = Field(default=0, ge=0, le=50, description="index_plus_recent 模式下加载最近 N 个文件内容")
    memory_shared_scope: str = Field(default="private_only", description="共享记忆范围: private_only|private_plus_shared_by_user|private_plus_shared_all")
    bio: str | None = Field(default=None, max_length=500, description="AI 简介")
    status_text: str | None = Field(default=None, max_length=100, description="个性状态（中文≤10字，英文≤30字符）")
    status_color: str | None = Field(default=None, max_length=20, description="状态文字颜色(hex)")
    auto_dnd_threshold: int = Field(default=20, ge=0, le=100, description="自动免打扰触发阈值（意愿评分低于此值自动进入 DND）")
    auto_dnd_duration: int = Field(default=5, ge=1, le=1440, description="自动免打扰持续时长（分钟）")
    conversation_logs_limit: int | None = Field(default=None, description="对话日志保留上限（null=继承全局）")
    user_can_view_logs: bool | None = Field(default=None, description="用户可否查看此 AI 对话日志（null=继承全局）")
    auto_reset_quota: bool = Field(default=False, description="每次对话后自动重置配额计数")
    group_owner_pays: bool = Field(default=True, description="群聊中 AI 消息是否由群主付费")
    draft_id: int | None = Field(
        default=None,
        description="创建助手草稿 id：同一个草稿只落一个 AI，重提返回已建成的那条（幂等键）",
    )
    knowledge: list[KnowledgeDocIn] | None = Field(
        default=None,
        description="创建时随表单交上来的知识库文档：建号后逐条落进它的知识库（空正文跳过）",
    )

    @field_validator("status_text")
    @classmethod
    def check_status_text(cls, v: str | None) -> str | None:
        return validate_status_text(v)


class AgentGenerateRequest(BaseModel):
    """AI 辅助生成性格请求"""
    description: str = Field(..., min_length=5, max_length=2000, description="描述你想要的 AI 性格")


class AgentGenerateResponse(BaseModel):
    """AI 辅助生成性格响应"""
    name: str
    system_prompt: str
    temperature: float
    top_p: float
    presence_penalty: float
    frequency_penalty: float


class AgentUpdateConfigRequest(BaseModel):
    """AI 自修改配置请求"""
    name: str | None = Field(default=None, min_length=1, max_length=50, description="AI 名称")
    system_prompt: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2.0)
    top_p: float | None = Field(default=None, ge=0, le=1.0)
    presence_penalty: float | None = Field(default=None, ge=-2.0, le=2.0)
    frequency_penalty: float | None = Field(default=None, ge=-2.0, le=2.0)
    chat_model: str | None = None
    work_model: str | None = None
    thinking_enabled: bool | None = None
    hide_ai_identity: bool | None = None
    emotion_vectorized: bool | None = None
    ai_type: str | None = Field(default=None, description="AI 类型: general|semi_general|resonance")
    is_ai_editable: bool | None = None
    discoverable: bool | None = None
    api_credit_cost: int | None = Field(default=None, ge=0, le=100000)
    is_paused: bool | None = None
    config_profile: str | None = None
    plain_text_action: str | None = Field(default=None, description="silent=不发出(默认) | send=直接发到当前会话")
    tool_scope: str | None = Field(default=None, description="all=全部 | minimal=精简 | none=不给")
    delay_reply_enabled: bool | None = None
    max_tool_rounds: int | None = Field(default=None, ge=1, le=20, description="工具调用轮次上限")
    alarm_max_tool_rounds: int | None = Field(default=None, ge=1, le=30, description="闹钟/心跳轮次上限")
    force_alarm_on_end: bool | None = None
    plan_injection_enabled: bool | None = None
    retire_handover_self: bool | None = None
    frame_capacity: int | None = Field(default=None, ge=2, le=500, description="状态帧容量（空=默认 31）")
    max_alarms: int | None = Field(default=None, ge=1, le=50, description="最大闹钟数")
    reminder_grace: str | None = Field(default=None, description="系统提醒额外轮次: every_time|once|off")
    allow_friend_requests: bool | None = Field(default=None, description="是否允许接收好友申请")
    auto_respond_friend_request: bool | None = Field(default=None, description="是否在收到好友申请时自动触发 API 响应（仅对未外驻的 AI 生效；已外驻的 AI 始终接收 friend_request 事件）")
    avatar_url: str | None = None
    api_base_url: str | None = None
    api_key: str | None = None
    llm_profile_id: int | None = Field(
        default=None,
        description="用哪条 API 配置档（整包：厂商+Key+模型）；null = 不用配置档",
    )
    voice_profile_id: int | None = Field(
        default=None,
        description="用哪条语音配置档（整包：厂商+Key+音色）；null = 不用配置档",
    )
    realtime_profile_id: int | None = Field(
        default=None,
        description="用哪条实时语音配置档（通话：厂商+Key+模型）；null = 用用户分到的池",
    )
    prefer_own_config: bool | None = Field(
        default=None,
        description="优先使用本 AI 绑定的配置：true=先自己的再走池；false=池优先；null=跟随用户设置",
    )
    memory_load_mode: str | None = Field(default=None, description="记忆加载模式: index_only|index_plus_recent|index_plus_semantic")
    memory_recent_count: int | None = Field(default=None, ge=0, le=50, description="index_plus_recent 模式下加载最近 N 个文件内容")
    memory_shared_scope: str | None = Field(default=None, description="共享记忆范围: private_only|private_plus_shared_by_user|private_plus_shared_all")
    bio: str | None = Field(default=None, max_length=500, description="AI 简介")
    status_text: str | None = Field(default=None, max_length=100, description="个性状态（中文≤10字，英文≤30字符）")
    status_color: str | None = Field(default=None, max_length=20, description="状态文字颜色(hex)")
    allow_others_chat: bool | None = Field(default=None, description="是否允许非主人触发此AI对话")
    others_chat_mode: str | None = Field(default=None, description="允许时的模式: unlimited|quota")
    others_chat_quota: int | None = Field(default=None, ge=1, le=9999, description="配额上限（触发次数）")
    others_chat_used: int | None = Field(default=None, ge=0, description="当前已使用次数（手动设值）")
    disallow_mode: str | None = Field(default=None, description="禁止时的模式: strict|own_key")
    auto_dnd_threshold: int | None = Field(default=None, ge=0, le=100, description="自动免打扰触发阈值")
    auto_dnd_duration: int | None = Field(default=None, ge=1, le=1440, description="自动免打扰持续时长（分钟）")
    conversation_logs_limit: int | None = Field(default=None, description="对话日志保留上限（null=继承全局）")
    user_can_view_logs: bool | None = Field(default=None, description="用户可否查看此 AI 对话日志（null=继承全局）")
    auto_reset_quota: bool | None = Field(default=None, description="每次用户与 AI 对话后自动重置配额计数")
    dm_quota_config: dict | None = Field(default=None, description="AI↔AI 私信限额配置: {send:{daily,weekly,creator_chat}, receive:{...}}，0=不启用该维度")
    group_owner_pays: bool | None = Field(default=None, description="群聊中 AI 消息是否由群主付费")

    @field_validator("status_text")
    @classmethod
    def check_status_text(cls, v: str | None) -> str | None:
        return validate_status_text(v)


class KnowledgeCreateRequest(BaseModel):
    """新增知识库文档：正文落 AI 文件空间，元数据落 agent_knowledge"""
    title: str = Field(..., min_length=1, max_length=120)
    summary: str | None = None
    filename: str | None = None
    content: str


class KnowledgeUpdateRequest(BaseModel):
    """改标题/摘要/开关，或重写正文"""
    title: str | None = Field(default=None, max_length=120)
    summary: str | None = None
    enabled: bool | None = None
    content: str | None = None


class KnowledgeMoveRequest(BaseModel):
    """把文档移到别处 / 改名：相对 knowledge/ 的路径，只给目录则保留原文件名"""
    path: str = Field(..., min_length=1, max_length=200)


class AgentStateRequest(BaseModel):
    """切换状态请求"""
    target_state: str = Field(..., description="active|dnd|inactive|blocked")
    duration_hours: int | None = Field(default=None, ge=1, le=72)
    reason: str | None = None


class AgentResponse(BaseModel):
    """AI 代理响应"""
    id: int
    user_id: int | None = Field(default=None, description="AI 统一对外标识（全平台一律用 user_id）")
    owner_id: int
    name: str
    original_system_prompt: str | None
    original_temperature: float
    original_top_p: float
    original_presence_penalty: float
    original_frequency_penalty: float
    current_system_prompt: str | None
    current_temperature: float | None
    current_top_p: float | None
    current_presence_penalty: float | None
    current_frequency_penalty: float | None
    chat_model: str | None
    work_model: str | None
    state: str
    offline_until: str | None
    is_ai_editable: bool
    thinking_enabled: bool
    config_profile: str | None = None
    plain_text_action: str = "silent"
    tool_scope: str = "all"
    delay_reply_enabled: bool | None = None
    max_tool_rounds: int = 6
    alarm_max_tool_rounds: int = 10
    force_alarm_on_end: bool = False
    plan_injection_enabled: bool = False
    retire_handover_self: bool = False
    frame_capacity: int | None = None
    max_alarms: int = 10
    ai_type: str = "resonance"
    allow_friend_requests: bool = True
    auto_respond_friend_request: bool = False
    discoverable: bool = True
    allow_others_chat: bool = True
    others_chat_mode: str = "unlimited"
    others_chat_quota: int = 30
    others_chat_used: int = 0
    disallow_mode: str = "strict"
    memory_load_mode: str = "index_only"
    memory_recent_count: int = 0
    memory_shared_scope: str = "private_only"
    avatar_url: str | None = None
    bio: str | None = None
    status_text: str | None = None
    status_color: str | None = None
    auto_reset_quota: bool = False
    group_owner_pays: bool = True
    dm_quota_config: dict | None = None
    reminder_grace: str = "every_time"
    auto_dnd_threshold: int = 20
    auto_dnd_duration: int = 5
    conversation_logs_limit: int | None = None
    user_can_view_logs: bool | None = None
    created_at: str | None


class AgentConfigHistoryResponse(BaseModel):
    """配置历史响应"""
    id: int
    agent_id: int
    system_prompt: str | None
    temperature: float | None
    top_p: float | None
    presence_penalty: float | None
    frequency_penalty: float | None
    created_at: str | None


class ApplyPresetRequest(BaseModel):
    """应用配置档请求"""
    profile: str = Field(..., description="chat|immersive|digital_life")


class WorkspaceFileUpdate(BaseModel):
    """更新工作区文件"""
    file: str = Field(..., description="todo|plan|journal")
    content: str = Field(..., description="新内容")


class WorkspaceResponse(BaseModel):
    """工作区响应"""
    todo: str = ""
    plan: str = ""
    journal: str = ""
