"""PCM16 采样率换算：实时语音上行按 16 kHz 约定采集，个别 Agent 要求其他采样率时使用。"""
from __future__ import annotations

import array
import sys


def resample_pcm16(pcm: bytes, src_rate: int, dst_rate: int) -> bytes:
    """把 16-bit 小端单声道 PCM 从 src_rate 线性插值到 dst_rate；采样率相同直接返回。"""
    if not pcm or src_rate <= 0 or dst_rate <= 0 or src_rate == dst_rate:
        return pcm
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return b""
    ratio = dst_rate / src_rate
    out_length = max(1, int(len(samples) * ratio))
    out = array.array("h", [0] * out_length)
    last = len(samples) - 1
    for index in range(out_length):
        position = index / ratio
        left = min(int(position), last)
        right = min(left + 1, last)
        fraction = position - left
        out[index] = int(samples[left] + (samples[right] - samples[left]) * fraction)
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


__all__ = ["resample_pcm16"]
