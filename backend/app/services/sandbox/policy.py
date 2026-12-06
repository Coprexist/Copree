"""
沙箱配额口径 —— 数值与语义的唯一出处。

数值来自实测（见 docs/dev/code_sandbox.md），与宿主无关：
内存按虚拟内存口径、CPU 按子进程占用时间、文件大小按单文件写入上限。
具体怎么把这些落到操作系统上，由 sandbox/host.py 的各平台实现决定；
本模块只描述「要限多少」，不描述「怎么限」。
"""
from __future__ import annotations

from dataclasses import dataclass

DEFAULT_MEMORY_MB = 64          # 无人/后台内存配额（sleep_memory_mb 可覆盖）
# 实测：24MB 下 python -I 连标准库都 import 不动（虚拟内存口径，解释器约需 >=32MB）。
# 故多解释器（默认形态）上限 64MB，单解释器共享场景下限 32MB（policy 硬下限）。
DEFAULT_RUNTIME_MEMORY_MB = 128  # 有人在线内存配额（runtime_memory_mb 可覆盖）
DEFAULT_TIMEOUT_SECONDS = 10.0  # 默认墙钟超时
DEFAULT_CPU_SECONDS = 5.0       # 默认 CPU 时间上限
MAX_FSIZE_BYTES = 4 * 1024 * 1024   # 单文件写入上限 4MB（防写爆磁盘）
MAX_NPROC = 16                  # 每 job 子进程数上限（只用于 Windows ActiveProcessLimit）
MAX_OUTPUT_CHARS = 20000        # stdout/stderr 各截断长度

# 全局沙箱并发上限：排队的是「一次执行任务」而非人/群，世界与 AI 共用一个池
# （分开只会把上限拆小）。在线不占位，跑完释放；SANDBOX_MAX_CONCURRENT 可配（默认 4）。
DEFAULT_MAX_CONCURRENT = 4


@dataclass
class Policy:
    """一次执行的配额（集中配置，参考 sandtrap Policy 模式）。

    memory_mb=None 表示不设内存上限（保留能力，当前默认有人在线 128MB）。
    """
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    memory_mb: int | None = DEFAULT_RUNTIME_MEMORY_MB
    cpu_seconds: float = DEFAULT_CPU_SECONDS
