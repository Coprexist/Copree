# 外观插件开发指南

> 适用范围：`category` 为 `skin`、`palette`、`effect`、`tool` 的插件。`skin` 类插件在界面中称为主题插件。
> 协议实现：`backend/app/utils/pure/appearance.py` 与 `backend/app/utils/pure/theme_css.py`。前端类型与解析函数：`frontend/src/utils/appearance/types.ts`。
> 安装与启停：`backend/app/services/plugin/store.py`、`backend/app/routers/plugins.py`。

## 目录

1. [类别与目录](#一-类别与目录)
2. [主题载荷 style.json](#二-主题载荷-style-json)
    - [2.1 tokens](#2-1-tokens)
    - [2.2 颜色组与颜色引用](#2-2-颜色组与颜色引用)
    - [2.3 roles](#2-3-roles)
    - [2.4 material](#2-4-material)
    - [2.5 typography（气泡排版）](#2-5-typography-气泡排版)
    - [2.6 surfaces（主题表面）](#2-6-surfaces-主题表面)
    - [2.7 shapes（全局形状）](#2-7-shapes-全局形状)
    - [2.8 scrollbar（滚动条）](#2-8-scrollbar滚动条)
    - [2.9 lists（列表）](#2-9-lists列表)
    - [2.10 pages（页面级主题）](#2-10-pages页面级主题)
    - [2.11 art（主题美术图片）](#2-11-art主题美术图片)
    - [2.12 colors（推荐配色）](#2-12-colors推荐配色)
    - [2.13 对比度要求](#2-13-对比度要求)
    - [2.14 最小示例](#2-14-最小示例)
3. [配色载荷 palette.json](#三-配色载荷-palette-json)
4. [特效载荷 effect.json](#四-特效载荷-effect-json)
    - [4.1 events](#4-1-events)
    - [4.2 runtime 与 config_schema](#4-2-runtime-与-config_schema)
    - [4.3 编译与运行时](#4-3-编译与运行时)
    - [4.4 tool 插件](#4-4-tool-插件)
5. [校验、安装与导出](#五-校验-安装与导出)
    - [5.1 校验接口](#5-1-校验接口)
    - [5.2 安装包校验](#5-2-安装包校验)
    - [5.3 视图字段](#5-3-视图字段)
    - [5.4 导出与导入](#5-4-导出与导入)
6. [事件表](#六-事件表)
7. [生效、存储与回退](#七-生效-存储与回退)
    - [7.1 生效与互斥](#7-1-生效与互斥)
    - [7.2 存储键](#7-2-存储键)
    - [7.3 前端应用链](#7-3-前端应用链)
    - [7.4 回退层级](#7-4-回退层级)
8. [内置插件](#八-内置插件)
9. [从编写到安装](#九-从编写到安装)
10. [实现位置](#十-实现位置)
11. [主题 CSS（theme.css）](#十一-主题-css-theme-css)
    - [11.1 文件与作用域](#11-1-文件与作用域)
    - [11.2 校验规则](#11-2-校验规则)
    - [11.3 加载与性能](#11-3-加载与性能)
    - [11.4 示例](#11-4-示例)

## 一、类别与目录

一个外观插件是一个目录，目录名为插件 id。`plugin.json` 声明元信息，载荷文件按类别命名。

| category | 载荷文件 | 用途 | 个人偏好默认 |
| --- | --- | --- | --- |
| `skin` | `style.json` + 可选 `theme.css` | 主题：结构色、角色色、材质、表面、形状、排版、滚动条、列表、页面级覆盖、可选推荐配色与作用域 CSS | 关闭 |
| `palette` | `palette.json` | 配色：颜色组覆盖 | 关闭 |
| `effect` | `effect.json` | 特效：事件动画与运行配置字段 | 关闭 |
| `tool` | 无载荷文件 | 工具入口：manifest 的 `tool_key` 指向内置工具界面 | 开启 |
| `skill` | `skill.json` | 技能声明 | 开启 |
| `emojipack` | `emoji.json` | 表情资源 | 开启 |
| `world` | 预留 | 世界包 | 开启 |
| `service` | `plugin.py` | 服务插件 | 开启 |
| `other` | — | 其他扩展 | 开启 |

界面与文档统一使用「主题」指主题插件；浅色与深色两套取值称为「明暗模式」。协议类别 `skin` 与入口文件名 `style.json` 为兼容已有插件保留，已有插件与安装包不需要改名。

`plugin.json` 字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | string | 否 | 插件 id，小写字母或数字开头，仅含小写字母、数字、点、下划线与连字符，最长 40 字符；缺省取目录名，填写时应与目录名一致 |
| `name` | string | 是 | 显示名称，最长 120 字符 |
| `description` | string | 是 | 一句话说明，最长 2000 字符 |
| `category` | string | 是 | 上表中的类别 |
| `version` | string | 是 | `x.y.z` 形式，例如 `1.0.0` |
| `author` | string | 否 | 作者，最长 80 字符 |
| `icon` | string | 否 | 图标名称（前端映射表渲染为矢量图标，名称见 `frontend/src/components/PluginIcon.tsx`），最长 40 字符；未登记的名称回退为默认图标；主题工坊的图标输入框下拉列出可用名称 |
| `entry` | string | 否 | 载荷文件名；默认 `skin` 为 `style.json`、`palette` 为 `palette.json`、`effect` 为 `effect.json` |
| `css` | string | 否 | 仅 `skin` 类可用：主题 CSS 文件相对路径，以 `.css` 结尾，例如 `theme.css`；安装时校验内容，详见第十一节 |
| `default_enabled` | bool | 否 | 管理员全局开关的初始值，默认 `true` |
| `tool_key` | string | `tool` 必填 | 工具入口标识，取值 `palette-studio` 或 `appearance-studio` |

三个载荷（`style.json`、`palette.json`、`effect.json`）的顶层都接受可选的 `schema_version`，当前只支持整数 `1`；其它值进入问题列表。

生效状态由两级开关决定：`effective = global_enabled AND user_enabled`。管理员可以关闭任意插件；关闭后接口不再下发载荷，已启用的用户回退默认表现。内置插件位于 `backend/plugins/`，用户安装的插件位于 `$DATA_DIR/plugins/`。用户安装包不能覆盖内置插件 id，内置插件不能卸载。

## 二、主题载荷 style.json

主题载荷包含十个可选区块：`tokens`、`roles`、`material`、`colors`、`typography`、`surfaces`、`shapes`、`scrollbar`、`lists`、`pages`。`tokens` 必填，并且必须同时提供 `light` 与 `dark` 两套结构色。

### 2.1 tokens

`tokens.light` 与 `tokens.dark` 各包含 7 个键，值为 `#RRGGBB` 或 `#RGB`（校验后规范为小写 `#rrggbb`）。缺少任一键时校验失败。

| 键 | 用途 | 核心浅色默认 | 核心深色默认 |
| --- | --- | --- | --- |
| `canvas` | 页面底色 | `#F8FAFC` | `#0C0A14` |
| `surface` | 卡片、气泡、面板底色 | `#FFFFFF` | `#151223` |
| `elevated` | 次级底色 | `#F3F3F5` | `#1E1A30` |
| `border` | 边框与分隔线 | `#CBD5E1` | `#2A2540` |
| `text_primary` | 正文文字 | `#111827` | `#EDE9F6` |
| `text_secondary` | 次级文字 | `#4B5563` | `#9CA3AF` |
| `text_muted` | 辅助说明 | `#6B7280` | `#6B7280` |

结构色写入 `--tw-<键>` 变量，值为 `r g b` 三元组。例如 `tokens.light.canvas = "#F6F6F7"` 对应 `--tw-canvas: 246 246 247`。

### 2.2 颜色组与颜色引用

颜色组键与 `frontend/tailwind.config.js` 的色板一致：

| 族 | 可用档位 |
| --- | --- |
| `primary` | 50、100、200、300、400、500、600、700、800、900 |
| `accent` | 50、100、200、300、400、500、600、700 |
| `mint` | 50、100、200、300、400、500、600、700、800、900 |
| `azure` | 50、100、200、300、400、500、600、700 |
| `cyan` | 50、100、200、300、400、500、600、700 |
| `rose` | 50、100、200、300、400、500、600、700、800、900 |
| 气泡 | `bubble`、`bubble_ink`、`bubble_glow` |

颜色引用支持两种写法：

- `$css-key`：`$primary-600` 展开为 `rgb(var(--tw-primary-600))`，`$text-primary` 展开为 `rgb(var(--tw-text-primary))`，`$bubble-ink` 展开为 `rgb(var(--tw-bubble-ink))`。键名使用连字符形式。
- `rgb(var(--tw-primary-600) / 0.35)`：用于需要透明度的材质或动画值。`var()` 只允许引用 `--tw-` 开头的颜色变量。

颜色引用可指向结构色键（7 个）或颜色组键（57 个）。引用不存在的键时校验失败。

### 2.3 roles

`roles.light` 与 `roles.dark` 可选，每个键的值为 `$颜色键` 或 `#RRGGBB`。值必须是完整颜色，不能带透明度。

| 键 | 用途 | 核心默认值 |
| --- | --- | --- |
| `action_bg` / `action_hover` / `action_ink` | 主按钮底色、悬停底色、文字色 | `primary-500` / `primary-600` / `#ffffff` |
| `danger_bg` / `danger_hover` / `danger_ink` | 危险按钮 | `rose-500` / `rose-600` / `#ffffff` |
| `success_bg` / `success_hover` / `success_ink` | 成功按钮 | `mint-400` / `mint-500` / `#ffffff` |
| `accent_bg` / `accent_hover` / `accent_ink` | 强调按钮 | `accent-400` / `accent-500` / `text-primary` |
| `focus_ring` | 全局焦点环颜色 | `primary-400`、50% 透明度 |

主题未提供的角色键沿用核心默认值。角色色用于 `.btn-primary`、`.btn-danger`、`.btn-success`、`.btn-accent` 与焦点环；其余主色控件使用颜色组变量。

### 2.4 material

`material.light` 与 `material.dark` 可选。背景、边框、阴影与阴影档位取受限 CSS 片段；气泡圆角取 0 或 1 到 4 个长度值。字段与用途：

| 键 | 用途 | 核心默认值（浅色） |
| --- | --- | --- |
| `bubble_face_bg` | 对方气泡的 `background` | `linear-gradient(to bottom, rgb(var(--tw-surface)), rgb(var(--tw-surface)) 50%, rgb(var(--tw-elevated)))` |
| `bubble_face_border` | 对方气泡的 `border` | `1px solid rgb(var(--tw-primary-500) / 0.2)` |
| `bubble_face_shadow` | 对方气泡的 `box-shadow` | `inset 0 1px 0 rgb(255 255 255 / 0.9), 0 8px 22px -8px rgb(0 0 0 / 0.32)` |
| `bubble_face_radius` | 对方气泡的 `border-radius` | `var(--r-control) var(--r-dialog) var(--r-dialog) var(--r-dialog)`（左上小圆角） |
| `bubble_self_bg` | 自己气泡的 `background` | `linear-gradient(to bottom right, rgb(var(--tw-primary-500)), rgb(var(--tw-primary-500)) 50%, rgb(var(--tw-bubble-glow)))` |
| `bubble_self_border` | 自己气泡的 `border` | `1px solid rgb(255 255 255 / 0.2)` |
| `bubble_self_shadow` | 自己气泡的 `box-shadow` | `0 4px 18px -8px rgb(var(--tw-primary-500) / 0.45)` |
| `bubble_self_radius` | 自己气泡的 `border-radius` | `var(--r-dialog) var(--r-control) var(--r-dialog) var(--r-dialog)`（右上小圆角） |
| `elev_sm` / `elev_md` / `elev_lg` / `elev_xl` / `elev_2xl` | 阴影档位 `.elev-*` | 与 Tailwind `shadow-sm` 至 `shadow-2xl` 相同 |

深色默认值使用 `primary-400` 边框与半透明白色内高光，完整值见 `frontend/src/utils/appearance/types.ts` 的 `CORE_MATERIAL` 与 `frontend/src/index.css` 的 `.dark` 块。

气泡背景、描边、阴影与圆角分别由 `bubble_face_*` 与 `bubble_self_*` 的四个材质键控制；主题工坊的主题模板与缩略预览包含这些字段。

材质值规则：

- 支持 `$颜色键` 与合法 `var(--tw-*)` 引用，支持颜色、渐变、`none`、阴影列表；边框值可写 `none`。
- 允许字符：字母、数字、空白与 `# % ( ) , . - + / * _ $ `。
- 允许函数：`rgb`、`rgba`、`hsl`、`hsla`、`linear-gradient`、`radial-gradient`、`conic-gradient`、`calc`、`min`、`max`、`clamp`、`translate` 系列、`scale` 系列、`rotate` 系列、`skew` 系列、`matrix`、`matrix3d`、`blur`、`brightness`、`contrast`、`drop-shadow`、`grayscale`、`hue-rotate`、`invert`、`opacity`、`saturate`、`sepia`。
- 禁止 `url(`、`expression`、`javascript:`、`@import`、`!important`、注释、转义序列与白名单之外的 `var()`。
- 单个值最长 400 字符；气泡背景与边框另有 300 与 160 字符上限；圆角每个值最长 64 字符；`material` 总计最长 4000 字符。
- 圆角取 `0` 或 1 到 4 个长度值，顺序与 CSS `border-radius` 相同（左上、右上、右下、左下；1 个值作用于四角，2 个值分别作用于对角）。单位只允许 `px`、`rem`、`em`、`%`，不接受 `var()`、`calc()` 与 `$` 引用；px 上限 999，rem 与 em 上限 62，百分比上限 50。圆角设为 `999px` 可做胶囊形；多行文字会贴近弧形边缘，设置大圆角时需同时检查可读性。
- 背景设为 `none` 或 `transparent` 可去掉气泡底色；阴影设为 `none` 可去掉投影；边框设为 `none` 可去掉描边。
- 主题插件未声明材质时，当前明暗模式使用核心默认材质；切换插件后，未声明的材质键回退核心默认值。

### 2.5 typography（气泡排版）

`typography.light` 与 `typography.dark` 可选，控制气泡正文的文字颜色、字体、字号、字重与行高。字段与取值范围：

| 键 | 类型 | 取值 | 默认值 |
| --- | --- | --- | --- |
| `bubble_face_ink` | string | `$颜色键` 或 `#RRGGBB` | 核心 `text_primary`（`--tw-text-primary`） |
| `bubble_self_ink` | string | `$颜色键` 或 `#RRGGBB` | 颜色组 `bubble_ink`（`--tw-bubble-ink`） |
| `bubble_font_family` | string | `inherit`、`sans`、`serif`、`mono`、`rounded` | `inherit` |
| `bubble_font_size` | number | 11–24 | 14 |
| `bubble_font_weight` | number | 300、400、500、600、700、800 | 400 |
| `bubble_line_height` | number | 1.2–2.2 | 1.625 |

- 文字色字段支持 `$颜色键` 与 `#RRGGBB`。`$` 引用先查主题 `tokens` 的结构色，再查当前颜色组；`$bubble-ink` 因此跟随颜色来源（默认、自定义色或配色插件）。
- 字体字段只接受上表枚举，前端按 `BUBBLE_FONT_FAMILIES` 写入固定字体栈；不接受外部字体 URL、`@font-face` 与任意字体族。`serif` 使用思源宋体、宋体、SimSun、Georgia 与 Times New Roman 的回退栈。
- 字号单位为 px，只影响气泡正文；发送者名字、时间与气泡外的界面文字不随排版变化。
- 气泡内的表格、代码块、链接、彩色文字、引用条与附件按钮按当前生效文字色的明暗切换内置的浅底或深底配色：取对应气泡的 `bubble_face_ink`、`bubble_self_ink`（默认分别为 `$text-primary`、`$bubble-ink`），相对亮度高于 0.5 时使用深底配色，否则使用浅底配色。`bubble_ink` 随颜色来源变化时，自己气泡的内部配色同步切换。
- 修改气泡背景（`bubble_*_bg`）时，应同时设置对应的 `bubble_*_ink`，使正文与气泡内控件的对比度不低于 4.5:1；只改背景不改文字色时，正文仍使用默认文字色。
- 示例：

```json
{
  "typography": {
    "light": {
      "bubble_face_ink": "#111827", "bubble_self_ink": "#FFF9F2",
      "bubble_font_family": "serif", "bubble_font_size": 15,
      "bubble_font_weight": 400, "bubble_line_height": 1.7
    },
    "dark": {
      "bubble_face_ink": "$text-primary", "bubble_self_ink": "$bubble-ink",
      "bubble_font_family": "serif", "bubble_font_size": 15,
      "bubble_line_height": 1.7
    }
  }
}
```

`typography` 按明暗模式独立生效；某模式未声明的字段回退核心默认值。主题不写排版时，气泡正文保持核心默认（14px、400 字重、1.625 行高、继承页面字体）。

### 2.6 surfaces（主题表面）

`surfaces.light` 与 `surfaces.dark` 可选，用于设置侧栏、会话/通讯录列表与表格的颜色。每个键的值为 `$颜色键`、`#RRGGBB` 或 `transparent`；未声明的键使用核心默认值。

| 键 | CSS 变量 | 核心默认值 | 用途 |
| --- | --- | --- | --- |
| `sidebar` | `--tw-sidebar` | `rgb(var(--tw-surface))` | 左侧主导航底色 |
| `chatlist` | `--tw-chatlist` | `rgb(var(--tw-surface))` | 会话列表底色 |
| `contacts` | `--tw-contacts` | `rgb(var(--tw-canvas))` | 通讯录页底色 |
| `list_hover` | `--tw-list-hover` | `rgb(var(--tw-elevated))` | 列表与导航行悬停底色 |
| `list_active` | `--tw-list-active` | `rgb(var(--tw-primary-500) / 0.15)` | 选中行底色 |
| `list_active_border` | `--tw-list-active-border` | `rgb(var(--tw-primary-400))` | 选中行左边线与收起态头像环 |
| `list_active_ink` | `--tw-list-active-ink` | 浅色 `rgb(var(--tw-primary-600))`；深色 `rgb(var(--tw-primary-300))` | 选中行文字色 |
| `table_head` | `--tw-table-head-light` / `--tw-table-head-dark` | 浅色 `rgb(var(--tw-primary-100))`；深色 `rgb(var(--tw-primary-900))` | 表头底色 |
| `table_zebra` | `--tw-table-zebra-light` / `--tw-table-zebra-dark` | 浅色 `rgb(var(--tw-primary-50))`；深色 `rgb(var(--tw-primary-800) / 0.5)` | 斑马纹底色 |
| `table_hover` | `--tw-table-hover-light` / `--tw-table-hover-dark` | 浅色 `rgb(var(--tw-primary-100))`；深色 `rgb(var(--tw-primary-600) / 0.8)` | 表格行悬停高亮层 |
| `table_border` | `--tw-table-border-light` / `--tw-table-border-dark` | `rgb(var(--tw-border))` | 表格外框与行分隔线 |

- 非表格字段只在当前明暗模式下生效，切换明暗模式时按新值重新取值。
- 表格字段同时写入浅色与深色两套变量；浅色气泡与页面表格使用当前明暗模式对应的一套，深色气泡内的表格固定取深色套，避免亮色表头压在深色气泡上。
- 未声明时按主题主色的色阶推导：表头取 `primary_100` / `primary_900`，斑马纹取 `primary_50` / `primary_800`，悬停层取 `primary_100` / `primary_600`。主题推荐配色、自定义配色与配色插件都会改变这组默认值，不需要逐个主题声明。
- 悬停色以背景高亮层叠在行底色上；斑马行与非斑马行都显示悬停色。主题显式声明的 `surfaces.table_hover` 是该高亮层的颜色：透明色不产生高亮，半透明色与斑马纹叠加。

```json
{
  "surfaces": {
    "light": { "table_head": "$primary-100", "table_zebra": "$primary-50", "list_hover": "$elevated" },
    "dark": { "table_head": "$primary-900", "table_zebra": "$primary-800", "list_hover": "$primary-900" }
  }
}
```

### 2.7 shapes（全局形状）

`shapes` 可选，是顶层对象；键值写法与气泡圆角相同（`0` 或 1 到 4 个长度，单位 `px`、`rem`、`em`、`%`，限制见 2.4 节）。

| 键 | CSS 变量 | 核心默认值 | 作用范围 |
| --- | --- | --- | --- |
| `control_radius` | `--r-control` | `var(--r-sm)`（8px） | `rounded-control`：列表项、卡片内的控件、输入区域 |
| `card_radius` | `--r-card` | `var(--r-lg)`（16px） | `rounded-card`：卡片、面板与导航项 |
| `dialog_radius` | `--r-dialog` | `var(--r-lg)`（16px） | `rounded-dialog`：弹窗、抽屉与气泡默认圆角 |

`shapes` 不改按钮与单行输入的胶囊形态（`calc(高度 / 2)`）；需要改按钮圆角时通过主题 CSS 覆盖 `.btn`。

```json
{ "shapes": { "control_radius": "4px", "card_radius": "10px", "dialog_radius": "12px" } }
```

### 2.8 scrollbar（滚动条）

`scrollbar.light` 与 `scrollbar.dark` 可选，用于设置滚动条滑块、悬停滑块、轨道、宽度与滑块圆角。未声明的键使用 `index.css` 的核心默认值。

| 键 | 取值 | 说明 |
| --- | --- | --- |
| `thumb` | `#RRGGBB` | 滑块颜色；以 RGB 三元组写入 `--tw-scrollbar-thumb` |
| `thumb_hover` | `#RRGGBB` | 悬停滑块颜色；未声明时沿用 `thumb` |
| `track` | `$颜色键`、`#RRGGBB` 或 `transparent` | 轨道底色；写入 `--tw-scrollbar-track` |
| `width` | 数字加 `px` 或 `0` | 滚动条宽度，范围 2px 到 16px；写入 `--scrollbar-w` |
| `thumb_radius` | 数字加 `px` 或 `0` | 滑块圆角，范围 0px 到 16px；写入 `--tw-scrollbar-radius`；未声明时取宽度的一半（半圆） |

- `thumb` 与 `thumb_hover` 只接受 `#RRGGBB`；`track` 引用 `$` 颜色键时展开为 `rgb(var(--tw-*))`，随配色插件变化。
- Chromium 与 Safari 通过 `::-webkit-scrollbar` 使用上述变量；Firefox 通过 `scrollbar-color` 使用滑块色与轨道色。
- `.no-scrollbar`、`.chat-scroll` 与底部导航的滚动条隐藏规则不受 `scrollbar` 字段影响。主题 CSS 改写滚动条伪元素时不得覆盖这三条隐藏规则。

```json
{
  "scrollbar": {
    "light": { "thumb": "#C9B79C", "thumb_hover": "#A89478", "track": "#EFE7D8", "width": "7px", "thumb_radius": "4px" },
    "dark": { "thumb": "#6B5A45", "thumb_hover": "#8A7660", "track": "transparent", "width": "7px", "thumb_radius": "4px" }
  }
}
```

### 2.9 lists（列表）

`lists.light` 与 `lists.dark` 可选，用于设置列表行的内边距、分隔线与选中指示条宽度。列表颜色继续由 `surfaces` 的 `list_hover`、`list_active`、`list_active_border` 与 `list_active_ink` 控制。

| 键 | 取值 | 说明 |
| --- | --- | --- |
| `row_padding_x` | 数字加 `px` 或 `0` | 列表行左右内边距，范围 0px 到 32px；写入 `--tw-list-row-px`；默认 12px |
| `row_padding_y` | 数字加 `px` 或 `0` | 列表行上下内边距，范围 0px 到 32px；写入 `--tw-list-row-py`；默认 8px |
| `divider` | `$颜色键`、`#RRGGBB` 或 `transparent` | 列表分隔线颜色，线宽 1px；`transparent` 隐藏分隔线；写入 `--tw-list-divider`；默认 `rgb(var(--tw-border) / 0.5)` |
| `active_bar_width` | 数字加 `px` 或 `0` | 会话列表选中行左侧指示条宽度，范围 0px 到 8px；写入 `--tw-list-active-bar-w`；默认 2px |

- 列表语义类：`.list-row` 使用 `--tw-list-row-px` 与 `--tw-list-row-py`；`.list-active-bar` 使用 `--tw-list-active-bar-w`，选中行同时带 `.is-active` 时左侧指示条取 `--tw-list-active-border`；`.list-divide` 在相邻子项之间画 1px 分隔线；`.list-divider-b` 用于紧凑列表行的底部分隔线。会话列表、通讯录行与搜索浮层行使用 `.list-row`；会话列表选中行使用 `.list-active-bar`；通讯录与搜索浮层使用 `.list-divide`；`ListPanel` 表格行使用 `.list-divider-b`。
- 侧栏主导航项保持自身内边距，不受 `lists` 字段影响。

```json
{
  "lists": {
    "light": { "row_padding_x": "16px", "row_padding_y": "10px", "divider": "#E4D9C6", "active_bar_width": "3px" },
    "dark": { "row_padding_x": "16px", "row_padding_y": "10px", "divider": "#453A2F", "active_bar_width": "3px" }
  }
}
```

### 2.10 pages（页面级主题）

`pages` 可选，按页面标识覆盖结构色与表面色。页面标识与前端 `utils/appearance/pages.ts` 的 `PAGE_IDS` 一致；`Layout` 把当前页面标识写入 `[data-page]`，并把该页变量写入同一节点。

| 页面标识 | 路径 |
| --- | --- |
| `chat` | `/chat`、`/chat/gm/:id`、`/chat/dm/:id`、`/dm/:id` |
| `contacts` | `/list`、`/friends` |
| `agents` | `/agents`、`/agents/create`、`/agents/:id` |
| `me` | `/me`、`/me/usage`、`/me/storage` |
| `settings` | `/settings` |
| `worlds` | `/worlds`、`/worlds/:id` |
| `world-design` | `/worlds/:id/design` |
| `market` | `/market`、`/market/publish` |
| `study` | `/study` |
| `manual` | `/manual`、`/manual/admin` |
| `admin` | `/admin`、`/dsh` |
| `setup` | `/setup`、`/instance-setup`、`/local-models` |
| `world-view` | `/world-view/:id` |

每个页面是 `{ "light": {...}, "dark": {...} }`，字段分为两组：

| 组 | 键 | 取值 | 写入 |
| --- | --- | --- | --- |
| 结构色 | `canvas`、`surface`、`elevated`、`border`、`text_primary`、`text_secondary`、`text_muted` | `#RRGGBB` | `--tw-*`，RGB 三元组 |
| 表面色 | `sidebar`、`chatlist`、`contacts`、`list_hover`、`list_active`、`list_active_border`、`list_active_ink` | `$颜色键`、`#RRGGBB` 或 `transparent` | `--tw-*`，完整颜色 |

- 页面变量写入 `Layout` 根节点，覆盖范围包含侧栏与主内容区。页面字段互相独立：覆盖 `surface` 不会自动改写 `sidebar`、`chatlist` 或 `list_*`，需要同时声明对应字段。
- 页面级主题只在该页面生效。切换页面时 `Layout` 重新计算变量，不修改 `:root` 上的全局变量。
- 表格表面不参与页面级覆盖；页面内表格沿用 `surfaces` 的 `table_*` 字段。
- 主题 CSS 可用 `[data-page="页面标识"]` 选择器命中同一节点，写法见第十一节。

```json
{
  "pages": {
    "chat": {
      "light": { "canvas": "#F1EADD", "surface": "#FFFDF8", "sidebar": "#EEE5D5", "chatlist": "#F7F1E6" },
      "dark": { "canvas": "#14110E", "surface": "#1F1914", "sidebar": "#18130F", "chatlist": "#1A1511" }
    },
    "contacts": {
      "light": { "contacts": "#EDF1F4" },
      "dark": { "contacts": "#0B1219" }
    }
  }
}
```

### 2.11 art（主题美术图片）

`art` 可选，按 `light` 与 `dark` 两个模式声明主题携带的图片资源。每个模式是一个对象：键名为小写字母开头的 `[a-z][a-z0-9_-]{0,31}`，值为包内 `assets/` 下的相对路径。前端把当前模式的每个键写成 `--theme-art-<键名>` 变量，值为该图片的地址；主题 CSS 不允许写 `url()`，美术图片只能通过这组变量引用。

```json
{
  "art": {
    "light": {
      "far": "assets/light-far.webp",
      "water": "assets/light-water.webp"
    },
    "dark": {
      "far": "assets/dark-far.webp",
      "water": "assets/dark-water.webp"
    }
  }
}
```

| 项目 | 规则 |
| --- | --- |
| 键名 | 小写字母开头，仅含小写字母、数字、下划线与连字符，最长 32 字符；每个模式最多 24 个键 |
| 路径 | 必须以 `assets/` 开头，逐段匹配 `[A-Za-z0-9][A-Za-z0-9._-]*`；不允许 `..`、隐藏段、绝对路径与查询串；最长 160 字符 |
| 格式 | 只接受 `.webp`、`.png`、`.jpg` 与 `.jpeg`；不开放 SVG |
| 单张大小 | 不超过 2MB |
| 总量 | 同一主题包内去重后的图片总大小不超过 16MB |
| 文件存在性 | 安装前与目录读取时检查声明的图片存在且大小合规；缺失或超限时问题写入主题载荷的 `errors`，前端不应用该主题 |
| 版本 | 接口返回的 `style.art` 为每个资源附带 `path`、`bytes` 与内容哈希 `hash`；前端把哈希写入资源地址的 `v` 参数，服务端按内容哈希做长缓存 |

同一个图片路径可以被多个键或两种模式共用；此时文件只读取一次，资源体积按去重后的路径累计。主题工坊的图片列表把这些文件打包到 `<id>/assets/<文件名>`，并校验 `art` 声明的每个资源都已添加。

### 2.12 colors（推荐配色）

`colors.light` 与 `colors.dark` 可选，键为颜色组键，值为 `#RRGGBB`。推荐配色作为颜色来源的底层：无论 `color_mode` 为默认、自定义还是插件，主题的 `colors` 先作为底，自定义色或配色插件在其上覆盖。未在 `colors` 中给出的色组回退核心默认值。

### 2.13 对比度要求

内置主题满足以下阈值，第三方主题建议按同一口径自检：

| 对象 | 阈值 |
| --- | --- |
| 正文、次级文字、辅助文字对 `surface` 与 `canvas` | ≥ 4.5:1；高对比主题 ≥ 7:1 |
| 高对比主题的文字对 `elevated` | ≥ 7:1 |
| 按钮与气泡文字（`*_ink`）对对应底色及悬停底色 | ≥ 4.5:1 |
| 气泡正文字色（`bubble_face_ink`、`bubble_self_ink`）对对应气泡背景 | ≥ 4.5:1；高对比主题 ≥ 7:1 |
| 焦点环对 `surface` | ≥ 3:1 |
| 高对比主题的 `border` 对 `surface` 与 `canvas` | ≥ 3:1 |

`surfaces` 中的列表选中文字、表头文字与斑马纹文字沿用结构色或颜色组；修改这些表面颜色时需要自行核对文字对比度，校验器不对 `surfaces` 做自动对比度判定。页面级 `pages` 与 `scrollbar`、`lists` 字段同样由主题作者核对对比度。

核心默认 `primary-500` 在浅色主题下配白字的对比度为 4.23:1。高对比主题应通过 `roles` 与推荐 `colors` 同时覆盖按钮类与主色组，使默认配色下的主色控件达到 4.5:1。

### 2.14 最小示例

```json
{
  "tokens": {
    "light": {
      "canvas": "#F6F6F7", "surface": "#FFFFFF", "elevated": "#F1F1F2",
      "border": "#D4D4D8", "text_primary": "#111827",
      "text_secondary": "#4B5563", "text_muted": "#5F6672"
    },
    "dark": {
      "canvas": "#0E0E10", "surface": "#18181B", "elevated": "#232327",
      "border": "#34343A", "text_primary": "#F4F4F5",
      "text_secondary": "#A1A1AA", "text_muted": "#8B8B94"
    }
  },
  "roles": {
    "light": { "action_bg": "$primary-600", "action_hover": "$primary-700", "action_ink": "#FFFFFF" }
  },
  "material": {
    "light": {
      "bubble_face_bg": "$surface",
      "bubble_face_border": "1px solid $border",
      "bubble_face_shadow": "none",
      "bubble_self_bg": "$primary-600",
      "bubble_self_border": "1px solid transparent",
      "bubble_self_shadow": "none",
      "elev_sm": "none"
    }
  }
}
```

## 三、配色载荷 palette.json

`palette.json` 只包含 `light` 与 `dark` 两份颜色组，键取自 2.2 节的 57 个颜色键，值为 `#RRGGBB`。

```json
{
  "light": { "primary_500": "#9A4E30", "primary_600": "#9A4E30", "bubble": "#9A4E30", "bubble_ink": "#FFFFFF" },
  "dark":  { "primary_500": "#C0805B", "primary_600": "#A8643F", "bubble": "#8A4F31", "bubble_ink": "#FFFFFF" }
}
```

规则：

- 至少提供一份颜色组；两份都为空时校验失败。
- 未知顶层字段与未知颜色组进入问题列表。
- 未在配色中给出的键沿用主题推荐配色或核心默认值。
- 配色包的浅色与深色分别应用于对应主题；自定义色（`ui_prefs.theme_colors`）不区分主题，对两种主题使用同一组值。

## 四、特效载荷 effect.json

### 4.1 events

`events` 的键限 7 个事件名（见第六节），每个事件包含三项：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `keyframes` | string | 单个 `@keyframes` 块，例如 `@keyframes my-in { from { opacity: 0; } to { opacity: 1; } }` |
| `animation` | string | 固定顺序 `name duration timing [fill]`，例如 `my-in 280ms cubic-bezier(0.22, 1, 0.36, 1) both` |
| `duration_ms` | number | 可选；填写时必须与 `animation` 中的时长一致（允许 0.5 毫秒误差） |

`keyframes` 规则：

- 只允许一个 `@keyframes` 块；花括号内只允许帧选择器与属性声明。
- 帧选择器取 `from`、`to` 或 `0%` 至 `100%` 的百分比；至少两帧。
- 属性白名单：`transform`、`opacity`、`filter`、`box-shadow`、`text-shadow`、`outline`、`outline-color`、`outline-offset`、`background-color`、`color`、`border-color`、`border-radius`、`background`、`letter-spacing`、`scale`、`translate`、`rotate`。
- 值允许数字、长度、颜色、`$css-key` 与 `rgb(var(--tw-*) / alpha)`；函数白名单与 2.4 节相同；禁止 `url(`、`expression`、`!important`、注释、转义与白名单外的 `var()`。
- 单条声明值最长 160 字符；每个事件最多 40 条声明、`keyframes` 最长 4000 字符、`animation` 最长 200 字符；全部事件 `keyframes` 合计最长 16000 字符。

`animation` 规则：

- 时长范围 200 至 800 毫秒（`ms` 或 `s`）。
- 缓动取 `linear`、`ease`、`ease-in`、`ease-out`、`ease-in-out`、`step-start`、`step-end`、`cubic-bezier(...)` 或 `steps(...)`。
- 只允许播放一次：禁止 `infinite`、`alternate`、`reverse`、`paused`。填充模式可取 `both`、`forwards`、`none` 或省略。
- 动画名必须与 `keyframes` 中声明的名称一致。

### 4.2 runtime 与 config_schema

`runtime` 取值：

| 值 | 含义 |
| --- | --- |
| 省略或空字符串 | 纯事件动画包 |
| `css-filters` | CSS 滤镜类特效，由 `config_schema` 声明参数 |

`config_schema` 是字段名到字段定义的映射，最多 20 个字段，字段名匹配 `^[a-z][a-z0-9_-]{0,31}$`。字段类型有两种：

```json
{
  "scope": {
    "type": "select",
    "title": { "zh": "应用范围", "en": "Scope", "ja": "適用範囲" },
    "default": "ui",
    "options": [
      { "value": "ui", "label": { "zh": "界面元素", "en": "Interface elements", "ja": "画面要素" } },
      { "value": "all", "label": { "zh": "全部内容", "en": "Everything", "ja": "すべて" } }
    ]
  },
  "blur": { "type": "filter", "title": { "zh": "模糊", "en": "Blur", "ja": "ぼかし" } }
}
```

- `title` 与选项的 `label` 接受字符串或多语言对象；对象必须同时包含 `zh`、`en`、`ja` 三个非空字符串，每个最长 60 字符。
- `select` 字段：`options` 1 至 12 项，每项包含 `value`（1 至 40 字符）与 `label`；`default` 必须是已声明的 `value` 或省略（取第一项）。
- `filter` 字段：字段名必须是内置滤镜 id 之一，范围、步长、默认值与单位由内置滤镜表决定，本字段只接受 `type`、`title` 与可选 `default`。内置滤镜表：

| 滤镜 id | 中文名称 | 范围 | 步长 | 默认值 | 单位 |
| --- | --- | --- | --- | --- | --- |
| `blur` | 模糊 | 0–20 | 0.5 | 0 | px |
| `brightness` | 亮度 | 0–300 | 1 | 100 | % |
| `contrast` | 对比度 | 0–300 | 1 | 100 | % |
| `drop-shadow` | 投影 | 0–30 | 1 | 0 | px |
| `grayscale` | 灰度 | 0–100 | 1 | 0 | % |
| `hue-rotate` | 色相旋转 | 0–360 | 1 | 0 | deg |
| `invert` | 反色 | 0–100 | 1 | 0 | % |
| `opacity` | 透明度 | 0–100 | 1 | 100 | % |
| `saturate` | 饱和度 | 0–500 | 1 | 100 | % |
| `sepia` | 棕褐色 | 0–100 | 1 | 0 | % |

- `config_schema` 为空的滤镜插件没有可调参数。`events` 与 `config_schema` 不能同时为空。
- 插件参数保存在 `ui_prefs.effect_params[pluginId]`：`select` 字段保存字符串；`filter` 字段保存 `{ "enabled": true|false, "value": number }`。前端按字段范围夹紧数值，越界值回退默认。

多个 `css-filters` 插件同时生效时，前端按插件 id 升序取第一个应用。

### 4.3 编译与运行时

前端把每个事件编译为一条独立 CSS：

```css
@media (prefers-reduced-motion: no-preference) {
  @keyframes fx-<插件 id>-<事件名>-<原动画名> { ... }
  [data-fx-active="<插件 id>|<事件名>"] { animation: fx-<插件 id>-<事件名>-<原动画名> <时长> <缓动> <填充>; }
}
```

运行时行为：

| 场景 | 行为 |
| --- | --- |
| 历史消息加载 | 不派发表现事件，不播放动画 |
| 同一消息的同一事件 | 只播放一次；重复派发被去重 |
| 同一消息行同时有多个入场事件 | 只保留优先级最高的一个：`message:send` > `message:mention` > `message:appear` > `message:reply` > 其他 |
| 同时播放数量 | 最多 4 个；达到上限时跳过新特效 |
| 页面不可见或目标不在视口内 | 跳过，不记为已播放 |
| 系统开启减少动效 | 不播放任何事件动画与核心入场动画 |
| 动画结束 | 监听 `animationend`，并在时长加 150 毫秒后兜底移除 `data-fx-active` |
| 插件停用、被管理员关闭或卸载 | 绑定保留，生效来源回退默认表现；重新启用后恢复原绑定 |
| 找不到目标消息行或目标行未渲染 | 跳过；该事件不记为已播放 |

核心默认动画只作用于 `message:appear`：根元素 `data-effect-appear="default"` 时 `.msg-enter` 播放 `fadeIn`；绑定到插件时根属性为 `plugin`，核心动画关闭；绑定关闭时为 `off`。

### 4.4 tool 插件

`tool` 插件没有载荷文件，`plugin.json` 声明 `tool_key`。当前可用值：

| tool_key | 界面 | 说明 |
| --- | --- | --- |
| `palette-studio` | 调色台 | 编辑 9 个关键颜色并保存为个人预设 |
| `appearance-studio` | 主题工坊 | 编辑主题、配色与特效载荷，校验后导出 zip |

未知 `tool_key` 不展示入口。管理员全局关闭工具插件后，设置页隐藏对应入口。

## 五、校验、安装与导出

### 5.1 校验接口

`POST /plugins/appearance/validate`（需要登录）：

请求：

```json
{
  "category": "skin",
  "payload": { "tokens": { "light": {}, "dark": {} } },
  "css": "& .top-bar { box-shadow: none; }"
}
```

响应：`{ "ok": bool, "errors": string[], "css": string, "css_errors": string[], ...解析后的载荷字段 }`。`category` 只接受 `skin`、`palette`、`effect`。`css` 可选；只有 `skin` 类接受非空 `css`，校验后返回作用域化的 `css` 与 `css_errors`，`ok` 同时取决于载荷问题与 CSS 问题。问题列表中的文本为中文，包含字段路径与原因，例如 `tokens.light 缺少 surface`、`events.message:appear.animation 的时长必须在 200 到 800 毫秒之间`、`theme.css 第 1 行：不支持 @import 规则（只允许 @media、@supports 与 @keyframes）`。

### 5.2 安装包校验

安装包为 zip；`plugin.json` 位于包根目录，或整个插件位于一个顶层目录内。外观类插件在安装前读取 entry 文件并校验：

- entry 字段缺失或文件不存在：拒绝安装，错误信息包含缺失文件名。
- entry 不是合法 JSON：拒绝安装。
- 解析问题列表非空：拒绝安装，错误信息列出前 3 条问题。
- `plugin.json` 声明 `css` 时：文件必须位于包内、路径合法、以 `.css` 结尾且不超过 64KB；主题 CSS 校验失败时拒绝安装，错误信息列出前 3 条问题。
- `skin` 的 `style.json` 声明 `art` 时：每个声明的图片必须在包内存在，单张不超过 2MB，去重后的图片总大小不超过 16MB；否则拒绝安装。
- 非 `skin` 类插件声明 `css`：拒绝安装。
- `tool` 类插件缺少合法 `tool_key`：拒绝安装。

安装包体积上限 20MB，解压后总量上限 48MB，单文件上限 2MB，条目数上限 500；压缩比大于 200:1 时还会触发压缩炸弹拦截（解压总量小于 4MB 的小包除外）。

上传接口校验完整包结构并返回 manifest 预览；安装接口再次校验并写入磁盘，写入失败时不留下部分文件。

### 5.3 视图字段

`GET /plugins` 为每个插件返回：

| 字段 | 说明 |
| --- | --- |
| `global_enabled` / `user_enabled` / `effective` | 两级开关与生效状态 |
| `style` | `skin` 且管理员开放时的解析结果，结构为 `{ tokens, roles, material, colors, typography, surfaces, shapes, scrollbar, lists, pages, art, errors }`；`art` 为 `{ light, dark }`，每项资源为 `{ path, bytes, hash }`；否则为 `null` |
| `theme_css_hash` | `skin` 且管理员开放时的主题 CSS 内容哈希；未提供 `css` 或校验失败时为空字符串 |
| `palette` | `palette` 且管理员开放时的解析结果，结构为 `{ light, dark, errors }`；否则为 `null` |
| `effect` | `effect` 且管理员开放时的解析结果，结构为 `{ events, runtime, config_schema, errors }`；否则为 `null` |
| `tool_key` | `tool` 类的工具标识；未知或非 `tool` 类为空字符串 |

载荷的 `errors` 非空时，前端不应用该载荷：主题卡片、配色列表与事件下拉都不展示该插件。

`GET /plugins` 支持 `category` 查询参数，多个类别用逗号分隔，例如 `skin,palette,effect,tool`。外观选择器使用该参数，只读取外观与工具类别；表情包入口使用 `category=emojipack`。列表接口只读数据库与磁盘元数据，不写库、不调用插件代码、不访问外部网络。

服务插件的运行态与实例配置不随列表返回。管理员通过 `GET /plugins/service-status` 读取配置与运行态快照，通过 `POST /plugins/service-status/refresh` 请求后台采集；快照机制见 [插件协议 v3](./plugin-protocol-v3.md) 第 15 节。

### 5.4 导出与导入

- `GET /plugins/store/installed/{plugin_id}/export`（管理员）：把已安装插件（含内置插件）打包为 zip，响应文件名取 `Content-Disposition`。导出排除隐藏文件、`__pycache__` 与可执行后缀。
- 管理员在「设置 → 个性化 → 工具 → 导入插件」上传 zip，查看 manifest 后安装或更新。更新使用 `/plugins/store/packages/{file}/install?upgrade=true`。
- 同一区域列出社区索引条目：管理员可按索引下载并安装或更新，后端核对 `sha256`；`yanked` 条目与内置插件 id 不可安装。索引配置与接口见 [插件市场](./plugin-market.md) 第 4.1 节。
- `GET /plugins/{plugin_id}/art/{file_path}` 下发主题美术图片：无需鉴权，白名单为 `style.json` 的 `art` 声明且文件必须位于包内 `assets/` 目录；请求带 `v` 参数时返回 `Cache-Control: public, max-age=31536000, immutable`，不带时返回 `no-cache`。未声明的路径、缺失文件与非 `skin` 插件返回 404。
- 主题工坊导出 zip 的目录结构为 `<id>/plugin.json`、`<id>/<entry>`，填写主题 CSS 时另含 `<id>/theme.css` 且 `plugin.json` 写入 `"css": "theme.css"`，添加美术图片时另含 `<id>/assets/<文件名>`；工坊在导出前调用校验接口并检查 `art` 声明的图片都已添加，校验失败时不生成文件。

## 六、事件表

| 事件名 | 触发时机 | 目标元素 | 载荷 | 去重键 | 优先级 |
| --- | --- | --- | --- | --- | --- |
| `message:appear` | 非本人消息首次进入当前会话（WS 推送新消息） | 新消息行 `[data-message-id]` | `messageId`、`replyTo` | `message:appear:<messageId>` | 3 |
| `message:send` | 本人消息首次进入当前会话 | 消息行 | `messageId` | `message:send:<messageId>` | 5 |
| `message:mention` | 新消息正文含 `<@!当前用户 id>` | 消息行 | `messageId` | `message:mention:<messageId>` | 4 |
| `message:reply` | 新消息的 `reply` 或 `reply_to` 指向原消息 | 原消息行 | `messageId`（新消息）、`targetMessageId`（原消息） | `message:reply:<messageId>` | 2 |
| `message:revoke` | 收到撤回广播，或本人撤回成功 | 被撤回消息行 | `messageId` | `message:revoke:<messageId>` | 1 |
| `unread:locate` | 用户触发未读定位并滚动到目标消息后 | 目标消息行 | `messageId` | `unread:locate:<messageId>` | 1 |
| `typing` | 会话出现输入、思考或说话状态（由无到有） | 输入区活动条 `[data-effect-typing]` | `phase`、`scope` | 不参与消息去重；同一目标 1200 毫秒内至多播放一次 | 1 |

补充规则：

- 首屏自动定位到未读线不触发 `unread:locate`；该事件只在用户点击未读提示或执行跳转时触发。
- 同一新消息可能同时触发 `message:appear`（或 `message:send`）、`message:mention` 与 `message:reply`。前两者作用于新消息行，按优先级只保留一个；`message:reply` 作用于原消息行，与新消息行的动画并行。
- 表现事件在消息提交渲染后派发（约 30 毫秒延迟），以保证目标元素已挂载。

## 七、生效、存储与回退

### 7.1 生效与互斥

```
effective = plugins.enabled AND user_plugin_prefs.enabled
```

- `skin` 与 `palette` 同类互斥：启用一个插件时，后端把同类别其他插件的用户偏好设为 `false`，包括没有偏好记录的其他插件。
- `effect` 插件不互斥；每个事件由 `ui_prefs.appearance.effects` 决定唯一来源，取值为 `off` 或插件 id，缺省表示默认。
- 无个人偏好记录时，`skin`、`palette`、`effect` 的 `user_enabled` 为 `false`；其他类别为 `true`。
- 事件解析顺序：绑定为 `off` 时关闭；绑定为插件 id 且该插件生效、声明了该事件时使用该插件；其他情况回退默认。绑定的插件停用或卸载后保留原绑定值，解析结果回退默认。

### 7.2 存储键

| 位置 | 键 | 内容 |
| --- | --- | --- |
| `ui_prefs` | `appearance` | `{ density: "cozy"|"compact", color_mode: "default"|"custom"|"plugin", effects: { 事件: "off"|插件 id } }` |
| `ui_prefs` | `theme_colors` | 自定义颜色组，键为颜色组键，值为 hex；不区分主题 |
| `ui_prefs` | `theme_presets` | 个人配色预设，`{ 预设名: { 颜色键: hex } }` |
| `ui_prefs` | `effect_params` | 特效插件参数，`{ 插件 id: { 字段: 值 } }` |
| `ui_prefs` | `chat_style` | 旧版密度字段；保存 `appearance` 时同步写入 `density`，作为回退兼容 |
| `ui_prefs` | `magic_vision` | 旧版魔视界设置；首次同步时迁移到 `effect_params["effect-magic-vision"]` |
| `localStorage` | `copree-appearance` | 外观、自定义色与特效参数的本地缓存 |
| `localStorage` | `copree-appearance-vars` | 上一次已应用的根变量快照，用于首屏无闪烁恢复 |
| `localStorage` | `copree-theme` | 主题模式 `light` 或 `dark` |
| `localStorage` | `copree-appearance-studio` | 主题工坊草稿 |

### 7.3 前端应用链

前端由 `AppearanceProvider` 统一写入外观根变量与属性，其他模块不直接写这些变量：

1. 读取 `ui_prefs.appearance`、`theme_colors`、`effect_params` 与插件列表，按当前明暗模式解析主题插件与配色插件。
2. 清空上一次写入的结构色、角色色、材质、颜色组、排版、表面、形状、滚动条与列表变量。
3. 写入当前明暗模式下生效主题的 `tokens`、`roles`、`material`、`typography`、`surfaces`、`shapes`、`scrollbar` 与 `lists`。排版写入 `--tw-bubble-face-ink-rgb`、`--tw-bubble-self-ink-rgb`、`--tw-bubble-font-family`、`--tw-bubble-font-size`、`--tw-bubble-font-weight`、`--tw-bubble-line-height`；气泡圆角写入 `--tw-bubble-face-radius` 与 `--tw-bubble-self-radius`；表面写入 `--tw-sidebar`、`--tw-chatlist`、`--tw-contacts`、`--tw-list-*` 与表格的 `--tw-table-*-light` / `--tw-table-*-dark`；形状写入 `--r-control`、`--r-card`、`--r-dialog`；滚动条写入 `--tw-scrollbar-thumb`、`--tw-scrollbar-thumb-hover`、`--tw-scrollbar-track`、`--scrollbar-w` 与 `--tw-scrollbar-radius`；列表写入 `--tw-list-row-px`、`--tw-list-row-py`、`--tw-list-divider` 与 `--tw-list-active-bar-w`。
4. `resolveBubbleInkIsLight` 取当前生效文字色（`typography` 声明的值，或默认 `$text-primary` / `$bubble-ink`），相对亮度高于 0.5 时使用深底配色，否则使用浅底配色；结果供气泡内部套件选择浅底或深底配色。
5. 计算颜色组：主题 `colors` 为底，按 `color_mode` 覆盖 `theme_colors` 或配色插件颜色。
6. 设置根属性 `data-ui-density`（`cozy` 或 `compact`）、`data-color-mode`、`data-effect-appear`（`default`、`off` 或 `plugin`）与 `data-theme`（当前生效主题插件 id；未启用主题时移除）。
7. `Layout` 按当前路径解析页面标识并写入 `data-page`，把 `pages` 中该页在当前明暗模式下的字段展开为变量，写入同一节点。页面变量随路径、明暗模式与主题插件变化重新计算，不修改 `:root` 上的全局变量。
8. 当前生效主题带有 `theme_css_hash` 时，插入一个 `<link data-theme-css>` 指向 `/plugins/{id}/theme.css?v={hash}`；切换或停用主题时替换或移除该链接，未启用或未提供 CSS 时不请求。
9. 保存本次写入的变量快照，供下一次首屏引导使用。

主题卡片与主题工坊预览调用 `computeStylePreviewVars`：先把主题缺省的材质、排版、滚动条、列表与推荐配色补齐为核心默认值，再复用 `computeAppearanceVars` 计算变量。预览容器只使用自身变量，不继承当前生效主题的变量；调色台未保存的颜色改动会立即反映到预览。

外观相关插件列表在登录后通过 `GET /plugins?category=skin,palette,effect,tool` 拉取，并在页面可见时每 60 秒轮询一次、页面切回前台、收到 `plugins:changed` 事件以及打开设置页时刷新。同一时刻只保留一个进行中的列表请求；页面隐藏时不发出轮询请求；响应内容与当前列表相同时保持原引用，不触发订阅者重渲染；拉取失败时保留上一次列表。本地乐观更新会递增请求代次，较早发出的响应不覆盖新状态。

主题、配色与特效切换先应用本地乐观状态：目标卡片立即显示生效态与处理中标记，同类别其它插件在本地置为停用；提交队列按调用顺序串行写入 `/plugins/{id}/pref`。提交失败时回滚到操作前状态并提示，队列清空后延迟一次列表校准请求，以服务端结果覆盖本地状态。切回默认主题时本地停用全部主题插件，再逐个停用当前生效的主题。

### 7.4 回退层级

| 场景 | 回退结果 |
| --- | --- |
| 无主题插件生效，或主题载荷校验失败 | 核心默认结构色、角色色与材质 |
| 主题未声明某个角色或材质键 | 对应键使用核心默认值 |
| 主题未声明 `surfaces` 或 `shapes` 字段 | 对应表面与形状使用 `index.css` 的核心默认值 |
| 主题 CSS 缺失、校验失败或被关闭 | 不插入 `<link>`；已插入的链接在切换或停用时移除，界面回退核心默认外观 |
| 主题未声明 `scrollbar` 或 `lists` 字段 | 对应变量使用 `index.css` 的核心默认值 |
| 主题未声明 `pages`，或当前页面未声明 | 使用根变量与核心默认值；`data-page` 仍写入，供主题 CSS 使用 |
| 页面级字段只覆盖部分键 | 未覆盖的键沿用根变量与核心默认值 |
| 配色来源为插件但无有效配色插件 | 主题推荐配色或核心默认颜色组 |
| 绑定的特效插件停用、被关闭或卸载 | 该事件回退默认表现；`message:appear` 恢复核心入场动画 |
| 自定义色为空或含非法值 | 忽略非法键；其余键沿用主题推荐配色或核心默认 |
| 特效插件无效载荷或被关闭 | 不编译其动画，不应用其滤镜 |

## 八、内置插件

| id | 类别 | 名称 | 说明 |
| --- | --- | --- | --- |
| `skin-minimal` | skin | 简约 | 无阴影平面材质、细描边与小圆角；场景只填充画布，不绘制网格、圆环与柔光；正文 14px 无衬线；按钮角色在浅色与深色主题均达到 4.5:1 |
| `skin-contrast` | skin | 高对比 | 2px 描边、硬阴影、零圆角与高对比配色；正文 15px 无衬线、500 字重；文字对比度不低于 7:1，边框与焦点环不低于 3:1；`theme.css` 只保留纯色画布与低透明度细框，不含动画 |
| `skin-paper` | skin | 纸笺 | 宣纸暖底、信笺横线、朱印与暖色光斑；正文 15px 衬线；`theme.css` 绘制柔和纸纹、横线、光影与光斑 |
| `skin-ink` | skin | 松烟 | 宣纸暖底上的纯灰淡墨山峦、山腰云雾与水下倒影；正文 14px 无衬线；`style.json` 的 `art` 声明浅色与深色各 1 张场景位图，`theme.css` 直接绘制该场景，不含动画；使用小圆角与细墨边 |
| `skin-sakura` | skin | 樱雾 | 樱粉天光、三层花瓣与半透明卡片；正文 14px 圆体、500 字重；`theme.css` 绘制花瓣与雾光 |
| `skin-grove` | skin | 苔庭 | 叶影、晨光光斑、浮尘与半透明卡片；正文 14px 无衬线；`theme.css` 绘制光斑、叶影与浮尘 |
| `skin-tide` | skin | 晴川 | 天光、远山、水面、波光与半透明卡片；正文 14.5px 无衬线；`theme.css` 绘制天光、水面与波光 |
| `skin-nebula` | skin | 星云 | 星云团、明暗星点、流星与半透明卡片；正文 14px 无衬线、500 字重；`theme.css` 绘制星云团、星点与流星 |
| `skin-letterpress` | skin | 铅印 | 网点纸纹、套色圆盘、裁切角标与硬边印刷边框；正文 15px 衬线、500 字重；`theme.css` 绘制套色圆盘与网点纹理；硬阴影同样作用于 `.elev-*` 档位 |
| `skin-terminal` | skin | 终端 | 等宽字体、44 像素竖向网格、柔光、扫光与光标；正文 13px 等宽；`theme.css` 绘制竖向网格、柔光与光标，另含 `surfaces` 与 `shapes` |
| `palette-clay` | palette | 陶土 | 暖陶土颜色组 |
| `palette-indigo` | palette | 黛蓝 | 冷黛蓝颜色组 |
| `palette-berry` | palette | 莓红 | 莓红颜色组，取自 `skin-sakura` |
| `palette-moss` | palette | 苔绿 | 苔绿颜色组，取自 `skin-grove` |
| `palette-tide` | palette | 海蓝 | 海蓝颜色组，取自 `skin-tide` |
| `palette-violet` | palette | 星紫 | 星紫颜色组，取自 `skin-nebula` |
| `effect-motion` | effect | 轻动效 | 声明全部 7 个事件的短动画 |
| `effect-spring` | effect | 回弹 | 声明全部 7 个事件的回弹短动画 |
| `effect-magic-vision` | effect | 魔视界 | `runtime: css-filters`；11 个配置字段（应用范围与 10 个内置滤镜） |
| `tool-palette` | tool | 调色台 | `tool_key: palette-studio` |
| `tool-appearance-studio` | tool | 主题工坊 | `tool_key: appearance-studio` |

所有内置主题均提供浅色与深色模式的结构色、角色色、推荐配色、气泡材质（背景、描边、阴影、圆角）、完整排版、`scrollbar` 与 `lists` 字段。10 个内置主题均提供 `theme.css` 并使用 `.theme-scene` 场景层；除 `skin-minimal` 只填充画布外，其余主题通过场景层绘制背景与装饰。内置主题均不含动画。`skin-ink` 使用 `art` 携带 2 张位图，其余主题的场景使用 CSS 绘制。`pages` 用于会话页等页面的配色覆盖，`skin-contrast` 不声明 `pages`；`skin-terminal` 额外提供 `surfaces` 与 `shapes`。内置主题位于 `backend/plugins/`，源文件即上表 id 对应目录。管理员可在插件管理页关闭内置插件；内置插件不能卸载。

## 九、从编写到安装

1. 在 `backend/plugins/` 或 `$DATA_DIR/plugins/` 创建目录，写入 `plugin.json` 与载荷文件；需要局部 CSS 时添加 `theme.css` 并在 manifest 写入 `"css": "theme.css"`。
2. 使用主题工坊添加美术图片、校验载荷、主题 CSS 与预览，或调用 `POST /plugins/appearance/validate`。
3. 使用导出接口或主题工坊导出 zip。
4. 管理员在「设置 → 个性化 → 工具 → 导入插件」上传 zip，核对 manifest 后安装。
5. 用户在「设置 → 个性化」选择主题、配置配色来源，并为事件绑定特效。
6. 运行 `node scripts/check-appearance.mjs` 与 `node scripts/check-effects.mjs`；后端运行 `tests/test_plugin_appearance.py` 与 `tests/test_theme_css.py`。

## 十、实现位置

| 路径 | 职责 |
| --- | --- |
| `backend/app/utils/pure/appearance.py` | 载荷解析（含 `art` 路径校验）、CSS 白名单校验、问题列表 |
| `backend/app/utils/pure/theme_css.py` | 主题 CSS 校验、选择器作用域改写与体积/规则预算 |
| `backend/app/services/plugin/catalog.py` | entry 文件名映射、载荷读取、外观解析缓存、主题 CSS 与美术资源校验缓存 |
| `backend/app/services/plugin/store.py` | 安装包校验（含外观载荷、主题 CSS 与美术图片）、安装、导出 |
| `backend/app/routers/plugins.py` | 列表视图、偏好与互斥、校验接口、主题 CSS 与美术资源下发、导出接口 |
| `backend/scripts/generate_ink_theme_art.py` | 松烟主题静态淡墨场景生成脚本：少峰山脊、柔边色块、云雾、倒影与冷月 |
| `frontend/src/utils/appearance/types.ts` | 协议类型（含 `art`）、归一化、颜色组解析、事件解析、核心默认值（结构色、材质、颜色组） |
| `frontend/src/utils/appearance/bubble.ts` | 气泡字体栈与文字明暗判定 |
| `frontend/src/utils/appearance/apply.ts` | 根变量、页面级变量、主题美术变量与主题预览变量计算 |
| `frontend/src/utils/appearance/pages.ts` | 页面标识、页面可覆盖字段与路径解析 |
| `frontend/src/utils/appearance/themeCss.ts` | 主题 CSS 按需加载、切换与移除 |
| `frontend/src/utils/appearance/storage.ts` | 本地缓存与首屏引导 |
| `frontend/src/utils/effects/css.ts` | 事件动画编译 |
| `frontend/src/utils/effects/runtime.ts` | 特效调度、去重、优先级与滤镜同步 |
| `frontend/src/utils/events.ts` | 统一事件表（业务事件与表现事件） |
| `frontend/src/context/AppearanceContext.tsx` | 外观状态、云端保存、插件启停 |
| `frontend/src/components/Layout.tsx` | 外壳根节点、`[data-page]`、主题场景层与页面变量 |
| `frontend/src/index.css` | 场景层、表面与列表语义类的默认样式 |
| `frontend/src/components/appearance/` | 外观设置、调色台、事件绑定、主题工坊（含美术图片列表与打包）、导入导出 |
| `frontend/scripts/check-appearance.mjs` | 外观纯逻辑、核心默认值、主题美术变量与跨端协议断言 |
| `frontend/scripts/check-effects.mjs` | 特效编译断言 |
| `docs/dev/ui_system.md` | 材质、角色、密度与阴影档位的界面规范 |

## 十一、主题 CSS（theme.css）

`skin` 类插件可以在 manifest 中用 `css` 声明一个主题 CSS 文件，例如 `theme.css`。主题 CSS 用于覆盖 `index.css` 的局部规则，并通过场景层绘制背景、渐变与装饰；它支持有限的动画，不包含脚本，也不加载外部资源。服务端校验并改写作用域后下发；前端只在当前主题生效时加载。

### 11.1 文件、作用域与场景层

`plugin.json` 的 `css` 取相对路径，以 `.css` 结尾且不能包含 `..`、绝对路径或隐藏目录。页面在主题生效时把当前插件 id 写入 `<html data-theme="插件 id">`；`Layout` 把当前页面标识写入外壳根节点 `[data-page="页面标识"]`，页面标识见 2.10 节。主题 CSS 中的每条选择器由服务端改写为以 `[data-theme]` 开头，因此同一份 CSS 不会影响未启用主题的界面。

- 普通选择器自动加前缀：`.top-bar` 改写为 `[data-theme] .top-bar`。
- 以 `&` 开头的选择器把 `&` 替换为 `[data-theme]`，用于命中根元素：`&` 改写为 `[data-theme]`，`& .btn` 改写为 `[data-theme] .btn`。
- 深色模式在 `html` 上添加 `.dark`，`data-theme` 也在 `html` 上；`&.dark .theme-scene` 改写为 `[data-theme].dark .theme-scene`，`&:not(.dark) .theme-scene` 只命中浅色模式。
- 页面级选择器：`[data-page="chat"] .top-bar` 改写为 `[data-theme] [data-page="chat"] .top-bar`；`[data-page="contacts"] .list-divide > * + *` 只作用于通讯录页。页面标识取 2.10 节的表，未知值不命中任何节点。
- 组件级选择器：常用稳定类见下表。业务 class 随组件实现变化，优先使用表中的语义类。
- 允许 `@media` 与 `@supports`，可嵌套一层；允许顶层 `@keyframes`；其他 at-rule 一律拒绝。
- 主题 CSS 不允许脚本、外部资源与网络请求；背景、粒子与纹理使用 CSS 渐变、阴影与伪元素绘制，位图通过 2.11 节的 `--theme-art-*` 变量引用。

**场景层**：`Layout` 在外壳根节点内渲染一个 `aria-hidden` 的 `.theme-scene`，其中包含三个 `.theme-scene-layer` 空元素。每个子层自身与 `::before`、`::after` 各自构成一个绘制面，共九个绘制面，按 DOM 顺序从后到前叠放。场景层默认 `display: none`，固定在内容下方（`z-index: -1`，由 `.app-shell` 的 `isolation: isolate` 限制在页面层叠上下文内），不接收指针事件，打印时隐藏。主题 CSS 写入 `& .theme-scene { display: block; }` 后场景层显示，主题在其中绘制背景与装饰。

场景层位于内容之下，并继承 `[data-page]` 节点上的页面变量。`.app-shell`、`.app-main`、`.page-canvas` 与 `.chat-canvas` 默认使用不透明画布色；主题 CSS 需要把这些容器改为透明或半透明，再按需调整侧栏、会话列表、通讯录与卡片表面。会话列表与通讯录的根节点分别使用 `.chatlist-surface` 与 `.contacts-surface`，主题可设置半透明的表面背景；常驻表面不要使用 `backdrop-filter`，原因见 11.3 节。

| 组件 | 稳定选择器 | 说明 |
| --- | --- | --- |
| 外壳根节点 | `.app-shell` | `[data-page]` 所在节点，创建层叠上下文 |
| 主内容区 | `.app-main` | 页面滚动区域，位于场景层之上 |
| 页面壳 | `.page-canvas` | `PageShell` 根节点 |
| 聊天画布 | `.chat-canvas` | 消息滚动区与无会话空态 |
| 场景层 | `.theme-scene`、`.theme-scene-layer` | 固定背景层与三个可绘制子层，每个子层含自身、`::before` 与 `::after` 三个绘制面；默认隐藏 |
| 侧栏底色 | `.sidebar-surface`、`.sidebar-surface-translucent` | 主导航底色 |
| 会话列表表面 | `.chatlist-surface` | 会话列表根节点 |
| 通讯录表面 | `.contacts-surface` | 通讯录根节点 |
| 收起态会话栏 | `.chatlist-surface.is-rail` | 会话列表收起为头像列时的根节点 |
| 收起态头像列 | `.chatlist-rail-head`、`.chatlist-rail-body`、`.chatlist-rail-section`、`.chatlist-rail-divider`、`.chatlist-rail-fold`、`.chatlist-rail-item`、`.chatlist-rail-unread` | 顶部收起按钮区、滚动区、分组、分隔线、分组折叠按钮、头像项（选中态 `.is-active`）与未读点 |

| 组件 | 稳定选择器 |
| --- | --- |
| 顶栏 | `.top-bar` |
| 按钮 | `.btn`、`.btn-primary`、`.btn-secondary`、`.btn-ghost`、`.btn-outline`、`.btn-danger`、`.btn-tinted` 等 |
| 图标按钮 | `.icon-btn`、`.icon-btn-sm`、`.icon-btn-lg`、`.icon-btn-pill` |
| 卡片 | `.card`、`.card-interactive`、`.card-elevated`、`.card-tinted` |
| 输入框与下拉 | `.field`、`.field-sm`、`.field-lg` |
| 徽标 | `.chip`、`.chip-primary`、`.chip-muted` 等 |
| 列表 | `.list-row`、`.list-active-bar`、`.list-divide`、`.list-divider-b` |
| 消息气泡外观层 | `.bubble-face`、`.bubble-self` |
| Markdown 正文 | `.md-body` |

滚动条的宽度、滑块、轨道与圆角优先通过 `scrollbar` 字段设置。主题 CSS 改写 `::-webkit-scrollbar` 等伪元素时，不得覆盖 `.no-scrollbar`、`.chat-scroll` 与底部导航（`.pb-nav`）的滚动条隐藏规则。

**动画**：

- 动画只允许长写属性：`animation-name`、`animation-duration`、`animation-timing-function`、`animation-delay`、`animation-iteration-count`、`animation-direction`、`animation-fill-mode` 与 `animation-play-state`。`animation` 简写、`-webkit-animation-*` 与 `animation-timeline` 等其他动画属性会被拒绝。
- `@keyframes` 必须位于顶层，至少包含两帧，帧选择器取 `from`、`to` 或 `0%` 到 `100%`，帧内只允许 `transform`、`opacity` 与 `filter`。
- `animation-name` 中的每个名称必须引用已定义的 `@keyframes`。名称以字母开头，最长 32 个字符；服务端为定义与引用统一添加 `tw-theme-` 前缀。
- `animation-duration` 取 0.2 秒到 120 秒；`animation-iteration-count` 取 `infinite` 或 0 到 100；`animation-name` 只允许 `none`、已定义名称或它们的逗号列表。
- 服务端把动画声明从原规则移出，包进 `@media (prefers-reduced-motion: no-preference)`。用户开启减少动态效果时动画不启动；静态规则保持生效。
- 主题卡片在隔离 iframe 中加载该主题的 `theme.css` 并显示场景。卡片预览使用 `compact` 变体，不显示列表行与滚动条；完整预览在主题详情弹窗与主题工坊中展示。未选中卡片不播放动画，当前主题卡片播放动画；场景与动画需要由主题 CSS 自行定义，不能依赖页面中的其他元素。

### 11.2 校验规则

安装、主题工坊校验与运行时读取共用 `theme_css.validate_theme_css`：

- 输入上限 64KB，作用域化后上限 96KB；普通样式规则最多 300 条、选择器最多 400 个、声明最多 3000 条，单条声明值最长 600 字符。
- 关键帧最多 12 个、关键帧帧数合计最多 48 帧、动画规则最多 24 条；`@keyframes` 不占用普通样式规则数量。
- 拒绝 `@import`、`@font-face`、`url()`、`image-set()`、`element()`、`expression()`、`javascript:`、`behavior`、`-moz-binding`、`!important`、反斜杠转义、`will-change` 与 `:has()`。
- 拒绝 `animation` 简写与清单之外的动画属性；`animation-name` 引用未定义关键帧、`@keyframes` 嵌套在 `@media` 或 `@supports` 内、关键帧属性超出白名单时返回错误。
- 关键帧只允许 `transform`、`opacity` 与 `filter`；其他属性在关键帧中返回错误。
- 允许 `[data-page="..."]` 页面选择器、组件类与 `::-webkit-scrollbar` 等伪元素选择器。
- 解析错误与校验错误按行号返回，例如 `theme.css 第 1 行：不支持 @import 规则（只允许 @media、@supports 与 @keyframes）`、`theme.css 第 1 行：animation-duration 必须在 200ms 到 120s 之间`、`theme.css 第 1 行：animation-name 引用了未定义的 @keyframes：drift`。

### 11.3 加载与性能

- 只有当前生效主题带有有效 CSS 时，前端才插入一个 `<link data-theme-css>`，地址为 `/plugins/{id}/theme.css?v={theme_css_hash}`；未启用、未提供或校验失败时不创建请求。
- 切换主题时复用或替换该链接，停用时移除；浏览器按 URL 哈希缓存，服务端对带 `v` 参数的请求返回 `Cache-Control: public, max-age=31536000, immutable`。
- 主题卡片预览使用 `<iframe sandbox="">`。iframe 内只有按当前明暗模式计算的变量、一个 `.theme-scene` DOM 与指向该主题 `theme.css` 的 `<link>`；iframe 不执行脚本，也不携带主页面状态。未选中卡片在预览文档内关闭动画，选中卡片保留动画。
- 场景层固定在内容下方，不参与文档流，不接收指针事件，打印时隐藏。动画声明由服务端统一包进 `prefers-reduced-motion: no-preference`；关键帧只允许合成属性，减少动态效果时动画不启动，静态样式保持生效。
- 主题 CSS 不包含脚本，不发起网络请求；页面级变量由 `Layout` 通过内联样式写入 `[data-page]` 节点，主题 CSS 只改变样式，不触发消息列表重新渲染。
- 主题美术变量 `--theme-art-<key>` 由 `apply.ts` 按当前明暗模式写入，地址为 `{API 基址}/plugins/{id}/art/{path}?v={hash}`；主题卡片 iframe 使用带 origin 的绝对地址。切换主题时按 `--theme-art-` 前缀清理旧变量，首屏快照同时保存这些变量。
- 美术图片请求无需鉴权，只服务 `art` 声明中的文件；带 `v` 参数时按内容哈希缓存一年。主题卡片 iframe 使用 `loading="lazy"`，未进入视口的卡片不加载图片。
- 运行期解析与校验结果按文件戳缓存；目录、开关或卸载操作通过 `invalidate_caches()` 清空缓存。

编写主题时遵循以下性能约束：

- 场景动画通常使用 2 到 5 个装饰层；优先使用 `transform` 与 `opacity`，对大面积元素避免在关键帧中动画 `filter`。视觉主题可按表现需要增加层次，同时保留减少动态效果下的完整静态画面。
- 背景动画使用 12 秒到 120 秒的慢速循环，避免每秒多次的明暗变化。
- 常驻的顶栏、侧栏、会话列表与卡片不要使用 `backdrop-filter`：动画背景上每帧都要重算整块模糊。用不透明度较高的半透明表面色保持可读性。
- 美术图片使用预渲染的位图，并以 `transform`、`opacity` 对整层做动画；不要对位图做动态 `filter`、`blur` 或 `background-position` 动画。
- `skin-ink` 每模式使用 1 张静态场景位图；内置主题均不含动画与关键帧。
- 高对比主题不添加动画；其他主题在减少动态效果下保持完整、可读的静态画面。

### 11.4 示例

以下主题 CSS 显示场景层、绘制柔光背景，并让光斑在 24 秒内往复移动。服务端改写后，`.theme-scene` 规则带 `[data-theme]` 前缀，`@keyframes drift` 改名为 `@keyframes tw-theme-drift`，`animation-name: drift` 改名为 `animation-name: tw-theme-drift`；动画声明被包进 `@media (prefers-reduced-motion: no-preference)`。

```css
/* 示例：显示场景层，绘制柔光背景，并让光斑在 24 秒内往复移动。 */
& .app-shell,
& .app-main,
& .page-canvas,
& .chat-canvas {
  background-color: transparent;
}

& .theme-scene {
  display: block;
  background-color: rgb(var(--tw-canvas));
  background-image: radial-gradient(ellipse 70% 60% at 70% 20%, rgb(var(--tw-primary-500) / .18), transparent 70%);
  background-repeat: no-repeat;
}

& .theme-scene-layer:nth-child(1)::before {
  content: "";
  position: absolute;
  inset: 0;
  background-image: radial-gradient(ellipse 40% 36% at 30% 70%, rgb(var(--tw-primary-300) / .2), transparent 70%);
  opacity: .8;
  animation-name: drift;
  animation-duration: 24s;
  animation-timing-function: ease-in-out;
  animation-iteration-count: infinite;
  animation-direction: alternate;
}

@keyframes drift {
  from {
    transform: translate3d(-2%, 0, 0);
  }
  to {
    transform: translate3d(2%, -1%, 0);
  }
}
```

以下示例在深色模式覆盖自定义属性，并让光标按 1.6 秒闪烁：

```css
/* 示例：深色模式切换光标颜色与扫光强度，光标按 1.6 秒闪烁。 */
& {
  --demo-cursor: 35 112 94;
}
&.dark {
  --demo-cursor: 108 208 185;
}

& .theme-scene-layer:nth-child(2)::before {
  content: "";
  position: absolute;
  right: 36px;
  top: 86px;
  width: 9px;
  height: 18px;
  background: rgb(var(--demo-cursor) / .75);
  animation-name: blink;
  animation-duration: 1.6s;
  animation-timing-function: steps(1, end);
  animation-iteration-count: infinite;
}

@keyframes blink {
  0%, 49% {
    opacity: 1;
  }
  50%, 100% {
    opacity: 0;
  }
}
```

服务端把 `&.dark` 改写为 `[data-theme].dark`，在深色模式下覆盖自定义属性；`@keyframes blink` 改名为 `@keyframes tw-theme-blink`，动画声明仍在同一媒体查询内。

引用美术图片时，先在 `style.json` 的 `art` 中声明资源，再在主题 CSS 中用变量作为背景图：

```css
& .theme-scene-layer:nth-child(1) {
  background-image: var(--theme-art-far);
  background-position: center bottom;
  background-size: cover;
  background-repeat: no-repeat;
  animation-name: drift;
  animation-duration: 72s;
  animation-timing-function: ease-in-out;
  animation-iteration-count: infinite;
  animation-direction: alternate;
}

@keyframes drift {
  from {
    transform: translate3d(-0.7%, 0, 0);
  }
  to {
    transform: translate3d(0.7%, 0, 0);
  }
}
```

`skin-paper`、`skin-ink`、`skin-sakura`、`skin-letterpress`、`skin-minimal`、`skin-nebula`、`skin-grove`、`skin-tide`、`skin-contrast` 与 `skin-terminal` 均提供 `theme.css` 与场景层；内置主题均不包含动画。各内置主题的场景与卡片差异见 `backend/plugins/skin-*/theme.css` 与主题卡片预览；`skin-ink` 的场景由 `backend/plugins/skin-ink/assets/` 中的场景位图组成，可用 `backend/scripts/generate_ink_theme_art.py` 重新生成。

主题工坊的「主题 CSS（theme.css）」文本框用于编辑与校验；CSS 文本框为空时点击「填充模板」，工坊会写入场景层与 24 秒柔光动画示例。工坊的「美术图片」列表用于添加多张图片：文件按 `assets/<文件名>` 打包，列表显示缩略图、文件名与体积，导出前检查 `art` 声明的每个资源都已添加。图片不保存到浏览器草稿，刷新后需要重新添加。导出时写入 `<id>/theme.css`（manifest 写入 `"css": "theme.css"`）与 `<id>/assets/<文件名>`。
