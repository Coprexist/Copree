"""
上下文压缩服务

当 _tool_call_loop 中的消息列表增长到接近模型上下文窗口时，
自动压缩中间消息为摘要，保留 system prompt（维持 prompt cache 命中）
和最近 N 条消息。

压缩策略：
- 保留 messages[0]（system prompt）—— 不变动以最大化 prompt cache 命中
- 保留 messages[-K:]（最近 K 条消息，默认 5）
- 中间部分 → 调用 LLM 生成摘要
- 摘要以 system 角色注入到 system prompt 之后
"""

import logging
import re
from typing import NamedTuple, Optional

from app.ai.llm_request import LlmRequest
from app.repositories.memory_repo import MemoryRepository, SQLAlchemyMemoryRepository
from app.utils.pure.model_window import DEFAULT_CONTEXT_WINDOW
from sqlalchemy.ext.asyncio import AsyncSession
logger = logging.getLogger(__name__)

def _ensure_repo(db_or_repo):
    """兼容旧调用：传入 AsyncSession 时包装为 SQLAlchemyMemoryRepository。"""
    if isinstance(db_or_repo, AsyncSession):
        return SQLAlchemyMemoryRepository(db_or_repo)
    return db_or_repo


# 上下文窗口的唯一来源：按模型取（认不出退回保守默认）——见 utils/pure/model_window.py
# （以前是个全局常量，1M 的模型也按 128K 触发，等于把大窗口白扔）
# 压缩阈值：达到窗口的 N% 时触发压缩（管理员可覆盖，DB 配置优先）
COMPRESSION_THRESHOLD = 0.60
# 压缩目标（管理员可覆盖）：压完的目标地板 = 触发值 × 这个比例
COMPRESSION_TARGET_MAX = 0.20
# 压缩后至少保留的最近消息数
DEFAULT_KEEP_LAST_N = 20
# 压缩用摘要的最大 token 数（摘要正文预算；思考已显式关闭，见 _request_summary）
SUMMARY_MAX_TOKENS = 1500
# 首答为空时的重试预算：思考关不掉的第三方模型/超长 prompt 仍可能把预算吃满，
# 留一次"加大预算重试"，别让用户看到"LLM 返回空摘要"
SUMMARY_RETRY_MAX_TOKENS = 6000
# messages 总数低于此值不压缩
MIN_MESSAGES_FOR_COMPRESSION = 8
# 冷路径的第二道门槛：自上次压缩以来的增量，单位为 token，管理员可覆盖。
#
# 需要的理由：压缩后的地板约 7.5K。历史只涨到 18K 时距 T_idle（128K 窗口下约 25.6K）仍差一半，体积门槛
# 不会触发，而这段增量在缓存过期后每次唤醒都要按未命中计费。
#
# 10K 取自实测（2026-12-13，近 30 天内间隔 12 小时以上的 17 个样本）：增量 p50 = 10.8K、
# p75 = 62K。取 p50 表示只有空档期增长超过一屏对话才压缩一次；取值再低会让每次空档都为
# 数千 token 执行一次摘要（摘要输出约 1.5K）。
COMPACT_INCREMENT_TOKENS = 10_000

# 压缩指令：追加在**同一份已拼好的上下文**末尾，不把待压内容重新拼成一段。
# 前缀缓存按字节匹配。把内容重新拼成一段，请求开头每次不同，命中率为 0。
# 2026-12-13 实测（agent 49 / 1_120，350 条上下文）：
#   切段重拼  输入 37202 tok，命中 0      → 全价
#   复用前缀  输入 44072 tok，命中 43904  → 等效成本约为前者 1/8
# 复用前缀时请求包含 system（人格、场景、当前任务），模型据此判断哪些内容需要保留；
# 重拼后的请求没有 system，模型无法判断上下文归属。
COMPACT_INSTRUCTION = (
    "以上是我们此前的完整对话。现在请把它压缩成一段摘要，直接输出摘要正文，不要调用任何工具。"
    "摘要需要包含：讨论过的话题、你执行过的关键操作与结果、做出的决定、还没完成的事项。"
)


class CompressionThresholds(NamedTuple):
    """四档阈值——三个比例从热阈值推出，增量是**独立的 token 绝对值**，见 §6。

    前三个同量纲（占上下文窗口的比例），增量不是：它的量纲是 token 数，回答的是
    「涨了多少才值得再压一次」，与窗口大小无关。放进同一个对象是为了只有一个读取入口
    （get_compression_thresholds），不是为了让它们能互相换算。
    """

    post: float  # T_post：压完能落到多小的地板（摘要 ≤ 热阈值 × COMPRESSION_TARGET_MAX）
    idle: float  # T_idle：久未活跃（缓存经济）触发线，取在 (T_post, T_hot) 内部
    hot: float   # T_hot：热触发线，到了必须压（不压迟早爆窗口）
    increment: int = COMPACT_INCREMENT_TOKENS  # 冷路径的增量门槛（token 绝对值）


# T_idle 在 [T_post, T_hot] 上的插值系数 = 1/6：T_post 取热阈值的 20%，于是 T_idle 落在窗口的
# 20%（12% + 0.8 × 1/6），128K 下约 25.6K。
#
# 2026-12-13 从 1/e（29.7%）下调：压完的地板约 12%，29.7% 要空档里涨到地板的 2.5 倍才触发，
# 而冷路径每漏一次，下一次唤醒就按整段前缀付未命中——省下来的正是这段增量。1/6 把触发点压到
# 地板的 1.7 倍。**它不是推导结论**，定盘星是 cached_tokens 实测；系数落在 (0, 1) 内就自动满足
# T_post < T_idle < T_hot——贴 T_post 等于每次闲置都白跑一遍压缩，贴 T_hot 就退化成只有一个阈值。
IDLE_THRESHOLD_FRACTION = 1 / 6


def _fraction(percent, *, default: float, lo: int, hi: int) -> float:
    """百分比配置 → 0-1 系数：空值/越界一律回默认（配置写错不能变成「永不压缩」）。"""
    try:
        value = int(percent)
    except (TypeError, ValueError):
        return default
    if value < lo or value > hi:
        logger.warning(f"压缩配置 {value} 越界（应在 {lo}-{hi}），回退默认 {round(default * 100)}")
        return default
    return value / 100.0


def _increment(tokens, *, default: int, lo: int = 1_000, hi: int = 200_000) -> int:
    """增量门槛（token 绝对值）配置 → int：空值/越界回默认。

    与比例旋钮用两套校验：它的量纲是 token，写 60 不可能是「60%」，只会是「60 token」——
    那样每次唤醒都压，等于关掉所有门槛。所以小于一次摘要的输出量、或大过窗口的，都回默认。
    """
    try:
        value = int(tokens)
    except (TypeError, ValueError):
        return default
    if value < lo or value > hi:
        logger.warning(f"增量门槛 {value} 越界（应在 {lo}-{hi} token），回退默认 {default}")
        return default
    return value


def compression_thresholds(hot: float, *, idle_fraction: float = IDLE_THRESHOLD_FRACTION,
                           post_fraction: float = COMPRESSION_TARGET_MAX,
                           increment: int = COMPACT_INCREMENT_TOKENS) -> CompressionThresholds:
    """由热阈值 + 两个系数推出三档，外加一个独立的增量门槛。

    系数是**参数**不是全局状态：默认值由常量给（1/6、20%、10K），配置值由
    get_compression_thresholds 读库后传进来——纯函数保持可测，也没有「谁先跑谁生效」的污染。
    """
    post = hot * post_fraction
    return CompressionThresholds(
        post=post, idle=post + idle_fraction * (hot - post), hot=hot,
        increment=int(increment),
    )


# 中文（CJK/假名/全角）与其它字符的 token 密度差 2~3 倍：一律按 4 字符/token 会把
# 中文 prompt 低估约 2.7 倍，阈值该触发时不触发（世界 AI 实测单轮顶到 17 万 token）
_CJK_RE = re.compile(r"[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")
_CJK_CHARS_PER_TOKEN = 1.5   # DeepSeek 中文约 1.5 字符/token
_OTHER_CHARS_PER_TOKEN = 4   # 英文/数字/JSON 约 4 字符/token


def _message_text(m: dict) -> str:
    """一条消息里真正进 payload 的文本：role + content + reasoning_content + tool_calls。

    两处都不能漏：tool_calls 的 arguments 常常是整份文件内容；reasoning_content
    （思考模式要求回传）实测占长请求的两三成——漏算它估算就永远偏低。
    """
    parts = []
    for key in ("role", "content", "reasoning_content"):
        val = m.get(key)
        if isinstance(val, str):
            parts.append(val)
    for tc in m.get("tool_calls") or []:
        fn = (tc or {}).get("function") or {}
        parts.append(str(fn.get("name") or ""))
        parts.append(str(fn.get("arguments") or ""))
    return "".join(parts)


def estimate_tokens(messages: list[dict]) -> int:
    """粗略 token 估算：中文按 1.5 字符/token，其余按 4 字符/token。

    比"总字符数 / 4"准得多（中英混排实测误差 ~5%），且不需要 tiktoken 依赖。
    旧实现一律 /4，对中文 prompt 低估约 2.7 倍——阈值迟迟不触发，
    等发现时单轮已经顶到 17 万 token。
    """
    total_chars = 0
    cjk_chars = 0
    for m in messages:
        text = _message_text(m)
        total_chars += len(text)
        cjk_chars += len(_CJK_RE.findall(text))
    other_chars = total_chars - cjk_chars
    return int(cjk_chars / _CJK_CHARS_PER_TOKEN + other_chars / _OTHER_CHARS_PER_TOKEN)


async def get_compression_thresholds(db) -> CompressionThresholds:
    """读配置 → 四档阈值（**唯一入口**：调用点不再自己乘系数、也不再各读一次配置）。

    四列都可空：空 = 用常量默认；越界也回默认。idle 系数必须落在 (0, 1) 内，否则退回 1/6
    ——贴 0/1 两端就退化成没有冷阈值（docs/dev/conversation_history.md §6）。
    增量那一列量纲不同（token 数），有自己的一对上下界，见 _increment。
    """
    db = _ensure_repo(db)
    hot, post_fraction, idle_fraction = COMPRESSION_THRESHOLD, COMPRESSION_TARGET_MAX, IDLE_THRESHOLD_FRACTION
    increment = COMPACT_INCREMENT_TOKENS
    try:
        from sqlalchemy import select
        from app.models.conversation_log import ConversationLogConfig
        row = (await db.execute(select(
            ConversationLogConfig.compression_threshold,
            ConversationLogConfig.compress_target_percent,
            ConversationLogConfig.idle_threshold_percent,
            ConversationLogConfig.compact_increment_tokens,
        ).where(ConversationLogConfig.id == 1))).one_or_none()
        if row:
            hot = _fraction(row[0], default=hot, lo=1, hi=100)
            post_fraction = _fraction(row[1], default=post_fraction, lo=1, hi=99)
            idle_fraction = _fraction(row[2], default=idle_fraction, lo=1, hi=99)
            increment = _increment(row[3], default=increment)
    except Exception as e:
        logger.warning(f"读取压缩配置失败，用默认值: {e}")
    return compression_thresholds(
        hot, idle_fraction=idle_fraction, post_fraction=post_fraction, increment=increment,
    )


def should_compress(
    messages: list[dict],
    context_window: int = DEFAULT_CONTEXT_WINDOW,
    threshold: float = COMPRESSION_THRESHOLD,
    min_messages: int = MIN_MESSAGES_FOR_COMPRESSION,
) -> bool:
    """判断是否需要压缩上下文"""
    if len(messages) < min_messages:
        return False
    estimated = estimate_tokens(messages)
    return estimated >= int(context_window * threshold)


def should_compact_by_increment(
    messages: list[dict],
    base_tokens: int,
    increment: int = COMPACT_INCREMENT_TOKENS,
    min_messages: int = MIN_MESSAGES_FOR_COMPRESSION,
) -> bool:
    """增量门槛：当前体积 − 上次压缩后的体积 ≥ increment。

    base_tokens = 上次压缩留下的 after_tokens；没有基准（从未压缩、或老段没有这一列）
    就按 0 算——那确实意味着整份上下文都是压缩之后新增的。
    冷却期不在这里判：与体积门槛共用同一个「12h 没被唤醒」的前置条件。
    """
    if len(messages) < min_messages:
        return False
    if increment <= 0:
        return False
    return estimate_tokens(messages) - max(int(base_tokens or 0), 0) >= increment


def cold_compaction_due(
    messages: list[dict],
    *,
    context_window: int,
    thresholds: "CompressionThresholds",
    base_tokens: int,
) -> bool:
    """冷路径该不该压：**体积**到 T_idle，或**自上次压缩涨够**增量门槛。

    两条门槛都只是在回答「压了划不划算」；「现在压安不安全」由调用点判
    （12h 没被唤醒 → 缓存早已过期，压完那一次冷读本来就是躲不掉的）。
    规则写在这里而不是散在两个 if 里：口径一变，测试跟着这条函数走。
    """
    return should_compress(
        messages, context_window=context_window, threshold=thresholds.idle
    ) or should_compact_by_increment(messages, base_tokens, increment=thresholds.increment)


def _not_compressed(messages: list[dict], reason: str) -> dict:
    """未压缩（无需压缩 / 摘要失败）时的统一统计形状。

    成功路径的字段这里全给齐（compressed_count=0、ratio=0），
    调用方只需看 compressed，不必再对缺失字段做 `get(k, 0)` 兜底。
    """
    tokens = estimate_tokens(messages)
    n = len(messages)
    return {
        "compressed": False,
        "reason": reason,
        "before_count": n,
        "after_count": n,
        "compressed_count": 0,
        "before_tokens": tokens,
        "after_tokens": tokens,
        "compression_ratio_pct": 0,
    }


async def _request_summary(
    request,
    *,
    api_base_url: str,
    api_key: str | None,
) -> tuple[str, dict]:
    """摘要调用（唯一入口）：显式关思考 + 首答为空就加大预算重试一次。

    返回 (摘要正文, 该次请求的 usage)。usage 是**真实数**：压缩输入多大（prompt_tokens）、
    命中多少（cached_tokens）、摘要本身多大（completion_tokens）都在里面，调用方必须落库，
    不许再用 estimate_tokens 冒充（2026-12-13 用户口径：能拿到真数的一律用真数）。

    **为什么必须显式关思考**（2026-09-17 用户报"上下文压缩失败：摘要生成失败: LLM 返回空摘要"）：
    DeepSeek v4 默认就思考，思考 token 与正文抢**同一个** max_tokens 预算。实测同一份 22k tokens
    的压缩输入：budget=800 → completion=800/reasoning=800/finish_reason=length/content 空；
    显式 `thinking: disabled` 后 reasoning=0、几十个 token 就出摘要。
    """
    from app.ai.llm import chat_completion   # 延迟导入：避免 ai.llm ↔ services 循环

    # 压缩是「同一份上下文 + 末尾一条指令」的一次普通调用：请求体从本轮请求派生，不自己拼。
    # 拼一份的结果是请求指纹变了、前缀缓存不认（2026-12-13 实测：自带参数时命中 0~6%）。
    last = ""
    for budget in (SUMMARY_MAX_TOKENS, SUMMARY_RETRY_MAX_TOKENS):
        response = await chat_completion(
            **request.with_max_tokens(budget).request_body(),
            api_base_url=api_base_url,
            api_key=api_key,
        )
        summary = (response.get("content") or "").strip()
        if summary:
            return summary, dict(response.get("usage") or {})
        last = f"finish_reason={response.get('finish_reason')}, completion={((response.get('usage') or {}).get('completion_tokens'))}"
        logger.warning(f"上下文压缩：摘要为空（max_tokens={budget}, {last}）→ 加大预算重试")
    raise ValueError(f"LLM 返回空摘要（{last}）")


def split_for_compression(
    messages: list[dict], keep_system: bool = True, keep_last_n: int = DEFAULT_KEEP_LAST_N
) -> tuple[int, int]:
    """把消息切成「保留的头 + 待压缩的中间 + 保留的尾」，返回 (start_idx, end_idx)。

    **顺序约定：调用方给的列表必须是正序（旧 → 新）**，所以"保留最后 N 条"就是
    保留**最新的** N 条。2026-09-25 的事故就是这条约定被破坏：群/私聊历史当时按
    新→旧注入，压缩于是吃掉了最新的那几条（包括触发消息），AI 看不到当轮的消息，
    只能回上一条（用户实测"答上一条"漂移）。
    """
    start_idx = 1 if (keep_system and messages and messages[0].get("role") == "system") else 0
    return start_idx, max(start_idx, len(messages) - keep_last_n)


async def compress_messages(
    messages: list[dict],
    api_base_url: str,
    api_key: str,
    model: str,
    keep_system: bool = True,
    keep_last_n: int = DEFAULT_KEEP_LAST_N,
    request=None,
    segment_ref: str = "",
) -> tuple[list[dict], dict]:
    """
    压缩消息列表。

    参数:
        messages: 当前消息列表
        api_base_url: LLM API 地址
        api_key: API 密钥
        model: 压缩用的模型（建议用工作模型）
        keep_system: 是否保留第一条 system 消息
        keep_last_n: 保留最近 N 条消息
        request: 本轮请求基座（LlmRequest）；给了就派生，没给才按 model 造一个兜底
        segment_ref: 折叠原文的段号（调 compress_messages 前由调用方生成并存好原文）；
                     非空时摘要里会告诉 AI 用 expand_context 回看原话

    返回:
        (new_messages, stats) — 压缩后的消息列表和统计信息
    """
    original_count = len(messages)
    original_tokens = estimate_tokens(messages)

    # 确定保留范围
    start_idx, end_idx = split_for_compression(
        messages, keep_system=keep_system, keep_last_n=keep_last_n
    )

    if end_idx <= start_idx:
        # 没有可压缩的内容
        logger.info(f"上下文压缩跳过：无可压缩消息（total={original_count}, keep_last={keep_last_n}）")
        return messages, _not_compressed(messages, "无可压缩消息")

    # 中间部分需要压缩
    messages_to_compress = messages[start_idx:end_idx]
    logger.info(
        f"上下文压缩：总消息 {original_count} 条，"
        f"压缩中间 {len(messages_to_compress)} 条，"
        f"保留后 {keep_last_n} 条，"
        f"估算 token: {original_tokens}"
    )

    # 压缩请求 = 同一份已拼好的上下文前缀 + 一条指令（见 COMPACT_INSTRUCTION 的实测数据）
    compact_payload = messages[:end_idx]
    if compact_payload and compact_payload[-1].get("role") == "assistant" \
            and compact_payload[-1].get("tool_calls"):
        # 半截工具轮后面不能直接接 user：截掉这一条（它还没产出结果，本来也不该进摘要）
        compact_payload = compact_payload[:-1]
    compression_messages = [*compact_payload, {"role": "user", "content": COMPACT_INSTRUCTION}]

    base = request or LlmRequest(model=model)
    try:
        summary, usage = await _request_summary(
            base.with_prompt(compression_messages),
            api_base_url=api_base_url, api_key=api_key,
        )
    except Exception as e:
        logger.error(f"上下文压缩失败（LLM 摘要调用出错）: {e}")
        return messages, _not_compressed(messages, f"摘要生成失败: {e}")

    # 组装新消息列表
    new_messages = []
    if keep_system and messages and messages[0].get("role") == "system":
        new_messages.append(messages[0])  # system prompt 不变，保持 cache 命中

    # 注入摘要消息（system 角色，放在 system prompt 之后）
    summary_content = f"[上下文摘要 — 以下是之前对话的压缩版本]\n{summary}"
    if segment_ref:
        # 指路必须指向真实存在的工具：曾经这句写的是「用 expand_context 可展开」，
        # 而那个工具根本没实现（2026-11-25 发现），等于骗 AI 去撞 UNKNOWN_TOOL。
        summary_content += (
            f"\n\n（这一段折叠了 {len(messages_to_compress)} 条原文，"
            f'要看原话调用 expand_context(segment_id="{segment_ref}")）'
        )
    summary_msg = {"role": "system", "content": summary_content}
    new_messages.append(summary_msg)

    # 保留最近 N 条
    new_messages.extend(messages[end_idx:])

    new_tokens = estimate_tokens(new_messages)
    # 三个量分开，不许混（2026-12-13 定的口径）：
    #   ①压缩输入 = 这次请求的 prompt_tokens（真数）
    #   ②摘要本身 = 这次请求的 completion_tokens（真数）
    #   ③压缩后整份上下文 = 下一次真实调用的 prompt_tokens（当下没有，只能估）
    before_tokens = int(usage.get("prompt_tokens") or original_tokens)
    summary_tokens = int(usage.get("completion_tokens") or 0)
    compression_ratio = round((1 - new_tokens / max(before_tokens, 1)) * 100)

    stats = {
        "compressed": True,
        "before_count": original_count,
        "after_count": len(new_messages),
        "compressed_count": len(messages_to_compress),
        "before_tokens": before_tokens,
        "summary_tokens": summary_tokens,
        # after_tokens 是估算：它是"压缩后整份上下文"的体积，只有下一次真实调用才报得出来。
        # 标记成 estimated，别让它冒充真账。
        "after_tokens": new_tokens,
        "after_tokens_estimated": True,
        "compression_ratio_pct": compression_ratio,
        "summary_length": len(summary),
        # 这次调用的真实 usage：压缩输入/命中/摘要全在里面，调用方负责落库
        "usage": usage,
        # 摘要文本本身：解锁点要拿它写账本条目（不留的话账本重写只能写空摘要）
        "summary": summary,
    }

    logger.info(
        f"上下文压缩完成：{original_count} → {len(new_messages)} 条消息，"
        f"输入 {before_tokens} tok（命中 {int(usage.get('cached_tokens') or 0)}）、"
        f"摘要 {summary_tokens} tok；之后体积约 {new_tokens}（估算，等下一次真实调用）"
    )

    return new_messages, stats


def inline_compress(
    messages: list[dict],
    keep_system: bool = True,
    keep_last_n: int = DEFAULT_KEEP_LAST_N,
    segment_ref: str = "",
) -> tuple[list[dict], dict]:
    """
    内联压缩——不调 API，直接截断中间消息，复用前缀保持 cache 命中。

    策略：
    - 保留 system prompt + 已有摘要
    - 保留最近 N 条消息
    - 中间消息用一条 system note 替代
    """
    original_count = len(messages)
    original_tokens = estimate_tokens(messages)

    if original_count <= keep_last_n + 2:
        return messages, {"compressed": False, "reason": "消息太少无需压缩"}

    # 保留：system prompt + 摘要类消息（role=system 且非第一条）
    head = []
    tail_start = max(1, original_count - keep_last_n)

    if keep_system and messages and messages[0].get("role") == "system":
        head.append(messages[0])

    # 保留中间的 system 消息（已有的摘要）
    for m in messages[1:tail_start]:
        if m.get("role") == "system" and "摘要" in m.get("content", ""):
            head.append(m)

    # 截断提示：段号非空才指路，否则只报事实（指一个取不回的段号比不指路更糟）
    compressed_count = tail_start - len(head)
    if compressed_count > 0:
        hint = (f'。要看原文调用 expand_context(segment_id="{segment_ref}")'
                if segment_ref else "。")
        head.append({
            "role": "system",
            "content": f"[上下文压缩] 中间 {compressed_count} 条消息已折叠{hint}",
        })

    # 拼接
    new_messages = head + messages[tail_start:]
    new_tokens = estimate_tokens(new_messages)

    logger.info(
        f"内联压缩：{original_count} → {len(new_messages)} 条，"
        f"token {original_tokens} → {new_tokens}"
    )

    return new_messages, {
        "compressed": True,
        "inline": True,
        "before_count": original_count,
        "after_count": len(new_messages),
        "before_tokens": original_tokens,
        "after_tokens": new_tokens,
        # 没调模型也要给账本一个交代（同一句文案，别再写一遍）
        "summary": head[-1]["content"] if compressed_count > 0 else "",
    }
