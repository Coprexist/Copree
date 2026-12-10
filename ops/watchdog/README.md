# 自愈 sidecar（watchdog）

## 它解决什么问题

2026-12-10 16:00，这台 NAS 开始自动升级系统服务。16:13 轮到 `zfsv3`：升级器替换服务目录并重启 zfuse，`/tmp/zfsv3` 被卸载后重挂。在那几秒里，postgres 正往 WAL 写一个 8KB 页，收到 `Transport endpoint is not connected`，判定自己无法继续，PANIC 退出。

随后五小时里没有任何人知道：

- `restart: unless-stopped` 重试了，但容器创建阶段连 bind mount 源路径都找不到（`mkdir /tmp/zfsv3/sata11: no such file or directory`），重试必然失败；
- 前端 nginx 活着，一直对外回 502；
- 直到有人去登录，才撞到这个 502。

所以需要的不是「再配一次 restart」，而是**一个能在挂载恢复后主动把人拉起来的进程**，以及**一条能解释「它为什么死的」的记录**。

## 架构

```mermaid
flowchart LR
    subgraph host["宿主机"]
        sock["/var/run/docker.sock"]
        fuse[("/tmp/zfsv3<br/>FUSE 挂载")]
    end

    subgraph compose["compose 项目"]
        proxy["docker-proxy<br/>权限代理"]
        wd["watchdog<br/>自愈循环"]
        pg["postgres"]
        be["backend"]
        fe["frontend"]
    end

    sock -->|只读挂载| proxy
    wd -->|"DOCKER_HOST=tcp://docker-proxy:2375"| proxy
    fuse -.->|"bind mount"| pg
    wd -->|"list / inspect / start / restart"| pg
    wd --> be
    wd --> fe
```

watchdog 不直接接触 socket。它只能做代理放行的那几件事，即使被攻破也拿不到 exec、镜像或密钥。

## 判定逻辑

```mermaid
flowchart TD
    A[每 30s 巡检] --> B{容器 running?}
    B -- 否 --> F[strike +1<br/>记录 exit / oom / State.Error]
    B -- 是 --> C{健康检查}
    C -- "healthy 或 none" --> D[strike 清零]
    C -- starting --> E[启动宽限<br/>不计 strike]
    C -- unhealthy --> F
    F --> G{strike ≥ 2?}
    G -- 否 --> H[等下一轮]
    G -- 是 --> I[启动或重启该容器]
    I --> J[break：一轮只修一个]
```

几个刻意的选择：

| 选择 | 理由 |
|---|---|
| 连续 2 轮（约 60s）才动手 | 正常升级、`docker compose up -d` 会让容器短暂非 running，1 轮就动手会和管理员打架 |
| 一轮只修一个 | 三个容器同时重启会叠成启动风暴，而且 postgres 没起来时 backend 起来也没用 |
| `starting` 不计 strike | 那是健康检查还没出结果，不是故障 |
| 启动失败不重试立即 | 挂载没回来时重试必然失败；等下一轮，日志里会留下「挂载可能仍未恢复」 |
| 自发现容器 | 读自己的 `com.docker.compose.project` 标签，再按 service 名找；不硬编码 `ai_group_*`，分发后改项目名也不会瞎 |
| running 的 backend 不因 unhealthy 重启 | 它的不健康通常来自数据库（`/health` 在 DB 不可达时返回 503），重启它不会把数据库拉起来。只有它真的退出了才启动 |

## 权限模型

`docker-proxy` 是一个最小权限的 Docker API 反向代理，配置在 `ops/docker-proxy/nginx.conf`：

| 方法 | 放行路径 | 用途 |
|---|---|---|
| GET | `/containers/json`、`/containers/{id}/json` | 列容器、读 `State` 与 compose 标签 |
| GET | `/events`、`/version`、`/_ping`、`/info` | 退出事件流与探活 |
| POST | `/containers/{id}/start`、`/containers/{id}/restart` | 启动已退出容器、重启 unhealthy 容器 |
| 其他 | 一律 403 | exec、images、build、volumes、networks、secrets、auth 均够不着 |

为什么不用 [tecnativa/docker-socket-proxy](https://github.com/Tecnativa/docker-socket-proxy)：分发环境未必拉得到。本机实测 daoCloud 镜像白名单直接拒绝该仓库，ghcr 长时间停滞；`nginx:alpine` 是 frontend 构建的同一基镜像，可达性高得多。放行边界与它等价，且清单就在仓库里，改动可见。

两个实现约束，改配置时不要动：

- **worker 必须以 root 运行**。worker 降权到 `nginx` 用户时补充组被清空，而 `/var/run/docker.sock` 是 `root:<docker组>` 0660，连接直接 `Permission denied`（现象是 nginx 日志里的 `connect() failed (13)`）。风险由「不映射宿主端口、根文件系统只读、只挂 socket」这几点收敛。
- **写端点的 location 必须排在读端点前面**。nginx 正则 location 按出现顺序匹配；读端点若宽到 `containers(/.*)?`，`/containers/{id}/start` 会先被它吃掉，然后被 `limit_except GET` 拒成 403。

已知粒度限制：本代理不提供 `stop` 与 `kill`，只有 `start` 与 `restart`。

## 运维

### 看「为什么死的」

```bash
docker logs --tail 100 ai_group_watchdog
```

日志是键值对，直接按字段过滤：

```bash
docker logs ai_group_watchdog 2>&1 | grep 'level=warn'
docker logs ai_group_watchdog 2>&1 | grep 'event=.*exit=139'
```

一次收齐全量证据：

```bash
ops/watchdog/diagnose.sh
```

输出包含容器状态、退出码、OOM 标记、最近日志、挂载可读性、接口探活、watchdog 记录、宿主机侧 fuse/OOM 线索。

### 要停服务时别和它打架

watchdog 的职责就是「发现容器不在就拉起来」。要主动停服务，把它一起停：

```bash
docker compose stop backend watchdog
```

恢复：

```bash
docker compose start backend watchdog
```

只停 watchdog（保留其他容器）：

```bash
docker compose stop watchdog
```

### 调参

| 环境变量 | 默认 | 含义 |
|---|---|---|
| `WATCHDOG_INTERVAL` | `30` | 巡检周期（秒） |
| `WATCHDOG_STRIKES` | `2` | 连续几轮异常才动手 |

改完执行 `docker compose up -d watchdog` 生效。

## 与「宿主机 systemd」方案的关系

不用 systemd 的原因：分发的是实例代码。别人拿到 `docker-compose.yml` 执行 `up -d`，自愈就该在；要求他额外装一个 unit 并写对路径，是把部署门槛换成了运维事故。

如果部署方已有统一的容器监管（systemd timer、监控平台），可以停掉 `watchdog` 服务，改用他们的机制调 `ops/watchdog/diagnose.sh` 定位、`docker compose up -d` 恢复。两者不冲突，只是不要同时管同一批容器。
