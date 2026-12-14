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
        key="qwen-live",
        label="Qwen-Audio-Live 实时会话",
        summary="WebSocket 长连接，事件名以 session.* 开头。",
        kind=KIND_REALTIME,
    ),
)

__all__ = ["FAMILIES"]
