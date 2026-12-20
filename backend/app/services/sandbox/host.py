"""
宿主进程能力 —— 「起一个受限子进程，必要时连整棵进程树一起杀掉」的跨平台唯一出处。

为什么不在一处写 if
------------------
POSIX 与 Windows 的差别不在参数名，而在施加配额的时机：
POSIX 有 fork，配额在 fork 之后、exec 之前由子进程自己 setrlimit 加上去；
Windows 没有 fork，配额只能由父进程在子进程创建之后绑进 Job Object。
信号表、杀进程树的手段、打包版里解释器在哪，也各不相同。

所以这里做成「按宿主选实现」：调用方只声明要什么配额（sandbox/policy.py 的 Policy），
落法由实现决定。实现不了的项不静默吞掉，而是记进 capabilities()，让上层在启动时
就知道这个宿主能不能跑脚本、哪些隔离是降级的 —— 而不是等调用时才炸给用户看。

新增一个宿主 = 新增一个实现类；runner 与 skill_sandbox 都不用改。
"""
from __future__ import annotations

import logging
import os
import signal
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from app.services.sandbox import policy as sandbox_policy

if TYPE_CHECKING:  # 只做类型引用，避免 policy <-> host 的循环导入
    from app.services.sandbox.policy import Policy

logger = logging.getLogger(__name__)


# ── 能力声明 ──
@dataclass(frozen=True)
class Capabilities:
    """当前宿主实际能提供哪些隔离手段。

    interpreter 为 None 时整个脚本沙箱不可用（典型：PyInstaller 打包版里没有独立解释器），
    调用方应据此在启动阶段就摘掉 run_script，而不是让 AI 反复撞失败。
    """
    platform: str                # posix / windows / other
    interpreter: str | None      # 能起子进程的 Python 解释器；None = 该构建不支持脚本沙箱
    memory_limit: bool           # 能否设内存上限
    cpu_limit: bool              # 能否设子进程 CPU 时间上限
    file_size_limit: bool        # 能否设单文件写入上限
    process_limit: bool          # 能否限制子进程数量
    tree_kill: bool              # 能否连孙进程一起杀（超时强杀依赖它）
    kernel_isolation: bool       # 子进程内能否施加内核级隔离（Landlock/seccomp，仅 Linux）

    @property
    def available(self) -> bool:
        return self.interpreter is not None

    def summary(self) -> str:
        """一行日志用的能力摘要（排障时先看它）"""
        limits = [name for name, ok in (
            ("内存", self.memory_limit), ("CPU", self.cpu_limit), ("文件", self.file_size_limit),
            ("进程数", self.process_limit), ("进程树", self.tree_kill), ("内核隔离", self.kernel_isolation),
        ) if ok]
        missing = [name for name, ok in (
            ("内存", self.memory_limit), ("CPU", self.cpu_limit), ("文件", self.file_size_limit),
            ("进程数", self.process_limit), ("进程树", self.tree_kill), ("内核隔离", self.kernel_isolation),
        ) if not ok]
        return (f"{self.platform}: " + ("脚本沙箱不可用（无独立解释器）" if not self.available else
                f"可用（{'+'.join(limits) or '仅超时'}）"
                + (f"，降级：{'+'.join(missing)}" if missing else "")))


class SandboxHost(Protocol):
    """一个宿主：描述能力、给出解释器、把配额与进程树落到系统上。"""

    name: str

    def capabilities(self) -> Capabilities: ...

    def python(self) -> str | None:
        """能起子进程的 Python 解释器绝对路径；None 表示本构建不支持脚本"""

    def spawn_kwargs(self, policy: Policy) -> dict[str, Any]:
        """create_subprocess_exec 的平台相关参数（POSIX 的 preexec_fn/进程组、Windows 的隐藏窗口）"""

    async def adopt(self, proc: Any, policy: Policy) -> Any:
        """子进程创建后接管配额（Windows 绑 Job Object）；返回需要随进程一起释放的句柄"""

    async def kill_tree(self, proc: Any, handle: Any) -> None:
        """强杀整棵进程树（超时用）"""

    async def release(self, proc: Any, handle: Any) -> None:
        """释放 adopt 拿到的句柄（正常结束也要调）"""

    def exit_reason(self, returncode: int, policy: Policy) -> str:
        """退出码 → 可读原因（被信号杀时 stderr 常为空，得替写脚本的人翻译）"""


# ── POSIX 实现 ──
try:  # resource 是 POSIX 专属模块；Windows 上根本没有，不能写在模块级裸 import 里
    import resource as _resource
except ImportError:  # pragma: no cover - 由 Windows 分支覆盖
    _resource = None

# 被信号杀掉时 stderr 常为空，只剩负的退出码；翻译成人话，否则写脚本的 AI 只能靠猜。
# 按名字登记、按平台取实际值：Windows 没有 SIGXCPU/SIGXFSZ/SIGBUS/SIGKILL，
# 硬写 signal.SIGXCPU 会在模块导入时就 AttributeError。
_SIGNAL_HINTS_BY_NAME = (
    ("SIGXCPU", "CPU 时间超限"),
    ("SIGKILL", "被强制终止（超时或内存超限）"),
    ("SIGSEGV", "段错误（多见于内存超限）"),
    ("SIGXFSZ", "写入超过单文件上限"),
    ("SIGBUS", "内存访问异常（多见于内存超限）"),
)


def _signal_hints() -> dict[int, str]:
    hints: dict[int, str] = {}
    for name, text in _SIGNAL_HINTS_BY_NAME:
        num = getattr(signal, name, None)
        if isinstance(num, int):
            hints[num] = text
    return hints


_SIGNAL_HINTS = _signal_hints()


def _has_rlimit(name: str) -> bool:
    return _resource is not None and getattr(_resource, name, None) is not None


def _bundled_interpreter_candidates() -> list[Path]:
    """打包版里解释器可能落在哪 —— 三平台 PyInstaller onedir 的常见布局都列上。

    我们发三平台产物（Windows .exe / Linux .tar.gz / macOS .dmg），共同前提是
    「随包带一个独立解释器」：PyInstaller 的 bootloader 不能当解释器用。
    """
    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    exe_dir = Path(sys.executable).resolve().parent
    roots += [exe_dir, exe_dir / "_internal"]
    names = ["python.exe", "python3.exe"] if os.name == "nt" else ["python3", "python"]
    out: list[Path] = []
    # 优先检查随包运行时目录：Windows/Linux 是 _MEIPASS/python，macOS 是
    # Contents/MacOS/python。macOS 的 _MEIPASS/python 是 PyInstaller bootloader 加载
    # Python 共享库的路径，不能当解释器；裸的 root/python 候选因此放在运行时目录之后。
    for root in roots:
        out.append(root / "python" / ("python.exe" if os.name == "nt" else "bin/python3"))
    for root in roots:
        for name in names:
            out.append(root / name)
    return out


def _resolve_interpreter() -> str | None:
    """能起子进程的 Python 解释器；None = 本构建不支持脚本沙箱。

    为什么不直接用 sys.executable：打包后它指向 Copree 产品本身，拿它加 -c 起子进程
    等于再启动一个完整应用，不是跑脚本。三平台一致，所以这里不按平台分支。
    """
    explicit = os.environ.get("COPREE_PYTHON", "").strip()
    if explicit and Path(explicit).is_file():
        return explicit
    if not getattr(sys, "frozen", False):
        return sys.executable
    for path in _bundled_interpreter_candidates():
        if path.is_file():
            return os.fspath(path)
    return None


class PosixHost:
    """POSIX：setrlimit 施加配额，独立进程组 + killpg 强杀整棵树。"""

    name = "posix"

    def capabilities(self) -> Capabilities:
        return Capabilities(
            platform="posix",
            interpreter=_resolve_interpreter(),
            memory_limit=_has_rlimit("RLIMIT_AS"),
            cpu_limit=_has_rlimit("RLIMIT_CPU"),
            file_size_limit=_has_rlimit("RLIMIT_FSIZE"),
            # 不设 RLIMIT_NPROC：它按 real UID 计数，不是按沙箱。单用户容器里设成 16
            # 等于「整个后端该 UID 最多 16 个进程」，脚本 fork 出 15 个就能让后端自己的
            # subprocess 全部 EAGAIN —— 那是宿主 DoS，不是防护。进程数拦截交给 seccomp
            # （x86_64 Linux）；Windows 侧由 ActiveProcessLimit 负责。
            process_limit=False,
            tree_kill=hasattr(os, "killpg"),
            kernel_isolation=sys.platform.startswith("linux"),
        )

    def python(self) -> str | None:
        return _resolve_interpreter()

    def spawn_kwargs(self, policy: Policy) -> dict[str, Any]:
        # preexec_fn 在 fork 之后、exec 之前执行 —— POSIX 上唯一能设好 rlimit 的时机
        return {"start_new_session": True, "preexec_fn": lambda: self._apply_limits(policy)}

    @staticmethod
    def _apply_limits(policy: Policy) -> None:
        if _resource is None:
            return
        if policy.memory_mb is not None and _has_rlimit("RLIMIT_AS"):
            mem_bytes = policy.memory_mb * 1024 * 1024
            _resource.setrlimit(_resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        if _has_rlimit("RLIMIT_CPU"):
            cpu = max(1, int(policy.cpu_seconds))  # setrlimit 只收 int
            _resource.setrlimit(_resource.RLIMIT_CPU, (cpu, cpu + 1))
        if _has_rlimit("RLIMIT_FSIZE"):
            _resource.setrlimit(_resource.RLIMIT_FSIZE,
                                (sandbox_policy.MAX_FSIZE_BYTES, sandbox_policy.MAX_FSIZE_BYTES))
        if _has_rlimit("RLIMIT_CORE"):
            _resource.setrlimit(_resource.RLIMIT_CORE, (0, 0))
        # 不设 RLIMIT_NPROC，理由见 capabilities()：语义是按 UID 计数，会误伤宿主。

    async def adopt(self, proc: Any, policy: Policy) -> Any:
        return None

    async def kill_tree(self, proc: Any, handle: Any) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    async def release(self, proc: Any, handle: Any) -> None:
        return None

    def exit_reason(self, returncode: int, policy: Policy) -> str:
        if returncode >= 0:
            return f"进程退出码 {returncode}"
        sig = -returncode
        hint = _SIGNAL_HINTS.get(sig)
        name = signal.Signals(sig).name if sig in {s.value for s in signal.Signals} else f"信号 {sig}"
        detail = f"：{hint}" if hint else ""
        quota = f"（本次配额 CPU {policy.cpu_seconds:g}s / 内存 {policy.memory_mb}MB）" if hint else ""
        return f"进程被 {name} 终止{detail}{quota}"


# ── Windows 实现 ──
# Job Object 是 Windows 上 setrlimit 与 killpg 的共同等价物：内存、活动进程数、
# 子进程 CPU 时间都由内核在这个 job 上执行；句柄关闭时整棵树一起终止（KILL_ON_JOB_CLOSE）。
# ctypes 相关符号一律延迟到真正用到时再加载 —— 在 Linux 上导入本模块不能碰 WinDLL。
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_PROCESS_TIME = 0x00000002
_JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
_JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_CREATE_NO_WINDOW = 0x08000000

_win32_api: dict[str, Any] | None = None


def _win32() -> dict[str, Any]:
    """Windows API 绑定（只加载一次）。失败抛异常，由 WindowsHost 降级处理。"""
    global _win32_api
    if _win32_api is not None:
        return _win32_api

    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),   # 100ns 单位
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    _win32_api = {
        "kernel32": kernel32,
        "ExtendedLimitInfo": JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
    }
    return _win32_api


class WindowsHost:
    """Windows：父进程侧绑 Job Object 施加配额，TerminateJobObject 杀整棵树。"""

    name = "windows"

    def __init__(self) -> None:
        self._job_supported = True   # 首次建 job 失败就置 False，后续全部降级

    def capabilities(self) -> Capabilities:
        return Capabilities(
            platform="windows",
            interpreter=_resolve_interpreter(),
            memory_limit=self._job_supported,
            cpu_limit=self._job_supported,
            file_size_limit=False,      # Job Object 管不到单文件大小，靠输出/磁盘配额另说
            process_limit=self._job_supported,
            tree_kill=self._job_supported,
            kernel_isolation=False,     # Landlock/seccomp 是 Linux 内核特性
        )

    def python(self) -> str | None:
        return _resolve_interpreter()

    def spawn_kwargs(self, policy: Policy) -> dict[str, Any]:
        # 桌面端 console=False，子解释器若默认建控制台会闪黑框；隐藏之。
        return {"creationflags": _CREATE_NO_WINDOW}

    async def adopt(self, proc: Any, policy: Policy) -> Any:
        """子进程已经在跑，把配额事后挂到它身上。

        这里刻意没有走「CREATE_SUSPENDED 起进程 → assign → ResumeThread」那条更严格的路径：
        从 create_subprocess_exec 返回到这里是微秒级 syscall，而子进程此时还在加载 Python
        解释器，目标脚本一行都还没跑到 —— 窗口期内没有可被利用的执行体。反过来，挂起方案
        一旦 ResumeThread 失败就会把子进程永久挂住、只能等超时兜底，是拿一个真实的新故障
        换一个不可达的窗口。

        【后门】这条前提只在「子进程是 Python 解释器」时成立。若将来沙箱改为直接执行编译好的
        二进制入口、或换成非 Python 运行时，窗口期就变成可达（进程一落地就能跑用户代码），
        那时必须改成 CREATE_SUSPENDED → AssignProcessToJobObject → ResumeThread 的顺序。
        """
        if not self._job_supported:
            return None
        try:
            api = _win32()
        except Exception as e:  # noqa: BLE001 —— 拿不到 API 就降级成 proc.kill()
            self._job_supported = False
            logger.warning("🛡️ Windows Job Object 不可用，降级为单进程终止: %s", e)
            return None

        ctypes = __import__("ctypes")
        kernel32 = api["kernel32"]
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            self._job_supported = False
            logger.warning("🛡️ CreateJobObject 失败，降级为单进程终止（errno=%s）",
                           ctypes.get_last_error())
            return None

        info = api["ExtendedLimitInfo"]()
        flags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if policy.memory_mb:
            flags |= _JOB_OBJECT_LIMIT_PROCESS_MEMORY
            info.ProcessMemoryLimit = policy.memory_mb * 1024 * 1024
        if sandbox_policy.MAX_NPROC:
            flags |= _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            info.BasicLimitInformation.ActiveProcessLimit = sandbox_policy.MAX_NPROC
        if policy.cpu_seconds:
            flags |= _JOB_OBJECT_LIMIT_PROCESS_TIME
            info.BasicLimitInformation.PerProcessUserTimeLimit = int(policy.cpu_seconds * 10_000_000)
        info.BasicLimitInformation.LimitFlags = flags
        if not kernel32.SetInformationJobObject(
                job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)):
            kernel32.CloseHandle(job)
            self._job_supported = False
            logger.warning("🛡️ SetInformationJobObject 失败，降级为单进程终止（errno=%s）",
                           ctypes.get_last_error())
            return None

        hproc = kernel32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, proc.pid)
        if not hproc:
            kernel32.CloseHandle(job)
            return None      # 进程已退出，或权限不足：正常收尾即可
        try:
            if not kernel32.AssignProcessToJobObject(job, hproc):
                kernel32.CloseHandle(job)
                return None
        finally:
            kernel32.CloseHandle(hproc)
        return job

    async def kill_tree(self, proc: Any, handle: Any) -> None:
        if handle:
            try:
                _win32()["kernel32"].TerminateJobObject(handle, 1)
                return
            except Exception:  # noqa: BLE001
                pass
        try:
            proc.kill()
        except ProcessLookupError:
            pass

    async def release(self, proc: Any, handle: Any) -> None:
        if not handle:
            return
        try:
            _win32()["kernel32"].CloseHandle(handle)
        except Exception:  # noqa: BLE001
            pass

    def exit_reason(self, returncode: int, policy: Policy) -> str:
        # Windows 没有 POSIX 那套信号退出码；非零码基本只有「配额终止」和「脚本自己炸」两种
        if returncode >= 0:
            return f"进程退出码 {returncode}"
        return f"进程异常终止（退出码 {returncode}）"


class _UnsupportedHost(WindowsHost):
    """既不 POSIX 也不 Windows 的平台：保留能力探测，脚本沙箱一律不可用。"""

    name = "unsupported"

    def capabilities(self) -> Capabilities:
        return Capabilities(
            platform="other", interpreter=None, memory_limit=False, cpu_limit=False,
            file_size_limit=False, process_limit=False, tree_kill=False, kernel_isolation=False)


_host: SandboxHost | None = None


def detect() -> SandboxHost:
    """按宿主选实现（进程内只选一次）。调用方永远不需要判断平台。"""
    global _host
    if _host is not None:
        return _host
    if os.name == "posix":
        _host = PosixHost()
    elif os.name == "nt":
        _host = WindowsHost()
    else:  # pragma: no cover - 目前没有第三个宿主
        _host = _UnsupportedHost()
    return _host


def capabilities() -> Capabilities:
    return detect().capabilities()
