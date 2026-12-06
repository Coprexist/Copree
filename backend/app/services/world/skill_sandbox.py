"""
skill 沙箱宿主侧 — 起隔离子进程执行 skill，ctx 请求协议转发回宿主校验执行

2026-08-07 沙箱加固（v2）：
- 子进程：python -I（不吃 site/环境）+ 独立进程组 + rlimit（内存/CPU/文件大小/进程数）
  + Landlock（文件系统锁死在世界目录）+ seccomp（禁网络/进程/危险调用）
- ctx 能力全部协议转发回宿主：文件/世界/数据/群消息操作在宿主侧做路径校验与权限检查，
  子进程零宿主引用——内省逃逸拿不到任何东西，IO 必须走受控协议
- 超时终止整棵进程树（具体手段由 sandbox/host.py 按平台实现）
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

from app.paths import AI_SKILLS_DIR, world_dir
from app.services.sandbox import host as sandbox_host
from app.services.sandbox.policy import Policy
from app.repositories.world_repo import SQLAlchemyWorldRepository
from sqlalchemy.ext.asyncio import AsyncSession
logger = logging.getLogger(__name__)

def _ensure_repo(db_or_repo):
    """兼容旧调用：传入 AsyncSession 时包装为 SQLAlchemyWorldRepository。"""
    if isinstance(db_or_repo, AsyncSession):
        return SQLAlchemyWorldRepository(db_or_repo)
    return db_or_repo


SKILL_RUNNER_PATH = Path(__file__).parent / "skill_runner.py"

SKILL_TIMEOUT = 30            # 单次执行墙钟超时（秒）
SKILL_MEMORY_MB = 64          # 内存配额（虚拟内存口径）
SKILL_CPU_SECONDS = 10.0      # CPU 时间上限
MAX_REPLY_CHARS = 20000       # 单次 ctx 返回数据截断（防子进程拖垮宿主）

# 配额怎么落到系统上由宿主能力层决定（POSIX rlimit / Windows Job Object），
# 这里只声明「这次执行要多少」——与 runner 共用同一套口径，不再各写一份 rlimit。
_SKILL_POLICY = Policy(timeout_seconds=SKILL_TIMEOUT, memory_mb=SKILL_MEMORY_MB,
                       cpu_seconds=SKILL_CPU_SECONDS)
_SKILL_HOST = sandbox_host.detect()


def _skill_env() -> dict:
    """纯净 env：不泄漏 DATABASE_URL/JWT 等后端密钥；只给最小运行所需。

    基座直接用 runner.base_env()，与 AI 脚本走同一份白名单 —— 否则 Windows 上会缺
    SystemRoot 起不来、HOME 也会漏回宿主真实用户目录（技能子进程同样是子进程）。
    """
    from app.services.sandbox.runner import base_env
    return {
        **base_env(),
        "PYTHONIOENCODING": "utf-8",
        "TZ": os.environ.get("TZ", "UTC"),
    }


def _truncate(obj, limit: int = MAX_REPLY_CHARS):
    s = json.dumps(obj, ensure_ascii=False, default=str)
    if len(s) > limit:
        return {"__truncated__": True, "len": len(s), "head": s[:limit]}
    return obj


# ── ctx 宿主侧执行（权限校验 + 路径隔离）──
async def _handle_call(db, world, permissions: set[str], req: dict) -> dict:
    db = _ensure_repo(db)
    op = req.get("op")
    try:
        if op == "log":
            logger.info("🌐 skill[%s] %s", world.id, str(req.get("text", ""))[:500])
            return {"ok": True}

        if op in ("file.list", "file.read", "file.write", "file.delete"):
            perm = {"file.list": "file:list", "file.read": "file:read",
                    "file.write": "file:write", "file.delete": "file:delete"}[op]
            if perm not in permissions:
                raise PermissionError(f"未声明权限 {perm}（manifest.permissions 里加上才能用）")
            from app.services.world import world_file_service as fs
            if op == "file.list":
                return {"ok": True, "data": fs.list_files(world.id, req.get("prefix", ""))}
            if op == "file.read":
                r = fs.read_file(world.id, req.get("path", ""))
                return {"ok": True, "data": r.get("content", "")}
            if op == "file.write":
                fs.write_file(world.id, req.get("path", ""), req.get("content", ""))
                return {"ok": True}
            fs.delete_file(world.id, req.get("path", ""))
            return {"ok": True}

        if op == "world.get":
            if "world:read" not in permissions:
                raise PermissionError("未声明权限 world:read")
            return {"ok": True, "data": {"id": world.id, "name": world.name,
                                         "description": world.description, "status": world.status}}

        if op == "world.update":
            if "world:update" not in permissions:
                raise PermissionError("未声明权限 world:update")
            from app.services.world.world_service import update_world
            patch = req.get("patch") or {}
            r = await update_world(db, world.id, world.owner_id, **patch)
            return {"ok": True, "data": r}

        if op in ("data.get", "data.set", "data.delete"):
            need = "data:read" if op == "data.get" else "data:write"
            if need not in permissions:
                raise PermissionError(f"未声明权限 {need}")
            from app.services.world.world_service import get_world_data, set_world_data, delete_world_data
            key = str(req.get("key", ""))
            if op == "data.get":
                row = await get_world_data(db, world.id, key)
                return {"ok": True, "data": row["value"] if row else None}
            if op == "data.set":
                r = await set_world_data(db, world.id, key, req.get("value"))
                return {"ok": True, "data": r}
            r = await delete_world_data(db, world.id, key)
            return {"ok": True, "data": r}

        if op == "group.send":
            if "group:send" not in permissions:
                raise PermissionError("未声明权限 group:send")
            from app.services.world.group_assistant_service import say_in_group
            from app.services.world.world_service import bound_group_ids

            gids = await bound_group_ids(db, world.id)
            if not gids:
                return {"ok": False, "error": "本世界未绑定任何群聊"}
            content = str(req.get("content", ""))
            if not content.strip():
                return {"ok": False, "error": "消息内容不能为空"}
            # 与 send_group_message 工具同一个发言入口：身份是绑定群的群助手
            msg = await say_in_group(db.session, world, gids[0], content)
            return {"ok": True, "data": {"success": True, "message_id": msg.id}}

        return {"ok": False, "error": f"未知协议操作: {op}"}
    except PermissionError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001
        logger.warning("🌐 skill ctx 操作失败 %s: %r", op, e)
        return {"ok": False, "error": f"{op} 失败: {e}"}


async def run_skill_in_sandbox(db, world, skill, args: dict, caller: dict | None = None) -> dict:
    """在隔离沙箱中执行 skill（返回 execute_skill 兼容的 dict）

    caller：调用者身份（群 AI 的 users.id / agent.id / 群号）——skill 里以 ctx.caller 只读暴露，
    让"替谁办事"的技能（如花名册登记）不必猜、也不必再走群消息。
    """
    world_folder = str(world_dir(world.id)) if world is not None else None
    skill_dir = str(skill.code_path.parent)
    permissions = list(skill.permissions or [])

    meta = {
        "name": skill.name,
        "world_dir": world_folder,
        "skill_dir": skill_dir,
        "args": args,
        "permissions": permissions,
        "caller": caller or {},
    }
    # 宿主侧白名单/禁列表（与 world_skill_runtime 同源），runner 内联校验用
    from app.services.world import world_skill_runtime as wsr
    meta["safe_imports"] = sorted(wsr.SAFE_IMPORTS)
    meta["forbidden_imports"] = sorted(wsr.FORBIDDEN_IMPORTS)
    meta["forbidden_builtins"] = sorted(wsr.FORBIDDEN_BUILTINS)

    python = _SKILL_HOST.python()
    if python is None:
        return {"success": False,
                "error": "本构建不含独立的 Python 解释器，技能沙箱不可用"}
    proc = await asyncio.create_subprocess_exec(
        python, "-I", "-u", "-X", "utf8", str(SKILL_RUNNER_PATH),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_skill_env(),
        **_SKILL_HOST.spawn_kwargs(_SKILL_POLICY),
    )
    handle = await _SKILL_HOST.adopt(proc, _SKILL_POLICY)
    stderr_chunks: list[bytes] = []

    async def _drain_stderr():
        try:
            while True:
                chunk = await proc.stderr.read(4096)
                if not chunk:
                    break
                stderr_chunks.append(chunk)
        except Exception:  # noqa: BLE001
            pass

    stderr_task = asyncio.ensure_future(_drain_stderr())

    try:
        proc.stdin.write((json.dumps(meta, ensure_ascii=False) + "\n").encode("utf-8"))
        await proc.stdin.drain()

        t0 = asyncio.get_event_loop().time()
        timed_out = False
        result: dict = {"success": False, "error": "skill 无输出"}
        try:
            while True:
                line = await asyncio.wait_for(proc.stdout.readline(), timeout=SKILL_TIMEOUT)
                if not line:
                    break  # EOF：子进程退出
                try:
                    msg = json.loads(line.decode("utf-8"))
                except json.JSONDecodeError:
                    continue
                if msg.get("type") == "call":
                    reply = await _handle_call(db, world, set(permissions), msg)
                    reply["id"] = msg.get("id")
                    proc.stdin.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
                    await proc.stdin.drain()
                elif msg.get("type") == "result":
                    result = {"success": True, **(msg.get("value") or {})}
                    break
                elif msg.get("type") == "error":
                    result = {"success": False, "error": msg.get("message", "skill 执行出错")}
                    break
        except asyncio.TimeoutError:
            timed_out = True
            await _SKILL_HOST.kill_tree(proc, handle)

        duration_ms = int((asyncio.get_event_loop().time() - t0) * 1000)
        if timed_out:
            result = {"success": False, "error": f"skill {skill.name} 执行超时（{SKILL_TIMEOUT}s）"}
        if result.get("success") is False and not result.get("error"):
            stderr_tail = b"".join(stderr_chunks).decode("utf-8", errors="replace")[-2000:]
            result["error"] = f"skill 子进程异常退出" + (f": {stderr_tail}" if stderr_tail.strip() else "")
        result["duration_ms"] = duration_ms
        return result
    finally:
        stderr_task.cancel()
        if proc.returncode is None:
            await _SKILL_HOST.kill_tree(proc, handle)
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except Exception:  # noqa: BLE001
                pass
        await _SKILL_HOST.release(proc, handle)
