/**
 * 统一 UI 组件库出口
 *
 * 全站唯一的视觉实现来源：
 *   PageShell  页面骨架（根容器 + 标题栏 + 内容宽度）
 *   ContentColumn 居中内容列 + 拖条（宽度档位见 pageWidth.ts，所有单列页面共用）
 *   WidthHandles  居中列两侧的拖条（对话列与内容列共用）
 *   PageHeader 页面标题栏
 *   MobileMenuButton 手机端 ☰（打开全局侧栏；PageShell 自动给一级页注入）
 *   SaveButton           统一保存按钮（可保存 / 保存中 / 已保存三态）
 *   DialogFooter         弹窗底部操作条（内边距与安全区只在这里定义）
 *   Button / IconButton  按钮与图标按钮
 *   Input / Select       表单控件
 *   EditableText         「显示 + 编辑」字段（收起态展示现有文字，铅笔点开才出输入框）
 *   SecretInput          密钥 / Token 输入（不用 type=password，避免被当成账号密码自动填充）
 *   PasswordInput        真·账号密码（原生 password + 眼睛按钮）
 *   AutoHeight           内容变高变矮的平滑过渡（量高度 + transition；有使用前必读的三条约束）
 *   Card                 卡片区块
 *   Modal / Dialog       弹窗（带卡片 / 只有遮罩）
 *   ListPanel            紧凑列表外壳（表格 + 标题 + 工具条 + 空态）
 *   ExpandPanel          列表里"就地展开"的详情块
 *   EmptyState           空状态
 *   Badge                胶囊标签
 *   UnderlineTabs        下划线页签（页面级 / 卡片内二级共用一份画法）
 *   Pager                分页条（列表不铺开，一次给一页）
 *   Slider / SliderField 滑杆与带标签的滑杆（左侧填充 + 相对拖拽）
 *   confirmAsync / ConfirmDialogHost  确认弹窗
 *   ToastHost / PromptHost  全局轻提示与输入弹窗宿主
 *   HelpTip              「？」帮助：点一下开小浮层（长说明不再占一行）
 *
 * 视觉规范定义在 index.css 的 @layer components（.btn / .field / .card / .chip /
 * .icon-btn），组件只是它的 React 外壳；手写标签请直接用语义类，不要再写裸 Tailwind 组合。
 */
export { default as Button } from './Button'
export { default as IconButton } from './IconButton'
export { default as RotateSquareIcon } from './RotateSquareIcon'
export { default as Input } from './Input'
export { default as EditableText } from './EditableText'
export { default as SecretInput } from './SecretInput'
export { default as PasswordInput } from './PasswordInput'
export { default as AutoHeight } from './AutoHeight'
export { default as Modal } from './Modal'
export { default as Select } from './Select'
export { default as ComboBox, sortByPrefix } from './ComboBox'
export { default as Card } from './Card'
export { default as Badge } from './Badge'
export { default as UnderlineTabs, type UnderlineTabItem } from './UnderlineTabs'
export { default as Pager, usePaged } from './Pager'
export { default as Slider, SliderField } from './Slider'
export { default as Dialog } from './Dialog'
export { default as EmptyState } from './EmptyState'
export { default as LoadFailure } from './LoadFailure'
export { default as ListPanel, LIST_ROW_CLASS, LIST_CELL_CLASS, LIST_CELL_FLEX } from './ListPanel'
export { default as ExpandPanel } from './ExpandPanel'
export { default as Disclosure } from './Disclosure'
export { default as PageHeader } from './PageHeader'
export { default as MobileMenuButton } from './MobileMenuButton'
export { default as SaveButton } from './SaveButton'
export { default as DialogFooter } from './DialogFooter'
export { default as ContentColumn } from './ContentColumn'
export { default as WidthHandles } from './WidthHandles'
export { default as ResizeEdges, type ResizeSide } from './ResizeEdges'
export { PAGE_WIDTH, type Width } from './pageWidth'
export { default as PageShell } from './PageShell'
export { confirmAsync, ConfirmDialogHost } from './ConfirmDialog'
export { default as ToastHost } from './ToastHost'
export { default as PromptHost } from './PromptHost'
export { MenuPanel, MenuItem, MENU_CAPTION, INSET_CARD } from './MenuPanel'
export { default as HelpTip } from './HelpTip'
