"""send_voice 工具 —— AI 用语音说一段话（独立一条语音消息，不是塞进正文）

为什么是"独立一条"：QQ 里语音消息（msg_type=7）本身就是独立一条，塞在正文里没有
这个形态；站内也按一条带音频附件的消息渲染，点开就播。

为什么不在工具里转 silk：QQ 实测 mp3 直发能播（2026-11-14），转码只在某些端才需要，
那是通道的事（qq-channel 自己会降级），平台只负责给出 mp3。

说明里为什么要点明「它会作为你自己的语音消息进历史」：语音进历史后也是一段**文本**
（旧账本写作「[语音] 文稿」一行，新账本是「- 语音 4"：文稿」一个段），跟一条普通发言
长得差不多。不先说明，AI 会当它只是"说给对方听、不留痕"，于是用文字把同样的话再发一遍；
下一轮又可能把那条当成别人说的（2026-12-01 反馈）。说话人由渲染契约定，写作「你（名字）」。

只有在"配了语音 API 且检测通过"时这个工具才会出现在工具表里（见
response_worker 里的门控）；没配的 AI 根本不知道有这功能。
"""
import logging
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.tools.base import ToolPlugin, ToolRegistry
from app.utils.text import sent_history_hint

logger = logging.getLogger(__name__)

MAX_TEXT = 1200          # 一段话的上限：再长就该分几条说，转一篇长文成语音没人听


class SendVoice(ToolPlugin):
    name = "send_voice"
    description = (
        "用语音说一段话（发一条独立的语音消息，正文另发）。"
        "想比打字更亲近、对方在忙不方便看字、或者这句话本身就该带声音时用它。"
        "text 是要说的内容（口语，别写成文章）；style 是怎么说，例如"
        "「轻快、好奇，尾音带一点笑」——支持它的供应商会照着念，不支持的会被忽略。"
        "不给 goal 参数，发给当前会话即可。"
        + sent_history_hint("语音消息")
    )
    segment = "chat_social"
    parameters = {
        "text": {"type": "string", "description": "要念出来的话（口语化，一到三句最好）"},
        "style": {
            "type": "string", "nullable": True,
            "description": "语气描述：情绪、重音、像在做什么。留空 = 供应商默认",
        },
        "group_id": {"type": "integer", "nullable": True, "description": "目标群聊 ID（群聊时填写）"},
        "target_user_id": {"type": "integer", "nullable": True, "description": "目标用户 ID（私信时填写）"},
    }
    required = ["text"]
    states = ["active"]
    admin_description = "用语音说一段话。AI 想让对方听见自己的声音时调用。"
    trigger_condition = "AI 想用语音而非文字表达时"

    # TTS 在免费档上经常要一两分钟：到点不判失败，交给后台继续合成（见 base.py 的交接）。
    background = True
    timeout_seconds = 60
    # 完成后不额外叫醒自己：结果会作为一条 notice 排进上下文，它下次说话自然看到。
    # 发消息不需要为「确认发没发」白烧一轮（见 docs/dev/outbound.md §十）。

    async def execute(self, db: AsyncSession, agent_id: int, group_id: int | None,
                      arguments: dict, context: dict) -> dict:
        """转后台之后本轮的 db 已经交还，所以整段工作必须跑在自己的 session 上"""
        from app.database import async_session

        async with async_session() as own_db:
            return await self._send(own_db, agent_id, group_id, arguments, context)

    async def _send(self, db: AsyncSession, agent_id: int, group_id: int | None,
                    arguments: dict, context: dict) -> dict:
        from app.chat.dm import get_or_create_dm_session
        from app.chat.gm import ai_sender_id
        from app.services.agent.voice_config import voice_of
        from app.services.agent.voice_speed import platform_name, resolve_voice_speed
        from app.services.agent.voice_tts import VoiceSynthError, synthesize
        from app.services.content.file_service import ai_stored_path, upload_file
        from app.tools.chat_social.targets import resolve_target
        from app.utils.pure.voice_speed import validate_speed

        text = str(arguments.get("text") or "").strip()
        style = str(arguments.get("style") or "").strip()

        if not text:
            return {"error": True, "message": "要念的内容（text）是空的"}
        if len(text) > MAX_TEXT:
            return {
                "error": True,
                "message": f"这段话有 {len(text)} 字，太长了（上限 {MAX_TEXT}）。"
                           f"挑最要紧的一两句说，剩下的用文字，或者分几条发。",
            }
        target_group, target_user, target_error = resolve_target(arguments, group_id)
        if target_error:
            return {"error": True, "message": target_error}

        # 行 + 生效配置一次取齐：选了配置档就用档里的，否则用这行手填的（与门控同一处）
        cfg, eff = await voice_of(db, agent_id)
        if cfg is None or eff is None or not eff.base_url or not eff.voice_id:
            return {"error": True, "message": "这个 AI 还没配语音，先用文字说"}
        if not cfg.probe_ok:
            # 要说清「失败 + 可能原因 + 下一步」。以前这里丢的是「未检测」这种状态词，
            # 用户拿不到任何可操作的信号（2026-11-28 反馈）。
            if cfg.probed_at is None:
                detail = "这套语音配置还没检测过"
            else:
                detail = cfg.probe_message or "上次检测没有通过"
            return {
                "error": True,
                "message": (
                    f"语音发送失败：{detail}。"
                    "常见原因是 API Key 无效或填错了字段、服务地址访问不了、音色不属于这个账号；"
                    "到这个 AI 的语音面板点「测试」能看到具体报错。这条先用文字说。"
                ),
            }

        # speed 的范围与工具 schema 共用同一份规格；不支持 speed 的平台收到该参数时报错。
        platform = platform_name(eff.provider, eff.protocol)
        speed_spec = resolve_voice_speed(eff.provider, eff.protocol, model=eff.model or "")
        speed, speed_error = validate_speed(arguments.get("speed"), speed_spec, platform)
        if speed_error:
            return {"error": True, "message": speed_error}

        # ── 合成 ──
        # 合成是几十秒到一两分钟的 HTTP 调用，**不能占着事务**：一边白白握着连接，
        # 一边可能撞上 idle_in_transaction 超时；更隐蔽的是 PostgreSQL 的 now() 是事务
        # 开始时间，事务一开就是几十秒，插入时拿到的还是旧时刻（消息时间戳因此错位，
        # 见 chat/gm.py 里 created_at 的说明）。
        # 先把要用的配置取成普通值，再结束事务去合成。
        provider = eff.provider
        protocol = eff.protocol
        base_url = eff.base_url
        credentials = dict(eff.credentials)
        voice_id = eff.voice_id
        model = eff.model or ""
        await db.commit()
        try:
            audio = await synthesize(
                provider=provider, protocol=protocol, base_url=base_url,
                credentials=credentials, voice_id=voice_id, text=text,
                style=style, model=model, speed=speed,
            )
        except VoiceSynthError as e:
            logger.warning(f"send_voice 合成失败（agent={agent_id}, kind={e.kind}）: {e.message}")
            return {
                "error": True,
                "message": f"这次没能合成语音（{e.kind}）：{e.message}。"
                           f"先把话说成文字，别让对话停在这里。",
            }

        # ── 落成站内附件（与 send_file 同一条路：零拷贝引用，前端按 path 渲染）──
        filename = f"voice_{datetime.now().strftime('%Y%m%d%H%M%S')}_{agent_id}.mp3"
        try:
            meta = await upload_file(
                # 语音是 AI 自己产生的文件，落在它自己的空间里（agents/{id}/voice），
                # 不混进用户的 attachments——AI 的账不记在主人头上（§5.5）
                db, path=ai_stored_path(int(agent_id), "voice"),
                filename=filename, content=audio,
                mime_type="audio/mpeg", owner_type="ai", owner_id=int(agent_id),
            )
        except Exception as e:
            logger.error(f"send_voice 存附件失败: {e}", exc_info=True)
            return {"error": True, "message": f"语音生成了但没能存下来：{e}"}

        # transcript：这段语音念的就是 text，文稿是现成的，直接跟着附件走——
        # 没有它，AI 回看历史只看到 voice_xxx.mp3 这种文件名，连自己说过什么都不知道；
        # 人的语音没有这段，要靠 ASR 之后补同一个字段（见 docs/dev/TODO.md「语音」）。
        # 文稿写回文件本身（唯一来源）：消息快照只留 file_id，渲染时按 id 取，
        # 所以转发、ASR 补写都不会出现"同一份音频 N 份文稿"的问题。
        from app.services.content.file_service import set_transcript

        await set_transcript(db, meta.id, text)
        from app.services.content.file_service import attachment_snapshot

        attachments = [attachment_snapshot(
            meta,
            name=filename,
            # 时长是不可变属性（文件内容定了就不会变），随快照走一份：会话列表预览要写
            # 「[语音 0'42"]」，为它每条会话再查一次库不值。源头仍在 file_metadata.duration_ms
            duration_ms=meta.duration_ms,
        )]

        # ── 发出去 ──
        # 只构造一条 SendRequest：地址、身份、内容、附件。发到哪、以谁的名义发、时间怎么取、
        # 广播给谁，全是受理层（intake）与投递层（deliver）的事——工具不再碰库、不再拼
        # 消息字典、不再自己广播（docs/dev/outbound.md §三）。
        from app.chat.send import Actor, Address, IntakeRejected, SendRequest, accept, deliver

        agent_name = context.get("agent_name", f"AI:{agent_id}")
        if target_user is not None:
            # 地址是会话 id，而会话要先存在：建会话属于「地址解析」，不是发送
            session = await get_or_create_dm_session(
                db, current_user_id=await ai_sender_id(db, int(agent_id)),
                target_user_id=int(target_user),
            )
            if session is None:
                return {"error": True, "message": "无法创建 DM 会话"}
            address = Address.dm(session["session_id"])
        else:
            address = Address.group(int(target_group))

        try:
            envelope = await accept(db, SendRequest(
                address=address,
                sender=Actor.ai(int(agent_id)),
                origin=self.outbound_origin(context, self.name),
                # 语音的正文是空的，靠附件说话（私信侧的落库原语要求正文非空，沿用原来的一个空格）
                content=" " if target_user is not None else "",
                attachments=tuple(attachments),
                kind="voice",
                sender_name=agent_name,
            ))
        except IntakeRejected as e:
            return {"error": True, "message": f"语音发不出去：{e.message}"}

        try:
            await deliver(db, [envelope], manager=context.get("manager"))
        except Exception as e:
            logger.error(f"send_voice 投递失败: {e}", exc_info=True)
            return {"error": True, "message": f"语音发不出去：{e}"}

        return {"success": True, "message": "语音发出去了", "attachments": attachments}


ToolRegistry.register(SendVoice)
