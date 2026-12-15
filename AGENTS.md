# AGENTS.md

> 给在本仓库工作的一切 AI 编码代理（DSH、Claude Code 等）的项目说明。
> **第一条优先级最高：动手之前先读它。**

## 🥇 用中文思考

**推理与回复一律用中文。** 工具调用前的计划、todo 项、过程解释、结论与总结，全部用中文写。
代码、标识符、命令与既有英文文案沿用仓库原样，不因为这条规则翻译它们。

## ✅ 改完要过的检查

```bash
# 后端：必须在容器里跑（宿主机 python 3.10 缺 3.11 语法）
docker exec -e TEST_DATABASE_URL="postgresql+asyncpg://<用户>:<密码>@postgres:5432/ai_group_chat_test" \
  ai_group_backend python -m pytest tests -q --timeout=90

# 前端：宿主机没有 npx，用本地 bin
cd frontend
./node_modules/.bin/tsc -p tsconfig.json --noEmit   # 已开 noUnusedLocals / noUnusedParameters
node scripts/check-ui.mjs
node scripts/check-voice-bars.mjs
node scripts/check-realtime-voice.mjs
node scripts/check-route-guard.mjs
node scripts/check-upload-progress.mjs
node scripts/check-i18n.mjs && node scripts/check-i18n-keys.mjs && node scripts/check-i18n-parity.mjs && node scripts/check-i18n-hardcoded.mjs
```

前端**生产服务是 nginx 托管 `dist`**（`frontend/nginx.conf`，容器里没有 Node、源码和
`node_modules`）：改完前端要 `docker compose build frontend && docker compose up -d frontend`
才生效。`vite dev`（`yarn dev`）只该在开发机上开——dev server 的 `/@id/__vite-browser-external`
与 `import.meta.glob` 选项注入能在容器里执行任意命令，2026-12-01 被利用落过 webshell。

**配置与密钥**：能在 `app/config.py` 里通过环境变量覆盖的，就别另写一套读取；密钥一律走
`utils/pure/secret_bootstrap.py` 的自举入口（显式环境变量 > `data/.secrets/` > 生成 > 公开默认值拒绝），
不要往代码或 `.env.example` 里放"能用"的默认口令。设计见 `docs/dev/configuration.md`。

测试套件里有少量**既有失败**（人格版本、QQ 通道环境、时间戳契约、世界技能文档等），
先看基线：只对「这次改动引入的失败」负责，顺手修既有的也可以，但别把基线当成自己弄坏的。

另有一条**源码卫生守卫**（`tests/test_python_hygiene.py`），随全量测试自动跑：拦无效转义序列
（例如把反引号写成「反斜杠+反引号」；Python 3.12 起会从 DeprecationWarning 升成 SyntaxWarning，
将来是错误）与 UTF-8 BOM。单跑它只要几秒，写完新文件可以先跑一遍，别等 CI 红了再回来找。

另有一条**文档卫生守卫**（`tests/test_markdown_hygiene.py`），同样随全量测试自动跑：扫两个
「程序会读」的 markdown 根——`app/services/world/api_docs/`（喂给世界 AI 的接口文档）与
`docs/`（AI 经 `services/docs/library` 查的手册），拦三件事：反引号被写成「反斜杠+反引号」
（行内代码变裸文本、围栏代码块不成块，整段排版跟着塌）、代码围栏没配平（少一个闭合会把后面
整篇吞进代码块）、UTF-8 BOM。根目录用各自的解析函数取，挂载位置变了守卫跟着变。

前端另有一条 **i18n 三语对齐闸**（`frontend/scripts/check-i18n-parity.mjs`，随 `npm run i18n:check` 跑）：
另外两条只看「源码里用了哪个 key → 字典里有没有」，看不见「三语字典互相之间对不对得上」——
en 少一个键、ja 少一个 `{count}` 都不会崩、不会报错，只在某一种语言的界面上静默变形。
新增文案时三语一起写。确有不该一致的情况（例如文案本身在示范 `{变量名}` 这种格式），
在脚本的 `EXEMPT` 里登记并写清理由；登记了却不再命中任何问题会报「过期例外」，逼你回来删。

前端有一条 **条数曲线闸**（`frontend/scripts/check-voice-bars.mjs`，`npm run voice:check`）：
语音波形的「时长 → 条数」是一个纯函数（`utils/voiceBars.ts`），库里没有前端测试框架，
所以按既有做法用纯函数 + 断言表钉住。它盯的是四个数：1 秒 16 条、4 秒 25 条、
100 秒还没触顶而 140 秒已经触顶、1~400 秒单调不减。**别把斜率当手调参数**——
触顶点是 `TOUCH_TOP_SECONDS`，斜率由它反推；改斜率最容易改出「16 秒就顶住」的版本。

前端有一条 **实时语音纯逻辑闸**（`frontend/scripts/check-realtime-voice.mjs`，`npm run realtime:check`）：
语音链路的换算与编解码是纯函数（`utils/realtimeVoice.ts`），按断言表钉住四类必然出错的点——
48 kHz 采集降到 16 kHz（不降就是 3 倍速）、PCM16 越界夹紧、Base64 帧往返、脏下行帧返回 null
而不是抛异常。改采样率、帧上限或关闭码文案时先看这道闸。

前端有一条 **路由跳转闸**（`frontend/scripts/check-route-guard.mjs`，`npm run guard:check`）：
布局级的三条跳转判定（未登录去登录、向导没走完去向导、桌面端没配实例去配置页）抽成了纯函数
`utils/routeGuard.ts`，由一张断言表钉住。重点是**路径按段比较、尾斜杠不算差别**：`/setup/`
与 `/setup` 是同一处，`/agents/create/step2` 算向导内部，而 `/agents/create-other` 不算——
用 `startsWith` 会在这两处各错一次，错的表现只是「用户被莫名其妙弹回向导」，很难查。

前端有一条 **上传进度闸**（`frontend/scripts/check-upload-progress.mjs`，`npm run upload:check`）：
附件进度条的百分比换算是纯函数（`utils/uploadProgress.ts`），按断言表钉住三项：整数取整、
越界与非有限值夹在 0–100、`sent` 递增时百分比不下降。改动 `uploadPercent` 或进度条口径前运行这道闸。

前端还有一条 **硬编码文案闸**（`frontend/scripts/check-i18n-hardcoded.mjs`，同样随 `npm run i18n:check` 跑）：
上面三条都以「文案已经走了 `t()`」为前提，看不见「压根没走 i18n 的可见文案」。这条用 TypeScript AST
只审确定的文案位置（JSX 文本、`title` / `placeholder` / `aria-label` 这类属性），`className`、`href`、
`data-*` 这类位置根本不审；`UTF-8` / `worlds/` / `yyyy-MM-dd` 这类语言无关文本按
`scripts/lib/i18n-hardcoded-policy.mjs` 的判据自动放行，不往字典里塞三份一样的文案。
存量记在 `frontend/i18n-hardcoded-baseline.json`，**只允许下降**（`--update` 会拒绝变高的文件）；
确属有意不翻的，在上一行写 `// i18n-exempt: 理由`，理由必填、且该行必须真的命中问题，否则报「过期豁免」。

改动要同步 `CHANGELOG.md`（走 `changelog` 工具，它会校验分节名与结构）。

改了 LLM 相关代码（system 布局、凭证解析、世界对话）时，再用本地小模型真跑一遍——
单元测试里的 client 都是替身，它们证明不了「Qwen 的 Jinja 会不会因为 system 不在开头而 500」：

```bash
docker exec -w /app ai_group_backend python scripts/selfcheck_local_llm.py
```

## 📝 文档约定

- **流程图一律用 Mermaid**（标注为 `mermaid` 的代码块），不要用 ASCII 箭头图或树形图：
  ASCII 图在不同字体、窄屏和移动端会错位，而 Mermaid 由前端 `MermaidBlock` 渲染成 SVG
  （依赖已装，手册页与聊天页都支持）。决策分支、时序、状态机同理。
- 命令块**整段可复制**，需要占位的地方用 `<密码>` 这类尖括号，不要写成 `你的密码`。
