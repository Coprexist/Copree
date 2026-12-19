# 插件商城（总商城 · 插件分区）

> 状态：本地安装包、导出与社区索引直连安装已实现。社区索引仓的目录与 CI 已就位；verified 审阅记录与版本历史属于后续阶段。
> 代码位置：`backend/app/services/plugin/store.py`、`backend/app/routers/plugins.py`、
> `frontend/src/pages/console/capabilities/PluginMarketSection.tsx`、`frontend/src/pages/console/capabilities/StoreConsoleTab.tsx`、
> `community-market/`

## 目录

1. [定位与分级](#1-定位与分级)
2. [三层信任](#2-三层信任)
3. [客户端安装流程与安全边界](#3-客户端安装流程与安全边界)
4. [社区索引仓（community-market/）](#4-社区索引仓-community-market)
    - [4.1 客户端直连](#4-1-客户端直连)
5. [未采用的方案](#5-未采用的方案)
6. [后续阶段（未实现）](#6-后续阶段-未实现)

## 1. 定位与分级

**世界商城**供普通用户查找世界，位于 `/market`（浏览、发布、一键导入）。
**插件商城、已安装、商城源**属于管理功能，位于控制台「管理 → 能力与扩展 → **商城**」，包含三个子页签，实现见 `frontend/src/pages/console/capabilities/StoreConsoleTab.tsx` 与同目录的 `PluginMarketSection.tsx`。

两类受众不同：世界包是内容，普通用户可自行使用；插件向宿主安装可执行代码，必须由管理员操作（后端 `require_admin`，普通用户调用装卸接口返回 403）。

排版约定与设计体系一致：

| 区域 | 形态 | 原因 |
| --- | --- | --- |
| 插件商城 | 卡片网格 | 浏览型：便于同时比较多个插件 |
| 已安装 | 管理型表格（复用能力面板的 `PluginManager`） | 管理型：显示状态、开关与配置 |
| 插件详情 | 右侧抽屉 | 安装前展开 manifest，列表保留在页面中作为上下文 |
| 控制台 | 收起应用侧边栏 + 可折叠导航栏 | 管理项持续增加，优先保证内容宽度，再提供折叠 |

## 2. 三层信任

| 层级 | 源码位置 | 门禁 | 界面标识 |
| --- | --- | --- | --- |
| 内置 | 主仓 `backend/plugins/` | 项目维护者审阅，随版本发布 | 内置（同时进入索引，见下） |
| 已验证 verified | 项目自有仓库中的源码：主仓 `backend/plugins/<id>/`（索引用 `source_path` 指向该目录）或本仓 `verified/<id>/` | 项目维护者审阅源码与权限，索引记录 `reviewed_by` / `reviewed_at` | 已验证 |
| 社区 community | 作者自持仓库，索引只记录 `source` + `sha256` | CI 通过即收录 | 社区（CI 校验） |
| 未收录 | 管理员上传的本地包（一期内容） | 无（管理员自行负责） | 未收录 |

**内置插件同样进入索引**：内置插件随实例部署、默认可用；索引中仍保留一条 `tier: verified` 记录，用 `source_path` 指向主仓的插件目录（如 `backend/plugins/qq-channel`），不复制源码。
非官方部署（旧版本、自建客户端、第三方托管）可据此安装；插件被卸载或删除后也可从商城重新安装。卸载只删除 `data/plugins/<id>`，此后 `is_builtin()` 为假，商城安装不再判为与内置插件冲突。
项目避免把源码复制进索引：副本会与真源产生偏差。

**源码是否位于项目仓库，决定条目能否标记为 verified。**

## 3. 客户端安装流程与安全边界

安装包为 zip 文件，根目录包含 `plugin.json`；插件整体位于一层目录内时自动下钻。

1. 上传：只校验并入库（`data/plugin_packages/`），**不安装**。
2. 审阅：界面展开 manifest：id、版本、作者、类型、载荷文件、解压体积、sha256、文件清单。
3. 安装：`data/plugin_packages` 的 zip → `data/plugins/<id>/` → 同步 DB → 运行时加载。

安全校验集中在 `store.py`，客户端侧为最后一道校验：

- 只写入 `DATA_DIR`；插件 id 与内置插件冲突时一律拒绝安装，用户包不能覆盖内置插件。
- 拒绝绝对路径、`..`、符号链接、隐藏目录（`.git` / `__pycache__`）与可执行后缀（`.exe` / `.sh` / `.dll` 等）。
- 限制单包 20MB、解压后 48MB、条目 500、单文件 2MB。
- 外观类插件（`skin` / `palette` / `effect`）在安装前读取 entry 文件并校验；问题列表非空或文件缺失时拒绝安装。`tool` 类插件缺少合法 `tool_key` 时拒绝安装。
- 社区索引安装：只接受索引中 id 匹配且未下架的条目；按 `source` 与 `asset` 构造 GitHub Release 下载地址；下载内容超过单包上限时立即中断；核对 `sha256`，不一致时拒绝；内置插件 id 拒绝安装；下载或校验失败时不写入安装包仓库。
- 覆盖安装使用临时目录与原子替换；失败时保留原目录，不留下不完整文件。
- 卸载只删除 `DATA_DIR/plugins` 下的目录，并清除该插件的服务期望状态。

接口（前缀 `/plugins`，读接口对登录用户开放，安装、卸载与删除需要管理员权限）：

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | /plugins/store | 安装包清单及每个包的安装状态（含坏包标记） |
| POST | /plugins/store/packages | 上传安装包（只入库） |
| POST | /plugins/store/packages/{file}/install | 安装 / 更新（`upgrade=true`） |
| DELETE | /plugins/store/packages/{file} | 删除安装包（不影响已安装插件） |
| DELETE | /plugins/store/installed/{id} | 卸载插件（内置插件拒绝） |
| GET | /plugins/store/installed/{id}/export | 管理员导出已安装插件为 zip（含内置插件），用于备份、分享或提交社区索引 |
| GET | /plugins/store/community | 社区索引条目、来源与安装状态（登录用户） |
| POST | /plugins/store/community/{id}/install | 管理员从社区索引下载、核对 sha256 并安装或更新 |

## 4. 社区索引仓（community-market/）

仓库以 `index.json` 为唯一事实来源，README 目录由 CI 生成；手写列表会与索引产生偏差。

~~~
index.json      唯一事实来源（id / 版本 / source / sha256 / 分类 / 层级 / 下架标记）
schema.json     条目的 JSON Schema（编辑器提示与 CI 校验使用同一份契约）
tools/verify.py 两层校验：索引格式（离线）+ 制品（下载固定版本的发布物并核对 sha256 与 manifest）
verified/<id>/  经审阅的源码；只有此目录的条目可标记 tier: verified
~~~

条目字段：

| 字段 | 说明 |
| --- | --- |
| id | 插件 id，同时是安装目录名（字母数字开头，含 `.`、`_`、`-`，最长 40 字符） |
| source | `owner/repo@ref`，ref 必须是 tag，不能使用分支 |
| asset | Release 资产文件名（只能是 zip 文件名，不含路径） |
| sha256 | 制品的 sha256。**客户端只校验此值**：仅写 tag 时，作者移动 tag 即可绕过 CI 校验 |
| tier | verified / community |
| yanked / yank_reason | 下架标记：客户端显示已下架并拒绝新安装，已安装插件不受影响 |

CI（`.github/workflows/verify.yml`）：索引格式 → 下载发布物核对 sha256 → 校验 manifest 的 id/version/category 与索引一致 → 生成目录并比较是否过时。全部通过后合入，即社区层的「通过」。

### 4.1 客户端直连

后端读取社区索引的位置按以下顺序确定：

1. 环境变量 `PLUGIN_COMMUNITY_INDEX_URL`，取值为 http(s) URL 或本地文件路径；
2. `backend/community-market/index.json`，容器部署由 `docker-compose.yml` 只读挂载 `./community-market:/app/community-market:ro`；
3. 仓库根 `community-market/index.json`，供源码运行使用。

索引项格式见 `schema.json`：`id`、`name`、`category`（`skin`、`palette`、`effect`、`tool`、`skill`、`emojipack`、`world`、`service`、`other`）、`version`（`x.y.z`）、`source`（`owner/repo@tag`）、`asset`（zip 文件名）、`sha256`（64 位小写十六进制）、`tier`（`verified` 或 `community`）、`yanked`。字段不合规的条目在校验时跳过。

接口与行为：

| 接口 | 行为 |
| --- | --- |
| `GET /plugins/store/community` | 返回 `{configured, source, packages}`；每个条目附带 `builtin`、`installed`、`installed_version`、`updatable`、`can_install`。未配置索引或索引文件不存在时 `configured` 为 `false`；索引读取或解析失败返回 502。 |
| `POST /plugins/store/community/{id}/install` | 管理员。按条目 `source`（`owner/repo@tag`）与 `asset` 构造 `https://github.com/{owner}/{repo}/releases/download/{tag}/{asset}` 下载；超过 20MB 时中断；核对 `sha256`；写入安装包仓库并安装或更新；安装前仍按本地流程校验 manifest 与外观载荷。已下架条目与内置插件 id 返回 400，条目不存在返回 404，下载或校验失败返回 400。 |

管理入口位于「设置 → 个性化 → 工具 → 导入插件」的「社区插件」区：列出索引条目、版本、类别、信任层级与安装状态；已安装且版本一致时显示「已安装」，有更新时显示「更新」，`yanked` 条目显示「已下架」并禁用安装，内置插件显示「内置」。

索引来源与条目由管理员配置；普通用户只能浏览列表。已安装插件与本地安装包一样受两级开关与卸载规则管理。

## 5. 未采用的方案

- **中心注册表服务**（类似 ClawHub）：需要账号体系、发布 CLI、审核员与公开 API，维护成本超出当前需求；商城嵌入实例，索引仓与 GitHub 已满足分发需求。
- **仅提供 awesome 列表**：这种形式只解决「发现」，无法安装、更新或撤回插件。
- **自动抓取 GitHub**：收录量增大后内容质量不可控（awesome 的 13655 个仓库需要人工逐个复核）；只收录作者主动提交且 CI 通过的条目。

## 6. 后续阶段（未实现）

1. verified 审阅流程：审阅记录写入索引，并在界面展示审阅人。
2. 版本历史与降级：当前同一 id 只保留当前版本，历史版本位于作者仓库。
