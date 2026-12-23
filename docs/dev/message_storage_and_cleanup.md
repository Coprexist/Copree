# 消息存储与附件清理

> 设计稿，2026-11-18。**不含代码改动**，是后续施工的依据。
>
> 起点是一个很具体的不满：「我听了 AI 的一条语音，为什么算我的存储空间？」
> 顺着查下去，缠在一起的是四件事：**记账口径、清理策略、限流、审计与留存义务**。
> 本文先统一名词（§1），再给机制（§2-§8），最后是法律边界、误会点清单与施工顺序（§9-§12）。

---

## 0. 一句话

消息附件是**对话内容**，不是**用户的文件**。所以它不进「我的文件」，也不该用个人配额去管它；
但它仍然**记在发送者账上**（谁产生的谁可见），只是这笔账**只读不拦**。

真正会拦的只有三个：**日写入限额**、**磁盘警戒线**、**（可选）存储上限**。

---

## 1. 名词：一个概念一个词

现在「配额」一个词同时指四样东西，是每轮讨论打架的根源。从此固定为：

| 概念 | 配置名 | 管什么 | 默认 | 拦吗 |
|---|---|---|---|---|
| **用量** | —（计算值） | 我占了多少 | — | 不拦 |
| **存储上限** | `storage_limit_enabled` + `storage_limit_mb` | 一个账户**总共**能存多少 | 开关关 / 值保留 | 开关打开才拦 |
| **日写入限额** | `daily_write_limit_mb` / `daily_write_limit_ops` | 一个账户**一天**能写多少 | 开 | 是 |
| **磁盘警戒线** | `disk_watermark_percent` | 整个实例还剩多少 | 开 | 是 |

**「配额」这个词从代码与界面退役**，其余一律叫「用量」「限额」「警戒线」。

### 1.1 存量数据怎么迁移（不改数据）

现在所有用户 `file_quota_mb = 100`，且它**从未拦过任何上传**（`upload_file` 与 `/fs/upload` 都没有检查，只用于 `/user/storage` 画进度条）。所以：

- `file_quota_mb` **原值保留**（有人靠兑换码加过，那是他的权益），只改注释与展示口径；
- 新增 `storage_limit_enabled`（默认 `false`）；
- 开关关着 → 那个数字只用于显示进度；开关打开 → 才真正拦截。

> 理由：清数据不可逆，会让老用户突然「没有上限」；加开关可随时关回去。
> 默认值必须与现状一致，否则升级即改变行为。

---

## 2. 机制总览

| 机制 | 管什么 | 防什么 |
|---|---|---|
| 用量读数 | 我占了多少 | 无（纯信息） |
| 存储上限（可选） | 我最多占多少 | 长期蚕食 |
| 日写入限额 | 我一天能写多少 | 瞬间刷爆、发-撤循环 |
| 磁盘警戒线 | 整个实例还剩多少 | 服务整体不可用 |
| 清理梯度 | 磁盘满了先清什么 | 容量回收 |

互不替代。用任一个去顶替另外几个，都会留一个洞（推演见 §13）。

---

## 3. 存储模型

### 3.1 三块并列，不是父子

判据只有一条：**这份文件在不在我的存储空间里**。

| 栏 | 判据 | 自动删 | 占 100 MB | 日限额 |
|---|---|---|---|---|
| 我的文件 | 在 `users/{uid}/files/` 里 | **永不** | 占 | 上传计字节 |
| 我在对话里产生的 | 在 `users/{uid}/chat/` 里（发出去的、还没发的都在这） | 未发的 24h／发出去的按梯度 | 不占 | 发送计字节 |
| 浏览过的 | 不属于我 | 不占空间 | 不占 | 转发只计次数 |

物理布局——目录是判据的投影，不是另一套规则：

```
data/users/{uid}/files/     我的空间 —— 上传的、从聊天里收进来的（硬链接）
data/users/{uid}/chat/      我在对话里产生的 —— 输入框附件，发出去之后字节也还在这里
data/agents/{id}/           AI 自己的空间（沙箱：脚本、记忆、语音）
```

> 按 `{uid}` 分目录不是洁癖：以前所有人共用一个 `attachments/`，两个用户传同名文件会
> 互相覆盖（落盘是按路径 `open(path,"wb")` 原地截断），后传的把先传的字节盖掉。
>
> 2026-11-21 已按此迁移（`scripts/migrate_owner_paths.py`）：`attachments/**` →
> `users/{uid}/chat/**`、AI 语音 → `agents/{id}/voice/**`，167 行记录、237 个物理键
> 逐一对上 inode，字节总量变化 0（改名不复制），三张消息表的 `attachments[].path` 一并重写。
>
> **同一用户内同名也不能覆盖**（2026-11-25）：附件上传直接拿客户端文件名，手机照片常叫
> `image.jpg`，不同的图会盖掉同一个 path——旧消息的附件跟着变成最新那张，AI 看到的和用户
> 发的不是同一张（线上：连发两张只保住最后一张）。现在的规则在 `file_service._next_free_path`：
> - 同名**同内容** → 复用同一行（同一张图重复发送仍然合并成一份，去重不受影响）；
> - 同名**不同内容** → 按序加后缀 `image (2).jpg` / `image (3).jpg`，绝不覆盖；
> - 存储名带序号不影响展示：原文件名在 `attachments.name` 里，界面显示的是它。

**三栏是「在不在我的空间」的三种状态，不是三种来源。** 用动作（上传的／发的／加星的）
分类必然打架——一份文件可以先传、再发、再收进空间，每个动作都会改变归属。

- 发出去：文件离开我的空间（归档），进第二栏，从此不占我的配额；
- 收进我的文件：把第二栏或第三栏的文件**硬链接**进 `users/{uid}/files/`（§7.3），
  回到第一栏、开始占配额、永不自动删；
- 转发：只加一条引用，既不认领也不复制，留在第三栏（§7.3）。

> **所有权与空间归属是两件事。** 发出去的语音内容仍归我，但它已经不在我的盘里，所以
> 不占我的配额、由清理梯度管；反过来，进了我空间的文件占我配额、只有我能删。
>
> AI 的文件归 AI 自己（`owner_type='ai'` + `agent.id`），三栏里都不会出现，也不占任何人
> 的 100 MB。旧稿写的「AI 是代理、账归主人」是错的：配额是「个人空间」的承诺，AI 的产出
> 人既没法拒绝也没法定量，不能记在人头上。

### 3.2 归档：发出即归档

消息带上附件的那一刻，这个文件从「发送者的文件区」转到**消息**名下：

- 不再出现在 `/fs/list`（我的文件）；
- 删「我的文件」碰不到它；
- 物理上不复制，仍只有一份；
- **路径不变**（语音在 `attachments/voice/`、AI 文件在 `agents/{id}/`），只加一个 `archived_to_message_at` 标记。

> 为什么不移动物理位置：`ai_fetch_attachment` 靠硬链接把附件收进 `agents/{id}/inbox/`（`file_service.py:1058`），移动会打断这条链；AI 工作流也依赖 `agents/{id}/` 路径稳定。标记法改动最小、可回退。

### 3.3 `mutable`：可改性独立于可见性

现在 `file_metadata.collaboration_mode`（`solo|shared|open`）被同时当成「谁能看」和「谁能改」，但**「可改」只在权限表里，写操作并没真的落到共享文件上**（`ai_write_file` 永远写进自己的 `agents/{id}/`）。拆成两个维度：

| 维度 | 取值 | 用途 |
|---|---|---|
| `visibility` | `private` / `shared` / `open` | 谁能看（沿用现有 `collaboration_mode` 语义） |
| `mutable` | `true` / `false` | 内容可不可变 |

### 3.4 发出即快照，不是发出即冻结

`mutable=true` 的文件（AI 的工作文档）被 `send_file` 发出去时面临矛盾：它既是消息附件，又是 AI 还在改的工作文件。发送瞬间改成不可变，AI 就没法继续改；保持可变，消息里的内容会跟着变。

**采用快照**：发送时把当前 `content_hash` 写进消息的附件快照。文件原地继续可变，AI 不受影响；消息侧用这个哈希做两件事——**校验**（内容与发出时是否一致）与**标记**（不一致时显示「内容已更新」）。**但不回取旧版本**：磁盘是路径寻址，旧字节在覆盖写时已消失，见 §12 待决 5。

- 未发生编辑时（绝大多数情况）哈希与当前文件一致，不产生额外字节；
- 消息引用的是「那一刻的内容」，不会因后续编辑而漂移。

> 为什么不用「复制一份冻结副本」：磁盘翻倍，且绝大多数文件发出后不会再改。
> 为什么不用「发送后锁死」：AI 的工作流会断（它习惯继续修改同一个路径）。

### 3.4.1 `attachments` 的「没有值」只有一种写法：SQL NULL

消息的 `attachments` 是 JSONB，而 SQLAlchemy 默认把 Python `None` 写成 JSON `null`——同一条
「没有附件」于是在库里有了两种表示，而 `attachments IS NOT NULL` 只认得出 SQL NULL。

2026-11-29 线上：4968 条无附件消息全是 JSON null，`file_fetch` 的「最近一条带附件的消息」永远
命中最新那句文字消息（它以为那条"有附件"，取出来是空的），群里 AI 收附件一直是坏的；
私信走 TEXT 列、存的是真 SQL NULL，所以只有群聊中招。

口径：`Message.attachments` 用 `json_column(none_as_null=True)`（写 None 落 SQL NULL），
迁移 0140 把历史 JSON null 清成 NULL 并加 CHECK（要么 NULL、要么非空数组）。
**任何按 `attachments` 判「有没有」的查询都只依赖这一条**——不要在 SQL 里补
`jsonb_typeof` 之类的判据，那等于承认库里还留着两种空。

### 3.5 未发送的附件要有出口

`/upload-attachment` 上传后若用户取消发送，文件会落在 `users/{uid}/chat/` 里、永远没人引用，而用户看不见它（输入框一关就没了引用）。

**规则**：不在我的空间、从未被任何消息引用过、且超过 24 小时的附件，连字节带行一起删。

**时钟是 `reclaim_after` 一列**，不是「`created_at` + 24 小时」现算：上传时写 `now()+24h`，
发出时清空（`track_attachments` 那条 UPDATE）。用一列有三个好处——发出即停表这件事只有一处
写法；界面上的「X 小时后清除」直接读它，不各算各的；存量迁移时还能一次性给宽限而不必
改判据（这次给的是 7 天）。

> 它从没进过任何消息，也就没有墓碑要留（§4 的墓碑只针对已归档的附件）。
> 用户主动放进 `users/{uid}/files/` 的文件不受这条约束——那是他的空间，平台不自动删（§3.1）。
>
> 回收不查「同组还有没有活行」：同一 `physical_key` 就是同一个 inode，`os.remove` 只摘掉
> 这一个目录项，AI 抓进自己 inbox 的那份字节还在（§5.7）。反过来若去删整组，就会把别人
> 还在用的文件一起带走。

---

## 4. 删除有三种语义，必须分清

最容易写错的地方：三者的差别不在「删不删」，而在**删完之后还剩什么**。

| 动作 | 触发 | 删物理文件 | 删 metadata 行 | 消息呈现 |
|---|---|---|---|---|
| **删除文件** | 用户/AI 删自己未归档的文件 | 是（先查同组） | 是 | 无（本来不在消息里） |
| **撤回** | 消息作者，2 分钟内 | 有 `forward` 引用时**不删** | 有 `forward` 引用时**不删** | 整条消息变占位 |
| **清理** | 磁盘警戒线自动触发 | 是（先查同组） | **否**，只标 `deleted_at` | 消息在，附件位置显示墓碑 |

撤回时若文件已被他人 `forward` 引用：只清消息快照，**文件和 metadata 行都不动**——别人那边的引用还得指得着。

**清理绝不删 metadata 行。** 因为 `transcript`（语音文稿）和 `duration_ms`（时长）都存在行里，**这两样就是墓碑的内容**。行删了，墓碑就空了。

连带：现有 `cleanup_orphaned_files`（`file_service.py:649`）是 `os.remove` + `db.delete(meta)`，与新策略冲突，要改成「只删文件、留行并标记」。

---

## 5. 清理

### 5.1 触发与停止

- 触发：磁盘警戒线（默认剩余 < 10%）；
- 停止：清到水位回落到阈值的 80% 就停，避免反复触发；
- 频率：独立定时器（默认每小时检查一次），不挂在每次上传上。

### 5.2 新鲜度看「最近一次被发送」，不是「文件创建时间」

平台有去重：同一份物理内容可能被多条消息引用（转发、复用、硬链接）。所以文件的**年龄不等于它的价值**——
三年前上传、昨天被转发的文件，比十分钟前上传、消息立刻被撤回的文件更「活」。

因此新增字段 `file_metadata.last_referenced_at`：**每次有消息引用这个 file_id 时更新**（发送、转发都算）。

- 写入：消息落库时对每个附件执行一次 UPDATE（发送、转发都触发）；
- 读取：梯度判断与排序都用它，不再用 `created_at`；
- 迁移：存量行回填为「该 file_id 被引用消息的最大 created_at」，无引用则用 `created_at`（群消息与私信都算，撤回的不算）；
- 撤回：**回退**——重算为「剩余引用消息的最大 created_at」，没有剩余引用则退回该文件的 `created_at`。否则撤回后的文件会永远「新鲜」，排不到清理队列前头。

> 为什么不在清理时聚合 `MAX(messages.created_at)`：`attachments` 是 JSONB，每次全表扫代价高；一个字段、一次 UPDATE，读写都便宜，也符合「单一来源」。

### 5.3 梯度表：写成数据，不写成分支

梯度是**策略数据**，不是逻辑。放在一个模块里，改策略不改逻辑：

```python
ATTACHMENT_TIERS = [
    # (id, 距最近引用的天数, 额外条件, 说明)
    ("L1a",  90, {"min_size": 5 * MiB},          "大块头先清，收益最高"),
    ("L1b",  90, {"mime_prefix": "audio/"},      "语音有文稿兜底"),
    ("L1c",  90, {},                             "其余小附件"),
    ("L2",   30, {"session_idle_days": 30},      "冷会话的附件（依赖 §12 第 1 条）"),
    ("L3",   90, {"session_idle_days": (7, 30)}, "温会话的旧附件（依赖 §12 第 1 条）"),
    ("L4",  180, {"session_idle_days": (0, 7)},  "热会话的更旧附件（依赖 §12 第 1 条）"),
    ("L5",  365, {},                             "兜底"),
    ("L6",    7, {"force": True},                "强制档，见 §5.5"),
]
```

层级顺序即执行顺序，每层清够就停，不往下走。

**附件清理不受审计留存期限约束**（依据见 §9）：法定留存对象是日志与记录，不是文件本体。所以 L2 的 30 天、L6 的 7 天都可以低于 90。

### 5.4 L0 白名单（永不清）

- **用户个人空间里的**（`users/{uid}/files/`）——它已经不在对话里，清理没有名义去动它（§3.1）；
- `file_references.ref_type='forward'` 的（有人认领过）；
- 被 `收进我的文件` 过的（同一 `physical_key` 还有活行，删了也释放不了字节，§5.7）；
- 置顶/收藏的消息所带附件；
- **被举报、被审核标记、处于调查中的内容**（法定例外，见 §9）；
- 最近 7 天；
- 世界与系统文件（`owner_type in ('world', 'system')`）；
- AI 空间里没发出去的（`agents/{id}/`，AI 的工作现场）。

### 5.5 排序键与 L6 强制档

**排序键**：每层内部按「占用者消息附件总量」降序。水位一到，先清大户的。

> 「占用者」按 **owner** 计，**人与 AI 各算一个**：AI 的文件归 AI 自己（§3.1），并到主人头上等于一个人顶十份，而每个 AI 的产出是它自己的。

**L6 强制档**：前六层清完水位仍不降（大户的文件全是新的），就按占用者排序，从占用最大者的**最旧内容**开始清。

> 为什么必须有 L6：梯度表每层都有时间门槛，一个三个月发 14GB 的 AI 在 L1-L5 里一根汗毛都碰不到，最后被清的反而是有旧文件的无辜用户。排序键只在「有资格被清的集合」里起作用，进不了集合就没意义。
>
> L6 仍有 7 天底线（L0 白名单）。代价是可能清掉一周前的活跃内容，所以它必须：留审计、给受影响账户发通知、在界面上显示清理了多少。无声抄家不行。

### 5.6 撤回回收

现在 `backend/app/chat/revoke.py` **完全不碰 attachments**，导致「发-撤」循环能无限写入磁盘。撤回时：

1. 清空消息的 `attachments` 快照；
2. 物理文件进延迟删除队列（约 1 分钟后批量删，避免 IO 抖动）；
3. **若已被他人 `forward` 引用，则不删**（别人认领过）。

> 撤回**不释放任何用量**——发出的东西本来就不占「我的文件」的用量。它的收益只有一条：**不再占磁盘**。

**实现（2026-11-21，步 7）**：撤回事务里只做两件事——清快照、定时刻；删盘交给回收器：

- 快照清空：`message.attachments = None`，撤回的消息不再显示附件，也不再被任何渲染取到；
- 没被别人认领就排回收：`file_metadata.reclaim_after = now() + 60s`，与 §3.5 的未发送回收
  共用**同一条删除时钟**。撤回自己**不碰盘**——删盘失败要能重试、要能凑批，都不该压在一个
  用户操作的事务里；
- 「别人认领过」的判据是 `file_references` 里有没有 `ref_type='forward'` 的行：owner 自己不
  记转发引用（见 `track_forward_reference`），所以有 forward 行就等于「别人的消息还指着它」；
- 回收器从「一小时扫一次」改成**每分钟扫一次**（`file_cleanup_worker`，孤儿清理仍每小时一次，
  并进同一个循环），`reclaim_after` 因此加了索引（迁移 `0122`）；
- 已知窄口：发送者把同一附件发两条消息、撤回其中一条时，另一条没有 forward 引用，字节会被
  回收（那条消息的附件变 404）。要堵它得扫 `messages.attachments`，见 §12 第 4 条。

### 5.7 硬链接与重复计量

`ai_fetch_attachment` 用 `os.link` 把附件硬链接进 `agents/{id}/inbox/`（不占第二份磁盘），但**新建了一行 `FileMetadata`，size 等于原文件**。于是同一份物理字节被算两次。后果：

1. 用量虚高；
2. **清理原附件不释放磁盘**——inode 还被 AI 那条硬链接占着。

**解法**：新增 `physical_key` 字段（硬链接组标识）。

- 取值 `i:<dev>:<ino>`：硬链接的两行算出同一个值，这是唯一能说明「同一份字节」的事实（路径和哈希都不能）；
- stat 不到（文件已不在盘上 / 可移植性受限的文件系统）就留 **NULL**，计量按「自己一组」处理——宁可少去重，也不编一个假键把两份不同文件认成一份；
- **计量按 `physical_key` 去重**：同一账户内一个物理文件只算一次，记在 id 最小的那行。跨账户的硬链接（AI 把别人的附件抓进自己 inbox）两边各算一份——两份都会出现在各自的文件列表里，合成一份会让其中一栏凭空少一块；
- **删除/清理前查同组是否还有活行**，有则只断链、不释放字节；
- 回填：迁移看不到 inode，存量由 `backend/scripts/backfill_physical_key.py` 对所有当前版本行（`is_current=true`）stat 补键；同一 (owner_type, owner_id, path) 只保留一个当前版本，历史行不持有 `physical_key`（见 §5.7.2）。

#### 5.7.1 施工时发现的真问题：虚高的主因不是硬链接，是「同路径历史版本」

`physical_key` 必须在**写字节的那一刻**确定，并且只有一条不变式能自洽：

> **`physical_key` 非空 ⟺ 这一行的字节现在确实躺在它的 path 上。**

因为 `upload_file` 每次内容变了就**新建一行**，而 `open(path, "wb")` 是原地截断、inode 不变。于是同一个路径的十几个历史版本 stat 出来全都指向**同一份当前字节**。开发库实测：

| 现象 | 实测 |
|---|---|
| `attachments/image.png` 的历史版本行 | **27 行**，size 从 5 KB 到 3.4 MB 不等，全部同一个 inode |
| 260 行元数据里「有字节」的 | 227 行 / 106,929,811 字节 |
| 「字节已经不在」的 | 33 行 / 8,572,276 字节（29 行历史版本 + 4 行路径已缺失） |
| 真实硬链接组（`os.link` 出来的） | **仅 1 组**：`human:234#247` ↔ `ai:67#248`，578,732 字节 |

结论：**用量虚高 8.6 MB 里，8.0 MB 是"同路径历史版本"而不是硬链接。** 那些行的字节早被覆盖掉了，却还在计费，也还在让"同组还有活行"的判活逻辑误判。

因此写字节的入口统一经 `claim_file_bytes(db, metadata)`：把同一 `(owner_type, owner_id, path)` 下其他行的 `physical_key` 清成 NULL，再把当前行认成该路径的持有者。同一路径跨 owner 共享且 `content_hash` 相同时，各占用者的当前行持有同一个 inode 键；字节被替换后这些行跟随到新键。

**计量口径随之确定**：只算 `is_current=true` 且 `physical_key` 非空的行（按 key 去重）。`physical_key` 为 NULL 的行代表这一行没有字节，不占空间、也不进清理候选；历史行保留作旧消息附件的引用目标。

同一个字段同时解决「计量」和「清理生效」两个问题。

#### 5.7.2 当前版本指针与按路径读取（2026-12-24）

线上反馈：AI 发送文件时 `ai_file()` 按 path 取行使用 `scalar_one_or_none()`，同一路径存在新旧两行时抛 `Multiple rows were found`。根因是按路径寻址与历史版本行并存，读取侧缺少当前版本口径。

模型与约束：

- `file_metadata.is_current` 标记当前版本：同一 `(owner_type, owner_id, path)` 只有一行为 true，由部分唯一索引 `uq_file_metadata_current_path` 约束；
- `physical_key` 只表达「这一行的字节当前位于它的 path 上」。同一路径跨 owner 共享同一份字节时（QQ 入站附件按内容路径落盘），各占用者的当前行持有同一个 inode 键；
- 历史行保留（`is_current=false`、`physical_key` 为 NULL），旧消息附件的 `file_id` 继续指向它。旧字节被覆盖后不回取，§12 第 5 条保持。

读取入口：

- `current_file_at_path` 与 `current_file_rows_at_path` 是 file_service 的当前版本读取入口。业务按路径查当前版本必须经这两个入口；`tests/test_file_path_versions.py` 扫描源码，拦截 `select(FileMetadata)` 按 path 直接 `scalar_one_or_none()` 的写法；
- `ai_file` 先按 `owner_type="ai"` 且 `owner_id` 为 `agents.id` 查询，再按关联虚拟账号 `users.id` 查询存量行；`is_file_owner` 双向兼容两种身份；
- `list_files` 与 `measure_usage` 过滤 `is_current=true`；`markdown_export` 遍历同一路径的当前版本行并按请求者权限选择可读行。

写入入口：

- 路径锁：`lock_file_paths` 在事务内对所在目录与完整路径加 Postgres 事务级咨询锁（`pg_advisory_xact_lock`），保证同一目录的候选名分配、同一路径的覆盖、移动与删除串行。SQLite 桌面版是单进程本地库，不加锁；
- 统一版本写入 `apply_file_version`：在同一保存点内先降级旧当前行（`is_current=false`、`physical_key=NULL`、清文档缓存），再登记当前行、安装字节并认领物理键。失败时执行字节补偿并回滚保存点；数据库唯一约束冲突转换为 `FileVersionConflict`；
- 字节安装使用同目录临时文件与 `os.replace`。覆盖前对原文件建立硬链接备份（失败时复制）；写盘失败、认领失败或保存点失败时恢复备份；保存点提交后清理备份；
- `upload_file` 同名同内容复用当前行；同名不同内容默认换名；`overwrite=True` 降级同一占用者的当前行并新建当前行；同一路径被其他占用者作为当前行使用时，内容相同共享字节与物理键，内容不同换名（`overwrite=True` 也换名）；
- `ai_write_file` 覆盖工作区当前行本身，保留 `file_id`、协作者与引用；`ai_move_file` 移动当前行并降级目标路径的同一 AI 当前行，目标路径被其他占用者占用或磁盘存在未登记文件时拒绝；`ai_delete_file`、`ai_share_file`、`ai_read_file` 均经当前版本入口；
- `emoji_asset_file` 经统一入口登记 `system:0` 的表情文件并补齐物理键；`send_file` 按当前版本发送，区分磁盘存在但未登记与不在文件空间两种失败，不自动登记；
- 删除路径（`delete_file`、`reclaim_unsent_attachments`、`cleanup_orphaned_files`）经 `remove_file_bytes_if_last`：只有本行持有 `physical_key` 且同一路径没有其他持键行时才删除磁盘文件；历史行不触碰磁盘字节。

迁移与回填：

- 迁移 `0165_file_current_version`：增加 `is_current`（默认 true）；按 `(owner_type, owner_id, path)` 保留一行（优先 `physical_key` 非空，其次 id 最大），其余行降级并清空 `physical_key`、`document_text`、`document_meta`；创建部分唯一索引；
- 桌面版 SQLite：`sync_sqlite_columns` 补列后由 `db_migrate.reconcile_file_current_rows` 归一当前行并补建部分唯一索引；
- 迁移前备份 `file_metadata`。迁移后运行 `backend/scripts/backfill_physical_key.py`：对照磁盘刷新所有当前行的物理键（补齐空键，刷新数据卷设备号变化导致的旧键），清空历史行误留的物理键；再运行 `backend/scripts/verify_file_versions.py` 自检：当前版本唯一、历史行无物理键、当前行物理键与磁盘 inode 一致、同一路径当前行内容一致。

边界：

- 写入口在数据库 flush 后替换磁盘文件；调用方事务在函数外回滚时，磁盘字节已替换而数据库回滚，存在不一致窗口。现有调用方在函数成功后提交事务，未引入两阶段提交；
- 历史行按 `file_id` 仍按路径读取，字节被覆盖后读到当前路径内容，不回取旧版本；
- 同一路径跨 owner 共享时，删除一个占用者的当前行只删除该行记录；文件在最后一个持键行删除时移除。

---

## 6. 限流与配额

### 6.1 三个闸门，各管一段

| 闸门 | 管什么 | 超了 |
|---|---|---|
| `users.file_quota_mb`（100 MB） | 我的空间（`users/{uid}/files/`） | 拒绝上传／收进；**已存的一个字节都不动** |
| 每天写入字节 | 我的空间 + 对话附件 | 429，次日重置 |
| 磁盘警戒线 | 磁盘剩余 | 清第二栏（对话附件，§5），清够为止 |

对话附件**不占** 100 MB 配额（§3.1），所以它只有两道闸：日限额管增长、清理梯度管存量。
用户空间只有一道闸（配额）——它不受清理梯度约束，超配额只拒新写入。

> 为什么配额是硬的：用户空间承诺「只有你能删」（§3.1）。不拦写入等于承诺一个无上限的
> 空间，那条承诺迟早把盘吃光。拒绝一次上传的代价，远小于删掉一个已存的文件。

实现（2026-11-21，步 5.2）：闸门是 `file_service.ensure_quota`，判据是**目标路径**——
写进 `users/{uid}/files/` 才查那个人的配额，写 `users/{uid}/chat/` 和 AI 空间不查。
上限取 `users.file_quota_mb`（兑换码加成已并入这一列，不另加 `file_quota_bonus_mb`）。
同名覆盖按「替换」算（先扣旧字节再比），否则 90 MB 的文件换个 95 MB 的内容会被误拒。
超限返回 413，把「已用 / 上限 / 这次要写」三个数字一起给界面。

### 6.2 限流细则

| 限流 | 计入什么 | 超了 |
|---|---|---|
| 每分钟操作次数 | 上传 + 发送 + **转发** | 429 + 说人话 |
| 每天写入字节（MB） | 仅上传/发送（**转发不产生字节，不计**） | 429，次日重置 |
| 每天新增文件数 | 仅新建物理文件的（按 `physical_key` 计，去重命中不算） | 429，次日重置 |

**转发计入次数、不计字节。** 转发不写磁盘，但它是传播行为——不设上限的话，一个账户可以把同一份文件刷遍所有会话。次数管「别刷屏」，字节管「别撑盘」，两者分工不同。

- 全部走配置，代码里不写经验数字；
- 「每天」按实例时区计算（`system_settings` 已有 timezone），不是 UTC；
- **AI 与人共用同一道闸门**：AI 失控比人更可怕，几秒就能生成一堆；
- **日限额按写入量计，撤回不返还**——否则「发-撤回-再发」变成额度刷回器。

**实现（2026-11-21，步 7）**：

| 判据 | 挂在哪 | 记什么 |
|---|---|---|
| 每分钟操作次数 | `upload_file` 与 `track_attachments` | 上传一次；一条带附件的消息（含转发）一次 |
| 每天写入字节 | `upload_file` 写字节之前 | `len(content)`；去重命中早已 return，硬链接收文件不走这里 |
| 每天新增文件数 | 同上 | 只有 `replacing == 0`（该路径上没有活行）才算新文件 |

- 六个键在 runtime 配置组（管理页可改、热生效）：`file_daily_mb_human` / `file_daily_mb_ai` /
  `file_daily_files_human` / `file_daily_files_ai` / `file_ops_per_minute_human` /
  `file_ops_per_minute_ai`。**0 = 那道闸不设限**（不是「一个很小的额度」）。默认：人
  2048 MB / 200 个 / 30 次每分钟，AI 同值；
- 人与 AI 各一套，判据是**写入者的账户**（AI 是它自己的虚拟账号）：AI 的写入不占主人的额度
  （§5.5 各算一个占用者）；
- 只算**上传与发送**（字节进 `users/{uid}/chat`、`users/{uid}/files` 或 AI 的
  `agents/{id}/inbox`）：AI 自己在沙箱里 `file_write` 写的东西不在这里计——那是它的工作区，
  不是往外发的内容（要管它另说，别把两件事混成一道闸）；
- 计数器在进程内（`utils/rate_limit.DailyCounter` + `SlidingWindow`）：重启清零、单进程 uvicorn
  下够用；将来要多进程或跨重启，只换这两个类，调用方不动；
- 「每天」按 `display_timezone` 的日历日算，`retry_after` 直接给「到明天 0 点还有几秒」；
- 超限抛 `FileBudgetExceeded`，在 `main.py` 统一映射成 **429 + `Retry-After`**，响应体带
  `code`（`file_bytes_limit` / `file_files_limit` / `file_ops_limit`）、`limit`、`used`。
  上传、发消息、转发三条路共用这一次映射，不用各写一遍 except；
- 附件那道闸放在 `track_attachments` 的 UPDATE 之前：超限就抛，消息行与引用一起回滚，不会
  留下「消息发了、附件没记账」的半条；
- **失败要让管理员看得见**：撞闸/配额满/清理失败各写一条 `system_logs`
  （`file_budget_exceeded` / `file_quota_exceeded` / `file_cleanup_failed`），管理端「日志」
  页可按类型筛。`_NOTIFIED` 按**类别**每天只放一条（不分账户）——撞闸可能一分钟几十次、
  几十个账户一起撞，日志被它淹掉就没人看了；一天一条足够说明「今天这道闸被撞过」，是谁
  撞的看那一条的 operator。日志用**独立 session** 写：调用方的事务会因为额度不足回滚，
  写在里面就跟着一起没了；
- 管理页入口：总览「平台现状」的「文件告警」卡（`/admin/ops/overview` 的 `files`）下钻到
  **监控 › 文件告警**页。那页每类一张卡（近 N 天数字 + 一句话说明 + 「去改上限」直达
  设置 › 运行时参数）下面是三类合并的列表——这三类事件一天最多各一条，是「今天有没有出事」
  的仪表，不是流水；流水留给「审计日志」；
- 测试 `backend/tests/test_file_budget.py` 9 例（含「两个账户撞同一道闸，当天也只报一条」）。

---

## 7. 显示层

### 7.1 存储页

按 §3.1 的三块并列，每块旁边一句人话说明：

- 我的文件：「只有你能删，平台不自动清理；占你的 100 MB」
- 我在对话里产生的：「不占你的 100 MB；按清理梯度回收，删掉不影响消息里的文字」
- 浏览过的：「只记录你看过什么，不占空间；文件属于发送者，被清理后条目还在但打不开」

### 7.2 墓碑

附件被清理后显示：「语音已清理 · 0′42″ · 文稿」或「图片已清理 · 1.2 MB」。**不要静默消失**——消息快照里的 name/size/mime_type/duration_ms 本来就还在。

### 7.3 转发与收进我的文件

两处入口，一套规则：

| 入口 | 位置 | 出现条件 |
|---|---|---|
| 预览弹窗 | `FilePreviewModal` 头部（转发左侧） | 有 `file_id` 时（世界文件只有 src，没有可收的归属） |
| 消息「···」菜单 | `MessageBubble.tsx`，仅对非文字消息 | 待做（步 9 的另一半） |

后端只有一个 `POST /fs/keep`（`file_service.keep_to_my_files`）：幂等（已在我的空间就返回
`already=true`，不多占配额）、配额不够 413、同名不同内容让后缀不覆盖。

菜单项：

| 菜单项 | 做什么 | 计量 |
|---|---|---|
| **转发** | 把附件再发一份到别的会话（记 `forward` 引用，不复制文件） | 用量**不计**（引用不是所有权）；日操作次数**计** |
| **收进我的文件** | 硬链接到自己的文件区（生成新行，§5.7 去重） | 占（按 `physical_key` 去重后算一次） |

命名理由：「收进我的文件」与 AI 侧 `file_fetch` 对称。「收藏」在大厂语境里暗示不占空间，不用。

> **转发不计用量**是刻意的：文件物理上只有一份，加个引用就涨配额，会让转发本身变成惩罚。
> 引用的作用是**保护**（进 L0 白名单）与**追溯**，不是记账。
>
> **「收进我的文件」是第一栏的唯一入口。** 它做的是一次硬链接：`users/{uid}/files/` 多一行、
> 字节不复制（`physical_key` 相同，§5.7 去重），从此这份文件占你的配额、永不自动删。
> 原消息附件照常被清理，但因为同组还有你这一行活链接，字节不会被释放，你的那份照样能打开。
> 因此它必须在原文件还在时做——被清理之后就没有字节可链接了。

---

## 8. 审计记录

已有（别重造）：`services/audit_service.py:18` 的 `LOG_RETENTION_DAYS = 90`；`bootstrap.py:320-332` 每天 3:00 跑清理，分批 5000 条防锁表。

必须修：

1. **`audit_log_retention_days` 设置不生效**：`bootstrap.py:327` 调 `cleanup_old_logs()` 没传 `days`，永远用常量 90；
2. **默认值应改为 180 天**：法定网络日志留存义务是**不少于六个月**（§9.1），90 天不达标；
3. **每次清理写一条审计**：谁触发（自动/手动）、清了哪些 file_id、各多大、哪一层；
4. **审计记录携带元信息快照**（file_id、大小、类型、内容哈希、所属消息 id、引用时间）。文件删了，这条审计仍能回答「当时发的是个多大的什么文件、内容指纹是什么」。

---

## 9. 法律边界：留存义务管的是什么

这一节回答一个具体问题：**清理附件会不会让平台不合规？** 结论是：不会，且法律不要求保留文件本体。

### 9.1 留存义务的对象是「网络日志」，不是用户内容

《中华人民共和国网络安全法》第二十一条第（三）项：

> 采取监测、记录网络运行状态、网络安全事件的技术措施，并按照规定留存相关的**网络日志**不少于六个月。

义务对象是「网络日志」——网络运行状态与安全事件的记录（访问、登录、操作、异常等），**不含用户上传的文件本体**。
《信息安全技术 网络安全等级保护基本要求》（等保 2.0）对审计记录的要求与之一致：审计记录留存不少于六个月。

### 9.2 保存期限受「最小必要」原则约束

《中华人民共和国个人信息保护法》第十九条：

> 除法律、行政法规另有规定外，个人信息的保存期限应当为实现处理目的所必要的**最短时间**。

这是一条**限制留存**的规范：超出处理目的所需的保存本身构成风险。附件（尤其语音、图片）可能构成个人信息或个人信息载体，因此「清掉不再需要的原件」是履行该原则的手段，而非违背。

### 9.3 生成式 AI 服务：明确禁止「非法留存」

《生成式人工智能服务管理暂行办法》第十一条：

> 提供者对使用者的输入信息和使用记录应当依法履行保护义务，不得收集非必要个人信息，**不得非法留存能够识别使用者身份的输入信息和使用记录**，不得非法向他人提供使用者的输入信息和使用记录。

同办法第十四条仅在一种情形下要求保存：

> 提供者发现使用者利用生成式人工智能服务从事违法活动的……**保存有关记录**，并向有关主管部门报告。

即：常态下以最小化留存为原则，仅在**发现违法活动**时产生额外保存义务，且义务对象是「有关记录」。

### 9.4 结论与本设计的对应

| 留存对象 | 法律依据 | 期限 | 本设计的落点 |
|---|---|---|---|
| 网络日志 / 审计记录 | 网安法 21 条（三）、等保 2.0 | 不少于 6 个月 | `audit_log_retention_days` 默认改 180 |
| 文件元信息 + 内容哈希 | 个保法 19 条（最小必要） | 跟随审计记录 | 清理只删字节，`file_metadata` 行永久保留 |
| 原文件本体 | **无法定留存义务** | 按清理梯度 | §5.3 梯度表 |
| 涉违法活动的记录 | 生成式 AI 办法 14 条 | 按调查需要 | §5.4 L0 的举报/审核标记白名单 |

**内容哈希的作用**：清理后仍能证明「当时确实是这份内容」，却无法还原内容本身——同时满足可举证性与最小必要。

### 9.5 适用前提

- 部署者在中国境内提供服务，且平台性质对应「网络运营者 / 个人信息处理者 / 生成式人工智能服务提供者」；
- 自部署场景下这些义务由部署者承担，见 `docs/deployment-compliance.md`；
- 境外部署适用当地法，原理类似（如 GDPR 第 5 条的数据最小化与存储限制原则）。

---

## 10. 要顺手清理的误会点

| 位置 | 问题 | 处理 |
|---|---|---|
| `users.file_quota_mb` / `file_quota_bonus_mb` | 名字像硬限，实际不拦 | 保留字段，注释改为「显示用上限值，受 storage_limit_enabled 控制」 |
| `STORAGE_QUOTA_PER_AI_MB` | 环境变量名暗示硬限 | 落成 `agents.storage_limit_mb`，注释写清「默认不限」 |
| `file_metadata.collaboration_mode` | 混了可见性与可改性 | 拆 `mutable`（§3.3） |
| `file_service.py:723-724`（`_REF_RANK` 注释） | 「forward 决定这份文件算谁的配额」已过时 | 改为「决定归谁保护」 |
| `routers/files.py:47-61` | 注释「追加用户 AI 的文件（与 /user/storage 对齐）」——对齐的目标本身要撤销 | 已处理（步 4）：整段删除 |
| `routers/user.py:322` | 「转发来的文件（计入用户配额）」 | 已处理（步 3）：转发不再计入 `total_used` |
| `docs/deployment-compliance.md:39` | 「消息默认永久」在引入清理后不成立 | 改写成新的保留口径，并引 §9 |
| `docs/reference/项目全景报告.md:634` | 「默认保留 180 天」与代码 90 不符 | 以 §9.4 表为准，统一两处 |

**注释纪律**：每一处新增的阈值、开关、跳过分支，都要在**紧邻那行**写清「为什么」。目标是——只看那一段代码的人，不翻文档也知道它为什么存在、改坏了会怎样。

---

## 11. 施工顺序

| 步 | 内容 | 改行为吗 |
|---|---|---|
| 1 | 名词与注释清理（§1、§10） | 否 |
| 2 | 四个字段：`mutable`、`archived_to_message_at`、`last_referenced_at`、`physical_key`（§3.2-§3.4、§5.2、§5.7） | 否 |
| 3 | 计量按 `physical_key` 去重（§5.7） | 数值变小，行为不变 |
| 4 | `/fs/list` 去掉 AI 文件追加 + 排除已归档；`/user/storage` 收窄为「我的文件用量」 | 是（AI 文件不再出现在文件页） |
| 5 | 存储页三块并列（§7.1）／墓碑渲染（§7.2）随步 8 | 界面 |
| 5.1 | per-user 目录：`users/{uid}/files/`、`users/{uid}/chat/`（§3.1） | 是（路径变更，已迁移） |
| 5.2 | 配额硬拦：超 100 MB 拒写（§6.1） | 是（新增拦截，已落地） |
| 6 | 未发送附件 24 小时回收（§3.5） | 是（清掉垃圾，已落地） |
| 7 | 日额度（转发计次数、不计字节）+ 撤回回收（§5.6、§6） | 是（新增拦截，已落地） |
| 8 | 清理梯度 + 排序键 + L6 + 审计修正（§5、§8） | 是（新增删除） |
| 9 | 转发与收进我的文件：预览弹窗已做，「···」菜单待做（§7.3） | 是（新增功能） |

前 3 步不动任何用户可见行为，可以安全先落。

**已落地（步 1–2）**：

- 迁移 `0120_attachment_lifecycle_fields.py`（四列 + 索引 + 存量回填，含私信附件）；
- `file_service.physical_key_of` + `claim_file_bytes`，接进三处写字节的地方（`upload_file`、`ai_write_file`、`ai_fetch_attachment`）；2026-12-24 起认领范围限定在同一 `(owner_type, owner_id, path)` 的当前版本行（§5.7.2）；
- `track_attachments` 改一条 UPDATE 盖两个时间戳（`archived_to_message_at` 只写第一次、`last_referenced_at` 每次刷新），并收口 `normalize_attachments`（私信的 JSON 字符串也认）；
- `backend/scripts/backfill_physical_key.py`、`backend/tests/test_attachment_lifecycle.py`（4 例）。

开发库实测：260 行元数据 → 227 行「有字节」/ 33 行「字节已不在」，按行累加 115,502,087 字节 → 按物理去重 114,923,355 字节；真实硬链接只剩 1 组。虚高主因见 §5.7.1。168/260 行已带上归档时间。

**已落地（步 3–4）**：

- `file_service.measure_usage`：**唯一计量入口**，在调用方给定的 owner 范围内按 `physical_key` 去重、只算字节在盘上的行，返回每 owner 的 `{bytes, files}`。展示、配额、将来的清理排序都走它；
- `/user/storage` 改成三块口径：`total_used/total_files` = 我的文件（human 未归档），新增 `archived_used/archived_files` = 我在对话里产生的，`per_agent` = 各 AI 未发出文件的量（**不进 total_used**），转发不计用量；
- `/user/stats` 的 `storage_used` 与 `total_used` 同口径（单一来源）；
- `/fs/list` 不再追加名下 AI 的文件，排除已归档；`list_files` 只列 `physical_key` 非空的行（= 字节真在盘上）；
- `list_files` 的归档参数改成与 `measure_usage` 同一套语汇（`archived: bool | None`），AI 的 `file_list` 不传 = 全见；
- `/fs/list` 的 `include_forwarded` 换成 `scope=mine|produced|viewed`（三块并列，不是一个集合的开关组合）；
- `file_service.list_viewed_files`：看过的记录走 `file_references`（read/forward），**不按 physical_key 过滤**——被清理的条目仍在、带 `is_available=false`；
- `backend/tests/test_storage_metering.py`（6 例：同账户去重、跨账户各算、墓碑不计、归档分栏、列表口径、浏览过的）。

开发库实测（用户 1 + 名下 16 个 AI）：旧口径逐行累加 73,777,176 字节（≈70.4 MB）→ 新口径「我的文件」17 个 / 11,434,198 字节（≈10.9 MB），「我在对话里产生的」39 个 / 55,867,601 字节（≈53.3 MB），AI 未发出合计 7 个 / 28,681 字节。`/fs/list` 17 条，字节合计与 `total_used` 逐字节相等——列表与用量终于是同一个定义。

> **升级注意**：`physical_key` 是迁移 0120 新加的列，PG 在迁移里看不到 inode，**存量数据的物理键由脚本回填**。升级到含该列的版本后必须跑一次 `backend/scripts/backfill_physical_key.py`（幂等），否则「文件 = 字节在盘上」的口径会把所有存量文件当成墓碑，用量显示 0、文件列表为空。
**已落地（步 5，只做了 §7.1 的三块并列）**：

- `frontend/src/pages/StoragePage.tsx` 重写成一张卡 + 三块下划线页签（UnderlineTabs）：我的文件（用量条 + 上传 + 转发）、我在对话里产生的（只读）、浏览过的（只读，已清理的灰掉），全部用平台组件（Card / Button / Badge / UnderlineTabs），删掉了手写卡片与裸按钮类名；
- 数字口径：我的文件用 `total_used/total_files`，对话里产生的用 `archived_files/archived_used`，浏览过的只给条数（不占空间）；
- 每块超过 20 条先折起来（浏览过的有 106 条），点「显示全部」展开；
- 文案进 `me.ts` 三语（9 个新键）。

开发库实测：mine 17 条 ↔ `total_files` 17，produced 39 条 ↔ `archived_files` 39，viewed 106 条（238 条 human read 记录里，自己的文件已排除）。

> 墓碑渲染（§7.2）没做：它要等步 8 的清理逻辑真的会删字节，否则是没有数据的死代码。

**已落地（步 5.1：路径即归属）**：

- `file_service.user_space_dir(uid)` / `user_chat_dir(uid)`：三栏的路径只在这两个函数里算，别处不再拼 `attachments/`；
- `measure_usage(..., path_prefix=)`：配额只量 `users/{uid}/files`，第二栏单量 `users/{uid}/chat`。`archived` 参数已删——判据只剩路径一条，不再有「状态位说一套、目录说另一套」的可能；
- `list_files` 删掉 `archived` 参数；`/fs/list` 不再收 `path`，入参只有 `scope=mine|produced|viewed`，目录由后端按口径算（前端不需要知道搬迁细节）；
- `/fs/upload` 固定写第一栏、不再接受目录参数；`/fs/upload-attachment` 写第二栏；
- `/user/storage` 的 `archived_used/archived_files` 改名 `chat_used/chat_files`——这一栏的判据是目录，不是「有没有归档」，字段名跟着口径走；
- AI 语音从 `attachments/voice/` 挪进 `agents/{id}/voice/`（`send_voice.py` 改走 `ai_stored_path`）——AI 的产出不混进任何人的附件目录；
- `backend/scripts/migrate_owner_paths.py`：dry-run 默认、`--apply` 才动。只搬 `physical_key` 非空那一行（同一路径下的历史版本没有字节，先搬会把字节搬进别人的目录）；同一 `physical_key` 的多行各改各的路径，inode 与硬链接组保持；
- `backend/tests/test_storage_metering.py` 重写成 8 例：新增「收进我的文件＝硬链接只占一份配额」「`target_of` 映射」两例，其余按路径口径改写。

迁移实测（开发库，2026-11-21）：`attachments/` 下 167 行 → 0 行；29 个 owner 的 `{bytes, files}`
迁移前后逐项相等（120 MB 一字节未变）；237 个物理键全部与原 inode 对上（硬链接组
`i:57:7543566912319031831` 在人和 AI 两边都还在）；人 117 个文件进 `users/{uid}/chat/`、
AI 的 20 个语音进 `agents/{id}/voice/`。`attachments/` 里只剩一个 6 月遗留的 0 字节
`user_1_avatar.png`（没有元数据行，未动）。

> 存量里「上传了但没发」的附件现在落在第二栏。实测是 20 个 / 11.9 MB（三个人：17 / 2 / 1）。
> 它们不知道有这条规则，所以步 6 的迁移给了 7 天宽限而不是按 `created_at` 立刻清——别让
> 第一次上线变成一次静默清理。

**已落地（步 5.2：配额硬拦）**：

- `file_service.ensure_quota` 写在 `upload_file` 里、放在去重之后：同一个文件再传一次不写
  字节，不该被「空间不够」拦住；真写新字节的才查；
- 判据是**目标路径**：只有写进 `users/{uid}/files/` 才查配额，写 `users/{uid}/chat/` 与
  AI 自己的空间不查。以后「收进我的文件」也自动被这层覆盖，不用再写一遍检查；
- 同名覆盖先扣旧字节（`replacing`），只按净增量比；
- `/fs/upload` 把 `StorageQuotaExceeded` 翻成 413，文案里带「已用 / 上限 / 这次要写」；
- **没有新开关**：模型注释里那个从未存在过的 `storage_limit_enabled` 已删掉——上限就是上限，
  留一个「关掉它就不拦」的旋钮，等于把承诺又变回可选项；
- `test_storage_metering.py` 加 3 例：超限拒写、对话附件不受配额约束、同名替换不误判。

开发库实测：全部用户的第一栏都是 0 字节（迁移把存量整体放进了第二栏），所以开闸没有拦到
任何人——这正是想要的顺序：先有空间，再有闸门。

**已落地（步 6：未发送附件回收）**：

- 迁移 `0121_file_reclaim_after.py`：`file_metadata.reclaim_after`（NULL＝不回收），存量给 7 天宽限；
- `upload_file` 按**目标路径**盖时刻：写进 `users/{uid}/chat/` 才有，写我的文件 / AI 空间没有。
  同一个文件再传一次会重置成新的一轮 24 小时——再传一次是「还想要它」的信号；
- `track_attachments` 那条 UPDATE 顺带把 `reclaim_after` 清空：发出即停表，而且只有这一个写入口；
- `reclaim_unsent_attachments`：按 `reclaim_after <= now()` 连字节带行删。删字节**不查同组**
  （硬链接只摘一个目录项，别人那份还在）；`OSError` 就留到下一轮——行和字节必须一起走，
  不能留下指着空路径的活行；
- 并进 `file_cleanup_worker`（原 `orphan_cleanup_worker` 改名）：孤儿清理 + 未发送回收共用一个
  每小时循环，少一个可能忘记重启的定时器；
- `/fs/list` 每行带 `reclaim_after`，存储页第二栏显示「X 小时后清除」（`storageClearsIn` 三语）。
  时间列是无时区 UTC，前端补 `Z` 再解析——否则差出一整个时区；
- `test_storage_metering.py` 增 3 例：上传盖时刻且发出清空、到点删掉且不碰我的文件与未到点的、
  硬链接组里别人的字节还在。

开发库实测：20 行拿到 `reclaim_after`（2026-11-28 到期，11.9 MB），其余 251 行 NULL。

**已落地（步 7：日额度 + 撤回回收）**：

- `file_service.upload_file` 在写字节前问一次额度（日字节、日新增文件数）；`track_attachments`
  在附件进消息前问一次（每分钟操作次数）。判据与口径见 §6.2；
- 撤回：`revoke.py` 清快照 + 定 `reclaim_after`，删盘交给每分钟一次的回收器（§5.6）；
- 迁移 `0122_reclaim_after_index.py`：`reclaim_after` 加索引——回收器每分钟扫一次，没索引就是
  每分钟一次全表扫；
- 配置：runtime 组新增 6 个键（人与 AI 各三项），管理页可改、热生效，0 = 不限；
- 测试：`test_file_budget.py` 9 例（日字节拒写且不落盘、别的占用者不受影响、去重不占额度、
  同路径覆盖不算新文件、日文件数上限、硬链接收文件不占日字节、每分钟闸、0 = 不限）；
  `test_revoke_reclaim.py` 3 例（清快照并排回收、被转发过不动、到点由回收器带走）；
- 失败可见性：撞闸、配额满、清理失败都写 `system_logs` 并进管理端「日志」页（每类每天一条，
  不分账户；独立 session 写，随主事务回滚不掉）；总览「文件告警」卡直接下钻到这些日志。


**已落地（收文件：`_adopt_into` 是唯一入口）**：

- `ai_fetch_attachment`（把附件收进 `agents/{id}/inbox/`）与 `keep_to_my_files`（收进我的文件）
  除了目标目录、以及该不该记一笔引用之外没有别的差别，实现合成
  `_adopt_into(db, src, *, target_rel, owner_type, owner_id)`：撞名让后缀、配额硬闸、文稿与时长
  随内容走一份快照、硬链接失败如实退回复制，都在一处。两个入口各自只留「你有权收吗」和
  「收完记哪笔引用」；
- 配额闸不在入口里重写一遍：`ensure_quota` 本来就判目标路径（§6.1），写 AI 空间或
  `users/{uid}/chat/` 自动放行；
- 顺带修掉一条静默覆盖：AI inbox 撞名时，旧实现是 `os.link` 抛 `FileExistsError` → 回落
  `shutil.copyfile`，把盘上已有的那份字节覆盖掉。现在撞名一律让后缀，两个入口一个判据；
- 幂等：目标路径上已有一行且 `physical_key` 非空就复用，不再碰盘；这一次没建链接，回执里
  `linked=None`，不回报 `True` 假装刚链了一份；
- `unique_sibling` 搬到 `app/utils/pure/paths.py`（无 IO 的纯函数），迁移脚本里那份 `_unique`
  删掉、改 import 同一份——线上收文件与一次性迁移的「撞名让后缀」只此一条；
- `test_storage_metering.py` 加 2 例：文稿与时长跟着收进来；目标目录已有同名文件时让后缀
  且不覆盖。幂等那条顺手断言 `linked is None`。

---

## 12. 待决

1. **群聊的会话活跃度**：`groups` 表没有 `last_message_at`（`dm_sessions` 有）。加列（发消息时更新）还是用 `messages` 聚合？L2-L4 依赖它。
2. **磁盘警戒线怎么读**：容器里 `statvfs` 看到的是挂载点，可能报宿主也可能报卷。建议以配置的字节上限为准，磁盘数字只作展示。
3. **L6 的通知措辞**：清理活跃内容必须先告诉人，文案需要定。
4. **撤回回收的窄口**：已改成「清快照 + 定 `reclaim_after` + 每分钟回收器」，不再需要另加
   `deleted_at`。仍未覆盖的是「同一附件发了两条消息、撤回其中一条」——另一条没有 forward 引用，
   字节会被回收，那条消息的附件变 404。要堵它得扫 `messages.attachments`（跨方言的 JSON 查询），
   有真实案例再说。
5. **旧版本字节的保留**：§3.4 的版本快照依赖按哈希取字节。现有磁盘布局是路径寻址；2026-12-24 增加 `is_current` 当前版本指针后，历史行保留作旧消息附件的引用目标，但字节被覆盖后不回取旧版本。要支持多版本需要内容寻址层，等出现「发送后仍需读取旧版本」的场景再补。

---

## 13. 为什么这么定（讨论记录）

- **为什么消息附件不设个人硬限**：AI 主动发的语音，用户既没法拒绝也没法定量，用他的配额管别人的行为是错配。
- **为什么配额是硬的**：用户空间承诺「只有你能删」（§3.1）。不拦写入等于承诺一个无上限的空间，那条承诺迟早把盘吃光。拒绝一次上传的代价，远小于删掉一个已存的文件。
- **为什么用户空间永不自动删**：那里是用户自己的东西，平台只负责不丢。清理是为了腾地方，而腾地方不该拿用户已存的内容去换；空间满了就清对话附件，再不够就拒写。
- **为什么对话附件不占配额**：它是对话的产物，不是用户的收藏。用配额管它，等于让「发了多少」决定「还能存多少」，而发多少是聊天行为，不是存储行为。
- **为什么清理要按占用者排序**：水位触发时若无差别按时间清，清的是有旧文件的无辜用户，而占得最多的大户因为文件都新鲜反而毫发无伤。人与 AI 各算一个占用者（§5.5），不合并。
- **为什么新鲜度看 `last_referenced_at`**：去重让同一份内容有多个发送点，创建时间是「诞生」，最近引用才是「还活着」。
- **为什么必须有 L6**：见 §5.5。没有它，「清大户」只是幻觉。
- **为什么撤回不返还日额度**：否则「发-撤回-再发」变成额度刷回器。
- **为什么转发计次数不计字节**：不写磁盘，所以不算字节；但它是传播行为，不设上限就能刷遍所有会话。
- **为什么附件清理不受审计留存约束**：法定留存对象是日志与记录，不是文件本体（§9）。
- **为什么转发不计量**：引用不是所有权。文件只有一份，转一次涨一次会让转发本身变成惩罚。


---

## 14. 性能与索引

清理与计量都是低频操作，但不该随库增长线性变慢。下面把每一类查询的形状、复杂度、索引写死，实现时照抄。

### 14.1 计量：按 physical_key 去重，单表一条 SQL

```sql
-- 一个账户（或一组 owner）的用量：每个 physical_key 挑 id 最小的那行当代表
SELECT owner_id, SUM(size), COUNT(*)
FROM file_metadata
WHERE owner_type = :t AND owner_id IN (:ids)
  AND physical_key IS NOT NULL
  AND id IN (
    SELECT MIN(id) FROM file_metadata
    WHERE owner_type = :t AND owner_id IN (:ids) AND physical_key IS NOT NULL
    GROUP BY physical_key
  )
GROUP BY owner_id;
```

- 复杂度 O(k log k)，k = 该账户行数；子查询走 `(owner_type, owner_id, physical_key)` 索引，不排序全表；
- **只算 `physical_key` 非空的行**，不看 `deleted_at`（这一列现在也不存在）：清理删字节时会把 `physical_key` 置 NULL，这一列本身就是「字节还在不在」的答案，多一个时间戳只会多一处可能不一致；
- 不用 `DISTINCT ON`：那是 PG 专有写法，换成「子查询挑代表行」后 SQLite 后端同样成立（`app/db_providers` 保留了多后端）。
- **不 join**、**不扫 `file_references`**——用量只看 `file_metadata`。

> 反例：先 `SUM(size) GROUP BY file_metadata.id` 再在应用层去重，等于把全量行捞进内存。

### 14.2 清理候选：一次分桶，不逐层查询

**反例**：七个 tier 各发一条 SQL，每条都扫一遍候选集 → O(7N) 且七次全表条件判断。

**正例**：一条 SQL 取出候选并用 `CASE` 打分层标签，内存里按层处理：

```sql
SELECT id, owner_type, owner_id, size, mime_type, last_referenced_at,
       CASE
         WHEN last_referenced_at < now() - interval '90 days' AND size >= :min_size THEN 'L1a'
         WHEN last_referenced_at < now() - interval '90 days' AND mime_type LIKE 'audio/%' THEN 'L1b'
         WHEN last_referenced_at < now() - interval '90 days' THEN 'L1c'
         ELSE NULL
       END AS tier
FROM file_metadata
WHERE deleted_at IS NULL
  AND archived_to_message_at IS NOT NULL
  AND last_referenced_at < now() - interval '7 days'
ORDER BY last_referenced_at
LIMIT :batch;
```

- 复杂度 O(batch)，走 `(archived_to_message_at, last_referenced_at)` 索引；
- **分页取**，每批默认 500 条，不一次全捞；
- 冷/温/热会话那几层（L2-L4）需要 join 会话表拿活跃度，见 14.5 的缓存方案，不要每批都 join。

### 14.3 排序键：一次聚合，结果集很小

```sql
SELECT owner_type, owner_id, SUM(size) AS used
FROM file_metadata
WHERE deleted_at IS NULL AND archived_to_message_at IS NOT NULL
GROUP BY owner_type, owner_id;
```

- O(N) 一次扫描，但结果集只有「账户数」（通常几十到几百）；
- **缓存结果**（如每小时算一次），清理时直接读缓存，不在清理循环里重算。

### 14.4 同组检查：按 physical_key 点查

```sql
SELECT count(*) FROM file_metadata
WHERE physical_key = :k AND deleted_at IS NULL;
```

- O(log N)，需要 `physical_key` 索引；
- 计数为 0 才真正删字节，否则只断链（§5.7）。

### 14.5 会话活跃度：不要 join messages

L2-L4 依赖「会话最后活跃时间」。**绝不能**在清理时 `SELECT MAX(created_at) FROM messages WHERE group_id=...`：
`messages` 是本库最大的表，`attachments` 还是 JSONB。

正确做法：

- 群聊加一列 `groups.last_message_at`，发消息时更新（与 `dm_sessions.last_message_at` 对齐，见 §12 第 1 条）；
- 或维护一张 `session_activity(session_id, last_message_at)` 小表，随消息写入 upsert；
- 清理时按 `(session_idle_days)` 过滤，O(log N)。

### 14.6 last_referenced_at 的写入热点

一次发送会更新它引用的每个附件（通常 1-3 行）。高频转发同一文件会产生行锁竞争。

- 写成条件更新：`UPDATE ... SET last_referenced_at = :now WHERE id = :id AND last_referenced_at < :now`；
- 同一事务内批量执行，不逐条 autocommit；
- 撤回时的「回退」用同样的条件更新，只在剩余引用时间更大时写回。

### 14.7 索引清单

| 索引 | 服务什么 | 备注 |
|---|---|---|
| `(owner_type, owner_id, physical_key)` | 计量去重的 `DISTINCT ON` | 新增 |
| `(archived_to_message_at, last_referenced_at)` | 清理候选分页 | 新增 |
| `(physical_key)` | 同组检查 | 新增 |
| `(file_id, referrer_type, referrer_id)` | L0 白名单（forward 引用） | 已有唯一键覆盖 |
| `(owner_type, owner_id)` | 现有所有用量查询 | 已有 |

### 14.8 批处理与事务

- 清理按批提交（默认 500 条/批），每批一个事务，避免长事务与 WAL 膨胀；
- 物理文件删除放在事务**之后**：先标 `deleted_at` 提交，再删字节。中途崩溃最多留下已标记未删的行，下次清理补齐；
- 删字节失败不阻塞流程，只记日志（下一次同组检查会再试）。

### 14.9 明确不要做的

| 不要 | 为什么 |
|---|---|
| 清理时 join `messages` 算活跃度 | `messages` 最大表 + JSONB，O(N) 起步 |
| 计量时扫 `file_references` | 用量只由 `file_metadata` 决定 |
| 每个 tier 一条 SQL | 7 次全量判断，且难以保证一致的快照 |
| 一次 `DELETE` 上万行 | 长事务、锁表、WAL 暴涨 |
| 在请求路径上同步跑清理 | 阻塞上传；清理只由定时器触发 |