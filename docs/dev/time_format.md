# 时间格式：一个出口，一个入口

**状态**：已实现（2026-11-29，提交 `f576b256`）
**单一来源**：后端 `app/utils/pure/timeutil.py` 的 `to_iso()`；前端 `frontend/src/utils/time.ts` 的 `parseServerDate()`。

## 1. 契约

| 层 | 规则 |
|----|------|
| 数据库 | 时间列一律无时区（`DateTime`），值按 UTC 存（见 `timeutil.py` 文件头） |
| 对外 JSON | 一律 `to_iso(row.x_at)` → `2026-11-28T16:37:39.934671+00:00`（标准 ISO 8601，显式 UTC 偏移） |
| 前端解析 | 一律 `parseServerDate(s)`，**不要**直接 `new Date(serverString)` |
| 前端展示 | `formatMessageTime` / `fmtDate` 等按语言格式化，解析只用 `parseServerDate` |

## 2. 为什么（线上根因）

后端早先用 `str(datetime)` 输出，得到的是「**空格 + 偏移**」（`2026-11-28 16:37:39.9+00:00`），
这不是 ISO 8601。Chrome/V8 能容忍，**Safari 会判 Invalid Date**。

线上表现：私信头部只剩「最近在线」四个字，时间一片空白——`formatMessageTime` 遇到
Invalid Date 返回空串，拼出来就是 `最近在线 ` 后面什么都没有。

消息时间没暴露，是因为 `messages.created_at` 无时区 → 裸串 `2026-11-28 16:37:39` →
`parseServerDate` 走「补 Z」分支，侥幸正确。**同一个格式化函数，两种输入形态，只有一种被覆盖。**

## 3. 守卫

`tests/test_timestamp_format.py`：

1. `to_iso()` 对 naive / aware / None 的口径（naive 视为 UTC 并显式带偏移）；
2. 私信 `partner.last_active_at` 必须含 `T`；
3. **源码守卫**：`app/` 下再写 `str(x.created_at)` / `str(x.updated_at)` 这类，测试直接红。

## 4. 新增接口时怎么做

```python
# 对
"created_at": to_iso(row.created_at),
# 错（空格 + 偏移，Safari 解析失败）
"created_at": str(row.created_at) if row.created_at else None,
```

前端：

```ts
import { parseServerDate } from '../utils/time'
const at = parseServerDate(row.created_at)
```

## 5. 边界

- 迁移新增时间列：保持无时区（UTC naive），除非有明确理由；`to_iso()` 两种情况都兼容。
- 纯日期字符串（`2026-11-01`）`parseServerDate` 不会补 Z，行为与 `new Date` 相同。
- **不要**为了「可读」在接口里手写 `strftime`——人读格式属于前端展示层。
