#!/bin/sh
# ai-group 自愈 sidecar：容器异常时按依赖顺序拉起，并把「为什么死」记进日志。
#
# 背景（2026-12-10 实际事故）：/tmp/zfsv3 这个 zfuse 挂载被 NAS 自己的服务升级
# 重挂，postgres 写 WAL 时收到 ENOTCONN 直接 PANIC 退出。此时 Docker 的
# restart: unless-stopped 无法重试——容器创建阶段连 bind mount 源路径都找不到
# （日志原文：mkdir /tmp/zfsv3/sata11: no such file or directory），于是它静静
# 躺着五个小时，用户只看到 502。
#
# 所以本进程只做两件事：
#   1. 等。挂载没回来时重启必然失败，不硬刷（失败的启动会反复写日志、抢锁）。
#   2. 连续 STRIKES 轮异常才动手，避开「正常升级重启」那几秒。
#
# 通过 docker-socket-proxy 访问 Docker API：本容器不直接挂 socket，
# 即使被攻破也只能列/启停容器，不能 exec、拉镜像或读密钥。
set -eu

INTERVAL=${WATCHDOG_INTERVAL:-30}
STRIKES=${WATCHDOG_STRIKES:-2}
SERVICES="postgres backend frontend"

log() {
  # 结构化键值：time= 便于排序，level= 便于告警过滤，service= 便于定位
  level=$1; shift
  printf 'time=%s level=%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$level" "$*"
}

compose_project() {
  # 自发现而非硬编码：分发出去的实例，项目名由部署目录或 -p 决定，
  # compose 会给每个容器打 com.docker.compose.project 标签，读自己的就够了。
  docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$(hostname)" 2>/dev/null || true
}

container_for() {
  docker ps -a \
    --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=$1" \
    --format '{{.Names}}' 2>/dev/null | head -n 1
}

state_of() {
  docker inspect -f '{{.State.Status}}' "$1" 2>/dev/null || echo missing
}

health_of() {
  docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$1" 2>/dev/null || echo none
}

death_detail() {
  # 死因要能直接读出来：退出码、是否 OOM、Docker 记录的启动错误
  docker inspect -f 'exit={{.State.ExitCode}} oom={{.State.OOMKilled}} error="{{.State.Error}}"' "$1" 2>/dev/null || true
}

strike_file() { echo "/tmp/watchdog-strike-$1"; }

raise_strike() {
  f=$(strike_file "$1")
  n=$(cat "$f" 2>/dev/null || echo 0)
  n=$((n + 1))
  echo "$n" > "$f"
  echo "$n"
}

reset_strike() { echo 0 > "$(strike_file "$1")"; }

PROJECT=$(compose_project)
if [ -z "$PROJECT" ]; then
  log err 'msg="读不到 compose 项目标签，退出（watchdog 需以 compose 服务运行）"'
  exit 1
fi
log info "msg=\"watchdog 启动\" project=$PROJECT interval=${INTERVAL}s strikes=$STRIKES"

# 死因旁路：退出事件即时打印，不必等下一轮巡检。
# 巡检负责「拉起」，events 负责「解释」，两者互不阻塞。
# 事件流经 HAProxy 转发，长连接可能被代理的 idle timeout 断开。断了就重连，
# 否则「死因」会在运行一段时间后静默缺失——而它恰好是最难补的那部分信息。
(
  while :; do
    docker events \
      --filter type=container --filter event=die \
      --format '{{.Time}} {{.Actor.Attributes.name}} exit={{.Actor.Attributes.exitCode}}' 2>/dev/null \
      | while read -r line; do
          log warn "msg=\"容器退出\" event=$line"
        done
    sleep 5
  done
) &

while :; do
  for svc in $SERVICES; do
    name=$(container_for "$svc")
    if [ -z "$name" ]; then
      log warn "msg=\"找不到服务容器\" service=$svc"
      continue
    fi

    st=$(state_of "$name")
    hl=$(health_of "$name")

    # 正常：running 且（有 healthcheck 则 healthy，无则 none）
    if [ "$st" = "running" ] && { [ "$hl" = "healthy" ] || [ "$hl" = "none" ]; }; then
      reset_strike "$svc"
      continue
    fi

    # 启动宽限：starting 是健康检查还没出结果，不是故障。
    # 这里不计 strike，否则刚 up -d 的容器会被自己人重启。
    if [ "$st" = "running" ] && [ "$hl" = "starting" ]; then
      log info "msg=\"启动中，等待健康检查\" service=$svc"
      continue
    fi

    n=$(raise_strike "$svc")
    if [ "$st" != "running" ]; then
      log warn "msg=\"容器未运行\" service=$svc state=$st strike=$n $(death_detail "$name")"
    else
      log warn "msg=\"健康检查未通过\" service=$svc health=$hl strike=$n"
    fi

    if [ "$n" -lt "$STRIKES" ]; then
      continue
    fi

    # backend 的 unhealthy 多半来自它依赖的数据库：/health 在 DB 不可达时返回 503，
    # Docker 据此标 unhealthy。此时重启 backend 并不会把数据库拉起来，只会把启动
    # 流程再走一遍（2026-12-10 演练实测：停库 10 秒，backend 被连带重启一次）。
    # 所以 running 状态下不对它动手，等上游先恢复；只有它真的退出了才启动。
    if [ "$st" = "running" ] && [ "$svc" = "backend" ]; then
      log info "msg=\"backend 未通过健康检查，等待依赖恢复\" service=backend strike=$n"
      continue
    fi

    # 一轮只修一个：避免三个容器同时重启把启动风暴叠在一起。
    # 修完就 break，下一轮从 postgres 重新开始。
    if [ "$st" = "running" ]; then
      log warn "msg=\"执行重启\" service=$svc"
      if docker restart "$name" >/dev/null 2>&1; then
        log info "msg=\"重启指令已发出\" service=$svc"
      else
        log err "msg=\"重启失败（挂载可能仍未恢复，下一轮重试）\" service=$svc"
      fi
    else
      log warn "msg=\"执行启动\" service=$svc"
      if docker start "$name" >/dev/null 2>&1; then
        log info "msg=\"启动指令已发出\" service=$svc"
      else
        log err "msg=\"启动失败（挂载可能仍未恢复，下一轮重试）\" service=$svc"
      fi
    fi
    reset_strike "$svc"
    break
  done

  sleep "$INTERVAL"
done
