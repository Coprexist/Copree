"""
消息模型
"""
from sqlalchemy import (
    Column, Integer, String, Boolean, Text, DateTime, ForeignKey, func,
    CheckConstraint, Index, UniqueConstraint,
)
from app.config import settings
from app.db_providers import vector_column, json_column
from app.database import Base


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    # 'human'（users.id）| 'ai'（agents 的 users 行 id）| 'assistant'（group_assistants.id）
    sender_type = Column(String(10), nullable=False)
    # 一律 users.id：human 是人本身，ai 是该 AI 的虚拟账号（agent.user_id），assistant 是
    # group_assistants.id。agents.id 不进这一列——消息表里人与 AI 同构，换两套 id 就没法按会话一把取
    sender_id = Column(Integer, nullable=False)
    sender_name = Column(String(100), nullable=True)  # 联邦消息的发送者名称（本地消息为 NULL，由关联查询获取）
    content = Column(Text, nullable=False)
    reply_to = Column(Integer, nullable=True)
    source_public_id = Column(String(50), nullable=True)  # 远程消息来源实例公网 ID（NULL=本地）
    via = Column(String(16), nullable=True)  # 消息入口通道：NULL=站内；qq=QQ 通道（联邦来源另见 source_public_id）
    sender_avatar_url = Column(Text, nullable=True, default='')  # 联邦消息的发送者头像 URL（本地消息为 NULL）
    # 没有附件必须落 SQL NULL，不能是 JSON null——`IS NOT NULL` 是"这条消息有没有附件"
    # 的唯一判据（理由见 db_providers.json_column 的 none_as_null）
    attachments = Column(json_column(none_as_null=True), nullable=True)  # [{file_id, path, name, size, mime_type}, ...]
    # 撤回：站内 2 分钟内可撤；原文留在库里但任何渲染都不显示（撤回通知见 utils/pure/history.revoked_notice）
    revoked_at = Column(DateTime, nullable=True)
    revoked_by = Column(Integer, nullable=True)  # 谁撤的（users.id），审计用
    # 通道侧那条消息的 id（QQ 撤回要它）：NULL = 没经通道，或通道没回 id
    channel_msg_id = Column(Text, nullable=True)
    # 通道侧的**引用索引** REFIDX（QQ 的 msg_idx / ext_info.ref_idx）：精准引用某条时用它
    channel_ref_idx = Column(Text, nullable=True)
    # 通道侧的**会话标识**（QQ 是群 openid / 用户 openid）：出站据此回到同一个会话。
    # 写在消息行上而不是进程内存里——同一个 Copree 群可能被多个通道实例接着，
    # 别的实例靠它认出"这条不归我回"（见 plugins/qq-channel）。
    channel_origin = Column(String(200), nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        # 群消息列表、未读计数、每个群最后一条都按 (group_id, created_at) 走；
        # 只有主键的话每条这样的查询都是全表扫
        Index("ix_messages_group_created", "group_id", "created_at"),
        CheckConstraint(
            "sender_type IN ('human', 'ai', 'assistant')",
            name="ck_message_sender_type",
        ),
    )


class MessageChannelRef(Base):
    """一条站内消息在**某个通道实例**上的标识：同一句话在多台机器人眼里是不同的 id。

    为什么必须按实例存：一个 Copree 群可以被好几台机器人接着，它们各自连着自己的 QQ 群，
    而**同一个群在每台机器人那里的 group_openid / msg_id / REFIDX 都是各自一套**（腾讯按机器人
    隔离）。合并逻辑把"同一句话"收成一条站内消息之后只留一份通道 id，就成了"拿 A 的索引去 B
    的群里引用/撤回"——2026-10-31 真机：40034138「引用消息越权」，整条消息发不出去。

    读法：要引用/撤回时按 (message_id, instance, conversation) 取**发送方自己那一份**；
    取不到就不引用（宁可不引用，也不能用别的机器人的索引）。
    """
    __tablename__ = "message_channel_refs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    # 通道实例名（qq-channel 的 instance，如 agent-49）
    instance = Column(String(64), nullable=False)
    # 该实例看到的会话：QQ 群 openid / 用户 openid
    conversation = Column(String(200), nullable=False)
    # 本实例这一侧的 msg_id（撤回用；被动回复也用它）
    channel_msg_id = Column(Text, nullable=True)
    # 本实例这一侧的 REFIDX（引用用）
    channel_ref_idx = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("message_id", "instance", "conversation",
                         name="uq_message_channel_ref"),
        Index("ix_message_channel_refs_message", "message_id"),
    )


class PendingMessage(Base):
    """暂存消息表（AI 离线/免打扰/暂停期间的消息积压）"""
    __tablename__ = "pending_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    agent_id = Column(Integer, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, server_default=func.now())


class GroupMessageEmbedding(Base):
    """向量加速消息表"""
    __tablename__ = "group_message_embeddings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    content = Column(Text, nullable=False)
    embedding = Column(vector_column(settings.embedding_dimension))  # 嵌入向量，维度随配置
    created_at = Column(DateTime, server_default=func.now())
    metadata_ = Column("metadata", json_column())
