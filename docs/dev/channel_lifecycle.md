# 通道实例的生命周期与连接状态

> 2026-12-12：一条废弃通道挂在某个 AI 名下，26 天没人发现，每 60 秒刷两条重连日志。
> 复盘出来的不是「某条配置忘了删」，而是**没有任何一层负责这件事**。本文写清三层各由谁负责。

## §1 一条实例的生死由三件事决定

通道实例的命名是 `agent-<agentId>`（解析唯一入口 `utils/pure/instance_name.py`）。
它自创建起，只由三件事决定还该不该存在：

| 判据 | 由谁表达 | 代码位置 |
|---|---|---|
| 所有者还在 | 删 AI 时级联清理 | `agent_service.delete_agent` → `plugin/lifecycle.purge_agent_instances` |
| 用户还要这条通道 | 用户点「删除通道」 | `DELETE /me/agents/{id}/channels/{plugin_id}` → `channel.remove` |
| 通道真能连上 | 连接状态机 + 面板 | `utils/pure/connection_fsm.py`，字段进 `get_status()` |

三条原先各自缺一个执行点，缺口的形状正好一样：**状态变了，但没人去做对应的收尾**。

## §2 清理顺序（顺序不能换）

```mermaid
flowchart LR
    A[所有者消失<br/>或用户删除] --> B[停运行时]
    B --> C[插件清自有数据<br/>可选钩子 purge_owner]
    C --> D[删配置与期望运行态]
    D --> E[下次启动不再重建]
```

反过来会留下「配置没了、实例还在跑」的窗口——那个实例之后再没有任何人管得到。

- **停运行时**失败只告警，继续往下清：停不下来也要把配置删掉，否则孤儿永远在。
- **插件自有数据**走可选钩子 `purge_owner(instance)`，平台不硬编码插件表名（通道插件是可热插拔
  外部包，它有哪些表平台不该知道）。钩子缺席 = 没有自有数据；钩子抛错只告警、不阻断。
- 平台侧只删两处：`plugin_configs` 与 `plugin_service_states`（`plugin/config.delete_instance`）。

## §3 两个触发点

| 时机 | 入口 | 作用 |
|---|---|---|
| 删 AI | `delete_agent` 末尾调 `purge_agent_instances` | 即时清掉它名下的全部实例 |
| 每次启动 | `bootstrap._reconcile_orphan_channels`（后台任务） | 兜底：所有者已不存在的实例清掉 |

巡检幂等，所以每次启动跑都安全。它覆盖两种漏网：删除时进程崩了、旧版本删掉的 AI 留下的孤儿。

**为什么管理台的「列表即真相」不能顺手清 `agent-*`**：那份配置接口的语义是「管理员提交的实例列表」，
而 `agent-*` 是用户给自己 AI 建的，管理员重扫一次就会把用户刚配好的通道当成「没提交」删掉。
所以护栏保留（`config.replace_instances`），清理改由上面两个触发点负责。

## §4 连接状态机

一条长连接的状态只有三个，日志只在**迁移**时记：

```mermaid
stateDiagram-v2
    [*] --> connecting
    connecting --> connected: 连上并稳定 30s
    connected --> connecting: 断开
    connecting --> degraded: 连续失败 10 次
    degraded --> connected: 连上（记一条恢复日志）
    degraded --> degraded: 继续失败（静默）
```

- 退避 1/2/4/…/60s，到上限固定，**不取消重试**——网络恢复要能自己回来；
- 降级 ≠ 放弃：只是把间隔拉到上限、不再逐次告警；
- 面板读状态，不读日志：`channel_state` / `consecutive_failures` / `last_success_at` 三个字段
  由 `connection_fsm.summary()` 给出，通道卡片直接显示「连续 N 次失败 · 上次连上在 X 天前」。

**为什么不能每轮都记**：重复日志的信息量是零，量却是每次一条。26 天的噪声里，
「它已经 26 天没连上」这个唯一的信号反而看不出来。

## §5 新增一个通道插件时要做的

1. 实例命名交给 `instance_name`，不要自己拼前缀；
2. 有自有数据（账号、游标、缓存表）就实现 `async def purge_owner(self, instance)`；
3. 连接状态用 `connection_fsm`，把 `summary()` 并进 `get_status()`；
4. 不要自己写「连不上就无限打日志」的循环。
