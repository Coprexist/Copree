"""实时语音通道：浏览器一条 WebSocket，服务端代连厂商。

浏览器不接触厂商 Key，也不直连厂商域名——Key、地址、空闲回收全在服务端。
一连接对应一次通话；同一 AI 已有通话时先关旧的，连接不会叠着计费。
「能不能通话、用哪条配置」在 services/realtime/prepare.py，这里只做连接与转发。

关闭码约定（前端按它给提示，不解析 reason 文案）：

| 码 | 含义 |
|---|---|
| 4001 | 登录态无效 |
| 4003 | 实时语音未开启（部署方开关） |
| 4004 | 这个 AI 不存在 |
| 4005 | 没有可用的实时语音配置 |
| 4006 | 连不上厂商（地址/Key/网络） |

帧格式见 app/services/realtime/bridge.py 与 docs/dev/realtime_voice.md §12。
"""
from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.config import settings
from app.database import async_session
from app.services.realtime.bridge import BridgeProtocolError, VoiceBridge
from app.services.realtime.live_session import LiveRealtimeSession
from app.services.realtime.prepare import VoiceDenied, prepare_call
from app.services.realtime.registry import get_session_registry
from app.services.realtime.session import SessionConfig
from app.services.realtime.transport import WebsocketTransport
from app.utils.auth import decode_access_token

logger = logging.getLogger(__name__)

router = APIRouter()

CLOSE_UNAUTHORIZED = 4001
CLOSE_UPSTREAM = 4006


@router.websocket("/ws/voice/{agent_id}")
async def voice_channel(ws: WebSocket, agent_id: int, token: str = Query(...)):
    """一次通话：浏览器音频 ↔ 后端 ↔ 厂商实时语音。"""
    # 先 accept 再校验：否则浏览器只看到「连接在建立前关闭」，拿不到关闭码
    await ws.accept()

    payload_result = decode_access_token(token)
    if payload_result.is_err():
        await ws.close(code=CLOSE_UNAUTHORIZED, reason=payload_result.error)
        return
    caller_user_id = int(payload_result.ok.get("user_id", 0))
    if caller_user_id == 0:
        await ws.close(code=CLOSE_UNAUTHORIZED, reason="令牌数据不完整")
        return

    async with async_session() as db:
        try:
            call = await prepare_call(
                db, agent_id=agent_id, enabled=settings.realtime_voice_enabled
            )
        except VoiceDenied as denied:
            await ws.close(code=denied.code, reason=denied.reason)
            return

    session = LiveRealtimeSession(
        WebsocketTransport(call.endpoint.url, headers=call.endpoint.headers),
        call.endpoint.adapter,
        SessionConfig(
            model=call.endpoint.model,
            instructions=call.instructions,
            voice=call.endpoint.voice,
            credentials=call.credentials,
        ),
    )
    try:
        await session.connect()
    except Exception as exc:  # noqa: BLE001 —— 厂商侧失败原因太多，一律归为「连不上」
        logger.warning("AI %s 连接实时语音失败：%r", agent_id, exc)
        await ws.send_json({"type": "error", "detail": "连接语音服务失败，请稍后再试"})
        await ws.close(code=CLOSE_UPSTREAM, reason="连接语音服务失败")
        return

    registry = get_session_registry()
    await registry.open(agent_id, session)

    usage = {"seconds": 0.0}
    started_at = time.monotonic()

    async def send(frame: dict) -> None:
        if frame["type"] in ("usage", "closed"):
            usage["seconds"] = float(frame.get("seconds") or usage["seconds"])
        await ws.send_json(frame)

    bridge = VoiceBridge(session, send=send)

    async def pump_client() -> None:
        while True:
            raw = await ws.receive_text()
            registry.touch(agent_id)
            try:
                if not await bridge.forward_client(raw):
                    return
            except BridgeProtocolError as exc:
                await send({"type": "error", "detail": str(exc)})

    await send({"type": "ready"})
    client_task = asyncio.create_task(pump_client())
    server_task = asyncio.create_task(bridge.forward_server())
    try:
        done, pending = await asyncio.wait(
            {client_task, server_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if exc is not None and not isinstance(exc, WebSocketDisconnect):
                logger.info("AI %s 语音会话中断：%r", agent_id, exc)
    finally:
        for task in (client_task, server_task):
            task.cancel()
        await registry.close(agent_id)
        await session.close()
        # 结算时长取「服务端上报」与「本地实际挂着的秒数」的较大者：
        # 断线时最终用量事件常常还没到，只信上报会把这通电话记成 0 秒。
        elapsed = max(time.monotonic() - started_at, usage["seconds"])
        await _settle_call(call, caller_user_id, elapsed)
        logger.info("AI %s 语音会话结束，时长 %.1f 秒（%s）", agent_id, elapsed, call.billing_source)
        try:
            await ws.close()
        except Exception:  # noqa: BLE001 —— 对端可能已经先关，收尾失败不算异常
            pass


async def _settle_call(call, caller_user_id: int, seconds: float) -> None:
    """按秒记账。失败只记日志：一通电话已经打完了，不能因为没有账本而让对端收到错误。"""
    from app.services.infrastructure.quota_service import charge_voice_seconds

    try:
        async with async_session() as db:
            billed, charged = await charge_voice_seconds(
                db,
                user_id=caller_user_id,
                seconds=seconds,
                source=call.billing_source,
                agent_id=call.agent_id,
                model=call.model,
                profile_id=call.profile_id,
            )
            await db.commit()
        logger.info(
            "AI %s 通话结算：%.1f 秒，扣除 %.2f credit（费率 %.2f/分钟）",
            call.agent_id, billed, charged, call.rate_per_minute,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("AI %s 通话结算失败（不影响通话结束）：%r", call.agent_id, exc)


__all__ = ["router"]
