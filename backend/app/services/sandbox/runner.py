"""
通用代码沙箱宿主 —— 「在某个目录里跑一段不受信 Python」的调度层。

世界代码与 AI 脚本的差别只有三处：工作目录、环境变量、隔离档位；做成参数放在这里，
配额与 kill 逻辑就不会演化成两套。隔离档位经环境变量传给子进程（父进程到不了那里）。

本模块只做与平台无关的事：落脚本、拼环境、起进程、计时、截断输出、统一结果形状。
「配额怎么落到系统上、进程树怎么杀、解释器在哪」属于宿主能力，见 sandbox/host.py ——
那边按平台选实现，这里一行平台判断都不写。详见 docs/dev/code_sandbox.md。
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import uuid
from pathlib import Path

from app.services.sandbox import host as sandbox_host
from app.services.sandbox.policy import (  # noqa: F401 —— 对外继续从 runner 暴露配额口径
    DEFAULT_CPU_SECONDS,
    DEFAULT_MAX_CONCURRENT,
    DEFAULT_MEMORY_MB,
    DEFAULT_RUNTIME_MEMORY_MB,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_FSIZE_BYTES,
    MAX_NPROC,
    MAX_OUTPUT_CHARS,
    Policy,
)

logger = logging.getLogger(__name__)

_host = sandbox_host.detect()

# 全局沙箱并发上限：排队的是「一次执行任务」而非人/群，世界与 AI 共用一个池
# （分开只会把上限拆小）。在线不占位，跑完释放；SANDBOX_MAX_CONCURRENT 可配（默认 4）。
_sandbox_sem: asyncio.Semaphore | None = None


def capabilities() -> sandbox_host.Capabilities:
    """当前宿主的隔离能力（启动期用它决定要不要注册 run_script，别等调用时炸）"""
    return _host.capabilities()


def _max_concurrent() -> int:
    try:
        return max(1, min(int(os.environ.get("SANDBOX_MAX_CONCURRENT", DEFAULT_MAX_CONCURRENT)), 32))
    except (TypeError, ValueError):
        return DEFAULT_MAX_CONCURRENT


def acquire_slot() -> asyncio.Semaphore:
    """全局沙箱信号量（单 worker 进程内生效）：并发执行上限，超出排队等待"""
    global _sandbox_sem
    if _sandbox_sem is None:
        _sandbox_sem = asyncio.Semaphore(_max_concurrent())
    return _sandbox_sem


def lib_dir() -> str:
    """隔离库所在目录——沙箱子进程 -I 模式下 sys.path 不含脚本目录，只能靠它 import"""
    return str(Path(__file__).parent)


def sandbox_home() -> str:
    """子进程的「家目录」——钉死在沙箱专用目录，绝不继承宿主的真实用户目录。

    脚本按 ~ 展开时不该摸到 .ssh / .config / 浏览器配置。POSIX 上 Landlock 还会兜一层，
    Windows 上没有那层，所以这里必须自己把 USERPROFILE 换掉 —— 打包成 .exe 时这一点尤其要紧。
    """
    if os.name == "nt":
        root = Path(tempfile.gettempdir()) / "copree-sandbox"
        for sub in ("home", "tmp"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        return str(root / "home")
    return "/tmp"          # Unix 侧沿用原先写死的路径：沙箱专用，不碰 $HOME


def base_env() -> dict:
    """env 白名单基座：不继承后端密钥（DATABASE_URL/JWT_SECRET/API Key 等）。

    调用方在此之上补自己的变量（世界：WORLD_*；AI：AGENT_*）；协议式子进程（skill runner）
    也拿 SANDBOX_LIB_DIR 去 import 隔离库。

    Windows 上缺 SystemRoot 子解释器连系统 DLL 都加载不了，所以那几个是运行前提；
    但 USERPROFILE / APPDATA / LOCALAPPDATA 恰好相反 —— 它们指向宿主真实用户目录，
    一律不给，统一换成沙箱目录。
    """
    home = sandbox_home()
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "TZ": os.environ.get("TZ", "Asia/Shanghai"),
        "HOME": home,
        "SANDBOX_LIB_DIR": lib_dir(),
    }
    if os.name == "nt":
        for key in ("SYSTEMROOT", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT"):
            value = os.environ.get(key)
            if value:
                env[key] = value
        env["USERPROFILE"] = home
        env["TEMP"] = env["TMP"] = str(Path(home).parent / "tmp")
    return env


def truncate(s: str) -> str:
    if len(s) > MAX_OUTPUT_CHARS:
        return s[:MAX_OUTPUT_CHARS] + f"\n…[输出已截断，前 {MAX_OUTPUT_CHARS} 字符]"
    return s


def exit_reason(returncode: int, policy: Policy) -> str:
    """退出码 → 可读原因（平台相关的翻译在宿主实现里）"""
    return _host.exit_reason(returncode, policy)


# ── 子进程入口：先隔离，再跑目标 ──
# 目标是调用方给的脚本/入口或平台 harness；隔离只在这里施加一次，harness 内不重复。
_RUNNER_TEMPLATE = r'''
import os, runpy, sys

def _main():
    target = sys.argv[1]
    work_dir = os.environ.get("SANDBOX_DIR", "")
    sys.path.insert(0, os.environ.get("SANDBOX_LIB_DIR", ""))
    from sandbox_isolate import apply_isolate
    apply_isolate(
        work_dir=work_dir,
        readonly=os.environ.get("SANDBOX_READONLY") == "1",
        deny_net=os.environ.get("SANDBOX_DENY_NET") == "1",
        deny_process_creation=os.environ.get("SANDBOX_DENY_FORK") == "1",
    )
    sys.path.insert(0, work_dir)
    runpy.run_path(target, run_name="__main__")

_main()
'''


def fail_result(reason: str, *, exit_code: int = -1, duration_ms: int = 0,
                timed_out: bool = False, stdout: str = "") -> dict:
    """失败结果的统一形状（唯一出处）：调用方在起进程之前就失败时（越界、排队没轮到）也用它。"""
    return {"success": False, "stdout": stdout, "stderr": "", "exit_code": exit_code,
            "duration_ms": duration_ms, "timed_out": timed_out, "reason": reason}


async def run_code(
    workdir: Path | str,
    *,
    code: str | None = None,
    entry: str | None = None,
    policy: Policy,
    env: dict | None = None,
    readonly: bool = False,
    deny_net: bool = False,
    deny_fork: bool = False,
    stdin_text: str | None = None,
    harness: str | None = None,
    tag: str = "沙箱",
) -> dict:
    """在 workdir 内执行代码（调用方负责在 acquire_slot() 内排队）。

    code=脚本正文 / entry=workdir 内已存在的入口文件 / harness=平台生成的入口模板
    （含 __ENTRY__，用于"导入入口模块 + stdin 收事件 + stdout 出 JSON"这类协议）。
    返回 {success, stdout, stderr, exit_code, duration_ms, timed_out, reason}。
    """
    python = _host.python()
    if python is None:
        # 打包版没有独立解释器时，宁可当场说清楚，也不要拿 exe 去起子进程（会重开整个应用）
        return fail_result(
            "本构建不含独立的 Python 解释器，脚本沙箱不可用"
            "（桌面打包版需随包带 python.exe，或用 COPREE_PYTHON 指定解释器路径）")

    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    tmp_file: Path | None = None
    target: Path | None = None
    proc = None
    handle = None
    try:
        if harness:
            if not entry:
                return fail_result("harness 模式必须给 entry")
            target = (workdir / entry).resolve()
            if not str(target).startswith(str(workdir)):
                return fail_result(f"入口文件越界: {entry}")
            if not target.exists():
                return fail_result(f"入口文件不存在: {entry}")
            tmp_file = workdir / f".sandbox_{uuid.uuid4().hex[:8]}.py"
            tmp_file.write_text(harness.replace("__ENTRY__", target.stem), encoding="utf-8")
            target = tmp_file
        elif entry:
            target = (workdir / entry).resolve()
            # 防越界：入口必须在工作目录内
            if not str(target).startswith(str(workdir)):
                return fail_result(f"入口文件越界: {entry}")
            if not target.exists():
                return fail_result(f"入口文件不存在: {entry}")
        elif code:
            tmp_file = workdir / f".sandbox_{uuid.uuid4().hex[:8]}.py"
            tmp_file.write_text(code, encoding="utf-8")
            target = tmp_file
        else:
            return fail_result("code 和 entry 至少给一个")

        cmd = [python, "-I", "-X", "utf8", "-c", _RUNNER_TEMPLATE, str(target)]
        if readonly:
            cmd.insert(2, "-B")   # 只读运行不写 .pyc（-I 忽略 PYTHON* 环境变量，只能用命令行开关）
        child_env = {
            **base_env(),
            "SANDBOX_DIR": str(workdir),
            "SANDBOX_READONLY": "1" if readonly else "0",
            "SANDBOX_DENY_NET": "1" if deny_net else "0",
            "SANDBOX_DENY_FORK": "1" if deny_fork else "0",
            **(env or {}),
        }
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(workdir),
            env=child_env,
            stdin=asyncio.subprocess.PIPE if stdin_text is not None else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **_host.spawn_kwargs(policy),
        )
        # 配额在 Windows 上只能由父进程事后施加；POSIX 已在 preexec_fn 里设好，这里返回 None
        handle = await _host.adopt(proc, policy)

        stdin_bytes = stdin_text.encode("utf-8") if stdin_text is not None else None
        t0 = asyncio.get_event_loop().time()
        timed_out = False
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(stdin_bytes), timeout=policy.timeout_seconds
            )
        except asyncio.TimeoutError:
            timed_out = True
            await _host.kill_tree(proc, handle)   # 强杀整棵进程树
            stdout_b, stderr_b = await proc.communicate()
        duration_ms = int((asyncio.get_event_loop().time() - t0) * 1000)

        stdout = truncate(stdout_b.decode("utf-8", errors="replace"))
        stderr = truncate(stderr_b.decode("utf-8", errors="replace"))
        return {
            "success": proc.returncode == 0 and not timed_out,
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": proc.returncode,
            "duration_ms": duration_ms,
            "timed_out": timed_out,
            "reason": "执行超时，已强制终止进程组" if timed_out else
                      ("" if proc.returncode == 0 else (stderr.strip()[:200] or exit_reason(proc.returncode, policy))),
        }
    except Exception as e:  # noqa: BLE001 —— 沙箱自身故障不拖垮调用方
        logger.warning(f"🛡️ {tag}执行异常: {e}")
        return fail_result(f"沙箱异常: {str(e)[:200]}")
    finally:
        if proc is not None:
            try:
                await _host.release(proc, handle)
            except Exception:  # noqa: BLE001
                pass
        if tmp_file is not None:
            try:
                tmp_file.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass
