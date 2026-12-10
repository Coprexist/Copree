#!/usr/bin/env bash
# 一次收齐「为什么这个实例是坏的」所需的证据。
#
# 起因：2026-12-10 的事故里，postgres 在 16:13 就死了，五个小时后用户撞到 502
# 才被发现。日志散在 docker logs、dockerd journal、stat 里，没有一条命令能回答
# 「谁死了、为什么死、现在能不能起来」。
#
# 用法：在实例目录执行 ops/watchdog/diagnose.sh
# 依赖：docker compose、curl。只读，不改变任何状态。
set -uo pipefail

cd "$(dirname "$0")/../.." || exit 1

section() { printf '\n== %s ==\n' "$1"; }

section '容器状态'
docker compose ps --format 'table {{.Name}}\t{{.Service}}\t{{.Status}}' 2>&1

section '退出原因（exit / OOM / 重启次数）'
for id in $(docker compose ps -aq 2>/dev/null); do
  docker inspect -f '{{.Name}} status={{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} restarts={{.RestartCount}} finished={{.State.FinishedAt}}' "$id" 2>/dev/null
done
# 已退出且不在 compose 列表里的容器也要看：容器处于 created/exited 时，
# compose ps -a 有时只给一行，真正的失败原因在 docker inspect 的 State.Error
for name in ai_group_postgres ai_group_backend ai_group_frontend; do
  docker inspect -f '{{.Name}} status={{.State.Status}} exit={{.State.ExitCode}} error="{{.State.Error}}"' "$name" 2>/dev/null
done

section '最近日志（每个可运行容器 20 行）'
for id in $(docker compose ps -q 2>/dev/null); do
  name=$(docker inspect -f '{{.Name}}' "$id" 2>/dev/null | sed 's#^/##')
  printf '\n--- %s ---\n' "$name"
  docker logs --tail 20 "$id" 2>&1
done

section '存储挂载'
if command -v findmnt >/dev/null 2>&1; then
  findmnt -T "$(pwd)/data" -o TARGET,SOURCE,FSTYPE 2>&1
fi
# 挂载点恢复后仍可能读到旧目录项：PG_VERSION 读不到说明数据目录还没就绪
if [ -r ./data/postgres/PG_VERSION ]; then
  echo "PG_VERSION 可读：$(cat ./data/postgres/PG_VERSION)"
else
  echo 'PG_VERSION 不可读：数据目录未就绪或挂载异常'
fi

section '接口探活'
port=$(docker compose port frontend 80 2>/dev/null | sed 's/.*://')
port=${port:-5227}
printf 'GET /            -> %s\n' "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/" 2>/dev/null)"
printf 'GET /api/health  -> %s ' "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/api/health" 2>/dev/null)"
curl -s "http://127.0.0.1:$port/api/health" 2>/dev/null | head -c 400
printf '\n'

section 'watchdog 最近记录（自愈动作与容器死因）'
docker logs --tail 40 ai_group_watchdog 2>&1 || echo 'watchdog 未运行（可能尚未启用自愈 sidecar）'

section '宿主机侧线索（可选，非 root 可能无权限）'
journalctl --since '-2 hours' --no-pager 2>/dev/null \
  | grep -iE 'zfs|fuse|ENOTCONN|not connected|oom|killed process' | tail -20 \
  || echo '读不到 journal（无权限或该系统不用 systemd）'
