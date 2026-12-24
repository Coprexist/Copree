# 前端界面统一规范（单一来源）

> 版本：v1.1 · 更新：2026-10-04 · 适用：`frontend/`
>
> 目标：**改一处，全站生效**；新代码不用想样式，照抄下面的模式即可（"无脑"）。
> 全站视觉只有一个来源——`index.css` 里的语义类 + `tailwind.config.js` 里的尺度令牌；
> React 组件只是它们的壳。

---

## 1. 三层结构（记住这张图就够了）

```
tailwind.config.js      尺度令牌：圆角 / 字号 / 层级        ← 数值只在这里定义
        ↓
src/index.css          语义类：.btn .icon-btn .field .card .chip   ← 视觉规则只在这里写
        ↓
src/components/ui/     React 壳：PageShell PageHeader Button IconButton
                                 Input Select Card Badge Modal Dialog EmptyState
        ↓
页面 / 业务组件         只写布局（flex / grid / gap / 宽度），不写颜色、圆角、阴影；阴影用 .elev-*，颜色用主题变量
```

**判断标准**：如果一个页面里出现了 `bg-primary-500`、`rounded-2xl`、`px-3 py-1.5` 这类
"自己拼出来的控件外观"，它就是漏网的旧代码。

---

## 2. 尺度令牌（唯一的数值来源）

| 类别 | 令牌 | 值 | 用在哪 |
|------|------|----|--------|
| 圆角 | `rounded-control` | 8px | 低层级小块：列表项、图标钮、卡片里再嵌的块 |
| | `rounded-card` | 16px | 卡片 / 面板（与胶囊同属"圆润"一族；12px 在大面板上偏方） |
| | `rounded-dialog` | 16px | 弹窗 / 抽屉 |
| | `rounded-full` | Tailwind 默认 9999px | 正方形元素（圆头像、状态点、发送圆钮）与高度不定的存量胶囊徽标。CSS 内不用 999/9999：圆形写 `50%`，胶囊写 `calc(高度 / 2)`；没有 `rounded-pill` 令牌，胶囊走 `.btn` / `.field` / `.chip` 语义类 |
| 字号 | `text-3xs` | 10px | 徽标、脚注 |
| | `text-2xs` | 11px | 次级说明 |
| | `text-xs` | 12px | 辅助文字（Tailwind 默认） |
| | `text-sm` | 14px | 正文（Tailwind 默认） |
| 层级 | `z-overlay` | 30 | 页面内局部遮罩、拖拽把手 |
| | `z-drawer` | 40 | 侧边抽屉、移动端导航 |
| | `z-modal` | 50 | 弹窗 |
| | `z-toast` | 60 | 全局通知、嵌套弹窗、维护横幅 |
| | `z-max` | 100 | 阻断式提示（余额不足等） |

改全局观感 = 改这里一处。**不要再写 `rounded-xl` / `text-[10px]` / `z-[65]` 这种裸数值。**

---

## 3. 语义类（写标签时直接用）

下面这些类长什么样，看这张图（用真实 `index.css` 的类当场渲染，不是某个业务页面）：

![语义类速览](../assets/screenshots/ui/ui-components.png)

### 按钮

```html
<!-- 实心主按钮 / 描边次级 / 危险 / 无底色 -->
<button class="btn btn-md btn-primary">保存</button>
<button class="btn btn-sm btn-outline">取消</button>
<button class="btn btn-md btn-danger">删除</button>
<button class="btn btn-xs btn-ghost">更多</button>
<!-- 开关 / 分段控件的选中态：同一颗描边按钮切状态 -->
<button class="btn btn-sm btn-outline is-active">按 AI 设置</button>
```

- 尺寸：`btn-xs`=24px · `btn-sm`=32px · `btn-md`=40px · `btn-lg`=48px（**固定高度，同行严格等高**）
- **尺寸按「容器等级」定，不按“重不重要”随手挑**（2026-11-22 定）：

  | 档位 | 出现在哪 |
  |------|----------|
  | `lg` 48 | 页面级最高主操作：登录/注册主按钮、首屏 CTA。少而醒目 |
  | `md` 40 | 页面头的主按钮、**弹窗底部**确认、40px 主输入（`field-lg`）旁的按钮 |
  | `sm` 32 | **卡片 / 面板内部的一切**：设置项、选项组、卡内主操作 |
  | `xs` 24 | 行内工具：表格行里的小动作、图标文字按钮 |

  卡片内的 `sm` 由 CSS 自动兜底（`.card .btn` 一刀切到 32px），页面**不用**写 `size="sm"`；
  判据是"它待在哪个容器里"，同一张卡里不允许出现两种高度。
  表单/设置卡的操作区统一用 `.form-actions`（右下角 + 间距），页面只写容器名。
- 变体：`btn-primary` / `btn-accent` / `btn-secondary` / `btn-outline` / `btn-ghost` / `btn-danger` / `btn-outline-danger` / `btn-tinted`（主色浅底）/ `btn-tinted-danger`（危险色浅底）——语义上要区分但不想实心时用它，别自己拼 `bg-primary-500/10 text-primary-400 border …`
- 选中态：`.btn-outline.is-active`（紫底淡化 + 紫描边 + 紫字）。开关、分段控件、勾选行都用它切状态，
  **不要**再写 `cond ? 'bg-primary-500/10 …' : 'bg-elevated …'` 这种两套配色——配色一改就得全站找一遍
- **有描边的次级按钮默认就是白底**（`.btn-secondary` / `.btn-outline`），hover 才落一档灰。
  `bg-elevated` 只留给"没有描边的安静底色"（标签、hover 态），别拿它当按钮/卡片底色：
  它比页面底色 `canvas` 还深一档，一整块会像下陷的灰补丁
- 布局类只加在需要的地方：`flex-1`、`w-full`、`shrink-0`、`mt-3`

### 图标按钮

```html
<button class="icon-btn icon-btn-sm" aria-label="返回">…</button>
```

尺寸：`icon-btn-sm`=28px · `icon-btn`=32px · `icon-btn-lg`=40px。
**图标按钮必须有 `aria-label`**（同时作为悬浮提示）。React 里用 `<IconButton label="…" icon={…} />`。

**同行等高**：同一 flex 行里的控件必须落在同一档。用 `ui/Select`（32px）配搜索/更多这类图标按钮时，
按钮**不要**写 `size="sm"`（28px）——差 4px 肉眼就能看出参差；默认档 `icon-btn` 才是 32px。
（2026-11-22 修 /list 排序行时踩过：下拉 32、按钮 28，一眼不齐。）

### 表单控件

```html
<input class="field" placeholder="用户名" />
<select class="field">…</select>
<textarea class="field" rows="3"></textarea>
<textarea class="field field-noresize" rows="3"></textarea>   <!-- 固定行数，不要右下角拖拽把手 -->
<input class="field field-sm" />   <!-- 32px 紧凑版 -->
```

- **一行里「输入框 + 按钮」**：输入框写 `field flex-1 min-w-0`，按钮用 `.btn .btn-md`（与 40px 控件等高），
  别用 `btn-xs` 贴在 40px 输入框旁边——高度不齐比没对齐更显眼
- 不要手写 `bg-elevated border border-border rounded-control px-3 py-2 text-sm`：那等于自己拼一个
  半径 12、38px、还可能与 `.bg-elevated` 的内描边叠成双边框的假输入框（2026-11-14 群设置页就是这套）

### 滑杆

```tsx
import { Slider, SliderField } from '../components/ui'

<Slider min={0} max={60} value={limit} onChange={setLimit} />
<Slider tone="accent" … />        // 金色档（滤镜那类，默认主色）
<SliderField label="Temperature" value={temp} setValue={setTemp} min={0} max={2} step={0.1} desc="…" />
```

- **样式只有一份**：`index.css` 里的 `input[type="range"]`（轨道 / 滑钮 / 左侧填充）。
  左侧填充的比例由组件写成 `--slider-pct`，颜色走 `--slider-c`；几何全由 `--slider-track` /
  `--slider-thumb` 推出来，别在 JSX 里写死像素（手写 `<input type="range">` 全站只该剩
  `components/ui/Slider.tsx` 一处，黑底浮层那种要另配轨道色的除外）
- **左侧填充**：轨道从左边画到滑钮，未填充段是描边色——一眼看出当前值在整段里的位置
- **拖拽按位移，不按位置**：按下**任何位置都不跳值**，只记起点，之后按沿轨道方向的位移量换值；
  垂直方向的位移一概不参与。原生 range 是"按下即跳"，手指偏一点就整段跳走（误触的来源）；
  **双击**才是"跳到这儿"，这是唯一会跳值的动作
- `touch-action: pan-y`：竖滑交给页面滚动，触屏上碰一下不会顺手改掉值
- 键盘（方向键 / Home / End / PageUp）仍走原生

### 卡片 / 徽标

```html
<section class="card card-pad">…</section>
<section class="card card-pad-lg">…</section>
<!-- 可选卡片（tile）：底色/描边/圆角仍走 .card，只补"可点"的反馈与选中态 -->
<button class="card card-interactive p-4">未选：白底 + 描边</button>
<button class="card card-interactive is-active p-4">选中：is-active</button>
<span class="chip chip-mint shrink-0">在线</span>
```

卡片底色是 `surface`（白）：容器底色 / 描边 / 圆角 / **前景色**只有 `.card` 一处定义，别再自己拼
`bg-elevated border border-border rounded-card`——那是比页面底色更深的一层灰。

前景色也归 `.card`：卡片是一块独立的内容面，字色不该由外部环境决定。裸文字（没写
`text-textPrimary` / `text-textSecondary`）会继承到这里，日/夜主题各自取对应的 `--tw-text-*`。

#### 高级卡（`.card-tinted`）的层级契约

`TintedCard` 在 `.card` 之上补两层：4px 顶线（`.card-tint-line`）与盖住整卡的 wash（`.card-tint-wash`）。
wash 与顶线**同一条渐变、同一个浓度**，所以「线下面的颜色必须和线一样」是自动成立的，不用两处手抄对齐。

关键在层级：wash 是 `z-index: 0` 的一层，**内容壳统一 `z-index: 1`**
（`.card-tinted > :not(.card-tint-line):not(.card-tint-wash)`）。于是卡面基本是白的，品牌色只在
**顶线与区块之间的缝隙**处透出来 —— 顶上那道「线」其实就是透出的 wash，不是画上去的。

这条契约以前靠「每个区块自己带 `position: relative`」隐式成立：谁在重构时清理掉一个 `relative`，
渐变就会翻到内容上面，而且没有任何测试会红（2026-12-05 在栖木面板上踩过一次）。现在由容器
`isolation: isolate` + 上面那条规则显式兜住，区块自己带不带定位都不影响。

**色值不写在组件里**：品牌色与其浓度由 `.card-tinted` 的变量管 —— `--card-tint` / `--card-tint-a` /
`--card-tint-mid`（日间 `primary-50` / .8 / .28，夜间 `primary-800` / .5 / .175）。组件只决定
「横排还是竖排」，用五条语义类：`card-tint-surface`、`card-tint-body-stacked` / `-body-row`、
`card-tint-foot-stacked` / `-foot-row`。别再在 TSX 里拼 `rgb(var(...) / alpha)`。


### 折叠

全站只有一种折叠形态：`components/ui/Disclosure`（箭头在左、展开时 `ChevronDown` 转 180°、
整行标题可点、右侧操作独立于点击区）。

```tsx
<Disclosure title="基本信息" desc="AI 的名称和性格描述" defaultOpen>…</Disclosure>
<Disclosure open={open} onToggle={() => setOpen(!open)} title={…} meta="3 个配置档" actions={<IconButton … />}>…</Disclosure>
```

受控与非受控都支持：传 `open` 就是受控（配 `onToggle`），不传就自己记开合（`defaultOpen`）。
容器默认 `.card`；嵌在卡片里的裸折叠传 `className=""`。

**不要再手写** `<details>/<summary>`（原生三角是浏览器按自己的语言画的，和站内 lucide 图标不是一套），
也不要写 `▶` 字符或 `ChevronUp/ChevronDown` 两套切换。

要让下面的内容透出来的浮层不走 `.card`，用 `.glass-float`（圆角 22 + 半透明 + 模糊 + 软投影）：
手机底部导航与聊天输入框共用这一份，别再各自抄 `rounded-[22px] border-black/[0.06] backdrop-blur-lg shadow-[…]`。

徽标色：`chip-primary` 紫 · `chip-mint` 绿 · `chip-accent` 琥珀 · `chip-rose` 危险 · `chip-muted` 中性。

悬浮说明（tooltip）全站只有一个实现：`HelpTip`（portal 到 body、量触发点定位、样式走 `MenuPanel`）。
不要用 `title` 属性（移动端不显示、长句被截成一行），也不要手写气泡——它挂在 `AutoHeight`
或对话框这类 `overflow-hidden` 的父级里会被裁成一条边。

- 说明类内容：`HelpTip` 内部已固定 `p-2.5 text-3xs leading-relaxed text-textSecondary`，调用方不要再传排版；
- 角标/图标上的说明（如已存 Key 的那把小钥匙 `KeyMark`）：`openOn="both"`（悬停 150ms + 点击）——
  鼠标停上去的人不会先点一下；
- 要能点的列表（选一项、跳一条）：`MenuPanel` + `MenuItem`，定位交给调用方，但同样必须 portal 到 body。
- 闸门：源码里出现 `role="tooltip"` 即红（`node scripts/check-ui.mjs`）。

---

## 4. 组件（写页面时优先用）

```tsx
import { PageShell, PageHeader, Button, IconButton, Input, Select, EditableText, SaveButton, DialogFooter, Card, Badge, Slider, SliderField, Modal, Dialog, Disclosure, EmptyState, ListPanel, ExpandPanel, confirmAsync } from '../components/ui'

// 页面骨架：根容器 + 标题栏 + 滚动 + 居中等宽，一次搞定
<PageShell
  title="群视界"
  subtitle="给群聊一个可编程的世界"
  onBack={() => navigate(-1)}
  width="content"                      // narrow | content | wide | full
  contentClassName="space-y-5"
  actions={<Button size="sm" icon={<Plus size={14} />} onClick={create}>创建</Button>}
>
  …
</PageShell>

// 按钮 / 图标按钮
<Button variant="primary" size="sm" loading={saving} onClick={save}>保存</Button>
<IconButton icon={<X size={16} />} label="关闭" onClick={close} />

// 弹窗：带标准卡片用 Modal，只有遮罩+自定义卡片用 Dialog
<Modal open={open} onClose={close} title="编辑资料" size="md" footer={<Button onClick={save}>保存</Button>}>…</Modal>
<Dialog onClose={close} className="flex items-center justify-center p-4">…</Dialog>

// 空状态 / 徽标 / 确认框
<EmptyState icon={Inbox} title="暂无内容" description="…" />
<Badge tone="mint">在线</Badge>
if (await confirmAsync({ title: '删除？', message: '不可恢复', danger: true })) …

// 「紧凑列表 + 详情按需出现」= 管理页的统一模式（插件页 / 命令白名单 / 技能背包）
<ListPanel
  title="命令白名单"
  columns={[{ key: 'pattern', label: '命令' }, { key: 'status', label: '状态' }]}
  toolbar={<><Input fieldSize="sm" value={q} onChange={…} /><Button size="sm">重扫</Button></>}
  empty={rows.length === 0 ? <EmptyState icon={Inbox} title="暂无内容" /> : undefined}
>
  <tr className="border-b border-border/50">
    <td className="py-2 px-3">…</td>
    <td className="py-2 px-3">…</td>
  </tr>
</ListPanel>

// 展开的那块详情：标题栏与「收起」由它统一给，内容自己写
<ExpandPanel title="QQ 通道" collapseLabel={t('tool:ui.collapse')} onCollapse={close}>
  …表单 / 实例列表…
</ExpandPanel>

// 语音播放：**全站唯一**的音频控件（VoiceMessage）。聊天里的语音消息、存储页点开
// 收藏的语音、预览弹窗，全都用它——不要另写 <audio controls>，浏览器原生控件是另一种长相。
// 波形是一根根细竖条：条数按时长算，高度取自频谱（播放时实时波动），静止时按文件身份
// 生成固定形状（同一个文件每次打开形状一致）。文稿默认两行，点一下展开全文、再点收起。
// 条的造型是定稿的，并绑定到尺寸档：每根 = 顶部小半圆 + 左边竖直 + 底部左半圆 + 右下尖角 +
// 右边外斜；圆角半径由条宽按比例给（large = 顶宽 × 0.32，inline = 半宽），别写固定像素值。
// inline（聊天）taper = 0，退化为规整圆角胶囊；large（弹窗）taper = 0.16，上窄下宽、圆角小而利落。
// 可调项只有两个常量：锥度 taper（0 = 完全竖直）与圆角比例 0.32。
//
// 条数与宽度（2026-11-30 定）：**条宽固定、整条长度随时长变**。一条的宽度 = BASE_BARS 条时的
// 步长（inline 138/32 = 4.3125px，large 300/32 = 9.375px），所以条数决定宽度：
//   条数 = clamp(16 + 斜率 × log2(秒), 16, 48)
//   斜率 = (48 − 16) / log2(TOUCH_TOP_SECONDS)，**不是手调的数**
//   1 秒 = 16（下限）、4 秒 = 25、16 秒 = 34、2 分钟 = 47、约 138 秒触顶 48
// 触顶点写成常量 TOUCH_TOP_SECONDS（要求落在 100~140 秒）：想换触顶点只改它，
// 斜率跟着重算。**别回头去调斜率**——4.5→8 会得到「16 秒就顶住」的版本，
// 那样 2 分钟的语音又和 16 秒一样长，等于把档位换了个地方。
// 这一个算法在 utils/voiceBars.ts 里（纯函数，组件只调它），断言在
// scripts/check-voice-bars.mjs（npm run voice:check）：1s=16、4s=25、100s 未触顶、
// 140s 已触顶、1~400 秒单调不减、时长未知时等于 BASE_BARS。
// 宽度算法只有 barStepOf 一处，绘制与 CSS 宽度都调它——两处各算一遍就会出现
// 「CSS 宽度变了、canvas 缓冲没重画」的拉伸（刚进页面时条数与条宽一起失真就是这个）。
<VoiceMessage
  fileId={att.file_id}                 // 附件走 fileId
  src={url}                            // 直链/世界文件走 src（二选一）
  size="large"                         // inline（聊天）| large（预览弹窗，条更宽）
  transcript={transcript}              // 有就显示，没有只显示波形
/>
```

### 宽度档位（页面留白唯一来源）

| 档位 | 宽度 | 适合 |
|------|------|------|
| `narrow` | `max-w-xl` | 表单、发布页 |
| `content` | `max-w-3xl` | 单列内容（我的、用量、群视界列表） |
| `wide` | `max-w-4xl` | 卡片网格、表格（AI、商城、后台） |
| `full` | 不限 | 双栏页面（聊天、好友、设置、后台） |

内容内边距由 PageShell 统一给（`px-4 py-4 md:px-6 md:py-6`，移动端自动留导航栏高度）。

### 语音波形（VoiceMessage）

**结论**：波形是一根根等宽细竖条，**条宽固定、整条长度随时长等比伸缩**；条数由一条对数曲线给出，
上限 48 条。条数只由 `shape.length` 派生，宽度只由 `barStepOf()` 计算，重画只由依赖
`[canvasW, shape]` 的 effect 触发。

**规则与阈值**

| 项 | 值 | 约束的是什么 |
|----|----|--------------|
| 条数 | `clamp(16 + 斜率 × log2(秒), 16, 48)`，四舍五入取整 | 一条语音画几根条 |
| 斜率 | `(48 − 16) / log2(TOUCH_TOP_SECONDS) ≈ 4.5` 条 / 倍频 | 由触顶点反推，不是手调参数 |
| 触顶点 `TOUCH_TOP_SECONDS` | `138` 秒 | 多长的语音起不再变长；要求落在 100~140 秒 |
| 条数上下限 | 16 / 48 | 下限保证再短的语音也像波形；上限决定整条长度的最大值（inline 约 207px） |
| 条宽基准 `BASE_BARS` | 32 条 | 一条的宽度取「32 条时的步长」 |
| 条宽 | inline `138 / 32 = 4.3125px`；large `300 / 32 = 9.375px` | 两种尺寸档的唯一宽度来源，算法只有 `barStepOf()` |
| 整条长度 | `条数 × 条宽` | 16 条 69px、48 条约 207px（inline） |
| 条宽占步长 | 0.55，下限 1.5px | 条与条之间留空隙 |
| 时长未知 | `BASE_BARS = 32` | 元数据未到时的占位条数 |

锚点（时长 → 条数）：1 秒 16、4 秒 25、16 秒 34、60 秒 43、100 秒 46、120 秒 47、138 秒 48、
600 秒 48。

**条宽固定意味着什么**

改造前是「画布定宽（inline 138px / large 300px）+ 按条数分格」：16 条时一根 8.6px、48 条时不到
3px，同一段波形的粗细随时长漂移，同一行里两条不同时长的语音看起来不是同一种图形。固定条宽后，
时长只改变整条长度，条与条的间距、粗细在两种尺寸档内恒定。

`BASE_BARS = 32` 的取值理由是兼容：改造前的画布就是 32 格，取 32 条作为条宽基准时整条与改造前
逐像素一致，静态形状不需要跟着重调。

**条数曲线为什么是对数**

时长与条数若成线性关系，2 分钟的语音会把整行占满，之后没有档位可用；对数曲线让「时长翻倍 = 固定
加若干条」，1 秒到 2 分钟都在 16~48 条之间铺开，且曲线单调不减。

斜率不手调：唯一可调参数是触顶点，斜率由 `(48 − 16) / log2(触顶点)` 反推，反过来解即
`触顶点 = 2^(32 / 斜率)`。手调斜率最容易得到「16 秒就顶住」的版本——那样 2 分钟与 16 秒一样长，
只是把档位从触顶点搬到了斜率上。触顶点的要求是落在 100~140 秒：低于 100 秒会让一分钟以上的语音
失去区分度，高于 140 秒则上限 48 条基本用不到。

**造型**

每根条的外形：顶部半圆、左边竖直、底部左半圆、右下尖角、右边外斜。

| 尺寸档 | `taper` | 圆角半径 |
|--------|-----------|----------|
| `large`（预览弹窗） | 0.16 | `min(wTop × 0.32, h/2)` |
| `inline`（聊天） | 0 | `min(wTop / 2, h/2)` |

- 锥形在 `large` 才看得出来：条宽 9.375px，上窄下宽与右边外斜形成笔锋；圆角取顶宽 0.32 倍，
  比半宽更利落。
- `inline` 条宽 4.3125px，锥形不可见，还会让边缘发毛；`taper = 0` 时上宽等于下宽，圆角等于半宽，
  退化为规整的圆角细条。
- 半径按条宽的比例给出，不写死像素：尺寸档切换、条宽基准变化时造型自动成立。

**派生链与重画**

```mermaid
flowchart LR
  D["音频元数据：时长 duration"] -->|"barsForDuration()"| N["条数 = shape.length"]
  N -->|"× barStepOf(large)"| W["canvasW：整条长度"]
  W --> C["canvas 缓冲宽度"]
  W --> B["CSS 宽度"]
  D --> S["静态形状：barsOf(seed, 条数)"]
```

- 条数与形状只有一份来源：`shape` 数组。曾经另存一个 `barCount` state，靠「记得成对 set」保持
  一致，`draw()` 里还要写 `shape.length || barCount` 兜底——这个兜底本身就是两份来源会跑偏的证据。
  现在 `barCount = shape.length` 是派生值。
- `draw()` 里现算 `width = shape.length × barStepOf(large)`，不读组件渲染期的值：元数据刚到、
  state 尚未提交时读到的是上一帧宽度，画出来的内容与随后的 CSS 宽度对不上，canvas 被拉伸。
- 重画由 `useEffect(…, [canvasW, shape])` 触发：挂载、元数据到达（16 / 32 / 48 条）、
  `inline` ↔ `large` 切换都走这一条路径。缺了它，CSS 宽度已改、缓冲仍是旧内容，不播放就一直错着。
- 元数据到达时条数没变就不换数组（`setShape(prev => prev.length === next ? prev : …)`），
  否则每次元数据都白触发一次重渲染与重画。
- 静态形状的种子取自文件身份（`fileId`，没有则取 URL 哈希），同一个文件每次打开形状一致。

**被否掉的方案**

| 方案 | 否掉的原因 |
|------|-----------|
| 画布定宽、按条数分格 | 条宽随条数变：16 条粗、48 条细，粗细随时长漂移 |
| 条数与形状各存一份 state | 两份来源靠约定保持一致，元数据到达后 canvas 缓冲与 CSS 宽度脱节，画面被拉伸 |
| 手调斜率 | 触顶点被斜率牵着走，容易得到「16 秒就顶住」的版本 |
| 元数据未到先按 16 条画、到达后再跳 | 画面会闪一下；改为 32 条占位（与基准条数一致），条数相同就不重画 |
| `draw()` 读渲染期的 `canvasW` | 元数据到达那一帧读到上一帧宽度，缓冲与 CSS 宽度不一致 |

**自检**

```bash
cd frontend
node scripts/check-voice-bars.mjs
```

闸门钉四件事：1 秒 16 条、4 秒 25 条、100 秒未触顶而 140 秒已触顶、1~400 秒单调不减；
另含锚点表与「时长未知 = 32」。其中 4 秒的期望值是 25 而不是 32：它是除基准之外的第二个锚点，
动斜率或触顶点会立刻让它变红。

**代码位置**

- `frontend/src/utils/voiceBars.ts`：`barsForDuration()`、`MIN_BARS` / `MAX_BARS` / `BASE_BARS` /
  `TOUCH_TOP_SECONDS`。
- `frontend/src/components/VoiceMessage.tsx`：`BAR_STEP_INLINE` / `BAR_STEP_LARGE`、`barStepOf()`、
  `draw()`、`onLoadedMetadata`、依赖 `[canvasW, shape]` 的重画 effect。
- `frontend/scripts/check-voice-bars.mjs`：`npm run voice:check` 的入口。

组件速查里的注释（见上面代码块）是这段口径的摘要，数值与算法以 `utils/voiceBars.ts` 与闸门为准。

---

## 5. 常见模式（照抄）

| 场景 | 写法 |
|------|------|
| 页面 | `<PageShell title=… width=…>`，不要在页面里自己写 `h-full flex flex-col bg-canvas` |
| 页面顶端 | 用 PageHeader（PageShell 已含），不要手写 `h-14 border-b` 的 div |
| 弹窗 | Modal / Dialog，不要手写 `fixed inset-0` 遮罩（ESC、锁滚动、点遮罩关闭由 Dialog 统一给） |
| 按钮 | `<Button>` 或 `.btn .btn-md .btn-* ` |
| 开关 / 分段控件的选中态 | 同一颗 `.btn .btn-sm .btn-outline` 加 `is-active`，别写两套选中/未选配色 |
| 可选卡片（tile） | `.card .card-interactive`（选中加 `is-active`）；卡片底色一律走 `.card` |
| 拖动条 | `<Slider>` / `<SliderField>`，别在页面里手写 `<input type="range">` |
| 控制台（/admin） | 进 /admin 收起应用侧边栏（Layout 按路径判断），宽度全给管理界面；控制台自带可折叠导航栏（收起=只剩图标，`localStorage` 记状态）与顶端「返回应用」出口（和折叠按钮同一排）——侧边栏收起了就必须在这里留出口 |
| 控制台页签宽度 | 页签的宽度档位**只写在 `pages/console/workspaces.tsx`** 的 `width` 字段（表格/网格 `full`，表单 `wide`/`content` 居中），由 ConsolePage 统一套用 `PAGE_WIDTH`（定义在 `components/ui/PageShell.tsx`，全站仅此一份）；页签里不要再写 `max-w-*` 把内容钉在左边 |
| 宽屏多列 | 宽屏上靠"列"填满，不靠把一张卡拉长：一组设置用 `grid xl:grid-cols-2 gap-4` 成对排列（同排卡片自动等高，行才对得齐），特别高的卡片并排放一行、独占行的用 `xl:col-span-2`；卡片高低差太大时改用 `columns-1 xl:columns-2` 让两列自然配平（子项加 `break-inside-avoid mb-4`） |
| 管理面板导航 | 分组/顺序/图标/文案/组件/宽度**只写在 `pages/console/workspaces.tsx`**；分组按"管理对象"分桶（通用 / 用户与内容 / 能力与扩展 / 监控与日志 / 数据与维护），每桶 2~6 项、桶名要能盖住桶内所有条目。页面里不许再写第二份标签表（桌面端与移动端会漂移） |
| 图标按钮 | `<IconButton>` 或 `.icon-btn` |
| 输入框 | `<Input>` / `<Select>` 或 `.field` |
| 卡片 | `.card .card-pad` 或 `<Card>` |
| 徽标 | `<Badge tone=…>` 或 `.chip .chip-* ` |
| 附件上传进度 | `AttachmentChips` 上传中的条目以底色作为进度条：浅色主题为浅灰底 `bg-elevated` 至纯白 `bg-surface`，深色主题为 `bg-surface` 至 `bg-elevated`（已完成部分比底亮一档），填充宽度取 `uploadPercent(sent, total)`；进度来自上传通道的已发送字节，不使用定时动画 |
| 悬浮玻璃面板 | `.glass-float`：圆角 22 + 半透明底 + 模糊 + 软投影，**只给浮在内容之上、要让下面透出来**的块用（手机底部导航、聊天输入框）。普通卡片仍走 `.card`——两者不是同一种东西，别再手拼 `rounded-[22px] backdrop-blur-*` 那一串 |
| 浮层让位 | 浮在内容上的块（输入区、底部导航）不占布局，就得由容器声明让位量 `--xxx-inset`，见下面「浮层让位」 |
| 通栏灯带（出血条） | 状态条/横幅要横向出血时：外层 `relative left-1/2 w-screen -translate-x-1/2` 撑到视口宽，滚动容器加 `overflow-x-hidden` 裁边（**不要**用 `overflow-x-auto`，会多出横向滚动条）；条里的文字必须再包一层 `width: var(--page-content-w)` + `mx-auto`，才能和内容列左对齐——否则字会跑到侧栏底下（2026-11-14 概览页踩过） |
| 顶部条 | `.top-bar`：**全站唯一**的顶部条外观——surface 底 + 一层普通的软阴影（不加发丝线、不用负扩散）。页面头（PageShell/PageHeader）、侧栏头、聊天头部、抽屉与弹窗头都挂它，别再写 `border-b border-border bg-surface`；高度统一 `h-14`。它自带 `position: relative; z-index: 10`——不抬层级时阴影会被下面不透明的卡片整段盖掉；吸顶的用 `top-bar-sticky`（不要再写裸 `sticky top-0`，会被上面那句 position 盖掉）。弹窗与卡片内作为首个子节点的 `.top-bar:not(.top-bar-nav)` 上两角继承卡片圆角；该规则带 `!important`，主题 CSS 把 `.top-bar` 圆角改为 0 时仍保持弹窗顶部圆角 |
| 导航顶栏 | 可返回或带导航动作的顶栏加 `.top-bar-nav`（内容列宽内距用 `.top-bar-nav--wide`）：图标按钮占满栏高，一般最小宽度 48px（480px 以下 32px），首个图标按钮（返回/菜单）在 480px 以下保持 44px，栏高 56px；首尾图标按钮贴齐左右边缘；右侧动作组包在 `.top-bar-actions`，最右为图标按钮时再加 `.top-bar-actions--edge` 贴右边缘，胶囊按钮与文字按钮组不加，保留栏内边距。2 个及以上图标的动作组加 `.top-bar-actions--icon-group`：图标间隙 G 为 22px（480px 以下 14px），两端按钮外侧留 G、内侧留 G/2，中间按钮两侧各留 G/2，使组左右外沿到首末图标与图标之间等距；两端按钮随图标加宽（18px 图标时桌面 51px、小屏 39px），命中区延伸到组外沿。单页不再写按钮宽高、负边距或命中选择器；弹窗与工具条的 `.top-bar` 不加 `.top-bar-nav`。图标按钮的开启态（`.is-active`）与警示态（`.is-alert`）整高显示矩形底色：保留左右硬边，中段 44% 至 56% 恒色，向上、向下平滑淡出到透明；常态峰值透明度 14%，悬停 22%，按钮不留圆角。主题 CSS 对 `.icon-btn` 的圆角规则用 `:where()` 包裹，权限低于组件选择器，顶栏按钮几何不受主题覆盖，普通图标按钮仍按主题圆角显示 |
| 胶囊按钮 | 按钮四档（xs/sm/md/lg）**一律胶囊**（2026-11-15 定）：动作是「一行可以点」，形状不随尺寸变、只有高度在变；半径取 `calc(var(--ctl-h) / 2)`（高度的一半），不取 9999px；md 以前是 8px 圆角，和同排的 sm 胶囊挨在一起「一个方一个圆」已统一。`.btn-pill` 已删除（全站无调用方）；只有图标钮要圆用 `.icon-btn-pill`。**不要**在元素上补 `rounded-full`——工具类在本层规则之前，同权重会被 `.btn` 的圆角盖掉 |
| 浮起圆钮 | `.float-btn`：36px 圆形玻璃钮（"回到底部"），比 `.glass-float` 圆、小、投影浅；**挂在滚动区里**用 `absolute` 定位，挂到面板根上会把 `bottom-*` 算到输入区上 |
| 引用（回复某条） | `<QuotedMessage>`（`components/shared/`）：气泡里的引用与输入框上方的引用条**同一份实现**，顺序固定「竖线 → 名字 → 缩略图 → 文字」；竖线用 `self-stretch`（父级常是 `items-start`，`h-full` 撑不开）；`inverse` 切深底配色、`lines` 管行数、`prefix` 给输入框那侧加「回复 」 |
| 头像 | **只调 `utils/avatar.ts`**：`avatarGradient(senderType, hasAvatar)` 出类名、`avatarShadowColor(senderType)` 出投影色。自己 `primary-500→700`、他人 `primary-500→300`（`to-br`，深紫在左上）、系统 `rose-400→600`（`to-bl`）；有头像时末端色带 `/30`；首字字号走 `chatStyleClasses().textSize`，别在组件里另写一套。网络头像统一使用 `<AvatarImage>`（`components/ui/AvatarImage.tsx`）：`utils/avatarImage.ts` 为下载头像生成带版本参数的缩略图候选，加载失败时依次使用重试参数与原图地址，候选耗尽后显示 fallback；页面不再直接写 `<img src={avatar_url}>` |
| 空状态 | `<EmptyState>`，不要自己拼居中提示 |
| 管理页列表 | `<ListPanel>`（表格壳 + 标题 + 工具条 + 空态）；行用 `border-b border-border/50`，单元格 `py-2 px-3` |
| 实体列表（插件/AI/应用） | **两行式**：上排「名称 + 类型 + 版本」，下排**一行截断的说明**（`truncate` + `title` 悬停看全文）。**完整说明与元信息（作者/来源）住详情，不住列表** —— 列表负责"认出它"，详情负责"讲清楚它" |
| 列表里的状态 | **圆点 + 文案**（颜色即语义），别只给彩色文字 |
| 列表里的启停 | **开关**（`<Toggle size="sm">`），不要用会变字的文字链接：位置固定、状态靠形态表达 |
| 开关 | `<Toggle>`：两态都是**实心轨道 + 白色滑块，轨道不描边**（对齐 iOS UISwitch / Material 3）。近白底 + 2px 灰描边 + 白滑块会糊成一个灰圈，"关闭态丑"就是这三层灰叠出来的；描边还让轨道可用宽度凭空少 4px。开 `mint-400`、关 `border/60`（深色 `white/15`）；md 48×24（滑块 20）、sm 32×16（滑块 12），内距恒为 2px，位移按 px 算不按百分比 |
| 备注（只对自己可见的称呼） | `<RemarkField>`：**收起态只占一行**「设置备注」（已有备注时显示备注本身），点开才换成输入框。Enter 保存、Esc 退出、保存后自动收起；两个按键都要 `stopPropagation`——资料卡和抽屉自己也监听 Esc，不拦会连带关掉它们 |
| 可编辑字段（名称 / 简介 / 公告 / 规矩） | `<EditableText>`：收起态**直接显示现有文字**（多行用 `clampLines` 截断），右侧一颗铅笔点开才出输入框与保存/取消。常驻输入框会把每个没在改的字段都画成表单，一屏全是框。单行 Enter 保存、多行 Cmd/Ctrl+Enter；`onDelete` 给删除动作（排在编辑态左下角）、`extraContent` 放同一块里的勾选项 |
| 列表里的详情 | **只读内容**用 `<ExpandPanel>` 就地展开（技能背包）；**带表单/凭据的配置**用右侧抽屉（`<Dialog layer="drawer" className="flex justify-end">` + `h-full w-full max-w-xl bg-surface border-l elev-2xl overflow-y-auto`，见 `PluginDetailPanel`）——**先列表给状态与动作，详情按需展开** |
| 为什么不用弹窗/悬窗放配置 | 悬窗（popover）鼠标一移开就没了，装不下表单；弹窗遮全屏，看不清"我在改列表里的哪一个"。抽屉两头都避开：列表留在原地当上下文 |
| 设置卡的保存按钮 | **操作区统一在卡片右下角**（`flex justify-end mt-3`），按钮统一 `size="sm"`（32px）主色；不要跟输入框挤在同一行、不要用 md/40px。理由：一行里的输入框已经是 32px，旁边立一颗 40px 的按钮会把整行撑高、也让人分不清"保存的是这一格还是整张卡"。**抽屉/面板是卡片级容器，这条同样适用**——`.card .btn` 那条降档规则不覆盖抽屉，所以抽屉里与 `.field` 并排的按钮要自己写 `size="sm"`（群设置的自定义免打扰、群名保存都栽过） |
| 确认框 | `confirmAsync()`，不要用 `window.confirm` |
| 保存按钮 | `<SaveButton saving saved disabled onClick />`：三态（可保存 / 保存中 / 已保存）+ `block` 整宽。别再各写一颗 `btn-primary` 自己塞 Loader 和 Check——保存中必须禁用（防连点）、有改动才亮（dirty 口径）、成功才有勾 |
| 弹窗底部操作 | `<DialogFooter>`：唯一的底栏实现，`Modal` 的 `footer` 槽与 `Dialog` 卡片底栏都渲染它。内边距、刘海屏安全区、底部圆角、对齐与背景（`.modal-footer`，不挂 bg-elevated）只在这里定义；底栏位于卡片内部底部，按钮不超出卡片。`block` 用于整宽纵排；多颗等宽按钮在 `DialogFooter` 内用一行 `flex [&>*]:flex-1`。禁止手写 `sticky bottom-0 modal-footer` 或自写 footer 容器（`AgentSettingsModal` 于 2026-12-21 收口） |
| 手机端菜单键 | `<MobileMenuButton />`：全站唯一的 ☰（打开全局侧栏）。PageShell 会自动给一级页注入；有返回键的二级页不注入；桌面端侧栏常驻所以 `md:hidden`；控制台自带折叠导航，`/admin` 下不渲染 |
| 滚动区两端渐隐 | `useScrollEdges(ref, [重挂载信号])` + `scrollFadeClass(edges)`（`hooks/useScrollEdges`）。类名只有 `scroll-fade-top` / `-bottom` / `-both` 三选一——mask 是单条属性，两个类叠加只会剩一端。渐隐只在「确实还有内容」的那一端出现：常驻底部渐隐在滚到底时会骗人，常驻顶部渐隐会吃掉停在顶时的第一行；hook 同时监听 scroll / ResizeObserver / MutationObserver，内容增减（菜单项显隐、页签切换）也算 |
| 危险色 | `rose`；成功/在线 `mint`；强调/通知 `accent`；品牌主色 `primary`（紫） |
| 主题色 | 一律走 `rgb(var(--tw-*))` 对应的 Tailwind 名（`bg-surface` / `text-textSecondary`…），
不要写死 `#fff` / `bg-gray-100`（深色主题会瞎） |

### 浮层让位

浮层（`.glass-float`）**不占布局**：消息从它下面滚过去，玻璃才透得出东西。代价是"内容会一直被浮层压住最后一段"，
所以浮层必须把自己的高度**声明给容器**，由三处各自读它：

| 谁 | 读什么 | 怎么读 |
|----|--------|--------|
| 滚动区的底部留白 | `--xxx-inset`（CSS 变量） | `.chat-scroll { padding-bottom: calc(var(--composer-inset, 7rem) + 0.75rem) }`——只有 CSS 能读变量 |
| 滚动条轨道底边 | `data-xxx-inset`（属性） | `MobileScrollbar` 只在量轨道几何时读 `el.dataset.composerInset`，并用属性观察器盯它的变化重测（输入框变高、附件与活动栏出现都会改它）；滚动回调不读变量也不读属性——读变量要 `getComputedStyle`，每帧一次强制样式重算，见「滚动条」 |
| 贴着浮层上沿的东西 | `--xxx-inset` 或同一个整数 | 例如"回到底部"按钮 `bottom: composerH + 16`、活动状态条 `bottomOffset`——**不要**写 `bottom-4`，那会落进输入框 |

规则：

- **一个数字、多种载体，值是量出来的**（`ResizeObserver` 量浮层高度 → 同时写变量与属性），不许在别处再硬编码一份。
- 变量名统一是 `--<浮层名>-inset`，属性名是它的驼峰版 `data-<浮层名>-inset`，两者必须成对出现（写一处就该想起另一处）。
- 现有实例：
  - 手机底部导航：`--mobile-nav-reserved` + `.pb-nav`
  - 聊天输入区（底部浮层）：`--composer-inset` + `data-composer-inset`
  - 聊天头部（顶部浮层，`shared/ChatHeader`）：`--header-inset`；它下面还压着「在沉浸式界面打开」
    那一条时，再用 `--header-strip` 追加一条的高度。滚动条不读变量，改成量 `[data-float="top"]` 的
    下沿（量一次 rect，不在滚动回调里读）
- 浮层自己挂 `z-10` 以上就是"在内容之上"；页面里别再给滚动区加 `pb-40` 之类的魔法留白去凑高度。

**弹窗例外**：弹窗在 `z-toast`，盖在底部导航之上，所以它的底部内距**不要**用
`pb-[var(--safe-bottom)]`（那是给导航让位的 76px）。统一写
`pb-[calc(env(safe-area-inset-bottom)+1rem)]`：只留刘海屏安全区 + 16px，和左右内距同一档。

**弹窗全屏（手机）的头部**直接复用 `PageHeader`，不要手写一条"长得像顶部条"的 div——
用负边距抵消弹窗内距会让白条压住滚动区第一行。

### 滚动条（自绘，全端一根）

**结论**：聊天页全端、以及其它页面在 `<768px` 断点内，滚动条由 `MobileScrollbar` 自绘一根 4px 细条；
iOS / iPadOS 只留系统指示器。自绘的唯一理由是**轨道能止于悬浮浮层的上沿**：原生滚动条按滚动容器的
整条高度绘制，末端会从悬浮输入区、底部导航旁边穿出去，且无法单独截短到它们的上沿。

**规则与阈值**

| 项 | 值 | 约束的是什么 |
|----|----|--------------|
| 轨道宽度 / 命中宽度 | 4px / 16px | 4px 是视觉宽度；16px 外壳只为手指按得中，本身透明 |
| 轨道上下内缩 | 3px | 轨道不贴住顶部条下沿与容器底边 |
| 滑块最小长度 | 28px | 内容再长也留一段可拖的滑块 |
| 轨道 / 滑块颜色 | `primary-500/15` / `textMuted/70` | 走语义色，深浅主题各自取变量 |
| 静止 / 滚动透明度 | 0.55 / 1 | 停止滚动 700ms 后回到 0.55，过渡 300ms |
| 生效范围 | 聊天页全端（`always`）；其余页面 `<768px` | 桌面列表页仍用原生条，不重复画 |
| 内容几何重算阈值 | 0.5px | 小于 0.5px 的变化不重算，流式输出不会每帧触发 |
| 拖动换算 | 指针位移 × (可滚动距离 / 可走距离) | 按位移而不是按指针位置，与滑杆同一口径 |

**为什么自绘**

- 原生条的几何由滚动容器决定，不能只画到浮层上沿；而聊天页的输入区、列表页的底部导航都不占布局，
  内容要从它们下面穿过去。轨道止于浮层上沿、内容继续从浮层下穿过，这两件事只有自绘能同时满足。
- `.pb-nav`（列表页）在手机断点内收起原生条，`.chat-scroll`（聊天页）两端都收起——收起之后必须有人
  给进度指示，否则滚动时屏幕上没有任何位置反馈。
- 聊天页桌面端曾经同时出现两根：收起原生条的规则最早只写在 `@media (max-width: 767px)` 内，桌面一直
  留着那根 5px 原生条；统一改用 `MobileScrollbar` 之后，原生条与自绘条并排出现。现在两处都收起，
  全端只剩自绘这一根。
- 只接管**已经关掉原生条**的容器（`.pb-nav` / `.chat-scroll`）。原生条还在的容器上再画一根，就是并排
  两根；判定条件是容器确实溢出（`scrollHeight > clientHeight + 4`）。

**iOS / iPadOS 例外**

系统滚动指示器是 overlay，`scrollbar-width: none` 与 `::-webkit-scrollbar` 都作用不到它
（WebKit bug 236586），因此这些设备关不掉系统那一条。`isAppleTouch()`（UA，或 `MacIntel` 且触摸点数
大于 1，覆盖桌面模式的 iPadOS）为真时组件直接不渲染：iPhone 的系统条只在滚动瞬间闪现，iPad 接指针时
常驻。在这些设备上再画自绘条，必然是一深一浅两条并存；取舍是接受系统条的位置，只保留一根。
桌面 Chromium 与 Android 不受这条限制，仍用自绘条。原生滚动条的宽度、滑块、轨道与圆角由主题 `scrollbar` 字段控制（`--scrollbar-w`、`--tw-scrollbar-*`）；`MobileScrollbar` 自绘条保持 4px 几何，不读取主题滚动条字段。

**几何从哪里来**

- 轨道 `top` / `height` 只在容器尺寸变化时 `setState`；内容高度变化只改 `geoRef` 与 DOM 样式，
  不进 React。
- 滑块位置写 `transform` / `translate`，透明度写 `style`，滚动回调里没有 `setState`。
- 轨道底边的数字读滚动容器上的 `data-composer-inset`，不读 `--composer-inset`：`getComputedStyle`
  每次读都会强制一次样式重算，这是滚动发涩的根因。同一个数字的两种载体见「浮层让位」。
- 可滚动距离与滑块长度在 `measure()` 里量一次并缓存在 `geoRef`；滚动回调不读 `scrollHeight` /
  `clientHeight`，读它们同样强制布局。
- 一帧最多量一次：`measure()` 与 `paint()` 各占一个 `requestAnimationFrame`。共用一个 id 时，
  滚动事件会取消尚未执行的 `measure()`，容器刚变尺寸的那一拍就永远量不到。

**位置交给滚动驱动动画**

```mermaid
flowchart TD
  A["挂载 MobileScrollbar"] --> B{"isAppleTouch 为真?"}
  B -- 是 --> C["不渲染：只留系统 overlay 指示器"]
  B -- 否 --> D{"找到已收起原生条的溢出容器?"}
  D -- 否 --> E["不渲染"]
  D -- 是 --> F{"支持滚动驱动动画?"}
  F -- 是 --> G["挂命名时间轴 + body 上的 timeline-scope；位置由合成线程算"]
  F -- 否 --> H["滚动回调每帧写 translate（主线程）"]
```

- 命名时间轴挂在滚动容器上（`scroll-timeline-name` / `scroll-timeline-axis: block`），滑块用
  `animation-timeline` 引用它。滑块是 `fixed` 的独立元素、不是滚动容器的后代，所以还要用
  `timeline-scope` 把时间轴提升到 `body` 作用域，否则引用不到。
- 位置由合成线程按滚动进度直接算，内容动一帧、滑块跟一帧；主线程被流式渲染占住时不再滞后。
- 支持现状：Chrome / Edge 115 起、Safari / iOS 26 起、Firefox 159 起。不支持的浏览器回退到
  `paint()` 每帧写位移：两条路径写的是同一个 `translate` 属性（支持时写 `style.translate`，
  不支持时写 `style.transform`），不会叠成两倍位移。

**两层结构**

```mermaid
flowchart TB
  T["轨道层：高度 = 容器可见高"] --> P["可走距离层：高度 = 轨道高 − 滑块高"]
  P --> S["滑块层：高度 = 轨道高 × 容器高 / 内容高"]
```

动画挂在**可走距离层**，关键帧只写静态的 `0` → `100.1%`，百分比按这一层自身高度换算。
关键帧里不引用任何实时变量：断点切换、内容加载都会改可走距离，关键帧一旦引用变量，每次变化都要
重新解析一遍，滚动动画会被移出合成线程——放大界面到手机断点后重新变慢就是这条路径。

**两个必须的细节**

- **终点放 100.1%**：进度到 100% 时动画被判 `finished`，合成器不再驱动它；再往回滚虽然
  `playState` 回到 `running`，帧率已经掉回主线程。关键帧的位移与 `animation-range` 的终点
  一起乘 1.001，两者配成一对，滚到底时动画仍全程 `running`。
- **`animation-fill-mode: both`**：滚到底那一格进度正好 100%，没有 fill 会把位移整个撤掉，
  滑块在最后一格弹回顶部。

**内容高度变化时一起重算什么**

内容长高（进场时尚未加载完、图片撑开、流式输出）要同时更新三样：可滚动距离、滑块长度、可走距离。
只更新可滚动距离，滑块会保留进场时量出的满高长条，之后按旧距离换算，表现为「滚动条变慢」。
触发者是观察滚动容器**直接子节点**的 `ResizeObserver`：回调发生在布局之后，读 `scrollHeight`
不必再排一次版。

结构变化（切会话、消息列表整块重挂载）会换掉被观察的节点，必须重建内容观察者；否则被换掉的节点
不再报尺寸，滑块停在切走前的长度，之后怎么加载都不恢复。

**MutationObserver 只看一层**

它只负责一件事：滚动容器换了（切页签、切会话）。所以只观察 `main` 的**直接子节点**，不递归子树——
流式输出改的是深层 DOM，那是内容 `ResizeObserver` 的工作。此前递归观察整棵 `main`，每帧都变，
只能靠 250ms 节流兜住，而节流触发的那一次就是强制布局。结构变化后要重新挑容器：切页签后内容变短、
容器不再溢出时把滑块收掉，否则它会停在上一页的进度上。

**指针交互**

外壳 16px、`touch-none`，按下滑轨即跳转（把滑块中心挪到指针位置），拖动按「可走距离 ↔
可滚动距离」换算。不挂 `aria-hidden`：它可点可拖，藏起来对读屏是误导；也不挂 `role="scrollbar"`：
滚动语义在滚动容器自己身上，键盘与读屏走原生那条路，再声明一遍只会制造「谁是真相」的问题。

**被否掉的方案**

| 方案 | 否掉的原因 |
|------|-----------|
| 原生条 + 给容器加底部 padding | padding 只让内容提前结束，原生条仍按容器整高绘制，末端照样穿到浮层旁边 |
| 滚动时每帧 `setState` 传进度 | 滚动容器与滑块一起重渲染，低端设备上滚动明显发涩；现在只有容器尺寸变化才进 React |
| 关键帧写成依赖内容高度的 `calc(var(...))` | 断点切换与内容加载都会改这个值，关键帧需重解析，动画被移出合成线程 |
| 动画终点写 100% | 滚到底后动画判 `finished`，合成器不再驱动，往回滚帧率掉回主线程 |
| iOS 上也画自绘条 | 系统 overlay 关不掉，必然两条并存 |
| 在滚动回调里读 `scrollHeight` / `clientHeight` | 每次读强制一次布局，滚动发涩的直接来源 |
| 给自绘条加 `role="scrollbar"` | 两套滚动语义并存，读屏与键盘认定的真相不一致 |

**自检**

没有自动化断言覆盖这个组件，下列项靠手工核对：

1. 滚到底再往回滚：滑块持续跟随，全程不掉帧（动画保持 `running`，不回到主线程）。
2. 滚到底：滑块停在底部，不弹回顶部。
3. 切页签 / 切会话：滑块长度与位置不残留上一页。
4. 从内容未加载完到加载完：滑块随之变短，「变慢」不再出现。
5. 放大到手机断点再切回桌面：滚动仍流畅（关键帧没有被重新解析）。
6. iPhone / iPad：只有系统指示器一根。

类型检查：

```bash
cd frontend
./node_modules/.bin/tsc -p tsconfig.json --noEmit
```

**代码位置**

- `frontend/src/components/MobileScrollbar.tsx`：`MobileScrollbar`、`thumbMetrics()`、`paint()`、
  `syncThumb()`、`recalc()`、`measure()`、`onPointerDown`。
- `frontend/src/index.css`：`.chat-scroll`（收起原生条 + 让位 padding）、`@keyframes x-scrollbar-thumb`、
  手机断点内的 `.pb-nav`。
- `frontend/src/utils/platform.ts`：`isAppleTouch()`。
- 挂载点：`components/Layout.tsx`（`<768px` 全局一根）、`components/ChatView.tsx`（`containerRef` + `always`）。
- 轨道底边的数字来源：聊天页容器上的 `data-composer-inset`，见「浮层让位」。

### 消息列表：实测优先的窗口化

聊天区（`components/ChatView.tsx`）在消息多时只渲染视口附近，但**高度以实测为准**：

- 每条渲染出来由 `ResizeObserver` 量真实高度写回 `measuredRef`；估算（`utils/scrollVirtual.ts` 的
  `estimateItemHeight`）只给还没渲染到的部分兜底。
- 实测值替换估算值时，如果这条**完全在视口上方**，把差值补到 `scrollTop`——它在上面变高会把
  下方内容整体推下去，不补就是「停一会儿自己跳一下」。视口内或下方变高不补。
- 加载更早历史用锚点元素（视口最上面那条消息的屏幕位置），不用 `scrollHeight` 差值——虚拟列表的
  `scrollHeight` 是累计估算值，用估算补估算会越补越偏。
- 200 条以下不虚拟化（`shouldVirtualize`），交给浏览器原生滚动，它自带滚动锚定。

判据都在 `utils/scrollVirtual.ts`，由 `npm run scroll:check` 的断言表钉住：宽度单位（中文 2、
英文 1）、行数与高度估算、虚拟化阈值、渲染窗口边界、补偿规则、进对话默认定位。改这套计算先跑它。

**进对话的默认定位与已读**

- 首条未读落在最新 `AUTO_LOCATE_RECENT`（10）条内时定位到它，否则停在最新（`shouldLocateUnread`）。
  定位到未读线后，在用户主动操作前，每次实测高度变化都会重新对齐目标，图片迟到加载不会把未读线推离视口。
- 贴底时内容变高（实测回填、图片与字体迟到加载、输入区变高抬高底部留白）后保持贴底。此前初始定位
  按 `scrollHeight` 计算，图片加载完成后列表变高，滚动位置不动，视口停在中间。
- 定位到某条消息由 `scrollToMessage` 完成，点引用条与跳转未读共用；跳到未读线使用 `scrollToUnread`，
  它让主线停在头部下方可见。虚拟列表下目标不在渲染窗口时，先按高度表滚动到该消息附近，渲染后对齐。
- 未读快照来自会话列表接口的 `first_unread_message_id`、`last_message_id` 与 `unread_count`。
  进入会话时取一次快照并立即清除列表项的未读角标；当前打开且页面可见的会话不显示未读角标。
  离开会话时，只为服务端尚未确认的入场未读与未看到的实时消息恢复本地未读。
- 已读接口返回服务端事务内计算的权威状态（`unread_count`、`first_unread_message_id`、`last_read_message_id`、`last_message_id`）。
  前端按 `last_message_id` 丢弃过期快照，其余情况用快照覆盖列表项；响应缺少快照或请求失败时重拉会话列表。
  实时消息按 id 与会话最后消息比较，同一条消息不重复累计未读。完整契约见 [read_state.md](./read_state.md)。
- 未读线指向快照区间内最旧的未打勾消息。打勾集合只保存在内存中，切换会话时清空。
  消息区可见范围以消息滚动容器为基准：由容器的 scrollTop 与 clientHeight 扣除顶部悬浮头部、
  提示条与底部悬浮输入区得到。消息可见高度达到自身高度与消息区可见高度较小值的一半
  （长消息按覆盖消息区一半以上计算）才进入前沿候选；滚动停止 80 毫秒后，取可见消息中
  达到判据的最新一条作为已读前沿，前沿及之前的未读候选与实时消息视为看过，不设停留时长。
  页面隐藏时不结算。主线只向下移动，主线移动前的旧位置保留淡色残留线。
  未读线目标消息与消息区可见范围有交集时视为可见，不显示距离提示。线在消息区可见范围
  上方时显示「距未读线还有 N 条消息」；线在下方时显示「下方有未读消息」，不显示条数；
  首条未读未加载时显示「上方有未读消息」。未读提示胶囊右侧带清空按钮（×）：
  点击后本次入场未读区间全部标为已看，收起提示与主线并保留淡色残留线，不滚动消息区；切换会话后重置。
- 未读线、提示与底部按钮归 `MessageList` 持有；`useUnreadLine` 在滚动停止 80 毫秒后结算一次，
  滚动回调不读取 DOM 矩形，也不写入 React 状态。主线为绝对定位的零高度分界，位于消息间隙中央
  （舒适样式 20 像素、紧凑样式 12 像素的一半），文案固定为「以下为新消息」，不带圆点与数量。
  底部控件纵向排列：未读提示在上，回到底部按钮在下；存在实时未看消息时由「N 条新消息」按钮承担回到底部操作。
- 已读游标由 `useReadCursor` 上报：每个会话只有一个 `last_read_message_id`，只前进不回退，
  同一时刻只有一个请求在途，400 毫秒内的多次触发合并为一次并取最大消息 id，切换会话或卸载时立即发出待发目标。
  打开会话且页面可见时自动标读请求不携带 `last_read_message_id`，由服务端推进到请求时的最新消息；
  贴底跟随时随新消息按客户端已知最大消息 id 推进；滚离底部时不推进。消息区把一条入场后的实时消息判定为已看（已读前沿覆盖到它）时，按已看消息的最大 id 上报已读，不要求贴底。

### 真实页面长什么样（控制台 → 对话日志）

共享下划线页签 + 白卡 + 三条带左侧填充的滑杆：

![控制台对话日志页](../assets/screenshots/ui/ui-convlog.png)

---

## 6. 新增一个视觉变体怎么做

1. 先想清楚它是不是已有变体的组合——八成是。
2. 需要新变体时，**只改 `index.css` 的 `@layer components`**（例如加 `.btn-tinted`），
   再在 `components/ui/Button.tsx` 的 `VARIANT_CLASS` 里登记名字。
3. 不要在页面里就地拼一套新外观；那样下一个人又得改一遍全站。

## 7. 自检（提交前跑一遍）

```bash
# 在仓库的 frontend 目录运行
./node_modules/.bin/tsc -p tsconfig.json --noEmit
# i18n 四道闸门（等价于 npm run i18n:check）
node scripts/check-i18n.mjs
node scripts/check-i18n-keys.mjs
node scripts/check-i18n-parity.mjs
node scripts/check-i18n-hardcoded.mjs
# 外观、特效与引用纯逻辑闸门
node scripts/check-appearance.mjs
node scripts/check-effects.mjs
node scripts/check-reply-preview.mjs

# 别让旧的裸写法回流（数字应逐步下降，不应上升）
cd frontend/src
grep -rho "rounded-\(lg\|xl\|2xl\|md\)\b" --include=*.tsx . | wc -l
grep -rho "z-\[[0-9]*\]\|z-50\b" --include=*.tsx . | wc -l
grep -rho "text-\[1[0-9]px\]" --include=*.tsx . | wc -l

# 手写滑杆：只该剩 components/ui/Slider.tsx 一处（黑底浮层那类除外）
grep -rl 'type="range"' --include=*.tsx . | grep -v 'components/ui/Slider.tsx'

# 灰底卡片：数字应逐步降到 0
grep -rn 'bg-elevated' --include=*.tsx . | grep 'rounded-card' | wc -l
```

界面改完还要**截图对比**（`node scripts/screenshot/run.mjs`），别只靠类型检查。
本文档里那两张配图这样重出（输出到 `docs/assets/screenshots/ui/`）：

```bash
node scripts/screenshot/run.mjs --only ui-components,ui-convlog
```

## 8. 文案与 i18n

- 文案按命名空间分文件：`src/i18n/ns/<ns>.ts`，一个命名空间一个文件，三语（zh/en/ja）同序；
  新增命名空间不用改脚本，`check-i18n.mjs` 自动发现。
- 调用点写 `t('<ns>:<key>')`。**没有冒号就按 `common` 命名空间查**——所以拆命名空间之前的点号写法
  （`i18nKey: 'settings.chinese'`）在新结构下必然取不到，`t()` 查不到就把传入的 path 原样回显，
  界面上看到的就是 key 本身。最容易漏的是"藏在数据表里的 key"：`i18nKey / labelKey / keyLabel / descKey / hintKey`。
- **同一句话只留一个 key**：字段里别写裸文案（`labelKey: 'UI 缩放'` 等于没翻译）；页面标题优先复用导航的
  key（`nav:worlds`），别再造一个「群视界」。
- **提示的语气不要从文案里猜**。`msg.includes('失败')` 换语言就失灵——英文 "failed"、日文「失敗」都
  匹配不上中文关键词，红色提示会变绿。语气在产生提示的那一刻就是确定的（try/catch 走哪一支），
  用 `src/hooks/useNotice.ts`：`ok()/fail()/clear()` + `NOTICE_TEXT_CLASS` / `NOTICE_BOX_CLASS`，配色也只在那里定义。

四道闸门（`npm run i18n:check` 一次跑完，CI 阻断）：

| 闸门 | 抓什么 |
| --- | --- |
| `scripts/check-i18n.mjs` | 静态字面量：用了但字典里没有、字典文件没在 `translations.ts` 登记（漏登记＝整段裸 key） |
| `scripts/check-i18n-keys.mjs` | 拿**真字典**（esbuild 就地转译 `ns/*.ts`）逐个解析调用点，含动态 key 的数据表；另抓点号旧形式、key 字段写成裸文案 |
| `scripts/check-i18n-parity.mjs` | **字典自身**：三语键集合不一致、同一键的占位符集合不一致（`{count}` / `{name}`）、空值。这类错没有调用点可循，只在某一种语言的界面上静默变形 |
| `scripts/check-i18n-hardcoded.mjs` | **反方向**：可见文案压根没走 `t()`。用 TypeScript AST 只审白名单位置（JSX 文本 + `title` / `placeholder` / `aria-label` 等属性），`className` / `href` / `data-*` 不审；语言无关文本自动放行；存量棘轮只减不增 |

字典解析只有一处：`scripts/lib/i18n-dicts.mjs`（esbuild 转译后真 import），前三道共用。
三语本来就不该一致的情况（例如文案在示范 `{变量名}` 这种格式）在 `check-i18n-parity.mjs` 的
`EXEMPT` 里登记理由；登记了却不再命中会报「过期例外」，逼你回来删。

第四道是反方向：前三道都从「源码里用了什么 key」出发，看不见「可见文案压根没写 `t()`」。
判据只有一条——**这段文字会不会被非中文用户看到并需要理解**：会，就必须走 i18n；不会（`UTF-8`、
`worlds/`、`yyyy-MM-dd`），由 `scripts/lib/i18n-hardcoded-policy.mjs` 的语言无关判据自动放行，
不往字典里塞三份一样的文案。存量在 `frontend/i18n-hardcoded-baseline.json`，只减不增；
确属有意不翻的，在上一行写 `// i18n-exempt: 理由`，理由必填，登记了却没命中会报「过期豁免」。

## 9. 密钥 / Token 输入（SecretInput）

**不要把 Token 输入框写成 `type="password"`。** 浏览器会把 `type=password` 当成「账号密码」：
自动填入你保存的用户名/密码、提交后弹「是否保存密码」、框边冒出密码管理器的钥匙图标。
对一串 API Key 来说这三件事都是误导——用户会以为自己存的账号被填进去了。

统一用 `components/ui/SecretInput`：

```tsx
import { SecretInput } from '../components/ui'

<SecretInput
  value={token}
  onChange={(e) => setToken(e.target.value)}
  wrapperClassName="w-full"          // 布局类挂在包裹层：flex-1 / w-full
  placeholder={hasToken ? t('admin:tokenConfiguredPlaceholder') : ''}
/>
```

- 遮蔽是**纯视觉**的：始终 `type="text"`，靠 `-webkit-text-security: disc` 画点；
  只有极少数不支持该属性的浏览器才退回原生 `type=password`（同时关闭自动填充）。
- 自带 24px 圆形眼睛按钮（`.icon-btn-xs .icon-btn-pill`），不要在外面再手写一个切换按钮。
- 自带的 `autoComplete="off"` + `data-1p-ignore` / `data-lpignore` / `data-bwignore` 是给密码管理器的忽略标记，别删。
- 尺寸跟 `.field` 一致：默认 32px 胶囊；`fieldSize="lg"` 走 `.field-lg`（40px 圆角）。

**真·账号密码**（登录、管理员重置/创建用户）仍用原生 `type="password"`——这类场景浏览器的密码管理器是对的，
旁边加 `{/* ui-standard-ignore: 账号密码，浏览器密码管理器本来就该管 */}` 说明这是有意的。

闸门：`scripts/check-ui.mjs` 扫到 `type="password"` 且没有 `ui-standard-ignore` 就报错，
所以这条规矩不靠记性，靠 CI。

## 10. 左栏收起（四处同一套）

聊天列表、设置、DSH、控制台四处左栏都能收起，状态与动作只有一份：

- 状态：`hooks/useRailCollapsed`（localStorage 布尔，键各自独立：`chat_sidebar_collapsed` / `settings_sidebar_collapsed` / `dsh_sidebar_collapsed` / `admin_rail_collapsed`）
- 宽度：收起后 `RAIL_COLLAPSED_WIDTH`（52px）
- 图标：收起 `‹`（ChevronLeft），展开 `›`（ChevronRight）；只有 DSH 顶栏用 `☰`（Menu），避免和旁边的返回箭头混淆
- 聊天列表收起后是一列头像（复用 `GroupAvatarGroup` / `DmAvatar`，私信圆形、群聊圆角方块）；点收起时用 FLIP 把头像从列表位置平移过去——只动 transform，起点在视口外或系统开了「减少动态效果」时不做
- 分组：收起态按「置顶 / 群聊 / 私信」分段，线拉通整栏、线下一层竖向渐变淡出；这条线本身就是该组的折叠开关（展开态则是整行可点）
- 颜色一律沿用现有语义色（`bg-surface` / `border-border` / `hover:bg-elevated` / `primary-*`），不为收起态另造一套

> 聊天列表**还有一层形态判定**（什么时候常驻、什么时候浮层、展开是推挤还是覆盖），
> 由 `utils/chatSidebarMode.ts` 一个纯函数决定，见
> [聊天会话列表：形态与断点](./chat_sidebar.md)。窄屏、以及 `/chat` 列表页（`<1024` 时整页铺满）
> 都没有「收起成头像列」这回事。

## 11. 表情包的显示档位

插件在 `emoji.json` 里挑档，渲染层只认档名：

- `default_size`（整包）/ `size`（单张）：`s` / `m` / `l`，不写就是 `m`
- 只影响**输入框表情面板**（`s` 20px、`m` 56px、`l` 84px）；消息正文里发出去的表情尺寸不变
- 面板按表情包用 `UnderlineTabs` 分页——换的是「一屏表情」，属于切换视图

## 12. 表情在 AI 上下文里的样子

表情落库时会被拆成「正文 + 图片附件」，字节层面和随手发的一张图没有区别。为了 AI 读得懂，附件快照里带一份身份（`emoji.pack/id/name`），上下文层按它铺**段行**（装配点 `app/chat/entry.py` → `utils/multimodal.attachment_segments`）：

- 新消息的表情 → `- 表情：名字`（群聊/私信上下文与 `expand_message` 共用这一套）
- 普通图片 → `- 图片`（多附件时带号：`- 图片 2`）；语音 → `- 语音 4"：<文稿>`；其余 → `- 文件 名字（大小）`
- **表情有两种**（2026-11-14 定，见 `plugin/catalog`）：有 unicode 的**字符表情**在入口就换成正文字符，
  段层不管；**只有图**的那一类才走上面这条「表情」段——正文里什么都没了，全靠段说明"这是表情、叫什么"
- **不回溯**：已经进账本的旧消息不重写，仍是旧排版（`[图片]` / `[表情:名字]`），
  等它 compact 时按新版重渲染（2026-11-22 的不回溯口径 + 2026-12-01 的 render v2 迁移）

名字要能被 AI 原样抄回正文（`:id:` / 字符是入口认的写法，`[表情:名字]` 是兼容写法），所以 `emoji_face` 会去掉名字里的 `[`/`]` 与换行、截到 24 字——往返不回来的名字等于没标。

---

## 6. 聊天消息列表与全局交互底座

- **职责边界**：`components/chat/MessageList.tsx` 持有滚动容器、虚拟窗口、实测高度、上下哨兵、未读线、未读提示与底部按钮；`ChatView` 只持有消息数据、加载、发送、入场未读快照与实时未看队列。滚动状态变化只重渲染列表，不重渲染聊天页。
- **滚动不写 React 状态**：消息条数不超过 200 时不更新 `scrollTop` 与 `viewportH`；虚拟化会话只在渲染窗口跨越条目或视口高度变化时更新。自动滚动（平滑定位、回到底部）期间虚拟窗口仍按滚动位置更新，贴底状态等自动滚动结束后结算。`useUnreadLine` 在滚动停止 80 毫秒后读取一次几何位置并结算，滚动回调不调用 `getBoundingClientRect`。
- **气泡 memo**：`onReply`、`onJumpToMessage` 等回调保持稳定；引用数据按消息 id 预计算（`replyToMap`）；消息列表的 ref 回调按 id 缓存。新增传给 `MessageBubble` 的对象或函数 prop 必须保持引用稳定。
- **输入与草稿**：`ChatInput` 是草稿唯一所有者，读写走 `utils/draftStorage.ts`；键盘判定走 `utils/chatKeys.ts`。
- **弹窗与确认**：所有弹窗使用 `Dialog` / `Modal`；嵌套滚动锁与 ESC 由 `utils/dialogStack.ts` 统一管理；确认使用 `confirmAsync`，不调用原生 `confirm` / `alert` / `prompt`。
- **全局提示与输入**：轻量提示走 `utils/toast.ts` 的 `notify` / `notifyOk` / `notifyFail`，`ToastHost` 挂在 `Layout`；需要用户输入走 `promptAsync`，对应 `PromptHost`；两者不阻塞页面。
- **未读线与本地打勾**：未读线模型与断言在 `utils/unreadViewport.ts` 与 `scripts/check-unread-viewport.mjs`；实时可见判定、打勾与结算在 `components/chat/useUnreadLine.ts`；视觉在 `components/chat/UnreadLine.tsx`。线在视口上方时显示「距未读线还有 N 条消息」，线在下方时显示「下方有未读消息」，首条未读未加载时显示「上方有未读消息」。底部控件与「N 条新消息」、回到底部按钮纵向排列，回到底部按钮不被未读提示替换。
- **已读状态**：`utils/chatReadState.ts` 提供消息 id 边界、服务端已读快照解析、快照覆盖判据、实时消息关系与已读目标合并，断言在 `scripts/check-read-state.mjs`；`hooks/useReadCursor.ts` 合并与串行上报已读目标并消费响应快照；`hooks/useChatLists.ts` 用 `applyReadSnapshot` 覆盖本地未读，`openConversationUnread`、`restoreConversationUnread` 与 `markConversationRead` 负责入场快照与本地即时清零；阅读态在 `hooks/useReadingConversation.ts` 中拆分为打开状态与贴底跟随状态。完整契约见 [read_state.md](./read_state.md)。
 - **免打扰与未读呈现**：判定唯一来源是 `utils/dnd.ts`（`isDndActive`、`isConversationMuted`、`unreadIndicator`、`totalUnread`），断言在 `scripts/check-dnd.mjs`。字段非空不等于生效：按到期时间判断，群看 `dnd_until`，私信看 `my_dnd_until`；取消后的哨兵值与过期时间不生效。免打扰会话只显示红点，不显示未读数字，不计入群聊/私信分组合计与浏览器标题未读；未读状态切换（顶栏、群设置、私信顶栏、私信设置）写回 `useChatLists`，共享列表与通知缓存同步更新。站内浮窗只在点名到个人时穿透群免打扰，`@all` 不穿透；免打扰私信不弹通知。后端列表与详情用 `active_until` 只返回未过期时间，私信永久免打扰落成 `2099-12-31`，取消写 `NULL`。
- **聊天内搜索**：聊天头部操作区的搜索按钮派发 `chat:search:open` 事件，`ChatView` 监听并在 `Ctrl+F` / `⌘+F` 时打开；`components/chat/ChatSearch.tsx` 持有搜索栏、结果面板与命中步进，`utils/messageSearch.ts` 提供高亮、分页合并、步进与响应归一化，断言在 `scripts/check-chat-search.mjs`。搜索栏覆盖聊天头部，结果面板浮在消息区上方并留出底部输入区；定位消息使用 `[data-message-id].chat-search-hit` 高亮；目标在窗口内时平滑滚到消息可见区中央（长消息顶部对齐），窗口替换后即时落位，定位算法与到达判定由 `check-scroll-locate.mjs` 钉住。高亮在定位到达后切换：移动期间保留上一条命中的高亮，到达后新高亮与旧高亮同帧切换；清空与关闭立即清除。历史窗口定位与实时消息、已读的协作规则见 [chat_search.md](./chat_search.md)。
- **鉴权与错误**：读取 token 只走 `api/baseUrl.ts` 的 `getAccessToken()`，请求头只走 `api/client.ts` 的 `authHeaders()`；错误文案统一用 `errorMessage(e)`，不读取 `e.response.data.detail`。


---

## 13. 外观插件与事件特效

外观由主题、配色与事件特效三层组成。协议细节见 [外观插件开发指南](../../plugin-dev/appearance-plugins.md)。

### 13.1 变量分层

| 层 | CSS 变量 | 来源 | 默认值 |
| --- | --- | --- | --- |
| 结构色 | `--tw-canvas`、`--tw-surface`、`--tw-elevated`、`--tw-border`、`--tw-text-primary/secondary/muted` | 主题 `tokens`；写入 `r g b` 三元组 | `index.css` 的 `:root` 与 `.dark` |
| 颜色组 | `--tw-primary-*`、`--tw-accent-*`、`--tw-mint-*`、`--tw-azure-*`、`--tw-cyan-*`、`--tw-rose-*`、`--tw-bubble`、`--tw-bubble-ink`、`--tw-bubble-glow` | 主题推荐配色为底；自定义色或配色插件按颜色来源覆盖 | `index.css` 的 `:root` 与 `.dark` |
| 角色色 | `--tw-action-bg/hover/ink`、`--tw-danger-bg/hover/ink`、`--tw-success-bg/hover/ink`、`--tw-accent-bg/hover/ink`、`--tw-focus-ring` | 主题 `roles` | `index.css` 的 `:root` |
| 材质 | `--tw-bubble-face-bg/border/shadow/radius`、`--tw-bubble-self-bg/border/shadow/radius` | 主题 `material`；未声明时使用核心默认值 | `index.css` 的 `:root` 与 `.dark` |
| 排版 | `--tw-bubble-face-ink-rgb`、`--tw-bubble-self-ink-rgb`、`--tw-bubble-font-family`、`--tw-bubble-font-size`、`--tw-bubble-font-weight`、`--tw-bubble-line-height` | 主题 `typography`；未声明时使用核心默认值（正文 14px、400 字重、1.625 行高、继承页面字体） | `index.css` 的 `:root` |
| 阴影档位 | `--tw-elev-sm/md/lg/xl/2xl` | 主题 `material` 的 `elev_*` | Tailwind `shadow-sm` 至 `shadow-2xl` 的等价阴影 |
| 表面 | `--tw-sidebar`、`--tw-chatlist`、`--tw-contacts`、`--tw-list-hover`、`--tw-list-active`、`--tw-list-active-border`、`--tw-list-active-ink`；表格 `--tw-table-head/zebra/hover/border` 及 `-light`/`-dark` 两套 | 主题 `surfaces`；表格同时写入浅色与深色两套，主题未声明时按对应模式的 `primary` 色阶推导 | `index.css` 的 `:root` 与 `.dark` |
| 形状 | `--r-control`、`--r-card`、`--r-dialog` | 主题 `shapes` | `index.css` 的 `:root`（8px / 16px / 16px） |
| 滚动条 | `--tw-scrollbar-thumb`、`--tw-scrollbar-thumb-hover`、`--tw-scrollbar-track`、`--scrollbar-w`、`--tw-scrollbar-radius` | 主题 `scrollbar`；未声明时使用核心默认值 | `index.css` 的 `:root` 与 `.dark` |
| 列表 | `--tw-list-row-px`、`--tw-list-row-py`、`--tw-list-divider`、`--tw-list-active-bar-w` | 主题 `lists`；颜色继续取 `surfaces` 的 `list_*` | `index.css` 的 `:root` |
| 页面 | `--tw-*` 中在 `pages` 声明的结构色与表面色 | 主题 `pages`；写入 `Layout` 的 `[data-page]` 节点，不写 `:root` | 根变量与核心默认值 |
| 主题美术 | `--theme-art-<key>` | 主题 `art` 当前明暗模式下的资源，值为 `url("/api/plugins/{id}/art/{path}?v={hash}")` | 应用时写入；切换主题时按 `--theme-art-` 前缀清理；首屏快照同时保存 |

规则：

- 外观变量由 `utils/appearance/apply.ts` 写入，首屏快照由 `utils/appearance/storage.ts` 的 `bootstrapAppearance` 写回，快照包含 `--tw-*` 与 `--theme-art-*`；页面级变量由 `computePageVars` 计算并由 `Layout` 写入 `[data-page]` 节点；组件与页面不直接 `setProperty` 这些变量。主题美术资源的地址由主题插件 id、资源路径与内容哈希组成，切换主题时清理上一次写入的全部 `--theme-art-*` 变量。
- 主题卡片与主题工坊预览由 `StyleThumb` 渲染；`computeStylePreviewVars` 把主题缺省的材质、排版、滚动条、列表与配色补齐为核心默认值，再复用 `computeAppearanceVars` 计算变量，并按当前明暗模式写入美术资源变量。主题卡片在隔离 iframe 中加载该主题的 `theme.css` 并绘制 `.theme-scene` 场景；场景图片使用带 origin 的绝对地址，iframe 使用 `loading="lazy"`，未选中卡片不播放动画。经典主题与主题工坊的颜色预览只使用变量。预览容器不继承当前生效主题的变量，并随明暗模式、颜色来源与调色台未保存预览值更新。
- 外观设置页面：`AppearanceSettings` 使用 `UnderlineTabs` 分「显示」「主题」「配色」「特效」与「工具」页签；「工具」页签在存在可用的工具插件或账号为管理员时显示。「显示」页签包含深色模式、消息密度与 `ChatListSettings`（会话列表的显示与展开方式）。页签内容保持挂载，切换页签不重建主题缩略图 iframe。主题卡片由 `StylePicker` 渲染，只显示预览与名称，预览使用 `StyleThumb` 的 `compact` 变体（不显示列表行与滚动条）；`IconButton` 打开 `StyleDetailDialog`，弹窗与主题工坊使用完整预览，并展示描述、版本、作者与插件 id，提供当前主题状态与应用按钮。
- 内置主题位于 `backend/plugins/skin-*`；每个主题均提供浅色与深色模式的气泡材质（背景、描边、阴影、圆角）、完整排版（文字色、字体、字号、字重、行高）、滚动条、列表与页面配色字段，并提供 `theme.css`。10 个内置主题使用 `.theme-scene` 场景层；`skin-minimal` 只填充纯色画布，其余主题绘制背景与装饰；内置主题均不包含动画。`skin-ink` 在 `style.json` 的 `art` 中声明浅色与深色各 1 张场景位图，素材位于 `backend/plugins/skin-ink/assets/`，由 `backend/scripts/generate_ink_theme_art.py` 生成；场景图包含远山、中山、近山、山腰云雾、水下倒影与深色冷月，山体为纯灰淡墨色块且不绘制轮廓线；`theme.css` 直接绘制这一张图，不含动画。内置主题的常驻顶栏、侧栏、会话列表与卡片不使用 `backdrop-filter`。`skin-terminal` 提供 `surfaces` 与 `shapes` 示例，`skin-paper` 等主题提供 `pages` 覆盖。
- 表面字段：`--tw-sidebar` 用于主导航底色，`--tw-chatlist` 用于会话列表，`--tw-contacts` 用于通讯录页；`--tw-list-hover` 用于列表与导航行悬停，`--tw-list-active`、`--tw-list-active-border`、`--tw-list-active-ink` 用于选中态；表格通过 `--tw-table-*` 读取，深浅两套由 `:root` / `.dark` 选择，深色气泡使用 inline 变量取深色套。表格未声明表面时按主题主色色阶推导；悬停色叠在行底色上，斑马行同样生效。
- 列表语义类：`.list-row` 使用 `--tw-list-row-px` 与 `--tw-list-row-py`；`.list-active-bar` 在选中行（`.is-active`）取 `--tw-list-active-bar-w` 与 `--tw-list-active-border`；`.list-divide` 与 `.list-divider-b` 使用 `--tw-list-divider`。会话列表使用 `.list-row` 与 `.list-active-bar`；通讯录行与搜索浮层行使用 `.list-row`，容器使用 `.list-divide`；`ListPanel` 表格行使用 `.list-divider-b`；侧栏主导航项保持自身内边距。
- 滚动条：`--scrollbar-w`、`--tw-scrollbar-thumb`、`--tw-scrollbar-thumb-hover`、`--tw-scrollbar-track` 与 `--tw-scrollbar-radius` 由主题 `scrollbar` 字段写入；Chromium 与 Safari 使用 `::-webkit-scrollbar`，Firefox 使用 `scrollbar-color`。`.no-scrollbar`、`.chat-scroll` 与 `.pb-nav` 保持隐藏规则；`MobileScrollbar` 自绘条保持固定几何，不读取主题滚动条字段。
- 形状字段写入 `--r-control`、`--r-card`、`--r-dialog`，覆盖 `rounded-control`、`rounded-card`、`rounded-dialog` 的圆角；按钮与单行输入保持胶囊形态，主题 CSS 可以覆盖 `.btn`。聊天输入框圆角由 `--r-composer` 控制（默认 22px），主题 CSS 覆盖为与 `.btn` 相同的数值；`.glass-float--input` 读取该变量，DSH 对话输入区复用同一类。
- 主题 CSS：根元素 `data-theme` 记录当前生效主题插件 id；`utils/appearance/themeCss.ts` 只在当前主题插件带 `theme_css_hash` 时维护一个 `<link data-theme-css>`，停用或切换时替换或移除。服务端把选择器改写为 `[data-theme]` 作用域，允许顶层 `@keyframes` 与 animation 长写属性，关键帧只允许 `transform`、`opacity`、`filter`；动画声明自动包进 `prefers-reduced-motion: no-preference`，并拒绝外部资源、脚本样式、`animation` 简写与 `will-change`。页面节点带 `[data-page]`，主题 CSS 可用 `[data-page="页面标识"]`、`&.dark` 与稳定组件类限定范围；选择器清单见开发指南 11.1 节。
- 主题场景层：`Layout` 在外壳根节点内渲染 `aria-hidden` 的 `.theme-scene`（含三个 `.theme-scene-layer`），默认 `display: none`；每个子层自身与 `::before`、`::after` 组成一个绘制面，共九个绘制面。`.app-shell` 以 `isolation: isolate` 创建层叠上下文，场景层以 `z-index: -1` 固定在内容下方，不接收指针事件，打印时隐藏。场景层继承 `[data-page]` 节点上的页面变量，主题 CSS 将 `.theme-scene` 设为 `display: block` 后绘制背景、装饰与美术图片。
- 外壳语义类：`.app-shell` 为 `[data-page]` 节点，`.app-main` 为主内容区，`.page-canvas` 为 `PageShell` 根节点，`.chat-canvas` 为消息滚动区与无会话空态；`.sidebar-surface`、`.chatlist-surface`、`.contacts-surface` 分别用于主导航、会话列表与通讯录表面。主题 CSS 将这些容器改为透明或半透明后，场景层才在内容下方显示。
- 收起态会话栏：会话列表收起后根节点带 `.chatlist-surface.is-rail`，并包含 `.chatlist-rail-head`、`.chatlist-rail-body`、`.chatlist-rail-section`、`.chatlist-rail-divider`、`.chatlist-rail-fold`、`.chatlist-rail-item`（选中态 `.is-active`）与 `.chatlist-rail-unread`。默认选中框与分隔线定义在 `index.css`，10 个内置主题提供各自的竖栏背景、分隔线、折叠按钮与选中框样式。
- 气泡正文文字色由 `--tw-bubble-face-ink` / `--tw-bubble-self-ink` 控制（在 `.bubble-content` 上通过 `text-[color:var(--tw-*)]` 引用）；背景层圆角由 `--tw-bubble-*-radius` 控制。气泡内描边按钮（如 Mermaid 展开）通过 `currentColor` 取气泡文字色；纯附件消息不画气泡，文件胶囊与引用条按页面级浅底配色，不套用深色气泡样式；浅色文字气泡在 `.bubble-content` 上添加 `bubble-ink-light`，代码高亮的深色底配色据此生效。气泡内部套件（表格、链接、彩色文字、附件按钮、引用条等）通过 `hooks/useBubbleDark.ts` 选择浅底或深底配色：`utils/appearance/bubble.ts` 的 `resolveBubbleInkIsLight` 取当前生效文字色（`typography` 声明的值，或默认 `$text-primary` / `$bubble-ink`），相对亮度高于 0.5 时使用深底配色，否则使用浅底配色；主题推荐配色、自定义色或配色插件覆盖 `bubble_ink` 时自己气泡的明暗随之切换。
- 角色色与材质值使用 `$css-key` 或 `rgb(var(--tw-*) / alpha)` 引用颜色变量；不写裸色值以外的外部资源。
- 阴影统一使用 `.elev-sm` 至 `.elev-2xl` 语义类与 `.hover-elev-md`、`.active-elev-lg` 交互类；不使用 Tailwind `shadow-*` 大小类、`shadow-black/30` 颜色修饰类或 `shadow-[...]` 自定义值。
- 灰阶使用主题语义色（`text-textMuted`、`text-textSecondary`、`bg-elevated`、`border-border` 等）；不使用 `slate`、`gray`、`zinc`、`neutral`、`stone` 命名色阶。白字与半透明遮罩作为中性色保留。
- 头像、间距、消息间距与头像字号通过根属性 `data-ui-density` 驱动：`--msg-gap`（6px / 桌面 12px；紧凑 4px / 桌面 8px）、`--msg-mb`（20px；紧凑 12px）、`--avatar-size`（32px / 桌面 36px；紧凑 24px / 桌面 28px）、`--avatar-text-size`（12px / 桌面 14px；紧凑 12px）。
- `.msg-enter` 只在 `html[data-effect-appear="default"]` 下播放核心 `fadeIn`；系统开启减少动效时关闭。
- 插件列表只在页面可见时轮询；响应内容与当前列表相同时保持原引用；外观列表请求同一时刻只保留一个。
- 主题、配色与特效切换先应用本地乐观状态，目标控件显示处理中标记；提交失败时回滚并提示；队列清空后延迟一次列表校准。纯函数 `applyPluginPref` 与 `disableStylePlugins` 实现本地生效集合，由 `check-appearance` 钉住同类别互斥与默认主题回退。
- 页面切换反馈由 `NavigationFeedback` 提供：非首屏页面使用 `pageRegistry.routeLazy` 的路由级懒加载，导航进入 `loading` 状态后显示顶部进度条，超过 140 毫秒显示「加载中…」提示；进度条样式为 `.nav-progress` / `.nav-progress-bar`。侧边栏与移动端导航在悬停、聚焦或触摸时调用 `preloadPath` 预取目标页面分包。
- 新增页面使用 `routeLazy` 注册，不使用 `React.lazy` 包裹组件：组件级懒加载在路由保留旧页面时不触发 `useNavigation`，顶部进度条不会出现。

### 13.2 事件特效

- 统一事件表位于 `utils/events.ts`；组件不派发 `window` 自定义事件。业务事件与 7 个表现事件都在同一张表内声明载荷类型。
- 表现事件：`message:appear`、`message:reply`、`message:mention`、`message:revoke`、`message:send`、`unread:locate`、`typing`。消息事件派发时目标行已带 `data-message-id`，输入状态条带 `data-effect-typing`。
- 特效编译位于 `utils/effects/css.ts`：关键帧名称加 `fx-<插件>-<事件>-` 前缀，规则限定在 `[data-fx-active="<插件>|<事件>"]`，并包在 `prefers-reduced-motion: no-preference` 内。
- 调度位于 `utils/effects/runtime.ts`：同一消息同一事件只播放一次；同一元素按 `message:send` > `message:mention` > `message:appear` > `message:reply` > 其他保留一个；同时最多 4 个；页面不可见或目标不在视口内不播放；历史加载不派发事件。
- `runtime: css-filters` 的特效插件参数由 `config_schema` 渲染，参数保存在 `ui_prefs.effect_params`；多个此类插件同时生效时按插件 id 升序取第一个。
- 文案、注释与文档按 `official-copy` 规范书写；新增可见文案同步 `i18n/ns/appearance.ts` 三语。

### 13.3 检查

- `scripts/check-appearance.mjs`：核心默认值与 `index.css` 一致性、偏好归一化、颜色来源叠加、根变量计算、主题预览变量、表面/形状/滚动条/列表/页面变量、页面路径解析、主题场景层与预览隔离、跨端协议清单、绑定合并、特效参数归一化与旧魔视界迁移。
- `scripts/check-effects.mjs`：事件动画编译、作用域、减少动效包裹与绑定解析。
- 后端 `tests/test_plugin_appearance.py`：载荷校验、表面/形状/滚动条/列表/页面字段、默认偏好、互斥、校验接口（含主题 CSS）、安装包校验、导出、内置主题圆角与排版完整性、气泡文字对比度、外观载荷与主题 CSS 缓存。
- 后端 `tests/test_theme_css.py`：主题 CSS 作用域改写、at-rule 处理、禁止项、行号错误、体积/规则/选择器预算、关键帧与动画长写属性、减少动效包裹、动画预算与全部内置主题包校验。
