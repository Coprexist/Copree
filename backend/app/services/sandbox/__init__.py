"""代码沙箱包——世界代码与 AI 脚本共用的唯一执行层（详见 runner 模块头注释）"""
from app.services.sandbox.host import Capabilities  # noqa: F401
from app.services.sandbox.runner import (  # noqa: F401
    Policy,
    acquire_slot,
    capabilities,
    run_code,
)
