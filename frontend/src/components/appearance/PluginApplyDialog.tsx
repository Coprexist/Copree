/**
 * 特效插件启用弹窗：选择整套替换或选择性启用。
 *
 * 整套替换把插件声明的全部事件绑定到该插件；选择性启用只改勾选事件，未勾选事件保留原绑定。
 */
import { useState } from 'react'
import { X } from 'lucide-react'
import { useAppearance } from '../../context/AppearanceContext'
import { useT } from '../../i18n/I18nContext'
import {
  APPEARANCE_EVENTS,
  EVENT_TEXT_KEYS,
  pluginDeclaresEvent,
  type PluginView,
} from '../../utils/appearance/types'
import { Button, Dialog } from '../ui'

interface PluginApplyDialogProps {
  plugin: PluginView
  onClose: () => void
}

export default function PluginApplyDialog({ plugin, onClose }: PluginApplyDialogProps) {
  const t = useT()
  const { appearance, applyEffectPlugin } = useAppearance()
  const events = APPEARANCE_EVENTS.filter((event) => pluginDeclaresEvent(plugin, event))
  const bound = events.filter((event) => appearance.effects[event] === plugin.id)
  const [mode, setMode] = useState<'all' | 'pick'>('all')
  const [selected, setSelected] = useState<string[]>(() => (bound.length > 0 ? bound : [...events]))
  const [busy, setBusy] = useState(false)

  const confirm = async () => {
    setBusy(true)
    try {
      await applyEffectPlugin(plugin.id, mode, selected)
    } finally {
      setBusy(false)
      onClose()
    }
  }

  return (
    <Dialog onClose={onClose} layer="modal" className="flex items-center justify-center p-4">
      <div
        role="document"
        aria-labelledby="appearance-apply-title"
        className="bg-elevated border border-border rounded-dialog p-5 w-full max-w-md elev-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 mb-3">
          <h3 id="appearance-apply-title" className="text-sm font-semibold text-textPrimary">
            {t('appearance:effectEnableDialogTitle').replace('{name}', plugin.name)}
          </h3>
          <button
            type="button"
            className="icon-btn-sm text-textMuted shrink-0"
            aria-label={t('common:close')}
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>
        <p className="text-2xs text-textMuted leading-relaxed mb-3">{t('appearance:effectEnableDialogDesc')}</p>

        {events.length === 0 ? (
          <p className="text-xs text-textSecondary">{t('appearance:effectDialogNoEvents')}</p>
        ) : (
          <>
            <div className="flex flex-col gap-2">
              {(['all', 'pick'] as const).map((value) => (
                <label
                  key={value}
                  className={`flex items-start gap-2.5 rounded-card border p-3 cursor-pointer transition-colors ${
                    mode === value ? 'border-primary-400 bg-primary-500/10' : 'border-border bg-surface'
                  }`}
                >
                  <input
                    type="radio"
                    name="appearance-apply-mode"
                    className="mt-0.5 accent-primary-500"
                    checked={mode === value}
                    onChange={() => setMode(value)}
                  />
                  <span>
                    <span className="block text-xs font-medium text-textPrimary">
                      {t(value === 'all' ? 'appearance:effectModeAll' : 'appearance:effectModePick')}
                    </span>
                    <span className="block text-2xs text-textMuted mt-0.5">
                      {t(value === 'all' ? 'appearance:effectModeAllDesc' : 'appearance:effectModePickDesc')}
                    </span>
                  </span>
                </label>
              ))}
            </div>
            {mode === 'pick' && (
              <div className="mt-3 flex flex-col gap-1 max-h-48 overflow-y-auto">
                {events.map((event) => (
                  <label key={event} className="flex items-center gap-2 text-xs text-textSecondary cursor-pointer py-1">
                    <input
                      type="checkbox"
                      className="accent-primary-500"
                      checked={selected.includes(event)}
                      onChange={(e) => {
                        setSelected((prev) => (
                          e.target.checked ? [...prev, event] : prev.filter((item) => item !== event)
                        ))
                      }}
                    />
                    {t(EVENT_TEXT_KEYS[event].label)}
                  </label>
                ))}
              </div>
            )}
          </>
        )}

        <div className="flex justify-end gap-2 mt-4">
          <Button variant="secondary" onClick={onClose}>{t('appearance:effectDialogCancel')}</Button>
          <Button
            variant="primary"
            loading={busy}
            disabled={events.length > 0 && mode === 'pick' && selected.length === 0}
            onClick={() => { void confirm() }}
          >
            {t('appearance:effectDialogConfirm')}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
