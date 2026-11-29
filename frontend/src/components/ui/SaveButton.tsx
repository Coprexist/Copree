import { Check } from 'lucide-react'
import { useT } from '../../i18n/I18nContext'
import Button from './Button'

interface SaveButtonProps {
  onClick: () => void
  /** 正在保存：按钮转圈并禁用 */
  saving?: boolean
  /** 刚刚保存成功：短暂显示「已保存」+ 勾 */
  saved?: boolean
  /** 没有改动可保存时禁用（dirty 才亮是保存按钮统一的口径） */
  disabled?: boolean
  /** 整宽（弹窗底部的主操作） */
  block?: boolean
  size?: 'sm' | 'md' | 'lg'
  label?: string
}

/**
 * 全站统一的「保存」按钮：三态（可保存 / 保存中 / 已保存）+ 可选整宽。
 *
 * 以前每个表单各写一颗 btn-primary，自己塞 Loader 和 Check，结果同为保存却三种长相：
 * 有的带勾、有的转圈、有的文字还在但灰了、有的保存中还能点第二下。
 * 状态语言收在这里，页面只报 saving / saved 两个布尔。
 */
export default function SaveButton({
  onClick, saving = false, saved = false, disabled = false, block = false, size = 'md', label,
}: SaveButtonProps) {
  const t = useT()
  return (
    <Button
      size={size}
      loading={saving}
      disabled={disabled || saving}
      onClick={onClick}
      className={block ? 'w-full' : undefined}
      icon={saved ? <Check size={size === 'sm' ? 13 : 15} /> : undefined}
    >
      {saving ? t('common:saving') : saved ? t('common:saved') : label ?? t('common:save')}
    </Button>
  )
}
