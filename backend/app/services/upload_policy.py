"""
上传策略 —— 「能传多大、怎么切」的唯一出口。

为什么要有这个模块：这些数字以前散在三处（settings、通道常量、前端硬编码副本）。
管理员把附件上限调大而通道没跟上时，用户只看到一句「上传失败」，没人会联想到配置。
现在只有**两个业务上限**由管理台配，通道上限由它们推出来：通道永远装得下业务，
这类不一致不是被校验拦住的，是根本算不出来。

派生关系（改这里之前先看 docs/dev/upload_chunks.md）：

    attachment 上限 ┐
    chat_import 上限 ┴→ channel_max_bytes = max(两者, 通道下限)

片大小与直传阈值是**部署契约**（必须 ≤ 反向代理的 client_max_body_size），
所以不给管理台开关；但它们同样从这里下发，前端不再自己写一份。
"""
from __future__ import annotations

from app.config import get_effective_import_max_size_mb, get_effective_upload_max_size_mb

MIB = 1024 * 1024

# 八兆是事实标准：AWS CLI 默认 8MB、GCS 推荐 8MiB，S3 的下限是 5MiB。
# 片再小，每片的固定开销（请求头、鉴权、服务端元数据）占比就上来了。
CHUNK_SIZE = 8 * MIB

# 小文件一次发完的阈值。与 CHUNK_SIZE 同值，规则最简单：≤8MB 一次，>8MB 每片 8MB。
# 业务上限比它小时不需要在这里缩——前端在更早一步就按业务上限拒了。
DIRECT_MAX_BYTES = 8 * MIB

# 通道下限：业务上限被调得很小时，通道也要留出装下几片的余地。
# 没有它，「管理台把附件调到 1MB」会顺带把导入也掐死（导入没有独立通道配置了）。
CHANNEL_FLOOR_BYTES = 16 * MIB


def max_bytes_by_purpose() -> dict[str, int]:
    """每个用途自己的上限。通道不认识业务，但业务上限本身是公开策略，可以下发。"""
    return {
        # 附件与「我的文件」：管理员可以调小来省磁盘
        "attachment": int(get_effective_upload_max_size_mb()) * MIB,
        # 聊天记录导入：用户自己的历史，口径与附件分开（压小附件不该影响导入）
        "chat_import": int(get_effective_import_max_size_mb()) * MIB,
    }


def channel_max_bytes() -> int:
    """分片通道能收多大：≥ 任何业务上限，且不低于下限。

    「通道装不下业务」这类配置错误在这个函数里不可能出现——它不是被拦住的，
    是没有机会被写出来的。
    """
    return max(CHANNEL_FLOOR_BYTES, *max_bytes_by_purpose().values())


def policy() -> dict:
    """一次给全，供 /user/config/upload-limits 下发（前端不再自己写死一份）。"""
    return {
        "chunk_size": CHUNK_SIZE,
        "direct_max_bytes": DIRECT_MAX_BYTES,
        "channel_max_bytes": channel_max_bytes(),
        "max_bytes_by_purpose": max_bytes_by_purpose(),
    }
