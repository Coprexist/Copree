"""
状态帧服务 — push/pop/close/list 状态帧 + 提示词注入。

三层要分清（这是全篇的前提）：
- **存储** = agents.state_stack 整个数组，全量保留，只在「他交接完后事」（finish_frame）时删；
- **状态链**（agent_state_chain / _node 两张表）：一条双向链表，节点只存
  「帧 id + 前驱后继」，链尾是最后加入、正在执行的那一端。链头是压得最久的那端；
- **执行窗口** = 链尾起 max_active 个节点（默认 1 ⇒ 只跑链尾那一帧）。

为什么要有链：以前"谁是当前帧"靠数组顺序 + status 推，切个会话就得重排整份帧数组（线上见过
126 帧 / 546 KB 的一份），而"帧 id → 在队里第几个"只能扫数组。现在顺序由链说了算：
切回某帧 = 把它拉到链尾（常数条指针更新），帧 id → 节点号有 O(1) 索引。
指针算术全在 utils/pure/state_chain.py，本层只负责把补丁打到行上。

顺序不变量：数组 = [历史区][运行区，当前帧在末尾]，由链决定（order_by_chain）。
**当前帧 = 链尾**：调用方只管把帧标成 active，_save（唯一写入点）把它挪到链尾，
所以 push / pop / close / restore / ensure_active 各条路径都不必各自记得动链。
身份不变量：一个 context_ref（一段会话）至多一帧——认帧只有一个入口（pure.frame_of），
切会话、他自己压帧、插件代建都从那里取；链上的并发重复由 _save 兜底归并
（规则表见 pure.merge_same_context）；契约 docs/dev/frame_lifecycle.md。

纯函数在 utils/pure/state_stack.py（帧）与 utils/pure/state_chain.py（链），本层只做 DB 编排。
"""
import json
import logging
import time
from datetime import datetime, timezone
from sqlalchemy import text, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.agent import Agent
from app.repositories.agent_repo import AgentRepository, SQLAlchemyAgentRepository
from app.utils.pure.handover import drop_note
from app.models.agent_state_chain import AgentStateChain, AgentStateChainNode
from app.utils.pure import state_chain
from app.utils.pure import frame_turn as turn
from app.utils.pure.state_stack import (
    FRAME_TEXT_FIELDS,
    handoff_pending,
    make_state_frame, format_state_stack_summary, format_handoff_tail,
    DEFAULT_FRAME_CAPACITY, ENDED_STATUS,
    by_id, context_frames, current, drop_context_frames, drop_overflow, frame_of,
    drop_retired_overflow, frame_ident, is_running, merge_same_context, normalize_order,
    render_frame_roster, resume_target, retired, roster_frames,
    retire_context_frames, retire_overflow, running, touch, world_id_of,
)
from app.utils.pure.emotion import decay_emotion, apply_emotion_update

logger = logging.getLogger(__name__)

# 跳帧时"被顶下来的那一帧"的去向（pull_frame 的 leave）
LEAVE_SUSPEND = "suspend"   # 挂着：目标 pop 之后回到它
LEAVE_END = "end"           # 结束：退出链，不再回来


def _ensure_repo(db_or_repo):
    """兼容旧调用：传入 AsyncSession 时包装为 SQLAlchemyAgentRepository。"""
    if isinstance(db_or_repo, AsyncSession):
        return SQLAlchemyAgentRepository(db_or_repo)
    return db_or_repo


# ═══════════════════════════════════════════════════════════════
# DB 读写
# ═══════════════════════════════════════════════════════════════

async def _get_stack(db: AsyncSession, agent_id: int) -> list[dict]:
    """读取 agent 的状态链（返回可修改的副本）。"""
    db = _ensure_repo(db)
    result = await db.execute(
        select(Agent.state_stack).where(Agent.id == agent_id)
    )
    row = result.scalar_one_or_none()
    if row is None or not isinstance(row, list):
        return []
    return normalize_order(list(row))


async def _write_stack(db: AsyncSession, agent_id: int, stack: list[dict]) -> None:
    """裸写入（不做顺序归一化与容量处置）——只有 _save 该调它。"""
    db = _ensure_repo(db)
    await db.execute(
        text("UPDATE agents SET state_stack = :stack WHERE id = :aid"),
        {"stack": json.dumps(stack, ensure_ascii=False), "aid": agent_id},
    )


# ═══════════════════════════════════════════════════════════════
# 状态链：帧 id ↔ 链节点，切帧 = 挪指针
# ═══════════════════════════════════════════════════════════════

async def _load_chain(db: AsyncSession, agent_id: int) -> dict | None:
    """读这条 AI 的链；**没建过链的老 AI 返回 None**（由 _ensure_chain 首次现建）。

    只读两张小表：一条元数据行 + 每帧一行节点（各四个整数/短串），帧内容一概不碰——
    链不知道谁在干嘛，只关心谁排在谁后面。
    """
    db = _ensure_repo(db)
    row = (await db.execute(
        select(AgentStateChain.head_id, AgentStateChain.tail_id, AgentStateChain.max_active)
        .where(AgentStateChain.agent_id == agent_id))).first()
    if row is None:
        return None
    nodes = (await db.execute(
        select(AgentStateChainNode.id, AgentStateChainNode.frame_id,
               AgentStateChainNode.prev_id, AgentStateChainNode.next_id)
        .where(AgentStateChainNode.agent_id == agent_id))).all()
    return state_chain.from_rows(row, nodes)


async def _apply_chain_patches(db: AsyncSession, patches: list[dict]) -> None:
    """把纯函数算出来的指针补丁打到行上：一次 executemany、最多三行。"""
    if not patches:
        return
    db = _ensure_repo(db)
    await db.execute(
        text("UPDATE agent_state_chain_node SET prev_id = :prev, next_id = :next WHERE id = :id"),
        [{"id": p["id"], "prev": p["prev"], "next": p["next"]} for p in patches],
    )


async def _write_chain_ends(db: AsyncSession, agent_id: int, chain: dict) -> None:
    """端点与窗口大小落库（一 AI 一行）。链上增删都必须过这里，head/tail 才不会飘。"""
    db = _ensure_repo(db)
    await db.execute(
        text("INSERT INTO agent_state_chain (agent_id, head_id, tail_id, max_active) "
             "VALUES (:aid, :head, :tail, :max) "
             # updated_at 要自己写：这里走裸 SQL，模型的 onupdate 不会触发
             "ON CONFLICT (agent_id) DO UPDATE "
             "SET head_id = :head, tail_id = :tail, max_active = :max, updated_at = CURRENT_TIMESTAMP"),
        {"aid": agent_id, "head": chain["head"], "tail": chain["tail"], "max": chain["max_active"]},
    )


async def _chain_attach(db: AsyncSession, agent_id: int, chain: dict, frame_id: str) -> int | None:
    """让这个帧上链（第一次进状态链）；已经在链上就当成「拉到最末」处理。

    节点行只写 `(agent_id, frame_id)`，指针由纯函数算完再补——链怎么连只有一处写法。
    """
    db = _ensure_repo(db)
    fid = str(frame_id or "")
    if not fid:
        return None
    existing = state_chain.node_of_frame(chain, fid)
    if existing is not None:
        await _chain_move_tail(db, agent_id, chain, existing)
        return existing
    node_id = (await db.execute(
        text("INSERT INTO agent_state_chain_node (agent_id, frame_id) VALUES (:aid, :fid) "
             "ON CONFLICT (agent_id, frame_id) DO NOTHING RETURNING id"),
        {"aid": agent_id, "fid": fid})).scalar_one_or_none()
    if node_id is None:
        # 并发首挂：对面已插进去，读回它的号码接着连（绝不重复挂第二个节点）
        node_id = (await db.execute(
            text("SELECT id FROM agent_state_chain_node WHERE agent_id = :aid AND frame_id = :fid"),
            {"aid": agent_id, "fid": fid})).scalar_one()
    await _apply_chain_patches(db, state_chain.attach_tail(chain, node_id, fid))
    await _write_chain_ends(db, agent_id, chain)
    return node_id


async def _chain_move_tail(db: AsyncSession, agent_id: int, chain: dict, node_id: int) -> None:
    """把一个节点拉到链尾（切回这段会话 / 唤醒这一帧）——「只执行最末位」就落在这一步。

    前后帧相连、本帧接到旧尾之后，常数条行更新；已经在链尾就什么都不做（幂等）。
    """
    patches = state_chain.move_to_tail(chain, node_id)
    if not patches:
        return
    await _apply_chain_patches(db, patches)
    await _write_chain_ends(db, agent_id, chain)


async def _chain_detach(db: AsyncSession, agent_id: int, chain: dict, node_id: int) -> None:
    """节点下链（帧出状态链：pop / close / 挂起 / 代销 / 归并）。行删掉，前后帧直接相连。"""
    db = _ensure_repo(db)
    patches = state_chain.detach(chain, node_id)
    await _apply_chain_patches(db, patches)
    await db.execute(
        text("DELETE FROM agent_state_chain_node WHERE id = :id"), {"id": node_id})
    await _write_chain_ends(db, agent_id, chain)


async def _ensure_chain(db: AsyncSession, agent_id: int, stack: list[dict]) -> dict:
    """取这条 AI 的链；改造前的老 AI 没有链，第一次落库时按当时在跑的帧现建一条。

    建链顺序取当时的数组序（调用方已 normalize_order 过：[历史][运行区]），所以老 AI
    升级后"当前帧"不变——只是从"数组末尾恰好是谁"换成"链尾是谁"。
    """
    db = _ensure_repo(db)
    chain = await _load_chain(db, agent_id)
    if chain is not None:
        return chain
    await db.execute(
        text("INSERT INTO agent_state_chain (agent_id, max_active) VALUES (:aid, 1) "
             "ON CONFLICT (agent_id) DO NOTHING"), {"aid": agent_id})
    chain = await _load_chain(db, agent_id) or state_chain.empty_chain()
    for frame in running(stack):
        await _chain_attach(db, agent_id, chain, str(frame.get("id") or ""))
    logger.info(f"Agent({agent_id}) 状态链首次建立：{state_chain.chain_size(chain)} 帧")
    return chain


async def _rebuild_chain(db: AsyncSession, agent_id: int, chain: dict,
                        stack: list[dict]) -> dict:
    """链断了就**整条重建**（原地改 chain：调用方手里是同一个对象）。

    触发条件只有 `problems()` 非空——环、断头、同一个帧挂两个节点。这三种都只会由
    **并发写**造成（两个请求读到了同一条尾）：增量去修容易再拧一次，不如按"还读得出位次"
    重挂一遍——从链尾回溯得到可达顺序，剩下的运行中帧按数组顺序接在后面（帧一帧都不丢，
    只是排到最后）。
    """
    db = _ensure_repo(db)
    problems = state_chain.problems(chain)
    alive = {str(f.get("id") or "") for f in running(stack)}
    order = [fid for fid in state_chain.frames_by_chain(chain) if fid in alive]
    for frame in running(stack):                   # 读不出位次的（孤儿、环里的）接在后面
        frame_id = str(frame.get("id") or "")
        if frame_id and frame_id not in order:
            order.append(frame_id)

    await db.execute(
        text("DELETE FROM agent_state_chain_node WHERE agent_id = :aid"), {"aid": agent_id})
    max_active = chain.get("max_active") or state_chain.DEFAULT_MAX_ACTIVE
    chain.clear()
    chain.update(state_chain.empty_chain(max_active))
    for frame_id in order:
        await _chain_attach(db, agent_id, chain, frame_id)
    logger.warning(f"Agent({agent_id}) 状态链不变量异常，已整条重建：{problems}")
    return chain


async def _reconcile_chain(db: AsyncSession, agent_id: int, chain: dict,
                           stack: list[dict]) -> dict:
    """链 ↔ 在跑的帧对账，并把当前帧归位到链尾。

    **只在这里做**（_save 是帧的唯一写入点），于是 push / pop / close / restore /
    ensure_active 各条路径都不必记得动链——它们只管改 status，链由这一处跟着改。
    偏差两个方向都要修：运行中但链上没有（老数据、或某条路径漏挂）→ 挂到链尾；
    链上有但已不运行（pop / close / 挂起 / 代销 / 归并）→ 摘掉。
    """
    db = _ensure_repo(db)
    if state_chain.problems(chain):                # 断链先整条重建，再按正常路子对账
        chain = await _rebuild_chain(db, agent_id, chain, stack)
    plan = state_chain.reconcile(chain, [str(f.get("id") or "") for f in running(stack)])
    for node_id in plan["drop"]:
        await _chain_detach(db, agent_id, chain, node_id)
    for frame_id in plan["append"]:
        await _chain_attach(db, agent_id, chain, frame_id)

    # 当前帧归位：调用方把谁标成 active，谁就该在链尾（切会话、闹钟唤醒都只是这一步）
    for frame in running(stack):
        if frame.get("status") != "active":
            continue
        node_id = state_chain.node_of_frame(chain, str(frame.get("id") or ""))
        if node_id is not None:
            await _chain_move_tail(db, agent_id, chain, node_id)

    # 执行窗口内一律 active：窗口默认 1，就是上面挪到末尾的那帧；>1 时把链尾前几帧一并提上来
    window = state_chain.window(chain)
    for node_id in window:
        frame = by_id(stack, state_chain.frame_of_node(chain, node_id))
        if frame is not None and is_running(frame) and frame.get("status") != "active":
            frame["status"] = "active"
    actives = [f for f in running(stack) if f.get("status") == "active"]
    if len(actives) > len(window):
        logger.warning(
            f"Agent({agent_id}) 链上有 {len(actives)} 帧是 active，"
            f"执行窗口只有 {len(window)}：实际只跑链尾那 {len(window)} 帧")

    if problems := state_chain.problems(chain):
        logger.warning(f"Agent({agent_id}) 状态链不变量异常：{problems}")
    return plan


async def _agent_step_limit(db: AsyncSession, agent_id: int) -> int:
    """一帧一轮的步数上限：沿用 AI 的 max_tool_rounds（可配），没有就用默认。"""
    from app.models.agent import Agent
    from app.utils.pure.frame_turn import DEFAULT_STEPS_LIMIT

    agent = await db.get(Agent, agent_id)
    value = getattr(agent, "max_tool_rounds", None) if agent is not None else None
    try:
        return max(1, int(value or DEFAULT_STEPS_LIMIT))
    except (TypeError, ValueError):
        return DEFAULT_STEPS_LIMIT


async def _frame_capacity(db: AsyncSession, agent_id: int) -> int:
    """帧容量（AI 可自配）：NULL/0 回落到默认值。"""
    db = _ensure_repo(db)
    result = await db.execute(select(Agent.frame_capacity).where(Agent.id == agent_id))
    row = result.first()
    value = int(row[0]) if row and row[0] else 0
    return value or DEFAULT_FRAME_CAPACITY


async def _retire_handover_self(db: AsyncSession, agent_id: int) -> bool:
    """这档 AI 自己接手帧后事吗（预设档位定的，AI 可自改）。

    开 = 超容量的帧挂起待交接：记录留着，下一段上下文收到清单，他处置完调 finish_frame 销掉；
    关 = 平台直接代销：既然没人来交接，留着记录只是占地方，删掉并留一条告知。
    两种走法的分岔只在"留不留记录"，挑选规则同一套（pure 里的 _overflow）。
    """
    db = _ensure_repo(db)
    result = await db.execute(select(Agent.retire_handover_self).where(Agent.id == agent_id))
    row = result.first()
    return bool(row[0]) if row else False


def _attach_notices(stack: list[dict], agent_id: int, notes: list[dict]) -> None:
    """把待告知事实记在**当前帧**上，由构建提示词那一步落成历史条目。

    为什么记当前帧：一次性事实只有那一个落历史的地方（与便签/能力变更通知同一出口），
    而告知总要在一个会话里说给他听。当前帧就是"下一次开口"的那个会话。
    """
    if not notes:
        return
    cur = current(stack)
    if cur is None:
        logger.warning(f"Agent({agent_id}) 有 {len(notes)} 条帧代销告知，但当前没有会话帧可挂")
        return
    cur["pending_notices"] = list(cur.get("pending_notices") or []) + notes


async def _save(db: AsyncSession, agent_id: int, stack: list[dict]) -> list[dict]:
    """**帧的唯一写入点**：链对账 + 同会话归并 + 容量处置，再落库。返回挂起待交接的帧 id。

    同一段会话归并（见 pure.merge_same_context）与容量处置都放这里：都是"帧本身的状态"，
    与"谁触发的那次写入"无关；分散到各调用点就会出现"push 一套、切会话另一套"。
    链对账（_reconcile_chain）同理放在这里：各条路径只改 status，谁在链尾、谁下链由这一处定。
    归一是**原地**的，调用方手里那份帧数组与落库的是同一份。
    走的方式按这档 AI 的取向分两条（挂起待交接 / 平台代销），但**都不静默**：
    挂起的会收到清单，代销的会收到一条「平台代销」告知。
    """
    db = _ensure_repo(db)
    # ① 先按 status 归一（链还没建时这是唯一依据）
    stack[:] = normalize_order(stack)
    # ①.5 没有在跑的轮不能占 active：链是「活跃链」，空闲时链上不该有当前帧。
    # 之前只有「窗口内提 active」，没有「窗口外降下来」，于是会同时存在两个 active、
    # 额度耗尽的那一帧永远当当前帧（2026-11-25 线上：私信帧与群 81 帧同时 active）。
    for frame in stack:
        turn.ensure_fields(frame)
        if frame.get("status") == "active" and frame["turn_state"] != turn.RUNNING:
            frame["status"] = "suspended"
    # 沉睡标记只属于"预建、还没进过"的帧：上了链就不再沉睡。收敛在这一个写入点，
    # 各条进帧路径不必各自记得清
    for frame in stack:
        if frame.get("dormant") and is_running(frame):
            frame["dormant"] = False
    # ② 老 AI 第一次落库：按上面这个顺序把链建起来（当前帧因此不变）
    chain = await _ensure_chain(db, agent_id, stack)
    # ③ 此后顺序由链说了算：数组只是把链序摊平成老读者认得的形状
    stack[:] = state_chain.order_by_chain(stack, chain)
    # 同会话归并：和容量处置一样，都是"帧本身的状态"，各 push 点不必各自记得
    merged = merge_same_context(stack)
    if merged:
        logger.warning(f"Agent({agent_id}) 同一会话的重复帧已归并：{[f.get('id') for f in merged]}")
        stack[:] = state_chain.order_by_chain(stack, chain)
    capacity = await _frame_capacity(db, agent_id)
    if await _retire_handover_self(db, agent_id):
        retired_ids = retire_overflow(stack, capacity)
        gone: list[dict] = []
    else:
        retired_ids = []
        gone = drop_overflow(stack, capacity)
    # 硬底与取向无关：挂起积压超限，谁都得被代销（他若不接手，上面那条路压根不会挂起）
    backlog = drop_retired_overflow(stack, capacity)
    notes = []
    if gone:
        notes.append(drop_note(gone, "profile"))
        logger.warning(f"Agent({agent_id}) 帧位已满且不接手后事：平台代销 {[f.get('id') for f in gone]}")
    if backlog:
        notes.append(drop_note(backlog, "backlog"))
        logger.warning(f"Agent({agent_id}) 待交接积压超限：平台代销 {[f.get('id') for f in backlog]}")
    _attach_notices(stack, agent_id, notes)
    # ④ 链 ↔ 在跑的帧对账（挂上 / 摘掉 / 当前帧归位），顺序再摊平一次后落库
    await _reconcile_chain(db, agent_id, chain, stack)
    stack[:] = state_chain.order_by_chain(stack, chain)
    await _write_stack(db, agent_id, stack)
    if retired_ids:
        logger.info(f"Agent({agent_id}) 帧容量超限：挂起待交接 {retired_ids}")
    return retired_ids


async def dispose_context_frames(db: AsyncSession, context_ref: str) -> dict:
    """会话从世界上消失了（群解散等）：把它名下的帧按这档 AI 的取向处置。

    与容量闸的区别是它不看容量、不等表态：会话已经不存在，帧留着只会让摘要把死会话当成
    "正在进行"。接手后事的挂起待交接（记下来等他一帧一帧办），不接手的由平台代销
    ——两条路都留告知，返回 {"retired": n, "dropped": n}。
    """
    db = _ensure_repo(db)
    rows = (await db.execute(
        select(Agent.id, Agent.state_stack, Agent.retire_handover_self))).all()
    out = {"retired": 0, "dropped": 0}
    for agent_id, raw, handover_self in rows:
        stack = normalize_order(list(raw or []))
        if not context_frames(stack, context_ref):
            continue
        if handover_self:
            ids = retire_context_frames(stack, context_ref)
            out["retired"] += len(ids)
            logger.info(f"Agent({agent_id}) 会话 {context_ref} 已消失：挂起待交接 {ids}")
        else:
            dropped = drop_context_frames(stack, context_ref)
            _attach_notices(stack, agent_id, [drop_note(dropped, "session")])
            out["dropped"] += len(dropped)
            logger.info(f"Agent({agent_id}) 会话 {context_ref} 已消失：平台代销 {[f.get('id') for f in dropped]}")
        # 这条路绕开了 _save（会话没了、不设计容闸），链得在这里自己对上一遍：
        # 被挂起/代销的帧下链，剩下的按链序摊平后再落库
        chain = await _load_chain(db, agent_id)
        if chain is not None:
            await _reconcile_chain(db, agent_id, chain, stack)
            stack[:] = state_chain.order_by_chain(stack, chain)
        await _write_stack(db, agent_id, stack)
    return out


async def get_frames(db: AsyncSession, agent_id: int) -> list[dict]:
    """全量存储的帧（历史区在前、当前帧在末尾）；含已结束与待交接的。"""
    return await _get_stack(db, agent_id)


async def get_chain(db: AsyncSession, agent_id: int) -> dict:
    """状态链的读视图（工具/界面用）：当前执行帧、整条队列、执行窗口大小。

    queue **尾在前**——"接下来依次跑谁"就是这个顺序；current 是链尾（= 当前帧）。
    只读两张小表，不碰帧内容；要内容另取 get_frames。
    老 AI 还没建链时按当时的状态链现算一份（只读不写：读接口不该顺手改库）。
    """
    db = _ensure_repo(db)
    chain = await _load_chain(db, agent_id)
    materialized = chain is not None
    if chain is None:
        # 还没建链（改造后的 AI 只要再落一次库就会建）：按状态链现算一条**只在内存里**的链。
        # 队列口径与真链共用同一段代码——不另写一份"把状态链倒过来"，两处迟早会分叉。
        chain = state_chain.empty_chain()
        for node_id, frame in enumerate(running(await _get_stack(db, agent_id)), start=1):
            frame_id = str(frame.get("id") or "")
            if frame_id:
                state_chain.attach_tail(chain, node_id, frame_id)
    executing = state_chain.executing_frames(chain)
    return {
        "max_active": chain["max_active"],
        "current": executing[0] if executing else None,
        "queue": state_chain.queue_frames(chain),
        "materialized": materialized,
    }


async def due_frames(db: AsyncSession, agent_id: int) -> list[dict]:
    """窗口里**该跑**的帧（链尾在前，最多 `max_active` 个）——只读，不改任何状态。

    判据两条，缺一不可：

    * **在窗口内**：链尾起 `max_active` 个节点，这就是「轮到谁」；
    * **确实有事要办**：`unread > 0`（有人找过还没处理）或 `turn_state == open`（上一轮被切走、没做完）。

    窗口里有帧却没这两样，说明只是排队路过，不为它烧一次调用。

    与 `attach_stimulus` 判「忙」的分工：那个回答「新刺激现在能不能直接开轮」，这个回答
    「窗口腾出来了，还有谁该跑」。两处都按 `max_active` 算，不再假设窗口等于 1。
    没有链的老 AI 按数组顺序现算窗口（与 :func:`get_chain` 的只读口径一致）。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return []
    chain = await _load_chain(db, agent_id)
    if chain is None:
        ordered = list(reversed(running(stack)))   # 数组末尾是当前帧，反转为链尾在前
    else:
        ordered = [by_id(stack, fid) for fid in state_chain.executing_frames(chain)]
    due: list[dict] = []
    for frame in ordered:
        if frame is None:
            continue
        turn.ensure_fields(frame)
        if frame["turn_state"] == turn.RUNNING:
            continue                                # 这一帧已经有轮在跑
        if int(frame.get("unread") or 0) <= 0 and frame["turn_state"] != turn.OPEN:
            continue                                # 轮到它了，但没有要办的事
        due.append(frame)
    return due


async def set_chain_max_active(db: AsyncSession, agent_id: int, value) -> int:
    """改这个 AI 的执行窗口（并发执行帧数）——将来那个设置项要改的就是这一列。

    窗口 = 链尾起 n 个节点，所以"多跑几帧"不必动任何帧记录：改一个整数、查一次窗口。
    n=1 就是老行为（只跑链尾那一帧）。上界见 state_chain.MAX_ACTIVE_CAP。
    """
    db = _ensure_repo(db)
    chain = await _ensure_chain(db, agent_id, await _get_stack(db, agent_id))
    n = state_chain.set_max_active(chain, value)
    await _write_chain_ends(db, agent_id, chain)
    logger.info(f"Agent({agent_id}) 执行窗口 = {n}（链尾起 {n} 帧）")
    return n


async def pull_frame(db: AsyncSession, agent_id: int, frame_id: str, *,
                      leave: str = LEAVE_SUSPEND, handoff: bool = True,
                      updates: dict | None = None) -> dict:
    """把一帧拉到链尾（成为当前帧），并处置被它顶下来的那一帧。

    这是"跳到某帧"的唯一实现。目标在状态链里就重新移位置——链上的指针由 _save 的
    链对账改，这里只改 status；目标已出状态链（ended / retired）就先复活再接入链尾。

    唯一的选择是**原来那帧**的去向：leave="suspend" 挂着（目标 pop 之后回到它），
    leave="end" 结束（退出链，不再回来）。链上只有链尾在跑，其余帧地位相同——
    "排在目标前后"的帧一律不动，不存在连带结束。
    """
    db = _ensure_repo(db)
    if leave not in (LEAVE_SUSPEND, LEAVE_END):
        raise ValueError(f"leave 只能是 {LEAVE_SUSPEND} / {LEAVE_END}，收到 {leave!r}")
    stack = await _get_stack(db, agent_id)
    frame = by_id(stack, frame_id)
    if frame is None:
        return {}
    return await _pull(db, agent_id, stack, frame, leave=leave, handoff=handoff,
                       updates=updates)


async def _pull(db: AsyncSession, agent_id: int, stack: list[dict], frame: dict, *,
                leave: str, handoff: bool, updates: dict | None = None) -> dict:
    """pull_frame 的核心：帧数组已经读好在手（restore_frame 要先按 id 重建才调这里）。"""
    # 先认"从哪来"：目标一被提为 active 就取不到它了
    prev = current(stack)
    if updates:
        frame.update({k: v for k, v in updates.items() if v is not None})
    if prev is not None and prev is not frame:
        if leave == LEAVE_END:
            prev["status"] = ENDED_STATUS
            turn.close(prev)          # §4.3：出链回收剩余额度
            await _auto_journal(db, agent_id, "pop", prev)
        else:
            prev["status"] = "suspended"
            turn.suspend(prev)        # 形态 1：挂着，额度保留
        _record_switch(frame, prev, leave=leave, handoff=handoff)
    frame["status"] = "active"
    if int(frame.get("unread") or 0) > 0:
        # 认领：他自己过去了。未读清零，这一次刺激按 §4.1 重置额度
        frame["unread"] = 0
        frame["waiting_since"] = ""
        turn.new_stimulus(frame, await _agent_step_limit(db, agent_id))
    else:
        turn.resume(frame)            # 无新刺激的切回：沿用剩余步数（§4.1）
    touch(frame)
    await _save(db, agent_id, stack)
    logger.info(f"Agent({agent_id}) pull [{frame.get('type')}]({frame.get('id')})"
                f" leave={leave}（顶下 [{prev.get('type') if prev else '-'}]）")
    return frame


def _record_switch(frame: dict, prev: dict, *, leave: str, handoff: bool) -> None:
    """把"从哪来"记到**被切进去的那帧**上：结束是"回来的交接"，挂起是"去处的交接"。"""
    if leave == LEAVE_END:
        # 回到某帧：告诉它刚才那帧做完了什么（pop 之后摘要里念的就是它）
        frame["completed_handoff"] = {
            "type": prev.get("type"),
            "doing": (prev.get("doing") or prev.get("why") or "")[:200],
            "label": prev.get("label") or prev.get("context_ref") or "",
            "tail": prev.get("tail") or [],
        }
        return
    if not handoff:
        return
    if not frame.get("source_emotion"):
        frame["source_emotion"] = {
            "type": prev.get("type"),
            "emotion": prev.get("emotion") or {},
            "emotion_text": prev.get("emotion_text") or "",
        }
    if not frame.get("handoff"):
        frame["handoff"] = _left_conversation(prev)


async def restore_frame(db: AsyncSession, agent_id: int, frame_id: str,
                        origin_context_ref: str = "", updates: dict | None = None,
                        handoff: bool = False) -> dict:
    """把指定帧拉到链尾（闹钟唤醒、进世界用）：帧还在存储里就复活，从没记过才重建同型帧。

    与 pull_frame 的唯一差别是"帧不存在时要不要重建"：闹钟记的帧指针在帧被销掉之后仍要有效，
    重建沿用原 frame_id——身份不因中间发生什么而换人。
    updates：复活时一并写回的字段（同世界再进：入场身份按这一刻的绑定刷新）。
    handoff：要不要带"从哪来 / 在干嘛"的交接包。闹钟是"接着自己排好的计划"，不带；
    从别处切过来（进世界、AI 自己进帧）要带，否则它不知道自己刚在哪儿说话。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    frame = by_id(stack, frame_id)
    if frame is None and origin_context_ref:
        # 闹钟记的 id 可能已经过时（帧被清掉过、或迁移归并时换成了另一条）：按会话认帧——
        # 这段会话已经有帧就复活那一条，不按 id 另建一条同会话的帧（一段会话只有一帧）
        frame = frame_of(stack, origin_context_ref)
    if frame is None:
        if not origin_context_ref:
            return {}
        frame = make_state_frame(
            # 键的口径有三种：群 group:{id}、世界 world:{id}、私信就是 session_id（context_sync.context_ref）
            type_=("group_chat" if origin_context_ref.startswith("group:")
                   else "world" if origin_context_ref.startswith("world:")
                   else "dm"),
            context_ref=origin_context_ref, id=frame_id or None,
            why="闹钟唤醒", doing="执行自己排下的计划",
            # 建出来先按挂起算，由下面的 _pull 提成 active。make_state_frame 默认就是
            # active，而 _pull 靠"此刻谁是 active"认原来那帧——带着 active 进数组会让它
            # 把自己认成原来那帧，上一帧就永远压不下去（状态链里两个 active）。
            status="suspended",
        )
        stack.append(frame)
    return await _pull(db, agent_id, stack, frame, leave=LEAVE_SUSPEND,
                       handoff=handoff, updates=updates)


async def load_trigger_state(db: AsyncSession, agent_id: int) -> dict:
    """读当前会话的触发规则状态（{tool_uses, delivered}）。

    挂在当前帧上：没有帧就没有会话，"本会话第几次"无从谈起，返回空状态。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return {"tool_uses": {}, "delivered": {}}
    top = stack[-1]
    return {
        "tool_uses": dict(top.get("tool_uses") or {}),
        "delivered": dict(top.get("delivered") or {}),
    }


async def save_trigger_state(db: AsyncSession, agent_id: int, state: dict) -> None:
    """写回当前会话的触发规则状态（没有帧就丢弃：状态属于会话，不属于 AI）。"""
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return
    stack[-1]["tool_uses"] = dict((state or {}).get("tool_uses") or {})
    stack[-1]["delivered"] = dict((state or {}).get("delivered") or {})
    await _save(db, agent_id, stack)


async def reset_frame_trigger_state(db: AsyncSession, agent_id: int) -> int:
    """解锁（compact / clear）时清空本会话帧的触发规则状态：投递进度与调用计数随上下文重来。

    为什么：解锁就是另一段上下文，scope=frame 的"本帧投一次"该从零开始；
    只认对话帧（dm / group_chat），与 release_active_frame_notes 同口径。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack or stack[-1].get("type") not in ("dm", "group_chat"):
        return 0
    top = stack[-1]
    cleared = len(top.get("tool_uses") or {}) + len(top.get("delivered") or {})
    if not cleared:
        return 0
    top["tool_uses"] = {}
    top["delivered"] = {}
    await _save(db, agent_id, stack)
    logger.info(f"Agent({agent_id}) 解锁：复位触发规则状态（{cleared} 项）")
    return cleared


async def set_active_semantic_focus(db: AsyncSession, agent_id: int, focus_id: str) -> str:
    """把当前帧的当前语义焦段换成 focus_id（空串 = 清空）。

    没有帧时什么都不做：语义焦段是「这段会话正在聊什么」，没有会话就无处可挂。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return ""
    stack[-1]["semantic_focus"] = str(focus_id or "")
    await _save(db, agent_id, stack)
    return stack[-1]["semantic_focus"]


async def get_active_semantic_focus(db: AsyncSession, agent_id: int) -> str:
    """读当前帧的当前语义焦段。"""
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    return str(stack[-1].get("semantic_focus") or "") if stack else ""


def _left_conversation(prev: dict | None) -> dict:
    """离开一个会话/状态时打的交接包：从哪来、在干嘛、那段对话的原文尾巴。

    「原文尾巴」是临时性的：切回去时只注入一次，注入后即清（见 frame_turn_context）。
    统一入口——push_state（AI 主动切）与 ensure_active_frame（消息触发切）都从这里取，
    免得两处各写一份字段名。
    """
    if not prev:
        return {}
    return {
        "from_type": prev.get("type"),
        "from_context_ref": prev.get("context_ref") or "",
        "from_label": prev.get("label") or prev.get("context_ref") or "",
        "from_doing": (prev.get("doing") or prev.get("why") or "")[:200],
        "tail": prev.get("tail") or [],
    }


# ═══════════════════════════════════════════════════════════════
# 编排函数
# ═══════════════════════════════════════════════════════════════

async def push_state(
    db: AsyncSession, agent_id: int, frame: dict,
) -> tuple[list[dict], str]:
    """把状态切到这一帧：同会话（context_ref）已有活帧就**切回它**（就地更新，帧 id 不变），
    没有才压新帧。帧 id 是闹钟之类记着的长期指针，同会话换一次入口不能换 id。

    原当前帧压成 suspended（挂着等回来），「从哪来 / 在干嘛 / 原文尾巴」打成交接包记在切过去的那帧上。
    返回 (新帧数组, 消息)。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    # 先认当前帧再动数组：新帧一 append 就自己也成了 active，那时再取 current 会取到它自己
    prev = current(stack)

    # 身份是 context_ref：这段会话的帧还在存储里（哪怕已经结束、待交接）就复活它，
    # 不另压第二条——同一段会话攒两条会让环境锁、便签副本、帧 id 指向不同的帧
    existing = frame_of(stack, str(frame.get("context_ref") or ""))
    if existing is None:
        target = frame
        stack.append(target)
    else:
        # 切回同一段会话：就地更新。push 只带"这次要写的"，没写的字段照旧（置空不动它）
        target = existing
        target.update({k: v for k, v in frame.items()
                       if v is not None and k not in ("id", "created_at", "status")})

    if prev is not None and prev is not target:
        prev["status"] = "suspended"
        turn.suspend(prev)
        if not target.get("source_emotion"):
            target["source_emotion"] = {
                "type": prev.get("type"),
                "emotion": prev.get("emotion") or {},
                "emotion_text": prev.get("emotion_text") or "",
            }
        # 交接打包：从哪来 / 在干嘛 / 原文尾巴（旧交接不重复注入——切换时一次性携带）
        if not target.get("handoff"):
            target["handoff"] = _left_conversation(prev)
    target["status"] = "active"
    # 新帧：给出初始额度（不是刺激重置——他没收到外部消息，只是自己切过来）；
    # 链上已有帧：resume，沿用已用步数
    turn.ensure_fields(target)
    if existing is None and turn.steps_left(target) <= 0:
        target[turn.STEPS_FIELD] = turn.DEFAULT_STEPS_LIMIT
        target["turn_state"] = turn.RUNNING
    else:
        turn.resume(target)
    touch(target)

    await _save(db, agent_id, stack)

    if existing is None:
        # P4: 自动写 JOURNAL
        await _auto_journal(db, agent_id, "push", target)
        # P4: 自动追加 TODO
        await _auto_todo(db, agent_id, target)
        logger.info(f"Agent({agent_id}) push [{target.get('type')}]: {target.get('doing', '')[:50]}")
        return stack, f"已压入状态帧 [{target.get('type')}]"

    logger.info(f"Agent({agent_id}) 切回 [{target.get('type')}] {target.get('context_ref', '')}")
    return stack, f"已切回状态帧 [{target.get('type')}]（同一段会话只有一帧，帧身份不变）"


async def borrow_steps(
    db: AsyncSession, agent_id: int, wanted: int, frame_id: str = "",
) -> tuple[int, str]:
    """从当前帧沿链向父帧借步数（§4.2；I3 每个父帧留 1 步；I6 只向上借）。

    额度只转移、不创造（I2）：父帧剩余步数与 lent_out 同减同增，子帧剩余步数增加。
    链底仍不够就如实拒绝——不把父帧的收尾步也借走。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    live = running(stack)
    if not live:
        return 0, "状态链为空，没有可借的帧"
    child = by_id(stack, frame_id) if frame_id else live[-1]
    if child is None:
        return 0, f"没找到状态帧 {frame_id}"
    idx = stack.index(child)
    # 父帧 = 栈里排在它前面、还在链上的帧，由近及远
    parents = [f for f in reversed(stack[:idx])
               if f.get("status") != ENDED_STATUS]
    borrowed = 0
    for parent in parents:
        if borrowed >= wanted:
            break
        take = turn.borrow(wanted - borrowed, parent)
        if take:
            turn.record_borrow(child, parent, take)
            borrowed += take
    if borrowed:
        turn.ensure_fields(child)
        child[turn.STEPS_FIELD] += borrowed
        await _save(db, agent_id, stack)
        logger.info(f"Agent({agent_id}) 借额度 {borrowed} 步（frame={child.get('id')}）")
        return borrowed, f"已从上一帧借到 {borrowed} 步"
    return 0, "上一帧也没有可借的步数（每帧至少给自己留 1 步）"


async def end_frames(
    db: AsyncSession, agent_id: int, frames: list[dict], *,
    code: str, reason: str, by: str = "platform",
) -> None:
    """帧出链的**唯一出口**：主动（AI 自己）与被动（额度耗尽 / 异常 / 重启残留 / 回收）都走这里。

    by="ai"：AI 自己结束（end_turn / 它选的「回去并结束」）——它知道发生了什么，不补告知。
    by="platform"：被动结束——它不知道，必须在那一帧的会话账本里留一条 cutoff，
    否则下一轮从账本重建时它根本不知道自己上一段是怎么没的（§8 职责边界：结构由系统给）。

    code 是机器可读的原因（steps_exhausted / crash / interrupted / reclaimed / done_by_ai），
    reason 是人话；两者都落在帧上（ended_code / ended_reason），排查与排查后复现都用得上。
    """
    if not frames:
        return
    stack = await _get_stack(db, agent_id)
    ids = {str(f.get("id") or "") for f in frames}
    targets = [f for f in stack if str(f.get("id") or "") in ids] or list(frames)
    for frame in targets:
        turn.close(frame, code=code, reason=reason)
    await _save(db, agent_id, stack)

    if by != "ai":
        from app.models.agent import Agent
        from app.services.history.context_sync import append_events
        from app.utils.pure.history import cutoff_entry

        agent = await db.get(Agent, agent_id)
        if agent is not None:
            for frame in targets:
                ref = frame.get("context_ref") or ""
                if not ref:
                    continue
                doing = (frame.get("doing") or "").strip()
                text = reason if not doing else f"{reason}（当时在做：{doing}）"
                await append_events(db, agent, ref, [cutoff_entry(text)])
    logger.info(f"Agent({agent_id}) 帧出链 {len(targets)} 个（by={by}, code={code}）：{reason}")


async def begin_turn(
    db: AsyncSession, agent_id: int, context_ref: str, turn_id: str,
) -> dict | None:
    """轮次开场：认领「这一轮演的是哪一帧」，把 turn_id 写上去。

    必须在扣步之前、且**不管后面扣不扣步**都要做：免费轮（提醒 / 收尾）一步都不扣，
    收尾时却同样要出链——帧上没打标识就不知道该关哪一帧。

    按会话键认领（不是栈顶）：刺激到达时只摆帧不切帧，栈顶未必是这一轮要演的；
    consume_step 同样按会话键扣，三处口径一致。找不到归属就不认领（返回 None）——
    这一轮可能根本没有自己的帧（老路径 / 插件帧），收尾时也不该去关别人的。
    """
    stack = await _get_stack(db, agent_id)
    ref = (context_ref or "").strip()
    frame = next(
        (f for f in reversed(running(stack))
         if (f.get("context_ref") or "") == ref),
        None,
    )
    if frame is None:
        fallback = current(stack)
        if fallback is None or (fallback.get("context_ref") or "") not in ("", ref):
            return None
        frame = fallback
    turn.mark_turn(frame, turn_id)
    # 开场即占窗口：免费轮（提醒 / 收尾）一步都不扣，但确实在跑——
    # 只靠扣步置 RUNNING 的话，别的会话会在这一轮跑到一半时被唤醒，两个会话同时跑。
    frame["turn_state"] = turn.RUNNING
    await _save(db, agent_id, stack)
    return frame


async def end_turn_frame(
    db: AsyncSession, agent_id: int, *,
    turn_id: str = "", context_ref: str = "",
    code: str = "done_by_ai", reason: str = "", by: str = "ai",
) -> bool:
    """轮末归位：把**这一轮演的帧**从 running 收回（end_frames 的轮次入口）。

    先按 turn_id 找——它和扣步时写的是同一个标识，不靠推断。给了 turn_id 却找不到，
    说明这一轮的帧已经不在了（中途被切帧 / 已被别人出链）：直接返回，不拿别的凑。
    只有没给 turn_id（老路径 / 轻量调用）才退回会话键；连会话键都匹配不上时，
    只有当前帧也没有别的会话归属才关——关错一帧等于掐掉另一个会话的轮。

    返回是否真的关了一帧。
    """
    stack = await _get_stack(db, agent_id)
    live = running(stack)
    target = None
    if turn_id:
        target = next(
            (f for f in reversed(live) if (f.get("turn_id") or "") == turn_id),
            None,
        )
        if target is None:
            return False
    if target is None:
        ref = (context_ref or "").strip()
        if ref:
            target = next(
                (f for f in reversed(live) if (f.get("context_ref") or "") == ref),
                None,
            )
        if target is None:
            fallback = current(stack)
            if fallback is None or (fallback.get("context_ref") or "") not in ("", ref):
                return False
            target = fallback
    await end_frames(db, agent_id, [target], code=code, reason=reason, by=by)
    return True


# 本进程启动时间：用来识别「上一个进程留下的 running 帧」——重启后它们不可能真在跑。
_BOOT_TS = time.time()


def _frame_last_active_ts(frame: dict) -> float:
    """帧上最后一次活动的绝对时间（epoch 秒）；认不出就算 0（越早越可疑）。"""
    raw = frame.get("turn_started_at") or frame.get("last_active_at") or ""
    try:
        return datetime.fromisoformat(str(raw)).timestamp()
    except (TypeError, ValueError):
        return 0.0


async def recover_interrupted(db: AsyncSession, agent_id: int) -> list[dict]:
    """把**上一个进程**留下的 running 帧判为中断并出链（重启 / OOM / 强杀后的恢复）。

    判据：turn_state=running 且最后一次活动早于本进程启动——重启后没有任何线程在跑它们，
    它们只是「像在跑」的残影。不清理的话 active 被它们占着，新刺激永远排不上队
    （2026-11-25 线上：私信帧卡成 active+0 额度，群消息全不回）。

    出链走统一出口 by="platform"：会给对应会话写一条 cutoff，让下一个自己知道
    「上一段是平台重启中断的」，而不是莫名其妙发现自己在别处。
    """
    stack = await _get_stack(db, agent_id)
    stale: list[dict] = []
    for frame in stack:
        turn.ensure_fields(frame)
        if (frame["turn_state"] == turn.RUNNING
                and _frame_last_active_ts(frame) < _BOOT_TS):
            stale.append(frame)
    if stale:
        await end_frames(db, agent_id, stale, code="interrupted",
                         reason="平台重启，这一段被中断", by="platform")
    return stale


async def consume_step(db: AsyncSession, agent_id: int, n: int = 1,
                       context_ref: str | None = None,
                       turn_id: str = "") -> tuple[int, str]:
    """扣一步额度（step = 一次模型调用），返回 (剩余步数, 停下的原因)。

    这是「额度不创造」的执行侧落点（§4.4）：不够时先沿链向父帧借（每个父帧保留
    1 步，I3），链底也借不到才返回 0，调用方据此结束本轮。
    没有帧的 AI（老路径 / 插件帧）不限制，返回一个足够大的数。

    context_ref：**这一轮实际处理的会话**。额度必须记在它对应的帧上——
    只传 agent 时取的是「当前帧」，于是「在群 A 的画面里干活、扣群 B 帧的额度」，
    群 B 的步数被别人的消息吃掉（2026-11-25 线上：3 个群的刺激把私信帧的 15 步耗光）。
    找不到对应帧才退回当前帧（平台兜底，不能让这一轮没账可记）。
    """
    stack = await _get_stack(db, agent_id)
    live = running(stack)
    if not live:
        return 999, ""
    frame = None
    if context_ref:
        frame = next((f for f in reversed(live)
                      if (f.get("context_ref") or "") == context_ref), None)
        if frame is None:
            logger.debug(
                f"Agent({agent_id}) 会话 {context_ref} 没有帧，额度记到当前帧")
    if frame is None:
        frame = live[-1]
    turn.ensure_fields(frame)
    if turn.steps_left(frame) <= 0 and frame.get("turn_state") != turn.RUNNING:
        # 没有账的老帧：给一次初始额度，别把「没有账」当成「用完了」。
        # 正在跑的帧为 0 是**真用完**（等下一轮被 close），不能在这里补。
        frame[turn.STEPS_FIELD] = await _agent_step_limit(db, agent_id)
    need = n - turn.steps_left(frame)
    if need > 0:
        idx = stack.index(frame)
        for parent in reversed(stack[:idx]):
            if need <= 0:
                break
            if parent.get("status") == ENDED_STATUS:
                continue
            take = turn.borrow(need, parent)
            if take:
                turn.record_borrow(frame, parent, take)
                frame[turn.STEPS_FIELD] += take
                need -= take
    if turn.steps_left(frame) < n:
        # 被动出链：走统一出口（自动写 cutoff 告知下一个自己「这一轮怎么没的」）
        await end_frames(
            db, agent_id, [frame], code="steps_exhausted",
            reason="这一段因为本帧的步数用完了被平台结束",
            by="platform",
        )
        return 0, "本帧剩余步数已用完，上一帧也没有可借的"
    frame[turn.STEPS_FIELD] -= n
    frame["turn_state"] = turn.RUNNING
    # 打上本轮标识：收尾按它找回来（begin_turn 已经打过的话这里是同值覆盖）
    turn.mark_turn(frame, turn_id)
    # 每次扣步刷新「这轮还活着」的时间戳：重启后靠它区分「真在跑」与「上个进程的残影」
    frame["turn_started_at"] = datetime.now(timezone.utc).isoformat()
    await _save(db, agent_id, stack)
    return turn.steps_left(frame), ""


async def pop_state(
    db: AsyncSession, agent_id: int, target_frame_id: str = "",
) -> tuple[list[dict], str]:
    """结束当前帧；给了 target 就顺手把它拉到链尾。帧只出状态链，记录留在存储里。

    只动**当前这一帧**与**被拉起来的那一帧**：链上只有链尾在跑，没有"要被连带着放弃的中间层"，
    其他帧的顺序与状态一律不变。目标可以是已结束的帧（按 id 复活）。
    回到的那帧记 completed_handoff（刚完成啥 + 原文尾巴），摘要注入"回来的交接"。
    返回 (全量存储, 消息)。
    """
    db = _ensure_repo(db)
    if target_frame_id:
        frame = await pull_frame(db, agent_id, target_frame_id, leave=LEAVE_END)
        stack = await _get_stack(db, agent_id)
        if not frame:
            return stack, f"没找到状态帧 {target_frame_id}，当前帧没动"
        return stack, (f"已结束刚才那帧，回到 [{frame.get('type')}]: "
                       f"{frame.get('doing') or frame.get('why') or ''}")

    stack = await _get_stack(db, agent_id)
    live = running(stack)
    if not live:
        return [], "状态链为空，无需弹出"

    popped = live[-1]                     # 只弹当前这一帧
    popped["status"] = ENDED_STATUS       # 出状态链；记录留在存储里，等他以后交接
    turn.close(popped, code="done_by_ai")  # §4.3：剩余额度清零（主动出链，不补 cutoff）
    resume = resume_target(stack)         # 链尾自然落到它的前驱——就是拉取那一刻的来处
    if resume is not None:
        resume["status"] = "active"
        turn.resume(resume)
        touch(resume)
        resume["completed_handoff"] = {
            "type": popped.get("type"),
            "doing": (popped.get("doing") or popped.get("why") or "")[:200],
            "label": popped.get("label") or popped.get("context_ref") or "",
            "tail": popped.get("tail") or [],
        }

    await _save(db, agent_id, stack)
    await _auto_journal(db, agent_id, "pop", popped)

    logger.info(f"Agent({agent_id}) pop [{popped.get('type')}]({popped.get('id')})")
    if resume is not None:
        return stack, (f"已弹出 [{popped.get('type')}]，恢复到 [{resume.get('type')}]: "
                       f"{resume.get('doing', resume.get('why', ''))}")
    return stack, f"已弹出 [{popped.get('type')}]，状态链已空"


def _close_frame(stack: list[dict], frame: dict) -> None:
    """把一帧移出状态链（标记结束），并把回到的那层提为当前帧。

    只改 status：帧记录留在存储里，等他交接完后事才由 finish_frame 删。
    回到的那层不论原来是 paused（被压着）还是 suspended（会话切走了），此刻它就是当前会话，
    统一提为 active——否则会出现"状态链里一个 active 都没有"，摘要就没有当前帧可念。
    """
    frame["status"] = ENDED_STATUS
    turn.close(frame, code="done_by_ai")
    nxt = resume_target(stack)
    if nxt is not None:
        nxt["status"] = "active"
        turn.resume(nxt)
        touch(nxt)


async def close_state(
    db: AsyncSession, agent_id: int, frame_id: str = "",
) -> tuple[list[dict], str]:
    """关闭指定帧或当前帧：同样只出状态链（status=ended），**记录保留**。

    frame_id 为空时关当前帧。返回 (全量存储, 消息)。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)

    live = running(stack)
    if not live:
        return [], "状态链为空，无需关闭"

    frame = by_id(stack, frame_id) if frame_id else live[-1]
    if frame is None or not is_running(frame):
        return stack, f"未找到状态帧 {frame_id}"
    _close_frame(stack, frame)

    await _save(db, agent_id, stack)
    logger.info(f"Agent({agent_id}) close [{frame.get('type')}]({frame.get('id')})")
    return stack, f"已关闭状态帧 [{frame.get('type')}]"


async def finish_frame(db: AsyncSession, agent_id: int, frame_id: str) -> tuple[bool, str]:
    """他表态「这帧的后事办完了」→ **删帧**。这是帧唯一的删除点。

    为什么判据只有他能给：平台猜不出来（"连续几轮没提它"这类猜测，猜错就是静默丢状态）。
    只销不在状态链里的帧——正在跑的状态该用 close_state 关，不该被一纸交接单销掉。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    frame = by_id(stack, frame_id)
    if frame is None:
        return False, f"没找到状态帧 {frame_id}"
    if is_running(frame):
        return False, f"状态帧 {frame_id} 还在运行，先用 close_state 关掉它再交接"
    stack = [f for f in stack if f.get("id") != frame_id]
    await _save(db, agent_id, stack)
    logger.info(f"Agent({agent_id}) 帧后事交接完毕，销掉 [{frame.get('type')}]({frame_id})")
    return True, f"已销掉状态帧 [{frame.get('type')}]({frame_id})"


async def handover_snapshot(db: AsyncSession, agent_id: int) -> tuple[list[dict], list[dict]]:
    """待交接帧 + 当前帧上还没投递的代销告知（构建提示词那一步据此落历史）。

    读一次存储就够：待交接帧从全量里筛，代销告知挂在当前帧上。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    pend = retired(stack)
    cur = current(stack)
    notices = list((cur or {}).get("pending_notices") or [])
    return pend, notices


async def clear_pending_notices(db: AsyncSession, agent_id: int) -> int:
    """代销告知已经投成历史条目 → 清掉当前帧上的标记（账本里那份才是凭据）。"""
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    cur = current(stack)
    if cur is None or not cur.get("pending_notices"):
        return 0
    n = len(cur["pending_notices"])
    cur["pending_notices"] = []
    await _save(db, agent_id, stack)
    return n


async def list_states(db: AsyncSession, agent_id: int) -> list[dict]:
    """获取当前状态链（工具用）。"""
    db = _ensure_repo(db)
    return await _get_stack(db, agent_id)


async def get_state_stack_summary(db: AsyncSession, agent_id: int, max_chars: int | None = None) -> str:
    """获取状态链摘要文本（注入 prompt 用）。max_chars 默认 500（可被 agent 配置覆盖）。"""
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return ""
    return await render_state_summary(db, agent_id, stack, max_chars=max_chars)


async def render_state_summary(db: AsyncSession, agent_id: int, stack: list[dict],
                               max_chars: int | None = None,
                               budget_frame: dict | None = None) -> str:
    """按给定的状态链渲染摘要（当前帧 = 链里在跑的那帧）。

    为什么把渲染与"读库"分开：状态段收尾要把**那一段**的样子落进日志，链用的是换帧之前
    那一份快照（它 active 的正是被离开的帧）。若这里自己去读库，读到的是换帧之后的新帧，
    落下来的就成了下一段的样子。

    budget_frame：预算按哪一帧算，不给就按此刻的当前帧。
    """
    if max_chars is None:
        from sqlalchemy import text as _text
        row = (await db.execute(_text("SELECT state_stack_max_chars FROM agents WHERE id = :aid"),
                                {"aid": agent_id})).first()
        max_chars = int(row[0]) if row and row[0] else 500
    # 焦段归属每轮复述给 AI：它不必重新判断自己在哪些焦段里，也看得见当初怎么归的
    from app.services.agent import focus_service
    from app.utils.pure import focus as pure_focus

    top = stack[-1]
    foci = await focus_service.load(db, agent_id)
    focus_line = pure_focus.describe(foci, top.get("context_ref") or "",
                                     top.get("semantic_focus") or "")
    # 插件帧的预算每轮复述：AI 不必靠猜自己还能调几次、这小时还剩多少（普通对话返回空串）
    from app.services.agent import frame_budget

    budget_line = await frame_budget.describe(db, agent_id, frame=budget_frame)
    return format_state_stack_summary(stack, max_chars=max_chars,
                                      focus_line=focus_line, budget_line=budget_line)


async def frame_roster(db: AsyncSession, agent) -> str:
    """本会话该看到的帧清单：**一次给全**，之后只把「多了 / 结束了」补成账本条目。

    三档落位与提示词同一套口径（docs/dev/conversation_history.md）：
    - 清单是不变事实 → 固定块，字节在解锁点之间不动，放在稳定前缀之后、历史之前；
    - 帧的增删是事件 → 账本条目，投一次就够，解锁点随快照重写一起离场。

    为什么不放尾部读数：尾部每轮按未命中计价，而清单一动就是每轮都动。为什么不整段每轮
    重算：那等于每轮都改写历史之前的一块，后面整段前缀缓存全废。

    首次渲染（这一帧还没有清单）与解锁点之后（reset_frame_roster 清空）各重算一次全量。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent.id)
    top = current(stack) if stack else None
    live = running(stack) if stack else []
    if top is None or not live:
        return ""

    now = {str(f.get("id")): frame_ident(f) for f in roster_frames(stack) if f.get("id")}
    locked = str(top.get("roster_locked") or "")
    notified = dict(top.get("roster_notified") or {})
    if not locked:
        # 同一段会话的旧段留着清单：换了个帧实例不该把这块字节改写一遍。
        # 清单按会话（context_ref）继承，差集照常补——回到这段会话时，这段时间的增删会补给它
        ref = str(top.get("context_ref") or "")
        prev = next((f for f in reversed(stack)
                     if f is not top and str(f.get("context_ref") or "") == ref
                     and f.get("roster_locked")), None)
        if prev is not None:
            locked = str(prev.get("roster_locked") or "")
            notified = dict(prev.get("roster_notified") or {})
    # 第一次渲染：这一刻的集合就是那份清单，不必再补"多了谁"的条目
    first = not locked
    if first:
        locked = render_frame_roster(stack)
        notified = now
    added = [(fid, ident) for fid, ident in now.items() if fid not in notified]
    gone = [(fid, ident) for fid, ident in notified.items() if fid not in now]

    if added or gone:
        lines = [f"【状态帧】多了一个：{ident}（id={fid}），要进去用 enter_state。"
                 for fid, ident in added]
        lines += [f"【状态帧】{ident}（id={fid}）已经结束。"
                  for fid, ident in gone]
        # 直接落账本，不走 report_notice：那是留给插件写通知的公共入口，
        # 这条是平台在说"你的帧变了"，借它的口子以后两端语义会纠缠
        from app.services.history.context_sync import append_events
        from app.utils.pure.history import make_entry

        try:
            await append_events(db, agent, str(top.get("context_ref") or ""),
                                [make_entry("notice", "\n".join(lines),
                                            flags={"drop_on_unlock": True})])
        except Exception as e:  # noqa: BLE001 —— 条目补不上只影响这一次告知，不影响这一轮
            logger.warning("帧清单变更条目投递失败（不影响这一轮）: %s", e)

    if locked != str(top.get("roster_locked") or "") or now != notified:
        top["roster_locked"] = locked
        top["roster_notified"] = now
        await _save(db, agent.id, stack)
    return locked


async def reset_frame_roster(db: AsyncSession, agent_id: int) -> bool:
    """解锁点清掉清单：下一次请求按此刻的帧集合重算一份全量。

    清单与增量条目都在解锁点收尾（条目带 drop_on_unlock 自己离场），这里只管把清单作废。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    top = current(stack) if stack else None
    if top is None or (not top.get("roster_locked") and not top.get("roster_notified")):
        return False
    top["roster_locked"] = ""
    top["roster_notified"] = {}
    await _save(db, agent_id, stack)
    return True


async def set_frame_notes(db: AsyncSession, agent_id: int, context_ref: str, copies: list[dict]) -> list[dict]:
    """把「已投递到本会话的便签」写进当前帧，返回落地后的那份。

    只认当前帧 = 本会话：切换没走完时当前帧还是别的会话，硬写会把 A 的便签记到 B 头上。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack or str(stack[-1].get("context_ref")) != str(context_ref):
        return []
    stack[-1]["notes"] = copies
    await _save(db, agent_id, stack)
    return copies


async def read_frame_env(db: AsyncSession, agent_id: int, context_ref: str) -> tuple[bool, dict | None, dict | None]:
    """读取本会话的环境状态。

    返回 (established, locked, notified)：established 表示该会话是否已建立环境基线；
    locked 是写进前缀的那一份；notified 是已告知 AI 的那一份。会话帧不在当前帧时，
    三者依次为 False、None、None。

    只读会话那一帧：环境是这段会话的事实，一段会话只有一帧（身份 = context_ref，pure.frame_of），
    所以这里不做任何向后扫描。旧版本每轮新建一条帧、把锁留在更早那条上的存量数据，由迁移
    0109 把锁并到现帧上，读路径不再为那种形状留分支——兜底留在读路径上，等于每次读都要为一段
    已经修好的历史付费。

    当前帧没有锁就是尚未建立基线，调用方据此只记录、不通知——否则 AI 进入会话时会先收到
    一条并不存在的环境变更。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack or str(stack[-1].get("context_ref")) != str(context_ref):
        return False, None, None
    top = stack[-1]
    if "env_locked" in top or "env_notified" in top:
        return True, top.get("env_locked"), top.get("env_notified")
    return False, None, None


async def write_frame_env(db: AsyncSession, agent_id: int, context_ref: str, *,
                          locked: dict | None, notified: dict | None) -> bool:
    """写入本会话帧的环境字段，返回是否命中该会话帧。

    只认当前帧即本会话，理由与 set_frame_notes 相同：切换未完成时当前帧仍是别的会话，
    强行写入会把 A 的环境记到 B 名下。本函数不提交事务，以保证与通知条目同属一次提交。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack or str(stack[-1].get("context_ref")) != str(context_ref):
        return False
    stack[-1]["env_locked"] = locked
    stack[-1]["env_notified"] = notified
    await _save(db, agent_id, stack)
    return True


async def retire_frame_notes(db: AsyncSession, agent_id: int, note_ids: set[str]) -> int:
    """把各会话帧里这些便签副本标成「已撤下」（AI 删记录 / 清空时调用）。

    只加标记、不删副本：删了会让那段前缀少一块（缓存断），而且 AI 也看不出自己撤过什么。
    帧里的副本是"已经过户给这段会话"的那份，改它属于会话自己的事，所以放在本模块。
    """
    db = _ensure_repo(db)
    if not note_ids:
        return 0
    stack = await _get_stack(db, agent_id)
    hit = 0
    for frame in stack:
        for copy in (frame.get("notes") or []):
            if copy.get("id") in note_ids and not copy.get("retired"):
                copy["retired"] = True
                hit += 1
    if hit:
        await _save(db, agent_id, stack)
    return hit


async def mark_frame_notes_notified(db: AsyncSession, agent_id: int, note_ids: set[str]) -> int:
    """给撤销下的便签副本盖章「通知已发」——那条尾部通知只发一次（见 format_retired_notes_notice）。

    印章和通知在同一次构建里落库，所以断电/异常最多多发一次，不会漏发。
    """
    db = _ensure_repo(db)
    if not note_ids:
        return 0
    stack = await _get_stack(db, agent_id)
    hit = 0
    for frame in stack:
        for copy in (frame.get("notes") or []):
            if copy.get("id") in note_ids and not copy.get("notified"):
                copy["notified"] = True
                hit += 1
    if hit:
        await _save(db, agent_id, stack)
    return hit


async def release_active_frame_notes(db: AsyncSession, agent_id: int) -> int:
    """解锁（compact / clear）时丢掉本会话帧里的便签副本——便签（连同撤下通知）就此离开这段上下文。

    前缀本来就要在解锁时重建，所以此刻删不额外付缓存代价；锁定态绝不能碰它。
    只认对话帧（dm / group_chat）：AI 手动压的状态帧不代表会话，别误清。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack or stack[-1].get("type") not in ("dm", "group_chat"):
        return 0
    copies = stack[-1].get("notes") or []
    if not copies:
        return 0
    stack[-1]["notes"] = []
    await _save(db, agent_id, stack)
    logger.info(f"Agent({agent_id}) 解锁：丢掉会话帧上的 {len(copies)} 条便签副本")
    return len(copies)


async def frame_turn_context(
    db: AsyncSession, agent_id: int, context_ref: str, tail: list[str],
) -> str:
    """一轮开始时的状态帧记账（一次读 + 最多一次写），返回要注入提示词的一次性尾巴。

    1. 把本会话的最后几轮原文存进当前帧——它是「原文尾巴」的来源，切走时随交接带走；
    2. 取出并清空上一段对话留下的尾巴——临时性交接，只注入一轮，避免每轮重复喂。

    尾巴只在当前帧就是当前会话时才存：当前帧是别的会话（切换还没走完）时硬写会写错帧。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return ""

    top = stack[-1]
    dirty = False

    if tail and context_ref and str(top.get("context_ref")) == str(context_ref):
        if top.get("tail") != tail:
            top["tail"] = tail
            dirty = True

    # 一次性消费：handoff（切过来）优先，其次 completed_handoff（pop 回来）。
    # 判据是「有东西可讲」而不是「有原文」：插件帧被会话消息叫回来时没有原文，
    # 但「你刚才在刷 B 站」一样要交接（见 pure.state_stack.handoff_pending）。
    block = ""
    for key in ("handoff", "completed_handoff"):
        pending = top.get(key) or {}
        if not handoff_pending(pending):
            continue
        if not block:
            label = pending.get("from_label") or pending.get("label") or pending.get("from_context_ref") or ""
            reason = top.get("why") or ""
            doing = pending.get("doing") or pending.get("from_doing") or ""
            block = format_handoff_tail(label, pending.get("tail") or [], reason=reason, doing=doing)
        # 消费标记：原文尾巴被收走，交接本身也不再算"待讲"（下一轮不再重复注入）。
        # 字段留着——状态摘要还要靠 from_doing/doing 显示「← 从[刷 B 站]来」。
        pending.pop("tail", None)
        pending["consumed"] = True
        top[key] = pending
        dirty = True

    if dirty:
        await _save(db, agent_id, stack)
    return block


async def current_scene(db: AsyncSession, agent_id: int) -> dict:
    """当前这一轮所在的场景（当前帧），一次读链把经历投递要的三样一起给出。

    场景 = **帧**的 context_ref，不是会话键：插件帧、世界帧都是自己的一段，
    「我在哪儿干过什么」要按帧算。主站会话帧的 context_ref 与会话键同值，
    所以群聊/私信取到的就是 group:1 / 40_90。

    返回 `{context_ref, type, label, handoff}`；`handoff` 是还没被消费的交接
    （判据与 frame_turn_context 同一口径，见 pure.state_stack.handoff_pending），
    空 dict 表示不是刚切过来。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return {}
    top = stack[-1]
    handoff: dict = {}
    for key in ("handoff", "completed_handoff"):
        pending = top.get(key) or {}
        if handoff_pending(pending):
            handoff = {
                "from_context_ref": str(pending.get("from_context_ref") or ""),
                "from_label": str(pending.get("from_label") or ""),
                "from_type": str(pending.get("from_type") or ""),
                "why": str(top.get("why") or ""),
            }
            break
    return {
        "context_ref": str(top.get("context_ref") or ""),
        "type": str(top.get("type") or ""),
        "label": str(top.get("label") or ""),
        "handoff": handoff,
    }


# ═══════════════════════════════════════════════════════════
# 会话帧自动维护（2026-08-09）：聊天即情景
# ═══════════════════════════════════════════════════════════

def _park_when_called_elsewhere(prev: dict) -> str:
    """被会话消息顶下来的那一帧，该以什么状态留着。

    会话帧之间来回切是 "suspended"：它们仍然算在状态链里（链上排队，pop 回来就是它）。
    插件帧 / AI 自己压的任务帧不一样——它们是用完就出状态链的一段，插件预建时也是
    ENDED_STATUS（park_frame）。留成 suspended 会让状态链里挂着一堆"未完成"的帧，
    状态摘要每轮都要念「另有 N 帧未完成」。出集合不等于销毁：帧记录还在存储里，
    enter_state 会把它复活（pull_frame 支持 ended 复活）。
    """
    prev["status"] = "suspended" if prev.get("type") in ("dm", "group_chat") else ENDED_STATUS
    return prev["status"]


async def ensure_active_frame(
    db: AsyncSession, agent_id: int,
    conv_type: str, context_ref: str,
    title: str, actor_name: str,
) -> None:
    """
    确保当前帧 = 当前会话（**只给 AI 自己的动作**，消息路径不要调）。

    消息到达走 attach_stimulus：系统把帧摆进链、记未读，去不去由 AI 自己 pop 过来
    （docs/dev/frame_turn_lifecycle.md §7.3）。谁从消息路径调这个函数，就等于替 AI
    决定去留——世界帧被群消息拖走就是这么发生的。

    聊天是一个情景：AI 切换会话时自动记录「我去干什么 / 我干了什么 /
    回去接着干什么」，切回时带交接摘要，使 AI 在任何会话都能感知手头的事。

    - 当前帧已是本会话：不动（同一会话继续）
    - 链上有本会话挂起帧：拉到链尾恢复 active，写 completed_handoff
      （📝 刚完成：刚才在别的会话干了什么）
    - 链上没有、但存储里有这个会话的帧（出过链、或一直沉睡）：**拉起原来那条**——帧 id
      不变，环境锁、帧清单、便签副本、原文尾巴原样还在。消息是外界带来的，不是他自己切帧，
      没有理由把这段会话的状态清零重来（帧 id 还是闹钟、计划板记着的长期指针）
    - 这段会话从没建过帧：旧当前帧挂起（保留其 why/doing），push 新帧
    - 当前帧是插件帧 / AI 自己压的帧：**也切回本会话**（插件帧出状态链、记录留着，
      说话的人不等你刷完）

    最后一条是 2026-11-01 改的：以前对「非会话帧」不干预，于是 AI 在插件帧里时，
    群里来消息会在插件帧里被处理——日志按状态分桶会落进插件桶，经历也会记成插件场景，
    而那个回合实际是在回群里的人。有人在会话里叫你，你就回到那个会话；插件帧出状态链（status=ended，记录留着），
    想去再 enter_state 就能复活（帧上有 doing，不上锁）。

    注：超配额不触发回复时也会调用（帧记录「有人找过」），
    AI 切回其他会话时通过摘要感知未处理的消息。
    """
    db = _ensure_repo(db)
    if conv_type not in ("dm", "group_chat"):
        return
    stack = await _get_stack(db, agent_id)

    conv_label = "私信" if conv_type == "dm" else "群"

    # 当前帧已是当前会话：不动——但只认**还在运行**的帧。弹掉的帧（ended）留在数组里当记录，
    # 拿它当"还在这个会话"会让这个会话从此再也压不出帧：状态链一直空着，
    # 之后的每轮既没有状态身份（日志全落「无状态」）也没有交接摘要。
    top = stack[-1] if stack else None
    if top is not None and is_running(top) and top.get("context_ref") == context_ref:
        return

    label = f"{conv_label}「{title}」"
    prev = current(stack)
    # 这段会话的帧可能还在存储里、却不在链上（他 pop 回了上一层，或早先被弹出去）。
    # 消息是外界带来的，不是他自己切帧：把原来那条拉起来就行，不要另建一条——帧 id 是
    # 闹钟、计划板记着的长期指针，换人等于让它们指向空气；环境锁、帧清单、便签副本、
    # 原文尾巴也都挂在那一条上。出链只是它这会儿没在跑，不等于这个状态没了。
    frame = frame_of(stack, context_ref)
    # 待交接（retired）的帧也照拉：它是"平台让他收尾"，不是"这段会话没了"，
    # 复活不动记录，后事照旧由 pending_notices 投递
    revived = frame is not None and not is_running(frame)

    if frame is not None:
        # 回到这一段会话：把「刚离开那段对话」的尾巴挂上，回来瞬间才知道刚才在别处说到哪
        if prev is not None and prev is not frame:
            _park_when_called_elsewhere(prev)
            frame["completed_handoff"] = {
                "type": prev.get("type"),
                "doing": prev.get("doing"),
                "label": prev.get("label") or prev.get("context_ref") or "",
                "tail": prev.get("tail") or [],
            }
        frame["status"] = "active"
        frame["label"] = label
        frame["why"] = (f"由于外界环境改变（{actor_name}在这个会话里说话），替他拉起这一帧"
                        if revived else f"收到{actor_name}的消息")
        frame["doing"] = f"在{conv_label}「{title}」中回复{actor_name}"
        # 外部消息是刺激：重置这一帧的额度（§4.1）。系统通知不走这里。
        turn.new_stimulus(frame, await _agent_step_limit(db, agent_id))
    else:
        # 这个会话从没有过帧：建一条（handoff 写在新帧上——渲染读当前帧）
        frame = make_state_frame(
            type_=conv_type,
            context_ref=context_ref,
            label=label,
            why=f"收到{actor_name}的消息",
            doing=f"在{conv_label}「{title}」中回复{actor_name}",
        )
        if prev is not None:
            _park_when_called_elsewhere(prev)
            frame["handoff"] = _left_conversation(prev)
        turn.new_stimulus(frame, await _agent_step_limit(db, agent_id))
        stack.append(frame)

    touch(frame)
    await _save(db, agent_id, stack)


async def _window_room(
    db: AsyncSession, agent_id: int, stack: list[dict], frame: dict,
) -> tuple[bool, dict | None]:
    """窗口内是否还有空位；返回 (有空位, 链)。窗口与 due_frames 共用同一份链口径。"""
    window_chain = await _load_chain(db, agent_id)
    if window_chain is None:
        window_ids = [
            str(f.get("id") or "")
            for f in reversed(running(stack))
        ][:state_chain.DEFAULT_MAX_ACTIVE]
        max_active = state_chain.DEFAULT_MAX_ACTIVE
    else:
        window_ids = state_chain.executing_frames(window_chain)
        max_active = int(window_chain.get("max_active") or state_chain.DEFAULT_MAX_ACTIVE)
    occupied = [
        f for f in running(stack)
        if f.get("id") != frame.get("id")
        and str(f.get("id") or "") in window_ids
        and turn.ensure_fields(f).get("turn_state") == turn.RUNNING
    ]
    return len(occupied) < max_active, window_chain


async def record_stimulus(
    db: AsyncSession, agent_id: int,
    conv_type: str, context_ref: str,
    title: str, actor_name: str, summary: str = "",
) -> dict:
    """记录一次外部消息：更新会话帧与最后刺激，**不唤醒、不占执行窗口**。

    唤醒判定未通过时调用（免打扰且非 @、屏蔽、静音、意愿不足等）。帧保持挂起，
    未读、步数与 turn_state 不变，窗口泵不会因为这条记录把帧拉起来。消息本身仍在
    会话历史与 pending 消息里；下一次真正唤醒时照常看到。
    """
    db = _ensure_repo(db)
    if conv_type not in ("dm", "group_chat"):
        return {}
    stack = await _get_stack(db, agent_id)
    conv_label = "私信" if conv_type == "dm" else "群"
    label = f"{conv_label}「{title}」"
    now = datetime.now(timezone.utc).isoformat()
    frame = frame_of(stack, context_ref)
    if frame is None:
        frame = make_state_frame(
            type_=conv_type, context_ref=context_ref, label=label,
            why=f"{actor_name}在{conv_label}「{title}」里找你",
            doing=f"{conv_label}「{title}」里有人在等你",
            status="suspended",
        )
        stack.append(frame)
    else:
        running_frame = is_running(frame)
        if not running_frame:
            frame["status"] = "suspended"
            frame["why"] = f"收到{actor_name}的消息"
            frame["doing"] = f"在{conv_label}「{title}」中回复{actor_name}"
        frame["label"] = label
    frame["last_stimulus"] = {
        "actor": actor_name, "summary": (summary or "")[:200], "at": now,
    }
    touch(frame)
    await _save(db, agent_id, stack)
    return frame


async def attach_stimulus(
    db: AsyncSession, agent_id: int,
    conv_type: str, context_ref: str,
    title: str, actor_name: str, summary: str = "",
) -> dict:
    """已通过唤醒判定：把帧摆进链并尝试占用执行窗口。

    调用方先完成唤醒判定（与回复决策共用同一份 DND / 提及口径）；未通过时调用
    record_stimulus 只记录，不占窗口。与 ensure_active_frame 的分界
    （docs/dev/frame_turn_lifecycle.md §7.3）：那个是「他自己切帧/进世界」，这个是「外界找他」。

    - **空闲**（没有一轮在跑）：挂帧就是唤醒——这一帧直接成为当前帧，调用方照常跑这一轮；
    - **忙**（已有帧在 running）：只挂到链上对应位置、记未读并告知，**不拉起**——能拉起
      几帧归链的并发窗口（max_active）管，直接拉起会突破并发。正在跑的那一轮不被打断。

    帧已在链上就原地记号（不新建、不换 id：闹钟与计划板记着的长期指针不能换人），
    已结束的复活成挂起。返回那一帧：`status == "active"` = 这次挂帧唤醒了它；
    `suspended` = 窗口被占、只记了未读（调用方不该再为它烧一轮）。
    """
    db = _ensure_repo(db)
    if conv_type not in ("dm", "group_chat"):
        return {}
    stack = await _get_stack(db, agent_id)
    prev = current(stack)
    conv_label = "私信" if conv_type == "dm" else "群"
    label = f"{conv_label}「{title}」"
    now = datetime.now(timezone.utc).isoformat()
    limit = await _agent_step_limit(db, agent_id)
    stimulus = {
        "actor": actor_name, "summary": (summary or "")[:200], "at": now,
    }

    frame = frame_of(stack, context_ref)
    if frame is not None and prev is not None and frame.get("id") == prev.get("id"):
        # 他就在这一段里：消息本来就该在这一轮处理，不算「别处有人找」；额度照样重置。
        # 但「当前帧」不等于「有一轮在跑」：这一帧也可能是挂起等着（窗口其实空着）。
        # 挂起就是没人处理，来了消息就该唤醒并认领未读——否则它永远停在 suspended，
        # 下一条消息继续被记未读（2026-11-26 修完轮末归位后实测）。
        # 先记旧状态再重置：new_stimulus 会把 turn_state 置成 running，之后就看不出
        # 这一帧原来是不是挂起等着了（读晚了就永远判成「正在跑」，未读一直挂着）。
        was_running = turn.ensure_fields(frame).get("turn_state") == turn.RUNNING
        turn.new_stimulus(frame, limit)
        frame["last_stimulus"] = stimulus
        if not was_running:
            frame["status"] = "active"
            frame["unread"] = 0
            frame["waiting_since"] = ""
        await _save(db, agent_id, stack)
        return frame
    if frame is None:
        frame = make_state_frame(
            type_=conv_type, context_ref=context_ref, label=label,
            why=f"{actor_name}在{conv_label}「{title}」里找你",
            doing=f"{conv_label}「{title}」里有人在等你",
            status="suspended",
        )
        stack.append(frame)
    else:
        frame["status"] = "suspended"     # 结束过的帧复活：记录与 id 都不动
        frame["label"] = label
        if not frame.get("doing"):
            frame["doing"] = f"{conv_label}「{title}」里有人在等你"
    turn.new_stimulus(frame, limit)     # 刺激落在这一帧：步数额度恢复（§4.1）
    frame["last_stimulus"] = stimulus

    # 「窗口满」= 窗口内已经有 max_active 帧在跑。不是「有没有另一帧在 running」——
    # 那个写法等于把窗口写死成 1，max_active 调大也拉不起第二帧。
    # 链上挂着别的会话的帧、却没有任何轮在跑时窗口是空的，照样唤醒——
    # 2026-11-25 线上就是把「链上有帧」误判成忙，群消息全被压成未读、永远不回复。
    has_room, window_chain = await _window_room(db, agent_id, stack, frame)
    if has_room:
        # 空闲：挂帧就是唤醒——链上没有一轮在跑，这一帧直接成为当前帧。
        # 唤醒就该把未读认领掉：这一轮正在处理它们，摘要里再挂「有 N 条未读」只会误导
        # （2026-11-25：群 81 已经在跑，unread 还写着 32）。
        frame["status"] = "active"
        frame["unread"] = 0
        frame["waiting_since"] = ""
        await _save(db, agent_id, stack)
        logger.info(f"Agent({agent_id}) 收到刺激并唤醒：{label}")
        return frame
    # 真挂起时三态必须是 open：留着 running 的话，它和正在跑的那一帧长得一样，
    # 下一条消息判「忙」就会把这条等着被唤醒的帧也算进去——几个会话互相以为对方在跑，
    # 谁都不被唤醒（2026-11-26 修轮末归位后实测）。
    turn.suspend(frame)
    frame["unread"] = int(frame.get("unread") or 0) + 1
    frame["waiting_since"] = frame.get("waiting_since") or now

    # 帧上链，但**不夺链尾**：链尾是正在跑的那一帧，这条只是挂上链等着。
    # 先挂链并把链尾还给原来那帧，再交给 _save 兜底对账（它只 append 没节点的帧）
    chain = window_chain if window_chain is not None else await _ensure_chain(db, agent_id, stack)
    await _chain_attach(db, agent_id, chain, str(frame.get("id") or ""))
    if prev is not None:
        prev_node = state_chain.node_of_frame(chain, str(prev.get("id") or ""))
        if prev_node is not None:
            await _chain_move_tail(db, agent_id, chain, prev_node)
            frame["status"] = "suspended"
    await _save(db, agent_id, stack)
    logger.info(
        f"Agent({agent_id}) 收到别处刺激：{label}（未读 {frame.get('unread')} 条）"
        f"，窗口被占（[{(prev or {}).get('id')}] 在跑），只挂帧记未读")
    return frame


async def wake_parked_frame(db: AsyncSession, agent_id: int, context_ref: str) -> dict:
    """窗口轮转：把链上等待的帧唤醒为当前帧，不重置步数额度（§4.1）。

    与 attach_stimulus 的区分：这里处理的是已经挂着未读的帧，泵按链序轮到它，
    不重复发刺激。窗口仍被占时原样返回，调用方看到 status != active 就不开跑。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    frame = frame_of(stack, context_ref)
    if frame is None or not is_running(frame):
        return {}
    turn.ensure_fields(frame)
    if frame["turn_state"] == turn.RUNNING:
        return frame
    has_room, _chain = await _window_room(db, agent_id, stack, frame)
    if not has_room:
        return frame
    frame["status"] = "active"
    frame["unread"] = 0
    frame["waiting_since"] = ""
    turn.resume(frame)
    touch(frame)
    await _save(db, agent_id, stack)
    logger.info(f"Agent({agent_id}) 窗口轮转唤醒：{frame.get('label') or context_ref}")
    return frame


async def dismiss_stimulus(db: AsyncSession, agent_id: int, context_ref: str) -> bool:
    """续跑时判定不该唤醒：清掉未读与未完成的轮，避免泵重复拉起同一帧。"""
    stack = await _get_stack(db, agent_id)
    frame = frame_of(stack, context_ref)
    if frame is None or not is_running(frame):
        return False
    turn.ensure_fields(frame)
    if frame["turn_state"] == turn.RUNNING:
        return False
    frame["unread"] = 0
    frame["waiting_since"] = ""
    frame["turn_state"] = turn.CLOSED
    if frame.get("status") == "active":
        frame["status"] = "suspended"
    await _save(db, agent_id, stack)
    return True


async def release_wake(
    db: AsyncSession, agent_id: int, frame_id: str, *, reason: str = "",
) -> bool:
    """回收一次没有实际开跑的唤醒：帧回到挂起、未读清零，释放执行窗口。"""
    stack = await _get_stack(db, agent_id)
    frame = by_id(stack, frame_id)
    if frame is None or not is_running(frame):
        return False
    turn.ensure_fields(frame)
    if frame["turn_state"] != turn.RUNNING:
        return False
    frame["turn_state"] = turn.CLOSED
    frame["status"] = "suspended"
    frame["unread"] = 0
    frame["waiting_since"] = ""
    await _save(db, agent_id, stack)
    logger.info(
        f"Agent({agent_id}) 回收未开跑的唤醒：{frame.get('label') or frame_id}"
        + (f"（{reason}）" if reason else ""))
    return True


async def release_wake_for_context(
    db: AsyncSession, agent_id: int, context_ref: str, *, reason: str = "",
) -> bool:
    """按会话回收还没开跑却被标成 running 的帧；已出链或未唤醒时不是它的责任。"""
    stack = await _get_stack(db, agent_id)
    frame = frame_of(stack, context_ref)
    if frame is None:
        return False
    turn.ensure_fields(frame)
    if frame["turn_state"] != turn.RUNNING:
        return False
    return await release_wake(db, agent_id, str(frame.get("id") or ""), reason=reason)


async def touch_active_frame(db: AsyncSession, agent_id: int) -> None:
    """记一次"这个状态被调用了"（决策调用也走这里）。

    last_active_at 是容量超限时挑「最久没被调用」的依据，所以口径必须是**调用**而不是创建时间：
    一个刚建的会话帧可能就是当前帧，而一个天天在用的老会话帧不该因为建得早被挂起。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    top = current(stack)
    if top is None:
        return
    touch(top)
    await _save(db, agent_id, stack)


async def bump_frame_call_count(db: AsyncSession, agent_id: int, calls: int = 1) -> None:
    """LLM 每次调用后：agent 总计数 +1；当前帧 call_count +1 并做情感衰减
    （mood homeostasis——情感随该状态自己的调用次数回归基线），同时刷新 last_active_at。"""
    db = _ensure_repo(db)
    from sqlalchemy import text as _text
    # agent 总计数
    await db.execute(
        _text("UPDATE agents SET llm_call_count = llm_call_count + :c WHERE id = :aid"),
        {"c": calls, "aid": agent_id},
    )
    # 当前帧计数 + 情感衰减 + 刷新"最后一次调用"
    stack = await _get_stack(db, agent_id)
    top = current(stack)
    if top is not None:
        top["call_count"] = int(top.get("call_count") or 0) + calls
        # 小时 / 天两个桶跟着这一调用一起记：帧预算（插件帧）靠它判"这一小时/今天用了几次"
        from app.utils.pure import frame_usage as _usage

        top["usage"] = _usage.bump(top.get("usage"), calls)
        if top.get("emotion"):
            top["emotion"] = decay_emotion(top["emotion"], calls)
        touch(top)
        await _save(db, agent_id, stack)


async def update_active_emotion(db: AsyncSession, agent_id: int, update) -> dict:
    """更新当前帧情感（情感工具用）：增量（"+0.2"）/ 完整向量 / 概括词。
    无 active 帧时写 agent 级情感暂存（context_ref="" 的隐式帧不存在则忽略）。"""
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return {}
    top = stack[-1]
    top["emotion"] = apply_emotion_update(top.get("emotion") or {}, update)
    top["emotion_text"] = ""  # 向量化后清文字（摘要优先显示向量）
    await _save(db, agent_id, stack)
    return top["emotion"]


async def set_active_emotion_text(db: AsyncSession, agent_id: int, text: str) -> None:
    """设置当前帧文字心情（未向量化模式）。"""
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return
    stack[-1]["emotion_text"] = text[:100]
    await _save(db, agent_id, stack)


async def get_active_emotion(db: AsyncSession, agent_id: int) -> dict:
    """读当前帧情感（向量 + 文字），供注入/展示。"""
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return {}
    top = stack[-1]
    return {
        "emotion": top.get("emotion") or {},
        "emotion_text": top.get("emotion_text") or "",
        "source_emotion": top.get("source_emotion") or {},
        "call_count": top.get("call_count") or 0,
    }


async def get_current_frame(db: AsyncSession, agent_id: int) -> dict | None:
    """当前运行的那帧（当前帧，归一化后 stack[-1] 就是它）；没有帧返回 None。"""
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    return current(stack) if stack else None


async def get_active_frame_tools(db: AsyncSession, agent_id: int) -> tuple[list[str] | None, list[str] | None]:
    """读当前帧的工具/技能白名单（None = 不隔离，保持全局）。

    世界帧（type=world）不看帧上存的字段，而是**现算**：基础集 + 该世界当前颁布的技能
    （见 services/world/world_frame_service）。世界后来颁布了新技能，下一轮就能用；
    帧上冻一份旧清单会让 AI 处于「清单里有、工具列表里调不动」。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    if not stack:
        return None, None
    top = stack[-1]
    world_id = world_id_of(top)
    if world_id is not None:
        # 按这个 AI 的绑定类型过滤（与群聊注入技能同一口径）：多给一条他调不动的，
        # 就是"清单里有、工具列表里没有"的那种困惑
        from app.services.world.world_frame_service import (
            world_frame_tools, world_frame_tools_for,
        )
        agent = (await db.execute(
            select(Agent.id, Agent.user_id).where(Agent.id == agent_id))).first()
        if agent is None:
            return world_frame_tools(world_id), None
        return await world_frame_tools_for(db, agent, world_id, top.get("world_role")), None
    return top.get("tools"), top.get("skills")


async def park_frame(db: AsyncSession, agent_id: int, frame: dict) -> None:
    """放一条**沉睡帧**进存储：落库后它进历史区，当前帧不动。

    与 push_state 的唯一区别是"要不要成为当前帧"：预建世界帧不该把他从现在所在的地方
    拽走（那正是他现在在做的事）。容量闸照常走 _save——帧位是全局预算，预建同样占用。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    frame["status"] = ENDED_STATUS
    # 沉睡帧 = 预建好、等着他进去的一帧：清单里要列出来，否则他不知道有它
    frame["dormant"] = True
    stack.append(frame)
    await _save(db, agent_id, stack)


async def mark_dormant(db: AsyncSession, agent_id: int, frame_id: str) -> bool:
    """把一帧标成"预建好、等着进去"的沉睡帧（插件 switch=False 复用旧帧时用）。

    进了状态链的帧不标：它已经是他的现在，不是等着进去的选项。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    frame = by_id(stack, frame_id)
    if frame is None or is_running(frame) or frame.get("dormant"):
        return False
    frame["dormant"] = True
    await _save(db, agent_id, stack)
    return True


async def update_frame(db: AsyncSession, agent_id: int, frame_id: str,
                       updates: dict, *, allow: tuple[str, ...] = FRAME_TEXT_FIELDS) -> dict | None:
    """就地改写一帧的内容（不动当前帧、不动链、不碰身份）。

    默认可写集合是 FRAME_TEXT_FIELDS。身份字段改不了是有意的：帧 id 是闹钟/插件记着的
    长期指针，type/context_ref 决定它属于哪段会话——换身份得走 push / restore。
    allow 只给已知的例外用（插件帧刷 tools / skills 白名单），调用方别拿它绕身份字段。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)
    frame = by_id(stack, frame_id)
    if frame is None:
        return None
    frame.update({k: v for k, v in (updates or {}).items()
                  if k in allow and v is not None})
    await _save(db, agent_id, stack)
    return frame


async def current_context(db: AsyncSession, agent_id: int,
                          fallback_group_id: int | None = None) -> dict:
    """AI 现在在哪（群）：本次回复所在的群 + 状态链里最近的群会话，按新鲜度去重。

    只回答"他手上有哪些群"。世界在哪儿不在这里：世界帧自己回答（world_frame_service.active_world），
    命令也不再需要群——两处各扫一遍帧正是「通道群」那层耦合的来源，已经收掉了。
    """
    groups: list[int] = [int(fallback_group_id)] if fallback_group_id is not None else []
    for frame in reversed(running(await _get_stack(db, agent_id))):
        ref = str(frame.get("context_ref") or "")
        if not ref.startswith("group:"):
            continue
        try:
            group = int(ref.split(":", 1)[1])
        except ValueError:
            continue
        if group not in groups:
            groups.append(group)
    return {"group_ids": groups}


async def persist_last_task_as_state(
    db: AsyncSession, agent_id: int, last_task: str,
    group_id: int | None, context_ref: str = "",
) -> None:
    """
    end_turn 兜底：状态链为空但有 last_task 时，自动 push 一个帧。
    防止 AI 在做的事在下次激活时丢失。
    """
    db = _ensure_repo(db)
    stack = await _get_stack(db, agent_id)

    if not stack and last_task:
        frame = make_state_frame(
            type_="group_chat" if group_id else "dm",
            context_ref=context_ref or (f"group:{group_id}" if group_id else ""),
            why=last_task[:200],
            doing=last_task[:200],
        )
        stack.append(frame)
        await _save(db, agent_id, stack)
        logger.info(f"Agent({agent_id}) 自动 push（end_turn 兜底）: {last_task[:50]}")


# ═══════════════════════════════════════════════════════════════
# P4: workspace 自动联动
# ═══════════════════════════════════════════════════════════════

async def _auto_journal(db: AsyncSession, agent_id: int, action: str, frame: dict) -> None:
    """push/pop 时自动写 JOURNAL。非致命——失败静默忽略。"""
    db = _ensure_repo(db)
    try:
        from app.services.agent.workspace_service import get_workspace_file, set_workspace_file
    except ImportError:
        return

    try:
        existing = await get_workspace_file(db, agent_id, "journal") or ""
        ts = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        type_ = frame.get("type", "?")
        doing = frame.get("doing", "")
        why = frame.get("why", "")

        if action == "push":
            entry = f"## {ts}\n切换 [{type_}]: {why or doing}\n"
            if frame.get("todo"):
                entry += f"- TODO: {frame['todo']}\n"
        else:
            entry = f"## {ts}\nEND [{type_}]: {doing} | 状态: 完成\n"

        sep = "\n---\n" if existing else ""
        await set_workspace_file(db, agent_id, "journal", entry + sep + existing)
    except Exception:
        pass


async def _auto_todo(db: AsyncSession, agent_id: int, frame: dict) -> None:
    """push 时自动追加 TODO 项。非致命——失败静默忽略。"""
    db = _ensure_repo(db)
    if not frame.get("todo"):
        return
    try:
        from app.services.agent.workspace_service import get_workspace_file, set_workspace_file
    except ImportError:
        return

    try:
        existing = await get_workspace_file(db, agent_id, "todo") or ""
        type_ = frame.get("type", "?")
        todo = frame["todo"].strip().replace("\n", "; ")
        new_line = f"- [ ] [{type_}] {todo}\n"
        await set_workspace_file(db, agent_id, "todo", new_line + existing)
    except Exception:
        pass
