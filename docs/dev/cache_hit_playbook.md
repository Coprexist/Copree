# 缓存命中：怎么查、怎么读、什么在断它

> **定位**：前缀缓存的可观测性手册。机制与不变式在 [能力懒加载](./capability_lazy_loading.md)、
> [会话历史与前缀缓存](./conversation_history.md)、[帧、锁与重建点](./frame_lifecycle.md)；
> 本文只回答三件事：数据在哪、数字怎么读、断在哪里算正常。

---

## 1 一句话结论

**tools 全量放末尾不是问题**（实测 miss 中位 1,510 token，工具全量约 1.8 万 token）。
命中率的低点全部来自「前缀重建点」：新会话首轮、compact、前缀段被编辑、空轮记账。

---

## 2 数据在哪

| 位置 | 内容 | 粒度 |
|---|---|---|
| `ai_conversation_logs.token_usage` | 每轮 `prompt_tokens` / `cached_tokens` / `completion_tokens` / `api_calls` | 一轮一条（含整轮工具轮累加） |
| `usage_daily` | 同上的按天累计 | 天 × AI × 模型 |
| `app/utils/pure/llm_usage.py` | 各家 usage 归一：`prompt_tokens_details.cached_tokens` → 顶层 `cached_tokens` → `prompt_cache_hit_tokens` | 唯一入口 |
| `app/utils/pure/cache_stats.py` | 命中率口径：`cached_tokens / prompt_tokens`（**cached 是 prompt 的子集**，分母不能用 total） | 唯一入口 |

---

## 3 查询片段

```sql
-- 单次调用明细（看断点在哪）
select id, created_at, agent_id,
       (token_usage->>'prompt_tokens')::int as p,
       (token_usage->>'cached_tokens')::int as c
from ai_conversation_logs
where token_usage is not null and (token_usage->>'prompt_tokens')::int > 5000
order by id desc limit 50;

-- 按天分布
select created_at::date as d,
       count(*) filter (where (token_usage->>'prompt_tokens')::int > 0) as valid,
       avg((token_usage->>'cached_tokens')::float / nullif((token_usage->>'prompt_tokens')::int, 0)) as hit
from ai_conversation_logs
where created_at >= now() - interval '14 days'
group by 1 order by 1;
```

**统计时必须排除 `api_calls = 0`** 的行（见 §8 缺口一）。

---

## 4 基线（2026-11-29 实测）

| 指标 | 数值 |
|---|---|
| 累计调用 / prompt / cached | 9,080 次 / 4.102 亿 / 3.795 亿 |
| **累计命中率** | **92.5%** |
| 最近 465 次有效调用的中位 | **97.9%** |
| miss 中位 / 均值 | **1,510** / 8,390 token |
| ≥98% 的调用占比 | 48.2% |

日常轮次的 miss 就是「本轮新消息 + 工具段变化」，量级一两千 token。

---

## 5 数字怎么读

**看 miss 的绝对值，不看命中率百分比。**

同一个 AI，日常轮 miss ≈ 1,500；compact 那一轮 9.9%（6,528 / 66,228）——少的不是「浪费」，
而是分母里大部分是这一轮**新建**的内容（折叠摘要、能力变更通知、tools 段）。实测对照：

| index | compact 前（586 条） | compact 后（26 条） | 相同？ |
|---|---|---|---|
| 0 | system 主提示 14,277 字符 | 完全一样 | ✅ 命中的就是它 |
| 1 | 「状态帧」125 字符 | 「能力变更通知」6,284 字符 | ❌ |
| 2 | 「在群聊…」27 字符 | 「能力变更通知」987 字符 | ❌ |
| 3 | 「【想起】…」50 字符 | 「[上下文压缩] 565 条消息已折叠」 | ❌ |

**compact 后的命中上限就是 system[0]**，因为从 index 1 起历史本身已被改写。一次重建费 ≈ 6 万全价，
换来之后每轮只 miss 1–2k——这是交易，不是故障。

---

## 6 四类重建点

| 类型 | 特征 | 能否避免 |
|---|---|---|
| **新会话首轮** | 与上一次调用的公共前缀只有 0–1,600 字符 | 不能（没有可命中的前缀） |
| **compact / 折叠** | 出现 `[上下文压缩]`、`[上下文摘要]`，或消息数骤降 | 设计如此 |
| **前缀段被编辑** | 断点落在 system 内某一字符 | 已由 `locked()` 拦住（见 §7） |
| **空轮记账** | `api_calls = 0`、`prompt_tokens = 0` | 是记账缺陷，统计时排除 |

实测 2026-11 的 12 条 <80% 调用里：新会话首轮 5 条、compact 5 条、system 被编辑 2 条。

---

## 7 为什么「改提示词」现在不断缓存

两条链路各管一半：

1. **版本与文本分开**：`llm._versioned_personality` 返回 `(source, eff_personality)`。
   - `source` 是源标识（`agent-prompt-{id}` / 覆盖源），**不随文本变化** → 冻结键不变；
   - `eff_personality` 是**锁到该状态（会话）的生效文本**，compact 才换。
2. **前缀按输出锁定**：`app/ai/prefix.py` 的 `SECTIONS` 规定每一段的档位——
   `personality` / `tools` / `injected_skills` 是 `source`（有版本、变更走【能力变更通知】账本条目）；
   `core_identity` / `protocol` 是 `locked`（无版本源，靠快照保证字节不动）。
   `locked()` 命中快照就直接返回旧字节；`guard()` 在发出前核对，任何绕过都会抛 `PrefixDrift`。

所以：**用户在前端改人设 → 只投一条变更通知，AI 本轮看到旧正文 + 通知；下次 compact 才换。**

---

## 8 已知缺口（按优先级）

1. **空轮也落日志**：`api_calls = 0` 的轮次仍写一条全 0 的 `token_usage`（实测最近 600 条里 135 条）。任何按日志算命中率的人都会被稀释，必须手动排除 → 应单独标记或不写。
2. **本地模型记账为 0**：兼容端点不返回 usage 时 `prompt/cached` 全 0（例：`Qwen3-4B`，`api_calls=19` 却全 0），用量与命中率都是黑洞。
3. **能力变更通知插在 index 1**：compact 后这两条共 7,271 字符，位置从「125 字符的状态帧」变成大块，全价重算且之后每轮跟着走。按既定口径它是「事件」，应作为账本条目追加在历史之后。
4. **缺一条复验用例**：2026-11-21 的 49.8%（断点在插入的「## 你的平台」）属 `locked` 档，理论上只应在会话首见时生效；现行 `locked()` 已覆盖，但还没有一次真实改动后的复验。

---

## 9 怎么验证一次改动断没断缓存

1. 改前发一句，记下 `cached_tokens`（≈ system[0] 的 token，通常几千）；
2. 改完立刻再发一句：
   - 仍是几千、稳定不变 → 没断（改动只落了通知）；
   - 掉到几百甚至 0 → 断了，说明有路径绕过了 `locked()`（`guard()` 应该已经抛错，先看日志里有没有 `PrefixDrift`）。
