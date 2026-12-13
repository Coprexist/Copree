# 实时语音：第三支渲染器与一个会话契约

**单一来源**：实时语音接入怎么接、边界在哪、每一家的事件怎么映射。
`docs/dev/inbound_events.md` 讲第一层与渲染器的规则，`docs/dev/agent_endpoint.md` 讲谁在跑；
本文只回答「语音这一支往哪里挂、挂上去之后谁负责什么」。

---

## 1 定位

实时语音属于第二层的**第三支渲染器**，与 `platform.py`、`transport.py` 并列。

第一层 `InboundEvent` 一行不改：一条群消息、私信、闹钟、世界事件，在语音场景下仍然是同一条事件，
只是渲染成会话项而不是提示词段或外驻载荷。

`@mermaid
flowchart LR
    E[第一层 InboundEvent] --> P[render/platform.py<br/>→ 提示词]
    E --> X[render/transport.py<br/>→ 外驻载荷]
    E --> S[render/session.py<br/>→ 会话项]
    S --> A[realtime 适配器<br/>事件名映射]
    A --> M[模型服务<br/>WebSocket]
    U[麦克风音频] --> A
    A --> O[下行音频 / 字幕]
`@

三条硬边界：

1. **渲染器只决定形状**：`render/session.py` 产出厂商无关的会话项，不认任何一家的字段名。
2. **适配器只做映射**：每家的连接参数与事件名差异放在 `realtime/providers/` 下，一个文件一家。
3. **渲染器不查库、不发请求**：与另两支相同的约束。需要显示名之类的信息由调用方取好再传。

## 2 不引入语音框架

Pipecat（17.8k stars，BSD-2）与 LiveKit Agents（15.6k，Apache-2.0）都能做语音 agent，但它们是
**进程级框架**：带自己的事件循环、pipeline 编排、部署调度。Copree 后端是单个 FastAPI 进程，
且已经有自己的编排（两层、账本、工具执行、记忆）。引入框架的结果是两套编排同时存在。

框架提供的能力里，我们缺的只有音频分帧与 PCM 播放。这两件事各约一百行，属于标准工程。

判断：**核心自研薄适配；多人实时媒体（SFU、混音、弱网）不自研**，到群聊阶段用现成媒体服务。

## 3 契约

### 3.1 会话项（`SessionItem`）

厂商无关，三种用途：

| 用途 | 字段 | Qwen-Audio-Live | OpenAI Realtime |
|---|---|---|---|
| 用户消息 | `role="user"`，`text` | `session.item.create` + `input_text` | `conversation.item.create` |
| 工具结果 | `call_id`，`output` | `session.item.create` + `function_call_output` | `conversation.item.create` |
| 指令 | `role="system"`，`text` | `session.update` 的 `instructions` | `session.update` 的 `instructions` |

「谁在说」由调用方拼进文本（显示名 + 内容），与 `render/platform.py` 的做法一致：
渲染器不查库，取不到显示名就不能在渲染器里查。

### 3.2 会话（`RealtimeSession`）

五个动作，不出现厂商名：

`@
connect(config)          建立连接并完成会话配置
send_audio(pcm_bytes)    上行一帧 16 kHz / 16-bit / 单声道 PCM16LE
send_item(item)          写入一条会话项（消息 / 工具结果）
events()                 异步迭代服务端事件（字幕、音频、任务、用量、错误）
close()                  结束会话，等确认后释放
`@

适配器状态机只有三态：`connecting`（已建连、等 `session.updated`）、`ready`（可发音频）、
`closed`（已收到关闭确认）。收到 `session.updated` 之前不得发送音频，这是两家共同的约束。

## 4 两家适配器的事件映射

事件名不同，语义对应。下表是实现时唯一的对照来源。

| 语义 | Qwen-Audio-Live | OpenAI Realtime |
|---|---|---|
| 会话创建 | `session.created` | `session.created` |
| 配置生效 | `session.updated` | `session.updated` |
| 上行音频 | `session.input_audio.append` | `input_audio_buffer.append` |
| 下行音频 | `session.output_audio.delta` | `response.audio.delta` |
| 用户字幕 | `session.input_transcript.delta` | `conversation.item.input_audio_transcription.completed` |
| 模型字幕 | `session.output_transcript.delta` | `response.audio_transcript.delta` |
| 任务派发 | `session.delegation.created` | `response.function_call_arguments.done` |
| 进度回传 | `session.thinking.append` | 无独立事件，走文本项 |
| 关闭 | `session.close` / `session.closed` | 无关闭事件，直接断开连接 |

Qwen 的 `delegation` 对应 OpenAI 的函数调用：前者由应用执行并回传 `delegation_id`，
后者由应用执行并回传 `call_id`。适配器把两者归一成「任务派发」与「工具结果」。

## 5 上下文注入

实时会话的上下文由服务端持有，开场注入一次，之后只发增量。

- **开场**：人格与规则走 `instructions`。Qwen 的 `session.instructions` 会整体替换内置提示词，
  必须写完整；OpenAI 同理。
- **增量**：每来一条 `InboundEvent`，`render/session.py` 渲染成一条会话项，适配器翻译后发送。
- **断线与重连**：会话结束即上下文结束。重连后必须重新注入一次开场，不能把旧会话当缓存。
- **工具定义**：`tools` 只在首次 `session.update` 时下发，中途加工具等于重开会话。

## 6 计费与生命周期

- 至少计费 3 秒；超过 3 秒按实际会话时长计费。
- 文字消息、静音、空闲时间都计入会话时长。
- 服务端每 5 秒上报一次用量（Qwen 为 `session.usage.updated`），结束事件里也给最终值。
- **空闲挂断**：连续 N 秒既无上行音频也无事件时主动关闭会话。N 由部署方配置，默认 120 秒。
  没有这条策略，一个挂着的通话会持续计费。

## 7 安全

- **Key 只在服务端**：浏览器不接触任何厂商的 Key，全部经后端转发。
- **安全上下文**：浏览器只在 HTTPS 或 `localhost` 下授予麦克风权限。非安全上下文时，
  语音入口降级为「文字 + 语音条」，并提示配置 HTTPS（见手册第 3 节）。
- **出站**：实例必须能出站访问对应厂商的 `wss://` 地址；连不上时给出明确状态，不重试成死循环。
- **参数上限**：单帧音频 20 毫秒（640 字节），上行速率约 32 KB/s。断线重连最多 3 次，之后提示用户。

## 8 预设

实时语音作为 API 预设的一类 provider，复用现有「用全局的 / 单独写一个」的选择器。字段：

| 字段 | 说明 |
|---|---|
| 协议族 | `qwen-live` / `openai-realtime` |
| 地址 | 业务空间专属域名或 OpenAI 端点 |
| Key | 每个 AI 各自一份，存服务端 |
| 模型 | 连接串上的前台模型与会话内模型分开填 |
| 音色 | 各家的音色 ID，预设给默认值 |
| 轮次检测 | 双工（`duplex`）或服务端 VAD |
| 任务模式 | `client`（应用执行）或 `responses`（服务端后台模型） |

## 9 测试

每个适配器一份录制事件样本（fixture），断言「同一批服务端事件 → 同一组会话项」。
测试不连真网，也不依赖 Key。

`render/session.py` 与另两支渲染器一样，用纯函数测试钉住形状：
同一条 `InboundEvent` 必须得到同一组会话项；`resume` 这类不转述的事件与另两支保持一致。

## 10 阶段

| 阶段 | 范围 | 验收 |
|---|---|---|
| 一 | 契约、`render/session.py`、Qwen 与 OpenAI 两个适配器 | 后端测试通过；事件样本全部映射正确 |
| 二 | 前端录音与播放、预设页、安全上下文降级 | 一对一语音通话可用 |
| 三 | 群聊语音 | 媒体层接现成服务（SFU），AI 作为参与者入会 |

## 11 下一阶段：接口设计（待评审）

本页 §1–§10 是已实现的部分（契约、渲染器、两家映射、会话状态机）。
下面这一节描述把语音接到界面上的形态，**尚未实现**，留作评审。

### 11.1 连接路径

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant S as Copree 后端
    participant M as 模型服务
    B->>S: WS /ws/voice/{agent_id}（登录态）
    S->>M: WSS（服务端持有厂商 Key）
    M-->>S: session.created / session.updated
    S-->>B: state=ready
    B->>S: audio（16 kHz PCM16LE）
    S->>M: session.input_audio.append
    M-->>S: 字幕与音频分片
    S-->>B: audio / transcript
    B->>S: close
    S->>M: session.close
```

后端是代理，不是转发器：浏览器不接触厂商 Key，也不直接连厂商域名。

### 11.2 浏览器与后端之间的事件

| 方向 | 事件 | 载荷 |
|---|---|---|
| 上行 | `audio` | Base64 的 16 kHz / 16-bit / 单声道 PCM16LE，20 毫秒一帧 |
| 上行 | `item` | `{kind, text, call_id?, output?}`，对应 `SessionItem` |
| 上行 | `close` | 无 |
| 下行 | `state` | `connecting` / `ready` / `closed` / `error` |
| 下行 | `audio` | Base64 的 24 kHz PCM16LE 分片 |
| 下行 | `transcript` | `{role: "user"\|"assistant", text, final?}` |

### 11.3 计费（待定）

现有额度按 token 计，实时语音按时长计。两种口径并存会让人分不清这一轮为什么扣钱。

候选方案：

1. **按秒折算 token**：会话时长 × 每秒折算系数，记进现有 `api_usage_log`。改动小，口径统一，但折算系数要定。
2. **独立的语音额度**：新增一张表按秒记账。口径清楚，但多一套额度与前端展示。

未定，不在实现范围。

### 11.4 空闲挂断

连续 N 秒既无上行音频也无服务端事件时主动关闭会话。N 由部署方配置，默认 120 秒。
没有这条策略，一个挂着的通话会持续计费（Qwen 至少计费 3 秒，按实际时长累计）。

### 11.5 预设字段

在 API 预设里新增 `transport=realtime` 的配置类型，字段：协议族、地址、Key、前台模型、
音色、双工或轮次、任务模式（client / responses）。与文本配置共用「用全局的 / 单独写一个」的选择器。

### 11.6 权限（待定）

语音入口允许谁发起：AI 的 owner、群成员、还是所有人？与现有「谁能让 AI 说话」的规则对齐，
未定。
