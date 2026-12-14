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
    # "llm"（缺省）| "voice"。**遍历预设的代码必须按它过滤**：语音不是一家模型
    # 厂商，顺着遍历去问 chat_model 会直接 KeyError（见 get_all_presets）。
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
    style_hint: NotRequired[bool]    # 是否吃自由语气描述（Breeze 的 instructions；MiniMax 只认枚举）
    # ── 协议（三类共用）──
    # 请求形状的 key，见 utils/pure/protocols.py。不写时按类别与条目推断
    # （LLM → openai-chat；breeze → breeze-tts；minimax* → minimax-tts；
    #  实时语音取 adapter）。新增预设请显式写。
    protocol: NotRequired[str]
    # ── 实时语音（kind="realtime"）──
    # 一次通话、双向音频的事件适配器名（见 services/realtime/providers 的 ADAPTER），
    # 例如 qwen-live / openai-realtime。历史字段，新代码用 protocol。
    adapter: NotRequired[str]
    # 通话端点（wss）。base_url 仍是供应商根地址（https）：两类地址互换没有好处，
    # 反而会让「这个预设是不是聊天端点」变得说不清。
    ws_url: NotRequired[str]
    # 标了它的预设会在启动时直接变成一条"配置项"（见 services/agent/provider_bootstrap）：
    # 主流厂商升级后本该就位，不该等使用者一个个去点。管理员删过的配置项不会再补。
    auto_config: NotRequired[bool]
    # 这个厂商自己的"默认聊天/工作模型"（与平台全局默认区分）：托管模型网关才会写。
    global_default_chat_model: NotRequired[str | None]
    global_default_work_model: NotRequired[str | None]


PRESETS: dict[str, ProviderPreset] = {
    # ── DeepSeek ──
    "deepseek": {
        "key": "deepseek",
        "label": "DeepSeek",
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
        "base_url": "https://api.openai.com",
        "api_key_url": "https://platform.openai.com/api-keys",
        # 默认给次新一代：代号越新、越可能只走 Responses API，而这条链路只发 /chat/completions
        "chat_model": "gpt-5.5",
        "work_model": "gpt-5.5-pro",
        "embedding_model": "text-embedding-3-small",
        "thinking_supported": False,
        # 清单只收"OpenAI 兼容 chat 上大概率能用"的：gpt-6-astra、*-codex、realtime 这些
        # 只在 Responses API 目录里出现，选了会报错，不列（要用手填模型名即可）
        "models": [
            {"value": "gpt-5.6-sol", "label": "GPT-5.6 Sol（最新旗舰）"},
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
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "api_key_url": "https://dashscope.console.aliyun.com/apiKey",
        "chat_model": "qwen-plus",
        "work_model": "qwen-max",
        "embedding_model": "text-embedding-v3",
        "thinking_supported": True,
        "models": [
            {"value": "qwen-plus", "label": "Qwen Plus（均衡）"},
            {"value": "qwen-max", "label": "Qwen Max（最强）"},
            {"value": "qwen-turbo", "label": "Qwen Turbo（快速）"},
            {"value": "qwq-plus", "label": "QwQ Plus（深度推理）"},
            {"value": "qwen3.6-plus", "label": "Qwen3.6 Plus（新一代均衡）"},
            {"value": "qwen3.6-flash", "label": "Qwen3.6 Flash（新一代快速）"},
        ],
    },

    # ── Kimi / Moonshot ──
    "kimi": {
        "key": "kimi",
        "label": "Kimi（月之暗面 Moonshot）",
        "base_url": "https://api.moonshot.cn",
        "api_key_url": "https://platform.moonshot.cn/console/api-keys",
        "chat_model": "kimi-k2.5",
        "work_model": "kimi-k3",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "kimi-k3", "label": "Kimi K3（旗舰）"},
            {"value": "kimi-k2.7-code", "label": "Kimi K2.7 Code（代码）"},
            {"value": "kimi-k2.7-code-highspeed", "label": "Kimi K2.7 Code HighSpeed（极速）"},
            {"value": "kimi-k2.6", "label": "Kimi K2.6（均衡）"},
            {"value": "kimi-k2.5", "label": "Kimi K2.5（快速）"},
            {"value": "kimi-k2-thinking", "label": "Kimi K2 Thinking（深度推理）"},
            {"value": "kimi-k2-thinking-turbo", "label": "Kimi K2 Thinking Turbo（推理加速）"},
        ],
    },

    # ── 智谱 GLM ──
    "zhipu": {
        "key": "zhipu",
        "label": "智谱 AI（GLM）",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "api_key_url": "https://open.bigmodel.cn/usercenter/apikeys",
        "chat_model": "glm-5.3-flash",
        "work_model": "glm-5.3",
        "embedding_model": "embedding-2",
        "thinking_supported": False,
        "models": [
            {"value": "glm-5.3", "label": "GLM-5.3（旗舰）"},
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
        "base_url": "https://api.siliconflow.cn",
        "api_key_url": "https://cloud.siliconflow.cn/account/ak",
        "chat_model": "Qwen/Qwen3-8B",
        "work_model": "deepseek-ai/DeepSeek-V3",
        "embedding_model": "BAAI/bge-large-zh-v1.5",
        "thinking_supported": False,
        "models": [
            {"value": "Qwen/Qwen3-8B", "label": "Qwen3 8B"},
            {"value": "deepseek-ai/DeepSeek-V3", "label": "DeepSeek V3"},
            {"value": "deepseek-ai/DeepSeek-R1", "label": "DeepSeek R1"},
            {"value": "meta-llama/Llama-4-Maverick-17B-128E-Instruct", "label": "Llama 4 Maverick"},
        ],
    },

    # ── Xiaomi MiMo（按量付费）──
    "xiaomi-mimo": {
        "key": "xiaomi-mimo",
        "label": "Xiaomi MiMo",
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
        "chat_model": "gemini-3.5-flash",
        "work_model": "gemini-3.1-pro-preview",
        "embedding_model": "text-embedding-004",
        "thinking_supported": False,
        "models": [
            {"value": "gemini-3.8-flash", "label": "Gemini 3.8 Flash（最新）"},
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
        "chat_model": "grok-4.5",
        "work_model": "grok-4.6",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "grok-4.6", "label": "Grok 4.6（旗舰）"},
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
            {"value": "qwen/qwen3.6-27b", "label": "Qwen3.6 27B"},
            {"value": "llama-3.3-70b-versatile", "label": "Llama 3.3 70B"},
            {"value": "llama-3.1-8b-instant", "label": "Llama 3.1 8B（极速）"},
        ],
    },

    # ── OpenRouter（一个 Key 聚各家）──
    "openrouter": {
        "key": "openrouter",
        "label": "OpenRouter（聚合）",
        "auto_config": True,
        "base_url": "https://openrouter.ai/api/v1",
        "api_key_url": "https://openrouter.ai/keys",
        "chat_model": "openai/gpt-5.6-luna",
        "work_model": "anthropic/claude-opus-5",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "anthropic/claude-opus-5", "label": "Claude Opus 5"},
            # Responses-only 的模型（GPT-6 Astra 这类）原生 API 用不了，OpenRouter 已经替我们
            # 转成 chat/completions，这条路是零改动用上它们的方式
            {"value": "openai/gpt-6-astra", "label": "GPT-6 Astra（经网关）"},
            {"value": "openai/gpt-5.6-sol", "label": "GPT-5.6 Sol"},
            {"value": "openai/gpt-5.6-luna", "label": "GPT-5.6 Luna"},
            {"value": "google/gemini-3.8-flash", "label": "Gemini 3.8 Flash"},
            {"value": "deepseek/deepseek-v4-pro", "label": "DeepSeek V4 Pro"},
            {"value": "moonshotai/kimi-k3", "label": "Kimi K3"},
        ],
    },

    # ── Mistral ──
    "mistral": {
        "key": "mistral",
        "label": "Mistral",
        "auto_config": True,
        "base_url": "https://api.mistral.ai/v1",
        "api_key_url": "https://console.mistral.ai/api-keys",
        "chat_model": "mistral-medium-latest",
        "work_model": "mistral-large-latest",
        "embedding_model": "mistral-embed",
        "thinking_supported": False,
        "models": [
            {"value": "mistral-large-latest", "label": "Mistral Large（旗舰）"},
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
        "base_url": "https://api.together.ai/v1",
        "api_key_url": "https://api.together.ai/settings/api-keys",
        "chat_model": "deepseek-ai/DeepSeek-V4-Pro",
        "work_model": "Qwen/Qwen3.7-Max",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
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
        "base_url": "https://api.fireworks.ai/inference/v1",
        "api_key_url": "https://fireworks.ai/account/api-keys",
        "chat_model": "accounts/fireworks/models/kimi-k3",
        "work_model": "accounts/fireworks/models/glm-5p3",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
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
        "base_url": "https://api.cerebras.ai/v1",
        "api_key_url": "https://cloud.cerebras.ai",
        "chat_model": "gpt-oss-120b",
        "work_model": "gemma-4-31b",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "gpt-oss-120b", "label": "GPT-OSS 120B"},
            {"value": "gemma-4-31b", "label": "Gemma 4 31B"},
        ],
    },

    # ── NVIDIA NIM ──
    "nvidia": {
        "key": "nvidia",
        "label": "NVIDIA NIM",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "api_key_url": "https://build.nvidia.com",
        "chat_model": "deepseek-ai/deepseek-v4-pro-0813",
        "work_model": "minimaxai/minimax-m3",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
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
        "base_url": "https://router.huggingface.co/v1",
        "api_key_url": "https://huggingface.co/settings/tokens",
        "chat_model": "Qwen/Qwen3-235B-A22B-Instruct-2507",
        "work_model": "MiniMaxAI/MiniMax-M3",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "MiniMaxAI/MiniMax-M3", "label": "MiniMax M3"},
            {"value": "Qwen/Qwen3-235B-A22B-Instruct-2507", "label": "Qwen3 235B A22B"},
            {"value": "Qwen/Qwen3-235B-A22B-Thinking-2507", "label": "Qwen3 235B Thinking"},
            {"value": "Qwen/Qwen3-30B-A3B", "label": "Qwen3 30B A3B"},
            {"value": "Qwen/Qwen2.5-Coder-32B-Instruct", "label": "Qwen2.5 Coder 32B"},
        ],
    },

    # ── Baseten ──
    "baseten": {
        "key": "baseten",
        "label": "Baseten",
        "base_url": "https://inference.baseten.co/v1",
        "api_key_url": "https://app.baseten.co/settings/api_keys",
        "chat_model": "deepseek-ai/DeepSeek-V4-Pro",
        "work_model": "moonshotai/Kimi-K3",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "deepseek-ai/DeepSeek-V4-Pro", "label": "DeepSeek V4 Pro"},
            {"value": "deepseek-ai/DeepSeek-V4-Flash-0731", "label": "DeepSeek V4 Flash 0731"},
            {"value": "moonshotai/Kimi-K3", "label": "Kimi K3"},
            {"value": "moonshotai/Kimi-K2.7-Code", "label": "Kimi K2.7 Code"},
            {"value": "openai/gpt-oss-120b", "label": "GPT-OSS 120B"},
        ],
    },

    # ── 蚂蚁 Ling ──
    "ant-ling": {
        "key": "ant-ling",
        "label": "蚂蚁 Ling",
        "base_url": "https://api.ant-ling.com/v1",
        "api_key_url": "https://api.ant-ling.com",
        "chat_model": "Ling-2.6-flash",
        "work_model": "Ling-2.6-1T",
        "embedding_model": "",
        "thinking_supported": False,
        "models": [
            {"value": "Ling-2.6-flash", "label": "Ling 2.6 Flash（快速）"},
            {"value": "Ling-2.6-1T", "label": "Ling 2.6 1T（旗舰）"},
            {"value": "Ring-2.6-1T", "label": "Ring 2.6 1T（推理）"},
        ],
    },

    # ── 语音（kind="voice"）：TTS 提供商，与 LLM 同一份清单、不同分组 ──
    # 语音是另一套凭据、另一套端点，跟聊天没有复用关系；放同一张表只为让配置界面
    # 只有一套组件（预设下拉 → base_url → key → 音色/模型 → 检测 → 保存）。
    "breeze": {
        "key": "breeze",
        "label": "BreezeBlue",
        "kind": "voice",
        "base_url": "https://api.breeze.blue/v1",
        "api_key_url": "https://api.breeze.blue",
        # 音色 id 是账号资源：Breeze 的音色在平台上建/克隆出来才存在，只对创建它的那把 Key 有效。
        # 预设里代填任何一个具体 id，别人用自己的 Key 接进来第一次合成就是上游 4xx，还看不到原因；
        # 所以这里只给地址与 Key 入口，音色由用户填自己账号下的（Breeze 形如 voc_xxxx，MiniMax 如 male-qn-qingse）。
        "voice_id": "",
        "voices": [],
        # Breeze 吃自由语气描述（请求体的 instructions），AI 想怎么说就怎么写
        "style_hint": True,
    },
    # MiniMax 国内站与国际站互不相通（用错站的 key 一律 2049 invalid api key），
    # 所以拆成两条预设让用户自己选，不做"自动猜站在哪边"。
    "minimax-cn": {
        "key": "minimax-cn",
        "label": "MiniMax（国内站）",
        "kind": "voice",
        "base_url": "https://api.minimaxi.com/v1",
        "api_key_url": "https://platform.minimaxi.com",
        "voice_id": "",
        "voices": [],
        # MiniMax 的语气只有枚举（emotion），不收自由文案
        "style_hint": False,
    },
    "minimax-intl": {
        "key": "minimax-intl",
        "label": "MiniMax（国际站）",
        "kind": "voice",
        "base_url": "https://api.minimax.io/v1",
        "api_key_url": "https://platform.minimax.io",
        "voice_id": "",
        "voices": [],
        "style_hint": False,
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
        "base_url": "https://dashscope.aliyuncs.com",
        "ws_url": "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
        "api_key_url": "https://bailian.console.aliyun.com",
        "adapter": "qwen-live",
        # 双工（turn_detection.type=duplex）要求前台模型是这一档，见官方「客户端事件」文档
        "chat_model": "qwen-audio-4.0-realtime-preview",
        "models": [
            {"value": "qwen-audio-4.0-realtime-preview", "label": "Qwen Audio 4.0（双工）"},
            {"value": "qwen-audio-turbo-latest", "label": "Qwen Audio Turbo（低延迟）"},
            {"value": "qwen3-omni-flash-realtime", "label": "Qwen3 Omni Flash（实时）"},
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
        "base_url": "https://api.openai.com",
        "ws_url": "wss://api.openai.com/v1/realtime",
        "api_key_url": "https://platform.openai.com/api-keys",
        "adapter": "openai-realtime",
        "chat_model": "gpt-realtime",
        "voice_id": "alloy",
        "models": [
            {"value": "gpt-realtime", "label": "GPT Realtime"},
            {"value": "gpt-4o-realtime-preview", "label": "GPT-4o Realtime（预览）"},
            {"value": "gpt-4o-mini-realtime-preview", "label": "GPT-4o mini Realtime（预览）"},
        ],
        "voices": [
            {"value": "alloy", "label": "Alloy"},
            {"value": "ash", "label": "Ash"},
            {"value": "ballad", "label": "Ballad"},
            {"value": "coral", "label": "Coral"},
            {"value": "echo", "label": "Echo"},
            {"value": "sage", "label": "Sage"},
            {"value": "shimmer", "label": "Shimmer"},
            {"value": "verse", "label": "Verse"},
        ],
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
        # 协议：显式写的优先，没写的按类别与条目推断（单一来源在 protocols.py）
        "protocol": protocol_for_preset(p),
        # 语音侧字段：LLM 预设没有就留空，前端按 kind 决定显示哪一半
        "adapter": p.get("adapter", ""),
        "ws_url": p.get("ws_url", ""),
        "voice_id": p.get("voice_id", ""),
        "voices": p.get("voices") or [],
        "style_hint": bool(p.get("style_hint")),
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
