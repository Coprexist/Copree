"""
LLM 厂商预设 — 常用 API 提供商的默认配置
每个预设含：base_url、聊天/工作/embedding 模型、是否支持深度推理、可用模型列表
"""

from typing import NotRequired, TypedDict

from app.utils.pure.protocols import protocol_for_preset


class ProviderPreset(TypedDict):
    """一家 API 提供商的预设——LLM 与语音（TTS）共用这一份形状。

    为什么要共用：给 AI 配"聊天 API"和配"语音 API"是同一件事（选预设 → 填 key →
    填模型/音色 → 测试 → 存），前端该是同一个组件。分成两张表只会让两边的校验、
    测试按钮、预设下拉各写一遍。差异全部落在 kind 上：
    - kind="llm"（缺省）：chat_model / work_model / models 必填
    - kind="voice"：voice_id / voices 必填，chat_model 系列不填
    """

    key: str
    label: str
    base_url: str
    api_key_url: str  # 获取 API Key 的官网链接
    # "llm"（缺省）| "voice" | "realtime"。**遍历预设的代码必须按它过滤**：语音不是一家
    # 模型厂商，顺着遍历去问 chat_model 会直接 KeyError（见 get_all_presets）。
    kind: NotRequired[str]
    chat_model: NotRequired[str]
    work_model: NotRequired[str]
    embedding_model: NotRequired[str]
    thinking_supported: NotRequired[bool]
    # 对端模板认不认"中间 system"（见 utils/pure/chat_template.py）：
    # anywhere（缺省，OpenAI/DeepSeek 语义）| leading（只能开头）| none（没有 system 角色）。
    # 只给**已知必然受限**的家写死；探测（template_probe）拿到的结论优先于它。
    system_layout: NotRequired[str]
    models: NotRequired[list[dict]]  # {value, label}
    # ── 语音（kind="voice"）──
    voice_id: NotRequired[str]       # 默认音色；用户可换成自己的（各家 id 体系不同，不校验格式）
    voices: NotRequired[list[dict]]  # 建议音色 {value, label}
    tts_model: NotRequired[str]      # 合成模型（openai-speech 的 model 参数）；落库到 default_secondary
    style_hint: NotRequired[bool]    # 是否吃自由语气描述（Breeze 的 instructions；MiniMax 只认枚举）
    # 语速范围（平台原生刻度）：{"minimum": 下界, "maximum": 上界} 覆盖协议默认范围；
    # False 表示该厂商不支持 speed；省略时沿用协议分支默认范围。
    speed: NotRequired[dict | bool]
    # ── 协议（三类共用）──
    # 请求形状的 key，见 utils/pure/protocols.py。voice 与 realtime 的协议随厂商而变，
    # 预设必须显式写（tests/test_protocol_registry.py 有守卫）；LLM 只有一种协议，留空按类别兜底。
    protocol: NotRequired[str]
    # 通话端点（wss）。base_url 仍是供应商根地址（https）：两类地址互换没有好处，
    # 反而会让「这个预设是不是聊天端点」变得说不清。
    ws_url: NotRequired[str]
    # 标了它的预设会在启动时直接变成一条"配置项"（见 services/agent/provider_bootstrap）：
    # 云端大厂与主流云厂商升级后应自动生效，不需要管理员逐家添加。本地推理引擎
    # （ollama、llama.cpp、lmstudio、vllm）不标：地址与端口因部署而异，自动补入的
    # 配置项无法直接使用。管理员删过的配置项不再补。
    auto_config: NotRequired[bool]
    # 这个厂商自己的"默认聊天/工作模型"（与平台全局默认区分）：托管模型网关才会写。
    global_default_chat_model: NotRequired[str | None]
    global_default_work_model: NotRequired[str | None]


PRESETS: dict[str, ProviderPreset] = {
    # ── DeepSeek ──
    "deepseek": {
        "key": "deepseek",
        "label": "DeepSeek",
        "auto_config": True,
        "base_url": "https://api.deepseek.com",
        "api_key_url": "https://platform.deepseek.com/api_keys",
        "chat_model": "deepseek-flash",
        "work_model": "deepseek-v4-pro",
        "embedding_model": "deepseek-embed",
        "thinking_supported": True,
        "models": [
            {"value": "deepseek-flash", "label": "DeepSeek V4.1 Flash（快速）"},
            {"value": "deepseek-v4-pro", "label": "DeepSeek V4 Pro（高质量）"},
        ],
    },

    # ── OpenAI ──
    "openai": {
        "key": "openai",
        "label": "OpenAI / ChatGPT",
        "auto_config": True,
        "base_url": "https://api.openai.com",
        "api_key_url": "https://platform.openai.com/api-keys",
        # 默认用最新旗舰；账号未开通时改 gpt-6.2-sol。这条链路只发 /chat/completions，
        # 只在 Responses API 目录里的型号（*-codex、realtime）不列，需要时手填。
        "chat_model": "gpt-6.3-astra",
        "work_model": "gpt-6.2-sol",
        "embedding_model": "text-embedding-3-small",
        "thinking_supported": False,
        "models": [
            {"value": "gpt-6.3-astra", "label": "GPT-6.3 Astra（最新旗舰）"},
            {"value": "gpt-6.2-astra", "label": "GPT-6.2 Astra"},
            {"value": "gpt-6.2-astra-pro", "label": "GPT-6.2 Astra Pro（最强）"},
            {"value": "gpt-6.2-sol", "label": "GPT-6.2 Sol（均衡）"},
            {"value": "gpt-6.2-sol-pro", "label": "GPT-6.2 Sol Pro"},
            {"value": "gpt-6.1-terra-pro", "label": "GPT-6.1 Terra Pro"},
            {"value": "gpt-5.6-sol", "label": "GPT-5.6 Sol（上一代旗舰）"},
            {"value": "gpt-5.6-sol-pro", "label": "GPT-5.6 Sol Pro（最强）"},
            {"value": "gpt-5.6-luna", "label": "GPT-5.6 Luna（均衡）"},
            {"value": "gpt-5.6-terra", "label": "GPT-5.6 Terra"},
            {"value": "gpt-5.5", "label": "GPT-5.5"},
            {"value": "gpt-5.5-pro", "label": "GPT-5.5 Pro"},
            {"value": "gpt-5.4", "label": "GPT-5.4"},
            {"value": "gpt-5.4-mini", "label": "GPT-5.4 Mini（快速）"},
            {"value": "gpt-5", "label": "GPT-5（上一代旗舰）"},
            {"value": "gpt-5-mini", "label": "GPT-5 Mini"},
            {"value": "gpt-5-nano", "label": "GPT-5 Nano（最省）"},
            {"value": "gpt-4.1", "label": "GPT-4.1"},
            {"value": "gpt-4o", "label": "GPT-4o"},
            {"value": "o4-mini", "label": "o4 Mini（推理）"},
        ],
    },

    # ── Azure OpenAI ──
    # 每个资源一个域名，预设给的是形状不是可直连地址：接入时把 <resource> 换成自己的资源名。
    # 模型名填 Azure 上建好的部署名（与 OpenAI 的模型 id 可以不同），鉴权头是 api-key 不是 Bearer。
    "azure-openai": {
        "key": "azure-openai",
        "label": "Azure OpenAI",
        "auto_config": True,
        "protocol": "azure-openai-chat",
        "base_url": "https://<resource>.openai.azure.com/openai/v1",
        "api_key_url": "https://portal.azure.com",
        "chat_model": "gpt-5.6-sol",
        "work_model": "gpt-5.6-sol",
        "embedding_model": "text-embedding-3-small",
        "thinking_supported": False,
        "models": [
            {"value": "gpt-5.6-sol", "label": "GPT-5.6 Sol（旗舰）"},
            {"value": "gpt-5.6-luna", "label": "GPT-5.6 Luna（均衡）"},
            {"value": "gpt-5.5", "label": "GPT-5.5"},
            {"value": "gpt-5.4", "label": "GPT-5.4"},
            {"value": "gpt-4o", "label": "GPT-4o"},
        ],
    },

    # ── Ollama 本地 ──
    # 模型清单**不写死**：本机装了什么只有端点自己知道，写死几个名字既漏也不准，
    # 还诱导用户手打一个不存在的 id。这里只给"连哪、怎么连"，清单由编辑器里的
    # 「刷新模型」现取（POST /user/test-api-connection → /v1/models，退 /api/tags）。
    "ollama": {
        "key": "ollama",
        "label": "Ollama（本地）",
        "base_url": "http://localhost:11434",
        "api_key_url": "",
        "embedding_model": "nomic-embed-text",
        "thinking_supported": False,
        # ollama 的 Go 模板只有开头一个 .System；多条 system 会被它合并到开头，
        # 每轮变的内容跑到最前面 → 前缀每轮失效（本地实测 0.21s vs 39.45s）
        "system_layout": "leading",
        "models": [],
    },

    # ── llama.cpp（llama-server --jinja）──
    # 模板是模型自带的 Jinja，直接执行：Qwen 系对非首条 system 会 raise_exception（500）
    "llama.cpp": {
        "key": "llama.cpp",
        "label": "llama.cpp（本地 llama-server）",
        "base_url": "http://localhost:8080",
        "api_key_url": "",
        "chat_model": "",
        "system_layout": "leading",
        "models": [],
    },

    # ── LM Studio（本地）──
    "lmstudio": {
        "key": "lmstudio",
        "label": "LM Studio（本地）",
        "base_url": "http://localhost:1234",
        "api_key_url": "",
        "chat_model": "",
        "system_layout": "anywhere",
        "models": [],
    },

    # ── vLLM（自托管）──
    "vllm": {
        "key": "vllm",
        "label": "vLLM（自托管）",
        "base_url": "http://localhost:8000",
        "api_key_url": "",
        "chat_model": "",
        "system_layout": "anywhere",
        "models": [],
    },

    # ── 通义千问 / DashScope ──
    "qwen": {
        "key": "qwen",
        "label": "通义千问（阿里云 DashScope）",
        "auto_config": True,
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "api_key_url": "https://dashscope.console.aliyun.com/apiKey",
        "chat_model": "qwen4-max",
        "work_model": "qwen3.8-max",
        "embedding_model": "text-embedding-v3",
        "thinking_supported": True,
        "models": [
            {"value": "qwen4-max", "label": "Qwen4 Max（旗舰，1M）"},
            {"value": "qwen4-35b-a3b", "label": "Qwen4 35B A3B"},
            {"value": "qwen3.8-max", "label": "Qwen3.8 Max"},
            {"value": "qwen3.8-flash", "label": "Qwen3.8 Flash（快速）"},
            {"value": "qwen3.7-plus", "label": "Qwen3.7 Plus（均衡）"},
            {"value": "qwen3.7-flash", "label": "Qwen3.7 Flash"},
            {"value": "qwen3-coder-flash", "label": "Qwen3 Coder Flash（代码）"},
            {"value": "qwen-plus", "label": "Qwen Plus（旧版均衡）"},
            {"value": "qwen-max", "label": "Qwen Max（旧版旗舰）"},
            {"value": "qwen-turbo", "label": "Qwen Turbo（旧版快速）"},
            {"value": "qwen3.6-plus", "label": "Qwen3.6 Plus"},
            {"value": "qwen3.6-flash", "label": "Qwen3.6 Flash"},
        ],
    },

    # ── Kimi / Moonshot ──
    "kimi": {
        "key": "kimi",
        "label": "Kimi（月之暗面 Moonshot）",
        "auto_config": True,
        "base_url": "https://api.moonshot.cn",
        "api_key_url": "https://platform.moonshot.cn/console/api-keys",
        "chat_model": "kimi-k3.1-pro",
        "work_model": "kimi-k3.1-pro-highspeed",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "kimi-k3.1-pro", "label": "Kimi K3.1 Pro（旗舰）"},
            {"value": "kimi-k3.1-pro-highspeed", "label": "Kimi K3.1 Pro HighSpeed（极速）"},
            {"value": "kimi-k3", "label": "Kimi K3"},
            {"value": "kimi-k2.7-code", "label": "Kimi K2.7 Code（即将下线）"},
            {"value": "kimi-k2.6", "label": "Kimi K2.6（即将下线）"},
        ],
    },

    # ── 智谱 GLM ──
    "zhipu": {
        "key": "zhipu",
        "label": "智谱 AI（GLM）",
        "auto_config": True,
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "api_key_url": "https://open.bigmodel.cn/usercenter/apikeys",
        "chat_model": "glm-5.4",
        "work_model": "glm-5.3",
        "embedding_model": "embedding-2",
        "thinking_supported": False,
        "models": [
            {"value": "glm-5.4", "label": "GLM-5.4（最新旗舰）"},
            {"value": "glm-5v-turbo", "label": "GLM-5V Turbo（多模态）"},
            {"value": "glm-5.3-flashx-legal", "label": "GLM-5.3-FlashX-Legal（法律）"},
            {"value": "glm-5.3", "label": "GLM-5.3"},
            {"value": "glm-5.3-highspeed", "label": "GLM-5.3-Highspeed（极速）"},
            {"value": "glm-5.3-flash", "label": "GLM-5.3-Flash（轻量免费档）"},
            {"value": "glm-5.2", "label": "GLM-5.2（1M 上下文）"},
            {"value": "glm-5.2-highspeed", "label": "GLM-5.2-Highspeed（极速）"},
            {"value": "glm-5.1", "label": "GLM-5.1（长程任务优化）"},
            {"value": "glm-5", "label": "GLM-5（基座模型）"},
            {"value": "glm-5-turbo", "label": "GLM-5-Turbo（轻量任务优化）"},
            {"value": "glm-4.7", "label": "GLM-4.7（上一代旗舰）"},
            {"value": "glm-4.7-flashx", "label": "GLM-4.7-FlashX（轻量高速）"},
            {"value": "glm-4.7-flash", "label": "GLM-4.7-Flash（免费模型）"},
            {"value": "glm-4.6", "label": "GLM-4.6（200K 上下文）"},
            {"value": "glm-4.5-air", "label": "GLM-4.5-Air（高性价比）"},
            {"value": "glm-4.5-airx", "label": "GLM-4.5-AirX（极速版本）"},
            {"value": "glm-4-long", "label": "GLM-4-Long（1M 上下文）"},
            {"value": "glm-4-flashx-250414", "label": "GLM-4-FlashX-250414（免费增强版）"},
            {"value": "glm-4-flash-250414", "label": "GLM-4-Flash-250414（免费版）"},
            {"value": "glm-4-plus", "label": "GLM-4-Plus（高性能）"},
            {"value": "glm-4-air-250414", "label": "GLM-4-Air-250414（基座模型）"},
            {"value": "glm-4-airx", "label": "GLM-4-AirX（极速推理）"},
        ],
    },

    # ── 硅基流动 SiliconFlow ──
    "siliconflow": {
        "key": "siliconflow",
        "label": "硅基流动 SiliconFlow",
        "auto_config": True,
        "base_url": "https://api.siliconflow.cn",
        "api_key_url": "https://cloud.siliconflow.cn/account/ak",
        "chat_model": "deepseek-ai/DeepSeek-V4-Flash",
        "work_model": "deepseek-ai/DeepSeek-V4-Pro",
        "embedding_model": "BAAI/bge-large-zh-v1.5",
        "thinking_supported": False,
        "models": [
            {"value": "deepseek-ai/DeepSeek-V4-Flash", "label": "DeepSeek V4 Flash（推荐）"},
            {"value": "deepseek-ai/DeepSeek-V4-Pro", "label": "DeepSeek V4 Pro"},
            {"value": "deepseek-ai/DeepSeek-V4-Flash-Vision-Exp", "label": "DeepSeek V4 Flash Vision"},
            {"value": "moonshotai/Kimi-K3", "label": "Kimi K3"},
            {"value": "Qwen/Qwen3.6-35B-A3B", "label": "Qwen3.6 35B A3B"},
            {"value": "Pro/zai-org/GLM-5.2", "label": "GLM 5.2"},
        ],
    },

    # ── Xiaomi MiMo（按量付费）──
    "xiaomi-mimo": {
        "key": "xiaomi-mimo",
        "label": "Xiaomi MiMo",
        "auto_config": True,
        "base_url": "https://api.xiaomimimo.com",
        "api_key_url": "https://platform.xiaomimimo.com/#/console/api-keys",
        "chat_model": "mimo-v2.6-flash",
        "work_model": "mimo-v2.6-pro",
        "embedding_model": "",
        "thinking_supported": True,
        "models": [
            {"value": "mimo-v2.6-pro", "label": "MiMo V2.6 Pro（旗舰）"},
            {"value": "mimo-v2.6-pro-ultraspeed", "label": "MiMo V2.6 Pro UltraSpeed（极速）"},
            {"value": "mimo-v2.6-flash", "label": "MiMo V2.6 Flash（快速）"},
            {"value": "mimo-v2.5-pro", "label": "MiMo V2.5 Pro（多模态，高质量）"},
            {"value": "mimo-v2.5", "label": "MiMo V2.5（多模态）"},
        ],
    },

    # ── Xiaomi MiMo Token Plan（订阅制）──
    "xiaomi-mimo-tp": {
        "key": "xiaomi-mimo-tp",
        "label": "Xiaomi MiMo（Token Plan 订阅）",
        "auto_config": True,
        "base_url": "https://token-plan-cn.xiaomimimo.com",
        "api_key_url": "https://platform.xiaomimimo.com/#/console/api-keys",
        "chat_model": "mimo-v2.6-flash",
        "work_model": "mimo-v2.6-pro",
        "embedding_model": "",
        "thinking_supported": True,
        "models": [
            {"value": "mimo-v2.6-pro", "label": "MiMo V2.6 Pro（旗舰）"},
            {"value": "mimo-v2.6-pro-ultraspeed", "label": "MiMo V2.6 Pro UltraSpeed（极速）"},
            {"value": "mimo-v2.6-flash", "label": "MiMo V2.6 Flash（快速）"},
            {"value": "mimo-v2.5-pro", "label": "MiMo V2.5 Pro（多模态，高质量）"},
            {"value": "mimo-v2.5", "label": "MiMo V2.5（多模态）"},
        ],
    },

    # ── Google Gemini ──
    "google": {
        "key": "google",
        "label": "Google Gemini",
        "auto_config": True,
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "api_key_url": "https://aistudio.google.com/apikey",
        "chat_model": "gemini-4-neon",
        "work_model": "gemini-4-hydrogen",
        "embedding_model": "text-embedding-004",
        "thinking_supported": False,
        "models": [
            {"value": "gemini-4-neon", "label": "Gemini 4 Neon（最新旗舰）"},
            {"value": "gemini-4-hydrogen", "label": "Gemini 4 Hydrogen"},
            {"value": "gemini-4-carbon", "label": "Gemini 4 Carbon"},
            {"value": "gemini-4-argon", "label": "Gemini 4 Argon"},
            {"value": "gemini-3.8-flash", "label": "Gemini 3.8 Flash"},
            {"value": "gemini-3.7-flash", "label": "Gemini 3.7 Flash"},
            {"value": "gemini-3.5-flash", "label": "Gemini 3.5 Flash（均衡）"},
            {"value": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash-Lite（轻量）"},
            {"value": "gemini-3.1-pro-preview", "label": "Gemini 3.1 Pro（旗舰预览）"},
            {"value": "gemini-2.5-pro", "label": "Gemini 2.5 Pro"},
            {"value": "gemini-2.5-flash", "label": "Gemini 2.5 Flash"},
        ],
    },

    # ── xAI Grok ──
    "xai": {
        "key": "xai",
        "label": "xAI Grok",
        "auto_config": True,
        "base_url": "https://api.x.ai/v1",
        "api_key_url": "https://console.x.ai",
        "chat_model": "grok-4.7",
        "work_model": "grok-4.7",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "grok-4.7", "label": "Grok 4.7（最新旗舰）"},
            {"value": "grok-4.6", "label": "Grok 4.6"},
            {"value": "grok-4.5", "label": "Grok 4.5"},
            {"value": "grok-4.3", "label": "Grok 4.3"},
        ],
    },

    # ── Groq（超快推理）──
    "groq": {
        "key": "groq",
        "label": "Groq",
        "auto_config": True,
        "base_url": "https://api.groq.com/openai/v1",
        "api_key_url": "https://console.groq.com/keys",
        "chat_model": "openai/gpt-oss-120b",
        "work_model": "qwen/qwen3.8-27b",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "openai/gpt-oss-120b", "label": "GPT-OSS 120B（推荐）"},
            {"value": "openai/gpt-oss-20b", "label": "GPT-OSS 20B（轻量）"},
            {"value": "qwen/qwen3.8-27b", "label": "Qwen3.8 27B"},
            {"value": "minimaxai/minimax-m2.7", "label": "MiniMax M2.7"},
            {"value": "meta-models/muse-spark-open", "label": "Muse Spark Open"},
        ],
    },

    # ── OpenRouter（一个 Key 聚各家）──
    "openrouter": {
        "key": "openrouter",
        "label": "OpenRouter（聚合）",
        "auto_config": True,
        "base_url": "https://openrouter.ai/api/v1",
        "api_key_url": "https://openrouter.ai/keys",
        "chat_model": "openai/gpt-6.3-astra",
        "work_model": "anthropic/claude-fable-5.2",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            # Responses-only 的模型（GPT-6 Astra 这类）原生 API 用不了，OpenRouter 已经替我们
            # 转成 chat/completions，这条路是零改动用上它们的方式
            {"value": "openai/gpt-6.3-astra", "label": "GPT-6.3 Astra（经网关）"},
            {"value": "anthropic/claude-fable-5.2", "label": "Claude Fable 5.2"},
            {"value": "google/gemini-4-neon", "label": "Gemini 4 Neon"},
            {"value": "moonshotai/kimi-k3.1-pro", "label": "Kimi K3.1 Pro"},
            {"value": "qwen/qwen4-max", "label": "Qwen4 Max"},
            {"value": "z-ai/glm-5.4", "label": "GLM-5.4"},
            {"value": "minimax/minimax-m4", "label": "MiniMax M4"},
            {"value": "deepseek/deepseek-v4.1-flash-1017", "label": "DeepSeek V4.1 Flash"},
        ],
    },

    # ── Mistral ──
    "mistral": {
        "key": "mistral",
        "label": "Mistral",
        "auto_config": True,
        "base_url": "https://api.mistral.ai/v1",
        "api_key_url": "https://console.mistral.ai/api-keys",
        "chat_model": "mistral-large-4",
        "work_model": "mistral-medium-3.5",
        "embedding_model": "mistral-embed",
        "thinking_supported": False,
        "models": [
            {"value": "mistral-large-4", "label": "Mistral Large 4（旗舰，预览）"},
            {"value": "mistral-medium-3.5", "label": "Mistral Medium 3.5"},
            {"value": "mistral-small-2603", "label": "Mistral Small 2603"},
            {"value": "codestral-2508", "label": "Codestral 2508（代码）"},
            {"value": "mistral-large-latest", "label": "Mistral Large（别名）"},
            {"value": "mistral-medium-latest", "label": "Mistral Medium（均衡）"},
            {"value": "mistral-small-latest", "label": "Mistral Small（快速）"},
            {"value": "codestral-latest", "label": "Codestral（代码）"},
            {"value": "devstral-latest", "label": "Devstral（编码 agent）"},
        ],
    },

    # ── Together（聚合，按量）──
    "together": {
        "key": "together",
        "label": "Together AI",
        "auto_config": True,
        "base_url": "https://api.together.ai/v1",
        "api_key_url": "https://api.together.ai/settings/api-keys",
        "chat_model": "moonshotai/Kimi-K3.1-Pro",
        "work_model": "deepseek-ai/DeepSeek-V4.1-Flash-1017",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "moonshotai/Kimi-K3.1-Pro", "label": "Kimi K3.1 Pro（推荐）"},
            {"value": "deepseek-ai/DeepSeek-V4.1-Flash-1017", "label": "DeepSeek V4.1 Flash"},
            {"value": "deepseek-ai/DeepSeek-V4-Pro", "label": "DeepSeek V4 Pro"},
            {"value": "deepseek-ai/DeepSeek-V4-Flash-0731", "label": "DeepSeek V4 Flash 0731"},
            {"value": "Qwen/Qwen3.7-Max", "label": "Qwen3.7 Max"},
            {"value": "Qwen/Qwen3.6-Plus", "label": "Qwen3.6 Plus"},
            {"value": "MiniMaxAI/MiniMax-M3", "label": "MiniMax M3"},
            {"value": "google/gemma-4-31B-it", "label": "Gemma 4 31B"},
        ],
    },

    # ── Fireworks（聚合，按量）──
    "fireworks": {
        "key": "fireworks",
        "label": "Fireworks AI",
        "auto_config": True,
        "base_url": "https://api.fireworks.ai/inference/v1",
        "api_key_url": "https://fireworks.ai/account/api-keys",
        "chat_model": "accounts/fireworks/models/kimi-k3p1-pro",
        "work_model": "accounts/fireworks/models/glm-5p3",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "accounts/fireworks/models/kimi-k3p1-pro", "label": "Kimi K3.1 Pro（推荐）"},
            {"value": "accounts/fireworks/models/deepseek-v4p1-flash-1017", "label": "DeepSeek V4.1 Flash"},
            {"value": "accounts/fireworks/models/kimi-k3", "label": "Kimi K3"},
            {"value": "accounts/fireworks/routers/kimi-k3-fast", "label": "Kimi K3 Fast"},
            {"value": "accounts/fireworks/models/glm-5p3", "label": "GLM 5.3"},
            {"value": "accounts/fireworks/models/glm-5p3-flash", "label": "GLM 5.3 Flash"},
            {"value": "accounts/fireworks/models/glm-5p2", "label": "GLM 5.2"},
        ],
    },

    # ── Cerebras（超快推理）──
    "cerebras": {
        "key": "cerebras",
        "label": "Cerebras",
        "auto_config": True,
        "base_url": "https://api.cerebras.ai/v1",
        "api_key_url": "https://cloud.cerebras.ai",
        "chat_model": "qwen-3.8-27b",
        "work_model": "gpt-oss-120b",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "qwen-3.8-27b", "label": "Qwen3.8 27B（推荐）"},
            {"value": "gpt-oss-120b", "label": "GPT-OSS 120B"},
        ],
    },

    # ── NVIDIA NIM ──
    "nvidia": {
        "key": "nvidia",
        "label": "NVIDIA NIM",
        "auto_config": True,
        "base_url": "https://integrate.api.nvidia.com/v1",
        "api_key_url": "https://build.nvidia.com",
        "chat_model": "kimi-k3.1-pro",
        "work_model": "deepseek-ai/deepseek-v4-pro-0813",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "kimi-k3.1-pro", "label": "Kimi K3.1 Pro（推荐）"},
            {"value": "glm-5-3-flash", "label": "GLM-5.3 Flash"},
            {"value": "minimax-m3.1-flash", "label": "MiniMax M3.1 Flash"},
            {"value": "deepseek-ai/deepseek-v4-pro-0813", "label": "DeepSeek V4 Pro 0813"},
            {"value": "deepseek-ai/deepseek-v4-flash-0731", "label": "DeepSeek V4 Flash 0731"},
            {"value": "minimaxai/minimax-m3", "label": "MiniMax M3"},
            {"value": "moonshotai/kimi-k2.6", "label": "Kimi K2.6"},
            {"value": "meta/muse-glimmer-30b", "label": "Muse Glimmer 30B"},
        ],
    },

    # ── HuggingFace Router ──
    "huggingface": {
        "key": "huggingface",
        "label": "HuggingFace Router",
        "auto_config": True,
        "base_url": "https://router.huggingface.co/v1",
        "api_key_url": "https://huggingface.co/settings/tokens",
        "chat_model": "deepseek-ai/DeepSeek-V4.1-Flash",
        "work_model": "moonshotai/Kimi-K3.1-Pro",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "deepseek-ai/DeepSeek-V4.1-Flash", "label": "DeepSeek V4.1 Flash（推荐）"},
            {"value": "moonshotai/Kimi-K3.1-Pro", "label": "Kimi K3.1 Pro"},
            {"value": "MiniMaxAI/MiniMax-M4", "label": "MiniMax M4"},
            {"value": "Qwen/Qwen4-Max", "label": "Qwen4 Max"},
        ],
    },

    # ── Baseten ──
    "baseten": {
        "key": "baseten",
        "label": "Baseten",
        "auto_config": True,
        "base_url": "https://inference.baseten.co/v1",
        "api_key_url": "https://app.baseten.co/settings/api_keys",
        "chat_model": "deepseek-ai/DeepSeek-V4-Pro",
        "work_model": "moonshotai/Kimi-K3.1-Pro",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "deepseek-ai/DeepSeek-V4-Pro", "label": "DeepSeek V4 Pro"},
            {"value": "deepseek-ai/DeepSeek-V4-Flash-0731", "label": "DeepSeek V4 Flash 0731"},
            {"value": "moonshotai/Kimi-K3.1-Pro", "label": "Kimi K3.1 Pro"},
            {"value": "moonshotai/Kimi-K3", "label": "Kimi K3"},
            {"value": "zai-org/GLM-5.3", "label": "GLM-5.3"},
            {"value": "openai/gpt-oss-120b", "label": "GPT-OSS 120B"},
        ],
    },

    # ── 蚂蚁 Ling ──
    "ant-ling": {
        "key": "ant-ling",
        "label": "蚂蚁 Ling",
        "auto_config": True,
        "base_url": "https://api.ant-ling.com/v1",
        "api_key_url": "https://api.ant-ling.com",
        "chat_model": "Ling-3.0-flash",
        "work_model": "Ling-2.6-1T",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "Ling-3.0-flash", "label": "Ling 3.0 Flash（推荐）"},
            {"value": "Ling-3.0-flash-VL", "label": "Ling 3.0 Flash VL（多模态）"},
            {"value": "Ling-2.6-1T", "label": "Ling 2.6 1T（旗舰）"},
            {"value": "Ling-2.6-flash", "label": "Ling 2.6 Flash"},
            {"value": "Ring-2.6-1T", "label": "Ring 2.6 1T（推理）"},
        ],
    },

    # ── 2026-12 补齐的大厂（全部 OpenAI 兼容，直接挂 openai-chat）──
    # 只写地址、Key 入口与模型清单；请求形状由协议决定，这里不出现任何请求代码。
    "volcengine-ark": {
        "key": "volcengine-ark",
        "label": "火山方舟（豆包）",
        "auto_config": True,
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "api_key_url": "https://console.volcengine.com/ark",
        "chat_model": "doubao-seed-2-1-pro-260915",
        "work_model": "doubao-seed-2-1-turbo-260628",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "doubao-seed-2-1-pro-260915", "label": "豆包 Seed 2.1 Pro（旗舰）"},
            {"value": "doubao-seed-2-1-turbo-260628", "label": "豆包 Seed 2.1 Turbo"},
            {"value": "doubao-seed-2-1-lite-260915", "label": "豆包 Seed 2.1 Lite（轻量）"},
            {"value": "doubao-seed-2-0-pro-260215", "label": "豆包 Seed 2.0 Pro"},
            {"value": "doubao-seed-evolving", "label": "豆包 Seed Evolving"},
        ],
    },
    "qianfan": {
        "key": "qianfan",
        "label": "百度千帆",
        "auto_config": True,
        "base_url": "https://qianfan.baidubce.com/v2",
        "api_key_url": "https://console.bce.baidu.com/qianfan",
        "chat_model": "ernie-5.1",
        "work_model": "ernie-5.5-flash-preview",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "ernie-5.1", "label": "文心 ERNIE 5.1（旗舰）"},
            {"value": "ernie-5.5-flash-preview", "label": "文心 ERNIE 5.5 Flash（预览）"},
            {"value": "ernie-4.5-turbo-20260402", "label": "文心 ERNIE 4.5 Turbo"},
            {"value": "ernie-4.5", "label": "文心 ERNIE 4.5"},
            {"value": "deepseek-v4-pro", "label": "DeepSeek V4 Pro（托管）"},
            {"value": "glm-5.4", "label": "GLM-5.4（托管）"},
            {"value": "qwen3.5-397b-a17b", "label": "Qwen3.5 397B A17B"},
        ],
    },
    "tencent-hunyuan": {
        "key": "tencent-hunyuan",
        "label": "腾讯混元（TokenHub）",
        "auto_config": True,
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        "api_key_url": "https://console.cloud.tencent.com/hunyuan",
        "chat_model": "hy4",
        "work_model": "hy4-flash",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "hy4", "label": "混元 HY4（旗舰）"},
            {"value": "hy4-flash", "label": "混元 HY4 Flash（低成本）"},
            {"value": "hy3", "label": "混元 HY3"},
            {"value": "hunyuan-role-latest", "label": "混元角色扮演"},
            {"value": "deepseek-v4-pro", "label": "DeepSeek V4 Pro（托管）"},
        ],
    },
    "xfyun": {
        "key": "xfyun",
        "label": "讯飞星火",
        "auto_config": True,
        "base_url": "https://spark-api-open.xf-yun.com/v1",
        "api_key_url": "https://console.xfyun.cn/services/cbm",
        "chat_model": "4.0Ultra",
        "work_model": "generalv3.5",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "4.0Ultra", "label": "星火 4.0 Ultra"},
            {"value": "generalv3.5", "label": "星火 Max（generalv3.5）"},
            {"value": "max-32k", "label": "星火 Max 32K"},
            {"value": "generalv3", "label": "星火 Pro（generalv3）"},
            {"value": "pro-128k", "label": "星火 Pro 128K"},
            {"value": "lite", "label": "星火 Lite（免费）"},
        ],
    },
    "minimax-llm-cn": {
        "key": "minimax-llm-cn",
        "label": "MiniMax（国内站·文字）",
        "auto_config": True,
        "base_url": "https://api.minimax.cn/v1",
        "api_key_url": "https://platform.minimaxi.com",
        "chat_model": "MiniMax-M4",
        "work_model": "MiniMax-M3.1-Flash",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "MiniMax-M4", "label": "MiniMax M4（旗舰，多模态）"},
            {"value": "MiniMax-M3.1-Flash", "label": "MiniMax M3.1 Flash"},
            {"value": "MiniMax-M3", "label": "MiniMax M3"},
            {"value": "MiniMax-M2.7", "label": "MiniMax M2.7"},
            {"value": "MiniMax-Text-01", "label": "MiniMax Text 01"},
        ],
    },
    "minimax-llm-intl": {
        "key": "minimax-llm-intl",
        "label": "MiniMax（国际站·文字）",
        "auto_config": True,
        "base_url": "https://api.minimax.io/v1",
        "api_key_url": "https://platform.minimax.io",
        "chat_model": "MiniMax-M4",
        "work_model": "MiniMax-M3.1-Flash",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "MiniMax-M4", "label": "MiniMax M4（旗舰，多模态）"},
            {"value": "MiniMax-M3.1-Flash", "label": "MiniMax M3.1 Flash"},
            {"value": "MiniMax-M3", "label": "MiniMax M3"},
            {"value": "MiniMax-M2.7", "label": "MiniMax M2.7"},
        ],
    },
    "stepfun": {
        "key": "stepfun",
        "label": "阶跃星辰 StepFun",
        "auto_config": True,
        "base_url": "https://api.stepfun.com/v1",
        "api_key_url": "https://platform.stepfun.com/interface-key",
        "chat_model": "step-5",
        "work_model": "step-3.7-flash",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "step-5", "label": "Step-5（旗舰，1M）"},
            {"value": "step-5-preview", "label": "Step-5 预览"},
            {"value": "step-3.7-flash", "label": "Step-3.7 Flash"},
            {"value": "step-3.5-flash", "label": "Step-3.5 Flash"},
            {"value": "step-1o-turbo-vision", "label": "Step-1o Turbo Vision（多模态）"},
        ],
    },
    "baichuan": {
        "key": "baichuan",
        "label": "百川智能",
        "auto_config": True,
        "base_url": "https://api.baichuan-ai.com/v1",
        "api_key_url": "https://platform.baichuan-ai.com/console/apikey",
        "chat_model": "Baichuan4-Turbo",
        "work_model": "Baichuan4-Air",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "Baichuan4-Turbo", "label": "Baichuan4 Turbo（推荐）"},
            {"value": "Baichuan4-Air", "label": "Baichuan4 Air（轻量）"},
            {"value": "Baichuan4", "label": "Baichuan4"},
            {"value": "Baichuan-M3-Plus", "label": "百川医疗 M3 Plus"},
            {"value": "Baichuan3-Turbo", "label": "Baichuan3 Turbo"},
        ],
    },
    "sensenova": {
        "key": "sensenova",
        "label": "商汤日日新 SenseNova",
        "auto_config": True,
        "base_url": "https://token.sensenova.cn/v1",
        "api_key_url": "https://platform.sensenova.cn",
        "chat_model": "sensenova-6.8-flash",
        "work_model": "sensenova-6.8-flash-lite",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "sensenova-6.8-flash", "label": "日日新 6.8 Flash（旗舰）"},
            {"value": "sensenova-6.8-flash-lite", "label": "日日新 6.8 Flash Lite"},
        ],
    },
    "huawei-pangu": {
        "key": "huawei-pangu",
        "label": "华为云盘古（MaaS）",
        "auto_config": True,
        "base_url": "https://api.modelarts-maas.com/openai/v1",
        "api_key_url": "https://console.huaweicloud.com/modelarts",
        "chat_model": "openPangu-2.0-Flash",
        "work_model": "openPangu-2.0-Pro",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "openPangu-2.0-Flash", "label": "盘古 2.0 Flash（512K）"},
            {"value": "openPangu-2.0-Pro", "label": "盘古 2.0 Pro（505B MoE）"},
        ],
    },
    "nebius": {
        "key": "nebius",
        "label": "Nebius AI Studio",
        "auto_config": True,
        "base_url": "https://api.studio.nebius.ai/v1",
        "api_key_url": "https://studio.nebius.ai",
        "chat_model": "deepseek-ai/DeepSeek-V4.1-Flash-1017",
        "work_model": "moonshotai/Kimi-K3.1-Pro",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "deepseek-ai/DeepSeek-V4.1-Flash-1017", "label": "DeepSeek V4.1 Flash"},
            {"value": "deepseek-ai/DeepSeek-V4-Pro-0813", "label": "DeepSeek V4 Pro"},
            {"value": "moonshotai/Kimi-K3.1-Pro", "label": "Kimi K3.1 Pro"},
            {"value": "zai-org/GLM-5.4", "label": "GLM-5.4"},
        ],
    },
    "sambanova": {
        "key": "sambanova",
        "label": "SambaNova Cloud",
        "auto_config": True,
        "base_url": "https://api.sambanova.ai/v1",
        "api_key_url": "https://cloud.sambanova.ai",
        "chat_model": "gpt-oss-120b",
        "work_model": "MiniMax-M3.1-Flash",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "gpt-oss-120b", "label": "GPT-OSS 120B（推荐）"},
            {"value": "MiniMax-M3.1-Flash", "label": "MiniMax M3.1 Flash（预览）"},
            {"value": "GLM-5.3", "label": "GLM-5.3（预览）"},
            {"value": "gemma-4-31B-it", "label": "Gemma 4 31B（预览）"},
        ],
    },
    "chutes": {
        "key": "chutes",
        "label": "Chutes",
        "auto_config": True,
        "base_url": "https://llm.chutes.ai/v1",
        "api_key_url": "https://chutes.ai/app",
        "chat_model": "deepseek-ai/DeepSeek-V4-Flash-0731",
        "work_model": "deepseek-ai/DeepSeek-V4.1-Flash-1017",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "deepseek-ai/DeepSeek-V4-Flash-0731", "label": "DeepSeek V4 Flash"},
            {"value": "deepseek-ai/DeepSeek-V4.1-Flash-1017", "label": "DeepSeek V4.1 Flash"},
            {"value": "moonshotai/Kimi-K3", "label": "Kimi K3"},
            {"value": "minimax/minimax-m4", "label": "MiniMax M4"},
        ],
    },
    "venice": {
        "key": "venice",
        "label": "Venice AI",
        "auto_config": True,
        "base_url": "https://api.venice.ai/api/v1",
        "api_key_url": "https://venice.ai/settings/api",
        "chat_model": "deepseek-v4-1-flash-1017-uncensored",
        "work_model": "venice-uncensored-1-2",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "deepseek-v4-1-flash-1017-uncensored", "label": "DeepSeek V4.1 Flash Uncensored"},
            {"value": "venice-uncensored-1-2", "label": "Venice Uncensored 1.2"},
            {"value": "venice-uncensored-role-play", "label": "Venice Uncensored Role Play"},
            {"value": "kimi-k2-5", "label": "Kimi K2.5"},
        ],
    },
    "cohere": {
        "key": "cohere",
        "label": "Cohere（OpenAI 兼容层）",
        "auto_config": True,
        "base_url": "https://api.cohere.ai/compatibility/v1",
        "api_key_url": "https://dashboard.cohere.com/api-keys",
        "chat_model": "command-a-plus-05-2026",
        "work_model": "command-a-03-2025",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "command-a-plus-05-2026", "label": "Command A Plus（2026-05）"},
            {"value": "command-a-03-2025", "label": "Command A（2025-03）"},
            {"value": "command-r-plus-08-2024", "label": "Command R+（2024-08）"},
        ],
    },
    "deepinfra": {
        "key": "deepinfra",
        "label": "DeepInfra",
        "auto_config": True,
        "base_url": "https://api.deepinfra.com/v1/openai",
        "api_key_url": "https://deepinfra.com/dash/api_keys",
        "chat_model": "deepseek-ai/DeepSeek-V4-Flash",
        "work_model": "deepseek-ai/DeepSeek-V4-Pro",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "deepseek-ai/DeepSeek-V4-Flash", "label": "DeepSeek V4 Flash"},
            {"value": "deepseek-ai/DeepSeek-V4-Pro", "label": "DeepSeek V4 Pro"},
        ],
    },
    "novita": {
        "key": "novita",
        "label": "Novita AI",
        "auto_config": True,
        "base_url": "https://api.novita.ai/openai",
        "api_key_url": "https://novita.ai/settings/key-management",
        "chat_model": "deepseek/deepseek-v4-flash",
        "work_model": "deepseek/deepseek-v4-pro",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [],
    },
    "modelscope": {
        "key": "modelscope",
        "label": "ModelScope 魔搭",
        "auto_config": True,
        "base_url": "https://api-inference.modelscope.cn/v1",
        "api_key_url": "https://modelscope.cn/my/myaccesstoken",
        "chat_model": "Qwen/Qwen3-Coder-480B-A35B-Instruct",
        "work_model": "",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "Qwen/Qwen3-Coder-480B-A35B-Instruct", "label": "Qwen3 Coder 480B A35B"},
        ],
    },
    "anthropic": {
        "key": "anthropic",
        "label": "Anthropic Claude（OpenAI 兼容层）",
        "auto_config": True,
        "base_url": "https://api.anthropic.com/v1",
        "api_key_url": "https://console.anthropic.com/settings/keys",
        "chat_model": "claude-opus-5.5",
        "work_model": "claude-sonnet-5.5",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "claude-fable-5.2", "label": "Claude Fable 5.2"},
            {"value": "claude-opus-5.5", "label": "Claude Opus 5.5（旗舰）"},
            {"value": "claude-sonnet-5.5", "label": "Claude Sonnet 5.5（均衡）"},
            {"value": "claude-haiku-5.5", "label": "Claude Haiku 5.5（快速）"},
        ],
    },

    # ── 语音（kind="voice"）：TTS 提供商，与 LLM 同一份清单、不同分组 ──
    # 语音是另一套凭据、另一套端点，跟聊天没有复用关系；放同一张表只为让配置界面
    # 只有一套组件（预设下拉 → base_url → key → 音色/模型 → 检测 → 保存）。
    "elevenlabs": {
        "key": "elevenlabs",
        "label": "ElevenLabs",
        "kind": "voice",
        "protocol": "elevenlabs-tts",
        "base_url": "https://api.elevenlabs.io/v1",
        "api_key_url": "https://elevenlabs.io/app/settings/api-keys",
        "tts_model": "eleven_multilingual_v2",
        "voice_id": "",
        "voices": [],
        # ElevenLabs 不收自由语气描述：音色与模型决定念法
        "style_hint": False,
        "speed": {"minimum": 0.7, "maximum": 1.2},
    },
    "azure-openai-tts": {
        "key": "azure-openai-tts",
        "label": "Azure OpenAI 语音合成",
        "kind": "voice",
        "protocol": "azure-openai-speech",
        "base_url": "https://<resource>.openai.azure.com/openai/v1",
        "api_key_url": "https://portal.azure.com",
        "tts_model": "gpt-4o-mini-tts",
        "voice_id": "",
        "voices": [],
        "style_hint": False,
        "speed": {"minimum": 0.25, "maximum": 4.0},
    },

    # OpenAI 兼容语音合成（/audio/speech）下的厂商：只换地址、Key 与合成模型，请求形状相同。
    # 音色仍然留空：voice_id 是账号资源（OpenAI 的音色名通用，但账号可用范围仍由 Key 决定），
    # 由用户在配置档里选；这里只给模型默认值。
    "openai-tts": {
        "key": "openai-tts",
        "label": "OpenAI 语音合成",
        "kind": "voice",
        "protocol": "openai-speech",
        "base_url": "https://api.openai.com",
        "api_key_url": "https://platform.openai.com/api-keys",
        "tts_model": "gpt-4o-mini-tts",
        "voice_id": "",
        "voices": [],
        "style_hint": False,
        "speed": {"minimum": 0.25, "maximum": 4.0},
    },
    "groq-tts": {
        "key": "groq-tts",
        "label": "Groq 语音合成（Orpheus）",
        "kind": "voice",
        "protocol": "openai-speech",
        "base_url": "https://api.groq.com/openai/v1",
        "api_key_url": "https://console.groq.com/keys",
        "tts_model": "canopylabs/orpheus-v1-english",
        "voice_id": "",
        "voices": [],
        "style_hint": False,
        "speed": False,
    },
    "siliconflow-tts": {
        "key": "siliconflow-tts",
        "label": "硅基流动语音合成",
        "kind": "voice",
        "protocol": "openai-speech",
        "base_url": "https://api.siliconflow.cn/v1",
        "api_key_url": "https://cloud.siliconflow.cn/account/ak",
        "tts_model": "FunAudioLLM/CosyVoice2-0.5B",
        "voice_id": "",
        "voices": [],
        "style_hint": False,
        "speed": False,
    },

    "breeze": {
        "key": "breeze",
        "label": "BreezeBlue",
        "kind": "voice",
        "protocol": "breeze-tts",
        "base_url": "https://api.breeze.blue/v1",
        "api_key_url": "https://api.breeze.blue",
        "tts_model": "breeze-tts-2",
        # 音色 id 是账号资源：Breeze 的音色在平台上建/克隆出来才存在，只对创建它的那把 Key 有效。
        # 预设里代填任何一个具体 id，别人用自己的 Key 接进来第一次合成就是上游 4xx，还看不到原因；
        # 所以这里只给地址与 Key 入口，音色由用户填自己账号下的（Breeze 形如 voc_xxxx，MiniMax 如 male-qn-qingse）。
        "voice_id": "",
        "voices": [],
        # Breeze 吃自由语气描述（请求体的 instructions），AI 想怎么说就怎么写
        "style_hint": True,
        "speed": {"minimum": 0.5, "maximum": 2.0},
    },
    # MiniMax 国内站与国际站互不相通（用错站的 key 一律 2049 invalid api key），
    # 所以拆成两条预设让用户自己选，不做"自动猜站在哪边"。
    "minimax-cn": {
        "key": "minimax-cn",
        "label": "MiniMax（国内站）",
        "kind": "voice",
        "protocol": "minimax-tts",
        "base_url": "https://api.minimaxi.com/v1",
        "api_key_url": "https://platform.minimaxi.com",
        "tts_model": "speech-2.8-hd",
        "voice_id": "",
        "voices": [],
        # MiniMax 的语气只有枚举（emotion），不收自由文案
        "style_hint": False,
        "speed": {"minimum": 0.5, "maximum": 2.0},
    },
    "minimax-intl": {
        "key": "minimax-intl",
        "label": "MiniMax（国际站）",
        "kind": "voice",
        "protocol": "minimax-tts",
        "base_url": "https://api.minimax.io/v1",
        "api_key_url": "https://platform.minimax.io",
        "voice_id": "",
        "voices": [],
        "style_hint": False,
        "speed": {"minimum": 0.5, "maximum": 2.0},
    },

    # ── 实时语音（kind="realtime"）：一次通话、双向音频 ──
    # 与 TTS 分开：TTS 是"文字转成声音"，实时语音是"边说边听"，端点、计费口径、
    # 能力面都不同；混在一个下拉里，选错的人要连不上才知道选错了。
    # base_url 是供应商根地址，通话端点写在 ws_url；模型名以 ?model= 拼在 ws_url 后（这两家都如此）。
    # 模型与音色都只列「已知可用」的：上新的自己填，列表不追着厂商更新。
    "qwen-audio-live": {
        "key": "qwen-audio-live",
        "label": "通义千问 实时语音（Qwen-Audio-Live）",
        "kind": "realtime",
        "protocol": "qwen-live",
        "base_url": "https://dashscope.aliyuncs.com",
        # 旧端点仍可用但不保证长期；新开通的账号建议手填
        # wss://<WorkspaceId>.cn-beijing.maas.aliyuncs.com/api-ws/v1/live
        "ws_url": "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
        "api_key_url": "https://bailian.console.aliyun.com",
        # 双工（turn_detection.type=duplex）要求前台模型是这一档，见官方「客户端事件」文档
        "chat_model": "qwen-audio-4.0-realtime-preview",
        "models": [
            {"value": "qwen-audio-4.0-realtime-preview", "label": "Qwen Audio 4.0（双工）"},
            {"value": "qwen-audio-3.1-realtime-flash", "label": "Qwen Audio 3.1 Flash（低延迟）"},
        ],
        # 音色 id 用官方文档里的取值（默认 yunshu，官方推荐 zhixia）；仍可手填其它
        "voice_id": "zhixia",
        "voices": [
            {"value": "zhixia", "label": "知夏（推荐）"},
            {"value": "yunshu", "label": "云舒（默认）"},
            {"value": "xiaoman", "label": "小满"},
            {"value": "wanfeng", "label": "晚风"},
            {"value": "qingyou", "label": "清幽"},
            {"value": "poxiao", "label": "破晓"},
            {"value": "maiya", "label": "麦芽"},
            {"value": "wulong", "label": "乌龙"},
            {"value": "xuesong", "label": "雪松"},
        ],
    },
    "openai-realtime": {
        "key": "openai-realtime",
        "label": "OpenAI 实时语音（Realtime API）",
        "kind": "realtime",
        "protocol": "openai-realtime",
        "base_url": "https://api.openai.com",
        "ws_url": "wss://api.openai.com/v1/realtime",
        "api_key_url": "https://platform.openai.com/api-keys",
        "chat_model": "gpt-realtime-2.1",
        "voice_id": "alloy",
        "models": [
            {"value": "gpt-realtime-2.1", "label": "GPT Realtime 2.1（最新）"},
            {"value": "gpt-realtime-2.1-mini", "label": "GPT Realtime 2.1 Mini（低成本）"},
            {"value": "gpt-realtime", "label": "GPT Realtime（旧版）"},
        ],
        "voices": [
            {"value": "alloy", "label": "Alloy"},
            {"value": "ash", "label": "Ash"},
            {"value": "ballad", "label": "Ballad"},
            {"value": "coral", "label": "Coral"},
            {"value": "cedar", "label": "Cedar"},
            {"value": "echo", "label": "Echo"},
            {"value": "marin", "label": "Marin"},
            {"value": "sage", "label": "Sage"},
            {"value": "shimmer", "label": "Shimmer"},
            {"value": "verse", "label": "Verse"},
        ],
    },
    "azure-openai-realtime": {
        "key": "azure-openai-realtime",
        "label": "Azure OpenAI 实时语音",
        "kind": "realtime",
        "protocol": "azure-openai-realtime",
        # 每个资源一个域名：接入时把 <resource> 换成自己的资源名，模型填部署名
        "base_url": "https://<resource>.openai.azure.com",
        "ws_url": "wss://<resource>.openai.azure.com/openai/v1/realtime",
        "api_key_url": "https://portal.azure.com",
        "chat_model": "gpt-realtime-2.1",
        "voice_id": "alloy",
        "models": [
            {"value": "gpt-realtime-2.1", "label": "GPT Realtime 2.1（最新）"},
            {"value": "gpt-realtime-2.1-mini", "label": "GPT Realtime 2.1 Mini（低成本）"},
        ],
        "voices": [
            {"value": "alloy", "label": "Alloy"},
            {"value": "ash", "label": "Ash"},
            {"value": "ballad", "label": "Ballad"},
            {"value": "coral", "label": "Coral"},
            {"value": "cedar", "label": "Cedar"},
            {"value": "echo", "label": "Echo"},
            {"value": "marin", "label": "Marin"},
            {"value": "sage", "label": "Sage"},
            {"value": "shimmer", "label": "Shimmer"},
            {"value": "verse", "label": "Verse"},
        ],
    },

    # ── 语音合成（国内私有协议）──
    # 音色 id 同样不代填：这六家虽然多数有公开音色，但音色列表会随账号权限变化，
    # 由用户在厂商编辑器或配置档里填自己可用的音色。
    "dashscope-tts": {
        "key": "dashscope-tts",
        "label": "通义语音合成（阿里云百炼）",
        "kind": "voice",
        "protocol": "dashscope-tts",
        # 接口地址带业务空间子域名：接入时把 <WorkspaceId> 换成自己的业务空间 ID
        "base_url": "https://<WorkspaceId>.cn-beijing.maas.aliyuncs.com",
        "api_key_url": "https://bailian.console.aliyun.com",
        "tts_model": "qwen-audio-3.1-tts-flash",
        "style_hint": True,
    },
    "volcengine-tts": {
        "key": "volcengine-tts",
        "label": "火山引擎语音合成（Seed-TTS）",
        "kind": "voice",
        "protocol": "volcengine-tts",
        "base_url": "https://openspeech.bytedance.com",
        "api_key_url": "https://console.volcengine.com/speech/app",
        # tts_model 作为 X-Api-Resource-Id：seed-tts-2.0 / seed-tts-1.0 / seed-icl-2.0
        "tts_model": "seed-tts-2.0",
        "style_hint": False,
    },
    "tencent-tts": {
        "key": "tencent-tts",
        "label": "腾讯云语音合成",
        "kind": "voice",
        "protocol": "tencent-tts",
        "base_url": "https://tts.tencentcloudapi.com",
        "api_key_url": "https://console.cloud.tencent.com/cam/capi",
        "tts_model": "",
        "style_hint": False,
        "speed": {"minimum": 0.6, "maximum": 2.5},
    },
    "iflytek-tts": {
        "key": "iflytek-tts",
        "label": "讯飞在线语音合成",
        "kind": "voice",
        "protocol": "iflytek-tts",
        "base_url": "https://tts-api.xfyun.cn",
        "api_key_url": "https://console.xfyun.cn/app/myapp",
        "tts_model": "",
        "style_hint": False,
        "speed": {"minimum": 0, "maximum": 100},
    },
    "baidu-tts": {
        "key": "baidu-tts",
        "label": "百度智能云语音合成",
        "kind": "voice",
        "protocol": "baidu-tts",
        "base_url": "https://tsn.baidu.com",
        "api_key_url": "https://console.bce.baidu.com/ai/#/ai/speech/overview/index",
        "tts_model": "",
        "style_hint": False,
        "speed": {"minimum": 0, "maximum": 15},
    },
    "zhipu-tts": {
        "key": "zhipu-tts",
        "label": "智谱语音合成（GLM-TTS）",
        "kind": "voice",
        "protocol": "zhipu-tts",
        "base_url": "https://open.bigmodel.cn",
        "api_key_url": "https://open.bigmodel.cn/usercenter/apikeys",
        "tts_model": "glm-tts",
        "style_hint": False,
    },

    # ── 语音合成（海外私有协议）──
    "fish-tts": {
        "key": "fish-tts",
        "label": "Fish Audio",
        "kind": "voice",
        "protocol": "fish-tts",
        "base_url": "https://api.fish.audio",
        "api_key_url": "https://fish.audio/go-api",
        "tts_model": "s3-pro",
        "style_hint": False,
    },
    "cartesia-tts": {
        "key": "cartesia-tts",
        "label": "Cartesia",
        "kind": "voice",
        "protocol": "cartesia-tts",
        "base_url": "https://api.cartesia.ai",
        "api_key_url": "https://play.cartesia.ai/keys",
        "tts_model": "sonic-3.6",
        "style_hint": False,
    },
    "gemini-tts": {
        "key": "gemini-tts",
        "label": "Gemini 语音合成",
        "kind": "voice",
        "protocol": "gemini-tts",
        "base_url": "https://generativelanguage.googleapis.com",
        "api_key_url": "https://aistudio.google.com/apikey",
        "tts_model": "gemini-3.8-flash-tts",
        "style_hint": False,
    },
    "azure-speech": {
        "key": "azure-speech",
        "label": "Azure AI Speech",
        "kind": "voice",
        "protocol": "azure-speech",
        # <region> 由凭据字段 region 替换，无需手动改地址
        "base_url": "https://<region>.tts.speech.microsoft.com",
        "api_key_url": "https://portal.azure.com",
        "tts_model": "",
        "style_hint": False,
    },
    "googlecloud-tts": {
        "key": "googlecloud-tts",
        "label": "Google Cloud TTS",
        "kind": "voice",
        "protocol": "googlecloud-tts",
        "base_url": "https://texttospeech.googleapis.com",
        "api_key_url": "https://console.cloud.google.com/apis/credentials",
        "tts_model": "",
        "style_hint": False,
        "speed": {"minimum": 0.25, "maximum": 4.0},
    },
    "polly-tts": {
        "key": "polly-tts",
        "label": "Amazon Polly",
        "kind": "voice",
        "protocol": "polly-tts",
        # <region> 由凭据字段 region 替换
        "base_url": "https://polly.<region>.amazonaws.com",
        "api_key_url": "https://console.aws.amazon.com/iam/home#/security_credentials",
        "tts_model": "neural",
        "style_hint": False,
    },

    # ── 实时语音（私有协议）──
    "tencent-mps-realtime": {
        "key": "tencent-mps-realtime",
        "label": "腾讯云 MPS 实时语音",
        "kind": "realtime",
        "protocol": "tencent-mps-realtime",
        "base_url": "https://mps.tencentcloud.com",
        # 接入时把 <appid> 换成腾讯云账号的 AppID；凭据字段 AppID 也会参与替换
        "ws_url": "wss://mps.tencentcloud.com/ete/v1/<appid>",
        "api_key_url": "https://console.cloud.tencent.com/cam/capi",
        "chat_model": "audio-og-realtime-2.1",
        "models": [
            {"value": "audio-og-realtime-2.1", "label": "实时语音 2.1"},
            {"value": "audio-og-realtime-2.1mini", "label": "实时语音 2.1 Mini"},
            {"value": "audio-og-live-1", "label": "实时语音 Live 1"},
            {"value": "audio-s-realtime-3.0", "label": "实时语音 S 3.0"},
            {"value": "audio-gg-3.8-live", "label": "实时语音 GG 3.8"},
        ],
        # 音色清单未在官方文档列出，留空由服务端回退默认音色
        "voice_id": "",
        "voices": [],
    },
    "zhipu-realtime": {
        "key": "zhipu-realtime",
        "label": "智谱 GLM-Realtime",
        "kind": "realtime",
        "protocol": "zhipu-realtime",
        "base_url": "https://open.bigmodel.cn",
        "ws_url": "wss://open.bigmodel.cn/api/paas/v4/realtime",
        "api_key_url": "https://open.bigmodel.cn/usercenter/apikeys",
        "chat_model": "glm-realtime-flash",
        "models": [
            {"value": "glm-realtime-flash", "label": "GLM-Realtime Flash"},
            {"value": "glm-realtime-air", "label": "GLM-Realtime Air"},
        ],
        "voice_id": "tongtong",
        "voices": [
            {"value": "tongtong", "label": "tongtong（默认）"},
            {"value": "female-tianmei", "label": "female-tianmei"},
            {"value": "male-qn-daxuesheng", "label": "male-qn-daxuesheng"},
            {"value": "male-qn-jingying", "label": "male-qn-jingying"},
            {"value": "lovely_girl", "label": "lovely_girl"},
            {"value": "female-shaonv", "label": "female-shaonv"},
        ],
    },
    "volcengine-realtime": {
        "key": "volcengine-realtime",
        "label": "火山引擎豆包实时语音（Seeduplex）",
        "kind": "realtime",
        "protocol": "volcengine-realtime",
        "base_url": "https://openspeech.bytedance.com",
        "ws_url": "wss://openspeech.bytedance.com/api/v3/duplex/realtime/dialogue",
        "api_key_url": "https://console.volcengine.com/speech/app",
        "chat_model": "1.2.6.1",
        "models": [
            {"value": "1.2.6.1", "label": "豆包实时语音 3.0（Seeduplex）"},
        ],
        "voice_id": "zh_female_vv_jupiter_bigtts",
        "voices": [
            {"value": "zh_female_vv_jupiter_bigtts", "label": "Vivi（女声）"},
            {"value": "zh_female_xiaohe_jupiter_bigtts", "label": "小何（女声）"},
            {"value": "zh_male_xiaotian_jupiter_bigtts", "label": "小天（男声）"},
            {"value": "zh_male_yunzhou_jupiter_bigtts", "label": "云舟（男声）"},
            {"value": "en_male_tim_uranus_bigtts", "label": "Tim（英文男声）"},
        ],
    },
    "iflytek-realtime": {
        "key": "iflytek-realtime",
        "label": "讯飞超拟人交互",
        "kind": "realtime",
        "protocol": "iflytek-realtime",
        "base_url": "https://sparkos.xfyun.cn",
        "ws_url": "wss://sparkos.xfyun.cn/v1/openapi/chat",
        "api_key_url": "https://console.xfyun.cn/app/myapp",
        # 模型名不参与协议；填一个展示名用于界面与用量记录
        "chat_model": "sparkos",
        "models": [
            {"value": "sparkos", "label": "讯飞超拟人交互"},
        ],
        "voice_id": "x5_lingfeiyi_flow",
        "voices": [
            {"value": "x5_lingfeiyi_flow", "label": "聆飞逸（默认）"},
            {"value": "x5_lingxiaoxuan_flow", "label": "聆小璇"},
            {"value": "x5_lingxiaoyue_flow", "label": "聆小玥"},
        ],
    },
    "gemini-live": {
        "key": "gemini-live",
        "label": "Gemini Live 实时语音",
        "kind": "realtime",
        "protocol": "gemini-live",
        "base_url": "https://generativelanguage.googleapis.com",
        "ws_url": "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent",
        "api_key_url": "https://aistudio.google.com/apikey",
        "chat_model": "gemini-4-live",
        "models": [
            {"value": "gemini-4-live", "label": "Gemini 4 Live（推荐）"},
            {"value": "gemini-4-live-translate", "label": "Gemini 4 Live Translate"},
            {"value": "gemini-transcribe-live-1", "label": "Gemini Transcribe Live 1"},
        ],
        "voice_id": "Kore",
        "voices": [
            {"value": "Kore", "label": "Kore"},
            {"value": "Puck", "label": "Puck"},
            {"value": "Charon", "label": "Charon"},
            {"value": "Zephyr", "label": "Zephyr"},
            {"value": "Aoede", "label": "Aoede"},
            {"value": "Fenrir", "label": "Fenrir"},
            {"value": "Leda", "label": "Leda"},
            {"value": "Orus", "label": "Orus"},
            {"value": "Lorelei", "label": "Lorelei"},
            {"value": "Isis", "label": "Isis"},
        ],
    },
    "elevenlabs-convai": {
        "key": "elevenlabs-convai",
        "label": "ElevenLabs ConvAI 实时会话",
        "kind": "realtime",
        "protocol": "elevenlabs-convai",
        "base_url": "https://api.elevenlabs.io",
        "ws_url": "wss://api.elevenlabs.io/v1/convai/conversation",
        "api_key_url": "https://elevenlabs.io/app/agents",
        # 模型、音色与提示词由 Agent 配置决定；这里只保留接通所需字段
        "chat_model": "",
        "models": [],
        "voice_id": "",
        "voices": [],
    },
}


def _normalized(p: ProviderPreset) -> ProviderPreset:
    """预设 → 完整形状：缺的键一律补空。

    **两个访问器必须共用这一份**，否则"拿到的预设能不能直索引"就取决于你调了哪个函数。
    2026-11-23 插件商城保存 llama.cpp / lmstudio / vllm 预设必 500（KeyError: work_model）
    就是这么来的：admin.py 走 get_preset 拿到原始 dict，而原始 dict 里本地预设只写了 chat_model。
    归一化放在访问器这一层，"消费方直索引"才重新成为一条可以依赖的约定。
    """
    return {
        "key": p["key"],
        "label": p["label"],
        "base_url": p["base_url"],
        "api_key_url": p.get("api_key_url", ""),
        "kind": p.get("kind") or "llm",
        "chat_model": p.get("chat_model", ""),
        "work_model": p.get("work_model", ""),
        "embedding_model": p.get("embedding_model", ""),
        "thinking_supported": bool(p.get("thinking_supported")),
        # 接入用户自己的厂商时要把它一起带过去：中转站经常要改成 leading/none
        "system_layout": p.get("system_layout", "anywhere"),
        "models": p.get("models") or [],
        "global_default_chat_model": p.get("global_default_chat_model"),
        "global_default_work_model": p.get("global_default_work_model"),
        "auto_config": p.get("auto_config", False),
        # 协议：显式写的优先，没写的按类别兜底（单一来源在 protocols.py）
        "protocol": protocol_for_preset(p),
        # 语音侧字段：LLM 预设没有就留空，前端按 kind 决定显示哪一半
        "ws_url": p.get("ws_url", ""),
        "voice_id": p.get("voice_id", ""),
        "tts_model": p.get("tts_model", ""),
        "voices": p.get("voices") or [],
        "style_hint": bool(p.get("style_hint")),
        "speed": p.get("speed"),
    }


def get_preset(key: str) -> ProviderPreset | None:
    """获取指定厂商预设（与 get_all_presets 同形：字段齐全，可直接下标）"""
    p = PRESETS.get(key)
    return _normalized(p) if p else None


def get_all_presets(kind: str = "llm") -> list[ProviderPreset]:
    """按类别取预设（与 get_preset 同形：字段齐全，可直接下标）：默认只给 LLM，语音传 kind="voice"。

    **默认必须是 llm**：老调用方（预设下拉、模型标签、api_probe、base_url 登记）都按
    "一个预设 = 一家模型厂商"写的，顺着遍历去取 chat_model；语音混进去就会 KeyError。
    想一次拿全部（比如做管理总览）就显式传 kind="*"。

    遍历预设一律走这里，不要直接迭代 PRESETS.values()——绕过去就拿不到归一化。
    """
    out: list[ProviderPreset] = []
    for p in PRESETS.values():
        n = _normalized(p)
        if kind != "*" and n["kind"] != kind:
            continue
        out.append(n)
    return out


def get_voice_presets() -> list[ProviderPreset]:
    """语音（TTS）预设——配置语音 API 的下拉就吃这一份"""
    return get_all_presets("voice")


def get_realtime_presets() -> list[ProviderPreset]:
    """实时语音预设——通话（边说边听）用的是另一套端点，不与 TTS 混列"""
    return get_all_presets("realtime")


# ── 旧模型名 → 现名 ──────────────────────────────────────────────
# 厂商换代会连 model id 一起换（deepseek-v4-flash → deepseek-flash、mimo-v2-* → mimo-v2.6-*），
# 而库里 agents / users / world_ais 存的是当时那个名字。只在这里登记一行，启动时按它把旧名平升：
# 别的部署者拉到新代码就跟着迁移，不必为每次改名再写一份 Alembic 迁移。
# 只登记「同一个模型换名」或「旧档位已被现役档位取代」，不记"升档"——那会悄悄改掉花费。
MODEL_ALIASES: dict[str, str] = {
    "deepseek-v4-flash": "deepseek-flash",
    # 小米 v2 系列已不下发（实测 /v1/models 只剩 v2.5 / v2.6）
    "mimo-v2-pro": "mimo-v2.6-pro",
    "mimo-v2-omni": "mimo-v2.6-pro",
    "mimo-v2-flash": "mimo-v2.6-flash",
}


def canonical_model(model: str | None) -> str | None:
    """把历史名收敛成现名；认不出（或为空）就原样返回。"""
    if not model:
        return model
    return MODEL_ALIASES.get(model.strip(), model)
