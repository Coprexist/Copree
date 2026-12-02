"""
平台全局系统设置 — 单行表（id=1）
"""
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, func
from app.db_providers import json_column
from app.database import Base
from app.models.group import DEFAULT_CONCURRENT_AI_LIMIT


class SystemSettings(Base):
    __tablename__ = "system_settings"

    id = Column(Integer, primary_key=True, default=1)
    default_language = Column(String(10), default="en")
    default_platform_credit = Column(Integer, default=0, comment="全局默认平台赠送额度（0=禁用）")

    federation_sync_interval_minutes = Column(Integer, default=720, comment="联邦 profile 同步间隔（分钟），默认 720（12小时）")

    orphan_retention_days = Column(Integer, default=7, comment="孤儿文件宽限期（天），到期自动物理删除")

    default_file_quota_mb = Column(Integer, default=100, comment="新用户默认存储上限值（MB）；写「我的文件」时按它硬拦（§6.1）")
    default_concurrent_ai_limit = Column(Integer, default=DEFAULT_CONCURRENT_AI_LIMIT, comment="新建群聊默认 AI 并发数")

    system_prompt_overrides = Column(json_column(), nullable=True, comment="系统提示词覆盖（管理员自定义 core_identity/protocols 等段）")
    system_prompt_order = Column(json_column(), nullable=True, comment="系统提示词段拼接顺序（NULL=使用代码默认 SEGMENT_ORDER）")

    # v0.2.0 邮箱认证
    smtp_config = Column(json_column(), nullable=True, comment="SMTP 邮件配置（密码 Fernet 加密）")

    # v0.2.0 自定义邮件模板
    email_templates = Column(json_column(), nullable=True, comment="自定义邮件模板（含预设选择：gradient/simple/custom）")

    # v0.2.0 LLM 厂商配置
    provider_config = Column(json_column(), nullable=True, comment="LLM 厂商预设：{provider, base_url, chat_model, work_model, embedding_model, model_options}")

    # 运行时参数（检索参数/时区/摘要 TTL 等，图形化入口见 app_config_service）。
    # 列早就存在、只是长期没映射；provider_bootstrap 也要用它记"删过哪些配置项"，所以补上。
    runtime_config = Column(json_column(), nullable=True, comment="运行时参数（含 dismissed_providers：删过就不再自动补的配置项）")
    # v0.3.6 Embedding 提供方配置（DB 覆盖 env，管理员前端可视化修改）
    # 结构: {backend, base_url, api_key_encrypted, model, dimension, enabled}
    embedding_config = Column(json_column(), nullable=True, comment="Embedding 提供方配置（覆盖 EMBEDDING_* 环境变量）")
    require_email_verification = Column(Boolean, default=False, comment="注册是否必须验证邮箱（默认关闭）")
    login_providers = Column(json_column(), default=lambda: ["direct"], comment="可用登录方式: direct/email_code/wechat/qq")
    registration_enabled = Column(Boolean, default=True, comment="是否开放注册通道（默认开启）")
    geoip_provider_url = Column(String(512), nullable=True, comment="IP 地理位置查询后端 URL，含 {ip} 占位符，留空默认 http://ip-api.com/json/{ip}")
    audit_user_actions = Column(Boolean, default=False, comment="是否记录用户行为日志（登录、发消息等），默认关闭")
    audit_use_real_ip = Column(Boolean, default=False, comment="审计是否记录访客真实 IP（需可信代理透传 X-Real-IP），默认关闭")
    audit_log_retention_days = Column(Integer, default=90, comment="审计日志保留天数，超期自动清理（默认 90 天）")
    message_retention_days = Column(Integer, default=0, comment="消息保留天数（0=永久保留）")
    world_preset_suggestions = Column(json_column(), nullable=True, comment="世界 AI 建议问题预设（「你可以问」按钮，无对话历史/兜底时展示）")
    market_config = Column(json_column(), nullable=True, comment="世界商城配置：github_repo/github_token/auto_sync_enabled")


    # 容量策略：管理员给的两条线（0 = 没设，容量准入走默认算法）
    # 口径是"这个服务占多少内存"（容器 cgroup 用量，含子进程），不是单进程 RSS——
    # 管理员看 docker stats 是多少，这里就该是多少。
    memory_daily_target_mb = Column(Integer, default=0, server_default="0",
                                    comment="日常内存占用目标（MB，0=未设）")
    memory_limit_mb = Column(Integer, default=0, server_default="0",
                             comment="内存占用上限（MB，0=未设）")

    # 每日数据库备份（管理员开关 + 保留份数，超出自动清除）
    daily_backup_enabled = Column(Boolean, default=False, comment="每日自动备份开关（管理员控制，默认关）")
    daily_backup_keep = Column(Integer, default=7, comment="备份保留份数，超出自动清除（默认 7）")

    last_cleanup_stats = Column(json_column(), nullable=True, comment="上次清理统计：{cleaned_files, cleaned_refs, orphan_cleaned, run_at}")

    # 更新说明（release notes）的两枚版本记，只在启动时写。
    # last_boot_version 记「这次启动跑的是哪一版」，与旧值比较即知是否刚升级；
    # pending_from 是升级那一刻的旧版本，必须落库而不是只放内存——管理员可能连续重启
    # 几次才打开管理台，只靠内存会在第二次重启时把起点改成当前版本，弹窗就永远不出来了。
    last_boot_version = Column(String(32), nullable=True, comment="这台实例上次启动时的 app_version")
    release_notes_pending_from = Column(
        String(32), nullable=True,
        comment="待管理员查看的更新说明起点版本（NULL=无待看）")

    # 更新渠道的管理面板覆盖值（auto/stable/beta）。空 = 跟部署配置走，部署配置的空 = auto。
    # 放这里而不是只读环境变量：用户要求界面上能切，切完要重启才生效的开关等于没做。
    update_check_channel = Column(
        String(8), nullable=True,
        comment="版本更新渠道覆盖（auto/stable/beta；NULL=跟部署配置）")

    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
