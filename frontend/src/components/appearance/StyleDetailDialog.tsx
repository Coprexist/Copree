/**
 * 主题详情弹窗：展示主题预览、完整描述、版本、作者与插件标识，并可在弹窗内应用主题。
 */
import { useState } from 'react'
import { useAppearance } from '../../context/AppearanceContext'
import { useT } from '../../i18n/I18nContext'
import { effectiveStylePlugin, type PluginView } from '../../utils/appearance/types'
import { Button, Modal } from '../ui'
import StyleThumb from './StyleThumb'

interface StyleDetailDialogProps {
  /** 主题插件；传 null 表示经典主题。 */
  plugin: PluginView | null
  onClose: () => void
}

export default function StyleDetailDialog({ plugin, onClose }: StyleDetailDialogProps) {
  const t = useT()
  const { plugins, selectStyle } = useAppearance()
  const [busy, setBusy] = useState(false)
  const activeId = effectiveStylePlugin(plugins)?.id ?? null
  const pluginId = plugin?.id ?? null
  const active = activeId === pluginId
  const name = plugin?.name ?? t('appearance:styleDefault')
  const description = plugin ? plugin.description : t('appearance:styleDefaultDesc')

  const apply = async () => {
    setBusy(true)
    try {
      await selectStyle(pluginId)
    } finally {
      setBusy(false)
      onClose()
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      size="sm"
      title={<span className="truncate">{name}</span>}
      footer={(
        <>
          <Button variant="secondary" onClick={onClose}>{t('common:close')}</Button>
          <Button
            variant="primary"
            loading={busy}
            disabled={busy || active}
            onClick={() => { void apply() }}
          >
            {active ? t('appearance:styleDetailCurrent') : t('appearance:styleDetailUse')}
          </Button>
        </>
      )}
    >
      <StyleThumb style={plugin?.style ?? null} plugin={plugin} animate={active} />
      <p className="text-xs text-textSecondary leading-relaxed mt-3 whitespace-pre-line">{description}</p>
      {plugin && (
        <dl className="mt-3 pt-3 border-t border-border/60 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-2xs">
          <dt className="text-textMuted">{t('appearance:studioVersion')}</dt>
          <dd className="text-textSecondary">{plugin.version}</dd>
          <dt className="text-textMuted">{t('appearance:studioAuthor')}</dt>
          <dd className="text-textSecondary break-all">{plugin.author}</dd>
          <dt className="text-textMuted">{t('appearance:studioId')}</dt>
          <dd className="text-textSecondary font-mono break-all">{plugin.id}</dd>
        </dl>
      )}
    </Modal>
  )
}
