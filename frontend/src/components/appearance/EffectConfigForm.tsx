/**
 * 特效配置表单：按插件 config_schema 渲染 select 与 filter 字段。
 *
 * 修改立即生效并合并保存；滤镜字段由开关与滑杆组成，数值夹在字段范围内。
 */
import { RotateCcw } from 'lucide-react'
import { useAppearance } from '../../context/AppearanceContext'
import { useLang, useT } from '../../i18n/I18nContext'
import {
  defaultEffectParams,
  localizedText,
  normalizeEffectParams,
  type ConfigField,
  type FilterParam,
} from '../../utils/appearance/types'
import Toggle from '../Toggle'
import { Button } from '../ui'

interface EffectConfigFormProps {
  pluginId: string
  schema: Record<string, ConfigField>
}

export default function EffectConfigForm({ pluginId, schema }: EffectConfigFormProps) {
  const t = useT()
  const lang = useLang()
  const { effectParams, setEffectParams } = useAppearance()
  const params = normalizeEffectParams(schema, effectParams[pluginId])
  const fields = Object.entries(schema)

  const update = (key: string, value: string | FilterParam) => {
    setEffectParams(pluginId, { ...params, [key]: value })
  }

  return (
    <div className="mt-3 pt-3 border-t border-border/70">
      <div className="flex items-center justify-between gap-2 mb-2.5">
        <span className="text-2xs font-medium text-textSecondary">{t('appearance:effectParamsTitle')}</span>
        <Button
          size="xs"
          variant="ghost"
          icon={<RotateCcw size={12} />}
          onClick={() => setEffectParams(pluginId, defaultEffectParams(schema))}
        >
          {t('appearance:effectParamsReset')}
        </Button>
      </div>
      <div className="flex flex-col gap-3">
        {fields.map(([key, field]) => {
          const title = localizedText(field.title, lang)
          if (field.type === 'select') {
            const current = typeof params[key] === 'string' ? params[key] as string : field.default
            return (
              <label key={key} className="flex items-center justify-between gap-3">
                <span className="text-xs text-textSecondary shrink-0 whitespace-nowrap">{title}</span>
                <select
                  className="field h-8 text-xs w-44"
                  value={current}
                  aria-label={title}
                  onChange={(e) => update(key, e.target.value)}
                >
                  {field.options.map((option) => (
                    <option key={option.value} value={option.value}>{localizedText(option.label, lang)}</option>
                  ))}
                </select>
              </label>
            )
          }
          const raw = params[key]
          const state: FilterParam = raw && typeof raw === 'object' ? raw : { enabled: false, value: field.default }
          const value = typeof state.value === 'number'
            ? Math.min(field.max, Math.max(field.min, state.value))
            : field.default
          return (
            <div key={key} className="flex flex-col gap-1.5">
              <div className="flex items-center justify-between gap-3">
                <span className="text-xs text-textSecondary shrink-0 whitespace-nowrap">{title}</span>
                <div className="flex items-center gap-2">
                  <span className="text-2xs font-mono text-textMuted">{value}{field.unit}</span>
                  <Toggle
                    size="sm"
                    checked={state.enabled}
                    ariaLabel={t('appearance:effectFilterEnableLabel').replace('{name}', title)}
                    onChange={(checked) => update(key, { enabled: checked, value })}
                  />
                </div>
              </div>
              <input
                type="range"
                min={field.min}
                max={field.max}
                step={field.step}
                value={value}
                disabled={!state.enabled}
                aria-label={title}
                className="w-full"
                onChange={(e) => update(key, { enabled: state.enabled, value: Number(e.target.value) })}
              />
            </div>
          )
        })}
      </div>
    </div>
  )
}
