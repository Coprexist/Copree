"""语音速度（speed）的纯数据与校验。

三处消费同一份规格：
- 协议分支声明 speed 的字段位置、数值类型与协议默认范围（`ProtocolSpeed`）；
- 厂商预设覆盖或禁用当前厂商的范围（`provider_presets.py` 的 `speed`）；
- 解析结果 `VoiceSpeed` 同时用于生成 AI 工具参数与执行时校验。

范围取厂商预设覆盖值，未覆盖时取协议默认值；两者都没有时不暴露 speed。
数值统一使用平台原生刻度，平台之间不换算倍率。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProtocolSpeed:
    """协议分支对 speed 的声明：字段位置、数值类型与兜底范围。"""

    field: str
    minimum: float | None = None
    maximum: float | None = None
    integer: bool = False
    step: float | None = None


@dataclass(frozen=True)
class VoiceSpeed:
    """当前语音平台的 speed 规格：工具 schema 与执行校验的唯一输入。"""

    platform: str
    minimum: float
    maximum: float
    integer: bool = False
    step: float | None = None
    field: str = ""


@dataclass(frozen=True)
class VoiceTooling:
    """一次工具装配时的语音能力状态。

    `available=False` 时 send_voice 从工具表移除；`speed=None` 表示平台不支持 speed；
    `platform` 在 speed 不支持时仍给出平台显示名，供报错定位。
    """

    available: bool
    speed: VoiceSpeed | None = None
    platform: str = ""


def _number_text(value: float) -> str:
    return str(float(value))


def _platform_de(platform: str) -> str:
    """平台名后接「的」：中文名直接接，英文名保留一个空格。"""
    if platform and ord(platform[-1]) > 0x2E80:
        return f"{platform}的"
    return f"{platform} 的"


def range_text(speed: VoiceSpeed) -> str:
    """允许范围的统一说法：整数平台写明整数，其他平台保留平台刻度的小数位。"""
    if speed.integer:
        return f"{int(speed.minimum)}–{int(speed.maximum)}（整数）"
    return f"{_number_text(speed.minimum)}–{_number_text(speed.maximum)}"


def speed_parameter(speed: VoiceSpeed) -> dict[str, Any]:
    """生成 send_voice 的 speed 参数 schema。"""
    if speed.integer:
        param: dict[str, Any] = {
            "type": "integer",
            "minimum": int(speed.minimum),
            "maximum": int(speed.maximum),
        }
    else:
        param = {
            "type": "number",
            "minimum": float(speed.minimum),
            "maximum": float(speed.maximum),
        }
    if speed.step:
        param["multipleOf"] = speed.step
    param["nullable"] = True
    param["description"] = (
        f"语速，{_platform_de(speed.platform)}允许范围是 {range_text(speed)}；"
        "不填或传 null 时使用平台默认"
    )
    return param


def speed_tool_note(speed: VoiceSpeed) -> str:
    """追加到 send_voice 工具说明末尾的一句范围提示。"""
    return (
        f"speed 是语速，{_platform_de(speed.platform)}允许范围是 {range_text(speed)}；"
        "不填或传 null 时使用平台默认。"
    )


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _unsupported_message(platform: str) -> str:
    name = f"当前语音平台（{platform}）" if platform else "当前语音平台"
    return f"{name}不支持设置 speed；去掉 speed 参数或传 null，使用平台默认。"


def validate_speed(
    value: Any, speed: VoiceSpeed | None, platform: str = "",
) -> tuple[int | float | None, str | None]:
    """校验 AI 传入的 speed，返回 (规范化数值, 错误消息)。

    未填（None 或空字符串）返回 (None, None)。
    平台不提供 speed 规格时，只要传了值就报错并说明不支持。
    """
    if _is_blank(value):
        return None, None
    if speed is None:
        return None, _unsupported_message(platform)

    scope = (
        f"{_platform_de(speed.platform)}允许范围是 {range_text(speed)}；"
        "不填或传 null 时使用平台默认。"
    )
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, f"speed 必须是数字。{scope}"
    numeric = float(value)
    if numeric != numeric or numeric in (float("inf"), float("-inf")):
        return None, f"speed 必须是有限数字。{scope}"

    if speed.integer and not numeric.is_integer():
        return None, f"speed 必须是整数。{scope}"
    if numeric < speed.minimum or numeric > speed.maximum:
        shown = int(numeric) if speed.integer and numeric.is_integer() else numeric
        return None, f"speed={shown} 超出允许范围。{scope}"
    if speed.step:
        quotient = numeric / speed.step
        if abs(quotient - round(quotient)) > 1e-6:
            return None, f"speed 必须是 {speed.step} 的倍数。{scope}"

    return (int(numeric) if speed.integer else numeric), None


__all__ = [
    "ProtocolSpeed",
    "VoiceSpeed",
    "VoiceTooling",
    "range_text",
    "speed_parameter",
    "speed_tool_note",
    "validate_speed",
]
