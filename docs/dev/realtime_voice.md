# 实时语音：第三支渲染器与一个会话契约

**单一来源**：实时语音接入怎么接、边界在哪、每一家的事件怎么映射。
`docs/dev/inbound_events.md` 讲第一层与渲染器的规则，`docs/dev/agent_endpoint.md` 讲谁在跑；
本文只回答「语音这一支往哪里挂、挂上去之后谁负责什么」。

---

## 1 定位

实时语音属于第二层的**第三支渲染器**，与 `platform.py`、`transport.py` 并列。

第一层 `InboundEvent` 一行不改：一条群消息、私信、闹钟、世界事件，在语音场景下仍然是同一条事件，
只是渲染成会话项而不是提示词段或外驻载荷。

```mermaid
flowchart LR
    E[第一层 InboundEvent] --> P[render/platform.py<br/>→ 提示词]
    E --> X[render/transport.py<br/>→ 外驻载荷]
    E --> S[render/session.py<br/>→ 会话项]
    S --> A[realtime 适配器<br/>事件名映射]
    A --> M[模型服务<br/>WebSocket]
    U[麦克风音频] --> A
    A --> O[下行音频 / 字幕]
```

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

```
connect(config)          建立连接并完成会话配置
send_audio(pcm_bytes)    上行一帧 16 kHz / 16-bit / 单声道 PCM16LE
send_item(item)          写入一条会话项（消息 / 工具结果）
events()                 异步迭代服务端事件（字幕、音频、任务、用量、错误）
close()                  结束会话，等确认后释放
```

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

实时语音是 API 预设的一类 provider（`kind="realtime"`），与文本、语音条共用
「用全局的 / 单独写一个」的选择器。字段与端点装配见 §11.2。

会话层的双工与任务模式（`duplex` / `delegation`）不放进预设：它们属于「这次怎么谈」，
不是「连哪家」——同一家模型在不同场景下应当能给两套谈法。

## 9 测试

每个适配器一份录制事件样本（fixture），断言「同一批服务端事件 → 同一组会话项」。
测试不连真网，也不依赖 Key。

`render/session.py` 与另两支渲染器一样，用纯函数测试钉住形状：
同一条 `InboundEvent` 必须得到同一组会话项；`resume` 这类不转述的事件与另两支保持一致。

## 10 阶段

| 阶段 | 范围 | 验收 |
|---|---|---|
| 一 | 契约、`render/session.py`、Qwen 与 OpenAI 两个适配器 | 后端测试通过；事件样本全部映射正确 |
| 二 | 通道（配置、端点、帧协议，见 §11）、前端录音播放与按秒计费 | 已完成：一对一通话可用，按秒结算，受总开关控制 |
| 三 | 群聊语音 | 媒体层接现成服务（SFU），AI 作为参与者入会 |

## 11 接线：配置、端点与帧协议（已实现）

§1–§10 是契约层。这一节是把它接到界面上的那一层，代码分布在
`app/services/realtime/`（`config.py`、`catalog.py`、`prepare.py`、`bridge.py`）
与 `app/routers/voice.py`。前端入口尚未接入，见 §12.3。

### 11.1 一次通话用哪条配置

只有一档：这个 AI 绑的实时语音配置档（`agent_voice_configs.realtime_profile_id`，
kind=`realtime`）。没绑定就显式失败。

**配置池不参与实时语音**（2026-12-14 决定）：通话按秒计费，池里按 token 记额度，两种计量
混在一条选择链上会让「这一通电话扣了多少」没法解释。于是「未绑定」就是未绑定——不去池里
找一条能用的来顶，避免出现「明明没配却能打、却不知道是谁付钱」。

为什么不复用 TTS 那一列：语音条走 HTTP 的 TTS 端点，通话走 WebSocket；两者互相顶替
只会得到一个看不出原因的 4xx。Key 只在服务端解密，明文不出 `resolve_realtime_config`。

### 11.2 预设与端点装配

预设新增一类 `kind="realtime"`（Qwen-Audio-Live、OpenAI Realtime、Azure OpenAI、腾讯云 MPS、
智谱 GLM-Realtime、火山引擎 Seeduplex、讯飞超拟人、Gemini Live、ElevenLabs ConvAI），与 TTS
分开列：一个是「文字转成声音」，一个是「边说边听」，端点、计费口径、能力面都不同。

| 字段 | 说明 |
|---|---|
| `base_url` | 供应商根地址（https），与其它预设一致 |
| `ws_url` | 通话端点（wss）；模型以 `?model=` 拼在其后的协议才拼，首帧传模型的协议（Gemini Live、火山 Seeduplex、讯飞超拟人、ElevenLabs ConvAI）在分支上声明 `model_in_query=False`。接入后存在厂商行 `user_api_providers.ws_url`，自定义厂商可填 |
| `adapter` | 历史字段：事件映射名；协议已走到厂商行 `protocol`，新预设请写 `protocol` |
| `chat_model` / `models` | 默认实时模型与可选项，用户可覆盖；ElevenLabs ConvAI 由 Agent 配置决定模型，预设留空 |
| `voices` | 音色建议值，不校验格式（各家 id 体系不同） |

音色落在「这个 AI 的语音设置」里（`agent_voice_configs.realtime_voice`），不在配置档上：
同一条配置档可以被几个 AI 共用，各自的音色不应互相覆盖；留空则用所选预设的默认音色。
Qwen-Audio-Live 的音色 id 是 `zhixia`（官方推荐）/ `yunshu`（默认）/ `xiaoman` /
`wanfeng` / `qingyou` / `poxiao` / `maiya` / `wulong` / `xuesong`；
OpenAI 是 `alloy` / `ash` / `ballad` / `coral` / `cedar` / `echo` /
`marin` / `sage` / `shimmer` / `verse`。两家都可以手填清单外的 id。

OpenAI 的会话配置按 GA 形状组装（音频格式与音色在 `session.audio.input/output`，
输出事件是 `response.output_audio.*`）；旧预览名 `response.audio.*` 仍能被解析，
存量连接不受影响。Azure OpenAI 事件与 OpenAI 同源，端点形如
`wss://<resource>.openai.azure.com/openai/v1/realtime`，鉴权用 `api-key` 头、不需要
`api-version`。Qwen-Audio-Live 预设保留旧端点，新开通账号可手填
`wss://<WorkspaceId>.cn-beijing.maas.aliyuncs.com/api-ws/v1/live`。

鉴权由协议分支引用的认证方案给（见 `services/protocols/auth/`）：OpenAI 用 `api-key` 放
Bearer 头，并额外带协议固定头 `OpenAI-Beta: realtime=v1`；Azure 用 `api-key` 放在 `api-key` 头；
腾讯云 MPS 用 `tencent-mps` 给查询参数签名；讯飞超拟人用 `iflytek-ws` 生成握手地址签名；
ElevenLabs ConvAI 用 `elevenlabs-convai` 先换取签名地址。同一族内新增一家厂商只加一条预设；
新增带结构差异的变体在族内加一个分支；整份协议不同才新开族与分支。协议族、协议分支、
认证方案、厂商与配置档的关系见 `docs/dev/api_config_chain.md` §2.3。

已实现的实时语音协议与分支：

| 协议族 / 分支 | 协议 key | 认证方案 | 就绪事件 | 下行音频 |
|---|---|---|---|---|
| OpenAI Realtime · OpenAI / Azure | `openai-realtime`、`azure-openai-realtime` | `api-key` | `session.updated` | 24 kHz PCM |
| Qwen-Audio-Live | `qwen-live` | `api-key` | `session.updated` | 协议默认（浏览器按 16 kHz 处理） |
| 腾讯云 MPS | `tencent-mps-realtime` | `tencent-mps` | `session.updated` | 24 kHz PCM |
| 智谱 GLM-Realtime | `zhipu-realtime` | `api-key` | `session.updated` | 24 kHz PCM |
| 火山引擎 Seeduplex | `volcengine-realtime` | `api-key`（`X-Api-Key`） | `session.created` / `session.updated` | 24 kHz PCM16 |
| 讯飞超拟人交互 | `iflytek-realtime` | `iflytek-ws` | 首帧受理的 header-only 响应 | 协议默认 16 kHz，按响应字段声明 |
| Gemini Live | `gemini-live` | `api-key`（`x-goog-api-key`） | `setupComplete` | 24 kHz PCM |
| ElevenLabs ConvAI | `elevenlabs-convai` | `elevenlabs-convai` | `conversation_initiation_metadata` | 由会话元数据声明 |

端点装配不读库。多数协议的装配只做字符串拼装，可纯函数测试；ElevenLabs ConvAI 在装配时用
API Key 换取签名地址，因此 `realtime_endpoint` 是异步函数（`tests/test_realtime_catalog.py`）。

### 11.3 连接路径

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant S as Copree 后端
    participant M as 模型服务
    B->>S: WSS /ws/voice/{agent_id}?token=...
    S->>M: WSS（服务端持有厂商 Key）
    M-->>S: session.updated
    S-->>B: type=ready
    B->>S: type=audio（16 kHz PCM16LE，Base64）
    S->>M: 适配器翻译后的音频事件
    M-->>S: 字幕与音频分片
    S-->>B: type=transcript / audio
    B->>S: type=hangup
    S->>M: session.close（该家需要时）
```

后端是代理，不是转发器：浏览器不接触厂商 Key，也不直接连厂商域名。

### 11.4 帧协议

| 方向 | 帧 | 载荷 |
|---|---|---|
| 上行 | `audio` | `data`：Base64 的 16 kHz / 16-bit / 单声道 PCM16LE；单帧上限 32 KB |
| 上行 | `text` | `text`：一段文字，写成用户消息 |
| 上行 | `hangup` | 无 |
| 下行 | `ready` | 会话配置已生效，可以开始推音频 |
| 下行 | `audio` | `data`：Base64 的下行音频分片；`sample_rate`：采样率（Hz），缺省按 16000 处理 |
| 下行 | `transcript` / `user_transcript` | `text`：模型字幕 / 用户字幕增量 |
| 下行 | `delegation` | `call_id` + `summary`：模型派了一个任务 |
| 下行 | `usage` / `closed` | `seconds`：累计会话时长 |
| 下行 | `error` | `detail`：一句人话；连接仍然有效时只是提示，不关闭 |

关闭码是前端唯一的判断依据（不解析 reason 文案）：

| 码 | 含义 |
|---|---|
| 4001 | 登录态无效 |
| 4003 | 实时语音未开启（部署方开关） |
| 4004 | 这个 AI 不存在 |
| 4005 | 没有可用的实时语音配置 |
| 4006 | 连不上厂商（地址 / Key / 网络） |

非法上行帧（坏 JSON、未知类型、空内容、超大分片）回一条 `error` 后继续，不静默丢弃：
「麦克风没声」这类问题必须两端都留痕迹。

### 11.5 空闲回收与开关

- 总开关 `realtime_voice_enabled` 默认关。部署侧用环境变量打开
  （`REALTIME_VOICE_ENABLED=true`），空闲时长用 `REALTIME_VOICE_IDLE_SECONDS`
  覆盖默认的 120 秒，费率见 §12.1。
- 空闲回收循环随开关注册，每 30 秒扫一次；连续 `realtime_voice_idle_seconds`（默认 120）
  既无上行音频也无服务端事件就关闭会话。浏览器关掉页面不等于会话结束。
- 同一个 AI 同时只有一条会话：新连接建立时先关旧的，连接不会叠着计费。

## 12 边界与后续

已实现能力的边界写在这里：哪些是刻意的限制，哪些留到群聊语音再做。

### 12.1 计费（按秒）

通话按会话秒数结算，记进 `api_usage_log`（`billing_unit="second"`，
`billed_seconds` 与 `rate_per_minute` 一起落库，事后能解释这笔钱怎么来的）。

| 项 | 规则 |
|---|---|
| 单位 | 秒。不足 `realtime_min_billed_seconds`（默认 3 秒）按 3 秒计 |
| 费率 | `realtime_credit_per_minute`，默认 1 credit / 分钟；设 0 = 只记录时长、不扣额度 |
| 谁付 | 配置档归平台（`user_id=0`）时扣**发起通话的账号**额度；归 AI 主人或合作者时只记录（自付 Key，与文字同一条规则） |
| 扣减顺序 | 平台赠送额度 → `api_credit`（允许透支为负，与文字一致） |
| 时长来源 | 服务端上报的用量与本地实际挂着的秒数取较大者——断线时最终用量事件常常还没到 |

配套的 0158 迁移把 `users.api_credit` / `platform_gifted_credit` 由 Integer 改成
NUMERIC(10,2)：按秒扣 0.5、按 token 扣 0.01，整数列会四舍五入，账目与余额对不上。

### 12.2 权限（按私信规则）

任何登录用户都可以与 AI 通话——与「找 AI 放行」一致（`chat/dm.py` 的
`ensure_dm_allowed`）。若要收紧成「只有 owner 或群成员」，改 `prepare_call`
一处即可，那时再改这一节。

### 12.3 前端入口的边界

前端在 `hooks/useRealtimeVoice.ts`（生命周期）与 `components/VoiceCallModal.tsx`（面板）里：

- **采集**：AudioWorklet 取原始浮点，主线程降到 16 kHz 再转 PCM16。
  不用 MediaRecorder——它给的是 webm/opus，实时语音要的是裸 PCM16LE。
- **播放**：下行分片按顺序排队播放；用户开口时清空未播部分（打断）。
- **入口**：私聊页对「已配好通话」的 AI 显示通话按钮，打开即接通、关闭即挂断。
- **能力判断**：安全上下文 + 麦克风 + AudioContext 三者齐备才给入口；
  非安全上下文（纯 HTTP）时提示先配 HTTPS，不做「点了没反应」。

配置路径：设置页「API 配置 → 实时语音」接入厂商并建配置档；再到 AI 的语音设置里绑定这条配置
并选音色（`PUT /agents/{id}/voice` 传 `realtime_profile_id` 与 `realtime_voice`）。
配置池不参与实时语音，所以没有「分到池就能打」这条路径。

### 12.4 群聊语音（未实现）

多人通话需要媒体层（SFU），AI 作为参与者入会。不在单机范围内的能力，未实现。
