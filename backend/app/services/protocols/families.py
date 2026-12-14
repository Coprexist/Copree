"""协议族：共享同一套接口形状、请求策略与响应处理的协议归为一族。

划分标准是三项基本一致：

1. 接口形状：端点、路径、请求体字段、响应与事件结构；
2. 请求策略：鉴权方式、地址与路径规则、流式方式、错误与业务码形状；
3. 响应与转码：音频直出还是需要解码、转码，是否二次下载。

三项一致归同族；只在个别点不同（一个头、一条路径、一个枚举）的做族内分支；
有一项明显不同的另开族。族 key 取该族默认分支的协议 key，族的顺序就是
前端协议选择器的顺序。
"""
from __future__ import annotations

from app.services.protocols.base import ProtocolFamily
from app.utils.pure.protocols import KIND_LLM, KIND_REALTIME, KIND_VOICE

FAMILIES: tuple[ProtocolFamily, ...] = (
    ProtocolFamily(
        key="openai-chat",
        label="OpenAI 兼容文字",
        summary="POST /chat/completions，请求体为 messages 数组，流式走 SSE。多数厂商的文字模型共用这一协议。",
        kind=KIND_LLM,
    ),
    ProtocolFamily(
        key="openai-speech",
        label="OpenAI 兼容语音合成",
        summary="POST /audio/speech，请求体含 model、voice、input，直接返回 mp3。多数转售与自建网关沿用这一协议。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="openai-realtime",
        label="OpenAI Realtime 实时语音",
        summary="WebSocket 长连接，事件名以 input_audio_buffer.* 与 response.* 开头。",
        kind=KIND_REALTIME,
    ),
    ProtocolFamily(
        key="elevenlabs-tts",
        label="ElevenLabs 风格语音合成",
        summary="POST /text-to-speech/{voice_id}，xi-api-key 鉴权，直接返回 mp3；语气描述写入 instructions。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="minimax-tts",
        label="MiniMax 语音合成",
        summary="POST /t2a_v2，音频在 JSON 的 data.audio 里，为 hex 字符串；业务错误也返回 HTTP 200，需解 base_resp。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="dashscope-tts",
        label="通义语音合成",
        summary="POST /api/v1/services/audio/tts/SpeechSynthesizer，请求体含 input.text 与 input.voice，format=mp3；SSE 返回 Base64 音频块，instruction 控制风格。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="volcengine-tts",
        label="火山引擎语音合成",
        summary="POST /api/v3/tts/unidirectional/sse，X-Api-Key 鉴权，X-Api-Resource-Id 选择模型版本；SSE 返回 Base64 的 mp3 分片。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="tencent-tts",
        label="腾讯云语音合成",
        summary="POST /，TC3-HMAC-SHA256 签名，Action=TextToVoice；Response.Audio 为 Base64 音频，Codec=mp3 时直接得到 mp3。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="iflytek-tts",
        label="讯飞在线语音合成",
        summary="WebSocket /v2/tts，握手地址用 APISecret 生成签名；发送一条 JSON，音频在 data.audio 中分片返回，aue=lame 输出 mp3。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="baidu-tts",
        label="百度语音合成",
        summary="POST /text2audio，表单参数，Bearer 鉴权；成功时响应体为 mp3，失败时返回含 err_no 的 JSON。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="zhipu-tts",
        label="智谱语音合成",
        summary="POST /api/paas/v4/audio/speech，Bearer 鉴权；接口返回 wav，由平台转为 mp3。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="fish-tts",
        label="Fish Audio 语音合成",
        summary="POST /v1/tts，Bearer 鉴权；model 头指定模型（默认 s3-pro），reference_id 指定音色，format=mp3 直接返回 mp3。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="cartesia-tts",
        label="Cartesia 语音合成",
        summary="POST /tts/bytes，Bearer 鉴权，Cartesia-Version 指定版本；output_format.container=mp3 直接返回 mp3。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="gemini-tts",
        label="Gemini 语音合成",
        summary="POST /v1beta/models/{model}:generateContent，x-goog-api-key 鉴权；接口返回 WAV，由平台转为 mp3。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="azure-speech",
        label="Azure AI Speech 语音合成",
        summary="POST /cognitiveservices/v1，订阅密钥与区域鉴权；SSML 请求体，X-Microsoft-OutputFormat 指定 mp3。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="googlecloud-tts",
        label="Google Cloud 语音合成",
        summary="POST /v1/text:synthesize，API Key 放查询参数 key；audioEncoding=MP3，音频在 audioContent 的 Base64 里。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="polly-tts",
        label="Amazon Polly 语音合成",
        summary="POST /v1/speech，AWS SigV4 鉴权；OutputFormat=mp3，引擎由合成模型字段指定。",
        kind=KIND_VOICE,
    ),
    ProtocolFamily(
        key="qwen-live",
        label="Qwen-Audio-Live 实时会话",
        summary="WebSocket 长连接，事件名以 session.* 开头。",
        kind=KIND_REALTIME,
    ),
    ProtocolFamily(
        key="tencent-mps-realtime",
        label="腾讯云 MPS 实时语音",
        summary="WebSocket 音频端到端，URL 查询参数做 TC3-HMAC-SHA256 签名；事件对齐 OpenAI Realtime GA，输出 24 kHz PCM。",
        kind=KIND_REALTIME,
    ),
    ProtocolFamily(
        key="zhipu-realtime",
        label="智谱 GLM-Realtime",
        summary="WebSocket /api/paas/v4/realtime，Bearer 鉴权；事件名与 OpenAI Realtime 近似，输出 24 kHz PCM。",
        kind=KIND_REALTIME,
    ),
    ProtocolFamily(
        key="volcengine-realtime",
        label="火山引擎豆包实时语音",
        summary="WebSocket /api/v3/duplex/realtime/dialogue，X-Api-Key 鉴权；session.create 建会话，输出 pcm_s16le 24 kHz。",
        kind=KIND_REALTIME,
    ),
    ProtocolFamily(
        key="iflytek-realtime",
        label="讯飞超拟人交互",
        summary="WebSocket /v1/openapi/chat，URL 签名鉴权；header、parameter、payload 三段 JSON，输出 16 kHz PCM。",
        kind=KIND_REALTIME,
    ),
    ProtocolFamily(
        key="gemini-live",
        label="Gemini Live 实时语音",
        summary="BidiGenerateContent WebSocket，x-goog-api-key 鉴权；首帧 setup 传模型与音色，输出 24 kHz PCM。",
        kind=KIND_REALTIME,
    ),
    ProtocolFamily(
        key="elevenlabs-convai",
        label="ElevenLabs ConvAI 实时会话",
        summary="API Key 与 Agent ID 换取签名地址后连接；音色、提示词与音频格式由 Agent 配置决定。",
        kind=KIND_REALTIME,
    ),
)

__all__ = ["FAMILIES"]
