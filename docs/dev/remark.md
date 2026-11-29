# 备注：我给群 / 人起的私有称呼

**状态**：已实现（2026-11-28 数据层与设置面板，2026-11-29 全站显示与搜索）
**单一来源**：后端 `app/services/social/remark_service.py`；前端 `frontend/src/utils/remark.ts` + `hooks/useRemarks.ts`。

## 1. 数据与所有权

- 表 `user_remarks`：`owner_id` + (`group_id` | `target_user_id`)，`CHECK ((group_id IS NOT NULL) <> (target_user_id IS NOT NULL))` 保证恰好一个目标。
- 唯一键 `uq_user_remark_group` / `uq_user_remark_user`：一个对象至多一条。
- 删除语义在库上：删群、删账号备注跟着走（`fk_policy.py` 两条 CASCADE）。
- 空串 = 删除；不能给自己设备注；目标不存在直接拒。
- 备注是**每个观看者自己的**：从不写进 `users` / `groups`，别人的搜索里不会出现。

## 2. 显示口径（三个函数，全站只认它们）

| 函数 | 用途 | 规则 |
|------|------|------|
| `displayName(remark, name)` | 纯文本（title / 通知 / 搜索过滤） | `备注（原名）`；没备注就是原名 |
| `RemarkName` 组件 | 带配色的渲染 | 备注用主色、原名弱化；没备注时退化成纯原名 |
| `avatarInitial(remark, name)` | 头像首字 | 有备注取备注首字 |
| `sortName(remark, name)` | 排序键 | 备注优先，否则原名（微信 / QQ 通讯录口径） |

**无备注时行为必须与改动前完全一致**——这是兼容底线，改动前先确认这条。

## 3. 覆盖范围

会话列表、群聊 / 私信头部、消息气泡、资料卡、好友列表（列表 / 搜索下拉 / 三类申请行）、
全局搜索、群设置与私信设置（写入入口 `RemarkField`）。

## 4. 搜索与排序

- 后端 `/search`：原名 ilike **OR** 调用者自己备注里含关键词的目标 id（一次 SQL）。
  备注只对设备注者生效——别人搜同一个词搜不到。
- 好友列表本地过滤：按 `displayName` 匹配，备注和原名都算命中。
- 排序：备注优先的拼音序；星标好友置顶；`alpha` 模式保持纯字母序。
- 改完备注立即重排：store 广播 + `useMemo` 依赖备注快照。

## 5. 前端状态

`useRemarks` 是模块级 store + `useSyncExternalStore`：整个会话只 `GET /user/remarks` 一次；
保存后就地更新并广播 `groupListRefresh`（会话列表不读 store，由它重拉一次接口）。

- 单个对象：`useRemark(type, id)` → `{value, saving, save}`（写入口）。
- 列表 / 搜索结果：`useRemarkIndex()` 拿整张表快照，循环内取——**不要**在 map 里调 hook。

## 6. 测试

`tests/test_user_remarks.py`（读写、互斥、级联、跨 owner 隔离）、`tests/test_search_remarks.py`
（备注命中、原名仍可搜、别人搜不到、群可搜开关不被备注绕过）。
