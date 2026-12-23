"""
send_file 工具 — AI 把文件作为附件发出去

两条入参，两条语义：
- file_ids：上下文里看到的附件〔file_id=N〕，看得见就能发（零拷贝引用，不必先收进自己的空间）；
- file_path / file_paths：自己文件空间里已登记的文件路径；只写入磁盘不会生成登记记录。

转发是有持久副作用的动作：消息发出去就撤不回，而"发的是哪一个文件"只在这句
工具结果里出现过。所以它声明 persistent_effect，并用 __note 把去向写进账本的那条总账
（[本轮工具] send_file(转发了 file 613 到私信 1_120)）——下一个自己才答得上来。
"""
import logging
import os

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.inbound.event import InboundEvent
from app.tools.base import ToolPlugin, ToolRegistry
from app.utils.text import COLOR_SYNTAX_HINT, sent_history_hint

logger = logging.getLogger(__name__)


def _as_list(value) -> list:
    """入参归一成列表：可空、单值、数组三种写法都收。"""
    if value is None:
        return []
    if isinstance(value, list):
        return [v for v in value if v is not None and v != ""]
    return [value]


async def _collect_attachments(db: AsyncSession, agent_id: int, *,
                               paths: list, file_ids: list) -> tuple[list[dict], list[str]]:
    """把路径与 file_id 收成同一份附件快照（按 file_id 去重），返回 (attachments, problems)。

    两条入参的校验不同：
    - file_path(s)：自己文件空间里已登记的路径；磁盘存在但没有登记记录与路径不存在分开报告；
    - file_ids：看得见就能发。消息附件本来就是按 file_id 共用同一份字节，转发不需要先把
      它收进自己的空间——收进来反而丢掉来源（副本的 owner 变成自己，追不到原件是谁发的）。
    """
    from app.services.content.file_service import (
        ai_file, ai_stored_path, attachment_snapshot, check_file_access, disk_path,
    )

    attachments: list[dict] = []
    problems: list[str] = []
    seen: set[int] = set()

    for raw in paths:
        path = str(raw).strip()
        if not path:
            continue
        try:
            meta = await ai_file(db, agent_id, path)
        except ValueError:
            problems.append(f"{path} 路径不合法：只能发送你自己文件空间内的文件")
            continue
        if meta is None:
            # 区分「磁盘上有文件但没有登记行」与「路径不在文件空间里」。
            # 只写入磁盘不会生成登记记录，这里不自动登记。
            try:
                disk_exists = os.path.isfile(disk_path(ai_stored_path(agent_id, path)))
            except ValueError:
                disk_exists = False
            if disk_exists:
                logger.info("send_file 拒绝未登记路径: agent=%s path=%s", agent_id, path)
                problems.append(
                    f"{path} 在磁盘上存在，但没有登记到你的文件空间。"
                    "send_file 只发送已登记的文件；直接写入磁盘不会生成登记记录"
                )
            else:
                problems.append(f"{path} 不在你的文件空间里")
            continue
        if int(meta.id) in seen:
            continue
        seen.add(int(meta.id))
        attachments.append(attachment_snapshot(meta))

    for raw in file_ids:
        try:
            file_id = int(raw)
        except (TypeError, ValueError):
            problems.append(f"{raw!r} 不是合法的 file_id")
            continue
        if file_id in seen:
            continue
        src = await check_file_access(db, file_id, "ai", agent_id, "read")
        if src is None:
            problems.append(f"file_id={file_id} 不在你看得到的消息里")
            continue
        seen.add(file_id)
        attachments.append(attachment_snapshot(src))

    return attachments, problems


class SendFile(ToolPlugin):
    name = "send_file"
    description = (
        "把一个或多个文件作为附件发送到群聊或私信。"
        "**转发别人发来的文件、或转发上下文里出现过的图，用 file_ids**：附件段后面写着 "
        "〔file_id=N〕，填那个 N 即可，不需要先用 file_fetch 收进自己的文件空间。"
        "发自己文件空间里的文件用 file_path / file_paths；文件须已登记到你的文件空间，"
        "只写入磁盘不会生成登记记录。"
        "群聊用 group_id，私信用 target_user_id（二选一）。"
        "可选附带文字说明 content（支持 Markdown 和彩色文字）。"
        + sent_history_hint("文件消息")
    )
    segment = "chat_social"
    # 消息发出去就撤不回，而"发的是哪一个文件"只在这句结果里出现过：这条调用要进账本。
    persistent_effect = True
    parameters = {
        "file_ids": {
            "type": "array", "items": {"type": "integer"}, "nullable": True,
            "description": "要发送的附件 id，就是附件段后面的 〔file_id=N〕，可一次给多个。"
                           "跨群、跨私信都认，且不要求先把文件收进自己的空间。",
        },
        "file_path": {
            "type": "string", "nullable": True,
            "description": "自己文件空间里的单个文件路径（如 workspace/report.md）。文件须已登记到你的文件空间；"
                           "只写入磁盘的文件不会登记。与 file_paths / file_ids 三选一。",
        },
        "file_paths": {"type": "array", "items": {"type": "string"}, "nullable": True, "description": "自己文件空间里的多个文件路径。与 file_path / file_ids 三选一。"},
        "group_id": {"type": "integer", "nullable": True, "description": "目标群聊 ID（群聊时填写）"},
        "target_user_id": {"type": "integer", "nullable": True, "description": "目标用户 ID（私信时填写）"},
        "content": {"type": "string", "nullable": True, "description": f"附带的文字说明（可选，支持 Markdown 和彩色文字）。{COLOR_SYNTAX_HINT}"},
    }
    required = []
    states = ["active"]
    admin_description = "在群聊或私信中发送文件。AI 分享工作成果、资料或图片时调用；可以直接引用上下文里的附件，不必先收进自己的空间。"
    trigger_condition = "AI 需要分享文件到群聊时"

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        from app.chat.dm import get_or_create_dm_session
        from app.models.agent import Agent as AgentModel

        arguments = arguments or {}
        paths = _as_list(arguments.get("file_paths") or arguments.get("file_path"))
        file_ids = _as_list(arguments.get("file_ids"))
        target_group = arguments.get("group_id", group_id)
        target_user = arguments.get("target_user_id")
        caption = (arguments.get("content") or "").strip()

        if not paths and not file_ids:
            return {"error": True, "message": (
                "请给出要发送的文件：转发别人发来的文件用 file_ids（填附件段后面的 〔file_id=N〕），"
                "发自己文件空间里的文件用 file_path 或 file_paths。"
            )}

        # ── 校验：group_id 和 target_user_id 二选一 ──
        if target_group is not None and target_user is not None:
            return {"error": True, "message": "不能同时指定 group_id 和 target_user_id，请二选一"}
        if target_group is None and target_user is None and group_id is None:
            return {"error": True, "message": "请指定 group_id（群聊）或 target_user_id（私信）"}
        if target_group is None:
            target_group = group_id

        attachments, problems = await _collect_attachments(
            db, int(agent_id), paths=paths, file_ids=file_ids)
        if problems:
            return {"error": True, "message": "；".join(problems) + "。"}
        if not attachments:
            return {"error": True, "message": "没有可发送的文件"}

        # ── AI 统一用户 ID：建私信会话要用（头像与显示名由受理层认定，这里不再取） ──
        agent_name = context.get("agent_name", f"AI:{agent_id}")
        agent_user_id = None
        try:
            a_obj = await db.get(AgentModel, int(agent_id))
            if a_obj:
                agent_user_id = a_obj.user_id
        except Exception:
            pass

        if agent_user_id is None and target_user is not None:
            return {"error": True, "message": "AI 尚未初始化统一用户 ID"}

        manager = context.get("manager")

        # 出站能力：这个群接的通道带不了附件时（QQ 官方机器人接口没有这个出口），
        # 文件只留在站内、群里的人收不到——必须如实回给 AI，否则它以为发出去了
        channel_note = ""
        if target_user is None:
            try:
                from app.services.plugin.channel import files_supported
                if not await files_supported(db, target_group):
                    channel_note = (
                        "；但本群接的外部通道带不了附件：文件只在站内可见，QQ 那边收不到"
                        "（要传内容请把正文写成文字，或给出能打开的链接）"
                    )
            except Exception as e:  # noqa: BLE001 —— 能力查询失败不该拦住发文件
                logger.warning(f"send_file 通道能力查询失败（按能带附件处理）: {e}")

        # ── 发出去 ──
        # 只构造请求；落库、取时间、广播都在受理/投递两层（docs/dev/outbound.md）
        from app.chat.send import Actor, Address, IntakeRejected, SendRequest, accept, deliver

        if target_user is not None:
            # 地址是会话 id，而会话得先存在：建会话属于「地址解析」，不是发送
            session = await get_or_create_dm_session(
                db, current_user_id=agent_user_id, target_user_id=target_user,
            )
            if session is None:
                return {"error": True, "message": "无法创建 DM 会话"}
            address = Address.dm(session["session_id"])
            where = f"私信 {session['session_id']}"
            # 私信侧的落库原语要求正文非空，纯附件用一个空格占位（沿用原来的形状）
            content = caption if caption else " "
        else:
            address = Address.group(int(target_group))
            where = f"群 {target_group}"
            content = caption

        try:
            envelope = await accept(db, SendRequest(
                address=address,
                sender=Actor.ai(int(agent_id)),
                origin=self.outbound_origin(context, self.name),
                content=content,
                attachments=tuple(attachments),
                kind="file",
                sender_name=agent_name,
            ))
        except IntakeRejected as e:
            return {"error": True, "message": e.message}

        try:
            delivered = await deliver(db, [envelope], manager=manager)
        except Exception as e:
            logger.error(f"send_file 投递失败: {e}", exc_info=True)
            return {"error": True, "message": f"发送失败: {str(e)}"}

        sent_ids = "、".join(str(a["file_id"]) for a in attachments)
        note = f"转发了 file {sent_ids} 到{where}"

        # ── 来源帧回执：图被转走了，让它原来所在的帧知道（不唤醒，写账本） ──
        try:
            from app.services.content.forward_receipt import notify_forward_source
            await notify_forward_source(
                db,
                file_ids=[int(a["file_id"]) for a in attachments],
                from_agent_id=int(agent_id),
                current_session_id=context.get("session_id"),
                target_label=where,
            )
        except Exception as e:  # noqa: BLE001 —— 回执失败不该让发送看起来失败
            logger.warning(f"send_file 转发回执失败（不影响发送）: {e}")

        if target_user is not None:
            return {
                "success": True,
                "message": f"发送了 {len(attachments)} 个文件到私信",
                "attachments": attachments,
                "__note": note,
            }

        # 群聊：推入消息队列触发其他 AI 接话。
        # 入站的 wake_group_ai 只认人类消息，AI 之间靠这条链续——它不属于投递，
        # 排在投递之后（口径见 docs/dev/outbound.md §6.4）
        from app.ai.response_worker import message_queue
        import asyncio
        next_depth = context.get("chain_depth", 0) + 1
        try:
            message_queue.put_nowait(InboundEvent.message(
                group_id=int(target_group),
                message_id=delivered[0].message_id,
                content=caption,
                sender_type="ai",
                sender_id=envelope.sender_id,
                sender_name=agent_name,
                chain_depth=next_depth,
                attachments=delivered[0].payload.get("attachments"),
            ))
        except asyncio.QueueFull:
            pass

        return {
            "success": True,
            "message": f"发送了 {len(attachments)} 个文件到群聊{channel_note}",
            "attachments": attachments,
            "__note": note,
        }


ToolRegistry.register(SendFile)
