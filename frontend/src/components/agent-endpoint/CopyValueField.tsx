import { useEffect, useRef, useState } from 'react'
import { Copy } from 'lucide-react'
import { useT } from '../../i18n/I18nContext'
import { copyText } from '../../utils/clipboard'
import { Button } from '../ui'

/**
 * 可复制的只读值：标签、等宽正文与复制按钮。
 *
 * 创建外驻后的令牌展示与访问令牌页的使用说明共用这一个组件，
 * 排版、复制按钮与「已复制」状态只有一处来源。
 */
interface CopyValueFieldProps {
  label: string
  value: string
}

export default function CopyValueField({ label, value }: CopyValueFieldProps) {
  const t = useT()
  const [copied, setCopied] = useState(false)
  const timer = useRef<number | null>(null)

  useEffect(() => () => {
    if (timer.current) window.clearTimeout(timer.current)
  }, [])

  const copy = async () => {
    if (!value || !(await copyText(value))) return
    setCopied(true)
    if (timer.current) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div className="space-y-1">
      <p className="text-xs text-textMuted">{label}</p>
      <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 break-all rounded-card border border-border bg-canvas px-2 py-1.5 font-mono text-xs text-textPrimary">
          {value}
        </code>
        <Button
          variant="outline"
          size="xs"
          icon={<Copy size={13} />}
          onClick={() => void copy()}
        >
          {copied ? t('agentEndpoint:copied') : t('agentEndpoint:copy')}
        </Button>
      </div>
    </div>
  )
}
