"""语音输出转 MP3：部分厂商只返回 PCM 或 WAV，平台统一交付 mp3。

PCM 按采样率与声道参数编码；WAV 先解析容器取 16-bit PCM 帧再编码。
lameenc 只负责编码，不依赖系统 ffmpeg。
"""
from __future__ import annotations

import io
import wave


def pcm_to_mp3(
    pcm: bytes, *, sample_rate: int, channels: int = 1, bitrate: int = 64,
) -> bytes:
    """把 16-bit 小端 PCM 编码为 MP3；bitrate 单位为 kbps。"""
    import lameenc

    encoder = lameenc.Encoder()
    encoder.set_bit_rate(bitrate)
    encoder.set_in_sample_rate(sample_rate)
    encoder.set_channels(channels)
    encoder.set_quality(2)
    return bytes(encoder.encode(pcm) + encoder.flush())


def wav_to_mp3(data: bytes, *, bitrate: int = 64) -> bytes:
    """把 16-bit PCM WAV 转成 MP3；非 16-bit 或容器损坏时抛 ValueError。"""
    try:
        with wave.open(io.BytesIO(data), "rb") as reader:
            channels = reader.getnchannels()
            width = reader.getsampwidth()
            rate = reader.getframerate()
            frames = reader.readframes(reader.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"WAV 解析失败：{exc}") from exc
    if width != 2:
        raise ValueError(f"仅支持 16-bit PCM WAV，实际位宽 {width * 8} bit")
    return pcm_to_mp3(frames, sample_rate=rate, channels=channels, bitrate=bitrate)


__all__ = ["pcm_to_mp3", "wav_to_mp3"]
