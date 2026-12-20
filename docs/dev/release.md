# 发版（release）

**单一来源**：版本号写在哪、tag 怎么来、发布仓怎么被触发、发完核对什么、红了怎么读。

## 一句话流程

改版本号 → 归档 CHANGELOG → 预检 → 打 tag 推主仓 →（CI 自动）通知发布仓构建三平台 → 核对产物与 latest。

四步都是 `scripts/release.py`（另有 `version` 只打印版本号，给 CI 与脚本取用）：

    python scripts/release.py check              # 只读预检：版本号/tag/CHANGELOG/关键文件
    python scripts/release.py check --tests      # 预检 + 全量后端测试（约 70 秒）

预检里还包含一次品牌资产检查（`scripts/check_brand_assets.py`：图标档位齐不齐、源码安装脚本
与 `branding.json` 是否一致）。产品名与三套图标只认仓库根的 `branding.json`，
改名的完整动作清单见 [品牌（branding）](./branding.md)。

    python scripts/release.py archive            # 把 [未发布] 归档成 ## [vX] - 日期
    python scripts/release.py tag --push         # 打注释 tag 并推主仓
    python scripts/release.py verify                       # 发布后核对产物与 latest
    python scripts/release.py verify --site <Copree 实例地址>   # 可选：同时核对站点更新提示
    python scripts/release.py resume             # dispatch 失败时补发一次发布仓构建
    python scripts/release.py version            # 只打印 app_version（CI 与脚本取用）

预检把所有判据一次列全（`✔ / ✘ / ·`），不用逐条试。**它只读，不动 git**；打 tag 是单独一步。

写 CHANGELOG 不是发版动作，是平时每改一次就写一条：`scripts/changelog.py` 是它的唯一写入入口
（`add` 追加到分节末尾、`check` 校验重复分节/版本倒序/空节/空行、`merge` 合并重复分节、`dedupe`
合并重复版本块）。`release.py archive` 归档前会先跑一次它的 check，结构不合格就不归档——归档进历史
之后更难改。分类与 Keep a Changelog 六类的对照写在 `CHANGELOG.md` 开头。

## 版本号只有一个出处

`backend/app/config.py::app_version`。它同时是：`/health` 返回的版本、更新检查与最新 tag 比较的对象、
发布仓注入安装包版本号的比对基准。

`frontend/package.json` 的 version 不参与运行时，别拿它当"当前版本"；两者不一致时预检会提示。

为什么不能多处各写一份：tag 与代码里的版本号一旦分叉，用户装到的包就是"标称 vA、实际 vB"，
而更新检查会一直说"有新版本"（`docs/dev/update_check.md` 的版本比较只认版本号）。

## 预览期：日常更新不是发版

正式版发布之前，版本号**一直是预览号**：

```
正式发布前：  app_version = "1.0.0-preview"     # 任何人都自称 1.0.0 预览
发布那天：    app_version = "1.0.0"             # 改这一行 → archive → check → tag
```

- **日常更新不动版本号、不打 tag、不归档 CHANGELOG**：改代码 → `git pull` / `docker compose up -d --build`，就完了。发版只发生在真正要出包的那一次。
- 一直挂着 `-preview` 不会卡住升级：预发布按 SemVer 比同号正式版小（`1.0.0-preview < 1.0.0`，见 `utils/pure/version.py`），`update_check` 的 stable 频道只取正式版，所以正式版一发，所有预览实例都会看到更新提示。

### 分支名不带预览号

预览期只有一条长期分支 `preview/<主版本>`（现在是 `preview/1.0.0`），快照由 tag 标记：

| 东西 | 例子 | 管什么 |
| --- | --- | --- |
| 分支 | `preview/1.0.0` | 整条预览线，`preview.1` 到 `preview.N` 都在它上面 |
| tag | `v1.0.0-preview.7` | 一个快照，与打 tag 那一刻的 `app_version` 相等 |
| `app_version` | `1.0.0-preview.7` | 当前代码自称的版本 |

分支名不跟预览号走：预览号每发一次就加一，分支跟着改名的话，每次发版都要开新分支，PR 目标、
克隆地址、CI 里引用分支的地方全部要跟着改。**「是哪一刻的代码」由 tag 回答**，分支只表示主版本线；
预检里的「tag 与 `app_version` 必须相等」也只在 tag 这一层成立。

### 版本号之外的两个指纹

同一个 `-preview` 名下会有几十个快照，版本号分不出"哪一刻"。`GET /api/health` 一并返回：

| 字段 | 含义 | 从哪来 |
|---|---|---|
| `version` | 哪一代 | `config.py::app_version` |
| `build` | 哪一刻的代码 | `BUILD_ID` 环境变量 → git 短哈希（含 `-dirty`）→ 空 |
| `migration` | 库在哪一步 | `alembic_version.version_num` |

三种部署形态下 `build` 的来源：

| 形态 | 来源 |
|---|---|
| source（仓库里有 `.git`） | 自动，每次 `git pull` 都会变 |
| docker（发布仓构建的镜像） | 构建时注入：`ARG BUILD_ID` → 镜像内 `ENV BUILD_ID` |
| source 但跑在容器里（本机 dev） | 容器里没有 `.git`，只能由 `.env` 的 `BUILD_ID` 给，或留空 |

**排查任何用户反馈都要这三项一起要**：只有版本号时，两个相差两天的预览快照长得一模一样（2026-11-25 踩过：对方自称 `0.4.16`，实际是 11-22 的 1.0.0 预览）。

### 一个会让"改版本号无效"的坑

`app_version` 可被 **`APP_VERSION` 环境变量覆盖**。如果 `.env` / compose 里写死了旧值，改 `config.py` 不会生效，现象和"版本号没改"完全一样。改完版本号先确认这一项。

## 推 tag 之后发生了什么

`.github/workflows/release.yml`（主仓）在 `push: tags: v*` 时：

1. 校验 `tag == app_version`，不一致直接失败——绝不发布一个版本号错位的包；
2. `repository_dispatch` 通知 `Coprexist/Copree-Releases`，payload 里带 tag；
3. 发布仓 `build.yml` 按这个 tag checkout 主仓，Windows / macOS / Linux 三平台构建，
   `generate_release_notes` 自动生成说明并发布 Release，`latest` 指向新 tag。

需要仓库 Secret `RELEASE_DISPATCH_TOKEN`（能对发布仓发起 `repository_dispatch` 的 PAT）。缺了会直接红并说明。

### 兜底：发布仓自己轮询，不依赖任何 secret

Secret 只能写不能读：过期或轮换之后**没有任何地方会报错**——主仓 tag 打了，构建请求却
没发出去，只能靠人发现（2026 年就漏过一回）。所以发布仓 `build.yml` 里有个 `detect` job，
每 15 分钟（`schedule`）自己问一句：

**实测（2026-12-02）**：`detect` 的逻辑本身验证过（`v1.0.0-preview.3` 已有 Release → 跳过，
不存在的 tag → 构建），但 GitHub 侧**没有按时调度**——`*/15` 的四个 cron 点全部落空；改成
避开整点的 `7,22,37,52` 之后仍然不触发，`gh run list` 里这个 workflow 从来没有过
`schedule` 事件。所以它只能算「多一层希望」，**发版时不要依赖它**：dispatch 失败就走
`release.py resume`。

下面这段是它本来的设计：

1. `git ls-remote` 取主仓最新的 `v*` tag；
2. `gh release view <tag> --repo Coprexist/Copree-Releases` 看它有没有 Release。注意查的是
   **发布仓自己**——主仓只剩 v0.3.x 那批老 Release，查错仓库不会报错，只会「永远查不到」，
   于是每 15 分钟重建同一个 tag；
3. 已有 Release 就什么都不做（这也是重试机制：上次构建失败，下一轮会再来），没有才把 tag
   交给后面的构建。

四种触发（tag push、`repository_dispatch`、手动 `workflow_dispatch`、定时）都收敛到
`detect.outputs.tag` 这一个值，三个平台的 `Determine tag` 只读它，不再各写一份判断。
定时任务受两条外部限制：只跑**默认分支**上的这份 workflow；公共仓连续 60 天无活动时
GitHub 会自动停掉 `schedule`，需要去 Actions 页重新启用。

版本排序也有个坑：GNU `sort -V` 认为 `1.0.0` 是 `1.0.0-preview.3` 的前缀，短的排前面，
于是预发布永远压着正式版——`1.0.0` 那天轮询仍旧只看见 preview。GNU 版本排序里 `~` 比任何
字符都小（Debian 对预发布就是这么定义的），所以脚本先把 `-` 换成 `~` 再排，排完换回来。

**不再在发布仓手工打同名 tag**：那是同一个动作做两遍，忘一处就是"构建没触发"或"构建了一个不存在的 tag"。

客户端（`Copree-Client`）的 Android 包由它自己的 `android.yml` 在 push `v*` 时出，
**不要本地出包**——每 ABI 十几分钟，CI 已经能出。

## 发布后核对四项

1. Release 里有**三个**平台的产物，且都不是 0 字节；
2. `latest` 指向新 tag（stable 渠道会跳过 draft / prerelease）；
3. 已部署的 Copree 实例 `GET /api/system/update-status` 报告的新版本就是它（服务端缓存 TTL 1 小时，不必立刻刷）。`--site` 只接受 Copree 实例；官网静态站 `coprexist.com` 不提供该接口，返回网页 HTML。
4. README 的下载链接用的是 `/releases/latest`，不是写死版本号。

`verify` 在未指定 `--site` 时覆盖前两项，指定 `--site` 后同时覆盖第三项；第四项靠人看一眼。

## 红了怎么读

| 现象 | 原因 | 处理 |
|---|---|---|
| release.yml 红在"校验 tag 与 app_version 一致" | app_version 没改 / tag 打错 | 删 tag 重打：`git tag -d vX`、`git push origin :vX` |
| 发布仓构建红在 `UnicodeEncodeError` | Windows 控制台是 cp1252，print 中文炸 | 打包脚本已给 stdout/stderr 套 UTF-8；新增 print 别绕过那一层 |
| 产物 0 字节或缺平台 | 某平台打包步骤失败但 Release 仍创建 | 看那个 job 的 failed step，修好后删 Release 重发 |
| `latest` 没换 | Release 还是 draft/prerelease，或发布失败 | 确认已 publish；stable 渠道会跳过 prerelease |
| 打了 tag 但没有构建 | dispatch token 失效（Tag Gate 的 dispatch 步骤报 HTTP 401） | 先用 `python scripts/release.py resume` 完成本次发布；再轮换 secret：`gh secret set RELEASE_DISPATCH_TOKEN -R Coprexist/Copree --body <新 PAT>`，PAT 需对 `Coprexist/Copree-Releases` 有 `contents: write` 权限。不要等兜底轮询（见上文实测） |
| 站点 update-status 返回网页 HTML | `--site` 指向了官网静态站 `coprexist.com` 或其他非 Copree 地址 | 改为已部署的 Copree 实例地址 |
| 站点仍报旧版本 | 服务端 1 小时 TTL 缓存 | 等，或「管理面板 → 通用 → 立即检查」（有 120 秒节流） |

## 不要做的事

- **不要复用版本号**：tag 已存在就停（预检会拒）。
- **不要在发布仓手工打 tag**：触发只从主仓来。
- **删旧 Release、动 `latest` 之前先问人**：那是线上回滚路径。
- **不要在本地出 Android 包**。
