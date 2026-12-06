"""
分片上传的落盘层 —— 「先把文件拼回来，再交给业务方」。

为什么需要它：一次 HTTP 请求的请求体受三层约束——浏览器要整读进内存、反向代理常有
10~100MB 的体积上限、后端进程还要为并发请求留内存。这三层随部署而变，前端猜不准，
所以**片大小由后端给**（upload_policy.CHUNK_SIZE），前端照切，后端按序号拼回原文件。

通道本身不认识业务：它只保证「上传 id + 分片 → 完整字节」，聚合好的文件由业务方凭
upload_id 取走。聊天导入、附件、日志包……都走这一个通道。

两种形态，按大小自适应（契约见 docs/dev/upload_chunks.md）：
    小文件  POST /uploads/direct          一次请求到齐，等价于「只有一片」的上传
    大文件  POST /uploads → PUT 分片 → POST complete

为什么不给「小文件」单独写一套存储：direct 就是把 create + 单片 + complete 压成一次
调用，落盘结构与分片完全一致，业务方拿到的都是 upload_id。

为什么状态落在文件系统而不是数据库：一次上传只活几分钟，状态就是「meta + 若干分片」，
加一张表会多出两处状态要同步（尤其是过期清理），而清理在这里只是删一个目录。
目录布局（data/uploads/chunks/{upload_id}/，见 app/paths.py）：

    meta.json          归属、大小、进度、完成时间；文件名只存在这里，不参与路径
    00000.part ...     从 0 开始的序号分片，客户端可乱序、可重传同一片
    {upload_id}.bin    complete 后聚合出的完整文件，等业务方取走

安全与生命周期：
- upload_id 是 uuid4().hex，拼路径前先按固定形状校验，别的形状一律当不存在；
- meta 里记 user_id，续传 / 完成 / 取消都只认本人；
- 未完成的 1 小时后作废，已完成的 1 小时内没人取也清掉。惰性清理只在新建上传时扫一遍
  ——这个通道本身低频，不值得为它单开定时任务。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from app.paths import UPLOAD_CHUNKS_DIR
# 片大小与直传阈值是策略层的部署契约，这里只是重新绑定（测试仍可 monkeypatch 本模块的
# upload_policy.CHUNK_SIZE 来构造多片场景）；上限由业务上限推出来，不在这一层做决定。
from app.services import upload_policy

# 过期时间：没传完的作废；已完成但没人来取的也清掉，临时区不该无限长大。
TTL_SECONDS = 3600

# upload_id 会被拼进文件路径，只接受自己生成的 uuid4 hex
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class UploadError(Exception):
    """上传通道的业务错误；HTTP 状态码由路由层映射，这一层不 import fastapi。"""


class UploadNotFound(UploadError):
    """上传不存在 / 已过期 / id 形状不对。"""


class UploadForbidden(UploadError):
    """这个上传不属于当前账号。"""


class UploadTooLarge(UploadError):
    """超过配置的大小上限。"""


class UploadConflict(UploadError):
    """状态不允许这次操作：分片缺失、总数对不上、已经完成等。"""


def max_bytes() -> int:
    """通道能收多大。由业务上限派生（见 services/upload_policy.py），不是独立配置。"""
    return upload_policy.channel_max_bytes()


def _dir(upload_id: str) -> Path:
    if not _ID_RE.match(upload_id or ""):
        raise UploadNotFound("上传不存在或已过期")
    return UPLOAD_CHUNKS_DIR / upload_id


def _save_meta(upload_id: str, meta: dict) -> None:
    """先写临时文件再换名：进程中途挂掉不会留下半截 meta.json。"""
    path = _dir(upload_id) / "meta.json"
    tmp = path.with_suffix(".json.tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _load_meta(upload_id: str, user_id: int) -> dict:
    """读 meta 并校验归属。

    不存在与不属于本人分开报：uuid 猜不出来，没必要为省一次 403 牺牲可调试性。
    """
    path = _dir(upload_id) / "meta.json"
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise UploadNotFound("上传不存在或已过期")
    if int(meta.get("user_id") or 0) != int(user_id):
        raise UploadForbidden("这个上传不属于当前账号")
    return meta


def meta(upload_id: str, user_id: int) -> dict:
    """读这个上传的元数据（归属已校验）。认领方用它判断这份上传是不是自己开的单。"""
    return _load_meta(upload_id, user_id)


def _parts(directory: Path) -> list[tuple[int, Path]]:
    """现有分片，按序号排序；文件名不是整数的（含临时文件）忽略。"""
    out: list[tuple[int, Path]] = []
    for path in directory.glob("*.part"):
        try:
            out.append((int(path.stem), path))
        except ValueError:
            continue
    return sorted(out)


def _chunk_total(size: int, chunk_size: int | None = None) -> int:
    """声明的总字节数要切成几片；至少 1 片，免得 size=0 时算出 0 片。

    chunk_size 显式传来而不是直接用模块常量：运维中途调大/调小 upload_policy.CHUNK_SIZE 时，
    进行中的上传仍要按「开单时那个片大小」拼，否则片数会突然对不上。
    """
    step = int(chunk_size or upload_policy.CHUNK_SIZE)
    return max(1, -(-int(size) // step))


def _sha256_file(path: Path) -> str:
    """聚合后算一次摘要：业务方可以据此与我们核对，不必信客户端声明的 hash。"""
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _land(directory: Path, upload_id: str, data: bytes) -> tuple[Path, str]:
    """把完整字节写入 {upload_id}.bin，返回 (路径, sha256)。先写临时文件再换名。"""
    target = directory / f"{upload_id}.bin"
    tmp = directory / f"{upload_id}.bin.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, target)
    return target, hashlib.sha256(data).hexdigest()


def create(
    user_id: int, filename: str, size: int, purpose: str = "chat_import",
    extra: dict | None = None,
) -> dict:
    """开一个上传会话。size 是客户端声明的总字节数，用来算片数并提前拦超限。

    extra 是给「认领方需要额外信息」的通道（外驻上传要记下是哪个接入点开的单，
    认领时据此确认没被别人领走）。只许补充，不许覆盖归属与大小这些关键字段。
    """
    # 惰性清理放在这里：这是唯一「通道开始变忙」的入口，顺手扫掉过期目录
    cleanup_stale()

    if int(size) <= 0:
        raise ValueError("文件大小必须大于 0")
    limit = max_bytes()
    if int(size) > limit:
        raise UploadTooLarge(f"文件超过 {limit // (1024 * 1024)}MB 上限")

    upload_id = uuid.uuid4().hex
    (UPLOAD_CHUNKS_DIR / upload_id).mkdir(parents=True, exist_ok=False)
    meta = {
        "upload_id": upload_id,
        "user_id": int(user_id),
        "filename": filename or "上传文件",
        "size": int(size),
        "purpose": purpose or "chat_import",
        "chunk_size": upload_policy.CHUNK_SIZE,
        "created_at": time.time(),
        "completed_at": None,
    }
    meta.update({k: v for k, v in (extra or {}).items() if k not in meta})
    _save_meta(upload_id, meta)
    return {
        "upload_id": upload_id,
        "chunk_size": upload_policy.CHUNK_SIZE,
        "max_bytes": limit,
        "direct_max_bytes": upload_policy.DIRECT_MAX_BYTES,
    }


def direct(
    user_id: int, filename: str, purpose: str, data: bytes,
    extra: dict | None = None,
) -> dict:
    """小文件一次到齐：等价于「只有一片」的上传，落盘结构与分片完全一致。

    超过 upload_policy.DIRECT_MAX_BYTES 就拒（路由层映射成 413），前端据此降级到分片——
    那是唯一会多花一次传输的路径，正常情况下不该发生。
    """
    cleanup_stale()

    if not data:
        raise ValueError("文件内容不能为空")
    if len(data) > upload_policy.DIRECT_MAX_BYTES:
        raise UploadTooLarge(
            f"单次直传不能超过 {upload_policy.DIRECT_MAX_BYTES // (1024 * 1024)}MB，请改用分片上传")
    limit = max_bytes()
    if len(data) > limit:
        raise UploadTooLarge(f"文件超过 {limit // (1024 * 1024)}MB 上限")

    upload_id = uuid.uuid4().hex
    directory = UPLOAD_CHUNKS_DIR / upload_id
    directory.mkdir(parents=True, exist_ok=False)
    target, digest = _land(directory, upload_id, data)
    meta = {
        "upload_id": upload_id,
        "user_id": int(user_id),
        "filename": filename or "上传文件",
        "size": len(data),
        "purpose": purpose or "chat_import",
        "chunk_size": upload_policy.CHUNK_SIZE,
        "created_at": time.time(),
        "completed_at": time.time(),
        "sha256": digest,
    }
    meta.update({k: v for k, v in (extra or {}).items() if k not in meta})
    _save_meta(upload_id, meta)
    return {"upload_id": upload_id, "size": target.stat().st_size, "sha256": digest}


def append_chunk(upload_id: str, user_id: int, index: int, data: bytes) -> dict:
    """写一个分片。不要求顺序：complete 时按序号拼接，断点续传就是重传缺的那几片。"""
    meta = _load_meta(upload_id, user_id)
    if meta.get("completed_at"):
        raise UploadConflict("上传已经完成，不能再传分片")
    size = int(meta.get("size") or 0)
    chunk_size = int(meta.get("chunk_size") or upload_policy.CHUNK_SIZE)
    total = _chunk_total(size, chunk_size)
    if index < 0 or index >= total:
        raise UploadConflict(f"分片序号超出范围（0~{total - 1}）")
    if len(data) > chunk_size:
        raise UploadTooLarge(f"单片不能超过 {chunk_size // (1024 * 1024)}MB")

    directory = _dir(upload_id)
    parts = _parts(directory)
    # 先算「除本片外已收到的字节」再落盘：重传同一片时不会因为先覆盖后校验把好分片弄丢
    others = sum(p.stat().st_size for i, p in parts if i != index)
    if others + len(data) > size:
        raise UploadConflict("分片总长超过声明的文件大小")

    part = directory / f"{index:05d}.part"
    tmp = directory / f"{index:05d}.part.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, part)

    parts = _parts(directory)
    return {
        "received": sum(p.stat().st_size for _, p in parts),
        "chunks": len(parts),
    }


def complete(upload_id: str, user_id: int) -> dict:
    """校验分片齐全、按序号拼成 {upload_id}.bin，然后删掉分片（同一个文件不留两份）。

    这里就是「后端验证」的实体部分，一共四道，缺一道都可能把坏文件交给业务方：
    片号从 0 连续、片数等于声明值、每片不超片大小、实际总长等于声明值；
    聚合过程中顺手算 sha256 存档，业务方要核对时不必再读一遍。
    """
    meta = _load_meta(upload_id, user_id)
    directory = _dir(upload_id)
    target = directory / f"{upload_id}.bin"
    size = int(meta.get("size") or 0)
    chunk_size = int(meta.get("chunk_size") or upload_policy.CHUNK_SIZE)

    if meta.get("completed_at"):
        # 重复调用是幂等的：网络重试不该报错，但聚合文件已经被取走就只能说清状态
        if target.exists():
            return {
                "upload_id": upload_id,
                "size": target.stat().st_size,
                "sha256": meta.get("sha256") or _sha256_file(target),
            }
        raise UploadConflict("上传已经完成，但文件已被取走或清理")

    total = _chunk_total(size, chunk_size)
    parts = dict(_parts(directory))
    missing = [i for i in range(total) if i not in parts]
    if missing:
        raise UploadConflict(f"还缺 {len(missing)} 个分片（第一个是 #{missing[0]}）")
    # 每片都不得超过片大小：否则「总长对得上」也可能是把多传的字节算进去了
    oversized = [i for i, p in parts.items() if p.stat().st_size > chunk_size]
    if oversized:
        raise UploadConflict(f"分片 #{oversized[0]} 超过单片上限，请重传")
    received = sum(p.stat().st_size for p in parts.values())
    if received != size:
        raise UploadConflict(
            f"分片总长 {received} 与声明的大小 {size} 不一致，请重传缺失的分片"
        )

    digest = hashlib.sha256()
    tmp = directory / f"{upload_id}.bin.tmp"
    with tmp.open("wb") as out:
        for i in range(total):
            with parts[i].open("rb") as src:
                for block in iter(lambda: src.read(1024 * 1024), b""):
                    digest.update(block)
                    out.write(block)
    if tmp.stat().st_size != size:
        tmp.unlink(missing_ok=True)
        raise UploadConflict("聚合后的长度与声明的大小不一致，请重传")
    os.replace(tmp, target)

    for path in parts.values():
        path.unlink(missing_ok=True)

    sha = digest.hexdigest()
    meta["completed_at"] = time.time()
    meta["sha256"] = sha
    _save_meta(upload_id, meta)
    return {"upload_id": upload_id, "size": target.stat().st_size, "sha256": sha}


def read_completed_bytes(upload_id: str, user_id: int) -> tuple[bytes, str | None]:
    """取走已完成的原始字节（业务方解析前调用）。返回 (内容, 原始文件名)。

    通道不认识内容格式：导入包是 UTF-8 文本，附件可能是 PDF 或图片，
    所以这里只给字节，要不要解码由业务方决定。
    """
    meta = _load_meta(upload_id, user_id)
    if not meta.get("completed_at"):
        raise UploadConflict("上传还没完成")
    path = _dir(upload_id) / f"{upload_id}.bin"
    try:
        return path.read_bytes(), meta.get("filename")
    except OSError:
        raise UploadNotFound("上传文件已被取走或清理")


def read_completed(upload_id: str, user_id: int) -> tuple[str, str | None]:
    """文本形态的取走（聊天导入用）。返回 (内容, 原始文件名)。"""
    payload, filename = read_completed_bytes(upload_id, user_id)
    try:
        return payload.decode("utf-8"), filename
    except UnicodeDecodeError:
        # 不是 UTF-8 就说不清内容，不要用替换字符硬解析出一份坏对话
        raise UploadConflict("上传文件不是 UTF-8 文本")


def discard(upload_id: str) -> None:
    """删掉整个上传目录。调用方必须已经校验过归属（read_completed / delete 做过）。"""
    if not _ID_RE.match(upload_id or ""):
        return
    shutil.rmtree(UPLOAD_CHUNKS_DIR / upload_id, ignore_errors=True)


def delete(upload_id: str, user_id: int) -> None:
    """取消上传：先校验归属，再删目录。"""
    _load_meta(upload_id, user_id)
    discard(upload_id)


def cleanup_stale(now: float | None = None) -> int:
    """删掉超过 1 小时的目录，返回删了几个。

    未完成的用 created_at，已完成的用 completed_at——完成之后的重试窗口从完成那刻算，
    不该因为「上传开得早」提前作废。meta 读不出来（写一半）就看目录 mtime 兜底。
    """
    now = time.time() if now is None else now
    removed = 0
    try:
        entries = list(UPLOAD_CHUNKS_DIR.iterdir())
    except OSError:
        return 0
    for entry in entries:
        if not entry.is_dir():
            continue
        try:
            meta = json.loads((entry / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        ts = meta.get("completed_at") or meta.get("created_at")
        if ts is None:
            try:
                ts = entry.stat().st_mtime
            except OSError:
                continue
        try:
            age = now - float(ts)
        except (TypeError, ValueError):
            continue
        if age >= TTL_SECONDS:
            shutil.rmtree(entry, ignore_errors=True)
            removed += 1
    return removed
