"""
应用配置模块
使用 pydantic-settings 自动从环境变量 / .env 文件解析配置。
环境变量名默认为字段名大写（如 database_url → DATABASE_URL）。
"""
import json
import logging
import os
import re
import secrets
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)


def _default_data_dir() -> str:
    """没显式给 DATA_DIR 时，数据根跟着部署布局推——不写死只在容器里成立的路径。

    容器里 backend 目录挂在 /app（代码在 /app/app/，数据卷也在 /app/data）；
    宿主机上同一份代码在 <repo>/backend/app/，对应的是 <repo>/data，与 compose 的
    ${DATA_DIR:-./data} 指向同一处。若写死 /app/data：宿主机上（以有权限的用户）跑一次
    就会在文件系统根上凭空多出一份 /app/data，与 compose 的数据卷互不可见。
    """
    backend_dir = Path(__file__).resolve().parents[1]
    repo_root = backend_dir.parent if backend_dir.name == "backend" else backend_dir
    return str(repo_root / "data")


def _default_avatars_dir() -> str:
    """头像落盘目录：容器按 compose 的挂载点，其它部署跟着数据根走。

    容器里 compose 把 ${DATA_DIR}/uploads 挂到 /app/uploads，默认就该是 /app/uploads/avatars。
    但安装包没有这个挂载点：写死 /app/uploads/avatars 在 Windows 上会落到盘符根下的
    app/uploads/avatars，普通用户没有权限创建——上传头像、建 AI 都直接 500。
    """
    if Path("/app/uploads").is_dir():
        return "/app/uploads/avatars"
    return str(Path(_default_data_dir()) / "uploads" / "avatars")


def mask_dsn(url: str) -> str:
    """口令打码后的连接串，只用于日志与报错文案——口令进日志等于泄露。"""
    return re.sub(r"(://[^:/@]+:).*@", r"\1***@", url or "")


def _read_secret_file(path: Path) -> str:
    """读密钥文件。读失败按"还没有"处理（随后会生成并覆盖），但要留痕：
    权限或损坏导致的静默重生成会换掉口令/密钥，事后没有日志就无从解释。"""
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        logger.warning("[SECRETS] 读 %s 失败（%s），按未初始化处理", path, exc)
        return ""


def _write_secret_file(path: Path, value: str) -> None:
    """写密钥文件：目录 0700、文件 0600、原子替换。

    - 原子：先写同目录临时文件再 os.replace，进程被杀不会留下半截口令；
    - 权限位在 Windows / 某些卷上设不了时忽略：优先保证可启动，权限位属于加固而非前置条件。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    _chmod_quietly(path.parent, 0o700)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(value + "\n", encoding="utf-8")
    _chmod_quietly(tmp, 0o600)
    os.replace(tmp, path)


def _chmod_quietly(path: Path, mode: int) -> None:
    try:
        path.chmod(mode)
    except OSError:
        pass


class Settings(BaseSettings):
    """全局应用配置 — 所有字段由 pydantic-settings 自动从环境变量读取"""

    # ── 应用版本（**全仓唯一出处**；可被环境变量 APP_VERSION 覆盖）──
    # 发版 tag 必须与这个值一致；预发布后缀按 SemVer 比同号正式版小（1.0.0-preview < 1.0.0），
    # 所以「有没有新版本」的提示照常工作（见 utils/pure/version.py）。
    # 反馈请一并给出「版本 + 构建标识」：版本说明是哪一代，构建标识（commit / 迁移号）说明是哪一刻，
    # 只有版本号时，两个相差几天的 preview 快照分不出来（2026-11-25 踩过：对方自称 0.4.16，
    # 实际是 11-22 的 1.0.0 预览）。
    app_version: str = "1.0.0-preview.14"
    # 本实例的发行方式：source | docker | desktop。
    # 只影响「怎么升级」的引导文案（git pull / compose / 下载安装包），不影响任何功能；
    # 由 docker-compose.yml 与桌面启动器注入，见 services/infrastructure/update_check.py。
    app_distribution: str = "source"

    # ── 数据库 ──
    db_backend: str = "postgres"
    sqlite_db_path: str = "./data/copree.db"
    # 连接串里**不写口令**：口令由下面的自举逻辑填进去（见 _bootstrap_secrets 与
    # docs/dev/configuration.md）。进阶用户仍可直接给带口令的 DATABASE_URL 指向外部库，
    # 那就完全按他给的原样使用。
    database_url: str = "postgresql+asyncpg://ai_chat@localhost:5432/ai_group_chat"
    database_url_sync: str = "postgresql://ai_chat@localhost:5432/ai_group_chat"
    # 对外地址（如 https://copree.example.com）。外驻响铃要拼一条可连的 WebSocket URL：
    # 留空就按当前请求推断——反向代理后面往往会拿到内网地址，生产应当显式配置。
    public_base_url: str = ""
    # 口令来源（仅在 DATABASE_URL 不含口令时使用）：
    #   DB_PASSWORD 显式值 > DB_PASSWORD_FILE 指定的文件 > data/.secrets/db_password > 自动生成
    db_password: str = ""
    db_password_file: str = ""

    # ── 社区插件索引（见 docs/plugin-dev/plugin-market.md）──
    # 社区索引位置：http(s) URL 或本地文件路径。留空时按 backend/community-market/index.json
    # 与仓库根 community-market/index.json 顺序探测；容器部署由 docker-compose 只读挂载。
    plugin_community_index_url: str = ""

    # ── 插件运行态快照（见 app/services/plugin/status.py）──
    # 采集周期（秒）、单实例状态读取超时（秒）与单条快照大小上限（字节）。
    # 列表、外观与通道卡片只读快照，采集在后台按此周期运行；显式刷新按需触发。
    plugin_status_interval_seconds: float = 15.0
    plugin_status_timeout_seconds: float = 3.0
    plugin_status_max_bytes: int = 131072

    # ── 容量准入（见 docs/dev/capacity.md）──
    # 本进程同时运行的 AI 回合上限。0 = 跟随连接池容量（pool_size + max_overflow）：
    # 也就是"在排到池子之前先在这里排"——那里的排队没有优先级，也看不见。负数 = 不限。
    # 分片部署时每个后端进程各管自己这一片，它不是全局配额。
    ai_max_concurrent_turns: int = 0
    # 自适应收敛（AIMD）：只在 [floor, hard] 之间动，默认关（先只采样观察）。
    ai_adaptive_concurrency: bool = False
    ai_adaptive_floor: int = 1
    # 压力阈值：都是部署形态的函数（CPU / 连接池 / 入口队列），默认取保守通用值。
    # 排队时长（最近 60 秒 p95）超过它就收缩：这是"用户在等"的直接代理，
    # 比事件循环延迟更准（后者会被无关的慢操作污染）。2000ms 是人机交互的通用感知线，
    # 不是我们的统计值；嫌紧就调，调到很大等于关掉这条。
    ai_pressure_queue_lag_ms: int = 2000
    ai_pressure_loop_lag_ms: int = 250
    ai_pressure_pool_ratio: float = 0.9
    ai_pressure_queue_ratio: float = 0.8

    # ── JWT ──
    # 空表示交给自举：JWT_SECRET_KEY > data/.secrets/jwt_secret > 自动生成
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_days: int = 7

    # ── API 默认配置 ──
    deepseek_base_url: str = "https://api.deepseek.com"
    default_chat_model: str = "deepseek-flash"
    default_work_model: str = "deepseek-v4-pro"
    # JSON 格式的自定义模型选项列表（优先于默认列表）
    model_options: str = ""

    # ── 代理 LLM（判断「这条消息值不值得拉起本尊」）──
    # 只替换决定意愿的那一道；静音/勿扰/离线/mention_only/@ 这些确定性门在它之前。
    # 实时语音（通话）：默认关。开启前要先定计费口径——通话按秒计费，
    # 与按 token 记的额度不是一回事（见 docs/dev/realtime_voice.md §11.3）。
    realtime_voice_enabled: bool = False
    realtime_voice_idle_seconds: int = 120     # 连续无声多少秒挂断；太小会打断长考，太大会一直计费
    proxy_wake_enabled: bool = False          # 总开关，默认关
    proxy_wake_enforce: bool = False          # False = 影子：照常判、照常记，但不改行为
    # 留白名单：逗号分隔群 id。总开关打开时，这些群仍维持影子——氛围群（角色扮演、闲聊）
    # 的日常接话正是代理会压掉的部分，先把它们放进来，其余群按判定执行。空 = 不再留白
    proxy_wake_shadow_groups: str = ""
    proxy_wake_model: str = ""                # 空 = 用 default_chat_model
    proxy_wake_timeout_ms: int = 2000
    # 拦下率下限：低于它说明代理没省下多少，停用代理、直接放行。
    # 94%（唤醒率上限）= 1 - 这个值，两个数是同一个门槛的两面，只存这一个。
    proxy_wake_min_saving_ratio: float = 0.06
    proxy_wake_sample_min: int = 10
    proxy_wake_sample_window: int = 50
    proxy_wake_remind_threshold: int = 3      # 一段上下文内被触发超过几次才劝一次

    # ── Embedding 提供方插件化 ──
    # 后端: disabled | ollama | api | local
    embedding_backend: str = "disabled"
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = ""
    # 向量维度：默认 1536（兼容现状）
    embedding_dimension: int = 1536
    # 旧配置兼容别名
    default_embedding_model: str = "text-embedding-3-small"

    # ── DSH 桥接（Copree 管理端 ↔ DSH 本体会话）──
    # 与 DSH 侧 dsh-copree 插件的 bridgeSecret 同值。DSH 侧未配置密钥就不会来注册，
    # 这里也就什么都检测不到 —— 「DSH 先同意，Copree 才看得见」由这条不对称保证。
    dsh_bridge_secret: str = ""
    # 注册表存活窗口（秒）：DSH 插件每 20 秒心跳一次，超过窗口未心跳即视为掉线。
    dsh_bridge_ttl_seconds: int = 90

    @field_validator("db_backend", "embedding_backend", mode="before")
    @classmethod
    def _lowercase(cls, v: str) -> str:
        return v.lower() if isinstance(v, str) else v

    @field_validator(
        "embedding_dimension", "avatar_max_size_mb", "upload_max_size_mb",
        "import_max_size_mb", "agent_metrics_retention_days", "credit_per_10k_tokens",
        mode="before",
    )
    @classmethod
    def _coerce_int(cls, v):
        """允许字符串形式的整数（环境变量都是字符串）"""
        return int(v) if isinstance(v, str) else v

    @property
    def is_deepseek_api(self) -> bool:
        """自动检测当前 API 提供商是否为 DeepSeek"""
        return "deepseek.com" in self.deepseek_base_url

    def get_model_options(self) -> list[dict]:
        """
        返回可用模型选项列表。
        优先读 model_options 字段（MODEL_OPTIONS 环境变量 JSON），否则按 API 提供商给默认值。
        """
        if self.model_options:
            try:
                return json.loads(self.model_options)
            except json.JSONDecodeError:
                logger.warning("MODEL_OPTIONS 不是有效 JSON，使用默认模型列表")
        # 默认模型列表
        if self.is_deepseek_api:
            return [
                {"value": "deepseek-flash", "label": "DeepSeek V4.1 Flash（快速）", "provider": "deepseek"},
                {"value": "deepseek-v4-pro", "label": "DeepSeek V4 Pro（高质量）", "provider": "deepseek"},
            ]
        else:
            # 通用 OpenAI 兼容 API：默认给两个常见档位
            return [
                {"value": self.default_chat_model, "label": f"{self.default_chat_model}（默认）", "provider": "generic"},
                {"value": self.default_work_model, "label": f"{self.default_work_model}（工作）", "provider": "generic"},
            ]

    @staticmethod
    def is_thinking_supported_for(base_url: str) -> bool:
        """这条通道能不能开关思考（转发到 app.utils.pure.llm_endpoint 的唯一入口）

        别在这里写第二份判据：本地自建服务（ollama / llama.cpp / vLLM）也认思考开关，
        只按 "deepseek.com" 判断会把它们的开关整条藏掉（2026-11-24 修正）。"""
        from app.utils.pure.llm_endpoint import thinking_supported_for
        return thinking_supported_for(base_url)

    # ── 数据卷：数据库之外的运行时文件（上传、AI 文件空间、插件、世界、商城）──
    # 同一个变量两种视角：宿主机上看到的是 .env 里的目录（compose 拿它做挂载源），
    # 容器里看到的是挂载点 /app/data —— compose 的 backend.environment 把容器内那份钉死，
    # 免得宿主路径漏进来（那样插件与世界的文件会写进容器可写层，重建即丢）。
    # 不配 DATA_DIR 时按部署布局推（见 _default_data_dir）。
    # 子目录布局（agents/ worlds/ plugins/ market/ …）见 app/paths.py，别在模块里另写相对路径。
    data_dir: str = _default_data_dir()

    # ── 表情包（平台资源，插件只提供图与描述）──
    # whitelist（默认）：装了包也不自动给所有 AI 用，创建者在 AI 设置里逐个勾选；
    # blacklist：默认全部可用，创建者可以逐个关掉。
    emoji_pack_mode: str = "whitelist"

    # ── 文件上传 ──
    avatar_max_size_mb: int = 10
    upload_max_size_mb: int = 32
    # 聊天记录导入的单文件上限（MB）。与附件上限（upload_max_size_mb）是**两个业务口径**：
    # 导入的是用户自己的历史，管理员压小附件不该把导入一起掐死。官方导出包里单篇会话的
    # 原始 JSON 常在几 MB，32MB 覆盖长会话；再大说明用户想整包搬运，那不是这个通道的事。
    # 分片通道的上限由两者派生（services/upload_policy.py），不单独配置。
    import_max_size_mb: int = 32

    # ── 文件日常额度（§6.2）：人与 AI 各一套，管理页 runtime 组可改，热生效 ──
    # 口径：每天写入字节只算"真的写了字节"（去重命中、硬链接收文件不算）；每天新增文件数
    # 只算新建物理文件（同路径覆盖写不算，inode 没变）；每分钟操作次数算上传+发送+转发。
    # 0 = 关闭那道闸（不设限），不要用"很大"来假装关闭。
    file_daily_mb_human: int = 2048
    file_daily_mb_ai: int = 2048
    file_daily_files_human: int = 200
    file_daily_files_ai: int = 200
    file_ops_per_minute_human: int = 30
    file_ops_per_minute_ai: int = 30
    # 头像落盘目录（唯一来源；各路由不再各写字面量）
    avatars_dir: str = _default_avatars_dir()

    # ── 防滥用 ──
    rate_limit_per_second: int = 2  # 每个 AI 每秒最多发言次数

    # ── 登录防爆破（进程内计数，见 services/infrastructure/login_guard.py）──
    auth_fail_threshold: int = 15        # 同一账号在窗口内失败这么多次即锁定
    auth_fail_window: int = 900          # 失败计数窗口（秒）
    auth_lock_seconds: int = 300         # 首次锁定 5 分钟；解锁后再犯翻倍
    auth_lock_max_seconds: int = 3600    # 翻倍上限
    # 来源 IP 的阈值比账号高：网关地址是共享的，15 次就锁 IP 等于全站登录可被一个人锁住
    auth_fail_ip_threshold: int = 40

    # ── /auth/* 请求限流（进程内滑动窗口，按 IP，见 middleware.py）──
    auth_rate_limit: int = 30            # 凭证端点（登录/注册/发验证码/校验验证码）每分钟
    auth_rate_limit_other: int = 240     # 其余 /auth/*（/auth/me 这类每页都会调）每分钟

    # ── 向量检索默认参数 ──
    default_top_k: int = 10
    vector_weight: float = 0.6
    bm25_weight: float = 0.3
    time_decay_weight: float = 0.1

    # ── 意愿评分 + 自动免打扰全局默认 ──
    default_auto_dnd_threshold: int = 20
    default_auto_dnd_duration: int = 5

    # ── 摘要缓存 TTL（秒） ──
    summary_cache_ttl: int = 600

    # ── 注入额度（每类上限 + 合计上限）：记忆与经历各自不合并额度，但一轮合起来有闸 ──
    memory_inject_max: int = 5
    experience_inject_max: int = 5
    inject_max_total: int = 7

    # ── 跨状态交接的原文尾巴：切会话时抄最后几轮、多少字（经历行另算）──
    handoff_tail_exchanges: int = 2
    handoff_tail_chars: int = 400

    # ── 系统监控指标保留天数 ──
    agent_metrics_retention_days: int = 30

    # ── 额度消耗比例（1 credit = N tokens） ──
    credit_per_10k_tokens: int = 10000
    # ── 实时语音按秒计费 ──
    # 通话与文字是两种成本，按 token 折算没有依据，所以单位直接是秒：
    # 每分钟扣多少 credit，由部署方按自己的采购价定。设为 0 = 只记录时长、不扣额度。
    realtime_credit_per_minute: float = 1.0
    # 少于这个秒数按这个秒数计（对齐 Qwen 的 3 秒下限，避免 0.4 秒的误触也写一条账）
    realtime_min_billed_seconds: float = 3.0

    # ── OpenCLI 集成 ──
    opencli_global_enabled: bool = False
    opencli_default_rate_limit: int = 5
    opencli_timeout_seconds: int = 60
    opencli_stdout_max_chars: int = 2000

    # ── 版本更新检查（管理面板「通用」的版本卡片 / 桌面端更新提醒）──
    # 出站请求只去 GitHub Releases；离线与内网部署把它关掉，界面会安静地显示「无法检查」。
    update_check_enabled: bool = True
    # 任何返回 JSON 的地址都行：GitHub Releases API 或自建镜像的简单形状，
    # 两种形状由 update_check.parse_release 归一化（自建发布渠道不必改代码）。
    update_check_url: str = "https://api.github.com/repos/Coprexist/Copree-Releases/releases?per_page=20"
    update_check_ttl_seconds: int = 3600     # 缓存窗口：上游最多每小时被打一次
    update_check_timeout_seconds: float = 6.0
    # 更新渠道（三态，可在管理面板「版本与更新」里改）：
    #   auto   跟随当前版本——装的是预览版就看预览通道，正式版只看正式版（默认）
    #   stable 只看正式版
    #   beta   连预览版一起看
    # 见 services/infrastructure/update_check.py 的 resolve_channel / select_from。
    update_check_channel: str = "auto"

    @field_validator("app_distribution", mode="before")
    @classmethod
    def _known_distribution(cls, v: str) -> str:
        """只认三种发行方式；写错不炸启动，退回 source（升级引导按源码部署走）。"""
        value = str(v or "").strip().lower()
        return value if value in ("source", "docker", "desktop") else "source"

    @field_validator("update_check_channel", mode="before")
    @classmethod
    def _known_channel(cls, v: str) -> str:
        """只认 auto / stable / beta；写错退回 auto。

        退 auto 而不是 stable：auto 对预览版实例仍然能看见预览更新，写错配置不至于让
        预览期的人永远停在「已是最新」；而 stable 会把预览线用户按死在正式版上。
        """
        value = str(v or "").strip().lower()
        return value if value in ("auto", "stable", "beta") else "auto"

    # ── 运行环境（development / production） ──
    environment: str = "development"

    @field_validator("environment", mode="before")
    @classmethod
    def _lowercase_env(cls, v: str) -> str:
        return v.lower() if isinstance(v, str) else v

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    # ── 加密密钥（用于 API Key 加密存储） ──
    # 生产环境必须显式设置；开发环境自动生成并持久化到 data/encryption_key
    encryption_key: str = ""

    # ── 显示时区 ──
    display_timezone: str = "Asia/Shanghai"

    # ── 联邦通信 — GitHub 注册表 ──
    github_token: str = ""
    registry_repo: str = "Coprexist/Copree"
    registry_file: str = "federation-registry.json"

    # ── 联邦通信 — 出站 TLS ──
    # 默认校验证书；对端用自签证书时指定 CA bundle（而不是全局关校验）
    federation_tls_verify: bool = True
    federation_ca_bundle: str = ""

    # ── CORS 跨域（默认不启用；同源代理部署不需要 CORS） ──
    allowed_origins: list[str] = []

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _parse_origins(cls, v):
        """支持逗号分隔的字符串（环境变量常见格式）"""
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    # ── 真实客户端 IP 的信任链 ──
    # 逗号分隔的 CIDR。仅当请求的 TCP 对端落在这里面时，才采信边缘反向代理
    # 写入的 X-Real-IP；默认空 = 不信任任何转发头（审计记录的是代理地址）。
    # compose 部署下应填容器网络段（如 192.168.192.0/24），见 docker-compose.yml。
    trusted_proxy_cidrs: str = ""

    # ── 维护模式标记目录 ──
    # 空 = 跟着数据目录走（<data_dir>/maintenance，见 _fill_maintenance_dir）。
    # 以前默认 "/tmp"：Windows 上这个目录不存在，os.path.join 还会拼出 "/tmp\maintenance_startup"，
    # 启动写标记时 FileNotFoundError，整个 lifespan 直接失败。
    maintenance_dir: str = ""

    class Config:
        env_file = ".env"
        extra = "allow"

    @model_validator(mode="after")
    def _warn_extra_fields(self):
        """启动时记录未识别的环境变量，帮助排查配置拼写错误"""
        known_fields = set(self.model_fields.keys())
        extra_fields = set(self.__pydantic_extra__ or {}) if hasattr(self, "__pydantic_extra__") else set()
        if extra_fields:
            logger.warning(
                f"[CONFIG] 检测到未识别的配置字段（可能拼写错误或多余）: {extra_fields}"
                f"（已知字段: {sorted(known_fields)}）"
            )
        return self

    @model_validator(mode="after")
    def _fill_maintenance_dir(self):
        """维护标记落在数据目录下：与数据卷同生共死，且任何平台都可写"""
        if not self.maintenance_dir:
            self.maintenance_dir = str(Path(self.data_dir) / "maintenance")
        return self

    @model_validator(mode="after")
    def _bootstrap_secrets(self):
        """按固定顺序解析数据库口令与 JWT 密钥：显式环境变量 > 持久化文件 > 自动生成。

        - 显式值（DB_PASSWORD / JWT_SECRET_KEY，或带口令的 DATABASE_URL）优先，升级后行为不变；
        - 都没给就生成随机值写进 data/.secrets/（0600），用户不需要懂 .env 也能启动；
        - 命中仓库里公开过的默认值直接拒绝启动（utils/pure/secret_bootstrap.py 的文案）。

        为什么不做成"每次随机"：换掉 JWT 密钥会让所有人登出，换掉数据库口令会让现有数据卷
        连不上——所以生成只发生在"还没有"的时候，之后一律读盘。
        """
        from sqlalchemy.engine import make_url

        from app.utils.pure.secret_bootstrap import resolve_secret

        secrets_dir = Path(self.data_dir) / ".secrets"

        # 解析 + 记一行来源日志：排查"为什么连不上库/为什么所有人都被登出"时先看这行
        def take(name: str, env_value: str, generate, file_path: Path | None = None) -> str:
            resolved = resolve_secret(
                name=name,
                env_value=env_value,
                secrets_dir=secrets_dir,
                file_path=file_path,
                read_text=_read_secret_file,
                write_text=_write_secret_file,
                generate=generate,
            )
            logger.info("[SECRETS] %s 来源：%s", name, resolved.source)
            return resolved.value

        # 数据库口令：URL 里已经有口令就尊重原样（进阶用户指向外部库的场景）
        async_url = make_url(self.database_url)
        if not async_url.password:
            password = take(
                "db_password",
                self.db_password,
                lambda: secrets.token_hex(16),
                file_path=Path(self.db_password_file) if self.db_password_file else None,
            )
            self.db_password = password
            self.database_url = async_url.set(password=password).render_as_string(hide_password=False)
            sync_url = make_url(self.database_url_sync)
            if not sync_url.password:
                self.database_url_sync = sync_url.set(password=password).render_as_string(
                    hide_password=False
                )

        self.jwt_secret_key = take(
            "jwt_secret_key",
            self.jwt_secret_key,
            lambda: secrets.token_hex(32),
        )
        return self

    @model_validator(mode="after")
    def _check_encryption_key(self):
        """启动时检查加密密钥安全性

        策略：
        - 生产环境（ENVIRONMENT=production）：未设置或等于 JWT 密钥 → 中止启动
        - 开发环境：自动生成随机密钥并持久化到文件（避免每次重启生成新密钥导致已加密数据无法解密）
        """
        needs_generate = not self.encryption_key or self.encryption_key == self.jwt_secret_key

        if needs_generate:
            if self.is_production:
                # 生产环境：中止启动
                raise RuntimeError(
                    "[SECURITY] 生产环境必须设置独立的 ENCRYPTION_KEY 环境变量！"
                    "当前 ENCRYPTION_KEY 未设置或与 JWT_SECRET_KEY 相同，拒绝启动"
                )

            # 开发环境：尝试从持久化文件读取
            key_file = Path(self.data_dir) / "encryption_key"
            if key_file.exists():
                try:
                    self.encryption_key = key_file.read_text().strip()
                    if self.encryption_key and len(self.encryption_key) == 64:
                        logger.info("[SECURITY] 从持久化文件读取 ENCRYPTION_KEY")
                        return self
                except Exception:
                    pass

            # 文件不存在或无效：生成新密钥并持久化
            self.encryption_key = secrets.token_hex(32)
            try:
                key_file.parent.mkdir(parents=True, exist_ok=True)
                key_file.write_text(self.encryption_key)
                key_file.chmod(0o600)
                logger.warning(
                    f"[SECURITY] ENCRYPTION_KEY 已自动生成并持久化到 {key_file}"
                    f"（开发环境；生产环境请显式设置 ENCRYPTION_KEY）"
                )
            except OSError as e:
                logger.warning(
                    f"[SECURITY] ENCRYPTION_KEY 已自动生成但持久化失败: {e}"
                    f"（每次重启将生成新密钥，已加密数据可能无法解密）"
                )

        return self

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        """配置分层：init > DB 覆盖 > env > dotenv > secrets（pydantic-settings 官方机制）

        DB 覆盖来自 system_settings（管理员前端图形化修改），
        未覆盖的字段自动落到 env/默认——两种部署方式兼容。
        """
        from app.db_config_source import DBConfigSource
        return (
            init_settings,
            DBConfigSource(settings_cls),
            env_settings,
            dotenv_settings,
            file_secret_settings,
        )


settings = Settings()

# 上传/头像大小上限走「配置组」机制（system_settings.runtime_config，DB 持久化 + 热生效）：
# 覆盖由 app_config_service 在启动 / 保存时灌进 Settings（见 db_config_source），这里只读当前生效值。
# 以前这里有一套进程内 _runtime_overrides，管理页改完重启就回 env 默认——已删。
def get_effective_avatar_max_size_mb() -> int:
    return int(settings.avatar_max_size_mb)


def get_effective_upload_max_size_mb() -> int:
    return int(settings.upload_max_size_mb)


def get_effective_import_max_size_mb() -> int:
    """导入口径单独一个（与附件分开口径是故意的，见 services/upload_policy.py）。"""
    return int(settings.import_max_size_mb)
