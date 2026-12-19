"""
SQLAlchemy ORM 模型
"""
from app.models.user import User
from app.models.external import ChannelWakeupLedger, ExternalIdentity
from app.models.agent import Agent, AgentConfigHistory, AgentUserConfig, AgentCollaborator, CapabilityVersion
from app.models.group import Group, GroupMember, GroupInvitation
from app.models.message import Message, GroupMessageEmbedding, PendingMessage
from app.models.memory import RoughMemory, DetailMemory
from app.models.vector_request import VectorAccelerationRequest
from app.models.file import FileMetadata, FileReference, FileCollaborator
from app.models.redemption import RedemptionCode, RedemptionRecord
from app.models.plugin_migration import PluginMigration
from app.models.system_log import SystemLog
from app.models.summary_cache import UnreadSummaryCache
from app.models.friendship import Friendship, FriendshipRequest
from app.models.dm import DMSession, DMMessage
from app.models.chat_import import ChatImport, ImportSession
from app.models.agent_skill import AgentSkill
from app.models.agent_knowledge import AgentKnowledge
from app.models.federation import InstanceConfig, FederationPeer, FederatedEntity, PendingProfileUpdate
from app.models.opencli import (
    OpenCLIConfig,
    OpenCLIAgentWhitelist,
    OpenCLICommandWhitelist,
    OpenCLIUsageLog,
    OpenCLIDeniedCommand,
)
from app.models.conversation_log import ConversationLogConfig, ConversationLog
from app.models.context_segment import ContextSegment
from app.models.agent_metrics import AgentMetricsSnapshot
from app.models.api_key_pool import ApiKeyPool, UserApiAssignment
from app.models.api_pool import ApiPool, ApiPoolMember
from app.models.api_usage_log import ApiUsageLog
from app.models.usage_daily import UsageDaily
from app.models.channel_token import ChannelTokenPolicy, ChannelConversationUsage
from app.models.tool_usage_daily import ToolUsageDaily
from app.models.system_settings import SystemSettings
from app.models.verification_code import VerificationCode
from app.models.personality_anchor import PersonalityAnchor
from app.models.agent_config import AgentConfig
from app.models.agent_trigger import AgentTrigger
from app.models.agent_attention import AgentAttention
from app.models.group import MemberSilence
from app.models.agent_state_stack import AgentStateStack
from app.models.agent_state_chain import AgentStateChain, AgentStateChainNode
from app.models.agent_connect_ticket import AgentConnectTicket
from app.models.agent_endpoint import AgentEndpoint
from app.models.user_token import UserToken
from app.models.agent_event import AgentEvent
from app.models.user_preferences import UserGroupPreference, UserDMPreference
from app.models.user_remark import UserRemark
from app.models.background_task import BackgroundTask
from app.models.plugin import Plugin, PluginStatusSnapshot, UserPluginPref
from app.models.agent_skill_relation import AgentSkillRelation
from app.models.alarm import AgentAlarm
from app.models.structured_record import StructuredRecord
from app.models.agent_experience import AgentExperience
from app.models.workspace import AgentWorkspace
from app.models.study_record import StudyRecord
from app.models.study_setting import StudySetting
from app.models.agent_creation import AgentCreationDraft
from app.models.proxy_judgement import ProxyJudgement
from app.models.agent_emoji_pack import AgentEmojiPack
from app.models.agent_voice import AgentVoiceConfig
from app.models.api_profile import (
    UserApiProvider, UserApiProfile, UserApiScenarioOff, UserApiScenarioRoute,
    UserApiScenarioStatus,
)
from app.models.deepseek_file import DeepSeekUploadFile
from app.models.world import (World, WorldBinding, WorldAgent, WorldChatMessage, WorldAI, WorldAIMemory, WorldStructuredRecord, WorldLLMUsage, WorldMarketItem, GroupAssistant, WorldData)

__all__ = [
    "User",
    "ExternalIdentity",
    "ChannelWakeupLedger",
    "Agent",
    "AgentConfigHistory",
    "AgentUserConfig",
    "Group",
    "GroupMember",
    "GroupInvitation",
    "Message",
    "GroupMessageEmbedding",
    "PendingMessage",
    "UnreadSummaryCache",
    "OpenCLIConfig",
    "OpenCLIAgentWhitelist",
    "OpenCLICommandWhitelist",
    "OpenCLIUsageLog",
    "OpenCLIDeniedCommand",
    "RoughMemory",
    "DetailMemory",
    "VectorAccelerationRequest",
    "FileMetadata",
    "FileReference",
    "FileCollaborator",
    "RedemptionCode",
    "RedemptionRecord",
    "PluginMigration",
    "SystemLog",
    "Friendship",
    "FriendshipRequest",
    "DMSession",
    "DMMessage",
    "ChatImport",
    "ImportSession",
    "AgentSkill",
    "InstanceConfig",
    "FederationPeer",
    "FederatedEntity",
    "PendingProfileUpdate",
    "ConversationLogConfig",
    "ConversationLog",
    "AgentMetricsSnapshot",
    "ApiKeyPool",
    "UserApiAssignment",
    "ApiUsageLog",
    "UsageDaily",
    "ToolUsageDaily",
    "ChannelTokenPolicy",
    "ChannelConversationUsage",
    "SystemSettings",
    "VerificationCode",
    "PersonalityAnchor",
    "AgentConfig",
    "AgentTrigger",
    "AgentAttention",
    "AgentStateStack",
    "AgentStateChain",
    "AgentStateChainNode",
    "AgentCollaborator",
    "CapabilityVersion",
    "AgentSkillRelation",
    "AgentAlarm",
    "StructuredRecord",
    "AgentExperience",
    "AgentWorkspace",
    "World",
    "WorldBinding",
    "WorldAgent",
    "WorldChatMessage",
    "WorldAI",
    "WorldAIMemory",
    "WorldStructuredRecord",
    "WorldLLMUsage",
    "GroupAssistant",
    "WorldData",
    "AgentCreationDraft",
    "ProxyJudgement",
    "AgentEmojiPack",
    "AgentVoiceConfig",
    "UserApiProvider",
    "UserApiProfile",
    "UserApiScenarioOff",
    "UserApiScenarioRoute",
    "UserApiScenarioStatus",
    "DeepSeekUploadFile",
    "AgentKnowledge",
    "UserGroupPreference",
    "UserDMPreference",
    "UserRemark",
    "BackgroundTask",
    "Plugin",
    "PluginStatusSnapshot",
    "UserPluginPref",
]

from app.models.api_doc_section import ApiDocSection
