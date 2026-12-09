"""源码文本的进程内读取缓存。

守卫类测试（方言、时间戳、配置契约、出站边界、文档卫生……）都要把 `app/` 或 `docs/` 下的文件
读一遍再扫。在这个仓库的挂载卷上，654 个 Python 文件读一遍约 10 秒（2026-12-09 实测；page cache
帮不上忙，连读三轮每轮都要这么久），而八条守卫各读一遍就是一分多钟——全量里仅次于结构自愈用例
的一块时间，且随机器 IO 抖动涨落。

这里只做一件事：按（路径, 编码）记住文件内容。守卫测试保持「读 + 断言」的形状，不必为了省时间
互相 import，也不会因为谁先跑而丢失缓存。

**不要在测试里改被缓存的文件**：缓存是进程级的，改写后要重跑进程才看得到。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=None)
def read_text(path: Path, encoding: str = "utf-8") -> str:
    """读一个源码文件；同一路径、同一编码在进程内只读一次。"""
    return Path(path).read_text(encoding=encoding)
