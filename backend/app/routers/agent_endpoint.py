"""外部 AI 接入点 —— AI 的工具面（MCP）与授权管理。

- `POST /agent-endpoint/mcp`                  MCP 端点（Bearer 令牌 + JSON-RPC over HTTP）
- `POST /agent-endpoint/activity`             活动状态回传（思考中 / 输入中 / 轮结束）
- `GET  /agent-endpoint/profile`              这个外驻在跑谁（AI 基础资料 + 所在群）
- `GET  /agents/{agent_id}/endpoints`         列出这个 AI 的接入点
- `POST /agents/{agent_id}/endpoints`         新建接入点（明文令牌只返回这一次）
- `PATCH /agents/{agent_id}/endpoints/{id}`   修改名称、作用群与工具范围
- `DELETE /agents/{agent_id}/endpoints/{id}`  撤销

为什么是 MCP 而不是自定一套 RPC：工具声明（name / description / inputSchema）与调用
（tools/call + content 数组）已经有公开形状，自创只会逼每个客户端重写一遍适配器。
见 docs/spec/presence-runtime.md 的 E1–E3 与 docs/dev/agent_endpoint.md §9。

**不做 GET 流**：本端点在 2025-11-25 形状下是纯请求/响应；服务端主动投递走响铃
（另一条连接，见设计文档 §3）。客户端库里那个可选的 GET SSE 流不实现，客户端会发现
405 并退回请求/响应——这是规范允许的。
"""
from __future__ import annotations

import logging

from fastapi import (
    APIRouter, Depends, Header, HTTPException, Query, Request, Response, WebSocket,
    WebSocketDisconnect, status,
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db, work_session
from app.models.agent import Agent
from app.models.group import Group, GroupMember
from app.routers import agent_endpoint_auth as endpoint_auth
from app.routers.deps import require_agent_access
from app.services.agent_endpoint import activity as endpoint_activity
from app.services.agent_endpoint import mcp as mcp_codec
from app.services.agent_endpoint import profile as profile_service
from app.services.agent_endpoint import service as endpoint_service
from app.services.agent_endpoint.connections import endpoint_connections
from app.utils.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["外部 AI 接入点"])

_TOOL_SCOPES = ("all", "minimal", "none")


def _normalize_endpoint_name(value: str) -> str:
    """外驻名称去除首尾空白后不能为空；创建与修改共用同一口径。"""
    name = value.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="外驻名称不能为空。",
        )
    return name


def _require_tool_scope(value: str) -> str:
    """工具范围只接受 all、minimal、none；创建与修改共用同一口径。"""
    if value not in _TOOL_SCOPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"tool_scope 取值只能是：{'、'.join(_TOOL_SCOPES)}。",
        )
    return value


async def _require_scope_group(db: AsyncSession, agent: Agent, group_id: int) -> None:
    """作用群必须是这个 AI 已加入的群。

    判定与 `endpoint_service.scope_groups` 同一口径：群成员表里 AI 用虚拟账号
    （users.id）表示，不是 agents.id。创建与修改共用这一处。
    """
    group = await db.get(Group, group_id)
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="指定的作用群不存在。")
    member = await db.execute(
        select(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.member_type == "ai",
            GroupMember.member_id == agent.user_id,
        )
    )
    if member.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="这个 AI 不是该群成员。请先将它加入该群，再绑定为作用群。",
        )


class EndpointCreate(BaseModel):
    """新建接入点的请求体。"""

    name: str = Field(..., min_length=1, max_length=60,
                     description="用户给这个运行时起的名字")
    scope_group_id: int | None = Field(
        default=None,
        description="作用群；不填 = 没有群上下文，只能调用不依赖群的工具",
    )
    tool_scope: str = Field(default="all", description="工具集范围：all|minimal|none")


class EndpointUpdate(BaseModel):
    """修改外驻配置的请求体。

    只列可以改的三项：名称、作用群与工具范围。令牌、协议族与创建时间不随修改变化。
    用 `exclude_unset` 区分「不修改」与「清空作用群」：传 null 才是取消绑定。
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(
        default=None, min_length=1, max_length=60,
        description="外驻名称；去除首尾空白后不能为空",
    )
    scope_group_id: int | None = Field(
        default=None,
        description="作用群；null = 取消绑定",
    )
    tool_scope: str | None = Field(
        default=None,
        description="工具集范围：all|minimal|none",
    )


class ActivityReport(BaseModel):
    """外驻上报一条活动状态。

    `frame_ref` 直接取事件里的 `frame.ref`——运行时手里本来就有它，不必再拆一次
    `type` 与 `group_id`，两处各拆一次迟早有一处拆错。
    """

    frame_ref: str = Field(
        ..., description="事件所在会话，取事件里的 frame.ref，如 group:91 / dm:1_253",
    )
    state: str = Field(
        ..., description="thinking（开始处理）| typing（正在发消息）| idle（这一轮结束）",
    )
    reason: str | None = Field(
        default=None,
        description="仅 state=idle 时有意义：completed（默认）| aborted | failed",
    )


class ProfileUpdate(BaseModel):
    """改这只 AI 的展示字段。只列能改的四个：多一个字段就多一条要论证的路径。

    `extra="forbid"`：多送一个字段（比如 `avatar_url`）要当场 422，而不是被静默丢掉 ——
    客户端以为改了、平台什么都没做，是最难查的一种。
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(
        default=None, min_length=1, max_length=50,
        description="AI 名称；会同时更新它在 users 表里的身份名（两处必须一致）",
    )
    status_text: str | None = Field(
        default=None, max_length=100,
        description="自定义状态（如「整理记忆」）；空字符串 = 清除",
    )
    status_color: str | None = Field(
        default=None, max_length=20, description="状态文字颜色，#rrggbb")
    bio: str | None = Field(
        default=None, max_length=500, description="简介")


class AvatarClaim(BaseModel):
    """认领一份已经传好的字节当头像 —— 字节由分片通道上传，这里只给凭据。"""

    upload_id: str = Field(
        ..., min_length=32, max_length=64,
        description="分片通道（POST /agent-endpoint/uploads）返回的 upload_id",
    )


# 认证部件（令牌 → HTTP 主体）在 agent_endpoint_auth：分片上传与资料读写也用它


@router.post("/agent-endpoint/connect-token")
async def connect_token(
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """换一张一次性票据，用来建立响铃长连接。

    两种调用者，同一个入口：
    - **外驻运行时**带外驻令牌（与 MCP 同一把）→ 票只听这一个外驻。运行时不需要用户登录态。
    - **浏览器 / 自己进程**带登录态 → 票听你名下全部生效外驻，一条连接接多个 AI。

    **出站式**：运行时主动连我们，所以给的是一条随时会变的 URL——用户不需要知道固定域名
    或端口（Slack `apps.connections.open` 是同一个形状）。票据 5 分钟有效、用一次作废，
    长期令牌不会出现在连接 URL 里。
    """
    endpoint = await endpoint_service.authenticate(db, endpoint_auth.bearer_token(authorization))
    if endpoint is not None:
        owner_id = (await db.execute(
            select(Agent.owner_id).where(Agent.id == endpoint.agent_id)
        )).scalar_one_or_none()
        ticket, ttl = await endpoint_service.issue_connect_ticket(
            db, owner_id or 0, endpoint=endpoint,
        )
    else:
        user = await endpoint_auth.user_from_bearer(db, authorization)
        ticket, ttl = await endpoint_service.issue_connect_ticket(db, user["user_id"])
    base = settings.public_base_url.rstrip("/") or str(request.base_url).rstrip("/")
    scheme = "wss" if base.startswith("https://") else "ws"
    host = base.split("://", 1)[-1]
    return {
        "url": f"{scheme}://{host}/agent-endpoint/ws?ticket={ticket}",
        "expires_in": ttl,
    }


@router.websocket("/agent-endpoint/ws")
async def ring_websocket(ws: WebSocket):
    """响铃长连接：运行时连上来，平台在有新事件时推一帧（不带内容）。

    票据只在这里用一次。订阅范围由票决定：运行时令牌签的票只听自己那一个外驻，
    登录态签的票听名下全部。帧里带 endpoint_id 由运行时分流。
    连接断了就是不在——内容留在库里，它下次连上按自己的游标补（响铃不重投，规范 D3 / §3.2）。
    """
    async with work_session() as db:
        ticket = await endpoint_service.consume_connect_ticket(
            db, ws.query_params.get("ticket"))
        if ticket is None:
            await ws.close(code=4401)          # 票据无效 / 过期 / 已用过
            return
        endpoints = await endpoint_service.active_for_ticket(db, ticket)

    await ws.accept()
    for endpoint in endpoints:
        await endpoint_connections.add(endpoint.id, ws)
    try:
        while True:
            await ws.receive_text()            # 只用来发现断开；内容一律丢
    except WebSocketDisconnect:
        pass
    finally:
        for endpoint in endpoints:
            await endpoint_connections.remove(endpoint.id, ws)


@router.post("/agent-endpoint/mcp")
async def mcp_endpoint(
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """MCP 工具面。一个端点同时承担 initialize / tools/list / tools/call。"""
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)

    try:
        body = await request.json()
    except Exception:
        return JSONResponse(mcp_codec.error(
            None, mcp_codec.PARSE_ERROR, "请求体不是合法的 JSON 对象。"))

    req, parse_error = mcp_codec.parse_request(body)
    if parse_error is not None:
        return JSONResponse(parse_error)

    request_id = req.get("id")
    method = req["method"]

    if method == "initialize":
        params = req.get("params")
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        await endpoint_service.touch(db, endpoint)
        return JSONResponse(mcp_codec.result(request_id, mcp_codec.initialize_result(
            requested_version=requested,
            server_name="copree-agent-endpoint",
            server_version=settings.app_version,
        )))

    if method == "notifications/initialized":
        return Response(status_code=status.HTTP_202_ACCEPTED)

    # 其他通知（progress、cancelled 等）一律收下不回：JSON-RPC 规范要求通知不回响应
    if mcp_codec.is_notification(req):
        return Response(status_code=status.HTTP_202_ACCEPTED)

    if method == "ping":
        return JSONResponse(mcp_codec.result(request_id, {}))

    if method == "tools/list":
        specs = await endpoint_service.allowed_specs(db, endpoint)
        await endpoint_service.touch(db, endpoint)
        return JSONResponse(mcp_codec.result(request_id, mcp_codec.tools_list_result(specs)))

    if method == "tools/call":
        tool_name, arguments, call_error = mcp_codec.call_arguments(req.get("params"))
        if call_error is not None:
            # 错误由工具名/参数校验产生，还没有 request id：补上本条的，客户端才能配对
            call_error["id"] = request_id
            return JSONResponse(call_error)
        try:
            if tool_name == mcp_codec.FETCH_EVENTS_TOOL["name"]:
                # 取事件是协议工具：它不经过平台工具准入（否则"睡着了就收不到叫醒"）
                payload = await endpoint_service.fetch_events(db, endpoint, arguments)
            else:
                payload = await endpoint_service.execute_tool(db, endpoint, tool_name, arguments)
            await db.commit()
        except Exception:
            await db.rollback()
            logger.exception(
                "接入点工具调用失败 endpoint=%s tool=%s", endpoint.id, tool_name)
            return JSONResponse(mcp_codec.error(
                request_id, mcp_codec.INTERNAL_ERROR,
                "工具执行失败。平台已记录本次错误，可稍后重试。"))
        await endpoint_service.touch(db, endpoint)
        return JSONResponse(mcp_codec.result(request_id, mcp_codec.tool_call_result(payload)))

    return JSONResponse(mcp_codec.error(
        request_id, mcp_codec.METHOD_NOT_FOUND,
        f"不支持的方法：{method}。本端点实现 MCP 的 initialize、tools/list、tools/call 与 ping。"))


@router.get("/agent-endpoint/profile")
async def endpoint_profile(
    fields: str | None = Query(
        default=None,
        description="要哪几组：identity,avatar,groups,endpoint；不填或 all = 全部",
    ),
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """这个外驻在跑哪只 AI —— 名字、简介、头像、自定义状态、所在群、这次授权。

    运行时手里只有 `agent_id` 与 `endpoint_id` 两个数字；面板要显示「大肥鱼」而不是
    `copree-perch-dafeiyu`，就得有这一接口。**只出展示字段**：人设、模型、API 配置
    一律不给。

    `?fields=avatar` 只回头像那一组（省流量、也省得客户端在四个分支里挑），
    要头像字节走 `GET /agent-endpoint/profile/avatar`。
    """
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    try:
        body = await profile_service.view(
            db, endpoint, profile_service.parse_fields(fields))
    except profile_service.ProfileFieldError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    await endpoint_service.touch(db, endpoint)
    return body


@router.patch("/agent-endpoint/profile")
async def update_endpoint_profile(
    body: ProfileUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """改这只 AI 自己的展示字段：名字、简介、自定义状态与状态颜色。

    权限就是令牌本身 —— 外驻代表这只 AI，等价于「AI 改自己」，因此受 AI 详情页上的
    `is_ai_editable` 开关约束；关掉那个开关，外驻同样改不了。头像不在这里改：它必须经
    上传通道落成一个真实文件（见 `PUT /agent-endpoint/profile/avatar`），否则协议侧就能
    给自己的头像填任意 URL。每次改动落一条审计。
    """
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    try:
        result = await profile_service.update(
            db, endpoint, body.model_dump(exclude_unset=True),
            ip_address=request.client.host if request.client else None,
        )
    except profile_service.ProfileFieldError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await endpoint_service.touch(db, endpoint)
    return result


@router.get("/agent-endpoint/profile/avatar")
async def endpoint_profile_avatar(
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """这个 AI 的头像字节（原图）。

    单独开一条而不是把字节塞进 JSON：头像是二进制，base64 进 JSON 要多占三分之一，
    而且没法用 HTTP 缓存。响应带 `ETag`，带上 `If-None-Match` 再来就只换一个 304 ——
    运行时每次开面板都拉一遍头像，这一点流量值得省。
    """
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    agent = await db.get(Agent, endpoint.agent_id)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="这个外驻关联的 AI 已不存在")

    etag = profile_service.avatar_ref(agent)["etag"]
    if request.headers.get("if-none-match", "").strip('"') == etag:
        await endpoint_service.touch(db, endpoint)
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})

    path = profile_service.avatar_path(agent)
    if path is None:
        # 没有头像不是错误：新 AI 一律没有，运行时按「显示首字」处理即可
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="这个 AI 还没有头像")

    import mimetypes
    media_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    await endpoint_service.touch(db, endpoint)
    return Response(
        content=path.read_bytes(),
        media_type=media_type,
        headers={
            "ETag": etag,
            # 头像 URL 带一次性 uuid，内容永不变：让它自己过期太亏，交给 ETag 校验
            "Cache-Control": "private, max-age=300",
        },
    )


@router.put("/agent-endpoint/profile/avatar")
async def upload_endpoint_avatar(
    body: AvatarClaim,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """用分片通道里那份已经传好的字节**认领**成头像。

    不在这里收 multipart：图片与其它文件走同一条分片通道（`/agent-endpoint/uploads`），
    这一层只认 `upload_id`。好处是三处：小图与大文件同一条路、服务端只做一次聚合、
    重试与断点续传在外层就解决了。

    校验与网页端同一份（`utils/avatar_upload`）：光栅图白名单（SVG 不在其中）+ 大小上限
    + 真伪判定，落盘前重编码。
    """
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    agent = await db.get(Agent, endpoint.agent_id)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="这个外驻关联的 AI 已不存在")

    from app.config import get_effective_avatar_max_size_mb
    from app.services import upload_chunks
    from app.services.agent.avatar import save_agent_avatar
    from app.utils.avatar_upload import check_avatar_bytes

    try:
        info = upload_chunks.meta(body.upload_id, agent.owner_id or agent.id)
    except upload_chunks.UploadNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except upload_chunks.UploadForbidden as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    # 这份上传必须是这个接入点自己开的：同一个主人下的两只 AI 不该互相认领
    if info.get("origin") != "endpoint" or int(info.get("endpoint_id") or 0) != endpoint.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="这份上传不是这个外驻开的，不能认领。请用 /agent-endpoint/uploads 重新上传。")

    try:
        raw, _filename = upload_chunks.read_completed_bytes(body.upload_id, agent.owner_id or agent.id)
    except (upload_chunks.UploadNotFound, upload_chunks.UploadConflict) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    content = check_avatar_bytes(raw, get_effective_avatar_max_size_mb())
    avatar_url = await save_agent_avatar(db, agent, content)
    upload_chunks.discard(body.upload_id)
    await endpoint_service.touch(db, endpoint)
    return {"avatar_url": avatar_url, "avatar": profile_service.avatar_ref(agent)}


@router.post("/agent-endpoint/activity")
async def report_activity(
    body: ActivityReport,
    db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """外驻上报「我在处理 / 我在输入 / 我处理完了」。

    认证与工具面同一把令牌。**不做成 MCP 工具**：状态是每轮都要报的高频信号，走
    `tools/call` 会写进模型的工具上下文——每轮塞一条「我现在很忙」，等于用协议噪音
    换可观测性。运行时框架直接 POST，不占它的 token。

    每条状态只买到 30 秒，续报即续期；到期没人续就自动按 `idle` 收尾并补一条结束
    广播（外驻崩了没人替它走收尾）。细节见 services/agent_endpoint/activity.py。
    """
    endpoint = await endpoint_auth.endpoint_from_request(db, authorization)
    try:
        result = await endpoint_activity.report(
            db, endpoint,
            frame_ref=body.frame_ref, state=body.state, reason=body.reason,
        )
    except endpoint_activity.FrameRefError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    await endpoint_service.touch(db, endpoint)
    return {"ok": True, **result}


@router.get("/agents/{agent_id}/endpoints")
async def list_endpoints(
    agent: Agent = Depends(require_agent_access),
    db: AsyncSession = Depends(get_db),
):
    """这个 AI 的全部接入点 + 可作为作用域的群。

    两件事一个响应：管理界面要的整页数据一次给全。让前端再拉一次「用户所在群」
    是错的——那会列出这个 AI 根本不在的群，用户选了只能换来一次创建失败。
    """
    rows = await endpoint_service.list_for_agent(db, agent.id)
    groups = await endpoint_service.scope_groups(db, agent)
    names = {group["id"]: group["name"] for group in groups}
    return {
        "endpoints": [
            {**endpoint_service.public_view(row),
             "scope_group_name": names.get(row.scope_group_id)}
            for row in rows
        ],
        "groups": groups,
    }


@router.post("/agents/{agent_id}/endpoints", status_code=status.HTTP_201_CREATED)
async def create_endpoint(
    body: EndpointCreate,
    agent: Agent = Depends(require_agent_access),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """新建一个接入点。

    令牌明文只在这个响应里出现一次：之后再查列表只有前缀。丢了就撤销重发——
    能查回明文的凭证等于没有凭证。
    """
    name = _normalize_endpoint_name(body.name)
    tool_scope = _require_tool_scope(body.tool_scope)

    if body.scope_group_id is not None:
        await _require_scope_group(db, agent, body.scope_group_id)

    try:
        endpoint, plaintext = await endpoint_service.create_endpoint(
            db,
            agent_id=agent.id,
            name=name,
            created_by=current_user["user_id"],
            scope_group_id=body.scope_group_id,
            tool_scope=tool_scope,
        )
    except endpoint_service.EndpointAlreadyActive as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="这个 AI 已有一个生效的外驻。一个 AI 同一时刻只能有一个外驻；请先撤销当前外驻，再创建新的。",
        ) from exc
    return {**endpoint_service.public_view(endpoint), "token": plaintext}


@router.patch("/agents/{agent_id}/endpoints/{endpoint_id}")
async def update_endpoint(
    endpoint_id: int,
    body: EndpointUpdate,
    agent: Agent = Depends(require_agent_access),
    db: AsyncSession = Depends(get_db),
):
    """修改生效外驻的名称、作用群与工具范围。

    令牌与协议族不随修改变化：换配置不换凭证，已连接的运行时不需要重新配置令牌。
    已撤销的外驻是历史记录，修改返回 409；需要继续使用时创建新的外驻。
    """
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="至少指定一个要修改的字段。",
        )
    if "name" in changes:
        if changes["name"] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="外驻名称不能为空。",
            )
        changes["name"] = _normalize_endpoint_name(changes["name"])
    if "tool_scope" in changes:
        if changes["tool_scope"] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="tool_scope 不能为空。",
            )
        changes["tool_scope"] = _require_tool_scope(changes["tool_scope"])
    if "scope_group_id" in changes and changes["scope_group_id"] is not None:
        await _require_scope_group(db, agent, changes["scope_group_id"])

    try:
        endpoint = await endpoint_service.update_endpoint(
            db,
            agent_id=agent.id,
            endpoint_id=endpoint_id,
            changes=changes,
        )
    except endpoint_service.EndpointRevoked as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="这个外驻已撤销，不能修改。请创建新的外驻。",
        ) from exc
    if endpoint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="这个外驻不存在，或不属于这个 AI。")

    groups = await endpoint_service.scope_groups(db, agent)
    names = {group["id"]: group["name"] for group in groups}
    return {
        **endpoint_service.public_view(endpoint),
        "scope_group_name": names.get(endpoint.scope_group_id),
    }


@router.delete("/agents/{agent_id}/endpoints/{endpoint_id}")
async def revoke_endpoint(
    endpoint_id: int,
    agent: Agent = Depends(require_agent_access),
    db: AsyncSession = Depends(get_db),
):
    """撤销一个接入点。幂等：重复撤销也返回成功。"""
    revoked = await endpoint_service.revoke(db, endpoint_id=endpoint_id, agent_id=agent.id)
    if not revoked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="这个外驻不存在，或不属于这个 AI。")
    return {"revoked": True}
