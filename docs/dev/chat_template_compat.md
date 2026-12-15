# 按对端 chat 模板适配消息结构

**一句话**：system 怎么摆由这条通道自己声明；声明来自探测、预设或手选，请求侧只读这条结论。

本文覆盖请求侧的两类适配：**system 消息的摆放**（模板要求）与**本地通道（本机 / 内网自建推理服务，`is_local_endpoint()` 为真）的思考开关、输出上限**（请求方言）。渲染器差异、模型能力与传输层不在本文范围。

## 背景问题

2026-11-22 辰天反馈：llama.cpp `--jinja` 加载 Qwen3 接 Copree，AI 完全无法回复，
服务端每轮 500：

```
Jinja Exception: System message must be at the beginning.
```

根因：Copree 为了前缀缓存把"这一轮才知道"的信息全部作为 system 追加在对话末尾
（`llm.py` 共 16 处）。Qwen 的 chat template 把"system 只能在第一条"写成硬校验
（`raise_exception`），llama.cpp 照模板渲染就抛异常。

**同一个模型，不同渲染器表现完全不同**（实测）：

| 渲染器 | 中间 system 会怎样 |
|---|---|
| llama.cpp `--jinja` | 直接执行模型自带 Jinja → Qwen `raise_exception` → **500** |
| ollama | 自己的 Go 模板：把多条 system 合并进 `.System`，挪到开头（内容不丢、位置丢） |
| OpenAI / DeepSeek | 原样接受 |

所以问题不在模型，在**谁负责渲染**。ollama 那层兜底是它替我们做了合并——代价是缓存断点前移。

## 三档 layout

| 值 | 含义 | 消息怎么摆 |
|---|---|---|
| `anywhere` | OpenAI / DeepSeek 语义；出厂缺省值（未判定时仍走权威链） | **原样不动**（缓存布局逐字节不变） |
| `leading` | system 只能出现在开头 | 稳定块合并成一条放头部；动态块**就地降级为 user** |
| `none` | 不接受 system 角色（Gemma 2） | 稳定块放在请求最前：能并入第一条 user 就并入；第一条不是 user（历史从 assistant 开头）时新建一条 user。动态块同样就地降级 |

## 关键设计：稳定块 vs 动态块

**规则只有一条：历史之前的 system 是稳定块，历史之后的是动态块。**

| 位置 | 内容 | 类型 |
|---|---|---|
| 消息 0 | 人格、帧清单、会话定位 | 稳定块（解锁点之间字节不动） |
| 历史段 | user / assistant 交替 | 对话历史 |
| 历史段内 | 【想起】记忆召回、[上一轮交接] | 动态块（每轮变） |
| 请求尾部 | 当前上下文、回合预算、时间 | 动态块（每轮变） |

处理方式必须分开：

- **稳定块合并进头部**：一次性重算，之后是稳定前缀。
- **动态块保持原位、只改 role**：断点位置与 `anywhere` **完全一样**，缓存没有额外损失。

**为什么不能全部折叠到开头**：缓存命中的是最长公共前缀。把动态块挪到开头，每轮变的内容
就跑到了最前面，整段前缀每轮失效。本地 ollama（CPU 7B）实测同一份 payload：

| | 预填充耗时 |
|---|---|
| 缓存命中 | 0.21 s |
| 前缀变了一个字 | 39.45 s |

**180 倍**。而且 ollama 自己就是这么干的（它把所有 system 合并到开头），所以我们判它
`leading` 主动处理——让它没有可合并的东西。

**身份靠正文，不靠 `name` 字段**：ChatML 的 Jinja 模板只读 `message.content`，
`name` 不在渲染路径上，填了也被丢掉。所以降级为 user 的动态块在正文前加 `[系统] `
（与工具附图那句「不是用户发的」同一个思路）。

**`none` 且历史从 assistant 开头**：历史窗口裁剪常从 assistant 开始。此时稳定块必须
**新建一条 user 放在最前**，不能塞进已有的第一条 user：

- 位置：塞进对话中段后，稳定块会随窗口每轮前移，缓存前缀跟着断；
- 语义：模型先读到自己上一轮说过的话，再读到一段设定，会把设定当成对话中的新指令，
  出现复述系统文字的行为；
- 时序：也不能把第一条 user 提到 assistant 之前，那会颠倒“assistant 先说、user 后回”的顺序。

实现：`app/utils/pure/chat_template.py::_fold_into_first_user`。测试：
`tests/test_chat_template.py::test_none_puts_stable_block_first_when_history_starts_with_assistant`
与 `test_none_without_user_creates_one`。

## 权威链与存储

**结论**：system 摆放是带来源的判定值；只有带证据来源的值才算结论，没有来源就回落出厂预设、再按地址保守猜。完整的优先级、两处存储（管理员 `system_settings.provider_config[]` 与用户 `user_api_providers`）与四个字段的定义见 [通道的 system 摆放](./provider_layout.md)；同一套规则不在本文重写，这里只补与模板适配直接相关的两条。

- `source` 为空表示**从未判定**，不是“任何位置都行”。建条时 `system_layout` 的默认值 `anywhere` 不是结论；运行时 `resolve_system_layout()` 同时校验来源与值，缺来源就回落预设、再按地址猜。
- `host` 是运行时按地址算出的猜测（字面私网 → `leading`），不是可复用的证据；即使被写入数据库，运行时也不把它当“有证据”，下次运行仍按地址重算。

**有值不等于有结论**：`build_provider_config` 建条时 `system_layout` 兜底 `"anywhere"`，历史数据也没有 `source`。只看 `system_layout` 会把历史默认值当成结论：管理员在系统设置里配的本地 ollama 会被判成 `anywhere`，每轮把 system 合并到开头（不报错，但前缀每轮重算）；严格模板的本地通道则直接 400。`build_provider_config` 现在把值与来源一起写：表单显式给的 → `user`，跟随预设的 → `preset`，两者都没有 → 空。

判定分两个入口，职责分开、各只有一份：

- **写结论**：`app/services/agent/channel_layout.py::decide_system_layout()`——手选 > 探测 > 预设 > 按地址猜，保存通道时调用。
- **读结论**：`app/utils/pure/provider_config.py::resolve_system_layout()`——运行时只读、不探测；管理员 `provider_config` 与用户配置档都委托同一个函数，不各写一份。

被否掉的方案：

- **只看 `system_layout` 有没有值**：建条默认值与历史数据会把“从未判定”伪装成结论（见上）。
- **把 `source="host"` 当可复用证据**：猜出来的值没有模板依据；换地址后仍会沿用旧结论，而且无法区分“猜过”与“判断过”。
- **在运行时每轮探测**：一次探测有 5 秒预算，放在对话路径上既慢，又把网络依赖带进失败路径。

自检：`tests/test_channel_layout.py`（写结论：手选 / 预设 / 按地址猜、保存时探测与重新识别）与 `tests/test_system_layout_wiring.py`（读结论：优先级、来源缺失、脏值）。

**地址与能力分开**：“我要连哪个地址”的唯一真相是 `users.api_base_url` / `agents.api_base_url`（以及配置档里的 `base_url`）；`provider_config` / `user_api_providers` 里那条只是**按地址缓存的能力**，不参与路由。

### 自纠正：模板报错不重试，改成结论

**结论**：收到 400 且错误文本包含 `System message must be at the beginning` 时，把这条通道的结论纠正为 `leading`、来源 `detected`，下一轮生效；本轮不重试。

规则：

- 只识别这一句模板报错；其它 400（参数错、模型不存在）不触发。
- 只改**用户厂商行**（`user_api_providers`）。系统预设由管理员维护，自动改写会让“只填了一个地址、配置怎么自己变了”无法解释；系统预设那条只记日志提示管理员。
- 同一通道 10 分钟内只写一次（进程级内存桶，`LEARN_INTERVAL_SECONDS = 600`）；数据库已是 `leading + detected` 时不重复写。
- 写入 `system_layout_checked_at`，与手选、探测共用同一组字段；下一轮 `resolve_system_layout` 读到 `detected` 即采用。

为什么：运行期每轮探测要等 5 秒，且失败路径不应依赖网络；模板报错是唯一可靠且不需要额外请求的信号。重试要用新布局重建整个请求，本轮不重放——本轮的收益只是省一次失败往返，而代价是失败路径变复杂；下一轮恢复已经足够。

被否掉的方案：

- **按错误文本匹配后自动重试**：每轮多一次失败请求，上游措辞一变就失效。
- **运行期每轮探测**：慢，且把网络依赖带进失败路径。
- **自动改系统预设**：配置自行变化无法向管理员解释。

自检：`tests/test_system_layout_learning.py`（只识别目标错误、写一次、10 分钟桶、已是 `leading` 不重复写、其它错误与未知地址不触发）与同文件的错误分类测试。

代码位置：识别 `app/ai/llm.py::_raise_classified_error` / `SystemLayoutError`；学习 `app/services/agent/channel_layout.py::learn_from_error`；触发 `app/ai/executor.py` 的 `SystemLayoutError` 分支。完整的四层数据流与可观测设计见 [模型 API 配置链](./api_config_chain.md) §11.4。

## 探测

- **时机**：保存通道时一次。**对话路径永不探测。**
- **方式**：三个端点并行，总预算 **5 秒**（不是每个 5 秒），谁先给结论用谁：

| 端点 | 谁 | 给什么 | 实测耗时 |
|---|---|---|---|
| `GET {root}/props` | llama.cpp | `chat_template`（Jinja） | 0.0004 s（404 也快） |
| `GET {root}/api/version` | ollama | 存在性 | 0.0003 s |
| `POST {root}/api/show` | ollama | `template`（Go 模板） | 0.16~0.22 s |

- `{root}` 由 `llm_endpoint.server_root` 剥掉版本段给出，不手拼。
- **凭据**：本节三个探测端点都不需要鉴权，不发送 `Authorization`。连接性探测（`POST /user/test-api-connection`）是另一条链路，Key 口径见 [LLM 端点入口](./llm_endpoint.md) 的「连接测试」：只读该厂商自己的 Key，不跨厂商借用；没有就空着发（本地服务不校验）。
- **两种方言分开判**：llama.cpp 给 Jinja（`{%- if %}`），ollama 给 Go 模板
  （`{{ .System }}` / `{{ range .Messages }}`）——同一套字符串猜不出来，由来源决定。
- 失败/超时：不写结论、保持现值、**保存照常成功**。
- 私网政策与连通性探针共用 `api_probe.allow_internal_policy`（管理员路径放行）。

判定（纯函数 `layout_from_template(template, dialect)`）：

- Jinja：非首条 system 有 `raise_exception` → `leading`；模板完全没有 system 概念 →
  `none`；所有 system 比较都被 `messages[0]` 守卫（循环里没有通用分支）→ `leading`
  （静默丢弃比报错更隐蔽）；其余 → `anywhere`。
- Go：`.System` 只出现一次且循环里不认 system → `leading`；循环里自己认 system →
  `anywhere`；只有 `{{ .Prompt }}`（gemma4）→ `anywhere`（没有角色概念，宁可宽松）。

## 调用点

```mermaid
flowchart LR
    A["provider_config 条目"] --> B["resolve_system_layout()<br/>唯一解析入口（纯函数）"]
    B --> C["channel_provider_info()<br/>组装通道能力"]
    C --> D["chat_completion(system_layout=…)"]
    D --> E["_build_chat_payload(system_layout=…)"]
    E --> F["fit_system_layout()<br/>唯一出口，流式 / 非流式共用"]
```

## 预设

`ProviderPreset` 加 `system_layout`（缺省 `anywhere`）。本地预设：

| 预设 | base_url | 出厂 layout | 理由 |
|---|---|---|---|
| Ollama | `http://localhost:11434` | `leading` | Go 模板只有一个 `.System`，多的会被合并到开头 |
| llama.cpp | `http://localhost:8080` | `leading` | `--jinja` 直接执行模型模板，Qwen 会 raise |
| LM Studio | `http://localhost:1234` | `anywhere` | 走 OpenAI 兼容层，能正确保留位置 |
| vLLM | `http://localhost:8000` | `anywhere` | 同上 |

## 本地通道的思考开关：三态语义

**结论**：`thinking_enabled` 是三态（`False` / `True` / `None`），不是布尔开关。本地通道只在**显式关闭**时发送关闭参数；显式打开与不表态都不发送，模型按自身默认行为决定是否思考。

### 规则与阈值

| 通道 | `False`（显式关） | `True`（显式开） | `None`（不表态） |
|---|---|---|---|
| 本机 / 内网自建服务 | 发送 `reasoning_effort: "none"` | 不发送思考参数 | 不发送思考参数 |
| DeepSeek | 发送 `thinking: {"type": "disabled"}` | 发送 `thinking: {"type": "enabled"}` | 不发送思考参数 |
| 其它公网厂商（未声明支持） | 不发送 | 不发送 | 不发送 |
| 其它公网厂商（勾选“支持深度推理”） | 发送 `thinking: {"type": "disabled"}` | 发送 `thinking: {"type": "enabled"}` | 不发送思考参数 |

- “本机 / 内网自建服务”指 `is_local_endpoint()` 为真的地址：`localhost`、回环、私网字面量、Docker 本机别名与 `.local` 后缀。
- 判据入口是 `app/utils/pure/llm_endpoint.py::thinking_supported_for(base_url, explicit)`：**地址先于勾选**——含 `deepseek.com` 的地址与本地地址直接返回支持；其余地址才看 `explicit`（用户在通道上勾选的“支持深度推理”）。
- 本地通道的 `True` 与 `None` 生成的 payload 相同；保留两态是为了区分“用户明确要求开”与“未配置”，并且从 `False` 切回 `True` 时能回到模型默认，而不是落回平台强制的关闭。
- DeepSeek 的 `thinking` 对象只在 `thinking_enabled is not None` 时发送；`None` 交给服务端默认。

### 为什么

思考型模型（Qwen3、gpt-oss 一类）默认就会思考。本地服务没有统一的“开”参数：ollama 的强度档对只认开关的模型没有可测差别，llama.cpp / vLLM 的 OpenAI 兼容层也不提供同一套语义。因此“开”只能表达为“不干预”——发任何参数都会把模型默认覆盖成平台决定。这与本地小模型“靠思考组织语言”的实际用法一致。

反过来，显式关闭必须有确定效果。思考 token 与正文共享输出额度（见下一节），短输出调用如果关不掉思考就会得到空正文，因此 `False` 必须发送 `reasoning_effort: "none"`，不能只依赖模型自觉。

地址先于勾选是历史数据的要求：本地预设与旧配置里可能存着 `thinking_supported: false`（当时只有 DeepSeek 被判定为支持思考）。旧判据只认 `deepseek.com`，ollama / llama.cpp / vLLM 一律被判为“不支持”，AI 设置里的开关根本不渲染；把存储值当结论会让同一件事再次发生。地址是能力事实，勾选只用于地址无法判断的第三方厂商。

### 被否掉的方案

- **本地一律发 `reasoning_effort: "none"`（除显式开）**：旧实现。它把三态压成布尔，平台替用户决定了“不要思考”，无法表达“不表态”；与本地模型默认思考的用法相反。
- **本地发强度档（`low` / `medium` / `high`）**：Qwen3 只认开 / 关，`medium` 与 `high` 的输出几乎逐字重合；强度档是给支持分档的模型（如 gpt-oss）用的，不能在通用层按通道猜。
- **所有公网厂商都发 `thinking` 对象**：未识别的厂商可能直接拒绝未知字段；公网 payload 必须逐字节不变。
- **把存储的 `thinking_supported` 当唯一判据**：旧数据与预设默认值会让本地通道丢失开关（见上）。

### 实测结论

- ollama 与 llama.cpp 都识别 `reasoning_effort: "none"`：关闭后不再产生思考内容，响应时间随之下降。
- vLLM 忽略该字段且不报错：请求成功，但思考无法通过这个字段关闭。
- Qwen3 一类的模型只区分开 / 关；`medium` 与 `high` 的结果几乎逐字重合，强度档对它没有实际意义。
- 强度档的适用对象是 gpt-oss 一类原生支持思考强度的模型。

### 不变量与自检

- 公网通道在未声明支持思考时不出现 `reasoning_effort` / `thinking` 字段，payload 与改造前逐字节一致。
- 本地通道 `True` 与 `None` 都不出现思考参数；`False` 必须出现 `reasoning_effort: "none"`。
- 测试：`tests/test_local_thinking.py` 的 `test_local_endpoint_turns_thinking_off_explicitly`、`test_local_endpoint_default_leaves_model_default`、`test_local_endpoint_thinking_on_sends_nothing`、`test_local_endpoint_never_uses_deepseek_dialect`、`test_public_endpoint_payload_stays_byte_identical`、`test_compatible_provider_keeps_deepseek_dialect`、`test_thinking_supported_for_covers_local_and_deepseek`。

### 代码位置

- payload 组装：`app/ai/llm.py::_build_chat_payload`（流式 / 非流式共用）。
- 本地判定：`app/utils/pure/llm_endpoint.py::is_local_endpoint`；能力判定：同文件的 `thinking_supported_for`。
- 调用侧：`app/ai/executor.py::_get_api_config` 把 `provider_info["thinking_supported"]` 作为 `provider_supports_thinking` 传下去。
- 范围边界：世界对话走 `app/services/world/world_chat_service.py::_stream_llm_once`，有独立的 payload 构造（固定 `max_tokens = 32000`、DeepSeek `thinking` 对象），不适用本节规则；摘要与短判断类调用显式传 `thinking_enabled=False`（`app/services/memory/context_compression_service.py`、`app/services/brain/proxy_judge.py`）。
- 响应侧字段名兼容：DeepSeek 用 `reasoning_content`，ollama 用 `reasoning`，解析侧两个都读（`app/ai/llm.py` 的响应处理）；本节只讨论请求开关。

## 历史思考回传：带 tools 的 thinking 请求

**结论**：DeepSeek 在 thinking 模式下，请求携带 `tools` 参数时要求历史 assistant 消息回传 `reasoning_content`；缺少该字段会返回 400（`The reasoning_content in the thinking mode must be passed back to the API`）。账本只保存渲染后的对话文本，跨轮历史缺少该字段；请求构造层为缺失字段的 assistant 消息补空字符串。

### 规则与阈值

- 以下条件同时成立时补齐：请求携带 `tools`、通道支持 thinking、`thinking_enabled` 未显式关闭、端点不是本地服务。
- 已有 `reasoning_content`（含空字符串）原样保留；兼容层返回 `reasoning` 且缺少 `reasoning_content` 时，以 `reasoning` 作为回传值。
- 不修改调用方消息列表；`backfill_reasoning_content` 返回新列表，只复制需要补字段的 assistant 消息。

### 为什么

2026-12-16 00:29 私信会话 `1_242` 的第二轮请求返回 400。当时消息历史以 assistant 消息结尾，且请求携带 tools 与 thinking；使用原请求体复现同一错误，为历史 assistant 补 `reasoning_content: ""` 后返回 200。思考正文属于私有内容，账本不按轮保存；在请求层补齐可以保持账本字节稳定，也不改变前缀缓存内容。

### 代码位置与自检

- 回填函数：`app/utils/pure/llm_thinking.py::backfill_reasoning_content`。
- 调用位置：`app/ai/llm.py::_build_chat_payload`（流式与非流式共用）。
- 测试：`tests/test_llm_thinking.py` 覆盖字段补齐、已有值保留、非 assistant 不补字段、无 tools、关闭 thinking、通道不支持与本地端点不补、`leading` 系统布局同样补齐。

## 本地通道的输出上限

**结论**：本地通道只在**明确关闭思考**时发送 `max_tokens`；开着思考或不表态时不发送，由服务端默认值决定何时停止。公网通道继续发送上限。

### 规则与阈值

| 条件 | 是否发送 `max_tokens` | 服务端行为 |
|---|---|---|
| 本机 / 内网 + `thinking_enabled=False` | 发送，值为调用方预算（主对话默认 64000 token） | 正文有明确边界 |
| 本机 / 内网 + `True` 或 `None` | 不发送 | ollama 用 `num_predict=-1`、llama.cpp 用 `n_predict=-1`，由模型自然结束 |
| 公网通道（任意三态） | 发送 | 成本与超时必须有边界 |
| 世界对话（独立路径） | 固定发送 32000 token | 不是本节规则的实现，见 `world_chat_service._stream_llm_once` |

- `LLM_MAX_TOKENS_DEFAULT = 64000` 是主对话的默认预算；摘要等短输出调用会传更小的值并显式关思考，避免思考占满预算。探针与摘要使用小预算时得到的“正文为空”只属于那个场景，不是主对话的默认行为。
- 本地请求超时 600 秒，公网 120 秒（`app/ai/llm.py::_request_timeout`）。不设输出上限时，这组超时是唯一的时间边界。

### 为什么

思考与正文共享同一个输出额度。OpenAI 的 `max_completion_tokens` 注释、Anthropic 的 thinking 文档与 ollama 的用量口径都表明二者计入同一上限。给一个数字等于平台替模型决定“想多久”：思考没有结束时会被截断，返回 `finish_reason = "length"`，正文为空；下一轮同样的上下文还要从头再想一遍，时间与费用都翻倍。

本地服务自己提供“自然结束”的默认值（`num_predict=-1` / `n_predict=-1`），比平台猜一个 token 数更贴近实际。这不是“不设边界”：本地超时 600 秒已经给了上限，只是把“何时停”交给模型。

### 被否掉的方案

- **本地一律发 `max_tokens`（旧行为）**：思考型模型可能把预算全部花在思考上，正文为空；同一上下文重复思考。
- **本地一律不发 `max_tokens`**：关闭思考时正文没有输出边界，异常长输出会把时间与费用推到不可控；短输出调用还可能被服务端默认值放大。
- **按模型名或参数量估算上限**：本地模型别名由用户随意填写，同名模型的量化与上下文配置也不同，无法从名字推出合理预算。
- **所有通道统一不设上限**：公网按 token 计费，必须有成本与超时边界。

### 不变量与自检

- 本地 + `False`：payload 必须有 `max_tokens`；本地 + `True` / `None`：payload 必须没有。
- 公网：payload 必须有 `max_tokens`，且与改造前逐字节一致。
- 测试：`tests/test_local_thinking.py` 的 `test_local_thinking_on_sends_no_output_cap`、`test_local_thinking_off_keeps_output_cap`、`test_public_endpoint_keeps_output_cap`。
- 边界：服务端可能还有自己的上限（`num_ctx`、启动参数、网关配额）；平台不读取也不改写，请求不带 `max_tokens` 只表示平台不额外设限。

### 代码位置

- `app/ai/llm.py::_build_chat_payload` 中的 `if not (_is_local and thinking_enabled is not False)`。
- 本地判定：`app/utils/pure/llm_endpoint.py::is_local_endpoint`；超时：`app/ai/llm.py::_request_timeout`。
- 常量：`LLM_MAX_TOKENS_DEFAULT`（`app/ai/llm.py`）、`STREAM_MAX_TOKENS`（世界对话，`app/services/world/world_chat_service.py`）。

## 实测：llama.cpp 的两种模板（2026-11-24）

「llama.cpp 执行模型自带的 Jinja」这句话决定了它的行为**跟着模型变**，不是跟着
llama.cpp 变。同一台 llama-server 换一个 GGUF，同一段「中间 system」的请求可以
一个 200、一个 400：

| 模板 | 循环里怎么处理 system | 中间 system 的结果 | 探测判定 |
|---|---|---|---|
| **宽松**（本机 Qwen3-4B 自带，4100 字符） | `message.role == "user" or message.role == "system"` → 渲染成 `<|im_start|>user` | **HTTP 200**，角色被静默降级成 user | `anywhere` |
| **严格**（Qwen3.6 系官方 ChatML，含 `raise_exception('System message must be at the beginning.')`） | 直接抛异常 | **HTTP 400** | `leading` |

两条都是真机跑出来的：

```
# 宽松模板（模型自带）
POST /v1/chat/completions  [system, user, system, user]  → 200
# 严格模板（--chat-template-file 指定）
POST /v1/chat/completions  [system, user, system, user]  → 400
  Unable to generate parser for this template. Automatic parser generation failed:
  ... CallExpression at line 16 ... Jinja Exception: System message must be at the beginning.
```

三件要记住的事：

1. **新版 llama.cpp 的失败发生在 AOT parser 生成阶段**（请求打进来、模板要转成
   增量解析器时），报错是上面那段 `Unable to generate parser`。旧版是在聊天时
   500。语义等价——都是「这个形状我不接受」——但按报错文本做匹配的旧钩子可能认不出。
2. **本机 11 个 GGUF 的模板里一个都没有这句 `raise_exception`**。所以 0.4.16 那条
   「本地 llama 必 500」的报障，要么当时的模型不是这几个，要么走的是别的渲染路径；
   拿本机模型复现必须显式换严格模板（`--chat-template-file`），否则复现不出来。
3. **宽松模板的 200 不是「支持任意位置」**：内容是保住了，但那条 system 变成了
   user 说的一段话。`leading` 处理动态块时也是「就地降级成 user + `[系统]` 前缀」，
   两种做法对模型看到的东西几乎一样——所以判 `anywhere` 不亏；判 `leading` 也不亏。
   真正有代价的是**判错方向**：把严格模板判成 `anywhere` 会直接 400。

因此 llama.cpp 预设给 `leading` 只是「没探测前的保守默认」；一旦探测成功，
结论就跟着模型走（`source="detected"`）。

## 不变式

1. **`anywhere` 通道行为逐字节不变**——`fit_system_layout` 返回**原对象**，
   DeepSeek / OpenAI 的前缀缓存不受任何影响（有测试锁 `payload["messages"] is messages`）。
2. 对话路径**不做网络探测**，只读已存的 `system_layout`。
3. 三层不交叉：判定不碰网络、探测不碰 payload、payload 不碰模板。
4. 动态块**只改 role、不挪位置**——缓存断点位置与 `anywhere` 一致。
5. 探测总预算 ≤ 5 秒，失败不阻塞保存。
6. 本地通道的思考三态与输出上限只作用于 `app/ai/llm.py` 的主对话路径；世界对话的独立 payload 不受影响（见「本地通道的输出上限」）。
7. 公网通道的 payload 在思考开关改造前后逐字节一致（测试锁 `test_public_endpoint_payload_stays_byte_identical`）。

## 边界与未定义项

| 情况 | 处理 |
|---|---|
| `none` 且一条 user 都没有 | 新建一条 user 放最前，装合并后的稳定块 |
| 开头就是对话（没有稳定块） | 原对象返回，不把动态块往前提 |
| 模板认不出形状 | `anywhere` |
| 探测全失败 / 超时 | 不写记录，保持现值；保存成功 |
| 中转（one-api 等）后面挂严格模型 | `/props` 拿不到 → 落回预设或手选 |
| 用户已手选 | 探测**不覆盖**（`source="user"`） |
| 脏值（库里存了非法值） | 当没存，回落预设 |
| 通道返回模板报错 | 学一次 `leading`（只改用户厂商行），下一轮生效；本轮不重试 |
| 本地通道开着思考或不表态 | 不发 `max_tokens`，由服务端默认值决定何时停（见「本地通道的输出上限」） |
| 本地服务忽略 `reasoning_effort` | 请求照常成功，思考无法关闭；不当作错误 |
| `none` + 历史从 assistant 开头 | 新建一条 user 放最前，不塞进已有的第一条 user |

## 测试

- `test_chat_template.py`：判定（Jinja 严格 / Gemma / 静默丢弃 / 通用 / Go 三种形状 /
  空与脏值）；归一化（anywhere 原对象、稳定块合并、动态块保位置、none 并入首条 user、
  无稳定块不动、不改入参、多模态）。
- `test_template_probe.py`：`/props`、`/api/version`+`/api/show`、全 404、慢端点
  不阻塞保存、指纹稳定。
- `test_system_layout_wiring.py`：解析优先级、payload 出口（anywhere 同一对象、
  leading 生效、脏值忽略）。
- `test_channel_layout.py`：判定入口（手选 / 预设 / 按地址猜、保存时探测与重新识别）。
- `test_system_layout_learning.py`：模板报错自纠正（只识别目标错误、写一次、10 分钟桶、幂等）。
- `test_local_thinking.py`：思考三态、各通道方言、输出上限与公网 payload 不变。
- 回归：`test_prefix_freeze` / `test_prefix_contract` / `test_group_context_ledger`。

## 落地进度

1. ✅ 纯函数 `layout_from_template` / `fit_system_layout` + 单测
2. ✅ `ProviderPreset.system_layout` + 四个本地预设
3. ✅ `template_probe`（三端点 / 5 秒 / 两方言）+ 保存时写回 + 单测
4. ✅ `_build_chat_payload` 接入（唯一出口）+ `resolve_system_layout`
5. ✅ 模板报错自纠正（`learn_from_error`；设计见 [模型 API 配置链](./api_config_chain.md) §11.4）
6. ✅ 本地通道思考三态与输出上限（`test_local_thinking.py`）
7. ⬜ 前端：预设区下拉（标准 / 只放开头 / 不支持 system）+「已识别：Ollama · 来自模板」提示
   + 「重新识别」按钮

## 不做

- **不做"匹配报错文本 → 归一化重试"**：每轮多一次失败请求，且文本匹配会被上游措辞变化打断。
- **不改业务层生成 system 的方式**：尾部动态块是缓存设计的一部分
  （见 [能力懒加载](./capability_lazy_loading.md) 与 [会话历史与前缀缓存](./conversation_history.md)）。
- **不引入统一 LLM SDK**：问题不在客户端库，SDK 也不做这件事。
- **不自动重试探测**：报错只在下次保存/点「重新识别」时重探，请求路径保持干净。
- **不按模型名推断思考能力或强度档**：本地模型别名不可靠；强度档只对原生支持分档的模型有意义，平台不猜。
- **不为本地通道强制设置输出上限**：开着思考时由服务端默认值决定何时停止，平台只保留本地超时作为时间边界。

## 参考

- [OpenAI 兼容端点拼接](./llm_endpoint.md)：端点规则、连接测试与内网地址策略。
- [模型 API 配置链](./api_config_chain.md) §11.4：模板报错自纠正的四层数据流与可观测设计。
- [AI 与 API 配置档](./api_profiles.md)：Key 不跨厂商借、本地服务空 Key 的解析口径。
