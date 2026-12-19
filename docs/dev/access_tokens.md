# 访问令牌（access tokens，界面名「访问令牌」）

> 一句话：把「谁能以什么身份调用什么」收成一张可查、可撤的表。
> 外驻协议里的令牌语义见 [agent_endpoint.md](./agent_endpoint.md) §4.6；本文只定「令牌怎么发、怎么看、怎么撤」。
>
> 第六版（2026-12-05，契约冻结）：五轮评审收口。最后一轮的实质修复是 `to_epoch` 不用 `.timestamp()`（naive UTC 下会按本地时区解释）、`cpt_` 上下文与登录态同形，以及 `require_admin` 对个人令牌关门。§13 按轮记录 58 条意见的采纳与驳回。

## 0 定位与非目标

平台现在有四类凭证，其中只有一类能自助管理（`agent_endpoints`，且只能从「AI 详情 → 接入点」侧面进入）。用户要的是 GitHub PAT 那种体验：一个人名下多把令牌，看得见前缀、作用域、最后使用与过期，随时可撤。

本文定义两件交付：

1. **两类可管理令牌**：外驻令牌（既有）与个人令牌（新增）。
2. **一个统一列表**（设置页「访问令牌」标签），按类型混排，支持双向跳转。

非目标：

- 不做 OAuth2 授权服务器，不签第三方 client；
- 不做跨实例的联邦令牌；
- 不把权限细到单个工具——那一层已有 `tool_scope`（all / minimal / none），见 §4.1。

## 1 名词

| 词 | 指什么 |
|---|---|
| 外驻令牌 | 既有凭证，明文以 `cpe_` 开头（`TOKEN_PREFIX`），身份 = 一只 AI |
| 个人令牌 | 新增凭证，明文以 `cpt_` 开头，身份 = 一个用户 |
| 前缀 | 明文前 12 个字符（`cpe_` + 8，见 `_DISPLAY_CHARS`），用于人工辨认是哪一把 |
| scope | 个人令牌能做什么，见 §4.2 |
| 确认票据 | `ct_` 开头，5 分钟，绑定「用户 + 动作类别」；只存内存，不落库、不进 URL |
| 设备码 | `XXXX-XXXX` 八位码，栖木发起、平台确认，用来在「不交密码」的前提下完成授权 |
| 设备密钥 | `ds_` 开头，宿主轮询设备码状态用；只存哈希，只在申请响应里出现一次 |
| 交换券 | `dx_` 开头，一次性、5 分钟，宿主凭它把「用户已批准」换成一次令牌明文 |
| 连接票据 | `agent_connect_tickets`：5 分钟、用一次作废，只用于长连接握手，不是令牌 |

设备密钥与交换券刻意用不同前缀（`ds_` / `dx_`）：它们走不同的端点、生命周期不同，日志里混成一种，排查时要靠猜。

## 2 凭证全景

| 凭证 | 存放 | 生命周期 | 可管理 |
|---|---|---|---|
| 登录态 JWT | 浏览器 `localStorage.access_token` | 会话 | 否（登录 / 登出） |
| 外驻令牌 | `agent_endpoints.token_hash` | 长期，可撤销 | 是 |
| 个人令牌 | `user_tokens.token_hash` | 长期，可过期 | 是（本次新增） |
| 确认票据 | 不落库（JWT，`typ=confirm`） | 5 分钟 | 否 |
| 设备密钥 | `agent_device_authorizations.device_secret_hash` | 与设备码同寿（5 分钟） | 否（不进列表） |
| 交换券 | 不落库（HMAC 重算），库里只存 `exchange_hash` | 批准后 5 分钟、一次性 | 否（不进列表） |
| 连接票据 | `agent_connect_tickets.token_hash` | 5 分钟、一次性 | 否（不进列表） |
| AI 的 `api_token` | `agents.api_token` | 长期 | 否（V0 遗留，不在本文范围） |

票据不进列表的理由：5 分钟就作废，列出来只会制造噪音。每把令牌的详情里显示「最近使用」即可。

## 3 两类令牌的身份模型

这是第一版最含糊的地方，先钉死。两类令牌不是同一种东西的两种展示，而是两种身份：

| | 外驻令牌 | 个人令牌 |
|---|---|---|
| 身份 | 用户 + **一只 AI** | 用户 |
| 存哪 | `agent_endpoints`（`agent_id` 非空） | `user_tokens`（无 `agent_id`） |
| 能调的接口 | `/agent-endpoint/*` 协议族 | 白名单的用户级 REST（附录 A） |
| 权限粒度 | 协议族固定集合 + `tool_scope` 三档 | scope 词表（§4.2） |
| 失效路径 | 撤销（软删，留 `revoked_at`） | 撤销 / 过期 |

**个人令牌不绑 AI，但每个接口都在资源层校验归属。** 例：`PATCH /api/agents/{id}/profile` 要求 `agents.owner_id = token.user_id`，否则回 `404`（不回 `403`——`403` 等于告诉对方「这个 id 存在但不归你」）。写 scope 不需要令牌绑 AI，因为「改谁的资料」由请求路径里的 `agent_id` 决定，令牌只决定「能不能改资料这一类」。

**个人令牌永远不能调用 `/agent-endpoint/*`**，那两个协议族只认 `Authorization: Bearer cpe_…`。反之外驻令牌也不走用户级 REST——这样两套认证不交叉，不会出现「一把令牌一半有权一半没权」的状态。

**个人令牌不能授予 `tokens:manage`，也不能签发或撤销令牌。** 令牌管理永远只允许登录态 + 二次确认，否则泄漏一把令牌就等于泄漏「无限增殖令牌」的能力。

### 3.1 个人令牌怎么接进认证链（白名单，不是黑名单）

现在 `app/utils/auth.py:get_current_user` 只认登录态 JWT。个人令牌要能用，必须在这里开口子——但**不能**开口子之后就算「有身份」，否则一把 `profile:read` 的令牌能调改密码、登出、改 API Key 这类路由。

做法：

1. `get_current_user` 增加 `cpt_` 分支：查 `user_tokens`（未撤销、未过期），返回同形的 `{"user_id": …}`，并把 `token_id`、`scopes`、`auth_type="token"` 放进 `request.state`；
2. 新增依赖 `require_scope("profile:write")`：**没有被显式标注的路由一律拒绝个人令牌**（`403` `{"code": "token_scope_undeclared"}`）；
3. 只给附录 A 那几条路由标注 scope，其余路由对个人令牌天然不可见。

四条硬边界，写死在这里，不留给实现者临场判断：

- **`require_scope` 只对 `cpt_` 生效。** 登录态 JWT（`auth_type="login"`）走原有鉴权，**不被任何 scope 拦截**——浏览器里的人是全权用户，给他按令牌 scope 卡权限只会把正常用户挡在门外。
- **`cpt_` 只认 `Authorization` 头，不接受 `?token=` 查询参数。** `get_current_user` 支持查询参数是为了 `img` / 下载链接这类场景（见其 docstring），个人令牌若走 URL，就会被写进访问日志、Referer 与浏览器历史。分支里显式拒绝。
- **`cpt_` 的上下文与登录态同形，但 `role` 恒为 `"user"`。** 字段是 `{"user_id", "username", "role"}`——缺字段会让下游 `current_user["username"]`（审计要记操作者）直接 KeyError，同形是必须的。但 `role` **不继承真实角色**，永远 `"user"`；`username` 只用于展示与审计，不参与鉴权。所有按 `role == "admin"` 判定的路由对个人令牌天然不可见，能碰到的最大范围就是附录 A。
- **`POST /api/tokens/reauth` 显式声明只认登录态**（`auth_type="login"` 且非 `cpt_`），不靠「它没被标注所以意外拒绝」——那种安全依赖一次重构就会消失。
- **`require_admin` 必须先看 `auth_type`。** 它现在的实现是 `load_user_role(db, user_id) == "admin"`（`app/utils/auth.py:134`），查的是**库里这个人的真实角色**，跟用什么凭据进来无关。不管这一条，一个 admin 用户拿个人令牌调管理路由，会被查成 admin 然后放行——上面的「`role` 恒为 `"user"`」只挡住了 `current_user["role"]` 那一类判定，挡不住查库那一类。修法是在 `require_admin` 开头加一行：`auth_type == "token"` 一律 `403`。写在共享依赖里，所有管理路由一起闭合，不用逐个改。

安全默认：新增接口忘记标注的后果是「个人令牌用不了」，而不是「个人令牌什么都能干」。

## 4 scope

### 4.1 为什么外驻令牌不进这张词表

外驻令牌的权限今天由两样东西决定：协议族本身（能取事件、能投递、能回状态、能读写资料、能走分片上传）与 `tool_scope`（all / minimal / none）。再叠一层 scope 就是同一件事的第三种表达——三处不一致时没人知道该信哪个。

所以：**外驻令牌不新增 `scopes` 列，也不参与收窄**。它只有「生效 / 已撤销」两种状态，粒度调整走已有的 `tool_scope`。

（第一版打算给 `agent_endpoints` 加 `scopes` 并兼容 `NULL = 全量`。评审指出这条兼容会让未来新增的 scope 自动落到旧令牌上。取消这一列，风险面直接消失，比写一条「NULL 等价于冻结集合」的兼容规则干净。）

### 4.2 词表（只用于个人令牌）

| scope | 允许 | 说明 |
|---|---|---|
| `profile:read` | 读自己名下 AI 的资料（名字、状态、群、头像 URL） | |
| `profile:write` | 改资料与换头像 | 需要指明改哪一只 AI |
| `uploads:write` | 走分片上传通道 | 只上传，不读取别人的文件 |
| `sessions:read` | 读自己名下 AI 的会话列表 | 会话内容属于 AI，不在本期 |

规则：

1. 创建时勾选；事后只能**收窄**，扩大必须撤销重发。
2. 未知 scope → `422`，错误体列出认不出的名字（不静默丢弃）。
3. 缺 scope → `403`，错误体带 `missing_scope`。
4. 收窄立即生效：认证路径每次请求都查库（`endpoint_service.authenticate` 就是一条 `SELECT … WHERE token_hash=… AND revoked_at IS NULL`），不依赖缓存，不需要重启。
5. 词表里没有 `memory:*`：记忆的粒度归 `tool_scope`，两处都表达会造成隐式依赖。

## 5 表结构增量

### 5.1 `agent_endpoints`：不改表

管理界面需要的列都已经在表里，逐列对照：

| 列表要显示 | 现有列 | 说明 |
|---|---|---|
| 前缀 | `token_prefix` | 创建时写入 |
| 所属 AI | `agent_id` → `agents.name` | |
| 名字 | `name` | |
| 最后使用 | `last_seen_at` | 写入节流 60 秒（`_LAST_SEEN_WRITE_SECONDS`） |
| 创建时间 | `created_at` | |
| 状态 | `revoked_at` | 非空 = 已撤销 |
| 过期 | —— | 不加：外驻是长驻进程，过期只会制造「半夜断连」，失效路径只保留撤销 |

### 5.2 新增 `user_tokens`

一条 alembic 迁移（`0150_user_tokens`，含 `downgrade`）：

```sql
CREATE TABLE user_tokens (
  id            SERIAL PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name          VARCHAR(60) NOT NULL DEFAULT '',
  token_hash    VARCHAR(64) NOT NULL,              -- sha256(明文)，唯一
  token_prefix  VARCHAR(16) NOT NULL DEFAULT '',
  scopes        TEXT NOT NULL,                     -- JSON 数组（json_column）
  expires_at    TIMESTAMP NULL,                    -- NULL = 不过期
  last_used_at  TIMESTAMP NULL,
  created_at    TIMESTAMP NOT NULL DEFAULT now(),
  revoked_at    TIMESTAMP NULL
);
CREATE UNIQUE INDEX uq_user_token_hash ON user_tokens (token_hash);
CREATE INDEX ix_user_tokens_user ON user_tokens (user_id, revoked_at);
```

### 5.3 新增 `agent_device_authorizations`

```sql
CREATE TABLE agent_device_authorizations (
  id                   SERIAL PRIMARY KEY,
  code                 VARCHAR(16) NOT NULL,          -- 统一大写存储
  device_secret_hash   VARCHAR(64) NOT NULL,          -- sha256(ds_…)
  exchange_hash        VARCHAR(64) NULL,              -- sha256(dx_…)，兑换成功置 NULL
  client_name          VARCHAR(60) NOT NULL DEFAULT '',
  client_host          VARCHAR(120) NOT NULL DEFAULT '',
  requested_agent_id   INTEGER NULL,                  -- 宿主申请的候选，nullable
  approved_agent_id    INTEGER NULL,                   -- 用户批准时选定的 AI（第三轮补）
  owner_id             INTEGER NULL,                   -- 批准人
  requester_ip         VARCHAR(64) NOT NULL DEFAULT '',
  status               VARCHAR(12) NOT NULL DEFAULT 'pending',  -- pending|approved|denied|expired
  endpoint_id          INTEGER NULL,                   -- exchange 成功后才写
  approved_at          TIMESTAMP NULL,
  exchange_expires_at  TIMESTAMP NULL,                 -- 交换券自己的 5 分钟（第三轮补）
  delivered_at         TIMESTAMP NULL,
  expires_at           TIMESTAMP NOT NULL,             -- 设备码本身的 5 分钟
  created_at           TIMESTAMP NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_device_code ON agent_device_authorizations (code);
CREATE INDEX ix_device_expires ON agent_device_authorizations (expires_at);
```

**两列为什么必须分开**：`approved_agent_id` 存「用户批准时选定的 AI」——确认页允许改选，宿主申请的 `requested_agent_id` 只是候选，改选结果必须有地方落。`exchange_expires_at` 是交换券的有效期，与设备码的 `expires_at` 解耦：设备码固定 5 分钟，用户在 4:59 批准，券也应当是完整的 5 分钟，而不是只剩 1 秒。

**清理**：不引入调度器，沿用 `upload_chunks.cleanup_stale` 的惰性清理模式——每次 `POST /api/tokens/device` 时检查距上次清理是否超过 1 小时，是则删掉 `COALESCE(exchange_expires_at, expires_at) < now() - 1 小时` 的行。过期一小时内的行留着，是为了让「刚过期」的轮询还能拿到 `expired` 而不是 `404`。

**时间字段为什么不用 `TIMESTAMPTZ`**：全站已有列都是 naive UTC（`utc_now()` 写入、`as_utc()` 读出）。只把这两张表换成带时区，会造出两种时间语义，在 join 与比较处引入 aware/naive 混用错误——这比时区坑更难查。跟随全站约定，转换只发生在 API 边界。

## 6 接口契约

统一前缀 `/api/tokens`。读要登录态；写要登录态 + 确认票据（§6.6）。

### 6.1 列表

`GET /api/tokens?type=all|endpoint|user&status=active|revoked|expired&limit=50&cursor=`

两类混排，按 `created_at` 降序。`cursor` 是签名串：`base64url(created_at|type|id) + "." + base64url(HMAC-SHA256(key, payload))`，校验不过回 `422`。key 与交换券同源（JWT 签名密钥）但用不同标签派生（`b"token-cursor-v1"`）——同一把密钥的两套用途不能共用一个标签，否则一处实现错了另一处跟着失守。签名成本极低，顺手把「改 cursor 翻到任意位置」这条堵掉。`limit` 上限 100。

```json
{
  "tokens": [
    {"type": "endpoint", "id": 12, "name": "栖木 · 大肥鱼", "prefix": "cpe_3f9c1e2a",
     "agent": {"id": 73, "name": "大肥鱼"}, "scopes": null,
     "last_used_at": "2026-12-05T10:25:55Z", "expires_at": null,
     "status": "active", "created_at": "2026-12-04T09:00:00Z", "revoked_at": null},
    {"type": "user", "id": 40, "name": "CI 脚本", "prefix": "cpt_77ab0c11",
     "agent": null, "scopes": ["profile:read"],
     "last_used_at": null, "expires_at": "2027-01-01T00:00:00Z",
     "status": "revoked", "created_at": "2026-12-01T12:00:00Z",
     "revoked_at": "2026-12-02T08:00:00Z"}
  ],
  "next_cursor": null
}
```

`status` 由后端算（`active` / `revoked` / `expired`），前端不自己比时间。`scopes` 对 `type=endpoint` 恒为 `null`（权限由协议族固定），界面上显示「协议族固定」而不是留空。

### 6.2 创建个人令牌

`POST /api/tokens`，需 `X-Confirm-Ticket`：

```json
{"name": "CI 脚本", "scopes": ["profile:read"], "expires_in_days": 90}
```

- `name` 1–60 字；
- `scopes` 非空，只接受 §4.2 的项；
- `expires_in_days` 0 = 不过期，上限 365；
- `201` → `{"id": 40, "token": "cpt_…", "prefix": "cpt_77ab0c11"}`。

**明文只在这一条响应里出现**，之后任何接口都只回前缀。

### 6.3 收窄

`PATCH /api/tokens/user/{id}`，需 `X-Confirm-Ticket`：

```json
{"scopes": ["profile:read"]}
```

- `name` 与 `scopes` **互相独立、都可选**，但至少给一个（空 body → `422`）：只传 `name` 就是改名，只传 `scopes` 就是收窄；
- `scopes` 只能是当前集合的**子集**，出现新 scope → `422` 并回 `{"added": [...]}`；
- 已撤销 **或已过期**的令牌不可收窄 → `409`（两者都回 409，与撤销一致，前端只需要一种处理分支）；
- 生效时间：下一条请求（§4.2 规则 4）。

外驻令牌**没有收窄接口**：它的粒度是 `tool_scope`，走 AI 详情已有的接入点设置。

### 6.4 撤销

```
DELETE /api/tokens/user/{id}              → {"revoked": true}
DELETE /api/tokens/endpoint/{endpoint_id} → {"revoked": true}
```

**路径带 type**：两张表的自增 id 会撞（外驻 id=12 与个人令牌 id=12 同时存在），只靠前端传 type 是不可接受的安全边界。类型进路径，后端按类型走不同的校验：

- `user`：`user_tokens.user_id = 当前用户`，否则 `404`；
- `endpoint`：先按归属筛出 `agent_id`，再转调已有的 `endpoint_service.revoke(endpoint_id, agent_id)`，不属于当前用户名下的 AI → `404`。

撤销是**软撤销**（置 `revoked_at`，不删行，留给审计），幂等：已撤销再撤一次回 `200`。

撤销外驻令牌后，平台**主动断开**它的响铃长连接：`endpoint_connections` 已有按 `endpoint_id` 的 socket 注册表，撤销时新增一个 `close(endpoint_id)` 方法按 `4401` 关闭全部连接。否则「撤销后正在运行的外驻会断开」这句文案不成立（HTTP 请求会因为每次查库立刻 401，但长连接会继续挂着）。

### 6.5 设备码

| 步骤 | 接口 | 谁调 | 认证 |
|---|---|---|---|
| 申请 | `POST /api/tokens/device` | 栖木宿主 | 无（限速 5 次/分钟/IP） |
| 轮询 | `GET /api/tokens/device/{code}` | 栖木宿主 | `Bearer ds_…` |
| 确认 | `POST /api/tokens/device/{code}/approve` | 用户浏览器 | 登录态 + 确认票据（`act=device_approve`） |
| 拒绝 | `POST /api/tokens/device/{code}/deny` | 用户浏览器 | 登录态 + 确认票据（`act=device_approve`） |
| 兑换 | `POST /api/tokens/device/exchange` | 栖木宿主 | `Bearer dx_…` |

**两个端点各自只接受自己那一种前缀**：轮询只认 `ds_`、兑换只认 `dx_`，混用一律 `401`（不是 `403`——形态不对说明拿错了东西，不是权限不够）。

**设备码一律先 `upper()` 再查**：码是 base32 大写，用户手抄可能写小写。存储侧统一大写，查询侧先归一化——用户输入小写不该换来一个「码无效」。

#### 申请

请求体（宿主携带的是**候选**，平台不信任）：

```json
{"client": {"name": "dsh-web", "host": "mac-mini", "version": "0.4.2"},
 "requested": {"agent_id": 73, "agent_name": "大肥鱼"}}
```

`agent_id` 可空：宿主知道就带（从本地实例配置读），不知道就只带名字。确认页把它当默认选中项——若该 id 不存在或不属于当前用户，**不报错**，改为要求用户自己选。

响应：

```json
{"code": "K7QF-2M9H", "device_secret": "ds_…", "expires_in": 300,
 "approve_url": "https://<public_base_url>/device/approve?code=K7QF-2M9H",
 "absolute": true}
```

`approve_url` 是**完整 URL**，取 `settings.public_base_url`。该配置为空时不拼域名、回相对路径并带 `"absolute": false`，让宿主自己知道要补域名——不在两端各猜一次。

#### 确认

请求体：

```json
{"agent_id": 73}
```

`agent_id` 必填（用户选定的那一只，可以从 `requested` 预填但必须显式提交）。平台校验它属于当前用户，否则 `404`。

条件更新，并发只成功一次：

```sql
-- 前五个值全部在 Python 侧算好再传进来：券的签名输入必须与落库的值逐字节一致，
-- 交给数据库 now() 生成、再读回来重算，会因时钟差一秒而算不出同一张券。
UPDATE agent_device_authorizations
SET status = 'approved',
    owner_id = :user_id,
    approved_agent_id = :agent_id,
    exchange_hash = :exchange_hash,              -- sha256(券)
    exchange_expires_at = :exchange_expires_at,  -- Python 传入，不是 now() + interval
    approved_at = now()
WHERE code = :code AND status = 'pending' AND expires_at > now();
```

影响行数为 0 → `409`（已被处理或已过期）。重复 `approve`、`deny` 之后再 `approve` 都是这条路径。

`deny` 同理：`… SET status='denied', owner_id=:user_id WHERE code=:code AND status='pending' AND expires_at > now()`，0 行 → `409`。

**批准响应只回一件事**：`{"status": "approved"}`。

第一版在批准响应里给了 `exchange_ticket`——多余泄露面：宿主靠轮询拿券，浏览器拿到没有任何用途，却多出页面、内存、截图、日志四条泄露路径。删掉。

**交换券在批准时就地生成**，而不是轮询时：

```
exchange_expires_at = utc_now() + timedelta(seconds=300)   # Python 侧算，不用 SQL 的 now()
exchange_ticket = "dx_" + base64url(HMAC-SHA256(key,
    code + ":" + approved_agent_id + ":" + str(to_epoch(exchange_expires_at))))
exchange_hash   = sha256(exchange_ticket)
```

时间戳必须在 Python 侧算好再和券一起写进同一条 `UPDATE`：若用 SQL 的 `now()` 落库、再读回来算签名，数据库时钟与进程时钟差一秒，重算出来的券就与写入的哈希对不上——这和第三轮那个「拿 `endpoint_id` 算券」是同一类错误的另一种形态。

**`to_epoch()` 不能用 `datetime.timestamp()` 实现**：naive datetime 的 `.timestamp()` 按**本地时区**解释。库里存的是 naive UTC，当前容器恰好 `TZ=UTC` 所以碰巧正确——但这是一个隐式假设：自托管多实例只要有一台的 TZ 不是 UTC，同一个 `exchange_expires_at` 就会算出不同的整数，券不一致、幂等直接破掉，而且不会有任何报错。

正确实现只有一个：

```python
from calendar import timegm

def to_epoch(dt: datetime) -> int:
    """naive UTC → Unix 秒。绝不能用 dt.timestamp()（会按本地时区解释）。"""
    return timegm(dt.timetuple())
```

放进 `app/utils/pure/timeutil.py`（那里已经有 `utc_now` / `as_utc` / `to_iso`），作为唯一入口。仓库里现有的 `.timestamp()` 散用（`groups.py`、`dm.py`、`frame_usage.py`）也依赖 `TZ=UTC` 这个假设，但那是既有代码，不在本次范围——新代码不许再新增一处。

第三版在这里写错过一次：签名输入里放了 `endpoint_id`，但批准那一刻 `AgentEndpoint` 还没创建，券根本算不出来。改用批准时已经确定的三个值——`code` 唯一、`approved_agent_id` 刚写入、`exchange_expires_at` 刚算好——重算稳定、不存明文、幂等成立。

**key 的来源与轮换**：复用 JWT 签名密钥（`app/utils/pure/secret_bootstrap.py` 自举的那一个），用固定标签 `b"token-exchange-v1"` 派生，不另立配置项。轮换密钥前先清空未兑换的授权：

```sql
UPDATE agent_device_authorizations
SET status = 'expired', exchange_hash = NULL
WHERE status = 'approved' AND delivered_at IS NULL;
```

否则旧券的哈希还在，宿主拿旧券来兑换却对新密钥验证失败，只会得到一个解释不清的 `410`。

宿主侧要有一条对应行为：轮询拿到 `expired` 就**重新走一遍设备码流程**，不要原地重试。这一条也写进轮换操作手册——否则运维看到 `expired` 会以为是码过期，重开一个码又卡在同一个地方。

#### 轮询

```
pending  → {"status": "pending"}
approved → {"status": "approved", "exchange_ticket": "dx_…", "expires_in": <剩余秒>}
denied   → {"status": "denied"}
expired  → {"status": "expired"}
```

**返券条件写死**：

```sql
status = 'approved' AND delivered_at IS NULL AND exchange_expires_at > now()
```

满足时**每次轮询都回同一张券**（不是「只回一次」）：宿主拿到券后若 `exchange` 网络失败，重试轮询必须还能拿到，否则一次抖动就把流程锁死。因为券是 HMAC 重算出来的，「重发」就是再算一遍——**重算时从库里读回 `code` / `approved_agent_id` / `exchange_expires_at` 三个原值，不再调用 `now()`**。签名的输入是落库的旧值，不是重算时的新值，否则「同一张券」这个前提就不成立。

不满足时：`delivered_at IS NOT NULL` 或 `exchange_expires_at <= now()` → `expired`。

#### 兑换

`POST /api/tokens/device/exchange`，`Bearer dx_…`。

**整个兑换是一个事务**：

```
BEGIN
  UPDATE agent_device_authorizations
  SET delivered_at = now(), exchange_hash = NULL
  WHERE exchange_hash = :sha256(券) AND status = 'approved'
    AND delivered_at IS NULL AND exchange_expires_at > now();
  -- 影响行数 0 → ROLLBACK，回 410
  INSERT INTO agent_endpoints (agent_id, name, token_hash, token_prefix, created_by, …);
  -- 失败 → ROLLBACK，券不被消耗（delivered_at 回滚，宿主可重试）
COMMIT
```

竞态由条件更新兜住：并发两个请求，只有一个的 `UPDATE` 能命中，另一个拿到 0 行回 `410`。创建 `AgentEndpoint` 与消费券在同一事务，避免「券已消耗、endpoint 没建出来」。

成功响应：`{"token": "cpe_…", "endpoint_id": 12}`，明文只此一次。

**创建 endpoint 时的 name 规则**（写死一处，不留给实现者自由发挥）：

```
name = client_name + " · " + approved_agent_name
```

例：`dsh-web · 大肥鱼`。`client_name` 为空时退化为 `approved_agent_name`。

`exchange_hash` 只在兑换成功时置 `NULL`；轮询是否需要回券只看 `delivered_at` 与 `exchange_expires_at`，不看 `exchange_hash` 是否为空。两件事分开记，语义不互相污染。

### 6.6 二次确认

`POST /api/tokens/reauth`，body `{"password": "…", "purpose": "token_write"}` → `{"confirm_ticket": "ct_…", "expires_in": 300}`。

- 票据是 JWT：`typ=confirm`、`sub=<user_id>`、`act=<purpose>`、`exp=+300s`；
- `purpose` 只有两个值：`token_write`（创建 / 收窄 / 撤销令牌）与 `device_approve`（确认页批准或拒绝）。写接口校验 `act` 匹配，票据不能跨用途复用；
- 所有写接口要求 `X-Confirm-Ticket` 头，缺失 → `403` `{"code": "confirm_required"}`；
- 密码错误限速：5 次/分钟/用户，连续 10 次锁 15 分钟（复用 `SlidingWindow`）；
- 不做一次性：它只在 5 分钟内有效且必须已有登录态，硬做一次性要落一张表，收益不抵复杂度。

**票据只存前端内存**：React 组件里的 `useState` / `useRef`，用完立刻 `setTicket(null)`。不进 `localStorage`、不进 `sessionStorage`、不进 URL、不打日志。页面刷新就作废——宁可让用户再输一次密码，也不留一个可被 `localStorage` 读取的写入凭据。

## 7 授权时序

```mermaid
sequenceDiagram
  participant P as 栖木宿主（DSH 侧）
  participant S as Copree 平台
  participant B as 用户浏览器
  P->>S: POST /api/tokens/device（client + requested.agent）
  S-->>P: code + device_secret（300 秒）
  P->>B: 显示链接 / 二维码（approve_url 是完整 URL）
  B->>S: 打开 /device/approve?code=…（已登录，独立页，无 iframe）
  S-->>B: 展示客户端、IP、时间、候选 AI
  B->>S: POST reauth（purpose=device_approve）
  B->>S: POST approve（带票据，body 带 agent_id）
  S-->>B: {"status":"approved"}（不含任何票据）
  P->>S: GET /api/tokens/device/{code}（Bearer ds_…）
  S-->>P: approved + exchange_ticket（未兑换前每次调用都回同一张）
  P->>S: POST /api/tokens/device/exchange（Bearer dx_…，一个事务）
  S-->>P: token（明文，仅此一次）+ endpoint_id
  P->>P: 令牌加密落盘，登记实例
```

三个不变量：**确认只发生在平台域名下**；**浏览器永远拿不到交换券与明文**；**明文只出现在 exchange 那一次响应里**。

## 8 安全

### 8.1 威胁模型

| 威胁 | 场景 | 缓解 |
|---|---|---|
| 点击劫持 | 把确认页嵌进 iframe，诱导点「允许」 | 确认页路由 `/device/approve` 单独加 `X-Frame-Options: DENY` 与 `frame-ancestors 'none'`（§8.2）；「允许」要求确认票据 |
| XSS 窃取登录态 | 任意 XSS 读 `localStorage.access_token` | 令牌写操作要求密码换的确认票据（XSS 拿不到密码）；中期迁 httpOnly cookie |
| 确认票据重放 | 抓到 5 分钟内的票据，重做一类写操作 | 票据只存在前端内存（刷新即失效）+ 用完即弃；绑定动作类别（`act`），不能跨用途；5 分钟窗口是已知取舍 |
| 令牌泄露 | 库、日志、URL 泄露 | 只存 `sha256`；列表只显示前缀；禁止令牌进 URL 与日志 |
| 重放 | 抓到确认请求重放 | 确认票据 5 分钟、绑用户 + 动作；设备码 5 分钟；交换券一次性（条件更新交付） |
| 越权 | 拿 A 的令牌调 B 的资源 | 个人令牌按资源校验归属，越权回 `404`；外驻令牌只作用于自己那一只 AI |
| 令牌增殖 | 泄漏的个人令牌再签新令牌 | 个人令牌不能授予 `tokens:manage`，令牌页写操作只认登录态 + 票据 |
| 钓鱼 | 假冒确认页骗点允许 | 确认页显示客户端、主机、IP、时间、AI；默认焦点在「拒绝」 |
| 暴力猜码 | 猜设备码 | 8 位 base32（去 `0O1I`），5 分钟，5 次/分钟/IP，连续失败 10 次作废；全局另由 nginx `limit_req` 兜底（单 IP 限速挡不住分布式慢速猜） |
| 伪造 IP | 自报 `X-Forwarded-For` 骗过确认页 | 只信可信代理追加的跳（`_is_trusted_proxy` + `x-real-ip`），其余忽略 |
| 设备码表膨胀 | 匿名申请把表写大 | 惰性清理（§5.3），删过期一小时以上的行 |
| 交换券公式退化 | 批准时信息不足导致券可预测 | 签名输入只用批准时已确定且不可猜的字段（`code` + `approved_agent_id` + `exchange_expires_at`） |

### 8.2 frame 防护的正确落点

全站 `X-Frame-Options` 不能一刀切：世界页面允许被其它实例 iframe 嵌入，DSH 也用 iframe 托管主站（`?embed=1`）。这两条是产品能力，不是漏洞。

落法：nginx 不按 location 硬编码，而是按 `$request_uri` 判断——

```nginx
map $request_uri $frame_deny {
    default "";
    "~^/device/" "DENY";
}
map $request_uri $frame_ancestors {
    default "";
    "~^/device/" "frame-ancestors 'none'";
}
```

在 `location = /index.html` 里：

```nginx
add_header X-Frame-Options $frame_deny always;
add_header Content-Security-Policy $frame_ancestors always;
```

空值不发头。SPA 回退走的是内部重定向到 `/index.html`，那时 `$uri` 已经是 `/index.html`，原始路径只剩 `$request_uri` 能看——所以必须用它，不能在 `location /device/` 里加（加了也不会生效）。

令牌列表在设置页里（`/settings?tab=tokens`），**不用 header**：设置页可能被 DSH 嵌进 iframe，一刀切会把它弄白。改为页面内检测 `window.top !== window.self` → 只显示「请在浏览器中打开此页」，不渲染令牌数据。

### 8.3 禁止事项

- 不得在 URL 查询串里携带令牌明文（跳转只带 `endpoint_id` / `agent_id`）；
- 不得把 `Authorization` 头写进日志；
- 不得让浏览器侧（DSH 面板）接触令牌、交换券；它们只在宿主进程内使用；
- 不得在 `agent_device_authorizations` 里存令牌明文（§6.5 交换券）；
- 不得把确认票据存进 `localStorage` / `sessionStorage` / URL。

## 9 界面

### 9.1 设置页「访问令牌」标签（`/settings?tab=tokens`）

列表列：名称 · 类型（外驻 / 个人）· 前缀 · 所属 AI · scope · 最后使用 · 过期 · 状态 · 操作。

- 空态：「还没有外驻。点击「添加外驻」选择一只 AI 并创建。」
- `type=endpoint` 的 scope 列显示「协议族固定」，过期列显示「—」——留空会被当成没加载出来；
- **外驻行**：生效中提供「编辑」「管理外驻」「撤销」；已撤销或已过期只保留「管理外驻」。「编辑」打开与 AI 详情页共用的外驻配置弹窗，可修改名称、作用群与工具范围，不修改令牌本身；「管理外驻」跳转到 `/agents/<agent_id>?tab=endpoint`；「撤销」先 `reauth(purpose=token_write)` 换票据再确认。外驻令牌的 scope 由协议族固定，不提供 scope 编辑。
- **添加外驻**：列表顶部与空态提供「添加外驻」。选择一只 AI 后读取它的外驻状态：没有生效外驻时打开创建弹窗（与 AI 详情页共用）；已有生效外驻时显示提示与「前往外驻页签」，不创建第二条。
- **使用说明**：列表下方常驻使用说明，包含 MCP 配置步骤（Streamable HTTP、MCP 地址、Bearer 令牌）、令牌只显示一次、配置修改不换令牌与「一只 AI 同一时刻只有一个生效外驻」的限制，并提供 MCP 地址复制按钮。
- **个人令牌的操作有两项**：「编辑」进收窄弹层（只能减不能加，提交前先 `reauth(purpose=token_write)` 换票据）、「撤销」也要先 `reauth` 换票据再确认，不是只弹一个确认框；
- 撤销文案按类型分开写：外驻是「撤销后这把令牌立即失效，正在运行的外驻会断开」；个人令牌是「撤销后立即失效，使用它的脚本会收到 401」。把外驻的后果安在个人令牌上，用户会以为撤一个 CI 令牌会踢掉自己的栖木；
- 创建个人令牌用弹层：名称、scope 勾选、有效天数 → `reauth` → 成功后一次性展示明文 + 复制按钮 + 「关闭后不再显示」；

### 9.2 设备确认页 `/device/approve?code=…`

独立路由、独立布局（无侧栏、无导航），只做一件事：

```
dsh-web @ mac-mini 请求接入
地址：<IP> · 时间 <HH:MM>
接入：大肥鱼（AI #73）        ← 可改选自己名下的 AI
权限：作为外驻运行（完整工具面）
[拒绝]                    [允许]
```

- 默认焦点在「拒绝」；
- 「允许」需要先输密码换确认票据（`purpose=device_approve`），提交时带 `agent_id`；
- 不显示任何令牌明文或交换券；批准后只显示「已授权，可以回到栖木」。

### 9.3 双向跳转

| 从 | 到 | 携带 |
|---|---|---|
| AI 详情 → 接入点 → 管理 | `/settings?tab=tokens&focus=<endpoint_id>` | 只带 id |
| 令牌页 → 管理外驻 | `/agents/<agent_id>?tab=endpoint` | 只带 id 与页签 |
| 令牌页 → 添加外驻 | 选择 AI 后打开创建弹窗，或在已有生效外驻时跳转 `/agents/<agent_id>?tab=endpoint` | 只带 id 与页签 |

`focus` 只做高亮与滚动，不做过滤：跳过来仍看得到全量，避免「只剩一行」的困惑。

### 9.4 轮换引导

令牌页每一行给一个「轮换」动作，它不是新接口，只是把步骤串起来的引导。两类令牌的步骤不同，界面上要分开写——否则会引导用户去点一个不存在的按钮。

**个人令牌**

1. 在令牌页新建一把（同 scope、同有效期），拿明文；
2. 把新令牌填进使用方（CI 脚本）；
3. 回列表撤销旧的。

**外驻令牌**

1. 在 AI 详情里发起一次设备码流程（外驻令牌没有「直接创建」接口，明文只从 `exchange` 出）；
2. 宿主兑换拿到新令牌并落盘，确认长连接已用新令牌重连；
3. 回列表撤销旧的。

两类都遵循同一条顺序：**先建新的、再撤旧的**。反过来做，中间那段时间服务就是断的。撤销那一步仍然要求 `reauth`。

## 10 可观测性

审计写 `system_logs`（保留 90 天，由 `audit_log_retention_days` 统一清理）：`token_created` / `token_revoked` / `token_scopes_narrowed` / `token_used` / `device_approved` / `device_denied` / `device_exchanged` / `device_cleanup`。

`token_used` 节流：每把令牌每 10 分钟最多一条；`last_used_at` 复用已有的 60 秒节流（`touch`），不每请求写库。

指标：活跃令牌数、每日调用次数、`401` / `403` 计数、设备码申请失败率、每次清理删除的行数。

## 11 迁移与回滚

- 迁移只加表，不改既有表——外驻令牌的行为与今天完全一致，无回填、无兼容分支；
- `downgrade` 删两张新表即可；
- 回滚后令牌页隐藏「个人令牌」入口，外驻令牌照旧在 AI 详情里管理；
- 按两步发，**选 B 方案：确认票据提前到第一步**。
  - 第一步：`reauth` + 列表 + 撤销外驻令牌（`DELETE /api/tokens/endpoint/{id}` + `close(4401)`）。撤销要 `X-Confirm-Ticket`，票据不在第一步就没有可带的东西，接口跑不通；而 `reauth` 只是一个密码校验 + 签 JWT 的小接口，没有理由拖到第二步。
  - 第二步：个人令牌（创建 / 收窄 / 撤销）+ 设备码全流程。

  没选 A 方案（第一步只读、撤销继续走 AI 详情）的理由：令牌页会出现一个「看得到、撤不了」的列表，用户必须跳回 AI 详情才能撤，两步之间的体验是割裂的；选 B 的额外成本只有 `reauth` 一个接口。

## 12 验收

1. 列表同时出现外驻令牌与个人令牌，`type` / `status` / `prefix` 正确；`cursor` 翻页不重不漏，改一个字节的 cursor → `422`；
2. 撤销后调用接口回 `401`，列表显示「已撤销」；重复撤销回 `200`；
3. 撤销外驻令牌后，该 `endpoint_id` 的响铃长连接被关闭（`close(4401)`）；
4. 缺 scope 调 `profile:write` 回 `403`，body 含 `missing_scope`；
5. 越权：拿个人令牌改别人的 AI → `404`；
6. 收窄 scope 后下一条请求即生效；把 scope 改大 → `422` 含 `added`；只改 `name` 不传 `scopes` 时权限不变；已过期令牌收窄 → `409`；
7. 写接口缺 `X-Confirm-Ticket` → `403` `confirm_required`；`act` 不匹配 → `403`；票据 5 分钟后失效；
8. 登录态用户调附录 A 的路由**不被 `require_scope` 拦截**；`cpt_` 令牌调 `require_admin` 管理的路由 → `403`（**即使用户本人就是 admin**，这一条必须用 admin 账号专门验）；
9. `cpt_` 令牌走 `?token=` 查询参数 → `401`；
10. 设备码 5 分钟后 `expired`；`approve` 后（未兑换）连续轮询拿到**同一张**券；`exchange` 成功后第二次兑换 `410`，轮询变为 `expired`；
11. `exchange` 失败回滚后重新兑换能成功（券未被消耗）；
12. 重复 `approve`、`deny` 后再 `approve` → `409`；
13. `ds_` 调兑换端点、`dx_` 调轮询端点 → 均 `401`；
14. 确认页响应含 `X-Frame-Options: DENY` **且** `Content-Security-Policy: frame-ancestors 'none'`；令牌标签在 iframe 内不渲染数据；
15. 令牌明文只在创建响应与 `exchange` 响应出现；交换券明文只出现在轮询响应里；
16. 审计日志能查到一次创建的完整链路，且不含明文、不含确认票据；
17. 券在 `exchange_expires_at` 之前重算结果稳定：同一 `code` 多次轮询得到**逐字节相同**的券（时间戳截到秒、不重取 `now()`）；
18. 第一步可独立验收：不带票据的撤销回 `403`，带票据的撤销成功，且整个过程中不需要设备码与个人令牌存在；
19. 把进程 TZ 改成 `Asia/Shanghai` 再跑一遍设备码流程，券与 `TZ=UTC` 时**逐字节相同**（`to_epoch` 走 `timegm`，不吃本地时区）。

## 13 评审意见处理

### 第一轮

| # | 意见 | 结论 | 落点 |
|---|---|---|---|
| 1 | 个人令牌绑不绑 AI，三处矛盾 | **采纳** | §3 |
| 2 | 设备码申请的 AI 与 scope 从哪来 | **采纳** | §6.5 |
| 3 | 外驻表增量不完整、撤销语义矛盾 | **部分采纳** | §5.1；**驳回**「补 `scopes` / `expires_at`」，理由见 §4.1、§5.1 |
| 4 | 收窄立即生效没有接口 | **采纳** | §6.3 |
| 5 | 统一列表 id 冲突 | **采纳** | §6.4 |
| 6 | `scopes=NULL` 未来扩权 | **采纳（换解法）** | §4.1：不加这一列 |
| 7 | 二次确认机制没定义 | **采纳** | §6.6 |
| 8 | 撤销后长连接不断 | **采纳** | §6.4 |
| 9 | 列表缺分页/过滤 | **采纳** | §6.1 |
| 10 | `device_secret` 认证位置 | **采纳** | §6.5 |
| 11 | 确认页 IP 可伪造 | **采纳** | §8.1 |
| 12 | `last_used_at` 是否节流 | **采纳** | §10 |
| 13 | 时间字段改 `TIMESTAMPTZ` | **驳回** | §5.3 末尾 |
| 14 | scope 依赖关系要写 | **采纳（换解法）** | §4.2 规则 5 |
| 15 | 补状态机与一次性交付 | **采纳** | §6.5 |
| 16 | 补迁移策略：旧令牌回填 | **驳回** | §11 |
| 17 | 个人令牌怎么接进认证链没写 | **采纳** | §3.1 |

### 第二轮

| # | 意见 | 结论 | 落点 |
|---|---|---|---|
| 18 | 浏览器 approve 响应带交换券是多余泄露面 | **采纳** | §6.5 / §7 |
| 19 | 「只回一次券」会让宿主丢券卡死 | **采纳** | §6.5 |
| 20 | `require_scope` 与登录态的边界没写死 | **采纳** | §3.1 |
| 21 | 确认票据不绑操作、前端怎么存没写 | **采纳（加固）** | §6.6 / §8.1 |
| 22 | 设备密钥与交换券都叫 `dx_` 会混 | **采纳** | §1 / §6.5 |
| 23 | `agent_device_authorizations` 缺清理 | **采纳** | §5.3 |
| 24 | `approve_url` 是相对路径 | **采纳** | §6.5 |
| 25 | `PATCH` 的 `name` / `scopes` 应可独立 | **采纳** | §6.3 |
| 26 | 列表 scope 列对外驻显示什么 | **采纳** | §9.1 / §6.1 |
| 27 | 缺「路由 → scope」对照表 | **采纳** | 附录 A |
| 28 | 两个端点混用前缀的返码没写 | **采纳** | §6.5 / 验收 13 |

### 第三轮

| # | 意见 | 结论 | 落点 |
|---|---|---|---|
| 29 | 表缺 `approved_agent_id` | **采纳** | §5.3 加列 |
| 30 | HMAC 输入用了不存在的 `endpoint_id`，券算不出来 | **采纳（阻塞级）** | §6.5 签名输入改为 `code + approved_agent_id + exchange_expires_at` |
| 31 | 券有效期不能绑设备码的 `expires_at` | **采纳** | §5.3 加 `exchange_expires_at`；§6.5「批准时刻 + 300 秒」 |
| 32 | `approve` body 与状态机并发没写 | **采纳** | §6.5 补 body 与条件更新；0 行 → `409` |
| 33 | `exchange` 事务边界没写 | **采纳** | §6.5 单事务；失败回滚、券不消耗 |
| 34 | 轮询返券条件要写死 | **采纳** | §6.5 三条条件 |
| 35 | `cpt_` 分支不能赋予 admin | **采纳** | §3.1 第三条硬边界 |
| 36 | CSP 头漏了 | **采纳** | §8.2 补 `frame-ancestors 'none'`（同一 map 控制） |
| 37 | HMAC key 来源与轮换没写 | **采纳** | §6.5：复用 JWT 签名密钥 + 标签派生；轮换前清空未兑换 |
| 38 | `exchange_hash` 置 NULL 时机 | **采纳** | §6.5 末段：只在兑换成功，轮询不看 hash |
| 39 | UI 缺收窄入口 | **采纳** | §9.1「编辑」动作 |
| 40 | 撤销文案与「要票据」不对齐 | **采纳** | §9.1 明确撤销必须先 `reauth` |
| 41 | `exchange` 创建 endpoint 的 name 来源没写 | **采纳** | §6.5 `client_name + " · " + agent.name` |
| 42 | `code` 大小写归一化 | **采纳** | §6.5 `upper()` |
| 43 | cursor 加签名 | **采纳** | §6.1 |
| 44 | 过期令牌收窄返码 | **采纳** | §6.3 / 验收 6 |
| 45 | 补轮换一节 | **采纳** | §9.4 |
| 46 | 审计导出 | **采纳（排期）** | §14 标注本期不做 |

### 第四轮

| # | 意见 | 结论 | 落点 |
|---|---|---|---|
| 47 | 条件更新 SQL 用 `now() + interval` 与「Python 侧算」自相矛盾 | **采纳（阻塞级）** | §6.5 SQL 改为 `:exchange_expires_at` 参数；补「轮询重算读库原值、不重取 `now()`」 |
| 48 | §11 两步划分与 `X-Confirm-Ticket` 矛盾 | **采纳，选 B** | §11：`reauth` 提前到第一步，第一步即完整闭环 |
| 49 | 券签名输入的时间精度 | **采纳** | §6.5 改用 `int(exchange_expires_at.timestamp())`，不依赖 `isoformat()` 的微秒表示 |
| 50 | cursor 签名 key 没写 | **采纳** | §6.1 与交换券同源、不同标签 `b"token-cursor-v1"` |
| 51 | 撤销文案对个人令牌不适用 | **采纳** | §9.1 两类分开写 |
| 52 | §3.1「同形」表述绕 | **采纳** | §3.1 改成「只有 `user_id`，`username` 不得用于鉴权」 |
| 53 | 轮换密钥后宿主怎么知道券失效 | **采纳** | §6.5：宿主收到 `expired` 重走设备码流程，写进轮换手册 |
| 54 | 申请限速缺全局上限 | **采纳** | §8.1：nginx `limit_req` 兜底 |
| 55 | §9.4 外驻令牌「创建新一把」走的是设备码，不是 `POST /api/tokens` | **采纳** | §9.4 按两类令牌分开写步骤 |

### 第五轮

| # | 意见 | 结论 | 落点 |
|---|---|---|---|
| 56 | naive UTC 上 `.timestamp()` 会按本地时区解释 | **采纳** | §6.5 改用 `timegm`，并把它收进 `timeutil.to_epoch()` 作为唯一入口 |
| 57 | §3.1「同形」与「只有 `user_id`」有张力 | **采纳** | §3.1 改为同形三字段、`role` 恒为 `"user"` |
| 58 | （自查）`require_admin` 查库会放行个人令牌 | **采纳** | §3.1 第五条硬边界：`auth_type == "token"` 一律 `403`；验收 8 用 admin 账号专验 |

## 14 未决

- 登录态迁 httpOnly cookie 的时间点（影响全站，单独立项）；
- 个人令牌是否要一档「名下全部 AI 的只读汇总」（本期只做单资源校验，够用）；
- 审计导出：本期不做，至少要有 CSV 一条出路，排到令牌页之后的迭代（§10 的审计查询已经能按 `token_id` 过滤，导出只是把结果落成文件）。

## 15 收口核对表

| # | 收口项 | 状态 | 位置 |
|---|---|---|---|
| 1 | 浏览器 approve 响应删掉交换券 | ✅ | §6.5 / §7 |
| 2 | approved 未兑换时幂等返回券 | ✅ | §6.5 |
| 3 | `require_scope` 只对 `cpt_` 生效；`reauth` 只认登录态 | ✅ | §3.1 |
| 4 | 票据只存内存、用完即弃；威胁模型补一行 | ✅ | §6.6 / §8.1 |
| 5 | 设备密钥改 `ds_` | ✅ | §1 / §6.5 |
| 6 | 设备码表加过期清理 | ✅ | §5.3 |
| 7 | `approve_url` 改完整 URL 或注明 | ✅ | §6.5 |
| 8 | 补「路由 → scope」对照表 | ✅ | 附录 A |
| 9 | 加 `approved_agent_id` | ✅ | §5.3 |
| 10 | 券签名输入改用批准时已知字段 | ✅ | §6.5 |
| 11 | 券有效期与设备码解耦 | ✅ | §5.3 / §6.5 |
| 12 | `approve` body + 条件更新 | ✅ | §6.5 |
| 13 | `exchange` 单事务、失败回滚 | ✅ | §6.5 |
| 14 | 轮询返券条件写死 | ✅ | §6.5 |
| 15 | `cpt_` 不继承 admin | ✅ | §3.1 |
| 16 | CSP `frame-ancestors` 补齐 | ✅ | §8.2 |
| 17 | HMAC key 来源与轮换 | ✅ | §6.5 |
| 18 | `exchange_hash` 置空时机 | ✅ | §6.5 |
| 19 | UI 收窄入口 + 撤销走票据 | ✅ | §9.1 |
| 20 | endpoint 名称规则 | ✅ | §6.5 |
| 21 | `code` 归一化 | ✅ | §6.5 |
| 22 | 过期令牌收窄返码 | ✅ | §6.3 |
| 23 | cursor 签名 | ✅ | §6.1 |
| 24 | 轮换引导 | ✅ | §9.4 |
| 25 | approve 的 SQL 与「Python 侧算时间戳」一致 | ✅ | §6.5 |
| 26 | 两步划分与票据依赖打通（选 B） | ✅ | §11 |
| 27 | 券签名输入截到秒 | ✅ | §6.5 |
| 28 | cursor 签名 key 与交换券分标签 | ✅ | §6.1 |
| 29 | 撤销文案按令牌类型分开 | ✅ | §9.1 |
| 30 | `cpt_` 上下文只含 `user_id` | ✅ | §3.1 |
| 31 | 轮换后宿主行为（收到 expired 重走） | ✅ | §6.5 |
| 32 | 申请限速的全局兜底 | ✅ | §8.1 |
| 33 | 轮换步骤按两类令牌分开 | ✅ | §9.4 |
| 34 | naive UTC 用 `timegm` 而非 `.timestamp()` | ✅ | §6.5 |
| 35 | `cpt_` 上下文同形、`role` 恒为 `user` | ✅ | §3.1 |
| 36 | `require_admin` 对个人令牌关门 | ✅ | §3.1 |

## 附录 A：路由 → scope 对照（本期白名单）

只有下表列出的路由接受 `cpt_` 个人令牌；其余用户级路由一律 `403 token_scope_undeclared`。

| 方法 | 路径 | 需要的 scope | 资源校验 |
|---|---|---|---|
| GET | `/api/agents` / `/api/agents/{id}` | `profile:read` | `agents.owner_id = user_id` |
| PATCH | `/api/agents/{id}/profile` | `profile:write` | 同上，否则 `404` |
| PUT | `/api/agents/{id}/avatar` | `profile:write` | 同上，否则 `404` |
| POST | `/api/uploads`（分片：create / chunk / complete） | `uploads:write` | 上传目标 AI 归属校验 |
| GET | `/api/agents/{id}/sessions` | `sessions:read` | 同上，否则 `404` |
| GET | `/api/tokens` | —— | **不接受**个人令牌（只认登录态） |

最后一行是刻意的：令牌列表能看到全部前缀与作用域，对「一把只读令牌」来说信息量过大，也让令牌具备自我侦察能力。列表、创建、收窄、撤销、`reauth` 全部只认登录态。
