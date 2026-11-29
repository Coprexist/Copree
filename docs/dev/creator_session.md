# 创建助手的会话模型

> **单一来源**：创建助手（创建 AI 页面里帮你填表的那位）的会话怎么存、上下文怎么拼、
> 什么时候压缩。
>
> 实现：`backend/app/services/creator/agent_creator_service.py`
> + `backend/app/services/creator/creator_llm.py`（凭证）
> + `backend/app/services/chat_compact.py`（压缩，与群世界共用）。
> 表：`agent_creation_messages`（消息）、`agent_creation_drafts`（草稿）。

## 一、它是填写人，不是被创建的那个 AI

这条决定了下面所有设计。它的 system 里**没有**人设、记忆、经历——那些属于被创建的 AI，
不属于帮用户填表的人。system 只讲：它是谁（把想法变成创建表单）、字段手册、工具用法、
输出约定。

所以：

- 它不扮演某个角色，也不该被当成「那个 AI 小时候」；
- 用户换一个草稿，上下文完全另起（草稿之间不共享）；
- 表单内容是**用户与它的最新状态**，不是它的人设记忆。

## 二、会话存储：一行一条，不是每轮存整段

照抄群视界机器人（`world_chat_messages` 那一套），而不是「每轮把整段对话存成快照」。
字段与概念对照（后人对照两份代码时按这张表找）：

| 群世界机器人 | 创建助手 | 说明 |
|---|---|---|
| `world_chat_messages` | `agent_creation_messages` | 一行一条；`reasoning` 只展示，不进上下文 |
| `world.config.chat_summaries` | `agent_creation_drafts.summary` | 压缩摘要正文 |
| `world.config.chat_summary_bounds` | `agent_creation_drafts.summary_boundary_id` | 摘要覆盖到的最后一行 |
| `role="ai"` | `role="assistant"` | 同一件事，叫法不同 |
| `role="tool"` 不进上下文 | `role="tool"` **进**上下文 | 唯一有意的分歧，见 §四 |
| `role="note"` 不进上下文 | `role="note"` 投影成 system | 平台记的表单变更要给它看 |

## 三、上下文怎么拼

```mermaid
flowchart LR
    A["恒定 system<br/>它是谁 / 字段手册 / 输出约定"] --> B["summary<br/>（若有，覆盖到边界）"]
    B --> C["边界之后的全部消息<br/>只追加，不滑窗"]
    C --> D["本轮用户消息"]
    D --> E["【当前状态 · 以此为准】<br/>表单快照 + 最近变更"]
```

三条不变量：

1. **前缀只增不减**。不用「最近 N 条」：那个窗口每轮往前移一格，请求体的开头每轮都不同，
   prompt 缓存整段失效。边界只在 compact 时前移一次，期间历史只追加，共同前缀稳定。
2. **会变的东西放末尾**。表单快照每填一个字段就变，进 system 等于每轮让整段前缀失效；
   放进本轮末尾的状态块，只让尾巴变。
3. **system 里绝不放表单快照**。它同时会破坏第 1 条与第 2 条。

状态块由 `build_state_block()` 生成：表单 JSON、当前档位、最近变更、以及一句
「与你上面历史里的旧状态不一致时，一律以此为准」——历史里那句话当时是对的，现在不是。

## 四、工具消息要重放（与群世界唯一的分歧）

群世界的 AI 把结论写进正文，工具结果只是过程，所以不进上下文。创建助手查的是**人设资料**，
原文本身就是要用的材料——用户明确要求「能看到他自己填写的历史和搜索到的内容」。

于是 `to_context_messages()` 按 OpenAI 的 `tool_calls` 结构把 assistant 行与紧跟的 tool 行
**配对重放**，内容不截断。两条防御：

- 悬空的 tool 行（压缩边界或中断留下的）直接丢——带着它发请求会被 API 400；
- 历史里的 `arguments` 可能是吐到一半的片段，收敛成 `{}` 再重放，只丢一次调用的参数，
  不连累本轮所有消息。

`reasoning` 永不进上下文：重放既贵又会带偏下一轮。

## 五、什么时候压缩

```mermaid
stateDiagram-v2
    [*] --> 活跃
    活跃 --> 压缩: 用户退出创建页（keepalive）
    活跃 --> 压缩: 距上轮超过 6 小时（下轮开始时）
    活跃 --> 压缩: 手动调 /compact
    压缩 --> 活跃: 边界前移，历史只剩保留窗口
```

压缩复用 `services/chat_compact.py`（群世界的 `/compact` 与 `compact_context` 同一份），
口径一致：可压 = 保留窗口之外的部分，旧摘要一并喂进去合并——否则这次压缩等于把更早的历史抹掉。

边界切在**整行**上：assistant 行与它后面的 tool 行必须一起进或一起出，否则重建出来的历史
会有一半配对。

退出时压缩为什么用 `keepalive`：用户关掉页面就是关掉，普通 fetch 会被浏览器掐断。
这只影响「什么时候压」，不影响正确性——压不掉的话，下轮开始还会发现「距上轮超过 6 小时」再压一次。

摘要生成失败不阻断压缩：退回规则摘要。丢掉的是细节，压不掉的是整段历史，后者更糟。

## 六、导入资料怎么进来

从聊天记录导入时，草稿挂一个 `import_sessions.id`（`draft.import_id`）：

- **system 里只放摘要与统计**（`import_sessions.brief()`），不放正文；
- 详情按需检索：挂了 `import_id` 才多给一个 `search_import(keyword, from_at, to_at, role)` 工具；
- 导入段的**投影**在 apply 时一次写好（口径见 [聊天记录导入](./chat_import.md) §三之四），
  投影的文件同步水位一并前移到这段末尾——否则下一次 `sync_dm_history` 会把整段又原样补一遍，
  前面全白做。

## 七、存量数据

旧路径把每轮整段快照写进 `ai_conversation_logs`（`conversation_type="creator"`）。
迁移 `0141` 把每个草稿的**最新一条**快照拆进新表：`system` 跳过、无回复的 `tool_call` 丢弃、
空 assistant 不落行；幂等（该草稿已有消息行则跳过）。

旧日志**不删**，作为回滚余地；`downgrade` 只删新结构。新路径不再写日志表——那是日志，
不是上下文；用量改由 `accumulate_usage_daily` 记。

## 八、自检清单（改这块之前先过一遍）

- [ ] 新的可变信息放在**本轮末尾**，不是 system；
- [ ] 没有引入按轮滑动的窗口（会断缓存）；
- [ ] 工具行的配对与悬空丢弃仍然成立；
- [ ] compact 之后 `summary` 与 `boundary` 仍然成对（少一样就当没有摘要，退回全量）；
- [ ] `tests/test_creator_memory.py` 里「两轮请求体逐字节比」仍然过——那条用例是
      「前缀稳定」的唯一证据，不是靠读代码觉得稳。
