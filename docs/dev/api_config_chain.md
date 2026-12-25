# API 配置：一种配置、三个归属、一条链

**状态**：批次二已落地（2026-11-25）。已完成：单一解析器、删两档裸 Key、
迁移 0131 清空僵尸列、三条机械测试。未做：批次一（界面 stepper / 绑定数 / 请求链路入口）、
批次三（池改配置表）。2026-11-25 由用户与助手逐条确定；凡「助手推断」处均非用户构思。
**范围**：LLM 的 API 配置——厂商 / 配置档 / 池 / 解析链 / 界面呈现。语音共用同一套表，本文只在与形状相关的部分提及。
**取代关系**：`docs/dev/api_profiles.md` §2「解析链（唯一入口）」写的是当时的意图，与实现不符（见 §2.1）。本文落地时改写那一节，全仓只保留一种说法，不新增第二份规则文档。
**本次修订（2026-11-28）**：全局默认配置档（`user_api_profiles.is_default`）取消，改为「每个场景一条有序的默认配置序列」（§3.4）；`prefer_own_key` 的归属与写入链路待收口（§3.2）。本文其余章节保留 2026-11-25 的口径，凡与本修订冲突处以本修订为准。

---

## 0. 一句话

**配置只有一种形状，分三种归属；解析只有一处实现；界面显示的那条必须就是实际在跑的那条。**

---

## 1. 问题与证据

### 1.1 一份外部反馈（2026-11-24）

来源：用户转来的 `api-config-issues-2026-11-24.md`（环境写的是 Copree 0.4.16）。逐条核对当前 HEAD 的结果：

| # | 反馈的说法 | 在当前 HEAD 上核实 |
|---|---|---|
| 1 | 系统级 `provider_config` 与用户级 `user_api_providers` 两套并存 | 成立。系统级已不参与「地址 / Key」解析，只剩「按 base_url 反查元数据」；真正的病是解析实现不止一份 |
| 2 | `users.api_base_url` 仍在解析链第 ③ 层 | 成立（`executor.py` 的 user_key 分支） |
| 3 | 无 Key 时静默跳过，误伤不需要 Key 的本地模型 | 成立，但只在「没绑配置档」时：绑了档（`credit_source == "profile"`）已放行 |
| 4 | 没有任何「当前生效配置」的展示 | 成立：`credit_source` 只出现在日志 |
| 5 | 各层之间没有一致性校验 | 成立 |
| 6 | 插件商城保存本地预设必 500（`KeyError: work_model`） | **已修**（2026-11-23 收口进 `build_provider_config`）。反馈贴的 `admin.py:3411` 是老行号 |
| 7 | `system_layout` 探测只覆盖「已登记通道」 | 部分成立：绑配置档的路径用用户级厂商行，layout 正常；未绑时按地址兜底（localhost / 私网 → leading）已存在。真正空转的是**域名形式的本地地址**，且缺少「保存时探测」之外的回退 |

### 1.2 四份自相矛盾的「唯一入口」

同一件事——「这次请求用谁的 Key、打哪个地址、用哪个模型」——有四份实现，其中三份的文档还都写着「唯一入口」：

| 文件 | 自称 | 实际实现 | 调用情况 |
|---|---|---|---|
| `services/agent/api_config_resolver.py` | 唯一的回退链入口 | 配置档 → 本 AI → 用户全局 → 兜底 | 只有「配置档」那一档被 `executor` 调；`resolve_llm_config()` 零调用点 |
| `services/agent/llm_credentials.py` | 唯一入口 | 用户 Key → 池 Key | 世界 AI / 创建助手在用；**没有配置档、没有 AI 级** |
| `services/infrastructure/user_credentials.py` | 唯一入口 | 只读 `users` 两列 | 只认用户全局；**不知道配置档和池** |
| `routers/agents.py` 的 `_get_user_api_key` / `_get_user_api_base` | 无（私有小函数） | 只读 `users` 两列 + `settings.deepseek_base_url` | 「AI 生成性格」用；同上，**不知道配置档和池** |

另有 `services/agent/model_catalog.py` 自己拼模型清单、`ai/decider.py` 自己返回 `settings.deepseek_base_url`。四份实现里没有一份覆盖完整的那条链。

### 1.3 三次数据迁移留下的僵尸字段

0123 把账号级配置迁成兜底配置档、0124 把每个 AI 的配置迁成配置档，但**都没有清空原列**：

- `users.api_base_url / api_key_encrypted / global_chat_model / global_work_model`
- `agents.api_base_url / api_key_encrypted / chat_model / work_model`

于是同一份配置在库里存在两份。后果不是「永远不生效」，而是**解绑配置档之后会掉回这些遗留值**——用户以为回到了「用户全局默认」，实际用的是迁移前那一刻的快照。

### 1.4 兜底是假的

解析链最后一级是 `api_base = settings.deepseek_base_url`、`api_key = None`。系统级配置按既定口径**不存 Key**，所以这一级永远打不通：本地模型（不需要 Key）被它当例外拦住，云端模型则拿空 Key 去请求。

---

## 2. 用户确定的设计

> 「这个不应该跟配置走吗，就是先按 AI 自己的配置走，失败了按自己设置的全局默认配置走，失败了再按池 api 配置走」
>
> （随后本人修正：「我顺序说错了，2 和 3」——即池在全局默认之前，与本文 §3.1 一致。）

> 「我们之前说了必须绑定，否则会出跨厂商 key（key 与其对应使用环境不对应）问题。」

> 「所有地方都应该写 key 的调用按他的配置中的那些来，写死就不会出问题了？而且统一，要优雅。」

> 「可以是新表也可以不是，但是结构必须得一样是配置。」

> 「我还以为可以像 class 一样呢……哦哦。」

由此得到三条规则：

- **R1 绑定**：Key 必须长在「厂商 + 地址 + 模型」这条配置上，不允许裸存。
- **R2 单一**：全仓只有一处决定「用哪条配置」，其余调用点只消费它的结果。
- **R3 一致**：界面上标为「生效中」的，必须就是这一次请求实际用的那条。

### 2.1 概念：同一个类，不同的持有关系

用户先想到的是「池配置是不是配置的子类」，随后自己修正为「结构必须一样」。落到模型上是：

```
class Config:            # 一种形状，一份定义
    provider: {protocol, ws_url, base_url, default_key, models, default_primary, default_secondary, layout, thinking, preset_key, kind}
    profile:  {name, provider, key?, primary, secondary?, is_default, sort_order}

class Pool:              # 持有，不是继承
    members: [(Config, priority, concurrent_limit)]

class Agent:  bound: Config | None
class User:   default: Config | None
```

**不采用表继承（STI / CTI）**：那会换来一个 polymorphic 判别列、池表里一堆永远 NULL 的配置字段，以及每次查询都要处理「这行是哪种」。本场景里池配置与个人配置从不合并查询，需要统一的只是「形状相同」，用同一张表即可。

### 2.2 字段归属判据

| 字段回答什么 | 归哪 |
|---|---|
| 这条配置**怎么请求**：地址、Key、模型清单、layout、thinking | 配置（`user_api_providers` / `user_api_profiles`） |
| 平台**怎么调度、谁能用**：优先级、并发、启停、哪个池、分给谁 | 池（`api_pools` / `api_pool_members` / `user_api_assignments`） |

现 `api_key_pool` 把两件事塞在一行里（连 `models` 都自己存一份，与 provider 的清单打架），这是要拆掉的对象。

---

### 2.3 协议族、协议分支、认证方案、厂商与配置档

API 配置由结构层的三类定义与数据层的两类记录组成：协议族与协议分支描述请求怎样发送、响应怎样解析，
认证方案描述身份怎样证明；厂商与配置档保存地址、模型清单与凭据值。

| 层 | 回答什么 | 存哪 |
|---|---|---|
| 协议族 | 这一类接口的共性：地址与路径规则、请求体、响应与事件解析、错误形状、转码 | 代码（`services/protocols/families.py`） |
| 协议分支 | 族内只在个别点不同的变体：一个头、一条路径、一个输出格式枚举 | 代码（`services/protocols/<category>/<protocol>.py`）；行上只存协议 key |
| 认证方案 | 身份怎么证明：需要哪几个字段、如何把字段值放进请求头、查询参数或签名 | 代码（`services/protocols/auth/`）；协议分支用 `auth_scheme` 引用 |
| 厂商 | 发给谁：协议、地址、默认模型或音色清单、默认凭据组 | `user_api_providers` 一行 |
| 配置档 | 这次用哪组凭据：名称、凭据组覆盖、模型覆盖 | `user_api_profiles` 一行 |

划分协议族的判据是三项基本一致：

- 接口形状：端点、路径、请求体字段、响应与事件结构；
- 请求策略：地址与路径规则、流式方式、错误与业务码形状；
- 响应与转码：音频直出还是需要解码、转码，是否二次下载。

三项一致归同族；只在个别点不同（一个头、一条路径、一个枚举）的做族内分支；有一项
明显不同的另开族。族 key 取该族默认分支的协议 key。鉴权算法不参与族划分：同一把 Key 换位置
（请求头名或前缀）属于协议差异，由分支声明放置参数；字段集合或签名算法变化属于认证方案差异。

已实现的协议族与分支：

| 协议族 | 分支 | 协议 key | 类别 | 实现文件 |
|---|---|---|---|---|
| `openai-chat`（OpenAI 兼容文字） | `openai` / `azure` | `openai-chat`、`azure-openai-chat` | 文字 | `chat/openai_chat.py`、`chat/azure_openai_chat.py` |
| `openai-speech`（OpenAI 兼容语音合成） | `openai` / `azure` | `openai-speech`、`azure-openai-speech` | 语音条 | `speech/openai_speech.py`、`speech/azure_openai_speech.py` |
| `openai-realtime`（OpenAI Realtime 实时语音） | `openai` / `azure` | `openai-realtime`、`azure-openai-realtime` | 通话 | `realtime/openai_realtime.py`、`realtime/azure_openai_realtime.py` |
| `elevenlabs-tts`（ElevenLabs 风格语音合成） | `elevenlabs` / `breeze` | `elevenlabs-tts`、`breeze-tts` | 语音条 | `speech/elevenlabs_style.py`、`speech/elevenlabs_tts.py`、`speech/breeze_tts.py` |
| `minimax-tts`（MiniMax 语音合成） | `minimax` | `minimax-tts` | 语音条 | `speech/minimax_tts.py` |
| `dashscope-tts`（通义语音合成） | `dashscope` | `dashscope-tts` | 语音条 | `speech/dashscope_tts.py` |
| `volcengine-tts`（火山引擎语音合成） | `volcengine` | `volcengine-tts` | 语音条 | `speech/volcengine_tts.py` |
| `tencent-tts`（腾讯云语音合成） | `tencent` | `tencent-tts` | 语音条 | `speech/tencent_tts.py` |
| `iflytek-tts`（讯飞在线语音合成） | `iflytek` | `iflytek-tts` | 语音条 | `speech/iflytek_tts.py` |
| `baidu-tts`（百度语音合成） | `baidu` | `baidu-tts` | 语音条 | `speech/baidu_tts.py` |
| `zhipu-tts`（智谱语音合成） | `zhipu` | `zhipu-tts` | 语音条 | `speech/zhipu_tts.py` |
| `fish-tts`（Fish Audio 语音合成） | `fish` | `fish-tts` | 语音条 | `speech/fish_tts.py` |
| `cartesia-tts`（Cartesia 语音合成） | `cartesia` | `cartesia-tts` | 语音条 | `speech/cartesia_tts.py` |
| `gemini-tts`（Gemini 语音合成） | `gemini` | `gemini-tts` | 语音条 | `speech/gemini_tts.py` |
| `azure-speech`（Azure AI Speech 语音合成） | `azure` | `azure-speech` | 语音条 | `speech/azure_speech.py` |
| `googlecloud-tts`（Google Cloud 语音合成） | `googlecloud` | `googlecloud-tts` | 语音条 | `speech/googlecloud_tts.py` |
| `polly-tts`（Amazon Polly 语音合成） | `polly` | `polly-tts` | 语音条 | `speech/polly_tts.py` |
| `qwen-live`（Qwen-Audio-Live 实时会话） | `qwen` | `qwen-live` | 通话 | `realtime/qwen_live.py` |
| `tencent-mps-realtime`（腾讯云 MPS 实时语音） | `tencent` | `tencent-mps-realtime` | 通话 | `realtime/tencent_mps_realtime.py` |
| `zhipu-realtime`（智谱 GLM-Realtime） | `zhipu` | `zhipu-realtime` | 通话 | `realtime/zhipu_realtime.py` |
| `volcengine-realtime`（火山引擎豆包实时语音） | `volcengine` | `volcengine-realtime` | 通话 | `realtime/volcengine_realtime.py` |
| `iflytek-realtime`（讯飞超拟人交互） | `iflytek` | `iflytek-realtime` | 通话 | `realtime/iflytek_realtime.py` |
| `gemini-live`（Gemini Live 实时语音） | `gemini` | `gemini-live` | 通话 | `realtime/gemini_live.py` |
| `elevenlabs-convai`（ElevenLabs ConvAI 实时会话） | `elevenlabs` | `elevenlabs-convai` | 通话 | `realtime/elevenlabs_convai.py` |

已实现的认证方案：

| 方案 | 字段 | 应用方式 | 使用分支 |
|---|---|---|---|
| `api-key` | API Key | 按分支放置参数放进请求头或查询参数 | OpenAI、Azure、ElevenLabs TTS、MiniMax、通义、火山、百度、智谱、Fish、Cartesia、Gemini TTS、Google Cloud、Polly（放置参数不同） |
| `tencent-tc3` | SecretId、SecretKey、可选地域 | 请求头 TC3-HMAC-SHA256 签名 | `tencent-tts` |
| `iflytek-ws` | AppID、APIKey、APISecret | WebSocket 握手地址的 HMAC-SHA256 授权参数 | `iflytek-tts`、`iflytek-realtime` |
| `aws-sigv4` | AccessKey ID、Secret Access Key、地域、可选 Session Token | 请求头 SigV4 签名 | `polly-tts` |
| `tencent-mps` | SecretId、SecretKey、AppID | WebSocket 地址查询参数 TC3 签名 | `tencent-mps-realtime` |
| `elevenlabs-convai` | API Key、Agent ID | 服务端用 API Key 换取签名地址后连接 | `elevenlabs-convai` |
| `azure-speech` | 订阅密钥、区域 | 订阅密钥放 Ocp-Apim-Subscription-Key，区域拼端点 | `azure-speech` |

认证方案的规则：

- 一个协议分支目前只引用一个认证方案。用户不选择认证方案：选完协议分支后，前端按该方案的
  字段表渲染表单。
- 字段表是唯一来源：`GET /user/api-config/protocols` 返回 `auth_scheme`（含字段、类型、
  是否必填、默认值），前端按它渲染，后端按同一份字段表校验与回显；密钥字段只回末四位。
- 凭据值统一存为 `credentials_encrypted`（Fernet 加密的 JSON），厂商行与配置档行各一列；
  `api_key_encrypted` 与 `default_api_key_encrypted` 已由迁移 0161 合并删除。
- 回落按整组：配置档的凭据集完整时整组使用，否则整组使用厂商默认；保存时必填字段不齐即拒绝，
  不存半组。切换协议分支若改变了认证方案，需要重新填写凭据。
- 地址模板中的 `<region>`、`<appid>`、`<WorkspaceId>` 占位符由对应字段或凭据替换，
  地址本身仍保存在厂商行的 `base_url` / `ws_url`。

**多认证方式暂不建选择层**：官方同时提供两种认证方式的产品确实存在——讯飞在线语音合成的
单个 `x-api-key` 与 AppID + APIKey + APISecret 签名、百度短文本合成的 API Key 与
AK/SK 换 access_token、火山引擎 V3 的 `X-Api-Key` 与旧版 `X-Api-App-Id` + `X-Api-Access-Key`、
Azure AI Speech 的订阅密钥与 OAuth、Google Cloud TTS 与 Gemini Live 的 API Key 与
OAuth/临时令牌、AWS 的静态 AK/SK 与环境变量、profile、IAM 角色链。当前每个分支只实现并
默认其中一种（多数产品日常只有一个常用方式），没有实现「同一分支列出多种认证方案供用户
选择」。结构化扩展点已保留：需要时给分支增加可选方案列表、给配置档增加认证方式字段，凭据
仍按所选方案的字段表整组存储；协议族与协议分支的划分不变。

规则：

- 同一分支下的多家厂商只改地址、凭据、模型或音色；换分支或换族才改请求代码。
- 分支实现只写与族不同的点，共性在族模块里只写一份。例如 `chat/azure_openai_chat.py`
  只给族里的 `build_request` 传凭据放置参数；`speech/openai_speech.py` 的
  `build_synthesizer` 收放置参数与提示词参数；`realtime/azure_openai_realtime.py` 只改
  凭据放置参数与名称。
- 自定义厂商必须选协议族与协议分支。语音条与通话没有默认协议：请求形状是厂商私有的，
  替用户猜一个只会在第一次调用时报一个与配置无关的错。
- 实时语音另存 `ws_url`：`base_url` 是 https 根地址，通话连的是 wss 端点，两者不混。
  模型放在首帧配置里的协议（Gemini Live、火山 Seeduplex、讯飞超拟人、ElevenLabs ConvAI）
  在分支上声明 `model_in_query=False`，连接地址不拼 `?model=`。
- 语音条的可选语速（`speed`）按两层解析：协议分支用 `speed=ProtocolSpeed(...)` 声明请求字段位置、
  数值类型与兜底范围；厂商预设的 `speed` 覆盖范围，写 `False` 表示该厂商不支持。
  `services/agent/voice_speed.py` 按「厂商预设覆盖 → 协议分支默认」生成 `VoiceSpeed`；
  `send_voice` 的动态参数 schema 与执行校验共用这一份规格，没有声明 `speed` 的协议不暴露该参数。
  工具 schema 按当前 AI 的语音平台每轮现算，只改变请求的 `tools` 段。
- 协议清单由 `GET /user/api-config/protocols?kind=` 给出，每项带 `family` / `branch`
  两级字段与 `auth_scheme` 字段表，前端按族分组再列分支，不写死协议名。

新增协议：

1. 在 `services/protocols/<category>/` 加分支文件，导出 `ADAPTER`（Chat / Speech / Realtime
   三选一），声明 `key`、`family`、`branch`、`branch_label`、`branch_summary`、
   `auth_scheme`，并复用族的共性实现。
2. 新族先在 `services/protocols/families.py` 加一条 `ProtocolFamily`（key、label、summary、kind）。
3. 需要新认证方式时，在 `services/protocols/auth/` 加方案文件（字段表 + `apply`，需要换取
   令牌时加异步 `prepare`），在 `auth/registry.py` 登记；不改字段集合或算法的放置差异放在
   分支的 `auth_params`。
4. 在 `services/protocols/registry.py` 的导入与字典里登记；字典顺序就是前端选择器的顺序，
   族内分支按此顺序。
5. 在 `utils/pure/protocols.py` 的 `PROTOCOL_KINDS` 登记类别；测试会核对两张表与族、认证方案
   引用的一致性。
6. 需要内置预设时，在 `provider_presets.py` 加条目并写 `protocol`（分支的协议 key）。

为什么不用自动发现：协议在每次调用必经路径上，import 即执行。扫目录加载会把「新增代码」
伪装成「放一个文件」，模块导入失败时影响整张注册表；显式登记加一致性测试（漏登记即红）
把失败点收在一处。路由继续用自动发现，那是 HTTP 边界，影响面局限在一条路径。

## 3. 解析链

### 3.1 三档 + 一步失败（默认：按额度）

```
① 池配置              账单人还有额度（platform_gifted_credit + api_credit > 0）、分得到成员、且成员的 kind 与本次请求一致
      ↓ 不命中
② AI 绑定的配置        agents.llm_profile_id → 有效（厂商在、档在、Key 可解）
      ↓ 不命中
③ 该场景的默认配置     场景路由（§3.4）按 position 逐格尝试，首个可用即命中
      ↓ 不命中
④ 失败                报「未绑定可用配置」，不再打 settings.deepseek_base_url
```

每一档**整条命中或整条跳过**：地址、Key、模型一起取，不存在「地址来自 A、Key 来自 B」。

第 ③ 格自 2026-11-28 起按**场景**取配置（§3.4）。场景不改变链的形状，只决定第 ③ 格
「拿哪几条配置、按什么顺序试」；池与 AI 绑定的位置、判定条件都不动。

### 3.2 两套顺序：「优先使用本人配置」

用户 2026-11-25 拍定：默认**按额度**——平台送的池额度先用，用完（credit 清零）自然落到自己的配置；
开关 `users.prefer_own_key`（界面文案「优先使用本人配置」）打开后改成**本人配置优先**：

| | 顺序 |
| --- | --- |
| 关（默认） | ① 池 → ② AI 绑定 → ③ 场景默认配置 |
| 开 | ① AI 绑定 → ③ 场景默认配置 → ② 池兜底 |

- 池那一步自带额度判断，清零时直接跳过，不需要「先撞一次 402」；
- 开关语义从旧的「优先使用本人 API Key」改成「优先使用本人配置」——现在是一整条配置档
  （地址 + Key + 模型 + 能力），不再是单个 Key；
- **两级开关（2026-11-28 收口）**：用户级是 `users.prefer_own_key`（设置页「优先使用本人配置」），
  AI 级是 `agents.prefer_own_config`（AI 详情 → API → 三态：跟随账号 / 开 / 关）。
  AI 级非空时覆盖用户级，空时跟随账号——「聊天 AI 用池额度、整理 AI 用自己的 Key」是同一账号下
  合理的两种选择，所以 AI 级必须能覆盖，不能只叠加。早前 `update_user_settings` 曾停止写入
  用户级字段（开关点了不生效），本次已恢复写入；
- 包断额度（`agents.api_credit_cost`）功能 2026-11-25 起**暂时关闭**：创建时拒绝非 0 值，
  编辑只允许保持原值。它原本该做到「该 AI 调用不扣额度」，但创建不扣、删除返还错账户、
  charge 不识别包断，三处都没接上，先不让用户为此付费。

### 3.3 删掉的两档

- `agents.api_base_url` + `agents.api_key_encrypted`（裸 Key，且地址回退到 `settings.deepseek_base_url`——只填 Key 不填地址就会把别家的 Key 打到 DeepSeek 上，正是 R1 要禁止的）
- `users.api_base_url` + `users.api_key_encrypted`（同上，且会让排查者误以为「当前用的是 DeepSeek」）

两列保留一个版本、标 deprecated、只读；解析链不再引用。

### 3.4 场景默认配置（2026-11-28 引入）

**定义**：一个「场景」是一次业务请求的归属（AI 对话 / 群世界调度 / 智能整理 / 创建助手 / 语音）。
每个场景持有一条**有序的默认配置序列**；解析到第 ③ 格时按序尝试，命中即止。

**为什么取代全局默认档**：全局默认档假设「一个人只有一套兜底配置」。实际存在
「不同场景用不同厂商」的需求（对话用 A、整理用 B），且某条配置失效时应当还有下一条可用。
把兜底从「一条」改成「一场景一组」，才能表达这两件事，且不必在业务代码里各写一套选择逻辑。

规则：

| 编号 | 规则 |
|---|---|
| R4 序列 | 场景路由是一组 `(profile, position)`；解析按 position 升序逐格尝试，整格命中或整格跳过 |
| R5 总开关 | 场景有独立总开关；关闭后第 ③ 格整体跳过，直接进入 ④ 失败；池与 AI 绑定的位置不受影响 |
| R6 子开关 | 序列中每一格有独立启停；关闭的格保留在序列中但不参与尝试，不删除 |
| R7 无全局档 | 不存在跨场景共用的默认档；某场景未配置序列时，该场景第 ③ 格为空（原因 `no_route`） |
| R8 失败可见 | 某格请求失败时记录状态（场景 × 配置），界面标红点并发送一条站内消息；红点在用户阅读后消除 |

**状态与红点**：失败状态按 `(user_id, scenario, profile_id)` 唯一。同一格连续失败只保留
一条未读、只发送一条消息；成功一次即把状态转回 `ok`，但**未读标记不自动清除**——红点
消失的唯一途径是用户阅读（R8 的「阅读后消除」）。这是刻意的选择：让失败留在视野里，
而不是被下一次成功擦掉。

**配置档是默认配置的唯一引用对象**：场景路由保存 `profile_id`；厂商行的默认凭据组只在配置档解析时回落使用，不参与场景默认序列的构成。接入厂商（`POST /user/api-config/providers`、`/providers/connect`）只写厂商行，不创建配置档，也不写场景路由；保存后需要为厂商新建配置档，再在「默认配置」或 AI 的 API 页签中选用。界面说明与文案键见 `docs/dev/api_profiles.md` §1。

**迁移**：现有 `is_default` 档复制为每个场景序列的第一格（§4.2 的 0137）；`is_default`
列保留只读一个版本后删除，与 §3.3 处理裸 Key 两列的方式一致。

**两级开关（2026-11-28 定）**：用户级与 AI 级都要，AI 级覆盖用户级（三态：跟随 / 开 / 关）。
显示位置：用户级在「设置 → API 配置」（全站基线），AI 级在「AI 详情 → API 页签」的
「实际使用」上方——它改的是这个 AI 的链序，所以紧挨着 stepper。见 §3.2。

**语音**：语音默认序列同样落在第 ③ 格，但语音链没有池与 AI 绑定两档，
实际顺序为「该语音绑定的档 → 行上自填 → 场景序列」（§11.1 的照抄口径）。

---

## 4. 数据模型与迁移

### 4.1 表

```
配置（不新增形状）
  user_api_providers    厂商：protocol / base_url / ws_url / credentials_encrypted / options
                        / default_primary / default_secondary / tts_model / thinking_supported
                        / system_layout(+source/hash/checked_at) / preset_key / kind
  user_api_profiles     配置档：name / provider_id / credentials_encrypted / primary_model
                        / secondary_model / is_default（deprecated，见下）/ sort_order / user_id
                        平台那个账号（user_id=0）名下的是池用的配置，与个人配置同表同形

场景（2026-11-28 引入，§3.4）
  user_api_scenario_routes  (user_id, scenario, profile_id, position, enabled)
                            一个场景一条有序序列；唯一键 (user_id, scenario, profile_id)
  user_api_scenario_status  (user_id, scenario, profile_id, state, reason, unread, tried_at)
                            最近一次尝试状态，供红点与站内消息使用；唯一键同上
  user_api_scenario_off     (user_id, scenario)
                            场景总开关的关闭记录（只存关掉的，没有记录即开启）

`credentials_encrypted` 自迁移 0161 起承载整组凭据：Fernet 加密的 JSON，键由协议分支引用的
认证方案字段表声明。旧的 `default_api_key_encrypted`（厂商）与 `api_key_encrypted`（配置档）
已由 0161 搬成 `{"api_key": ...}` 后删除，读取端只认 `credentials_encrypted`。无法用当前
`ENCRYPTION_KEY` 解密的旧值在迁移时置空并在迁移日志列出 `表#id`；这类值在运行时同样无法解密，
原本会报 `bad_key`，需要重新填写。

池（只有调度语义）
  api_pools             id / name / kind(llm|voice) / is_active / note
  api_pool_members      pool_id / profile_id / is_active / priority / concurrent_limit
  user_api_assignments  现有表：user_id / pool_id（原 pool_key_id 只读保留）
```

池成员是**引用**配置，不复制字段；因此「配置的形状只有一份」由结构本身保证，不需要 `scope` 列去标记谁是池里的。

`user_api_profiles.is_default` 自 2026-11-28 起 deprecated：解析链不再读取它，写入端
不再维护它。列在 0137 之后保留一个版本、只读，删除时按 §3.3 的方式单独出一个迁移。

**池可以混厂商**：成员是配置，配置自带厂商，所以「5 把 DeepSeek + 3 把 Qwen + 1 个本地 llama.cpp」同池并存没有问题。

**同一厂商的多把 Key 不是多个厂商行**：一个厂商行（地址、模型清单、默认 Key 都属于同一家）下面挂多条配置档，一把 Key 一条。9 条池成员在上面的例子里是 3 个平台厂商行 + 9 条平台配置档，形状与个人配置完全一致。

**池带 kind**：`api_pools.kind` 决定装哪一类配置（LLM / 语音条），成员只装同 `kind` 的配置——否则「分到哪个池」对不上是 LLM 还是语音。实时通话不参与池（按秒计费，与 token 额度不是一种口径），解析链见 `docs/dev/realtime_voice.md` §11.1。

### 4.2 迁移（0131 / 0132 / 0133）

> 编号顺延：0130 已被上下文压缩段（context_segments）占用。

**0137 场景默认配置**（2026-11-28 设计，待实现）

1. 建三张表（§4.1）：`user_api_scenario_routes` / `user_api_scenario_status` / `user_api_scenario_off`。
2. 数据迁移：对每条 `is_default = true` 的配置档，按它所属厂商的 kind，为该用户的**每一个对应场景**
   写一格 `position = 1`、`enabled = true`（LLM 档进 LLM 场景，语音档进 `voice_default`）。
   这一条就是「全局默认档迁移到所有情景下」的落点。
3. `user_api_profiles.is_default` 保留只读、不清空：与 §3.3 的裸 Key 列不同，这一列是用户
   明确设置过的事实，留着便于对账与回滚，只是不再参与解析。
4. 回滚：删三张表，`is_default` 未动，旧链可原样恢复。

**0133 对话日志补三列**（批次一，见 §6.7；尚未实现）

给 `ai_conversation_logs` 补 `api_source`（profile / pool / default）、`api_base_url`、`api_profile_name`（快照字符串，配置档改名或删除后仍能看到当时用的是谁）。旧行留空 = 本次迁移前的记录。

**0132 池改配置**（已实现为 0154 / 0155）

1. 每条 `api_key_pool` → 一行平台厂商 + 一行平台配置档（`user_id = 0`），字段对应：
   `api_base_url → provider.base_url`、`api_key_encrypted → provider.default_api_key_encrypted`、
   `models → provider.options`、`default_model → provider.default_primary`、`name → 两者 name`。
   `provider_name` 到 `preset_key` 的模糊关联不做：迁移只搬确定的字段，猜错的代价比留空大。
2. 一条 `api_pools` 记录承载这些成员的调度语义；`priority` / `concurrent_limit` / `is_active` 进 `api_pool_members`。
3. `user_api_assignments` 新增 `pool_id` 并回填；`pool_key_id` 只读保留。
4. `api_key_pool` 保留只读并标 deprecated，不立刻 drop。
5. `api_usage_log` 新增 `pool_profile_id`（0155）：新记录按配置聚合，旧 `pool_key_id` 只读。
   报表与解析链不再读 `api_key_pool`；该表在 0132e 清理前仅作回滚依据。

**0131 清僵尸列**（已实现）

1. 核对：0123 / 0124 建出的配置档是否覆盖了 `users` / `agents` 上残留的值。
2. 有差异的补建配置档并绑定（沿用 0124 的口径：同用户内 (地址, Key, 聊天模型, 工作模型) 相同只建一条）。
3. **清空** `users.api_base_url / api_key_encrypted / global_chat_model / global_work_model`。
4. **清空** `agents.api_base_url / api_key_encrypted / chat_model / work_model`。

清空是本次迁移的重点：不清等于把人从「配置档」推回一份看不见的快照里。

### 4.3 回滚

三个迁移各自可 downgrade；`api_key_pool` 只是标 deprecated、数据仍在，回滚时能把池记录还原。清列不可逆，因此 0132 的 downgrade 只还原列结构，不还原值——迁移前先做一次库备份。

---

## 5. 唯一入口

### 5.1 形状

```
纯函数  resolve(*, agent, user, profile, provider, pool_member, default_profile) -> Resolution
取数壳  resolve_llm(db, agent, *, bill_to=None, kind="llm")        -> Resolution
```

`Resolution` 同时是「这次怎么请求」与「为什么是它」：

```
{
  base_url, api_key, chat_model, work_model,      # 怎么请求
  models, default_model, thinking_supported, system_layout,
  source,          # profile | pool | default | none
  chain: [         # 决策轨迹，四步，见 §3.1
    {level, status: hit|skip, reason, profile, provider, model}
  ]
}
```

### 5.2 消费点

| 调用点 | 现状 | 改后 |
|---|---|---|
| `ai/executor.py::_get_api_config` | 自己实现五档 | 删除，改调 `resolve_llm` |
| `ai/response_worker.py`（群 / 私聊） | 拿四元组判 `no_api_key` | 只消费 `Resolution` |
| `ai/alarm.py` | 同上 | 同上 |
| `services/agent/llm_credentials.py` | 用户 Key → 池 Key | 删除，改调 `resolve_llm` |
| `services/infrastructure/user_credentials.py` | 只读 `users` 两列 | 删除（或收窄成「这条厂商的 Key」单一职责） |
| `services/agent/model_catalog.py` | 自拼清单 | 用 `Resolution.models` |
| `ai/decider.py` | 自返回默认地址 | 用 `Resolution` |

### 5.3 三条机械保证

单测（不是靠 review）：

1. **形状契约** `test_config_shape_contract`：承载「配置」的表，列集合双向等于 §4.1 的契约；池表不得出现配置字段。
2. **单入口** `test_single_resolver_entry`：除 `api_config_resolver.py` 外，`backend/app` 内出现 `api_key_encrypted` 读取即失败（写入端与模型定义白名单除外）。
3. **无默认地址** `test_no_default_base_url`：除 resolver 外，`settings.deepseek_base_url` 不得出现在请求地址的位置。

这三条就是用户说的「写死就不会出问题」。

---

## 6. 界面

> **实现状态（2026-11-25）**：stepper 在 frontend/src/components/api-config/RuntimeChain.tsx，
> 数据来自 GET /agents/{id}/api-chain（与真实请求共用 resolve_llm，显示即实跑）；列表的
> 「生效中 / 未生效」徽标与设置页的绑定数浮标在 ProviderCards.tsx，绑定数由
> /user/api-config/providers 的 used_by / used_by_count 一次查出（LLM 与语音两处都算）。
> 「请求链路 →」按角色跳转：管理员跳到 `/admin?tab=convlog&agent=<id>`（控制台对话日志页）；
> 普通用户在接口返回 `logs_available=true` 时跳到 `/agents/<id>?tab=logs`（该 AI 详情页的日志页签）。
> 管理员关闭普通用户日志查看权限时，接口返回 `logs_available=false`，普通用户不显示该入口。
> **设置页的默认配置（2026-11-28 落地）**：不再按 kind 各一行，改为按场景一张卡片——
> 总开关、有序配置序列、每格子开关与排序、失败红点（见 §3.4、§6.8）。
> **前端路由与后端接口路径不是一回事**：日志接口本来就叫 `/admin/conversation-log`
> （`LogBrowser` 的 `basePath`），管理员页面地址是 `/admin?tab=convlog`——把接口路径当页面
> 地址写，就是 2026-11-26 那个 404 的成因。
> ② 池节点暂不可点：池还没有独立界面，点了会进死链——等池改配置表（0132）时一起做。
> **日志里的「这一轮用了哪条配置」**：详情头部显示 `配置：AI 绑定（默认）`，来自
> `ai_conversation_logs.api_meta`（`{source, label, model, base_url}`，迁移 0134）——写它的
> 是请求时的同一个 `Resolution`，所以日志和 stepper 不可能各说各话（§F5 的结构性保证）。

### 6.1 三个位置的职责

| 位置 | 回答 | 数据来源 |
|---|---|---|
| AI 详情 → API 页签 → **stepper** | 这次实际用哪条、前面为什么跳过 | `Resolution.chain` |
| AI 详情 → API 页签 → **配置列表** | 可选项；哪条已选、哪条绑了没生效 | `agents.llm_profile_id` + `Resolution` |
| 设置 → API 配置 → **配置卡片** | 这条配置被哪些 AI 绑定（反向，静态） | 一次 `group by llm_profile_id` |

### 6.2 stepper（独立区块，在列表之外）

```
实际使用
┌──────────────┐   ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│ ① 池          │ › │ ② AI 绑定     │ › │ ③ 场景默认    │ › │ ④ 无法请求    │
│ gemma4        │   │ 无额度        │   │ 家里          │   │ 未配置        │
│ llama.cpp     │   │               │   │ deepseek      │   │               │
│ ● 命中 · 无需Key│  │ 跳过          │   │ 跳过          │   │ 跳过          │
└──────────────┘   └──────────────┘   └──────────────┘   └──────────────┘
```

- 四个节点常驻、等宽，位置不因命中项而重排。
- 命中的节点高亮，其余灰暗；未命中节点的底行写**原因**（未绑定 / 无额度 / Key 解密失败），不是笼统的「跳过」。
- ④ 平时灰暗，三个都没命中时变红并给「去绑定」入口。
- 节点之间用 `›` 分隔，不画连线。
- 可点：① 定位到列表对应行；② 管理台池设置；③ 设置页默认配置；④ 新建配置引导。
- 窄屏（`< 640px`）改竖向四行，左侧一条竖线串起来，命中段变绿、④ 变红。
- 不做呼吸灯/闪烁；只有 150ms 入场淡入。这块是结论，不是监控面板。

### 6.3 配置列表里的状态

| 语义 | 视觉 | 出现条件 |
|---|---|---|
| 已选（声明） | 现有 ✓ | `agents.llm_profile_id` 指向它 |
| 生效中（事实） | `<Badge tone="mint">生效中</Badge>` | 它是 `Resolution.source` 指向的那条（池配置不在列表里，故通常不出现） |
| 未生效 | `<Badge tone="accent">未生效</Badge>` | 它是已选的那条、但①没命中 |

「未生效」只出现在①上，不会满屏。灰色等第 ④ 步的失败不在此列——它由 stepper 承担。

### 6.4 设置页的绑定数（反向索引）

- 配置行右侧、⋯ 左边：`≥1` 时显示 `<Badge tone="muted">2</Badge>`；0 不渲染。
- 点浮标或 ⋯ →「使用情况」：同一个 `MenuPanel`，列出 AI 名（点击跳 AI 详情）；空列表给一句「还没有 AI 使用这条配置」。
- 池卡片同一位置改为「已分配 N 个用户」，点开列用户名。
- 语义严格是「**N 个 AI 绑定了这条配置**」，不是「正在使用」——后者依赖额度与有效性，静态统计不出来。

### 6.5 平台标准样式（在此基础上的实现口径）

不新造外观，一律走现有语义类与组件：

| 需要 | 用 |
|---|---|
| 节点 / 卡片 | `.card`（需要可点时加 `.card-interactive`） |
| 徽标、计数、状态 | `<Badge tone=…>`（mint / accent / muted / rose） |
| 按钮 | `<Button variant=… size="sm">`（卡片内一律 32px，由 CSS 兜底） |
| 菜单面板 | 现有 `MenuPanel` / `MenuItem`（`ProviderCards.RowMenu` 已有实现） |
| 浮标 | `<Badge tone="muted">`，不另造圆点 |
| 圆点 + 文案 | 按 `ui_system.md` §5：颜色即语义，圆点用 `●` 字符前缀 |

需要两个新变体（命中 / 失败），按 `ui_system.md` §6 的流程**只加在 `index.css` 的 `@layer components`**：

```css
.card.is-live { border-color: rgb(var(--tw-mint-500) / .45); background: rgb(var(--tw-mint-500) / .06); }
.card.is-fail { border-color: rgb(var(--tw-rose-500) / .45); background: rgb(var(--tw-rose-500) / .06); }
```

页面里不拼 `border-mint-400/50 bg-mint-400/5` 这类组合；未命中的灰暗用工具类 `opacity-55`（状态类，可接受）。

### 6.6 i18n

新增文案全部进 `frontend/src/i18n/ns/` 对应命名空间（zh / en / ja 三份）：
`runtimeChainTitle`、`runtimeHit`、`runtimeSkipNoBind`、`runtimeSkipNoQuota`、`runtimeSkipBadKey`、`runtimeFail`、`badgeLive`、`badgeNotLive`、`usageCount`、`usageEmpty`、`goBind`、`openRequestLog`。

### 6.7 请求链路入口

stepper 回答的是「**现在**用哪条」，一次性的结论。要看「**刚才那次到底发生了什么**」——完整的 messages、工具调用、token、以及这一轮用的是哪条配置——去对话日志，不在本页另做摘要。

- `ai_conversation_logs` 本来就是「每轮一行」的账，补三列即可（0130）：`api_source`、`api_base_url`、`api_profile_name`（快照字符串，配置档改名或删除后仍能看出当时用的是谁）。
- stepper 区域右上角一个文字按钮：`请求链路 →`（`openRequestLog`）。管理员跳到控制台「对话日志」页并带上 `?agent=<id>`；普通用户跳到 `/agents/<id>?tab=logs`。两者都定位到该 AI 的日志记录。
- **入口按权限出现**：`GET /agents/{id}/api-chain` 返回 `logs_available`；普通用户按对话日志权限（AI 主人、per-AI 开关 `user_can_view_logs`、全局默认 `default_user_log_access`）计算，管理员始终为 `true`。普通用户无权限时不显示按钮，避免点进去返回 403。
- 不额外做「最近一次请求」摘要接口：日志页已有的详情就是完整请求，重复一份只会有第二个真相。
- 顺带价值：日志按时间排列，能看出「从哪天开始从配置档掉到池里」——这是 stepper 给不了的时间维度。

> 需要在 `ConversationLogTab` 支持一个 `agent` query（默认筛选该 AI、展开最新一条）。这是本页唯一的改动点，日志页本身不加新功能。

### 6.8 设置页：场景卡片（2026-11-28 落地）

```
AI 对话兜底                                        [总开关]
  没绑配置档时依次尝试；当前生效：通义 · 家里
  1  通义 · 家里              [子开关]  ↑  ↓
  2  DeepSeek · 公司          [子开关]  ↑  ↓   ● 最近一次失败
  + 添加配置
```

- 每个场景一张卡：卡片头是场景名（+ 一句说明）与总开关，正文是该场景的有序序列。
- 卡片头右侧同时显示**当前生效**的那一条（第一个可用格），回答「这个场景现在用的是什么」。
- 每行右侧依次：子开关、上移 / 下移、失败红点。排序用上移 / 下移，不引入拖拽——
  拖拽要么引入依赖，要么自己写一套指针事件，都是新的维护面。
- 红点点开显示最近一次失败原因（地址不通 / Key 无效 / 额度不足），关闭即视为阅读并清除；
  未读状态来自 `user_api_scenario_status.unread`，不是前端计时器。
- 「添加配置」复用现有配置档选择弹窗；没有配置的场景显示一行「未配置」，不渲染空列表。
- 全局默认档取消后，本页不再有「设为默认」入口，`ProfileEditor` 里那次「要不要设为默认」的
  询问一并删除（默认的含义已经下沉到场景）。

---

## 7. 启动自检

只 WARN，不阻塞启动（对齐 embedding 那条线的做法）。实现在
`services/agent/config_selfcheck.py` 的 `collect_api_config_problems(db)`——返回
人话字符串列表（空 = 没问题），`bootstrap` 的 lifespan 里调一次、逐条 `logger.warning`。

**不进 `/health`**：那是给外部监控看的「活着 / 哪个版本」信号；配置卫生是给自己排障的，
混进去会让监控因为一条历史脏数据报警。

| 检查 | 判据（静态，不联网） | 告警文案要点 |
|---|---|---|
| 裸 Key 两列残留 | users 的 4 列、agents 的 4 列任一非空 | 哪张表、哪个 id；提示「迁移 0131 应已清空，说明有人绕过写入」 |
| 场景路由引用已删配置 | `user_api_scenario_routes.profile_id` 找不到行 | 场景名、配置 id；提示重新选一格 |
| 场景总开关全关 | LLM 场景总开关全部关闭 | 用户 id、关闭的场景列表；**没配过的人不报**——那不是错 |
| `is_default` 残留 | 迁移 0137 之后仍被写入 `is_default` | 说明有人绕过写入端（该列已只读） |
| 配置档指向的厂商 kind 不符 | profile.provider 缺失，或 provider.kind != llm | 配置档 id / 名称 |
| 系统预设仅模板 | 每次启动记一条 info（不是 warning） | 「系统预设不参与运行时解析，别以为它在生效」 |

**池分配不查**：user_api_assignments.pool_key_id 上有 ON DELETE CASCADE，删池 Key 会
连带删分配，结构上不可能悬空——机械保证已经在了，再加一条运行时检查只是自欺。

**为什么不做「配置档指向的地址全不连通」**：那是网络探测（每家 5 秒），启动时做会把
启动时间拖成分钟级；要查连通性用管理台的「测试连接」，那里有超时与并发控制。

## 8. 不变量

| 编号 | 不变量 |
|---|---|
| C1 绑定 | 任何一次请求的 Key 都来自一条配置，且该配置的厂商与地址一致；不存在裸 Key 路径 |
| C2 单一 | 「用哪条配置」只有一处判断；界面显示与实际请求共用同一个结果 |
| C3 整条 | 一档要么整条命中，要么整条跳过；不存在跨档拼接 |
| C4 形状 | 池成员引用配置；池表不含配置字段，配置表不含调度字段 |
| C5 可见 | 有可用配置时界面必须能指出是哪一条；无可用配置时必须说明缺哪一环 |
| C6 场景 | 场景只决定第 ③ 格「用哪几条、按什么顺序」；池与 AI 绑定的位置、判定不变 |

---

## 9. 失效模式

| 编号 | 失效 | 表现 | 对策 |
|---|---|---|---|
| F1 | 迁移漏清裸列 | 解绑配置档后掉回迁移前的快照 | 0131 清列 + 启动自检 |
| F2 | 配置档失效（厂商被删 / Key 解不出） | 静默回落到②③ | stepper 标注原因；列表标「未生效」 |
| F3 | 池无额度但仍被选中 | 请求 401 / 402 | 命中条件里额度是前置判断 |
| F4 | 本地模型被「无 Key」拦住 | AI 一句话不说 | 按「这条配置需不需要 Key」判断，不按「有没有 Key」 |
| F5 | 界面显示与实跑不一致 | 排查成本高 | 展示与请求共用 `resolve_llm`（C2 的结构性保证） |

---

## 10. 分批与验证

| 批次 | 内容 | 进度 |
|---|---|---|
| 一 | #3 无 Key 判断 + #4 展示（stepper / 列表 / 浮标 / 请求链路入口）+ 日志补列 | ✅ 2026-11-26：stepper 与入口（3d7480a7）、日志补列 0134（`ai_conversation_logs.api_meta`，与 stepper 同一个 Resolution 写入） |
| 二 | 单一解析器 + 删两档裸 Key + 自检 + 三条机械测试 | ✅ 2026-11-25：resolve_llm / resolve_user_llm、test_api_config_contract.py、test_api_config_resolver.py |
| 三 | 池迁移（0132）+ 清列（0131） | 清列 ✅ 2026-11-25（含补建孤儿 Key 的配置档）；池改表未做 |
| 四 | #7 模板自纠正（任意自建 / 中转通道的 system 摆放） | ✅ 2026-11-25，见 §11.4 |
| 五 | 场景默认配置（§3.4）：三张表 + 0137 迁移 + 第 ③ 格改为场景序列 + 设置页场景卡片 + 告警红点 + 两级优先开关 | ✅ 2026-11-28（后端 + 界面 + 0137 已迁移）；请求失败的状态回写与站内消息待接 executor |

每批都要跑：`docker exec` 内 pytest、前端 `tsc --noEmit` + 三个 check 脚本；改了 LLM 相关再用本地小模型真跑一遍（`scripts/selfcheck_local_llm.py`）。

---

## 11. 实现默认（不需要产品决策）

以下四条是实现层面的取舍，不属于待拍板的产品问题，按此执行；要改再改。

1. **语音链留到后续**：`agent_voice_configs` 上也有裸 `base_url / api_key_encrypted`，与 LLM 同构。等本文落地后照抄一遍，不同时改两条线。
2. **只支持一个池**：`api_pools` 结构允许多条，但先不提供创建入口、也不定「用户怎么分到哪个池」的规则。等真有按额度档或按厂商分池的需求再设计。
3. **平台归属用 `user_id = 0`**：沿用仓库已有的 `SYSTEM_USER_ID = 0` 约定（系统通知那套在用）。新建系统账号要额外处理「不能登录、不计入用户数、不进后台列表」，代价更大。
**4. 模板错误自纠正（#7 落地设计）**

请求返回 400 且错误含 `System message must be at the beginning` 时，把这条厂商的
`system_layout` 纠正为 `leading`、`system_layout_source` 记为 `detected` 并写回，
下一轮生效。运行期探测每轮 5 秒超时，不值——所以只在真报错时学一次。

**数据流（四层，单向，各管一件事）**：

1. `ai/llm.py` 只做「识别」，不碰库：
   `_raise_classified_error(..., base_url)` 遇到上述错误文本 → 抛
   `SystemLayoutError(base_url, error_text)`；其它 400 行为不变（仍是普通 Exception）。
   这样 LLM 层保持纯传输，不在错误路径里开数据库会话。
2. `services/agent/channel_layout.py` 做「学习」，是唯一写 `system_layout` 的地方：
   `learn_from_error(db, base_url, error_text) -> bool` 按 base_url 找用户厂商行，
   写 `system_layout=leading`、`source=detected`、`checked_at=now`；已一致则直接返回。
   **只改用户厂商行，不改系统预设**：系统预设是管理员维护的模板，自动改写会让
   「我只填了个地址，配置怎么自己变了」无从解释；系统预设那条只在日志里提示管理员。
3. `ai/executor.py` 的 LLM 异常处理捕获它：调一次 `learn_from_error`（失败只记日志，
   不影响本轮），本轮按已有错误路径处理（告知 owner「这家要求 system 放开头，
   已自动记录，下一轮生效」），**不重试**——重试要用新布局重建整个请求，风险与收益
   不划算，而下一轮就会用新结论。
4. 可观测：纠正成功记 info（哪条通道、从哪档改成哪档）；§7 的启动自检复查
   `system_layout_source` 的分布——同一家反复被纠正，说明有人在手选里改回去了。

**幂等**：DB 已是 `leading + detected` 就直接返回；同一 base_url 10 分钟内只写一次
（进程级内存桶）。多进程各写一次也无害（结果相同，最后一次覆盖）。

**测试**：错误文本匹配（含大小写、前后缀、其它 400 不触发）；写回用户厂商行且不动
系统预设；已是 leading 时不重复写；`_raise_classified_error` 的分类不回归。
