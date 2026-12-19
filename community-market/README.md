# Copree 社区插件索引

本目录是 Copree 插件商城的**社区层**索引仓。`index.json` 是机器可读的唯一事实来源；README 中的目录表格由脚本生成，不手工维护。

> 拆分后建议使用公开仓库名 `copree-plugins`。本目录包含该仓库的完整内容，可通过 `git subtree split` 或在 Copree 主仓中直接拷贝独立成仓；`.github/workflows/verify.yml` 仅在仓库根目录生效。

## 三层信任

| 层级 | 源码位置 | 门禁 | 界面标识 |
| --- | --- | --- | --- |
| 内置 | Copree 主仓 `backend/plugins/` | 项目维护者审阅，随版本发布 | 内置 |
| 已验证 verified | 本仓 `verified/` 目录 | 项目维护者审阅源码与权限，索引记录 `reviewed_by` / `reviewed_at` | 已验证 |
| 社区 community | 作者自持仓库，索引只记录 `source` + `sha256` | **CI 通过即收录**，无人工审阅 | 社区（CI 校验） |

**源码是否位于项目仓库，决定条目能否标记为 verified。**

**内置插件同样收录在索引中**：内置插件随实例部署、默认可用；索引中仍保留一条 `tier: verified` 记录，使非官方部署（旧版本实例、自建客户端、第三方托管）也能安装 QQ 通道等能力。插件被卸载或删除后也可从商城重新安装，无需等待下一次发版。

**单一真源：索引引用源码位置，不复制源码。** 条目使用 `source_path` 指向项目主仓中的插件目录（如 `Coprexist/Copree@v0.4.16` + `backend/plugins/qq-channel`），本仓不保存源码副本。
副本会与真源产生偏差：主仓修改一行后，本仓的 `verified/` 即为过期代码。
`verified` 的含义是：**源码位于项目自有仓库**（主仓 `backend/plugins/`，或本仓 `verified/`，用于没有主仓路径的场景），并已由项目维护者审阅。
校验器通过 `--repo` 核对 `source_path` 指向存在的插件目录，并核对 manifest 与条目一致。

发布内置插件（可重复执行）：

~~~bash
python3 tools/publish_builtin.py --plugins ../backend/plugins \
    --source Coprexist/Copree@v0.4.16
python3 tools/verify.py --index index.json --readme README.md --render --dist dist --repo ..
~~~

`dist/` 被 `.gitignore` 忽略，属于**发布资产**，不属于仓库内容：打包后将 `dist/*.zip` 上传到对应 tag 的 Release。CI 的 `--online` 模式据此下载并核对 sha256；本地核对使用 `--dist`。

## 目录层级

~~~
index.json                     唯一事实来源：id / 版本 / source(+source_path) / sha256 / 分类 / 层级 / 下架标记
schema.json                    索引条目的 JSON Schema（编辑器提示与 CI 校验使用同一份契约）
README.md                      供人阅读的目录（CATALOG 标记之间由 tools/verify.py 生成）
tools/verify.py                校验器：索引层、制品层与目录生成，CI 与本地共用
verified/<id>/                 仅用于没有主仓路径的 verified 插件；内置插件使用 source_path，不在此处保存副本
.github/workflows/verify.yml   门禁：在 PR 与 main 分支运行校验
~~~

## 收录一个插件（社区层）

1. 作者在自己的仓库发布 Release，资产为 zip 文件：根目录包含 `plugin.json`，或整个插件位于一层目录内。
2. 计算 sha256：`shasum -a 256 your-plugin-1.0.0.zip`
3. 在 `index.json` 的 `packages` 数组中添加一条记录，`source` 形如 `owner/repo@v1.0.0`，`asset` 为资产文件名。
4. 运行 `python3 tools/verify.py --index index.json --render` 更新目录，提交 PR。
5. CI 通过后合入。sha256 不一致、manifest 与索引不一致、包含禁用文件或超出限制时，CI 直接失败。

**必须固定 sha256**：仅写 `owner/repo@v1.0.0` 时，作者可将 tag 移动到其他提交，使 CI 校验失效。客户端只信任索引中的 `sha256`。

## 更新与下架

- 更新：新版本 = 新条目版本号 + 新 sha256；同一 id 只保留当前版本，历史版本位于作者仓库。
- 下架：将条目标记 `yanked: true` 并写入 `yank_reason`；客户端显示「已下架」并拒绝新安装，已安装插件不受影响。
- 严重问题：维护者直接从 `index.json` 删除条目；客户端刷新后该插件从商城消失。

## 申请「已验证」标记

将源码通过 PR 提交到 `verified/<id>/`，在索引条目中将 `tier` 改为 `verified`，并补充 `reviewed_by` / `reviewed_at`。审阅清单见 `verified/README.md`。

## 目录

<!-- CATALOG:BEGIN -->

| 插件 | 类型 | 版本 | 信任层级 | 来源 |
| --- | --- | --- | --- | --- |
| B 站 — 把 AI 接进 B 站：AI 的创建者用手机扫码登录自己的 B 站账号，AI 就能查视频、看动态、订阅 UP 主并把更新推到群里。 | service | 1.0.0 | 已验证 | Coprexist/Copree@v0.4.16 · backend/plugins/bilibili |
| 表情 — 内置表情图（微笑、撇嘴、强…）。AI 可以写 :id: 或 [表情:名字]，站内一律画成这张图；名字是中文情绪词，别的通道发来的同名表情也会落成同一张。 | emojipack | 2.0.0 | 已验证 | Coprexist/Copree@v0.4.16 · backend/plugins/emoji |
| 关键词自动回复 — 行为插件示例：命中关键词时注入回复指令（声明与行为合一，一个 plugin.py 完成）。 | skill | 1.0.0 | 已验证 | Coprexist/Copree@v0.4.16 · backend/plugins/keyword-autoreply |
| QQ 通道 — 把 Copree 的 AI 接入 QQ 群：被 @ 时唤醒，走官方 QQ 机器人 API（WebSocket 收事件 + REST 回消息） | service | 0.1.0 | 已验证 | Coprexist/Copree@v0.4.16 · backend/plugins/qq-channel |
| QQ 通道（NapCat / OneBot v11） — 把 AI 接进 QQ（非官方协议端 NapCat / OneBot v11）。注意：协议端违反 QQ 用户协议，有封号风险，建议只用自己的备用号、自担风险；对外提供服务请用官方 QQ 通道。 | service | 0.1.0 | 已验证 | Coprexist/Copree@v0.4.16 · backend/plugins/qq-napcat |
| 写作工坊 — 提供「写作工坊」技能类型：结构化写作指导（选题、大纲、成稿、润色）。 | skill | 1.0.0 | 已验证 | Coprexist/Copree@v0.4.16 · backend/plugins/skill-writing-studio |
| 极光青碧 — 青碧色系皮肤，清新自然，像极光下的森林。 | skin | 1.0.0 | 已验证 · 已下架 | Coprexist/Copree@v0.4.16 · backend/plugins/skin-aurora |

<!-- CATALOG:END -->
