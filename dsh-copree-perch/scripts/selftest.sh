#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
#
# dsh-copree-perch 自测入口：不重启 dsh-web，不写 profile。
#
#   1. 环境自检（node 版本、构建产物、令牌文件）；
#   2. 离线单测（渲染 / 落点 / 投递 / 工具面 / 面板）；
#   3. 联调探针（真实 Copree 后端：工具面、事件帧指针、错误分类、响铃换票）。
#
# 用法：
#   bash scripts/selftest.sh           # 全部
#   bash scripts/selftest.sh --offline # 只跑 1+2
#
# 环境变量（探针用）：COPREE_BASE_URL / COPREE_TOKEN_FILE / COPREE_JWT_FILE / COPREE_GROUP_ID
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

OFFLINE_ONLY=0
[[ "${1:-}" == "--offline" ]] && OFFLINE_ONLY=1

PASS=0
FAIL=0
step() { printf '\n=== %s ===\n' "$1"; }
ok()   { PASS=$((PASS + 1)); printf '  ✔ %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); printf '  ✘ %s\n' "$1"; }

step '1. 环境自检'
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)"
if [[ "$NODE_MAJOR" -ge 22 ]]; then ok "node $(node -v)（需要 >=22，内置 WebSocket）"; else bad "node $(node -v) 太旧，需要 >=22"; fi

if [[ -f lib/index.js && -f lib/internal.js ]]; then
  ok '构建产物存在：lib/index.js + lib/internal.js'
  if node --check lib/index.js 2>/dev/null; then ok 'lib/index.js 语法可解析'; else bad 'lib/index.js 语法错误'; fi
else
  bad '缺少构建产物，先跑 node scripts/build.mjs'
fi

TOKEN_FILE="${COPREE_TOKEN_FILE:-/tmp/test-endpoint.token}"
if [[ -f "$TOKEN_FILE" ]]; then
  TOKEN_PREFIX="$(cut -c1-4 "$TOKEN_FILE")"
  if [[ "$TOKEN_PREFIX" == "cpe_" ]]; then
    ok "外驻令牌就绪（${TOKEN_PREFIX}…）"
  else
    bad "令牌前缀不是 cpe_：${TOKEN_PREFIX}"
  fi
else
  bad "找不到令牌文件 $TOKEN_FILE（联调探针会跳过）"
fi

step '2. 离线单测'
if node --test scripts/unit.mjs >/tmp/copree-perch-unit.log 2>&1; then
  ok "离线单测通过（$(grep -c '^✔' /tmp/copree-perch-unit.log) 项）"
else
  bad '离线单测失败，见 /tmp/copree-perch-unit.log'
  tail -20 /tmp/copree-perch-unit.log
fi

if [[ "$OFFLINE_ONLY" -eq 1 ]]; then
  printf '\n结果：%d 通过，%d 失败\n' "$PASS" "$FAIL"
  [[ "$FAIL" -eq 0 ]]
  exit $?
fi

step '3. 联调探针（真实后端）'
if node scripts/probe.mjs; then
  ok '联调探针全部通过'
else
  bad '联调探针有失败项（见上方输出）'
fi

printf '\n结果：%d 通过，%d 失败\n' "$PASS" "$FAIL"
[[ "$FAIL" -eq 0 ]]
