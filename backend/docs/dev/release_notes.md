# 更新说明（release notes）

**一句话**：CHANGELOG 记录「改了什么」（log，面向维护者），更新说明写「这版能做什么、升级要做什么」（面向管理员）。

两份文件受众不同，所以不合并：CHANGELOG 按条目追加、每条一个事实；更新说明每版一篇、叙述式、可以有取舍与迁移动作。

## 文件约定

```
backend/app/resources/release_notes/<version>.md
```

- `<version>` 与 `backend/app/config.py::app_version` **逐字一致**（不带 `v` 前缀）。发版改版本号时同步改名。
- 只放这里，**不放 `docs/`**：`frontend/nginx.conf` 把整个 `./docs` 挂到了 `/docs/`，`.md` 直接以 markdown 返回，任何能访问站点的人只要知道 URL 就能读。这里是管理员专用内容，只能经接口拿。

## 文件格式

```markdown
---
version: 1.0.0-preview
date: 2026-12-02
channel: preview
title: Copree 1.0.0 预览
---

一句话说清这版是什么。

## 这版能做什么

- 5 条以内，写「你能干什么」，不写「我改了哪个文件」。

## 升级前要知道

- 需要动手的事。没有就整节省略。

## 完整变更

[CHANGELOG](../../../../CHANGELOG.md)
```

- front matter 四个键都必填；`channel` 取 `stable` / `preview`。
- 正文是 markdown，前端按 markdown 渲染（与手册同一套渲染件）。
- 语言：**正文中文**。界面上的按钮、标题走 i18n 三语字典；正文不翻译（自托管用户以中文为主，每版维护三份说明成本不划算）。

## 接口契约

两个都要求管理员（`Depends(require_admin)`）：

```
GET /api/system/release-notes
```

```json
{
  "current": "1.0.0-preview",
  "seen": "1.0.0-preview",
  "pending": { "from": "1.0.0-preview", "to": "1.0.0-preview.1" },
  "entries": [
    { "version": "1.0.0-preview", "date": "2026-12-02", "channel": "preview", "title": "Copree 1.0.0 预览", "body": "## 这版能做什么\n\n- …" }
  ],
  "tree": [
    { "version": "1.0.0-preview", "entry": null, "children": [
      { "version": "1.0.0-preview.1", "entry": { "version": "1.0.0-preview.1", "…": "…" }, "children": [] }
    ]}
  ]
}
```

- `entries` 按版本号从新到旧，与文件列表同源；弹窗判据、已读水位都按它算。
- `tree` 是**同一批说明**按版本层级合并出来的展示结构，由后端算（版本号前缀是唯一依据，
  前端不重算）。每一级都参与合并：主版本、次版本、修订、预发布通道、预发布序号，凡前缀即成父子。
  中间层没有自己的说明文件时是分组节点（`entry` 为 null），只负责收起子节点；整条链上只有
  一个孩子且没有正文的层会被压平（`1.0.0-preview.8` 不会显示成五层空壳）。
  弹窗默认只展开到最新一版所在的路径，其余父级收起；点父级展开/收起，带正文的节点同时切换正文。
- `pending` 为 `null` 表示不该弹窗：首次安装（没有上次运行的版本）、版本没变、或用户已经看过。
- `body` 是去掉 front matter 的正文原文，前端渲染，后端不转 HTML（渲染器只有一套，在 `MarkdownContent`）。

```
POST /api/system/release-notes/seen
{ "version": "1.0.0-preview.1" }
```

把自己的「已读版本」写成这个值（`users.release_notes_seen_version`）。

## 触发规则（只面向管理员）

弹窗条件全部由后端算，前端不做版本比较（`utils/pure/version.py::compare_versions` 是唯一判据）：

| 场景 | 弹不弹 | 原因 |
| --- | --- | --- |
| 从旧版升级上来，该管理员没看过这版 | 弹 | 有 `pending_from` 起点、存在说明，且 `seen != current` |
| 首次安装（`last_boot_version` 为空） | 不弹 | 没有「从哪升上来」 |
| 普通重启（版本没变、且没有待看起点） | 不弹 | `pending_from` 为空 |
| **升级后没看就重启** | **仍弹** | `pending_from` 已落库，重启不覆盖起点 |
| 降级（`current` 不大于 `pending_from`） | 不弹 | 降级不该弹「新版本」 |
| 该版本没有说明文件 | 不弹 | 但管理台「版本与更新」里仍可看历史 |
| 已经看过（`seen == current`） | 不弹 | 看过的最后一版就是当前版本 |

**已读是用户级**：多个管理员各自弹一次，先看的人不影响别人。

## 状态存储

- `system_settings.last_boot_version`：这台实例上次启动时的 `app_version`。
- `system_settings.release_notes_pending_from`：有「还没人看过的新版本」时，记下**升级的起点版本**。
- `users.release_notes_seen_version`：该管理员看过的最后一个版本。

三列都只存一个版本号，不存 JSON。

**为什么需要 `pending_from`（而不是只用 `last_boot_version` 算）**：只看「上次启动版本」会丢弹窗。
从 0.4.16 升到 1.0.0-preview 时 `last_boot_version` 被写成新版本；管理员还没看就又重启一次，
此时「上次」与「当前」相同，pending 永远是空——这版的说明再也弹不出来。所以启动时若发现版本变高
且 `pending_from` 为空，就把**起点**写进去；之后的普通重启不覆盖它，直到有人看过当前版本才清空。

## 发版钩子

两处闸，缺一条就会出现「发了版，但没人知道这版能做什么」：

1. **发版前**：`scripts/release.py check` 要求 `app_version` 必须有对应的说明文件，没有就拒绝发版。这条不能靠人记得。
2. **发布时**：发布仓 `Coprexist/Copree-Releases` 的 `release` job 按 tag 从主仓取这份文件
   （`raw.githubusercontent.com/Coprexist/Copree/<tag>/backend/app/resources/release_notes/<version>.md`），
   去掉 front matter 后作为 Release 正文，同时关掉 GitHub 自动生成的 "What's Changed"。
   于是「应用内升级弹窗」与「GitHub 发布页」是同一份文字。

为什么在构建时按 tag 现取，而不是让主仓把正文塞进 `repository_dispatch` 载荷：触发方式有四种
（tag 推送、`repository_dispatch`、定时轮询、手动），只有一种带得动载荷；而说明文件本身就躺在那个 tag 里，
四种触发都能从同一处取到。取不到时正文回落为一行 CHANGELOG 链接，并在构建日志里打 warning——
**不会悄悄发一个空正文**。
