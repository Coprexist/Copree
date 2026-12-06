"""AI 头像的落盘实现 —— 上传之后的副作用只写一处。

改 AI 头像现在有两个入口：网页端（routers/agents.py）与外驻运行时（协议侧
PUT /agent-endpoint/profile/avatar）。两条入口各写一遍「清理旧文件、生成缩略图、
入队联邦同步」，迟早有一处漏掉：旧文件越堆越多，或远程一直看到上一张头像。

这里只回答一件事：给一段**已经校验过**的图片字节，把它变成这个 AI 的头像。
类型白名单与真伪判定不在这里 —— 它们属于「收下这段字节之前」的事，见
app.utils.avatar_upload（与用户头像、群头像共用同一份校验，SVG 不在白名单里）。
"""
from __future__ import annotations

import logging
import os
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.agent import Agent

logger = logging.getLogger(__name__)

# 落盘扩展名按字节选，不信客户端声明的类型：compress_avatar 会原样放行 GIF
# （保动画），其余重编码成 PNG / JPEG，三者靠魔数就能分开。
_MAGIC_EXT = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"\xff\xd8\xff", "jpg"),
)


def _ext_of(content: bytes) -> str:
    """按文件头判扩展名。认不出就当 png —— 能走到这里的字节一定解出过图。"""
    for magic, ext in _MAGIC_EXT:
        if content.startswith(magic):
            return ext
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    return "png"


def _remove_old(directory: str, avatar_url: str | None) -> None:
    """删掉这个 AI 的上一张头像（原图 + 缩略图）。

    删不掉不算错：网页端与外驻可能同时换头像，另一边刚删过同名文件是正常竞争。
    """
    if not avatar_url:
        return
    old_name = avatar_url.rsplit("/", 1)[-1]
    for fname in (old_name, f"thumb_{old_name}"):
        try:
            path = os.path.join(directory, fname)
            if os.path.isfile(path):
                os.remove(path)
        except OSError as exc:
            logger.warning("旧头像删除失败 %s: %s", fname, exc)


async def save_agent_avatar(db: AsyncSession, agent: Agent, content: bytes) -> str:
    """把这段图片字节落成 agent 的头像，返回新的 avatar_url。

    文件名用一次性的 uuid 而不是固定名：头像 URL 会被群聊、私信、联邦快照各处缓存，
    固定名会让「换头像」在别人那里看起来没发生过。
    """
    from app.utils.image_compress import compress_avatar, make_avatar_thumbnail

    content = compress_avatar(content)
    ext = _ext_of(content)

    upload_dir = settings.avatars_dir
    os.makedirs(upload_dir, exist_ok=True)
    _remove_old(upload_dir, agent.avatar_url)

    filename = f"agent_{agent.id}_{uuid.uuid4().hex[:8]}.{ext}"
    with open(os.path.join(upload_dir, filename), "wb") as f:
        f.write(content)

    thumb = make_avatar_thumbnail(content)
    with open(os.path.join(upload_dir, f"thumb_{filename}"), "wb") as f:
        f.write(thumb)

    avatar_url = f"/api/fs/download-avatar/{filename}"
    agent.avatar_url = avatar_url
    await db.flush()

    # 联邦同步失败不该让这次上传白做：头像本地已经生效，队列下一轮会再补
    try:
        from app.services.federation.federation_service import enqueue_profile_update
        await enqueue_profile_update(db, "agent", agent.id, "avatar_url", avatar_url)
    except Exception as exc:
        logger.warning("头像联邦同步入队失败 agent=%s: %s", agent.id, exc)

    return avatar_url
