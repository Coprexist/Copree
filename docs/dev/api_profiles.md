# API 配置：厂商与配置档（LLM / 语音同一套）

> 读者：改这块代码的人。想知道**用户怎么用**看 `docs/guides/用户手册.md` §1.3。
> 实现入口：`backend/app/services/agent/api_config_resolver.py`（判断）、
> `backend/app/routers/user_api_config.py`（增删改）、`frontend/src/components/api-config/`（界面）。

## 1. 为什么是两层

一个人往往不止一套 Key：家里一把、公司一把、自建中转一把；而同一个 Key 又常被多个 AI 共用。
所以配置不是一个"全局默认"，而是**可命名的、可复用的**：

| 层 | 回答什么 | 表 |
| --- | --- | --- |
| **厂商**（provider） | 在哪请求：地址、模型/音色清单、自定义默认 Key | `user_api_providers` |
| **配置档**（profile） | 这次用哪一套：名称 + 厂商 + 可覆盖的 Key 与型号 | `user_api_profiles` |

一个 AI 只记一个指针：LLM 是 `agents.llm_profile_id`，语音是 `agent_voice_configs.voice_profile_id`。

**为什么 kind 在厂商上而不在配置档上**：配置档的种类由它所属厂商决定，冗余一份迟早不一致；
需要按种类过滤时 join 一次即可（个人级几十条，join 无压力）。

**语音与 LLM 同表同形**：列名用 primary / secondary 这种中性说法。
LLM 里它们是聊天模型 / 工作模型；语音里 primary 是音色，secondary 是 TTS 模型名（多数家留空）。

**接入与配置分离**：`POST /user/api-config/providers` 与 `/providers/connect` 只创建厂商行。厂商行的默认凭据组仅供名下配置档共享；接入不会自动创建配置档，也不会写入场景默认序列（`user_api_scenario_routes` 只引用配置档）。保存厂商后需要新建配置档，并在「设置 → API 配置 → 默认配置」按场景选择，或在 AI 的 API 页签绑定。界面在接入弹窗的「默认 Key」字段下方、厂商卡片空配置档状态、保存成功后的提示与默认配置页说明这一点；文案键为 `apiConfig:providerKeyHint`、`providerSavedNext`、`emptyProfilesHint`、`defaultsProfileHint`。

## 2. 解析链（唯一入口）

`resolve_from()` / `resolve_voice_from()` 是纯函数：只吃对象、不查库、不落库，单测直接喂构造数据。
查库只是外面的壳（`resolve_llm_config` / `resolve_voice_config`）。

    LLM：配置档（整包） → 本 AI 手填 → 用户全局 → settings 兜底
    语音：配置档（整包） → 这条语音记录手填 → 用户全局（同厂商才借）

两条铁律：

1. **配置档是整包**。选了档就全用它，不往下一层退——地址和 Key 分属两家只会得到 401 或"模型不存在"。
2. **Key 绝不跨厂商借**。解析时只读「配置档 → 它所属的厂商」这一条链，代码层面拿不到别家的 Key。
   **探测同样遵守**：测试连通性 / 刷新模型清单只读「这条厂商的默认 Key」，不再回落
   `users.api_key_encrypted`（旧模型残留）。本地引擎不需要 Key，空 Key 照常可探——
   以前这里会 400「请先配置 API Key」，把只用本地模型、没配过云端 Key 的人挡在门外。

`provider_info_of()` 把解析结果拼成与 `channel_provider_info` **同形**的字典交给执行器
（`backend/app/ai/executor.py` 的 Tier 0）。注意它返回的 `models` 必须是**字符串数组**，
形状错了会让模型名校验静默失效——`test_api_config_resolver.py::test_provider_info_shape_matches_channel` 钉着这一点。

### 语音的取数入口

`backend/app/services/agent/voice_config.py` 的 **`voice_of(db, agent_id)`** 一次 join 取齐
「行 + 它此刻生效的配置」，返回 `(cfg, eff)` 或 `(None, None)`。

- `cfg` 带检测结论（`probe_ok`），门控看它；
- `eff` 是解析后的地址 / Key / 音色 / 模型，合成看它。

四个消费点全部走它，不再各自读 `cfg.base_url`：

| 消费点 | 用途 |
| --- | --- |
| `tools/chat_social/send_voice.py` | 合成语音 |
| `voice_config.has_voice_capability()` | 工具门控（这个 AI 现在能不能发语音） |
| `voice_config.probe_now()` | 检测（**测解析后的那一套**，否则会出现"档里是好的、测的是空行"的假失败） |
| `routers/agents.py` 的 `/voice/preview` | 试听 |

## 3. 接口

### 用户配置管理（前缀 `/user/api-config`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/providers?kind=llm|voice` | 厂商 + 名下配置档；Key 只回末四位 |
| POST | `/providers` | 新建 / 接入一家（带 `preset_key` 时从内置预设取材） |
| POST | `/providers/connect` | 从内置预设批量接入 |
| PUT | `/providers/{id}` | 改一家 |
| POST | `/providers/{id}/restore` | 按内置预设恢复默认（不动 Key） |
| DELETE | `/providers/{id}` | 删一家；名下有档要 `?force=true` |
| POST/PUT/DELETE | `/profiles{,/{id}}` | 配置档增改删 |
| POST | `/profiles/{id}/default` | 设为默认档（同一 kind 内互斥） |

删除有约束：默认档不许直接删（要先指认另一条为默认），厂商名下还有档时要显式 force。

### AI 绑定

`PUT /agents/{id}/config` 接受 `llm_profile_id` 与 `voice_profile_id`，
两段逻辑合并成 `agent_service._bind_profile(db, agent, kind=..., profile_id=...)`，只判三件事：

1. 档存在；
2. 档所属厂商的 `kind` 与要绑的种类一致（语音档不能绑成 LLM）；
3. 档属于**操作者自己**或**这家 AI 的主人**（管理员不限）。

第 3 条是有意的放宽：合作者可以把自己账号下的档绑到自己管理的 AI 上——用谁的 Key 谁付钱。
运行时解析不再按 owner 复核。

语音换档会调 `_invalidate_voice_probe()`：旧结论是上一个地址的答案，必须作废。

## 4. 前端结构

```
components/api-config/
  useApiDialogs.tsx    两个编辑器 + 选厂商弹窗的**唯一**开关；按 kind 取数
  ProviderCards.tsx    厂商卡片（mode="manage" 管理 / "pick" 选档），手风琴、默认折叠
  ProviderEditor.tsx   唯一能改厂商的地方（地址/清单/自定义默认 Key/能力声明）
  ProfileEditor.tsx    编辑一条配置档
  ProviderPickModal    「设置自定义默认 Key」的厂商选择
  KeyMark.tsx          「已设置 Key」的钥匙角标 + 说明（悬停/点击都出）
  ApiConfigSection     设置页一整块（标题 + 卡片）
  ProfilePicker        AI 详情「API」页签，复用 ProviderCards mode="pick"
```

- 设置页渲染两块：`<ApiConfigSection kind="llm" />` 与 `<ApiConfigSection kind="voice" />`。
- AI 详情：`<ProfilePicker agentId={id} kind="llm|voice" />`，点一行就 `PUT /agents/{id}/config`。
- 厂商字段**只在 ProviderEditor** 维护，配置档里不再放一份（避免两处漂移）。
- 内置厂商**点开只预填、保存才落库**（不再"点一下就被加入配置"）。
- 已绑的那条**再点一次即取消**：`PUT` 传 `null` 把指针清空（`_bind_profile(profile_id=None)`），不是删除配置档。

## 5. 迁移

| 版本 | 做什么 |
| --- | --- |
| 0123 | 建两张表 + 两个指针列；`users.api_*` → 兜底厂商 + 兜底配置档 |
| 0124 | 每个 AI 的自带配置 → 配置档；与兜底等价的复用兜底，有差异的新建并去重 |
| 0125 | 每条 `agent_voice_configs` → 语音厂商 + 配置档，并绑定 `voice_profile_id` |

三条都可重放：`downgrade` 只清指针与迁移出来的档（`name LIKE '%· 迁移配置%' / '%· 迁移语音%'`），
再 `upgrade` 结果一致。老库 `alembic upgrade head` 一次到位；新库 `create_all + stamp head`。

0125 可重复执行：按「同一用户 + 同根地址」复用已有厂商，按「厂商 + 音色 + 副型号」复用配置档
（否则每跑一次就多一张 0 档的空壳卡片）。prestart 的迁移集合指纹是**内容哈希**——原先用
「大小 + mtime」，保存一下文件就会白跑一次 upgrade。

## 6. 约束与坑（改之前先看）

- **跨厂商永不借 Key / 模型**（见 §2），改回退链时别顺手"复用一下上一层的 Key"。
- **配置档整包生效**：任何"档里空就借上一层的地址"都会把两家拼在一起。
- **语音有两个来源**：选档时用档；没选时用 `agent_voice_configs` 行上那五个历史字段（老数据兼容）。
  解析层只读一处所以没有歧义，但确定不再支持手填后应把这几列删掉。
- **大表单弹窗不要 `backdrop-blur`**：滚动时每帧重算整屏模糊，长表单会卡死。
- **`Dialog` 必须 portal 到 body**；页面级浮层（宽度拖条等）层级不得超过 `z-modal`。
- **两张表统一用 `credentials_encrypted`**：厂商行保存默认凭据组，配置档行保存覆盖凭据组；
  键由协议分支引用的认证方案字段表声明，值是 Fernet 加密的 JSON。写入端必须显式赋值——
  SQLAlchemy 允许在实例上挂任意属性，属性名写错既不报错也不落库（表现：填了凭据、点保存、
  重开还是空）。回落按整组进行：配置档的凭据集完整时整组使用，否则整组使用厂商默认；保存时
  必填字段不齐即拒绝。
- **ORM 列必须用 `Column(...)` 包**：`options` 漏掉包装时 ORM 根本没映射这一列，运行时读到的是
  类型对象，回复链路每轮在 `provider_info_of` 里抛 `AttributeError`，AI 全线不回消息。
- Key 只回末四位，没有"读出明文"的接口。

## 7. 本地推理服务（ollama / vLLM / LM Studio）

这类端点不校验 Key，所以「没 Key 就不发请求」的旧判断在这里是错的（2026-11 真机：配置档选好了、
Key 留空，worker 直接发「缺少 API Key」并跳过，请求根本没出去）。现在的口径：

- **选了配置档就照常请求**（`credit_source == "profile"`），空 Key 只是不带 `Authorization` 头；
  真需要 Key 的服务会回 401，那时提示「Key 无效」比「缺少 Key」准确。
- **超时单独放宽**：`llm._request_timeout()` 按 `is_local_endpoint()` 分流，本地/内网走
  `LLM_LOCAL_TIMEOUT_SECONDS`（CPU 上跑 7B，一轮两三分钟是常态）。
- **没有原生函数调用就走文本协议**：`utils/pure/tool_text_protocol.py` 把工具写进 system 前缀、
  模型在正文里写调用标记。调用标记要等整段输出才解析得出，所以这条路径**强制非流式**。
- **模型以配置档为准**：档里显式选的 `primary_model` 优先，不被厂商行的模型清单覆盖
  （旧清单里没有它就会被静默换成全局默认，发到本地服务上每轮 `model not found`）。
- **模型清单不写死**：预设里的 ollama 不带 `models`（`chat_model` 也去掉了）——本机装了什么只有
  端点知道，写死几个名字既漏也不准，还诱导人手打一个不存在的 id。清单由编辑器里的「刷新模型」
  现取：`POST /user/test-api-connection` → `/v1/models`，404 再退 `/api/tags`；结果**只追加不覆盖**
  （手动改过的显示名、手动删掉的行都保留，避免把正在跑的 AI 弄断）。不自动刷新：
  `ollama pull` 之后用户自己点一下。
