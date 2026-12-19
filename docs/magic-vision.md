# 魔视界 — CSS 滤镜系统

> **现状（2026-12-17）**：魔视界由内置特效插件 `effect-magic-vision`（`backend/plugins/effect-magic-vision/effect.json`）提供，`runtime` 为 `css-filters`，10 个滤镜与应用范围由插件的 `config_schema` 声明。用户参数保存在 `ui_prefs.effect_params["effect-magic-vision"]`；旧 `ui_prefs.magic_vision` 与 `localStorage.magic_vision_prefs` 在首次同步时迁移。界面由 `frontend/src/components/appearance/EffectConfigForm.tsx` 按 `config_schema` 渲染，`MagicVisionFilter.tsx` 已删除。执行器仍为 `frontend/src/utils/cssFilters.ts`，由 `utils/effects/runtime.ts` 调用；下文的执行原理、补偿算法与作用域说明继续适用。
>
> 当前版本：**v1.1**
>
> **v1.1 变更**：
> - 新增 `data-mv-force` 强制补偿标记：UI 模式下 hue-rotate 嵌套叠加导致的颜色不一致（如带或不带头像的在线状态点）通过补偿算法统一；标记元素无论嵌套深度，总旋转次数均为 1。
> - 开关与参数修改即时生效并自动保存，不依赖独立的「应用」按钮。
> - 新增「魔视界关闭立即持久化」行为说明，见下方「持久化」章节。

## 目录

1. [概述](#概述)
2. [三种作用域](#三种作用域)
3. [核心技术：:has() 选择器](#核心技术-has-选择器)
    - [兼容性](#兼容性)
    - [性能说明](#性能说明)
4. [CSS 优先级处理](#css-优先级处理)
    - [嵌套叠加（v1.1 已知行为与补偿）](#嵌套叠加-v1-1-已知行为与补偿)
    - [气泡背景拆分（优先于补偿）](#气泡背景拆分-优先于补偿)
    - [与 JS 遍历（TreeWalker）的对比](#与-js-遍历-treewalker-的对比)
5. [背景图清零说明](#背景图清零说明)
6. [已知限制](#已知限制)
7. [10 种滤镜函数](#10-种滤镜函数)
8. [持久化](#持久化)
9. [标记说明](#标记说明)
10. [文件结构](#文件结构)
11. [后端实现](#后端实现)

## 概述

魔视界提供 10 种 CSS 标准滤镜函数的可视化调节面板，支持实时预览与持久化保存。参数保存在 `ui_prefs.effect_params["effect-magic-vision"]`。

## 三种作用域

| 模式 | 实现方式 | 原理 |
|------|---------|------|
| `all` 全部生效 | `html.style.filter` | 直接挂在 `<html>` 上，整页作为其渲染内容被滤镜处理（`filter` 非继承属性） |
| `images` 仅对图片 | `<style>* { filter: none !important } img { filter: css !important }</style>` | 先通配清零，再对媒体元素单独激活 |
| `ui` 仅对 UI | `<style>*:not(:has(img)) { css }</style>` | `:has()` 跳过含媒体子树的容器，并用 `[id] img` 高特异性规则清零 |

## 核心技术：`:has()` 选择器

仅对 UI 生效时，使用 CSS `:has()` 父选择器跳过含媒体子树的容器：

```css
*:not(:has(img)):not(:has(video)):not(:has(canvas)):not(:has(picture)) {
  filter: var(--mv-val) !important;
}
```

图片所在的祖先容器不挂滤镜，图片本身也被清零规则拦截。接受 `filter` 的元素会由浏览器创建堆叠上下文。

### 兼容性

`:has()` 需要 **Chrome 105+ / Safari 15.4+ / Firefox 121+**。不支持 `:has()` 的浏览器会丢弃该规则；「仅对 UI」模式降级为无效果，不影响其他功能。

### 性能说明

`*:not(:has(img))` 会让浏览器为每个元素检查子树中是否含有媒体元素。在典型聊天页面（数百 DOM 节点）中未观察到可感知延迟；在数千节点的重型页面中使用时需评估。相比 JS TreeWalker + MutationObserver 方案，`:has()` 仍为更优选择。

## CSS 优先级处理

清零规则必须压过通配符选择器。使用 `[id]` 属性选择器提供确定性的高特异性：

```css
/* :has() 规则：4 个 not(:has(...)) → 优先级 (0,0,4) */
*:not(:has(img)):not(:has(video)):not(:has(canvas)):not(:has(picture)) {
  filter: hue-rotate(90deg) !important;
}

/* 清零规则：[id] 属性选择器特异性 (0,1,0) + img = (0,1,1) > (0,0,4) */
[id] img, [id] video, [id] canvas, [id] picture,
[id] [style*="background-image"], [id] [class*="avatar"], [id] [class*="Avatar"], [id] [data-mv-clean] {
  filter: none !important;
}
```

`[id]` 匹配所有带 `id` 属性的元素（React 的 `<div id="root">` 天然存在），无需注入额外 DOM。特异性 (0,1,1) 确定性地压过 `:has()` 的 (0,0,4)。

### 嵌套叠加（v1.1 已知行为与补偿）

`*:not(:has(img))...` 对每个匹配元素单独挂 `filter`，嵌套元素会被「祖先 + 自身」叠加多次。叠加对程度型滤镜（blur、brightness 等）表现为效果增强，难以察觉；对 hue-rotate 则表现为颜色突变，可能导致同一语义元素（如在线状态点）在不同嵌套结构下颜色不一致。

**示例**：侧边栏在线状态点（`<span>`）位于头像容器内。
- 有头像：容器含 `<img>`，被 `:has(img)` 豁免，状态点只被自身旋转 **1 次**。
- 无头像：容器不含 img，容器同样被旋转，状态点被旋转 **2 次**。

同一颜色 `#34D399` 在两种情况下 hue-rotate 后不同，用户会观察到两种绿色状态点。

**补偿机制**：为需要保持一致的元素添加 `data-mv-force` 属性。`apply()` 在 UI 模式下调用 `compensateHueRotate()`：

1. 从 CSS 中解析出 `hue-rotate(X)` 角度。
2. 遍历所有 `[data-mv-force]` 元素，向上统计祖先链中实际挂有 filter 的元素数 `k`（通过 `getComputedStyle` 判断）。
3. 将元素自身的 hue-rotate 改为 `(1-k)*X`，使最终总旋转 = `(1-k)*X + k*X = X`。

```ts
// cssFilters.ts — compensateHueRotate 核心逻辑
const compensated = (1 - k) * X
el.style.setProperty('filter', `${otherParts} hue-rotate(${compensated}deg)`, 'important')
```

**动态渲染兜底**：`apply()` 仅在 Layout 挂载时调用一次，而侧边栏 DM 列表等为异步加载，首次补偿执行时 `[data-mv-force]` 元素可能尚未渲染。`compensateHueRotate()` 因此注册 `MutationObserver`（childList + subtree），**仅在新增节点（含后代）中出现 `[data-mv-force]` 时触发补偿，并做 120ms 防抖合并**；聊天打字、滚动等无关 DOM 变化不会引发全量重扫。关闭魔视界时，`clearAll()` 断开 observer、清除防抖定时器与所有补偿内联样式。

### 气泡背景拆分（优先于补偿）

**问题**：图片消息的气泡同时包含文字与 `<img>`，整个气泡因 `:has(img)` 被豁免，气泡背景不随魔视界旋转，与文字消息气泡的视觉效果不一致。

**方案**：不对整块气泡做补偿（图片会被一并旋转），而将气泡拆为两层 DOM：背景层独立、不含图片，由 `*:not(:has(img))` 选中并参与旋转。

```jsx
<div className={`relative ${opacity}`}>              {/* 外层：撑尺寸 */}
  <div data-mv-force className={`absolute inset-0 ${bg}`} />  {/* 背景层：上色/圆角/边框/阴影，不含图片 */}
  <div className={`bubble-content relative ... ${text}`}>    {/* 内容层：文字/图片，图片保持清晰 */}
</div>
```

**要点**：
- 背景层 `absolute inset-0` 不参与布局，尺寸由内容层（父容器）撑起；无论内容多高，圆角边框均天然对齐，无需同步尺寸。
- 背景层含 `data-mv-force`，补偿后正好旋转一次；图片位于内容层，保持原样清晰。
- 拆层优先于补偿：**优先用 DOM 结构表达语义，再考虑 JS 补偿**。结构级解法无运行时开销。

**原则**：`data-mv-force` 是兜底手段，不是首选。能用 DOM 拆分让元素天然符合滤镜选择器语义时，优先拆分结构。

**限制**：补偿只针对可逆的 hue-rotate。blur、sepia、grayscale、invert 等不可逆滤镜不做补偿（叠加是魔视界的一贯行为，与整体 UI 保持一致）；若 CSS 中无 hue-rotate，补偿函数直接跳过。关闭魔视界时，`clearAll()` 清除补偿产生的内联样式，不留残留。

### 与 JS 遍历（TreeWalker）的对比

| 维度 | `:has()` CSS | TreeWalker + MutationObserver |
|------|-------------|------------------------------|
| React 兼容性 | 不修改 DOM 结构，虚拟 DOM 无感知 | 修改 DOM 可能与 React 重绘冲突 |
| 动态内容 | 浏览器原生实时生效 | 需要 MutationObserver + 重新遍历 |
| 性能 | CSS 引擎处理，零 JS 开销 | 全量遍历 + getComputedStyle + 防抖 |
| 代码量 | ~10 行 CSS | ~80 行 JS + 状态管理 |
| 浏览器要求 | Chrome 105+、Safari 15.4+、Firefox 121+ | 覆盖所有浏览器 |

## 背景图清零说明

清零规则包含 `[style*="background-image"]`（内联样式）、`[class*="avatar"]` / `[class*="Avatar"]`（常见 class 模式）以及 `[data-mv-clean]`（手动标记）。

**局限性**：`[style*="background-image"]` 仅匹配 HTML `style` 属性中的字符串。通过 CSS 类定义的背景图（如 `.card { background-image: url(...) }`）无法命中。如需完整覆盖，可在组件层为背景图容器添加 `data-mv-clean` 属性。

## 已知限制

与所有 CSS `filter` 应用相同，魔视界具有以下浏览器固有行为：
- `filter` 会改变元素的包含块（containing block），可能影响内部 `position: fixed` 元素的定位。
- 每个接受 `filter` 的元素创建堆叠上下文；元素数量较多时可能增加 GPU 合成层内存。
- 浏览器打印模式通常禁用 CSS 滤镜。
- React portal 若渲染到 `#root` 之外且容器无 `id` 属性，`[id]` 清零规则可能不覆盖。建议为 portal 挂载点添加 `id` 属性。

## 10 种滤镜函数

| ID | 名称 | CSS | 范围 | 默认值 |
|----|------|-----|------|--------|
| blur | 模糊 | `blur(v px)` | 0–20 | 0 |
| brightness | 亮度 | `brightness(v %)` | 0–300 | 100 |
| contrast | 对比度 | `contrast(v %)` | 0–300 | 100 |
| drop-shadow | 投影 | `drop-shadow(v px v px v×0.5 px rgba(0,0,0,.5))` | 0–30 | 0 |
| grayscale | 灰度 | `grayscale(v %)` | 0–100 | 0 |
| hue-rotate | 色相旋转 | `hue-rotate(v deg)` | 0–360 | 0 |
| invert | 反色 | `invert(v %)` | 0–100 | 0 |
| opacity | 透明度 | `opacity(v %)` | 0–100 | 100 |
| saturate | 饱和度 | `saturate(v %)` | 0–500 | 100 |
| sepia | 棕褐色 | `sepia(v %)` | 0–100 | 0 |

> `drop-shadow()` 参数顺序：`offset-x offset-y blur-radius color`，依次为水平偏移、垂直偏移、模糊半径、颜色。

## 持久化

- **云端**：参数保存在 `ui_prefs.effect_params["effect-magic-vision"]`。界面由 `frontend/src/components/appearance/EffectConfigForm.tsx` 按 `config_schema` 渲染；修改立即生效，连续修改由 `AppearanceContext` 合并为一次 `PUT /user/settings` 请求（400 毫秒防抖）。
- **旧值迁移**：`AppearanceContext` 首次同步用户配置时读取 `ui_prefs.magic_vision`；不存在时读取 `localStorage.magic_vision_prefs`，经 `migrateMagicVision` 转换为 `effect_params["effect-magic-vision"]` 并写回。此前启用的魔视界会调用 `POST /plugins/effect-magic-vision/pref` 启用插件；插件不存在或管理员已关闭时只保留参数。
- **旧字段**：`ui_prefs.magic_vision` 与 `localStorage.magic_vision_prefs` 仅用于首次迁移读取，不再写入。

## 标记说明

| 属性 | 作用 | 典型使用位置 |
|------|------|-------------|
| `data-mv-clean` | 完全豁免滤镜（不参与魔视界） | 头像容器、图片类内容 |
| `data-mv-force` | 强制补偿 hue-rotate，使旋转次数恒定（v1.1） | 在线状态点等需要颜色一致的语义元素 |

## 文件结构

```
frontend/src/
├── utils/cssFilters.ts               ← 核心：类型/滤镜定义/CSS构建/DOM注入
├── utils/effects/runtime.ts          ← 调度：按生效插件与参数调用 apply()
├── components/appearance/EffectConfigForm.tsx  ← UI：按插件 config_schema 渲染参数面板
├── backend/plugins/effect-magic-vision/effect.json ← 插件声明：runtime、config_schema
└── docs/magic-vision.md              ← 本文档
```

## 后端实现

用户侧不新增表，参数保存在 `ui_prefs.effect_params["effect-magic-vision"]`（User 模型已有的 JSONB 字段）。旧 `ui_prefs.magic_vision` 保留读取用于首次迁移。后端 `update_user_settings` 对 `ui_prefs` 做浅合并，保存单个键不会覆盖其他外观键。参数取值范围由 `config_schema` 决定，前端按范围夹紧数值。
